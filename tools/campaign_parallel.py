#!/usr/bin/env python3
"""Run independent mechanics campaigns in parallel on many standalone game instances.

Each lane gets its own game process, toolkit port, client connection and task; a
JSONL work table records lane status and every task event. Instances start
sequentially (new game ready before the next launch), each lane begins its task
immediately after it is ready, and task specs of the form name:index/count split
a campaign across lanes. Windows are cascaded on screen.
"""
from __future__ import annotations

import argparse, json, os, re, sys, threading, time, traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
import campaign_vehicles, campaign_peds, campaign_vehicle_enter, campaign_pickups
import campaign_tuning, campaign_all_colours, campaign_interiors, campaign_weapons
import campaign_planes, campaign_world_sweep, campaign_objects, campaign_clothes
import campaign_animations, campaign_cheats, campaign_streamed_scripts, campaign_missions
import campaign_interior_markers, campaign_cutscene_anims, campaign_vehicle_drive, campaign_vehicle_ai, campaign_vehicle_collision, campaign_train_rails, campaign_pickup_effects, campaign_objects

DEFAULT_DLL = Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll"
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(Path(__file__).resolve().parents[2] / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))

TASKS = {
    "vehicles": campaign_vehicles.run_campaign,
    "peds": campaign_peds.run_campaign,
    "vehicle_enter": campaign_vehicle_enter.run_campaign,
    "pickups": campaign_pickups.run_campaign,
    "tuning": campaign_tuning.run_campaign,
    "all_colours": campaign_all_colours.run_campaign,
    "interiors": campaign_interiors.run_campaign,
    "weapons": campaign_weapons.run_campaign,
    "planes": campaign_planes.run_campaign,
    "world_sweep": campaign_world_sweep.run_campaign,
    "objects": campaign_objects.run_campaign,
    "clothes": campaign_clothes.run_clothes,
    "haircuts": campaign_clothes.run_haircuts,
    "animations": campaign_animations.run_campaign,
    "cheats": campaign_cheats.run_campaign,
    "streamed_scripts": campaign_streamed_scripts.run_campaign,
    "missions": campaign_missions.run_campaign,
    "interior_markers": campaign_interior_markers.run_campaign,
    "cutscene_anims": campaign_cutscene_anims.run_campaign,
    "vehicle_drive": campaign_vehicle_drive.run_campaign,
    "vehicle_ai": campaign_vehicle_ai.run_campaign,
    "vehicle_collision": campaign_vehicle_collision.run_campaign,
    "train_rails": campaign_train_rails.run_campaign,
    "pickup_effects": campaign_pickup_effects.run_campaign,
}

DIVERSE_TASKS = [
    "streamed_scripts", "missions", "interiors", "weapons", "peds", "pickups",
    "clothes", "haircuts", "animations", "cheats", "world_sweep", "planes",
    "tuning", "objects", "vehicles", "vehicle_enter", "all_colours",
    "interior_markers", "cutscene_anims", "vehicle_drive", "vehicle_ai", "vehicle_collision", "train_rails",
    "pickup_effects",
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default="", help="comma-separated task names (default: diverse task manifest); optional :shard/total")
    ap.add_argument("--max-instances", type=int, default=14)
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port-base", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--delay", type=float, default=None)
    ap.add_argument("--start-timeout", type=float, default=45.0)
    ap.add_argument("--no-cascade", action="store_true", help="do not position lane windows on screen")
    ap.add_argument("--keep-sa-ini", action="store_true", help="do not modify or restore sa.ini")
    ap.add_argument("--allow-shards", action="store_true", help="allow multiple lanes of the same base task (explicit shards)")
    ap.add_argument("--sequential-start", action="store_true", help="wait for each lane before launching the next (default: concurrent startup)")
    args = ap.parse_args()

    specs = [t.strip() for t in args.tasks.split(",") if t.strip()]
    if not specs:
        specs = DIVERSE_TASKS[: args.max_instances]
    if not specs:
        raise SystemExit("no tasks requested")
    tasks_parsed = []
    for spec in specs:
        base, _, shard_text = spec.partition(":")
        shard = None
        if shard_text:
            try:
                a, b = shard_text.split("/")
                shard = (int(a), int(b))
                if shard[1] <= 0 or not (0 <= shard[0] < shard[1]):
                    raise ValueError
            except ValueError:
                raise SystemExit(f"invalid shard spec: {spec}")
        if base not in TASKS:
            raise SystemExit(f"unknown task: {base}")
        tasks_parsed.append({"label": spec, "task": base, "shard": shard})
    if len(tasks_parsed) > args.max_instances:
        raise SystemExit(f"{len(tasks_parsed)} lanes requested but --max-instances={args.max_instances}")
    if not args.allow_shards:
        seen = set()
        for item in tasks_parsed:
            if item["task"] in seen:
                raise SystemExit(f"duplicate activity '{item['task']}' requested; give every lane a different activity (or pass --allow-shards explicitly)")
            seen.add(item["task"])

    stamp = time.strftime("%Y%m%d_%H%M%S")
    run_dir = Path(args.runtime)
    run_dir.mkdir(parents=True, exist_ok=True)
    worktable_path = run_dir / f"worktable_{stamp}.jsonl"
    wt_lock = threading.Lock()
    wt = worktable_path.open("a", encoding="utf-8")

    def wt_event(lane, task, status, detail=None, label=None):
        rec = {"t": round(time.time(), 3), "lane": lane, "task": task, "status": status}
        if label and label != task:
            rec["label"] = label
        if detail is not None:
            rec["detail"] = detail
        with wt_lock:
            wt.write(json.dumps(rec, ensure_ascii=False) + "\n")
            wt.flush()
        print("[worktable] " + json.dumps(rec, ensure_ascii=False)[:500], flush=True)

    sa_path = Path(args.sa_ini)
    sa_backup = None
    lanes = []
    threads = []
    try:
        if sa_path.exists() and not args.keep_sa_ini:
            sa_backup = sa_path.read_text(encoding="utf-8")
            t = sa_backup
            for k, v in [("Resolution", "Resolution=800x600x32"), ("WindowMode", "WindowMode=windowed"),
                         ("SkipDeviceWindow", "SkipDeviceWindow=1"), ("SkipIntro", "SkipIntro=1")]:
                t = re.sub(rf"(?m)^{k}=.*$", v, t)
            sa_path.write_text(t, encoding="utf-8")

        def worker(rec):
            lane, task = rec["lane"], rec["task"]
            log_label = rec.get("label", task).replace(":", "_").replace("/", "-")
            log_path = run_dir / f"{log_label}_lane{lane}_{stamp}.jsonl"
            lf = log_path.open("a", encoding="utf-8")
            lock = threading.Lock()

            def ev(kind, name, ok=None, detail=None, start=None):
                item = {"t": round(time.time(), 3), "lane": lane, "task": task, "kind": kind, "name": name}
                if start is not None:
                    item["elapsed_s"] = round(time.time() - start, 3)
                if ok is not None:
                    item["ok"] = bool(ok)
                if detail is not None:
                    item["detail"] = detail
                with lock:
                    lf.write(json.dumps(item, ensure_ascii=False) + "\n")
                    lf.flush()
                print(f"[lane{lane}:{task}] " + json.dumps(item, ensure_ascii=False)[:400], flush=True)

            t0 = time.time()
            wt_event(lane, task, "running", {"log": log_path.name, "label": rec.get("label", task)}, rec.get("label"))
            try:
                task_delay = args.delay if args.delay is not None else {
                    "objects": 0.002, "vehicles": 0.02, "vehicle_enter": 0.02,
                    "tuning": 0.01, "world_sweep": 0.08, "interior_markers": 0.05,
                    "cutscene_anims": 0.015, "peds": 0.03, "pickups": 0.02, "weapons": 0.06,
                    "vehicle_drive": 0.35, "vehicle_ai": 0.8, "vehicle_collision": 0.9, "train_rails": 0.12,
                    "pickup_effects": 0.08,
                    "missions": 0.2, "streamed_scripts": 0.15,
                }.get(task, 0.03)
                summary = TASKS[task](rec["tool"], Path(args.game_dir), ev, delay=task_delay, shard=rec.get("shard"))
                rec["summary"] = summary
                rec["status"] = "done" if summary.get("failed", 1) == 0 else "failed"
                wt_event(lane, task, rec["status"], {"summary": summary, "elapsed_s": round(time.time() - t0, 3)}, rec.get("label"))
            except Exception as e:
                rec["status"] = "error"
                rec["error"] = repr(e)
                ev("error", task, False, {"error": repr(e), "trace": traceback.format_exc()[-1000:]})
                wt_event(lane, task, "error", {"error": repr(e), "elapsed_s": round(time.time() - t0, 3)}, rec.get("label"))
            finally:
                lf.close()
                # No idle/stale game instance may stay alive after its lane ends.
                try:
                    rec["client"].close()
                except Exception:
                    pass
                try:
                    gt.terminate_pid(rec["pid"])
                except Exception:
                    pass

        def start_lane(idx, item):
            task = item["task"]
            label = item["label"]
            shard = item["shard"]
            lane = idx + 1
            port = args.port_base + idx
            wt_event(lane, task, "launching", {"port": port, "label": label}, label)
            start = time.time()
            wpos = None if args.no_cascade else ((idx % 7) * 150, (idx // 7) * 140)
            pid = None
            client = None
            try:
                for attempt in range(2):
                    try:
                        pid, port = gt.launch(Path(args.game_dir), Path(args.dll), port, timeout=60.0, window_pos=wpos)
                        client = gt.connect(port, timeout=20.0)
                        break
                    except Exception as e:
                        if pid:
                            gt.terminate_pid(pid)
                            pid = None
                        if attempt == 1:
                            raise
                        time.sleep(1.0)
            except Exception as e:
                wt_event(lane, task, "start-failed", {"error": repr(e), "elapsed_s": round(time.time() - start, 3)}, label)
                return
            tool = gt.Tool(client)
            lane_rec = {"lane": lane, "task": task, "label": label, "shard": shard, "pid": pid, "port": port,
                        "client": client, "tool": tool, "status": "starting", "summary": None, "error": None}
            lanes.append(lane_rec)
            deadline = time.time() + args.start_timeout
            next_new_game = 0.0
            while time.time() < deadline:
                if tool.state().get("player"):
                    break
                if time.time() >= next_new_game:
                    try:
                        tool.new_game()
                    except Exception:
                        pass
                    next_new_game = time.time() + 2.0
                time.sleep(0.5)
            else:
                lane_rec["status"] = "start-failed"
                lane_rec["error"] = "player never became ready"
                wt_event(lane, task, "start-failed", {"pid": pid, "port": port, "elapsed_s": round(time.time() - start, 3)}, label)
                try:
                    client.close()
                except Exception:
                    pass
                gt.terminate_pid(pid)
                return
            tool.wait_freeplay()
            lane_rec["status"] = "ready"
            wt_event(lane, task, "ready", {"pid": pid, "port": port, "label": label, "window_pos": wpos, "elapsed_s": round(time.time() - start, 3)}, label)
            th = threading.Thread(target=worker, args=(lane_rec,), name=f"lane{lane}-{task}", daemon=True)
            lane_rec["thread"] = th
            th.start()
            threads.append(th)

        boot_threads = []
        if args.sequential_start:
            for idx, item in enumerate(tasks_parsed):
                start_lane(idx, item)
        else:
            for idx, item in enumerate(tasks_parsed):
                bt = threading.Thread(target=start_lane, args=(idx, item), name=f"boot{idx+1}", daemon=True)
                bt.start()
                boot_threads.append(bt)
                time.sleep(0.6)
            for bt in boot_threads:
                bt.join(timeout=120)

        for th in threads:
            th.join(timeout=1800)
            if th.is_alive():
                print(f"[worktable] timeout joining {th.name}", flush=True)

        print("\n=== work table ===")
        print(f"{'lane':>4}  {'task':<14} {'pid':>6} {'port':>5}  {'status':<10} {'passed':>6} {'failed':>6} {'elapsed_s':>9}")
        ok = True
        for rec in lanes:
            summary = rec.get("summary") or {}
            passed = summary.get("passed", "")
            failed = summary.get("failed", "")
            elapsed = summary.get("elapsed_s", "")
            print(f"{rec['lane']:>4}  {rec.get('label', rec['task']):<14} {rec['pid']:>6} {rec['port']:>5}  {rec['status']:<10} {passed!s:>6} {failed!s:>6} {elapsed!s:>9}")
            if rec["status"] != "done":
                ok = False
        print(f"worktable log: {worktable_path}")
        return 0 if ok else 1
    finally:
        for rec in lanes:
            try:
                rec["client"].close()
            except Exception:
                pass
            try:
                gt.terminate_pid(rec["pid"])
            except Exception:
                pass
        if lanes:
            time.sleep(0.3)
        if sa_backup is not None:
            sa_path.write_text(sa_backup, encoding="utf-8")
        wt.close()


if __name__ == "__main__":
    raise SystemExit(main())
