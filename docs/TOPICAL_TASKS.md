# Topical task decomposition of the 12 pre-v0.5.0 audit leftovers

Source: the 2027-01-01 post-loop rational audit before the sa_modern v0.5.0 upstream port
(`mechanics.json`, `docs/ROADMAP.md`, `docs/REMAINING_AUDIT.md`, `scratch/remaining_audit.json`).
Catalog: **111 entries — 99 covered, 10 partial, 2 gaps**. The evidence below is historical v0.4.0
audit evidence and must be re-verified on active **sa_modern v0.5.0** (`test_game_x64_v050`) before
new live probes. Full historical evidence is preserved in `mechanics.json` and `REMAINING_AUDIT.md`.

**2027-01-02 user feedback — swimming:** extensive live swimming did not crash. The missing natural
wet-to-dry exit (`player.swim`) is **not required for stability / crash-freedom** and is retired from
stability goals (kept in the catalog as partial only for completeness if ever requested).

## Topical tasks

### T-01 — Casino settlement (roulette / OTB / Wheel of Fortune)
Entries: `activities.casino` (partial), plus the WOF payout `script_goto` crash blocker.

Already verified (do not redo): slot local0x0E bet100 money 50000→49900/stat35+100; WOF prompt max
bet $100 and table round 50000→49988; blackjack high-skill payout 49999→50002 (+3), stat35
1000→1002, locals0x21=2, globals 8FA0=2/8FA8=-1/8FB0=1; slot payout branch rel0x0A8D with
`$351C=500` → money 50000→50500, stat37 0→500, stat38 0→500; roulette start precondition: local0
must be an object with `StreamedScriptBrainToLoad` pointing to an `OBJECT_STREAMED` brain entry;
`start_brain(model=1978,start_script=0)` keeps roulette index63 active at rel931.

Blockers: WOF payout `script_goto` crashed `script.cpp:4011`; roulette direct payout jump rel0x13B6
crashed in cleanup `gosub -815` because setup was skipped; roulette/OTB/WOF settlement unverified.

Next source step: analyze the complete roulette setup/betting branch around rel931/rel0x13B6 without
jumping over initialization; find a safe WOF payout entry path. Exit: one roulette, OTB, or WOF
settlement payout verified with downstream money/stat/message evidence.

### T-02 — Girlfriend date and situation scripts (`GFDATE` / `GFSEX`)
Entries: `phone.gf_dates` (partial), `phone.gf_situations` (partial).

Already verified: `gf_date` starts active with valid local0 ped (models 190/191), stays at PC rel138
with local state/dialogue evolving; local1 values 0/1/2/4/5 change date dialogue; local2 cycled
2/6→7 and script terminated normally; earlier starts with locals0=0 exited/replaced; direct rel0x86
with valid ped stayed active; relationship stat subroutine rel0x6910 verified with all six girlfriend
array cells 0x59C..0x5B0=200 (live `$0614` changes per frame): stat252 0→100, cell capped 100, script
stayed active; `gf_sex` active with locals: local1>0 sets `$1304=40` else 50, `$1308=1/$130C=1` over
4.2s, `gfagnt` active; ButtonCircle sets `$1344 0→-1` and Control mood `$1340=6`; ButtonTriangle sets
`$1344 -1→-2`.

Blockers: GFDATE meal/dance/gift/plaque entry-exit/date-state gates at rel0x4E57/0x5062 not synthesized;
GFSEX rejection/enjoy/jealousy final branch not identified; do not repeat start-only/local1-only probes.

Next source step: map GFDATE outcome gates rel0x4E57/0x5062; map GFSEX `$1344` dialogue states
(-1/-2/286/288/289/291) and `$1340`/`$1348` transitions to an ending. Exit: one date outcome changes
expected stat/money/message; one GFSEX branch reaches its final state/message.

### T-03 — Arcade brain-script activation
Entry: `activities.arcade` (partial).

Already verified: brain_list has 7 arcade entries (streamed_index2) with ped models
2872/2779/2778/2681/2028/1718/1719 range4; start_brain creates anchor/local0 object and active
streamed arcade scripts at PC rel62 (notes: rel0x3E / and_or after wait); local0 holds object handle;
prompt `DUAL_A` observed; Triangle clears help; `$0B10` remains -1 even with `$0664=0/$0618=0` and
safe offsets; models 1718/1719/2028/2681 tested; single-lane `arcade_runtime_fields_probe` timed out
at 70s with empty lane log/no crash, no field data.

Blocker: why the streamed brain script PC does not advance, or object model/`UsedObjectArray` mapping.
Next source step: audit `StartNewBrain`/`CTheScripts::Process` and `UsedObjectArray` mapping for the 7
models before any launch. Exit: one source-derived script jump/object state starts a minigame and sets
`$0B10` (with downstream game evidence, not just prompt).

### T-04 — Natural story progression and failed/completed mission cutscenes
Entries: `missions.natural` (gap), `cutscenes.failed_completed` (gap).

Already verified: forced mission launch works; WASTED big `ZOTPA4EHO` + hospital respawn + mission
termination captured; BUYPRO1 completion captured active mission134, big `CO6CTBEHHOCTJ KYZLEHA!`,
passed tune/cleanup. TRUTH1/TRUTH2 skip probes repeated 52x without closing a branch.

Blockers: natural story/phone trigger progression and teardown crashes require main.scm
flow/openup/save-state synthesis not yet mapped; Truth fat rejection/Big Smoke weight call and full
mission fail/complete cutscene branches require exact mission/trigger state; no more blind
launch/terminate or skip probes.

Next source step: map main.scm `flow`/`openup` mission-trigger globals and save state; locate exact
trigger conditions for the Truth/Big Smoke fail/complete cutscene branches. Exit: one natural trigger
starts without forced launch and completes/tears down; one specified cutscene branch captured with
pre/post state.

### T-05 — Side activities, races/jobs and visual UI indicators
Entries: `activities.races_jobs` (partial), `activities.side_missions` (partial),
`activities.ui_bars_arrows` (partial).

Already verified: side-mission starts from R3: taxi420, paramedic416, fire407, vigilante596-599/Hunter425,
pimping575, burglary609; HUD/globals change; `side_jobs_more` 12 lanes: TRUCK/QUARRY/BLOOD/FREIGHT/
KICKSTA/POOL2/LOWR active mission scripts and VALET streamed initialization; SA:COOP host Taxi
invite/accept/join verified; valet streamed index73 active `valet_l`; pimp mission127 HUD big
`0 N3 10 CBODOK YDA4HS!`; kickstart attempts stuck intro/red-spot statistics 0; DNC_001 live counter
sequences 3/6/9, 4/7/11, 6/9/13, 5/8/12, 7/10/14, 2/5/8 and timer 02:02→02:01; BURGJB BURG52 timer +
BURG51 counter; batch76 16/19/22 had first sample None then 19/22.

Blockers: races/jobs and side-mission completion reward branches need script-specific multi-step
objective synthesis (KICKSTA etc); visual arrow prompts/noise bar need rendering/capture assertion
rather than repeated counter writes.

Next source step: pick one script-specific objective/reward chain (e.g. KICKSTA) and synthesize its
objective sequence; add a frame/state capture assertion for DNC/arrow/noise HUD. Exit: one race/job
completion reward verified; one full standalone and one COOP side-mission reward verified; one visual
indicator observed in a captured frame/state.

### T-06 — Crouch/stealth noise threshold (swim retired)
Entries: `player.crouch_stealth` (partial); `player.swim` retired from stability scope per user
2027-01-02 feedback.

Already verified for stealth: ShockButtonL duck true/false; crouch+stick movement 4-6m; batch68
standing 5.97m vs crouched 6.06m over 1.2s (no speed reduction); crouch toggle on/off and
crouch+movement stays ducked; source: bIsDucking, -18 dB footsteps, camera height/aim differences,
prevents some weapon knockdown (Events.cpp/Ped.cpp). Blocker: noise-detection threshold has no clean
script-visible assertion without new AI-event introspection.

Next source step: identify an AI-event/detection callback or event queue observable for crouched vs
standing noise. Exit: an observable crouched-vs-standing detection/noise event difference.

Historical `player.swim` evidence (for completeness only): wet points (2700,-2300)/(2700,-2260)/(3000,-2200)
swim true after >1.6s; dry point (2700,-2250,z13.55) steep; TASK_SWIM_TO_COORD pad-only; LeftStickY=-255
moved ~3.6m/s; camera_set Front failed; mouse_set + camera_dir steering worked (heading -1.71→0,
pos 2700,-2260→2556,-2209); shallow z-0.22 non-swim, natural dry exit pending; batch76 feedback loop
timed out with no crash. User 2027-01-02: extensive swimming no crash, natural wet-to-dry exit not needed.

### T-07 — Two-client SA:COOP voice audio mixing
Entry: `coop.audio_voice` (partial/blocked-external).

Already verified: voice strip percentage state (75 host / 50 partner). Blocker: actual voice-packet
audio mixing needs a two-client SA:COOP audio harness, not single-player script/state checks. Next:
build/instrument a two-client capture comparing peer voice packet level with strip volume. Exit:
speaking peer audio reliably attenuates/mixes per voice strip.

## Additional open issues / retained blockers (not part of the 12 catalog entries)

- **WOF payout path**: `script_goto` crashed `script.cpp:4011` (also covered in T-01).
- **RC cars camera-only**: retained historical blocker; no further detail in current audit docs.
- **CESAR1 forced on-foot crash**: PR #6182 merged null guard for
  `CPools::GetVehiclePool().GetIndex(nullptr)` in `STORE_CAR_CHAR_IS_IN`/`NO_SAVE`; raw forced on-foot
  launch then reaches `SET_CAR_COORDINATES(-1)` null vehicle / further script-state crash. In-vehicle
  workaround remains required for that launch mode; 151/151 mission scripts verified with it.
- **Legacy SteamJoin adapter**: legacy CRT startup patch and dynamic D3D9 adapter vtable swap are
  legacy-only; on x64 `SteamJoin` logs that Steam starts with the first menu and the modern display
  path applies `WindowMode=windowed` through `sa.ini`.
- **`tools/re/scm_disasm.py` unusable**: retained tooling blocker; local scratch `disasm_fixed.py`
  exists but old committed tool path is not present/working.
- **Marker batch limit 32**: toolkit `campaign_interior_markers.py` batch mode places the nearest 32
  marker cones per batch (not a SA:COOP gameplay blocker).
- **Modded-main `FitScriptSpace` resize**: unsupported by the x64 `ScriptSpace` catalog mapping;
  documented in `repos/sa_coop/docs/MODERN_V0.5.md` and `DEFECT_AUDIT.md`.
- **Reviewed ABI-sensitive hooks without dedicated runtime regression**: `0x6D7C90` InflictDamage,
  `0x737C80` AddProjectile, `0x737C00` RemoveNotAdd, `0x6F7550` CreateMissionTrain, `0x442060`
  RestorePlayerStuffDuringResurrection, `0x441E10` IsPlayerAllowedToGoInThisDirection.
- **Audit-only fixes not exercised by targeted runtime scenarios**: missing-animation door fallback
  (`DoorAnimInMemory`), phone-host map-edit undo, building-swap/hidden-entity undo paths.
- **Current DEFECT_AUDIT residual risks**: 10 partial/2 gap catalog rediscovery, modded-main
  `FitScriptSpace`, clang-analyzer is offline-only, RenderWare/Vorbis signatures are header-derived.

## Suggested goal seed after compaction

"Re-verify the 12 historical (v0.4.0 audit) leftovers on active sa_modern v0.5.0 and work the topical
tasks T-01..T-07 above source-first: rebuild the missing script/code chains in main.scm/streamed
scripts/game code, derive exact preconditions from source, use task_gate/ledger, no blind probes or
filler lanes, add permanent semantic regression/visual checks with fail-before/pass-after evidence,
and keep `player.swim` out of stability scope per the user's 2027-01-02 extensive-swimming result."
