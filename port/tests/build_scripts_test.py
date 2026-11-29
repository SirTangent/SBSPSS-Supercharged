"""port/tools/build_pc.py's command line (issue #98), on fixed cases.

build_pc.py replaced port/build-pc.sh with the same command line: issue #98
held it to what build-pc.sh did with 47 argument lists (its build/test/soak/
parity64 steps stubbed out), all equal.  Issue #39 then renamed the presets
(x64 the plain ones, x86-* the 32-bit ones, the clangcl* words refused), and
the table below is that grammar, so a change to it shows up here.  Also:
--no-data and the territories whose data a command line builds first;
game_sources.cmake must be what port/cmake/gen_game_sources.py makes from
makefile.gaz, the PS1 build's object list must resolve, .vsconfig must
list the Visual Studio components the build looks for, and port\\setup.cmd's
checks must read versions, LFS pointers and missing tools right.

    build_scripts_test.py
"""
import contextlib
import io
import json
import os
import shlex
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))
sys.path.insert(0, os.path.join(HERE, "..", "tools", "psx"))
import build_pc  # noqa: E402
import buildenv  # noqa: E402
import check_setup  # noqa: E402
import psx_manifest  # noqa: E402

# (command line, (mode, presets, ninja args)) - None is a usage error.
# For parity64 the presets are (EUR infix, variant).
CASES = [
    ('', ('build', ('debug', 'final', 'eur-debug', 'eur-final'), ())),
    ('all', ('build', ('debug', 'final', 'eur-debug', 'eur-final'), ())),
    ('usa', ('build', ('debug', 'final'), ())),
    ('eur', ('build', ('eur-debug', 'eur-final'), ())),
    ('USA', ('build', ('debug', 'final'), ())),
    ('debug', ('build', ('debug',), ())),
    ('final', ('build', ('final',), ())),
    ('usa-debug', ('build', ('debug',), ())),
    ('usa-final', ('build', ('final',), ())),
    ('eur-debug', ('build', ('eur-debug',), ())),
    ('eur-final', ('build', ('eur-final',), ())),
    ('x86', ('build', ('x86-debug', 'x86-final'), ())),
    ('x86 usa', ('build', ('x86-debug', 'x86-final'), ())),
    ('x86 eur', ('build', ('x86-eur-debug', 'x86-eur-final'), ())),
    ('x86 EUR', ('build', ('x86-eur-debug', 'x86-eur-final'), ())),
    # both territories for 32-bit, as `all` is for x64
    ('x86 all', ('build', ('x86-debug', 'x86-final', 'x86-eur-debug', 'x86-eur-final'), ())),
    ('x86 ALL -j4', ('build', ('x86-debug', 'x86-final', 'x86-eur-debug', 'x86-eur-final'), ('-j4',))),
    ('test x86 all', ('test', ('x86-debug', 'x86-final', 'x86-eur-debug', 'x86-eur-final'), ())),
    ('soak x86 all', ('soak', ('x86-debug', 'x86-final', 'x86-eur-debug', 'x86-eur-final'), ())),
    ('test usa all', None),
    ('test x86 all eur', None),
    ('x86-debug', ('build', ('x86-debug',), ())),
    ('x86-final', ('build', ('x86-final',), ())),
    ('x86-eur-debug', ('build', ('x86-eur-debug',), ())),
    ('x86-eur-final -j4', ('build', ('x86-eur-final',), ('-j4',))),
    ('x86 eur -j4', ('build', ('x86-eur-debug', 'x86-eur-final'), ('-j4',))),
    ('debug -j2 -v', ('build', ('debug',), ('-j2', '-v'))),
    ('Debug', ('build', ('debug',), ())),
    ('test', ('test', ('debug', 'final', 'eur-debug', 'eur-final'), ())),
    ('test usa', ('test', ('debug', 'final'), ())),
    ('test eur', ('test', ('eur-debug', 'eur-final'), ())),
    ('test x86', ('test', ('x86-debug', 'x86-final'), ())),
    ('test x86 eur', ('test', ('x86-eur-debug', 'x86-eur-final'), ())),
    ('test x86-debug', ('test', ('x86-debug',), ())),
    ('test final', ('test', ('final',), ())),
    ('soak', ('soak', ('debug', 'final', 'eur-debug', 'eur-final'), ())),
    ('soak eur', ('soak', ('eur-debug', 'eur-final'), ())),
    ('soak x86 eur', ('soak', ('x86-eur-debug', 'x86-eur-final'), ())),
    ('parity64', ('parity64', ('', 'debug'), ())),
    ('parity64 eur', ('parity64', ('eur-', 'debug'), ())),
    ('parity64 final', ('parity64', ('', 'final'), ())),
    ('parity64 eur final', ('parity64', ('eur-', 'final'), ())),
    ('parity64 FINAL EUR', ('parity64', ('eur-', 'final'), ())),
    ('parity64 debug usa', ('parity64', ('', 'debug'), ())),
    ('bogus', None),
    ('x86 xyz', ('build', ('x86-debug', 'x86-final'), ('xyz',))),
    ('test bogus', None),
    ('test x86 xyz', None),
    ('test usa eur extra', None),
    # a territory word only follows x86; after anything else it would be
    # dropped without a word (PR #100 / #101 reviews)
    ('test usa eur', None),
    ('test debug eur', None),
    ('soak eur usa', None),
    ('soak x y z', None),
    ('test x86 usa eur', None),
    ('parity64 eur final x', None),
    ('parity64 nope', None),
    ('clangcl', None),
    ('clangcl64 eur', None),
    ('clangcl-x64-debug', None),
    ('test clangcl64', None),
]

failed = 0
for line, want in CASES:
    try:
        mode, presets, extra = build_pc.plan(shlex.split(line))
        got = (mode, tuple(presets), tuple(extra))
    except build_pc.Usage:
        got = None
    ok = got == want
    failed += not ok
    print("%s  build-pc %s" % ("pass" if ok else "FAIL", line or "(no arguments)"))
    if not ok:
        print("      got:  %r" % (got,))
        print("      want: %r" % (want,))

# --no-data comes out of the command line wherever it stands, before plan()
# sees it (Ninja has no such option to lose), and SBSP_NO_DATA says the same
# from the environment, where a false spelling means "build the data" (PR
# #108 review).  (command line, variable, (what plan() gets, why skipped))
ARG = buildenv.NO_DATA_ARG


def from_env(value):
    return "%s=%s in the environment" % (buildenv.NO_DATA_ENV, value)


NO_DATA_CASES = [
    ('debug', None, ('debug', '')),
    ('--no-data debug', None, ('debug', ARG)),
    ('debug --no-data', None, ('debug', ARG)),
    ('debug -j2 --no-data -v', None, ('debug -j2 -v', ARG)),
    ('test --no-data x86 eur', None, ('test x86 eur', ARG)),
    ('parity64 eur final --no-data', None, ('parity64 eur final', ARG)),
    ('--no-data', None, ('', ARG)),
    ('debug --no-data --no-data', None, ('debug', ARG)),
    ('debug --nodata', None, ('debug --nodata', '')),      # Ninja's to refuse
    ('debug', '1', ('debug', from_env('1'))),
    ('debug', 'ON', ('debug', from_env('ON'))),
    ('debug', 'yes', ('debug', from_env('yes'))),
    ('debug', '0', ('debug', '')),
    ('debug', '', ('debug', '')),
    ('debug', 'OFF', ('debug', '')),
    ('debug', 'off', ('debug', '')),
    ('debug', 'false', ('debug', '')),
    ('debug', 'No', ('debug', '')),
    ('debug', 'n', ('debug', '')),
    ('debug', ' 0 ', ('debug', '')),
    ('debug --no-data', '0', ('debug', ARG)),
    ('debug --no-data', '1', ('debug', ARG)),
]
saved = os.environ.pop(buildenv.NO_DATA_ENV, None)
for line, var, want in NO_DATA_CASES:
    if var is None:
        os.environ.pop(buildenv.NO_DATA_ENV, None)
    else:
        os.environ[buildenv.NO_DATA_ENV] = var
    rest, why = buildenv.no_data(shlex.split(line))
    got = (" ".join(rest), why)
    ok = got == want
    failed += not ok
    print("%s  no_data %s%s" % ("pass" if ok else "FAIL", line,
                                "" if var is None else "  (%s=%r)" % (buildenv.NO_DATA_ENV, var)))
    if not ok:
        print("      got:  %r" % (got,))
        print("      want: %r" % (want,))
os.environ.pop(buildenv.NO_DATA_ENV, None)
if saved is not None:
    os.environ[buildenv.NO_DATA_ENV] = saved

# What a command line builds, in order: a territory's data once, ahead of
# its first tree and not before another territory's trees.
STEP_CASES = [
    ('', 'data:USA debug final data:EUR eur-debug eur-final'),
    ('all', 'data:USA debug final data:EUR eur-debug eur-final'),
    ('usa', 'data:USA debug final'),
    ('eur', 'data:EUR eur-debug eur-final'),
    ('final', 'data:USA final'),
    ('eur-debug', 'data:EUR eur-debug'),
    ('x86', 'data:USA x86-debug x86-final'),
    ('x86 eur', 'data:EUR x86-eur-debug x86-eur-final'),
    ('x86 all', 'data:USA x86-debug x86-final data:EUR x86-eur-debug x86-eur-final'),
    ('x86-eur-final', 'data:EUR x86-eur-final'),
    ('test', 'data:USA debug final data:EUR eur-debug eur-final'),
    ('test x86 eur', 'data:EUR x86-eur-debug x86-eur-final'),
    ('soak eur', 'data:EUR eur-debug eur-final'),
    ('parity64', 'data:USA x86-debug debug'),
    ('parity64 final', 'data:USA x86-final final'),
    ('parity64 eur', 'data:EUR x86-eur-debug eur-debug'),
    ('parity64 FINAL EUR', 'data:EUR x86-eur-final eur-final'),
]
for line, want in STEP_CASES:
    mode, presets, _ = build_pc.plan(shlex.split(line))
    got = " ".join("data:" + w if s == "data" else w for s, w in build_pc.build_steps(mode, presets))
    ok = got == want
    failed += not ok
    print("%s  steps of build-pc %s: %s" % ("pass" if ok else "FAIL", line or "(no arguments)", got))
    if not ok:
        print("      want: %r" % (want,))

# A Ninja dry run must not start a real data build.
for line, want in (('debug', False), ('debug -j4 -v', False), ('debug -- -n', True), ('debug -n', True),
                   ('debug -- --dry-run', True), ('x86 eur -- -j2 -n', True), ('debug -- -nv', False)):
    _, _, extra = build_pc.plan(shlex.split(line))
    ok = build_pc.dry_run(extra) == want
    failed += not ok
    print("%s  dry run: build-pc %s is %sone" % ("pass" if ok else "FAIL", line, "" if want else "not "))

# The reasons a build leaves the data alone without being asked, and the
# lock (buildenv; PR #108 review).
with tempfile.TemporaryDirectory() as tmp:
    # out\ or out\<T> as a junction to another checkout's: that data is not
    # this checkout's to rebuild
    def junction(link, target):
        return subprocess.run(["cmd", "/c", "mklink", "/J", link, target],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0

    other = os.path.join(tmp, "other", "out")
    os.makedirs(os.path.join(other, "USA"))
    plain = os.path.join(tmp, "plain")
    os.makedirs(os.path.join(plain, "out", "USA"))
    whole = os.path.join(tmp, "whole")
    os.mkdir(whole)
    part = os.path.join(tmp, "part")
    os.makedirs(os.path.join(part, "out"))
    made = junction(os.path.join(whole, "out"), other) and junction(os.path.join(part, "out", "USA"),
                                                                    os.path.join(other, "USA"))
    for label, got, want in (
            ("junctions can be made here", made, True),
            ("an ordinary out is this checkout's", buildenv.shared_out(plain, "USA"), ""),
            ("no out at all is this checkout's", buildenv.shared_out(os.path.join(tmp, "none"), "USA"), ""),
            ("out as a junction is not", buildenv.shared_out(whole, "USA"), "out"),
            ("out/USA as a junction is not", buildenv.shared_out(part, "usa"), os.path.join("out", "USA")),
            ("out/EUR beside a linked out/USA is", buildenv.shared_out(part, "EUR"), "")):
        ok = got == want
        failed += not ok
        print("%s  shared out: %s" % ("pass" if ok else "FAIL", label))
        if not ok:
            print("      got %r, want %r" % (got, want))
    for name in ("whole/out", "part/out/USA"):          # a junction is removed as a directory, target untouched
        if os.path.lexists(os.path.join(tmp, name)):
            os.rmdir(os.path.join(tmp, name))

    # cache_value, which the data step reads SBSP_DATA_TOOLS and
    # SBSP_DATA_FINAL_DAT with
    with open(os.path.join(tmp, "CMakeCache.txt"), "w") as f:
        f.write("# comment\nSBSP_DATA_TOOLS:STRING=vintage\nSBSP_DATA_FINAL_DAT:FILEPATH=\n"
                "SBSP_OTHER:FILEPATH=C:/a=b/final.dat\nSBSP_DATA_TOOLS_X:STRING=no\n")
    for key, want in (("SBSP_DATA_TOOLS", "vintage"), ("SBSP_DATA_FINAL_DAT", ""),
                      ("SBSP_OTHER", "C:/a=b/final.dat"), ("SBSP_MISSING", None)):
        got = buildenv.cache_value(tmp, key)
        ok = got == want
        failed += not ok
        print("%s  cache_value %s%s" % ("pass" if ok else "FAIL", key, "" if ok else ": got %r" % (got,)))
    ok = buildenv.cache_value(os.path.join(tmp, "nowhere"), "SBSP_DATA_TOOLS") is None
    failed += not ok
    print("%s  cache_value of a tree that is not there" % ("pass" if ok else "FAIL"))

    # what the caller asked for comes back as the reason, whatever else holds
    ok = buildenv.data_left_alone("USA", "--no-data") == "--no-data"
    failed += not ok
    print("%s  data_left_alone: the caller's reason comes first" % ("pass" if ok else "FAIL"))

    # hold_lock: a byte another process holds is waited for; any other
    # error stops the build, where it used to wait for ever
    real_locking, real_sleep = buildenv.msvcrt.locking, buildenv.time.sleep
    real_stderr = sys.stderr
    calls = []

    def fake_locking(errors):
        def locking(fd, mode, nbytes):
            calls.append(mode)
            if len(calls) <= len(errors):
                raise OSError(errors[len(calls) - 1], "test")
        return locking

    buildenv.time.sleep = lambda s: None
    sys.stderr = open(os.devnull, "w")
    try:
        for label, errors, want in (
                ("free: taken at once", [], 1),
                ("held twice (EACCES), then free: waits", [buildenv.errno.EACCES] * 2, 3),
                ("held (EDEADLOCK), then free: waits", [buildenv.LOCK_HELD[1]], 2),
                ("an error that is not contention stops the build", [buildenv.errno.EINVAL], SystemExit),
                ("held, then an error: stops", [buildenv.errno.EACCES, buildenv.errno.EBADF], SystemExit)):
            del calls[:]
            buildenv.msvcrt.locking = fake_locking(errors)
            try:
                buildenv.hold_lock(os.path.join(tmp, "test.lock"), "test").close()
                got = len(calls)
            except SystemExit:
                got = SystemExit
            ok = got == want
            failed += not ok
            real_stderr.flush()
            print("%s  hold_lock: %s" % ("pass" if ok else "FAIL", label))
    finally:
        sys.stderr.close()
        sys.stderr = real_stderr
        buildenv.msvcrt.locking, buildenv.time.sleep = real_locking, real_sleep

    # and for real: a second process waits for the first to let go
    lock = os.path.join(tmp, "real.lock")
    held = buildenv.hold_lock(lock, "test")
    waiter = subprocess.Popen(
        [sys.executable, "-c",
         "import sys; sys.path.insert(0, sys.argv[1]); import buildenv; buildenv.hold_lock(sys.argv[2], 'test').close()",
         os.path.join(HERE, "..", "tools"), lock], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    said = waiter.stderr.readline().decode(errors="replace")       # its "Another ... holds" line
    still = waiter.poll() is None
    held.close()
    rc = waiter.wait(timeout=30)
    waiter.stderr.close()
    ok = "waiting" in said and still and rc == 0
    failed += not ok
    print("%s  hold_lock: a second process waits, then gets it" % ("pass" if ok else "FAIL"))
    if not ok:
        print("      said %r, still waiting %r, exit %r" % (said, still, rc))

# The repository's .vsconfig installs what the build looks for: buildenv.py
# finds Visual Studio's CMake by the component vswhere -requires, and the
# toolchain's clang-cl comes from the Clang component (PR #111 review)
VS_CLANG_COMPONENT = "Microsoft.VisualStudio.Component.VC.Llvm.Clang"
try:
    with open(os.path.join(HERE, "..", "..", ".vsconfig")) as f:
        vsconfig = json.load(f).get("components", [])
except (OSError, ValueError) as e:
    vsconfig, why = [], " (%s)" % e
else:
    why = ""
for component in (buildenv.VS_CMAKE_COMPONENT, VS_CLANG_COMPONENT):
    ok = component in vsconfig
    failed += not ok
    print("%s  .vsconfig lists %s%s" % ("pass" if ok else "FAIL", component, why))

# port\setup.cmd (port/tools/check_setup.py): its parts, on fixed inputs.
# The clang-cl minimum is the toolchain's own number, read from the file.
for label, ok in (
        ("setup: the clang-cl minimum is the toolchain's (20)", check_setup.clang_min() == 20),
        ("setup: clang-cl --version parsed",
         check_setup.clang_version("clang version 23.1.5 (https://github.com/llvm/llvm-project x)\nTarget: x86_64")
         == (23, "23.1.5")),
        ("setup: Visual Studio's clang-cl --version parsed",
         check_setup.clang_version("clang version 22.1.3\nInstalledDir: C:\\VS") == (22, "22.1.3")),
        ("setup: no version in the text is None", check_setup.clang_version("not clang") is None)):
    failed += not ok
    print("%s  %s" % ("pass" if ok else "FAIL", label))
with tempfile.TemporaryDirectory() as tmp:
    pointer, real = os.path.join(tmp, "pointer.bin"), os.path.join(tmp, "real.bin")
    with open(pointer, "wb") as f:
        f.write(b"version https://git-lfs.github.com/spec/v1\noid sha256:00\nsize 133357568\n")
    with open(real, "wb") as f:
        f.write(b"RIFF....real content")
    for label, ok in (("an LFS pointer is one", check_setup.is_lfs_pointer(pointer)),
                      ("a pulled file is not", not check_setup.is_lfs_pointer(real)),
                      ("a missing file counts as not pulled", check_setup.is_lfs_pointer(os.path.join(tmp, "gone")))):
        failed += not ok
        print("%s  setup: %s" % ("pass" if ok else "FAIL", label))


def _no_tool():
    sys.exit("no CMake 3.28 or newer.  (the rest of buildenv's message)")


saved = os.environ.pop("SBSP_CMAKE", None)
try:
    r_vs = check_setup.check_found("CMake", _no_tool, "SBSP_CMAKE")
    os.environ["SBSP_CMAKE"] = r"C:\nope\cmake.exe"
    r_env = check_setup.check_found("CMake", _no_tool, "SBSP_CMAKE")
finally:
    os.environ.pop("SBSP_CMAKE", None)
    if saved is not None:
        os.environ["SBSP_CMAKE"] = saved
for label, ok in (("a missing CMake is the Visual Studio Installer's to fix",
                   r_vs.status == check_setup.MISSING and r_vs.fixer == "vs"),
                  ("but not when SBSP_CMAKE names a file that is not there",
                   r_env.status == check_setup.MISSING and r_env.fixer == "" and "SBSP_CMAKE" in r_env.fix),
                  ("a found tool is ok", check_setup.check_found("CMake", lambda: "C:\\cmake.exe", "SBSP_CMAKE").status
                   == check_setup.OK)):
    failed += not ok
    print("%s  setup: %s" % ("pass" if ok else "FAIL", label))

# PR #112 review: each check asks what the build asks.  The folders
# check_setup.py names are the toolchain file's own literals...
with open(check_setup.TOOLCHAIN) as f:
    toolchain = f.read()
for path in [check_setup.LLVM_RELEASE, check_setup.SDK_DEFAULT] + check_setup.VS_FIXED_ROOTS:
    ok = path.replace("\\", "/") in toolchain
    failed += not ok
    print("%s  setup: clangcl-toolchain.cmake names %s too" % ("pass" if ok else "FAIL", path))


def _with_env(values, call):
    """call() with os.environ changed by `values` (None removes a name)."""
    saved = {k: os.environ.get(k) for k in values}
    try:
        for k, v in values.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v
        return call()
    finally:
        for k, v in saved.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v


def _touch(*parts):
    path = os.path.join(*parts)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb"):
        pass
    return path


# ... SBSP_CMAKE naming a real cmake.exe that is too old leaves Visual
# Studio's CMake as what is missing ...
r_old = _with_env({"SBSP_CMAKE": os.path.abspath(__file__)},
                  lambda: check_setup.check_found("CMake", _no_tool, "SBSP_CMAKE"))
ok = r_old.status == check_setup.MISSING and r_old.fixer == "vs"
failed += not ok
print("%s  setup: SBSP_CMAKE naming a file that is there leaves the fix to the Installer" % ("pass" if ok else "FAIL"))

with tempfile.TemporaryDirectory() as tmp:
    # ... the documentation's LFS images are not the build's ...
    pointer = b"version https://git-lfs.github.com/spec/v1\noid sha256:00\nsize 1\n"
    for rel, content in (("docs/assets/logo.png", pointer), ("port/tools/x64/MkData.exe", b"MZ real"),
                         ("data/CDData/Track1.Ixa", pointer)):
        with open(_touch(tmp, "lfs", rel), "wb") as f:
            f.write(content)
    got = check_setup.lfs_not_pulled(["docs/assets/logo.png", "port/tools/x64/MkData.exe", "data/CDData/Track1.Ixa"],
                                     os.path.join(tmp, "lfs"))
    ok = got == (["data/CDData/Track1.Ixa"], ["docs/assets/logo.png"])
    failed += not ok
    print("%s  setup: an unpulled docs/ image is told from an unpulled build input" % ("pass" if ok else "FAIL"))

    # ... clang-cl comes from the hinted folders, then the PATH, as find_program's ...
    on_path = _touch(tmp, "scoop", "clang-cl.exe")
    hinted = _touch(tmp, "vs", "Community", "VC", "Tools", "Llvm", "bin", "clang-cl.exe")
    saved_roots, saved_llvm = check_setup.VS_FIXED_ROOTS, check_setup.LLVM_RELEASE
    try:
        check_setup.LLVM_RELEASE = os.path.join(tmp, "no-llvm")
        check_setup.VS_FIXED_ROOTS = [os.path.join(tmp, "none", "*")]
        path_only = _with_env({"PATH": os.path.dirname(on_path)}, lambda: check_setup.find_clang([]))
        nowhere = _with_env({"PATH": os.path.join(tmp, "empty")}, lambda: check_setup.find_clang([]))
        # without vswhere, a fixed root's VC\Tools\Llvm\bin (no x64\) counts
        check_setup.VS_FIXED_ROOTS = [os.path.join(tmp, "vs", "*")]
        hint_first = _with_env({"PATH": os.path.dirname(on_path)}, lambda: check_setup.find_clang([]))
    finally:
        check_setup.VS_FIXED_ROOTS, check_setup.LLVM_RELEASE = saved_roots, saved_llvm
    for label, ok in (("a clang-cl only on the PATH is found", path_only and os.path.samefile(path_only, on_path)),
                      ("no clang-cl anywhere is None", nowhere is None),
                      ("a Visual Studio folder's comes before the PATH's", hint_first == hinted)):
        failed += not ok
        print("%s  setup: %s" % ("pass" if ok else "FAIL", label))

    # ... and the Windows SDK is the newest Lib\10.* folder, which must be
    # the complete one
    sdk = os.path.join(tmp, "Windows Kits", "10")
    sdk_env = {"WindowsSdkDir": sdk + "\\", "WindowsSDKVersion": None}
    os.makedirs(os.path.join(sdk, "Lib"))
    r_none = _with_env(sdk_env, check_setup.check_sdk)
    for lib in ("ucrt", "um"):
        os.makedirs(os.path.join(sdk, "Lib", "10.0.9999.0", lib, "x64"))
    os.makedirs(os.path.join(sdk, "Lib", "10.0.26100.0", "km", "x64"))
    r_partial = _with_env(sdk_env, check_setup.check_sdk)
    r_named = _with_env(dict(sdk_env, WindowsSDKVersion="10.0.9999.0\\"), check_setup.check_sdk)
    for lib in ("ucrt", "um"):
        os.makedirs(os.path.join(sdk, "Lib", "10.0.26100.0", lib, "x64"))
    r_whole = _with_env(sdk_env, check_setup.check_sdk)
    for label, ok in (("no SDK is the Installer's to fix", r_none.status == check_setup.MISSING and r_none.fixer == "vs"),
                      ("the newest SDK folder without ucrt and um is MISSING, whatever an older one beside it has",
                       r_partial.status == check_setup.MISSING and "10.0.26100.0" in r_partial.detail
                       and r_partial.fixer == ""),
                      ("WindowsSDKVersion names the SDK, as in a vcvars prompt",
                       r_named.status == check_setup.OK and r_named.detail == "10.0.9999.0"),
                      ("the newest SDK is 10.0.26100.0, not 10.0.9999.0",
                       r_whole.status == check_setup.OK and r_whole.detail == "10.0.26100.0")):
        failed += not ok
        print("%s  setup: %s" % ("pass" if ok else "FAIL", label))

for label, ok in (("the Installer's exit 0 is success", check_setup.installer_outcome(0) == (True, "")),
                  ("exit 3010 is success, with a restart to do", check_setup.installer_outcome(3010)[0]
                   and "restart" in check_setup.installer_outcome(3010)[1]),
                  ("exit 1602 is a cancel", not check_setup.installer_outcome(1602)[0]),
                  ("any other exit is a failure that names it", not check_setup.installer_outcome(1)[0]
                   and "exit 1" in check_setup.installer_outcome(1)[1])):
    failed += not ok
    print("%s  setup: %s" % ("pass" if ok else "FAIL", label))

# The build scripts' own setup check (buildenv.setup_check): each asks for
# what its build uses, before a tree's first configure only, and fixes nothing.
NO_CI = {"CI": None, buildenv.SETUP_CHECK_ENV: None}
scope_names = {s: [r.name for r in _with_env(NO_CI, lambda: check_setup.checks(s))[0]] for s in check_setup.SCOPES}
tools = ["CMake", "Ninja"]
compiler = ["clang-cl", "MSVC toolset", "Windows SDK", "Vulkan"]
for label, ok in (
        ("setup itself checks everything", scope_names["all"] == ["Python", "Git", "Git LFS files"] + tools + compiler),
        ("a PC build checks all but Git", scope_names["pc"] == ["Python", "Git LFS files"] + tools + compiler),
        ("a data build checks no compiler", scope_names["data"] == ["Python", "Git LFS files"] + tools),
        ("nor does a PS1 build", scope_names["psx"] == ["Python", "Git LFS files"] + tools),
        ("--no-data leaves the LFS files out",
         [r.name for r in check_setup.checks("pc", lfs=False)[0]] == ["Python"] + tools + compiler)):
    failed += not ok
    print("%s  setup check: %s" % ("pass" if ok else "FAIL", label))

with tempfile.TemporaryDirectory() as tmp:
    # a build reads neither docs/ nor the key caps' masters, and does not need git
    pointer = b"version https://git-lfs.github.com/spec/v1\noid sha256:00\nsize 1\n"
    listed = {"docs/assets/logo.png": pointer, "port/art/keycaps/+keyA.bmp": pointer,
              "Graphics/UI/+keyA.bmp": b"BM real", "data/CDData/Track1.Ixa": b"real"}
    for rel, content in listed.items():
        with open(_touch(tmp, rel), "wb") as f:
            f.write(content)
    saved_run, saved_root = check_setup.run, check_setup.ROOT
    try:
        check_setup.ROOT = tmp
        check_setup.run = lambda cmd, **kw: (0, "\n".join(listed))
        r_build, r_setup = check_setup.check_lfs_files(for_build=True), check_setup.check_lfs_files()
        with open(os.path.join(tmp, "data/CDData/Track1.Ixa"), "wb") as f:
            f.write(pointer)
        r_track = check_setup.check_lfs_files(for_build=True)
        check_setup.run = lambda cmd, **kw: (None, "")
        r_nogit, r_nogit_setup = check_setup.check_lfs_files(for_build=True), check_setup.check_lfs_files()
    finally:
        check_setup.run, check_setup.ROOT = saved_run, saved_root
    for label, ok in (("unpulled docs/ and port/art/ files do not stop a build", r_build.status == check_setup.OK),
                      ("setup still wants the key caps' masters",
                       r_setup.status == check_setup.MISSING and "port/art/keycaps/+keyA.bmp" in r_setup.detail),
                      ("an unpulled data input stops a build",
                       r_track.status == check_setup.MISSING and "Track1.Ixa" in r_track.detail),
                      ("a tree git cannot list is a warning to a build, MISSING to setup",
                       r_nogit.status == check_setup.WARN and r_nogit_setup.status == check_setup.MISSING)):
        failed += not ok
        print("%s  setup check: %s" % ("pass" if ok else "FAIL", label))

    # when it runs: a tree's first configure, unless switched off or in CI.
    # buildenv._setup_missing is stood in for throughout: this must not
    # depend on what the machine running the test has (PR #112 review - a CI
    # job's checkout has LFS pointers, and the real check would exit).
    fresh, configured = os.path.join(tmp, "fresh"), os.path.join(tmp, "configured")
    failed_once = os.path.join(tmp, "failed-once")
    _touch(configured, "CMakeCache.txt")
    _touch(configured, "build.ninja")
    _touch(failed_once, "CMakeCache.txt")
    asked = []
    saved_missing = buildenv._setup_missing

    def _run_check(trees, missing=0, stale=False, **env):
        """What setup_check did: "" (did not look), "ok", or "exit <n>"."""
        del asked[:]
        buildenv._setup_missing = lambda scope, lfs, archs, why: asked.append(scope) or missing

        def call():
            try:
                buildenv.setup_check("pc", trees, stale=stale)
            except SystemExit as e:
                return "exit %s" % e.code
            return "ok" if asked else ""
        return _with_env(dict(NO_CI, **env), call)

    try:
        buildenv._setup_missing = lambda scope, lfs, archs, why: 0
        done = _with_env(NO_CI, lambda: (buildenv.setup_check("data", [fresh]),
                                         os.environ.get(buildenv.SETUP_CHECK_ENV))[1])
        for label, ok in (
                ("a tree's first configure is checked", _run_check([fresh]) == "ok"),
                ("a configured tree is not", _run_check([configured]) == ""),
                ("one fresh tree among configured ones is", _run_check([configured, fresh]) == "ok"),
                ("a tree whose only configure failed (a cache, no build.ninja) is", _run_check([failed_once]) == "ok"),
                ("a tree about to be configured --fresh for another toolchain is",
                 _run_check([configured], stale=True) == "ok"),
                ("something missing stops the build", _run_check([fresh], missing=2) == "exit 1"),
                ("SBSP_SETUP_CHECK=OFF builds without it", _run_check([fresh], missing=2, SBSP_SETUP_CHECK="off") == ""),
                ("CI does not run it", _run_check([fresh], missing=2, CI="true") == ""),
                ("CI=false and CI=0 are not CI", _run_check([fresh], CI="false") == "ok"
                 and _run_check([fresh], CI="0") == "ok"),
                ("a script run by one that checked does not check again",
                 done == "DONE" and _run_check([fresh], missing=2, SBSP_SETUP_CHECK="DONE") == "")):
            failed += not ok
            print("%s  setup check: %s" % ("pass" if ok else "FAIL", label))
    finally:
        buildenv._setup_missing = saved_missing

    # PR #112, second review.  The LFS files a build needs: not the x64
    # converters under --vintage-tools, and a file that is not there at all
    # is not one git lfs pull brings back
    listed = {"port/tools/x64/MkData.exe": pointer, "port/tools/lznp.exe": b"MZ real",
              "Graphics/UI/+keyA.bmp": b"BM real", "data/CDData/Track1.Ixa": b"real"}
    lfs_root = os.path.join(tmp, "lfs2")
    for rel, content in listed.items():
        with open(_touch(lfs_root, rel), "wb") as f:
            f.write(content)
    saved_run, saved_root = check_setup.run, check_setup.ROOT
    try:
        check_setup.ROOT = lfs_root
        check_setup.run = lambda cmd, **kw: (0, "\n".join(listed))
        r_x64, r_vintage = check_setup.check_lfs_files(for_build=True), check_setup.check_lfs_files(True, vintage=True)
        os.remove(os.path.join(lfs_root, "data/CDData/Track1.Ixa"))
        r_absent = check_setup.check_lfs_files(True, vintage=True)
        r_both = check_setup.check_lfs_files(for_build=True)
    finally:
        check_setup.run, check_setup.ROOT = saved_run, saved_root
    for label, ok in (("an unpulled x64 converter stops a build", r_x64.status == check_setup.MISSING),
                      ("but not one whose data is built with --vintage-tools", r_vintage.status == check_setup.OK),
                      ("a deleted LFS file is 'not in the working tree', with git restore and no git lfs pull",
                       r_absent.status == check_setup.MISSING and "not in the working tree" in r_absent.detail
                       and "git restore" in r_absent.fix and r_absent.fixer == ""),
                      ("with pointers too, --fix still pulls those",
                       r_both.fixer == "lfs" and "1 more not pulled" in r_both.detail)):
        failed += not ok
        print("%s  setup check: %s" % ("pass" if ok else "FAIL", label))

    # the toolset's and the SDK's libraries for each architecture built
    msvc = os.path.join(tmp, "msvc", "14.50.1")
    os.makedirs(os.path.join(msvc, "lib", "x64"))
    kit = os.path.join(tmp, "kit")
    for lib in ("ucrt", "um"):
        os.makedirs(os.path.join(kit, "Lib", "10.0.26100.0", lib, "x64"))
    env = {"VCToolsInstallDir": msvc + "\\", "WindowsSdkDir": kit + "\\", "WindowsSDKVersion": None}
    m64, m86 = (_with_env(env, lambda a=a: check_setup.check_msvc([], a)) for a in (("x64",), ("x64", "x86")))
    s64, s86 = (_with_env(env, lambda a=a: check_setup.check_sdk(a)) for a in (("x64",), ("x64", "x86")))
    for label, ok in (("an x64 build is content with x64 libraries", m64.status == s64.status == check_setup.OK),
                      ("an x86 build wants the toolset's lib\\x86", m86.status == check_setup.MISSING
                       and "lib\\x86" in m86.detail and "lib\\x64" not in m86.detail),
                      ("and the SDK's ucrt\\x86 and um\\x86", s86.status == check_setup.MISSING
                       and "ucrt\\x86" in s86.detail and "um\\x86" in s86.detail)):
        failed += not ok
        print("%s  setup check: %s" % ("pass" if ok else "FAIL", label))

    # which install setup --fix modifies
    def _install(name, product, complete=True, vc=False):
        root = os.path.join(tmp, "installs", name)
        os.makedirs(os.path.join(root, "VC") if vc else root)
        return {"installationPath": root, "productId": "Microsoft.VisualStudio.Product." + product,
                "isComplete": complete}
    ssms, half = _install("ssms", "Ssms"), _install("half", "Community", complete=False, vc=True)
    plain, cpp = _install("plain", "Enterprise"), _install("cpp", "BuildTools", vc=True)
    for label, ok in (
            ("--fix passes over another product and an unfinished install, for the newest Visual Studio",
             check_setup.vs_fix_target([ssms, half, plain]) == plain["installationPath"]),
            ("and takes one that has C++ already before a newer one that does not",
             check_setup.vs_fix_target([ssms, plain, cpp]) == cpp["installationPath"]),
            ("with nothing it can modify, none", check_setup.vs_fix_target([ssms, half]) is None)):
        failed += not ok
        print("%s  setup: %s" % ("pass" if ok else "FAIL", label))


def _old_cmake():
    sys.exit("no CMake 3.28 or newer.  Add Visual Studio's \"C++ CMake tools for Windows\" component\n"
             "(more of buildenv's message).\n  skipped C:\\old\\cmake.exe (the PATH): version 3.20")


r_skipped = _with_env({"SBSP_CMAKE": None}, lambda: check_setup.check_found("CMake", _old_cmake, "SBSP_CMAKE"))
saved_checks = check_setup.checks
try:
    check_setup.checks = lambda *a, **kw: sys.exit("--help must not run the checks")
    usage_out, usage_err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(usage_out), contextlib.redirect_stderr(usage_err):
        help_codes = [check_setup.main([word]) for word in ("--help", "-h", "/?")]
        unknown_code = check_setup.main(["--nope"])
finally:
    check_setup.checks = saved_checks
saved_tools = buildenv.data_tools
try:
    buildenv.data_tools = lambda t: "vintage" if t == "USA" else "x64"
    lfs_kinds = (buildenv.setup_lfs([]), buildenv.setup_lfs(["USA"]), buildenv.setup_lfs(["USA", "EUR"]))
finally:
    buildenv.data_tools = saved_tools
for label, ok in (("a CMake that was found but is too old is named", r_skipped.detail ==
                   "no CMake 3.28 or newer; skipped C:\\old\\cmake.exe (the PATH): version 3.20"),
                  ("--help, -h and /? print the usage and exit 0",
                   help_codes == [0, 0, 0] and usage_out.getvalue().count("setup --fix") == 3),
                  ("an unknown argument still exits 1, its usage on stderr",
                   unknown_code == 1 and usage_err.getvalue().count("setup --fix") == 1),
                  ("no data built: no LFS check; all vintage: without the x64 converters; else all",
                   lfs_kinds == (False, "vintage", True))):
    failed += not ok
    print("%s  setup: %s" % ("pass" if ok else "FAIL", label))

# How new a clang-cl must be is the MSVC toolset's to say (PR #112): its
# standard library names the Clang it was tested with, and GitHub's runner
# got toolset 14.52 (Clang 22) beside an LLVM 20.1.8, which the fixed
# minimum of 20 let through to fail on every C++ file.
with tempfile.TemporaryDirectory() as tmp:
    def _toolset(name, line):
        with open(_touch(tmp, name, "include", "yvals_core.h"), "w") as f:
            f.write("#if __clang_major__ < 22\n%s\n#endif\n" % line)
        return os.path.join(tmp, name)
    new = _toolset("14.52.37025", '_EMIT_STL_ERROR(STL1000, "Unexpected compiler version, expected Clang 22 or newer.");')
    old = _toolset("14.40.33807", '#error STL1000: Unexpected compiler version, expected Clang 17.0.0 or newer.')
    bare = os.path.join(tmp, "14.00.0")
    os.makedirs(bare)
    llvm, vs = (r"C:\Program Files\LLVM\bin\clang-cl.exe", (20, "20.1.8")), (r"C:\VS\Llvm\x64\bin\clang-cl.exe", (22, "22.1.3"))
    odd = (r"C:\odd\clang-cl.exe", None)
    for label, ok in (
            ("a toolset's standard library says which Clang it wants", check_setup.stl_clang_min(new) == 22),
            ("in the older wording too", check_setup.stl_clang_min(old) == 17),
            ("a toolset without that header says nothing", check_setup.stl_clang_min(bare) is None),
            ("toolset 14.52 needs Clang 22", check_setup.clang_need(new)[0] == 22 and "14.52.37025" in check_setup.clang_need(new)[1]),
            ("a toolset that asks for less still needs the build's own 20", check_setup.clang_need(old)[0] == 20),
            ("and so does no toolset", check_setup.clang_need(None)[0] == 20 and check_setup.clang_need(bare)[0] == 20),
            ("the LLVM release comes first when it is new enough", check_setup.pick_clang([llvm, vs], 20) == (llvm, [])),
            ("too old for the toolset, it is passed over for Visual Studio's",
             check_setup.pick_clang([llvm, vs], 22) == (vs, [llvm])),
            ("with none new enough, none is taken", check_setup.pick_clang([llvm, vs], 23) == (None, [llvm, vs])),
            ("one whose version cannot be read is taken as it comes", check_setup.pick_clang([odd, vs], 22) == (odd, []))):
        failed += not ok
        print("%s  setup: %s" % ("pass" if ok else "FAIL", label))

r = subprocess.run([sys.executable, os.path.join(HERE, "..", "cmake", "gen_game_sources.py"), "--check"])
failed += r.returncode != 0
print("%s  game_sources.cmake matches makefile.gaz" % ("pass" if r.returncode == 0 else "FAIL"))

# The PS1 build's object list (port/tools/psx/psx_manifest.py): every list
# resolves, every source it names exists, and the generated info.mip entry
# is this configuration's.  The order itself was held to make's (all four
# configurations, link file byte-identical) when issue #98 wrote it.
root = os.path.abspath(os.path.join(HERE, "..", ".."))
for t in ("USA", "EUR"):
    for v in ("DEBUG", "FINAL"):
        try:
            asm, cpp = psx_manifest.manifest(t, v)
            info = "system/%s/%s/CD/info" % (v, t)
            missing = [s for s in asm if s != info and not os.path.isfile(os.path.join(root, "source", s + ".mip"))]
            missing += [s for s in cpp if not os.path.isfile(os.path.join(root, "source", s + ".cpp"))]
            ok = info in asm and not missing and len(set(asm + cpp)) == len(asm + cpp)
            why = "missing %s" % missing[:3] if missing else ""
        except SystemExit as e:
            ok, why, asm, cpp = False, str(e), [], []
        failed += not ok
        print("%s  psx_manifest %s %s: %d asm + %d cpp %s" % ("pass" if ok else "FAIL", t, v, len(asm), len(cpp), why))

# The data build's `datastep.py run <path dir> <work dir> -- <command>`
# (port/tools/data): the 40 MkActor steps run side by side only because
# each one's command starts in a working directory of its own, with nothing
# an earlier run left in it (PR #107 review).  The probe writes down where
# it ran, the first directory on its PATH and whether the old file was
# still there.
DATASTEP = os.path.join(HERE, "..", "tools", "data", "datastep.py")
PROBE = ("import os, sys; open(sys.argv[1], 'w').write('\\n'.join("
         "[os.getcwd(), os.environ['PATH'].split(os.pathsep)[0], str(os.path.exists('Actor.Pak'))]))")


def datastep_run(args):
    return subprocess.run([sys.executable, DATASTEP, "run"] + args,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode


def same_dir(a, b):
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


with tempfile.TemporaryDirectory() as tmp:
    path_dir = os.path.join(tmp, "path dir")
    os.mkdir(path_dir)
    for label, work, stale in (("a working directory that does not exist yet", os.path.join(tmp, "new", "Gary"), False),
                               ("one with an Actor.Pak left in it", os.path.join(tmp, "old work"), True)):
        if stale:
            os.mkdir(work)
            open(os.path.join(work, "Actor.Pak"), "w").close()
        report = os.path.join(tmp, "report.txt")
        if os.path.exists(report):
            os.remove(report)
        rc = datastep_run([path_dir, work, "--", sys.executable, "-c", PROBE, report])
        got = open(report).read().split("\n") if os.path.exists(report) else []
        ok = rc == 0 and len(got) == 3 and same_dir(got[0], work) and same_dir(got[1], path_dir) and got[2] == "False"
        failed += not ok
        print("%s  datastep run: %s" % ("pass" if ok else "FAIL", label))
        if not ok:
            print("      exit %d, the probe saw: %r" % (rc, got))
    # the form before the working directory was an argument, and a command
    # that fails
    for label, args in (("one directory, not two, is refused", [path_dir, "--", sys.executable, "-c", "pass"]),
                        ("no command is refused", [path_dir, os.path.join(tmp, "w"), "--"]),
                        ("no -- is refused", [path_dir, os.path.join(tmp, "w"), sys.executable]),
                        ("the command's failure is the step's", [path_dir, os.path.join(tmp, "w"), "--",
                                                                 sys.executable, "-c", "import sys; sys.exit(3)"])):
        rc = datastep_run(args)
        ok = rc == 1
        failed += not ok
        print("%s  datastep run: %s%s" % ("pass" if ok else "FAIL", label, "" if ok else " (exit %d)" % rc))

print("%d failed" % failed)
sys.exit(1 if failed else 0)
