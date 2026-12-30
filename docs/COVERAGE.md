# Mechanics coverage matrix

This is the live tracker for the requested "all GTA San Andreas mechanics" automation goal. `[x]` verified in the
toolkit; `[~]` partial; `[ ]` planned.

| Area | Status | Notes / next step |
|---|---|---|
| Foundation: independent in-process control, no keyboard/mouse | [x] | TCP line protocol, window-thread dispatch, Python injector, timed smoke log |
| Foundation: generic SCM opcode execution | [x] | 2,638-name opcode table; `ScriptBuilder`; smoke verified SET_CHAR_HEADING |
| Foundation: metadata-driven symbols/layouts | [x] | 47k symbols, 3,346 classes; fallback paths and env overrides |
| Player state / teleport / health / heading | [x] | Native commands verified in smoke |
| Weapons: give/select/load model | [x] | all 47 `eWeaponType` values (0..46) given, selected and active type verified (`campaign_weapons.py`, 47/47 PASS); all 47 also fired through `FIRE_SINGLE_BULLET` (`campaign_weapon_fire.py`, 47/47 PASS, 9.4 s); state returns slot/type/clip/total. |
| Peds / skins / models | [x] | `spawn_ped`, `delete_ped`; all 265 spawnable `peds.ide` models spawned/deleted in `tools/campaign_peds.py`; special slots 290-299 verified as placeholders with no default DFF/TXD (275/275 PASS, 10 placeholders, 16.8 s). Custom future skin/model slots still next |
| Vehicles spawn/delete/warp | [x] | all 212 `vehicles.ide` models spawned/deleted (`campaign_vehicles.py`, 212/212) and spawned/warped/verified/left/deleted (`campaign_vehicle_enter.py`, 212/212); colours, handling and tuning next |
| Pickups/objects | [~] | `spawn_pickup`/`delete_pickup`: all 23 pickup types created/removed (23/23 PASS); `spawn_object`/`delete_object` exist; all map objects and pickup interactions next |
| Interiors (all entry exits + glowing upside-down triangle markers) | [x] | `entry_exits` reads live pool (384 entries; 154 interior destinations); `enter_interior` verified over **all 154 interior entries** in `tools/campaign_interiors.py` (154/154 PASS, 28.1 s, 0 failures); `interior_markers` places/refreshes nearest 32 yellow cones via `PlaceMarkerCone` (marker batches tested). Multi-cluster marker sweep / screenshots optional polish |
| All animations | [x] | all 21 `animgrp.dat` groups / 126 animations played via `TASK_PLAY_ANIM`; full IFP sweep parses `ped.ifp` + all 133 IFP blocks in `anim.img`, loads 134 blocks and plays 1,871/1,871 animations (0 failures, `campaign_animations_full.py`). Cutscene ANPK IFPs in `cuts.img` handled separately |
| All ped skins/models | [x] | enumerates `peds.ide`; 265 real models spawned/deleted, 10 special placeholder slots verified; clothes/haircuts on CJ also verified |
| All vehicles | [x] | enumerates `vehicles.ide` (212 models), spawns/deletes, warps in/out, tunes, tests all colours; drive/traffic AI next |
| All tuning variations | [x] | 77 tunable vehicles: every `carmods.dat` upgrade (665 entries), all 17 wheel upgrades per vehicle, all `carcols.dat` pairs (586), stereo, hydraulics, nitro, paintjobs 0-3; `vehicle_info` verifies upgrade slots/colours; 4-shard and single-lane runs 77/77 vehicles / 894 checks, 0 failures. All-vehicle colours (incl. car4) separately tested in `campaign_all_colours.py` (212/212 vehicles) |
| Side quests | [ ] | enumerate mission scripts/side jobs, start via mission script runner, timed logs |
| Interactive objects (vending/arcade/etc.) | [ ] | map objects/models/scripts, trigger/verify effects |
| All missions | [ ] | script index discovery, start via mission script; tracked runs |
| Haircuts & CJ clothes | [ ] | barber/clothes data + direct apply/inspect |
| Planes / gravity / axis probes | [x] | `vehicle_physics` clears gravity, sets infinite mass/fixed freeze/indestructible, zeroes velocity; all 23 plane/heli models spawned, frozen, warped, checked stable + orthonormal axes and rotated (`campaign_planes.py`, 23/23 PASS) |
| Multiplayer-related mechanics | [ ] | integrate optional SA:COOP launch/state probes without coupling repos |
| Timed verification runner & crash tracking | [~] | JSONL smoke and campaign runners with elapsed per stage; `campaign_parallel.py` up to 4 lanes with JSONL work table; full matrix runner next |
| Own docs | [x] | README, architecture, commands, coverage, timed runner |
| World / streaming sweep | [x] | frozen plane teleported over a 162-point map grid (two altitudes) with state/health verification (`campaign_world_sweep.py`, 162/162 PASS) |
| All map objects | [x] | all 14,052 IDE `objs` models attempted via sharded/full runs (`campaign_objects.py`): full lane covered up to object 10229, resumed tail 10230..18630 passed 5,274 + 1 skip in 86.7 s; collisionless models guarded, road-sign flag cleared to avoid `RenderRoadsignAtomic`; rope/linked-dummy engine-dependent models skipped (`traincross1` 1373, `MagnoCrane_03` 1382, `TwrCrane_M_02` 1385, `quarry_cranearm` 16329) |
| Clothes & haircuts | [x] | all 258 `Clothes` and 33 `Haircuts` rows from `shopping.dat` applied via `clothes` command and verified stored (`campaign_clothes.py`) |
| Cheats | [x] | all 92 `CCheat::m_aCheatFunctions` slots invoked and checked (`campaign_cheats.py`, 92/92 PASS) |
| Missions / side quests | [~] | 151 mission offsets indexed; `launch_mission` loads/starts/terminates scripts. Shared resilient run: 141/151 passed, 10 crashed without prerequisites; isolated fresh-instance retry (`campaign_missions_fresh.py`) passed 9 of those 10 (SWEET6, BCESAR4, SYND4, TORENO1, CASINO3, CASINO9, DOC2, RIOT1, GYMLS): **150/151 missions verified**, only CESAR1 still crashes raw (`ProcessCommands200To299`, missing story/script state). 79 streamed scripts registered/preloaded, 76/76 non-girlfriend scripts started/stopped (`campaign_streamed_scripts.py`); gf_date/gf_meeting/gf_sex excluded for conversation-node isolation. |
| Interactive objects (vending/arcade/shops) | [~] | streamed scripts include `vending_machine`, `arcade`, `slot_machine`, `vidpok`, `barber`, `clothes`, `pool_script`, `roulette`, `blackj`, etc.; all loaded and started/stopped successfully in streamed-script campaign; direct object/attractor interaction next |
