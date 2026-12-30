#!/usr/bin/env python3
"""Retry hard mission scripts each in a freshly launched game instance (no shared world state)."""
from __future__ import annotations

import argparse, json, os, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_missions import DEFAULT_DLL, DEFAULT_GAME, DEFAULT_SA_INI, DEFAULT_RUNTIME, clear_crash_files, launch_ready, mission_name


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--ids", default="19,36,48,61,75,86,91,95,108,114")
    ap.add_argument("--delay", type=float, default=0.35)
    ap.add_argument("--in-vehicle", action="store_true",
                    help="warp the player into a Banshee before launching (CESAR1 calls STORE_CAR_CHAR_IS_IN on foot)")
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    runtime = Path(args.runtime)
    log_path = runtime / f"missions_fresh_{stamp}.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    lf = log_path.open("a", encoding="utf-8")

    def ev(kind, name, ok=None, detail=None, start=None):
        rec = {"t": round(time.time(), 3), "kind": kind, "name": name}
        if start is not None:
            rec["elapsed_s"] = round(time.time() - start, 3)
        if ok is not None:
            rec["ok"] = bool(ok)
        if detail is not None:
            rec["detail"] = detail
        lf.write(json.dumps(rec, ensure_ascii=False) + "\n")
        lf.flush()
        print(json.dumps(rec, ensure_ascii=False)[:500], flush=True)

    sa_path = Path(args.sa_ini)
    sa_backup = None
    ids = [int(x) for x in args.ids.split(",") if x.strip()]
    main_bytes = (Path(args.game_dir) / "data" / "script" / "main.scm").read_bytes()
    summary = {"requested": ids, "passed": 0, "failed": 0, "results": [], "elapsed_s": 0.0}
    t0 = time.time()
    try:
        if sa_path.exists():
            sa_backup = sa_path.read_text(encoding="utf-8")
            t = sa_backup
            for k, v in [("Resolution", "Resolution=800x600x32"), ("WindowMode", "WindowMode=windowed"),
                         ("SkipDeviceWindow", "SkipDeviceWindow=1"), ("SkipIntro", "SkipIntro=1")]:
                t = re.sub(rf"(?m)^{k}=.*$", v, t)
            sa_path.write_text(t, encoding="utf-8")
        for idx in ids:
            start = time.time()
            pid = client = tool = None
            name = "?"
            try:
                clear_crash_files(sa_path, runtime)
                pid, client, tool = launch_ready(args.game_dir, args.dll, args.port)
                ml = tool.mission_list().get("missions", [])
                m = next((x for x in ml if x.get("index") == idx), None)
                if not m:
                    raise RuntimeError(f"mission {idx} not found")
                off = m.get("offset", 0)
                name = mission_name(main_bytes, off)
                veh_handle = None
                if args.in_vehicle:
                    st0 = tool.state().get("player") or {}
                    v = tool.spawn_vehicle(411, float(st0.get("x", 2495.0)) + 2.0,
                                           float(st0.get("y", -1670.0)), float(st0.get("z", 14.0)), 0.0)
                    veh_handle = v.get("handle")
                    if v.get("ok"):
                        tool.warp_vehicle(int(veh_handle))
                        time.sleep(0.25)
                r = tool.launch_mission(idx)
                ok = bool(r.get("ok"))
                stayed = False
                term = None
                alive = False
                if ok:
                    time.sleep(args.delay)
                    st = tool.state()
                    p = st.get("player") or {}
                    alive = bool(st.get("ok") and p)
                    a = tool.active_scripts()
                    active = [x for x in a.get("scripts", []) if (x.get("ptr") or "").lower() == (r.get("script") or "").lower()]
                    stayed = bool(active)
                    term = tool.terminate_mission()
                else:
                    st = tool.state()
                    alive = bool(st.get("ok") and st.get("player"))
                res = {"index": idx, "name": name, "offset": off, "passed": bool(alive),
                       "stayed_active": stayed, "launch": r, "terminate": term}
                summary["results"].append(res)
                if alive:
                    summary["passed"] += 1
                else:
                    summary["failed"] += 1
                if veh_handle is not None:
                    try:
                        tool.leave_vehicle()
                        tool.delete_vehicle(int(veh_handle))
                    except Exception:
                        pass
                ev("mission_fresh", f"{idx} {name}", bool(alive), res, start)
            except Exception as e:
                summary["failed"] += 1
                summary["results"].append({"index": idx, "name": name, "passed": False, "error": repr(e)})
                ev("mission_fresh", f"{idx} {name}", False, {"error": repr(e)}, start)
            finally:
                if client:
                    try:
                        client.close()
                    except Exception:
                        pass
                if pid:
                    gt.terminate_pid(pid)
                time.sleep(0.4)
        summary["elapsed_s"] = round(time.time() - t0, 3)
        ev("done", "missions_fresh", summary["failed"] == 0, summary)
    finally:
        if sa_backup is not None:
            sa_path.write_text(sa_backup, encoding="utf-8")
        lf.close()
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
