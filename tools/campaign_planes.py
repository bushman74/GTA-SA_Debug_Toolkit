#!/usr/bin/env python3
"""Timed campaign: spawn every plane/heli, freeze physics, warp player, verify stable axes, move, leave and delete."""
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


def axes_ok(info: dict) -> bool:
    ax = info.get("axes") or {}
    vecs = [ax.get("right"), ax.get("forward"), ax.get("up")]
    if any(not isinstance(v, list) or len(v) != 3 for v in vecs):
        return False
    if any(not all(isinstance(x, (int, float)) and math.isfinite(x) for x in v) for v in vecs):
        return False
    lens = [math.sqrt(sum(x * x for x in v)) for v in vecs]
    if any(abs(l - 1.0) > 0.15 for l in lens):
        return False
    for i in range(3):
        for j in range(i + 1, 3):
            dot = sum(vecs[i][k] * vecs[j][k] for k in range(3))
            if abs(dot) > 0.15:
                return False
    return True


def run_campaign(tool, game_dir, ev, delay=0.25, ids=None, shard=None):
    t0 = time.time()
    veh = [v for v in parse_vehicles(Path(game_dir)) if v[2].lower() in ("plane", "heli")]
    if ids:
        wanted = set(ids)
        veh = [v for v in veh if v[0] in wanted]
    if shard:
        idx, total = shard
        veh = [v for i, v in enumerate(veh) if i % total == idx]
    passed = failed = 0
    failures = []
    for mid, name, vtype in veh:
        start = time.time()
        detail = {"model": mid, "name": name, "type": vtype}
        s = tool.spawn_vehicle(mid, 1500.0, -1500.0, 320.0, 0.0)
        h = s.get("handle", -1)
        detail["spawn"] = s
        ok = bool(s.get("ok") and isinstance(h, int) and h >= 0)
        if ok:
            phys = tool.vehicle_physics(h, gravity=0, freeze=1, infinite_mass=1, unfreezable=1, indestructible=1, zero_speed=1)
            detail["physics"] = phys
            ok = bool(phys.get("ok"))
            warp = tool.warp_vehicle(h)
            detail["warp"] = warp
            ok = ok and bool(warp.get("ok"))
            if delay:
                time.sleep(delay)
            st = tool.state()
            pst = st.get("player") or {}
            detail["state_vehicle"] = pst.get("vehicle")
            ok = ok and bool(pst.get("vehicle")) and pst["vehicle"].get("model") == mid
            info1 = tool.vehicle_info(h)
            detail["info1"] = info1
            flags = int(info1.get("physFlags", 0))
            gravity_on = bool(flags & (1 << 1))
            mass_bits = bool(flags & (1 << 2)) and bool(flags & (1 << 3))
            frozen = bool(flags & (1 << 13))
            invuln = all(bool(flags & (1 << b)) for b in (18, 19, 20, 21, 23))
            ok = ok and info1.get("valid") and not gravity_on and mass_bits and frozen and invuln and axes_ok(info1)
            if delay:
                time.sleep(delay)
            info2 = tool.vehicle_info(h)
            detail["info2"] = info2
            p1 = (info1.get("x"), info1.get("y"), info1.get("z"), info1.get("health"))
            p2 = (info2.get("x"), info2.get("y"), info2.get("z"), info2.get("health"))
            stable = all(isinstance(v, (int, float)) and math.isfinite(v) for v in p2[:3])
            if stable:
                stable = abs(p1[0] - p2[0]) < 0.5 and abs(p1[1] - p2[1]) < 0.5 and abs(p1[2] - p2[2]) < 0.5
                stable = stable and float(p2[3] or 0) > 0 and abs(float(p1[3] or 0) - float(p2[3] or 0)) < 1.0
            detail["stable"] = stable
            ok = ok and stable and axes_ok(info2)
            # rotate heading and verify axes remain valid/finite
            tp = tool.vehicle_teleport(h, 1500.0, -1500.0, 320.0, 45.0)
            detail["teleport"] = tp
            if delay:
                time.sleep(delay)
            info3 = tool.vehicle_info(h)
            detail["info3"] = info3
            ok = ok and bool(tp.get("ok")) and axes_ok(info3) and info3.get("valid")
            lv = tool.leave_vehicle()
            detail["leave"] = lv
            ok = ok and bool(lv.get("ok"))
            d = tool.delete_vehicle(h)
            detail["delete"] = d
            ok = ok and bool(d.get("ok"))
        if ok:
            passed += 1
        else:
            failed += 1
            failures.append(detail)
        ev("plane_physics", f"{mid} {name} ({vtype})", ok, detail, start)
    return {"total": len(veh), "passed": passed, "failed": failed, "failures": failures,
            "elapsed_s": round(time.time() - t0, 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--delay", type=float, default=0.25)
    ap.add_argument("--ids", default="")
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.runtime) / f"planes_{stamp}.jsonl"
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
        ids = [int(x) for x in args.ids.split(",") if x.strip()] if args.ids else None
        summary = run_campaign(tool, Path(args.game_dir), ev, delay=args.delay, ids=ids)
        ev("done", "planes", summary["failed"] == 0, summary)
    except Exception as e:
        ev("error", "planes", False, repr(e))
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
