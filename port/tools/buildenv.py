"""Where the port's build scripts find CMake and Ninja (issue #98).

build_pc.py and data/build_data.py import this.  Nothing here names
C:\\msys64: each tool comes from, in order,
  1. an SBSP_CMAKE / SBSP_NINJA environment variable (the exe's path);
  2. the PATH (a Visual Studio developer prompt puts both there, and so does
     a GitHub runner);
  3. Visual Studio's "C++ CMake tools for Windows" component, newest
     install first, found through vswhere.exe.  It ships cmake.exe, ctest.exe
     and ninja.exe beside the MSVC tools the clang-cl toolchain uses.
A CMake older than MIN_CMAKE is skipped (the presets are schema 8, which
needs 3.28; Visual Studio 2019's bundled CMake is 3.20).

Also here, because the three scripts share them: the setup check each runs
before a tree's first configure (setup_check: check_setup.py's checks,
nothing fixed) and after a configure that failed (setup_diagnose); the data step that
build_pc.py and psx/build_psx.py run ahead of their own build (no_data,
data_left_alone, data_tools, build_data), cache_value, and the lock that makes a second build of one
tree wait for the first (hold_lock).
"""
import errno
import msvcrt
import os
import re
import shutil
import stat
import subprocess
import sys
import time

MIN_CMAKE = (3, 28)

PORT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(PORT)
NO_DATA_ARG = "--no-data"
NO_DATA_ENV = "SBSP_NO_DATA"
# what SBSP_NO_DATA may hold and still mean "build the data": the false
# spellings SBSP_PLAYTHROUGH takes (build_pc.CMAKE_FALSE)
ENV_FALSE = ("", "0", "OFF", "NO", "FALSE", "N")
# msvcrt.locking's errors when another process holds the byte
LOCK_HELD = (errno.EACCES, getattr(errno, "EDEADLOCK", errno.EDEADLK))

VSWHERE = os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                       "Microsoft Visual Studio", "Installer", "vswhere.exe")
VS_CMAKE_COMPONENT = "Microsoft.VisualStudio.Component.VC.CMake.Project"
VS_CMAKE_DIR = os.path.join("Common7", "IDE", "CommonExtensions", "Microsoft", "CMake")


def vs_installs():
    """Visual Studio installs with the CMake component, newest first."""
    if not os.path.isfile(VSWHERE):
        return []
    r = subprocess.run([VSWHERE, "-all", "-products", "*", "-sort", "-requires", VS_CMAKE_COMPONENT,
                        "-property", "installationPath"], capture_output=True, text=True)
    return [line.strip() for line in r.stdout.splitlines() if line.strip()]


def cmake_version(exe):
    """(major, minor) of a cmake.exe, or None if it doesn't run."""
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"cmake version (\d+)\.(\d+)", out)
    return (int(m.group(1)), int(m.group(2))) if m else None


def _candidates(name, env_var, vs_subdir):
    if os.environ.get(env_var):
        # an explicit choice that isn't there is an error, not a fall-through
        # to whatever the PATH has (PR #100 review)
        if not os.path.isfile(os.environ[env_var]):
            sys.exit("%s=%s: no such file" % (env_var, os.environ[env_var]))
        yield os.environ[env_var], env_var
    exe = shutil.which(name)
    if exe:
        yield exe, "the PATH"
    for inst in vs_installs():
        yield os.path.join(inst, VS_CMAKE_DIR, vs_subdir, name + ".exe"), inst


def find_cmake():
    """cmake.exe, MIN_CMAKE or newer.  ctest.exe sits beside it."""
    tried = []
    for exe, where in _candidates("cmake", "SBSP_CMAKE", os.path.join("CMake", "bin")):
        if not os.path.isfile(exe):
            continue
        v = cmake_version(exe)
        if v and v >= MIN_CMAKE:
            return exe
        tried.append("%s (%s): %s" % (exe, where, "version %d.%d" % v if v else "doesn't run"))
    sys.exit("no CMake %d.%d or newer.  Add Visual Studio's \"C++ CMake tools for Windows\" component\n"
             "(Visual Studio Installer > More > Import configuration, with the repository's .vsconfig); if it\n"
             "is there but too old (listed below), update Visual Studio: 2022 brings CMake 3.28 from 17.9.\n"
             "Or put a CMake on the PATH, or set SBSP_CMAKE to a cmake.exe.  port\\setup.cmd checks every\n"
             "prerequisite.%s"
             % (MIN_CMAKE + ("".join("\n  skipped " + t for t in tried),)))


def find_ninja():
    for exe, _ in _candidates("ninja", "SBSP_NINJA", "Ninja"):
        if os.path.isfile(exe):
            return exe
    sys.exit("no Ninja.  Add Visual Studio's \"C++ CMake tools for Windows\" component (the repository's\n"
             ".vsconfig lists it), put a ninja.exe on the PATH, or set SBSP_NINJA to one.  port\\setup.cmd\n"
             "checks every prerequisite.")


SETUP_CHECK_ENV = "SBSP_SETUP_CHECK"


def setup_check_off():
    """Whether the build scripts' setup check is off: SBSP_SETUP_CHECK is a
    false word, a script up the process tree has run it already ("DONE"),
    or this is CI, whose runner image is what it is."""
    value = os.environ.get(SETUP_CHECK_ENV, "").strip().upper()
    # CI=false or CI=0, which some shells export, is not CI
    in_ci = os.environ.get("CI", "").strip().upper() not in ENV_FALSE
    return value in ("0", "OFF", "NO", "FALSE", "N", "DONE") or in_ci


def configured(tree):
    """Whether a tree's last configure succeeded.  CMake writes
    CMakeCache.txt for one that failed too; build.ninja only once it
    generates."""
    return all(os.path.isfile(os.path.join(tree, f)) for f in ("CMakeCache.txt", "build.ninja"))


def setup_lfs(territories):
    """Which LFS files a build needs, for setup_check's `lfs`: `territories`
    are those whose data it builds first.  False for none, "vintage" when
    every one's data tree is configured with --vintage-tools (which does
    not run port/tools/x64), else True."""
    if not territories:
        return False
    return "vintage" if all(data_tools(t) == "vintage" for t in territories) else True


def _setup_missing(scope, lfs, archs, why):
    """Run check_setup.py's checks for `scope` and print its report when
    something is missing.  Returns the number missing.  Nothing is fixed
    from a build: that is port\\setup.cmd --fix, asked for by name."""
    import check_setup          # here: check_setup imports this module
    results, _ = check_setup.checks(scope, lfs, archs)
    missing = [r for r in results if r.status == check_setup.MISSING]
    if missing:
        print("=== setup check (%s) ===" % why, flush=True)
        check_setup.report(results)
        print("\n%d missing: nothing was built. port\\setup.cmd checks again, and port\\setup.cmd --fix fixes "
              "what it can.\n(%s=OFF builds without this check.)" % (len(missing), SETUP_CHECK_ENV), flush=True)
    return len(missing)


def setup_check(scope, trees, lfs=True, archs=("x64",), stale=False):
    """Before the first configure of any of `trees`: everything the build
    needs, checked at once, where the build's own errors name one missing
    thing at a time.  A tree whose configure has succeeded (configured)
    has shown the machine can build it, so its later builds do not pay for
    this; `stale` says one of them is about to be configured afresh for
    another toolchain, which that configure never showed."""
    if setup_check_off() or (not stale and all(configured(t) for t in trees)):
        return
    if _setup_missing(scope, lfs, archs, "the first build of this tree"):
        sys.exit(1)
    print("=== setup check (the first build of this tree): ok ===", flush=True)
    os.environ[SETUP_CHECK_ENV] = "DONE"       # for the scripts this one runs


def setup_diagnose(scope, lfs=True, archs=("x64",)):
    """After a configure that failed: the whole list, if the machine is
    why.  Says nothing when the setup check passed earlier in this run, or
    finds nothing missing - the failure is then CMake's own to explain."""
    if not setup_check_off():
        _setup_missing(scope, lfs, archs, "the configure failed")


def ctest_for(cmake):
    return os.path.join(os.path.dirname(cmake), "ctest.exe")


def hold_lock(path, what):
    """Take the lock file `path`, waiting while another process holds it.
    Ninja has no lock of its own: two builds of one tree would write the
    same files.  Returns the open file; the lock lasts until it is closed
    or the process exits."""
    f = open(path, "a+")
    waiting = False
    while True:
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            return f
        except OSError as e:
            # EACCES (EDEADLOCK from some CRTs) is "another process has it".
            # Anything else is a volume that cannot lock, which waiting
            # would never cure (PR #108 review)
            if e.errno not in LOCK_HELD:
                f.close()
                sys.exit("cannot lock %s: %s" % (path, e))
        if not waiting:
            print("Another %s holds %s - waiting for it to finish..." % (what, path), file=sys.stderr, flush=True)
            waiting = True
        time.sleep(1)


def cache_value(tree, key):
    """A CMakeCache.txt entry's value (any type), or None."""
    try:
        with open(os.path.join(tree, "CMakeCache.txt"), errors="replace") as f:
            for line in f:
                if line.startswith(key + ":"):
                    return line.split("=", 1)[1].strip()
    except OSError:
        pass
    return None


def no_data(argv):
    """(argv without --no-data, why the data step is skipped or "").  The PC
    and PS1 builds build their territory's data first; --no-data, or
    SBSP_NO_DATA in the environment, leaves out/<T> as it is.  The variable
    is off when empty or one of ENV_FALSE (0, OFF, NO, FALSE, N in any
    case), on otherwise.  It is for a caller that cannot pass the argument:
    psx_identity.py also drives a base revision's build_psx.py, which may
    not know it."""
    rest = [a for a in argv if a != NO_DATA_ARG]
    if len(rest) != len(argv):
        return rest, NO_DATA_ARG
    value = os.environ.get(NO_DATA_ENV, "")
    if value.strip().upper() not in ENV_FALSE:
        return rest, "%s=%s in the environment" % (NO_DATA_ENV, value)
    return rest, ""


def is_link(path):
    """Whether `path` itself is a junction or a symbolic link."""
    try:
        return bool(os.lstat(path).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    except OSError:
        return False


def shared_out(repo, territory):
    """The part of <repo>/out/<T> that is a link to somewhere else, or "".
    A worktree whose out\\ is a junction to another checkout's reads that
    checkout's data; a data build here would write this branch's over it,
    under a lock (port/build/data-<t>.lock) the other checkout does not
    take."""
    for rel in ("out", os.path.join("out", territory.upper())):
        if is_link(os.path.join(repo, rel)):
            return rel
    return ""


def data_left_alone(territory, asked=""):
    """Why a PC or PS1 build does not build the territory's data first, or
    "" when it does: it was asked not to (`asked`, from no_data), out/<T>
    is another checkout's (shared_out), or the data tree is configured with
    the test-only final.dat override, which build_data.py clears - the
    build would quietly go back to lang.py's strings (PR #108 review)."""
    if asked:
        return asked
    link = shared_out(REPO, territory)
    if link:
        return "%s is a link to another directory, whose data this would replace" % link
    if cache_value(data_tree(territory), "SBSP_DATA_FINAL_DAT"):
        return "port/build/data-%s is configured with SBSP_DATA_FINAL_DAT" % territory.lower()
    return ""


def data_tree(territory):
    return os.path.join(PORT, "build", "data-" + territory.lower())


def data_tools(territory):
    """The converter set the territory's data tree was last configured with,
    "x64" or "vintage" ("x64" for a tree that does not exist yet)."""
    return cache_value(data_tree(territory), "SBSP_DATA_TOOLS") or "x64"


def build_data(territory):
    """Run the territory's data build (data/build_data.py) under this Python
    and return its exit code.  Up to date, it is a configure and a Ninja
    run that finds nothing to do.  It keeps the converters the tree was
    built with: data built with --vintage-tools is not rebuilt with the x64
    ones because a PC build came after it."""
    cmd = [sys.executable, "-I", os.path.join(PORT, "tools", "data", "build_data.py"), territory.lower()]
    if data_tools(territory) == "vintage":
        cmd.append("--vintage-tools")
    return subprocess.run(cmd).returncode
