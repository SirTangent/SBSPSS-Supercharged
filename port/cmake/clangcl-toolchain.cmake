# clang-cl toolchain for the SBSPSS Win11 port (M8 PR 4): LLVM's MSVC-compatible
# driver, linked by lld-link against the MSVC CRT and Windows SDK.
#
# SBSP_ARCH picks the target: x64 (default, x86_64-pc-windows-msvc - the
# shipping exe since issue #39) or x86 (i686-pc-windows-msvc, the x86-*
# presets parity64 compares with).  The on-disc formats embed 4-byte pointers
# (tools/Data/include/dstructs.h); the x64 game build reads them through a
# 4-byte pointer type instead of widening them (SBSP_PC64, conv_pc.md).
#
# Needs: clang-cl / lld-link / llvm-rc, Clang 20 or newer and as new as the
# MSVC toolset's standard library asks for ("The compiler", below) - the "C++ Clang
# tools for Windows" component of Visual Studio 2022/2026 (the repository's
# .vsconfig lists it), or the official LLVM release at C:\Program Files\LLVM,
# which wins when both are there (CI builds with it) - and Visual Studio's
# MSVC x64/x86 build tools + a Windows 10/11 SDK.  Visual Studio is found
# through vswhere, whatever its edition and folder.  CMake and Ninja come from the
# PATH, or from Visual Studio's CMake component through port\build-pc.cmd
# (port/tools/buildenv.py).
#
# The MSVC toolset and Windows SDK are always named explicitly to clang-cl
# (/vctoolsdir, /winsdkdir, /winsdkversion) and to lld-link (/libpath), so
# the configured tree builds the same from any shell - a plain PowerShell,
# Git Bash, or a "Native Tools" (vcvars) prompt of either
# architecture.  Inside such a prompt its toolset and SDK are the ones
# named; outside one, the newest found under the default install roots.
# Override with -DSBSP_VCTOOLSDIR=... / -DSBSP_WINSDKDIR=... /
# -DSBSP_WINSDKVER=... (and -DLLVM_ROOT=... for the compiler).

set(CMAKE_SYSTEM_NAME Windows)

set(SBSP_ARCH "x64" CACHE STRING "Target architecture: x64 (x86_64) or x86 (i686)")
# this file is re-read inside every try_compile project, which otherwise would
# not see the cache and would probe the compiler as x86
list(APPEND CMAKE_TRY_COMPILE_PLATFORM_VARIABLES SBSP_ARCH)
if(SBSP_ARCH STREQUAL "x86")
    set(CMAKE_SYSTEM_PROCESSOR x86)
    set(_sbsp_triple i686-pc-windows-msvc)
elseif(SBSP_ARCH STREQUAL "x64")
    set(CMAKE_SYSTEM_PROCESSOR AMD64)
    set(_sbsp_triple x86_64-pc-windows-msvc)
else()
    message(FATAL_ERROR "SBSP_ARCH must be x86 or x64, not '${SBSP_ARCH}'")
endif()

set(LLVM_ROOT "" CACHE PATH "LLVM install with clang-cl.exe/lld-link.exe (default: C:/Program Files/LLVM, else the VS-bundled copy)")

# The oldest clang-cl known to build and pass the tests: 20.1.8, which was
# GitHub's windows-latest LLVM (CI).  22.1.3 (Visual Studio 2026's) and
# 23.1.5 (the LLVM release) pass too.  This is the floor: the MSVC toolset
# in use can ask for a newer one (below, "The compiler").
set(SBSP_CLANG_MIN 20)

get_property(_sbsp_in_tc GLOBAL PROPERTY IN_TRY_COMPILE)

# Every Visual Studio install, newest first, from vswhere, which the
# Installer always puts in the same place: Build Tools installs under
# Program Files (x86), and any edition can be on another drive (PR #111
# review).  The fixed roots after it are the fallback without vswhere.
set(_sbsp_pf86_name "ProgramFiles(x86)")
set(_sbsp_pf86 "$ENV{${_sbsp_pf86_name}}")
if(NOT _sbsp_pf86)
    set(_sbsp_pf86 "C:/Program Files (x86)")
endif()
file(TO_CMAKE_PATH "${_sbsp_pf86}" _sbsp_pf86)
set(_sbsp_vs_roots "")
if(EXISTS "${_sbsp_pf86}/Microsoft Visual Studio/Installer/vswhere.exe")
    execute_process(COMMAND "${_sbsp_pf86}/Microsoft Visual Studio/Installer/vswhere.exe"
                            -all -products * -sort -property installationPath
                    OUTPUT_VARIABLE _sbsp_vswhere_out ERROR_QUIET OUTPUT_STRIP_TRAILING_WHITESPACE)
    string(REPLACE "\r" "" _sbsp_vswhere_out "${_sbsp_vswhere_out}")
    string(REPLACE "\n" ";" _sbsp_vswhere_out "${_sbsp_vswhere_out}")
    foreach(_root IN LISTS _sbsp_vswhere_out)
        if(_root)
            file(TO_CMAKE_PATH "${_root}" _root)
            list(APPEND _sbsp_vs_roots "${_root}")
        endif()
    endforeach()
endif()

set(_sbsp_vs_llvm "")
foreach(_root IN LISTS _sbsp_vs_roots)
    list(APPEND _sbsp_vs_llvm "${_root}/VC/Tools/Llvm/x64/bin" "${_root}/VC/Tools/Llvm/bin")
endforeach()
file(GLOB _sbsp_vs_llvm_fixed LIST_DIRECTORIES true
    "C:/Program Files/Microsoft Visual Studio/18/*/VC/Tools/Llvm/x64/bin"
    "C:/Program Files/Microsoft Visual Studio/18/*/VC/Tools/Llvm/bin"
    "C:/Program Files/Microsoft Visual Studio/2022/*/VC/Tools/Llvm/x64/bin"
    "C:/Program Files/Microsoft Visual Studio/2022/*/VC/Tools/Llvm/bin")
list(APPEND _sbsp_vs_llvm ${_sbsp_vs_llvm_fixed})
# (the compiler is chosen below, once the MSVC toolset is known: how new a
# Clang is needed is the toolset's to say)

# ---------------------------------------------------------------------------
# MSVC headers/libs, named explicitly on every configure
# ---------------------------------------------------------------------------
# The paths go into the _INIT variables whether or not this is a vcvars
# prompt.  _INIT only seeds the cache on the FIRST configure, so flags that
# depended on the prompt would freeze whichever shell configured first into
# the tree: configure from a Native Tools prompt (INCLUDE/LIB set, no flags
# written), build from a plain PowerShell, and clang-cl cannot find stdio.h
# (issue #41).  With /vctoolsdir given, clang-cl ignores %INCLUDE%, so the
# flags alone decide what is used, in any shell.
#
# Each path: a -D value > the vcvars environment (VCToolsInstallDir,
# WindowsSdkDir, WindowsSDKVersion - which end in a backslash) > the newest
# under the default install roots.
#
# A Native Tools prompt of the other architecture is harmless: its toolset
# and SDK directories are shared by both architectures, and its LIB (the
# other architecture's import libraries) is only searched after the explicit
# /libpath dirs below, which lld-link tries first.
if(NOT _sbsp_in_tc AND DEFINED ENV{VSCMD_ARG_TGT_ARCH} AND NOT "$ENV{VSCMD_ARG_TGT_ARCH}" STREQUAL "${SBSP_ARCH}")
    message(WARNING "This is a $ENV{VSCMD_ARG_TGT_ARCH} Native Tools prompt but SBSP_ARCH=${SBSP_ARCH}: the prompt's architecture is ignored - its toolset and SDK are used with their ${SBSP_ARCH} libraries, named by /libpath ahead of its LIB")
endif()

set(_sbsp_vc_from "-D")
if(NOT SBSP_VCTOOLSDIR AND DEFINED ENV{VCToolsInstallDir})
    file(TO_CMAKE_PATH "$ENV{VCToolsInstallDir}" SBSP_VCTOOLSDIR)
    string(REGEX REPLACE "/+$" "" SBSP_VCTOOLSDIR "${SBSP_VCTOOLSDIR}")
    set(_sbsp_vc_from "vcvars")
endif()
if(NOT SBSP_VCTOOLSDIR)
    # every install vswhere reported, then the fixed roots
    set(_sbsp_vc_globs "")
    foreach(_root IN LISTS _sbsp_vs_roots)
        list(APPEND _sbsp_vc_globs "${_root}/VC/Tools/MSVC/*")
    endforeach()
    list(APPEND _sbsp_vc_globs
        "C:/Program Files/Microsoft Visual Studio/18/*/VC/Tools/MSVC/*"
        "C:/Program Files/Microsoft Visual Studio/2022/*/VC/Tools/MSVC/*"
        "C:/Program Files (x86)/Microsoft Visual Studio/2019/*/VC/Tools/MSVC/*")
    file(GLOB _sbsp_vc LIST_DIRECTORIES true ${_sbsp_vc_globs})
    list(REMOVE_DUPLICATES _sbsp_vc)
    list(LENGTH _sbsp_vc _n)
    if(_n EQUAL 0)
        message(FATAL_ERROR "No MSVC toolset found in any Visual Studio install (VC/Tools/MSVC/<ver>): add the 'MSVC C++ x64/x86 build tools' component (the repository's .vsconfig lists it) or set SBSP_VCTOOLSDIR")
    endif()
    # newest toolset version across every VS install (sorting the full
    # path would rank ".../2022/..." above ".../18/..." = VS 2026)
    set(_sbsp_vc_keyed "")
    foreach(_dir IN LISTS _sbsp_vc)
        get_filename_component(_ver "${_dir}" NAME)
        list(APPEND _sbsp_vc_keyed "${_ver}=${_dir}")
    endforeach()
    list(SORT _sbsp_vc_keyed COMPARE NATURAL)
    list(GET _sbsp_vc_keyed -1 _sbsp_vc_top)
    string(REGEX REPLACE "^[^=]*=" "" SBSP_VCTOOLSDIR "${_sbsp_vc_top}")
    set(_sbsp_vc_from "newest installed")
endif()

# ---------------------------------------------------------------------------
# The compiler: the first clang-cl that is new enough for that toolset
# ---------------------------------------------------------------------------
# MSVC's standard library refuses a Clang older than the one it was tested
# with (yvals_core.h, error STL1000): toolset 14.51's asks for Clang 20,
# 14.52's for Clang 22.  So the minimum is the toolset's own, read from its
# header, and never below SBSP_CLANG_MIN.  A fixed 20 stopped being enough
# when GitHub's runner got MSVC 14.52 beside its LLVM 20.1.8 (PR #112): the
# LLVM release was taken, as the first found, and every C++ file stopped on
# STL1000 - with Visual Studio's own Clang 22 installed beside it.
#
# The order is what it was - LLVM_ROOT, the LLVM release, Visual Studio's,
# the PATH - and the first that is new enough is taken.  An older one ahead
# of it is passed over, with a line saying so; an LLVM_ROOT that is too old
# is an error, because it was asked for by name.  port/tools/check_setup.py
# (clang_need, pick_clang) asks the same question the same way.
set(_sbsp_clang_need ${SBSP_CLANG_MIN})
set(_sbsp_clang_why "the oldest this build is known to work with")
get_filename_component(_sbsp_vc_ver "${SBSP_VCTOOLSDIR}" NAME)
if(EXISTS "${SBSP_VCTOOLSDIR}/include/yvals_core.h")
    file(STRINGS "${SBSP_VCTOOLSDIR}/include/yvals_core.h" _sbsp_stl REGEX "expected Clang [0-9]+")
    if("${_sbsp_stl}" MATCHES "expected Clang ([0-9]+)")
        if(CMAKE_MATCH_1 GREATER _sbsp_clang_need)
            set(_sbsp_clang_need ${CMAKE_MATCH_1})
            set(_sbsp_clang_why "MSVC toolset ${_sbsp_vc_ver}'s standard library asks for it")
        endif()
    endif()
endif()

set(_sbsp_clang_note "")
if(NOT _sbsp_in_tc)
    if(SBSP_CLANG_CL)
        # this tree's earlier choice (or a -DSBSP_CLANG_CL): held to the
        # toolset there is now, which may be newer than the one it was made for
        set(_sbsp_clang_cands "${SBSP_CLANG_CL}")
    else()
        set(_sbsp_clang_dirs "C:/Program Files/LLVM/bin" ${_sbsp_vs_llvm})
        if(LLVM_ROOT)
            list(PREPEND _sbsp_clang_dirs "${LLVM_ROOT}/bin")
        endif()
        set(_sbsp_clang_cands "")
        foreach(_dir IN LISTS _sbsp_clang_dirs)
            if(EXISTS "${_dir}/clang-cl.exe")
                list(APPEND _sbsp_clang_cands "${_dir}/clang-cl.exe")
            endif()
        endforeach()
        find_program(_sbsp_clang_on_path clang-cl NO_CACHE)
        if(_sbsp_clang_on_path)
            list(APPEND _sbsp_clang_cands "${_sbsp_clang_on_path}")
        endif()
        list(REMOVE_DUPLICATES _sbsp_clang_cands)
    endif()
    set(_sbsp_clang_pick "")
    set(_sbsp_clang_old "")
    foreach(_exe IN LISTS _sbsp_clang_cands)
        execute_process(COMMAND "${_exe}" --version OUTPUT_VARIABLE _sbsp_clang_ver ERROR_QUIET)
        set(_sbsp_too_old OFF)
        if(_sbsp_clang_ver MATCHES "clang version ([0-9]+)\\.([0-9]+)\\.([0-9]+)")
            if(CMAKE_MATCH_1 LESS _sbsp_clang_need)
                set(_sbsp_too_old ON)
                list(APPEND _sbsp_clang_old "${_exe} (Clang ${CMAKE_MATCH_1}.${CMAKE_MATCH_2}.${CMAKE_MATCH_3})")
            endif()
        endif()
        if(NOT _sbsp_too_old)
            set(_sbsp_clang_pick "${_exe}")
            break()
        endif()
        if(LLVM_ROOT AND _exe STREQUAL "${LLVM_ROOT}/bin/clang-cl.exe")
            message(FATAL_ERROR "LLVM_ROOT's ${_sbsp_clang_old} is too old: Clang ${_sbsp_clang_need} or newer is needed "
                                "(${_sbsp_clang_why}). Point LLVM_ROOT at a newer LLVM, or leave it unset")
        endif()
    endforeach()
    string(JOIN ", " _sbsp_clang_old_text ${_sbsp_clang_old})
    if(NOT _sbsp_clang_pick)
        if(SBSP_CLANG_CL)
            message(FATAL_ERROR "${_sbsp_clang_old_text}, the compiler this tree was configured with, is too old now: "
                                "Clang ${_sbsp_clang_need} or newer is needed (${_sbsp_clang_why}). Update it, or delete "
                                "${CMAKE_BINARY_DIR} and configure again to take a newer one. "
                                "port\\setup.cmd checks every prerequisite.")
        elseif(_sbsp_clang_old)
            message(FATAL_ERROR "No clang-cl is new enough: Clang ${_sbsp_clang_need} or newer is needed "
                                "(${_sbsp_clang_why}). Found: ${_sbsp_clang_old_text}. Update LLVM "
                                "(winget upgrade --id LLVM.LLVM), or add or update Visual Studio's \"C++ Clang tools "
                                "for Windows\" component (the repository's .vsconfig lists it). "
                                "port\\setup.cmd checks every prerequisite.")
        endif()
        message(FATAL_ERROR "clang-cl.exe not found: add Visual Studio's \"C++ Clang tools for Windows\" component "
                            "(the repository's .vsconfig lists it), install LLVM (https://releases.llvm.org), or set LLVM_ROOT. "
                            "port\\setup.cmd checks every prerequisite.")
    endif()
    set(SBSP_CLANG_CL "${_sbsp_clang_pick}" CACHE FILEPATH
        "clang-cl.exe: the first found that is new enough for the MSVC toolset" FORCE)
    if(_sbsp_clang_old)
        set(_sbsp_clang_note "; passed over as too old: ${_sbsp_clang_old_text}")
    endif()
elseif(NOT SBSP_CLANG_CL)
    # a try_compile project is handed the choice made above; this is for one that was not
    find_program(SBSP_CLANG_CL clang-cl
        HINTS "${LLVM_ROOT}/bin" "C:/Program Files/LLVM/bin" ${_sbsp_vs_llvm})
endif()
# try_compile projects re-read this file without the cache: hand them the
# compiler chosen here, rather than have each choose (and run --version) again
list(APPEND CMAKE_TRY_COMPILE_PLATFORM_VARIABLES SBSP_CLANG_CL)
get_filename_component(_sbsp_llvm_bin "${SBSP_CLANG_CL}" DIRECTORY)

set(CMAKE_C_COMPILER   "${SBSP_CLANG_CL}")
set(CMAKE_CXX_COMPILER "${SBSP_CLANG_CL}")
set(CMAKE_C_COMPILER_TARGET   ${_sbsp_triple})
set(CMAKE_CXX_COMPILER_TARGET ${_sbsp_triple})
set(CMAKE_LINKER      "${_sbsp_llvm_bin}/lld-link.exe")
set(CMAKE_RC_COMPILER "${_sbsp_llvm_bin}/llvm-rc.exe")
set(CMAKE_MT          "${_sbsp_llvm_bin}/llvm-mt.exe")

set(_sbsp_sdk_from "-D")
if(NOT SBSP_WINSDKDIR AND DEFINED ENV{WindowsSdkDir})
    file(TO_CMAKE_PATH "$ENV{WindowsSdkDir}" SBSP_WINSDKDIR)
    string(REGEX REPLACE "/+$" "" SBSP_WINSDKDIR "${SBSP_WINSDKDIR}")
    set(_sbsp_sdk_from "vcvars")
endif()
if(NOT SBSP_WINSDKDIR)
    set(SBSP_WINSDKDIR "C:/Program Files (x86)/Windows Kits/10")
    set(_sbsp_sdk_from "default root")
endif()
if(NOT SBSP_WINSDKVER AND DEFINED ENV{WindowsSDKVersion})
    file(TO_CMAKE_PATH "$ENV{WindowsSDKVersion}" SBSP_WINSDKVER)
    string(REGEX REPLACE "/+$" "" SBSP_WINSDKVER "${SBSP_WINSDKVER}")
endif()
if(NOT SBSP_WINSDKVER)
    file(GLOB _sbsp_sdk LIST_DIRECTORIES true "${SBSP_WINSDKDIR}/Lib/10.*")
    list(SORT _sbsp_sdk COMPARE NATURAL)
    list(LENGTH _sbsp_sdk _n)
    if(_n EQUAL 0)
        message(FATAL_ERROR "No Windows 10/11 SDK under ${SBSP_WINSDKDIR}/Lib: install one or set SBSP_WINSDKDIR")
    endif()
    list(GET _sbsp_sdk -1 _sbsp_sdk_newest)
    get_filename_component(SBSP_WINSDKVER "${_sbsp_sdk_newest}" NAME)
endif()
set(_sbsp_sdk_lib "${SBSP_WINSDKDIR}/Lib/${SBSP_WINSDKVER}")
# try_compile projects re-read this file without the cache, so hand them the
# paths resolved here - otherwise a -D pointing at an older x86-capable
# toolset would be re-resolved to the newest install inside every probe
list(APPEND CMAKE_TRY_COMPILE_PLATFORM_VARIABLES SBSP_VCTOOLSDIR SBSP_WINSDKDIR SBSP_WINSDKVER)

set(_sbsp_cl_env "/vctoolsdir \"${SBSP_VCTOOLSDIR}\" /winsdkdir \"${SBSP_WINSDKDIR}\" /winsdkversion ${SBSP_WINSDKVER}")
get_filename_component(_sbsp_vc_ver "${SBSP_VCTOOLSDIR}" NAME)
set(_sbsp_resolved "MSVC toolset ${_sbsp_vc_ver} (${_sbsp_vc_from}: ${SBSP_VCTOOLSDIR}), Windows SDK ${SBSP_WINSDKVER} (${_sbsp_sdk_from}: ${SBSP_WINSDKDIR})")

# The _INIT flags below seed the cache on the first configure only, so a
# re-configure that resolves another toolset (a newer VS, a different -D or
# prompt) keeps compiling with the one the tree was created with.  Such a
# tree is stale: say which toolset its cached flags name, rather than
# describing (and checking) paths it does not use.
set(_sbsp_stale OFF)
if(NOT _sbsp_in_tc AND DEFINED CACHE{CMAKE_C_FLAGS})
    set(_sbsp_cached "$CACHE{CMAKE_C_FLAGS}")
    string(FIND "${_sbsp_cached}" "${_sbsp_cl_env}" _sbsp_at)
    if(_sbsp_at EQUAL -1)
        set(_sbsp_stale ON)
        set(_sbsp_cached_tc "no MSVC toolset")
        if(_sbsp_cached MATCHES "/vctoolsdir \"([^\"]*)\"")
            get_filename_component(_sbsp_cached_ver "${CMAKE_MATCH_1}" NAME)
            set(_sbsp_cached_tc "MSVC toolset ${_sbsp_cached_ver} (${CMAKE_MATCH_1})")
        endif()
        if(_sbsp_cached MATCHES "/winsdkversion ([^ ]+)")
            string(APPEND _sbsp_cached_tc ", Windows SDK ${CMAKE_MATCH_1}")
        endif()
    endif()
endif()

# a toolset installed without this architecture's libraries (the x86 ones
# are a separate VS component) otherwise surfaces as unresolved CRT symbols
if(NOT _sbsp_stale)
    foreach(_dir "${SBSP_VCTOOLSDIR}/lib/${SBSP_ARCH}" "${_sbsp_sdk_lib}/ucrt/${SBSP_ARCH}" "${_sbsp_sdk_lib}/um/${SBSP_ARCH}")
        if(NOT IS_DIRECTORY "${_dir}")
            message(FATAL_ERROR "No ${SBSP_ARCH} libraries at ${_dir}: install the MSVC ${SBSP_ARCH} build tools / Windows SDK, or point SBSP_VCTOOLSDIR / SBSP_WINSDKDIR / SBSP_WINSDKVER elsewhere")
        endif()
    endforeach()
endif()

# once per configure (this file is read again by every try_compile)
get_property(_sbsp_told GLOBAL PROPERTY SBSP_TOOLCHAIN_TOLD)
if(NOT _sbsp_told AND NOT _sbsp_in_tc)
    set_property(GLOBAL PROPERTY SBSP_TOOLCHAIN_TOLD ON)
    if(_sbsp_stale)
        message(STATUS "clang-cl ${SBSP_ARCH}: this tree's cached flags use ${_sbsp_cached_tc} (resolved now, unused: ${_sbsp_resolved})")
        message(WARNING "stale tree: flags were cached from an earlier configure and still name ${_sbsp_cached_tc}.  Delete ${CMAKE_BINARY_DIR} and configure again to pick up MSVC toolset ${_sbsp_vc_ver}, Windows SDK ${SBSP_WINSDKVER}.")
    else()
        message(STATUS "clang-cl ${SBSP_ARCH}: ${_sbsp_resolved}")
    endif()
    message(STATUS "clang-cl: ${SBSP_CLANG_CL} (Clang ${_sbsp_clang_need} or newer: ${_sbsp_clang_why})${_sbsp_clang_note}")
endif()

set(CMAKE_C_FLAGS_INIT   "${_sbsp_cl_env}")
set(CMAKE_CXX_FLAGS_INIT "${_sbsp_cl_env}")
# CMake drives lld-link directly (not through the clang-cl driver, which
# would have derived these itself), so the library dirs go here.
set(_sbsp_libpaths
    "/libpath:\"${SBSP_VCTOOLSDIR}/lib/${SBSP_ARCH}\""
    "/libpath:\"${_sbsp_sdk_lib}/um/${SBSP_ARCH}\""
    "/libpath:\"${_sbsp_sdk_lib}/ucrt/${SBSP_ARCH}\"")
string(JOIN " " _sbsp_libpaths ${_sbsp_libpaths})
set(CMAKE_EXE_LINKER_FLAGS_INIT    "${_sbsp_libpaths}")
set(CMAKE_SHARED_LINKER_FLAGS_INIT "${_sbsp_libpaths}")
set(CMAKE_MODULE_LINKER_FLAGS_INIT "${_sbsp_libpaths}")
