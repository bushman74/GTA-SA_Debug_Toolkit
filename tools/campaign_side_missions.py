#!/usr/bin/env python3
"""Parallel side-mission start campaign: Taxi, Paramedic, Fire, Vigilante (cars + Hunter), Pimping, Burglary."""
from __future__ import annotations
import argparse, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_overlooks import DEFAULT_DLL, DEFAULT_GAME, DEFAULT_RUNTIME, launch

TASKS = {
    "taxi": (420, None), "paramedic": (416, None), "fire": (407, None),
    "vigilante_la": (596, None), "vigilante_sf": (597, None),
    "vigilante_lv": (598, None), "vigilante_ru": (599, None),
    "hunter_vigilante": (425, None), "pimping": (575, None),
    "burglary": (609, 22),
}

def run(task, tool, checks):
    model, hour = TASKS[task]
    def check(name, ok, detail=None):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        print(json.dumps({"task": task, "check": name, "ok": bool(ok), "detail": detail}, ensure_ascii=False)[:700], flush=True)
    if hour is not None:
        tool.script(gt.ScriptBuilder().op(192).i(hour).i(15)); time.sleep(.2)
    g_before = {hex(k): (tool.script_global(k) or {}).get("int") for k in (0x0664, 0x0618, 0x02D8, 0x027C, 0x0294, 0x0280)}
    # skip_prologue terminates intro without the main script's own cleanup, leaving $0664=1 and disabling side jobs.
    for k in (0x0664, 0x0618, 0x02D4, 0x0250, 0x02D8, 0x027C, 0x0294, 0x0280): tool.script_global(k, value=0)
    time.sleep(.4)
    st = tool.state().get("player") or {}; x, y, z = float(st.get("x", 2488)), float(st.get("y", -1668)), float(st.get("z", 13.3))
    v = tool.spawn_vehicle(model, x + 2, y, z + .5, 0.0); h = v.get("handle", -1); time.sleep(.5)
    tool.warp_vehicle(h); time.sleep(.8)
    p = tool.state().get("player") or {}; before = tool.hud_text()
    tool.pad_set(ShockButtonR=255); time.sleep(.35); tool.pad_clear()
    mids = []
    for _ in range(4):
        time.sleep(.35); mids.append(tool.hud_text())
    time.sleep(.5); after = tool.hud_text(); p2 = tool.state().get("player") or {}
    g_after = {hex(k): (tool.script_global(k) or {}).get("int") for k in (0x0664, 0x0618, 0x02D8, 0x027C, 0x0294, 0x0280)}
    def texts(h):
        return [h.get("message", ""), h.get("help", "")] + [t for t in (h.get("big") or []) if t]
    before_texts = set(texts(before)); seen = []
    for h in mids + [after]:
        for t in texts(h):
            if t and t not in before_texts: seen.append(t)
    gchanged = any(g_after[k] not in (0, None) and g_after[k] != g_before.get(k, 0) for k in g_after)
    check("entered_vehicle", bool(v.get("ok") and p.get("vehicle")), {"spawn": v, "vehicle": p.get("vehicle")})
    check("side_mission_started", bool(seen or gchanged),
          {"before": before, "after": after, "globals_before": g_before, "globals_after": g_after,
           "new_text": seen[:6], "alive": bool(p2)})

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--task", required=True, choices=sorted(TASKS))
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME)); ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT); ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args(); stamp = time.strftime("%Y%m%d_%H%M%S")
    out = Path(args.runtime) / f"side_mission_{args.task}_{stamp}.json"; checks = []; pid = client = None
    res = {"task": args.task, "ok": False, "checks": checks}
    try:
        pid, client, tool = launch(args.port, args.game_dir, args.dll)
        run(args.task, tool, checks); res["ok"] = bool(checks and all(c["ok"] for c in checks))
    except Exception as e:
        import traceback; res["error"] = repr(e); res["traceback"] = traceback.format_exc()[-800:]
    finally:
        if client:
            try: client.close()
            except Exception: pass
        if pid:
            try: gt.terminate_pid(pid)
            except Exception: pass
        time.sleep(.4); out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"task": args.task, "ok": res.get("ok"), "passed": sum(1 for c in checks if c["ok"]),
                          "total": len(checks), "failed": [c["name"] for c in checks if not c["ok"]],
                          "error": res.get("error")}, ensure_ascii=False)[:700], flush=True)
    sys.exit(0 if res.get("ok") else 1)

if __name__ == "__main__":
    main()
