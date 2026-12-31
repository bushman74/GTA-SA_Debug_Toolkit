#!/usr/bin/env python3
"""Timed parallel campaign: spawn, roll and explode every vehicle model."""
from __future__ import annotations
import argparse, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_vehicles import parse_vehicles
from campaign_vehicle_cameras import DEFAULT_DLL, DEFAULT_GAME, DEFAULT_RUNTIME

def launch(port, game_dir, dll):
    last = None
    for attempt in range(2):
        pid = 0; client = None
        try:
            pid, p = gt.launch(Path(game_dir), Path(dll), port + attempt * 37, timeout=45, clear_crash_reports=False)
            client = gt.Client(port=p, timeout=25); tool = gt.Tool(client); time.sleep(.6)
            ms = {}
            deadline = time.time() + 40
            while time.time() < deadline:
                try:
                    gt.accept_device_selection()
                    ms = tool.menu_state()
                    if ms.get("active") and ms.get("textures_loaded"): break
                except Exception: pass
                time.sleep(.25)
            if not (ms.get("active") and ms.get("textures_loaded")): raise RuntimeError("menu not ready")
            tool.new_game(); st = {}
            deadline = time.time() + 50
            while time.time() < deadline:
                try:
                    st = tool.state()
                    if st.get("player"): break
                except Exception: pass
                time.sleep(.3)
            else: raise RuntimeError("player not ready")
            tool.wait_freeplay(); time.sleep(1.5)
            for _ in range(4):
                try: tool.skip_prologue()
                except Exception: pass
                time.sleep(.35)
            tool.wait_freeplay(initial_wait=0.2, timeout=10); time.sleep(.3)
            return pid, client, tool
        except Exception as e:
            last = repr(e)
            if client:
                try: client.close()
                except Exception: pass
            if pid:
                try: gt.terminate_pid(pid)
                except Exception: pass
            time.sleep(1.0)
    raise RuntimeError("launch: " + str(last))

def run(tool, game_dir, shard, delay):
    veh = parse_vehicles(Path(game_dir))
    if shard:
        i, n = shard; veh = [v for j, v in enumerate(veh) if j % n == i]
    passed = failed = roll_ok = 0; failures = []; rows = []
    # Keep the player away from the blast; all tests happen at this safe spot.
    tool.teleport(2488.0, -1666.8, 13.3, 0); time.sleep(.3)
    sx, sy, sz = 2520.0, -1666.8, 13.5
    for vid, name, vtype in veh:
        detail = {"model": vid, "name": name, "type": vtype}
        h = -1; ok = False
        try:
            s = tool.spawn_vehicle(vid, sx, sy, sz, 0.0); h = s.get("handle", -1) if isinstance(s, dict) else -1
            detail["spawn"] = s
            if s.get("ok") and isinstance(h, int) and h >= 0:
                time.sleep(delay)
                v0 = tool.vehicle_info(h); detail["before"] = v0
                # Turn the vehicle over with SET_CAR_ROLL (180 degrees) and check the upside-down query.
                tool.script(gt.ScriptBuilder().op(400).i(h))  # ADD_UPSIDEDOWN_CAR_CHECK
                tool.script(gt.ScriptBuilder().op(1841).i(h).f(180.0)); time.sleep(.25)
                upside = bool(tool.script(gt.ScriptBuilder().op(500).i(h)).get("cond"))
                detail["upside_down"] = upside
                if upside: roll_ok += 1
                # EXPLODE_CAR must destroy the vehicle model.
                tool.script(gt.ScriptBuilder().op(523).i(h)); time.sleep(.45)
                v1 = tool.vehicle_info(h); detail["after"] = v1
                destroyed = (not v1.get("valid")) or float(v1.get("health", 999) or 0) <= 0
                st = tool.state(); alive = bool(st.get("ok") and st.get("player"))
                detail["destroyed"] = destroyed; detail["alive"] = alive
                ok = bool(s.get("ok") and destroyed and alive)
                if v1.get("valid"):
                    try: tool.delete_vehicle(h)
                    except Exception: pass
            else:
                detail["valid_spawn"] = False
        except Exception as e:
            detail["exception"] = repr(e)
        if ok: passed += 1
        else: failed += 1; failures.append(detail)
        rows.append(detail)
        print(json.dumps({"kind": "vehicle_explosion", "ok": ok, "detail": detail}, ensure_ascii=False)[:450], flush=True)
        time.sleep(.03)
    return {"total": len(veh), "passed": passed, "failed": failed, "roll_ok": roll_ok,
            "failures": failures[:12], "rows": rows}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME)); ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT); ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--shard", default=""); ap.add_argument("--delay", type=float, default=0.18)
    args = ap.parse_args(); shard = None
    if args.shard:
        a, b = args.shard.split("/"); shard = (int(a), int(b))
    stamp = time.strftime("%Y%m%d_%H%M%S"); lane = f"lane{shard[0]}" if shard else "single"
    out = Path(args.runtime) / f"vehicle_explosions_{lane}_{stamp}.json"
    pid = client = None; res = {"ok": False, "lane": lane, "shard": args.shard}
    try:
        pid, client, tool = launch(args.port, args.game_dir, args.dll)
        summary = run(tool, args.game_dir, shard, args.delay)
        res.update({"ok": summary["failed"] == 0 and summary["total"] > 0, "summary": {k: summary[k] for k in ("total", "passed", "failed", "roll_ok", "failures")}, "rows": summary["rows"]})
    except Exception as e:
        import traceback; res["error"] = repr(e); res["traceback"] = traceback.format_exc()[-800:]
    finally:
        if client:
            try: client.close()
            except Exception: pass
        if pid:
            try: gt.terminate_pid(pid)
            except Exception: pass
        time.sleep(.4); out.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
        print(json.dumps({"lane": lane, "ok": res.get("ok"), "error": res.get("error"), "summary": res.get("summary", {})}, ensure_ascii=False)[:600], flush=True)
    sys.exit(0 if res.get("ok") else 1)

if __name__ == "__main__":
    main()
