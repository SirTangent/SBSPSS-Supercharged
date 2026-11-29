#!/usr/bin/env python3
"""Check this machine has what the build needs; fix what is safe to fix.
port\\setup.cmd runs this.

    setup             check each prerequisite: ok, or what to do
    setup --fix       also run `git lfs pull`, and add Visual Studio's missing
                      components from the repository's .vsconfig to the
                      newest install (the Installer asks for admin rights)
    setup --help      this

Each check asks what the build itself asks, the same way:

- Python 3.8+ (this interpreter, which port\\findpy.cmd picked);
- Git, Git LFS, and every LFS file the build reads pulled rather than a
  pointer (the documentation's images, under docs/, are a warning);
- CMake MIN_CMAKE+ and Ninja, through buildenv.find_cmake / find_ninja;
- clang-cl, in cmake/clangcl-toolchain.cmake's order (the LLVM release,
  then every Visual Studio install vswhere reports, then the PATH), and no
  older than that file's SBSP_CLANG_MIN;
- an MSVC toolset (VC/Tools/MSVC/<ver>) and a Windows 10/11 SDK, the ones
  the toolchain would take (a vcvars prompt's, else the newest), with their
  x64 libraries;
- the Vulkan loader, which a GPU driver installs.

A missing Visual Studio is not installed from here (several GB): the winget
command is printed instead.  Exit 0 when nothing required is missing, 1
otherwise.

build_pc.py, data/build_data.py and psx/build_psx.py run these checks too,
before the first configure of a tree (buildenv.setup_check): checks(scope)
with the part their build uses, and never a fix.
"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
VSCONFIG = os.path.join(ROOT, ".vsconfig")
TOOLCHAIN = os.path.join(ROOT, "port", "cmake", "clangcl-toolchain.cmake")
MIN_PYTHON = (3, 8)
LFS_POINTER = b"version https://git-lfs.github.com/spec"
# LFS files under here are the README's and the issues' images: no build,
# test or script reads them
LFS_DOCS = "docs/"
# and these are the key caps' masters, which only stretch_keycaps.py reads:
# setup wants them, a build does not
LFS_MASTERS = "port/art/"
# the rebuilt converters, which a --vintage-tools data build does not run
LFS_X64 = "port/tools/x64/"
# What a build script checks before the first configure of a tree
# (buildenv.setup_check): "pc" is everything a PC build uses, "data" and
# "psx" only what theirs do - no compiler, no SDK.  "all" is setup itself.
SCOPES = ("all", "pc", "data", "psx")

PF86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
VS_INSTALLER = os.path.join(PF86, "Microsoft Visual Studio", "Installer")
# The toolchain file names these folders outright, on C:, so they are the
# same literals here and not %ProgramFiles%, which a 32-bit Python sees as
# Program Files (x86) (PR #112 review; build_scripts_test.py holds the two
# files to each other).  The fixed roots are its fallback without vswhere.
LLVM_RELEASE = r"C:\Program Files\LLVM\bin"
VS_FIXED_ROOTS = [r"C:\Program Files\Microsoft Visual Studio\18\*",
                  r"C:\Program Files\Microsoft Visual Studio\2022\*",
                  r"C:\Program Files (x86)\Microsoft Visual Studio\2019\*"]
SDK_DEFAULT = r"C:\Program Files (x86)\Windows Kits\10"

OK, MISSING, WARN = "ok", "MISSING", "warn"


class Result:
    """One check.  `fixer` names what --fix runs for it: "lfs", "vs" (the
    Visual Studio Installer with the .vsconfig) or "" (nothing: the fix
    text says what to do by hand)."""
    def __init__(self, name, status, detail, fix="", fixer=""):
        self.name, self.status, self.detail, self.fix, self.fixer = name, status, detail, fix, fixer


VS_FIX = "import the repository's .vsconfig into Visual Studio (setup --fix does it)"


def run(cmd, **kw):
    """(exit code, stdout) of a command; (None, "") when it cannot start.
    Git and vswhere (-utf8) write UTF-8: decoded in the ANSI code page, a
    file name outside it would not name the file, or not decode at all."""
    try:
        r = subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace", timeout=120, **kw)
    except (OSError, subprocess.SubprocessError):
        return None, ""
    return r.returncode, r.stdout


def clang_min():
    """SBSP_CLANG_MIN from the toolchain file: one number for both."""
    try:
        with open(TOOLCHAIN) as f:
            m = re.search(r"set\(SBSP_CLANG_MIN (\d+)\)", f.read())
    except OSError:
        m = None
    return int(m.group(1)) if m else None


def clang_version(version_text):
    """(major, "x.y.z") from `clang-cl --version` output, or None."""
    m = re.search(r"clang version (\d+)\.(\d+)\.(\d+)", version_text)
    return (int(m.group(1)), m.group(0).split()[-1]) if m else None


def stl_clang_min(toolset):
    """The Clang an MSVC toolset's standard library asks for (yvals_core.h,
    error STL1000: "expected Clang 22 or newer"), or None."""
    try:
        with open(os.path.join(toolset, "include", "yvals_core.h"), errors="replace") as f:
            m = re.search(r"expected Clang (\d+)", f.read())
    except OSError:
        m = None
    return int(m.group(1)) if m else None


def clang_need(toolset):
    """(the oldest Clang that will do, why), as the toolchain file decides
    it: SBSP_CLANG_MIN, or what the toolset's standard library asks for
    when that is newer.  (None, "") when neither can be read."""
    floor, stl = clang_min(), stl_clang_min(toolset) if toolset else None
    if stl and stl > (floor or 0):
        return stl, "MSVC toolset %s's standard library asks for it" % os.path.basename(toolset)
    return floor, "the oldest this build is known to work with" if floor else ""


def pick_clang(found, need):
    """(the clang-cl the toolchain takes or None, the older ones it passes
    over on the way).  `found` is [(exe, clang_version's result)] in the
    toolchain's order; the first that is `need` or newer is taken, and one
    whose version cannot be read is taken as it comes."""
    old = []
    for exe, version in found:
        if version and need and version[0] < need:
            old.append((exe, version))
        else:
            return (exe, version), old
    return None, old


def version_key(name):
    """A version-numbered folder's name as numbers: 10.0.9 before 10.0.10."""
    return [int(x) for x in re.findall(r"\d+", name)]


def env_dir(name):
    """A vcvars variable naming a folder, without its trailing backslash."""
    return os.environ.get(name, "").rstrip("\\/")


def is_lfs_pointer(path):
    """Whether a file is a Git LFS pointer rather than its content."""
    try:
        with open(path, "rb") as f:
            return f.read(len(LFS_POINTER)) == LFS_POINTER
    except OSError:
        return True             # a file that is not there is not pulled either


def lfs_not_pulled(files, root=ROOT):
    """(the build's, the documentation's) LFS files that are still pointers."""
    pointers = [f for f in files if is_lfs_pointer(os.path.join(root, f))]
    return ([f for f in pointers if not f.startswith(LFS_DOCS)],
            [f for f in pointers if f.startswith(LFS_DOCS)])


def vs_installs():
    """Everything vswhere lists, newest first, as its JSON objects: every
    product of the Visual Studio Installer (SQL Server Management Studio is
    one) and installs that never finished, as the toolchain's search has them."""
    vswhere = os.path.join(VS_INSTALLER, "vswhere.exe")
    if not os.path.isfile(vswhere):
        return []
    _, out = run([vswhere, "-all", "-products", "*", "-sort", "-utf8", "-format", "json"])
    try:
        installs = json.loads(out)
    except ValueError:
        return []
    return [i for i in installs if isinstance(i, dict) and i.get("installationPath")]


def vs_roots():
    """Every Visual Studio install's folder, newest first (vswhere)."""
    return [i["installationPath"] for i in vs_installs()]


# the products a .vsconfig of C++ components can be applied to
VS_PRODUCTS = tuple("Microsoft.VisualStudio.Product." + p
                    for p in ("Community", "Professional", "Enterprise", "BuildTools"))


def vs_fix_target(installs):
    """The install setup --fix modifies, or None: the newest complete
    Visual Studio or Build Tools, one that has C++ already before one that
    does not.  Not simply the newest thing vswhere lists, which can be
    another product or a half-finished install (PR #112 review)."""
    usable = [i["installationPath"] for i in installs
              if i.get("productId") in VS_PRODUCTS and i.get("isComplete", True)]
    with_vc = [root for root in usable if os.path.isdir(os.path.join(root, "VC"))]
    return (with_vc or usable or [None])[0]


# --- the checks ---------------------------------------------------------------

def check_python():
    v = sys.version_info
    ok = v[:2] >= MIN_PYTHON
    return Result("Python", OK if ok else MISSING, "%d.%d.%d (%s)" % (v[0], v[1], v[2], sys.executable),
                  "" if ok else "install Python %d.%d or newer: winget install --id Python.Python.3.15" % MIN_PYTHON)


def check_git():
    rc, out = run(["git", "--version"])
    if rc != 0:
        return Result("Git", MISSING, "git is not on the PATH",
                      "install Git for Windows: winget install --id Git.Git (then open a new terminal)")
    git = out.strip().replace("git version ", "")
    rc, out = run(["git", "lfs", "version"])
    if rc != 0:
        return Result("Git", MISSING, "Git %s, but no Git LFS" % git,
                      "Git for Windows includes Git LFS: reinstall it, then run git lfs install")
    lfs = re.search(r"git-lfs/(\S+)", out)
    return Result("Git", OK, "Git %s, Git LFS %s" % (git, lfs.group(1) if lfs else "?"))


def some(files):
    """The first three of a list of files, and how many more."""
    return ", ".join(files[:3]) + (" and %d more" % (len(files) - 3) if len(files) > 3 else "")


def check_lfs_files(for_build=False, vintage=False):
    """`for_build`: a build script's question, not setup's.  A build does
    not run git, so a tree git cannot list is not its error, and it reads
    neither the documentation's images nor the key caps' masters - nor,
    with `vintage` (--vintage-tools), the x64 converters."""
    rc, out = run(["git", "lfs", "ls-files", "-n"], cwd=ROOT)
    if rc != 0:
        if for_build:
            return Result("Git LFS files", WARN, "not checked: git lfs could not list them")
        return Result("Git LFS files", MISSING, "could not list them (is this a clone of the repository?)",
                      "clone the repository, then run git lfs pull in it")
    files = [line.strip() for line in out.splitlines() if line.strip()]
    if for_build:
        files = [f for f in files if not f.startswith((LFS_DOCS, LFS_MASTERS) + ((LFS_X64,) if vintage else ()))]
    build = [f for f in files if not f.startswith(LFS_DOCS)]
    # A file that is not there at all (deleted, or left out of a sparse
    # checkout) is not a pointer, and git lfs pull does not bring it back
    absent = [f for f in build if not os.path.lexists(os.path.join(ROOT, f))]
    missing, docs = lfs_not_pulled([f for f in files if f not in absent], ROOT)
    if absent:
        return Result("Git LFS files", MISSING, "%d of %d not in the working tree: %s%s"
                      % (len(absent), len(build), some(absent),
                         "; %d more not pulled" % len(missing) if missing else ""),
                      "git restore -- <file> for a deleted one (a sparse checkout must include them)%s"
                      % ("; then git lfs pull" if missing else ""), "lfs" if missing else "")
    if missing:
        return Result("Git LFS files", MISSING, "%d of %d not pulled: %s" % (len(missing), len(build), some(missing)),
                      "git lfs pull (setup --fix runs it)", "lfs")
    if docs:
        # a clone that pulled only what the build's own errors name
        # (git lfs pull --include "port/tools/...") builds: not an error
        return Result("Git LFS files", WARN, "all %d the build reads are pulled; not pulled: %d documentation "
                      "image%s under %s" % (len(build), len(docs), "" if len(docs) == 1 else "s", LFS_DOCS),
                      "git lfs pull, to see them")
    return Result("Git LFS files", OK, "all %d pulled" % len(files))


def _buildenv():
    sys.path.insert(0, HERE)
    import buildenv             # noqa: E402 - Windows-only (msvcrt), imported once the platform is known
    return buildenv


def check_found(name, finder, env_var):
    """CMake or Ninja, found exactly as the build scripts find them."""
    try:
        exe = finder()
    except SystemExit as e:     # buildenv's finders exit with what to do
        # Its first sentence, and each exe it found and passed over ("skipped
        # <exe> (<where>): version 3.20"), which is what tells a CMake that
        # is too old from one that is not there
        lines = str(e).splitlines()
        detail = "; ".join([lines[0].split(".  ")[0].rstrip(".")] +
                           [line.strip() for line in lines[1:] if line.strip().startswith("skipped ")])
        named = os.environ.get(env_var)
        # The variable names a file that is not there: Visual Studio won't
        # help.  One naming a real but too old CMake is skipped like any
        # other, and Visual Studio's is then what is missing.
        if named and not os.path.isfile(named):
            return Result(name, MISSING, detail, "correct %s, or unset it to use Visual Studio's" % env_var)
        return Result(name, MISSING, detail, VS_FIX, "vs")
    return Result(name, OK, exe)


def check_cmake(buildenv):
    r = check_found("CMake", buildenv.find_cmake, "SBSP_CMAKE")
    if r.status == OK:
        v = buildenv.cmake_version(r.detail)
        r.detail = "%d.%d (%s)" % (v[0], v[1], r.detail) if v else r.detail
    return r


def clang_candidates(roots):
    """The folders the toolchain's find_program is hinted with, in its order."""
    yield LLVM_RELEASE
    for root in roots:
        yield os.path.join(root, "VC", "Tools", "Llvm", "x64", "bin")
        yield os.path.join(root, "VC", "Tools", "Llvm", "bin")
    for pattern in VS_FIXED_ROOTS[:2]:
        for root in glob.glob(pattern):
            yield os.path.join(root, "VC", "Tools", "Llvm", "x64", "bin")
            yield os.path.join(root, "VC", "Tools", "Llvm", "bin")


def clang_exes(roots):
    """Every clang-cl.exe the toolchain would consider, in its order: its
    folders, then the PATH (an LLVM installed anywhere else)."""
    exes = [os.path.join(d, "clang-cl.exe") for d in clang_candidates(roots)]
    exes = [exe for exe in exes if os.path.isfile(exe)]
    on_path = shutil.which("clang-cl")
    if on_path and not any(os.path.samefile(on_path, exe) for exe in exes):
        exes.append(on_path)
    return exes


def find_clang(roots):
    """The first of clang_exes, or None."""
    return (clang_exes(roots) or [None])[0]


def msvc_toolset(roots):
    """The toolset the toolchain takes, or None: a vcvars prompt's, else
    the newest in any Visual Studio install."""
    named = env_dir("VCToolsInstallDir")
    if named:
        return named
    dirs = []
    for root in roots + [r for p in VS_FIXED_ROOTS for r in glob.glob(p)]:
        dirs += [d for d in glob.glob(os.path.join(root, "VC", "Tools", "MSVC", "*")) if os.path.isdir(d)]
    return max(dirs, key=lambda d: version_key(os.path.basename(d))) if dirs else None


def check_clang(roots):
    """The clang-cl the toolchain takes: the first, in its order, that is
    new enough for the MSVC toolset in use (clang_need)."""
    exes = clang_exes(roots)
    if not exes:
        return Result("clang-cl", MISSING, "not found in the LLVM release, any Visual Studio install or the PATH "
                      "(an LLVM that only -DLLVM_ROOT names is not seen here)",
                      VS_FIX + ", or winget install --id LLVM.LLVM", "vs")
    need, why = clang_need(msvc_toolset(roots))
    picked, old = pick_clang([(exe, clang_version(run([exe, "--version"])[1])) for exe in exes], need)
    passed = ", ".join("%s (Clang %s)" % (os.path.dirname(exe), version[1]) for exe, version in old)
    if not picked:
        # Visual Studio's own Clang is the one made for its toolset: when
        # none of those found is Visual Studio's, adding it is the fix
        from_vs = any("Microsoft Visual Studio" in exe for exe, _ in old)
        return Result("clang-cl", MISSING, "none is new enough: Clang %d or newer is needed (%s); found %s"
                      % (need, why, passed),
                      "update LLVM (winget upgrade --id LLVM.LLVM)" +
                      (", or update Visual Studio" if from_vs else ", or " + VS_FIX), "" if from_vs else "vs")
    exe, version = picked
    if version is None:
        return Result("clang-cl", WARN, "%s (version not recognised)" % exe)
    return Result("clang-cl", OK, "%s (%s)%s" % (version[1], os.path.dirname(exe),
                                                 "; passed over, Clang %d or newer being needed (%s): %s"
                                                 % (need, why, passed) if old else ""))


def check_msvc(roots, archs=("x64",)):
    """The toolset the toolchain takes (msvc_toolset) - and its libraries
    for each of `archs` (x64; x86 too for the x86-* presets), the
    toolchain's lib/${SBSP_ARCH}."""
    newest = msvc_toolset(roots)
    if not newest:
        return Result("MSVC toolset", MISSING, "no VC/Tools/MSVC/<version> in any Visual Studio install",
                      VS_FIX, "vs")
    lacking = ["lib\\" + a for a in archs if not os.path.isdir(os.path.join(newest, "lib", a))]
    if lacking:
        return Result("MSVC toolset", MISSING, "%s has no %s" % (newest, " or ".join(lacking)), VS_FIX, "vs")
    return Result("MSVC toolset", OK, "%s (%s)" % (os.path.basename(newest), os.path.dirname(newest)))


def check_sdk(archs=("x64",)):
    """The SDK the toolchain takes: a vcvars prompt's (WindowsSdkDir,
    WindowsSDKVersion), else the newest Lib/10.* under the default root -
    whatever that folder holds, so it is the one that must have the
    libraries for each of `archs` (an older complete SDK beside it is not
    used)."""
    root = env_dir("WindowsSdkDir") or SDK_DEFAULT
    version = env_dir("WindowsSDKVersion")
    if not version:
        found = [os.path.basename(d) for d in glob.glob(os.path.join(root, "Lib", "10.*")) if os.path.isdir(d)]
        if not found:
            return Result("Windows SDK", MISSING, "no Windows 10/11 SDK under %s" % os.path.join(root, "Lib"),
                          VS_FIX, "vs")
        version = max(found, key=version_key)
    lib = os.path.join(root, "Lib", version)
    lacking = [d + "\\" + a for a in archs for d in ("ucrt", "um") if not os.path.isdir(os.path.join(lib, d, a))]
    if lacking:
        return Result("Windows SDK", MISSING, "%s is the one the build takes, and has no %s libraries"
                      % (lib, " or ".join(lacking)),
                      "finish that SDK's install (Visual Studio Installer > Modify), or set WindowsSDKVersion "
                      "to a complete one's")
    return Result("Windows SDK", OK, version)


def check_vulkan():
    loader = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "vulkan-1.dll")
    if os.path.isfile(loader):
        return Result("Vulkan", OK, "loader present (from the GPU driver)")
    return Result("Vulkan", WARN, "no vulkan-1.dll: the game builds, but cannot open its window",
                  "install or update the GPU driver")


# --- fixes --------------------------------------------------------------------

def fix_lfs():
    print("\n> git lfs pull", flush=True)
    rc = subprocess.run(["git", "lfs", "pull"], cwd=ROOT).returncode
    if rc != 0:
        print("git lfs pull failed (exit %d): what it could not fetch is still a pointer." % rc)
    return rc == 0


# The Installer's exit codes that are not plain failures (Microsoft's "Use
# command-line parameters to install Visual Studio", Error codes)
INSTALLER_EXITS = {
    0: (True, ""),
    3010: (True, "The Installer is done; restart Windows before building."),
    1602: (False, "The Installer was cancelled."),
    5004: (False, "The Installer was cancelled."),
    1618: (False, "Another installation is running: let it finish, then run setup --fix again."),
    1003: (False, "Visual Studio is in use: close it, then run setup --fix again."),
}


def installer_outcome(rc):
    """(whether the Installer succeeded, what to tell the user or "")."""
    return INSTALLER_EXITS.get(rc, (False, "The Visual Studio Installer failed (exit %s): its logs are "
                                           "%%TEMP%%\\dd_*.log." % rc))


def fix_visual_studio(installs):
    """Add the .vsconfig's components to vs_fix_target(installs)."""
    target = vs_fix_target(installs)
    if not target:
        print("\n%s. From the repository root, in PowerShell:\n"
              "  winget install --id Microsoft.VisualStudio.Community "
              "--override \"--config `\"$PWD\\.vsconfig`\" --passive --wait\"\n"
              "(Microsoft.VisualStudio.BuildTools for Build Tools), then run setup again."
              % ("None of the installs the Visual Studio Installer lists is a complete Visual Studio or Build Tools"
                 if installs else "No Visual Studio is installed"))
        return False
    setup = os.path.join(VS_INSTALLER, "setup.exe")
    # no --wait: only the bootstrapper (vs_community.exe...) takes it, not
    # the Installer's setup.exe
    cmd = [setup, "modify", "--installPath", target, "--config", VSCONFIG, "--passive", "--norestart"]
    print("\n> Visual Studio Installer: adding the .vsconfig's missing components to %s\n"
          "  (close Visual Studio first; approve the admin prompt; this can take a while)" % target, flush=True)
    try:
        rc = subprocess.run(cmd).returncode
    except OSError as e:
        print("The Visual Studio Installer did not start: %s" % e)
        return False
    ok, say = installer_outcome(rc)
    if say:
        print(say)
    return ok


def checks(scope="all", lfs=True, archs=("x64",)):
    """(the results, vswhere's installs).  `scope` is one of SCOPES.  `lfs`
    is which LFS files a build needs: True, "vintage" (not the x64
    converters: its data is built with --vintage-tools) or False (none: it
    was told to leave the data as it is).  `archs` are the architectures
    built, for the toolset's and the SDK's libraries."""
    results = [check_python()]
    if scope == "all":
        git = check_git()
        # without Git LFS there is nothing to list: one cause, one MISSING line
        results += [git, check_lfs_files() if git.status == OK else
                    Result("Git LFS files", WARN, "not checked: it needs Git and Git LFS (above)")]
    elif lfs:
        results.append(check_lfs_files(for_build=True, vintage=lfs == "vintage"))
    if sys.platform != "win32":
        results.append(Result("Platform", MISSING, "%s: the build runs on Windows only, for now" % sys.platform))
        return results, []
    buildenv = _buildenv()
    installs = vs_installs()
    roots = [i["installationPath"] for i in installs]
    results += [check_cmake(buildenv), check_found("Ninja", buildenv.find_ninja, "SBSP_NINJA")]
    if scope in ("all", "pc"):
        results += [check_clang(roots), check_msvc(roots, archs), check_sdk(archs), check_vulkan()]
    return results, installs


def report(results):
    print("SBSPSS setup check: %s" % ROOT)
    width = max(len(r.name) for r in results)
    for r in results:
        print("  [%-7s] %-*s  %s" % (r.status, width, r.name, r.detail))
        if r.fix and r.status != OK:
            print("  %s  %*s  -> %s" % (" " * 9, width, "", r.fix))
    return [r for r in results if r.status == MISSING]


def main(argv):
    fix = "--fix" in argv
    if [a for a in argv if a.lower() in ("--help", "-h", "/?")]:
        print(__doc__.split("\n\n")[1])
        return 0
    if [a for a in argv if a != "--fix"]:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 1
    results, installs = checks()
    missing = report(results)
    fixers = {r.fixer for r in missing}
    if fix and fixers - {""}:
        installer_ok = False
        if "lfs" in fixers:
            fix_lfs()
        if "vs" in fixers:
            installer_ok = fix_visual_studio(installs)
        print()
        results, installs = checks()
        missing = report(results)
        if installer_ok and any(r.fixer == "vs" for r in missing):
            # The Installer said it was done.  Whether its setup.exe always
            # waits for the elevated install it starts is not documented.
            print("\nThe Visual Studio Installer returned, but not everything it adds is here yet. If its window\n"
                  "is still open, let it finish, then run port\\setup.cmd again.")
    if missing:
        print("\n%d missing.%s" % (len(missing), "" if fix else " port\\setup.cmd --fix fixes what it can."))
        return 1
    print("\nAll set: port\\build-pc.cmd debug")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
