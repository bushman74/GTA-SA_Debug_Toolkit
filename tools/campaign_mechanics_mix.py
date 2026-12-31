#!/usr/bin/env python3
"""Mixed 12-lane mechanics batch: 12 distinct tasks across casino/arcade/pool, gym masters,
prostitute spawn, natural rollover burn and forklift/towtruck controls."""
from __future__ import annotations
import argparse, json, math, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_overlooks import DEFAULT_DLL, DEFAULT_GAME, DEFAULT_RUNTIME, launch

def check(checks, name, ok, detail=None):
    checks.append({"name": name, "ok": bool(ok), "detail": detail})
    print(json.dumps({"check": name, "ok": bool(ok), "detail": detail}, ensure_ascii=False)[:1400], flush=True)

def active_names(tool):
    return [str(s.get("name", "")) for s in ((tool.active_scripts() or {}).get("scripts") or [])]

def hud_new(tool, before):
    h = tool.hud_text() or {}
    vals = [h.get("message", ""), h.get("help", "")] + list(h.get("big") or [])
    return [v for v in vals if v and v not in before]

def hud_snapshot(tool):
    h = tool.hud_text() or {}
    return {v for v in ([h.get("message", ""), h.get("help", "")] + list(h.get("big") or [])) if v}

def triangle(tool, hold=.14):
    tool.pad_set(ButtonTriangle=255); time.sleep(hold); tool.pad_clear(); time.sleep(.25)

def find_near_objects(tool, model=None, radius=25.0, limit=64):
    p = tool.state().get("player") or {}
    x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
    objs = (tool.nearby_objects(x, y, z, radius=radius, limit=limit) or {}).get("objects") or []
    if model is not None:
        objs = [o for o in objs if int(o.get("model", -1)) == model]
    return objs

def obj_heading(tool, h):
    b = gt.ScriptBuilder(); o = b.local_out(); b.op(0x0176).i(h).out(o).end()
    r = tool.script(b); vals = r.get("locals") or []
    if o < len(vals):
        import struct
        v = vals[o]
        if isinstance(v, int):
            return struct.unpack('<f', struct.pack('<i', v))[0]
    return 0.0

def scan_interact(tool, ox, oy, oz, heading, candidates, area=0, radius=1.5):
    """Try candidate local offsets around an object; return per-candidate HUD observations."""
    hits = []; before = hud_snapshot(tool)
    for idx, (lx, ly, lz) in enumerate(candidates):
        hr = math.radians(heading)
        # GTA local x right, y forward; rotate local coords by heading
        wx = ox + lx * math.cos(hr) - ly * math.sin(hr)
        wy = oy + lx * math.sin(hr) + ly * math.cos(hr)
        wz = oz + lz
        tool.teleport(wx, wy, wz, area); time.sleep(.12)
        triangle(tool); time.sleep(.12)
        h = tool.hud_text() or {}
        new = hud_new(tool, before)
        money = (tool.state().get("player") or {}).get("money")
        if new or (h.get("help") or "") not in before:
            hits.append({"i": idx, "offset": [lx, ly, lz], "pos": [wx, wy, wz], "hud": h, "new": new, "money": money})
            if new: break
    return hits

def brain_spawn(tool, name, model, phase=0.0):
    for k in (0x0664, 0x0618, 0x1E20): tool.script_global(k, value=0)
    try: tool.load_streamed_script(name=name); time.sleep(.15)
    except Exception: pass
    p = tool.state().get("player") or {}
    x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
    # spawn slightly to the side/front at ground height
    sx, sy = x + 2.5 * math.cos(phase), y + 2.5 * math.sin(phase)
    r = tool.start_brain(name=name, model=model, x=sx, y=sy, z=z)
    time.sleep(.8)
    h = int(r.get("object_handle", -1)) if r.get("ok") else -1
    oi = tool.object_info(h) if h >= 0 else {}
    return r, h, oi

def run(task, tool, checks):
    if task == "casino_blackjack_state":
        tool.script_global(0x0664, value=0); tool.enter_interior(index=293); time.sleep(1.4)
        ac = active_names(tool); objs = find_near_objects(tool, model=2188, radius=25.0)
        ok_info = []
        for o in objs[:2]:
            h = (int(o.get("slot", 0)) << 8) | int(o.get("ref", 0))
            ok_info.append(tool.object_info(h))
        check(checks, "blackjack_script_and_table",
              any("blackj" in n.lower() for n in ac) and bool(objs) and all(x.get("valid") for x in ok_info),
              {"active": [n for n in ac if "black" in n.lower()], "tables": objs[:4], "object_info": ok_info})
    elif task == "casino_roulette_state":
        tool.script_global(0x0664, value=0); tool.enter_interior(index=293); time.sleep(1.0)
        tool.teleport(1118.07, -9.57, 1002.09, 12); time.sleep(1.4)
        ac = active_names(tool); objs = sum([find_near_objects(tool, model=m, radius=20.0) for m in (1895, 1896, 1897, 1898)], [])
        check(checks, "roulette_script_and_table",
              any("wof" in n.lower() for n in ac) and bool(objs),
              {"active": [n for n in ac if "wof" in n.lower() or "roul" in n.lower()], "wheel_objects": objs[:6]})
    elif task in ("casino_slots", "casino_otb"):
        if task == "casino_slots":
            r, h, oi = brain_spawn(tool, "slot_machine", 2325, 0.3)
            names = [n for n in active_names(tool) if any(k in n.lower() for k in ("slot", "bandit", "vidpok"))]
            check(checks, "slot_machine_brain_active", bool(r.get("ok") and h >= 0 and oi.get("valid") and names),
                  {"start": r, "object": oi, "active": names})
            cands = [(0, -1.0, -0.5), (0, 1.0, -0.5), (0, -1.0, 0.0), (1.0, 0, -0.5), (-1.0, 0, -0.5)]
        else:
            r, h, oi = brain_spawn(tool, "otb_script", 2754, 0.3)
            names = [n for n in active_names(tool) if "otb" in n.lower()]
            check(checks, "otb_brain_active", bool(r.get("ok") and h >= 0 and oi.get("valid") and names),
                  {"start": r, "object": oi, "active": names})
            cands = [(-1.0, 0, 0), (1.0, 0, 0), (0, -1.0, 0), (0, 1.0, 0)]
        if h >= 0 and oi.get("valid"):
            hd = 0.0
            hits = scan_interact(tool, float(oi.get("x", 0)), float(oi.get("y", 0)), float(oi.get("z", 0)), hd, cands)
            g_b10 = (tool.script_global(0x0B10) or {}).get("int")
            check(checks, task + "_interaction_or_prompt", bool(hits or g_b10), {"hits": hits[:2], "g0B10": g_b10, "hud_end": tool.hud_text()})
    elif task in ("arcade_play", "pool_table", "basketball_hoop"):
        if task == "arcade_play":
            r, h, oi = brain_spawn(tool, "arcade", 2872, 0.3)
            names = [n for n in active_names(tool) if "arcade" in n.lower()]
            check(checks, "arcade_brain_active", bool(r.get("ok") and h >= 0 and oi.get("valid") and names),
                  {"start": r, "object": oi, "active": names})
            hd = 0.0
            hits = scan_interact(tool, float(oi.get("x", 0)), float(oi.get("y", 0)), float(oi.get("z", 0)), hd,
                                 [(0, -1.0, 1.0), (0, -1.0, 0.5), (0, -1.0, 0.0), (0, 1.0, 1.0), (1.0, 0, 1.0), (-1.0, 0, 1.0)])
            g_b10 = (tool.script_global(0x0B10) or {}).get("int")
            check(checks, "arcade_interaction_or_prompt", bool(hits or g_b10), {"hits": hits[:2], "g0B10": g_b10, "hud_end": tool.hud_text()})
        elif task == "pool_table":
            r, h, oi = brain_spawn(tool, "pool_script", 2964, 0.3)
            names = [n for n in active_names(tool) if n.lower() in ("pool", "pool_script")]
            g = (tool.script_global(0x93D8) or {}).get("int")
            check(checks, "pool_brain_and_global", bool(r.get("ok") and h >= 0 and oi.get("valid") and names and g == 1),
                  {"start": r, "object": oi, "active": names, "g93D8": g})
        else:
            r, h, oi = brain_spawn(tool, "basketb", 946, 0.3)
            names = [n for n in active_names(tool) if "basket" in n.lower() or "ball" in n.lower()]
            check(checks, "basketball_brain_active", bool(r.get("ok") and h >= 0 and oi.get("valid") and names),
                  {"start": r, "object": oi, "active": names})
    elif task in ("gym_master_ls", "gym_master_sf", "gym_master_lv"):
        idx = {"gym_master_ls": 295, "gym_master_sf": 300, "gym_master_lv": 301}[task]
        mis = {"gym_master_ls": 114, "gym_master_sf": 115, "gym_master_lv": 116}[task]
        name = {114: "GYMLS", 115: "GYMSF", 116: "GYMLV"}[mis]
        tool.script_global(0x0664, value=0); tool.enter_interior(index=idx); time.sleep(1.0)
        r = tool.launch_mission(mis); time.sleep(3.0)
        ac = active_names(tool); p = tool.state().get("player") or {}
        peds = (tool.nearby_peds(float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0)), radius=30.0, limit=32) or {}).get("entities") or []
        models = {}
        for q in peds: models[q.get("model")] = models.get(q.get("model"), 0) + 1
        flags = {hex(k): (tool.script_global(k) or {}).get("int") for k in (0x7F60, 0x7F64, 0x7F68, 0x7F6C, 0x7F70, 0x7F74, 0x25B0)}
        check(checks, name + "_mission_started", bool(r.get("ok") and any(n.lower() == "gymls" or n.lower() == "gymsf" or n.lower() == "gymlv" for n in ac)),
              {"launch": r, "active_mission": [n for n in ac if n.lower().startswith("gym")], "peds_near": models,
               "flags": flags, "hud": tool.hud_text(), "help": tool.hud_help()})
        check(checks, name + "_trainer_peds_present", bool(len([q for q in peds if int(q.get("model", 0)) != 0]) >= 1),
              {"peds_near": models})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "prostitute_spawn":
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        v = tool.spawn_vehicle(411, x + 2.0, y, z + .5, 0.0); vh = v.get("handle", -1); time.sleep(.3)
        tool.warp_vehicle(vh); time.sleep(.4)
        r = tool.spawn_ped(22, 63, x + 1.2, y + 1.2, z + .2); time.sleep(.8)
        ph = r.get("handle", -1); st = tool.state().get("player") or {}
        near = (tool.nearby_peds(x + 1.2, y + 1.2, z + .2, radius=5.0, limit=16) or {}).get("entities") or []
        own = [q for q in near if int(q.get("model", -1)) == 63]
        check(checks, "prostitute_spawned", bool(r.get("ok") and ph >= 0 and own),
              {"spawn": r, "nearby_model63": own, "player_vehicle": st.get("vehicle")})
        time.sleep(1.5)
        near2 = (tool.nearby_peds(x + 1.2, y + 1.2, z + .2, radius=8.0, limit=24) or {}).get("entities") or []
        own2 = [q for q in near2 if int(q.get("model", -1)) == 63]
        check(checks, "prostitute_state_observed", bool(own2),
              {"ped_after": own2, "nearby_count": len(near2)})
        try: tool.delete_ped(ph)
        except Exception: pass
        try: tool.leave_vehicle(); tool.delete_vehicle(vh)
        except Exception: pass
    elif task.startswith("rollover_burn"):
        rmodel = int(task.split("_")[-1]) if task.split("_")[-1].isdigit() else 411
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        v = tool.spawn_vehicle(rmodel, x + 2.0, y, z + .5, 0.0); h = v.get("handle", -1); time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.4)
        v0 = tool.vehicle_info(h)
        tool.script(gt.ScriptBuilder().op(400).i(h))  # ADD_UPSIDEDOWN_CAR_CHECK
        tool.script(gt.ScriptBuilder().op(1841).i(h).f(180.0)); time.sleep(.8)
        upside = tool.script(gt.ScriptBuilder().op(500).i(h)).get("cond")
        samples = []; destroyed_at = None
        for i in range(12):
            time.sleep(1.0)
            vi = tool.vehicle_info(h)
            samples.append({"t": i + 1, "valid": vi.get("valid"), "health": vi.get("health")})
            if not vi.get("valid") or float(vi.get("health", 999) or 0) <= 0:
                destroyed_at = i + 1; break
        vend = tool.vehicle_info(h)
        damaged = (not vend.get("valid")) or float(vend.get("health", 999) or 0) < float(v0.get("health", 999) or 0)
        check(checks, "natural_upsidedown_burn", bool(upside and damaged),
              {"upside_down": upside, "before": v0, "samples": samples, "destroyed_at": destroyed_at,
               "after": vend, "player_alive": bool(tool.state().get("player"))})
        try: tool.leave_vehicle()
        except Exception: pass
    elif task == "forklift_carry":
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        v = tool.spawn_vehicle(530, x + 3.0, y, z + .4, 0.0); h = v.get("handle", -1); time.sleep(.4)
        obj = tool.spawn_object(1224, x + 3.0, y + 2.4, z + .1); oh = obj.get("handle", -1); time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.5)
        v0 = tool.vehicle_info(h); s0 = int(v0.get("suspension", 0) or 0)
        o0 = tool.object_info(oh)
        tool.pad_set(RightStickY=-128); time.sleep(1.2); tool.pad_clear(); time.sleep(.2)
        v1 = tool.vehicle_info(h); s1 = int(v1.get("suspension", 0) or 0)
        tool.pad_set(RightStickY=128); time.sleep(1.2); tool.pad_clear(); time.sleep(.2)
        v2 = tool.vehicle_info(h); s2 = int(v2.get("suspension", 0) or 0)
        o1 = tool.object_info(oh)
        dz = float(o1.get("z", 0)) - float(o0.get("z", 0)) if o0.get("valid") and o1.get("valid") else 0.0
        check(checks, "forklift_forks_move", bool(s1 != s0 and s2 != s1),
              {"down_input": [s0, s1], "up_input": [s1, s2]})
        check(checks, "forklift_object_present", bool(o0.get("valid")), {"object": o0, "after": o1, "dz": dz})
        try: tool.leave_vehicle(); tool.delete_object(oh); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "towtruck_hoist":
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        truck = tool.spawn_vehicle(525, x + 3.0, y, z + .5, 0.0); h = truck.get("handle", -1); time.sleep(.4)
        car = tool.spawn_vehicle(411, x + 3.0, y - 3.8, z + .5, 0.0); c = car.get("handle", -1); time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.5)
        tool.pad_set(RightStickY=-128); time.sleep(1.4); tool.pad_clear(); time.sleep(.25)
        real_attach = bool(tool.script(gt.ScriptBuilder().op(1963).i(c).i(h)).get("cond"))
        st = tool.state().get("player") or {}
        check(checks, "towtruck_spawn_and_enter", bool(truck.get("ok") and car.get("ok") and h >= 0 and c >= 0 and st.get("vehicle")),
              {"truck": truck, "car": car, "player_vehicle": st.get("vehicle"), "real_hoist_attach": real_attach})
        try: tool.leave_vehicle(); tool.delete_vehicle(c); tool.delete_vehicle(h)
        except Exception: pass
    else:
        raise ValueError("unknown task " + task)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--task", required=True)
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME)); ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT); ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    a = ap.parse_args(); stamp = time.strftime("%Y%m%d_%H%M%S")
    out = Path(a.runtime) / f"mix_{a.task}_{stamp}.json"; checks = []
    res = {"task": a.task, "ok": False, "checks": checks}; pid = client = None
    try:
        pid, client, tool = launch(a.port, a.game_dir, a.dll)
        try: client.sock.settimeout(65)
        except Exception: pass
        run(a.task, tool, checks); res["ok"] = bool(checks and all(c["ok"] for c in checks))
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
    print(json.dumps({"task": a.task, "ok": res.get("ok"), "failed": [c["name"] for c in checks if not c["ok"]], "error": res.get("error")}, ensure_ascii=False)[:700], flush=True)
    sys.exit(0 if res.get("ok") else 1)

if __name__ == "__main__":
    main()
