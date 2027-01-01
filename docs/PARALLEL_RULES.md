# Parallel verification rules

These rules are mandatory for every automated multi-instance run:

1. **No idle instances.** Every running game process must have a concrete, currently executing verification task. A finished, failed, crashed or unused window must be terminated immediately; never leave stale or idle game processes in the background.
2. **One activity per lane.** Each lane runs a different base task from `DIVERSE_TASKS` (or a distinct explicit shard via `--allow-shards` with `--allow-shards` only for huge element groups). Reject duplicate activities.
3. **Keep going when one task fails.** A crash or failure in one lane must never stop the remaining lanes. Isolate the failed lane, record its exact stage and timestamp in the work table, terminate its process, and use other lanes to continue independent checks. Retry a crashed operation only after fixing or isolating it.
4. **Release slots immediately.** `campaign_parallel.py` terminates each lane process in its `finally` block as soon as the lane ends; it has no keep-idle option. After any run, `tasklist | grep -ci gta_sa` must equal the number of active tasks (normally 0 when the run has finished).
5. **Work table is the source of truth.** Every lane must end in `done`, `failed` or `error` with timestamps; a `running` lane without a live process is an incident to clean up.
6. **Failure recovery.** If a task crashes the game, relaunch a fresh instance only for a new/resumed verification attempt, not as an idle replacement; quarantine/move crash artifacts from the test user folder first (`gt.archive_crash_reports`).
7. **Memory/VRAM pressure.** Reduce concurrency to 3 or 2 instances only if real memory pressure causes failures; always use 12 distinct lanes (absolute user minimum per batch; never fewer than 12 unless an explicit --allow-single --reason is recorded; never exceed 12 concurrent test game instances).
8. **Verify the workspace is clean.** After a campaign batch, terminate any leftover game processes and remove/move test crash files before the next batch.

9. **Adaptive rule.** Learn from each run: turn repeated failures into toolkit helpers/commands or campaign fixes before rerunning; never block the whole batch on one lane, and use short per-step timeouts with explicit cleanup.
10. **Push before context risk.** Commit/push each verified slice (with attribution sentence) before long runs or context growth; never assume work survives compaction.

11. **Use all 12 lanes for independent checks (user direction 2026-12-31).** Do not probe one instance while other
    independent mechanics checks are waiting. Split into up to 12 concurrent lanes with diverse tasks or explicit shards,
    unique ports and per-lane cleanup; launch failures must not stop other lanes. Single-instance runs need a logged
    reason (inherently single-client follow-up or root-cause repro after a parallel batch).
12. **Every new user-requested mechanic goes into `mechanics.json` and `docs/ROADMAP.md` at once**, and the active goal is
    adjusted if the scope changed. Avoid hidden TODO lists in chat only.
13. **Wait for the new game's intro before camera/vehicle checks.** After `wait_freeplay`, wait ~1.5 s, call
    `skip_prologue` again and confirm free play; otherwise a late-starting intro cutscene can take the camera/player
    into `MODE_FLYBY` and produce false camera failures under parallel load.
14. **Dismiss each instance's Device Selection dialog** (`gt.accept_device_selection()`) while waiting for the frontend;
    toolkit `new_game` alone does nothing while that modal dialog blocks the game.

15. **Use the mandatory dispatcher (`tools/parallel_batch.py`) for every independent single-game batch.** It
    refuses a one-lane batch until `--allow-single --reason` is supplied, caps at 12 lanes, assigns distinct ports,
    prepares and restores `sa.ini`, kills timed-out lanes and any gta_sa processes they started, and writes a
    worktable. Campaign scripts must accept `--task --port --game-dir --dll --runtime`. Do not hand-roll a one-off
    single-game probe when multiple checks are pending; use the dispatcher with distinct tasks or explicit shards.
16. **Keep workflows concurrent while analysing a failure.** If a lane fails, the other 11 lanes keep running; fix and
    retry the failed lane separately after the batch, never killing sibling lanes.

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

17. **Regression synthesis from live failures (2027-01-02).** Any crash or user-visible defect must be
    converted into a permanent synthesized test/campaign check with a semantic assertion (not merely no-crash or
    node count), proven fail-before/pass-after where practical, and recorded in docs/state. For layout/ABI
    bugs, use at least two live elements for pointer arrays/structs and check Windows x64 value/sret signatures;
    run `tools/check_layout_contract.py` and the SA:COOP layout audit as applicable. See
    `docs/REGRESSION_SYNTHESIS.md`.
