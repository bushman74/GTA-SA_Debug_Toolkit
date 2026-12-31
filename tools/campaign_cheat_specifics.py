#!/usr/bin/env python3
"""Parallel specific cheat tests: slow/speed time, CJ slim/fat/buff stages, vehicle spawn cheats, weather, flying-cars slot."""
from __future__ import annotations
import argparse, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_overlooks import DEFAULT_DLL, DEFAULT_GAME, DEFAULT_RUNTIME, launch

TASKS = ["timescale", "body_slim", "body_fat", "body_buff", "tank", "hydra", "caddy", "weather", "flyingcars"]

def nearby_models(tool, radius=40):
    p = tool.state().get("player") or {}
    r = tool.nearby_vehicles(float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0)), radius=radius, limit=64)
    return [int(v.get("model", -1)) for v in (r.get("entities") or [])], r

def run(task, tool, checks):
    def check(name, ok, detail=None):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
    if task == "timescale":
        tool.timer_scale(set=1.0); time.sleep(0.1)
        s0 = tool.timer_scale(); seq = []
        # 13 = SlowTime, 12 = FastTime
        r = tool.cheat(13); time.sleep(0.12); s1 = tool.timer_scale(); seq.append(["slow", s1.get("scale"), r])
        r = tool.cheat(13); time.sleep(0.12); s2 = tool.timer_scale(); seq.append(["slow2", s2.get("scale"), r])
        r = tool.cheat(12); time.sleep(0.12); s3 = tool.timer_scale(); seq.append(["fast", s3.get("scale"), r])
        r = tool.cheat(12); time.sleep(0.12); s4 = tool.timer_scale(); seq.append(["fast2", s4.get("scale"), r])
        r = tool.cheat(12); time.sleep(0.12); s5 = tool.timer_scale(); seq.append(["fast3", s5.get("scale"), r])
        r = tool.cheat(12); time.sleep(0.12); s6 = tool.timer_scale(); seq.append(["fast4", s6.get("scale"), r])
        tool.timer_scale(set=1.0)
        check("slow_speed_time_scale", s0.get("scale") == 1.0 and abs(s1.get("scale", 0) - 0.5) < 1e-3 and
              abs(s2.get("scale", 0) - 0.25) < 1e-3 and abs(s3.get("scale", 0) - 0.5) < 1e-3 and
              abs(s4.get("scale", 0) - 1.0) < 1e-3 and abs(s5.get("scale", 0) - 2.0) < 1e-3 and
              abs(s6.get("scale", 0) - 4.0) < 1e-3,
              {"initial": s0, "sequence": seq, "restored": tool.timer_scale()})
    elif task in ("body_slim", "body_fat", "body_buff"):
        slot = {"body_slim": 38, "body_fat": 36, "body_buff": 37}[task]
        want_stage = {"body_slim": "slim", "body_fat": "fat", "body_buff": "buff"}[task]
        b0 = tool.body_state(); r = tool.cheat(slot); time.sleep(0.7); b1 = tool.body_state()
        m = 1
        if task == "body_fat": m = 55
        elif task == "body_buff": m = 56
        elif task == "body_slim": m = 54
        ok = bool(r.get("ok") and b1.get("stage") == want_stage and b1.get("group_to_load") == m)
        if task == "body_fat":
            ok = ok and abs(float(b1.get("fat", 0)) - 1000.0) < 0.1 and abs(float(b1.get("clothes_fat", 0)) - 1000.0) < 0.1
        elif task == "body_buff":
            ok = ok and abs(float(b1.get("muscle", 0)) - 1000.0) < 0.1 and abs(float(b1.get("clothes_strength", 0)) - 1000.0) < 0.1
        else:
            ok = ok and float(b1.get("fat", 0)) == 0.0 and float(b1.get("muscle", 0)) == 0.0
        check(f"body_stage_{want_stage}", ok, {"before": b0, "after": b1, "cheat": r, "expected_group": m})
    elif task in ("tank", "hydra", "caddy"):
        slot, model = {"tank": (17, 432), "hydra": (50, 520), "caddy": (25, 457)}[task]
        r = tool.cheat(slot); time.sleep(0.8)
        models, near = nearby_models(tool, 45)
        st = tool.state(); alive = bool(st.get("player"))
        check(f"cheat_spawns_{task}", bool(r.get("ok") and model in models and alive),
              {"cheat": r, "expected_model": model, "nearby_models": models, "alive": alive, "nearby": near})
    elif task == "weather":
        tool.script(gt.ScriptBuilder().op(439)); time.sleep(0.1)
        rows = []
        # 6 sunny, 7 extra sunny, 8 cloudy, 9 rainy, 10 foggy
        for slot, wid in [(6, 1), (7, 0), (8, 4), (9, 16), (10, 9)]:
            r = tool.cheat(slot); time.sleep(0.25); w = tool.weather_get(); rows.append({"slot": slot, "want": wid, "got": w, "cheat": r})
        ok = all(row["got"].get("new_weather") == row["want"] and row["got"].get("forced_weather") == row["want"] for row in rows)
        check("weather_cheat_codes", ok, rows)
    elif task == "flyingcars":
        r = tool.cheat(48); time.sleep(0.15)
        active0 = tool.cheat_active(48)
        setter = tool.cheat_active(48, set=1)
        time.sleep(0.1); active1 = tool.cheat_active(48)
        tool.cheat_active(48, set=0)
        check("slot48_has_no_function", bool(r.get("ok") and r.get("has_function") is False), {"cheat": r})
        check("flyingcars_flag_controllable", bool(active0.get("active") is False and setter.get("active") is True and active1.get("active") is True),
              {"initial": active0, "set": setter, "after": active1})

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--task", required=True, choices=sorted(TASKS))
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME)); ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT); ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args(); stamp = time.strftime("%Y%m%d_%H%M%S")
    out = Path(args.runtime) / f"cheat_specific_{args.task}_{stamp}.json"; checks = []; pid = client = None
    res = {"task": args.task, "ok": False, "checks": checks}
    try:
        pid, client, tool = launch(args.port, args.game_dir, args.dll)
        run(args.task, tool, checks); res["ok"] = bool(checks and all(c["ok"] for c in checks))
    except Exception as e:
        import traceback; res["error"] = repr(e); res["traceback"] = traceback.format_exc()[-700:]
    finally:
        if client:
            try: client.close()
            except Exception: pass
        if pid:
            try: gt.terminate_pid(pid)
            except Exception: pass
        time.sleep(0.35); out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"task": args.task, "ok": res.get("ok"), "checks": checks, "error": res.get("error")},
                         ensure_ascii=False)[:1500], flush=True)
    sys.exit(0 if res.get("ok") else 1)

if __name__ == "__main__":
    main()
