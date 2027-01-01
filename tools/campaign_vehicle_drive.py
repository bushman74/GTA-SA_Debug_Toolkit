#!/usr/bin/env python3
"""Timed campaign: drive every ground vehicle forward with SET_CAR_FORWARD_SPEED and verify motion/health."""
from __future__ import annotations

import argparse, json, math, os, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_vehicles import parse_vehicles

DEFAULT_DLL = Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll"
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(Path(__file__).resolve().parents[2] / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))
EXCLUDED_TYPES = {"plane", "heli", "train", "dodo"}


def run_campaign(tool, game_dir, ev, delay=0.35, ids=None, shard=None):
    t0 = time.time()
    vehicles = [v for v in parse_vehicles(Path(game_dir)) if v[2].lower() not in EXCLUDED_TYPES and v[0] != 593]
    if ids:
        wanted = set(ids)
        vehicles = [v for v in vehicles if v[0] in wanted]
    if shard:
        idx, total = shard
        vehicles = [v for i, v in enumerate(vehicles) if i % total == idx]
    passed = failed = 0
    failures = []
    for vid, name, vtype in vehicles:
        start = time.time()
        detail = {"model": vid, "name": name, "type": vtype}
        is_boat = vtype.lower() == "boat"
        sx, sy, sz = (300.0, -2800.0, 0.0) if is_boat else (2495.0, -1670.0, 14.0)
        s = tool.spawn_vehicle(vid, sx, sy, sz, 0.0)
        h = s.get("handle", -1)
        detail["spawn"] = s
        ok = bool(s.get("ok") and isinstance(h, int) and h >= 0)
        if ok:
            warp = tool.warp_vehicle(h)
            detail["warp"] = warp
            ok = bool(warp.get("ok"))
            time.sleep(min(0.12, delay * 0.5))
            i0 = tool.vehicle_info(h)
            detail["info_before"] = i0
            ok = ok and bool(i0.get("valid"))
            speed_val = 30.0 if is_boat else 100.0
            speed = tool.script(gt.ScriptBuilder().op(0x04BA).i(int(h)).f(speed_val))
            detail["forward_speed"] = speed
            ok = ok and bool(speed.get("ok"))
            time.sleep(delay)
            i1 = tool.vehicle_info(h)
            st = tool.state()
            detail["info_after"] = i1
            detail["alive"] = bool(st.get("ok") and st.get("player"))
            def num(d, k):
                try:
                    return float(d.get(k))
                except (TypeError, ValueError):
                    return None
            if i0.get("valid") and i1.get("valid"):
                vals = [num(i0, k) for k in ("x", "y", "z")] + [num(i1, k) for k in ("x", "y", "z")]
                if any(v is None for v in vals):
                    detail["moved"] = 0.0
                    ok = False
                else:
                    dx, dy, dz = vals[3] - vals[0], vals[4] - vals[1], vals[5] - vals[2]
                    dist = math.sqrt(dx * dx + dy * dy + dz * dz)
                    detail["moved"] = round(dist, 3)
                    ok = ok and all(math.isfinite(v) for v in (dx, dy, dz)) and dist > 1.0
                    ok = ok and (num(i1, "health") or 0.0) > 0
            else:
                detail["moved"] = 0.0
                ok = False
            ok = ok and bool(detail["alive"])
            tool.vehicle_physics(h, zero_speed=1)
            tool.leave_vehicle()
            d = tool.delete_vehicle(h)
            detail["delete"] = d
            ok = ok and bool(d.get("ok"))
        if ok:
            passed += 1
        else:
            failed += 1
            failures.append(dict(detail))
        ev("vehicle_drive", f"{vid} {name} ({vtype})", ok, detail, start)
        if delay:
            time.sleep(0.03)
    return {"total": len(vehicles), "passed": passed, "failed": failed, "failures": failures,
            "elapsed_s": round(time.time() - t0, 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--delay", type=float, default=0.35)
    ap.add_argument("--ids", default="")
    ap.add_argument("--shard", default="")
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.runtime) / f"vehicle_drive_{stamp}.jsonl"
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

    ids = [int(x) for x in args.ids.split(",") if x.strip()] if args.ids else None
    shard = None
    if args.shard:
        a, b = args.shard.split("/")
        shard = (int(a), int(b))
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
        gt.archive_crash_reports(sa_path, Path(args.runtime))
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
        summary = run_campaign(tool, Path(args.game_dir), ev, args.delay, ids, shard)
        ev("done", "vehicle_drive", summary["failed"] == 0, summary)
    except Exception as e:
        ev("error", "vehicle_drive", False, repr(e))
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
    return 0 if summary.get("failed") == 0 and summary.get("total", 0) > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
