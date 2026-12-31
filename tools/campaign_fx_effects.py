#!/usr/bin/env python3
"""Parallel FX system campaign: create/play every effect in models/effects.fxp across 12 shards."""
from __future__ import annotations
import argparse, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_overlooks import DEFAULT_DLL, DEFAULT_GAME, DEFAULT_RUNTIME, launch

def effect_names(game_dir):
    lines = (Path(game_dir) / "models" / "effects.fxp").read_text(encoding="latin-1", errors="ignore").splitlines()
    names = []; expect = False
    for l in lines:
        s = l.strip()
        if s.startswith("FILENAME:"): expect = True
        elif expect and s.startswith("NAME:"):
            names.append(s.split(":", 1)[1].strip()); expect = False
    return names

def run(task, tool, game_dir, checks):
    idx = int(task.split("_")[1]); names = effect_names(game_dir)[idx::12]
    st = tool.state().get("player") or {}; px, py, pz = float(st.get("x", 2488)), float(st.get("y", -1668)), float(st.get("z", 13.3))
    rows = []
    for i, name in enumerate(names):
        r = tool.fx_spawn(name, px + 0.4 * (i - 3), py + 1.0 + 0.3 * i, pz + 0.5); time.sleep(.16)
        p = (tool.state() or {}).get("player")
        ok = bool(r.get("ok") and p)
        rows.append({"name": name, "ok": ok, "spawn": r, "alive": bool(p)})
    checks.append({"name": "all_fx_spawned", "ok": all(x["ok"] for x in rows), "detail": {"shard": idx, "total": len(rows), "rows": rows}})

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--task", required=True)
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME)); ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT); ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args(); stamp = time.strftime("%Y%m%d_%H%M%S")
    out = Path(args.runtime) / f"fx_effects_{args.task}_{stamp}.json"; checks = []; pid = client = None
    res = {"task": args.task, "ok": False, "checks": checks}
    try:
        pid, client, tool = launch(args.port, args.game_dir, args.dll)
        run(args.task, tool, args.game_dir, checks); res["ok"] = bool(checks and all(c["ok"] for c in checks))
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
        bad = []
        for c in checks:
            for r in (c.get("detail", {}).get("rows") or []):
                if not r.get("ok"): bad.append(r.get("name"))
        print(json.dumps({"task": args.task, "ok": res.get("ok"), "passed": sum(1 for c in checks if c["ok"]),
                          "bad": bad, "error": res.get("error")}, ensure_ascii=False)[:700], flush=True)
    sys.exit(0 if res.get("ok") else 1)

if __name__ == "__main__":
    main()
