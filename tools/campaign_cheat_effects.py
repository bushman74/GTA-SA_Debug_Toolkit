#!/usr/bin/env python3
"""Parallel cheat-effect campaign: invoke all 92 cheat slots in 12 shards and record observable state changes."""
from __future__ import annotations
import argparse, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_overlooks import DEFAULT_DLL, DEFAULT_GAME, DEFAULT_RUNTIME, launch
from campaign_cheats import CHEATS

def snap(tool):
    st = tool.state(); p = st.get("player") or {}
    w = p.get("weapon") or {}; v = p.get("vehicle") or {}
    return {
        "health": p.get("health"), "armour": p.get("armour"), "money": p.get("money"),
        "weapon": w.get("type"), "ammo": w.get("total"), "vehicle": v.get("model") if isinstance(v, dict) else None,
        "weather": tool.weather_get(), "clock": tool.clock_get(), "vision": tool.vision_state(),
    }

def run(task, tool, checks):
    idx = int(task.split("_")[1])
    slots = [s for s in range(92) if s % 12 == idx]
    rows = []
    for slot in slots:
        b = snap(tool); r = tool.cheat(slot); time.sleep(.18); a = snap(tool)
        changes = {}
        for k in b:
            if k in ("weather", "clock", "vision"):
                if a[k] != b[k]: changes[k] = {"before": b[k], "after": a[k]}
            elif a[k] != b[k]:
                changes[k] = [b[k], a[k]]
        exists = bool(a.get("health") is not None)
        self_kill = bool(exists and (a.get("health") or 0) <= 0)
        if self_kill:
            tool.set_health(100); time.sleep(.15)
        rows.append({"slot": slot, "code": CHEATS.get(slot), "ok": bool(r.get("ok") and exists), "self_kill": self_kill, "changes": changes})
    checks.append({"name": "all_slots_alive", "ok": all(x["ok"] for x in rows), "detail": {"slots": slots, "rows": rows}})

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--task", required=True)
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME)); ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT); ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args(); stamp = time.strftime("%Y%m%d_%H%M%S")
    out = Path(args.runtime) / f"cheat_effects_{args.task}_{stamp}.json"; checks = []; pid = client = None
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
        time.sleep(.4); out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        changed = []
        for c in checks:
            for row in (c.get("detail", {}).get("rows") or []):
                if row.get("changes"): changed.append({"slot": row["slot"], "code": row.get("code"), "fields": sorted(row["changes"].keys())})
        print(json.dumps({"task": args.task, "ok": res.get("ok"), "passed": sum(1 for c in checks if c["ok"]), "total": len(checks),
                          "changed": changed, "error": res.get("error")}, ensure_ascii=False)[:900], flush=True)
    sys.exit(0 if res.get("ok") else 1)

if __name__ == "__main__":
    main()
