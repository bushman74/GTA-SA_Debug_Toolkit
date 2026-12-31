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
