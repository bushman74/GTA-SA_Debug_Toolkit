# Architecture

## Components

```text
gta_toolkit/
  native/gta_toolkit.cpp      injected DLL: metadata loader, script bridge, window-thread dispatcher, TCP server
  tools/gtatool.py            Python client, Win32 injector/launcher, ScriptBuilder and high-level API
  tools/opcodes.json          generated GTA SA script opcode names -> numbers (2,638 entries)
  tools/gen_opcodes.py        regenerate opcodes.json from sa_modern commands.h
  tools/smoke_basic.py        timed JSONL smoke test / first verification stage
  build.py                    compile DLL with llvm-mingw
  docs/                       architecture, commands, coverage matrix, runner docs
  runtime/                    generated smoke logs and crash artifacts
```

The project is independent of SA:COOP and sa_modern repositories. It only reads the game's metadata files
(`gta_sa.symbols.txt`, optional supplemental PDB symbols, `gta_sa.layouts.txt`) and uses the installed game's executable
and data.

## Injection and control path

1. `tools/gtatool.py` creates `gta_sa.exe` suspended with `CreateProcessW`, injects `gta_toolkit.dll` via
   `VirtualAllocEx` + `WriteProcessMemory` + `CreateRemoteThread(LoadLibraryW)`, then resumes the game.
2. The DLL's init thread resolves metadata and finds the game's top-level window of the current process.
3. It subclasses the window (`GWLP_WNDPROC`) and creates a loopback-only TCP server.
4. A client sends one command line; the server thread queues it, posts `WM_APP+0x51` to the game window, and waits.
5. `ToolkitWndProc` handles that message on the game's own thread, runs the command, and returns the JSON response.
   The server thread writes it back over TCP. No keyboard or mouse events are synthesized.
6. On timeout or missing window, the client receives `{"ok":false,"error":"..."}`.

This means commands can call game methods, script VM handlers and game globals safely in the game's main thread, while
the TCP server stays asynchronous from the client's perspective.

## Metadata resolution

- `gta_sa.symbols.txt` next to `gta_sa.exe` (base/header parsed; SHA-256 recorded).
- Optional supplemental symbols are merged from, in order: `GTA_TOOLKIT_EXTRA_SYMBOLS`, `gta_toolkit_symbols.txt`,
  `gta_sa.symbols.extra.txt`, `coop/symbols/<sha>.txt`, and the DLL directory.
- Layouts: `GTA_TOOLKIT_LAYOUT`, `gta_sa.layouts.txt`, `gta_toolkit_layouts.txt`, `coop/layouts/<sha>.txt`, or DLL dir.
  Layout records are `class<TAB>Name<TAB>size`, `field<TAB>Class<TAB>member<TAB>offset`,
  `base<TAB>Derived<TAB>Base<TAB>offset`.
- Symbols are relocated `module_base + (address - header_base)`; no hardcoded offsets are used for the implemented
  commands.

## Script VM bridge

`RunScriptBytes` allocates a 16-byte aligned `CRunningScript` buffer sized from the layout (`272` bytes for v0.4.0 and v0.5.0),
calls `CRunningScript::Init`, sets `ScriptName`, `BaseAddressOfThisScript`/`PCPointer`, calls
`CRunningScript::Process` once with the command followed by a synthetic `WAIT 0`, saves/restores `ScriptParams`, and
returns condition flag plus the first 32 local variables.

This exposes every supported SCM command (2,638 typed names in `opcodes.json`) without reimplementing game logic.
`ScriptBuilder` encodes arguments in the same type/length format as the original script compiler (int32, float,
string, short string, local output variable). The high-level native commands (`teleport`, `spawn_vehicle`, etc.) are
implemented on top of this bridge and blocking `CStreaming::RequestModel`/`LoadAllRequestedModels` for model loads.

## Planned direct/memory modules

For mechanics not expressible through SCM commands (physics freeze for planes, direct interior marker geometry,
clothes/haircut data inspection, memory-level vehicle tuning, multiplayer state probes), the DLL will add named
modules using the same metadata resolver and game-thread dispatcher. They will expose direct JSON commands and
Python helpers, never keyboard/mouse input.

## Limitations of v0.1

- Requires metadata files beside the executable or via environment variables; `coop/` fallbacks are read if present.
- Targets sa_modern x64 v0.5.0 by default (`test_game_x64_v050`); v0.4.0 assets are archived under `archive_v0.4.0/` for history only. Legacy 32-bit binding is planned (fixed 1.0 US offsets/layout can be added as a target).
- Script commands are synchronous; some commands queue tasks that finish on later frames, so the runner provides state
  polling and timed logging rather than blocking for gameplay effects.
- No screenshot/video capture yet; no direct physics/marker modules yet.


## Recreated window handling

Every request calls `EnsureGameWindowHook()` before posting `WM_APP+0x51`. If the game window handle changed (for
example CGame::ShutDownForRestart during an SA:COOP world reload), the toolkit re-finds the largest visible game-class
window belonging to its own PID and subclasses it. An unchanged handle is never re-hooked, so third-party subclasses
(SA:COOP's WndProc) keep a clean chain. The Python probe reconnects its line socket if a request timed out during the
brief window recreation.


## Fast object cycle and ANPK cutscene loading

`object_cycle` runs both `CREATE_OBJECT` and `DELETE_OBJECT` inside one `WM_APP+0x51` game-thread dispatch, clearing
the roadsign-text flag between them; no render frame occurs while the temporary map object exists.

`load_ifp_file` opens a file with `RwStreamOpen`, calls `CAnimManager::LoadAnimFile(stream, true, nullptr)` and closes
the stream; `unload_last_anim_file` calls `CAnimManager::RemoveLastAnimFile` after `CLEAR_CHAR_TASKS` on the test ped,
keeping the temporary cutscene block within the fixed 180-block animation array.


## Object script brain activation

Before calling `StartNewStreamedScriptBrain` for an object brain, `start_brain` writes the brain index into
`CObject::StreamedScriptBrainToLoad`. Object scripts use `IS_OBJECT_WITHIN_BRAIN_ACTIVATION_RANGE`, which reads that
field; without it the range lookup uses -1 and most interactive scripts terminate immediately instead of staying
active. With the field set, 34 of 62 registered brains remain running after start (vending machines, arcade machines,
casino tables/slots, gym equipment, video poker, gates, dealers, etc.).
