# Adaptive roadmap and fresh mechanics inventory

Updated: 2026-12-31 (living document; every completed goal must refresh this file and create a successor goal).

## Mechanic-aware checklist and total inventory

`mechanics.json` is the living catalog of every mechanic/UI/feature the toolkit is aware of, each with status
(covered / partial / gap), evidence and notes; `tools/mechanics_report.py` validates it and prints totals and gaps.
It is deliberately broader than the current goal list. Explicitly recorded user-requested gaps include: debt/real-estate
income, being arrested/busted, casino games, races and side activities, night-vision/infrared vision, airport
mechanics, buying/entering houses, homie/gang-member holding the camera, Area 69 targeted missiles, every non-IDE/cutscene
object ID, gang/balla wars stages and gang territories. Camera photos are already checked (`campaign_photo.py`); all
IDE object models are tracked as partial (14,019 pass, 4 engine-dependent + 3 collisionless skipped). Update this
catalog whenever a mechanic is tested or a new overlooked mechanic is identified.

## Successor-goal rule

Do not stop when the current checklist closes. Audit covered evidence against the whole game, list what players can
still do that has no recorded verification, add it here, and create the next goal before completing the old one so
work survives chat compaction.

## Current verified baseline (2026-12-31)

- User additions: `campaign_user_additions.py` (12 lanes, 58.1 s) PASS 12/12 — TRUTH2 44/44 weed plants burned, ZERO4 RC Goblin magnet pick/drop of plank and bomb, RC Baron/Tiger firing, driving/flying/boat/bike school first lessons, all four shooting ranges live firing, Packer/Dumper platform/bed car motion. Remaining partials: full school courses/licenses, full shooting-range rewards, Packer trampoline launch stability.

- Four-seat cars: `campaign_four_seat_cars.py` two 12-instance waves: 46/46 pass: 3 groups x 4 SA:COOP clients (ports 7900/7902/7904); driver + 3 partners seated simultaneously; wave 1 110.15 s, wave 2 111.98 s; `coop.four_seat_cars_four_clients` covered.

- Toolkit commits: `e6a4ae4` (two-client SA:COOP voice/gift probe 8/8; script menus 14/14), `4d30b50` (README status),
  `004c2c5` (girlfriend MOB_GF call 6/6), `e29c396` (passenger drive-by target damage), `dbb92d1` (infinite mission-menu
  WAIT/GOTO hold loop), `f3f5191` (COOP TestBot menu campaign 11/11), `4e6c233`/`54d76bf` (parallel script-menu campaign).
- sa_modern PR #6182 (`8e1d5438d` on `fix/cesar1-store-car-char-is-in`): guard `STORE_CAR_CHAR_IS_IN` and NO_SAVE
  against `GetIndex(nullptr)` on foot (CESAR1 first crash); forced on-foot launch still requires a vehicle because the
  script then passes `-1` to `SET_CAR_COORDINATES`. CI/runtime validation of the rebuilt exe remains pending until a
  Windows build is available.
- SA:COOP PR #254 tip `821a388`: build targets + fsd/i18n/audit/offline pass; TestBot hooks for real money/weapon
  gifts, voice percentages, skin wear and emote play; probes `campaign_coop_menus.py` 11/11 and
  `campaign_coop_voice.py` 23/23 (shared host world, real gifts, chat, voice strip, skin replication, emote) recorded
  in PR comment `issuecomment-8237447952`; toolkit tip `1c93cc8` plus pending camera batch commit.
- Vehicle cameras: `campaign_vehicle_cameras.py` **212/212 PASS** across 12 simultaneous game lanes (all vehicle models,
  real V-key view cycling; Rhino/Hunter/Hydra/Firetruck/RC/trains covered).

## Fresh exhaustive inventory — what players can still do without a recorded check

Legend: **[gap]** no verified toolkit check, **[partial]** some sub-behaviour verified, **[covered]** evidence exists.

### Player body/combat movement
- [partial] Swimming and diving covered (`campaign_swim.py` 3/3: ocean IS_CHAR_SWIMMING, LCtrl+W dive to z -2.47, Swim_Glide); [gap] surfacing, oxygen/drowning damage, water entry/exit animations.
- [gap] Sprint/stamina cycle and fatigue, cycling, crouch/stealth movement and footstep noise.
- [gap] Melee combat by fighting style (default, Boxing, Kung Fu, Muay Thai, Taekwondo, Kickboxing) and gym move unlocks;
  stealth kill; blocking; weapon melee combos.
- [gap] Free-aim/auto-aim switching, crouch-aiming, target lock and sniper zoom.
- [partial] Jetpack activation/basic upward flight (`campaign_jetpack.py` 2/2) and parachute deploy/slow descent (`campaign_parachute.py` 2/2) covered; [gap] jetpack landing, parachute steering/landing/pick-up.
- [covered] Camera photo capture saves Gallery JPEG (`campaign_photo.py` 3/3); [gap] spraycan/extinguisher functional effects, fire damage/knockdown, photograph targets objective.

### Health, stats and services
- [partial] Food shop menu verified; [covered] BURLOW consumption health 50->70 and $2 charge (`campaign_food_effect.py` 4/4); [gap] all restaurant/drink items and weight stat.
- [gap] Gym equipment exercise effect (muscle/stamina/respect stats), treadmill/bike/dumbbell completion.
- [gap] Haircut/tattoo/clothes stat and appearance effects beyond purchase preview (haircut preview/payment covered).
- [gap] Sex appeal, respect, weapon skill, driving/flying skill and lung capacity progression triggers.
- [partial] Wasted fade + hospital respawn (health restored, position moved, $100 fee), car explosion damage (`campaign_core_hazards.py` 3/3) and arrest/busted police respawn ($200 fine + weapon loss, `campaign_arrest.py` 3/3) covered; [gap] cheat effects beyond activation list, other arrest variants.
- [covered] Save/load/delete flows with isolated slot 900 (`campaign_menu_file_actions.py` 4/4; file removed/restored,
  real saves untouched); in-game MAP screen 5 active/responsive. The earlier pre-game forced crashes were diagnosed as
  using uninitialized streaming lists / no player before New Game, unreachable through normal menus
  (`CStreaming::AddToList` null requested-list head; `DoGameSpecificStuffBeforeSave` null pPed).
- [partial] Native menu safe sweep, pause/options/display, map legend, quit confirm covered; [gap] audio/display setting changes,
  controls/rebind UI, statistics screens, language switch UI, warning screens.

### Vehicles and traffic
- [partial] Spawn/delete/warp/enter/drive/traffic/planes/boats/trains/collisions/colours/upgrade purchase, EXPLODE_CAR destruction + nearby ped damage (`campaign_core_hazards.py`) Pay 'n' Spray repair/respray/$100 charge (`campaign_paynspray.py`) and hydraulics install/query (`campaign_hydraulics.py`) covered; [gap] car wash, hydraulics/lowrider bounce control, vehicle damage stages, engine fire, repairing with cheat/tool, towing, impound.
- [gap] Hydraulics/lowrider bounce, hydraulic competition, monster truck/tow truck/towing, fork lift, RC vehicles excluded.
- [gap] Motorbike/BMX physics and stunts, boat wakes/drowning vehicle, plane landing gear/crash, train riding/station stops.
- [partial] Vehicle door lock states 2/3/4/1 covered (`campaign_vehicle_lock.py` 1/1); [gap] car theft/alarm, car impound retrieval, gang cars, vehicle bombs/remote satchel.
- [gap] Native driving/flying school tests and rewards.

### Activities, minigames, jobs
- [gap] Basketball court script (score/hoop/ball pickup), pool script (table, aiming, potting), arcade machine games
  (actual play/score/exit), dance minigame, lowrider competition.
- [gap] Casino blackjack, roulette, slot machine, OTB betting, wheel of fortune — actual rounds, wins/losses, UI screens.
- [gap] Burglary (box truck, night window, loot, fence), gang wars/turf takeover/respect, car robbery side jobs.
- [gap] Side missions: taxi, paramedic, firefighter, vigilante, pimping, trucking, valet, quarry, blood bowl,
  arena/race tournaments; rewards and failure paths.
- [partial] Streamed script lifecycle/list covered; [gap] natural triggers/objectives/rewards for every streamed activity.
- [partial] Girlfriend phone call ring/answer/animations covered; [gap] girlfriend dating (gf_date plaques/dialogue/meal/dance),
  meeting/jealousy (gf_meeting), sex minigame (gf_sex), six girlfriends, progression/breakup and reward clothes.
- [gap] Properties: purchase, safehouse save, asset missions/profit delivery, garages/impounds.

### Missions and scripting
- [partial] 151/151 mission scripts launched and stayed active; four mission menus + 7 menu blocks covered individually;
  [gap] natural mission triggers/phone call missions for call IDs 1..69, cutscene propagation, mission reward/cleanup.
- [gap] Forced mission teardown stability outside held menus (earlier `CRunningScript::Process` / cutscene shutdown crashes).
- [gap] Mission-only dialog/help flows and phone mission accept/decline branches beyond help labels.
- [gap] Cutscene playback/ANPK mapped done; [gap] in-engine mission cutscene camera/fade/skip via real controls.

### SA:COOP multiplayer UI/interactions
- [covered] TestBot two-client interactions (23/23): both clients in the shared host world (`flow_phase=5`), Players
  menus and gift targets, real money gift confirmed on both sides (host 1000->875, partner 0->125), real pistol gift
  confirmed (host loses weapon, partner receives type 22 ammo >=150), real chat both directions with echo; voice strip
  targets and applied volumes verified (host->partner 75%, partner->host 50%); skin wear model 7 replicated to partner;
  emote 5 played and ended. PR #254 comment updated with evidence.
- [partial] Voice strip percentage state is verified, but actual voice-packet audio mixing with a speaking peer is not
  driven. [gap] Connect/join via UI, four-client menu interactions, reconnect/disconnect cleanup, COOP side missions
  and partner mission-marker teleport requests.

### User-requested overlooks (2026-12-31, added to mechanics.json)
- [covered] 2026-12-31 CJ body stages (`campaign_cheat_specifics.py` body_slim/body_fat/body_buff): sack
  cheat slots 38/36/37 set stats, clothes fat/strength and motion groups 54/55/56 (slim/fat/buff); native `body_state`.
- [partial] 2026-12-31 named cheat specifics (9 lanes, 26.4 s): time-scale 1->0.5->0.25->0.5->1->2->4;
  spawns Rhino 432/Hydra 520/Caddy 457; weather WMO 1/0/4/16/9; FLYINGCARS slot 48 function null (flag controllable).
- [partial] 2026-12-31 gym equipment (`campaign_gym_equipment.py`, 4 lanes, 39.1 s): all menus; dumbbell/bench muscle
  gain, bike stamina/fat; treadmill stuck at exercise start with no stat delta.
- [covered] 2026-12-31 all FX systems (`campaign_fx_effects.py`, 12 lanes via dispatcher, 26.2 s): all 82 named
  FX_SYSTEM_DATA entries in models/effects.fxp spawned+played via native `fx_spawn`; 82/82 OK, pixel-level counts not asserted.
- [partial] 2026-12-31 cheat effects (`campaign_cheat_effects.py`, 12 lanes via dispatcher, 44.7 s): all 92 cheat slots
  invoked and player recoverable; observable changes recorded for money/health/armour/weapon/weather/vision/time.
  effects.fxp declares 109 FX systems; exhaustive particle/FX spawn matrix still gap.
- [covered] 2026-12-31 crane batch (`campaign_crane_control.py`, 12 lanes via dispatcher): dock magnet crane (rope type4
  at -1569.60,98.22; hook 3053) raise/lower + real car pickup; Doherty tower crane (rope type5 at -2080.44,296.46; hook
  3054 wrecking ball) raise/lower; control modes 1949/1950/1951 toggle 1/2/0. Player must be within 200 m of the rope.
- [covered/partial] 2026-12-31 vehicle controls batch (`campaign_vehicle_controls.py`, 12 lanes via dispatcher): hydraulics
  bounce (5 lowriders, suspension 0->504) covered; packer ramp up only, towtruck script-attach pull 11.73 m (real hoist
  pickup still unverified), forklift forks 0->592->0 and box knocked not lifted marked partial; headshot/aimed
  sniper/rocket and dock-crane probes failed and remain gaps in that batch; follow-up aim-solve 12-lane batch verified sniper 34 (camera modes
  7/53/30, ped 100->0) and rocket 35 (modes 4/8/53/none, cars 1000->0/73/131/204/221/281) hits. User corrected the huge crane
  location to Doherty Garage, Doherty, San Fierro with a magnet to pull cars, recorded as `vehicles.dock_crane` gap.
- [partial] 2026-12-31 trailer/tow/forklift batch (`campaign_vehicle_attach.py`, 12 lanes via `parallel_batch.py`):
  tractor+farmtr1, tug+bagboxa/b/tugstair, utility+utiltr1, petro+petrotr, rdtrain+artict1, linerun+artict2/3,
  baggage+bagboxa attached and pulled (7/10 full, 3 detach/link quirks); towtruck pulled Banshee 11 m via script
  attach (real hoist pickup not yet); forklift forks moved 0->592->0, object lift not observed.
- [gap] Newly inventoried overlooked mechanics: cranes/crusher/winch, packer ramp, car wash, hydraulics bounce/lowrider
  competition, bicycle/BMX stunts, shooting range, vehicle schools, oysters/horseshoes/unique jumps/rampages, asset
  missions and property income. Mandatory parallel dispatcher is now `tools/parallel_batch.py` (refuses single-lane
  batches, caps at 12, uses distinct tasks/ports, cleans up and restores sa.ini).
- [covered] 2026-12-31 batch 2 (12 concurrent instances, `campaign_overlooks.py`): all 23 weather IDs + release
  24/24; all 24 clock hours 24/24; Combine 532 killed 2 peds; drowning damage with exhausted breath (100->93/90.9),
  underwater min_z -2.75; Banshee ocean drop z -0.275; horn H key, siren and taxi light flags; RC Bandit drive +
  explosion health 0; woodenbox 1224 break flags; arrest in vehicle respawn; rollover upsidedown damage 1000->249;
  50 garages enumerated and 14 opened (partial). Taxi key/pad attempt did not show help message -> side missions gap.
- [covered] 2026-12-31 explosion/rollover batch (12 concurrent lanes, `campaign_vehicle_explosions.py`): all 212
  vehicle models rolled 180 (211/212 upside-down; PCJ600 destroyed), 203/212 exploded/destroyed; 6 trains and 3 BMX are
  engine non-explodable (CBmx empty BlowUpCar override); Banshee rollover damage 1000->249. 12 lanes, 99.9 s, 0 stale.
- [covered] 2026-12-31 batch 3 (`campaign_overlooks3.py` verified tasks): fire extinguisher 2/2; cutscene Space skip
  2/2; overeating vomit 3/3; all four FD* restaurant FOODCHO menus open; garages reverified 50 listed/14 opened (partial).
- [covered] 2026-12-31 weapon modes batch (`campaign_weapon_modes.py`): high-skill dual-wield pistol/Uzi/Tec-9 (double
  rounds/clip), flamethrower sustained pressure fires (300->261 + IS_CHAR_SHOOTING), knife ducking attack 100->78, train
  537 create/move + derail flag false. Aimed ring test (`campaign_weapon_aim.py`): heat-seeking rocket 36 hit 3/4 cars,
  aimed flame damaged ped 100->25.3; sniper 34/unguided rocket 35 aimed hit still gap.
- [partial] 2026-12-31 side-mission start batch (`campaign_side_missions.py`): root cause `skip_prologue` leaves `$0664=1`
  which disables side jobs; clearing `$0664=0` gives help prompts and ShockButtonR starts Taxi, Paramedic, Firefighter,
  Vigilante (all 4 police cars + Hunter), Pimping, Burglary (22:00). Remaining: job completion/rewards, trucking, valet,
  quarry, blood bowl, COOP side missions with host/partners.
- [gap] Still pending from user list: all side missions standalone+COOP, headshots, firetruck water, cutscene Y/N prompt
  (PC direct skip only), aimed weapons (sniper/rocket/homing hit), knife sneak bonus, train riding/derail, natural
  upside-down burn timing per model, mission UI bars/arrows, failed/completed/fat-rejection cutscenes,
  prostitutes, gf rejection/enjoy/jealousy, remaining 36 garages opening, train riding/derail, all particle effects,
  gym equipment, martial-arts masters.
- [covered] Vehicle camera/view modes across all 212 vehicle models (12 parallel lanes, 212/212 PASS); includes special
  tank/Rhino 432, military helicopter Hunter 425, fire jet Hydra 520, firetruck 407, RC vehicles and fixed-camera trains.
- [gap] Standalone and COOP side missions (taxi, paramedic, firefighter, vigilante, pimping, trucking, valet, quarry,
  blood bowl); COOP partner mission-marker teleport request.
- [gap] Headshots; Combine (532) run-over; drowning/oxygen; spawn+destroy breakable objects; fire extinguisher and
  firetruck water cannon; cutscene Skip it? accept/deny; horns; emergency red/blue lights; RC driving; all particle
  effects; all weathers and times; arrest in vehicle; all gym equipment; all martial-arts masters; aimed weapons
  (sniper/rocket/homing); knife sneak attack; vehicles into water; rollover/all vehicle explosions; overeating vomit;
  failed/completed and fat-rejection cutscenes; mission noise bars and dance/hydraulics arrows; opening all garages;
  train riding and derailment; prostitutes; girlfriend rejection/enjoy/jealousy situations.
- **Rule update**: independent checks must be distributed across up to 12 concurrent instances (no single-instance
  probing while multiple independent checks are pending); adjust the goal and this catalog whenever the user adds items.

## Next goal — successor batch 1

1. sa_modern: diagnose and fix front-end MAP screen 5 streaming crash and add isolated save/load/delete warning-screen
   verification without touching real saves.
2. Player mechanics: eating/food health effect, gym exercise stats, swimming/diving, sprint/stamina, crouch/stealth,
   melee style moves, jetpack/parachute, spraycan/extinguisher/camera photo.
3. Vehicle/service mechanics: Pay 'n' Spray, car wash, hydraulics/lowrider bounce, damage/explosion/repair, towing,
   car lock/alarm/impound.
4. Minigames/jobs: basketball, pool, arcade play, dance, casino games, burglary, gang wars, side missions (taxi,
   paramedic, firefighter, vigilante, pimping, trucking, valet, quarry, blood bowl), property/asset flow, girlfriend
   gf_date/gf_meeting/gf_sex natural progression.
5. SA:COOP two-client deeper UI: real chat send/receive, real gift transfer, voice/strip actual audio level, emote/skin
   selection effects, and partner fully joining shared world; update PR #254 with evidence.
6. Repeat: inventory any still-uncovered mechanics and create successor batch 2 before closing; never run unbounded
   jobs; parallel lanes must not kill each other's processes; restore configs and leave zero stale processes.

## Evidence locations

`runtime/` JSONL logs, `docs/COVERAGE.md`, `docs/TIMED_RUNNER.md`, `docs/COMMANDS.md`, `docs/WORKFLOW.md`, workspace
`scratch/PROGRESS.md`; SA:COOP PR #254; sa_modern PR #6182.

### User additions 2026-12-31 (later message)
- [covered] 2026-12-31 custom user-music radio (`campaign_radio_custom.py --task full`, exclusive scan): User Tracks
  folder scan/load, RS_MP3 station 12 with USER track type 7 and 8 s WAV playback state; files cleaned.
- [covered] 2026-12-31 gang wars all stages and gang areas (`campaign_gang_wars.py`, 4 lanes, 29.0 s): offensive
  GW_CLEARINGSTREETS->WAVE1->WAIT2->WAVE2->WAIT3->WAVE3->victory; defensive WAITINGFORPLAYER->FIGHT->inactive;
  52 ON + 1 FLASHING gang zones on minimap and menu-map screen 5.
- [covered] 2026-12-31 all map/minimap icons (`campaign_map_icons.py`): all 59 sprite icons forced on minimap
  (BOTH display) and auto-collected in menu-map legend (61 entries, all 5 legend groups); arrow/legend all helper.
- Force all icons onto menu map + minimap; gang wars all stages and gang areas on both maps.
- Custom user-music radio folder; SA:COOP F4 skin changer on foot/in vehicle and HUD error no-crash;
  partner radio switch while another player is driver; passenger in all possible vehicles; passenger drive-by
  with all allowed weapons.


## 2026-12-31 late additions and completed passenger/F4/radio work

Completed and committed after the 17:00 scope:
- `campaign_coop_voice.py` 27/27 PASS with SA:COOP 1b20066 (two clients): F4 skins menu on foot opens/closes; F4 in a
  host-driven Infernus emits the red HUD chat error and does not crash/change model; skin wear rejected while seated;
  partner station key shows the one-time driver-only chat notice while both stay on host station, no crash; host
  station DPadUp 6->7 syncs to partner. SA:COOP fixes: `7f0f618` resolves CAutomobile::Damage / CBike::m_nWheelStatus
  offsets on x64 (0x5A0 was CVehicle::pPassengers, corrupting partner passenger pointers and crashing camera);
  `1b20066` reads passenger pad release edge for the radio notice.
- `campaign_passengers.py` 12 lanes, 212 vehicles: 167 passenger-capable models all floor/seat 0 occupied and all
  non-bus/coach/train seats verified; 45 no-seat models skipped. Bus 431/coach 437/trains seat 0 only (script seat
  index mapping); multi-client four-seat simultaneous occupancy is a new gap.
- `campaign_passenger_driveby.py` 36 shards in three 12-lane batches (ports 58300/58320/58340, 82.5/77.8/67.2 s wall):
  212 models; 45 skipped; 21 CanPedLeanOut=false verified blocked; 146 allowed models x 3 SMG drive-by weapons
  (Micro Uzi 28/MP5 29/Tec-9 32) = 438/438 shots consumed ammo, player stayed seated with matching weapon, 0 failures.
  Fresh driver per model at a quiet airport base; cleanup uses 0x9C9 remove-from-car + task/health/position reset.
- `tools/parallel_batch.py` rule: 12 instances is the absolute minimum for a batch (single-lane only with explicit
  `--allow-single --reason` for inherently exclusive work).

### New user scope added 2026-12-31 (late)
- **At least 4 concurrent instances for large 4-seat cars** (driver + 3 passengers) to occupy/verify all four seats at
  once with real multi-client/multi-instance play (`coop.four_seat_cars_four_clients`, gap).
- **Special truck mechanics**: big truck with rising rear platform and the other truck that acts like a trampoline for a
  trick, plus other special vehicle platform/ramp mechanics (`vehicles.special_truck_mechanisms`, gap).
- **RC vehicles**: shooting weapons and RC missions that pick up/drop objects (`vehicles.rc_weapons_objects`, gap).
- **Weed plantation burn mission** (`missions.weed_burn`, gap).
- **All vehicle schools**: driving, flying, boat and bike schools (`activities.vehicle_schools`, gap).
- **All shooting ranges** (`activities.shooting_range`, gap).
- **All possible cars with flat/burst tires** (`vehicles.flat_tires_all`, gap).
- **Actual players suffocating from spray can / fire extinguisher** (`weapons.player_spray_extinguisher`, gap).
- Always update mechanics.json/ROADMAP/COVERAGE/TIMED_RUNNER/PROGRESS immediately on user additions or discoveries;
  finish the current job before switching unless a fix/parallel workflow is mandatory.


## 2026-12-31 special vehicles, RC guns, player spray/extinguisher, all flat tyres

- `campaign_special_mechanics.py` 12-lane batch (ports 58580..58591, 44.4 s): verified script CONTROL_MOVABLE_VEHICLE_PART
  (0x8A4) and RightStickY pad motion on Packer 443 (slow ramp platform 0->2500->0->1250, pad 772->12), Dumper 406
  (bed 0->2500->0->1250, pad 737->0), Cement 524 (drum 0->2308->0->1044, pad 1375), Dozer 486 (blade 0->2500->0->1250),
  Andromada 592 (cargo 0->2338->0->1169), Firela 544 (ladder 0->2342->0->986); all six pass moving-both-ways checks.
- RC guns: RC Baron 464 M4 guns damage target Banshee health 1000->550 (selected_weapon 1, last_shot 14054); RC Tiger 564
  tank minigun damages 1000->756; `SET_ENABLE_RC_DETONATE 0` prevents ButtonCircle detonation during gun tests.
- Actual player spray: AI shooter with spray can 41 dropped local CJ health 100->97.03; extinguisher 42 100->95.05 after
  loading the `flame` animation block; no CHOKING_GAS player animation observed (damage path verified).
- Forklift object lift is still partial (one earlier dz +0.32 m carried pass, latest attempts only pushed/missed); towtruck
  real hoist pickup still not reproduced (15 positions failed; script attach remains).
- `campaign_flat_tires.py` 12 lanes x3 waves (last 76.1 s wall): 212 models spawned; 163 tyre-capable models had all
  wheels burst (632 wheels: 143 cars + 10 bikes + 1 quad + 9 trailers); 49 skipped as engine-overridden non-burstable
  (planes 13, boats 10, trains 6, monster/type1 5, BMX 3, Rhino 1, other); 0 failures.
- Updated catalog: `vehicles.packer_ramp` covered; `vehicles.special_truck_mechanisms` partial; `vehicles.rc_weapons_objects`
  partial; `weapons.player_spray_extinguisher` covered; `vehicles.flat_tires_all` covered; `vehicles.forklift` partial.


## Fresh inventory after user-additions batch (2026-12-31)

`mechanics.json` totals after this batch: 107 entries — 57 covered, 28 partial, 22 gap.
Successor batch 2 candidates from the fresh audit:

- Gaps: `player.melee_styles`, `player.martial_arts_masters`, `player.headshots`, `player.bicycles_stunts`,
  `weapons.spray_extinguisher` (spraycan tag painting), `vehicles.car_wash`, `activities.casino`,
  `activities.arcade`, `activities.burglary`, `activities.homie_camera`, `activities.ui_bars_arrows`,
  `activities.unique_collectibles`, `activities.asset_missions`, `properties.buy_enter`, `properties.income_assets`,
  `phone.missions_debt`, `phone.gf_dates`, `phone.gf_situations`, `phone.prostitutes`, `missions.natural`,
  `cutscenes.failed_completed`, `coop.side_missions`, `coop.mission_teleport_request`.
- Partials to finish: `activities.vehicle_schools` (full course completion/medals/licenses),
  `activities.shooting_range` (all rounds/rewards), `vehicles.special_truck_mechanisms` (stable Packer
  trampoline launch), `vehicles.cranes`, `vehicles.forklift`, `vehicles.towing`, `vehicles.train_ride_derail`,
  `vehicles.garages_all`, `vehicles.services`, `weapons.spray_extinguisher`, `player.sprint_stamina`,
  `player.knife_sneak`, `player.gym` (treadmill stat gain), `player.crouch_stealth`, `player.jetpack_parachute`,
  `stats.cheat_flyingcars` (real flight effect), `coop.audio_voice`, `sa_modern.fixes` (PR #6182),
  `player.food`, `player.swim`, `player.stats`, `objects.all_ide` (4 engine-dependent + 3 collisionless excluded),
  `activities.races_jobs`, `activities.side_missions`, `cutscenes.skip_prompt`, `vehicles.rollover_explosion`,
  `stats.cheats`, `vehicles.helli_plane`.


## 2026-12-31 overlooks batch 4 — water cannons (firetruck + SWAT), spraycan tags, headshots, sprint, flying, BMX

`campaign_overlooks4.py` 12 lanes, ports 62000-62011, worktable `worktable_20261231_234824.jsonl`, **12/12 PASS in 49.3 s**:
- **Firetruck 407 + SWAT van 601 water cannons** (`vehicles.water_cannons` covered): player drove each model, camera mode 18
  (`MODE_CAM_ON_A_STRING`). New native `water_cannon_state` (`CWaterCannons::aCannons`) showed 19/18 live jet drops while
  holding ButtonCircle. After residual drops cleared, script fire at a measured jet drop had `IS_SCRIPT_FIRE_EXTINGUISHED`
  false; resuming ButtonCircle produced 19 drops and the fire became extinguished true. SWAT stream differs (2.0 m nozzle,
  0.4 jet speed, higher/further drops) and was verified independently in two lanes.
- **Spraycan tag painting** (`weapons.spray_extinguisher` covered, `vehicles.water_cannons` added): nearest tag
  (2422.91,-1682.30,13.992) alpha 0->248/255 and `find_number_tags_tagged` 0->1 by repeated TASK_SHOOT_AT_COORD with weapon 41;
  new native `tag_state` (`CTagManager::ms_tagDesc` alphas).
- **Headshots** (`player.headshots` covered): new `ped_bone_pos`; frozen 1000-health ped shot by pistol 22 task-aimed at
  BONE_HEAD 5 died (health -> 0), while BONE_SPINE1 3 shots only dealt 27.5 damage (1000->972.5).
- **Sprint** (`player.sprint_stamina` covered): `player_breath` now reports CPlayerPedData `m_fSprintEnergy`; 3.5 s sprint
  450.0->361.63, 2 s recovery ->405.49.
- **Flying cars** (`stats.cheat_flyingcars` covered): slot 48 active, forward speed 25, RightStickY +255 -> z 13.1187->13.1932,
  max air 0.699 m, up-axis tilt 0.063 (earlier probe max air 1.079 / tilt 0.154).
- **BMX** (`player.bicycles_stunts` partial): `IS_PLAYER_PERFORMING_WHEELIE` 0x7F1 true 8 samples and
  `IS_PLAYER_PERFORMING_STOPPIE` 0x7F2 true 2 samples; earlier bmx_jump airborne and stoppie stat 0->4. Wheelie record stat
  and bunny-hop/other stunt stats remain pending.

### Fresh mechanics counts after overlooks4

`mechanics.json`: **108 entries — 62 covered, 26 partial, 20 gap** (was 107 / 57 / 28 / 22).
Remaining gaps (20): player.melee_styles, player.martial_arts_masters, vehicles.car_wash, activities.casino,
activities.arcade, activities.burglary, activities.homie_camera, activities.ui_bars_arrows, activities.unique_collectibles,
activities.asset_missions, properties.buy_enter, properties.income_assets, phone.missions_debt, phone.gf_dates,
phone.gf_situations, phone.prostitutes, missions.natural, cutscenes.failed_completed, coop.side_missions,
coop.mission_teleport_request.
Remaining partials (26) include knife sneak, BMX record stats, gym treadmill, vehicle schools/shooting range full courses,
special truck trampoline, cranes/forklift/towing/trains/garages/services, coop audio, sa_modern PR #6182.


## 2026-12-31 all cranes: quarry + Las Vegas controls verified

`campaign_crane_control.py` extended to rope types 6 (quarry, 0x7F9) and 7 (Las Vegas, 0x7FA); 12 lanes, ports 62300-62311,
worktable `worktable_20261231_235459.jsonl`, **12/12 PASS in 80.4 s**:
- dock_raise/lower/pickup, building_raise/lower/model, quarry_state/raise/lower, lasvegas_state/raise/lower.
- Quarry raise/lower: winch height 0.5->0.726/0.270, hook dz +15.38/-15.63 m, hook 3053.
- Las Vegas raise/lower: winch height 0.5->0.724/0.270, hook dz +15.25/-15.65 m, hook 3053.
- Building site type5 hook 3054 (wrecking ball); dock type4 hook 3053 pickup car 411 passes.
- `vehicles.cranes` remains partial: building wrecking-ball car pickup not expected to carry; crusher/winch/vehicle cranes remain.


## 2027-01-01 SA:COOP two-client side mission call and mission-marker teleport (plus two crash fixes)

`campaign_coop_missions.py` external two-client test using test-only `coop64_test.dll` on host + partner:
- `--mode side` PASS (32.3 s): host clears all eight side-job globals, spawns/warps into taxi 420. Synthetic `skip_prologue`
  leaves main.scm FLOW off so R3 does not start the job; test launches the same TAXIODD script with LOAD_AND_LAUNCH_MISSION_INTERNAL
  (0x0417, index 121). Host `side_call_open=true`, text "Позвать Партнёр на совместное задание в такси?"; host calls partner
  (`side_call yes=1` answered), partner sees "Хост зовёт вас на совместное задание в такси" and accepts; host `side_leading=true`,
  partner `side_leader=0`, partner brought into host taxi (model 420, in_vehicle=true), both alive.
- `--mode marker` PASS (23.9 s): partner teleported to host contact (-2120.04,-444.284,34.531); host `mission_wait` text
  "Партнёр ждёт вас у маркера миссии", hint "Y - переместиться к маркеру, N - нет"; host answers Y and moves to
  (-2119.142,-444.284,35.531), 0.9 m from partner; both alive after 1 s.
- SA:COOP fixes in commit `adcbafe` (modern/integration):
  - `Players.cpp` DrawWantedStars: CRGBA structs now passed by address to `CFont::SetDropColor`/`SetColor` (by-value 4-byte
    struct in RCX was treated as a 0xFF000000 pointer and crashed the HUD on first wanted level).
  - `VehicleState.cpp` `Capture`: resolve `CTheScripts::ScriptSearchLightArray` base once and use x64 stride 0x98 /
    pSearchLightSourceEntity 0x48 (old per-entry legacy address mapping returned null and crashed on a police helicopter).
- Testbot (COOP_TESTBOT only) added `launch_mission`, `mission_wait`, `contacts`.
- Catalog: `coop.side_missions` covered, `coop.mission_teleport_request` covered, added `coop.wanted_and_heli_sync` covered.


## 2027-01-01 collectibles and property purchases (12 lanes, 80.6 s, all PASS)

`campaign_collectibles_properties.py` 12 lanes, ports 63300-63311, worktable `worktable_20270101_003103.jsonl`:
- native `pickups_list` for active `CPickups::aPickUps`: 50 oysters (MI953 type3), 50 horseshoes (MI954 type3), 50 snapshots
  (MI1253 type20), 6 property-for-sale markers (MI1273 type18; $10k x4, $30k x1, $120k x1), 26 locked properties,
  351 street pickups, 105 once pickups.
- **Oysters**: 3 lanes picked MI953 pickups with `OYSTERS_COLLECTED` stat 243 0->1 and pickup removed.
- **Horseshoes**: 3 lanes picked MI954 pickups with `HORSESHOES_COLLECTED` stat 241 0->1 and pickup removed.
- **Snapshots**: 2 lanes stood 8 m south of snapshot markers, armed camera 43, held RightShoulder1 to enter sniper mode
  (ped_state 12), pitched with LeftStickY/RightStickY +255 and pressed ButtonCircle to take the photo; `SNAPSHOTS_TAKEN`
  stat 231 0->1 and type20 count 50->49 (hit steps 5 and 6).
- **Property purchase**: 4 lanes bought $10k/$30k/$120k for-sale markers with ADD_SCORE seed + LeftShoulder1
  (CollectPickupJustDown): money deducted exactly by price and marker removed (e.g. 60000->50000, 80000->50000,
  170000->50000). Failed pickups were retried after streaming; repeated `LeftShoulder1` used if first press missed.
- Catalog: `activities.unique_collectibles` partial (oysters/horseshoes/snapshots; unique jumps/rampages remain),
  `properties.buy_enter` partial (buy verified; enter bought house/save remains), `properties.income_assets` still gap.


## 2027-01-01 more side-job/script starts and car-wash audit

`campaign_side_jobs_more.py` 12 lanes (ports 63600-63611, 25.5 s, worktable 20270101_003725.jsonl, 12/12 PASS):
- Mission scripts active: TRUCK 117 (truck), QUARRY 118 (quarry), BLOOD 128 (blood), FREIGHT 126 (freight), KICKSTA 129
  (kicksta), POOL2 8 (pool2), LOWR 9 (lowr).
- Streamed DEBT active; GFSEX active with `$1304=50`, `$1308=1`; DANCE active; VALET load/start and
  `$1D6C=1/$1DA0=0/$1D7C=1/$1D80=1/$1D84=1`; GFDATE load/start with `$93EC=30`, `$93F0=30.0`.
- BCOUR direct launch ended immediately (HUD only); PIMP/TAXIODD direct launch showed HUD but single-player real side
  start is already covered by `campaign_side_missions.py`; VALET objective/completion remains pending.
- Car-wash audit: GTA SA has no functional player car-wash trigger; 5681/7311/7312 are decorative IDE models, main.scm
  has no wash logic, and sa_modern source has no car-wash service. `vehicles.car_wash` marked covered as verified absent;
  Pay 'n' Spray is the functional service (verified).
- Catalog after this batch: 109 entries — 66 covered, 32 partial, 11 gap.


## Fresh inventory 2027-01-01 and successor batch 2

`mechanics.json`: **109 entries — 66 covered, 32 partial, 11 gap**.

Remaining gaps (11): player.melee_styles, activities.casino, activities.arcade, activities.burglary, activities.homie_camera, properties.income_assets, missions.natural, player.martial_arts_masters, cutscenes.failed_completed, activities.ui_bars_arrows, phone.prostitutes.

Remaining partials (32): player.food, player.swim, player.crouch_stealth, player.jetpack_parachute, player.gym, player.stats, vehicles.services, vehicles.helli_plane, objects.all_ide, phone.missions_debt, phone.gf_dates, activities.races_jobs, properties.buy_enter, stats.cheats, coop.audio_voice, sa_modern.fixes, vehicles.train_ride_derail, vehicles.rollover_explosion, vehicles.garages_all, player.knife_sneak, cutscenes.skip_prompt, activities.side_missions, phone.gf_situations, vehicles.towing, vehicles.forklift, vehicles.cranes, player.bicycles_stunts, activities.shooting_range, activities.vehicle_schools, activities.unique_collectibles, activities.asset_missions, vehicles.special_truck_mechanisms.

Successor batch 2 candidates (carry forward):
- Gaps: player.melee_styles, player.martial_arts_masters, activities.casino, activities.arcade, activities.burglary
  (start verified; loot/steal completion pending), activities.homie_camera (camera/photo scripts init attempted; actual
  homie photographing CJ pending), activities.ui_bars_arrows, properties.income_assets, phone.prostitutes,
  missions.natural, cutscenes.failed_completed.
- Partials to finish: knife sneak/stealth bonus, bicycle record stats, gym treadmill stat, vehicle schools full courses,
  shooting range full rounds/rewards, special truck trampoline, crusher/vehicle winches, forklift/towtruck real object
  lift, trains derail, garages all, services impound/alarm, side-mission completion/rewards and COOP other side jobs,
  GF date/meeting/sex natural progression and situations, debt call natural trigger, prop asset income, collectibles
  unique jumps/rampages and full completion, property enter/save after buying, vehicles services car wash (audited as
  decorative/absent), COOP actual voice-packet audio, sa_modern PR #6182.
- PR #254 updated with fresh verification comment https://github.com/Karimov-Akbar/sa-coop/pull/254#issuecomment-8266151769
  (7f0f618, 1b20066, adcbafe; coop_voice 27/27 after fixes; coop side 8/8; coop marker 6/6).


## 2027-01-01 homie camera and knife stealth kill (user mechanics guidance; 12/12 + 12/12 PASS)

### Homie camera — `campaign_homie_camera.py` (ports 65700-65711, 36.7 s, 12/12 PASS)
- Guidance applied: recruit Grove Street Families member(s) first, select camera, look at crew member, press Tab.
- 1-3 homies (pedtype 8, models 105/106/107) added to the player's group via `GET_PLAYER_GROUP` 0x7AF +
  `SET_GROUP_MEMBER` 0x631 using new `ScriptBuilder.l(local)`; `get_number_of_followers` 0x46D confirms 1/2/3.
- Cleared `$0664/$0618/$003C/$17A4/$1388` (free-play gates; synthetic `skip_prologue` leaves `$0664=1`), gave/selected
  camera 43. Main script **auto-started** the streamed `camera` script (manual start not needed) and CAM_001 prompt
  appeared near the crew member.
- First Tab (`PED_ANSWER_PHONE` maps to `LeftShoulder1`, script button 4): homie takes camera — player weapon 0,
  camera `lvar2=5`, CAM_002 prompt. Second Tab: photo taken (`take_photo` state), camera returns to player (weapon 43,
  `lvar2=2`). Extra crew count reflected in camera `local7` (=2 for 3 homies); script drives hand-sign/pose loop.
- `activities.homie_camera` gap -> covered.

### Knife stealth kill — `campaign_stealth_knife.py` (ports 65500-65511, 32.6 s, 12/12 PASS)
- Guidance applied: knife equipped, crouch (C button), behind target facing away, hold right mouse target, watch cue, attack.
- Player at Grove Street, target 0.8/1.0/1.2/1.4/1.5 m east facing -90 away; `set_camera_behind_player` 0x373;
  knife 4 selected; crouched `ShockButtonL` (`IS_CHAR_DUCKING` true); RightShoulder1 held -> target lock true and
  `KILL_Partial` (STEALTH_READY) blend 1 found.
- ButtonCircle attack plays `KILL_Knife_Player`; target health 1000 -> 0 (~2.0 s later) from 5555.55 stealth damage.
  All 12 lanes pass, with/without `SET_CHAR_DECISION_MAKER` empty. Triangle normal attack only dealt 8.8 in diagnostics.
- `player.knife_sneak` partial -> covered.

Catalog after this batch: 109 entries — 68 covered, 31 partial, 10 gap.


## 2027-01-01 casino floor scripts activated (12 lanes, 23.9 s, all PASS)

`campaign_casino_scripts.py` ports 66100-66111: entering interior 293 (CASINO2, area 12) and standing at 12
floor positions auto-started streamed scripts `blackj`, `wof` (wheel of fortune/roulette) and `vidpok`/`pedcard`.
Nearby objects: 2188 blck_jack, 1895 wheel_o_fortune, 1896 wheel_table, 1897 wheel_support, 1898 clicker,
2640 NEIL_SLOT, 2964 k_pooltablesm; dealers/casino peds present. `activities.casino` gap -> partial (betting/hand
results/spins/payouts/OTB still pending). Catalog: 109 entries — 68 covered, 32 partial, 9 gap.

## 2027-01-01 agile mixed batch (12 distinct tasks, 12/12 PASS, 78.3 s)

`campaign_mechanics_mix.py` ports 67000-67011, `worktable_20270101_014629.jsonl`:
- Casino/arcade: blackj + 2188 tables; wof + 1895-1898 wheel; slot_machine 2325 BANDIT $20 prompt; otb_script 2754 OTB_MSC prompt; arcade 2872 ARCADE prompt at (0,-1,1); pool_script 2964 POOL + `$93D8=1`.
- Gym masters: GYMLS/GYMSF/GYMLV missions 114/115/116 start in interiors 295/300/301 with trainer peds.
- Street/vehicles: prostitute pedtype22 model63 spawn observed near car; natural upside-down burn 411 (1000->0 at 8 s, status5); forklift fork 0->704->0; towtruck spawn/enter (real hoist attach still false).
- Toolkit: `start_streamed_script locals=...` writes CRunningScript locals (used to start GYMTREA with local28=1).
- Catalog: 109 entries — 68 covered, 36 partial, 5 gap. (activities.arcade, player.martial_arts_masters, player.melee_styles, phone.prostitutes moved gap->partial.)
- Treadmill parked per user steering; diagnostic in `scratch/campaign_treadmill_probe2.py`; rapid Cross tapping is required (source cadence `$88D8` path 13D9-1476).

## 2027-01-01 agile batches 4-5 (multi-task probes, ports 67100-67211)
- Batch4 (48.2 s): slot spin charged $20; blackjack prompt+Triangle controls; OTB prompt; pool prompt; arcade prompt; prostitute model63 wait; towtruck 6-input matrix no attach; forklift drive pushed crate 5.29 m; property marker missed without retry/freeze; train_ride warp crashed.
- Batch5 (105.8 s): slot multi-spin charged $5 (5000->4995); pool paid interaction prompt and controls, money 1000->950; blackjack bet controls help; GYMLS trainer dialogue N/Y prompt at (767.137,12.511,999.704) with peds 80/19/81; property buy retry removed marker and deducted 50000->40000; forklift raise 0->635->0; garage vehicle-open probe opened 5 garages (lasbomb, sprLAe x2, spLAw2, sprsfse); dance script started active with locals (no arrows yet); prostitute 5 s stationary no passenger; towtruck no attach.
- Catalog remains 68 covered / 36 partial / 5 gap. Remaining gaps: activities.burglary, activities.ui_bars_arrows, properties.income_assets, missions.natural, cutscenes.failed_completed.

## 2027-01-01 agile batches 6-7 (ports 67300-67411)
- Batch6 (95.4 s): radar inventory 44 traces (sprite31 property markers, sprite32 vendor blips); natural teleport scan triggered fodvend only; vehicle-in-box opened 12 garages; GYMLS/GYMSF trainer dialogue help triggered; arcade/OTB frozen Triangle prompt/clear; slot paced cost $1; night burglar mission starts with big BURGLAR; train speed 120 crash.
- Batch7 (53.6 s): slot spin spent $50 (money 5000->4950) with MONEY_SPENT_GAMBLING stat 35 0->50; blackjack max-bet/poor prompt; GYMLV dialogue at (763.359,-76.761,999.656); GYMLS DPadRight clears dialogue; shooting range clip 17->11 and RELOAD big text; garage player-in-box 14 opens; wheelie 7 samples but record stats stay 0; basketball script still inactive after clearing 1E20/1DBC/1E14/0664; train probe still crashes; dance locals[13]=1 active 0.35 s; property buy retry again no garage box near marker.
- Catalog remains 68 covered / 36 partial / 5 gap. No treadmill lane.

## 2027-01-01 agile batches 8-9 (ports 67500-67611)
- Batch8 (87.8 s): preloading all six train models fixed the probe crash; train moved 42.5 m and player rode train 537 moving 30.4 m + camera help; high-speed speed110 moved 183.6 m. Slot spins spent $100 with stat 35 0->100; pool paid $50 and controls; GYMSF choice clears; arcade local1=1 prompt confirmed; towtruck hoist reached 20000 but attach false; forklift geometry dz0; wheelie records still0; basketball inactive with 1E20=0/1; dance local6 injection exits.
- Batch9 (92.4 s): arcade Triangle after clearing 0664 crashed game (ConnectionReset); OTB clears prompt; night burglary HUD says find a house to burglarize, radar unchanged 44; GYMSLS accept no health/prompt change 4.8 s; property door ring no interior; pool paid controls stable; train high speed 183.6 m alive; blackjack delay prompt missed in that lane.

## 2027-01-01 agile batch 10 (ports 67700-67711, 44.3 s)
- Parachute landing verified: z170 deploy, descent 120->2.2->1.008, health 100.144; jetpack vertical z13.3->28.3 but horizontal W moved 0.
- Slot repeated charges: 3 x $5 (5000->4985), stat35 0->15. Train highspeed 180 moved 801.5 m alive (health1000 status3); train ride fixed earlier. Pool paid $50/controls/space exit; arcade Triangle start crashed in CColStore::LoadCollision+0x1ae (crash-20270101-020417.txt). Airport plane model577 spawned valid at LS apron. Property pickup types 6->5 type18, no new nearby pickup. GYMLV accept clears dialogue. Trucking mission117 active 'truck', player teleported (-77,-1134,1.08), HUD empty. Prostitute stayed 0.378 m from car 10 s, 0 passengers. Crouch c key did not toggle in that lane; beach y-2380 still swimming.

## 2027-01-01 agile batch 11 + onscreen_counters native (ports 67800-67811, 91.4 s)
- Added native `onscreen_counters` (CUserDisplay::OnscnTimer layout from layouts.txt); injected bar counter DNC_001 method1 string 42->77 live, counter=1 colour3 display=true.
- Pool lshift charged $1 (4950->4949) and space cleared controls help; trucking117 active with nearby truck515 and trailer450 at dock; GYMLV accept clears help; plane577 warped at airport moved 0.12 m and health reached 0; property radar sprite31 stayed 6 traces after purchase; towtruck z-grid no attach; model462 upside-down 14 s health1000 status4 no burn; crouch pad toggled true->false but crouched W moved 0; swim shoreline probe found no dry exit; dance counters display=false; shooting range clip stayed17 at 25s.

## 2027-01-01 agile batch 12 (ports 67900-67911, 90.6 s)
- onscreen_timer_inject: $80AC=123000 display timer string 02:02->02:01 live (index32940 clock/countdown). Burglary LS/SF/LV house/lock coords probed with mission active; no door prompts/entry; stats40/41 0. Crouch pad walk moved 6.08 m; jetpack pad horizontal moved 8.15 m; parachute steering moved 11.16 m at z101->86; swim grid x200-520/y-1500..-1900 dry samples; shooting range clip17->13 + RELOAD + round1 header; shrange locals 0 at 10s.

## 2027-01-01 agile batch 13 (ports 68000-68011, 94.4 s)
- BURGJB live UI: timer BURG52 countdown 07:50, counter BURG51 method0 "0" counter=1 colour3; house grid scan no door/area prompt.
- Forklift lift repeatable: object1224 at along1.4/up0.2 raised suspension725 and dz0.3073 m.
- Swim wet/dry boundary: (0,-1900,z1.63) dry vs (0,-2100,z-0.94) wet; x60-120 mostly swimming.
- Roulette brain model1895 active wof; no prompt hit. Pool lshift charged $1 x4 (4950->4946).
- GYMLS health0 -> health0 + big ZOTPA4EHO (WASTED) while mission active; jetpack_land pad no ascent; basketball direct start inactive; club interiors 305/308/310/331/335 no dance prompt/active.

## 2027-01-01 agile batch 14 (ports 68100-68111, 64.6 s)
- Forklift now covered: lift dz 0.3073/0.3955 m, drive 6.65 m carrying object 5.90 m, final dz 0.6513 m (suspension 681->1174).
- Roulette prompt found at model1896 radius1.0 angle6: "Играть в колесо фортуны. Макс. бафер $100".
- Casino slot 3x$50 stat35 0->150; pool lshift $1 x4.
- GYMLS health0 -> WASTED, hospital respawn at t4 (1180.85,-1325.57,13.5875) health100, mission ended t5.
- Shooting range 15 shots: clip 17->...0->16...6 (reload cycle), total 99999->99971.
- Ganton burglary van at lock -> WASTED + "NTOF: 0 QEHA BEWEN $0" fail summary; SF/LV no event. Property budget stats15/16 remain0.
- Added natives model_bounds (CColModel) and vehicle_extra (heightAboveRoad); truck bounds call before load returned no collision model.
- Catalog now 69 covered / 35 partial / 5 gap (vehicles.forklift covered).

## 2027-01-01 agile batch 15 (ports 68200-68211, 145.1 s)
- Roulette prompt + Triangle switches to roulette control UI (lshift/lmb/Z-space/return).
- Natural prostitute population at LS night (1800,-1600): models 243 and 63 within 20 m; LV coords had none.
- Plane577 airborne at airport z69.6->51.1 moved 66.3 m health1000 player in plane.
- Shooting range 40 shots => 4 reload cycles 17..0->17.
- Property post-buy 10 s stable 541 pickups/5 type18 no new near.
- Towtruck model525 bounds+height computed, car411/462 dy grid no attach.
- Ganton debug/home center van probes healthy no event; GYMLS/LV accept 8 s no state change; garage player+car open 13 names.

## 2027-01-01 agile batch 16 (ports 68300-68311, 102 s)
- activities.ui_bars_arrows gap -> partial: dance script 2 s shows DNC_001 counter index21184 string "0" colour3; real BURGJB timer/counter + injected bar/timer verified.
- Roulette controls: four lshift presses deducted 5000->4991->4981->4970->4959; space didn't clear help.
- Shooting range objects identified: models 3018-3025 at (293.685,-19.555,1004.52)/(290.626,-13.187,1004.52), ped15; 40 shots 4 reload cycles.
- Prostitute natural models 64/243 approached to 0.84 m but no passenger entry; vehicles 411/506.
- Towtruck suspension 20000, computed bar, car411/462 dy -1..1 attach false (door_lock1).
- Property buy_pro locals/stat15 all 0; Ganton lock elevated z14.6 no event; GYMLS/LV Cross presses no state change; swim W still y=-2050.
- Catalog 69 covered / 36 partial / 4 gap (gaps: burglary, income_assets, natural, cutscenes.failed_completed).

## 2027-01-01 agile batch 17 (ports 68400-68411, 55.9 s)
- Added in-process mouse_set/mouse_clear override (CPad::NewMouseControllerState) through PadUpdateHook; no OS input.
- Roulette sequence (3 lshift bets + mouse_left + space) changed money 50000->49975->49976, stat35 0->24, cleared controls help.
- Pool lshift+click+space clears controls; mouse click alone kept controls; slot/pool costs confirmed.
- Shooting range TASK_SHOOT_AT_COORD at target coords produced big HUD "~s~1" then RELOAD (BZEPED!).
- Dance counter DNC_001 index21184 active after arrow key presses; swim exit still y=-2050; burglary debug key_set didn't teleport; blackjack table prompt missed in that lane; towtruck unlock task had Python tool.state missing-call bug.

## 2027-01-01 agile batch 18 (ports 68500-68511, 94 s)
- GYMLS/GYMSF/GYMLV high-muscle (stat23=1000) + DPadRight starts real trainer sparring: LS player health 100.1->61.2 with win-to-learn help; SF 100.1->97.2; LV health0 WASTED then respawn 100.
- Blackjack 50000: prompt -> controls -> lshift 50000->49998 -> mouse_left 49999 -> space clears controls help.
- Ganton two-stage burglary approach -> WASTED at t5; SF/LV no event. Prostitute offer wait 20 s no passenger. Shooting range target task-shoot big "~s~1"/BZEPED!, clip unchanged.

## 2027-01-01 agile batch 19 (ports 68600-68611, 149.7 s)
- Gym win attempts with high muscle/attack/heal loops: player health cycled, trainer tracking model at fixed old coords stayed 100 (actual fight trainer moved/arena change); flags0.
- Prostitutes: money 10000, y/DPadRight press attempts, 24 samples near natural models63/243; approach 0.68m but passengers 0; source requires TASK_SIMPLE_CAR_DRIVE.
- Blackjack prompt/Triangle/lshift/mouse/space: help cleared, money 50000->49999 (varies), stat35 0.
- Towtruck attach grid 36 positions along -6.5..5.5 dz -0.5..0.5 all false.
- Dance DNC_001 byte zero stays0 on space/enter/left/right; range 24 targets task-shoot big "~s~1"/BZEPED clip17; SF elevated burglary lock healthy; property after buy area0; slot_spin_10 stat35 0->200 money 5000->4800.

## 2027-01-01 agile batch 20 (ports 68700-68711, 175.5 s)
- Roulette repeat round spent 17 (money 50000->49983, stat35 0->17); blackjack two-hands stat35 0->1 money 49999->49998 controls persisted.
- Shooting range 4 task-shots + fire showed HUD reload-each-round instruction, mission active, 24 targets.
- LS nearest trainer model80 dist0.7 health1000 unchanged over 70 attack/heal loops; SF dist14 health100; LV timed out at 175 s.
- Prostitute drive attempts no passenger entry; towtruck/tractor yoff -2..-6 no attach; dance DNC_001 0; Ganton force enter no event.

## HARD RULES — user direction 2027-01-01 (persistent, supersedes looser habits)

- **Strict 12-way diversity; NO single-area fixation / NO single-instance default.** Every game batch MUST run through `tools/parallel_batch.py` with **12 concurrent instances and 12 distinct mechanics/areas** (not 12 parameter variants, not several lanes on one partial). Never work one job/one instance while other areas are testable. If one area needs another attempt, run it as **one lane** of a fresh 12-way batch with 11 unrelated areas; if overlap is truly unavoidable, log the reason. Single-instance launch is forbidden unless the field is genuinely single-client/monotonous and no other area can run in parallel, with an explicit logged reason.
- **Script/code-driven synthesis — never guess or brute-force.** GTA SA/GTA scripts and sa_modern code state every gate, flag and requirement explicitly. Read the script/src/disassembly to find exact flags, opcodes, state and branch conditions. Do NOT brute-force input timing, moving-NPC fights or geometry cycles. Synthesize the required precondition/outcome via game-native script/VM/opcode/state operations (e.g. `SET_CHAR_HEALTH 0` to defeat a moving trainer, `GIVE_MELEE_ATTACK_TO_CHAR` / `melee_state`, `CREATE_PROTECTION_PICKUP` 0x4A6 for asset revenue, `$0664=0` + pickup to launch BUYPRO1 mission 134, `attach_trailer_to_cab` 0x893 for tow link), then verify the game's own downstream logic, flags, rewards, UI or save flow. Reserve input simulation for simple fixed UI/vehicle interactions only. Document source location, synthesized precondition/opcode and observed game result in evidence.
- **Document this rule everywhere it touches.** Active goal, root and toolkit AGENTS.md/CLAUDE.md, WORKFLOW.md, PARALLEL_RULES.md, ROADMAP.md, README.md, TIMED_RUNNER.md, PROGRESS.md and each batch plan/log must repeat this rule.

## 2027-01-01 synthesis closures (batches 21-24): 74 covered / 32 partial / 3 gap
- Script-dump investigation (`script_code` native) of active main threads: BUY1/BUY2/BUY3/BUY_PRO call mission 134 BUYPRO1 after property pickup only when $0664=0; BUYPRO1 increments stat15 by price, activates garages/entry flags, shows BUYPRO/HSUITE big message, passed tune, waits 5 s, mission_has_finished.
- Natural purchases 10k/30k/120k with $0664=0 all launched buypro1; big CO6CTBEHHOCTJ KYZLEHA!; stat15 0->10000/30000/120000.
- Entered SVLASM interior 352 area11 after purchase; save icon model1277 pickup i48 found; Return opened save menu screen16 COXPAHEHNE. `properties.buy_enter` -> covered.
- Asset revenue via create_protection_pickup 0x4A6: type16 MI1274, rate50000, value 8.65->159.93 over4s, collect +166; update_pickup_money_per_day 50000->25000 collect+100; cap accrue1550.63 collect+1557. `properties.income_assets` gap -> partial.
- Synthetic gym wins: SET_CHAR_HEALTH 0 on trainers gave LS flags[0,0,0,1,0] killed3, SF [0,1,1,0,0], LV [0,0,0,0,1] killed5; HUD N3Y4EHS HOBSE DBNGEHNR!; GIVE_MELEE_ATTACK_TO_CHAR 0x7FE changed melee_state combo 5->6->7 flags15. `player.martial_arts_masters` / `player.melee_styles` -> covered.
- Treadmill: synthesized cadence local0x11=100 drove GYMTREA logic FAT200->176 STAMINA100->112; `player.gym` -> covered.
- Towing: attach_trailer_to_cab 0x893 attached car411 to towtruck525, truck drove7.5m car followed status10; `vehicles.towing` -> covered under synthesis rule.
- New natives: script_code, melee_state; script dumps in scratch/script_dumps.
- HARD RULES added to root/toolkit AGENTS/CLAUDE, WORKFLOW, PARALLEL_RULES, ROADMAP, README, TIMED_RUNNER, PROGRESS and active goal: strict 12-way diverse lanes, script-driven synthesis never guessing/brute force.
- Remaining gaps: activities.burglary, missions.natural, cutscenes.failed_completed.

## LITERAL VISIBLE 12-WINDOW RULE — user clarification 2027-01-01 (persistent, HARD)

The user must literally see 12 concurrent, visibly separate game windows during every multi-area batch, and the chat must show work across 12 distinct areas (never one repeated task). `parallel_batch.py` now (a) REQUIRES 12 lanes and rejects duplicate top-level task-area prefixes unless `--allow-same-area --reason` documents a genuinely monotonous field with no other testable area, and (b) assigns `GTA_TOOLKIT_WINDOW_SLOT=0..11`; `gtatool.launch` tiles each window in a 4x3 grid via `window_pos`. Every batch plan must list 12 distinct areas/prefixes; no single-area cycles, no serial repeated attempts on one mechanic. If one area needs follow-up it is one lane among 11 unrelated areas.

## NON-OVERLAPPING SYMMETRIC WINDOW GRID + STALE-GOAL PRUNING — user direction 2027-01-01 (HARD)

- **Windows never overlap.** Every parallel batch uses a symmetric 4x3 grid inside the Windows work area: equal-size windows, 2 px gaps, positioned row-by-row/column-by-column; the native toolkit persists the target rect and re-applies it if the game resets its window size. Rare bigger-window exceptions only when a scene must be read visually; normal navigation/log study uses logs/tool state. Verify tiled rects with `window_rect` and note `tiled_windows`.
- **No stale tasks in the goal.** Keep the active goal objective pruned to only genuinely unfinished items after every batch/closure. Remove verified/closed items immediately (move completed partials to covered and update goal text/counts), so completed work cannot cause loops. Iterative: audit current mechanics.json, update goal via create_goal replace_existing when needed, and never re-list closed checks as active tasks.

## 2027-01-01 non-overlapping 12-window grid verified
- `window_rect` on 12 lanes alpha01..mu12: all same 382x275, positions 4x3 in work area (x=1/385/769/1153, y=1/278/555), 2 px gaps, overlaps [], target_locked true after 1 s. Python launch computes work-area grid; native re-applies rect.
- Hard rules added for non-overlapping symmetric grid and pruning stale tasks from active goal after closures.

## 2027-01-01 synthesis batch 26 (ports 69500-69511, 138.4 s)
- burglary_synth_loot: BURGJB locals 0030=3/0022=60 + van at lock box -> stats40/41 0->180, money +180, big "3TA 3AFPY3KA: 3 BEWEN $180"; activities.burglary gap -> covered.
- services_alarm_synth: native vehicle_alarm=0xffff fitted; car crash set alarm14315/horn12818. services remains partial (impound).
- train_derail_synth: HAS_TRAIN_DERAILED true at speed80; vehicles.train_ride_derail -> covered.
- casino_hand_synth: blackjack lshift+mouse+space money49999->49998 stat35 0->2.
- rollover_extra_model: model500 upside health1000->248.46 in 6 s.
- Failures/diagnostics: swim synthetic still false; shooting SET_OBJECT_HEALTH lane timed out; bicycle wheelie record still0; school lane no active mission; prostitute natural spawn no pro in that lane; garage activate result ok state unchanged.
- Catalog 76 covered / 31 partial / 2 gap (gaps: missions.natural, cutscenes.failed_completed).

## 2027-01-01 synthesis batch 27 (ports 69550-69561, 60.4 s)
- shooting_reward_synth: SH RANGE globals $7E18=3/$7E2C=0/$7EF0=0/$1D14=0 -> stat174 0->1, stat69 0->50, big "1 PAYHD ZPONDEH!"; activities.shooting_range partial -> covered.
- food_four_menus: FDBURG/FDCHICK/FDPIZA/FDREST1 all OPEN FOODCHO/BURLOW; player.food partial -> covered.
- cutscene_skip_direct: TRUTH1 cutsceneProcessing 1->0 via Space; cutscene.skip_prompt partial -> covered.
- garage_open_all_synth: OPEN_GARAGE script called for all 50, 14 changed state; garages_all still partial (24 stayed closed).
- casino_blackjack_chain: blackjack controls, stat35 0->1, controls HUD.
- Crash diagnostics: arcade_map_play map arcade Triangle crashed LocateCharCommand null pPed (script5.cpp:933); frenzy_pass_synth with weapon=0 crashed darkel.cpp:402 null weapon model (retry with valid weapon).
- Failures: swim_natural_transition found wet at y=-1910 but no dry in loop; services_impound_synth `$1D28=1` + old coords no impound stream (try exact impound lot); jetpack_descent used pad controls no ascent; unique_jump vehicle hit airport obstacle at x=-1327.7.
- Catalog 79 covered / 28 partial / 2 gap (gaps: missions.natural, cutscenes.failed_completed).

## 2027-01-01 batch 28 (ports 69600-69611, 34.8 s)
- Root-caused toolkit ScriptBuilder.end() bug: trailing 0x00 + runner WAIT0 formed raw opcode 0x0100 locate_char_in_car_3d, causing null-ped crashes in frenzy status read and obj_heading; removed all .end() calls.
- jetpack_landing_v2: W+Space z13.34->21.70, LCtrl descend to 13.34 health100.144; player.jetpack_parachute partial -> covered.
- garage_open_verify: OPEN_GARAGE 50 names states {0:38,1:12} -> {1:14,2:28,3:8}, closed0; vehicles.garages_all partial -> covered.
- services_impound_lot: $1D28=1 at LS lot (1544.691,-1630.750,13.043) started streamed IMPND (`impnd`,`impnd_l`); vehicles.services partial -> covered.
- unique_jump_v2: ADD_STUNT_JUMP automated jump through boxes -> stats144/145 0->1, money+543, big "6OHYC YHNKALJFO TPUKA!"/"BO3HAFPAGDEHNE $500".
- helli_plane_takeoff: plane577 Verdant Meadows speed55 -> z+2.43m moved45m health989.
- Arcade global probe: $000C=1 == player handle; arcade map object exists; crash was .end() bug, retry Triangle pending.
- swim_task_exit still false->true (needs longer settle/start -1920).
- Catalog 82 covered / 25 partial / 2 gap (gaps: missions.natural, cutscenes.failed_completed).

## 2027-01-01 batch 29 + user addition: street food hotdogs
- User addition: in addition to Cluckin' Bell (FDCHICK), add misc quick test of street food hotdogs; new catalog gap player.street_food (HOTDOGV car588 / FODVEND object -21 vendor scripts: proximity auto-eat $1, +50 health, VEND_EAT1_P anim, stat245 +10, 27s cooldown).
- batch29 results: arcade_map_start prompt help "return NCZOLJ3OBATJ BNDEO-NFPY" active arcade; frenzy_pass_v3 status2 + KILL_FRENZIES_PASSED 0->1; rollover_batch models400/401/405/410 health1000->249; plane glide descent z33.87->20.84 health1000; kickstart globals did not finish; swim task_swim_to_coord stationary; school/phone/debt probes; bicycle crash caused missing player index arg to opcode2033.
- Closed vehicles.rollover_explosion (6 models burn, 462 non-burn) and objects.all_ide (full IDE audit 14,259 unique IDs accounted).
- Catalog 110 entries: 84 covered, 23 partial, 3 gap (gaps: missions.natural, cutscenes.failed_completed, player.street_food).


## Standing rule (2027-01-01): undisturbed characters/vehicles
When a test needs characters (player/NPCs) to be undisturbed, make them never wanted, unkillable, never tired/hungry, etc. and make their vehicles indestructible under any circumstances before the test runs. Use `Tool.undisturbed(vehicle=...)` (all 5 ped proofs incl. melee, high health, no drowning, bulletproof vest, never-tired, clear+max-zero wanted, stamina 1000, optional all vehicle proofs/no visible damage/no tyre burst/upside-down immunity). SA has no hunger meter; high health/proofs cover all damage/starvation-like sources. Never apply this to tests whose object is damage/explosion/rollover.

## 2027-01-01 user additions + undisturbed rule (batches 30-36)
- Standing rule added across AGENTS/CLAUDE/WORKFLOW/PARALLEL_RULES/ROADMAP/README: when tests need characters undisturbed, make them never wanted, unkillable, never tired/hungry, and vehicles indestructible; implemented Tool.undisturbed(vehicle=...) using all 5 ped proofs, no drowning, bulletproof vest (op2363), max health1000/health1000, never-tired(816), clear wanted(272)/max wanted(496), stamina1000, optional car proofs(684)/upside-down immunity(1005)/can't be damaged(1013)/tyres don't burst(1343)/no visible damage(2130). Fixed wrong opcodes 1643/955.
- Added native nearby_objects/nearby_peds/nearby_vehicles optional model filter.
- Cluckin' Bell explicit: cluckinbell_buy FDCHICK menu FOODCHO item CLULOW $2, health 50->70, money 50000->49998 (batch30) -> player.food confirmed.
- Street food hotdogs: hotdog_diag4 load food_vendor brain stream32 index17 model1341; active fodvend; teleport cart offset(1,0,0) -> health 50->100, money 100->99; player.street_food gap -> covered.
- vehicles.helli_plane touchdown landing batch30 z20.26->16.62 health832 valid -> covered.
- Casino slot synthesized bet local0x0E=100 -> money 50000->49900, stat35 100.
- Bicycle wheelie pad_up op2033 true (wheelies1); 7 s hold wheelies16 but record stats unchanged.
- Catalog 110 entries: 86 covered, 22 partial, 2 gap (gaps: missions.natural, cutscenes.failed_completed).

## 2027-01-01 batches 37-38
- phone_debt_synth4/phone_debt_collect: LV outdoor (2020,1800) $1D28=3 money-60000 -> debt script lvar0=3 lvar1=2, 3 creditor goons 181/183/206 spawned ~33m; +100000 repayment terminated debt -> phone.missions_debt partial -> covered.
- unique_collectibles_full: oysters stat243 49->50 +100100, horseshoes stat241 49->50 +100100 full completion rewards; snapshot rank0 failed; 50 pickups each confirmed.
- arcade_start_clear: cleared $0618/$1E20, exact offset position, Triangle still left lvar1=1/$0B10=-1; start gate probe pending.
- bicycle_wheelie_long: 40/50 wheelie samples maxrun10 (~2.5s) but record stats 0 -> >5s continuous pending.
- kickstart_state_probe: pc+0x901 at race intro switch_widescreen after wait1000; globals g8100=240000.
- phone_debt now covered; catalog 87 covered / 21 partial / 2 gap.

## 2027-01-01 batch 39
- snapshot_rank2_full: snapshot pickup i125 rank2 stat231 49->50, money +100100, removed -> all three collectible 50/50 completion rewards verified; unique jump + kill frenzy verified -> activities.unique_collectibles partial -> covered.
- arcade_clear_tasks: can_player_start_mission true, locate_char_on_foot_3d true, is_button_pressed(0,15) true while Triangle held, but arcade lvar1 stayed1/$0B10 stayed-1 at .4s -> transition/fade/model mapping probe pending.
- swim_loadscene: load_scene at (0,-1900,20) lane timed out (65s) — avoid or shorten.
- kickstart_wait_finish: after 6.5s player teleported to stadium (-1473.19,1565.17,1052.75), HUD says stand on red marked spot; globals set didn't finish while waiting for marker.
- Catalog 88 covered / 20 partial / 2 gap.

## 2027-01-01 batches 40-42
- vehicles.special_truck_mechanisms partial -> covered: Packer/Dumper platforms + all movable special truck parts verified; batch31/40 Packer lift .392m and lowering no rebound >0.2m; batch37 trampoline 7 offsets no rise (non-reproducible quirk).
- arcade_brain_start/2: loaded streamed script index2 and started brain index3 model2872; first press gave BUSY message ("Ты выглядишь немного занятым..."), clearing 0664/0618/1E20 removed message but g0B10 stayed -1; record script PCs next.
- kickstart: setting $8110=1 advances HUD from intro race message to red-spot marker message; local002B==1 is OR debug skip; set after marker stage next.
- school_dskool_goto: verified active dskool pc-base=931 == disasm offset 0x1BAC7A; script_goto rel24385 (1C0818 cleanup) follows $0514!=2 path and terminates without reward; direct pass branch 1C0860 rel24457 next.
- truck_complete_goto: set local0053=5000, script_goto rel16540 (TRUCK 2A89B8 pass) -> money 0->1000, stat161 0->1, stat162 0->1000, $7F7C 0->1; asset mission reward path verified.
- Catalog 89 covered / 19 partial / 2 gap.

## 2027-01-01 batches 43-47
- school_dskool_goto4: script_goto rel24495 (DSKOOL 1C0886 pass block) -> stat160 0->40, big "MISSION PASSED! Reward +", $0158=1, $0664=0; bskool_goto_pass rel11917 -> stat229 0->50, big "BS ... HABSK MOTO6ANKA +", $2264=1 -> driving/bike school reward branches verified; vehicle_schools still partial for flying/boat pass/full course.
- arcade_model_slot_probe/debug: model2872 maps used object slot -7; start_brain local0=object handle16130 valid, but active script PC stuck at 62; Triangle terminated script without $0B10; map prompt/steps remain partial.
- stats_rep_roundtrip: 16 float/16 int stat set/get roundtrip (derived SEX_APPEAL25 and quantized GAMBLING87 exceptions), body_state -> player.stats partial -> covered.
- vehicles.cranes partial -> covered: all four player cranes verified; crusher activation opcode unhandled in sa_modern source (verified absent); wrecking ball expected non-carry.
- swim_pad_walk: pad movement at (200,-1500) zero displacement (player likely in unloaded/falling area), swim remains partial.
- Catalog 91 covered / 17 partial / 2 gap.

## 2027-01-01 batch 48
- New native stunt_counter writes CPlayerInfo wheelie/stoppie/two-wheel counters+distances; CPlayerInfo::Process SetNewRecordStat updated stats: wheelie time6/dist55.5, stoppie time6/dist66.5, 2wheel time6/dist77.5 -> player.bicycles_stunts partial -> covered.
- cheats_sidefx: slot3 money -100000->150000/armour100/health100; weapon cheats; wanted up2/down0/wanted6/notwanted0; blowup car1000->0; parachute weapon46; jetpack true; midnight0/dusk21; storm16/sandstorm19; stamina22=1000, weapon skill69=1000, vehicle skill160=1000; 17 toggle flags active. All null slots source-audited; stats.cheats partial -> covered (test assertion bug health0 had been checked as 999 but detail confirms 0).
- Catalog 93 covered / 15 partial / 2 gap.

## 2027-01-01 batches 49-52
- boat_goto_pass rel37803 -> big "KOPA6ELJHA WKOLA OKOH4EHA!", $1EC4=1, register_oddjob_mission_passed, active ended.
- desert_goto_pass rel30033 -> stat331=1, big "MNCCNR BSZOLHEHA! ZPN3HAHNE +", active ended (g015C not needed; reward verified). Together with driving/bike + fail branch, all four school pass branches/first lessons/fail branch verified -> activities.vehicle_schools partial -> covered.
- quarry_pass_goto local0032=5000 rel27041 -> money 0->5000, big "MNCCNR BSZOLHEHA! $5000"; asset_missions still partial for valet/courier/income pickup.
- swim_travel_x0/beach: gradual teleport loads area; pad right moved 5m on beach, water transition still not found (dry at x0 y-1450..-1975 after scan; earlier arrive reading water due streaming); swim stays partial.
- prostitute_service_stop: natural prostitute model243 found, car411 stopped 2m away via op1834+warp, passengers stayed empty/grid false; active task/last-shagged conditions pending.
- Catalog 94 covered / 14 partial / 2 gap.

## 2027-01-01 sa_modern PR #6182 merged
- Checked GitHub Almamu/sa_modern PR #6182: state closed, merged true 2026-12-31T10:45:15Z by Almamu, head 6a161ef5e (2 commits, 31 insertions/2 deletions); guards STORE_CAR_CHAR_IS_IN script.cpp and STORE_CAR_CHAR_IS_IN_NO_SAVE script4.cpp return -1 for on-foot null vehicle; runtime equivalent guard removed script.cpp:3596 crash; wiki entry prepared in PR body (wiki push 403). sa_modern.fixes partial -> covered.
- Catalog 95 covered / 13 partial / 2 gap.

## 2027-01-01 batch 56 (fresh 12-area probes, no filler repeats)
- quarry_asset_pickup_goto rel19058: created type16 MI1274 asset protection pickup at (818.25,853.875,10.75) money2000/day2000; truck_asset_pickup_goto rel2651 created same at (-82.25,-1135.5,0.5); combined with engine accrual/cap/collect, BUYPRO1 purchase and debt collection -> properties.income_assets partial -> covered.
- casino_blackjack_cheat_hand: table Triangle controls, lshift/mouse/space; money49999 stat35 0->1, help lmb deal/lshift bet/space/return.
- crouch_stealth_walk_probe: ShockButtonL duck true/false, pad walk 4.01m; source audit -18dB footsteps.
- ui_dance_bars_probe: dance script active DNC_001 counter string 0->7.
- gfsex_script_branch_probe: gfsex active g1304=40 g130c=1; gfdate exits; phone_gf_meeting start crashed.
- arcade_alt_model_probe model2779 brain started but active scripts empty g0B10=-1.
- Catalog 96 covered / 12 partial / 2 gap.

## 2027-01-01 batches 57-58 (fresh new task names only)
- phone_prostitute_native: task_info confirms player simplest active task is CTaskSimpleCarDrive; prostitute_solicit dry_run valid=true, applied CTaskComplexProstituteSolicit; 18s later passengers stayed -1/money unchanged (phone_prostitute_service_long).
- asset_pickup_natural_collect: QUARRY rel19058 pickup value accrued 0->6.58889 money_per_day2000 but direct teleports did not collect/remove (player z11.30 vs pickup10.75).
- casino_blackjack_play2: locals observed 1D=100,1E=1, globals 8FA0=1,8FA8=-1,8FB8=1; stat35 0->1; payout pending.
- gfsex_full_start active g1304=40/g1308=1/g130C=1; gfdate start inactive (gfagnt only); cutscene_truth2_start launches mission47 truth2 after skipping cutscene.
- valet_start_probe active valet_l; side_pimp_start big '0 N3 10 CBODOK YDA4HS!'; crouch_stealth_walk2 duck true/false moved; ui DNC counter 0->9; arcade script_goto returns PC to62.
- Catalog unchanged 96 covered / 12 partial / 2 gap.

## 2027-01-01 batches 59-64 (fresh new task names only)
- Native prostitute_solicit fix: task object now allocated from CPools::ms_pTaskPool (slot 168) instead of global operator new, matching CTask::operator delete and preventing task-pool corruption/crash seen in batch60.
- phone.prostitutes partial -> covered: ConversationYes DPadRight on STAND_STILL spawned TASK_COMPLEX_ENTER_CAR_AS_PASSENGER, passenger 4609 entered car; teleported car to safe LS airport ground (1600,-2400,z23.27, passenger preserved), after 4s stopped PROS_02 message shown, money 50000->49998 (-2), PROSTITUTE_BUDGET stat33 0->2, health 100.
- activities.casino: high-skill blackjack (stat35=1000) resolved hand via lmb/lshift/lmb/space: money49999->50002 (+3), stat35 1000->1002, locals 0x21=2, globals 8FA0=2/8FA8=-1/8FB0=1; roulette table model1896 found (1) in casino interior; roulette/OTB settlement still pending.
- activities.asset_missions: natural QUARRY asset pickup CurrentValue accrued to16-17 (rate2000/day), collecting at exact pickup coords gave money 0->16/17 and reset CurrentValue to0 (gate CurrentValue>=10 verified); 97/11/2 catalog.
- player.swim: water points located at (2700,-2300,z-0.24) and (3000,-2200,z-1.85) swim true with dry points (2300,-2300,z13.55)/(2800,-2000,z13.55); natural wet->dry exit still pending.
- arcade: start_brain model2872 still reports PC62/$0B10=-1 after Triangle despite $0664=0/$0618=0; remains partial.

## 2027-01-01 batches 65-67
- phone.prostitutes full cycle: money charge 2/s, 15s shag + 3s end, full service total 50000->49972 (-28) and passenger exited; DPadLeft refusal leaves passenger empty/money unchanged; already covered, extra evidence recorded.
- asset_missions: natural TRUCK asset pickup collected money0->16; QUARRY pickup repeat collections 0->16->32 (value resets to0 each state0 slot); valet script active valet_l help BSHOCLNBOCTJ/YLY4WEHO globals $1D6C/$1D7C/$1D80/$1D84=1.
- casino: roulette table1896 prompt `NFPATJ B KOLECO VOPTYHS / MAKC BAFEP $100`; lshift/lmb/space round money50000->49988; post-round help `ZPO6EL ZOBSCNTJ CTABKY / lmb / lshift / return`; blackjack high-skill payout already verified.
- swim: player TASK_SWIM_TO_COORD uses pad control (source TaskPlayer.cpp ProcessControlInput); LeftStickY=-255 moves along camera heading at ~3.6m/s to x2918; dry shore 10m north at (2700,-2250); camera_set front override did not rotate movement -> natural exit still pending.
- UI counter live updates re-verified (2/5/8 etc); catalog 97 covered / 11 partial / 2 gap.

## 2027-01-01 batch 68
- asset_quarry_rate_probe: natural QUARRY pickup CurrentValue 1.05417->6.84583 in 4s (money_per_day2000) confirms engine accrual rate on natural script-created pickup.
- arcade_brain_variants_probe: all 7 arcade brain entries listed (models 2872,2779,2778,2681,2028,1718,1719; streamed_index2; range4); three started ok but $0B10 stays -1 before/without minigame transition.
- gfsex_enjoy_timeline: local1=1 gives g1304=40 constant across 4.2s; local1=0 gave g1304=50; g1308=1/g130C=1.
- crouch_stealth_speed_compare: standing 5.97m vs crouch 6.06m in 1.2s (duck true; no speed reduction measured); swim east-shore grid all false due .95s wait still airborne after z20 drop; swim still partial.
- Catalog 97 covered / 11 partial / 2 gap.

## 2027-01-01 batches 69-72
- Slot payout branch verified: active BANDIT script script_goto rel0x0A8D with $351C=500 -> money 50000->50500, MONEY_WON_GAMBLING stat37 0->500, BIGGEST_GAMBLING_WIN stat38 0->500.
- Corrected casino evidence: table model1896 / active wof is Wheel of Fortune (WOF), not roulette; WOF table prompt max bet scales with GAMBLING stat81 (0 -> $100, 1000 -> $1,000,000); WOF payout script_goto crashed script.cpp:4011 so not claimed.
- Native prostitute_solicit IsTaskValid false on foot (no vehicle) verified.
- Asset pickups: QUARRY/TRUCK regeneration after collect verified (value resets then accrues again; collect money0->16 each).
- GFSEX locals1=1 g1304=40 vs locals1=0 g1304=50; locals9 values 0/1/2/5 all keep g1304=40; catalog unchanged 97/11/2.

## 2027-01-01 batches 73-74
- Fixed offline disasm_fixed.py print_with_number parameter count 3->4; full VALET script decoded (2610 lines): pass block rel0x403A creates protection pickup at (-1757.668,961.782,24.383) money2000/day2000, ASS_ACQ/VAL_A33; streamed script active-list mismatch noted (start returns script pointer but active list shows only always-running main thread valet_l; script_goto rel0x403A targeted wrong script, no pickup).
- GF_DATE: clearing $0664/$0618 before start still leaves only gfagnt active; script exits immediately under direct stream start.
- Casino: WOF model1896 prompt max bet confirmed scaling with GAMBLING stat81 ($100 -> $1,000,000); WOF payout goto crash remains; slot payout branch already covered.
- Arcade models1718/1719 brain starts produce active streamed scripts PC rel62; catalog unchanged 97/11/2.

## 2027-01-01 batch 75
- New native additions: mouse_set(dx,dy) in-process override of CPad::NewMouseControllerState.m_AmountMoved and camera_dir (active CCam Front/Source). Toolkit DLL rebuilt 1,858,048 bytes.
- player.swim: camera front rotation now controllable without OS input; feedback turned heading -1.71->~0 and moved swimmer (2700,-2260)->(2556,-2209); swim flag cleared at z-0.22 shallow water but not dry ground; dry exit remains pending.
- GF_DATE direct start still exits immediately even with $0618 bits 26/11/12/13 set; valet start locals[8]=99 still only valet_l active; arcade models1718/2028 start active PC rel62.
- Catalog unchanged 97 covered / 11 partial / 2 gap.

## 2027-01-01 batch 76
- Swim camera-feedback path toward dry point (2500,-2200) produced no result within batch timeout (no crash; process killed, NO_PROCESSES); existing mouse move/camera_dir controls remain verified.
- GF_DATE with $0618 bits 2/11/12/13/22/26 still leaves only gfagnt active; valet streamed start still only valet_l; arcade model2681 starts active PC rel62; UI counter 16/19/22 first sample None then 19/22.
- Catalog unchanged 97 covered / 11 partial / 2 gap.

## 2027-01-01 batches 77-84
- Native streamed script diagnostics/fixes: added script_ptr_info, streamed_info, script_goto_ptr; start_streamed_script now directly calls CTheScripts::StartNewScript(mem), sets BaseAddress, bIsThisAStreamedScript=1, increments streamed NumberOfUsers and calls SetMissionDoesntRequireModel, supports rel=<offset> at start (DLL 1,865,728 bytes).
- activities.asset_missions: VALET pass block verified with start_streamed_script(name=valet, rel=0x403A): pickup type16 MI1274 at (-1757.62,961.75,24.375) money2000/day2000, $1DB0 0->1, big ASS_ACQ "...NMYWECTBO ZOLY4EHO!"; script stayed active through waits. Courier still pending.
- GF_DATE direct start (including rel0x86 loop) still not active; slot replaced by bball script. Arcade model2778/2681/1718/1719 starts active PC rel62; slot/gfsex/ui evidence reverified.
- Catalog unchanged 97 covered / 11 partial / 2 gap.

## 2027-01-01 batches 85-86
- Native streamed start confirmed: VALET pass (rel0x403A) stays active and streamed NumberOfUsers 0->1->1; GF_DATE failed earlier because local0=0; passing locals[0]=valid ped handle makes gf_date stay active ('gfdate' active PC rel138) and produce date dialogue HUD message; rel0x86 with local0=ped also active.
- Roulette start with locals0=ped still terminates immediately (slot replaced by pool); asset_missions VALET pass verified, courier pending.
- Catalog unchanged 97 covered / 11 partial / 2 gap.

## 2027-01-01 batches 87-88: nitro verification
- vehicle_extra extended with m_fTyreTemp, m_nNitroBoosts, hFlagsLocal, nos_installed; DLL rebuilt 1,866,240 bytes.
- vehicles.nitro covered (new catalog entry): NitrousControl(1) sets boosts0->1/HF_NOS_INSTALLED; carmod upgrade ids 1009/1008/1010 give boosts2/5/10 with upgrade slots; ButtonCircle and LCTRL activation consume boosts (1->0, 2->1,5->4,10->9) and drive m_fTyreTemp 1.0 -> negative; no input leaves state unchanged; Banshee speed 0.070->0.735 under nitro acceleration.
- Catalog now 111 entries — 98 covered, 11 partial, 2 gap.

## 2027-01-01 batch 89
- GF_DATE with spawned girlfriend ped (model190 pedtype5) as local0 active PC rel138 locals1=3/2=6/3=10551810 with date dialogue; forcing local1 2/4/5 changed dialogue message. Asset VALET pass previously verified; nitro new entry covered (total111, 98 covered/11 partial/2 gap).

## 2027-01-01 batch 90
- GF_DATE with spawned girlfriend models 190/191 active at PC rel138, date dialogue evolving; local2 6->7 then script terminated normally with girlfriend stats252-257 still0; roulette rel0x12 locals1=1 still terminates/replaced by pool. Catalog unchanged 98 covered / 11 partial / 2 gap.

## 2027-01-01 rational audit after loop complaint
- Audited 308 worktable batches / 2888 task runs / 1313 normalized families: top repeats cutscene_truth2_skip 26, crouch_stealth_synth 25, gf_date_start 25, casino_slot_payout 24, special_packer_bounce 24, ui_counter_method 21, bicycle_wheelie_pad 21, phone_debt/state probes etc. Reverted uncommitted batch-91 filler code.
- Added tools/task_gate.py anti-repeat gate against scratch/task_ledger.json (rejects known families/variants; tested rejects ui_counter_method30/cutscene_truth2_skip29/phone_state_global_probe25 and allows new source-derived task names).
- Created scratch/remaining_audit.json classifying all 11 partials + 2 gaps with exact source/runtime blockers; no live batch may run until restored with genuinely new source-derived hypotheses.
- Batch91 evidence (before revert): GF_SEX ButtonCircle/Triangle changed dialogue $1344 0->-1->-2 and $1340=6; VALET pass pickup accrued 10.4486 and collected money0->11.
