# REVC_PARITY_SAVE_SKEL_EXTRAS — save/, skel/, extras/ faithful ports

Branch/worktree: `exp/revc-parity-save-skel-extras`
(`/var/home/boris/Projects/worktrees/vine-city/exp-revc-parity-save-skel-extras`),
based on `exp/revc-parity` @ `bc3ed3e7` (collision/math/text + modelinfo/
entities parity included). References read-only under
`vine-city/references/reVC/src/{save,skel,extras}`; GTA VC data read-only;
pure `vine-city/revc` library code (no raw `&IO`, host files/APIs, caps,
shared globals, threads, or fake stubs).

## 1. Scope delivered

Added three new areas mirroring reVC paths/basenames, declared minimally in
`vine-city/revc/revc.vi` (`pub mod save; pub mod skel; pub mod extras;`):

- `save/`: `save.vi` umbrella + `date.vi`, `generic_game_storage.vi`,
  `memory_card.vi`, `pc_save.vi`.
- `skel/`: `skel.vi` umbrella + `crossplatform.vi`, `events.vi`,
  `skeleton.vi`.
- `extras/`: `extras.vi` umbrella + `debugmenu.vi`, `frontendoption.vi`,
  `postfx.vi`, `screendroplets.vi`, `custompipes.vi`, `custompipes_gl.vi`,
  `custompipes_d3d9.vi`.
- New test suite: `vine-city/experiments/revc-slice/tests_parity_save_skel_extras.vi`
  (synthetic/decoded `Buffer`s and explicit state/records only, 225 individual
  checks + ALL marker).

## 2. Per-file coverage table (faithful / deferred)

| Vine file (reVC source) | Faithful ported | Deferred / platform-only / deviations |
|---|---|---|
| `save/date.vi` (`save/Date.cpp`, `Date.h`) | `Date` six fields/defaults; exact lexicographic `>`/`<`/`==`; `PopulateDateFields` with int8/int16 sign-extension wrapping. | reVC has no calendar validation/format method in Date; added explicit helpers `date_is_valid`, `date_month_name` JAN..DEC, `date_format_save` (`%02d MON %04d %02d:%02d:%02d`) derived from PCSave/MemoryCard display assumptions. |
| `save/generic_game_storage.vi` (`GenericGameStorage.cpp/.h`) | `align4bytes`; constants `SLOT_COUNT=8`, `BLOCK_COUNT=22`, `SIZE_OF_SIMPLEVARS=0xE4`, `SIZE_OF_ONE_GAME_IN_BYTES=201729`, `WORK_BUFF_SIZE=55000`; exact simple-vars layout over Buffer (wchar saveName[24], SYSTEMTIME 8×u16, size/level/camera/clock/pad/timer/timestep/weather/zoom/area/bools/timecycle/radio[10]) with raw field sizes (int16 pad/weather, 1-byte bools in aligned slots); serialize/deserialize roundtrip; FIX_BUGS saveName `"..."` truncation; 22 block debug names; explicit `GenericStorageState` (8 slots/names/dates/checksum/level/fade flags/save filename/radio positions + init/get/populate/make_valid/name/date getters); `SaveState` checksum + PcClassSaveRoutine flat chunks + double-framed `WriteSaveDataBlock`; GenericSave padding loop + final checksum; `CheckDataNotCorrupt` over Buffer incl. blocksize clamp, 40-block/201725-byte loop, size+align bytes checksum, and the reference `work_buff+4` level-extraction quirk; `ReadInSizeofSaveFileBuffer`; `RestoreForStartLoad` field decode. | Host CFileMgr/Open/Read/Write calls replaced by explicit Buffers; game-specific payload save/load functions (peds/vehicles/scripts/garages/stats/streaming/etc) remain external subsystem hooks (not faked); `FixSave`/`FIX_INCOMPATIBLE_SAVES` cross-platform save repair + legacy layouts deferred; PS2/quick-save mission replay macros out of baseline. |
| `save/pc_save.vi` (`PCSave.cpp/.h`) | All `SAVESTATUS_*`, `SLOT_*`; `PcSave` explicit state (`n_error` + save dir/filenames + 8 slot statuses/names/dates + corrupted slot/message key); `SetSaveDirectory` non-Android path; MakeValidSaveName/slot filename; DeleteSlot metadata clear; `PcClassSaveRoutine` Buffer write + checksum/error/last-save-name semantics; PC slot header layout decode (`int32 size`, `wchar[24] FileName`, 8×u16 SYSTEMTIME = 68 bytes); `THIS FILE IS NOT VALID YET` empty-marker detection; PopulateSlotInfo reset + per-slot valid/corrupt/empty behavior, filename copy, date formatting; CheckSlotDataValid; SaveSlot begin/open-failure/finish result state machine. | Host open/write/close/DeleteFile/Directory hooks externalized; `SaveSlot` actual GenericSave payload assembly delegates to GenericGameStorage/explicit Buffers; `FIX_INCOMPATIBLE_SAVES` FixSave deferred; MORE_LANGUAGES Japanese date format branch omitted; App-level messages/GetText lookup externalized to key/name. |
| `save/memory_card.vi` (`MemoryCard.cpp/.h`, PS2_MENU) | `CMemoryCardInfo`/dir table entries; `MemoryCard` constructor defaults (current card/port 0/1, root dir `/BESLES-50330GTA30000`, fade 1750, compile date Oct/Sep month swap bug = month 9, year 2001, 15:48:32); all error codes 0..26/NO_ERR_SUCCESS/RES_SUCCESS/RES_FAILED; MCSTATE/SLOTINFO/request-stage constants; exact ASCII→SJIS tables + `Ascii2Sjis`; error→GXT key mapping + PopulateErrorMessage; non-PS2 Init/CheckCardInserted/PopulateCardFlags (4 MB free)/FormatCard; explicit probe-based present/formatted check; PopulateSlotInfo over explicit directory table entries (present/corrupt/not-present, first-digit slot match, filename/date formatting); `CheckDataNotCorrupt` Buffer block loop (≤8 blocks, size/align checksum, level at data+4, language at data+124, last block size, ERR_DATACORRUPTED on mismatch, truncated read failure); RestoreForStartLoad payload decode (29-byte read, level at +8, cam xyz +12/+16/+20); save/delete/load request state machine with ValidSaveName construction (FIX_BUGS mission append capped safely) + paths; DoClassSaveRoutine framing/checksum over Buffers; startup card-state helper with explicit directory/recent-file probe inputs. | PS2 libcdvd `sceMc*` hardware calls, host folder/file create/read/write/delete, `PopulateFileTable` directory enumeration, icon file checks, `FindMostRecentFileName`/`DeleteEverythingInGameRoot`, Sony RTC hack, full `SaveGame`/`LoadSavedGame` game-specific payload blocks (same subsystem hooks as PCSave) are external/deferred; non-PS2 `PCMCInit` folder creation external; `CheckCardStateAtGameStartUp` uses explicit probe/free booleans rather than host directory ops (portable inventory stand-in; 200KB path reachable only if caller injects free after flags — documented deviation). |
| `skel/crossplatform.vi` (`crossplatform.cpp/.h`) | `eWinVersion`, Linux language/subLanguage id enums, `eGameState` GS_* values; `SYSTEMTIME`/`SystemTime` record; decoded `Tm` record; exact `tmToSystemTime` (+1900/+1/wday/day/hour/min/sec/ms=0) and GetLocalTime/FileTimeToSystemTime mapping; `strupr`/`strlwr` ASCII case conversion; POSIX trailing-whitespace `trim`; `AllocUnicode` narrow→wide copy; `psGlobalType` record; crossplatform platform-deferred flags; `MAX_PATH`/`PATH_MAX` baseline. | Host `time`/`localtime`/`gmtime` calls replaced by caller-provided decoded `Tm`; host filesystem `casepath`, `_fcaseopen`, `_caserename`, `FindFirstFile/FindNextFile`, locale `GetDateFormat`, macOS user-dir discovery, Windows-only branches and timezone/env behavior deferred (no raw IO in library). |
| `skel/skeleton.vi` (`skeleton.cpp/.h`) | `RsInputDeviceType`, `RsEventStatus`, full `RsEvent` enum 0..38, `RsKeyCodes` 1000..1056/mouse codes, `RsPadButtons`, `RsKeyStatus`/`RsPadButtonStatus`, `RsInputDevice` (handler id replacing pointer), `RsGlobalType` with explicit default_video_mode/model_viewer/pending_fileload_arg/platform_data; exact `RsInitialize` defaults (GTA: Vice City, 640x480, max 640x480, maxFPS 30, quit false, device types/nil/used false); `RsInputDeviceAttach` switch; `rsPreInitCommandLine` `-vms`/`-animviewer`; keyboard/pad handler used gating; `RsEventHandler` dispatch (app handler precedence, QUITAPP latch, built-in event status mappings with explicit platform hook results); `RsCommandLine` fileload request captured; constants for arena size. | `psTimer`, psInitialize/Terminate, psCameraShowRaster/BeginUpdate, psGrabScreen, psMouseSetPos, psSelectDevice, psInstallFileSystem, RW engine open/close/init/deinit, texture mipmap/plugin calls, video mode/input platform files are host/backend deferred; callback pointers replaced by handler ids; `rsCommandLine` does not recurse into app FILELOAD handler (records pending arg). |
| `skel/events.vi` (`events.cpp/.h`) | Full `CKeyboardState` fields (named keys, F[12], VK_KEYS[256]) with clear/get; `HandleKeyDown`/`HandleKeyUp` exact code-name mapping to 255/0, F1..F12 indexing, default VK keying; `CPad::AddToPCCheatString` buffer shift/rotation state; `mapPadOneToPadTwo` full mapping to pad1 temp `ControllerState` (analog ±128, digital 0/255, release 0); `KeyboardHandler` event dispatch; `HandlePadButtonDown`/`Up` structural port (pad number remap, bPadTwo, FLYBY/FIXED bCam, loop 16 with reference up-bug selecting FALSE button states, config-vs-gameplay routing flags, button list); `AttachInputDevices`. | `AddToPCCheatString` cheat activation callbacks (weapon/armour/etc gameplay effects) are external; `ControlsManager.UpdateJoyButtonState`, `UpdateJoyInConfigMenus_ButtonDown/Up`, `AffectControllerStateOn_ButtonDown/Up` actual controller-state mutation deferred to ControllerConfig (explicit input `m_aButtonStates` + returned dispatch list flags); no global pads, no host input polling. |
| `extras/debugmenu.vi` (`debugmenu.cpp/.h`, DEBUGMENU) | Menu/MenuEntry/Sub/Var/Int/Cmd data model as explicit store with index-linked menus/entries (-1 nil); string table pool; `findMenu` `|` path splitting + sorted insert at toplevel/append below + non-sub error; insert/append/findEntry; scroll/changeSelection/changeSelectionEntry exact bounds; entry `processInput` for int8/16/32/64 signed + uint8/16/32/64 + float32/64 + cmd (wrap/clamp, overflow/underflow detection, mouse-over/selected button mapping, trigger id log replacing TriggerFunc pointers); `getValStr` string-table mapping with `ERROR` out-of-range/right-justify padding, numeric width formatting, float 3-decimal, cmd `"<"`; `DebugMenuAddInt*/UInt*/Float*/Int64/UInt64/Cmd` + `DebugMenuAddVarBool8/16/32`; `DebugMenuEntrySetWrap`; `DebugMenuEntrySetStrings` reference type-check bug preserved as no-op (plus explicit force helper); `DebugMenuEntrySetAddress` reference vartype overwrite with opaque handle replacing host pointer; Init/Shutdown state reset; Ctrl+M Process toggle gating. | RtCharset font/metrics buffers, cursor/arrow rasters, `DebugMenuRender`, `DebugMenuProcess` polling/mouse update, auto-repeat timing loop, actual menu geometry draw/font layout, keyboard/mouse hooks and real pointer-backed variable storage are deferred to backend/input integration; signed64 uses explicit two's-complement bit helpers; float64 display uses F32 3-decimal cast (precision caveat); trigger callbacks are logged ids not function pointers. |
| `extras/frontendoption.vi` (`frontendoption.cpp/.h`, CUSTOM_FRONTEND_OPTIONS) | `FrontendMenuState` replacing global `aScreens`; exact CFO action constants for default reVC config (MORE_LANGUAGES/CUSTOM_FRONTEND_OPTIONS/GRAPHICS_MENU_OPTIONS/MISSION_REPLAY/LEGACY_MENU_OPTIONS) and FEOPTION action ids; `GetNumberOfMenuOptions`, `GetLastMenuScreen`; `RegisterNewScreen` lastOgScreen/name truncation 8 chars/prev/return callback id; `RegisterNewOption` cursor/negative placement/overwrite/shift-right semantics; `FrontendOptionSetCursor`; `AddBuiltinAction` (FED_RES/FEA_3DH overrides, x/y/align/save/target); `AddSelect` metadata/rightTexts copy/has-var displayed+lastSaved/onlyApplyOnEnter/changeFunc id/save keys/disable flag; `AddDynamic` draw/button callback ids/value/save keys; `FrontendScreenAdd` layout lineHeight/show helper; `GoBack` target -1 state; entry/CFO accessors. `GetLastMenuScreen` fresh-state start return and `GetLastMenuScreen` break condition tested. | Actual Frontend menu rendering/CFO execution/callback invocation/input handling/SwitchToNewScreen and host INI save/load deferred to Frontend.cpp; variable pointer `int8*` becomes owned value + has_var flag; callback function pointers become integer ids; screen capacity assertion replaced by returning -1; `MENUPAGES`/action enum numbers assume baseline desktop config flags (documented above). |
| `extras/postfx.vi` (`postfx.cpp/.h`, EXTENDED_COLOURFILTER) | `PostFx` explicit state (raster handles -1 nil, buffers computed size/depth, init/open/close flags, effect switch OFF/SIMPLE/NORMAL/MOBILE, blurOn/motionBlurOn, Intensity=1, 20-sample RGBA smoothing ring + avg + next/numValues); `InitOnce` invocation tracking; `Open` pow2 strictly-greater size math (`Pow(2,int32(log2(w))+1)`); `Close`; `SmoothColor` exact ring/wrap/integer division; `UseBlurColours`; `NeedBackBuffer`; `NeedFrontBuffer(type)` with explicit Drunkness>0, sniper precedence and switch; portable `prepare_frame` reproducing Render order: LIGHT_SCENE smoothing/avg replacement, back buffer, overlay selection (sniper/blur/shader/none), drunkness motion blur `175*Drunkness` truncation, bJustInitialised latch; shader uniform math (mobile contrast mult/add, normal blurcolors Intensity/255, alpha 30/255). | GPU raster create/destroy (RwRasterCreate), D3D9 pixel shaders/constants, GL3 shader create/uniform binding, RwIm2D vertex/render/state calls, CMBlur global/INI load-save are deferred; front/back buffer handles 1/2 are explicit open-slot ids pending backend allocation; RenderOverlay*/GetBackBuffer/actual draw calls not executed. |
| `extras/screendroplets.vi` (`screendroplets.cpp/.h`, SCREEN_DROPLETS) | `ScreenDropletsState` explicit pools (2000 drops, 700 moving entries as drop indices), camera vectors/dist/angle, splash duration/object handle, enabled/movingEnabled, deterministic RNG seed (codewarrior 32-bit LCG `seed*1103515245+12345`, `(seed>>16)&0x7FFF`); Init/InitDraw portable flag/Clear/Shutdown state; NewDrop magnification formula/fields; SetMoving; FillScreen; FillScreenMoving (screen_move_delta.z>5 1.5× multiplier, blood colors); RegisterSplash squared distance <50/duration14; ProcessCameraMovement exact delta/screen projections ×10/Magnitude2D/key dot, top-down/look-direction enable flags, camUpAngle RADTODEG(Acos(Clamp(at.z))); SprayDrops rain angle/max40 formula, explicit hydrant positions distance/dot gate, splash count table [125,250,500,1000,1000,0...]/object distance mult/decrement; NewTrace; MoveDrop screen-move and center-push branches, trace threshold 20/alpha>100, OOB removal, inactive drop unlink; ProcessMoving disabled gating; Fade exact time/alpha truncation/expires only if fades; Process ordering. | GPU `CreateDropMask`/textures/UV2 immediate/GL3/D3D9 screenDroplet shader, `Render`/AddToRenderList vertex emission/state, `OpenIm2D` device buffers, `Shutdown` GPU destruction deferred; CGeneral global RNG replaced by owned seed (32-bit baseline; 64-bit `unsigned long` reference quirk documented); CTimer step is explicit arg; AudioHydrant/OZY particle object sources passed explicitly (positions/handle) instead of globals. |
| `extras/custompipes.vi` (`custompipes.cpp/.h`, EXTENDED_PIPELINES) | `Color`; `InterpolatedFloat/Color/Light` defaults/24×7 data/Read/Get exact c0..c3 interpolation/cache by clock seconds; `ReadTweakValueTable` line/field parser + next-offset pointer semantics + float/color/light table apply; `CustomMatExt` ctor/copy; `CustomPipesState` all globals (neoTxd/generic handle/texture list, custom_mat_offset, registered, env map size/handles/mask, vehicle pipe switch/shininess/specularity/Fresnel/Power/DiffColor/SpecColor, world LightmapEnable/Mult/blend, GlossEnable/Mult, RimlightEnable/Mult/RampStart/RampEnd/Offset/Scale/Scaling, pipe created flags, material ext table); register; set_neotxd/env map init/shutdown; create/destroy vehicle/world/gloss/rim pipes; create_vehicle_pipe sequential 4-table parse; custompipes_init/shutdown lifecycle; vehicle MATFX/Neo decision; material ext set; GetGlossTex suffix `_gloss` lookup + per-material haveGloss cache; rim skin/rim decision; AttachGlossPipe(clump) reference bug (calls WorldPipe) preserved via decision helper. | Actual `neo/neo.txd` stream read, `neo/carTweakingTable.dat` file load, RwCamera/RwRaster/RwFrame creation, `DestroyCam`, render scene callbacks, RwTexture dictionary find/destroy, D3D9/GL3 shader creation and pipeline/render callbacks deferred (see `custompipes_gl`/`custompipes_d3d9`); `CustomMatOffset` uses -1 sentinel until register (C++ static default 0 documented); `EnvMapInit` sets created booleans/handles pending backend allocation. |
| `extras/custompipes_gl.vi` (`custompipes_gl.cpp`, GL3) | Exact 9 GL uniform registration name constants/list in order; shader `.inc` source path constants; `IsTextureTransparent` null/raster/hasAlpha decision; AtomicFirstPass mesh-deferred predicate (`vertexAlpha || materialAlpha!=255 || texTransparent`); blend alpha formula `(alpha*fade)/255`; RenderBlendPass skip predicate; WorldRender 3-pass/2000-instance blend counter state and increment rule. | All GL3 shader compile/link/uniform location binding, lighting/instance data, vertex input, texture binding, uploadSpecLights, render callbacks, pipeline create/destroy and draw calls are deferred to librw GL3/Vine inet GPU backend. |
| `extras/custompipes_d3d9.vi` (`custompipes_d3d9.cpp`, D3D9) | D3D shader `.inc` names; VSLOC bone-matrix span 64*3; shared WorldRender transparent/deferred/blend alpha/skip predicates; D3D9 3-pass/2000 blend counter state/increment rule. | D3D9 device constants creation, shader/pixel shader create, stream/index/declaration binding, matrix conv/mult, register uploads, texture/shader draw calls and render callbacks deferred to D3D9 backend. |

## 3. Alternatives considered

| Decision / area | Options considered | Chosen & why |
|---|---|---|
| Host file IO vs explicit Buffers for save/card | (a) host file APIs/`#kernel` file reads inside revc; (b) opaque game-state blobs; (c) explicit decoded `Buffer` layout codecs + external file/subsystem hooks. | **(c)** preserves pure library rule and exact byte layouts/checksums/framing; callers still can perform host file IO outside `revc` and pass buffers. |
| Game-specific save blocks (pools/scripts/etc) | (a) fake zero-filled stubs per subsystem; (b) inline entire game serialization into GenericGameStorage; (c) expose block metadata/framing/checksum writers and treat subsystem payloads as external Buffers. | **(c)** no fake stubs and no huge cross-area coupling; block list/order/names and framing are faithful, subsystem hooks can be wired as those areas mature. |
| Save corrupted-save repair (`FixSave`) | (a) skip; (b) transliterate all MSVC/GCC 32/64 layout fixers; (c) mark explicit deferred. | **(c)** target save producer is native/versioned; legacy compatibility fixers are large platform/ABI-specific code not needed for native save roundtrip; documented. |
| MemoryCard card FS/hardware | (a) host POSIX directory ops in revc; (b) fake in-memory file system; (c) explicit slot/table/request state + decoded Buffer payload checks with external host hooks. | **(c)** pure deterministic state machine and checksum/format port; PS2 `sceMc*`/host directory ops remain outside; inventory probing explicit. |
| MemoryCard startup state | (a) silently assume OK; (b) invoke host path checks; (c) explicit directory/recent-file/free probe inputs with same MCSTATE outcomes. | **(c)** testable pure decision logic; host directory existence/corruption is caller-supplied. Free-space reset interplay with non-PS2 PopulateCardFlags documented as a portable simplification. |
| Corrupt-save level extraction quirk | (a) “fix” to read level at real simple-vars offset; (b) faithfully read from `work_buff+4`. | **(b)** preserves reference behavior and test asserts the quirky value (`SLOT1` name bytes) while `SaveSimpleVars` deserialize provides real level field. |
| Skeleton callback pointers/global RsGlobal | (a) integer pointer casts/global singleton; (b) event enum log only; (c) explicit `RsGlobalType` + handler ids + platform result record. | **(c)** keeps dispatch order/state without shared globals or raw function pointers; actual platform/RW calls deferred as documented inputs. |
| Events controller config coupling | (a) import/port full ControllerConfig/Frontend early; (b) hardcode controller state effects; (c) explicit key/temp states + pad button-state input and returned dispatch action lists/flags. | **(c)** faithfully maps keyboard/temp/cheat/mapPadOneToTwo and pad-handler loops without faking ControllerConfig behavior; wiring remains explicit. |
| Crossplatform host timing/FS | (a) libc calls in library; (b) hardcoded dates/paths; (c) pure conversions over decoded `Tm`/strings, host calls external. | **(c)** deterministic/testable, pure rules; host localtime/gmtime/casepath deferred. |
| Extras GPU pieces (postfx/droplets/custompipes/GL/D3D9) | (a) skip extras entirely; (b) stub render calls; (c) port all portable state/math/decisions + document/defer device calls, with constants/data extracted from GL/D3D9 files. | **(c)** captures meaningful behavior/parameters/edge cases (smooth ring, frame latching, droplet motion/fade, tweak interpolation, halo/gloss cache, blend predicates) while not faking GPU work. |
| Shader pipeline registry | (a) only one big custompipes file; (b) split portable `custompipes.vi` + `custompipes_gl.vi` + `custompipes_d3d9.vi` mirroring reVC files. | **(b)** path/basename parity and explicit separation of backend-deferred device code; shared predicates in each platform module tested. |
| Debugmenu variable storage/callback pointers | (a) host pointer addresses and callbacks; (b) generic string-only option values; (c) typed entry records with explicit scalar value fields, callback trigger log ids, string-table pool; preserve reference quirks (SetStrings type check, SetAddress assignment). | **(c)** faithful typed editing/formatting/wrap/clamp/trigger ordering in pure state; GPU font/render and input polling deferred; quirks documented and tested. |
| Debugmenu 64-bit/float display | (a) omit 64-bit/float types; (b) emulate all with F32/I32; (c) add int64/uint64 N64 bit operations/two's-complement compare, F64 storage; note Float64 display uses F32 fixed-3 formatting. | **(c)** covers registrations and behavior without huge bignum layer; precision caveat documented. |
| Frontendoption global screens & pointers | (a) keep global aScreens; (b) pointer-based callbacks/var mutation; (c) owned `FrontendMenuState` screens/entries/CFO pool, integer callback ids, owned values with has_var. | **(c)** faithful registry/cursor/insert/shift/metadata logic and testability; actual menu execution/rendering deferred. |
| Screen droplets RNG sourcing | (a) host `rand()`; (b) no RNG (deterministic zero); (c) owned seed using reVC codewarrior 32-bit LCG. | **(c)** deterministic sequence/range checks without host state; platform `unsigned long` width caveat noted. |
| Tests | (a) host file fixtures; (b) rely on existing sets only; (c) standalone suite with synthetic/decoded Buffers and explicit state. | **(c)** fully pure, exercises exact byte offsets, checksums, state transitions and edge cases; existing suites rerun unchanged. |

## 4. Verification (exact outputs)

Commands run in worktree (with `export PATH="$HOME/.cargo/bin:$PATH"`):

| Command | Result |
|---|---|
| `cargo build --release --bin hivm` | exit 0 (`Finished release profile`, pre-existing warnings only) |
| `./target/release/hivm vine-city/experiments/revc-slice/tests_parity_save_skel_extras.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless` | exit 0, **226/226 output lines ok=true** (225 individual checks + `ALL_REVC_PARITY_SAVE_SKEL_EXTRAS_TESTS ok=true`) |
| `./target/release/hivm vine-city/experiments/revc-slice/tests_parity_modules.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless` | exit 0, `ALL_REVC_PARITY_MODULE_TESTS ok=true` (73 checks/lines) |
| `./target/release/hivm vine-city/experiments/revc-slice/tests_core.vi --lib vine-city/revc --lib vine-city/librw --lib hivm/hivm --headless` | exit 0, `ALL_REVC_CORE_TESTS ok=true` |
| `python3 vine-city/experiments/revc-slice/run.py` | exit 0, **45/45 PASS**; `slice.state_hash=1848565296` matches golden; `wrote .../out/verification.json ok=True (45/45)`; runtime-modified tracked `out/` files restored via `git checkout -- vine-city/experiments/revc-slice/out` |
| Additional existing suites run (all exit 0): `tests_parity_collision_math_text`, `tests_parity_modelinfo_entities`, `tests_buffer`, `tests_script`, `tests_vehicle`, `tests_collision`, `tests_weapon`, `tests_ped`, `tests_hud`, `tests_camera` | all existing `ALL_* ok=true` markers unchanged |

Exact new-suite output:

```text
PARITY_SSE date.new_zero ok=true
PARITY_SSE date.equal ok=true
PARITY_SSE date.second_compare ok=true
PARITY_SSE date.year_priority ok=true
PARITY_SSE date.month_day_priority ok=true
PARITY_SSE date.hour_minute_priority ok=true
PARITY_SSE date.populate_wrap ok=true
PARITY_SSE date.valid_format ok=true
PARITY_SSE date.invalid_second ok=true
PARITY_SSE date.invalid_hour ok=true
PARITY_SSE gen.align4 ok=true
PARITY_SSE gen.simple_vars_size ok=true
PARITY_SSE gen.simple_vars_offsets ok=true
PARITY_SSE gen.simple_vars_roundtrip ok=true
PARITY_SSE gen.simple_vars_deserialize_short ok=true
PARITY_SSE gen.save_name_short ok=true
PARITY_SSE gen.save_name_trunc ok=true
PARITY_SSE gen.block_names ok=true
PARITY_SSE gen.top_line ok=true
PARITY_SSE gen.state_defaults ok=true
PARITY_SSE gen.radio_positions ok=true
PARITY_SSE gen.make_valid_name ok=true
PARITY_SSE gen.payload_len_and_final_off ok=true
PARITY_SSE gen.file_framing ok=true
PARITY_SSE gen.verify_valid_checksum ok=true
PARITY_SSE gen.verify_level_reference_quirk ok=true
PARITY_SSE gen.read_size_buffer ok=true
PARITY_SSE gen.verify_corrupt_data ok=true
PARITY_SSE gen.verify_corrupt_checksum ok=true
PARITY_SSE gen.verify_truncated ok=true
PARITY_SSE gen.restore_start_load_fields ok=true
PARITY_SSE gen.restore_start_load_short_fails ok=true
PARITY_SSE pcsave.defaults ok=true
PARITY_SSE pcsave.set_directory ok=true
PARITY_SSE pcsave.valid_name ok=true
PARITY_SSE pcsave.slot_header_decode ok=true
PARITY_SSE pcsave.populate_valid_slot ok=true
PARITY_SSE pcsave.check_data_valid ok=true
PARITY_SSE pcsave.populate_corrupted_slot ok=true
PARITY_SSE pcsave.check_data_invalid ok=true
PARITY_SSE pcsave.empty_marker_slot ok=true
PARITY_SSE pcsave.class_save_routine ok=true
PARITY_SSE pcsave.begin_save ok=true
PARITY_SSE pcsave.open_failure ok=true
PARITY_SSE pcsave.finish_save ok=true
PARITY_SSE pcsave.delete_slot_metadata ok=true
PARITY_SSE pcsave.date_from_systemtime ok=true
PARITY_SSE mc.defaults ok=true
PARITY_SSE mc.ascii2sjis ok=true
PARITY_SSE mc.error_keys ok=true
PARITY_SSE mc.populate_error_msg ok=true
PARITY_SSE mc.init_and_probe ok=true
PARITY_SSE mc.probe_states ok=true
PARITY_SSE mc.populate_card_flags ok=true
PARITY_SSE mc.format_card ok=true
PARITY_SSE mc.populate_slot_info ok=true
PARITY_SSE mc.check_data_valid ok=true
PARITY_SSE mc.check_data_corrupt ok=true
PARITY_SSE mc.check_data_truncated ok=true
PARITY_SSE mc.restore_start_load_fields ok=true
PARITY_SSE mc.restore_start_load_short ok=true
PARITY_SSE mc.request_save ok=true
PARITY_SSE mc.request_delete ok=true
PARITY_SSE mc.request_load ok=true
PARITY_SSE mc.complete_load ok=true
PARITY_SSE mc.complete_load_valid ok=true
PARITY_SSE mc.request_restore ok=true
PARITY_SSE mc.state_startup_no_dir_low_free ok=true
PARITY_SSE mc.state_startup_no_dir_ok ok=true
PARITY_SSE mc.state_startup_nocard ok=true
PARITY_SSE mc.state_startup_unformatted_ok ok=true
PARITY_SSE mc.state_startup_ok ok=true
PARITY_SSE skel.crossplatform_constants ok=true
PARITY_SSE skel.systemtime_new ok=true
PARITY_SSE skel.tm_to_systemtime ok=true
PARITY_SSE skel.systemtime_conversions ok=true
PARITY_SSE skel.string_helpers ok=true
PARITY_SSE skel.ps_global ok=true
PARITY_SSE skel.enum_values ok=true
PARITY_SSE skel.global_new ok=true
PARITY_SSE skel.platform_new ok=true
PARITY_SSE skel.initialize ok=true
PARITY_SSE skel.initialize_fail ok=true
PARITY_SSE skel.attach_devices ok=true
PARITY_SSE skel.preinit_cmdline ok=true
PARITY_SSE skel.input_handler_gating ok=true
PARITY_SSE skel.input_handler_unattached ok=true
PARITY_SSE skel.event_app_precedence ok=true
PARITY_SSE skel.event_select_cmdline ok=true
PARITY_SSE skel.event_preinit ok=true
PARITY_SSE skel.event_builtins ok=true
PARITY_SSE skel.event_platform_failures ok=true
PARITY_SSE skel.event_initialize_case ok=true
PARITY_SSE events.new_state ok=true
PARITY_SSE events.key_down_mapping ok=true
PARITY_SSE events.key_up_mapping ok=true
PARITY_SSE events.all_special_keys ok=true
PARITY_SSE events.vk_and_cheat_rotate ok=true
PARITY_SSE events.vk_release ok=true
PARITY_SSE events.handlers ok=true
PARITY_SSE events.map_pad_one_to_two ok=true
PARITY_SSE events.map_pad_release ok=true
PARITY_SSE events.pad_down ok=true
PARITY_SSE events.pad_down_menu ok=true
PARITY_SSE events.pad_down_map_pad2 ok=true
PARITY_SSE events.pad_up_false_loop_bug ok=true
PARITY_SSE events.pad_up_all_true ok=true
PARITY_SSE events.pad_handler_dispatch ok=true
PARITY_SSE events.attach_input_devices ok=true
PARITY_SSE fe.new_state ok=true
PARITY_SSE fe.last_menu_screen_default ok=true
PARITY_SSE fe.last_menu_screen_break ok=true
PARITY_SSE fe.screen_add ok=true
PARITY_SSE fe.screen_add_fields ok=true
PARITY_SSE fe.builtin_actions ok=true
PARITY_SSE fe.select_insert_shift ok=true
PARITY_SSE fe.dynamic_overwrite ok=true
PARITY_SSE fe.negative_cursor_append ok=true
PARITY_SSE fe.actions_constants ok=true
PARITY_SSE fe.go_back ok=true
PARITY_SSE fe.screen_capacity_guard ok=true
PARITY_SSE postfx.defaults ok=true
PARITY_SSE postfx.pow2_over ok=true
PARITY_SSE postfx.init_once ok=true
PARITY_SSE postfx.open ok=true
PARITY_SSE postfx.reopen_512 ok=true
PARITY_SSE postfx.close ok=true
PARITY_SSE postfx.smooth_first ok=true
PARITY_SSE postfx.smooth_second ok=true
PARITY_SSE postfx.smooth_full ok=true
PARITY_SSE postfx.smooth_wrap ok=true
PARITY_SSE postfx.use_blur_colours ok=true
PARITY_SSE postfx.simple_flags ok=true
PARITY_SSE postfx.off_flags ok=true
PARITY_SSE postfx.normal_flags ok=true
PARITY_SSE postfx.normal_motion_flags ok=true
PARITY_SSE postfx.mobile_flags ok=true
PARITY_SSE postfx.frame_normal_shader ok=true
PARITY_SSE postfx.frame_sniper_latch ok=true
PARITY_SSE postfx.frame_sniper_active ok=true
PARITY_SSE postfx.frame_normal_blur_motion ok=true
PARITY_SSE postfx.frame_light_scene_smooth ok=true
PARITY_SSE postfx.uniforms_normal ok=true
PARITY_SSE postfx.uniforms_mobile ok=true
PARITY_SSE drops.new_state ok=true
PARITY_SSE drops.initialise ok=true
PARITY_SSE drops.init_draw ok=true
PARITY_SSE drops.new_drop ok=true
PARITY_SSE drops.set_moving ok=true
PARITY_SSE drops.fill_screen ok=true
PARITY_SSE drops.fill_screen_deterministic ok=true
PARITY_SSE drops.clear ok=true
PARITY_SSE drops.fill_moving ok=true
PARITY_SSE drops.fill_moving_blood ok=true
PARITY_SSE drops.fill_moving_fast_z ok=true
PARITY_SSE drops.register_splash ok=true
PARITY_SSE drops.register_splash_far ok=true
PARITY_SSE drops.camera_movement ok=true
PARITY_SSE drops.camera_topdown_disables ok=true
PARITY_SSE drops.spray_rain ok=true
PARITY_SSE drops.spray_hydrant ok=true
PARITY_SSE drops.spray_hydrant_behind_skipped ok=true
PARITY_SSE drops.spray_splash ok=true
PARITY_SSE drops.spray_splash_far_mult_zero ok=true
PARITY_SSE drops.move_drop_trace_and_delta ok=true
PARITY_SSE drops.move_drop_center_push ok=true
PARITY_SSE drops.move_drop_oob_removal ok=true
PARITY_SSE drops.move_drop_inactive_removal ok=true
PARITY_SSE drops.fade_half ok=true
PARITY_SSE drops.fade_expire ok=true
PARITY_SSE drops.fade_nofades_stays ok=true
PARITY_SSE drops.process_moving_disabled_noop ok=true
PARITY_SSE pipes.defaults ok=true
PARITY_SSE pipes.interp_float_new ok=true
PARITY_SSE pipes.interp_float_read ok=true
PARITY_SSE pipes.interp_float_get_interp_cache ok=true
PARITY_SSE pipes.interp_color_new ok=true
PARITY_SSE pipes.interp_color_read ok=true
PARITY_SSE pipes.interp_color_get ok=true
PARITY_SSE pipes.interp_light_read_get ok=true
PARITY_SSE pipes.tweak_table_parse ok=true
PARITY_SSE pipes.tweak_table_apply_float ok=true
PARITY_SSE pipes.tweak_table_apply_light ok=true
PARITY_SSE pipes.register ok=true
PARITY_SSE pipes.env_map_init ok=true
PARITY_SSE pipes.gloss_cache ok=true
PARITY_SSE pipes.mat_ext_ctor_copy ok=true
PARITY_SSE pipes.mat_ext_copy_fields ok=true
PARITY_SSE pipes.init_lifecycle ok=true
PARITY_SSE pipes.destroy_flags ok=true
PARITY_SSE pipes.env_map_shutdown ok=true
PARITY_SSE pipes.create_vehicle_pipe_empty_table ok=true
PARITY_SSE pipes.shutdown ok=true
PARITY_SSE pipes.render_matfx_rule ok=true
PARITY_SSE pipes.vehicle_pipe_switch_neo ok=true
PARITY_SSE pipes.attach_decisions ok=true
PARITY_SSE pipes.gl_uniforms ok=true
PARITY_SSE pipes.gl_transparent_deferred ok=true
PARITY_SSE pipes.gl_worldrender_state ok=true
PARITY_SSE pipes.d3d9_device_constants ok=true
PARITY_SSE pipes.d3d9_worldrender_state ok=true
PARITY_SSE dbg.new_store ok=true
PARITY_SSE dbg.init ok=true
PARITY_SSE dbg.find_menu_create ok=true
PARITY_SSE dbg.toplevel_sorted_insert ok=true
PARITY_SSE dbg.add_entries ok=true
PARITY_SSE dbg.entry_fields ok=true
PARITY_SSE dbg.bool_var_helper ok=true
PARITY_SSE dbg.val_str_strings ok=true
PARITY_SSE dbg.val_str_error ok=true
PARITY_SSE dbg.process_int_inc_trigger ok=true
PARITY_SSE dbg.process_int_clamp ok=true
PARITY_SSE dbg.process_int_wrap ok=true
PARITY_SSE dbg.process_int_mouse_inc ok=true
PARITY_SSE dbg.process_uint8_overflow_clamp ok=true
PARITY_SSE dbg.process_uint8_wrap ok=true
PARITY_SSE dbg.val_str_uint8_strings ok=true
PARITY_SSE dbg.process_float_dec ok=true
PARITY_SSE dbg.process_cmd_trigger ok=true
PARITY_SSE dbg.set_strings_reference_quirk_noop ok=true
PARITY_SSE dbg.force_set_strings ok=true
PARITY_SSE dbg.set_address ok=true
PARITY_SSE dbg.scroll_selection ok=true
PARITY_SSE dbg.process_toggle ok=true
PARITY_SSE dbg.shutdown ok=true
ALL_REVC_PARITY_SAVE_SKEL_EXTRAS_TESTS ok=true
```

Existing regression markers exact:

```text
ALL_REVC_PARITY_MODULE_TESTS ok=true
ALL_REVC_CORE_TESTS ok=true
PASS slice.golden_hash :: obs=1848565296 exp=1848565296
wrote /var/home/boris/Projects/worktrees/vine-city/exp-revc-parity-save-skel-extras/vine-city/experiments/revc-slice/out/verification.json ok=True (45/45)
```

New suite coverage summary: date fields/validation/format/compare; simple-vars exact offsets/serialization/roundtrip/truncation; full synthetic PC save framing + checksum + corrupt/truncated detection + restore fields; PCSave header/slot populate/valid-corrupt-empty/class save routine/save state machine; MemoryCard defaults/SJIS/error keys/probes/flags/slot table/check-data checksum/corrupt/trunc/restore fields/save-delete-load requests/startup states; crossplatform constants/SYSTEMTIME/Tm conversion/string helpers/psGlobalType; skeleton defaults/enums/attach/preinit/event dispatch/platform failures; events keyboard down/up mappings/VK/cheat rotation/handler/pad-one-to-two mapping/pad down-up loops/dispatch/attach; frontend option registry/last screen/screen add/shift insert/builtin overrides/dynamic overwrite/negative append/capacity/GoBack; postfx defaults/pow2/open-close/smooth ring/wrap/flags/frame decisions/uniforms; droplets pool/new/move/fill/deterministic/fill-moving/blood/splash/camera movement/rain-hydrant-splash spray/trace/center push/OOB/inactive/fade; custompipes defaults/interpolated float/color/light/read/get/table parser/registry/envmap/gloss cache/ext lifecycle/init-shutdown/decisions/GL+D3D9 portable data/blend/counters; debugmenu menu path creation/sorted-insert/entries/string tables/val-str/ERROR/cmd/int32 clamp+wrap+triggers/uint8 overflow+wrap/float/cmd triggers/quirk helpers/address/scroll-selection/menu toggle/shutdown.

## 5. Files added/changed

- Added `vine-city/revc/save/{save,date,generic_game_storage,memory_card,pc_save}.vi`.
- Added `vine-city/revc/skel/{skel,crossplatform,events,skeleton}.vi`.
- Added `vine-city/revc/extras/{extras,debugmenu,frontendoption,postfx,screendroplets,custompipes,custompipes_gl,custompipes_d3d9}.vi`.
- Added `vine-city/experiments/revc-slice/tests_parity_save_skel_extras.vi`.
- Changed `vine-city/revc/revc.vi` (added `pub mod save; pub mod skel; pub mod extras;` only).
- This note copied to `/var/home/boris/Projects/vine/slop/REVC_PARITY_SAVE_SKEL_EXTRAS.md`.
