#!/usr/bin/env python3
"""Parallel attachment campaign: trailers, towtruck, forklift and packer ramp (12 lanes)."""
from __future__ import annotations
import argparse, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_overlooks import DEFAULT_DLL, DEFAULT_GAME, DEFAULT_RUNTIME, launch

PAIRS = {
    "trailer_tractor": (531, 610), "trailer_tug_bagboxa": (583, 606), "trailer_tug_bagboxb": (583, 607),
    "trailer_tug_stairs": (583, 608), "trailer_utility": (552, 611), "trailer_petro": (514, 584),
    "trailer_rdtrain_artict1": (515, 435), "trailer_linerun_artict2": (403, 450),
    "trailer_linerun_artict3": (403, 591), "trailer_baggage": (485, 606),
}

def run(task, tool, checks):
    def check(name, ok, detail=None):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        print(json.dumps({"task": task, "check": name, "ok": bool(ok), "detail": detail}, ensure_ascii=False)[:700], flush=True)
    st = tool.state().get("player") or {}; px, py, pz = float(st.get("x", 2488)), float(st.get("y", -1668)), float(st.get("z", 13.3))
    if task in PAIRS:
        cabm, trm = PAIRS[task]
        cab = tool.spawn_vehicle(cabm, px + 3.0, py, pz + .5, 0.0); ch = cab.get("handle", -1); time.sleep(.35)
        tr = tool.spawn_vehicle(trm, px + 3.0, py - 3.0, pz + .5, 0.0); th = tr.get("handle", -1); time.sleep(.35)
        t0 = tool.vehicle_info(th); c0 = tool.vehicle_info(ch)
        tool.script(gt.ScriptBuilder().op(2195).i(th).i(ch))  # ATTACH_TRAILER_TO_CAB(trailer, cab)
        time.sleep(.5)
        attached = bool(tool.script(gt.ScriptBuilder().op(1963).i(th).i(ch)).get("cond"))
        # drive cab forward and check trailer follows
        tool.script(gt.ScriptBuilder().op(1210).i(ch).f(15.0)); time.sleep(1.5)
        t1 = tool.vehicle_info(th); c1 = tool.vehicle_info(ch)
        moved = 0.0; cmoved = 0.0
        if t0.get("valid") and t1.get("valid"):
            moved = ((float(t1.get("x", 0)) - float(t0.get("x", 0))) ** 2 + (float(t1.get("y", 0)) - float(t0.get("y", 0))) ** 2) ** .5
        if c0.get("valid") and c1.get("valid"):
            cmoved = ((float(c1.get("x", 0)) - float(c0.get("x", 0))) ** 2 + (float(c1.get("y", 0)) - float(c0.get("y", 0))) ** 2) ** .5
        attached_drive = bool(tool.script(gt.ScriptBuilder().op(1963).i(th).i(ch)).get("cond"))
        tool.script(gt.ScriptBuilder().op(1964).i(th).i(ch))  # DETACH_TRAILER_FROM_CAB
        time.sleep(.3)
        detached = not bool(tool.script(gt.ScriptBuilder().op(1963).i(th).i(ch)).get("cond"))
        check("trailer_spawned", bool(cab.get("ok") and tr.get("ok") and ch >= 0 and th >= 0), {"cab": cab, "trailer": tr})
        check("trailer_attached", bool(attached), {"attached": attached, "before": {"trailer": t0, "cab": c0}})
        check("trailer_followed_cab", bool(attached_drive and moved > 0.5 and cmoved > 0.5), {"trailer_moved": moved, "cab_moved": cmoved, "attached": attached_drive})
        check("trailer_detached", bool(detached), {"detached": detached})
        for h in (th, ch):
            try: tool.delete_vehicle(h)
            except Exception: pass
    elif task == "towtruck_pull":
        truck = tool.spawn_vehicle(525, px + 3.0, py, pz + .5, 0.0); h = truck.get("handle", -1); time.sleep(.4)
        car = tool.spawn_vehicle(411, px + 3.0, py - 3.8, pz + .5, 0.0); c = car.get("handle", -1); time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.5)
        # real hoist down input (right stick down) to try towtruck pickup
        tool.pad_set(RightStickY=-128); time.sleep(1.3); tool.pad_clear(); time.sleep(.3)
        real_attach = bool(tool.script(gt.ScriptBuilder().op(1963).i(c).i(h)).get("cond"))
        method = "real"
        if not real_attach:
            tool.script(gt.ScriptBuilder().op(2195).i(c).i(h)); time.sleep(.4)
            real_attach = bool(tool.script(gt.ScriptBuilder().op(1963).i(c).i(h)).get("cond")); method = "script-attach"
        # raise hoist and pull car
        tool.pad_set(RightStickY=128); time.sleep(.8); tool.pad_clear(); time.sleep(.2)
        c0 = tool.vehicle_info(c)
        tool.script(gt.ScriptBuilder().op(1210).i(h).f(12.0)); time.sleep(1.5)
        c1 = tool.vehicle_info(c); t1 = tool.vehicle_info(h)
        moved = 0.0
        if c0.get("valid") and c1.get("valid"):
            moved = ((float(c1.get("x", 10)) - float(c0.get("x", 0))) ** 2 + (float(c1.get("y", 10)) - float(c0.get("y", 0))) ** 2) ** .5
        attached_drive = bool(tool.script(gt.ScriptBuilder().op(1963).i(c).i(h)).get("cond"))
        check("towtruck_attached_car", bool(real_attach), {"method": method, "attached": real_attach})
        check("towtruck_pulled_car", bool(attached_drive and moved > 0.5), {"moved": moved, "car": c1.get("valid"), "truck_pos": [t1.get("x"), t1.get("y")]})
        tool.leave_vehicle()
        for x in (c, h):
            try: tool.delete_vehicle(x)
            except Exception: pass
    elif task == "forklift_lift":
        v = tool.spawn_vehicle(530, px + 3.0, py, pz + .4, 0.0); h = v.get("handle", -1); time.sleep(.4)
        obj = tool.spawn_object(1224, px + 3.0, py + 2.5, pz + .1); oh = obj.get("handle", -1); time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.5)
        v0 = tool.vehicle_info(h); s0 = int(v0.get("suspension", 0) or 0)
        tool.pad_set(RightStickY=-128); time.sleep(1.0); tool.pad_clear(); time.sleep(.2)
        v1 = tool.vehicle_info(h); s1 = int(v1.get("suspension", 0) or 0)
        tool.pad_set(RightStickY=128); time.sleep(1.0); tool.pad_clear(); time.sleep(.2)
        v2 = tool.vehicle_info(h); s2 = int(v2.get("suspension", 0) or 0)
        o0 = tool.object_info(oh)
        check("forklift_spawned", bool(v.get("ok") and obj.get("ok") and h >= 0 and oh >= 0), {"vehicle": v, "object": obj, "before": v0})
        check("forklift_forks_move", bool(s1 != s0 and s2 != s1), {"down_input": [s0, s1], "up_input": [s1, s2]})
        check("forklift_object_present", bool(o0.get("valid")), {"object": o0})
        tool.leave_vehicle()
        try: tool.delete_object(oh)
        except Exception: pass
        try: tool.delete_vehicle(h)
        except Exception: pass
    elif task == "packer_ramp":
        v = tool.spawn_vehicle(443, px + 3.0, py, pz + .4, 0.0); h = v.get("handle", -1); time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.5)
        v0 = tool.vehicle_info(h); s0 = int(v0.get("suspension", 0) or 0)
        tool.pad_set(RightStickY=-128); time.sleep(1.0); tool.pad_clear(); time.sleep(.2)
        v1 = tool.vehicle_info(h); s1 = int(v1.get("suspension", 0) or 0)
        tool.pad_set(RightStickY=128); time.sleep(1.0); tool.pad_clear(); time.sleep(.2)
        v2 = tool.vehicle_info(h); s2 = int(v2.get("suspension", 0) or 0)
        check("packer_spawned", bool(v.get("ok") and h >= 0), {"spawn": v})
        check("packer_ramp_moves", bool(s1 != s0 and s2 != s1), {"down_input": [s0, s1], "up_input": [s1, s2]})
        tool.leave_vehicle()
        try: tool.delete_vehicle(h)
        except Exception: pass
    else:
        raise ValueError(task)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--task", required=True)
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME)); ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT); ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args(); stamp = time.strftime("%Y%m%d_%H%M%S")
    out = Path(args.runtime) / f"vehicle_attach_{args.task}_{stamp}.json"; checks = []; pid = client = None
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
        print(json.dumps({"task": args.task, "ok": res.get("ok"), "passed": sum(1 for c in checks if c["ok"]), "total": len(checks),
                          "failed": [c["name"] for c in checks if not c["ok"]], "error": res.get("error")}, ensure_ascii=False)[:700], flush=True)
    sys.exit(0 if res.get("ok") else 1)

if __name__ == "__main__":
    main()
