## Adaptive working agreement (latest user direction, persistent)

- **Iterative / adaptive development.** After every probe, campaign or failure, inspect the real evidence, fix the root cause, and turn repeated patterns into reusable toolkit commands, helpers, campaigns or docs. Do not repeat the same manual thinking; keep a running log of fixes, learnings, suspects and timeboxes.
- **Never start hours-long or unbounded jobs.** Every command, probe and background job must have a short bounded timeout and cleanup. No stale game, server or background process may remain. If a problem resists focused attempts or its timebox expires, log it clearly, switch to another task and revisit later.
- **No single-job blocking.** Decompose work into independent tasks and run multiple lanes/instances in parallel (12 concurrent game instances is the absolute minimum per batch while the user is not playing; cap 12), diversifying areas/tasks. A lane failure must not halt other lanes; collect per-lane evidence and timeouts.
- **Distribute independent checks across all 12 instances (2026-12-31).** Never launch one game when multiple independent mechanics checks are pending: split the work into 12 concurrent lanes (12 is the absolute minimum batch size; unique ports, no cross-lane kills), run different tasks or explicit shards in parallel, and collect all evidence. Single-instance runs are allowed only for an inherently single-client follow-up after parallel triage, or a root-cause repro with the parallel siblings logged; record the reason.
- **Push to Git early and often.** Commit and push each verified slice before context grows or compaction can happen; never rely on conversation memory. Use the required attribution sentence on every commit and PR, and run the required builds/checks before each commit.
- **Keep docs and logs current during work.** Record evidence paths, root causes, fixes, remaining gaps and next adaptive steps in project docs/logs so a fresh session can resume without repeating work.
- **Verify with real runs.** Quote actual check output; mark anything not directly observed as unverified and name what would prove it. Never touch the user's original game folder or saves; tests use isolated test directories and restore configs.
- **Protect and clean the environment.** Kill launched processes in `finally`; after a batch, `tasklist` must match only the still-active tasks (normally zero), respecting the user's instance limit and memory.
- **Keep a living adaptive roadmap.** Update priorities when new failures or discoveries appear instead of sticking to a stale linear plan.
- **Timeout units and hard cap (incident 2026-12-31).** Tool/bash timeouts are in **seconds** in this environment; a number like `180000` means ~50 hours. Never pass large raw numbers. Cap ordinary commands at 120 s (maximum 180 s), streamed/parallel jobs at <=5 minutes with per-lane timeouts, and verify no child processes remain. An accidental hours-long timeout is an incident: kill/verify children, log it, and fix the helper.
- **Successor-goal survival rule.** When the current objective list is complete, do not stop: run a fresh inventory for overlooked GTA SA/sa_modern/SA:COOP mechanics and create a new successor goal before closure so work survives chat compaction and continues beyond one list. Record all gaps/evidence in persistent roadmap/log files.


- **Adjust the goal and catalog immediately when the user adds scope.** Update the active goal objective, mechanics.json, ROADMAP.md and workflow rules rather than silently keeping an outdated plan.

- **Mandatory parallel dispatcher (2026-12-31):** every batch of independent single-game mechanics checks MUST be launched through `python tools/parallel_batch.py --script tools/<campaign>.py --tasks <distinct tasks>` (or `tools/campaign_parallel.py` for supported tasks). The dispatcher requires 12 concurrent lanes (refusing fewer unless `--allow-single --reason` is given for inherently exclusive work), caps at 12 concurrent instances, uses distinct ports, prepares/restores one test `sa.ini`, kills timed-out lanes/new gta processes and writes `runtime/worktable_*.jsonl`. While thinking through one mechanic, keep other lanes running; never block one workflow on another.
- **Deterministic synthesis over difficult input sequences (2027-01-01).** When a mechanic requires a hard-to-reproduce moving-NPC/fight/timing input sequence, do not cycle on input timing. Use game-native script/VM/state operations to synthesize the required precondition or outcome (e.g. set opponent health to 0/complete objective through script commands, invoke the game opcode/branch directly), then verify the game's own resulting logic/reward/flags. Reserve input simulation for simple fixed UI/vehicle interactions. Record the synthesized method and observed result in evidence.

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

## Regression synthesis from live failures — 2027-01-02

Every user-reported crash, visual defect or gameplay regression must be synthesized into a permanent test
before the fix is considered done. Do not rely on "no crash" or count-only checks: synthesize the failing
category (non-empty pointer arrays/structures, remote paths, Windows x64 by-value/CVector and sret ABI,
geometry/state semantics), add a semantic assertion to a permanent scenario/campaign, and prove fail-before
pass-after where practical. Update docs/state, run the real checks, and commit/push. See
`docs/REGRESSION_SYNTHESIS.md`. Run `tools/check_layout_contract.py` after layout/symbol changes (51 class
sizes / 119 field offsets contract for sa_modern v0.5.0). Run the SA:COOP `tools/modern/abi_audit.py` and `tools/modern/deep_audit.py` gates after touching hooks, x64 ABI signatures or layout macros; test the real gameplay path that calls the hook or menu action, not a script/teleport shortcut.


## Code-first causal whole-system study — 2027-01-02 (HARD, persistent)

A game is finite code: every mechanic has producers, triggers/conditions, data model, consumers,
collisions and failure modes. Never leave a path in the shadows or replace analysis with
brute-force human-input imitation.

- **Map before probing.** Keep a machine-readable causal map of the live code: protocol
  messages with every handler/writer, module classes and override chains, hooks/redirects, UI and
  TestBot actions, semantic checks, save blocks and serialization structures. For the target
  subsystem write the full chain (`UI/script/peer -> sender -> handler/validator -> state ->
  game call/hook -> serializer -> receiver -> loader -> apply -> renderer`) and enumerate all
  supported values/types/ranges before choosing a test.
- **Treat every transfer/save boundary as hostile input.** Decompose the format from source
  (block layout, field offsets, counts, enum/table IDs, optional legacy fields), mutate every
  meaningful field at boundaries, validate through the real security check, and load representative
  accepted variants in isolated games. Host world saves and partner profiles are remote input; a
  field that exists in the format must be inventoried, not discovered by accident later.
- **Check visual/geometry semantics against the game's formulas.** Radar arrows, markers, blips,
  camera and waypoint directions get direction/tolerance assertions against actual remote
  positions, headings and movement, not just "no crash".
- **Operations coverage is finite.** Every supported COOP operation (money sync/gift, weapon
  gift, player menu gifts/voice, vehicles/peds/objects, pickups/tags, garages, missions, saves,
  animations/emotes, etc.) needs a mapped chain and a permanent semantic test or an explicit
  documented blocker. Generate the untested-TestBot-command and protocol-gap list from the map
  instead of guessing.
- **Synthesize preconditions, don't brute-force.** Use the game's script VM, memory state,
  network messages or existing TestBot commands to create exact preconditions and verify the
  game's own resulting logic; reserve input simulation for simple fixed UI/vehicle interactions.
- **Optimise existing solutions.** Extend the existing map, ledger and regression suite rather
  than duplicating probes; record new generalized defect classes and static guards.
- Artifacts: SA:COOP `docs/CODE_FIRST_CAUSAL_STUDY.md`, `docs/CODE_MAP.{json,md}`,
  `docs/SAVE_FORMAT.{json,md}`, `tools/modern/causal_map.py`, `tools/modern/save_format.py`,
  `tools/modern/deep_audit.py`.
