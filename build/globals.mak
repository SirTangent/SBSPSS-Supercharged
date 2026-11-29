#----------------------------------------------------------------------------
#   globals.mak
#
#	Global defintions for all makefiles
#	Directory definitions and user preference inclusion
#
#	Tabbed for 5 9 (Please do not change)
#
#	Created:	19th April 1997 by G R Liddon @ Fareham
#
#	Copyright (C) 1997 G R Liddon
#----------------------------------------------------------------------------

ifndef __GLOBALS_MAK__
__GLOBALS_MAK__ := 1

#----------------------------------------------------------------------------
#	Useful Macros
#	-------------

NULL		:=
SPACE		:=	$(NULL) $(NULL)
TAB			:=	$(NULL)	$(NULL)
COMMA		:=	,
LBRACKET	:=	(
RBRACKET	:=	)
DOLLAR		:=	$$
SQUOTE		:=	'
DQUOTE		:=	"

define	NEWLINE


endef


#----------------------------------------------------------------------------
#	Directory Definitions
#	---------------------


#	Miscellaneous Dirs
#	------------------
TOOL_DIR :=				tools
GRAF_DIR :=				graphics
GAME_DATA_DIR :=		data
USERS_DIR :=			users
SOURCE_DIR :=			source
SOUND :=				sounds

#	Psyq Utilities and libraries
#	----------------------------
PSYQ_DIR :=				$(TOOL_DIR)/psyq
PSYQ_BIN_DIR :=			$(PSYQ_DIR)/bin
PSYQ_LIB_DIR :=			$(PSYQ_DIR)/lib
PSYQ_INC_DIR :=			$(PSYQ_DIR)/include

#	DDX Dodgy test kit
#	------------------
DDX_DIR :=				$(TOOL_DIR)/climax
DDX_BIN_DIR :=			$(DDX_DIR)/exes
DDX_INC_DIR :=			$(DDX_DIR)/libs
DDX_LIB_DIR :=			$(DDX_DIR)/libs

#	MOD - mod playing lib
#	---------------------
MOD_DIR :=				$(TOOL_DIR)/mod
MOD_INC_DIR :=			$(MOD_DIR)/include
MOD_LIB_DIR :=			$(MOD_DIR)/lib

#	VLC - FMV decoder
#	---------------------
VLC_DIR :=				$(TOOL_DIR)/vlc
VLC_INC_DIR :=			$(VLC_DIR)/include
VLC_LIB_DIR :=			$(VLC_DIR)/lib

#	Data tools and includes
#	---------------------
DATA_TOOL_DIR :=		$(TOOL_DIR)/data
DATA_BIN_DIR :=			$(DATA_TOOL_DIR)/bin
DATA_INC_DIR :=			$(DATA_TOOL_DIR)/include

MKLEVEL :=				$(DATA_BIN_DIR)/MkLevel
MKACTOR :=				$(DATA_BIN_DIR)/MkActor

# Cygwin
# ------
CYG_DIR :=				$(TOOL_DIR)/cygwin
CYG_BIN_DIR :=			$(CYG_DIR)

# Perl
# ----
PERL_DIR :=				$(TOOL_DIR)/perl
PERL_BIN_DIR :=			$(PERL_DIR)/bin
PERL_SCRIPT_DIR :=		$(PERL_DIR)/pl

# Cygwin tools
# ------------
ECHO :=					$(CYG_BIN_DIR)/echo
RMDIR :=				$(CYG_BIN_DIR)/rmdir
MKDIR :=				$(CYG_BIN_DIR)/mkdir
REDIR :=				glecho
TOUCH :=				touch
RM :=					rm
CP :=					cp
SED :=					sed
LS :=					$(CYG_BIN_DIR)/ls
MV :=					$(CYG_BIN_DIR)/mv
DATE :=					$(CYG_BIN_DIR)/date
SED :=					$(CYG_BIN_DIR)/sed
ATTRIB :=				$(CYG_BIN_DIR)/chmod +w

LOG_NAME :=				uname
PARKGRAB :=				parkgrab
BANKER :=				banker
BIGLUMP :=				bl2
TGA2GFX :=				Tga2Gfx

RAR :=					rar
BUILDCD :=				buildcd
STRIPISO :=				stripiso

# PSX and misc tools
# ------------------
LNK :=					slink
PL :=					perl
CC :=					ccpsx
ASM :=					asmpsx
CPE2EXE :=				cpe2exe
CPE2BIN :=				cpe2bin
LZNP :=					lznp -Q
SIZEAPP :=				sizeapp
MAKEDATA :=				MkData

#----------------------------------------------------------------------------
#	Vars that need exporting
#	------------------------

#	Path
#	----
export PATH =		$(TOOL_DIR);$(CYG_BIN_DIR);$(PSYQ_BIN_DIR);$(PERL_BIN_DIR)
export Path =		$(TOOL_DIR);$(CYG_BIN_DIR);$(PSYQ_BIN_DIR);$(PERL_BIN_DIR)

#	The port's builds (issue #98)
#	-----------------------------
#	No port script runs this makefile, makefile.gfx or makefile.gaz any more:
#	the data build is port/data (issue #95) and the PlayStation build is
#	port/psx (issue #98), both CMake + Ninja without MSYS2, and makefile.gaz's
#	<dir>_src lists are what port/psx compiles.  The tool pins and the PATH
#	above are the 1999 route - tools/make.exe (GNU make 3.79) with the cygwin
#	b20 utilities in tools/cygwin, which no longer start on Windows 10/11.
#	Until issue #98 a section here let MSYS2's make run both makefiles
#	(issues #16, #48, #87, #90), and the port's edits to them (makefile.gfx's
#	response file and key caps, makefile.gaz's padicon list and
#	SBSP_IDENTITY_NOLINE) only ever ran under it: to run either makefile
#	again, restore that section from `git show b18af743b:build/globals.mak`
#	and use MSYS2's make 4.x.  The 1999 data converters the pins above name
#	were deleted by issue #105 (c0c9a60e7 has them), so the restored section
#	runs only with the port/tools/x64 ones: its SBSP_VINTAGE_TOOLS=1 and its
#	port/tools lznp no longer work.  Any other make stops here with one message,
#	as the section's two guards made it, instead of failing on the 1999
#	tools one recipe at a time.
ifeq ($(filter 3.79%,$(MAKE_VERSION)),)
$(error no port script runs this makefile, issue #98: the data build is port/build-data.cmd and the PlayStation build port/build-psx.cmd - see build/globals.mak)
endif

#	PsyQ Vars overidden for those who've installed PSYQ on their machine
#	--------------------------------------------------------------------
export	COMPILER_PATH :=
export  PSYQ_PATH :=
export	ASSEMBLER_PATH :=
export  LIBRARY_PATH :=
export  C_PLUS_INCLUDE_PATH :=
export  C_INCLUDE_PATH :=

#	These vars are also used by GCC
#	-------------------------------
export  GCC_EXEC_PREFIX :=
export  COMPILER_PATH :=
export  LIBRARY_PATH  :=
export  C_INCLUDE_PATH  :=
export  CPLUS_INCLUDE_PATH  :=
export	OBJC_INCLUDE_PATH  :=

#----------------------------------------------------------------------------
endif		# __GLOBALS_MAK__
#----------------------------------------------------------------------------
# end

