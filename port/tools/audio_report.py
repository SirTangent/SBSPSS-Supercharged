#!/usr/bin/env python3
"""Measure the game's audio dumps: level, clipping and clicks (issue #104).

The dumps are the 44.1 kHz stereo WAVs that `sbsp.exe --dump-audio` writes
and that `port/tests/run_tier.py --keep-audio DIR` keeps, one per run.  The
harness holds each dump to a CRC; this says what is in it.

  audio_report.py report  WAV_OR_DIR... [--csv FILE] [--clusters N]
      One row per dump: length, peak, RMS, the samples at the 16-bit
      ceiling, the flat runs they form, and the largest step between two
      neighbouring samples.

  audio_report.py compare BEFORE_DIR AFTER_DIR [--csv FILE]
      The same numbers for the same-named dumps of two builds, side by
      side, with the change in level.

  audio_report.py logs    BEFORE_LOGS AFTER_LOGS
      Two run_tier.py --logs directories: every same-named log must carry
      the same [scene] and [frame] lines.  Only [audio] may differ.  That
      is the proof that an audio change changed nothing else.  Exit 1 when
      a stream differs or a log is missing.

  audio_report.py cut     WAV START_SECONDS SECONDS OUT_WAV
      Copy a stretch of a dump, for listening.

What the columns mean:

  ceiling   samples at +-32765 or beyond.  The SPU mix is clamped to 16
            bits and then scaled by the main volume 0x3FFF, so a clipped
            sample lands on +32765 or -32766, not on 32767.
  runs      stretches of neighbouring ceiling samples in one channel.  A
            lone ceiling sample is a peak that just touched the rail; a run
            of three or more is a flattened wave top, which is what a
            listener hears as clipping.
  jump      the largest difference between two neighbouring samples.  A
            click or a dropout is a step far above the programme's own.
"""
import argparse
import array
import csv
import math
import re
import struct
import sys
from pathlib import Path

RATE = 44100
CEILING = 32765                     # see the module docstring
RAIL_VALUES = (32765, 32766, 32767, -32765, -32766, -32767, -32768)
CLUSTER_GAP = RATE // 10            # ceiling samples closer than 0.1 s are one burst
STREAM = re.compile(r"^\[(scene|frame)\]")


def load(path):
    """the dump's two channels as arrays of int16, and its sample rate"""
    b = Path(path).read_bytes()
    rate = RATE
    if b[:4] == b"RIFF":
        fmt = b.find(b"fmt ", 12)
        if fmt >= 0:
            channels, rate = struct.unpack_from("<HI", b, fmt + 10)
            if channels != 2:
                raise ValueError(f"{path}: {channels} channel(s), a dump has 2")
        at = b.find(b"data", 12)
        if at < 0:
            raise ValueError(f"{path}: no data chunk")
        size, = struct.unpack_from("<I", b, at + 4)
        # a dump the game did not close has a zero size field: take the rest
        b = b[at + 8:at + 8 + size] if size else b[at + 8:]
    a = array.array("h")
    a.frombytes(b[:len(b) // 4 * 4])
    if sys.byteorder == "big":
        a.byteswap()
    return a[0::2], a[1::2], rate


def rail_indices(ch):
    """sorted positions of the channel's ceiling samples"""
    if not any(ch.count(v) for v in RAIL_VALUES):   # C speed: most dumps have none
        return []
    # one pass, not array.index(v, start): that argument needs Python 3.10
    rail = frozenset(RAIL_VALUES)
    return [i for i, x in enumerate(ch) if x in rail]


def runs_of(idx):
    """lengths of the stretches of neighbouring positions"""
    runs = []
    n = 0
    prev = None
    for i in idx:
        if prev is not None and i == prev + 1:
            n += 1
        else:
            if n:
                runs.append(n)
            n = 1
        prev = i
    if n:
        runs.append(n)
    return runs


def clusters_of(idx):
    """[first, last, count] for each burst of ceiling samples"""
    out = []
    for i in idx:
        if out and i - out[-1][1] < CLUSTER_GAP:
            out[-1][1] = i
            out[-1][2] += 1
        else:
            out.append([i, i, 1])
    return out


def db(x, ref=32768.0):
    return 20.0 * math.log10(x / ref) if x > 0 else float("-inf")


def measure_channel(ch):
    n = len(ch)
    if not n:
        return dict(peak=0, rms=0.0, ceiling=0, runs=0, flat=0, longest=0, jump=0, jump_at=0, idx=[])
    peak = max(max(ch), -min(ch))
    rms = math.sqrt(sum(x * x for x in ch) / n)
    idx = rail_indices(ch)
    runs = runs_of(idx)
    jump = jump_at = 0
    if n > 1:
        # one pass: the largest step and where it is
        prev = ch[0]
        for i in range(1, n):
            x = ch[i]
            d = x - prev
            if d < 0:
                d = -d
            if d > jump:
                jump, jump_at = d, i
            prev = x
    return dict(peak=peak, rms=rms, ceiling=len(idx), runs=len(runs),
                flat=sum(1 for r in runs if r >= 3), longest=max(runs) if runs else 0,
                jump=jump, jump_at=jump_at, idx=idx)


def measure(path):
    left, right, rate = load(path)
    l, r = measure_channel(left), measure_channel(right)
    both = sorted(set(l["idx"]) | set(r["idx"]))
    worse = l if l["jump"] >= r["jump"] else r
    return dict(name=Path(path).stem, seconds=len(left) / rate, rate=rate,
                peak=max(l["peak"], r["peak"]),
                rms_db=db(math.sqrt((l["rms"] ** 2 + r["rms"] ** 2) / 2)),
                ceiling_l=l["ceiling"], ceiling_r=r["ceiling"],
                runs=l["runs"] + r["runs"], flat=l["flat"] + r["flat"],
                longest=max(l["longest"], r["longest"]),
                jump=worse["jump"], jump_at=worse["jump_at"] / rate,
                clusters=[(a / rate, b / rate, n) for a, b, n in clusters_of(both)])


def natural(name):
    """tier2_level2 sorts before tier2_level10"""
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", name)]


def wavs_in(args):
    out = []
    for a in args:
        p = Path(a)
        if p.is_dir():
            out += sorted(p.glob("*.wav"), key=lambda q: natural(q.stem))
        else:
            out.append(p)
    return out


def table(header, rows):
    widths = [max(len(str(c)) for c in col) for col in zip(header, *rows)]
    line = lambda cells: "| " + " | ".join(str(c).ljust(w) for c, w in zip(cells, widths)) + " |"
    print(line(header))
    print("|" + "|".join("-" * (w + 2) for w in widths) + "|")
    for r in rows:
        print(line(r))


def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def cmd_report(a):
    files = wavs_in(a.wavs)
    if not files:
        print("no dumps found")
        return 2
    header = ["run", "seconds", "peak", "rms dB", "ceiling L", "ceiling R", "runs",
              "runs>=3", "longest", "jump", "jump at s"]
    rows, bursts = [], []
    for f in files:
        m = measure(f)
        rows.append([m["name"], f"{m['seconds']:.1f}", m["peak"], f"{m['rms_db']:.2f}",
                     m["ceiling_l"], m["ceiling_r"], m["runs"], m["flat"], m["longest"],
                     m["jump"], f"{m['jump_at']:.2f}"])
        if m["clusters"]:
            bursts.append((m["name"], m["clusters"]))
    table(header, rows)
    total = sum(r[4] + r[5] for r in rows)
    print(f"\n{len(rows)} dumps, {total} ceiling samples in {sum(1 for r in rows if r[4] + r[5])} of them")
    if bursts and a.clusters:
        print("\nBursts of ceiling samples (start s - end s: samples, both channels):")
        for name, cl in bursts:
            shown = ", ".join(f"{s:.2f}-{e:.2f}: {n}" for s, e, n in cl[:a.clusters])
            more = f", and {len(cl) - a.clusters} more" if len(cl) > a.clusters else ""
            print(f"  {name}: {shown}{more}")
    if a.csv:
        write_csv(a.csv, header, rows)
    return 0


def cmd_compare(a):
    before = {p.stem: p for p in wavs_in([a.before])}
    after = {p.stem: p for p in wavs_in([a.after])}
    names = sorted(set(before) & set(after), key=natural)
    if not names:
        print("the two directories share no dump")
        return 2
    header = ["run", "peak before", "peak after", "rms change dB", "ceiling before",
              "ceiling after", "runs>=3 before", "runs>=3 after", "longest before",
              "longest after", "jump before", "jump after"]
    rows = []
    for n in names:
        b, f = measure(before[n]), measure(after[n])
        rows.append([n, b["peak"], f["peak"], f"{f['rms_db'] - b['rms_db']:+.2f}",
                     b["ceiling_l"] + b["ceiling_r"], f["ceiling_l"] + f["ceiling_r"],
                     b["flat"], f["flat"], b["longest"], f["longest"], b["jump"], f["jump"]])
    table(header, rows)
    cb, ca = sum(r[4] for r in rows), sum(r[5] for r in rows)
    worse = [r[0] for r in rows if r[5] > r[4]]
    print(f"\n{len(rows)} dumps: {cb} ceiling samples before, {ca} after")
    print("more ceiling samples after than before in: " + (", ".join(worse) if worse else "none"))
    for label, only in (("before", set(before) - set(after)), ("after", set(after) - set(before))):
        if only:
            print(f"only in {label}: {', '.join(sorted(only, key=natural))}")
    if a.csv:
        write_csv(a.csv, header, rows)
    return 0


def stream_of(path):
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return ([l for l in lines if STREAM.match(l)],
            next((l for l in lines if l.startswith("[audio]")), None))


def cmd_logs(a):
    before, after = Path(a.before), Path(a.after)
    # both sides' logs: one that only AFTER has is as missing as one it lacks
    names = sorted({p.name for d in (before, after) for p in d.glob("*.log")}, key=natural)
    if not names:
        print(f"no logs in {before} or {after}")
        return 2
    bad = compared = same_audio = 0
    for n in names:
        absent = next((d for d in (before, after) if not (d / n).exists()), None)
        if absent is not None:
            print(f"MISSING {n}: not in {absent}")
            bad += 1
            continue
        compared += 1
        (sb, ab), (sa, aa) = stream_of(before / n), stream_of(after / n)
        if sb != sa:
            at = next((i for i, (x, y) in enumerate(zip(sb, sa)) if x != y), min(len(sb), len(sa)))
            print(f"DIFFERENT {n}: [scene]/[frame] line {at + 1} of {len(sb)} / {len(sa)}")
            print(f"    before: {sb[at] if at < len(sb) else '(end)'}")
            print(f"    after:  {sa[at] if at < len(sa) else '(end)'}")
            bad += 1
        elif not sb:
            print(f"EMPTY {n}: no [scene] or [frame] line to compare")
            bad += 1
        if ab == aa:
            same_audio += 1
    print(f"{len(names)} logs: {len(names) - bad} with identical [scene]/[frame] streams, {bad} not; "
          f"[audio] line identical in {same_audio}, changed in {compared - same_audio} "
          f"of the {compared} compared")
    return 1 if bad else 0


def cmd_cut(a):
    if not (math.isfinite(a.start) and math.isfinite(a.seconds)):
        print("nothing to cut: START and SECONDS must be finite numbers")
        return 2
    if a.seconds <= 0:
        print(f"nothing to cut: SECONDS is {a.seconds:g}, give a length above 0")
        return 2
    left, right, rate = load(a.wav)
    s = min(len(left), max(0, int(a.start * rate)))
    e = min(len(left), s + int(a.seconds * rate))
    if e <= s:
        print(f"nothing to cut: {a.wav} is {len(left) / rate:.2f} s long")
        return 2
    pcm = array.array("h", [0]) * ((e - s) * 2)
    pcm[0::2] = left[s:e]
    pcm[1::2] = right[s:e]
    if sys.byteorder == "big":
        pcm.byteswap()
    data = pcm.tobytes()
    head = struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(data), b"WAVE", b"fmt ", 16, 1, 2,
                       rate, rate * 4, 4, 16, b"data", len(data))
    Path(a.out).write_bytes(head + data)
    print(f"{a.out}: {(e - s) / rate:.2f} s from {s / rate:.2f} s of {a.wav}")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("report", help="one row per dump")
    p.add_argument("wavs", nargs="+", metavar="WAV_OR_DIR")
    p.add_argument("--csv", metavar="FILE")
    p.add_argument("--clusters", type=int, default=6, metavar="N",
                   help="list up to N bursts of ceiling samples per dump (default 6, 0 for none)")
    p.set_defaults(fn=cmd_report)
    p = sub.add_parser("compare", help="two builds' dumps side by side")
    p.add_argument("before")
    p.add_argument("after")
    p.add_argument("--csv", metavar="FILE")
    p.set_defaults(fn=cmd_compare)
    p = sub.add_parser("logs", help="two --logs directories: same [scene]/[frame] streams")
    p.add_argument("before")
    p.add_argument("after")
    p.set_defaults(fn=cmd_logs)
    p = sub.add_parser("cut", help="copy a stretch of a dump")
    p.add_argument("wav")
    p.add_argument("start", type=float)
    p.add_argument("seconds", type=float)
    p.add_argument("out")
    p.set_defaults(fn=cmd_cut)
    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
