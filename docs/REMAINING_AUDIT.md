# Remaining mechanics audit (post-loop policy)

Policy: no live game batch unless 12 genuinely distinct, source-derived tests exist; run `tools/task_gate.py <tasks...>` against `scratch/task_ledger.json` first. One live attempt per new source hypothesis; record exact blocker instead of retrying.

| ID | Classification | Exact blocker / next source hypothesis |
|---|---|---|
| `player.swim` | blocked | TASK_SWIM_TO_COORD is pad-only for player (TaskPlayer.cpp ProcessControlInput); camera steering works via mouse_set(dx,dy)+camera_dir, but known wet/dry boundary points are steep (dry z13.55). Previous feedback loop timed out. Need a non-repeating source-derived swim exit (CWaterLevel/beach slope) before another live attempt. |
| `player.crouch_stealth` | source-audited/blocked | Ducking sets bIsDucking, -18 dB footsteps, camera height/aim differences, prevents some weapon knockdown (Events.cpp/Ped.cpp). Runtime duck toggle+movement verified; remaining noise-detection threshold has no clean script-visible assertion without new AI-event introspection. |
| `phone.gf_dates` | active/blocked-outcomes | gf_date stays active with local0=valid ped (models190/191), PC rel138, evolving dialogue and local2 cycling 0/1/2/6->7; normal exit observed. Full meal/dance/gift/plaque outcomes require entry-exit/date-state gates (disasm gf_date 0x4e57/0x5062/0x68d1) not yet synthesized; do not repeat start-only probes. |
| `activities.casino` | partial/blocked-settlement | Blackjack payout verified (money+3/stat35+2), slot payout branch verified via rel0x0A8D (+500 money/stat37/stat38), WOF prompt maxbet scales with stat81; roulette start terminates immediately even locals1=1 rel0x12; WOF payout goto crashed script.cpp:4011. Do not recheck prompts/slot. |
| `activities.arcade` | blocked | brain_list 7 entries models...; start_brain creates anchor/local0 object and active arcade scripts, but PC stays at rel0x3E (and_or after wait) and $0B10=-1; repeated prompt/Triangle probes exhausted. Need source audit of why streamed brain script PC is not advancing or object model/UsedObjectArray mapping. |
| `activities.races_jobs` | blocked | valet/pimp/kickstart starts seen; completion reward branches require script-specific objective synthesis (KICKSTA etc). No new source hypothesis queued. |
| `coop.audio_voice` | blocked-external | Voice strip pct state verified (75/50); actual voice-packet audio mixing requires two-client SA:COOP audio harness, not a single-player script/state check. |
| `activities.side_missions` | blocked | Starts and big completion strings captured; full objectives/rewards require multi-step mission script synthesis; no new gate located. |
| `activities.ui_bars_arrows` | blocked-visual | DNC_001 counters/timers live updates verified; visual arrow prompts/noise bar need rendering/capture assertion rather than repeated counter-value writes. |
| `phone.gf_situations` | active/blocked-outcomes | GF_SEX active with locals; local1>0 sets $1304=40 else50 and $1308=1; input test: ButtonCircle sets $1344 0->-1 and Control mood $1340=6; ButtonTriangle sets $1344 -1->-2. Rejection/jealousy/enjoy outcome branch final state not yet identified; do not repeat local1 only probes. |
| `activities.asset_missions` | partial-courier | TRUCK/QUARRY/VALET pass + natural revenue pickups verified; VALET pass rel0x403A creates pickup (-1757.62,961.75,24.375) type16 MI1274 money/day2000, accrues value10.4486 then collects money0->11. Courier mission completion remains pending; no courier script identified yet. |
| `missions.natural` | gap-blocked | Forced mission launch verified; natural story/phone trigger progression requires main.scm flow/openup/save-state synthesis not yet mapped. No more blind launch/terminate probes. |
| `cutscenes.failed_completed` | gap-blocked | Truth fat rejection/Big Smoke weight call and full mission fail/complete cutscene branches require specific mission/trigger state; TRUTH1/TRUTH2 skip repeated 52x without closing. Do not repeat skip probes. |

Catalog: 111 entries — 98 covered, 11 partial, 2 gaps. All 13 unresolved items are classified above; no blind retry is queued.
