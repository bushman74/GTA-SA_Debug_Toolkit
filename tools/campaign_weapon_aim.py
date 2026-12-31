#!/usr/bin/env python3
"""Parallel aimed-weapon ring test: heat-seeking rocket and sustained flamethrower hit targets."""
from __future__ import annotations
import argparse, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_overlooks import DEFAULT_DLL, DEFAULT_GAME, DEFAULT_RUNTIME, launch

def health_of(tool, handle):
    st = tool.state().get("player") or {}
    x, y, z = float(st.get("x", 2488)), float(st.get("y", -1668)), float(st.get("z", 13.3))
    for e in tool.nearby_peds(x, y, z, radius=30, limit=64).get("entities", []):
        if ((int(e.get("slot", -1)) << 8) | int(e.get("ref", 0))) == handle: return e.get("health")
    return None

def run(task, tool, checks):
    def check(name, ok, detail=None):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        print(json.dumps({"task": task, "check": name, "ok": bool(ok), "detail": detail}, ensure_ascii=False)[:700], flush=True)
    w, iscar = ((36, True) if task == "homing_ring" else (37, False))
    st = tool.state().get("player") or {}; px, py, pz = float(st.get("x", 2488)), float(st.get("y", -1668)), float(st.get("z", 13.3)); ph = st.get("handle")
    targets = []
    for angle, (tx, ty) in enumerate(((px + 5, py), (px - 5, py), (px, py + 5), (px, py - 5))):
        if iscar:
            r = tool.spawn_vehicle(411, tx, ty, pz + .5, 0.0); th = r.get("handle", -1); time.sleep(.35)
            h0 = tool.vehicle_info(th).get("health")
            targets.append({"kind": "car", "handle": th, "h0": h0, "angle": angle})
        else:
            r = tool.spawn_ped(4, 7, tx, ty, pz); th = r.get("handle", -1); time.sleep(.25)
            targets.append({"kind": "ped", "handle": th, "h0": health_of(tool, th), "angle": angle})
    tool.give_weapon(w, 300); tool.select_weapon(w); tool.set_heading(0.0); time.sleep(.3)
    tool.pad_set(RightShoulder1=255); time.sleep(.6)
    tool.pad_set(ButtonCircle=255); time.sleep(1.4)
    firing = tool.script(gt.ScriptBuilder().op(736).i(ph)).get("cond")
    tool.pad_clear(); time.sleep(1.0)
    hits = []; after = []
    for t in targets:
        if t["kind"] == "car":
            v = tool.vehicle_info(t["handle"]); h = v.get("health") if v.get("valid") else None
        else:
            h = health_of(tool, t["handle"])
        changed = (h is None and t["h0"] is not None) or (h is not None and t["h0"] is not None and float(h) < float(t["h0"]) - 1)
        after.append({"angle": t["angle"], "h0": t["h0"], "after": h})
        if changed: hits.append({"angle": t["angle"], "h0": t["h0"], "after": h})
    p = tool.state().get("player") or {}
    check("aimed_target_hit", bool(hits), {"weapon": w, "is_shooting": firing, "targets": after, "hits": hits, "alive": bool(p)})
    for t in targets:
        try:
            if t["kind"] == "car": tool.delete_vehicle(t["handle"])
            else: tool.delete_ped(t["handle"])
        except Exception: pass

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--task", required=True, choices=("homing_ring", "flame_ring"))
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME)); ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT); ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args(); stamp = time.strftime("%Y%m%d_%H%M%S")
    out = Path(args.runtime) / f"weapon_aim_{args.task}_{stamp}.json"; checks = []; pid = client = None
    res = {"task": args.task, "ok": False, "checks": checks}
    try:
        pid, client, tool = launch(args.port, args.game_dir, args.dll)
        run(args.task, tool, checks); res["ok"] = bool(checks and all(c["ok"] for c in checks))
    except Exception as e:
        import traceback; res["error"] = repr(e); res["traceback"] = traceback.format_exc()[-600:]
    finally:
        if client:
            try: client.close()
            except Exception: pass
        if pid:
            try: gt.terminate_pid(pid)
            except Exception: pass
        time.sleep(.4); out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"task": args.task, "ok": res.get("ok"), "passed": sum(1 for c in checks if c["ok"]), "total": len(checks), "failed": [c["name"] for c in checks if not c["ok"]], "error": res.get("error")}, ensure_ascii=False)[:700], flush=True)
    sys.exit(0 if res.get("ok") else 1)

if __name__ == "__main__":
    main()
