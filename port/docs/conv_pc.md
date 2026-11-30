# PC (Win32) conversion log — mechanical game-source changes

Companion to `Docs/conv_mips.md` (local notes dir, untracked; it covers the GNU/MIPS inline-asm dual-pathing).
This file logs every change made to game code (`source/`, `tools/`) for the PC
build, per the "mechanical fixes only, logged" policy.  An entry must leave
the PS1 executable (`Spongey.cpe`) byte-identical to the build before it
(DEBUG apart from its line numbers, since entry 64),
unless it says it changes the PS1 game on purpose: those entries are listed
under "Deliberate PS1 changes" in `port/docs/psx_byte_identity.md`.  The
guard is `port/tools/psx_identity.py build`, which compares clean PS1 builds
of a change and of its base revision.  The PS1 build has not matched
`master`'s since entry 13 (issue #56).

The PC build itself lives in `port/` (CMake + MSYS2 MinGW-w64 i686 GCC; see
`port/CMakeLists.txt`).  Shim/runtime code and the shadow SDK headers are
new files under `port/` and are not listed here.

## Include strategy (context for the entries below)

The PC compile keeps Sony's own SDK headers authoritative for type layouts:
`tools/psyq/include` sits at the *end* of the search path (`-idirafter`), so
MinGW's real `stddef.h`/`stdlib.h`/`stdio.h` win, and `port/include` shadows
only the headers that cannot work on x86:

| shadow | reason |
|---|---|
| `inline_c.h` | MIPS `lwc2/swc2/mtc2/cop2` macro bodies → portable `GTEport_*` translation (all 245 macros, register-for-register; `gtemac.h` is pure composition over these and passes through unchanged) |
| `libsn.h` | `pollhost()`/`PSYQpause()` are MIPS `break` instructions → no-op / `__builtin_trap()` |
| `libapi.h` | declares `rename()` and `_get_errno()` at signatures that clash with the MinGW CRT (game calls neither) → renamed out of the way, rest passes through |
| `strings.h`, `memory.h` | vintage headers declare `memcpy`/`strcpy`/`strlen` with empty parameter lists ("to avoid conflicting"), which C++ reads as zero-arg → forward to `<string.h>`; `strings.h` also restores the vintage guarantee that `sys/types.h` precedes the SDK block, and adds `abs(unsigned)` overloads reproducing the vintage `abs(int)` implicit conversion |
| `sys/types.h` | provides the BSD `u_char/u_short/u_int/u_long/ushort` typedefs the SDK headers use, without the vintage `time_t`/`off_t`/`size_t` clashes |

## Game-source changes (M1)

1. **`source/system/asmport.h`, `source/system/gte.h`, `source/utils/cmxmacro.h`,
   `source/level/layertile3d.h`** — portable GTE shim widths `unsigned long`→`u32`,
   magnitude stores through the caller's pointer type, `GTEport_Op` declared
   (issues #12/#13; commit `M1: fix portable GTE shim widths to u32`).

2. **`source/system/global.h`** — `SCRATCH_RAM` gated on `PSX_MIPS_ASM`:
   the PS1 keeps the literal `0x1f800000`; the PC path points at the shim's
   real 1KB buffer (`PORT_Scratchpad`).  Needed because `layertile3d.cpp`
   bakes `(DVECTOR*)SCRATCH_RAM + n` into namespace-scope initialisers, so it
   must stay an address-constant expression.

3. **`source/gfx/animtex.h:18`** — `AddAnimTex(sFrameHdr *Frame,int Frame,...)`
   declared two parameters both named `Frame` (EGCS tolerated it); the second
   is now `FrameNo`, matching the definition in `animtex.cpp:37`.

4. **`source/player/player.h:355`** — `const struct AnimFrameSfx *` named a
   typedef of an anonymous struct after `struct` (ill-formed); dropped the
   `struct` keyword.

5. **`source/player/player.h` (prompt block)** — `sPromptData`/`sPromptTable`
   moved from `private` to `public`: `player.cpp` defines the prompt tables at
   namespace scope (`player.cpp:3281+`), which EGCS let reach private nested
   types.  No layout or behaviour change.

6. **`source/player/player.cpp:1686`** — `getHeightFromGroundNoPlatform`
   repeated the `_maxHeight=32` default argument on the definition (already on
   the declaration, `player.h:250`); removed from the definition.

7. **`source/pickups/pickup.h:81`** — `const struct DVECTOR *` → `const
   DVECTOR *` (same typedef-after-`struct` issue as #4).

8. **`source/game/gamebubs.h:53`** — `static struct BubicleEmitterData` →
   `static BubicleEmitterData` (same).

9. **`tools/vlc/include/VLC_BIT.H:13`** — `void DecDCTvlcBuild3();` given its
   real prototype `(unsigned short *table)`: `fmv.cpp:199` passes the table,
   and in C++ the empty parens mean zero-arg.  Matches the MIPS `VLC_BIT.O`
   ABI (table pointer in `$a0`).

10. **No-op `typedef` keywords dropped** (13 sites): `typedef struct/enum NAME
    {...};` with no declarator name — the keyword was silently ignored by EGCS
    and warned per-including-TU by modern GCC (~2000 warnings).
    `source/sound/xmplay.h:115,123`, `source/sound/sound.h:44,57,62,189,201,207`,
    `source/sound/spu.h:32`, `source/gfx/bubicles.h:47`,
    `source/sound/sound.cpp:54,61,65`.

11. **Default arguments repeated on definitions removed** (4 more sites, same
    class as #6; the declarations keep them): `sound.cpp:638` (`playSfx`),
    `layercollision.cpp:134` (`getHeightFromGroundExcluding`),
    `saveload.cpp:152` (`startSave`), `player.cpp:1732` (`addSpatula`).

12. **`source/system/asmport.h` (post-review)** — the software-GTE contract
    corrected and completed before freezing: `GTEport_Op` documented as
    receiving the DMPSX tag words the vintage `INLINE_C.H` macros embed (not
    the raw 25-bit cop2 immediate the first draft claimed); `GTEport_GetCtrl`
    (cfc2) moved here from the shadow `inline_c.h` so the interface has one
    home; `PORT_Scratchpad` declared here (portable branch only) so game code
    and shim share one declaration instead of three raw externs.

13. **Warning-free pass — two latent bugs fixed** (the PC build is now 0
    warnings in both variants; these are behavioural fixes, not cosmetics):
    - `source/hazard/hrckshrd.cpp:127` and `source/platform/pfishhk.cpp:172`
      — `getThinkBBox()` returned `&objThinkBox`, the address of a stack
      local.  Dangling on PS1 too; it worked only because every caller reads
      through the pointer before the stack is reused.  Now `static`, matching
      the base class (`thing.h:191` returns the member `m_collisionArea`).
    - `source/game/gameslot.h:184` — `getHighestLevelOpen()` wrote its
      out-params only inside `if(isLevelOpen(...))`, so with no level open
      the callers (`start.cpp:302`, `map.h:51`) read uninitialised stack
      ints.  Defaults to chapter 0 / level 0 now.
    - `source/gfx/animtex.cpp:61` — the `default:` (unknown pixel depth) case
      only `ASSERT`ed, and `ASSERT` compiles away in FINAL, leaving
      `PixPerWord` uninitialised as the divisor two lines later.  Sets a safe
      `PixPerWord=1` first.  *(Surfaced only by the FINAL variant's heavier
      inlining — a good argument for building both.)*

14. **Warning-free pass — non-behavioural** (same batch as #13):
    - `source/gui/gui.h:65` — `virtual ~CGUIObject() {}` added: `shutdown()`
      does `delete this` on a polymorphic hierarchy.  No class in the
      hierarchy declares a destructor, so this only fixes dispatch.
    - `source/fileio/fileio.cpp:384,399` — `loadDataBank`/`dumpDataBank`
      index `DataBank[DATABANK_MAX]` where `DATABANK_MAX==0` (a zero-length
      array).  Neither function has any caller; a `if (DATABANK_MAX==0)
      return;` guard makes that explicit and folds the dead indexing away.
    - `source/backend/credits.cpp:85` — `enum {...} CREDIT_CONTROL;`
      accidentally declared a *global variable* of unnamed enum type (used
      nowhere; only the `CC_*` constants are).  Now `enum CREDIT_CONTROL
      {...};`.
    - `source/system/clickcount.cpp:64` — the `OpenEvent` handler cast is
      dual-pathed on `PSX_MIPS_ASM`: EGCS insists on `(long (*)(...))`,
      which modern GCC rejects, and vice versa.

## Game-source changes (M3)

15. **`source/system/main.cpp:89` (USE_SCREEN_UTILS gate)** � the DEBUG
    screen utils (SELECT=VRamViewer, L2+START=SaveScreen) were gated on
    `__FILE_SYSTEM__==PC && !__USER_CDBUILD__`, i.e. compiled out of every
    CD build.  Both outer conditions gained a `|| !defined(PSX_MIPS_ASM)`
    arm so the Win32 port's DEBUG variant keeps them (the shim implements
    the libsn `PC*` file calls SaveScreen needs - `port/psyq/sn/
    pcfile.cpp`).  On the PlayStation build `PSX_MIPS_ASM` is defined, so
    both conditions reduce to the originals - verified by the PSX
    regression build.

## Game-source changes (M4)

16. **`source/system/main.cpp` (boot-scene select)** - the final `#else`
    branch (`setNextScene(&FrontEndScene)`) gained a `!defined(PSX_MIPS_ASM)`
    arm that asks the shim's `Port_BootLevel()` (port/psyq/host/args.cpp,
    `--level` / `SBSP_BOOT_LEVEL`) for a LvlTable index: >=0 sets
    `s_globalLevelSelectThing` and boots straight into `GameScene` for
    testing, -1 keeps the original frontend boot.  Same shape as the
    vintage `__USER_daveo__` dev path a few lines above.  On the
    PlayStation build the arm reduces to the original line - verified by
    the PSX regression build.

17. **`source/platform/platform.cpp` (`CNpcPlatform::setCollisionAngle`)** -
    latent null dereference, crashed on the first C1L1 boot: platforms
    `postInit` during `CLevel::init`, which runs BEFORE `createPlayer()`
    (game.cpp), so `GameScene.getPlayer()` is NULL and
    `player->isOnPlatform()` reads NULL+offset.  On PS1 address 0 is
    readable kernel RAM and the garbage never compares equal to a platform
    pointer, so the bug was invisible; Win32 faults.  Guarded with
    `player&&` - behaviour-identical to what the hardware actually did.
    Same latent-bug class as entry #13.

18. **`source/level/layertile3d.cpp` (tile-window margins)** - user-visible
    on PC: the 3D action layer vanished from the bottom (and, at worst
    scroll phase, ~9px of the right edge) of the view.  The USA margins
    (`SCREEN_TILE_ADJ_D=1`, `_R=3`) are tuned to CRT overscan: the far
    plane (z=+64) projects at 378/442 = 0.855, so the bottom 8-21 lines of
    the 256-line framebuffer were never covered - and never visible on an
    NTSC TV.  A PC window shows the whole framebuffer.  Fix is the one the
    original devs made for PAL's taller visible area (EUR `D=3`, with its
    own comment saying exactly this): a `!defined(PSX_MIPS_ASM)` arm with
    `D=3, R=4`.  Both console territory arms are untouched - verified by
    the PSX regression build.

19. **Blank-frame null dereferences in the render paths** (`gfx/actor.cpp`,
    `player/player.cpp`, `enemy/ndogfish.cpp`, `enemy/ndustdev.cpp`,
    `enemy/nfdutch.cpp`, `enemy/nghost.cpp`, `enemy/nmjfish.cpp`) - the
    largest instance of the entry #13/#17 class, and a genuine crash:
    three levels segfaulted within seconds of the M4 scripted sweep.

    `CActorGfx::Render` returns NULL for a *blank frame* - authored data,
    not an error: `CacheFrame` (actor.cpp:539) does `if
    (!CurrentFrameGfx->PAKSpr) return(0)`.  Callers then write straight
    through the result: `setSemiTrans`/`setShadeTex`/`setRGB0` are stock
    PSY-Q macros that dereference unconditionally, as does
    `CActorGfx::RotateScale`.  On PS1 that wrote a byte at address 0 -
    writable kernel RAM the game never relied on - so the bug was
    invisible for the console's whole life; Win32 faults.

    The crash found was SpongeBob's own anim 14 frame 22 in
    `CPlayer::renderSb` (all four `Render` sites there: the mode addon,
    the jellyfish-in-net addon, the glove addon, and SpongeBob himself).
    Being player code it was reachable in *any* level; C2L4/C3L3/C3L4 just
    happened to play that animation within the 600-vblank sample.

    An audit of every `CActorGfx::Render` call site found 18 more
    unguarded dereferences, 14 of which reach the prim only through
    `RotateScale`.  Those are fixed at the callee: `RotateScale` gets an
    `if (!Ft4) return(0);` alongside its existing no-op early-out (which
    already returns `Ft4` without touching it or the BBox, so callers
    tolerate the passthrough).  The remaining sites - the five enemy
    files above - guard their direct macro writes with `if (SprFrame)`.
    Sites that merely discard the return value were left alone.

20. **`source/gfx/prim.h` (`MAX_PRIMS`)** - the PC build doubles the prim
    pool to 4096 entries (163,840 bytes per buffer); the console arm keeps
    the original 2048 and is verified unchanged by the PSX regression.

    Two reasons.  The PC renders a wider 3D tile window than any console
    territory (entry #18), which raised the per-frame peak; and the budget
    cannot be *proved* by measurement the way a fixed console target's
    could - a played session runs ~1.4x the peak that scripted input
    reaches (measured: C1L1 39,180 and 39,276 bytes played vs 28,516
    scripted), so bounding it honestly would mean playing all 25 levels to
    completion.  A partial human run of the densest level reached 72.7% of
    the ORIGINAL budget without finishing.

    The failure mode is what settles it: `CLayerTile3d::render()` writes
    through a raw `PrimPtr` with no bound check, and `PrimDisplay`'s own
    `ASSERT(!"PRIM OVERFLOW")` is both post-hoc and compiled out of FINAL,
    so an overrun corrupts whatever `MemAlloc` placed after the pool,
    silently, in the shipping variant.  80KB of insurance against an 8MB
    arena is not a trade worth agonising over.  The shim's high-water
    watchdog (port/psyq/gpu/gp0.cpp) remains the detector.

## Game-source changes (M5)

None.  The whole audio milestone - the software SPU (`port/psyq/spu/`),
the XMPlayer reimplementation (`port/psyq/xmplay/`), and the SDL3 output
path (`port/psyq/host/audio_out.cpp`) - lives entirely shim-side behind
the vintage `LIBSPU.H`/`XMPLAY.H` prototypes.  `git diff SBSP-Win11 --
source/ tools/` is empty for the milestone branch, so no PSX regression
build was required.

One correction of record rather than of code: issue #7's exit criterion
mentions a mono/stereo option, but the game has none - `setStereo(true)`
runs once at init (`source/sound/xmplay.cpp:92`) and `XM_SetMono` is
unreachable from any UI.  The shim implements both as real state anyway.

## Game-source changes (M6)

The milestone's machinery is all shim-side - XA speech
(`port/psyq/cd/xa_stream.cpp` + `xa_adpcm.cpp`), the memory card
(`port/psyq/mcrd/`), and rumble (`port/psyq/host/input.cpp`) live behind
the vintage `LIBCD.H`/`LIBMCRD.H`/`LIBPAD.H` prototypes; `sound/cdxa.cpp`,
`memcard/memcard.cpp` and `pad/vibe.cpp` run unmodified.  One deliberate
behavioural divergence was added on user request:

21. **`source/system/main.cpp` (boot-time card autoload)** - a new
    `DoAutoLoadPC()` gated `#if !defined(PSX_MIPS_ASM)` (the entry #16
    pattern: the PlayStation build compiles it away and keeps retail
    behaviour), called from the spot where the original autoload sits
    commented out.  Context: the retail game NEVER autoloads -
    `DoAutoLoad` exists but its call site is commented out upstream
    ("Autoload? Who wants that in this day and age!?"), so after every
    launch the slot-select screen shows EMPTY until a manual Options ->
    Load Game.  On PC that reads as "my save is gone".  The retail
    autoload path would not fix it even if re-enabled: `startAutoload`'s
    completion calls `restoreData(settings-only)` and waits a fixed 2s
    for a physical card.  `DoAutoLoadPC` instead polls the card to
    `CS_ValidCard` (the shim card settles in a handful of frames; a
    120-frame cap covers an unusable save location) and drives the
    ordinary `startLoad(0)` path, whose completion restores settings AND
    game slots after the MD5 check.  A missing/empty/unformatted card
    falls through silently - the in-game screens keep owning every error
    path, and Load Game/save UI are otherwise unchanged.  The card
    location follows the usual resolution (`--save-dir`/`SBSP_SAVE_DIR`,
    else `%APPDATA%\SBSPSS`).  Boot cost: ~10 emulated vblanks with the
    shim card, so pad scripts timed across boot shift by that much.
    PSX regression build re-run clean after the change.

22. **`source/memcard/saveload.cpp` (out-of-date save)** - a save whose
    MD5 verified but whose `m_headerId` did not match `SAVELOAD_HEADERID`
    used to `ASSERT(!"YOUR MEMCARD SAVE IS OUT OF DATE!")` and then call
    `restoreData()` on it regardless: a hard trap in DEBUG, and in FINAL
    the volume / control-style / vibration / game-slot setters all fed
    from a struct the code had just identified as a different layout.
    The load now fails instead (the save/load UI already has a
    load-error path).  Same latent-bug class as entry #13, and load-
    bearing for entry #21: the boot autoload would otherwise walk into
    it on every single launch, before any UI exists to decline.  Found
    by the M6 code-review pass.

## Game-source changes (M8)

The M8 playthrough harness (`port/psyq/host/diag.cpp`, `autoplay.cpp`,
the pad-file player in `input.cpp`, `port/tests/run_tier.py`) is
shim-side; the entries below are its game-side hooks.  Each is a
`#if !defined(PSX_MIPS_ASM)` arm (the entry #16 pattern), so the
PlayStation build is byte-identical.  Prototypes live in the existing
PC-only block of `source/system/asmport.h`.

**Byte-identical means hash-identical here, not size-identical.**  The
DEBUG `ASSERT`/`DBGMSG` macros bake `__LINE__` into the code, so a PC-only
block that adds lines *above* one of them shifts those immediates (M8
found 14 such bytes, all `+3`, after the first two hooks).  Where that
happened the block carried an `#else` / `#line <n>` arm that restored the
original numbering for the PlayStation preprocessor only: `<n>` was the
pristine line number of the block's `#endif` (i.e. one less than the line
after it).  The guard is `port/build-psx.cmd` + a SHA-256 compare of
`Spongey.cpe` against a build of the base revision (the commit before the
change, not `master`; issue #56) - since #50 both
are `port/tools/psx_identity.py` (`lines`, a static check; `build`, the
clean-build hash compare), and the patterns and traps are in
`port/docs/psx_byte_identity.md`.  Since entries 64-65 (issue #81) DEBUG is
compared without its line numbers, and every `#line` arm the entries below
mention was retired in entry 65.

23. **`source/system/gstate.cpp` (scene epochs)** - `GameState::think()`
    calls `Port_SceneEvent(getSceneName())` right before a new scene's
    `init()`, *outside* the `__VERSION_DEBUG__` block, so FINAL emits
    `[scene] <name> vblank=<n>` lines too.  The Tier-1 oracle matches a
    run's exact `[scene]` sequence.  (Its `#line` arm was retired in entry
    65.)

24. **`source/fma/fma.cpp` (FMA script identity)** -
    `CFmaScene::getSceneName()` returns `"FMA"` for every script, so
    `CFmaScene::init()` additionally calls `Port_FmaEvent(s_chosenScript)`
    at the point the chosen script is bound, giving a second
    `[scene] FMA:CH3FINISHED`-style line.  `getSceneName()` is unchanged.
    (Its `#line` arm was retired in entry 65.)

25. **`source/system/dbg.cpp` (`DoAssert` -> `Port_Assert`)** - the DEBUG
    `DoAssert` (on-screen dump, then `PSYQpause()` = `__builtin_trap()` via
    the `libsn.h` shadow) now calls `Port_Assert(expr,file,line)` and
    returns: `[assert] <expr> at <file>:<line> (<scene>, vblank <n>)`, then
    exit code 10 - or keep running under `SBSP_ASSERT_CONTINUE=1`.  The
    `ASSERT` macro in `dbg.h` is untouched (still `;` in FINAL).  `dbg.cpp`
    did not include `asmport.h` (directly or via `global.h`), so it gains
    that include - otherwise its `PSX_MIPS_ASM` test would be false on the
    PlayStation build too.

26. **`source/system/main.cpp` (`Port_RegisterGameGlobals`, `--seed`)** -
    `main()` starts by handing the shim the addresses of `MainRam.RamUsed`,
    `MemNodeCount`, `invincibleSponge` and the four prim-pool pointers
    (`Port_RegisterGameGlobals`, `port/psyq/host/diag.cpp`).  The prim-pool
    watch in `port/psyq/gpu/gp0.cpp` reads through that registry instead of
    `__attribute__((weak))` externs, and the `[mem]` watch, `[summary]` and
    `--invincible` use it too; the shim-only unit exes never register, so
    every pointer stays NULL there.  Two new one-line externs
    (`MemNodeCount`, `invincibleSponge`) sit in the existing PC-only block.
    `InitSystem()`'s `setRndSeed(VidGetTickCount())` gains a
    `!PSX_MIPS_ASM` arm that takes `Port_BootSeed()` (`--seed` /
    `SBSP_SEED`) when one was given - the `Port_BootLevel` pattern
    (entry #16).  The retail seed is not a clock: `VidGetTickCount()`
    returns the vblank count the last `VidSwapDraw` stored, and the only two
    swaps before `InitSystem` (in `VidInit`) run before `VidVSyncCallback`
    is installed, so it is 0 on every boot, PlayStation included - an
    unseeded run is reproducible as it stands.  Since issue #58 the hook
    lives in `host/seed.cpp`: `--seed`/`SBSP_SEED`, else a replayed
    recording's `# seed`, else it answers 0 and the retail arm decides -
    once, so the `--record-pad` header (which may ask first, the boot pumps
    before line 210) and the game agree, and a recording made with a seed
    replays without one.  The game arm is unchanged.  The registration
    also hands over `&s_randomSeed` (`utils/utils.cpp`, the RNG state) -
    appended to the existing call's last line, so the PlayStation
    preprocessor's line numbering is untouched - for the `rng=` field of
    every `# epoch` ("Replaying a tester session").

27. **`source/system/asmport.h` (scratchpad guard bytes)** - the PC-only
    `PORT_Scratchpad` declaration grows by `PORT_SCRATCHPAD_GUARD` (16)
    bytes, matching the definition in `port/psyq/api/arena.cpp`, which
    seeds them with `0xA5`.  `SCRATCH_RAM` users see the same 1KB; the
    shim's `Port_MemWatch` (`host/diag.cpp`, every vblank) reports
    `[mem] LEAK scratchpad overrun` once if a guard byte ever changes.
    There is no scratchpad allocator to measure usage against, so this
    is an overrun canary, not a percentage.  Same watch: `RamUsed`
    high-water (`SBSP_MEM_LOG=1`) and a one-shot `[mem] WARNING` at
    224/256 `MemNodeCount`.  Header-only change inside the block the
    PlayStation build skips.

28. **`source/game/game.cpp` (`SBSP_AUTOPLAY` hooks)** - three arms, each
    with a `#line` re-sync (two `SYSTEM_DBGMSG` sites follow them; the
    re-syncs were retired in entry 65):
    - `initLevel()`, after the retail bonus-level timer block: `finish=N`
      arms that same `m_levelHasTimer`/`m_timer` path for *every* level,
      so the unmodified countdown in `think_playing()` (beeps, then
      `s_levelFinished`) ends the level N vblanks after play starts - no
      new finish logic.  `lives=N` / `continues=N` write
      `CGameSlotManager::getSlotData()->m_lives/m_continues` directly
      (public `typedef struct`, the idiom `game.cpp:319` already uses) -
      once, at the first `initLevel()`: game over -> continue -> Map ->
      level runs `initLevel()` again, and re-writing there would make
      continues inexhaustible, so the shim's accessor returns -1 after
      its first answer.  (A plain death goes through `respawnLevel()`,
      not `initLevel()`.)
    - the level-finished block, after the hi-spatula-count check:
      `spatulas=all` records every spatula in the save slot
      (`setSpatulaCollectedCount(total,total)`) - slot bookkeeping only,
      the player's carried count is untouched.  Levels 1-4 only (issue
      #58): a bonus level has no spatula slot, its index
      `(chapter-1)*4+4` is the next chapter's first level - and chapter
      5's runs off the 20-byte array into the kelp-token flags - and the
      `ASSERT(_level<=NUM_LEVELS_WITH_SPATULAS)` is off by one, so
      nothing else would have said.  Retail never gets there: kelp
      tokens go through `collectKelpToken`, not `addSpatula`.
    - `think_playing()`, after the timer block: `die=N` calls the public
      `CPlayer::dieYouPorousFreak()` when the shim's
      `Port_AutoplayDie(m_player->isDead())` says so - one death per
      observed death->respawn cycle, so N is exactly N life-losses and
      game-over is reached through the retail `pmdead.cpp` path.  The
      same arm holds the `finish=N` countdown at N while the player is
      dead and clears any finish it fired during the death sequence: a
      level is never recorded as completed by a dead player, and the
      respawned attempt gets the full N again.
    Parser and accessors: `port/psyq/host/autoplay.cpp`; prototypes in
    `asmport.h`.

29. **`source/gfx/animtex.cpp` (`CAnimTex::GetSpeed`/`SetSpeed` on an empty
    list)** - first bug found by the Tier 1 campaign route.  `CLevel::init`
    (`level.cpp:263-267`) calls `CAnimTex::SetSpeed(-4)` when the game
    scene reports chapter 5 level 4 or 5, and it still does during the
    CH5FINISHED FMA (the FMA scene loads level 25 but `GameScene`'s level
    number is the level just finished).  That level has no animated
    textures, so `AnimTexList` is NULL and `ThisTex->Speed=Speed` writes
    to address 0xC.  On the PlayStation that is kernel RAM and the write is
    silently absorbed; on PC it is an access violation
    (`[crash] ... scene=FMA:CH5FINISHED`, deterministic, 64 vblanks after
    the scene opens).  Both accessors now return early on a NULL list in a
    `!PSX_MIPS_ASM` arm; `hcswitch.cpp:116` (`SetSpeed(-GetSpeed())`) is
    the other caller and gets the same protection.  `#line` re-synced
    (ASSERTs follow in the same file); both re-syncs were retired in entry
    65.

30. **`source/system/main.cpp` (`--language` / `SBSP_LANGUAGE`)** -
    `InitSystem()`'s `TranslationDatabase::loadLanguage(ENGLISH)` gains a
    `!PSX_MIPS_ASM` arm that loads `Port_Language(ENGLISH)` instead
    (`port/psyq/host/args.cpp`: a name `english swedish dutch italian
    german` or the `locale/textdbase.h` enum index 0-4; the argument wins
    over the environment; a bad value warns and keeps ENGLISH).  Prototype
    in the PC-only block of `asmport.h`.  No `#line` arm: the only
    `__LINE__` user below it in this file is the `USE_SCREEN_UTILS` ASSERT,
    which the CD build compiles out (entry #15) - and the SHA-256 guard
    agrees.  Three truths worth knowing before reaching for the flag:
    - boot is the only `loadLanguage` the game ever reaches.  The save
      restore (`memcard/saveload.cpp`) re-applies the slot's `m_language`
      only under `if(!TranslationDatabase::isLoaded())`, which is never
      true after boot - so no "re-apply after `DoAutoLoadPC`" exists or is
      needed;
    - the shipped data is English in every slot: `data/translations/`
      `swe/dut/ita/ger.dat` are header-only stubs and the build fills
      every language from `text.dat`'s `eng=` lines, so the five built
      `.dat` files are byte-identical.  The flag proves the load path
      (`[args] language: german (4)`, a clean boot through the GERMAN
      `FileEquate`), not a visible translation;
    - speech has no language dimension: one `TRACK1.IXA` serves both
      territories and `CXAStream::SetLanguage` (`sound/cdxa.h`) has no
      caller - it stays uncalled.
    The `language=` key of the M8 PR-3 `sbsp.ini` must feed
    `SBSP_LANGUAGE` (precedence: argument > environment > ini); nothing
    else changes here.

## Game-source changes (M9)

The x64 PC build (`SBSP_PC64`, clang-cl `x86_64-pc-windows-msvc`).  Same
rule as ever - the PlayStation build stays hash-identical - met here
mostly by *same-line* edits through macros whose non-x64 expansion is the
original token sequence, so no line moves and only one `#line` arm was
needed (#32, retired in entry 65).  The 32-bit PC builds are unchanged too: their
`[scene]`/`[frame]` streams before and after this batch are identical.

31. **`tools/Data/include/dstructs.h`, new `tools/Data/include/fptr.h`,
    `source/utils/utils.h` (`RELOC_PTR`), `source/level/level.cpp`,
    `source/level/layerback.cpp`, `source/gfx/actor.cpp`** - the pointer
    fields of the file-overlay structs.  MkLevel / MkActor `fwrite`
    `sLevelHdr`, `sLayerShadeHdr`, `sSpriteAnimBank`, `sSpriteAnim` and
    `sSpriteFrameGfx` whole, each pointer member holding a 4-byte file
    offset that the loader relocates in place
    (`X->F=(T*)MakePtr(Base,(int)X->F)`).  The tools are prebuilt 32-bit
    binaries, so the format is fixed: the 14 members are now declared
    `DPTR(T) name;` - `T *` everywhere except under `SBSP_PC64`, where it is
    `FPTR<T>`, a POD holding the 32-bit *address* (not an arena offset:
    every loaded file lives in the arena, which sits below 1GB, so the
    address zero-extends back exactly and 0 stays NULL - `actor.cpp` tests
    `PAKSpr` for a blank frame before relocating it).  One conversion
    operator, to `T*`, carries every read site (`[]`, `+`, `!`, `if()`,
    copies to raw pointers, arguments) through the built-in operators.  The
    14 relocation lines became `RELOC_PTR(X->F,T,Base);`, which expands to
    the original expression off x64 and to `.set(...raw())` on it;
    `actor.cpp`'s `(u32*)Actor->ActorGfx->Palette` became
    `(u32*)(u8*)...` (a C-cast to an unrelated pointer type cannot go
    through the conversion operator; a no-op elsewhere).
32. **`source/locale/textdbase.cpp` (`TransHeader`)** - the one overlay
    struct outside `dstructs.h`: a count and a table of `char *` that
    `relocate()` fixes up with `(u32)ptr+(u32)this`.  `TRANS_PTR` /
    `TRANS_RELOC` are defined in a block above the struct (the originals
    off x64, `FPTR<char>` and `.set((char*)this+raw())` on it) and the two
    lines use them.  The block adds lines above the file's ASSERTs, whose
    `__LINE__` the PlayStation build bakes into Spongey.cpe, so the off-x64
    arm ends in a `#line` that restores the original numbering - gated on
    the MIPS compiler alone (`mips` / `__mips__`, as `vsprintf.h`), since
    the 32-bit PC builds carry no byte-identity contract and want true
    line numbers in their ASSERT messages and PDBs.  The file's
    `ABI_CHECK` on `TransHeader` (`abi_check.h`, shared with
    `port/abi/abi_check.cpp`) sits at the very end for the same reason.
    Entry 65 retired the `#line`; the `ABI_CHECK` stayed where it is.
33. **`source/system/vsprintf.h`, `vsprintf.cpp` (varargs)** - the
    hand-rolled `__va_start` / `__va_arg` ("stdarg defs from MSVC", 1999)
    walk the stack from `&v`, the i386 convention; x64 passes the first
    four arguments in registers.  Any non-MIPS compiler now gets
    `<stdarg.h>` behind the same names (gated on the compiler's `mips`
    predefines rather than `PSX_MIPS_ASM`: it is an ABI matter, and
    `PSX_NO_ASM` must not switch it on a PlayStation).  With real `va_arg`
    a `short` must be fetched as the `int` it was promoted to
    (`__va_arg_short` / `_ushort`; the originals on MIPS), and `%p` goes
    through `uintptr_t` (`__va_arg_ptr`), which `number()` carries whole:
    its `num_t` is `long long` under `_WIN64`, where `long` is 32 bits, so
    a 64-bit address prints in full (16 hex digits).  Off `_WIN64` `num_t`
    is the `long` the 1999 code named.  Only `__writeDbgMessage` uses any
    of it.
34. **`source/mem/memory.h`, `memory.cpp` (heap alignment)** -
    `MemAllocate` rounded every block to 4 bytes behind a 4-byte length
    header, so every `new`ed object sat on a 4-byte boundary: wrong for
    8-byte pointers, and clang assumes `operator new` returns 16-aligned
    storage on x64.  `MEM_ALIGN` (4; 16 under `SBSP_PC64`) is now the
    rounding *and* the header size, `MEM_ROUND()` replaces the three
    `(TLen+3)&0xfffffffc`, and the DEBUG guards are `MEM_NUM_GUARDS` ints
    (2; 4 on x64, so header + head guard is still a multiple of 16).  The
    arena base is 16MB-aligned and every length carved from it is a
    multiple of `MEM_ALIGN`, so alignment holds by induction.  Off x64
    every expression folds to the constant it replaced - which is also why
    the 32-bit `RamUsed` numbers (`[summary]`, `# epoch ram=` markers,
    route ceilings) did not move.  On x64 they are larger (DEBUG campaign
    `peak_ram` 1,319,248 against 1,287,020) and still far under the
    ceilings.
35. **`source/gfx/prim.cpp:45`, `source/system/except.cpp` (pointer/int
    casts)** - the only sites the x64 compile flagged
    (`-Wpointer-to-int-cast` / `-Wint-to-pointer-cast` are deliberately
    not on the suppression list): `(int)ptr` became `(int)(size_t)ptr` and
    `(int *)i` became `(int *)(size_t)i`, the `prim.h` spelling.  Identical
    code on a 32-bit target.  `PrimDisplay`'s overflow test still compares
    truncated addresses, which is exact below 2GB; `except.cpp` is the
    PlayStation exception screen (a MIPS register dump) and is never
    entered on PC.  Comment only, same line count: `gfx/prim.h`'s
    portable-branch NOTE now states the real prim-tag constraint (issue
    #14) - 24 bits reach 16MB, so the OT and its prims must share one
    16MB-aligned window, whatever the pointer width.

### EUR build (M8 PR 2)

`port/CMakePresets.json` has `eur-debug` / `eur-final` beside the USA
`debug` / `final` (`SBSP_TERRITORY=EUR` -> `-D__TERRITORY_EUR__`, headers
from `out/EUR/include`, data from `out/EUR/cd` - one data build serves
both variants since PR 3, see "Host shell" below).  Build the data first -
`port/build-data.cmd eur` (the preset words and the two-word `EUR DEBUG`
form still work) -
then `port/build-pc.sh eur` (`test eur`, `soak eur`); `all` / `test` /
`soak` without a territory cover all four trees.  `out/EUR` is regenerated, not
copied: `makefile.gfx` has no territory conditional, but the translation
step emits the `STR__*` enum of `trans.h` (and the string ids inside
BIGLUMP) in a different order on every run, so an exe must always pair with
the include directory it was compiled against - which the presets
guarantee.  (`build-data.sh` also now defaults `COMSPEC`: `MkActor.exe`
packs through `system("lznp ...")`, and an MSYS2 shell started without a
console lacks the variable, failing every actor with a bare "Could not
open temp Pak file Actor.Pak".)

What the territory changes on PC - everything else is the same code:

- **50 Hz.**  `vid.cpp`'s `SetVideoMode(MODE_PAL)` retimes the pump
  (`Port_SetVBlankHz(50)`); the XA/STR sector clocks (exactly 3 sectors
  per vblank), RCnt2 and the audio dump all divide by the live rate.
  `GetVideoMode()` answers from that rate (`Port_VBlankHz`) instead of a
  hardcoded NTSC, `[pace]` prints `hz=` over a 250-vblank window, and
  `getOneSecondInFrames()` is 50.  Scene-relative pad-file offsets count
  frames, so the USA routes run unchanged; `run_tier.py --territory EUR`
  (what the EUR tree's ctest passes) selects the EUR-only routes and the
  `# eur ...` header lines.
- **XM_PAL.**  `sound/xmplay.cpp` initialises the sequencer at 50 ticks/s
  from the territory macro, independently of `SetVideoMode`, so
  `XM_OnceOffInit` cross-checks the two and prints `[xm] WARNING` (a
  forbidden tier tag) on a mismatch; `xm_test` proves both directions.
- **2D tile margin.**  `level/layertile.cpp` has no PC arm, so the EUR
  build takes retail EUR's `SCREEN_TILE_ADJ_H=2` (23 rows, +32 TSPRTs per
  2D layer); the 3D layer's margins are entry #18's PC arm in both
  territories.  (Follow-up, not this PR: the USA window shows the same
  full 256 lines a PAL set did, so `ADJ_H=1` may leave a one-line gap at
  some scroll phases.)
- **PLAY TRAILER.**  The EUR main menu's third item (`frontend/maintitl.cpp`,
  `fmvad.cpp`) plays `DEMO.STR` (`FMV_DEMO`, `FILEPOS_DEMO_STR` - the
  six-entry `FILEPOS_MAX`); the virtual disc and `build-data.sh` already
  carried the file for both territories.  `port/tests/routes/play_trailer.pad`
  (`# territory EUR`, part of `--fast`) drives it and requires
  `# min-frames` distinct display CRCs.
- **Memory-card name.**  Saves are `BESLES-03704*` (`memcard/memcard.h`)
  instead of `BASLUS-01352*`, in the same `card0.mcd`; `memcard.cpp`'s
  card scan matches the first 12 characters, so each territory sees only
  its own saves and both sets coexist in one image.

Documented no-ops on PC: `ScreenYOfs=16` (`vid.cpp`) and the FMV
`TerrOfs` (`fmv/fmv.cpp`) only move `DISPENV.screen.y` - the CRT
placement, which the shim records (`gpu_core.h screenY`) and never uses.
The framebuffer is 512x256 in both territories (`vid.cpp` asserts it) and
the display CRC / BMP dumper read the DISPENV rect only, so a `[frame]`
CRC cannot see the PAL letterbox shift; that is why the trailer route's
oracle is "many distinct frames", not a mid-movie CRC.

### Host shell (M8 PR 3)

No game-source change: everything below is shim-side (`port/psyq/host`,
`port/psyq/vk`, `port/psyq/cd`), so the M8 entry numbering stays at #30
and the PSX build is untouched by construction.

**Data once per territory (issue #35).**  `makefile.gfx` has no `VERSION`
conditional, so a DEBUG and a FINAL data build are byte-identical.
`port/build-data.sh <usa|eur>` still runs the vintage make into a PSX tree
(`out/<T>/<V>/version/CD`, `VERSION` defaulting to DEBUG and only settable
by the two-word form) and then stages the six CD files once into
`out/<T>/cd/`.  `cd.cpp`'s `resolveDataRoot` walks an ordered candidate
list on every directory build - `SBSP_DATA_DIR` verbatim (never fallen
through: `xa_test` points it at a directory that does not exist on
purpose), `data\` beside the exe, `out/<T>/cd`, then the PSX tree for data
built before #35 - and `CdInit` prints `[cd] data: <root>` or lists every
candidate it tried.  `build-pc.sh check_data` and the CMake warning gate
on `out/<T>/cd/BIGLUMP.BIN`.

**sbsp.ini (`host/ini.cpp`).**  Lives beside the exe (`Port_ExeDir`), the
one place a tester looks and the thing that makes an unpacked folder
self-contained; `--ini` / `SBSP_INI` names a different one, and there is
no search path beyond those two - nothing shipped with the file anywhere
else, so there is nothing to be compatible with.
The save directory is a separate question (`Port_SaveDir`,
`host/hostpath.cpp`): `SBSP_SAVE_DIR` verbatim, else `saves\` beside the
exe if that directory exists (the zip layout), else `%APPDATA%\SBSPSS`.
Every key is the ini spelling of an `SBSP_*` variable and loading is
`_putenv` for each key whose variable is unset, so the precedence
**argument > environment > ini** costs the consumers nothing (they all
`getenv` lazily).  `args.cpp` therefore loads the ini *after* its
argument pass and reads `SBSP_BOOT_LEVEL/SEED/LANGUAGE` after that.  The
key set is a whitelist shared with the default writer - the harness
switches (`SBSP_UNCAPPED`, `SBSP_EXIT_AFTER`, `SBSP_PAD_FILE`...) have no
ini spelling, so a stray line can never turn an interactive run into a
scripted one.  A harness run (`Port_HarnessRun`) writes no defaults, and
since issue #58 a run with scripted input (`--pad-file`/`--pad-script`,
which every `run_tier.py` run is) reads only an explicit `--ini` - not
even the file beside the exe - so its key caps, language and prompt icons
cannot depend on the tree it runs from (`run_tier.py` treats an
`[ini] loaded` line as a failure); a live `--uncapped`/`--exit-after` run
still loads it.  Its temp `--save-dir` keeps the card
out of the developer's own (`sbsp_headless`, an interactive run as far as
`args.cpp` can tell, gets a private `SBSP_SAVE_DIR` and `SBSP_INI` for
that).  Argument twins: `--ini`,
`--window`, `--scale`, `--vsync`, `--volume`, `--set key=value`; the
env-only `SBSP_ASSERT_CONTINUE` / `SBSP_MEM_LOG` gained `--assert-continue`
/ `--mem-log`.  Keys: `window` (`WxH` | `fullscreen`), `scale`, `vsync`,
`audio_device`, `audio_buffer_frames`, `volume`, `key_<button>` x14,
`pad_deadzone`, `rumble`, `pause_on_focus_loss`, `language`, `data_dir`,
`save_dir` (no longer circular now that the file is not in the save
directory).
`ini_test` pins the parser, the precedence rule and the defaults
round-trip.

**Presenter.**  `vk/viewport.cpp` (`Port_ViewportRect`, pinned by
`viewport_test`) replaces the inline 4:3 arithmetic: `fit` is the M2
letterbox, `integer` a whole multiple k of the display's line count at
4:3 width (the 256-line frame at k=3 is 768x1024 - horizontally exactly 2
pixels per source pixel; PS1 pixels are not square, so only the vertical
factor is integral) falling back to fit below k=1, `stretch` the whole
window.  `vsync=0` asks for MAILBOX, then IMMEDIATE, else keeps FIFO and
says so (`[host] present mode:`); `vkGetPhysicalDeviceSurfacePresentModesKHR`
joined the loader list.  Emulated time never waited on the display in any
mode (timeout-0 acquire).  `window=` sets the initial size (default
1024x768, three lines per PS1 line) or starts borderless fullscreen;
`Alt+Enter` toggles it at run time (`SDL_SetWindowFullscreen`, no
exclusive mode), and `keyboardMask` returns nothing while Alt is held so
the chord cannot press START.

**Pause on focus loss.**  `SDL_EVENT_WINDOW_FOCUS_LOST/GAINED` set a flag
in `window.cpp` (never for a harness run - its window is nobody's and its
vblank budget is the oracle).  `Port_Pump` asks `Host_PausePoll` after
its re-entrancy guard: while paused it waits for events 100 ms at a time,
repaints at ~10 Hz and returns without a vblank, so no callback, input
frame, memory watch, frame CRC or exit-after fires - game time stops.  On
the resume edge the pump assigns `g_vblankBase = g_vblank` and re-stamps
`g_qpcBase` (not via `wallVblank()`, which is by then far ahead), so the
game continues from the frame it stopped on with no `MAX_PENDING_VBLANKS`
catch-up burst; the audio device is paused across the edge
(`Host_AudioPause`, else the SPU drones on its last voice state - a
title-bar drag, which stalls the pump inside `SDL_PollEvent`, gets the
same pause and rebase through an event watch since issue #63), the
watchdog thread resets its stall count while `Port_Paused()`, and
`[summary]` gains `paused=<seconds>`.  The M3 invariants (one vblank per
pump, no nesting, backlog rebased not skipped, `Port_NowSeconds` off the
fixed origin) are untouched.  A paced CD read counts emulated vblanks
(issue #67), so it waits out a pause with the game.

**Input / audio knobs.**  The keyboard map is now one table in
`input.cpp` (`Port_InputBindKeys` from `SBSP_KEY_<BUTTON>` via
`SDL_GetScancodeFromName`, bad names keep the default and say so);
`pad_deadzone` (percent, default 15) centres a stick inside it; `rumble=0`
returns before the motors are ever armed; `audio_device` matches part of
a playback device name (case-insensitive, the list is printed on a miss),
`audio_buffer_frames` is the `SDL_HINT_AUDIO_DEVICE_SAMPLE_FRAMES` hint
set before the open, `volume` is `SDL_SetAudioStreamGain` on the host
stream (the game's own `SpuSetCommonMasterVolume` keeps driving the SPU
mixer).  `pad_test` covers the dead zone, the name parsing and rumble=0.

**Tester zip.**  `port/package.py [--territory usa|eur] [--build]`
(`port/package.cmd` runs it with MSYS2's python3, sidestepping the
Microsoft Store `python` alias stub some machines have on the PATH)
preflights the two exes and the six data files (LFS-pointer and
2336-multiple guards), stages `sbsp.exe` (FINAL), `sbsp-debug.exe`,
`data\`, an empty `saves\`, `port/package/README.txt` and
`run-test-session.cmd` under `port/build/package/` and zips them.  The
session script snapshots the card, runs `sbsp-debug.exe --record-pad
--assert-continue --mem-log` with stdout and stderr in separate files (the
harness rule), copies `sbsp.ini` into the session folder before the game
starts - it is read once, at boot - or, on a first run that has none yet,
the defaults the game wrote at boot (a replay passes it with `--ini` - see
"Replaying a tester session"), and prints the exit code and `[summary]`.

### CI + clang-cl (M8 PR 4)

No game-source change again: the PS1 sources compile unmodified under
clang-cl, so the M8 entry numbering stays at #30 and the PSX build is
untouched by construction.  What the PR adds is a second toolchain for the
same tree, PDBs for the first one, and CI that runs both.

**`SBSP_CODEVIEW` (MinGW PDBs).**  `-gcodeview` (gcc 15+) puts CodeView
records in the objects and `ld --pdb=` (binutils 2.39+; empty name =
`<exe>.pdb`) collects them, so Visual Studio and WinDbg debug the MinGW
exe with source and locals.  Verified by loading `sbsp.pdb` through
dbghelp (`SymFromName` + `SymGetLineFromAddr64` resolve `main`,
`Raster_Triangle`, `CdInit` to file:line).  Two quirks: llvm-pdbutil
rejects ld's PDB ("DBI file info substream not aligned") although the
Microsoft reader takes it, and ld prints four non-fatal `undefined
reference to __ZZN9CCDFileIO9ReadAsyncER11sASyncQueueE5Error` lines
against `.debug$S` (gcc emits an S_LDATA32 for a function-local static
whose symbol it then never defines).  `SBSP_CODEVIEW=1 port/build-pc.sh
debug` or `-DSBSP_CODEVIEW=ON`; off by default because gdb wants DWARF.

**Portable spellings (`host/compiler.h`).**  Every compiler-specific
construct the shim had lives in one header: `PORT_EARLY_CTOR(fn)` is
`__attribute__((constructor(101)))` on GNU and a function pointer placed
in the `.CRT$XCT` initializer slot under `_MSC_VER` (the CRT walks
`.CRT$XCA..XCZ` in order; compiler-generated static constructors are
`.CRT$XCU`, so XCT runs first - proven at -O2 under clang-cl, where the
pointer is also marked `used` so the optimizer cannot drop an
unreferenced internal global); `PORT_NORETURN` is `__declspec(noreturn)`
/ `__attribute__((noreturn))`.  `PORT_Scratchpad` is `alignas(16)`; the
`PSYQpause()` shadow falls back to `__debugbreak()` where `__builtin_trap`
does not exist.  The two whole-archive links use CMake's
`$<LINK_LIBRARY:WHOLE_ARCHIVE,sbsp_game>` (= `--whole-archive` on GNU ld,
`/WHOLEARCHIVE:` on lld-link).

**clang-cl toolchain (`cmake/clangcl-toolchain.cmake`, presets
`clangcl-debug` / `clangcl-final`).**  `--target=i686-pc-windows-msvc`,
lld-link, llvm-rc; inside a vcvars prompt the INCLUDE/LIB environment is
used, outside one the newest VS 2026/2022 MSVC toolset and Windows SDK are
globbed and passed as `/vctoolsdir` `/winsdkdir` `/winsdkversion` to
clang-cl and as `/libpath:` to lld-link (CMake drives the linker
directly, so the driver cannot derive them).  `cmake/deps_vc.cmake`
fetches the official `SDL3-devel-<ver>-VC.zip` (SDL3.lib + SDL3.dll - no
static lib, so `sbsp_exe_link` copies the DLL beside each exe via
`$<TARGET_RUNTIME_DLLS>`) and Khronos `Vulkan-Headers` at the tag matching
MSYS2's `VK_HEADER_VERSION` (350) into `port/build/deps`, pinned by
SHA-256.  Flag spellings the frontend decides (`SBSP_MSVC`): `/Z7 /O2 /MT
/EHs-c- /GR-` and `/clang:-std=gnu++98 /clang:-fpermissive
/clang:-fno-builtin /clang:-fno-strict-aliasing /clang:-idirafter<dir>`;
`-Wno-<x>` passes through unchanged but `-Wall` must be `/W3` - to
clang-cl a bare `-Wall` *is* `/Wall`, i.e. `-Weverything`, and a
`/clang:-Wall` is appended after every `-Wno-`, undoing them.
`_CRT_SECURE_NO_WARNINGS` silences the CRT's `fopen`/`getenv` advisories
(the `_s` forms are not portable to MinGW).

**The game under clang-cl** (the stretch goal) needed three things, none
in `source/`: `_CRT_NOEXCEPT=throw()` for the game target, because the
UCRT headers spell their exception specifications `noexcept` for every
C++ dialect and gnu++98 has no such keyword (corecrt.h lets the user pick
the spelling first); `StCdIntrFlag` defined with C++ linkage in
`str_stream.cpp`, because fmv.cpp declares it as a plain `extern long` -
one symbol under the Itanium ABI (global variable names are not
mangled), two under MSVC's; and a linker alias
`/alternatename:?SinTable@@3QBFB=?SinTable@@3PAFA`, because mathtab.h
declares `extern const s16 SinTable[1024]` and sincos.cpp defines it
non-const - the same one-symbol/two-symbols story, resolved at link time
rather than with a `!PSX_MIPS_ASM` arm while the MinGW exe is the one
that ships.  Two clang-only warning classes joined the game's suppression
list (`-Wnonportable-include-path`: case-mismatched `#include`s, 1060 of
them; `-Wshift-negative-value`: `(-1)<<n` in pcart/pghost).  With those,
`sbsp.exe`, `sbsp_headless.exe` and all fifteen unit exes build with 0
warnings and the `unit` and `playthrough` ctest labels pass on the
clang-cl tree.  `SBSP_BUILD_GAME=OFF` still drops the game targets for a
shim-only configure.

**CI (`.github/workflows/build.yml`).**  The MinGW job now installs
`mingw-w64-i686-python` and runs `ctest -L unit` then `ctest -L
playthrough` (every route/level's stderr goes to `<build>/tier-logs`,
uploaded on failure); a new `clangcl` job builds the same tree with the
runner's own cmake/ninja/python, its LLVM and Visual Studio (2026 on
today's windows-latest), no MSYS2 at all,
and runs both labels - `continue-on-error` while the toolchain is young.
(No longer advisory: since #41 / PR #73 a clangcl failure fails the run.)
The MSYS2 SDL3 URL pin stays (the mirror still serves the file); the
durable escape from the shrinking mingw32 index is the clang-cl route.

### x64 build (M9 PR 1)

The shim-side half of the x64 exe; the game-source half is entries #31-#35
above.

**Toolchain.**  `cmake/clangcl-toolchain.cmake` takes `SBSP_ARCH` (`x86`
default, `x64`): it picks `CMAKE_SYSTEM_PROCESSOR`, the target triple
(`i686-` / `x86_64-pc-windows-msvc`) and the leaf of the three lld-link
`/libpath:` directories.  The variable is listed in
`CMAKE_TRY_COMPILE_PLATFORM_VARIABLES` - the toolchain file is re-read
inside every `try_compile` project, which does not otherwise see the cache
and would have probed the compiler as x86.  Inside a vcvars prompt of the
other architecture the configure stops (`VSCMD_ARG_TGT_ARCH`) rather than
link against that prompt's `LIB`.  (Since #41 / PR #73 that is a warning
instead: the toolset, SDK and `/libpath:` dirs are always named
explicitly, and lld-link searches `/libpath:` before `LIB`.)
Presets `clangcl-x64-debug` /
`clangcl-x64-final`; `build-pc.sh clangcl64` (build, `test`, `soak`).
`deps_vc.cmake` needed nothing: the SDL3 VC package carries `lib/x64` and
its config picks by pointer size, and the Vulkan headers have no
architecture.  The `/alternatename` alias for `SinTable` is the same
string on x64: MSVC mangles a global array as a pointer to its element
type, and that outermost pointer carries no `E` (`__ptr64`) qualifier.

**`SBSP_PC64`** is defined for the game target (and `abi/abi_check.cpp`)
when `CMAKE_SIZEOF_VOID_P` is 8, never for the shim, the data tools or the
PlayStation build.

**The shim on x64** built with 0 warnings as it stood - it was written
against `uintptr_t` / `size_t` / `ptrdiff_t` throughout - and hit one link
error: `EnterCriticalSection`.  The PSY-Q function (libapi: disable
interrupts, no arguments) and the Win32 one never met on i686, where
kernel32's is stdcall and decorated `_EnterCriticalSection@4`; x64 has one
calling convention and no decoration, and the static CRT drags kernel32's
import member in, so lld-link saw the symbol twice.  The
`port/include/libapi.h` shadow renames the PSY-Q one to
`psyq_sdk_EnterCriticalSection` on every PC build - declaration and
callers alike, the `rename` / `_get_errno` trick without the `#undef` -
and `api/libapi_stubs.cpp` defines it under that name.  The rename is
unconditional rather than keyed on `_WIN64` or `SBSP_PC64`, so the
declaration and the definition can never disagree on the predicate; on
i686, where the two symbols never collided, it is merely harmless.

**The CD ready callback** was the one behavioural x64 bug, found by the
A/B rather than the compiler: on the `gameover_continue` route the x64
exe never left the Continue screen.  libcd types the callback
`void (*CdlCB)(u_char, u_char *)`, but the game's handler is
`XACDReadyCallback(int Intr, u8 *)` cast to it (`sound/cdxa.cpp`) and
switches on all 32 bits of `Intr`.  MIPS and i686 hand a `u_char` over as
a full zero-extended word; the x64 ABI leaves the upper bits of the
register undefined, so the handler missed `CdlDataReady`, never saw the
ID-352 terminator, and the speech "played" forever.  `cd/xa_stream.cpp`
now calls the handler as `(int, u_char *)`.  `CdlCB` is the only SDK
callback type with a sub-`int` parameter that the shim invokes.

**Arena.**  `api/arena.cpp` keeps its 16MB-aligned probe below 1GB, which
a 64-bit process satisfies as easily as a 32-bit one - so the 24-bit prim
tags (`gfx/prim.h`, `gpu/gp0.cpp`'s `window | addr24`) needed nothing.
What x64 loses is the "any base" fallback: `VirtualAlloc(NULL)` returns a
base above 4GB there, which neither the prim tags nor the `FPTR` fields
(#31) survive, so the x64 build aborts with a message instead.
`host/fptr_fail.cpp` is where an `FPTR::set()` of a pointer above 4GB
lands (`[shim] FPTR: ...`, exit 11).

**`abi/abi_check.cpp`** joins the game library on every PC build:
negative-array-size checks (gnu++98 has no `static_assert`) that the five
pointer-bearing overlay structs and the pointer-free ones around them
still have their on-disc sizes, compiled with the game's own flags.  An
x64 build that lost `SBSP_PC64`, or a new raw pointer member in
`dstructs.h`, fails to compile instead of reading every file at the wrong
offsets.

**CI.**  The `clangcl` job is a two-entry matrix, `clangcl-debug` and
`clangcl-x64-debug` (both advisory): configure, build, `ctest -L unit`,
`ctest -L playthrough`.  (Not advisory since #41 / PR #73.)

### x64 A/B (M9 PR 2)

No game-source change.  The x64 exe is proven against the 32-bit one by
three oracles, `port/build-pc.sh parity64 [usa|eur] [debug|final]` (the
territory word since issue #39, below):

1. **Streams** - `run_tier.py --compare-frames` (M8 PR 5): every Tier 1
   route and Tier 2 level, `[scene]` + `[frame]` CRC lines identical.
2. **Cross-exe replay** - `--keep-artifacts DIR` makes the first exe keep
   each passing route's `--record-pad` recording; `--replay-from DIR`
   makes the second exe replay those instead of playing the routes.  The
   recording's `# epoch` markers carry the display CRC every 300 vblanks
   and the game checks them itself (`[replay] desync`, exit 13) - unless
   the recording's `# render` revision is not the exe's (issue #60), or,
   across build types, while the pause menu is up.  They
   also carry `RamUsed`, which is *not* comparable across ABIs (bigger
   objects, 16-byte heap granularity): recordings now start with
   `# abi ptr=<4|8>` (absent = 4), and `host/input.cpp` skips the ram half
   of the check - only that - when the recording's pointer size is not the
   exe's, saying so once (`[input] cross-ABI recording ...`).  Since
   issue #67 `# build debug|final` follows it and does the same across
   build types (RamUsed differs between DEBUG and FINAL too).  Since
   issue #58 the header goes on with `# seed` (only when the run was given
   one) and `# pace`, `# prompt` lines mark the prompt-icon device
   switches, and each epoch also carries
   the game's RNG state (`rng=`, compared across ABIs) - "Replaying a
   tester session", below.  The full header, in order: `# abi`, `# build`,
   `# render` (issue #60), `# seed`, `# pace`, `# loads`.  A replay whose
   epochs would compare none of rng, ram and crc is refused at boot
   (exit 13), and the boot line says which of them are compared -
   "Video fidelity fixes and the renderer revision", below.
3. **Memory card** - the `card0.mcd` a route leaves is kept beside its
   recording and the cross replay's must be byte-identical (the same-exe
   replay of a plain Tier 1 run now compares cards too).  The save structs
   are all `char` (`memcard/saveload.h`, `game/gameslot.h`), so this holds
   by construction; the check is there for uninitialised bytes.

Result (USA, seed 1, clang-cl): DEBUG x64 = x86 on all 9 routes + 25
levels (163,000 `[frame]` lines), cross replay clean in both directions,
cards identical.  FINAL the same except 39 frames of the campaign route
(6858-6897) where the **32-bit** clang-cl FINAL exe omits one sprite at
the screen edge that x64 FINAL, MinGW FINAL and both DEBUG builds draw -
a latent compiler-dependent read in the game, not an x64 matter, left
for the cross-toolchain work (issue #39) together with the frames on
which MinGW and clang-cl differ whatever the pointer size (campaign
463-512 in both variants; Tier 2 level 24 from frame 306 in DEBUG).
(Issue #39 traced the 39 frames to an uninitialised read and found the
other two gone - "EUR clang-cl presets and cross-toolchain identity",
below.)

### x64 in the tester zip (M9 PR 3)

No game-source change.  `port/package.py --x64` adds the clang-cl x86_64
exes to the zip *beside* the 32-bit MinGW pair rather than instead of
them: `sbsp64.exe` (from `build/clangcl-x64-final`), `sbsp64-debug.exe`
(`clangcl-x64-debug`) and one `SDL3.dll` - the first non-static file in the
package, because the official SDL VC package has no static library.  The
MinGW exes are static and never look at it, so the x64 DLL can sit in the
same folder; what must never happen is an exe or DLL of the wrong
architecture getting in from a stale tree, so every PE file's machine
word is checked against what its name promises (`pe_machine`).  USA only
at first; since issue #39 `--territory eur --x64` takes the clang-cl EUR
x64 pair.  Without `--x64` the zip is what it was.

The four exes share `data\`, `sbsp.ini` and `saves\card0.mcd` - everything
is found beside the exe (`cd.cpp`, `hostpath.cpp`) and the save format has
no pointer-size dependence (the A/B above compares cards byte for byte) -
so a tester can move one campaign between them.  `run-test-session.cmd
x64 [final]` records a session on the 64-bit pair; `session.pad`'s
`# abi ptr=8` line says which build made it.  Verified by unpacking the
zip into a scratch directory and booting all four exes from there
headlessly: each finds `data\` beside itself and they agree on the frame
CRC.

### EUR clang-cl presets and cross-toolchain identity (issue #39)

No game-source change.  This is the part of retiring the MinGW build that
removes nothing: the removal itself waits on #39's gates.

**Presets.**  `clangcl-eur-debug` / `clangcl-eur-final` and
`clangcl-x64-eur-debug` / `clangcl-x64-eur-final` are the clang-cl and
clang-cl x64 presets with `SBSP_TERRITORY=EUR`, like the MinGW `eur-*`
pair.  `build-pc.sh clangcl eur` and `clangcl64 eur` name the EUR pairs,
for `test` and `soak` too; without the word (or with `usa`) they are the
USA pairs as before.  Every `*-eur-*` preset is EUR to the data check and
to `soak`'s `--territory` (`territory_of`), and the ctest playthrough tests
already pass `--territory ${SBSP_TERRITORY}`.  `parity64 [usa|eur]
[debug|final]` takes the territory word (USA and DEBUG by default): it
picks `clangcl-<v>` or `clangcl-eur-<v>` and the matching x64 tree, passes
`--territory` to all three legs, so an EUR A/B includes the EUR-only
`play_trailer` route, and writes `build/parity64-<v>` (USA, as before) or
`build/parity64-eur-<v>`.  `package.py --territory eur --x64` takes the EUR
x64 pair.  The MinGW presets and the `base` preset's ninja path stay as
they are until the removal.

**EUR x64 A/B** (seed 1; 10 Tier 1 routes including `play_trailer`, and
25 Tier 2 levels):

| | DEBUG | FINAL |
|---|---|---|
| x64 = x86 `[scene]`/`[frame]`/`[audio]` streams (35 runs, 128,500 `[frame]` lines) | identical | identical |
| x64 replays the x86 recordings (10 routes): desyncs, streams, `card0.mcd` | none, identical, identical | none, identical, identical |
| `build-pc.sh test clangcl eur` / `test clangcl64 eur` | 0 warnings, 25 unit + 3 playthrough on each tree | same |

The USA FINAL A/B's 39 campaign frames (6858-6897, above) do not appear:
the EUR x86 and x64 FINAL campaigns are identical.  They come from an
uninitialised read (below), so whether two exes agree depends on the stale
bytes each one finds; on EUR the 32- and 64-bit FINAL exes draw the same.

**Gate 2: MinGW i686 against clang-cl i686.**  USA, DEBUG and FINAL, seed
1, the determinism set.  The MinGW exe plays every route and level
(`run_tier.py --tier1 --tier2 --no-replay --logs L --keep-artifacts A` on
`build/<v>/sbsp.exe`); the clang-cl exe then plays the same tiers against
those logs (`--compare-frames L`) and replays the MinGW recordings
(`--tier1 --replay-from A --compare-frames L`).  `run_tier.py` holds each
run's `[audio]` line (the CRC-32 of the run's `--dump-audio` PCM, the M5
WAV) like a frame.

| Check | DEBUG | FINAL |
|---|---|---|
| `[scene]`/`[frame]` streams, 9 routes + 25 levels (126,500 `[frame]` lines) | 34/34 identical | 33/34; campaign frames 6858-6869 and 6871-6897 differ |
| `[audio]` lines (the WAV dump) | 34/34 identical | 34/34 identical |
| clang-cl replays the MinGW recordings: streams | 9/9 identical | 8/9; the same 39 campaign frames |
| ... `card0.mcd` | 9/9 byte-identical | 9/9 byte-identical |
| ... `[replay] desync` | on `ram` only, in 4 of 9 routes: campaign (18 epochs), gameover_continue, gameover_final, pause_quit (2 each); rng and crc equal on every epoch; bonus1-5 clean | the same |
| `ctest -L unit` (`gpu_test`, `raster_diff_test`, `fmv_pipeline_test` goldens, `mdec_test`, `spu_test`, `xm_test`, `xa_test` ...) | 25/25 on both exes | 25/25 on both exes |
| two tester sessions recorded on a MinGW DEBUG exe (PR #68's test zip), replayed on both DEBUG exes | streams identical between the exes (22,322 frames), both cards equal to `card-after.mcd`; MinGW replays both clean, clang-cl desyncs on `ram` only in one (33 of 41 epochs, exit 13) | not run |

(The sessions predate `# render`, so their epochs compare rng and ram, not
crc.)  The PR #45 frames on which MinGW and clang-cl differed whatever the
pointer size (campaign 463-512, Tier 2 level 24 from frame 306) are gone;
the floating-point split between the two 32-bit exes (g++ evaluates on
x87, `__FLT_EVAL_METHOD__` 2; clang-cl on SSE2) shows nowhere.  The game
has no floating point, and the shim's only float on the frame path is
`gte/trig.cpp` (the sine table at start-up, `ratan2` through `atan2`).
What differs is two things, neither of them floating point:

1. **`RamUsed` depends on the C++ ABI.**  The Itanium ABI (g++) places a
   derived class's first members in the tail padding of a non-POD base;
   the MSVC ABI (clang-cl) never does.  A temporary allocation log
   (`operator new` and `MemAllocate` printing size and caller; both DEBUG
   exes, campaign route: 16,047 allocations, same order) found 11 call
   sites whose objects are 4 bytes bigger under clang-cl: `CFXBubble`
   (two sites, 144 -> 148: `CFXBaseAnim` ends in `s16 CurrentHeading` and
   two padding bytes, which g++ gives to `CFXBubble::XIdx`), `CFXSteam`
   (384 -> 388), and eight `CNpcEnemy` subclasses from `CNpcEnemy::Create`
   (`CNpcEnemy` ends in `s16 m_drawRotation`): shark man, mother
   jellyfish, sub shark, flying dutchman, iron dogfish, sea snake, shell
   (`u8 m_shellType`) and small jellyfish background.  Each live object
   adds 4 bytes to `RamUsed`, so an epoch's ram check fails while rng,
   crc, every frame and the card agree.  The x64 replay already skips ram
   across pointer sizes (`# abi ptr`); a replay across toolchains needs
   the same, for instance a C++-ABI field in `# abi`.  Until then a #55
   recording (made on the MinGW `sbsp-debug.exe`) replayed on a clang-cl
   32-bit exe exits 13 on ram; on x64 it does not.
2. **The FINAL campaign frames are an uninitialised read.**  They fall in
   level 3-4 (Inside the Whale): a skeletal fish at the top right of the
   opening screen.  `CNpcSkeletalFishEnemy::getFrameShift` animates at
   full speed while `m_chargeTime < getOneSecondInFrames()` and at quarter
   speed otherwise, and `m_chargeTime` is first written when the fish's
   sensor fires (`processSensor`, `processClose`); until then it is
   whatever its heap block held.  DEBUG fills every new block with
   `0x3d3d3d3d` (`mem/memory.cpp`, `USE_MEM_GUARDS`), so DEBUG builds swim
   at quarter speed on every toolchain; FINAL leaves stale bytes.  A
   temporary log in `CNpcEnemy::render` showed the MinGW FINAL fish at
   +64 `m_frame` per frame and the clang-cl FINAL fish at +256, with
   position, rotation, flip and every other input to the draw identical,
   so from 6858 the two exes draw different frames of the swim animation
   (PR #45 read the difference as a missing sprite).  The stale bytes
   differ because the heap history does (item 1's sizes among it).  The
   same read separates DEBUG from FINAL within one toolchain: on Tier 2
   level 13, which boots 3-4 directly, the FINAL fish swims at full speed
   on both toolchains, and the level differs from DEBUG in periodic
   windows (285-337, 542-606, ...) on MinGW and clang-cl alike.
   Initialising `m_chargeTime` is a game-source change and a choice
   between the two speeds; entry 69 makes it, at the DEBUG speed.

Gate 2 ran on USA only; MinGW against clang-cl is not measured on EUR.  The
tester zip pairs the two toolchains on both territories: `package.py`
takes its 32-bit exes from the MinGW trees (`final`/`debug`,
`eur-final`/`eur-debug`) and its `--x64` exes from the clang-cl ones, so
until entry 69, in a zip's FINAL pair (`sbsp.exe`, `sbsp64.exe`), item 2's
fish could swim at a different speed.  The DEBUG pair always agreed (the
`0x3d3d3d3d` fill).

On 2026-10-27 issue #39 replaced the rest of gate 2 with a decision: the
port moves to clang-cl and re-baselines on it, so MinGW recordings are not
carried across the ABI (item 1 stays as measured), and item 2 is fixed
(entry 69).

### Replaying a tester session (issue #58)

Game source: the one-token bonus-level guard in entry #28, and the
`&s_randomSeed` registration in entry #26 (`main.cpp`, `asmport.h`) -
both inside `!PSX_MIPS_ASM` arms and line-neutral.
A `run-test-session.cmd` session now replays.  `session.pad` carries the
left stick (folded into the mask by the game's own `Pad2Digital` rule,
`host/input.cpp stickFold`, so the grammar is unchanged), a button still
held when a scene opens (pressed again in the new scene's terms, since a
scene open releases every entry on replay), the seed when one was given
(`# seed`, `host/seed.cpp`; a tester's session has none and needs none,
see entry #26), the pacing (`# pace capped|uncapped`) and every
prompt-icon device switch (`# prompt <vblank> pad|keys`, latched once per
input frame so the game, the recorder and a replay all switch on the same
frame); the session folder also gets the tester's `sbsp.ini`.  A scripted
run - `--pad-file` or `--pad-script` - ignores the live keyboard and pad
entirely (mask, sticks and prompt device), reads only an explicit `--ini`, and
`run_tier.py` drops every inherited `SBSP_*` variable, so the harness and
a replay are a function of the exe, the data and the arguments alone.
When the first gamepad goes away the next one still plugged in is adopted
(SDL announces a pad once).  Older exes read the new `#` lines as
comments; this exe reads older recordings unchanged.

    sbsp-debug.exe --pad-file <s>\session.pad --ini <s>\sbsp.ini --save-dir <dir> --uncapped --no-audio --exit-after <n> --frame-crc

with `<dir>` holding `card-before.mcd` renamed `card0.mcd`, and `<n>` the
`vblanks=` of the session's `[summary]` (closing the window is not
recorded, so `--exit-after` stands in for it).  Any exe replays it, DEBUG
or FINAL, 32- or 64-bit: since issue #67 a paced load costs the same
vblanks everywhere, and every vblank a capped session fired outside a wait
is in its recording (`# bare`), where the replay fires it too - so the
uncapped replay lands every frame where the session did (see "Replay
judging" below).  Before #67 a
capped replay's loads took *about* as long as the session's, not exactly -
measured on one machine, record and replay both capped with pacing on, the
level load took 249 vblanks recording and 248 replaying on two levels out
of three, which shifted every later frame by one and failed every epoch;
the third matched exactly, as did all three with `--no-cd-pace`.
`replay_test` records a scripted session with a
virtual pad and requires the replay's own recording to be byte-identical;
`pad_test` covers the stick fold and the second-pad adoption.

**Epochs carry the RNG.**  Every level was recorded without `--seed` and
replayed without one: all 25 x 3600 frames identical, every epoch clean.
The negative control - each recording replayed with its seed + 1 - showed
the epochs were too coarse to be trusted alone: the frames differed on all
25 levels, but on 1-5, 2-3 and 5-5 (111, 601 and 166 differing frames)
every difference fell between two epochs, which matched on RamUsed and the
display CRC, and the replay exited 0.  An epoch is now
`# epoch <vb> ram=<n> crc=<hex> rng=<hex>`, `rng` being the game's
`s_randomSeed` at that vblank: a run that has drawn one different random
number has diverged whatever is on screen, so the wrong-seed replays now
fail on every level.  `long` is 32 bits on both Windows ABIs, so `rng`, like
`crc`, is compared across them (only `ram` is not); an epoch without it -
an older recording - skips it.  `replay_test` replays with the wrong seed
against a constant picture and RamUsed and requires the desync.

### Replay judging (issue #67)

Shim-side: `cd/cd.cpp`, `cd/xa_stream.cpp`, `host/args.cpp`,
`host/input.cpp`, `host/pump.cpp`, the tests and the docs.  Game source:
entries #56 (the pause-menu report) and #57 (the zeroed save buffer), both
inside `!PSX_MIPS_ASM` arms with a `#line` re-sync (retired in entry 65).

**Loads cost emulated vblanks.**  `CdRead` still copies its sectors at
once; what changed is how long `CdReadSync` then reports "still reading".
It used to be a wall-clock deadline (`Port_NowSeconds() + sectors/150`), so
how many vblanks fired during a capped load was scheduling jitter - the
249 against 248 above - and an uncapped run could not pace at all
(`--uncapped` forced `SBSP_CD_PACE=0`).  Now `Port_CdDataVblank`, ticked
from `Port_CdVblank` beside the XA and STR clocks, counts the drive's
sectors in the XA engine's units: +150 per emulated vblank, one sector per
`hz`, so 2.5 sectors per NTSC vblank and exactly 3 per PAL one.  An idle
drive banks at most one vblank (2 sectors NTSC, 3 PAL), so the loader's
one-sector tail reads finish inside the frame, as on the PlayStation.
After one idle vblank the bank is the same however long the drive sat, so
a read's cost is a function of the vblank and read sequence alone:

| sectors | 1 | 2 | 3 | 4 | 30 | 150 |
|---|---|---|---|---|---|---|
| 60 Hz | 0 | 0 | 1 | 1 | 11 | 59 |
| 50 Hz | 0 | 0 | 0 | 1 | | 49 |

A real double-speed drive takes 60 and 50 vblanks for 150 sectors.
`cdpace_test` pins the table, two reads chained before a wait, a long idle
stretch, and a wall-clock sleep in the middle of a read (the old deadline
would have expired in it).

**Look before waiting.**  `CdReadSync` used to pump first and compare
after.  In a capped run that pump could fire a vblank after the one that
completed the read and before the game saw it complete, and StopLoad's
`while(LoadTime) VSync(0)` then waits for the loading icon to wrap, so a
one-vblank slip there can cost up to 59 more.  A paced `CdReadSync` now
returns at once when nothing is pending, and otherwise takes exactly one
`Port_PumpIdle` step per call: one vblank per call uncapped, one per
wall-clock vblank capped, and either way the read completes on the same
emulated vblank.  `--no-cd-pace` keeps the old single pump.

**`--uncapped` keeps pacing.**  `args.cpp` no longer puts `SBSP_CD_PACE=0`
beside `SBSP_UNCAPPED=1` (`--uncapped` is now a plain switch), and a paced
load lasts as long in both.  `# pace
uncapped` no longer implies instant loads, so a recording also says which
it had (`# loads paced|instant`, after `# pace`); instant against paced
drifts after every load and is reported once.  `run_tier.py` keeps
`--no-cd-pace` in its determinism set, so every `--compare-frames`
baseline and `--replay-from` artifact stays valid; its `--selftest` adds
two paced runs of 1-1 that must agree frame for frame and open the level
later than an instant run does (vblank 244 against 60 on the USA debug
exe).  With `--no-audio` an uncapped run has no wall-clock input left,
paced loads or not.

**Vblanks outside a wait are recorded.**  With loads fixed, a capped
recording still replayed 5 vblanks off uncapped on the machine measured.
A capped run fires a vblank at *any* pump once the wall clock says one is
due, so whenever it has fallen behind - the boot stall, the first present
at about 150 ms, is enough - its vblanks land at bare pumps (`VSync(-1)`,
`DrawSync`, `PadGetState`, the front of a wait) that an uncapped run
passes without one, and StopLoad's wait for the icon to wrap carried the
offset into every later frame.  The PR's first answer fired vblanks only
in wait steps (`Port_PumpIdle`), capped or uncapped; review showed what
that cost live play on a slow host: during any stretch of game code that
does not wait - a level's set-up after its last read - nothing
vblank-driven ran (the music's sequencer tick, `XM_Update`, is a vblank
function; the loading icon; the window's events and presents), and the
next waits then fast-forwarded through the backlog.  So a live capped
run fires due vblanks at bare pumps again, exactly as before #67, and
`--record-pad` writes each one down: `# bare <vblank> <k>`, the vblank
fired at the k-th bare pump since the last wait step
(`Port_VBlankBarePump`).  A scripted run - `--pad-file` or
`--pad-script`: every replay and harness route - fires a vblank at a bare
pump only where its recording says (`Port_ReplayBareVblank`), and any
other uncapped run fires none there.  k counts the game's own calls
(every bare pump is a `VSync`, `DrawSync`, `PadGetState` or unpaced
`CdReadSync` the game made), never the wall clock, so the replay reaches
the same k at the same point, and a recorded vblank the replay reaches any
other way is a desync at exit.  A recording without `# bare` lines - every
uncapped one, and every capped one made before this rule - fires none,
so the harness baselines and the first tester sessions replay as before.
A loop that never waits would spin forever where bare pumps fire nothing -
`VRamViewer` (DEBUG, hold SELECT) spins on `PadGetState`, and pads change
only at a vblank - so after `PORT_SPIN_PUMPS` (10000) bare pumps in a row
every further one is a one-vblank wait, until the game waits again; the
Tier 1 routes and the short Tier 2 levels never pass 200.  `pump_test`
records a live capped run whose bare pumps catch up seven owed vblanks,
replays it capped and uncapped (both replays' own recordings must equal
it), and checks that an uncapped run and a scripted capped one fire
nothing at bare pumps, plus the spin rule.  The `# pace` mismatch warning
is gone: there is nothing left for it to warn about.

**Why epochs stay absolute.**  #67 held a fallback in reserve: anchor each
`# epoch` to the latest scene open (`Scene#n+off`, like the pad entries),
so a replay that opened scenes late would still be judged at the right
frame.  It was not needed.  With loads costed in emulated vblanks and
every vblank fired outside a wait recorded, a replay opens every scene on
the vblank the recording did, capped or uncapped, so an absolute epoch
lands on the same frame; a drift is now itself a divergence, and anchoring would have hidden
it.  The grammar, and every recording made so far, stay as they were.

**Recordings name their build.**  A DEBUG heap block carries guard words
(`mem/memory.h` `MEM_BLOCK_HDR`), so FINAL's RamUsed runs about 3.3 KB
below DEBUG's with identical screens (916,472 against 919,768 at vblank
300 of the first tester session), and a DEBUG recording failed the `ram`
half of every epoch on FINAL.  `--record-pad` now writes
`# build debug|final` as the third line, after `# abi`, and a replay on
the other build type skips `ram` exactly as a replay across ABIs does,
saying so once (`[input] cross-build recording ...`).  A recording
without the line - every one made before #67 - still compares `ram`:
those came from both build types, so there is nothing safe to assume.
An unknown word is refused at boot, like a bad `# abi`.  The desync line
now names what differed, and prints `ram` even when it is not compared:

    [replay] desync at vblank 300 (line 15) on crc: ram 916472 vs 919768 (not compared: cross-build), crc ...

`replay_test` flips `# build` on a copy with a doctored `ram` (replays
clean), doctors `ram` alone (caught) and writes `# build release`
(refused, exit 13).

**The pause menu across builds.**  The first two sessions recorded on a #67
zip - each a new game, 1-1 and a save, one on the 32-bit and one on the
64-bit DEBUG exe, each with a pause of about nine seconds -
replayed frame-identical on both DEBUG exes, but both FINAL exes failed
the `crc` of the two epochs taken under the pause.  DEBUG's pause menu has
one more line, "Invincible SpongeBob" (`game/pause.cpp`, `__VERSION_DEBUG__`),
so the picture differs for exactly as long as the menu is up (539 and 510
frames) while the game is in the same state (`rng` matched).  The game
now reports every frame it renders (`Port_PauseMenuDrawn`, entry #56), and
a replay on the other build type does not compare `crc` while the menu was
in any of the last three frames built: the frame on screen at an epoch was
built up to two frames before the latest.  In both sessions that window
covered every differing frame, with one vblank to spare at each end.  A
scene open forgets the menu, `rng` is still compared, and a replay on the
same build type compares `crc` under the menu as before.  The desync line
says `crc ... (not compared: cross-build pause menu)` when it applies.
What this cannot excuse is a DEBUG-only *action*: turning Invincible
SpongeBob on in that menu, or R2 in a level (`game.cpp`, DEBUG skips to the
next level), changes the game itself, and a FINAL replay rightly reports it.
`replay_test` doctors an epoch's `crc` and reports the menu around it: on
the other build type it replays clean with the menu drawn up to two frames
before the latest, and is caught three frames after, with no menu, after a
scene open, and on the same build type.

**Saves carry no stale heap.**  The same sessions' cards differed between
DEBUG and FINAL, and between the two FINALs, in 7,375 bytes that no one
reads.  `CSaveLoadDatabase::allocateBuffer` rounds the save buffer up to a
whole 8 KB card block but fills only the header, the data and the MD5 at
the end (0x331 bytes of content), so the rest of the block went to the
card as whatever `MemAlloc` handed back: `0x3D` on DEBUG
(`MEM_FILL_PATTERN`, `mem/memory.cpp`), old heap contents on FINAL,
different again on x64 - and the MD5 covers them, so it differed too.
Entry #57 zeroes the buffer on PC: the four exes now write byte-identical
cards, the directory and save data unchanged.  A card saved by an older
build still loads (its MD5 covers the bytes it has), but its tail no
longer matches a replay's, so a session recorded before the change is
judged on the save data rather than on the whole card.

### Host exit path, crash reporting and paths (issue #62)

No game-source change: `host/diag.{h,cpp}`, `host/crash.cpp`,
`host/audio_out.cpp`, `host/wav_writer.{h,cpp}`, `host/pump.cpp`,
`host/input.cpp`, `host/ini.cpp`, `host/hostpath.cpp`, `host/args.cpp`,
`cd/cd.cpp`, the new `host/sbsp.manifest` + `host/sbsp.rc`, `CMakeLists.txt`
and the tests.  The PSX build is untouched by construction.

**Exit hooks.**  `Port_Exit` ends the process with `_exit` (the game's static
destructors were never meant to run), and `_exit` runs no `atexit` handler,
so what used to be registered there never happened.  `Port_OnExit(fn,
faultSafe)` is the replacement: a fixed table of eight, allocation-free,
each slot recording the thread that registered it.  `Port_Exit` now does,
in order: claim the exit (CAS) and store the owner's code and thread;
`fflush(stdout)` unless the code is FAULT or WATCHDOG (unchanged, issue
#58); print `[summary]`; run the hooks newest first, only those registered
on the exiting thread, and on FAULT only the fault-safe ones; `_exit`.  The
contract line goes out before any hook, so a hook that hangs or re-faults
cannot cost a run its summary.  Two hooks exist: the WAV dump's close (not
fault-safe: `fclose` takes the stream lock) and the rumble stop (fault-safe).
A watchdog or audio-thread exit runs neither, by the thread rule.

**The first caller owns the exit.**  A second `Port_Exit` on the owner's own
thread (a re-fault inside a hook or the summary) calls `_exit(ownerCode)` at
once; one from another thread (the watchdog, a fault on SDL's audio thread)
sleeps 5 s, then calls `_exit(ownerCode)`.  The process exit code therefore
always equals the one `[summary]` states - `run_tier --selftest` now checks
that, not only that a summary exists.  On FAULT and WATCHDOG the summary is
formatted on the stack and written with one `WriteFile` to the stderr
handle (`Port_StderrRaw`): the faulting thread (or whichever thread the
watchdog interrupted) may hold the CRT's stderr lock mid-`fprintf`.  The
`[crash]` and `[watchdog]` lines before it go out the same way.  The bytes
are the ones the text-mode stream wrote, CRLF included.  `exit_test` runs
each rule in a child process.

**The WAV dump is valid on every path.**  `Wav_Sync` patches both size
fields to the data so far, seeks back to the end and flushes; the first
seek pushes the PCM out before the header claims it.  `Port_AudioVBlank`
calls it after every vblank's write, so a dump is a WAV of whole vblanks
however the process ends, `TerminateProcess` included, and the exit hook
closes it on the clean and assert paths, logging `[host] audio dump closed:
<frames>`.  `Port_AudioVBlank` now runs
before `Host_VBlank` in `pumpStep`: `Host_VBlank` can end the process
(window close, `--exit-after`, the self-test) and took the last vblank's
audio with it.  The content is unchanged - the vblank callback (that
vblank's `XM_Update`) and the XA clock have already run - and so is the
first vblank a dump sees, since audio comes up with the video at the first
GPU touch (`ResetGraph`), after `SetVideoMode` has set the rate.
`selftest_wav` checks the clean, assert, fault and watchdog paths.  Since
the file is exact without the hook, the closed line is what proves the hook
ran: the self-test requires it on clean and assert and rejects it on fault
and watchdog.

**Rumble stops at exit.**  Rumble is armed in 100 ms windows only SDL's
event pump expires, so a process that ended inside one (Alt+F4, an assert or
a fault while the vibe pattern ran) left XInput and HIDAPI pads buzzing.  The
first `openGamepad` registers the stop: `SDL_RumbleGamepad(g, 0, 0, 0)`, then
`SDL_CloseGamepad`.  A probe against SDL 3.4.10's virtual driver showed
`SDL_CloseGamepad` delivering a zero rumble of its own while one is armed;
the explicit zero does not rely on that, and whether a HIDAPI pad flushes a
queued rumble before closing needs a physical pad (#66).

**Crash reports.**  `[crash] code=... addr=%p rva=0x%lX link=%p ...`: `link`
is the exe file's preferred ImageBase plus the rva, so it goes straight into
`addr2line` / `llvm-symbolizer` on an ASLR-relocated run - 0x400000-based on
x86, 0x140000000-based on x64, where the old `0x400000 + offset` (truncated
to 32 bits) pointed at nothing.  The base is read from the exe FILE at
`Port_CrashInit`: the loader rewrites the mapped header's ImageBase when it
relocates.  Outside the exe, `rva=- link=-`.  The CRT terminations that raise
no SEH exception now report too, as `[crash] kind=<k>` and exit 11 like a
fault: `abort()` via `signal(SIGABRT)`, `std::terminate` via
`std::set_terminate`, invalid CRT arguments via
`_set_invalid_parameter_handler` (both CRTs), pure virtual calls via
`_set_purecall_handler` (MSVC only).  Both CRTs reset SIGABRT to
`SIG_DFL` before calling the handler, so it re-arms itself first: a second
`abort()` (another thread, or a fault-safe exit hook) is then an ordinary
second `Port_Exit` caller instead of the CRT's own `_exit(3)` under a
`[summary]` of 11.  The UCRT's `abort` raises SIGABRT before it consults
the abort-behavior flags, so `_set_abort_behavior(0, _WRITE_ABORT_MSG |
_CALL_REPORTFAULT)` only matters when no handler is installed: it turns
the `__fastfail` to Windows Error Reporting into `_exit(3)`.  The
`_WRITE_ABORT_MSG` message box exists only in the debug CRT, and these
builds link the release `/MT` one.  The main thread
reserves 64 KB with `SetThreadStackGuarantee`, so a stack overflow is
reported; a fault inside the report itself goes straight to `Port_Exit`.
`SBSP_SELFTEST` gained `abort`, `abort-in-hook` (a fault-safe exit hook
that aborts again: exit 11, one `[summary]`), `terminate`, `invalid-param`
(`_close(-1)`) and `stack-overflow`; the fault case also checks
`link == ImageBase + rva` against the exe's PE header.  MinGW's msvcrt.dll
never calls the invalid-parameter handler (`_close(-1)`, `strcpy_s(NULL)`,
`fclose(NULL)` and `_get_osfhandle(-5)` all just return errors), so there the
self-test logs `[selftest] invalid-param returned` and counts as a SKIP.

What stays uncatchable - no `[crash]`, no `[summary]`, the process just
ends with 0xC0000409 or similar:

- Stack-cookie failures: `/GS` on the clang-cl builds (`__report_gsfailure`
  calls `__fastfail` directly, by design), and on MinGW any code built with
  `-fstack-protector` (the MinGW exe links a `__stack_chk_fail`, which
  terminates without raising anything).
- Any raw `__fastfail` (Control Flow Guard, a corrupted list entry, a CRT
  check that fast-fails without consulting a handler).
- CRT-level failures inside SDL3.dll on the clang-cl builds (an invalid
  parameter, an `abort`): the official VC package's SDL3.dll imports no
  CRT DLL at all - whatever C runtime code it carries is its own, not the
  exe's static UCRT - so the handlers installed here do not cover it.  An
  SEH fault in SDL3.dll is still reported, with `rva=- link=-`.  (The MinGW
  exe links SDL statically, so there is one CRT, msvcrt.dll.)
- A stack overflow on a thread other than main (SDL's audio thread) has no
  guarantee reserved; its report may re-fault and die silently.

**UTF-8 paths.**  Every exe embeds `host/sbsp.manifest` through
`host/sbsp.rc` (`sbsp_exe_link`, so the unit exes too): asInvoker, the
supportedOS list MinGW's `default-manifest.o` carries (Vista through
10), and `<activeCodePage>UTF-8</activeCodePage>`, which makes the process
ANSI code page 65001 on Windows 10 1903 and later.  argv, `getenv`,
`fopen`, `_mkdir` and `GetModuleFileNameA` then carry any path, and none of
the host code had to move to the W APIs.  No `dpiAware` - SDL sets DPI
awareness itself.  The resource is `LANGUAGE 0, 0` at `RT_MANIFEST 1`, the
slot `default-manifest.o` uses, and binutils' resource merge drops the
default when the link supplies its own.  clang-cl links `/MANIFEST:NO`,
or lld-link would add a second one.  `llvm-readobj --coff-resources`
shows exactly one MANIFEST/1 on all three toolchains; the clang-cl exes
gained the supportedOS list (Windows 10 compatibility mode, as MinGW's
always had).  The code page applies to every narrow file operation in the
process, the game's data reads included (all ASCII paths).  The console
keeps its OEM output code page - `SetConsoleOutputCP` is not called - so a
non-ASCII path in a log line shows as mojibake in a console window but is
correct in a redirected log.  Path buffers on the exe-directory route grew
to 1024 bytes (`hostpath.cpp`, `args.cpp`, `cd.cpp`): a `MAX_PATH`-character
path can take three bytes a character.  `ini_test` checks `GetACP()`, a save
directory named in Polish and Japanese, and a copy of itself run from
inside that directory.

**A key the ini names twice takes its later value.**  "Already set" is now
decided once, when the load begins (`preset[]`): a variable the environment
or an argument set is never touched, so argument > environment > ini holds,
while a key the file itself set is the file's to change.  A later line wins
with `[ini] path:N: 'key' repeated - the later value wins`; a later empty
`key=` puts the key back to its built-in default; the count is of distinct
keys, not lines.

### Audio accuracy and malformed-data bounds (issue #59)

Shim-side only: `spu/spu_core.cpp`, `xmplay/xm_data.cpp`,
`xmplay/xm_seq.cpp`, `xmplay/xm_state.h`, `cd/xa_stream.cpp`, the tests
and the docs.  Rows 4, 19, 37 and 38 change `--dump-audio` output on
purpose; each commit was checked against the previous one with the WAV
oracle (boot FMVs, the title theme, the game-over speech route, aligned
at the first nonzero sample).

**The mix clips before the master volume.**  `Spu_RenderFrames` used to
multiply the voices + CD sum by the master volume in a plain `int` and
clamp afterwards, so a sum above ~131k at the game's 0x3FFF wrapped onto
the opposite rail.  The sum is now clamped to s16 first and the master
applied to that - the hardware's order, and DuckStation's - which makes
the master step a 16x16 product.  A clipped sample at master 0x3FFF is
now 32765/-32766 rather than 32767/-32768; on the oracle those were the
only samples that changed.  The CD-input interpolation's product (tap
step up to +-65535 times a phase up to 44099) is widened with `int64_t`:
`long`, which it used before, is 32 bits on both Windows ABIs.  (Issue
#115 later replaced that interpolation with the CD-ROM's filter, whose
sums fit 32 bits; see "CD-input level and saturation".)

**The loaders are bounded.**  The vintage `InitXMData` and `XM_VABInit`
take bare pointers and walked the file by lengths read from it.  They now
call `XmParseModule` / `XmVabInitSized` (`xm_state.h`), which check every
advance against a size and cap the header fields at FT2's limits: file
header <= 4096 and holding the order table, pattern header 9..64 with
1..256 rows, instrument header 29..263 (at least 241 with samples -
`instrView` reads to +240), at most 16 samples per instrument; for a VAB,
ps <= 128, vs <= 255, the size table inside the VH, its total inside the
VB and sound RAM.  The game supplies no sizes, so the public calls bound
a buffer by the end of the arena it was loaded into (`OPT_LinkerOpts`,
as `api/arena.cpp` sets it) and a buffer outside the arena by the caps
alone.  A module or bank that does not fit is refused with one `[xm]`
line: `InitXMData` returns -1 and leaves the slot unused, so `XM_Init`
turns the song down and it is silent; `XM_VABInit` returns -1, which the
game `ASSERT`s on.  `readSlot`/`skipSlot` never read past a pattern's
packed data.  Every shipped PXM walks to exactly its file size and every
VH table sums exactly to its VB, so none of this is audible.

**Note delay is FT2's.**  On an EDx row (x > 0) only the instrument
number is taken at tick 0 - FT2's `getNewNote` assigns `ch->instrNum`
before its note-delay return, so a delay that never fires (x >= speed)
still leaves its instrument for the channel's next note; the volume column
waits.  At tick x the note triggers on that instrument, the instrument
resets volume/pan only if the row had one (`XmChannelState.delayedInstr`
remembers that), and the row's set-volume or set-pan column lands on the
new note.  Before, the instrument's reset and the volume column hit the
old note at tick 0.  A delay that never fires in its row is now dropped at
the next row, as FT2 drops it; before, it stayed armed.  It also follows
ft2-clone's `noteDelay` (`src/ft2_replayer.c`), which fires when
`speed - song.tick` equals x: the tick is counted within the row's current
pass, so under EEx (pattern delay) the note fires once per pass (ED2 + EE1
at speed 6: ticks 2 and 8) and a delay at or above the speed never fires
however long EEx makes the row; the note delay runs after the volume
column (`processNoteDelayTickN` after `processVolColTickN`; the other
effects are unchanged), so a volume-column slide on the delay tick moves
the old note and the delayed note's volume reset stands; and an EDx row
with no note replays the channel's last triggered note (`triggerNote`
takes note 0 as `ch->noteNum`, kept here as `XmChannelState.trigNote`,
which is set before the instrument lookup as FT2's is - a note on an
instrument with no sample still counts - and which a tone-portamento
target does not change).  No shipped module has EEx, a note-less EDx row
or a slide on an EDx row.  Still not FT2's: a delayed key-off (FT2 follows
it with `triggerInstrument`, which clears the key-off and restarts the
envelopes); ED0 under EEx (FT2 retriggers at each later pass); and the
envelope, autovibrato and fadeout of the old note between an EDx row's
tick 0 and its delay tick, which the port reads from the instrument
number the row just set while FT2 keeps reading the instrument the note
was triggered with (`ch->instrPtr`).  The first two do not occur in the
shipped modules; the third does at 11 row-positions (chapters 1, 2, 4
and 6), every one changing to an instrument whose envelope, autovibrato
and fadeout bytes are identical to the old one's.

What is audible: the shipped modules have 90 EDx rows (23 in sb-title,
67 across `CHAPTER1`-`6`), every one with x below its row's speed and a
note, and a set-volume column or none.  Each still fires; what changed is
the channel between the row's tick 0 and the channel's next note - the
old note no longer takes the row's instrument or volume early, and the
delayed note plays at the set-volume column where it had one.  WAV-dump
oracle (`--level C-L --invincible` for all 25 levels, the bonus levels
with `SBSP_AUTOPLAY=finish=400000`, and the title theme through its
end), the commit before this change against the branch: 69 of the 90
rows reached - 65 of the 67 chapter rows (the other two are in the
ghost-train song past where level 4-5's ride ends) and the title theme's
4 (sb-title's other 19 are in the memory-card and game-complete songs,
which no route plays) - in 161 plays, every one fired, none dropped.
The songs whose EDx rows have no volume column are byte-identical; the
nine with set-volume rows differ only in 32 short regions (0.01-0.36 s),
each starting inside an EDx row's tick-0-to-delay-tick window, and every
set-volume EDx row reached has one.
The title theme's pattern 1 (and 7) row 45 channel 1 is ED3 on a row
whose channel 9 sets speed 4, so it fires at tick 3 in FT2 and in the
port, before and after; its difference is the set-volume column (0x2F)
moving from the old note to the delayed one.

**XA speech pre-rolls.**  Sector delivery is quantized to vblanks, and the
ring drained from the first push with no cushion, so a line's next sector
could land up to one vblank after the samples ran out: a 145-frame
(3.3 ms) zero run, several per line in the game-over dump.  `XaStream_ReadS`
now arms a pre-roll: the stream's first audio sector is preceded by
`XA_PREROLL_FRAMES` (756 frames, 40 ms) of silence when the ring is empty,
more than the worst lateness (315 frames at 60 Hz, 378 at 50 Hz).  The
rest of the cushion (~1030 / ~880 output frames at 44.1 kHz) is headroom
for the playback device pulling a period at a time: it covers a
`--dump-audio` run and the default device period (~480 frames), but an
`audio_buffer_frames` above ~1030 (60 Hz) / ~880 (50 Hz) in `sbsp.ini` can
still let the ring run dry mid-line in live play.  Speech
starts 40 ms later in the mix; the terminator sector still ends the line,
so nothing the game sees moves.  The game mutes the CD input at the
terminator, which now falls ~40 ms before the ring would have emptied:
over all 709 lines on `TRACK1.IXA` the last 756 samples peak at a median
of 0 and a 99th percentile of 172 (one short 3-sector line reaches 4096),
so what is muted is the lines' trailing silence.  `xa_test` streams every
interleave slot at both rates through `Port_CdVblank` and
`Spu_RenderFrames` and requires one unbroken run (46 of 62 broke before).
The FMV/STR audio ring (`cd/str_stream.cpp`) has the same vblank
quantization and is not changed here; see the next section (issue #71).

### FMV audio pre-roll (issue #71)

Shim-side only: `cd/str_stream.{h,cpp}`, `str_test` and the docs.

**What was measured.**  All four movies carry their sound the same way:
one stereo 37.8 kHz audio sector in every eight, the first at sector 7
(THQ 169 audio sectors, CLIMAX 150, INTRO 759, DEMO 682, all file 1
chan 1), so a sector's 2016 frames arrive every 3.2 vblanks at 60 Hz and
2.67 at 50 Hz, exactly as fast as they play.  The ring level before each
audio push (`Spu_CdInCount()`) and the frames the mixer drew from an
empty ring were logged with a temporary trace, under `--uncapped
--no-cd-pace --dump-audio`: the USA boot through THQ, CLIMAX and INTRO,
the EUR boot, and the EUR PLAY TRAILER route through DEMO.

- USA, 60 Hz: none of the 1046 pushes after each movie's first was
  preceded by a dry draw, and the WAV has no zero run in the movies that
  is not in the soundtrack.  But the levels before a push cycle 126, 252,
  378, 504, 0: every fifth sector (210 of them) found the ring exactly
  empty.  Slot 7 is one of the two slots of eight with no gap at 60 Hz.
- EUR, 50 Hz: every movie (THQ, CLIMAX, INTRO, DEMO) ran dry for 252
  frames before its second audio sector, a 293-output-frame (6.7 ms) zero
  run 53 ms into its sound, and from then on found the ring exactly empty
  before every third sector (levels 504, 252, 0).
- A sector k lands on vblank ceil((k + 1) * hz / 150), up to 0.8 (60 Hz)
  / 0.67 (50 Hz) of a vblank later than the movie's first audio sector
  did.  Without a cushion that leaves the ring 0-504 frames short
  depending on the slot (60 Hz: 6 slots of 8 short, 126-504; 50 Hz: 5 of
  8, 252 or 504), and exactly empty at some point on every slot.  A
  playback device pulls a period ahead of that, so live play had no
  headroom at all.

**The fix.**  `StrStream_Start` (CdRead2) arms a pre-roll, and the
stream's first audio sector that passes the SF gate is preceded by
`STR_PREROLL_FRAMES` (1512 frames, 40 ms at 37.8 kHz; 756 for a mono
18.9 kHz stream) of silence when the ring is empty, the XA pre-roll's
40 ms.  It covers the worst slot's 504 frames and leaves at least 1008
(~1176 output frames); for the shipped movies the ring now bottoms out
at 1512 frames at 60 Hz and 1260 at 50 Hz (~1760 / ~1470 output frames),
so it does not run dry in a dump or at the default device period
(~480), but an `audio_buffer_frames` above ~1470 (50 Hz) / ~1760
(60 Hz) can still underrun mid-movie in live play.  Nothing the game
sees moves: frames, the stop threshold and `CdlPause` are still on the
sector clock.

**A/V sync.**  The pre-roll delays the sound against the pictures by
40 ms, and that moves it toward them.  Measured per movie as the vblank
each frame is shown on (`--frame-crc`) against its movie time and the
first audio push, median over every frame whose picture changes
(positive = the picture is later than the sound):

| Movie | 60 Hz before | 60 Hz after | 50 Hz before | 50 Hz after |
|---|---|---|---|---|
| THQ (30 fps) | +33 ms | -7 ms | +53 ms (+47 after the gap) | +13 ms |
| CLIMAX (25 fps) | +53 ms | +13 ms | +60 ms (+53) | +20 ms |
| INTRO (15 fps) | +100 ms | +60 ms | +120 ms (+113) | +80 ms |
| DEMO (25 fps) | - | - | +60 ms (+53) | +20 ms |

The sound led because `fmv.cpp` decodes a frame while it waits for the
next one: a frame appears two vblanks after `StGetNext` hands out the
frame after it (the same code path as on hardware), ~6 vblanks behind its
movie time at INTRO's 15 fps.  Every offset gets smaller and only THQ at
60 Hz changes sign, to 7 ms, so nothing is matched on the video side -
holding pictures back would undo it.

**Before/after oracle** (the same routes, the commit before against this
one, both under the determinism set): the `[frame]` and `[scene]`
streams are identical; the WAVs are identical outside the movies; inside
each movie the new WAV is the old one delayed by exactly 1764 output
frames up to the stop (USA), and at 50 Hz by 1764 up to the old gap and
1470 after it (two frames at the old gap differ, its ramps), with no
zero run left that is not in the soundtrack.  The game's stop
(`SetCDVolumeOff`, then `CdlPause` flushes the ring) now falls 40 ms
earlier in the soundtrack (33 ms at 50 Hz, where the old gap had already
cost 6.7 ms).  What it drops peaks at 0 for THQ and CLIMAX and at 96 (USA)
/ 95 (EUR) for INTRO; DEMO's music is still playing where the game cuts
it at frame 909 (peaks of 4700-6400 over its last 70 ms, either way),
and its dropped part peaks at 4983.  A START skip cuts the same way,
40 ms earlier in the soundtrack.

`[audio]` lines: the CRC changes, the length does not, for every run in
which a movie's sound plays.  Tier 1 `campaign` and `gameover_final`
(both territories; the latter returns to the front end, which opens on
INTRO) and `play_trailer` (EUR); `bonus1`-`5`, `gameover_continue`,
`pause_quit` and all 25 Tier 2 levels (USA) are identical.  No committed
golden holds audio; the line only matters to `--compare-frames` against
logs from before this change.

`str_test` streams the movies' interleave (8 audio sectors, padding for
pictures) from each of the 8 slots at 60 Hz and 50 Hz through
`Port_CdVblank` then `Spu_RenderFrames` and requires one unbroken run as
long as the sectors; 11 of the 16 runs broke without the pre-roll
(146-587 zero frames).  Its ring counts include the pre-roll, once.

### Video accuracy and bounds (issues #60, #28, #29)

Shim-only: `gpu/vram.cpp`, `gte/gte_core.cpp`, `mdec/mdec.cpp`,
`mdec/vlc3.cpp`, `cd/str_stream.{h,cpp}` and their tests.  No game source,
and no pixel the game draws changes: `run_tier.py --tier1 --tier2
--compare-frames` against the parent commit is identical, and the FMV CRC
goldens are unchanged.

**What LIBGPU.LIB does (module SYS, disassembled).**  The library calls
decide what reaches the GP0 command before the command's own masking
applies; issue #26 found this for ClearImage's clamp, and the rest of the
module follows the same pattern.
- `LoadImage` / `StoreImage` (executors 0x1b44, 0x1d80) clamp w to
  [0,1024] and h to [0,512] and size the DMA from w*h, so a zero-size rect
  moves nothing.  The shim ran every rect through the raw GP0 rule, where
  a 0 means the full 1024 or 512, so `StoreImage` of a 0-wide rect (e.g.
  animtex.cpp with a 4bpp frame under 4 pixels wide) wrote 1024*h
  halfwords into a zero-byte block.
- `MoveImage` (0x6e8) returns -1 when w or h is 0 and otherwise passes the
  rect to GP0(80h) unclamped, so the raw rule still applies there.
- `ClearImage` (.text 0x500) and `ClearImage2` (0x590) queue one executor
  (0x1914).  It clamps w to [0,1023] and h to [0,511], then:
  - if x and w are both 64-aligned: E6=0, E1 (the current mode, from
    GPUSTAT & 0x7FF), then GP0(02h) - the raw fill, which wraps at the
    VRAM edge;
  - otherwise: E3=0, E4=FFFFFF, E5=0, E6=0, E1, a GP0(60h) opaque
    monochrome rect, then E3/E4/E5 restored from the library's copy.
  So the 60h draw is not clipped by the game's draw env and ignores the
  mask bits.  Issue #28 assumed the opposite (that an unaligned clear
  "fills through the draw-env clip"); the disassembly overturns that.
  The fill is exact and undithered, with the coordinates sign-extended to
  11 bits like any GP0 vertex.  x clips at 1023; y clips at 511 (the
  older 160-pin GPU's behaviour; newer GPUs may wrap, since libgpu emits
  E4=FFFFFF raw).  No game caller reaches the y edge.
  libgpu restores only E3/E4/E5 afterwards: E6=0 (on both paths) and the
  E1 word it wrote - ClearImage2's with dfe set - persist until the next
  E1 or PutDrawEnv.  The shim models neither (it ignores E6 and dfe).
- `ClearImage2` sets bit 31 of the colour word, which only sets E1 bit 10
  (dfe) for the fill.  The shim ignores dfe (see `PutDrawEnv`), so
  ClearImage2 draws ClearImage's pixels.  It had no definition at all, so
  a game TU that called it failed at link time (#29).
- `PutDrawEnv`'s isbg clear comes from the same packet builder (0x1470):
  the same clamp and 02h/60h split, emitted with the env's clip and
  offset in force and the offset compensated, so its 60h form clips to
  the env's clip rect.

**The shim now.**  `libgpuFill` in vram.cpp is that executor, shared by
ClearImage, ClearImage2 and the isbg clear.  The aligned case is plain
`Raster_FillRect15`, and it WRAPS at the right edge like the hardware (the
old code clipped every clear).  The unaligned case fills the exact rect
clipped at x 1023 and y 511 (or the env's clip, for isbg).  The one-shot
"not 64-aligned" log is gone.  Every game caller lands on the same pixels
as before:
- fmv.cpp's {0,0,512,512} and {0,0,320,480}, ClearVRam's {512,0,512,512}
  and its 64-wide stripes, and the 512-wide isbg clears are aligned (02h)
  and never reach the edge;
- actor.cpp's cache wipe {512,256,2048,254} clamps to w=1023, which is not
  aligned, so it is a 60h draw that stops at the right edge.  The green
  cache marker still never wraps into the framebuffer columns (the #26
  loading-screen regression).

**GTE shifts.**  `gte_core.cpp` left-shifted possibly negative signed
values: SY into SXY2, the 44-bit MAC sign-extension, TR/CV/FC/IR << 12 and
MAC << sf.  That is undefined before C++20, and the game's dialect is
gnu++98.  `shl64()` shifts the unsigned bit pattern instead, and SXY packs
`(uint32_t)y << 16`.  The bits are identical on every compiler we build
with; `gte_test` is unchanged.

**MDEC and BS bounds (disc data).**
- `DecDCTout` gets its size from fmv.cpp as 24*height/2 words, with the
  height taken from the STR header, and it used to write size*4 bytes
  whatever that was, zero fill included, so a corrupt height of 1607 or
  more overran the 77,120-byte PlaybackBuffer.  One call now copies at
  most `MDEC_MAX_OUT_BYTES`, the largest 16-pixel slice of a legal frame
  (512 lines, 24bpp: 16*3*512 = 24,576 bytes), and a size <= 0 writes
  nothing.  The callback still fires once per call.  This is a shim
  bound, not a libpress API limit: real libpress would take a whole
  frame in one call.  The game only ever reads 16-pixel slices (11,520
  bytes for 240 lines), and the cap keeps a corrupt STR height inside
  fmv.cpp's PlaybackBuffer.  A caller that wants a whole frame reads it
  in slices: `vlc3_test` and `fmv_pipeline_test`, which took a whole
  frame in one call, now read fmv.cpp's 16-pixel columns (same bytes,
  same CRCs).
- The BS bit reader was bounded at 64KB from the frame start.  A frame
  handed out late in the game's 64KB StSetRing buffer then let a stream
  with no end code read up to 64KB past the ring.
  `StrStream_FrameEnd(frame)` returns the end of the frame's own ring
  region (regions are contiguous - `allocRegion`), and vlc3 stops there.
  A buffer the stream engine did not hand out (the unit tests' hand-built
  frames) keeps the old 32768-halfword bound.

**Tests.**
- `gpu_test`:
  - zero-size LoadImage/StoreImage leave VRAM and the buffer intact;
  - w=1025 stores exactly 1024 halfwords and h=513 exactly 512 rows (the
    raw GP0 mask would store 1 halfword / 1 row there);
  - MoveImage w=0 returns -1 and moves nothing;
  - the 02h/60h split: unaligned x fills exactly 520..535, w=100 is not
    rounded to 112, an offset/clipped env is ignored and left as it was,
    the right edge clips (60h) or wraps (02h), and isbg clears exactly its
    clip;
  - an isbg clear with an offset that is not its clip origin fills
    exactly the clip on a canary field;
  - ClearImage2 is checked against explicit pixels on five shapes
    (unaligned, aligned wrap, the cache wipe, a negative origin, the
    512x512 clamp);
  - the cache-wipe row checks now sample a column inside the rect (#61
    row 56);
  - the 1023x511 G3 is compared pixel for pixel, dither off, against an
    int64 floor(255 * weight / area) reference (#61 row 57), where it used
    to check only the vertex pixel.
- `mdec_test`: a whole 320x240 frame requested in one DecDCTout is
  clamped to its first 24,576 bytes, in a cap-sized buffer ending at a
  guard page, and the next read continues there; DecDCTout of 1M words,
  and of the cap plus one word, into the same kind of buffer.
- `str_test`:
  - StrStream_FrameEnd for 3- and 9-chunk frames, a non-start pointer, a
    freed frame and an unset ring;
  - a BS v2 frame with no end code whose ring region ends exactly at a
    PAGE_NOACCESS page decodes to its last whole block and stops.  It
    lives in str_test rather than vlc3_test because the frame has to come
    from the stream engine, and str_test has the synthetic disc.

### Video fidelity fixes and the renderer revision (issue #60)

Shim-only: `gpu/gp0.cpp`, `gpu/gpu_core.h`, `mdec/mdec.cpp`,
`host/input.cpp` (plus one help line in `host/args.cpp`), the tests and
the goldens.  Unlike the section above, these changes move pixels on
purpose.

**Dither.**  A textured polygon's tpage attribute went through the E1
decode, which also took bit 9 as dither.  On hardware the attribute's
bits 9-10 leave E1 alone (psx-spx; DuckStation masks the attribute with
0x9FF, and Mednafen's SetTPage leaves dtd alone).  getTPage never sets
bit 9, so every POLY_FT/GT turned dither off, for itself and for every
gouraud prim after it, although the game asks for dither all frame
(vid.cpp dtd=1 and the primplus E1 words).  `GPU_ApplyPolyTexpage` now
decodes only the page, semi mode and depth for the attribute.
- Tier 1 + tier 2: all 207 `[scene]` lines are unchanged, and 134,922 of
  163,000 `[frame]` lines differ.  The change is a 1-LSB dither pattern;
  on level 0 at vblank 650 the differing pixels are the sky flowers.
- Cost (the user accepted it): a modulated sprite at the neutral 128
  colour no longer folds to the raw path once it is dithered
  (`foldNeutral`, raster.cpp).  FINAL, `--uncapped --pace-log --level 0`,
  runs alternated with the previous exe:

  | run | raster before | raster after | change |
  |---|---|---|---|
  | `--exit-after 1200`, vblanks 301-900, 3 runs | 0.466 / 0.465 / 0.463 s | 0.483 / 0.479 / 0.474 s | +2.9% |
  | `--exit-after 3601`, vblanks 301-3600, 2 runs | 2.701 / 2.698 s | 2.719 / 2.735 s | +1.0% |

  Wall time is unchanged.

**IDCT saturation.**  Each IDCT output sample is sign-extended from 9
bits and clamped to -128..127 before the colour conversion, as the MDEC
does (DuckStation's rule, chosen by the user).  Before, a ringing sample
past 127 went into the colour matrix unclamped.
- `make_mdec_golden.py` applies the same rule and appends a saturation
  vector whose raw outputs hit every regime: in range, clamped high or
  low, and the 9-bit wraps (384..511 and -512..-385 wrap back into range
  and pass unclamped; 512 and up wrap positive).
- The FMV CRC goldens for thq, climax and demo changed.  Intro's first 30
  frames never leave the range, so its goldens did not.  FINAL
  reproduces the DEBUG CRCs.
- Against ffmpeg (`check_fmv_ffmpeg.py`, 30 frames a movie):

  | movie | meanAbs before | meanAbs after |
  |---|---|---|
  | thq | 0.1081 | 0.1078 |
  | climax | 0.2042 | 0.2027 |
  | intro | 0.4884 | 0.4884 |
  | demo | 0.4684 | 0.4596 |

  The worst sample delta fell from 17 to 10.

**The renderer revision.**  A replay compares the display CRC at every
epoch, so a fix like the two above would make every older recording
desync, #55's human sessions included, although the game itself replays
exactly.
- `GPU_RENDER_REVISION` (gpu_core.h) names the renderer's pixel
  revision, and --record-pad writes it as `# render N` after `# build`.
  It is 3 now (issue #92, entry 68); a recording without the line is
  revision 0.
- When a recording's revision differs from the exe's, no epoch's crc is
  compared (the reason reads "renderer revision").  rng still is when the
  epochs carry it (every recording since issue #58), and ram under the
  usual rules: not across ABIs (`# abi`) or build types (`# build`).  An
  `[input]` line says so at boot.
- The skips stack.  A recording from before #58 (no rng) replayed across
  ABIs or build types on an exe of another revision would compare
  nothing and exit 0 whatever happened, so it is refused at boot, exit
  13: `[replay] pad-file ...: N of M epochs compare nothing on this exe
  (render revision differs, ram skipped cross-ABI, no rng recorded)`.
  rng also needs the game to have registered its RNG, which `main()`
  does before `InitSystem` asks for the boot seed and so parses the pad
  file; an exe without one says `[input] the game registered no RNG:
  epoch rng not compared`, and the refusal then ends `the game registered
  no RNG` (review of #77, in PR #78: this used to pass boot saying
  "comparing rng only" and be refused only after the whole route).
  Every replay with epochs prints what they compare, e.g. `[input]
  epochs: comparing rng only` or `comparing rng, ram, crc` (with `; crc
  not while the pause menu is up` across build types).  #55's sessions
  carry rng, so they still replay anywhere.  The boot check and each
  epoch use one rule for "compares nothing" (`epochComparesNothing` in
  `host/input.cpp`), so the two verdicts cannot drift apart.
- What only shows per epoch is counted as the epochs are reached (issue
  #76's review fixes): across build types an epoch under the pause menu
  compares no crc.  An epoch left with nothing is named (`[input] epoch
  at vblank N ... compared nothing: ...`) and counted in `[summary]` as
  `blind_epochs=`, which run_tier requires to be 0; the game itself
  refuses a replay all of whose epochs were, 13: `[replay] all N epochs
  reached compared nothing on this exe`.  At the scripted exit
  (`--exit-after`) a replay that reached none of its recording's epochs
  is refused too (`[replay] none of the recording's N epochs was
  reached`).  Closing the window judges a replay on what it reached: the
  desyncs at its epochs, all of them blind, and the `# bare` vblanks it
  passed without firing at their pump (the last were skipped on a close
  until PR #78).  What it had not reached yet is no failure.
- `# render` takes exactly one non-negative number, optionally followed
  by a ` #` comment as after any entry; `# render`, `# render one`,
  `# render -` or other trailing text is refused (exit 13) like a bad
  `# abi`, instead of reading as a comment and leaving revision 0.
- **Rule: bump `GPU_RENDER_REVISION` in any change that moves displayed
  pixels on purpose**, and add a line to its comment.  A refactor that
  keeps `--compare-frames` identical must not bump it.
- `replay_test` covers the line, a missing line, another revision, ram
  and rng still being caught, refused malformed values (negative, bare,
  a word, a lone `-`, two numbers, trailing text, a `#` with no blank
  before it), blanks or a ` #` comment around a good one, the refused
  compare-nothing replay (an old-format recording with `# abi ptr=`
  flipped to stand in for the other ABI), the boot line in five more
  cases, a child that registers no RNG (refused at boot when nothing
  else is compared, rng left out of the boot line when something is),
  the refusal at exit (an old-format recording from the other build type
  with the pause menu up at its only epoch), and a replay cut short:
  refused at the scripted exit before its first epoch, and closed through
  a real window - the dummy video driver's, an `SDL_EVENT_QUIT` handled
  by `host/window.cpp` - no failure before the first epoch but exit 13
  after a missed `# bare` vblank or a desynced epoch.
- The previous exe's tier 1 recordings (`port/build/lane2-base/art`, made
  before these fixes) replay on the new exe with `run_tier.py --tier1
  --replay-from <art> --compare-frames <the new exe's own logs>`: all 10
  routes pass, with byte-identical cards, on DEBUG and FINAL.  (Since
  issue #76, run_tier holds only the `[scene]` lines to the recording
  exe's log when the revisions differ, so `--compare-frames` takes that
  exe's logs as for any cross replay.  Since PR #78 it learns that from
  the game's own `[input] recording's renderer revision is N, this exe's
  M` line, said for every recording - any file with a line only
  `--record-pad` writes, so one from before `# render` reads as revision 0
  with or without epochs - rather than parsing `# render` a second way:
  its own parser read a
  `# rendered ...` comment or an indented line as revision 0 and quietly
  stopped comparing frames.)

### Flat lines dither (issue #76)

Shim-only: `gpu/raster.cpp`, `gpu/gpu_core.h` (`GPU_RENDER_REVISION` 2),
`tests/raster_ref.cpp` and `tests/gpu_test.cpp`.

The hardware dithers every line while E1 bit 9 is set, flat or gouraud
(psx-spx GPU "Dithering"; DuckStation's `gpu.cpp` hands a line the E1
bit as it is).  Polygons also need gouraud shading or texture
modulation.  The rasterizer applied the polygon rule to lines, so
`LINE_F2` and flat polylines were never dithered although the game keeps
dtd=1 all frame.  `pixelFlags` now takes whether the primitive is a
line (no default; `Raster_Line` passes true) and dithers any untextured
line when `cfg->dither` is set; flat + dither was already an
instantiated pipeline.  The reference rasterizer's `shadePixel` takes
the same flag, so `raster_diff_test` still holds the two to each
other.

- Where it shows: only the game's flat lines whose colour sits near a
  5-bit step.  The options SCREEN/SOUND sliders (`CGUIBarReadout`, grey
  245 selected / 110 not) and the balloon pickup's strings change; the
  laser (255) and the chains and ropes (0) cannot, and the other
  `DrawLine` callers are debug-only.  Options > Sound at vblank 1300
  differs in 171 pixels, all on the SFX slider's row 121, where the
  table's +2/+3 cells lift 110 to the next step.  The BGM and SPEECH
  lines sit on rows whose offsets never cross a step for their grey.
- No harness route draws one: tier 1 + tier 2 `--short` give 41,090
  `[scene]`/`[frame]` lines identical to the previous exe, and all 25
  levels under `walk_right.pad` for 1,500 vblanks match too.
- `gpu_test` checks a flat `LINE_F2` and a flat polyline with dtd=1
  (the table's first two rows on mid-grey 128) and dtd=0, a uniform
  `LINE_G2` dithering as before, and a flat F3 staying undithered.
  Reverting the one change fails four of those checks and ten
  `raster_diff_test` cases.
- The previous exe's tier 1 recordings (`# render 1`) replay on this one
  with `--replay-from`: all 9 routes pass with byte-identical cards,
  comparing rng and ram.

The same change carries the fixes for a `/code-review` of #75's merge:
- `mdec_test`: an open golden that ends early is a failure, so an old or
  truncated `mdec_golden.bin` can no longer skip the saturation vector.
- `run_tier --replay-from` across renderer revisions holds `[scene]` only
  (above), instead of needing the new exe's own logs.
- Per-epoch blindness is counted and a replay made only of it is refused
  at exit (above); the boot line says when crc is not compared under the
  pause menu.
- `# render` accepts a trailing ` #` comment; the recorder and parser
  comments list it.
- `replay_test` shares its recording edits (`stripRng`, `setRenderLine`,
  `writeText`) and one child launcher; `mdec.cpp`'s two sign-extension
  helpers are one `signN<bits>`.

And for a `/code-review` of this change itself:
- The exit judgement covers a replay that never reached an epoch and a
  replay closed by the window (above); `Port_InputAtExit(complete)`.
- `[summary]` gains `render=<GPU_RENDER_REVISION>` and `blind_epochs=<n>`:
  run_tier reads the revision there instead of matching a boot line's
  wording, and fails any run with a blind epoch.
- `mdec_test` fails on a missing or foreign golden and on bytes left after
  the last vector; a truncated one is reported once, at the first vector
  it cut.
- The cross-build boot line no longer repeats the pause-menu caveat the
  epochs line states.
- `replay_test` reads recording A once and uses `buildLine` and
  `readText` throughout.

### Test-suite false passes and coverage gaps (issue #61)

Harness and tests only: `tests/run_tier.py`, `tests/test_skip.h` (new),
`fmv_pipeline_test`, `vlc3_test`, `xm_test`, `headless.cpp` (plus a
`Port_CdDataRoot` accessor in `cd/cd.cpp`), `check_fmv_ffmpeg.py`,
`make_xa_fixture.py`, `CMakeLists.txt`, `build-pc.sh`, `build.yml`.  The
game's pixels and sound are unchanged; what changed is what can go green.

**Audio renders in every playthrough.**  The determinism set carried
`--no-audio`, and with no consumer `Port_AudioVBlank` returns before
`Spu_RenderFrames`, so across every tier and self-test the SPU voice
render, the envelopes, ADPCM over the game's own VABs and the CD-in mix
never ran - only `spu_test`/`xm_test` on synthetic or title-theme input
did, and the forbidden `[spu]` tag could not fire.  `run_game` now adds
`--dump-audio <run dir>/audio.wav` to every run that does not bring its
own (no device, sample-exact: the M5 contract), sums the WAV up as one
`[audio] frames=<n> crc=<CRC-32 of the PCM>` line at the end of the log,
and `report_common` requires the exit hook's `[host] audio dump closed:
<F> frames, <a> vblanks at 60 Hz, <b> at 50 Hz` to name those frames, `a +
b` to be `[summary] vblanks=`, `F` to be exactly `735 a + 882 b`, and `b`
to be 0 on a USA build.  The mix is counted by the dump itself because a
PAL build boots at 60 Hz until `VidInit` sets the video mode (a paced EUR
boot renders 34 vblanks at 735 before 366 at 882), and the length alone
cannot pin it: the first version accepted any whole `k = (882 V - F) /
147` in `0..V`, and since 882 is six 147s a lost 50 Hz vblank, or an
extra vblank of audio on USA, still passed as some other mix (review of
PR #78).  That exactness
needed one shim change: the dump used to be armed with the device at the
first `ResetGraph`, and a paced boot spends ~36 vblanks in `CdReadSync`
before `VidInit`, so a paced run's WAV was that much shorter than the run;
`Port_AudioVBlank` now arms a `SBSP_DUMP_AUDIO` dump at the first vblank
(the dump only - it opens no device, so the unit exes that pump without a
window stay silent).  `--compare-frames` holds the `[audio]`
line like a frame whenever the baseline log carries one (a log from
before this change has none, and is compared as before), across renderer
revisions too.

**Tier 2 judges the level after its fade-in.**  Its oracle was "at least
2 distinct unmasked CRCs after `[scene] Game`", which the level fade-in
alone satisfies (~25 distinct frames), so a level that wedged after
opening but kept calling VSync passed.  The `TIER2_LATE_WINDOW` (300)
vblanks starting `TIER2_LATE_START` (300) after the Game scene opens must
now show at least `TIER2_LATE_FLOOR` (30) distinct pictures.  Measured
over all 25 levels of the full tier (`parity64`'s 3,600-vblank runs): the
quietest, level 7, gives 132 there, the rest 136-300.  The run's tail is
the wrong window: on that budget walk-right reaches the exit of levels 9,
19 and 24, a `Map` scene opens and the game sits on it (8 distinct frames
in the last 300) - so a level whose Game scene ends before the window
closes has played through and passes.

**Skips are never passes.**  `fmv_pipeline_test` returned 0 after
printing SKIPPED when a movie was not staged or a golden was missing;
`vlc3_test`'s pixel layer and movie sweep, `xm_test` and `xa_test`'s two
real-data layers did the same.  Each now counts its skipped layers and,
with no failure, exits 77 (`tests/test_skip.h`); every `sbsp_shim_test`
carries `SKIP_RETURN_CODE 77`, so ctest reports "Skipped", never
"Passed".  `build-pc.sh test` and the two CI unit steps set
`SBSP_TEST_STRICT=1`, under which the same case exits 1: those trees
staged the movies and carry the fixtures and the music, so a skip there
is a lost input.  The sweep also fails on each movie that is present but
decodes to no frame, judged per movie, so another layer's skip cannot
cover for it.

**`[summary]` is required, and so is every key read from it.**
`summary_int` returned 0 for a missing key, so a renamed `peak_prim=`
would have held every route's `# max` ceiling against nothing.  It
returns None now; a route fails on a missing key, and `report_common`
fails a run without a `[summary]` line at all.

**`--keep-artifacts` no longer deletes whatever it is given.**  It was
an unconditional `rmtree` of the directory - the build tree, the repo or
the `--compare-frames` baseline, had a typo named them.  `prepare_keep_dir`
refuses a directory that is or holds `--logs`, the baseline, the repo,
the exe or the current directory, refuses one holding anything but
`<route>.rec.pad` / `<route>.mcd`, and removes only those.

**The oracles behind the goldens.**  `check_fmv_ffmpeg.py` printed the
worst channel delta against ffmpeg and exited 0 whatever it was; it now
exits 1 above 16, the bound `vlc3_test` holds THQ frame 1 to against the
same oracle, so a wrong IDCT or YUV change cannot be committed with
regenerated `fmv_crc` goldens on the strength of a printed number.
`make_xa_fixture.py` runs ffmpeg with `check=True` and asserts the golden's
size, like its stereo twin already did.

**`sbsp_headless` checks the bytes.**  `loadAndReport` checked
`size > 0` and a non-NULL buffer and only printed the CRC, so a read from
the wrong sector or with the wrong stride passed.  It now reads the same
bytes straight from `BIGLUMP.BIN` at the file's FAT offset, in the
directory the libcd shim resolved (`Port_CdDataRoot`), and requires them
identical - independent of what a data build puts in the file.

**The LZNP encoder is under ctest.**  `tools/lznp-src/roundtrip_test.cpp`
(encoder against the game's `source/utils/lznp.cpp` decoder: zeros,
repeats, noise, a mixed buffer, 200 fuzzed buffers and `str_frame1.bin`)
was a hand-built proof; it is the `lznp_roundtrip` unit test now, and a
file named on its command line that cannot be read fails it rather than
being skipped.  `lznp_exe_matches_source` builds the CLI from the same
sources and requires the committed `port/tools/lznp.exe` - the LFS binary
every actor pack goes through in `build-data` - to encode three synthetic
buffers and the fixture byte-identically; an LFS pointer standing in for
the exe fails it too.  CI's two test jobs check out without LFS (the
133 MB track stays with the data job and its cache), so each fetches that
one 22 KB object with `git lfs pull --include port/tools/lznp.exe`.
(Issue #105 removed that exe and this test; `lznp_x64_exe_matches_source`
holds `port/tools/x64/lznp.exe` to the same check, below.)
`stretch_keycaps.py --check` was already a CI step.

Two findings of the review were fixed before this change: the ClearImage
row checks sample column 512 since issue #60, and the maximum-size G3
compares every pixel against an int64 reference (above).

### Vulkan presenter and window robustness (issue #63)

Shim-only: `vk/vk_present.cpp`, `vk/shaders/present.frag` (and its
regenerated `.spv.h`), `vk/viewport.cpp`, `gpu/vram.cpp`, `host/window.cpp`,
`host/diag.cpp`, `tests/gpu_test.cpp`.  Game logic, frame CRCs and the
renderer revision are untouched; what changed is what the presenter does
when something goes wrong, and one colour expansion.

**A swapchain that cannot be built yet no longer ends the presenter.**
`VkPresent_Init` failed when `createSwapchain` did, and `window.cpp` then
never called the presenter again - so a window minimized at launch (a
"Run: Minimized" shortcut, `start /min`), whose surface is 0x0 and whose
build is `buildSwapchain`'s "retry later", stayed black for the whole
session once restored.  Init now finishes without a swapchain, says
`[vk] no swapchain yet (the surface has no size: minimized?)`, and
`VkPresent_Frame` builds it when the window has a size, announcing
`[vk] swapchain built: WxH` once.  `buildSwapchain` records a 0x0 surface
in `s_swapZeroExtent`, because SDL still reports the window's logical size
while it is iconic: such frames are waited for however long, while a
surface with a size whose swapchain fails to build 300 frames running
stops the presenter (below).  The flag is cleared before the surface
query, so a query that fails counts as a failed build, never as the
minimized wait of an earlier one; a stale flag kept the retry count at
zero and a lost surface logged one line a vblank for the rest of the
session.  A surface or device reported lost by that query stops the
presenter at once.  Verified by launching minimized from PowerShell and
restoring the SDL window after a second: the two lines appear in that
order.

**The render pass chains the acquire.**  The attachment starts
`UNDEFINED` with no subpass dependency, so the implicit one began at
`TOP_OF_PIPE` and the layout transition and clear were not ordered after
the acquire semaphore's wait at `COLOR_ATTACHMENT_OUTPUT`.  A
`VK_SUBPASS_EXTERNAL -> 0` dependency on that stage with
`COLOR_ATTACHMENT_WRITE` fixes it.  Measured with the Khronos validation
layer's synchronization validation on the x64 build (the SDK ships no
32-bit layer, so the MinGW exe cannot load it): 180 vblanks of level 1-1
raise 10 `SYNC-HAZARD-WRITE-AFTER-READ` reports on the previous exe and
none on this one.

**Hard errors are said once and stop the presenter.**  `DEVICE_LOST` from
`vkGetFenceStatus` read as "slot busy", and `DEVICE_LOST` / `SURFACE_LOST`
from acquire or present fell into a bare `return`, so after a TDR the game
ran on behind a frozen frame with nothing in the log.  `presenterLost`
prints one `[vk] <call> failed (<code>), device lost - presenter stopped;
the game runs on behind the last picture` and sets `s_dead`; every later
frame returns at once.  `SBSP_SELFTEST=vklost@<vblank>` makes the next
fence read as `DEVICE_LOST` so the path can be exercised: one line, the
run reaches its `--exit-after`, exit 0.

**A failed submit is recovered, not papered over.**  When `vkQueueSubmit`
failed, the acquired image was never presented and `s_semAcquire[slot]`
kept a pending signal that the next frame then passed to acquire again
(invalid), while each failure leaked an image until acquire returned
`NOT_READY` for good.  The path now consumes the pending signal with a
wait-only submit that signals the slot's fence, waits for that fence, and
rebuilds the swapchain, which retires the orphaned image with the old
one; a lost device, or a recovery step that fails itself, stops the
presenter instead.  The semaphore is not destroyed and recreated: the
signal is owed by the presentation engine, which `vkDeviceWaitIdle` does
not wait for, so it could land on a freed handle (review of PR #78).
`SBSP_SELFTEST=vksubmit@<vblank>` makes one submit fail with nothing
queued, as an out-of-memory would: on the x64 build under the validation
layer the run logs the one `vkQueueSubmit failed (-2) - frame dropped,
swapchain rebuilt` line, keeps presenting, reaches its `--exit-after` and
raises no validation message.  (The old recovery raises none on this
NVIDIA driver either - the race depends on when a driver signals the
acquire - so the change rests on the specification.)

**No Vulkan loader still gives a window.**  `SDL_WINDOW_VULKAN` makes
`SDL_CreateWindow` load the loader, so without `vulkan-1.dll` there was no
window at all - no focus, no close button, the music playing until the
console was killed - and the promised black window was unreachable.  The
window is created again without the flag, the presenter is not started,
and the "window will stay black (frame dumps still work)" line is printed.
Verified with `SDL_VULKAN_LIBRARY=no-such-vulkan-loader.dll`: the previous
exe logs `SDL_CreateWindow failed` and runs windowless, this one makes the
window and exits cleanly at its `--exit-after`.

**A title-bar drag pauses the audio like a focus loss.**  Win32's modal
move/size (and system-menu) loop runs inside `SDL_PollEvent`, so the pump
delivered no vblank for as long as the user held the title bar while the
audio thread droned on the frozen voice state and speech drained.  SDL
sends `SDL_EVENT_WINDOW_EXPOSED` with `data1 == 1` from inside that loop,
which only an event watch can see: `liveResizeWatch` pauses the audio
device, prints `[host] paused (window move/size)` and keeps the picture up
(a throttled `VkPresent_Frame`); the first poll after the loop resumes the
audio, books the time into `[summary] paused=`, prints `resumed after
N.Ns (window move/size)`, and answers one `Host_PausePoll` with "paused"
so the pump rebases its clock on the resume edge instead of bursting the
vblanks the loop ate.  Verified with a real drag driven from PowerShell
(mouse down on the caption, move, hold, up): `paused` / `resumed after
3.0s` and `paused=3.0`, with the run still ending at its scripted vblank.
Two follow-ups from the review of PR #78:
- A scripted run (`Port_HarnessRun`: a replay, a harness route) gets no
  rebase answer.  That answer costs the pump step it lands on, which
  returns before its bare-pump replay check, so dragging the window of a
  replay could skip a recorded `# bare` vblank and fail it with exit 13.
  A scripted run fires its vblanks where the recording says, not by the
  wall clock, and is left out exactly as from the focus-loss pause.
  `replay_test` drags (the event watch's `EXPOSED`, data1 1) just before a
  recorded bare-pump vblank and requires it to fire there.
- `paused=` counts a focus pause and a drag once where they overlap.
  Each booked its own length, so a focus-paused window dragged for 10 s,
  its focus back in the same poll that ended the drag, booked the 10 s
  twice.  One interval now opens when the first of them starts and is
  booked when neither holds.  `window_test` (new) drags inside a focus
  pause and requires the total not to exceed the wall time it covers;
  the old bookkeeping booked 0.70 s in 0.42 s.

**Dumps and the window agree.**  The shader expanded 5-bit channels as
`c / 31` (white 0xFF) while `GPU_ReadDisplayPixelRGB`, which feeds
`--dump-frames`, used `c << 3` (white 0xF8), up to 7 levels apart per
channel.  Both now use `(c << 3) | (c >> 2)`, the full-range expansion
DuckStation and Mednafen use for the same conversion; the dump side is
`gpu_test`'s "15bpp channels expand to full range".  BMPs dumped before
this change are darker by that amount; the frame CRCs, over VRAM
halfwords, do not move, so `--compare-frames` and the renderer revision
are unaffected.

**Comments.**  The presenter header describes the two-slot, fence-gated
sync model and the scale modes instead of the M2 "one command buffer,
vkQueueWaitIdle per frame"; `viewport.cpp`'s integer mode says 2k/3 window
pixels per source column (2 only at k=3), as the Presenter paragraph above
already did.

### Frame dumps honour SetDispMask (issue #27)

`port/psyq/host/framedump.cpp` + `framedump.h` (new), `host/window.cpp`,
`tests/framedump_test.cpp` (new).

The presenter shows black while `SetDispMask(0)` is in force
(`pc.mask = g_gpu.dispMask`), but `--dump-frames` wrote whatever sat in the
display rect.  A dump taken between `FMV_play`'s `SetDispMask(0)` and
`SetDispMask(1)` showed content the screen was blanking, so the #26
investigation overstated how long that corruption was visible.

The BMP writer moved out of `window.cpp` into `host/framedump.cpp` as
`Host_WriteDisplayBMP(path)`, declared in `host/framedump.h` with C++
linkage so a signature change fails to link.  With the display masked it
writes black pixels at the same size under the same name, so file and
vblank indexing stay stable, and the `[host] wrote` line says `masked` (it
no longer repeats the vblank number, which is in the file name).  Pixels
are still read only through `GPU_ReadDisplayPixelRGB`, so unmasked dumps
are byte-identical to the old writer's.  A failed write (full disk, lost
share) returns 0, logs `cannot write ... (write failed)` and removes the
short file instead of logging `wrote`.  The frame CRCs (`GPU_DisplayCRC32`)
hash VRAM, masked or not, and say `masked` on the `[frame]` line; they do
not move.

The displayed size has one definition: `GPU_DisplayWidth()` /
`GPU_DisplayHeight()` in `gpu/gpu_core.h` (`GPU_DEFAULT_DISP_W/H`, 512x256,
for the moment before anything has set a mode).  The dumper, the frame CRC
and the presenter each carried their own `dispW ? dispW : 512` copy - six in
all - and now call it; the numbers are unchanged, so no CRC moves.

`framedump_test` (unit) pins it: mask=1 pixels match
`GPU_ReadDisplayPixelRGB` for an offset display rect, mask=0 gives an
all-black file with the same header and size, and an uncreatable path
returns 0 and leaves no file.  Its temp files carry the process id, so
trees running ctest at once do not collide.  The window-shaped 4:3 dump
is issue #53's, not part of this change (next section).

### Frame dumps at the window's shape (issue #53)

`port/psyq/host/framedump.cpp` + `framedump.h`, `host/window.cpp`,
`host/args.cpp`, `tests/framedump_test.cpp`.

**Judge sprite art at the window's 4:3 shape, never at the raw dump's.**
A `--dump-frames` BMP is the framebuffer pixel for pixel, and a viewer
shows it at square pixels.  The game's 512x256 frame is scanned out into a
4:3 box, so on screen each of its pixels is 2 wide by 3 tall.  Climax drew
for that (`+butC.bmp` is 18x11 so the circle comes out round), so their art
looks 1.5 times too wide in a raw dump, and art drawn for square pixels
looks right in the dump and squashed in the game, which is how the #43 key
caps shipped (entry 55).

`--dump-aspect` / `SBSP_DUMP_ASPECT=1` also writes `sbsp_frame_<n>_4x3.bmp`
beside each `sbsp_frame_<n>.bmp`: the same frame at the window's shape,
black while `SetDispMask(0)` is in force like the raw one.  Review art from
that file at 100%; the `+butC` circle must look round.

The size comes from the display's line count: each line is repeated
k = 768 / lines times (at least once) and the width is the rounded 4:3
width of that height.  That is the picture the default 1024x768 window
shows at `scale=integer`, and `framedump_test` checks the two agree for
every line count from 1 to 512.  The display's width does not enter, since
the box is 4:3 whatever it holds.

| display | where | 4:3 dump | per source pixel |
|---|---|---|---|
| 512x256 | game and frontend | 1024x768 | 2 x 3 |
| 320x240, 24bpp | FMV | 960x720 | 3 x 3 |
| 256x240 | `ResetGraph(0)`'s mode, replaced by vblank 1 | 960x720 | 3.75 x 3 |
| 640x480 / 512x480 | interlaced, not used by the game | 640x480 | 1 x 1 / 1.25 x 1 |

Rows are whole repeats and columns nearest-neighbour: each output column
shows the source column under its centre, from a table built once per dump.
That gives exact blocks in both modes the game displays; only a width that
does not divide (the reset mode) gets columns 3 or 4 wide.  Rows are kept
whole because a resampled row draws a one-line feature one line thick here
and two there, the same reason the presenter's `integer` mode exists.  There
is no filtering, so every colour in the file is one the game drew and the
pixel edges stay where the art put them.

The raw dump is unchanged: still written first, still the default, and the
same bytes.  Both shapes go through one writer, and the raw call reads
source column x for output column x, as before.  #82's review took out the
earlier 4:3 groundwork (an aspect argument to the raw writer, a size taken
from `vk/viewport.cpp`, a 64-bit divide per pixel) to leave this issue its
own design.  Here the 4:3 path is a function of its own, works out its size
itself and maps columns through the per-dump table; the test, not the
dumper, ties it to the presenter's arithmetic.

`framedump_test` (unit) adds: the size for 240, 256, 480 and 512 lines and
against `Port_ViewportRect` for every line count; 512x256 gives 1024x768
with pixel (x,y) equal to raw pixel (x/2, y/3); an offset 24bpp 320x240
frame gives 960x720 in 3x3 blocks; 256x240 gives columns 3 or 4 wide, in
order, none missing; a masked 4:3 dump is black with the unmasked header;
an unwritable path returns 0.

### Build scripts: one tool setup, MSYS2 only (issues #15, #16, #42, #51)

`build/globals.mak`, `makefile.gfx`, `makefile.gaz` (`cddata` only),
`port/build-data.sh` + `.cmd`, `port/build-psx.sh` + `.cmd`,
`port/require-msys2.sh`, `port/clean.cmd`, `.gitignore`.  No game source
changes, and `Spongey.cpe` does not move (`psx_identity.py build`, head
and base: USA DEBUG-NOLINE `1084A321` and FINAL `367F237E`).

**One tool setup (#16).**  `globals.mak` pins every utility to the 1999
cygwin binaries in `tools/cygwin` and exports a `;`-separated `PATH` and
`Path` for them.  Those binaries crash on Windows 10/11, and both wrappers
used to override all of it on the make command line.  One guarded block
in `globals.mak` did it instead, keyed on `MAKE_HOST` (removed by #98's
last step, "No MSYS2" below: nothing runs the makefiles now):
- **MSYS2's make** (4.x, built for cygwin: `x86_64-pc-cygwin`, or
  `x86_64-pc-msys` from MSYS2 releases before the triplet changed) gets
  MSYS2's own utilities and a POSIX `PATH`: `/usr/bin`, `port/tools`,
  `tools`, `tools/data/bin`, `tools/psyq/bin`, `egcs`.  That is the two
  wrappers' lists merged, in their order.  The order matters for one
  name: `lznp.exe` is in both `port/tools` and `tools`, and the
  `port/tools` build (from `tools/lznp-src`) must shadow the 16-bit one.
  No other file name is in more than one of those directories.  `Path`
  is not exported, since MSYS2 already folds Windows' `Path` into `PATH`.
- **`tools/make.exe`** (GNU make 3.79, which has no `MAKE_HOST`) keeps
  the original pins, so `MakeUSA.bat` and friends read as before.
- **Any other make stops** with an error naming MSYS2's make: a native
  Windows make 4.x (`MAKE_HOST` `Windows32`, e.g. Git Bash's WinGet make),
  which can run neither set of tools, and a make before 4.0 that isn't
  3.79 (GnuWin32's 3.81 has no `MAKE_HOST` either), which would get the
  1999 tools that no longer start.

A bare `make -r -f makefile.gfx VERSION=DEBUG TERRITORY=USA
USER_NAME=CDBUILD` from an MSYS2 shell is now exactly what
`build-data.sh` runs.  `build-psx.sh` still adds the PS1-only staging:
`sn.ini`, the temp directory, `MSYS2_ARG_CONV_EXCL` and `PSYQ_PATH`.

**MSYS2's bash only (#51).**  Both scripts source one check,
`port/require-msys2.sh`.  It stops unless `MSYSTEM` is set, MSYS2's
`/usr/bin/pacman` exists, and each tool the script runs is in `/usr/bin`
(`make`; `make` and `flock` for `build-psx.sh`).  Git Bash sets
`MSYSTEM=MINGW64`, but it has no pacman, and its `/tmp` is not MSYS2's.
A non-login MSYS2 bash has no `MSYSTEM`.  The message names what this
shell lacks and gives the `.cmd` and the MSYS2 command line.  make (and
flock) run from `/usr/bin` by absolute path.  `build-psx.sh` also
upper-cases `TERRITORY` and `VERSION`, accepts only `USA`/`EUR` and
`DEBUG`/`FINAL` plus `--identity-noline` (entry 64), and rejects any other
`-` word, so a mistyped option can't become a territory.  It runs make
under `flock /tmp/sbsp-psx.lock`, MSYS2's `/tmp`, where ccpsx's fixed
`PQ3` file lives, and says so when it has to wait (taken once since #90,
below).  The `.cmd` wrappers set
`MSYSTEM=MSYS`, so they work from Git Bash too (it exports `MINGW64`).
`build-pc.sh` was left alone: it puts `$MSYS2_ROOT/mingw32/bin` first on
`PATH` before calling cmake, so its tools never come from a PATH lookup
that could find something else.

**Why EUR data failed (#42).**  It was not EUR, and not a flake.  From Git
Bash, the old `build-data.sh` ran the WinGet make.  Git Bash converts the
`PATH=/usr/bin:...` argument into a Windows list, so that make found Git's
coreutils and perl and got as far as the sprite sheet.  A native make runs
a recipe with glob characters as `sh.exe -c "..."` through CreateProcess,
and an msys `sh` (Git's or MSYS2's) started by a native program keeps only
about the first 8K of its command line.  The parkgrab line is about 9K, so
the last sprites and `-t`/`-l`/`-o` never reached it.  parkgrab added the
files it got, never saw `-o`, wrote nothing and exited 0, and the next
line's `mv` failed.  The old script from Git Bash fails that way on an
empty `out/EUR` and on an empty `out/USA`.  An 8191-character cut of the
2026-09-19 sprite list (before the key caps) ends exactly at
`graphics/sfx/+explosion0006.bmp`, the issue's last line.  Under MSYS2's
make the whole line arrives (a probe exe in parkgrab's place got all
9,434 characters).  The sprite rule now checks for `sprites.h` before the
`mv`, names parkgrab, and deletes `Sprites.Spr` so the next run retries.

**No `nul` file (#15).**  Three `makefile.gfx` recipes redirected `lznp` to
`nul`, which MSYS2's `sh` creates as a real file at the root.  Explorer and
`del` can't remove it.  They now use `/dev/null`, which the 1999 route's
`tools/cygwin/sh.exe` takes too, and so does `makefile.gaz`'s `cddata`
rule (its `rar` line), which `build-psx.sh` never runs but a hand `make`
can.  Trees built before the fix can still have the file, so the
safeguards stay: `.gitignore` keeps its `nul` entry, `clean.cmd` still
deletes one through `\\?\`, and `build-data.sh` deletes a stray root
`nul` before it builds (MSYS2's `rm` can).

## Game-source changes (keyboard prompt icons, issue #43)

**The problem.**  Every "press this to do that" line in the game draws a pad
icon beside it, and all eight icons (`Graphics/UI/+but*.bmp`, 18x11 4bpp) are
PlayStation glyphs.  On PC the player is usually on the keyboard, where the
glyph says nothing: the jellyfishing-net prompt told them to press square,
circle and triangle when the keys are `A`, `X` and `S`.  The glyphs are also
compile-time constants, so they could never be right for a binding chosen at
run time through `sbsp.ini`.

47. **`port/psyq/host/input.cpp`** — `Port_InputPromptCap(button)` answers with
    the key cap to draw for a pad button, and `Port_InputPadActive()` says
    which device the prompts should describe.  The scancode → cap table lives
    beside `g_keys[]`, the only place a binding lives, and the shim answers
    with a cap id rather than an SDL scancode so no game code needs SDL.
    `PORT_CAP_NONE` means "keep the PS1 glyph" and is the answer for a
    gamepad, for `prompt_icons = pad`, and for a key rebound to something the
    art set has no cap for.  The active device is tracked in
    `Port_InputFrame` from whichever of the keyboard/gamepad masks actually
    produced buttons that vblank (a frame where both or neither are pressed
    leaves it alone, so the icons do not flicker), seeded by plug/unplug.

48. **`source/system/asmport.h`** — the `PORT_CAP_*` enum and the three
    declarations, in the existing `#ifndef PSX_MIPS_ASM` shared-contract
    block.  The PS1 build compiles none of it.

49. **`source/pad/padicon.cpp`, `source/pad/padicon.h`** (new TU, added to
    `makefile.gaz` `pad_src` and regenerated into
    `port/cmake/game_sources.cmake`) — `CPadIcon::getFrame(PAD_*)` is the one
    resolver every draw site now calls instead of naming `FRM__BUT*`.  It
    holds the pad-button → PS1-glyph table and the cap → `FRM__KEY*` table;
    on the PS1 toolchain the whole keyboard arm is `#ifndef PSX_MIPS_ASM`-ed
    out and it is a plain lookup.  The cap art has no combined Up+Down
    sprite, so the one prompt slot that wants both (the coral blower's aim
    line) draws the two arrow caps side by side, exactly as it draws the two
    PS1 glyphs.

50. **`Graphics/UI/+key*.bmp` (14 new, Git LFS), `makefile.gfx`** — the key
    caps, cut from the `Keyboard_Thick_v1` sheet.  Same 4bpp/`+`-prefixed
    convention as `+but*.bmp` so `parkgrab` generates `FRM__KEY*` for free.
    The cuts are 14x14 for the letter and arrow caps and 16x14 for
    `ENTR`/`SHFT`, every cap padded to a common 14px height so prompt rows
    line up; entry 55 below says why what the data build actually eats is
    20x14 and 24x14.  All fourteen share one 16-entry palette, so the whole set costs a single CLUT (`PAL__KEYA`);
    `Sprites.Spr` grows 180 bytes, which is why `port/tests/headless.cpp`
    carries a new `EXPECT_SPRITES_SIZE`.

51. **The ten draw sites** — `source/player/player.cpp` (in-game item
    prompts), `source/frontend/options.cpp` (controls readout + footer),
    `source/frontend/start.cpp`, `source/save/save.cpp`, `source/map/map.cpp`,
    `source/shop/shop.cpp`, `source/game/convo.cpp`,
    `source/game/bosstext.cpp`.  Most already measured `fh->W` and re-centred,
    so they needed only the resolver call.  Three did not:
    - `player.cpp` stepped by a hardcoded `PromptXGap=20` (the 18px glyph plus
      2); now `getFrameWidth(icon)+PromptIconGap`, which reproduces the
      original spacing exactly for the glyphs.
    - `convo.h`'s `TEXTBOX_BUTTONS_GAP=20` became `TEXTBOX_BUTTONS_ICON_GAP=2`
      added to the measured up-cap width — measured whether or not the up hint
      is drawn, so the down arrow does not move as the page changes.
    - `shop.cpp` stepped the cross and triangle icons back by `fh2->W`, the
      *right arrow* header left over from the line above.  Invisible while
      every icon was 18px wide; wrong as soon as they are not.  Now `fh1->W`.
      (That moved the PS1 glyphs 3px too: entry 61 keeps `fh1->W` for key
      caps only.)

52. **`port/psyq/host/ini.cpp`, `port/psyq/host/args.cpp`** — `prompt_icons`
    (`SBSP_PROMPT_ICONS`) `auto|keys|pad`.  `auto` follows the device in use.
    In a scripted run (`--pad-file` / `--pad-script`) it follows the
    recording's `# prompt` marks instead - key caps when there are none -
    so a replay draws what the recording drew and a harness run draws the
    same on every machine, plugged-in pad or not (issue #58; the earlier
    advice to pin `keys` for a recording is obsolete, and pinning it for a
    replay only forces a difference from the recording, which is said once).

53. **`source/gfx/font.cpp`** (github issue #24) — every `fontTab[_char]`
    lookup now indexes through `(u8)`.  `fontTab` is a 256-entry table whose
    upper half is live: `0x91`/`0x92`, the Windows-1252 quotes the dialogue
    text really uses for its apostrophes, map to the `'` glyph, and
    `0xC0`-`0xFF` carry the accented EUR characters.  `_char` is a plain
    `char`, which is signed on x86, so `0x92` read `fontTab[-110]` - from
    *before* the table - and whatever junk sat there was used as a sprite
    frame number.  With a kind link layout that was a wide blank gap where the
    apostrophe should be (#24 as filed).  It is layout-dependent, though: the
    extra sprites of #43 moved the data, the junk became a frame whose header
    was garbage, and `getFrameHeader()` of it drew a screen-high slab sampling
    the framebuffer - the clear colour at first, then a column of grass -
    across every dialogue line containing an apostrophe.  Same latent-bug
    class as #13/#17/#19: harmless-by-luck on PS1, visibly broken on Win32,
    and it would have taken out every accented glyph once the EUR text came up.

54. **`build/mklevel.pl`, `makefile.gfx`** — the generated level rule now
    depends on `$(INC_DIR)/Sprites.h`, which gets a rule of its own (it is only
    a side effect of the `Sprites.Spr` rule).  `MkLevel` bakes the sprite frame
    numbers that header defines into the `.lvl`, but the rule named only the
    `.mex`, so a from-scratch build could run `MkLevel` before the header
    existed and an incremental build never rebuilt a level after the sprite
    bank changed.  Not the cause of #24's symptom, but the same family of
    missing dependency, found while chasing it.

55. **`port/art/keycaps/` (new), `port/tools/stretch_keycaps.py` (new),
    `Graphics/UI/+key*.bmp`** — the caps went in at the size they were cut,
    and a square cut is not a square cap.  The game draws into a 512x256
    frame that is scanned out into a 4:3 box (`vk/viewport.cpp`, a CRT before
    that), so a pixel on screen is 1.5 times taller than it is wide, and
    Climax's art is drawn in that space: `+butC.bmp` is 18x11 because a round
    circle button has to be 18 across to come out round at 18*2/3 = 12 by 11.
    The 14x14 caps came off a sheet drawn for square pixels, so in the window
    they read as narrow upright slabs - 9.3 across by 14 down.  It got through
    review because the screenshots were `--dump-frames` BMPs blown up 2x,
    which is to say at square pixels, where the caps look right and the PS1
    glyphs look stretched.  **Judge sprite art at the window's 4:3 shape, not
    at the dump's** - `--dump-aspect` now writes that shape beside each dump
    (issue #53, "Frame dumps at the window's shape").  The artist's cuts now
    live in `port/art/keycaps/` and `stretch_keycaps.py` writes the `Graphics/UI`
    copies the data build eats, every column resampled to the largest even
    width no wider than 1.5x the master: 14 -> 20, 16 -> 24.  Even, because
    the resample is mirror-symmetric about the centre line, which is what
    keeps an up arrow pointing straight up; 21 is the exact 1.5x and cannot
    be symmetric with a 14px master, and
    of the two even neighbours 20 doubles six of the fourteen columns rather
    than eight, so the letter strokes stay nearer the master's weight.
    Nearest-neighbour only - nine colours on one shared CLUT leave no room for
    filtering to invent more.  `--check` re-derives and compares instead of
    writing.  The bank did not change size (the packer trims each frame and
    the pages had room), so `EXPECT_SPRITES_SIZE` stands.  Before and after at
    the window's shape: `docs/assets/issues/43-key-caps-aspect.png`.  Every
    draw site already measured `fh->W`, so no game source moved.

Covered by `port/tests/pad_test.cpp` (the cap table, the three modes, a
rebind following its key, and the fall back to the glyph for a key with no
cap art) and by the `playthrough` label on both toolchains.

**Still PS1-worded (deliberately not changed).**  `data/translations/text.dat`
says "Press the **X button** to continue" (the memory-card result screens) and
"PRESS **START**".  One string table serves both builds, so editing it would
make the PS1 build wrong; saying it correctly on each needs device-aware text
(a runtime substitution in the shim, or a second string set), which is a
larger change than an icon swap and is left for its own issue.

## Game-source changes (replay judging, issue #67)

Both inside `#if !defined(PSX_MIPS_ASM)` arms whose `#else` re-synced the
PS1 build's `__LINE__` with `#line`, so `Spongey.cpe` was unchanged; see
"Replay judging (issue #67)" for the evidence.  Entry 65 retired those
`#else` arms.

56. **`source/game/game.cpp` (`CGameScene::render`), `source/system/asmport.h`** -
    at the end of `render()`, `Port_PauseMenuDrawn(...)` tells the shim, once
    per frame the Game scene renders, whether the pause menu is in it: the
    menu is active and the state is one whose render goes through
    `render_playing`, which draws it (every state but the boss intro and
    the lives screen on the way to it).  DEBUG draws that menu with one
    more line, so a replay on the other build type does not compare an
    epoch's display CRC while the menu is among the last three frames
    built (`host/input.cpp crcSkipped`).  At render rather than in
    `think_playing`: that is the frame the CRC will see, and `think_playing`
    can run three times in one frame (a teleport).  In `render()` rather
    than `render_playing()`: every Game frame reports, so on the lives
    screen or the boss intro the record ages out instead of standing still.

57. **`source/memcard/saveload.cpp` (`CSaveLoadDatabase::allocateBuffer`)** -
    `memset(m_tempBuffer,0,m_bufferSize)` after the `MemAlloc`.  The buffer
    is a whole 8 KB card block of which the save fills 0x331 bytes; the rest
    went to the card, and into its MD5, as stale heap bytes that differ
    between DEBUG, FINAL and x64.  Zeroed, every exe writes the same card.
    The PlayStation build keeps writing its heap (retail behaviour).

## Game-source changes (memory card, issue #57)

The rest of issue #57 is shim-side, in `port/psyq/mcrd/mcrd_card.cpp`
(its header comment holds the host-file policy), with `mcrd_test` cases
for each:

- **20-char names.**  A `DIRENTRY.name` holds 19 chars + NUL, so a
  20-char card name (product code + 8, e.g. another game's save in an
  imported card) is listed as its first 19.  `findFile` now matches
  exactly first and then lets a 19-char name resolve to the 20-char card
  name it starts with (first match wins if two share those 19).
  `Card_CreateFile` refuses a name Dirents would list the same as an
  existing file, so every listed name opens exactly one file.
- **Never format or replace a card that exists.**  `Card_Open` creates a
  card only when `fopen` says `ENOENT` and `GetFileAttributesA` agrees
  (file or path not found), and moves it in without
  `MOVEFILE_REPLACE_EXISTING`.  A card0.mcd that exists but cannot be
  read (access denied, a sharing lock, a read error) or is not 128 KB
  (0 bytes included) is logged to stderr, left alone, and the session
  runs with no card (latched; no retry, no message box).  A corrupt
  128 KB image still loads unformatted.  `cardFlush` commits the temp
  file (`fflush` + `_commit`) before the write-through rename.
- **Rollback.**  CreateFile, DeleteFile, WriteFile, Format and Unformat
  snapshot the image first and restore it when the host write fails, or
  when WriteFile's chain walk fails partway, so a failed save no longer
  leaves an orphan file in memory that blocks every retry.

None of it changes the bytes written: existing card0.mcd files load as
before, and the replay/parity card comparisons (issue #67) are
unaffected.  The one game-source change:

58. **`source/system/main.cpp` (`DoAutoLoadPC`, autoload timeout)** -
    `autoloadDb.getLoadStatus();` directly after the closing
    `MemCard::Stop()`.  If the 120-frame load wait gives up with the
    read still in flight, the stack `CSaveLoadDatabase` went out of
    scope holding its `MemAlloc`'d `m_tempBuffer` (the destructor frees
    only the header), leaking it from the arena for the session.  Stop
    runs `InvalidateCard` (`CS_NoCard`, `s_currentCommand = CmdNone`),
    so the call takes `getLoadStatus`'s existing "card removed" branch
    (`saveload.cpp`, unchanged), which frees the buffer and clears
    `m_loading`/`s_callbackEnded`; with no load in flight it is a no-op
    returning `INACTIVE`.  It has to follow Stop.  Inside the entry #21
    `#if !defined(PSX_MIPS_ASM)` block, so the PlayStation build compiles
    none of it, but the added lines move every PS1 line below the block;
    the only `__LINE__` user there is the `ASSERT` in `SaveScreen`, which
    a CD build compiles out, so `Spongey.cpe` is expected unchanged.

## Game-source changes (key cap row pitch, issue #50)

Inside `#if !defined(PSX_MIPS_ASM)` arms whose `#else` kept the original
code and re-synced `__LINE__` with `#line`, as #67 did, so `Spongey.cpe` was
unchanged: USA DEBUG and FINAL hashed the same before and after from clean
builds (`port/tools/psx_identity.py build`, new with this change, as is
`port/docs/psx_byte_identity.md`).  Entry 65 retired those arms, the
`#line`s and the frozen PS1 copies with them.

59. **`source/pad/padicon.h`, `source/player/player.cpp`, `source/map/map.cpp`** -
    #43 measured the icons horizontally but left two sites stacking rows by
    a pitch set for the 11px glyph: the in-game item prompts (`PromptYGap`
    12) and the map's Start/Save pair (`MAP_INSTRUCTIONS_Y_SPACE_BETWEEN_LINES`
    13).  The 14px caps overran both, each cap's dark underside sitting on
    the cap below.  `CPadIcon::getRowPitch(bank, button, glyphPitch)` and
    `getFrameRowPitch(bank, frame, glyphPitch)` are the vertical twins of
    `getYOffset` / `getFrameYOffset`.  They read the icon's height from the
    sprite bank themselves, so the measured icon is the drawn one.  A cap
    steps by its height plus `KEYCAP_ROW_GAP` (1, the air slot select's 15px
    pitch already leaves), or by the glyph pitch if that is more; a glyph
    always steps by the glyph pitch.  `promptRender()` takes the largest pitch any
    icon in the prompt asks for and steps every row by it, title included,
    so the rows stay evenly spaced; the bottom row stays where it was and
    the prompt grows upward (3px a row, 9px for the net).  The map steps
    from Start to Save by the Start icon's pitch.  The button -> icon
    switch moved into a static `promptIcons()` so the measuring pass and
    the drawing pass cannot disagree; the PS1 arm kept it inline, where
    its `ASSERT` sat on its original line.  (Entry 65 replaced both with
    one `PROMPT_ICONS` macro and retired the arms.)  Glyph frames
    (`prompt_icons = pad`) are byte-identical before and after on both
    screens.  Before and after: `docs/assets/issues/50-key-caps-pitch.png`.

60. **`source/system/asmport.h` (`PC_PS1`), `map/map.h`, `game/convo.h`,
    `shop/shop.h`, `frontend/start.h`, `frontend/options.cpp`** - key caps
    centred on their text by measurement.  #43 tuned each site's
    `*_KEYCAP_*` offset by eye.  A survey of every prompt screen, using the
    exact sprite rectangles each frame draws, found five sites where the
    cap's centre sat off its label's (label top to baseline):
    - the map, shop and slot select caps 1px low;
    - the dialogue box `Z OK` 2px low;
    - the Options > Controls readout 0.5-1.5px high.

    Each moves by the measured amount:
    - map, shop and slot select offsets 3 -> 2;
    - `TEXTBOX_KEYCAP_YOFF` `TEXTBOX_HEIGHT+6` -> `+4` (the same 2px the
      in-game prompt's `PromptKeyCapYOfs` already uses for the same
      geometry);
    - `CAP_ROW_NUDGE` 2 -> 3.

    All 29 cap rows across the 9 screens now sit within half a pixel of
    their text's centre.  The PS1 glyph frames are byte-identical.

    These constants reach the PS1 build too, through `CPadIcon::getYOffset`'s
    run-time select, so each new value is written as
    `PC_PS1(pc_value, ps1_value)`: a new one-line macro in `asmport.h` that
    hands the PS1 compiler exactly the old tokens.  That is the same-line
    pattern `port/docs/psx_byte_identity.md` recommends, with no `#if` arm
    and no `#line`.  `start.h` now includes `system\global.h`, as `map.h`
    and `shop.h` already do, so the macro is defined wherever the header is
    read first.

## Game-source changes (PS1 identity, issue #56)

Issue #56 found that the PS1 build no longer matched `master`, while this
file's header still said every entry compiled identically.  The deliberate
PS1 changes stay.  The header now says what is held (each change against
its base), and `port/docs/psx_byte_identity.md` lists the entries that
change the PS1 game on purpose.  Three fixes came from the same review:

61. **`source/shop/shop.cpp` (cross and triangle step)** - changes the PS1
    build on purpose.  Entry 51 stepped the cross and triangle icons back by
    their own width (`fh1->W`) instead of the right arrow's (`fh2->W`).  In
    the sprite bank the trimmed right arrow is 15px wide and the cross and
    triangle are 18px, so the original step lined the three glyphs' right
    edges up, and `fh1->W` drew the cross and triangle 3px to the left: on
    the PS1, and for a PC player on a gamepad.  A glyph steps by the
    right-arrow *glyph's* width again, read as
    `getFrameWidth(getPsxFrame(PAD_RIGHT))` and not as `fh2->W`.  On PC `fh2`
    is whatever Right resolved to, and a keyboard player whose Right key has
    cap art but whose Cross or Triangle key has none got the glyph stepped
    by the 19px cap: 4px too far left (found reviewing #83).  A key cap
    keeps `fh1->W`.  It is written
    `PC_PS1((isKeyCap(...)?fh1->W:getFrameWidth(getPsxFrame(PAD_RIGHT))),fh2->W)`,
    so the PS1 compiler gets the original expression and the PS1 layout is
    `master`'s again.  The comment above it keeps its four lines, so no
    `__LINE__` below moves.  Before and after, glyphs (`prompt_icons = pad`)
    in the `bonus1` route's shop at vblank 450:
    `docs/assets/issues/56-shop-step.png`.  The same frame with key caps is
    byte-identical before and after.  With Cross and Triangle on uncapped
    keys (`--set key_cross=K --set key_triangle=L`) their rows match the
    all-glyph frame pixel for pixel.

62. **`source/game/bosstext.cpp` (page 0 icon offset)** - page 0 draws the
    Down icon but took its y offset from `getYOffset(PAD_UP, ...)`.  A glyph
    and a key cap use different offsets, and each button resolves on its
    own (a key with no cap art keeps the glyph), so with Up and Down on
    different kinds of key the Down icon sat 2px off its text.  The offset
    now asks about the button drawn,
    `PC_PS1(m_currentPage==0?PAD_DOWN:PAD_UP,PAD_UP)`: the PS1 compiler
    gets the original `PAD_UP`.

63. **`source/pad/padicon.h` (`getFrameForCfg`)** - removed.  Nothing
    called it, though its comment said the in-game prompt table and the
    Options readout did.  An uncalled inline member emits no code and the
    header has no `__LINE__` user, so `Spongey.cpe` does not change; the
    `#line 78` that re-synced the numbering after the PC-only block went
    in entry 65.

Checked with `port/tools/psx_identity.py build` (USA, clean DEBUG and
FINAL builds, one data build).  Entries 62 and 63 alone hash identical to
their base.  Entry 61 changes `Spongey.cpe`, 12 bytes larger in both
versions: the deliberate change, listed in `psx_byte_identity.md`.

## Game-source changes (line-insensitive PS1 DEBUG, issues #81 and #14)

Issue #81 decided that the PS1 DEBUG build need not keep its `__LINE__`
immediates.  FINAL is still held hash-identical, and DEBUG identical apart
from those numbers, so the `#line` arms that pinned them go.
`port/docs/psx_byte_identity.md` has the new rules and both compare modes.

64. **`source/system/dbg.h`, `source/mem/memory.h` (`PORT_LINE`),
    `makefile.gaz`, `port/build-psx.sh`** - `ASSERT`, `__DBGMSG` (every
    `*_DBGMSG`) and the `__DEBUG_MEM__` `MemAlloc` take their line number
    from one macro, `PORT_LINE` in `dbg.h`: `__LINE__`, or 0 when
    `SBSP_IDENTITY_NOLINE` is defined.  That define is for
    `port/tools/psx_identity.py build` only.  It passes
    `--identity-noline` to `build-psx.sh`, which puts
    `SBSP_IDENTITY_NOLINE=1` on the `make` command line (an argument,
    because a variable left in the environment would reach every later
    build; `build-psx.sh` warns about one and ignores it).  `makefile.gaz`
    adds the `-D` only when the variable comes from the command line,
    printing a marker the tool checks in every build log.  DEBUG is then
    compared with the define on both sides, FINAL strictly, and the tool
    prints which mode it used.  make tracks no `-D` flags, so the tool
    deletes a line-insensitive build's objects once it has its copy: the
    next normal DEBUG build recompiles everything rather than link objects
    with line 0.  For a hand run, `build-psx.sh` records the mode in
    `out/<T>/<V>/identity-mode` and starts clean when it changes.  A base
    without the working plumbing in `dbg.h`,
    `makefile.gaz` and `build-psx.sh` (matched with comments stripped, not
    just the name) gets the strict compare it had before, as does
    `--strict`.  No shipped, CI or PC build sets it.  The only `__LINE__` uses under
    `source/` and `tools/Data/include` were these three macros; PsyQ's own
    `_assert` (`tools/psyq/include/ASSERT.H`) also bakes one, but no game
    file includes it.  With `PORT_LINE` as `__LINE__`, USA and EUR DEBUG and
    FINAL hash identical to the base.  `psx_identity.py lines` now compares
    the PS1-visible tokens, so line numbers, comments and layout don't
    count, expands `PC_PS1` and any macro the file newly defines, and
    reports any `#line` the PS1 compiles.

65. **The `#line` arms, retired** - changes the PS1 DEBUG build on purpose,
    its line immediates only.  The 20 directives in 9 files go:
    `fma/fma.cpp` (#24), `game/game.cpp` (4, #28 and #56),
    `gfx/animtex.cpp` (2, #29), `locale/textdbase.cpp` (#32, the
    `mips`-gated `#line 48`), `map/map.cpp` (2, #59),
    `memcard/saveload.cpp` (#57), `pad/padicon.h` (#59),
    `player/player.cpp` (7, #59), `system/gstate.cpp` (#23).  An `#else` arm
    that held only a `#line` goes with it.  Two arms kept a frozen PS1 copy
    of code the PC had replaced:
    - `map.cpp`'s Start to Save step is one line again,
      `y+=PC_PS1(CPadIcon::getRowPitch(...),MAP_INSTRUCTIONS_Y_SPACE_BETWEEN_LINES);`.
    - `player.cpp`'s button-to-icon switch lived twice, as the PC's
      `promptIcons()` and the PS1 arm's inline copy.  It is one macro,
      `PROMPT_ICONS(_cfg,Icon)`, which declares `Button` and `Icon` and
      expands to the original statements (entry 67 makes `Button` a
      parameter too).  The cast to `PAD_CFG` is at the
      call, so `_cfg` stands alone as `getButton`'s argument and needs no
      parentheses the PS1 never saw; the macro is `#undef`'d after
      `promptRender()`.  The PC measuring pass and the
      shared drawing pass both use it.  A `static inline` function was tried
      first: EGCS kept `Icon`'s address in a register and stored through
      it, and FINAL came out 4 bytes smaller.  The row step is
      `Y-=PC_PS1(RowPitch,PromptYGap);`.

    `textdbase.cpp`'s `ABI_CHECK` comment and `memory.h`'s helper comment
    lose the line-number reasons they gave.  PS1 FINAL is unchanged, and
    the line-insensitive DEBUG compare finds DEBUG unchanged, USA and EUR.
    The normal DEBUG build changes (same size), and its new hashes are in
    `port/docs/psx_build_log.csv`.  The PC game behaves as before: every
    retired arm was in code the PC compiler skips, `map.cpp` computes the
    same step, and `PROMPT_ICONS` gives the measuring and drawing passes
    the icons `promptIcons()` gave.

66. **`source/gfx/prim.h` (issue #14)** - comment only, in the portable
    arm the PS1 build skips.  The NOTE above `set3` / `addPrimF` said the
    OT and its prims must share one 16MB-aligned window, but not why that
    is enough.  It now says what the port does.  A tag holds 24 address
    bits at any pointer width.  `DrawOTag` (`port/psyq/gpu/gp0.cpp`)
    rebuilds each link as `(ot & ~0xFFFFFF) | addr24`, in the OT's own
    window, and aborts if the result falls outside the heap.  The heap,
    where `PrimInit` allocates the OT and the prim pool, sits in one
    window: `api/arena.cpp` reserves it at a 16MB-aligned base below 1GB.
    The 32-bit build can fall back to any base, and then `DrawOTag`
    aborts if the arena straddles two windows.  The x64 build has no
    fallback.  M9's entry 35 had already corrected the old "32-bit address
    space" wording.

## Review follow-ups to #87 and #88 (issues #89, #90, #42)

The deferred findings of the #87 and #88 reviews, and the EUR CI jobs #42
was left open for.  One game-source change:

67. **`source/player/player.cpp` (`PROMPT_ICONS`)** - the macro declared
    `int Button` itself while `Icon` was a parameter, so a `Button` already
    in scope at a call would have been shadowed without a word.  It is
    `PROMPT_ICONS(_cfg,Button,Icon)` now, and both calls pass `Button`, so
    every use expands to the tokens it did before.  `psx_identity.py lines`
    passes it, which takes the new redefined-macro rule below, and `build`
    finds USA DEBUG (line-insensitive) and FINAL identical to the base.

The rest touches no game source:
- **`psx_identity.py`.**  `lines` also expands a macro the file defines
  differently from the base, on both sides, when the file `#undef`s it in
  both.  A new or redefined macro is expanded only when every use of it is
  code `lines` reads (no other `#define` body, `#if` or `#include` names
  it, no `#include` inside its scope, every `#undef` unconditional and
  after the `#define`); otherwise its `#define` is compared as written.
  `lines` has one "ok" path: the raw text compare stays first, since it
  also passes a file whose macros the token compare couldn't expand.
  `knows_noline`'s `makefile.gaz` pattern is the comparison's own grammar
  (`ifeq` or `else ifeq`, parentheses or quotes, either order, spaces and
  tabs only), so a reformatted line can't quietly drop DEBUG back to the
  strict compare, and "command line" in a comment can't pass for it.
  `port/tests/psx_identity_test.py` (ctest `psx_identity_rules`, `unit`)
  holds these rules to 41 fixed cases, the PR #91 review's
  counterexamples among them.
- **`globals.mak` (`LOG_NAME`).**  `getuser.mak` runs `$(LOG_NAME)` for
  the login name when no `USER_NAME` is given, to read
  `users/<name>/makefile`.  Under MSYS2's make, `/usr/bin` comes first on
  `PATH` and its `uname` printed `MSYS_NT-10.0-26200`.  The MSYS2 block
  (gone with #98's last step, below) took the name from the environment
  instead: `USERNAME` (Windows sets it,
  but a shell started without the Windows environment can lack it), then
  `USER` (MSYS2's login shell sets it), and only with neither runs
  `tools/uname.exe` (the 1999 one, `GetUserName`) by path.  Both scripts
  pass `USER_NAME=CDBUILD`, so only a bare `make` sees it; without a
  `users/<login>/makefile` that still fails, as it always did, but naming
  the login.
- **`build-psx.sh` (the lock).**  It took `/tmp/sbsp-psx.lock` twice, once
  to test it and once around make, so the "waiting" line could print with
  no wait to follow or be missing when one did.  It now takes the lock
  once, on a file descriptor, right after its argument checks, and holds
  it until it exits; the line prints only when the first try finds the
  lock held.  The mode check (entry 64's `identity-mode` stamp and clean
  start) now runs under it too.  make runs with the descriptor closed.
- **CI (#42).**  `build.yml` gains `data-eur` and `pc-eur`
  (`eur-debug`, `eur-final`): the `data` and `pc-build-test` steps,
  reused through YAML anchors, with `TERRITORY: EUR`.  `pc-eur` needs only
  `data-eur`.  A new `lfs` job fetches the LFS objects into the cache, and
  both data jobs need only it and run side by side on a warm cache: the
  133MB track is fetched once, and neither territory can hold up the
  other.
- **`makefile.gfx` (the sprite list).**  The #42 check catches a parkgrab
  command line cut before `-o`, but a cut inside the file list would drop
  sprites and still write `sprites.h`.  parkgrab already takes a response
  file: its command-line reader (`Utils/Libs/GLib/MISC.CPP`) reads `@file`
  as that file's whitespace-separated words, switches included, and it
  expands `*.bmp` globs itself with `_findfirst`.  So MSYS2's make writes
  the list to `out/<T>/data/sprites/sprites.rsp` with `$(file)` and passes
  `@` that, and no command line carries the list.  `$(file)` writes while
  make expands the recipe, before any of it runs, so the same expansion
  makes the directory (`$(shell mkdir -p)`): the target named alone, a
  `-j` run or `make -n` can get there before `gdirs`.  `tools/make.exe`
  (3.79, no `$(file)`) keeps the command line.  The five globs in the list
  (`graphics/Characters/Jellyfish1/.../Jellyfish1_*.bmp` and four more)
  already reached parkgrab unexpanded: the directories on disk are
  `Graphics/...` and `JellyFish1_...`, and MSYS2's sh matches case-sensitively,
  so it passed the patterns through.  The sprite outputs are byte-identical
  with and without the response file.

## Game-source changes (issue #92)

68. **`source/level/layertile.cpp` (mid tile layer rows)** - user-visible
    on PC: the mid tile layer, the 2D scenery behind the playfield,
    stopped 1-3 lines short of the bottom of the view.  The USA arm's
    `SCREEN_TILE_ADJ_H=1` draws `256/12+1` = 22 rows of 12-px tiles,
    264 lines, from `-ShiftY` (`YPos%12`, 0-11), so at `ShiftY` 9, 10
    and 11 rows 255, 254-255 and 253-255 showed the `CLayerBack` shade
    band underneath.  An NTSC TV never showed those lines.  Same class
    as entry 18.  The original devs fixed it for PAL with a 23rd row
    (the EUR arm's `SCREEN_TILE_ADJ_H=2`, 276 lines), but taking that
    arm on PC grows both prim banks by 33 `TSPRT`s, and the banks are
    `MemAlloc`'d: `RamUsed`, which replay epochs compare, rose by 1,584
    bytes in every level, so every older recording desynced on `ram`
    (PR #93's review).  So the banks keep the console size, and a
    `!defined(PSX_MIPS_ASM) && !defined(__TERRITORY_EUR__)` arm at the
    end of `render()` draws the 23rd row from the frame's prim pool
    (`GetPrim`, allocated once at `PrimInit`), only when that row is on
    screen (`TileY<INGAME_SCREENH`) and in the map.  The frames are
    pixel-identical to the bigger-bank version; `RamUsed` is the
    console's.  It moves displayed pixels, so `GPU_RENDER_REVISION`
    goes to 3: a revision-2 recording replays with crc skipped and rng
    and ram compared.  Before and after in level 4-4 at vblank 3520:
    `docs/assets/issues/92-mid-tile-bottom-row.png`.

## x64 data tools (issue #48)

All eight converters of the data build are rebuilt from their sources in
`Utils/` as native x64 exes, instead of running the 1999 VC6 binaries in
`tools/` under WOW64:
- **MkData**: BigLump.Bin + BigLump.h.
- **Tga2Gfx**: the `.gfx` screens, and `LEGAL.GFX` in makefile.gaz's `cddata`.
- **scripter**: the `.scr` → `.dat` scripts.
- **lznp**: the M0 rewrite in `port/tools/lznp-src`, now built for x64 too.
  The 16-bit original can't run, so the 32-bit `port/tools/lznp.exe` stayed
  as the `--vintage-tools` copy (removed with it by #105, below).
- **MkActor** (`.SBK` sprite banks + `ACTOR_*_Anim.h`) and **MkLevel**
  (`.Lvl`, `.tex`, `.Lbm`, the level headers), over the shared libraries in
  `Utils/Libs` (GLib, GinLib, DaveLib, Maths, TexGrab).  These build with
  clang-cl only (`port/cmake/datatools.cmake` returns before them under
  MinGW, where g++ rejects much more of the 1999 code).  globals.mak's
  MSYS2 section ran them by path, not through the PATH, so
  `MKLEVEL`/`MKACTOR` followed `SBSP_VINTAGE_TOOLS` too (the section is
  gone with #98's last step, below; `port/data`'s `--vintage-tools` was the
  switch after it, until #105).  MkLevel reads `MkLevel.ini` from beside its
  exe, so it gained `-c:<dir>`: the x64 one reads the same
  `tools/data/bin/MkLevel.ini` as the 1999 one did.
- **parkgrab**: the sprite banks (`Sprites.Spr` + `Sprites.h`, shop,
  party).  Clang-cl only, like MkActor and MkLevel, and found on the PATH
  like the first four.
- **transtext**: the text databases (`<language>.dat`, `id.dat`) and
  `trans.h`, from lang.pl's `final.dat`.  Clang-cl only, found on the PATH.
  Its core is a rewrite (below), because the library it was built on never
  reached this repo.

- **Where they live.** `port/build-pc.sh clangcl-x64-final --target
  mkdata_tool tga2gfx_tool scripter_tool lznp_tool mkactor_tool
  mklevel_tool parkgrab_tool transtext_tool` builds them (every preset
  builds them - MkActor, MkLevel, parkgrab and transtext the clang-cl ones -
  as `MkData.exe`, `Tga2Gfx.exe`, `scripter.exe`, `lznp_tool.exe`,
  `MkActor.exe`, `MkLevel.exe`, `parkgrab.exe` and `transtext.exe` in its
  tree).  The clang-cl x64 copies are committed as
  LFS objects in `port/tools/x64/` (lznp_tool's as `lznp.exe`).
  Since #95 the CMake data project runs them by path (below);
  `port/build-data.cmd --vintage-tools` (`SBSP_DATA_TOOLS=vintage`) ran the
  1999 exes instead, for an A/B against them, until #105 removed both
  (below).  A missing exe, or an LFS
  pointer, stops build-data instead of falling back.  Under make,
  `build/globals.mak` put the directory first on the MSYS2 make's PATH, and
  `SBSP_VINTAGE_TOOLS=1` left it off; that route is retired.
- **`datatools_exe_matches_source`** (unit) runs the tree's build and the
  committed exes on synthetic inputs (odd-sized and one-pixel TGAs, both
  depth branches, `legal.tga`; a two-script lump with banks of different
  alignments, a `-` entry, a file listed twice, an empty bank, and `-a:512`;
  a script with an `#include`, defines, the global and local variables,
  every statement form and built-in calls - the game's scripts include the
  generated `trans.scr`, which a test job lacks) and requires byte-identical
  output.  Under MinGW i686 it also checks that the output doesn't depend
  on the ABI.  On the clang-cl presets it also runs MkActor on a small
  actor (Anenome) and MkLevel on the smallest level (FMA_CONTROLROOM), from
  the repo, and parkgrab on makefile.gfx's shop and party lines, plus party
  with compressed texture pages (`-y+`) and shop with `-x:`, and transtext
  on a synthetic `final.dat`, with and without `-a+`.  It compares every
  file they write.
  `lznp_x64_exe_matches_source` does the same for
  `port/tools/x64/lznp.exe` as `lznp_exe_matches_source` did for the
  32-bit copy (removed by #105).  After a source change, rebuild the x64
  copies and commit them again.
- **MkActor and MkLevel on x64.**
  - **The file structs keep their 32-bit layout.**  `dstructs.h`'s `DPTR`
    fields are the game's 4-byte `FPTR<T>` in an x64 tool build too
    (the x64 tool libraries define `SBSP_PC64`, as the x64 game does; the
    tools store file offsets in them, and
    `Port_FptrRangeFail` is the tools' own in
    `port/tools/datatool-src/datatool_abi.cpp`).  MapEdit's `sExpTile`
    keeps its unused `RGB` pointer as a `u32`, because the `.MEX` holds 4
    bytes there.  `datatool_abi.cpp` `static_assert`s the size of every
    struct the tools write or read: the sizes `port/abi/abi_check.cpp`
    holds the game to, plus the export structs.
  - **Values that went through 32-bit integers:**
    - `_findfirst` handles kept in `int`/`long` (MkActor, DaveLib, and
      GLib's `MISC.CPP` twice), which crashed the first `_findnext`;
    - a map pointer computed as `(int)LayerHdr+sizeof(...)` (tile and
      collision layers);
    - the depacker's end address `u32(From)+size` (both `pak.cpp` copies).

    A one-off `-Wshorten-64-to-32` pass found nothing else that is a handle
    or an address, only sizes and pointer differences.
  - **`GString` through varargs.**  VC6 copied the object, whose only member
    is its `char *`, into the argument list, so `%s` printed it.  MSVC x64
    passes such an object by a pointer to a copy, and clang traps it.  About
    30 calls (`sprintf` of texture names, `fprintf` of the generated
    headers) get a `(char const *)` cast, which is what VC6 passed in
    effect.
  - **VC6-isms:**
    - `for` scope (`Frame.cpp`, `facestore.cpp`, `Gstring.cpp`,
      `mapread.cpp`);
    - implicit `int` (`IFF.HPP`, `gintex.h`, `MkLevelLayerThing.h`);
    - references to temporaries (`gintex.cpp`, `MkLevel.cpp`);
    - a copy-initialisation needing two user conversions;
    - DaveLib's `int round(float)`, now `iround`: the C++ library's
      `float round(float)` differs from it only in the return type;
    - `IniClass.h`'s unsequenced `*Name++=*(Name+1)`, written out as VC6
      ran it;
    - `<iostream.h>`/`<fstream.h>` from a two-line shim in
      `port/tools/datatool-src/compat`;
    - CMake takes an upper-case `.C` for C++, so `GSYS.C`, `GTIMSYS.C` and
      `REGEX.C` are set to C.

    `GSYS.C`'s stack switch rewrites an x86 `jmp_buf`; only GLib's tasker
    calls it, so other targets abort there.
  - **VC6's sort order.**  `std::sort` is not stable, and TexGrab sorts
    palettes by colour count and texture rectangles by size, while GLib's
    `Frame` sorts colours by use.  There are ties everywhere, so the order
    of equal elements decides where every palette and texture lands in
    VRAM, and with it every byte of a level.  `compat/vc6_sort.h`
    reimplements VC6's algorithm (median-of-three quicksort down to 16
    elements, then insertion), and those three calls use it.  With
    today's `std::sort` every level's textures came out in a different
    layout.
  - **Zeroed, not uninitialised.**  Every struct the two tools write starts
    zeroed (`={0}` locals, `{}` members).  The 1999 tools left the `Pad`
    members, struct padding, `sVtx.rgb`, `sThingActor.Angle`, hazard
    `Health`/`AttackStrength` and the blank 2D element to whatever the stack
    or heap held.  The game reads none of them: of a hazard it reads `Gfx`,
    `Type`, `PointCount` and `Respawn`, and `layertile.cpp` skips tile 0.
  - **A crash report.**  `datatool_crash.cpp` prints the exception and the
    stack as exe offsets (`llvm-symbolizer --obj=<exe>
    --relative-address <offset>` turns them into lines), where make
    otherwise says only "Segmentation fault".
- **parkgrab on x64.**  The .dsp linked an older GLib build (glibdev's
  `win32lib`) and the Theme Park library (`ginutils\tplib`), neither of
  which is in the repo.  It builds against today's `Utils/Libs/GLib` and
  `GinLib` instead (GinLib holds the two "TP Lib" headers parkgrab
  includes, `ginio.h` and `repread.h`), and not against TexGrab:
  `sprset`, `tpage`, `VImage` and the rest are parkgrab's own copies of
  TexGrab's forerunners, with the same class names.  Those copies needed the
  same fixes as TexGrab's: `vc6::sort` for the palette and rectangle sorts,
  and the depacker's end address.  Two more:
  - a `for`-scope variable on the `.gin` path;
  - `SprPal` starts its texture-page base at 0.  Only `-t:` sets it, so
    `-x:` (a sprite file with no VRAM placement) wrote whatever the stack
    held as every `PAL_*` value: 25115 for all nine shop palettes from the
    1999 exe, other values from a fresh build.
- **parkgrab's `-e:` differs.**  `-e:<n>` shrinks textures larger than `n`
  with a float supersampler, then reduces their colours with GLib's
  `tquant` (Wu's quantiser, also float).  VC6 evaluated those expressions
  on the x87 at double precision, rounding to float only where its
  optimiser stored a value; x64 rounds every step.  So the reduced sprites'
  pixels and colour counts differ, and with them their bit depth and place
  in VRAM.  Party at `-e:32` reduces 33 of 44 sprites; 43 frame headers
  differ (texture page, rotation, offset), and the `.h` does not.  A 32-bit
  build with x87 maths (`/arch:IA32`) comes closer but isn't identical
  either.  No makefile line uses `-e:`, and nothing else in parkgrab calls
  `tquant`.
- **transtext's core, rewritten.**  `Utils/transtext` keeps `main.cpp`
  (v1.92), its ScriptFile reader (`script.cpp`) and the Japanese code
  (`kanjiclass.cpp`).  The Theme Park library's `trans.h`/`lang.h`
  (`AllTextDatabases`, `TextDatabase`, the languages) never reached the
  repo.  `port/tools/datatool-src/tplib` rewrites them from the 1999 exe's
  disassembly, its messages and its output.  The rules are in its
  `trans.h`.
  - **Input:** while the next line is a `[command]`, its lines are
    `<language>=<text>`, split by the PCRE `^(.+)\s*=\s*(.+)\s*`.
    - Language names match case-insensitively.
    - `\n` becomes a newline.
    - A string with no lines is dropped, and one without English is fatal.
  - **Output:** a language left out takes the English.  Each language's
    printf conversions must match the English; a conversion runs from `%`
    to the next lower-case letter, and bytes from 0x80 aren't lower case.
    The eight languages and `id.dat` (`<ID> ` plus the English
    conversions) go to `<dir>\<name>.dat`, in input order.
  - **The 1999 exe's switches:** it had a `-a<+|->` that the surviving
    `main.cpp` lacks, which names language 1 `ame` in place of `fre`.
    `main.cpp` gained it, and its usage line now says what it does (the
    exe's copied `-s`'s text).
  - **Three fixes:**
    - ScriptFile's line count starts at 0. The exe's error lines count from
      0, and the surviving copy never set it (GinLib's later copy does).
    - VC6's `seekg` left `eofbit` set where C++11's clears it, and the
      reader's peeks depend on that: an unterminated last line ends the
      file, so the exe drops its string. ScriptFile's peeks restore the bit.
    - `getFileString` copied each switch's text into a `char[100]`, so a
      longer path overran it (the 1999 exe crashed on a long absolute
      `-h:`/`-o:`). It now takes any length.
  - **The Japanese output:** `kanjiclass.cpp` needs `fontdata/got*.h`
    (Gothic 11/13/15-dot kanji bitmaps, very likely still compiled into
    the 1999 `transtext.exe`'s `.data`), also missing. `tplib/kanji_stub.cpp`
    stands in, and `-e -d -j -p -s` stop with a message. The makefile uses
    none of them, and the game has no Japanese text path.  Reading the
    bitmaps out of the exe is a follow-up with no issue filed yet.  The exe
    left the tree with #105 (below): c0c9a60e7 is the last commit that has
    it, and `git restore --source=c0c9a60e7 -- tools/transtext.exe` brings
    it back.
- **scripter's runtime.** `lexer.cpp`/`parser.cpp` are the committed
  ALex/AYACC output, linked against Parser Generator's C++ runtime: the
  `yyc*.cpp` files of `Utils/Parser Generator/SOURCE`, built as the `pg_yl`
  library in place of the prebuilt VC6 `yl.lib`, plus `yyspvars.c` for the
  `yyparseerr` global that `myparser.cpp` prints to.  That file is built as
  C++: `= stderr` isn't a constant initializer in C under the UCRT, and the
  reference to it is a C++ one.  The headers open a `#pragma pack` in one
  file and close it in another (`-Wno-pragma-pack`).  `mylexer.cpp` lost
  the `typedef` of a nameless `typedef enum CommentState {...};`, which g++
  warns about with no flag to silence it.  The committed exe was a Debug
  build (`YYDEBUG`, `yld.lib`); the rebuild is a release build, and its
  output is the same.
- **What the sources needed:**
  - Both: `<fstream.h>` is gone (neither used it).
  - Tga2Gfx: `Usage` takes a `const char *`.
  - MkData: `static int Count` (it was an implicit int); a cast for the size_t `printf`; a
  `static_assert` that `sFAT` is 8 bytes (`long` is 4 bytes on Win64 too).
  The 0xA3 byte in its illegal-character list is kept as one byte:
  `-Wno-invalid-source-encoding`, and the file is edited as bytes.
- **The 16 in every bank size.**  MkData adds `FATSize*sizeof(FAT)` to a
  bank's size, and `FAT` is a `std::vector<sFAT>`: the size of the vector
  object, which is 16 under VC6, not the size of an entry.  The 1999 BigLump's
  SYSTEM_CACHE entry is 3920 = 245 files × 16.  Today's vector is 24 bytes on x64 and 12 on
  i686, so the source names the constant (`VC6_SIZEOF_VECTOR`).
- **Two old bugs fixed:**
  - `sFile` was not initialised for a bank, and `ResetFAT` wrote that
    `Size` into the bank's own FAT. In the 1999 tool's output it's a
    stable `2`; it's zeroed now.
  - `AlignData` padded from the `AlignSize`-byte zero buffer even when a
    bank's alignment was larger, so it read past the end of the buffer
    (heap bytes in the output). It now pads in chunks. The game's
    `DataCache.Scr` (alignment 2048, one bank aligned to 4) never takes
    that path.
- **Oracle.**  On the same inputs, the x64 MkData writes a byte-identical
  BigLump.h and a BIGLUMP.BIN with one differing byte: offset 2052, the
  SYSTEM_CACHE bank's own size, 2 → 0.  The 1999 tool wrote the same
  bytes run after run.  Tga2Gfx is byte-identical on all 46 TGAs in the
  repo.  scripter writes identical `.dat` files for every script in the
  repo, and identical messages and exit codes for the 7 that don't compile
  (none of them is in `SCRIPTS_LIST`).  The x64 lznp compresses all 306
  files of a USA data build (21 MB) to the same bytes as the 32-bit one.
  MkActor's actor headers are identical, and its `.SBK`s differ only in
  `sSpriteAnim.Pad` and the unset fields of blank frames.  For all 27
  levels, MkLevel writes identical `.tex`, `.Lbm`, `.h` and `_INF.h`
  files.  Its `.Lvl`s differ only in the zeroed fields above, every byte
  checked by struct field against two vintage runs.  For makefile.gfx's
  three parkgrab lines (USA and EUR give them the same inputs), the x64
  parkgrab writes identical `.spr`s, `.h`s, `-l:` pictures and `-k:`
  report, with the same console output.  In a 24-case matrix of the other
  switches (`-y+` compression, `-r-`, `-q-`, `-c+`, `-m+`, `-f:`, `-w+`,
  `-a+`, `-h+`, `-~:`, `-^+`, `-i:`, no sort, globs and `-s+`, `!`/`@`/`+`
  names, `.lbm` input), 22 cases match; the other two are `-x:` and `-e:`
  above.  Every case gives the same result twice.  Six `.gin` scenes, with
  their textures beside them, give identical output too.  The only
  difference is a `Load <file>` line, which the old library's
  `CScene::Load` printed.  transtext writes every file of the data build's
  run identically: all nine `.dat`s and `trans.h`.  So it does on a
  41-case matrix of the rules above and their errors, matching every
  message and exit code too. The matrix covers:
  - all eight languages, `ame` with and without `-a+`;
  - signature mismatches, missing English, bare and unusual `%`s, bytes
    from 0x80;
  - `=` in the text, white space, `\n`, CP1252, `;`;
  - unterminated last lines, repeated IDs and languages, lines before the
    first ID, blank and LF-only files;
  - ill-formed lines, lines at and over the 4096-byte buffer, and output
    that can't be opened.
- **Full data builds**, compared with `PERL_HASH_SEED=0 PERL_PERTURB_KEYS=0`
  (otherwise `lang.pl`'s hash order changes `trans.h`, the translations
  and every script, on every build).  What was left was the vintage
  MkLevel/MkActor's 1-2 uninitialised bytes in 32 `.Lvl`/`.SBK` files.
  They differed between two vintage builds as well (#2), so the lump was
  checked by running the vintage MkData on the x64 build's `Data/`: only
  byte 2052 differed.  With parkgrab rebuilt as well, USA and EUR data
  builds are byte-identical to the builds before it, all 453 files.

## Data build on CMake + Ninja (issue #95)

`port/build-data.cmd` (and `.sh`, which hands over to it) no longer run
`makefile.gfx` through MSYS2's make and Perl.  The data build is now its own
CMake project, `port/data`:
- it is `project(... NONE)`, with no compiler, only custom commands;
- it has presets `data-usa` and `data-eur`, with trees in
  `port/build/data-<t>`;
- `port/tools/data/build_data.py` configures and builds it with Ninja.

The command line is unchanged: `usa|eur`, the preset words, `USA DEBUG`,
`--vintage-tools` (until #105 removed that one, below).  The no-argument default is USA again; under make, the
territory came out empty.  `makefile.gfx` stays, with the port's edits to
it, but nothing runs it.  The PS1 build kept its own make + Perl
(`makefile.gaz`, `dep.pl`) until `port/psx` replaced that too (issue #98,
below).

- **The same commands.** `port/data/lists.cmake` transcribes makefile.gfx's
  input lists: the same names, order, spellings and switch placement.
  - Every converter runs from the repo root, as under make. The scripts
    `#include` their defs by repo-relative path, MkLevel.ini's `BackGfxDir`
    is relative, and parkgrab sorts by the paths it is given.
  - `sprites.rsp` is one of the outputs, written with LF as make's `$(file)`
    did, so it is byte-identical: `file(GENERATE ... NEWLINE_STYLE UNIX)`,
    which expands generator expressions only and keeps an unchanged file's
    timestamp.  Not `file(CONFIGURE)`, which would substitute a `${VAR}` or
    `@VAR@` inside a sprite path, and not `file(WRITE)`, which writes CRLF
    on Windows (PR #97 review).
  - The x64 MkLevel takes `-c:tools/data/bin`; the 1999 one read its ini
    beside its exe.
- **Every dependency declared.** Each step depends on its converter exe and
  on what the converter reads:
  - actors: their whole `graphics/Characters/<A>` folder (frames and
    `AnimList.Txt`);
  - levels: their folder, plus `graphics/hazards`, `graphics/Platforms`,
    `graphics/levels/BackGfx`, `MkLevel.ini` and `Sprites.h`;
  - scripts: the five `data/Scripts/defs/` files, listed as `SCRIPT_DEFS`
    rather than globbed, because the build writes `trans.scr` into that
    directory and a `CONFIGURE_DEPENDS` glob that sees its own output
    appear reconfigures everything on the next run (PR #97 review);
  - the lump: `data/DataCache.scr` and everything it packs;
  - shop and party: their bitmaps. Under make they had no prerequisites at
    all, through an undefined variable.

  A second build is `ninja: no work to do`. Touching an input rebuilds only
  what depends on it: a shop bitmap → shop + lump, a sprite → the bank, all
  27 levels and the lump.
- **Parallel.** Each screen's temp file is `<out>.gfx.tmp`, not one `a.tmp`
  in the repo root (`port/tools/data/datastep.py gfx`). MkActor ran in a
  Ninja pool of one, since its `Actor.Tmp`/`Actor.Pak` live in its working
  directory; each one has a directory of its own now and they run together
  ("MkActor in parallel", below). The translation step is one command
  declaring all its outputs:
  `final.dat`, the ten `.dat`s, `trans.h` and `trans.scr`.
- **No Perl.** `port/tools/data/lang.py` and `trans_scr.py` port `lang.pl` and
  `text_extract.pl`, rules included (`data_text_rules`). CMake loops replace
  `mklevel.pl`/`mkactor.pl` and their 67 generated makefiles, which make
  rebuilt every second run.
- **The checks make lacked:**
  - parkgrab exits 0 whatever happens, so `datastep.py parkgrab` fails
    unless it wrote its `.h` (issue #42);
  - the CD files keep `build-data.sh`'s 1 MiB floor (`datastep.py stage`).
- **Outputs.** As before, plus a copy of `BIGLUMP.BIN` in
  `out/<T>/FINAL/version/CD/` beside the DEBUG one, for makefile.gaz's
  `cddata`; the data never depended on the variant.
- **Oracle.** Given the make build's own `final.dat` (the test override
  `-DSBSP_DATA_FINAL_DAT`), the CMake build matches the make build file for
  file:
  - USA and EUR: 386 of 386 identical, the make build's 67 generated
    makefiles aside;
  - `--vintage-tools` (removed by #105): identical against a vintage make build except the 26
    `.Lvl` and 6 `.SBK` files whose stray bytes vary between any two
    vintage runs, and the lump that packs them.

## Game-source changes (skeletal fish, issue #39)

69. **`source/enemy/nsklfish.cpp`, `nsklfish.h` (`m_chargeTime`)** -
    changes the PS1 build on purpose.  `CNpcSkeletalFishEnemy::getFrameShift`
    animates the swim at full speed while `m_chargeTime` is under one
    second and at quarter speed otherwise, but nothing wrote `m_chargeTime`
    before the fish's sensor first fired, so until then it was whatever
    its heap block held (gate 2's item 2, under "EUR clang-cl presets and
    cross-toolchain identity" above).  The fish gets an `init()` override
    that calls `CNpcEnemy::init()` and sets
    `m_chargeTime = GameState::getOneSecondInFrames()`: the value
    `processClose` gives it after every charge, so the fish patrols at the
    slow swim before its first charge too.  DEBUG builds already swam that
    way on every toolchain (`USE_MEM_GUARDS` fills each new block with
    `0x3d3d3d3d`, over one second), so the fix moves FINAL onto DEBUG's
    behaviour and leaves DEBUG unchanged.  What a retail PlayStation showed
    before the first charge was never measured: the heap bytes there were
    deterministic on the disc but unknown, and the slow swim is the state
    `processClose` puts the fish in after every charge, so the fix makes
    the designed steady state the initial one.  No other `CNpcEnemy`
    subclass overrides `init()` (the hierarchy's usual per-class hook is
    `postInit()`, 26 overrides; `nssnake.cpp`'s and `nworm.cpp`'s `init()`
    belong to their segment helpers, not to enemies), but `CNpcEnemy::Create`
    calls `init()` first and a member's default belongs there.  `init()` is
    already virtual (`CThing`), so the class's size and `RamUsed` don't
    change.  On
    clang-cl x64, USA, seed 1, every Tier 1 route and Tier 2 level (34
    runs, `run_tier.py --tier1 --tier2 --compare-frames` against the exe
    before the change):
    - DEBUG: 34/34 `[scene]`/`[frame]`/`[audio]` streams identical;
    - FINAL: 33/34 identical; Tier 2 level 13 (3-4, booted directly)
      differs from frame 285, gate 2's first window;
    - FINAL against DEBUG: level 13 is now identical.  Two runs still
      differ between the variants, before and after alike, and aren't the
      fish: `pause_quit` from frame 462 and level 2 from frame 1869.

    The PS1 exe grows by 44 bytes, the new `init()`: USA DEBUG-NOLINE
    `D1CB3B3D` -> `F3EBC48E`, FINAL `8ACD4D77` -> `4DEFF69E`, on the same
    `trans.h` (`psx_build_log.csv`).  `build-pc.sh parity64 usa final`
    passes all three legs, which it hadn't since PR #45: the x86 and x64
    FINAL exes now draw the campaign's 6858-6897 alike.

## Build scripts in Python (issue #98)

The first step of retiring MSYS2: the PC and data builds no longer need it,
except for the MinGW presets' gcc (issue #39 retires those).  The PS1 build
still runs `makefile.gaz` under MSYS2's bash and make until its own step.

- **`port/tools/build_pc.py`** replaces `port/build-pc.sh`, with the same
  command line (`<preset>`, `usa`/`eur`, `clangcl [usa|eur]`,
  `clangcl64 [usa|eur]`, `all`, `test ...`, `soak ...`,
  `parity64 [usa|eur] [debug|final]`, Ninja arguments after the word).
  `port\build-pc.cmd` runs it.  `port/tests/build_scripts_test.py`
  (ctest `build_scripts_rules`, unit) holds the grammar to what
  `build-pc.sh` did with 47 argument lists, measured with its steps stubbed
  out: all 47 equal.
- **`port/tools/buildenv.py`** finds CMake (3.28 or newer) and Ninja for
  both builds: `SBSP_CMAKE`/`SBSP_NINJA`, then the `PATH`, then Visual
  Studio's "C++ CMake tools for Windows" component through `vswhere.exe`,
  newest install first.  Visual Studio 2022's are CMake 3.31 and Ninja
  1.12; 2019's CMake (3.20) is too old for the schema-8 presets and is
  skipped.  ctest is the one beside the CMake used.
- **The presets name no make program.**  `msys2-ninja` and its hard-coded
  `C:/msys64/mingw32/bin/ninja.exe` are gone, from `port/data`'s presets too:
  both scripts pass `-DCMAKE_MAKE_PROGRAM` with the Ninja they found.  A
  hand configure needs Ninja on the `PATH` (a Developer PowerShell for VS).
- **MinGW presets:** `build_pc.py` puts `C:\msys64\mingw32\bin` (or
  `%MSYS2_WIN%`'s) on the `PATH` for them only, as `build-pc.sh` did for
  every preset.  The clang-cl presets run without it.
- **Python:** every tree is configured with `Python3_EXECUTABLE` set to the
  Python running `build_pc.py`, so the playthrough tests run under it, not
  whatever `find_package` meets first (MSYS2's, before).  The `.cmd`
  launchers call `port\findpy.cmd`, which takes `py -3`, else `python`,
  each only if it runs: the Microsoft Store's `python.exe` alias is on the
  `PATH` but only opens the Store.  `package.cmd` no longer uses MSYS2's
  python3.
- **Generators:** `gen_game_sources.py` (with `extract_tus.awk`'s rules) and
  `gen_spv.py` replace their `.sh` versions.  Each writes the committed file
  byte for byte apart from its own name in the header, and each takes
  `--check`.  `build_scripts_rules` also runs `gen_game_sources.py
  --check`, so a `makefile.gaz` TU list change without a regenerated
  manifest fails a unit test.
- **CI:** `data` and `data-eur` drop `setup-msys2` and use the runner's
  CMake and Ninja.  The clang-cl job configures without
  `-DCMAKE_MAKE_PROGRAM=ninja`.  The MinGW jobs keep MSYS2 (issue #39) and
  run `build_pc.py`.  `build-data.sh` (a bash hand-over to `build-data.cmd`)
  is deleted.

Checked with every `C:\msys64` entry removed from the calling `PATH`:
- `build-data.cmd usa` through Visual Studio's CMake and Ninja: all 385
  files of `out/USA` identical to the MSYS2-tool build, `trans.h` included;
- `build-pc.cmd test clangcl-x64-debug` and `test debug` (MinGW): unit
  29/29 and playthrough 3/3 each.  Both trees were last configured by
  MSYS2's CMake 4.3; Visual Studio's 3.31 reconfigured them in place.

## clang-cl only, x64 ships (issue #39)

MinGW g++ built the shipping exe from M1 to here.  On 2026-10-27 issue #39
retired it, and with it everything the port took from MSYS2's 32-bit
repository (gcc, the SDL3 package pinned by URL since the index dropped
it).  clang-cl is the only toolchain, and the x64 build is the one that
ships.  Gate 2's two findings ("EUR clang-cl presets and cross-toolchain
identity", above) were decided rather than carried: item 2 is entry 69,
and item 1, the C++ ABI's `RamUsed`, is not bridged.  A MinGW recording
still replays on the x64 exe, which skips `ram` across pointer sizes
(`# abi ptr`); on the x86 exe it exits 13 on `ram`, as gate 2 measured.
New recordings come from the x64 exes.

- **Presets.**  `debug`, `final`, `eur-debug` and `eur-final` are clang-cl
  x64 (the `clangcl-x64-*` trees under the plain names).  `x86-debug`,
  `x86-final`, `x86-eur-debug` and `x86-eur-final` are clang-cl x86 (the
  `clangcl-*` trees), kept for parity64.  `build_pc.py` follows: `usa`,
  `eur` and `all` name x64 trees, `x86 [usa|eur]` the x86 pairs, and
  parity64 compares `x86-<v>` with `<v>`.  The old `clangcl*` words are
  refused with their new names.  A tree configured by another toolchain
  or for another architecture (the old MinGW `build/debug` and friends) is
  reconfigured `--fresh`.
- **CMake.**  `cmake/mingw32-toolchain.cmake`, the `SBSP_MSVC` switch and
  every GNU arm are gone: `-static`, `-Wall`, `-g`/`-gcodeview`,
  `-idirafter`, `SDL3::SDL3-static`, `sbsp_plain_exe_link`, and the
  `SBSP_CODEVIEW` option (clang-cl always writes a PDB).  A configure with
  another compiler stops and says so.  `datatools.cmake` builds every
  converter unconditionally.  `psyq/host/compiler.h` keeps the MSVC
  spellings and `#error`s on anything else.
- **Packaging.**  The tester zip holds the x64 pair as `sbsp.exe` and
  `sbsp-debug.exe`, with `SDL3.dll`; `--x64` is accepted and changes
  nothing, as is `run-test-session.cmd`'s `x64` word.  The tester README
  says the exes are 64-bit and that older builds' saves and `sbsp.ini`
  carry over.
- **CI.**  `pc-build-test` runs clang-cl on the runner (no MSYS2): `debug`
  and `final` in the PR profile, plus `x86-debug` and `x86-final` in a
  release run; `pc-eur` runs `eur-debug` and `eur-final`.  The separate
  `clangcl` job is folded in.  `SBSP-Win11` has no required checks, so the
  renamed jobs block nothing.

70. **`source/utils/sincos.cpp` (`SinTable`)** - PC only, the PS1 sees the
    same tokens.  mathtab.H declares `extern const s16 SinTable[1024]` and
    sincos.cpp defined it non-const: one symbol under the Itanium ABI, two
    under MSVC's, which mangles the type into the name, so the clang-cl
    exes linked through `/alternatename:?SinTable@@3QBFB=?SinTable@@3PAFA`.
    The definition is now `PC_PS1(extern const s16,s16) SinTable[1024]`:
    the PS1 compiles `s16 SinTable[1024]` as before (`psx_identity.py
    lines`: same tokens), and the PC gets a `const` definition with
    external linkage, the declaration's symbol, so the alias is gone.
    Nothing writes to the table.

## The PlayStation build on CMake + Ninja (issue #98)

`port\build-psx.cmd` no longer starts MSYS2's bash for `build-psx.sh` and
`makefile.gaz`.  It runs `port/tools/psx/build_psx.py`, which builds
`port/psx`: a CMake project with no compiler (`project(... NONE)`), whose
custom commands run the 1999 PSY-Q tools in `tools/psyq` as `makefile.gaz`
did.  With it, no build and no CI job needs MSYS2.

- **What is compiled** still comes from `makefile.gaz`.
  `port/tools/psx/psx_manifest.py` reads its `<dir>_src` and
  `<dir>_src_mip` lists at configure time and resolves them as make did: the
  directories in `$(wildcard source/*)`'s NTFS order (case-insensitive:
  `... projectl PsxBoot save ...`), the `.mip` objects first, then the C++
  ones, with `$($(FILE_SYSTEM)_FILESYS_SRC)` and the generated
  `$(VERSION)/$(TERRITORY)/$(FILE_SYSTEM)/info`.  A game-source change still
  edits `makefile.gaz`, and the CMake build reconfigures when it changes.
- **How it is compiled** is transcribed into `port/psx/CMakeLists.txt`:
  `ccopt.mak`'s flags for the CD build and user CDBUILD, the assembler
  options, `lnk.mak`'s link flags.  `port/tools/psx/psxstep.py` runs each
  step from the repository root with make's relative paths (DEBUG bakes
  `__FILE__` in): `ccpsx -c`, `dmpsx -b` and `objbodge` per object,
  `asmpsx`, `slink` and `symmunge`.  It writes `info.mip` and the linker
  command file `Spongey.ln` as `tools/glecho.exe` did (a line per item,
  CRLF, `&` for a double quote).
- **Found while porting:**
  - `ccpsx` reads `sn.ini` from the directory `SN_PATH` names, not from its
    current directory (the root copy `build-psx.sh` made was not what it
    read).  `psxstep.py` sets `SN_PATH` to `tools/psyq/bin/egcs`.
  - Windows starts a child exe found on the parent's `PATH`, not the
    child's, so `psxstep.py` resolves each tool against the tool `PATH`.
  - The assembler `ccpsx` runs crashes on a long absolute `TEMP`.  Each
    compile gets a short, relative one, `out/<T>/<V>/CD/temp/<16 hex>`, like
    make's `TEMP` (`out/<T>/<V>/CD/temp`).
- **Parallel.**  make shared one `a.o`, one `dep.tmp` and, under MSYS2, one
  `C:/msys64/tmp/PQ3` between all compiles, so builds ran one file at a
  time.  Each compile now has its own `TEMP`, intermediate `a.o` and
  `DEPENDENCIES_OUTPUT`, and Ninja runs them side by side: a clean build
  takes about 6 seconds (one to two minutes under make).  The compiler's
  dependency output becomes a Ninja depfile, in place of `dep.pl` and the
  `deps/` tree.  The `-D` flags are part of each command, so switching
  `--identity-noline` on or off rebuilds every object (make needed a clean
  tree and `build-psx.sh`'s `identity-mode` stamp).  `build_psx.py` holds a
  lock per configuration in `%TEMP%`, so a second build of the same `<T>
  <V>` waits for the first (Ninja has no lock of its own); builds of
  different configurations share nothing and may overlap.  The assembler
  writes no dependency output, so a `.mip`'s `include`s are read at
  configure time and listed as the object's dependencies.
- **`psx_identity.py`** runs `build_psx.py` with its own Python, and counts
  `port/psx`, `port/tools/psx` and `port/build-psx.cmd` as build inputs; a
  base from before they existed is built with `HEAD`'s copies.
  Its line-insensitive check accepts either build route (`NOLINE_ROUTES`):
  this one, or `makefile.gaz` with `build-psx.sh` before it.
- **Gone:** `port/build-psx.sh`, `port/require-msys2.sh`, and CI's MSYS2
  step in `psx-build`, which now runs `port\build-psx.cmd` from cmd.

Proof: against real `makefile.gaz` builds of the same tree (MSYS2's make,
`build-psx.sh`), with every `C:\msys64` entry removed from the calling
`PATH`:

| | objects | `Spongey.ln` | `.cpe` | `.sym` | `.map` |
|---|---|---|---|---|---|
| USA DEBUG | 295/295 identical | identical | identical (`79f9d313...`) | identical | identical |
| USA FINAL | 295/295 | identical | identical (`4437eca0...`, FINAL `4DEFF69E`) | identical | identical |
| EUR DEBUG | 295/295 | identical | identical (`240e02e0...`) | identical | identical |
| EUR FINAL | 295/295 | identical | identical (`714022fb...`) | identical | identical |

`--identity-noline` USA DEBUG prints the marker and links
`8627c51e...`, the line-insensitive DEBUG `psx_identity.py` built through
make (DEBUG-NOLINE `F3EBC48E`); the next normal build rebuilds every object
and lands on `79f9d313...` again.  A second build has no work to do, and
touching `enemy/nsklfish.h` recompiles exactly `nsklfish.cpp` and `npc.cpp`
and relinks.

### No MSYS2 (issue #98)

With the PlayStation build on CMake, nothing in the port runs MSYS2:
- the data build (`port/data`), the PC build (`port`) and the PS1 build
  (`port/psx`) are CMake + Ninja projects run by Python scripts, with CMake
  and Ninja from the `PATH` or Visual Studio, and every CI job uses the
  runner's;
- `build/globals.mak`'s MSYS2 section is gone.  It let MSYS2's make run
  `makefile.gfx` and `makefile.gaz` (issues #16, #48, #87, #90), and no
  script runs either now.  Both makefiles stay, as a record and because
  `makefile.gaz`'s `<dir>_src` lists are what `port/psx` compiles, but
  they are not the 1999 originals: `makefile.gfx`'s `$(file)` response
  file and key caps and `makefile.gaz`'s padicon list and
  `SBSP_IDENTITY_NOLINE` are the port's, and only ever ran under that
  section.  `globals.mak` now stops any make but `tools/make.exe` (3.79)
  with one message naming the port scripts, as the section's two guards
  did.  The section's last use was the oracle `port/psx` was held to
  (above): real `makefile.gaz` builds.  Holding it to them again means
  restoring the section from `git show b18af743b:build/globals.mak` and
  using MSYS2's make 4.x, which the makefiles' port edits need.

## MkActor in parallel

The data build's 40 MkActor steps ran one at a time, and they were the
build: 54.1 of its 54.8 seconds.  MkActor packs each frame by writing
`Actor.Tmp`, running `lznp.exe` on it through `system()` and reading
`Actor.Pak` back.  Both names are fixed and both files go in its working
directory, which was the repo root for every actor.

Each actor now runs in a directory of its own,
`port/build/data-<t>/MkActor.<actor>/` (`datastep.py run <path dir> <work
dir>` makes it, and removes it once the step has left it empty), so:
- all 40 run at once.  A clean USA build takes 14 seconds, not 55; what is
  left is SpongeBob's own bank, 10 seconds alone and 13.5 beside the others;
- a USA and an EUR build no longer wait on each other.  The directory is
  per build tree, so the lock `datastep.py` held across trees (PR #97
  review) and the Ninja pool are gone.  Both together from clean take 20
  seconds;
- MkActor's paths (`-r:`, `-o:`, `-i:`) are absolute, since it no longer
  runs from the repo root.  They do not reach the output: a `.SBK` holds no
  path and an `_Anim.h` only the actor's name.

Two things that follow from it (PR #107 review):
- **The checkout's path is upper-cased.**  MkActor upper-cases the whole of
  its `-r:` and `-o:` arguments (`RootPath.Upper()`, `OutPath.Upper()`), and
  with absolute paths that now includes the directories above the
  repository.  Windows opens the upper-cased path all the same, with two
  exceptions: a checkout under a directory set case-sensitive (`fsutil file
  setCaseSensitiveInfo`, or a directory WSL created), and a path that is not
  single-byte text under a DBCS code page (932, 936), where upper-casing a
  trail byte changes the character.  There MkActor finds no `AnimList.Txt`,
  says nothing and exits 0 with an empty bank.  Not fixed: no checkout of
  this project is either, and the fix is in the converter or in relative
  paths worked out per working directory.  Build from an ordinary path.
- **The working directory starts empty.**  `datastep.py run` deletes the
  files it finds there before it runs the command.  MkActor ignores what
  `system("lznp ...")` returns, so an `Actor.Pak` left by a build that was
  killed would be read back as the frame the next time one pack failed,
  with exit 0.  That was as true in the repo root; a directory of its own
  is what makes clearing it safe.

No converter changed, so the 1999 MkActor (`--vintage-tools`, until #105)
ran the same way.

Checked against a build of the tree before this change:
- the x64 converters: 380 of 380 files identical, for USA built alone and
  for USA and EUR built both at once;
- `--vintage-tools`: all 40 banks build.  34 are identical, and the other
  six are the ones whose stray bytes vary between any two vintage runs
  (above), one or two bytes each;
- touching one frame of Gary's rebuilds Gary's bank and the lump, and the
  build after that is `ninja: no work to do`;
- an output and a working directory with spaces in their paths give the
  same bank.

## The 1999 data converters removed (issue #105)

The x64 converters in `port/tools/x64` (issue #48) are now the only ones.
`--vintage-tools` existed only for an A/B against the 1999 binaries while
the rebuild was proved, and that proof is done (x64 data tools, above).

**What went:**
- the 1999 converters `tools/MkData.exe`, `Tga2Gfx.exe`, `scripter.exe`,
  `parkgrab.exe`, `transtext.exe`, `tools/Data/bin/MkLevel.exe` and
  `MkActor.exe`;
- the 16-bit `tools/lznp.exe`, which has not run since 64-bit Windows;
- `port/tools/lznp.exe`, the 32-bit M0 build that `--vintage-tools` ran in
  its place, with its `.gitattributes` rule and the
  `lznp_exe_matches_source` test.  `lznp_x64_exe_matches_source` stays;
- `tools/Data/bin/MkColTab.exe` (below);
- `port/data`'s `SBSP_DATA_TOOLS` option, `build_data.py`'s
  `--vintage-tools` (now a usage error like any other unknown option), and
  `buildenv.data_tools`, which passed the option on when build-pc and
  build-psx ran the data step;
- the setup check's `vintage` case (PR #112: `check_lfs_files(vintage=)`,
  `setup_lfs`'s "vintage" answer), which left the x64 converters out of the
  LFS files a `--vintage-tools` build needs.  Every data build needs them
  now;
- `port/tools/lznp.exe` in build.yml's LFS pull and in `port/data`'s
  pointer hint.

A data tree last configured with `SBSP_DATA_TOOLS=vintage` still has the
variable in its cache, and an old command line may still pass it.
`port/data` warns once that it is ignored, naming #105 and the commit
below, and drops it from the cache: silence would pass an x64 build off as
the 1999 tools'.  The tree's converter paths change, so its next build
reruns every step that runs a converter, with the x64 tools.

**What stays:**
- `tools/Data/bin/MkLevel.ini`, which the x64 MkLevel reads through
  `-c:tools/data/bin`;
- `tools/psyq`, the PS1 toolchain `port/psx` runs;
- `tools/Banker.exe` and `tools/MkSpeech.exe`, which are not ported (#48's
  inventory) and so are the only way to rebuild the sound banks or speech;
- the editors, `BUILDCD`, `STRIPISO`, `objbodge` and the rest of `tools/`;
- `makefile.gfx`, as the record of the 1999 data build.  A note at its top
  says that it no longer runs and that the exes it names are gone.

`makefile.gaz`'s `cddata` also calls `Tga2Gfx`, for `LEGAL.GFX`.  That
target runs only under `tools/make.exe` (3.79) and the cygwin b20
utilities, which no longer start on Windows 10/11 (globals.mak, #98).
Restoring b18af743b's MSYS2 section to run it would put `port/tools/x64`
first on the PATH, as before.

**MkColTab.** It turned MapEdit's `collision.bmp` into a column-height
table, `colltab.dat`: one blank tile, then every 16x16 tile in four flips.
- Dave added it on 2001-02-14, and the game loaded `colltab.dat` from the
  next day (`layercollision.cpp`, `DataCache.scr`).
- On 2001-03-01 (074f6e094) the file was replaced by the hand-written
  `s_collisionTable[]` that `layercollision.cpp` still has ("Manual
  collision height table").
- On 2001-04-18 (f33871007) the `makefile.gfx` rule was commented out and
  `colltab.dat` left `DataCache.scr`.

The exe was last built on 2001-02-16 and had no x64 build.  Editing maps
never needs it: MapEdit's collision tiles 0-16 go through MkLevel's
`s_collisionTileRemapTable[17]` to the game's 8 table rows.  A new collision
shape means editing `collision.bmp`, that remap and the game's table by
hand, and MkColTab's 17-row output doesn't fit that table anyway.  Its
source stays in `Utils/MkColTab`.

**One follow-up still wants a deleted exe: the kanji font data.**  The
x64 transtext has a stub where its Japanese output was, because
`fontdata/got*.h` never reached this repo (x64 data tools, above).  The
bitmaps are very likely in the 1999 `transtext.exe`'s `.data`, and reading
them out of it is a follow-up with no issue filed yet.  Nothing in the
game or the data build needs it.  Whoever takes it up gets the exe with
`git restore --source=c0c9a60e7 -- tools/transtext.exe`.

**Trade-off, accepted.**  Nothing now checks an edit to a converter in
`Utils/` against the 1999 behaviour.  `datatools_exe_matches_source`
compares the committed x64 exes only with their own source.  An A/B is one
checkout away.  **c0c9a60e7 (PR #111's merge) is the last commit with the
1999 exes and `--vintage-tools`**, and on 2026-11-29 this ran there, in a
worktree of its own (and at a48261e7d, the commit before #111):

    git worktree add --detach ..\vintage c0c9a60e7
    cd ..\vintage
    git lfs pull --include "port/tools/lznp.exe"
    port\build-data.cmd usa --vintage-tools

Its USA data against this tree's x64 build: 317 of 387 files identical.
The 70 that differ are all the same size:
- the 40 `.SBK` files, 2 to 78 bytes each (548 in all);
- 27 `.Lvl` files, 12 to 1,225 bytes each (16,627 in all);
- the three `BIGLUMP.BIN` copies, 17,176 bytes each: the bytes of the files
  it packs, plus byte 2052.

The counts move by a byte or so from run to run (the a48261e7d run had
16,628 and 17,177): between those two runs of the 1999 tools, 6 `.SBK`s,
all 27 `.Lvl`s and the lumps differ.

These runs only counted the bytes; they did not map them to fields again.  The
files are the ones #48's proof covers (x64 data tools, above): every bank's
`.SBK` and all 27 levels' `.Lvl`, which that proof checked by struct field
and found to differ only in the fields the 1999 MkLevel/MkActor left unset
and the x64 tools zero ("Zeroed, not uninitialised"), none of which the
game reads.  The smaller figure in that section, 1-2 bytes in 32 files, is
a different measure: what varies between two runs of the 1999 tools.

Checked against a build of a48261e7d made just before this change, in the
same worktree, and again after merging SBSP-Win11 at c0c9a60e7 (#111, which
changes no data):
- `port\build-data.cmd usa` and `eur`, from clean (no `port/build/data-*`,
  no `out/<T>`): 387 of 387 files identical in each territory, and the
  shared `data/Scripts/defs` too;
- the PS1 build, from the same headers: USA DEBUG (`--identity-noline`)
  `F3EBC48E` and FINAL `4DEFF69E`, both identical by SHA-256 to the current
  reference rows in `psx_build_log.csv`, so no new row;
- `ctest -L unit` on `debug`: 29 of 29 pass, `lznp_x64_exe_matches_source`,
  `datatools_exe_matches_source` and `build_scripts_rules` among them.

## XM voice volumes: the original player's arithmetic (issue #104)

The port's XM player worked a voice's volume out as one product of its
terms on a scale where 0x3FFF is full.  The original `XMPLAY.LIB` does it
in coarse integer steps, and the game was mixed against those.  The port's
music and sound effects therefore played 0.3 dB to 0.5 dB louder than the
PlayStation's.  `xm_seq.cpp` (`updateChannelOutput`) now uses the
library's steps, read from the linked PlayStation executable (`ApplyEffs`,
`DoVol`, `DoPan`, `UpdateHardware`, `IntVols`, `DoDolbySS`):

```
DoVol = fade * env * vol >> 23     fade 0..0x7FFF, env 0..256, vol 0..64
s     = DoVol * songVol >> 7       songVol 0x80 unless a Gxx sets it
s     = s * masterVol >> 7         masterVol 0..128 (XM_SetMasterVol)
left  = s * (255 - pan)            pan 0..255, after the song's pan offset
right = s * pan
```

| Note | Before | Now (and on PS1) |
|---|---|---|
| volume 64, pan 128, master 95 (the game's default) | 6079 / 6079 | 5842 / 5888 |
| volume 64, pan 128, master 128 | 8191 / 8191 | 8001 / 8064 |
| volume 32, pan 128, master 95 | 3039 / 3039 | 2921 / 2944 |
| volume 16, pan 128, master 95 | 1519 / 1519 | 1397 / 1408 |

`DoVol` is `vol - 1` for every note the shipped songs play, since none has
a volume envelope, so a quiet note loses more than a loud one.

**The volume step.**  The library does not write a new volume straight to
the voice.  A note that has just been keyed on starts at its target.  On
every later tick each side moves one step toward the target (`IntVols`,
`slewVolume` in the port):

- upward, it closes a quarter of the gap, plus one;
- downward, it lands a quarter of the gap, plus one, *above* the target.
  A falling volume therefore drops by three quarters a tick and then
  rests one above where it was going.  That is the library's arithmetic,
  and the port copies it.

The fade (`XmChannelState::fadeout`) is now on the library's scale,
0x7FFF down, and a tick's volume uses the fade before that tick's step,
as `ApplyEffs` does.  The envelope value is on the library's 0..256 scale.
The song's pan offset is added before the pan envelope, not after.
Two more things follow the library.  The fade speed is the low byte of
the instrument's 16-bit field, which is all `SetInstr` loads.  A
keyed-off note is stopped on the tick its volume comes to nothing, not
when the fade itself runs out.  One thing is the port's own: an envelope
point above 64 is held to 64, so a malformed instrument cannot push a
volume past what the voice register holds.

**Not copied.**
- On a PAL machine the library also runs the volume step on the one
  update in six that carries no tick.  The port steps once a tick in both
  territories, so EUR volumes settle a fifth slower than the original's.
- A centred voice under a full-right pan envelope point gets pan 256,
  which makes the library's left volume negative.  The port uses 0.  No
  shipped instrument has an envelope.
- Gxx (set song volume) is in the library and not in the port.  No
  shipped song uses it.

**How it was checked.**
- `xm_test` pins the numbers above, the step sequence of a volume change
  on a held note, a new note starting at its target, the resting point,
  both pan ends, mono, and a switch between mono and stereo on a held
  note.  A second song with two enveloped instruments pins what no
  shipped song reaches: a volume envelope between two points, the two
  ticks after a key-off, the stop when a keyed-off note's volume is
  nothing, a pan envelope under a song pan offset, and a point above 64.
  The numbers in the test are worked by hand from the disassembly.
- The PlayStation build itself, in DuckStation, stopped at
  `UpdateHardware` once a tick with a GDB breakpoint: 6,300 ticks over
  levels 1-1, 1-2, 2-3, 3-1 and 5-1.  All 29,288 target volume pairs
  equal the chain above for the channel's volume, pan, fade and master
  volume.  All 27,119 steps equal `IntVols`, and all 1,897 new notes
  start at their target.
- Four of those levels (not 2-3) recorded from the PlayStation build and dumped
  from the PC with no input, compared over the stretches where the two
  agree (correlation above 0.95, 12 to 97 windows a level).  PC level
  over PS1 level:

  | Level | Before, left / right | Now, left / right |
  |---|---|---|
  | 1-1 | +0.46 / +0.38 dB | 0.00 / 0.00 dB |
  | 1-2 | +0.47 / +0.40 dB | +0.04 / +0.04 dB |
  | 3-1 | +0.53 / +0.43 dB | +0.11 / +0.10 dB |
  | 5-1 | +0.37 / +0.30 dB | -0.02 / -0.02 dB |

- Every Tier 1 route and all 25 Tier 2 levels, before and after: the
  `[scene]` and `[frame]` lines of all 34 logs are identical, and every
  `[audio]` crc changed.  The runs led by music are 0.3 dB to 0.5 dB
  quieter.

**Clipping.**  The issue was filed for clipped audio.  Most of that turned
out not to be the XM player:

- With the speech track left out (a data folder without `TRACK1.IXA`),
  the 25 level runs hold 2,218 samples at the ceiling before and 1,598
  now, in 11 levels before and 10 now.  No run has more than before.
  Level 5-1 keeps most of them (1,762, now 1,296).  What is left is what
  these volumes add up to; the PlayStation recording of 5-1 touches the
  ceiling too.
- With speech, the 34 harness runs hold 594,919 before and 594,286 now.
  That is XA speech and movie sound, which this change does not touch.  The
  walk into Sandy's first line in level 1-2 has 2,995 ceiling samples a
  side on the PC and 1,260 on the PlayStation.  The PlayStation also
  clips the boot movies, but at +31,997 / -31,999: it saturates the CD
  mixer's output to 16 bits before the CD volume, and the port does not.
  Issue #115 is that path.

**Tools.**
- `run_tier.py --keep-audio DIR` keeps each run's dump as
  `DIR/<log name>.wav`.  It needs `--logs`, and empties `DIR` of `.wav`
  files first, under `--keep-artifacts`' directory rules.  A dump that
  could not be copied (a full disk) is named when it happens and again at
  the end, and the run then fails.
- `port/tools/audio_report.py` reads those dumps:
  - `report` gives length, peak, RMS, samples at the ceiling, the flat
    runs they form and the largest step between two samples;
  - `compare` puts two builds' dumps side by side;
  - `logs` holds two `--logs` directories to the same `[scene]` and
    `[frame]` lines, so an audio change is shown to change nothing else;
    a log that only one of the two has counts as a failure;
  - `cut` copies a stretch of a dump for listening.
- A clipped sample is +32765 or -32766, not 32767: the mix is clamped to
  16 bits and then scaled by the main volume 0x3FFF.
- `walk_right.pad` taps CROSS every 90 vblanks, which dismisses a speech
  line 0.17 s after it starts.  To hear a line out, hold RIGHT only.

## CD-input level and saturation (issue #115)

Speech (`TRACK1.IXA`) and movie sound (the `.STR` files) reach the SPU
through its CD input.  The port played both 0.85 dB louder than the
PlayStation, duller above 4 kHz, and clipped them in a different place.
Two things were missing from the CD-ROM's side of that path.  Both are in
now: `cd/xa_resample.{h,cpp}` is new, and the CD block of
`Spu_RenderFrames` (`spu/spu_core.cpp`) uses it.

```
XA sector -> decode (xa_adpcm.cpp, unchanged)
          -> 7-phase FIR to 44.1 kHz, clamped to 16 bits     new
          -> CdMix matrix, each product >> 7                 was one shift of the sum
          -> the sum SATURATED to 16 bits                    new
          -> CD volume >> 15, added to the 24 voices
          -> clamp to 16 bits, main volume >> 14
```

**The filter.**  The port brought XA audio up to 44.1 kHz by blending two
source frames in a straight line, which passes a steady level unchanged.
The CD-ROM, as emulators model it, uses a table of filter taps instead:
7 output frames for every 6 at 37.8 kHz (the movies), for every 3 at
18.9 kHz (speech).  Each of the 7 phases' taps sum to 29,669-29,725 of
32,768.  That is the 0.85 dB.  The filter is also flat to about 8 kHz,
where a straight-line blend from 18.9 kHz has already lost 5 dB.

**The saturation.**  The game sets all four CdMix volumes to 127, which
puts left plus right on both outputs: mono speech leaves the mixer at
about twice its level.  The CD-ROM hands the SPU a 16-bit sample, so the
sum flattens at +-32,767 there.  The port carried the doubled value on
through the CD volume and clamped only the final mix.  So a clipped movie
top sat at 32,765 where the PlayStation's sits at 31,997 (32,767 x the
movies' CD volume 32,000 >> 15, x main volume 0x3FFF >> 14), and music
under a clipped line was clipped away with it.  Now it rides on top.

**18.9 kHz follows DuckStation, not psx-spx.**  psx-spx describes the
hardware doubling each 18.9 kHz frame and running the 37.8 kHz filter.
DuckStation, the model the port is measured against, runs the same
coefficients as 25 taps on the 18.9 kHz frames themselves (Mednafen's
interpolator).  Both have the same level.  Doubling is duller: it predicts
the port's old output at -0.3 / -1.5 / -3.0 dB against it in the top
three bands below, and the recordings show -1.0 / -3.0 / -4.3.  The port
follows the recordings.

**One indexing detail** is the model's, kept so a dump can be held to a
recording sample for sample: at 37.8 kHz the model counts the taps from 0
where psx-spx counts from 1, so tap 0 meets the frame 32 back.  Only
three tables have a tap 0 (-1, 2 and -5 of 32,768).

**Not changed: the decoder's rounding.**  `xa_adpcm.cpp` adds 32 before
the filter's `>> 6`, as psx-spx documents and as ffmpeg does (`xa_test`
holds the decoder to ffmpeg's output).  DuckStation shifts each of the
two products on its own and adds nothing.  The difference is a slow
offset: over the boot movies the port sits a median 86 steps above the
recording (5th to 95th percentile 0 to 121).  A throwaway build with
DuckStation's rounding matched the recording exactly (below), so this is
the whole of what is left.  It is not audible, and which of the two the
hardware does is not settled here.  `spu_adpcm.cpp` rounds the same way
for the 24 voices.

**Level against the PlayStation build** (USA DEBUG in DuckStation
0.1.12640, lossless recording), PC over PS1 by band, on the windows where
the two agree and neither is clipped:

| Band | Boot movies, before | Now | Sandy's line (1-2), before | Now |
|---|---|---|---|---|
| 500 Hz - 1 kHz | +0.91 dB | +0.04 dB | +0.75 dB | -0.08 dB |
| 1 - 2 kHz | +0.87 dB | -0.01 dB | +0.61 dB | -0.08 dB |
| 2 - 4 kHz | +0.77 dB | +0.01 dB | +0.01 dB | -0.15 dB |
| 4 - 6 kHz | +0.42 dB | 0.00 dB | -0.97 dB | -0.06 dB |
| 6 - 8 kHz | +0.02 dB | +0.06 dB | -2.95 dB | -0.02 dB |
| 8 - 9.4 kHz | -0.58 dB | +0.03 dB | -4.33 dB | -0.01 dB |

The movies have no music under them, so theirs are the clean figures
(100-500 Hz: +0.86 dB before, 0.00 now).  Sandy's line plays over the
level's music, and the two runs reach her at different points of the
tune, so the band under 500 Hz, where the bass is, does not compare
(-0.2 dB before, -0.6 now).

**Clipping.**

| | Before | Now | PlayStation |
|---|---|---|---|
| Sandy's first line, samples at the ceiling, left / right | 2,993 / 2,996 | 1,193 / 1,182 | 1,259 / 1,263 |
| Boot movies, peak | 32,766 | 31,999 | 31,999 |
| Boot movies, where the flat tops sit | +32,765 / -32,766 | +31,997 / -31,999 | +31,997 / -31,999 |
| Boot movies, samples in flat runs of 3 or more, left | 117,005 in 75 s | 85,421 in 75 s | 84,883 in 86 s |
| All 25 levels with RIGHT held, samples at the ceiling | 90,191 | 24,489 | |

No level has more ceiling samples than before.  Speech still clips, as it
does on the PlayStation: that is the game's 127 mixer, which is not
touched.

**How it was checked.**
- `xa_test` pins the resampler on its own: each phase's tap sum; an
  impulse reading out every tap of both tables in its place, worked in
  closed form; 7 frames out for 3 or 6 in; both paths clamping to 16 bits.
  Its two decoded fixtures (four sectors of `Track1.Ixa`, two of
  `thq.str`) resampled must equal `xa_resample_golden.pcm` and
  `xa_stereo_resample_golden.pcm`, which `make_xa_resample_golden.py`
  writes from a second implementation that derives the 18.9 kHz table from
  the 37.8 kHz one.
- `xa_test` then holds `Spu_RenderFrames` to that unit frame for frame,
  through the matrix, the saturation and both volumes: a constant, a
  full-swing input, the crossed stereo matrix, and the three flat-top
  levels (32,764 for speech, +31,997 and -31,999 for movies).  A voice
  played under a flattened line must still move the output.
- `xa_test` and `str_test` measure their no-gap runs at half level now.
  The filter rings through zero for a few frames either side of a line,
  so "the first and last nonzero frame" no longer marks its ends.  Both
  pre-rolls are as they were: the ring still holds source-rate frames,
  drawn one at a time at 18.9 kHz and six at a time at 37.8 kHz.
- Movie sound against the recording, sample for sample.  With
  DuckStation's decoder rounding in a throwaway build, 771 windows of
  2,048 samples of the three boot movies lined up with the recording and
  768 were identical in every sample of both channels (99.93 % of 3.16
  million samples; the recorder drops a block now and then).  Before the
  change 31 windows lined up at all.  So the filter, the matrix, the
  saturation and the volumes are the model's to the bit.
- Of the 25 level dumps with RIGHT held, the 17 in which no line plays
  are byte-identical before and after.  A run with speech or a movie
  changes its `[audio]` crc and nothing else: `[scene]` and `[frame]`
  lines are the same.

## Not changed (accepted by `-fpermissive -std=gnu++98`)

- String-literal → `char*` conversions (pervasive; `-Wno-write-strings`).
- Zero-length array `DataBank[DATABANK_MAX==0]` (`fileio.h:68`) — a GNU
  extension modern GCC still accepts in gnu++ mode.
- `operator new(size_t, const char* = NULL)` overload set (`mem/memory.h`) —
  feared ambiguous against the implicit `::operator new`, but GCC 16 resolves
  the game's `new ("name") T` and plain `new T` correctly under gnu++98.
- Backslash `#include` paths and mixed-case generated-header names (NTFS).

## Warning policy (PC game target)

Style classes pervasive in the 1999 code are suppressed on the game target
only (see `SBSP_GAME_CXX_FLAGS` in `port/CMakeLists.txt`): narrowing,
overloaded-virtual, non-c-typedef-for-linkage, parentheses, char-subscripts,
sign-compare, misleading-indentation, int-in-bool-context, dangling-else,
header-guard, unused, write-strings.  The shim keeps plain `-Wall`.

Every warning those flags do *not* suppress has since been fixed at its
source (entries #13/#14 above), so **both variants build with 0 warnings and
0 errors** - under MinGW g++ and under clang-cl alike (M8 PR 4; clang's
extra classes are listed there).  Keep it that way: a new warning now means
new code, not inherited noise.
