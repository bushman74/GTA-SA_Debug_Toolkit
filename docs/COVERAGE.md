# Mechanics coverage matrix

This is the live tracker for the requested "all GTA San Andreas mechanics" automation goal. `[x]` verified in the
toolkit; `[~]` partial; `[ ]` planned.

| Area | Status | Notes / next step |
|---|---|---|
| Foundation: independent in-process control, no keyboard/mouse | [x] | TCP line protocol, window-thread dispatch, Python injector, timed smoke log; re-hooks recreated game windows |
| Foundation: generic SCM opcode execution | [x] | 2,638-name opcode table; `ScriptBuilder`; smoke verified SET_CHAR_HEADING |
| Foundation: metadata-driven symbols/layouts | [x] | 47k symbols, 3,346 classes; fallback paths and env overrides |
| Player state / teleport / health / heading | [x] | Native commands verified in smoke |
| Weapons: give/select/load model | [x] | all 47 `eWeaponType` values (0..46) given and active slot/type verified (`campaign_weapons.py`, 47/47 PASS); state returns slot/type/clip/total |
| Weapons: firing | [x] | all 47 weapons fired through `FIRE_SINGLE_BULLET` (`campaign_weapon_fire.py`, 47/47 PASS, 9.4 s) with health check and no crash; projectile/throw tasks remain separate |
| Peds / skins / models | [x] | 265 real `peds.ide` models spawned/deleted, 10 special placeholder slots verified (`campaign_peds.py`, 275/275 PASS) |
| Vehicles spawn/delete/warp/enter | [x] | all 212 `vehicles.ide` models spawned/deleted (`campaign_vehicles.py`, 212/212), entered/verified/left/deleted (`campaign_vehicle_enter.py`, 212/212) |
| Vehicle colours | [x] | all 212 vehicles all `car`/`car4` variants (`campaign_all_colours.py`, 212/212 PASS) |
| Vehicle tuning variations | [x] | 77 tunable vehicles, 665 `carmods.dat` upgrades, all 17 wheel upgrades per applicable vehicle, 586 carcols pairs, stereo/hydraulics/nitro/paintjobs 0-3; 894 checks 0 failures; 4-shard and single-lane runs |
| Vehicle physics / planes / gravity | [x] | `vehicle_physics` (gravity bit, infinite mass, freeze, indestructible, zero speed); 23 plane/heli models frozen/warped/axis-checked (`campaign_planes.py`, 23/23 PASS); 162-point frozen-plane map sweep (`campaign_world_sweep.py`, 162/162 PASS) |
| Vehicle driving / traffic AI / collisions | [ ] | next: drive/steer/brake/traffic behaviour across vehicle classes |
| Pickups/objects creation | [~] | `spawn_pickup`/`delete_pickup`: all 23 pickup types created/removed (23/23 PASS); all map objects covered; pickup collection/interaction next |
| All map objects | [x] | all 14,052 IDE `objs` models covered: full lane through object 10229, tail 10230..18630 passed 5,274 + 1 skip in 86.7 s; collisionless guarded; engine-dependent rope/traincross/crane models skipped (`1373, 1382, 1385, 16329`) |
| Interiors (all entry exits + glowing trial markers) | [x] | `entry_exits` live pool 384 entries / 154 interior destinations; all 154 entered (`campaign_interiors.py`, 154/154 PASS); `interior_markers` places/refreshes batches of nearest 32 cones via `PlaceMarkerCone` |
| All gameplay animations | [x] | 21 `animgrp.dat` groups / 126 anims (`campaign_animations.py`); full IFP sweep parses `ped.ifp` + 133 IFP blocks in `anim.img`, loads 134 blocks and plays 1,871/1,871 animations 0 failures (`campaign_animations_full.py`) |
| Cutscene ANPK animations (`cuts.img`) | [ ] | planned: parse ANPK cutscene IFP blocks and play/verify separately |
| Haircuts & CJ clothes | [x] | all 258 `Clothes` + 33 `Haircuts` rows from `shopping.dat` applied via `clothes` command and stored (`campaign_clothes.py`, 258 + 33 PASS) |
| Cheats | [x] | all 92 `CCheat::m_aCheatFunctions` slots invoked and checked (`campaign_cheats.py`, 92/92 PASS) |
| Side quests / streamed scripts | [~] | 79 registered streamed scripts preloaded; 76/76 non-girlfriend scripts started/stopped (`campaign_streamed_scripts.py`); direct shop/vending/arcade interaction and girlfriend conversation script state still next |
| Interactive objects (vending/arcade/shops) | [~] | `brain_list` enumerates 62 registered `CScriptsForBrains` entries; `campaign_brains.py` spawns linked object/ped models and starts all 62 (62/62 PASS, 18.5 s): 35 object brains (vending_machine, arcade x7, slot_machine, roulette, blackj, wheelo, gymbike/bench/tread/dumb, basketb x4, pool_script, vidpok x2, food_vendor x3, gates x2, otb_script), 1 code-ped brain, 22 attractor-ped brains and 4 dealer ped brains; 10 stayed active (gymtread, vidpok x2, burg_brains, stripw, prisonr, dealer x4). Direct 2D-attractor input purchase/minigame interaction remains next |
| All story missions | [~] | 151 `main.scm` mission offsets indexed; `launch_mission` starts/terminates scripts; shared resilient run 141/151 with recovery, fresh-instance retries 9/10; **150/151 verified**, only CESAR1 still crashes raw in `ProcessCommands200To299` without story state |
| Multiplayer-related mechanics | [x] | optional external SA:COOP two-client probe (`campaign_multiplayer.py`): production `coop64.dll`, production SA-COOP injector, toolkit injected into both; 10/10 checks PASS — host/partner ready, remote ped sync, remote ped follows partner teleport, host-spawned Banshee replicates to partner (matching pos/health), weapon/state commands while paired, both alive; no SA:COOP code coupling |
| Multiplayer chat/voice/lobby/friendly-fire | [ ] | next: optional external probes without changing SA:COOP |
| Timed verification runner & crash tracking | [~] | JSONL per-stage logs, crash-file archiving before launch, up to 14 diverse lanes, per-lane failure isolation, no-idle termination, work tables; remaining matrix runner refinements |
| Own docs | [x] | README, architecture, commands, coverage, timed runner, parallel rules |
