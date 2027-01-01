# GTA-SA_Debug_Toolkit

An automated debug toolkit for GTA:SA to test all possible game mechanics — helpful for major modifications or engine
reimplementations. It drives the game directly through its script VM, memory and native functions, without PowerShell
keyboard/mouse emulation, so mechanics can be exercised with timed logs and crash evidence.

The project is standalone and does not modify or depend on SA:COOP or sa_modern. The active target is sa_modern x86-64 **v0.5.0** (executable SHA-256
`0ecdc6be3952128f7128e360977aff49548f51c66819f4da8c81e81e64427433`). v0.4.0 assets and evidence are archived under
`archive_v0.4.0/` and must not be used for new mechanics work.

## Current status

- Native DLL (`gta_toolkit.dll`) injected into `gta_sa.exe` with an own Python Win32 injector, no ASI loader required.
- Loopback TCP server (`127.0.0.1:56565`, override with `GTA_TOOLKIT_PORT`) speaking a line-based JSON protocol.
- Commands execute on the game's window thread through a subclassed window message (`WM_APP+0x51`).
- Metadata-driven symbol, class-size and field-offset resolution from `gta_sa.symbols.txt` /
  `gta_sa.layouts.txt` and optional supplemental files beside `gta_sa.exe` (or via environment variables).
- Script VM bridge runs arbitrary SCM opcodes through `CRunningScript::Init` / `Process`; `ScriptBuilder` and a
  2,638-name opcode table (`tools/opcodes.json`) are included.
- Built-in commands: `ping`, `info`, `state`, `resolve`, `layout`, `new_game`, `skip_prologue`, `script`, `load_model`,
  `streaming_info`, `teleport`, `set_health`, `set_heading`, `give_weapon`, `select_weapon`, `spawn_vehicle`,
  `delete_vehicle`, `warp_vehicle`, `leave_vehicle`, `vehicle_info`, `vehicle_colour`, `vehicle_mod`, `vehicle_nitro`,
  `vehicle_paintjob`, `vehicle_physics`, `vehicle_teleport`, `cheat`, `clothes`, `play_anim`, `background`,
  `load_anim_block`, `active_scripts`, `mission_list`, `launch_mission`, `terminate_mission`, `streamed_list`, `load_streamed_script`,
  `start_streamed_script`, `stop_streamed_script`, `brain_list`, `start_brain`, `nearby_peds`, `nearby_vehicles`, `window_pos`, `spawn_ped`, `delete_ped`, `spawn_object`,
  `delete_object`, `spawn_pickup`, `delete_pickup`, `entry_exits`, `enter_interior`, `interior_markers`,
  `clear_markers`, `nearby_peds`, `nearby_vehicles`, `object_cycle`, `brain_list`, `start_brain`,
  `load_ifp_file`, `unload_last_anim_file`, `quit`.
- Multi-instance launching: each instance gets a unique `AppClassName` before resuming, background execution is kept
  alive even when unfocused, and modal startup dialogs are suppressed (`GTASA_RENDERER=d3d9`,
  `GTASA_PORT_NO_MESSAGE_BOX=1`). `tools/campaign_parallel.py` starts lanes concurrently, assigns each a different
  campaign (or deterministic `name:i/n` shard), cascades windows across the screen, and records a JSONL work table.
  A 14-lane run of distinct activities completed successfully (interiors, weapons, peds, pickups, clothes, haircuts,
  animations, cheats, world_sweep, planes, vehicle_enter, tuning, all_colours, objects). Every lane process is
  terminated as soon as it finishes or fails; idle/stale windows are forbidden (`docs/PARALLEL_RULES.md`).
- Window-thread dispatch re-detects the game window if it is recreated (for example after an SA:COOP world reload).
- Timed JSONL smoke runner (`tools/smoke_basic.py`) launches a clean game process, starts a new game without input,
  exercises direct script/API commands, records elapsed time per stage and terminates the process.
- Interior campaign (`tools/campaign_interiors.py`): all 154 interior destinations verified through live entry exits
  (154/154 PASS in 28.1 s). `tools/campaign_interior_markers.py` places the yellow upside-down marker cone for every
  one of the 154 interior destinations via `interior_markers(index=...)`, enters it and verifies the interior area:
  154/154 PASS (35.5 s standalone, 37.2 s in a parallel lane).
- Weapon campaign (`tools/campaign_weapons.py`): all 47 weapon types given and selected, with active slot, type and
  ammo verified (47/47 PASS in 11.3 s).
- Vehicle campaign (`tools/campaign_vehicles.py`): all 212 `vehicles.ide` models spawned and deleted (212/212 PASS).
- Ped campaign (`tools/campaign_peds.py`): 265 spawnable `peds.ide` models spawned and deleted, plus 10 special
  placeholder slots (290-299) verified as having no default DFF/TXD (275/275 PASS).
- Vehicle entry campaign (`tools/campaign_vehicle_enter.py`): every vehicle spawned, player warped in, vehicle model
  verified, player removed and vehicle deleted (212/212 PASS).
- Vehicle driving campaign (`tools/campaign_vehicle_drive.py`): every ground vehicle (163), all boats (10, at ocean
  coordinates) and all trailers (9) spawned, warped-in, accelerated with `SET_CAR_FORWARD_SPEED`, checked for real
  displacement and positive health, then stopped and deleted: **182/182 PASS** across four shards in 57-60 s.
  Trains: all 16 `TrainConfigs` were created on the rail network with `CREATE_MISSION_TRAIN`, moved with
  `SET_TRAIN_SPEED` and removed with `DELETE_MISSION_TRAINS` (16/16 PASS, 23.3 s; observed models 449, 537, 538, 569,
  570); all 6 train models were also spawned/entered/coloured/tuned. Planes/helicopters (23) have frozen physics/axis
  checks. A separate `campaign_vehicle_ai.py` assigns `TASK_CAR_DRIVE_TO_COORD` to every ground vehicle
  (163 models) toward a diagonal target (steering), then clears the task, brakes with speed 0 and verifies velocity
  stops: **163/163 PASS** across eight shards (45-49 s), verifying steering, braking, health and cleanup.
  `campaign_vehicle_collision.py` drives every non-RC ground vehicle (159; RC toy cars have no normal car collision)
  into a stationary Blista at speed 80 and verifies collision damage/displacement and target survival: **159/159 PASS**
  across eight shards (41-43 s), including heavy vehicles that destroy the obstacle (Rhino).
- Pickup campaign (`tools/campaign_pickups.py`): all 23 pickup types created and removed (23/23 PASS).
- Pickup interaction campaign (`tools/campaign_pickup_effects.py`): player-collectible health pickup types
  (2, 3, 4, 5, 15, 22) drop health from 40 to 100 and report collected; armour pickup raises armour; Colt45
  weapon pickup gives weapon type 24 with ammo; all 23 pickup types survive update and cleanup (31/31 PASS).
- Tuning campaign (`tools/campaign_tuning.py`): all 77 tunable vehicles exercised across every `carmods.dat` upgrade,
  their `carcols.dat` colour pairs, all 17 wheel upgrades, stereo/hydraulics/nitro and paintjobs 0-3; verified in four
  sharded parallel lanes (`tuning:0/4`..`tuning:3/4`) with 0 failures.
- Verified 4-lane and 8-lane parallel runs and a 14-lane distinct-activity run with cascaded standalone windows and a
  JSONL work table (`runtime/worktable_*.jsonl`).
- Streamed-script campaign (`tools/campaign_streamed_scripts.py`): preloads all 79 streamed scripts from
  `script.img`, then starts/observes/stops each side-quest/shop/interaction script (76/76 runnable scripts PASS;
  girlfriend scripts excluded due conversation-node engine state).
- Script-brain campaign (`tools/campaign_brains.py`): `brain_list` enumerates all 62 registered
  `CScriptsForBrains` entries (object brains for vending machines, arcade/slot/roulette/blackjack/wheel machines,
  gym equipment, basketball, pool, video poker, food vendors and gates; ped brains for dealers/hotdog sellers;
  code-ped/attractor brains). `start_brain` sets `CObject::StreamedScriptBrainToLoad` before starting an object
  brain so activation-range checks work. The campaign spawns the linked object/ped model for each entry, starts
  the brain, observes active scripts, stops active ones and deletes the entity: 62/62 PASS, **34 scripts stay
  active** (all 7 vending machines, all 7 arcade machines, slot_machine, roulette, otb_script, gates x2, gym
  equipment x4, vidpok x2, blackjack, wheel of fortune, burg_brains, stripw, prisonr, dealer x4). Direct
  key/attractor input interactions remain next.
- Mission campaigns (`tools/campaign_missions.py`, `campaign_missions_fresh.py`): enumerate 151 `main.scm` mission
  offsets, launch mission scripts from `data/script/main.scm`, check live script state and terminate them. Shared
  resilient run passed 141/151 with crash recovery; isolated fresh-instance retries passed 9 of the 10 failures and
  CESAR1 passed when the player is warped into a vehicle first (avoiding sa_modern's `CPools::GetIndex(nullptr)` in
  `STORE_CAR_CHAR_IS_IN`), so **all 151/151 mission scripts are verified**. The 21
  side-quest mission scripts (POOL2, LOWR, DSKOOL, GYMSF/LV, TRUCK, QUARRY, BOAT, BSKOOL, TAXIODD, BURGJB,
  FREIGHT, PIMP, BLOOD, KICKSTA, BCOUR, RAM_2P, BIKE_2P, CARS_2P, HELI_2P, PEDS_2P) were also run together:
  21/21 PASS in 34.0 s (`campaign_missions.py --ids ...`).
- Full gameplay animation campaign (`tools/campaign_animations_full.py`): parses `anim/ped.ifp` and all 133 IFP
  entries of `anim/anim.img`, loads 134 blocks and plays all 1,871 animations (1,871/1,871 PASS, 0 failures).
- Cutscene animation campaign (`tools/campaign_cutscene_anims.py`): extracts all 148 ANPK IFPs from `anim/cuts.img`,
  loads each via `RwStreamOpen` + `CAnimManager::LoadAnimFile`, plays all 974 actor animations through
  `TASK_PLAY_ANIM`, detects non-monotonic/single-frame clips and plays them non-looped, then clears ped tasks and
  calls `RemoveLastAnimFile`. 974/974 animations PASS across two parallel shards (449 + 525).
- Weapon firing campaign (`tools/campaign_weapon_fire.py`): all 47 weapons given, selected, verified and fired through
  `FIRE_SINGLE_BULLET` (47/47 PASS).
- Object campaign (`tools/campaign_objects.py`): all 14,045 IDE `objs` models covered. Fast `object_cycle` spawns and
  deletes an object in one game-thread dispatch; six parallel shards covered 14,045 models in ~165 s (14,019 pass,
  19 roadsign models tested separately 19/19 PASS, 4 engine-dependent rope/traincross/crane models skipped, 3
  collisionless models skipped).
- Optional SA:COOP multiplayer probe (`tools/campaign_multiplayer.py`): launches an external SA:COOP host and partner
  installation via arguments/environment, injects the toolkit into both games without linking or modifying SA:COOP,
  and verifies shared-world remote ped replication, partner teleport follow, vehicle replication, friendly-fire-off
  damage protection and toolkit actions while paired (11/11 checks PASS with the production `coop64.dll`). `tools/campaign_multiplayer4.py` extends the
  same external setup to the server's maximum of four clients (host + three partners): all four clients each see at
  least three remote players, the host-spawned vehicle replicates, toolkit actions work, and all processes exit
  cleanly (9/9 checks PASS). Connected multiplayer probes never exceed four clients on one server.
- Additional mechanics campaigns: `campaign_pickup_effects.py` (actual health/armour/weapon pickup collection,
  31/31 PASS), `campaign_vehicle_drive.py` (163 ground vehicles driven), `campaign_planes.py` (freeze gravity/mass/coordinates, warp into all 23 planes/heli,
  verify axes and stability), `campaign_world_sweep.py` (frozen plane across a 162-point map grid), `campaign_clothes.py` (all 258 clothing and
  33 haircut items via `CPedClothesDesc::SetTextureAndModel` + `CClothes::RebuildPlayer`), `campaign_animations.py`
  (all 21 `animgrp.dat` groups / 126 animations), `campaign_cheats.py` (all 92 cheat effect slots).

## Quick start

Requirements: sa_modern x86-64 v0.5.0 game folder (workspace active installation `test_game_x64_v050`), plus metadata files beside `gta_sa.exe`:
`gta_sa.symbols.txt`, `gta_sa.layouts.txt` and optional supplemental symbols (for example `gta_toolkit_symbols.txt`).
The toolkit defaults to the active v0.5.0 installation `test_game_x64_v050`; override the game, sa.ini and metadata with `GTA_TOOLKIT_GAME_DIR`, `GTA_TOOLKIT_SA_INI`, `GTA_TOOLKIT_LAYOUT` and `GTA_TOOLKIT_EXTRA_SYMBOLS`. The v0.4.0 directory and downloads are archived under `archive_v0.4.0/`; do not point active runs there.

Build and run from this directory:

```bat
set GTA_TOOLKIT_CXX=<path-to-x86_64-w64-mingw32-clang++.exe>
set GTA_TOOLKIT_GAME_DIR=<path-to-game-folder>
set GTA_TOOLKIT_SA_INI=<path-to-sa.ini>
python build.py
python tools\smoke_basic.py
python tools\gtatool.py info
python tools\gtatool.py state
```

The timed runners back up the configured `sa.ini`, temporarily set windowed 800x600 with device dialog and intro
skipped, and restore the file in a `finally` block. The multiplayer probe is optional and expects paths through
`GTA_TOOLKIT_COOP_HOST_DIR`, `GTA_TOOLKIT_COOP_PARTNER_DIR`, `GTA_TOOLKIT_COOP_INJECTOR` and `GTA_TOOLKIT_COOP_DLL`,
or the matching `--host-dir`, `--partner-dir`, `--injector`, `--coop-dll` arguments.

## Documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — injection, window-thread dispatch, metadata resolution, script VM bridge, planned modules and limitations.
- [`docs/COMMANDS.md`](docs/COMMANDS.md) — protocol and Python API reference.
- [`docs/COVERAGE.md`](docs/COVERAGE.md) — requested mechanics coverage matrix and next milestones.
- [`docs/TIMED_RUNNER.md`](docs/TIMED_RUNNER.md) — timed/crash-logged verification model.
- [`docs/REGRESSION_SYNTHESIS.md`](docs/REGRESSION_SYNTHESIS.md) — mandatory live-failure-to-regression-test protocol, layout/ABI invariants and the 01:27 vehicle-entry ABI incident.

- [`docs/PARALLEL_RULES.md`](docs/PARALLEL_RULES.md) — mandatory no-idle-instance and diverse-activity rules.

## Latest verified mechanics (2026-12-31)

- **Menus/input**: `menu_state`, `menu_screens`, `menu_screen_info`, `menu_text`, `menu_open/close/show/screen/option/input`,
  `script_menu_state/select/clear`, `script_global/local/goto/patch/hold`, `mission_menu`, `start_main_script`,
  `pad_state/set/clear` (persistent `CPad::UpdatePads` override preserving JustDown/JustUp edges), `key_set/key_clear`
  (in-process `TempKeyState` mapping, e.g. Tab -> button 4).
- **Native menu campaigns**: `campaign_original_menus.py` (front-end/pause/options/display/map legend/quit flow),
  `campaign_barber.py` (HAIRCHO preview + paid haircut), `campaign_carmod.py` (LS garage colour grid/nitro purchase),
  `campaign_script_menus.py` **14/14 PASS** parallel (clothes/tattoo/ammo/food shops, GYM1_D/E/F/G, IE09, phone,
  mission menus TORENO1/DESERT5/PIMP/BLOOD/BCOUR81/82/80 with infinite WAIT/GOTO hold), `campaign_gf_phone.py`
  **6/6 PASS** (real MOB_GF girlfriend call ring, Tab answer, phone_in/phone_talk, answered bit).
- **Drive-by**: `campaign_driveby.py` verifies driver left/right (`DrivebyL_L/R`, ammo, target damage, Tec-9 no crash) and
  passenger lean-out (`Gang_DrivebyRHS_Fwd`, `TASK_DRIVE_BY`, FireGun ammo and **target health 100 -> 78**).
- **SA:COOP optional external probes** (test-only `coop64_test.dll`): `campaign_coop_menus.py` **11/11 PASS** (connect
  menu/tabs/open games, Players gift, anims, skins, chat) and `campaign_coop_voice.py` **23/23 PASS** with host+partner
  in the shared host world (host peer 0, partner peer 1): Players menus, voice-strip targets/applied volumes, real
  money and pistol gifts confirmed on both sides, real chat both ways, skin model replication and emote playback.
- **Vehicle cameras**: `campaign_vehicle_cameras.py` **212/212 PASS** across 12 concurrent lanes — real `V` view cycling
  in every vehicle model, including Rhino, Hunter, Hydra, Firetruck, RC vehicles and fixed-camera trains.
- **Overlooks batch 2 (12 parallel lanes)**: `campaign_overlooks.py` verifies all 23 weather IDs + release, all
  24 clock hours, Combine 532 pedestrian kills, drowning damage (breath exhausted), Banshee into ocean, horn H key,
  siren/taxi lights, RC Bandit drive+explosion, breakable woodenbox 1224, arrest in vehicle, rollover damage, and
  50 garages (14 opened); cloud/rain/fog values from `weather_get`; taxi side-mission trigger still unverified.
- **All vehicle explosion/rollover batch (12 parallel lanes)**: `campaign_vehicle_explosions.py` — 212/212 rolled,
  203/212 exploded; 6 trains + 3 BMX are engine non-explodable; 99.9 s, no stale processes.
- **Overlooks batch 3 verified**: `campaign_overlooks3.py` — fire extinguisher extinguished a real script fire (2/2),
  intro cutscene skipped with real Space key (2/2), FAT=1000 + 12 FDBURG purchases triggered EAT_Vomit_P (3/3), all
  4 FD* restaurants opened FOODCHO, 50 garages re-enumerated with 14 opened (partial).
- **Weapon modes**: `campaign_weapon_modes.py` — high-skill dual-wield (pistol clip 34 used 2; Uzi used 4; Tec-9 used 2),
  flamethrower sustained 1.5 s hold fired 39 rounds with `IS_CHAR_SHOOTING`, knife ducking task damaged ped 100->78,
  train 537 created/moved, sniper/rocket/homing confirmed to require aiming state; aimed heat-seeking rocket hit 3/4 cars
  and aimed flamethrower damaged a ped 100->25.3 (`campaign_weapon_aim.py`).
- **Side-mission starts**: `campaign_side_missions.py` — after clearing stale `$0664=0` (skip_prologue artifact), real
  `ShockButtonR` starts Taxi, Paramedic, Firefighter, Vigilante (4 police cars + Hunter), Pimping and Burglary, verified
  by HUD big/message and start globals; train-button probes only toggled cinematic camera.
- **Trailers/tow/forklift (12 lanes)**: `parallel_batch.py` ran `campaign_vehicle_attach.py`; 10 trailer pairs attached and
  pulled (7 full pass), towtruck pulled a Banshee 11 m via script attach (real hoist pickup pending), forklift forks
  moved 0->592->0 (object lift not observed).
- **Mandatory parallel dispatcher**: `tools/parallel_batch.py` launches the absolute minimum of 12 distinct campaign
  tasks concurrently over distinct ports (cap 12), prepares/restores `sa.ini`, enforces cleanup and writes a work table;
  fewer than 12 lanes are refused unless an explicit `--allow-single --reason` covers inherently exclusive work.
- **Vehicle controls (12 lanes)**: `campaign_vehicle_controls.py` — hydraulics bounce verified on 5 lowriders (0->504),
  packer ramp up movement, towtruck script-attach pull 11.73 m, forklift forks move (object knocked, not lifted); dock
  crane/real tow hoist pickup/headshot remain gaps; follow-up aim-solve batch verified sniper 34 (modes 7/53/30) and rocket 35 aimed hits.
- **Cranes (12 lanes)**: `campaign_crane_control.py` — dock magnet crane (hook 3053) raise/lower and real car pickup verified;
  Doherty tower crane (hook 3054 wrecking ball) raise/lower verified; control modes 1949/1950/1951 toggle 1/2/0.
- **Custom radio**: `campaign_radio_custom.py` scans `User Tracks` and verifies RS_MP3 user-track playback state.
- **Gang wars/map areas**: `campaign_gang_wars.py` verifies all offensive/defensive stages and 53 gang-area overlays
  on minimap/menu map.
- **Map icons**: `campaign_map_icons.py` forces all 59 radar sprite icons onto minimap and menu-map legend using
  new `radar_*` commands.
- **Gym/body/cheats**: `campaign_gym_equipment.py` verifies all 4 gym menus and stat gain for dumbbells/bench/bike
  (treadmill partial); `campaign_cheat_specifics.py` verifies slow/speed time scale, body slim/fat/buff stages via
  `body_state`, Tank/Hydra/Caddy spawns, weather cheats; FLYINGCARS slot 48 has no function (flag controllable).
- **FX systems (12 lanes)**: `campaign_fx_effects.py` spawned+played all 82 named effects from `effects.fxp` via native
  `fx_spawn` (26.2 s, 82/82 OK).
- **Cheat effects (12 lanes)**: `campaign_cheat_effects.py` invokes all 92 cheat slots and records health/armour/money/
  weapon/weather/vision/time changes; GOODBYECRUELWORLD self-kill is expected; all 82 actual `effects.fxp` FX systems
  were separately spawned/played by `campaign_fx_effects.py` (header count 109 is not the system count).
- **Passengers (12 lanes)**: `campaign_passengers.py` — all 212 vehicle models spawned; 167 passenger-capable models
  accept the player in seat 0 and all valid seats (bus/coach/train seat 0), 45 no-seat models skipped; native
  `warp_passenger`, `vehicle_info.max_passengers/num_passengers/can_lean_out/driver/passengers`.
- **Passenger drive-by (3x12-lane waves)**: `campaign_passenger_driveby.py` — 212 models; 45 no seats; 21 blocked by
  `CanPedLeanOut`; 146 allowed models x SMG drive-by weapons 28/29/32 = 438/438 ammo-consuming shots, 0 failures.
- **SA:COOP F4/radio/passenger crash**: `campaign_coop_voice.py` **27/27 PASS** after SA:COOP `7f0f618`/`1b20066`
  fixed x64 Damage/BikeTyres offsets overwriting `pPassengers` and passenger radio notice; F4 menu on foot, red HUD
  error in vehicle, partner radio blocked notice, host driver station 6->7 sync all pass.
- **New scope pending (2026-12-31 late)**: four concurrent instances occupying large 4-seat cars; special trucks
  (rising rear platform, trampoline trick truck); RC shooting and RC pick/drop-object missions; weed plantation burn
  mission; driving/flying/boat/bike schools; shooting ranges; all cars flat tires; actual player spray can/extinguisher
  suffocation. Tracked in `mechanics.json` and `docs/ROADMAP.md`.
- **Adaptive workflow**: bounded seconds timeouts (<=120 s), unique ports per instance, no cross-lane process kills on
  retry, no OS keyboard/mouse emulation, restore `sa.ini`/`coop.ini`, leave no stale processes; see
  `docs/WORKFLOW.md`, `docs/TIMED_RUNNER.md`, `docs/COVERAGE.md`.

- **User additions (12 lanes)**: `campaign_user_additions.py` — TRUTH2 weed burn 44/44 grassplants, ZERO4 RC Goblin magnet plank/bomb pick/carry/drop, RC Baron/Tiger gunfire, first lessons of driving/flying/boat/bike schools, all four Ammu-Nation shooting ranges live firing, Packer platform lift + Dumper bed car movement (12/12 PASS in 58.1 s).

- **Overlooks batch 4 (12 lanes, 49.3 s, 12/12 PASS)**: `campaign_overlooks4.py` — firetruck 407 and SWAT van 601
  player water cannons observed via native `water_cannon_state` and extinguishing script fires (`IS_SCRIPT_FIRE_EXTINGUISHED`
  false->true); spraycan tag painting to completion (alpha 0->248/255, `find_number_tags_tagged` 0->1); headshot at
  `BONE_HEAD` kills 1000-health ped while `BONE_SPINE1` body shots only deal 27.5; BMX wheelie/stoppie opcodes; native
  `sprint_energy` drain/recovery; flying-cars cheat (slot 48) actual lift/tilt. New natives: `water_cannon_state`,
  `tag_state`, `ped_bone_pos`, `player_breath.sprint_energy`.

- **SA:COOP side mission + marker teleport (two clients)**: `campaign_coop_missions.py --mode side` verifies host Taxi
  invitation, partner accepts/joins (`side_leading`, `side_leader`, seated in host taxi 420); `--mode marker` verifies
  `MissionWaitText` + teleport hint, host Y answer and host moved 0.9 m from partner; both alive. Exposed and fixed
  SA:COOP `adcbafe`: wanted-star CRGBA passed by address and x64 ScriptSearchLightArray stride/pointer (helicopter sync crash).

- **Collectibles and property purchase (12 lanes, 12/12 PASS)**: `campaign_collectibles_properties.py` + native
  `pickups_list` — 3 oysters (stat 243), 3 horseshoes (stat 241), 2 camera snapshots (stat 231, type20 50->49) and
  4 property-for-sale purchases ($10k/$30k/$120k money deducted, marker removed).

- **Homie camera + knife stealth (12 lanes each, 12/12 PASS each)**: `campaign_homie_camera.py` recruits 1-3 Grove
  members and verifies Tab -> homie holds camera -> Tab photo -> camera returns (extra crew in camera local7);
  `campaign_stealth_knife.py` verifies crouch C + right-mouse lock + KILL_Partial ready + Circle stealth kill
  1000->0. New Python helper `ScriptBuilder.l(local)` passes local values as inputs.

- **Mixed mechanics**: `campaign_mechanics_mix.py` 12/12 PASS (78.3 s): arcade/pool/slot/OTB prompts, casino tables, gym master missions, prostitute spawn observation, natural upside-down burn (model 411, 8 s), forklift fork control, towtruck spawn/enter; `start_streamed_script locals=...` added.

## HARD RULES — user direction 2027-01-01 (persistent, supersedes looser habits)

- **Strict 12-way diversity; NO single-area fixation / NO single-instance default.** Every game batch MUST run through `tools/parallel_batch.py` with **12 concurrent instances and 12 distinct mechanics/areas** (not 12 parameter variants, not several lanes on one partial). Never work one job/one instance while other areas are testable. If one area needs another attempt, run it as **one lane** of a fresh 12-way batch with 11 unrelated areas; if overlap is truly unavoidable, log the reason. Single-instance launch is forbidden unless the field is genuinely single-client/monotonous and no other area can run in parallel, with an explicit logged reason.
- **Script/code-driven synthesis — never guess or brute-force.** GTA SA/GTA scripts and sa_modern code state every gate, flag and requirement explicitly. Read the script/src/disassembly to find exact flags, opcodes, state and branch conditions. Do NOT brute-force input timing, moving-NPC fights or geometry cycles. Synthesize the required precondition/outcome via game-native script/VM/opcode/state operations (e.g. `SET_CHAR_HEALTH 0` to defeat a moving trainer, `GIVE_MELEE_ATTACK_TO_CHAR` / `melee_state`, `CREATE_PROTECTION_PICKUP` 0x4A6 for asset revenue, `$0664=0` + pickup to launch BUYPRO1 mission 134, `attach_trailer_to_cab` 0x893 for tow link), then verify the game's own downstream logic, flags, rewards, UI or save flow. Reserve input simulation for simple fixed UI/vehicle interactions only. Document source location, synthesized precondition/opcode and observed game result in evidence.
- **Document this rule everywhere it touches.** Active goal, root and toolkit AGENTS.md/CLAUDE.md, WORKFLOW.md, PARALLEL_RULES.md, ROADMAP.md, README.md, TIMED_RUNNER.md, PROGRESS.md and each batch plan/log must repeat this rule.

## LITERAL VISIBLE 12-WINDOW RULE — user clarification 2027-01-01 (persistent, HARD)

The user must literally see 12 concurrent, visibly separate game windows during every multi-area batch, and the chat must show work across 12 distinct areas (never one repeated task). `parallel_batch.py` now (a) REQUIRES 12 lanes and rejects duplicate top-level task-area prefixes unless `--allow-same-area --reason` documents a genuinely monotonous field with no other testable area, and (b) assigns `GTA_TOOLKIT_WINDOW_SLOT=0..11`; `gtatool.launch` tiles each window in a 4x3 grid via `window_pos`. Every batch plan must list 12 distinct areas/prefixes; no single-area cycles, no serial repeated attempts on one mechanic. If one area needs follow-up it is one lane among 11 unrelated areas.

## NON-OVERLAPPING SYMMETRIC WINDOW GRID + STALE-GOAL PRUNING — user direction 2027-01-01 (HARD)

- **Windows never overlap.** Every parallel batch uses a symmetric 4x3 grid inside the Windows work area: equal-size windows, 2 px gaps, positioned row-by-row/column-by-column; the native toolkit persists the target rect and re-applies it if the game resets its window size. Rare bigger-window exceptions only when a scene must be read visually; normal navigation/log study uses logs/tool state. Verify tiled rects with `window_rect` and note `tiled_windows`.
- **No stale tasks in the goal.** Keep the active goal objective pruned to only genuinely unfinished items after every batch/closure. Remove verified/closed items immediately (move completed partials to covered and update goal text/counts), so completed work cannot cause loops. Iterative: audit current mechanics.json, update goal via create_goal replace_existing when needed, and never re-list closed checks as active tasks.


## Standing rule (2027-01-01): undisturbed characters/vehicles
When a test needs characters (player/NPCs) to be undisturbed, make them never wanted, unkillable, never tired/hungry, etc. and make their vehicles indestructible under any circumstances before the test runs. Use `Tool.undisturbed(vehicle=...)` (all 5 ped proofs incl. melee, high health, no drowning, bulletproof vest, never-tired, clear+max-zero wanted, stamina 1000, optional all vehicle proofs/no visible damage/no tyre burst/upside-down immunity). SA has no hunger meter; high health/proofs cover all damage/starvation-like sources. Never apply this to tests whose object is damage/explosion/rollover.
