> **Active runtime target: sa_modern v0.5.0 x64** (`test_game_x64_v050`, SHA-256 `0ecdc6be3952128f7128e360977aff49548f51c66819f4da8c81e81e64427433`).
> **Legacy 32-bit target:** `test_game_legacy`.
> **Archived:** sa_modern v0.4.0 installations, downloads and reports moved to `archive_v0.4.0/`; do not run new mechanics work there.
> **Continuation rule:** the 12 unresolved entries below were audited against v0.4.0; re-verify them on the v0.5.0 environment before extending mechanics evidence, and label any historical v0.4.0 evidence explicitly.

# Roadmap — remaining partials and gaps

This roadmap is the 12 unresolved catalog entries from `mechanics.json` (111 entries: 99 covered, 10 partial, 2 gaps). Covered mechanics are not repeated here. Detailed evidence and blockers live in `docs/REMAINING_AUDIT.md` and `scratch/remaining_audit.json`; grouped topical tasks for a successor goal are in `docs/TOPICAL_TASKS.md`.

## Working rules

1. No live game batch until every planned lane is a genuinely distinct, source-derived test. If fewer than 12 exist, do offline source/script analysis.
2. Run `tools/task_gate.py <task names...>` against `scratch/task_ledger.json` before any launch; repeated families and numbered probes are rejected.
3. One live attempt per new source hypothesis. If it fails/inconclusive, record the exact blocker and stop retrying unless new source evidence appears.
4. Never pad 12 lanes with proof rechecks or renamed variants. No live batch is currently queued.
5. Acceptance means downstream game logic/state/reward/UI evidence, not just a prompt or state read.
6. Every live crash/visual failure must become a permanent synthesized regression check (semantic assertion, not only no-crash/count) per `docs/REGRESSION_SYNTHESIS.md`; layout/ABI fixes must also pass `tools/check_layout_contract.py` and the SA:COOP audit.

## Priority 1 — offline source gates to derive next single tests

| Entry | Status | What is still missing | Next source step (offline first) | Exit criterion |
|---|---|---|---|---|
| `activities.arcade` | partial | Arcade minigame start; active streamed `arcade` scripts stay at PC rel `0x3E`, `$0B10=-1` | Audit `StartNewBrain`/`CTheScripts::Process` path and `UsedObjectArray` mapping for models 2872/2778/2779/2681/2028/1718/1719 | One source-derived script jump/object state that starts a minigame and sets `$0B10` |
| `phone.gf_dates` | partial | Meal/dance/gift/plaque outcomes | Relationship stat path verified (stat252=100 via rel0x6910); analyze `GFDATE` date gates at rel `0x4E57`, `0x5062` for meal/dance/gift/plaque outcomes | One date outcome changes expected stat/money/message |
| `phone.gf_situations` | partial | Rejection/enjoy/jealousy final branch outcomes | Map `GFSEX` `$1344` dialogue (`-1/-2/286/288/289/291`) and `$1340/$1348` state transitions to an ending | One branch reaches its final state/message |
| `activities.casino` | partial | Roulette/OTB/WOF settlement | Roulette active via brain-object local0 (rel931); analyze full setup/betting branch instead of direct payout jump (crashed cleanup gosub); safe WOF payout entry pending | One roulette or OTB or WOF settlement payout verified |
| `missions.natural` | **gap** | Natural story/phone trigger progression, teardown, rewards | Map `main.scm` `flow`/`openup` mission-trigger globals and save state | One natural mission trigger starts without forced launch and completes/tears down |
| `cutscenes.failed_completed` | **gap** | Truth fat rejection, Big Smoke weight call, mission fail/complete branches | Locate exact trigger conditions in main/phone/script state | One specified branch captured with pre/post state |

## Priority 2 — source/data or platform blocked

| Entry | Status | What is still missing | Blocker / prerequisite | Exit criterion |
|---|---|---|---|---|
| `player.swim` | partial (retired from stability) | Natural wet-to-dry exit/climb out — **user 2027-01-02: extensive swimming did not crash; not needed for stability** | Historical only: shoreline slope from `CWaterLevel`/map; dry points steep z13.55 | Only if catalog completeness is requested |
| `player.crouch_stealth` | partial | In-game noise-detection threshold behavior | No clean script-visible assertion without new AI event introspection | Crouched vs standing detection/noise event observable difference |
| `activities.races_jobs` | partial | Full race/job objective completion and rewards | Need script-specific completion synthesis (KICKSTA and others) | One race/job completion reward verified |
| `activities.side_missions` | partial | Full side-mission objectives/rewards standalone and COOP | Need multi-step mission script synthesis; starts/strings already collected | One full standalone and one COOP side-mission reward verified |
| `activities.ui_bars_arrows` | partial | Visual arrow prompts and mission noise bar rendering | Needs rendering/capture assertion, not counter-value writes | Visual indicator observed in captured frame/state |
| `coop.audio_voice` | partial | Actual voice-packet audio mixing with peer | Requires two-client SA:COOP audio harness | Speaking peer audio reliably attenuates/mixes per voice strip |

## Definition of done for this roadmap

Each of the 12 entries is either:
- **covered** with concrete downstream evidence in `mechanics.json`, or
- **blocked** with exact source/script gate, external harness requirement, or crash reason documented in `docs/REMAINING_AUDIT.md`.

No item is closed by repeated probes, prompt-only checks, or filler lanes.

## Resolved latest
- `activities.asset_missions` closed 2027-01-01: BCOUR mission 131 pass rel0x3CCC synthesis verified after fixing `launch_mission` start_rel; pickup at (1345.75,-1757.38,13), $1F20=1, ASS_ACQ.

## Resolved latest
- `phone.gf_dates` progress 2027-01-01: GFDATE relationship subroutine rel0x6910 verified via script_call_ptr with live-index-safe array fill; stat252 0→100, cell capped, script active. Remaining: meal/dance/gift/plaque outcomes.


## Resolved latest — SA:COOP x64 port to sa_modern v0.5.0
- 2027-01-01: SA:COOP `modern/integration` ported to sa_modern v0.5.0 Windows x64 (SHA-256 `0ecdc6be3952128f7128e360977aff49548f51c66819f4da8c81e81e64427433`).
- Main repo commits: `82188c5` (layout/symbol/catalog port), `56e0aae` (CStreamingInfo stride/status + x64 test harness), `915030d` (MissionCleanUp 256 slots, ProcObjectMan layout, docs), `1d3021f` (model/resource/UsedObject bounds + parallel lanes).
- Evidence: `repos/sa_coop/docs/MODERN_V0.5.md`; PR https://github.com/Karimov-Akbar/sa-coop/pull/254#issuecomment-8290527140.
- Verification: client/client64/client_test/client64_test/server/loader/launcher/injector64/dist BUILD OK; fsd/i18n ok; modern audit 0 errors (717/717 catalog, 1414 macros, 127 named refs); modern offline 0 errors/warnings; launcher test ok; all x64 runtime scenarios plus legacy smoke/features and cross-target passed; four concurrent windowed isolates (2x2 grid) passed; zero stale processes.
