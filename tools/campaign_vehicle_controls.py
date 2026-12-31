#!/usr/bin/env python3
"""Parallel vehicle-controls campaign: hydraulics, packer, towtruck, forklift, headshot, aimed weapons, crane scripts."""
from __future__ import annotations
import argparse, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_overlooks import DEFAULT_DLL, DEFAULT_GAME, DEFAULT_RUNTIME, launch

HYD = {"hydraulic_savanna": 567, "hydraulic_blade": 536, "hydraulic_broadway": 575, "hydraulic_tahoma": 566, "hydraulic_voodoo": 412}

def nearby_ped(tool, handle):
    st = tool.state().get("player") or {}; x, y, z = float(st.get("x", 2488)), float(st.get("y", -1668)), float(st.get("z", 13.3))
    for e in tool.nearby_peds(x, y, z, radius=40, limit=64).get("entities", []):
        if ((int(e.get("slot", -1)) << 8) | int(e.get("ref", 0))) == handle: return e
    return None

def run(task, tool, checks):
    def check(name, ok, detail=None):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        print(json.dumps({"task": task, "check": name, "ok": bool(ok), "detail": detail}, ensure_ascii=False)[:700], flush=True)
    st = tool.state().get("player") or {}; px, py, pz = float(st.get("x", 2488)), float(st.get("y", -1668)), float(st.get("z", 13.3)); ph = st.get("handle")
    if task in HYD:
        model = HYD[task]
        v = tool.spawn_vehicle(model, px + 3.0, py, pz + .5, 0.0); h = v.get("handle", -1); time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.5)
        tool.script(gt.ScriptBuilder().op(2047).i(h).i(1)); time.sleep(.4)
        v0 = tool.vehicle_info(h); s0 = int(v0.get("suspension", 0) or 0)
        tool.pad_set(ShockButtonL=255); time.sleep(.25); tool.pad_clear(); time.sleep(.25)
        v1 = tool.vehicle_info(h); s1 = int(v1.get("suspension", 0) or 0)
        tool.pad_set(ShockButtonR=255); time.sleep(.8); tool.pad_clear(); time.sleep(.2)
        v2 = tool.vehicle_info(h); s2 = int(v2.get("suspension", 0) or 0)
        check("hydraulics_spawned", bool(v.get("ok") and h >= 0), {"spawn": v, "before": v0})
        check("hydraulics_bounce_changes_suspension", bool(s1 != s0 or s2 != s0), {"s0": s0, "horn": s1, "jump": s2})
        tool.leave_vehicle()
        try: tool.delete_vehicle(h)
        except Exception: pass
    elif task in ("packer_ramp",):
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
    elif task == "towtruck_real":
        truck = tool.spawn_vehicle(525, px + 3.0, py, pz + .5, 0.0); h = truck.get("handle", -1); time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.5)
        # lower hoist fully
        tool.pad_set(RightStickY=-128); time.sleep(4.5); tool.pad_clear(); time.sleep(.2)
        tv = tool.vehicle_info(h); tsusp = int(tv.get("suspension", 0) or 0)
        real = False; carh = -1; used = None; tried = []
        for dx in (0.0, -1.0, 1.0):
            for dy in (-2.0, -3.0, -4.0, -5.0, -6.0):
                c = tool.spawn_vehicle(411, px + 3.0 + dx, py + dy, pz + .5, 0.0); ch = c.get("handle", -1); time.sleep(.3)
                tried.append({"dx": dx, "dy": dy, "spawn": c})
                time.sleep(.4)
                att = bool(tool.script(gt.ScriptBuilder().op(1963).i(ch).i(h)).get("cond"))
                if att:
                    real = True; carh = ch; used = {"dx": dx, "dy": dy}; break
                try: tool.delete_vehicle(ch)
                except Exception: pass
            if real: break
        method = "real-hoist" if real else "script-attach"
        if not real:
            c = tool.spawn_vehicle(411, px + 3.0, py - 3.0, pz + .5, 0.0); carh = c.get("handle", -1); time.sleep(.4)
            tool.script(gt.ScriptBuilder().op(2195).i(carh).i(h)); time.sleep(.4)
        # raise and pull
        tool.pad_set(RightStickY=128); time.sleep(1.0); tool.pad_clear(); time.sleep(.2)
        c0 = tool.vehicle_info(carh)
        tool.script(gt.ScriptBuilder().op(1210).i(h).f(12.0)); time.sleep(1.5)
        c1 = tool.vehicle_info(carh)
        moved = 0.0
        if c0.get("valid") and c1.get("valid"):
            moved = ((float(c1.get("x", 10)) - float(c0.get("x", 0))) ** 2 + (float(c1.get("y", 10)) - float(c0.get("y", 0))) ** 2) ** .5
        att_drive = bool(tool.script(gt.ScriptBuilder().op(1963).i(carh).i(h)).get("cond"))
        check("towtruck_hoist_input", bool(tsusp != 0), {"suspension_after_down": tsusp})
        check("towtruck_real_pickup", bool(real), {"method": method, "used_offset": used, "tried": len(tried)})
        check("towtruck_pulled_car", bool(att_drive and moved > 0.5), {"moved": moved, "attached": att_drive, "method": method})
        tool.leave_vehicle()
        for x in (carh, h):
            if x >= 0:
                try: tool.delete_vehicle(x)
                except Exception: pass
    elif task == "forklift_lift_object":
        v = tool.spawn_vehicle(530, px + 3.0, py, pz + .4, 0.0); h = v.get("handle", -1); time.sleep(.4)
        obj = tool.spawn_object(1224, px + 3.0, py + 2.2, pz + .2); oh = obj.get("handle", -1); time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.5)
        o0 = tool.object_info(oh); v0 = tool.vehicle_info(h)
        # lower/raise forks then drive into box and raise
        tool.pad_set(RightStickY=-128); time.sleep(1.0); tool.pad_clear(); time.sleep(.2)
        tool.script(gt.ScriptBuilder().op(1210).i(h).f(3.0)); time.sleep(.8)
        tool.script(gt.ScriptBuilder().op(1210).i(h).f(0.0)); time.sleep(.2)
        tool.pad_set(RightStickY=128); time.sleep(1.2); tool.pad_clear(); time.sleep(.3)
        o1 = tool.object_info(oh); v1 = tool.vehicle_info(h)
        moved = 0.0; dz = 0.0
        if o0.get("valid") and o1.get("valid"):
            moved = ((o1.get("x", 0) - o0.get("x", 0)) ** 2 + (o1.get("y", 0) - o0.get("y", 0)) ** 2) ** .5
            dz = float(o1.get("z", 0)) - float(o0.get("z", 0))
        check("forklift_spawned", bool(v.get("ok") and obj.get("ok") and h >= 0 and oh >= 0), {"vehicle": v, "object": obj})
        check("forklift_object_lifted", bool(moved > 0.2 or dz > 0.15), {"before": o0, "after": o1, "moved": moved, "dz": dz, "susp": [v0.get("suspension"), v1.get("suspension")]})
        tool.leave_vehicle()
        for x, kind in ((oh, 'obj'), (h, 'veh')):
            if x >= 0:
                try: (tool.delete_object if kind == 'obj' else tool.delete_vehicle)(x)
                except Exception: pass
    elif task == "headshot_compare":
        ped1 = tool.spawn_ped(4, 7, px, py + 4.0, pz); p1 = ped1.get("handle", -1)
        ped2 = tool.spawn_ped(4, 7, px, py + 7.0, pz); p2 = ped2.get("handle", -1); time.sleep(.4)
        e1 = nearby_ped(tool, p1); e2 = nearby_ped(tool, p2)
        if e1 and e2:
            b = tool.script(gt.ScriptBuilder().op(0x06BC).f(px).f(py).f(pz + .7).f(e1["x"]).f(e1["y"]).f(e1["z"] + .8).i(20)); time.sleep(.3)
            h = tool.script(gt.ScriptBuilder().op(0x06BC).f(px).f(py).f(pz + .7).f(e2["x"]).f(e2["y"]).f(e2["z"] + 1.55).i(20)); time.sleep(.4)
            a1 = nearby_ped(tool, p1); a2 = nearby_ped(tool, p2)
            h1 = a1.get("health") if a1 else None; h2 = a2.get("health") if a2 else None
        else:
            b = h = None; h1 = h2 = None
        check("headshot_spawned", bool(e1 and e2), {"ped1": e1, "ped2": e2})
        check("body_and_head_hit", bool(h1 is None or (e1 and h1 is not None and h1 < 100) and (h2 is None or h2 < 100)), {"body": {"task": b, "health": h1}, "head": {"task": h, "health": h2}})
        check("headshot_more_damage", bool((h1 is None and h2 is not None) or (h2 is not None and h1 is not None and h2 < h1)), {"body_after": h1, "head_after": h2})
        for q in (p1, p2):
            if q >= 0:
                try: tool.delete_ped(q)
                except Exception: pass
    elif task in ("sniper_aim", "rocket_aim"):
        w = 34 if task == "sniper_aim" else 35; iscar = task == "rocket_aim"
        tx, ty = px + 5.0, py
        if iscar:
            r = tool.spawn_vehicle(411, tx, ty, pz + .5, 0.0); th = r.get("handle", -1); time.sleep(.4); h0 = tool.vehicle_info(th).get("health")
        else:
            r = tool.spawn_ped(4, 7, tx, ty, pz); th = r.get("handle", -1); time.sleep(.3); ee = nearby_ped(tool, th); h0 = ee.get("health") if ee else None
        tool.give_weapon(w, 300); tool.select_weapon(w); time.sleep(.3)
        tool.pad_set(RightShoulder1=255); time.sleep(.5); tool.pad_set(ButtonCircle=255); time.sleep(1.4)
        firing = tool.script(gt.ScriptBuilder().op(736).i(ph)).get("cond")
        tool.pad_clear(); time.sleep(.8)
        if iscar:
            vi = tool.vehicle_info(th); h1 = vi.get("health") if vi.get("valid") else None; gone = not vi.get("valid")
        else:
            ee = nearby_ped(tool, th); h1 = ee.get("health") if ee else None; gone = ee is None
        p = tool.state().get("player") or {}; aw = p.get("weapon") or {}
        hit = bool(gone or (h1 is not None and h0 is not None and float(h1) < float(h0) - 1))
        check("aimed_fire_hit", bool(hit), {"weapon": w, "is_shooting": firing, "weapon_after": aw, "before": h0, "after": h1})
        try:
            if iscar: tool.delete_vehicle(th)
            else: tool.delete_ped(th)
        except Exception: pass
    elif task == "port_crane_script":
        results = []
        for name in ("crane1", "crane2", "crane3"):
            r = tool.start_streamed_script(name=name); time.sleep(.4)
            scripts = tool.active_scripts().get("scripts", [])
            active = [s for s in scripts if name in str(s.get("name", "")).lower() or str(s.get("ptr", "")).lower() == str(r.get("script", "")).lower()]
            results.append({"name": name, "start": r, "active": bool(active)})
        check("crane_scripts_started", any(x["active"] for x in results), {"results": results})
    else:
        raise ValueError(task)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--task", required=True)
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME)); ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT); ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args(); stamp = time.strftime("%Y%m%d_%H%M%S")
    out = Path(args.runtime) / f"vehicle_controls_{args.task}_{stamp}.json"; checks = []; pid = client = None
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
                          "total": len(checks), "failed": [c["name"] for c in checks if not c["ok"]], "error": res.get("error")}, ensure_ascii=False)[:700], flush=True)
    sys.exit(0 if res.get("ok") else 1)

if __name__ == "__main__":
    main()
