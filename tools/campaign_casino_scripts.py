#!/usr/bin/env python3
"""Casino interior activity script activation (Caligula's / area 12, 12 lanes).

Entering interior 293 (CASINO2, area 12) and standing near the casino floor objects
auto-starts the streamed table/machine activities: blackj (BLACKJ), wof (wheel of
fortune/roulette), vidpok/pedcard/slot-related scripts. Twelve positions across the
floor are checked for active casino scripts and table/machine objects.
"""
from __future__ import annotations
import argparse, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_overlooks import DEFAULT_DLL, DEFAULT_GAME, DEFAULT_RUNTIME, launch

CASINO_NAMES = ("blackj", "wof", "vidpok", "pedcard", "bandit", "roulette", "slot")

def check(checks, name, ok, detail=None):
    checks.append({"name": name, "ok": bool(ok), "detail": detail})
    print(json.dumps({"check": name, "ok": bool(ok), "detail": detail}, ensure_ascii=False)[:1400], flush=True)

def run(task, tool, checks):
    # task: c_<dx>_<dy>_<dz>
    p = task.split("_"); dx = float(p[1]); dy = float(p[2]); dz = float(p[3]) if len(p) > 3 else 0.0
    tool.enter_interior(index=293); time.sleep(1.4)
    st = tool.state().get("player") or {}
    x0, y0, z0 = float(st.get("x", 1133.07)), float(st.get("y", -9.57)), float(st.get("z", 1000.75))
    tool.teleport(x0 + dx, y0 + dy, z0 + dz, 12); time.sleep(1.4)
    ac = [str(s.get("name", "")) for s in ((tool.active_scripts() or {}).get("scripts") or [])]
    st = tool.state(); pl = st.get("player") or {}
    x, y, z = float(pl.get("x", x0 + dx)), float(pl.get("y", y0 + dy)), float(pl.get("z", z0 + dz))
    objs = (tool.nearby_objects(x, y, z, radius=14.0, limit=96) or {}).get("objects") or []
    peds = (tool.nearby_peds(x, y, z, radius=14.0, limit=48) or {}).get("entities") or []
    interest = sorted(set(n for n in ac if any(k in n.lower() for k in CASINO_NAMES)))
    models = {}
    for o in objs:
        m = o.get("model"); models[m] = models.get(m, 0) + 1
    check(checks, "casino_tables_active", bool(interest),
          {"offset": [dx, dy, dz], "player": [round(x, 2), round(y, 2), round(z, 2)],
           "active_casino": interest, "all_objects": len(objs), "object_models": models,
           "nearby_peds": [(q.get("model"), round(float(q.get("x", 0)), 1), round(float(q.get("y", 0)), 1)) for q in peds[:12]]})

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--task", required=True)
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME)); ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT); ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args(); stamp = time.strftime("%Y%m%d_%H%M%S")
    out = Path(args.runtime) / f"casino_scripts_{args.task}_{stamp}.json"; checks = []
    res = {"task": args.task, "ok": False, "checks": checks}; pid = client = None
    try:
        pid, client, tool = launch(args.port, args.game_dir, args.dll)
        try: client.sock.settimeout(40.0)
        except Exception: pass
        run(args.task, tool, checks); res["ok"] = bool(checks and all(c["ok"] for c in checks))
    except Exception as e:
        import traceback; res["error"] = repr(e); res["traceback"] = traceback.format_exc()[-900:]
    finally:
        if client:
            try: client.close()
            except Exception: pass
        if pid:
            try: gt.terminate_pid(pid)
            except Exception: pass
        time.sleep(.25); out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"task": args.task, "ok": res.get("ok"), "failed": [c["name"] for c in checks if not c["ok"]],
                      "error": res.get("error")}, ensure_ascii=False)[:700], flush=True)
    sys.exit(0 if res.get("ok") else 1)

if __name__ == "__main__":
    main()
