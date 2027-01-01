#!/usr/bin/env python3
"""Timed campaign: enter every vehicle model and cycle real camera view modes via the V key."""
from __future__ import annotations
import argparse, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_vehicles import parse_vehicles

DEFAULT_DLL = Path(os.environ.get("GTA_TOOLKIT_DLL", str(Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll")))
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))

def run_lane(tool, game_dir, shard, presses, delay):
    veh = parse_vehicles(Path(game_dir))
    if shard:
        idx, total = shard
        veh = [v for i, v in enumerate(veh) if i % total == idx]
    passed = 0; failed = 0; failures = []; rows = []
    for vid, name, vtype in veh:
        detail = {"model": vid, "name": name, "type": vtype, "modes": [], "presses": presses}
        ok = False
        h = -1
        try:
            s = tool.spawn_vehicle(vid, 2495.0, -1670.0, 14.0, 0.0)
            detail["spawn"] = s
            h = s.get("handle", -1) if isinstance(s, dict) else -1
            if s.get("ok") and isinstance(h, int) and h >= 0:
                w = tool.warp_vehicle(h); detail["warp"] = w
                time.sleep(delay)
                pst = (tool.state().get("player") or {})
                v = pst.get("vehicle") if isinstance(pst.get("vehicle"), dict) else {}
                detail["state_model"] = v.get("model")
                c0 = tool.camera_set(); detail["initial_camera"] = c0
                modes = []
                if isinstance(c0, dict) and c0.get("ok") and isinstance(c0.get("mode"), int):
                    modes.append(c0["mode"])
                all_car_modes = {4, 16, 18, 56}
                for i in range(presses):
                    tool.key_set("V", 1); time.sleep(0.05); tool.key_clear(); time.sleep(0.08)
                    c = tool.camera_set()
                    if isinstance(c, dict) and isinstance(c.get("mode"), int):
                        modes.append(c["mode"])
                    if all_car_modes <= set(modes):
                        break
                detail["modes"] = modes
                st = tool.state(); p = st.get("player") or {}
                still_in = isinstance(p.get("vehicle"), dict) and p.get("vehicle", {}).get("model") == vid
                alive = bool(st.get("ok") and p and float(p.get("health", 0) or 0) > 0)
                uniq = sorted(set(modes))
                is_train = vtype.lower() == "train"
                # Trains have the fixed rail camera (mode 15); other vehicles must show at least two camera modes.
                camera_ok = (15 in uniq and set(uniq) <= {4, 15}) if is_train else (len(uniq) >= 2 and len(modes) >= 2)
                detail["train_fixed_camera"] = is_train
                ok = bool(w.get("ok") and detail["state_model"] == vid and isinstance(c0, dict) and c0.get("ok")
                          and camera_ok and still_in and alive)
                detail["unique_modes"] = uniq
                detail["still_in_vehicle"] = still_in
                detail["alive"] = alive
        except Exception as e:
            detail["exception"] = repr(e)
        finally:
            if isinstance(h, int) and h >= 0:
                try:
                    tool.leave_vehicle(); time.sleep(0.03)
                    d = tool.delete_vehicle(h); detail["delete"] = d
                except Exception as e:
                    detail["cleanup_error"] = repr(e)
        if ok:
            passed += 1
        else:
            failed += 1; failures.append(dict(detail))
        rows.append(detail)
        print(json.dumps({"kind": "vehicle_camera", "ok": bool(ok), "detail": detail}, ensure_ascii=False)[:500], flush=True)
    return {"total": len(veh), "passed": passed, "failed": failed, "failures": failures, "rows": rows}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--shard", default="")
    ap.add_argument("--presses", type=int, default=6)
    ap.add_argument("--delay", type=float, default=0.12)
    args = ap.parse_args()
    shard = None
    if args.shard:
        a, b = args.shard.split("/"); shard = (int(a), int(b))
    stamp = time.strftime("%Y%m%d_%H%M%S")
    lane = f"lane{shard[0]}" if shard else "single"
    out = Path(args.runtime) / f"vehicle_cameras_{lane}_{stamp}.json"
    pid = client = None; res = {"ok": False, "lane": lane, "shard": args.shard}
    try:
        last = None
        for attempt in range(2):
            pid = client = tool = None
            try:
                pid, port = gt.launch(Path(args.game_dir), Path(args.dll), args.port + attempt * 31, timeout=50)
                client = gt.connect(port, timeout=25); tool = gt.Tool(client); time.sleep(0.6)
                # Dismiss the startup Device Selection dialog (each instance has its own) and wait for the frontend.
                ms = {}
                deadline = time.time() + 40
                while time.time() < deadline:
                    try:
                        gt.accept_device_selection()
                        ms = tool.menu_state()
                        if ms.get("active") and ms.get("textures_loaded"): break
                    except Exception: pass
                    time.sleep(0.25)
                if not (ms.get("active") and ms.get("textures_loaded")):
                    raise RuntimeError("menu never ready: " + repr({k: ms.get(k) for k in ("active", "textures_loaded")}))
                tool.new_game()
                st = {}
                deadline = time.time() + 60
                while time.time() < deadline:
                    try:
                        st = tool.state()
                        if st.get("player"): break
                    except Exception: pass
                    time.sleep(0.3)
                else: raise RuntimeError("player never became ready: " + repr({k: st.get(k) for k in ("ok", "menu", "player")})[:200])
                tool.wait_freeplay()
                # A new game's intro script can start just after the first free-play poll; let it appear, kick it
                # out, then confirm free play so the intro/cutscene cannot move CJ out of test vehicles.
                time.sleep(1.5)
                for _ in range(4):
                    try: tool.skip_prologue()
                    except Exception: pass
                    time.sleep(0.35)
                tool.wait_freeplay(initial_wait=0.2, timeout=10.0); time.sleep(0.3)
                break
            except Exception as e:
                last = repr(e)
                if client:
                    try: client.close()
                    except Exception: pass
                if pid:
                    try: gt.terminate_pid(pid)
                    except Exception: pass
                time.sleep(1.0)
        else:
            raise RuntimeError("launch failed: " + str(last))
        summary = run_lane(tool, Path(args.game_dir), shard, args.presses, args.delay)
        res.update({"ok": summary["failed"] == 0 and summary["total"] > 0, "summary": {k: summary[k] for k in ("total", "passed", "failed", "failures")}})
        res["rows"] = summary["rows"]
    except Exception as e:
        import traceback
        res["error"] = repr(e); res["traceback"] = traceback.format_exc()[-1000:]
    finally:
        if client:
            try: client.close()
            except Exception: pass
        if pid:
            try: gt.terminate_pid(pid)
            except Exception: pass
        time.sleep(0.4)
        out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"lane": lane, "ok": res.get("ok"), "error": res.get("error"),
                          "summary": res.get("summary", {})}, ensure_ascii=False)[:600], flush=True)
    sys.exit(0 if res.get("ok") else 1)

if __name__ == "__main__":
    main()
