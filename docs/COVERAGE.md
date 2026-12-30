# Mechanics coverage matrix

This is the live tracker for the requested "all GTA San Andreas mechanics" automation goal. `[x]` verified in the
toolkit; `[~]` partial; `[ ]` planned.

| Area | Status | Notes / next step |
|---|---|---|
| Foundation: independent in-process control, no keyboard/mouse | [x] | TCP line protocol, window-thread dispatch, Python injector, timed smoke log |
| Foundation: generic SCM opcode execution | [x] | 2,638-name opcode table; `ScriptBuilder`; smoke verified SET_CHAR_HEADING |
| Foundation: metadata-driven symbols/layouts | [x] | 47k symbols, 3,346 classes; fallback paths and env overrides |
| Player state / teleport / health / heading | [x] | Native commands verified in smoke |
| Weapons: give/select/load model | [x] | API commands; all 47 `eWeaponType` values (0..46) given, selected and active type verified (47/47 PASS, 11.3 s, `tools/campaign_weapons.py`); state returns slot/type/clip/total. Next: firing effects, skills, icons, damage/animations |
| Peds / skins / models | [~] | `spawn_ped`, `delete_ped`; skin/custom model enumeration next |
| Vehicles spawn/delete/warp | [~] | `spawn_vehicle`, `delete_vehicle`, `warp_vehicle`; all models/colors/handling/tuning next |
| Pickups/objects | [~] | `spawn_pickup`, `spawn_object`, delete; all pickup types and interactions next |
| Interiors (all entry exits + glowing upside-down triangle markers) | [x] | `entry_exits` reads live pool (384 entries; 154 interior destinations); `enter_interior` verified over **all 154 interior entries** in `tools/campaign_interiors.py` (154/154 PASS, 28.1 s, 0 failures); `interior_markers` places/refreshes nearest 32 yellow cones via `PlaceMarkerCone` (marker batches tested). Multi-cluster marker sweep / screenshots optional polish |
| All animations | [ ] | enumerate `animgrp.dat`/IFP blocks, play each via `CAnimManager` |
| All ped skins/models | [ ] | enumerate `peds.ide`, spawn/dress, verify |
| All vehicles | [ ] | enumerate `vehicles.ide/default.ide`, spawn/drive/verify |
| All tuning variations | [ ] | `carmods.dat`, colours, wheels, spoilers, nitro, nos, hydraulics, verify mod slots |
| Side quests | [ ] | enumerate mission scripts/side jobs, start via mission script runner, timed logs |
| Interactive objects (vending/arcade/etc.) | [ ] | map objects/models/scripts, trigger/verify effects |
| All missions | [ ] | script index discovery, start via mission script; tracked runs |
| Haircuts & CJ clothes | [ ] | barber/clothes data + direct apply/inspect |
| Planes / gravity / axis probes | [ ] | direct memory module to freeze gravity/motion and inspect axes |
| Multiplayer-related mechanics | [ ] | integrate optional SA:COOP launch/state probes without coupling repos |
| Timed verification runner & crash tracking | [~] | JSONL `smoke_basic.py` with elapsed per stage; crash artifact collection and full campaign next |
| Own docs | [x] | README, architecture, commands, coverage, timed runner |
