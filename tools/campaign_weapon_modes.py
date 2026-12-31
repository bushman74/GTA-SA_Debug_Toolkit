#!/usr/bin/env python3
"""Parallel weapon-mode campaign: high-skill dual wield, sustained flamethrower, knife attack, train create/move."""
from __future__ import annotations
import argparse, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_overlooks import DEFAULT_DLL, DEFAULT_GAME, DEFAULT_RUNTIME, launch

def health_of(tool, handle, x, y, z):
    near = tool.nearby_peds(x, y, z, radius=40, limit=64)
    for e in near.get("entities", []):
        if ((int(e.get("slot", -1)) << 8) | int(e.get("ref", 0))) == handle: return e.get("health")
    return None

def run(task, tool, checks):
    def check(name, ok, detail=None):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        print(json.dumps({"task": task, "check": name, "ok": bool(ok), "detail": detail}, ensure_ascii=False)[:600], flush=True)
    st = tool.state().get("player") or {}; px, py, pz = float(st.get("x", 2488)), float(st.get("y", -1668)), float(st.get("z", 13.3)); ph = st.get("handle")
    if task.startswith("dual_"):
        _, gun, level = task.split("_")
        w = {"pistol": 22, "uzi": 28, "tec9": 32}[gun]; stat = 69 if gun == "pistol" else 75
        tool.stat_set(stat, 0.0 if level == "low" else 1000.0); time.sleep(.25)
        tool.give_weapon(w, 200); tool.select_weapon(w); time.sleep(.35)
        p0 = tool.state().get("player") or {}; w0 = p0.get("weapon") or {}
        tool.pad_set(ButtonCircle=255); time.sleep(.30); tool.pad_clear(); time.sleep(.20)
        p1 = tool.state().get("player") or {}; w1 = p1.get("weapon") or {}
        b = (w0.get("clip"), w0.get("total")); a = (w1.get("clip"), w1.get("total"))
        used = (b[0] - a[0]) if isinstance(b[0], int) and isinstance(a[0], int) else None
        detail = {"weapon": w, "skill_stat": stat, "skilled": level, "before": b, "after": a, "clip_used": used}
        if level == "high": check(f"dual_{gun}_high_fire", bool(used is not None and used >= 2), detail)
        else: check(f"dual_{gun}_low_fire", bool(used is not None and used >= 1), detail)
    elif task == "flame_hold":
        tool.give_weapon(37, 300); tool.select_weapon(37); time.sleep(.3)
        p0 = tool.state().get("player") or {}; a0 = (p0.get("weapon") or {}); b = (a0.get("clip"), a0.get("total"))
        tool.pad_set(ButtonCircle=255); time.sleep(1.5)
        firing = tool.script(gt.ScriptBuilder().op(736).i(ph)).get("cond")
        tool.pad_clear(); time.sleep(.4)
        p1 = tool.state().get("player") or {}; a1 = (p1.get("weapon") or {}); a = (a1.get("clip"), a1.get("total"))
        used = (b[0] - a[0]) if isinstance(b[0], int) and isinstance(a[0], int) else None
        check("flame_sustained_fire", bool(used is not None and used >= 5 and firing), {"before": b, "after": a, "clip_used": used, "is_shooting": firing})
    elif task == "knife_task":
        ped = tool.spawn_ped(4, 7, px, py + 1.2, pz); th = ped.get("handle", -1); time.sleep(.4)
        h0 = health_of(tool, th, px, py + 1.2, pz)
        tool.give_weapon(4, 1); tool.select_weapon(4); tool.set_heading(0.0); time.sleep(.2)
        tr = tool.script(gt.ScriptBuilder().op(1588).i(ph).i(th).i(0).i(0).i(0)); time.sleep(3.0)
        h1 = health_of(tool, th, px, py + 1.2, pz); st2 = tool.state().get("player") or {}
        check("knife_attack_hits", bool(tr.get("ok") and h0 is not None and (h1 is None or float(h1) < float(h0) - 1)), {"before": h0, "after": h1, "alive": bool(st2)})
        if th >= 0:
            try: tool.delete_ped(th)
            except Exception: pass
    elif task == "train_guarded":
        for m in (449, 537, 538, 569, 570, 590): tool.load_model(m)
        tool.script(gt.ScriptBuilder().op(0x06D9))
        b = gt.ScriptBuilder(); out = b.local_out(); b.op(0x06D8).i(0).f(828.765).f(-397.226).f(20.411).i(1).out(out)
        r = tool.script(b); h = r.get("locals", [0] * 32)[out] if r.get("ok") else -1
        check("train_create", bool(r.get("ok") and h > 0), {"handle": h})
        if h > 0:
            time.sleep(.5); vi0 = tool.vehicle_info(h)
            sp = tool.script(gt.ScriptBuilder().op(0x06DC).i(h).f(60.0)); time.sleep(2.0)
            vi1 = tool.vehicle_info(h); der = tool.script(gt.ScriptBuilder().op(2433).i(h)).get("cond")
            check("train_moved", bool(vi0.get("valid") and vi1.get("valid") and abs(float(vi1.get("y", 0)) - float(vi0.get("y", 0))) > 1), {"before": vi0.get("y"), "after": vi1.get("y"), "speed": sp})
            check("train_derail_flag_queried", bool(der is not None), {"derailed": der})
        tool.script(gt.ScriptBuilder().op(0x06D9))
    else: raise ValueError(task)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--task", required=True)
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME)); ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT); ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args(); stamp = time.strftime("%Y%m%d_%H%M%S")
    out = Path(args.runtime) / f"wmodes_{args.task}_{stamp}.json"; checks = []; pid = client = None; res = {"task": args.task, "ok": False, "checks": checks}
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
        print(json.dumps({"task": args.task, "ok": res.get("ok"), "passed": sum(1 for c in checks if c["ok"]), "total": len(checks), "failed": [c["name"] for c in checks if not c["ok"]], "error": res.get("error")}, ensure_ascii=False)[:700], flush=True)
    sys.exit(0 if res.get("ok") else 1)

if __name__ == "__main__":
    main()
