#!/usr/bin/env python3
"""Timed campaign: create mission trains on the rail network for all TrainConfigs and verify rail movement."""
from __future__ import annotations

import argparse, json, math, os, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt

DEFAULT_DLL = Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll"
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(Path(__file__).resolve().parents[2] / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))


def run_campaign(tool, game_dir, ev, delay=0.12, ids=None, shard=None):
    t0 = time.time()
    for m in (449, 537, 538, 569, 570, 590):
        tool.load_model(m)
    configs = list(range(16))
    if ids:
        configs = [i for i in configs if i in set(ids)]
    if shard:
        idx, total = shard
        configs = [c for i, c in enumerate(configs) if i % total == idx]
    passed = failed = 0
    failures = []
    seen_models = set()
    for cfg in configs:
        start = time.time()
        tool.script(gt.ScriptBuilder().op(0x06D9))  # DELETE_MISSION_TRAINS
        b = gt.ScriptBuilder(); out = b.local_out()
        direction = 1 if cfg % 2 == 0 else 0
        b.op(0x06D8).i(cfg).f(828.765).f(-397.226).f(20.411).i(direction).out(out)
        r = tool.script(b)
        h = r.get("locals", [0] * 32)[out] if r.get("ok") else -1
        detail = {"config": cfg, "direction": direction, "create": r, "handle": h}
        ok = bool(r.get("ok") and isinstance(h, int) and h > 0)
        if ok:
            time.sleep(delay)
            i0 = tool.vehicle_info(h)
            detail["info_before"] = i0
            ok = bool(i0.get("valid"))
            if i0.get("valid"):
                seen_models.add(int(i0.get("model", 0)))
                near = tool.nearby_vehicles(float(i0["x"]), float(i0["y"]), float(i0["z"]), radius=60.0, limit=64)
                if near.get("ok"):
                    for e in near.get("entities", []):
                        seen_models.add(int(e.get("model", 0)))
                    detail["nearby_models"] = sorted({int(e.get("model", 0)) for e in near.get("entities", [])})
            sp = tool.script(gt.ScriptBuilder().op(0x06DC).i(int(h)).f(30.0))
            detail["speed"] = sp
            ok = ok and bool(sp.get("ok"))
            time.sleep(0.8)
            i1 = tool.vehicle_info(h)
            detail["info_after"] = i1
            if i0.get("valid") and i1.get("valid") and i0.get("x") is not None and i1.get("x") is not None:
                dx = float(i1["x"]) - float(i0["x"])
                dy = float(i1["y"]) - float(i0["y"])
                dz = float(i1["z"]) - float(i0["z"])
                dist = math.sqrt(dx * dx + dy * dy + dz * dz)
                detail["moved"] = round(dist, 3)
                ok = ok and all(math.isfinite(v) for v in (dx, dy, dz)) and dist > 0.5
                ok = ok and float(i1.get("health", 0) or 0) > 0
            else:
                detail["moved"] = 0.0
                ok = False
            st = tool.state()
            detail["alive"] = bool(st.get("ok") and st.get("player"))
            ok = ok and detail["alive"]
        if ok:
            passed += 1
        else:
            failed += 1
            failures.append(dict(detail))
        ev("train_rail", f"config {cfg}", ok, detail, start)
    tool.script(gt.ScriptBuilder().op(0x06D9))
    return {"total": len(configs), "passed": passed, "failed": failed, "failures": failures,
            "seen_models": sorted(seen_models), "elapsed_s": round(time.time() - t0, 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--delay", type=float, default=0.12)
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.runtime) / f"train_rails_{stamp}.jsonl"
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
        summary = run_campaign(tool, Path(args.game_dir), ev, args.delay)
        ev("done", "train_rails", summary["failed"] == 0, summary)
    except Exception as e:
        ev("error", "train_rails", False, repr(e))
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
