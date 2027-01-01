#!/usr/bin/env python3
"""Timed world tour: freeze a plane, warp the player in and teleport it across a map-wide grid."""
from __future__ import annotations

import argparse, json, math, os, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt

DEFAULT_DLL = Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll"
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(Path(__file__).resolve().parents[2] / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))


def run_campaign(tool, game_dir, ev, delay=0.08, ids=None, shard=None):
    t0 = time.time()
    plane_model = 519
    s = tool.spawn_vehicle(plane_model, 0.0, 0.0, 320.0, 0.0)
    h = s.get("handle", -1)
    if not (s.get("ok") and isinstance(h, int) and h >= 0):
        return {"total": 0, "passed": 0, "failed": 1, "failures": [{"stage": "spawn", "result": s}],
                "elapsed_s": round(time.time() - t0, 3)}
    tool.vehicle_physics(h, gravity=0, freeze=1, infinite_mass=1, unfreezable=1, indestructible=1, zero_speed=1)
    tool.warp_vehicle(h)
    time.sleep(0.25)
    # map-wide grid; two altitudes
    coords = []
    for z in (160.0, 320.0):
        for gx in range(-3000, 3001, 750):
            for gy in range(-3000, 3001, 750):
                coords.append((float(gx), float(gy), z))
    if ids:
        wanted = set(ids)
        coords = [c for c in coords if c[0] in wanted or c[1] in wanted]
    if shard:
        idx, total = shard
        coords = [c for i, c in enumerate(coords) if i % total == idx]
    passed = failed = 0
    failures = []
    for i, (x, y, z) in enumerate(coords):
        start = time.time()
        heading = float((i * 37) % 360)
        r = tool.vehicle_teleport(h, x, y, z, heading)
        time.sleep(delay)
        st = tool.state()
        pst = st.get("player") or {}
        info = tool.vehicle_info(h)
        v = pst.get("vehicle") or {}
        ok = bool(r.get("ok") and v.get("model") == plane_model and info.get("valid") and
                  all(isinstance(info.get(k), (int, float)) and math.isfinite(info[k]) for k in ("x", "y", "z")) and
                  abs(info.get("x", 1e9) - x) < 5.0 and abs(info.get("y", 1e9) - y) < 5.0 and
                  abs(info.get("z", 1e9) - z) < 5.0 and float(info.get("health", 0)) > 0)
        if ok:
            passed += 1
        else:
            failed += 1
            failures.append({"point": [x, y, z], "heading": heading, "result": r, "vehicle": info,
                             "state_vehicle": v})
        ev("waypoint", f"{i}/{len(coords)} ({x:.0f},{y:.0f},{z:.0f}) h={heading:.0f}", ok,
           {"point": [x, y, z], "vehicle": info, "area": (pst.get("area") if pst else None)}, start)
    tool.leave_vehicle()
    tool.delete_vehicle(h)
    return {"total": len(coords), "passed": passed, "failed": failed, "failures": failures[:40],
            "elapsed_s": round(time.time() - t0, 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--delay", type=float, default=0.08)
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.runtime) / f"world_sweep_{stamp}.jsonl"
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
        print(json.dumps(rec, ensure_ascii=False)[:700])

    sa_path = Path(args.sa_ini)
    sa_backup = None
    pid = client = None
    summary = {}
    try:
        if sa_path.exists():
            sa_backup = sa_path.read_text(encoding="utf-8")
            t = sa_backup
            for k, v in [("Resolution", "Resolution=800x600x32"), ("WindowMode", "WindowMode=windowed"),
                         ("SkipDeviceWindow", "SkipDeviceWindow=1"), ("SkipIntro", "SkipIntro=1")]:
                t = re.sub(rf"(?m)^{k}=.*$", v, t)
            sa_path.write_text(t, encoding="utf-8")
        start = time.time()
        pid, port = gt.launch(Path(args.game_dir), Path(args.dll), args.port, timeout=60.0)
        ev("launch", "game", True, {"pid": pid, "port": port}, start)
        client = gt.connect(port, timeout=20.0)
        tool = gt.Tool(client)
        tool.new_game()
        deadline = time.time() + 45
        while time.time() < deadline:
            if tool.state().get("player"):
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("player never became ready")
        tool.wait_freeplay()
        summary = run_campaign(tool, Path(args.game_dir), ev, delay=args.delay)
        ev("done", "world_sweep", summary["failed"] == 0, summary)
    except Exception as e:
        ev("error", "world_sweep", False, repr(e))
        raise
    finally:
        if client:
            try:
                client.close()
            except Exception:
                pass
        if pid:
            gt.terminate_pid(pid)
            time.sleep(0.3)
        if sa_backup is not None:
            sa_path.write_text(sa_backup, encoding="utf-8")
        lf.close()
    return 0 if summary.get("failed") == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
