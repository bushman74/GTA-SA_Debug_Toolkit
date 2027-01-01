# Protocol and commands

## Line protocol

TCP `127.0.0.1:56565` (env `GTA_TOOLKIT_PORT`). One command per line:

```text
command key=value key2=value2
```

Values contain no whitespace. Every response is one JSON object on one line (ending `\n`).

## Native commands (v0.1)

| Command | Arguments | Returns |
|---|---|---|
| `ping` | — | `ok,pong,version` |
| `info` | — | pid, module base, symbol/class counts, SHA-256, metadata paths, window handle |
| `resolve` | `name=<symbol>` | resolved address |
| `layout` | `class=<class> field=<field>` | absolute field offset (follows bases) |
| `state` | — | player pointer/handle/model, x/y/z, heading, health, armour, money, area, ped_state, active `weapon` (slot/type/clip/total), optional `player.vehicle` block when driving |
| `new_game` | — | starts a new game through the same menu path as `Start new game` |
| `skip_prologue` | — | terminates the auto-started intro script and clears its cutscene/camera/interior/control state (same state the game leaves after the prologue) |
| `streaming_info` | `model=<id>` | model streaming status, flags, image, sizes, TXD/animation state, request-list counts and cutscene flags (diagnostics) |
| `script` | `hex=<bytecode> [mission=1]` | `cond` plus 32 local values |
| `load_model` | `model=<id>` | requests and blocking-loads a model; returns `ok`, `model`, `status` (1 = loaded) |
| `streaming_info` | `model=<id>` | streaming status, flags, image, sizes, TXD/animation state, request-list counts and cutscene flags |
| `teleport` | `x= y= z= [area=0]` | SET_CHAR_COORDINATES (+ area fields) |
| `set_health` | `value=<int>` | SET_CHAR_HEALTH |
| `set_heading` | `degrees=<float>` | SET_CHAR_HEADING |
| `give_weapon` | `weapon=<id> [ammo=9999]` | loads weapon model, GIVE_WEAPON_TO_CHAR |
| `select_weapon` | `weapon=<id>` | loads weapon model, SET_CURRENT_CHAR_WEAPON |
| `spawn_vehicle` | `model= x= y= z= [heading=]` | CREATE_CAR (+ SET_CAR_HEADING), returns handle |
| `delete_vehicle` | `handle=<id>` | DELETE_CAR |
| `vehicle_info` | `handle=<id>` | decoded vehicle state: model, position, health, colours, components, 15 upgrade slots, nitro, physical flags, move/turn speed, mass, matrix axes, `max_passengers`, `num_passengers`, `can_lean_out`, `driver`, `passengers[8]` handles, `status`, `selected_weapon`, `last_shot`, `base_type`, `vehicle_type` |
| `vehicle_colour` | `handle= [c1= c2= c3= c4=]` | writes vehicle colour fields |
| `vehicle_physics` | `handle= [gravity=0/1] [freeze=0/1] [infinite_mass=0/1] [unfreezable=0/1] [indestructible=0/1] [zero_speed=0/1]` | controls `CPhysical` gravity/mass/freeze/damage flags and zeroes velocities for puppet physics |
| `vehicle_teleport` | `handle= x= y= z= [heading=]` | SET_CAR_COORDINATES and optional heading |
| `cheat` | `slot=<0..91>` | invokes a `CCheat::m_aCheatFunctions` effect slot |
| `clothes` | `texture= model= type=` | `CPedClothesDesc::SetTextureAndModel` + `CClothes::RebuildPlayer`; returns stored model/texture hashes |
| `load_anim_block` | `block=<name>` | finds a `CAnimBlock` and requests/loads its IFP resource from streaming |
| `play_anim` | `handle= anim= block=ped [delta=] [loop=] [time=]` | TASK_PLAY_ANIM through the script VM |
| `vehicle_mod` | `handle=<id> model=<id>` | loads linked upgrade models and calls `CVehicle::AddVehicleUpgrade` |
| `vehicle_nitro` | `handle=<id>` | `CAutomobile::NitrousControl(1)` |
| `vehicle_paintjob` | `handle=<id> value=<0..3>` | `CVehicle::SetRemap` |
| `warp_vehicle` | `handle=<id>` | WARP_CHAR_INTO_CAR |
| `warp_passenger` | `handle=<id> seat=<0..7>` | WARP_CHAR_INTO_CAR_AS_PASSENGER (default seat 0) |
| `leave_vehicle` | — | WARP_CHAR_FROM_CAR_TO_COORD beside the current player position |
| `spawn_ped` | `pedtype= model= x= y= z=` | CREATE_CHAR, returns handle |
| `delete_ped` | `handle=<id>` | DELETE_CHAR |
| `spawn_object` | `model= x= y= z=` | CREATE_OBJECT, returns handle |
| `delete_object` | `handle=<id>` | DELETE_OBJECT |
| `spawn_pickup` | `model= type= x= y= z=` | CREATE_PICKUP, returns handle |
| `delete_pickup` | `handle=<id>` | REMOVE_PICKUP |
| `entry_exits` | `[limit=N]` | live `CEntryExitManager` pool entries: index, title, entrance/marker centre, rect, spawn/area, flags |
| `enter_interior` | `index=<pool-index>` or `title=<name>` | teleports to the entry's interior spawn/area and marks the transition just-entered so the exit marker does not immediately undo it |
| `interior_markers` | `[limit=32] [scope=exterior\|interior\|all]` | places up to 32 nearest glowing yellow cone markers (`C3dMarkers::PlaceMarkerCone`) and refreshes them on a game-window timer |
| `clear_markers` | — | stops the marker timer and clears the toolkit's marker list |
| `background` | `[enabled=0/1]` | toggles/keeps the game loop running while unfocused for parallel automation |
| `active_scripts` | — | lists live `CTheScripts::pActiveScripts` chain: pointer, name, mission/streamed flags, base and PC |
| `mission_list` | — | reads `CTheScripts::MultiScriptArray` / `NumberOfMissionScripts`: mission index and main.scm offset |
| `launch_mission` | `index=<0..150>` | loads mission bytes from `main.scm` into the mission script space, calls `StartNewScript`, sets mission flags |
| `terminate_mission` | — | terminates live mission-flagged scripts and clears mission flags |
| `streamed_list` | — | lists `CTheScripts::StreamedScripts` registry: index, name, file index, size, users, loaded |
| `load_streamed_script` | `name=<name>` or `index=<id>` | requests/loads a streamed script resource into its script slot |
| `start_streamed_script` | `name=...` or `index=...` | loads if needed and starts a streamed script via `StartNewStreamedScript` |
| `stop_streamed_script` | `name=...` or `index=...` | finds the running streamed script by base address and terminates it |
| `window_pos` | `x= y= [w= h=]` | moves/resizes the game window (`SetWindowPos`) for tiled or cascaded multi-instance layouts |
| `quit` | — | acknowledges (caller terminates the process) |

## Python API

```python
import sys
sys.path.insert(0, "tools")
import gtatool as gt

pid, port = gt.launch(timeout=45)
t = gt.connect(port)
info = t.info()
t.new_game()
# wait until state()["player"] is non-null
t.teleport(2495.0, -1665.0, 13.5, area=0)
t.give_weapon(22, 100); t.select_weapon(22)
car = t.spawn_vehicle(411, 2499.0, -1665.0, 13.5, 90.0)
# after a fresh new game, clear the auto-started intro mission/cutscene state:
t.wait_freeplay()
```

### Vehicle tuning helpers

```python
h = t.spawn_vehicle(496, 2495.0, -1670.0, 14.0, 0.0)["handle"]
t.vehicle_mod(h, 1000)          # add upgrade (linked pairs loaded automatically)
t.vehicle_mod(h, 1087)          # hydraulics
t.vehicle_nitro(h)              # nitro
t.vehicle_paintjob(h, 1)        # remap/paintjob
t.script(gt.ScriptBuilder().op(0x229).i(h).i(12).i(34))  # CHANGE_CAR_COLOUR
print(t.vehicle_info(h))
```

### Generic SCM commands

`tools/opcodes.json` maps normalized command names (lowercase, `COMMAND_` prefix removed) to numeric values, e.g.
`set_char_coordinates -> 161`, `give_weapon_to_char -> 434`.

```python
b = gt.ScriptBuilder().op(0x0173).i(handle).f(45.0)   # SET_CHAR_HEADING
r = t.script(b)
# r == {"ok": true, "cond": false, "locals": [...]}
```

Arguments: `.i(int)` type 1, `.f(float)` type 6, `.s(str)` type 0x0E, `.s8(str)` type 0x09,
`.out(local_index)` type 3, `.end()` terminator. Allocate locals with `.local_out()`. Output values come back in
`locals[index]`.

## Script brains (interactive shops/mini-games/attractors)

```python
bl = t.brain_list()
# entries: {index, streamed_index, script, type, group, active, range, brain_name, ped_model, chance}
# type 0=ped streamed, 1=object streamed, 3=code ped, 5=code attractor ped
r = t.start_brain(index=10, model=1302, x=2495.0, y=-1665.0, z=13.5)  # spawn object + start object brain
r = t.start_brain(name="dealer", model=28)                            # spawn ped + start ped brain
r = t.start_brain(name="burg_brains", attractor=0)                    # start code brain on the player
print(t.active_scripts())
```

`interior_markers(index=..., where="exterior"|"spawn")` places one marker at a specific entry exit (in addition to
the nearest-N batch form). `load_ifp_file(path=..., block=...)` loads a standalone ANPK IFP (for example an extracted
`cuts.img` cutscene block) via `RwStreamOpen` + `CAnimManager::LoadAnimFile`, and `unload_last_anim_file()` calls
`RemoveLastAnimFile` after clearing ped tasks. `object_cycle(model, x, y, z)` creates and deletes an object in one
window-thread dispatch (returning `handle`/`delete_ok`), which avoids a render frame between creation and deletion.

`brain_list` reads `CTheScripts::ScriptsForBrains` (70 slots, 20-byte `script_brain_struct`) and resolves script
filenames from `StreamedScripts`. For object/type-1 brains `ped_model` is the linked object model (e.g. slot_machine
2325, arcade 2872, vending_machine 1302); for ped/type-0 brains it is the ped model. `start_brain` calls
`CScriptsForBrains::StartNewStreamedScriptBrain` after spawning/validating the entity; active scripts can be observed
via `active_scripts()` and stopped with `stop_streamed_script`.

## Nearby entity queries (used by multiplayer/free-play probes)

```python
p = t.nearby_peds(2496.0, -1665.0, 13.5, radius=12.0, limit=64)
v = t.nearby_vehicles(2500.0, -1650.5, 13.5, radius=15.0, limit=32)
# result: {"ok": true, "total": N, "entities": [{"slot","ref","model","x","y","z","health","distance","local","ptr"}]}
```

`nearby_peds` iterates the live `CPool<CPed,CCopPed>` (skipping free slots by the pool flag bit 7) and marks the local
player; `nearby_vehicles` iterates the `CPool<CVehicle,char[3136]>` slots. Both accept radius and limit. In a paired
SA:COOP session the remote player clone and synchronized vehicles appear as non-local entities on the peer.

The window-thread hook also re-detects and re-subclasses the game window if the game recreates it (for example after
an SA:COOP partner world reload), without re-hooking an unchanged window (avoiding WndProc cycles with other plugins).

## CLI

```bat
python tools\gtatool.py launch
python tools\gtatool.py info
python tools\gtatool.py state
python tools\gtatool.py cmd state
python tools\gtatool.py stop <pid>
```

## Menus, pad/keyboard overrides and script state

All original `CMenuManager` screens, the native map legend menu and the script-driven `CMenuSystem` menus are
reachable through these commands. No OS-level keyboard/mouse input is synthesized: pad/key overrides live only in the
injected process through the `CPad::UpdatePads` hook.

| Command | Arguments | Returns / purpose |
|---|---|---|
| `menu_state` | — | current `CMenuManager` state, active screen, current option/entry, key texts |
| `menu_screens` | `[text=1]` | walk the live `aScreens` table (56 screens), titles and entries with resolved GXT text |
| `menu_screen_info` | `screen=<0..55>` | one screen's title/entries/targets |
| `menu_text` | `key=<GXT key>` | resolved text via `CText::Get` (also loads mission text when active) |
| `menu_open`, `menu_close` | — | request open/close through the menu manager flags |
| `menu_input` | `[down=] [up=] [enter=] [back=] [leftright=]` | calls the real `CMenuManager::ProcessUserInput` |
| `menu_option` | `option=<index>` | selects a menu row before real input |
| `menu_show` | `screen=<0..55> [option=]` | direct screen write (when the game's own auto-transition is not required) |
| `menu_screen` | `screen=<0..55> [option=]` | `SwitchToNewScreen` transition |
| `menu_state` | — | includes `displaying_map`, `in_options`, entries and key names |
| `pad_state` | — | `CPad::GetPad(0)` Mode, DisablePlayerControls, NewState/OldState fields, keyboard state |
| `pad_set` | `ButtonCross=255 LeftShoulder2=255 ...` | persistent in-process CPad NewState override applied by the UpdatePads hook; preserves JustDown/JustUp edges |
| `pad_clear` | — | drops all pad overrides (next UpdatePads produces the release edge) |
| `key_set` / `key_clear` | `key=tab|space|enter|esc|up|down|left|right|<char>` | writes `CPad::TempKeyState` before UpdatePads so controller-config mappings (e.g. Tab -> PED_ANSWER_PHONE -> LeftShoulder1) see real keyboard actions |
| `script_global` | `index=<bit offset> [value=] [fvalue=] [text=]` | read/write `CTheScripts::ScriptSpace` global variables |
| `script_local` | `index=<n> [value=] [fvalue=] [name=<script>]` | read/write active mission or named script locals (mission array or streamed/main script locals) |
| `script_goto` | `rel=<offset> [name=<script>]` | park/redirect a mission or named script PC (supports main.scm's null base -> ScriptSpace) |
| `script_patch` | `rel=<offset> hex=<bytes> [name=<script>]` | test instrumentation of loaded script bytes (used to freeze menu blocks for inspection) |
| `script_hold` | — | parks a mission in its unused tail with a WAIT loop (keeps menu/mission alive) |
| `mission_menu` | `index=<mission> start_rel=<rel> [patch_rel=] [text=<table>]` | loads main.scm mission bytes, optional mission text, patches a WAIT loop, starts at a menu block |
| `script_menu_state` | — | live `CMenuSystem` menus: id, type, header, input, total, columns, selected/option, items, per-column data, grid_colors for MENU_TYPE_GRID |
| `script_menu_select` | `item=<index|grid cell> [id=] [accept=1]` | changes CurrentSelectedItem (and resets CurrentOptionInUse unless accept=1) |
| `script_menu_clear` | — | calls `CMenuSystem::SwitchOffMenu` for live menus |
| `anim_active` | `name=<anim> block=<ifp>` | tests whether the player's clump has an active `CAnimBlendAssociation` for the animation |
| `camera_set` | `[mode=] [front=fx fy fz] [source=sx sy sz]` | writes active `CCam` fields; returns mode and LookingLeft/Right |
| `driveby_driver` | `side=left|right` | temporary pad/camera call into `CVehicle::DoDriveByShootings` (diagnostic helper) |
| `driveby_task_step` | — | sets camera mode 55, calls `CTaskSimpleGangDriveBy::ProcessPed` for the active TASK_DRIVE_BY |
| `driveby_task_fire` | — | sets camera mode 55 and calls the active drive-by task's `FireGun`, reporting ammo before/after |
| `clothes_state` | — | reads ped model/texture hashes, fat and strength |
| `script_menu_clear` | — | closes live script menus |



New in overlooks batch 2: `weather_get` (CWeather new/old/forced/region/rain/fog/cloud), `clock_get` (CClock
months/days/hours/minutes/seconds), `player_breath [set=]` (CPlayerInfo breath gauge + CPlayerPedData.m_fSprintEnergy), `object_info handle=`
(valid/model/health/flags), and `vehicle_info` adds `horn`, `horn_pattern`, `no_horn`, `vehicle_flags`, `auto_flags`.

`hud_text` returns CHud::m_Message, m_BigMessage[7], m_HelpMessage and m_HelpMessageState (used to verify HUD help/side-mission prompts).

- `fx_spawn name= x= y= z=` — create and play-and-kill a named FX system from `models/effects.fxp` via `g_fxMan`.

- `timer_scale [set=]` — read/write `CTimer::ms_fTimeScale`; `cheat_active slot= [set=]` — read/write
  `CCheat::m_aCheatsActive[slot]`.
- `body_state` — fat/muscle stats, clothes fat/strength, motion group 54 slim/55 fat/56 buff, group-to-load and ratios;
  `body_rebuild` — call `CClothes::RebuildPlayer`.
- `pad_macro mode=tap|alt|stop [interval=] [duration=]` — frame-scheduled Cross/Cross-Circle pad pulses for time-based
  exercises without per-pulse RPC traffic.

- `radar_state`, `radar_spawn_all [x= y= z=]`, `radar_legend_all`, `radar_clear` — inspect/force all 59 radar icon
  sprites plus arrows, legend entries and menu-map legend groups.

- `gang_state` and `gang_action action=overlay_on|overlay_off|fill_zones|start_offensive|start_defensive|update|
  release_wave|elapse|set_state|active_on|active_off` — inspect and drive `CGangWars` states, timers, zone overlays.

- `radio_state`, `radio_action action=scan|load_tracks|reset_station|retune|start_radio|stop_radio|set_user_track|
  vehicle_on` — inspect `CAERadioTrackManager`/`CAEUserRadioTrackManager`, scan/load `User Tracks`, select stations.

## Four-client 4-seat car occupancy (12 concurrent game instances)

`python gta_toolkit/tools/campaign_four_seat_cars.py --offset 0 --limit 23` then `--offset 23 --limit 23`.
Launches 3 groups x 4 real SA:COOP clients (host + 3 partners) on servers 7900/7902/7904 with per-client
toolkit ports; each model is spawned by the host, warped driver + three passengers, checked on host and all
partners, cleaned up, then deleted. Use `--offset/--limit` to stay inside the 180 s shell cap; each wave covers
23 cars and takes ~110 s. Requires no stale `gta_sa.exe` / port 7900/7902/7904 listeners.

## User additions verification (12 lanes)

`python gta_toolkit/tools/parallel_batch.py --script gta_toolkit/tools/campaign_user_additions.py --base-port 60700 --timeout 145 --tasks weed_burn,rc_goblin,rc_guns,school_drive,school_fly,school_boat,school_bike,range0,range1,range2,range3,trucks`

Covers TRUTH2 weed burn (44 grassplant objects), ZERO4 RC Goblin magnet pick-up/drop (plank 2937 and bomb 1636),
RC Baron/Tiger gunfire, first lessons of driving/flying/boat/bike schools, all four Ammu-Nation shooting
ranges (pistol + live ammo consumption), and Packer/Dumper bed/platform car interaction.


## Overlooks batch 4 native additions

- `water_cannon_state` — reads `CWaterCannons::aCannons` (stride 0x3f8): each cannon's ID, point_closest,
  last_ms, used count and all active drop points/speeds (`aPoints` offset 12, `aSpeed` 396, `aPointsUsed` 780).
  Used to observe firetruck 407 and SWAT van 601 player water jets and place fires at real drops.
- `tag_state` — reads `CTagManager::ms_tagDesc`/`ms_numTags`/`ms_numTagged`: tag positions and current alpha
  for all tags (150 max). Spraycan advances alpha by 8 per shot; `find_number_tags_tagged` counts alpha > 228.
- `ped_bone_pos handle= [bone=5]` — `CPed::GetBonePosition` world position for a ped bone (5 head, 3 spine1),
  used to aim body/head shots precisely.
- `player_breath` response now includes `sprint_energy` from `CPlayerPedData::m_fSprintEnergy`.


- `pickups_list [type=] [limit=]` — reads `CPickups::aPickUps` (x64 CPickup stride 40): type, coords (1/8 fixed point),
  MI model, reference, state, money/price and per-day value for all active pickups. Used to enumerate collectibles
  (MI953 oysters, MI954 horseshoes type3, MI1253 snapshots type20, MI1273 property-for-sale type18).


### ScriptBuilder helper

- `ScriptBuilder.l(local_index)` passes a local variable as an input argument (ARG_LOCAL), e.g. passing the
  `get_player_group` output local into `set_group_member` for crew recruitment. `out(local_index)` remains the
  output-variable form; `.l()` is for reading/using a local value in a following command.
- `window_rect`: returns current game window outer rect and whether a target rect is locked.


## Standing rule (2027-01-01): undisturbed characters/vehicles
When a test needs characters (player/NPCs) to be undisturbed, make them never wanted, unkillable, never tired/hungry, etc. and make their vehicles indestructible under any circumstances before the test runs. Use `Tool.undisturbed(vehicle=...)` (all 5 ped proofs incl. melee, high health, no drowning, bulletproof vest, never-tired, clear+max-zero wanted, stamina 1000, optional all vehicle proofs/no visible damage/no tyre burst/upside-down immunity). SA has no hunger meter; high health/proofs cover all damage/starvation-like sources. Never apply this to tests whose object is damage/explosion/rollover.
