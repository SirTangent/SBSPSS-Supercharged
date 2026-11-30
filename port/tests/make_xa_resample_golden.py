#!/usr/bin/env python3
"""Resampled XA goldens for xa_test (issue #115).

Takes the two decoded fixtures xa_test already holds the decoder to -
xa_fixture_golden.pcm (4 mono 18.9kHz sectors of Track1.Ixa) and
xa_stereo_golden.pcm (2 stereo 37.8kHz sectors of thq.str), both ffmpeg's
decode - and brings each to 44.1kHz the way the CD-ROM does, in a second
implementation of port/psyq/cd/xa_resample.cpp written from the description
rather than from that file:

  37.8kHz  psx-spx's seven 29-tap tables.  After every 6 frames, 7 outputs:
           output j = sum over i of (ring[(p - i) & 31] * Table[j][i]) >> 15,
           each product shifted on its own, the sum clamped to s16.  `p` is
           the next write position (the hardware model's indexing: tap 0
           meets the slot about to be overwritten).
  18.9kHz  the same coefficients as seven 25-tap rows, DERIVED here from the
           29-tap tables (row k = the filter k sevenths of a frame on), so a
           slip in either of the C++ file's two tables shows up as a golden
           mismatch.  Per output: take a new frame first when the phase is
           7 or more (phase -= 7), output = (sum over i of
           ring[(p - 25 + i) & 31] * row[phase][i]) >> 15 clamped, phase += 3.

Both start as XaResample_Reset leaves them (silence, p 0, phase/countdown
6) and stop when a frame is wanted and the fixture has run out.

Run from the repo root:  py port/tests/make_xa_resample_golden.py
Writes port/tests/xa_resample_golden.pcm (mono s16le, 37633 samples) and
port/tests/xa_stereo_resample_golden.pcm (L,R s16le, 4704 pairs).
"""
import array
import os

TABLES = [
    [0, 0, 0, 0, 0, -0x0002, 0x000A, -0x0022, 0x0041, -0x0054,
     0x0034, 0x0009, -0x010A, 0x0400, -0x0A78, 0x234C, 0x6794, -0x1780,
     0x0BCD, -0x0623, 0x0350, -0x016D, 0x006B, 0x000A, -0x0010, 0x0011,
     -0x0008, 0x0003, -0x0001],
    [0, 0, 0, -0x0002, 0, 0x0003, -0x0013, 0x003C, -0x004B, 0x00A2,
     -0x00E3, 0x0132, -0x0043, -0x0267, 0x0C9D, 0x74BB, -0x11B4, 0x09B8,
     -0x05BF, 0x0372, -0x01A8, 0x00A6, -0x001B, 0x0005, 0x0006, -0x0008,
     0x0003, -0x0001, 0],
    [0, 0, -0x0001, 0x0003, -0x0002, -0x0005, 0x001F, -0x004A, 0x00B3,
     -0x0192, 0x02B1, -0x039E, 0x04F8, -0x05A6, 0x7939, -0x05A6, 0x04F8,
     -0x039E, 0x02B1, -0x0192, 0x00B3, -0x004A, 0x001F, -0x0005, -0x0002,
     0x0003, -0x0001, 0, 0],
    [0, -0x0001, 0x0003, -0x0008, 0x0006, 0x0005, -0x001B, 0x00A6, -0x01A8,
     0x0372, -0x05BF, 0x09B8, -0x11B4, 0x74BB, 0x0C9D, -0x0267, -0x0043,
     0x0132, -0x00E3, 0x00A2, -0x004B, 0x003C, -0x0013, 0x0003, 0,
     -0x0002, 0, 0, 0],
    [-0x0001, 0x0003, -0x0008, 0x0011, -0x0010, 0x000A, 0x006B, -0x016D,
     0x0350, -0x0623, 0x0BCD, -0x1780, 0x6794, 0x234C, -0x0A78, 0x0400,
     -0x010A, 0x0009, 0x0034, -0x0054, 0x0041, -0x0022, 0x000A, -0x0001,
     0, 0x0001, 0, 0, 0],
    [0x0002, -0x0008, 0x0010, -0x0023, 0x002B, 0x001A, -0x00EB, 0x027B,
     -0x0548, 0x0AFA, -0x16FA, 0x53E0, 0x3C07, -0x1249, 0x080E, -0x0347,
     0x015B, -0x0044, -0x0017, 0x0046, -0x0023, 0x0011, -0x0005, 0, 0,
     0, 0, 0, 0],
    [-0x0005, 0x0011, -0x0023, 0x0046, -0x0017, -0x0044, 0x015B, -0x0347,
     0x080E, -0x1249, 0x3C07, 0x53E0, -0x16FA, 0x0AFA, -0x0548, 0x027B,
     -0x00EB, 0x001A, 0x002B, -0x0023, 0x0010, -0x0008, 0x0002, 0, 0,
     0, 0, 0, 0],
]
assert all(len(t) == 29 for t in TABLES)


def cut(table, first):
    """25 taps of a 29-tap table starting at `first` (zeros outside it)."""
    return [table[i] if 0 <= i < 29 else 0 for i in range(first, first + 25)]


#  row k of the 18.9kHz set: which table, and where its 25 taps start
ROWS = [cut(TABLES[6], -1), cut(TABLES[0], 4), cut(TABLES[1], 3),
        cut(TABLES[2], 2), cut(TABLES[3], 1), cut(TABLES[4], 0),
        cut(TABLES[5], -1)]
#  ... but for row 5's tail, the mirror of Table1's head
ROWS[5][23:25] = [-0x0002, 0]
assert ROWS[5] == ROWS[1][::-1]
#  nothing nonzero was cut away from the other six
for k, t in ((0, 6), (1, 0), (2, 1), (3, 2), (4, 3), (6, 5)):
    assert sum(ROWS[k]) == sum(TABLES[t]), k


def sat16(v):
    return max(-32768, min(32767, v))


def resample_37800(frames):
    """frames: list of (l, r).  Returns the output pairs."""
    ring = [[0] * 32, [0] * 32]
    p, countdown, out = 0, 6, []
    for l, r in frames:
        ring[0][p], ring[1][p] = l, r
        p = (p + 1) & 31
        countdown -= 1
        if countdown:
            continue
        countdown = 6
        for table in TABLES:
            out.append(tuple(
                sat16(sum((ring[ch][(p - i) & 31] * table[i]) >> 15
                          for i in range(29)))
                for ch in (0, 1)))
    return out


def resample_18900(samples):
    """samples: mono list.  Returns the mono outputs."""
    ring = [0] * 32
    p, phase, at, out = 0, 6, 0, []
    while True:
        if phase >= 7:
            if at == len(samples):
                return out
            phase -= 7
            p = (p + 1) & 31
            ring[p] = samples[at]
            at += 1
        row = ROWS[phase]
        out.append(sat16(sum(ring[(p - 25 + i) & 31] * row[i]
                             for i in range(25)) >> 15))
        phase += 3


def read_s16(path):
    a = array.array("h")
    with open(path, "rb") as f:
        a.frombytes(f.read())
    return list(a)


def write_s16(path, values):
    with open(path, "wb") as f:
        f.write(array.array("h", values).tobytes())
    print(path, os.path.getsize(path), "bytes")


mono = read_s16("port/tests/xa_fixture_golden.pcm")
assert len(mono) == 4 * 4032
out = resample_18900(mono)
assert len(out) == 4 * 4032 * 7 // 3 + 1, len(out)
write_s16("port/tests/xa_resample_golden.pcm", out)

st = read_s16("port/tests/xa_stereo_golden.pcm")
assert len(st) == 2 * 2016 * 2
pairs = resample_37800(list(zip(st[0::2], st[1::2])))
assert len(pairs) == 2 * 2016 * 7 // 6, len(pairs)
write_s16("port/tests/xa_stereo_resample_golden.pcm",
          [v for pair in pairs for v in pair])
