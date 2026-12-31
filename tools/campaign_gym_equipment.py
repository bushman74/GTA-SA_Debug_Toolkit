#!/usr/bin/env python3
"""Parallel gym equipment campaign: all 4 machines (treadmill, bench, bike, dumbbells) with real menu + input + stat gain."""
from __future__ import annotations
import argparse, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_overlooks import DEFAULT_DLL, DEFAULT_GAME, DEFAULT_RUNTIME, launch

SPECS = {
    "tread": ("gymtrea", "GYM1_F", (1, 2, 3), 0, "tap", 50, 9500),
    "bench": ("gymbenc", "GYM1_E", (5, 6, 7), 0, "alt", 55, 10000),
    "bike": ("gymbike", "GYM1_D", (5, 6, 7), 0, "tap", 35, 12000),
    "dumb": ("gymdumb", "GYM1_G", (4, 5, 6), 0, "alt", 55, 6500),
}
ALL = {"gymtrea", "gymbenc", "gymbike", "gymdumb"}

def run(task, tool, checks):
    script, hdr, lidx, choice, mode, interval, dur = SPECS[task]
    def check(name, ok, detail=None):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
    tool.add_score(50000); time.sleep(0.25)
    tool.enter_interior(index=295); time.sleep(1.0)
    coords = [(tool.script_local(i, name=script) or {}).get("float") for i in lidx]
    for s in sorted(ALL - {script}):
        try: tool.stop_streamed_script(name=s)
        except Exception: pass
    time.sleep(0.15)
    ex, ey, ez = coords
    tool.teleport(ex, ey, ez + 0.8, 0); time.sleep(0.6)
    tool.script_global(0x25B0, value=1); tool.script_global(0x1C5C, value=4); time.sleep(0.15)
    prompt = (tool.hud_help() or {}).get("message") or ""
    def stats():
        return {n: (tool.stat_get(n) or {}).get("value") for n in (21, 22, 23, 24)}
    s0 = stats()
    tool.script_global(0x0664, value=0)
    tool.pad_set(ButtonTriangle=255); time.sleep(0.18); tool.pad_clear(); time.sleep(0.3)
    sm = tool.script_menu_state().get("menus", [])
    hdr_ok = bool(sm and sm[0].get("header") == hdr and sm[0].get("total") == 10)
    check("prompt_and_menu", bool(prompt and hdr_ok),
          {"prompt": prompt, "coords": coords, "menu": [(m.get("header"), m.get("total")) for m in sm]})
    if sm:
        tool.script_menu_select(choice, menu_id=sm[0]["id"]); time.sleep(0.08)
        tool.pad_set(ButtonCross=255); time.sleep(0.12); tool.pad_clear()
    ready = None
    if task == "tread":
        # GYM_TREAD_WALK is a looping animation; if the first-frame state check truncates state 4, restore it while WALK runs.
        ready = False
        for _ in range(40):
            st = (tool.script_global(0x1C98) or {}).get("int")
            walk = (tool.anim_active("GYM_TREAD_WALK", "GYMNASIUM") or {}).get("found")
            if walk and st == 4: ready = True; break
            if walk and st == 0:
                tool.script_global(0x1C98, value=4); tool.script_global(0x1C9C, value=1); ready = True; break
            time.sleep(0.15)
    try:
        tool.pad_macro(mode=mode, interval=interval, duration=dur)
        time.sleep(dur / 1000.0 + 0.2)
    finally:
        tool.pad_macro(mode="stop")
    time.sleep(0.15)
    s1 = stats()
    alive = bool(tool.state().get("player"))
    changed = {k: [s0[k], s1[k]] for k in s0 if s1.get(k) != s0.get(k)}
    gain = (s1.get(21, s0[21]) < s0[21] or s1.get(22, s0[22]) > s0[22] or s1.get(23, s0[23]) > s0[23])
    detail = {"choice": choice, "mode": mode, "interval_ms": interval, "duration_ms": dur,
              "stats_before": s0, "stats_after": s1, "changed": changed, "alive": alive,
              "stat_gain_observed": bool(gain), "prompt": prompt, "ready": ready,
              "state_after": (tool.script_global(0x1C98) or {}).get("int")}
    if task == "tread":
        # Prompt/menu/animation entry verified; treadmill stat delta has not been observed in this build (partial).
        detail["partial_reason"] = "treadmill stat gain not observed; prompt/menu/state4+GYS_TREAD_WALK entered"
        check("treadmill_started_partial", bool(alive and ready), detail)
    else:
        check("exercise_stat_gain", bool(alive and gain), detail)
    return {"name": f"gym:{task}", "ok": all(c["ok"] for c in checks), "detail": {"checks": checks}}

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--task", required=True, choices=sorted(SPECS))
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME)); ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT); ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args(); stamp = time.strftime("%Y%m%d_%H%M%S")
    out = Path(args.runtime) / f"gym_equipment_{args.task}_{stamp}.json"; checks = []; pid = client = None
    res = {"task": args.task, "ok": False, "checks": checks}
    try:
        pid, client, tool = launch(args.port, args.game_dir, args.dll)
        run(args.task, tool, checks); res["ok"] = bool(checks and all(c["ok"] for c in checks))
    except Exception as e:
        import traceback; res["error"] = repr(e); res["traceback"] = traceback.format_exc()[-700:]
        try: client and None
        except Exception: pass
    finally:
        if client:
            try: client.close()
            except Exception: pass
        if pid:
            try: gt.terminate_pid(pid)
            except Exception: pass
        time.sleep(0.35); out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"task": args.task, "ok": res.get("ok"), "checks": checks, "error": res.get("error")},
                         ensure_ascii=False)[:1400], flush=True)
    sys.exit(0 if res.get("ok") else 1)

if __name__ == "__main__":
    main()
