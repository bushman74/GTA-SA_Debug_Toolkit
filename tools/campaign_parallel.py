#!/usr/bin/env python3
"""Run independent mechanics campaigns in parallel on up to four game instances.

Each lane gets its own game process, toolkit port, client connection and task; a
JSONL work table records lane status and every task event. Instance startup is
sequential (new game ready before the next launch) and campaign work runs in
parallel threads. If memory pressure causes failures, rerun with fewer --tasks
(or --max-instances 3 / 2).
"""
from __future__ import annotations

import argparse, json, os, re, sys, threading, time, traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
import campaign_vehicles, campaign_peds, campaign_vehicle_enter, campaign_pickups

DEFAULT_DLL = Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll"
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", "gta_sa"))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", Path.home() / "Documents" / "GTA San Andreas User Files" / "sa.ini"))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))

TASKS = {
    "vehicles": campaign_vehicles.run_campaign,
    "peds": campaign_peds.run_campaign,
    "vehicle_enter": campaign_vehicle_enter.run_campaign,
    "pickups": campaign_pickups.run_campaign,
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default="vehicles,peds", help="comma-separated task names")
    ap.add_argument("--max-instances", type=int, default=4)
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port-base", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--delay", type=float, default=0.03)
    ap.add_argument("--start-timeout", type=float, default=45.0)
    args = ap.parse_args()

    task_names = [t.strip() for t in args.tasks.split(",") if t.strip()]
    if not task_names:
        raise SystemExit("no tasks requested")
    bad = [t for t in task_names if t not in TASKS]
    if bad:
        raise SystemExit(f"unknown tasks: {', '.join(bad)}")
    if len(task_names) > args.max_instances:
        raise SystemExit(f"{len(task_names)} tasks requested but --max-instances={args.max_instances}")

    stamp = time.strftime("%Y%m%d_%H%M%S")
    run_dir = Path(args.runtime)
    run_dir.mkdir(parents=True, exist_ok=True)
    worktable_path = run_dir / f"worktable_{stamp}.jsonl"
    wt_lock = threading.Lock()
    wt = worktable_path.open("a", encoding="utf-8")

    def wt_event(lane, task, status, detail=None):
        rec = {"t": round(time.time(), 3), "lane": lane, "task": task, "status": status}
        if detail is not None:
            rec["detail"] = detail
        with wt_lock:
            wt.write(json.dumps(rec, ensure_ascii=False) + "\n")
            wt.flush()
        print("[worktable] " + json.dumps(rec, ensure_ascii=False)[:500], flush=True)

    sa_path = Path(args.sa_ini)
    sa_backup = None
    lanes = []
    t_start = time.time()
    try:
        if sa_path.exists():
            sa_backup = sa_path.read_text(encoding="utf-8")
            t = sa_backup
            for k, v in [("Resolution", "Resolution=800x600x32"), ("WindowMode", "WindowMode=windowed"),
                         ("SkipDeviceWindow", "SkipDeviceWindow=1"), ("SkipIntro", "SkipIntro=1")]:
                t = re.sub(rf"(?m)^{k}=.*$", v, t)
            sa_path.write_text(t, encoding="utf-8")

        for idx, task in enumerate(task_names):
            lane = idx + 1
            port = args.port_base + idx
            wt_event(lane, task, "launching", {"port": port})
            start = time.time()
            pid, port = gt.launch(Path(args.game_dir), Path(args.dll), port, timeout=60.0)
            client = gt.connect(port, timeout=20.0)
            tool = gt.Tool(client)
            lane_rec = {"lane": lane, "task": task, "pid": pid, "port": port, "client": client, "tool": tool,
                        "status": "starting", "summary": None, "error": None}
            lanes.append(lane_rec)
            tool.new_game()
            deadline = time.time() + args.start_timeout
            while time.time() < deadline:
                if tool.state().get("player"):
                    break
                time.sleep(0.5)
            else:
                lane_rec["status"] = "start-failed"
                lane_rec["error"] = "player never became ready"
                wt_event(lane, task, "start-failed", {"pid": pid, "port": port, "elapsed_s": round(time.time() - start, 3)})
                continue
            tool.wait_freeplay()
            lane_rec["status"] = "ready"
            wt_event(lane, task, "ready", {"pid": pid, "port": port, "elapsed_s": round(time.time() - start, 3)})

        threads = []

        def worker(rec):
            lane, task = rec["lane"], rec["task"]
            log_path = run_dir / f"{task}_lane{lane}_{stamp}.jsonl"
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
            wt_event(lane, task, "running", {"log": log_path.name})
            try:
                summary = TASKS[task](rec["tool"], Path(args.game_dir), ev, delay=args.delay)
                rec["summary"] = summary
                rec["status"] = "done" if summary.get("failed", 1) == 0 else "failed"
                wt_event(lane, task, rec["status"], {"summary": summary, "elapsed_s": round(time.time() - t0, 3)})
            except Exception as e:
                rec["status"] = "error"
                rec["error"] = repr(e)
                ev("error", task, False, {"error": repr(e), "trace": traceback.format_exc()[-1000:]})
                wt_event(lane, task, "error", {"error": repr(e), "elapsed_s": round(time.time() - t0, 3)})
            finally:
                lf.close()

        for rec in lanes:
            if rec["status"] == "ready":
                th = threading.Thread(target=worker, args=(rec,), name=f"lane{rec['lane']}-{rec['task']}", daemon=True)
                rec["thread"] = th
                th.start()
                threads.append(th)
        for th in threads:
            th.join(timeout=900)
            if th.is_alive():
                print(f"[worktable] timeout joining {th.name}", flush=True)

        print("\n=== work table ===")
        print(f"{'lane':>4}  {'task':<10} {'pid':>6} {'port':>5}  {'status':<10} {'passed':>6} {'failed':>6} {'elapsed_s':>9}")
        ok = True
        for rec in lanes:
            summary = rec.get("summary") or {}
            passed = summary.get("passed", "")
            failed = summary.get("failed", "")
            elapsed = summary.get("elapsed_s", "")
            print(f"{rec['lane']:>4}  {rec['task']:<10} {rec['pid']:>6} {rec['port']:>5}  {rec['status']:<10} {passed!s:>6} {failed!s:>6} {elapsed!s:>9}")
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
