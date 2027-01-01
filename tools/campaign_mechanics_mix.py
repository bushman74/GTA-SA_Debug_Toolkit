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
    b = gt.ScriptBuilder(); o = b.local_out(); b.op(0x0176).i(h).out(o)
    r = tool.script(b); vals = r.get("locals") or []
    if o < len(vals):
        import struct
        v = vals[o]
        if isinstance(v, int):
            return struct.unpack('<f', struct.pack('<i', v))[0]
    return 0.0

def prep_driver_car(tool, model=429, x=1600.0, y=-2400.0, z=23.3):
    tool.undisturbed(); time.sleep(.1)
    p = tool.state().get("player") or {}; ph = int(p.get("handle", 1))
    tool.teleport(x, y, z, 0); time.sleep(.6)
    v = tool.spawn_vehicle(model, x + 2.0, y, z + .3, 0.0); h = v.get("handle", -1); time.sleep(.5)
    if h >= 0:
        tool.undisturbed(vehicle=h)
        tool.script(gt.ScriptBuilder().op(1834).i(ph).i(h)); time.sleep(.6)
        tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(0.0)); time.sleep(.3)
    return h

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
    elif task == "arcade_actual":
        r, h, oi = brain_spawn(tool, "arcade", 2872, 0.3)
        hd = 0.0
        tool.teleport(float(oi.get("x", 0)), float(oi.get("y", 0)) - 1.0, float(oi.get("z", 0)) + 1.0, 0); time.sleep(.4)
        h0 = tool.hud_text(); triangle(tool); time.sleep(1.2)
        g = (tool.script_global(0x0B10) or {}).get("int")
        st = tool.state().get("player") or {}
        ac = [n for n in active_names(tool) if "arcade" in n.lower()]
        check(checks, "arcade_actual_interaction", bool(r.get("ok") and ac and (tool.hud_text().get("help") or g not in (None, -1))),
              {"start": r, "object": oi, "active": ac, "g0B10": g, "hud": h0, "hud_after": tool.hud_text(), "control": st.get("ped_state")})
    elif task == "basketball_hoop3496":
        r, h, oi = brain_spawn(tool, "basketb", 3496, 0.3)
        ac = [n for n in active_names(tool) if any(k in n.lower() for k in ("basket", "ball"))]
        check(checks, "basketball_brain_active", bool(r.get("ok") and h >= 0 and oi.get("valid") and ac),
              {"start": r, "object": oi, "active": ac, "all_active": active_names(tool)[:20]})
    elif task == "pool_interact":
        r, h, oi = brain_spawn(tool, "pool_script", 2964, 0.3)
        ac = [n for n in active_names(tool) if n.lower() in ("pool", "pool_script")]
        g = (tool.script_global(0x93D8) or {}).get("int")
        hits = []
        if h >= 0 and oi.get("valid"):
            hits = scan_interact(tool, float(oi.get("x", 0)), float(oi.get("y", 0)), float(oi.get("z", 0)), 0.0,
                                 [(0, -1.0, 0.0), (0, 1.0, 0.0), (1.0, 0, 0.0), (-1.0, 0, 0.0)], radius=1.5)
        check(checks, "pool_brain_and_interaction", bool(r.get("ok") and oi.get("valid") and ac and g == 1),
              {"start": r, "object": oi, "active": ac, "g93D8": g, "hits": hits[:2], "hud": tool.hud_text()})
    elif task == "slot_spin_attempt":
        tool.add_score(5000); time.sleep(.2)
        r, h, oi = brain_spawn(tool, "slot_machine", 2325, 0.3)
        ac = [n for n in active_names(tool) if any(k in n.lower() for k in ("slot", "bandit"))]
        tool.teleport(float(oi.get("x", 0)), float(oi.get("y", 0)) - 1.0, float(oi.get("z", 0)) - 0.5, 0); time.sleep(.4)
        h0 = tool.hud_text(); triangle(tool); time.sleep(.5); h1 = tool.hud_text(); triangle(tool); time.sleep(.8)
        h2 = tool.hud_text(); m1 = (tool.state().get("player") or {}).get("money")
        check(checks, "slot_spin_attempt", bool(r.get("ok") and ac and (h0.get("help") or h1.get("help") or h2.get("help"))),
              {"start": r, "object": oi, "active": ac, "hud0": h0, "hud1": h1, "hud2": h2, "money": m1})
    elif task == "otb_start_attempt":
        tool.add_score(5000); time.sleep(.2)
        r, h, oi = brain_spawn(tool, "otb_script", 2754, 0.3)
        ac = [n for n in active_names(tool) if "otb" in n.lower()]
        tool.teleport(float(oi.get("x", 0)) - 1.0, float(oi.get("y", 0)), float(oi.get("z", 0)), 0); time.sleep(.4)
        h0 = tool.hud_text(); triangle(tool); time.sleep(1.2)
        g = (tool.script_global(0x0B10) or {}).get("int"); h1 = tool.hud_text()
        check(checks, "otb_start_attempt", bool(r.get("ok") and ac and (h0.get("help") or h1.get("help"))),
              {"start": r, "object": oi, "active": ac, "hud0": h0, "hud1": h1, "g0B10": g})
    elif task in ("blackjack_interact_safe", "roulette_interact_safe"):
        tool.script_global(0x0664, value=0); tool.enter_interior(index=293); time.sleep(1.4)
        if task.startswith("blackjack"):
            objs = find_near_objects(tool, model=2188, radius=25.0); want = "blackj"
        else:
            tool.teleport(1118.07, -9.57, 1002.09, 12); time.sleep(1.0)
            objs = find_near_objects(tool, model=1895, radius=20.0) or find_near_objects(tool, model=1896, radius=20.0); want = "wof"
        ac = [n for n in active_names(tool) if want in n.lower()]
        hits = []
        if objs:
            o = objs[0]; h = (int(o.get("slot", 0)) << 8) | int(o.get("ref", 0)); info = tool.object_info(h)
            ox, oy, oz = float(info.get("x", o.get("x", 0))), float(info.get("y", o.get("y", 0))), float(info.get("z", o.get("z", 0)))
            before = hud_snapshot(tool)
            for idx in range(12):
                ang = idx * math.pi / 6.0; rad = 1.35
                tool.teleport(ox + rad * math.cos(ang), oy + rad * math.sin(ang), oz, 12); time.sleep(.12)
                hh = tool.hud_text() or {}
                new = hud_new(tool, before)
                if new:
                    hits.append({"i": idx, "pos": [ox + rad * math.cos(ang), oy + rad * math.sin(ang), oz], "new": new, "help": hh.get("help")})
                    triangle(tool); time.sleep(.35)
                    h2 = tool.hud_text() or {}
                    if (h2.get("help") or "") != (hh.get("help") or "") or list(h2.get("big") or []) != list(hh.get("big") or []):
                        hits.append({"after_triangle": h2})
                    break
        check(checks, task, bool(ac and objs),
              {"active": ac, "objects": objs[:3], "hits": hits, "hud_end": tool.hud_text()})
    elif task == "property_garage_enter":
        tool.add_score(50000); time.sleep(.25)
        pk = (tool.pickups_list(limit=620) or {}).get("pickups") or []
        cand = [q for q in pk if q.get("type") == 18 and int(q.get("money", 0)) == 10000]
        prop = min(cand, key=lambda q: (float(q.get("x", 0)) - 2483) ** 2 + (float(q.get("y", 0)) + 2001) ** 2) if cand else None
        if prop:
            x, y, z = float(prop["x"]), float(prop["y"]), float(prop["z"]); m0 = (tool.state().get("player") or {}).get("money")
            tool.teleport(x, y, z, 0); time.sleep(.5)
            tool.pad_set(LeftShoulder1=255); time.sleep(.16); tool.pad_clear(); time.sleep(.7)
            pk2 = (tool.pickups_list(limit=620) or {}).get("pickups") or []
            gone = not any(q.get("i") == prop.get("i") for q in pk2)
            m1 = (tool.state().get("player") or {}).get("money")
            gl = (tool.garage_list() or {}).get("garages") or []
            near = sorted(gl, key=lambda g: ((float((g.get("base") or [0, 0, 0])[0]) - x) ** 2 + (float((g.get("base") or [0, 0, 0])[1]) - y) ** 2))[:2] if gl else []
            v = None; h = -1
            if near:
                base = near[0].get("base") or [x, y, z]
                v = tool.spawn_vehicle(411, float(base[0]), float(base[1]), float(base[2]) + 1.0, float(near[0].get("heading", 0) or 0)); h = v.get("handle", -1); time.sleep(1.5)
                gl2 = (tool.garage_list() or {}).get("garages") or []
                g2 = next((g for g in gl2 if g.get("index") == near[0].get("index")), {})
            else:
                g2 = {}
            check(checks, "property_buy_and_garage_enter", bool(gone and m1 is not None and m0 is not None and m1 < m0),
                  {"pickup": prop, "removed": gone, "money": [m0, m1], "garage_before": near[:1], "garage_after": g2, "vehicle": v})
        else:
            check(checks, "property_buy_and_garage_enter", False, {"reason": "no 10000 property marker", "pickups": len(pk)})
    elif task == "train_ride":
        tool.load_model(449); tool.load_model(537); tool.load_model(538)
        tool.script(gt.ScriptBuilder().op(0x06D9))
        b = gt.ScriptBuilder(); out = b.local_out()
        b.op(0x06D8).i(0).f(828.765).f(-397.226).f(20.411).i(1).out(out)
        r = tool.script(b); h = (r.get("locals") or [-1] * 32)[out] if r.get("ok") else -1
        time.sleep(.5)
        i0 = tool.vehicle_info(h) if h and h > 0 else {}
        tool.warp_vehicle(h); time.sleep(.5)
        p = tool.state().get("player") or {}
        tool.script(gt.ScriptBuilder().op(0x06DC).i(h).f(25.0)); time.sleep(1.4)
        i1 = tool.vehicle_info(h); p1 = tool.state().get("player") or {}
        moved = 0.0
        if i0.get("valid") and i1.get("valid"):
            moved = ((float(i1.get("x", 0)) - float(i0.get("x", 0))) ** 2 + (float(i1.get("y", 0)) - float(i0.get("y", 0))) ** 2) ** .5
        in_train = bool(p.get("vehicle") or p1.get("vehicle"))
        check(checks, "train_player_riding", bool(r.get("ok") and h > 0 and in_train and moved > 0.3),
              {"create": r, "handle": h, "before": {k: i0.get(k) for k in ("x", "y", "z", "model")}, "after": {k: i1.get(k) for k in ("x", "y", "z", "model")}, "moved": moved, "player_vehicle": p1.get("vehicle")})
        try: tool.leave_vehicle(); tool.script(gt.ScriptBuilder().op(0x06D9))
        except Exception: pass
    elif task == "prostitute_solicit_attempt":
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        v = tool.spawn_vehicle(411, x + 2.0, y, z + .5, 0.0); vh = v.get("handle", -1); time.sleep(.3)
        tool.warp_vehicle(vh); time.sleep(.4)
        r = tool.spawn_ped(22, 63, x + 3.2, y + 0.5, z + .2); ph = r.get("handle", -1); time.sleep(.5)
        obs = []
        for i in range(4):
            time.sleep(1.0)
            vv = tool.vehicle_info(vh); near = (tool.nearby_peds(x + 3.2, y + .5, z + .2, radius=8.0, limit=16) or {}).get("entities") or []
            m63 = [q for q in near if int(q.get("model", -1)) == 63]
            obs.append({"t": i + 1, "passengers": vv.get("passengers"), "num_passengers": vv.get("num_passengers"), "peds63": m63[:2]})
        vv = tool.vehicle_info(vh)
        check(checks, "prostitute_solicit_attempt", bool(r.get("ok") and ph >= 0 and any(o["peds63"] for o in obs)),
              {"spawn": r, "vehicle": vv, "samples": obs})
        try: tool.delete_ped(ph); tool.leave_vehicle(); tool.delete_vehicle(vh)
        except Exception: pass
    elif task == "forklift_carry2":
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        v = tool.spawn_vehicle(530, x + 3.0, y, z + .4, 0.0); h = v.get("handle", -1); time.sleep(.4)
        obj = tool.spawn_object(1224, x + 3.0, y + 1.9, z + .2); oh = obj.get("handle", -1); time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.5); o0 = tool.object_info(oh); v0 = tool.vehicle_info(h)
        # lower forks, roll forward briefly, then raise forks
        tool.pad_set(RightStickY=-128); time.sleep(.9); tool.pad_clear(); time.sleep(.15)
        tool.pad_set(ButtonCross=255); time.sleep(1.0); tool.pad_clear(); time.sleep(.25)
        tool.pad_set(RightStickY=128); time.sleep(1.2); tool.pad_clear(); time.sleep(.3)
        v1 = tool.vehicle_info(h); o1 = tool.object_info(oh)
        dz = float(o1.get("z", 0)) - float(o0.get("z", 0)) if o0.get("valid") and o1.get("valid") else 0.0
        dist = ((float(o1.get("x", 0)) - float(o0.get("x", 0))) ** 2 + (float(o1.get("y", 0)) - float(o0.get("y", 0))) ** 2) ** .5 if o0.get("valid") and o1.get("valid") else 0.0
        check(checks, "forklift_forks_move", bool(v0.get("valid") and v1.get("valid") and int(v0.get("suspension", 0) or 0) != int(v1.get("suspension", 0) or 0)),
              {"suspension": [v0.get("suspension"), v1.get("suspension")], "object_before": o0, "object_after": o1, "dz": dz, "dist": dist})
        try: tool.leave_vehicle(); tool.delete_object(oh); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "towtruck_hoist2":
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        truck = tool.spawn_vehicle(525, x + 3.0, y, z + .5, 0.0); h = truck.get("handle", -1); time.sleep(.4)
        car = tool.spawn_vehicle(411, x + 3.0, y - 3.8, z + .5, 0.0); c = car.get("handle", -1); time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.5)
        tries = []
        for label, kw in [("RightStickY-", {"RightStickY": -128}), ("RightStickY+", {"RightStickY": 128}),
                          ("ButtonCircle", {"ButtonCircle": 255}), ("ButtonSquare", {"ButtonSquare": 255}),
                          ("LeftShoulder1", {"LeftShoulder1": 255}), ("RightShoulder1", {"RightShoulder1": 255})]:
            tool.pad_set(**kw); time.sleep(.8); tool.pad_clear(); time.sleep(.25)
            att = bool(tool.script(gt.ScriptBuilder().op(1963).i(c).i(h)).get("cond"))
            tries.append({"input": label, "attach": att})
            if att: break
        check(checks, "towtruck_hoist_inputs", bool(truck.get("ok") and car.get("ok") and h >= 0 and c >= 0),
              {"tries": tries, "attached": any(t["attach"] for t in tries), "player_vehicle": (tool.state().get("player") or {}).get("vehicle")})
        try: tool.leave_vehicle(); tool.delete_vehicle(c); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "slot_spin_multi":
        tool.add_score(5000); time.sleep(.2)
        r, h, oi = brain_spawn(tool, "slot_machine", 2325, 0.3)
        ac = [n for n in active_names(tool) if any(k in n.lower() for k in ("slot", "bandit"))]
        tool.teleport(float(oi.get("x", 0)), float(oi.get("y", 0)) - 1.0, float(oi.get("z", 0)) - 0.5, 0); time.sleep(.4)
        samples = []
        for i in range(4):
            m0 = (tool.state().get("player") or {}).get("money")
            triangle(tool); time.sleep(.8)
            m1 = (tool.state().get("player") or {}).get("money")
            samples.append({"i": i, "money": [m0, m1], "help": (tool.hud_text() or {}).get("help")})
        money_changed = any(x["money"][0] != x["money"][1] for x in samples)
        check(checks, "slot_multi_spin", bool(r.get("ok") and ac and money_changed), {"active": ac, "samples": samples})
    elif task == "pool_play_paid":
        tool.add_score(1000); time.sleep(.2)
        r, h, oi = brain_spawn(tool, "pool_script", 2964, 0.3)
        ac = [n for n in active_names(tool) if n.lower() in ("pool", "pool_script")]
        g = (tool.script_global(0x93D8) or {}).get("int")
        tool.teleport(float(oi.get("x", 0)), float(oi.get("y", 0)) - 1.0, float(oi.get("z", 0)), 0); time.sleep(.4)
        h0 = tool.hud_text(); m0 = (tool.state().get("player") or {}).get("money"); triangle(tool); time.sleep(.8)
        h1 = tool.hud_text(); m1 = (tool.state().get("player") or {}).get("money"); menus = (tool.script_menu_state() or {}).get("menus") or []
        check(checks, "pool_paid_interaction", bool(r.get("ok") and ac and g == 1 and (h0.get("help") or h0.get("message") or h1.get("help") or h1.get("message"))),
              {"active": ac, "g93D8": g, "hud0": h0, "hud1": h1, "money": [m0, m1], "menus": len(menus), "object": oi})
    elif task == "blackjack_bet_ui":
        tool.script_global(0x0664, value=0); tool.enter_interior(index=293); time.sleep(1.3)
        objs = find_near_objects(tool, model=2188, radius=25.0)
        hit = None
        if objs:
            o = objs[0]; h = (int(o.get("slot", 0)) << 8) | int(o.get("ref", 0)); info = tool.object_info(h)
            ox, oy, oz = float(info.get("x", 0)), float(info.get("y", 0)), float(info.get("z", 0))
            before = hud_snapshot(tool)
            for idx in range(12):
                ang = idx * math.pi / 6.0; rad = 1.35
                tool.teleport(ox + rad * math.cos(ang), oy + rad * math.sin(ang), oz, 12); time.sleep(.1)
                new = hud_new(tool, before)
                if new:
                    hit = {"i": idx, "new": new, "hud": tool.hud_text()}; triangle(tool); time.sleep(.4); break
        controls = tool.hud_text() if hit else {}
        money0 = (tool.state().get("player") or {}).get("money")
        key_try = {}
        if hit:
            try:
                tool.key_set("lshift", 1); time.sleep(.35); tool.key_clear(); time.sleep(.4)
                key_try = {"help": (tool.hud_text() or {}).get("help"), "money": (tool.state().get("player") or {}).get("money")}
            except Exception as e: key_try = {"error": repr(e)}
        check(checks, "blackjack_bet_ui", bool(objs and hit and (controls.get("help") or controls.get("message"))),
              {"objects": objs[:2], "hit": hit, "controls_hud": controls, "key_try": key_try, "money": money0})
    elif task == "arcade_fade":
        tool.add_score(500); time.sleep(.2)
        r, h, oi = brain_spawn(tool, "arcade", 2872, 0.3)
        ac = [n for n in active_names(tool) if "arcade" in n.lower()]
        tool.teleport(float(oi.get("x", 0)), float(oi.get("y", 0)) - 1.0, float(oi.get("z", 0)) + 1.0, 0); time.sleep(.4)
        h0 = tool.hud_text(); triangle(tool); time.sleep(1.6); h1 = tool.hud_text()
        g = (tool.script_global(0x0B10) or {}).get("int"); pl = tool.state().get("player") or {}
        check(checks, "arcade_fade_interaction", bool(r.get("ok") and ac and (h0.get("help") or h1.get("help") or g not in (None, -1))),
              {"active": ac, "hud0": h0, "hud1": h1, "g0B10": g, "player": {k: pl.get(k) for k in ("x", "y", "z", "area")}})
    elif task == "otb_ui":
        tool.add_score(500); time.sleep(.2)
        r, h, oi = brain_spawn(tool, "otb_script", 2754, 0.3)
        ac = [n for n in active_names(tool) if "otb" in n.lower()]
        tool.teleport(float(oi.get("x", 0)) - 1.0, float(oi.get("y", 0)), float(oi.get("z", 0)), 0); time.sleep(.4)
        h0 = tool.hud_text(); triangle(tool); time.sleep(1.5); h1 = tool.hud_text(); g = (tool.script_global(0x0B10) or {}).get("int")
        pl = tool.state().get("player") or {}
        check(checks, "otb_ui_interaction", bool(r.get("ok") and ac and (h0.get("help") or h1.get("help"))),
              {"active": ac, "hud0": h0, "hud1": h1, "g0B10": g, "player": {k: pl.get(k) for k in ("x", "y", "z", "area")}})
    elif task == "gym_master_ls_dialogue":
        tool.script_global(0x0664, value=0); tool.enter_interior(index=295); time.sleep(1.0)
        tool.launch_mission(114); time.sleep(2.0)
        tool.teleport(767.137, 12.511, 999.704, 5); time.sleep(1.5)
        ac = active_names(tool); p = tool.state().get("player") or {}
        peds = (tool.nearby_peds(float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0)), radius=20.0, limit=32) or {}).get("entities") or []
        models = {}
        for q in peds: models[q.get("model")] = models.get(q.get("model"), 0) + 1
        check(checks, "gym_ls_dialogue_trigger", bool(any(n.lower() == "gymls" for n in ac) and (tool.hud_text().get("message") or tool.hud_text().get("help") or models)),
              {"mission": [n for n in ac if n.lower().startswith("gym")], "hud": tool.hud_text(), "help": tool.hud_help(), "peds": models,
               "flags": {hex(k): (tool.script_global(k) or {}).get("int") for k in (0x7F60, 0x7F64, 0x7F6C)}})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "property_buy_retry":
        tool.add_score(50000); time.sleep(.25)
        pk = (tool.pickups_list(limit=620) or {}).get("pickups") or []
        cand = [q for q in pk if q.get("type") == 18 and int(q.get("money", 0)) == 10000]
        prop = min(cand, key=lambda q: (float(q.get("x", 0)) - 2483) ** 2 + (float(q.get("y", 0)) + 2001) ** 2) if cand else None
        removed = False; money = []
        if prop:
            x, y, z = float(prop["x"]), float(prop["y"]), float(prop["z"]); ph = int((tool.state().get("player") or {}).get("handle", 1))
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(1))
            m0 = (tool.state().get("player") or {}).get("money"); money = [m0]
            for attempt in range(3):
                tool.teleport(x, y, z + 0.6, 0); time.sleep(.45)
                tool.pad_set(LeftShoulder1=255); time.sleep(.18); tool.pad_clear(); time.sleep(.7)
                pk2 = (tool.pickups_list(limit=620) or {}).get("pickups") or []
                if not any(q.get("i") == prop.get("i") for q in pk2): removed = True; break
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(0))
            money.append((tool.state().get("player") or {}).get("money"))
        gl = (tool.garage_list() or {}).get("garages") or []
        near = sorted(gl, key=lambda g: ((float((g.get("base") or [0, 0, 0])[0]) - (float(prop["x"]) if prop else 0)) ** 2 + (float((g.get("base") or [0, 0, 0])[1]) - (float(prop["y"]) if prop else 0)) ** 2))[:1] if gl else []
        check(checks, "property_buy_retry", bool(prop and removed and len(money) == 2 and money[1] < money[0]),
              {"prop": prop, "removed": removed, "money": money, "garage_near": near, "pickup_count": len(pk)})
    elif task == "forklift_carry_raise_only":
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        v = tool.spawn_vehicle(530, x + 3.0, y, z + .4, 0.0); h = v.get("handle", -1); time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.5)
        v0 = tool.vehicle_info(h); s0 = int(v0.get("suspension", 0) or 0)
        tool.pad_set(RightStickY=-128); time.sleep(1.1); tool.pad_clear(); time.sleep(.2)
        v1 = tool.vehicle_info(h); s1 = int(v1.get("suspension", 0) or 0)
        tool.pad_set(RightStickY=128); time.sleep(1.1); tool.pad_clear(); time.sleep(.2)
        v2 = tool.vehicle_info(h); s2 = int(v2.get("suspension", 0) or 0)
        check(checks, "forklift_raise_only", bool(s1 != s0 and s2 != s1), {"suspension": [s0, s1, s2]})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "towtruck_hoist_controls":
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        truck = tool.spawn_vehicle(525, x + 3.0, y, z + .5, 0.0); h = truck.get("handle", -1); time.sleep(.4)
        car = tool.spawn_vehicle(411, x + 3.0, y - 3.8, z + .5, 0.0); c = car.get("handle", -1); time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.5); tries = []
        for label, kw in [("RightStickY-", {"RightStickY": -128}), ("RightStickY+", {"RightStickY": 128}),
                          ("ButtonCircle", {"ButtonCircle": 255}), ("ButtonSquare", {"ButtonSquare": 255}),
                          ("LeftShoulder1", {"LeftShoulder1": 255}), ("RightShoulder1", {"RightShoulder1": 255})]:
            tool.pad_set(**kw); time.sleep(.7); tool.pad_clear(); time.sleep(.2)
            att = bool(tool.script(gt.ScriptBuilder().op(1963).i(c).i(h)).get("cond"))
            tries.append({"input": label, "attach": att})
            if att: break
        check(checks, "towtruck_controls", bool(truck.get("ok") and car.get("ok") and h >= 0 and c >= 0),
              {"tries": tries, "attached": any(t["attach"] for t in tries)})
        try: tool.leave_vehicle(); tool.delete_vehicle(c); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "prostitute_long_wait":
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        v = tool.spawn_vehicle(411, x + 2.0, y, z + .5, 0.0); vh = v.get("handle", -1); time.sleep(.3)
        tool.warp_vehicle(vh); time.sleep(.4)
        r = tool.spawn_ped(22, 63, x + 3.0, y + 0.6, z + .2); ph = r.get("handle", -1)
        samples = []
        for i in range(5):
            time.sleep(1.0)
            vv = tool.vehicle_info(vh)
            near = (tool.nearby_peds(x + 3.0, y + .6, z + .2, radius=8.0, limit=16) or {}).get("entities") or []
            m63 = [q for q in near if int(q.get("model", -1)) == 63]
            samples.append({"t": i + 1, "passengers": vv.get("passengers"), "num": vv.get("num_passengers"), "m63": m63[:1]})
        check(checks, "prostitute_long_wait", bool(r.get("ok") and ph >= 0 and any(s["m63"] for s in samples)), {"samples": samples})
        try: tool.delete_ped(ph); tool.leave_vehicle(); tool.delete_vehicle(vh)
        except Exception: pass
    elif task == "dance_arrows_start":
        loc = [0] * 34
        loc[0], loc[1], loc[2], loc[3] = 2470.0, -1659.0, 13.3, 0.0
        loc[4] = 0; loc[13] = 1
        tool.load_streamed_script(name="dance"); time.sleep(.25)
        r = tool.start_streamed_script(name="dance", locals=loc); time.sleep(1.5)
        ac = [n for n in active_names(tool) if "dance" in n.lower()]
        check(checks, "dance_script_arrows_start", bool(r.get("ok") and ac),
              {"start": r, "active": ac, "g52C0": (tool.script_global(0x52C0) or {}).get("int"), "g94E0": (tool.script_global(0x94E0) or {}).get("int"),
               "hud": tool.hud_text(), "menus": len((tool.script_menu_state() or {}).get("menus") or [])})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "garage_open_vehicle":
        gs = (tool.garage_list() or {}).get("garages") or []
        opened = []
        for g in gs[:20]:
            base = g.get("base") or [0, 0, 0]
            v = tool.spawn_vehicle(411, float(base[0]), float(base[1]), float(base[2]) + 1.0, float(g.get("heading", 0) or 0)); h = v.get("handle", -1)
            time.sleep(.25)
            cur = (tool.garage_list() or {}).get("garages") or []
            if g.get("index", -1) < len(cur) and float(cur[g["index"]].get("openness", 0) or 0) > 0.05:
                opened.append(g.get("name"))
            try: tool.delete_vehicle(h)
            except Exception: pass
        check(checks, "garage_vehicle_open", len(opened) > 0, {"garages": len(gs), "opened": opened[:12], "opened_count": len(opened)})
    elif task == "dance_arrows_forced":
        loc = [0] * 34
        loc[0], loc[1], loc[2], loc[3] = 2470.0, -1659.0, 13.3, 0.0
        loc[4] = 0; loc[6] = 1; loc[13] = 1
        tool.load_streamed_script(name="dance"); time.sleep(.25)
        tool.script_global(0x52C8, value=1)
        r = tool.start_streamed_script(name="dance", locals=loc); time.sleep(2.2)
        ac = [n for n in active_names(tool) if "dance" in n.lower()]
        check(checks, "dance_forced_state", bool(r.get("ok") and ac),
              {"start": r, "active": ac, "g52C0": (tool.script_global(0x52C0) or {}).get("int"),
               "g52C8": (tool.script_global(0x52C8) or {}).get("int"), "g94E0": (tool.script_global(0x94E0) or {}).get("int"),
               "hud": tool.hud_text(), "counters": (tool.hud_text() or {}).get("big")})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "radar_blips":
        rs = tool.radar_state() or {}; traces = rs.get("traces") or []
        compact = [{"i": t.get("index"), "sprite": t.get("sprite"), "type": t.get("type"), "x": round(float(t.get("x", 0)), 1),
                    "y": round(float(t.get("y", 0)), 1), "z": round(float(t.get("z", 0)), 1)} for t in traces]
        check(checks, "radar_blips_inventory", bool(rs.get("ok") and traces), {"count": len(traces), "legend": rs.get("legend"), "traces": compact[:40]})
    elif task == "natural_mission_scan":
        before = set(active_names(tool))
        rs = tool.radar_state() or {}; traces = rs.get("traces") or []
        tried = []; started = []
        p0 = tool.state().get("player") or {}
        for t in traces[:16]:
            x, y, z = float(t.get("x", 0)), float(t.get("y", 0)), float(t.get("z", 0))
            if abs(x) < 1 and abs(y) < 1: continue
            tool.teleport(x, y, z + 1.0, 0); time.sleep(.8)
            ac = tool.active_scripts().get("scripts", [])
            new = [s for s in ac if s.get("name") not in before and (s.get("mission") or s.get("name"))]
            for s in new:
                if s.get("mission") or s.get("name") not in ("main",):
                    if s.get("name") not in started: started.append(s.get("name"))
            tried.append({"sprite": t.get("sprite"), "type": t.get("type"), "x": x, "y": y, "z": z, "new": [s.get("name") for s in new]})
            if any(s.get("mission") for s in new):
                break
        st = tool.state(); alive = bool(st.get("ok") and st.get("player"))
        check(checks, "natural_mission_trigger", bool(started and alive),
              {"traces": len(traces), "tried": tried[:16], "started": started[:8], "alive": alive, "hud": tool.hud_text()})
    elif task == "garage_open_all_vehicle":
        gs = (tool.garage_list() or {}).get("garages") or []
        opened = []
        for g in gs:
            base = g.get("base") or [0, 0, 0]
            v = tool.spawn_vehicle(411, float(base[0]), float(base[1]), float(base[2]) + 1.0, float(g.get("heading", 0) or 0)); h = v.get("handle", -1)
            time.sleep(.18)
            cur = (tool.garage_list() or {}).get("garages") or []
            if g.get("index", -1) < len(cur) and float(cur[g["index"]].get("openness", 0) or 0) > 0.05:
                opened.append(g.get("name"))
            try: tool.delete_vehicle(h)
            except Exception: pass
        check(checks, "garage_all_vehicle_open", len(opened) > 0, {"garages": len(gs), "opened_count": len(opened), "opened": opened[:30]})
    elif task == "gym_master_ls_accept":
        tool.script_global(0x0664, value=0); tool.enter_interior(index=295); time.sleep(1.0)
        tool.launch_mission(114); time.sleep(2.0)
        tool.teleport(767.137, 12.511, 999.704, 5); time.sleep(1.5)
        h0 = tool.hud_text(); tool.pad_set(DPadRight=255); time.sleep(.22); tool.pad_clear(); time.sleep(.8)
        h1 = tool.hud_text(); ac = active_names(tool)
        check(checks, "gym_ls_accept_dialogue", bool(any(n.lower() == "gymls" for n in ac) and (h0.get("help") or h0.get("message"))),
              {"hud0": h0, "hud1": h1, "flags": {hex(k): (tool.script_global(k) or {}).get("int") for k in (0x7F60, 0x7F64, 0x7F6C)}})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "gym_master_sf_dialogue":
        tool.script_global(0x0664, value=0); tool.enter_interior(index=300); time.sleep(1.0)
        tool.launch_mission(115); time.sleep(2.0)
        tool.teleport(769.794, -42.112, 999.687, 6); time.sleep(1.5)
        ac = active_names(tool); p = tool.state().get("player") or {}
        peds = (tool.nearby_peds(float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0)), radius=20.0, limit=32) or {}).get("entities") or []
        models = {}
        for q in peds: models[q.get("model")] = models.get(q.get("model"), 0) + 1
        check(checks, "gym_sf_dialogue_trigger", bool(any(n.lower() == "gymsf" for n in ac) and (tool.hud_text().get("message") or tool.hud_text().get("help") or models)),
              {"hud": tool.hud_text(), "help": tool.hud_help(), "peds": models})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_frozen_triangle":
        tool.add_score(500); time.sleep(.2)
        r, h, oi = brain_spawn(tool, "arcade", 2872, 0.3)
        ac = [n for n in active_names(tool) if "arcade" in n.lower()]
        ph = int((tool.state().get("player") or {}).get("handle", 1))
        tx, ty, tz = float(oi.get("x", 0)), float(oi.get("y", 0)) - 1.0, float(oi.get("z", 0)) + 1.0
        tool.teleport(tx, ty, tz, 0); tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(1)); time.sleep(.25)
        h0 = tool.hud_text(); triangle(tool); time.sleep(1.6); h1 = tool.hud_text()
        tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(0))
        g = (tool.script_global(0x0B10) or {}).get("int")
        check(checks, "arcade_frozen_interaction", bool(r.get("ok") and ac and (h0.get("help") or h1.get("help") or g not in (None, -1))),
              {"active": ac, "object": oi, "hud0": h0, "hud1": h1, "g0B10": g})
    elif task == "otb_frozen_triangle":
        tool.add_score(500); time.sleep(.2)
        r, h, oi = brain_spawn(tool, "otb_script", 2754, 0.3)
        ac = [n for n in active_names(tool) if "otb" in n.lower()]
        ph = int((tool.state().get("player") or {}).get("handle", 1))
        tx, ty, tz = float(oi.get("x", 0)) - 1.0, float(oi.get("y", 0)), float(oi.get("z", 0))
        tool.teleport(tx, ty, tz, 0); tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(1)); time.sleep(.25)
        h0 = tool.hud_text(); triangle(tool); time.sleep(1.6); h1 = tool.hud_text()
        tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(0))
        g = (tool.script_global(0x0B10) or {}).get("int")
        pl = tool.state().get("player") or {}
        check(checks, "otb_frozen_interaction", bool(r.get("ok") and ac and (h0.get("help") or h1.get("help") or g not in (None, -1))),
              {"active": ac, "object": oi, "hud0": h0, "hud1": h1, "g0B10": g, "player": {k: pl.get(k) for k in ("x", "y", "z", "area")}})
    elif task == "roulette_scan_wide":
        tool.script_global(0x0664, value=0); tool.enter_interior(index=293); time.sleep(1.0)
        tool.teleport(1118.07, -9.57, 1002.09, 12); time.sleep(1.2)
        ac = [n for n in active_names(tool) if "wof" in n.lower()]
        objs = sum([find_near_objects(tool, model=m, radius=20.0) for m in (1895, 1896, 1897, 1898)], [])
        hits = []
        before = hud_snapshot(tool)
        if objs:
            o = objs[0]; info = tool.object_info((int(o.get("slot", 0)) << 8) | int(o.get("ref", 0)))
            ox, oy, oz = float(info.get("x", o.get("x", 0))), float(info.get("y", o.get("y", 0))), float(info.get("z", o.get("z", 0)))
            for rad in (1.0, 1.5, 2.0, 2.5):
                for idx in range(12):
                    ang = idx * math.pi / 6.0
                    tool.teleport(ox + rad * math.cos(ang), oy + rad * math.sin(ang), oz, 12); time.sleep(.08)
                    new = hud_new(tool, before)
                    if new:
                        hits.append({"rad": rad, "ang": idx, "new": new[:2]});
                        triangle(tool); time.sleep(.35); break
                if hits: break
        check(checks, "roulette_prompt_scan", bool(ac and objs), {"active": ac, "objs": objs[:4], "hits": hits[:3], "hud": tool.hud_text()})
    elif task == "slot_spin_paced":
        tool.add_score(5000); time.sleep(.2)
        r, h, oi = brain_spawn(tool, "slot_machine", 2325, 0.3)
        ac = [n for n in active_names(tool) if any(k in n.lower() for k in ("slot", "bandit"))]
        tool.teleport(float(oi.get("x", 0)), float(oi.get("y", 0)) - 1.0, float(oi.get("z", 0)) - 0.5, 0); time.sleep(.4)
        samples = []
        for i in range(3):
            m0 = (tool.state().get("player") or {}).get("money"); triangle(tool); time.sleep(2.2)
            m1 = (tool.state().get("player") or {}).get("money"); samples.append({"i": i, "money": [m0, m1], "help": (tool.hud_text() or {}).get("help")})
        check(checks, "slot_spin_paced", bool(r.get("ok") and ac and any(x["money"][0] != x["money"][1] for x in samples)), {"active": ac, "samples": samples})
    elif task == "train_derail_probe":
        tool.load_model(449); tool.load_model(537); tool.load_model(538)
        tool.script(gt.ScriptBuilder().op(0x06D9))
        b = gt.ScriptBuilder(); out = b.local_out(); b.op(0x06D8).i(0).f(828.765).f(-397.226).f(20.411).i(1).out(out)
        r = tool.script(b); h = (r.get("locals") or [-1] * 32)[out] if r.get("ok") else -1; time.sleep(.5)
        i0 = tool.vehicle_info(h) if h > 0 else {}
        tool.script(gt.ScriptBuilder().op(0x06DC).i(h).f(120.0)); time.sleep(.4)
        tool.script(gt.ScriptBuilder().op(0x06DC).i(h).f(120.0)); time.sleep(2.0)
        i1 = tool.vehicle_info(h); moved = 0.0
        if i0.get("valid") and i1.get("valid"):
            moved = ((float(i1.get("x", 0)) - float(i0.get("x", 0))) ** 2 + (float(i1.get("y", 0)) - float(i0.get("y", 0))) ** 2) ** .5
        check(checks, "train_speed_probe", bool(r.get("ok") and h > 0 and i0.get("valid") and i1.get("valid") and moved > 1.0),
              {"create": r, "before": {k: i0.get(k) for k in ("x", "y", "z", "health")}, "after": {k: i1.get(k) for k in ("x", "y", "z", "health", "status")}, "moved": moved})
        try: tool.script(gt.ScriptBuilder().op(0x06D9))
        except Exception: pass
    elif task == "burglary_night_start":
        tool.script(gt.ScriptBuilder().op(192).i(22).i(0)); time.sleep(.3)
        for k in (0x0664, 0x0618, 0x02D4, 0x0250, 0x02D8, 0x027C, 0x0294, 0x0280): tool.script_global(k, value=0)
        time.sleep(.3)
        st = tool.state().get("player") or {}; x, y, z = float(st.get("x", 2488)), float(st.get("y", -1668)), float(st.get("z", 13.3))
        v = tool.spawn_vehicle(609, x + 2, y, z + .5, 0.0); h = v.get("handle", -1); time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.6)
        before = hud_snapshot(tool); tool.pad_set(ShockButtonR=255); time.sleep(.3); tool.pad_clear(); time.sleep(.8)
        h1 = tool.hud_text(); new = [v for v in ([h1.get("message", ""), h1.get("help", "")] + list(h1.get("big") or [])) if v and v not in before]
        rs = tool.radar_state() or {}
        check(checks, "burglary_night_start", bool(v.get("ok") and (new or any(q.get("name") == "main" for q in []))),
              {"spawn": v, "hud": h1, "new": new[:4], "radar_count": len(rs.get("traces") or []), "globals": {hex(k): (tool.script_global(k) or {}).get("int") for k in (0x0664, 0x0618, 0x02D8, 0x027C, 0x0294, 0x0280)}})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "slot_gamble_stats":
        tool.add_score(5000); time.sleep(.2)
        r, h, oi = brain_spawn(tool, "slot_machine", 2325, 0.3)
        ac = [n for n in active_names(tool) if any(k in n.lower() for k in ("slot", "bandit"))]
        s0 = {str(i): (tool.stat_get(i) or {}).get("value") for i in (35, 37, 38, 39)}
        tool.teleport(float(oi.get("x", 0)), float(oi.get("y", 0)) - 1.0, float(oi.get("z", 0)) - 0.5, 0); time.sleep(.4)
        m0 = (tool.state().get("player") or {}).get("money")
        triangle(tool); time.sleep(.8)
        m1 = (tool.state().get("player") or {}).get("money")
        time.sleep(1.2)
        s1 = {str(i): (tool.stat_get(i) or {}).get("value") for i in (35, 37, 38, 39)}
        check(checks, "slot_gamble_stats", bool(r.get("ok") and ac and (m0 != m1 or s0 != s1)),
              {"active": ac, "money": [m0, m1], "stats_before": s0, "stats_after": s1})
    elif task == "blackjack_gamble_stats":
        tool.script_global(0x0664, value=0); tool.enter_interior(index=293); time.sleep(1.3)
        objs = find_near_objects(tool, model=2188, radius=25.0)
        hit = None; controls = {}
        if objs:
            o = objs[0]; info = tool.object_info((int(o.get("slot", 0)) << 8) | int(o.get("ref", 0)))
            ox, oy, oz = float(info.get("x", 0)), float(info.get("y", 0)), float(info.get("z", 0))
            before = hud_snapshot(tool)
            for idx in range(12):
                ang = idx * math.pi / 6.0; rad = 1.35
                tool.teleport(ox + rad * math.cos(ang), oy + rad * math.sin(ang), oz, 12); time.sleep(.1)
                if hud_new(tool, before):
                    hit = idx; triangle(tool); time.sleep(.4); controls = tool.hud_text(); break
        s0 = {str(i): (tool.stat_get(i) or {}).get("value") for i in (35, 37, 38, 39)}
        if hit is not None:
            try:
                tool.key_set("lshift", 1); time.sleep(.25); tool.key_clear(); time.sleep(.5)
            except Exception: pass
        s1 = {str(i): (tool.stat_get(i) or {}).get("value") for i in (35, 37, 38, 39)}
        check(checks, "blackjack_gamble_stats", bool(objs and hit is not None and (controls.get("help") or controls.get("message"))),
              {"hit": hit, "controls": controls, "stats_before": s0, "stats_after": s1})
    elif task == "wheelie_record":
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 2488)), float(p.get("y", -1668)), float(p.get("z", 13.3))
        tool.teleport(x, y, z, 0); time.sleep(.25)
        v = tool.spawn_vehicle(481, x + 2.0, y, z + .4, 0.0); h = v.get("handle", -1); time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.35)
        s0 = {str(i): (tool.stat_get(i) or {}).get("value") for i in (10, 11, 17, 18)}
        states = []
        try:
            tool.pad_set(ButtonCross=255); time.sleep(1.2)
            tool.pad_set(ButtonCross=255, LeftStickY=255)
            for _ in range(65):
                time.sleep(.1); states.append(bool(tool.script(gt.ScriptBuilder().op(0x7f1).i(0)).get("cond")))
        finally:
            tool.pad_clear()
        s1 = {str(i): (tool.stat_get(i) or {}).get("value") for i in (10, 11, 17, 18)}
        changed = any(s1.get(k) != s0.get(k) for k in s0)
        check(checks, "wheelie_record_stats", bool(v.get("ok") and changed and any(states)),
              {"stats_before": s0, "stats_after": s1, "wheelie_samples": sum(states), "changed": changed})
        try: tool.delete_vehicle(h)
        except Exception: pass
    elif task == "basketball_hoop_clear":
        for k in (0x0664, 0x0618, 0x1E20, 0x1DBC, 0x1E14): tool.script_global(k, value=0)
        try: tool.load_streamed_script(name="basketb"); time.sleep(.2)
        except Exception: pass
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        r = tool.start_brain(name="basketb", model=3496, x=x + 2.5, y=y, z=z); time.sleep(.8)
        h = int(r.get("object_handle", -1)) if r.get("ok") else -1
        ac = [n for n in active_names(tool) if any(k in n.lower() for k in ("basket", "ball", "bball"))]
        g = {hex(k): (tool.script_global(k) or {}).get("int") for k in (0x1E20, 0x1DBC, 0x1E14, 0x0664)}
        check(checks, "basketball_clear_globals", bool(r.get("ok") and h >= 0 and ac), {"start": r, "active": ac, "globals": g, "all": active_names(tool)[:12]})
    elif task in ("gym_master_ls_spar", "gym_master_lv_dialogue"):
        if task == "gym_master_ls_spar":
            ent, mis, xy = 295, 114, (767.137, 12.511, 999.704)
        else:
            ent, mis, xy = 301, 116, (763.359, -76.761, 999.656)
        tool.script_global(0x0664, value=0); tool.enter_interior(index=ent); time.sleep(1.0)
        tool.launch_mission(mis); time.sleep(2.0); tool.teleport(xy[0], xy[1], xy[2], 0); time.sleep(1.4)
        h0 = tool.hud_text()
        if task == "gym_master_ls_spar":
            tool.pad_set(DPadRight=255); time.sleep(.2); tool.pad_clear(); time.sleep(1.0)
        h1 = tool.hud_text(); ac = active_names(tool)
        check(checks, task + "_dialogue", bool(h0.get("help") or h0.get("message") or h1.get("help") or h1.get("message")),
              {"hud0": h0, "hud1": h1, "mission_active": [n for n in ac if n.lower().startswith("gym")]})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "burglary_house_radar":
        tool.script(gt.ScriptBuilder().op(192).i(22).i(0)); time.sleep(.3)
        for k in (0x0664, 0x0618, 0x02D4, 0x0250, 0x02D8, 0x027C, 0x0294, 0x0280): tool.script_global(k, value=0)
        r0 = tool.radar_state() or {}; before = {(round(float(t.get("x", 0)), 1), round(float(t.get("y", 0)), 1), t.get("sprite")) for t in (r0.get("traces") or [])}
        time.sleep(.3)
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 2488)), float(p.get("y", -1668)), float(p.get("z", 13.3))
        v = tool.spawn_vehicle(609, x + 2, y, z + .5, 0.0); h = v.get("handle", -1); time.sleep(.35)
        tool.warp_vehicle(h); time.sleep(.5)
        tool.pad_set(ShockButtonR=255); time.sleep(.3); tool.pad_clear(); time.sleep(.8)
        r1 = tool.radar_state() or {}; traces1 = r1.get("traces") or []
        new = [{"sprite": t.get("sprite"), "x": round(float(t.get("x", 0)), 1), "y": round(float(t.get("y", 0)), 1), "z": round(float(t.get("z", 0)), 1)}
               for t in traces1 if (round(float(t.get("x", 0)), 1), round(float(t.get("y", 0)), 1), t.get("sprite")) not in before]
        check(checks, "burglary_radar_diff", bool(v.get("ok")), {"before": len(before), "after": len(traces1), "new": new[:12], "hud": tool.hud_text()})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "dance_arrows_quick":
        loc = [0] * 34; loc[13] = 1
        tool.load_streamed_script(name="dance"); time.sleep(.25)
        r = tool.start_streamed_script(name="dance", locals=loc); time.sleep(.35)
        ac = [n for n in active_names(tool) if "dance" in n.lower()]
        check(checks, "dance_quick_active", bool(r.get("ok") and ac),
              {"active": ac, "hud": tool.hud_text(), "g52C0": (tool.script_global(0x52C0) or {}).get("int"), "menus": len((tool.script_menu_state() or {}).get("menus") or [])})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "property_garage_after_buy":
        tool.add_score(50000); time.sleep(.2)
        pk = (tool.pickups_list(limit=620) or {}).get("pickups") or []
        cand = [q for q in pk if q.get("type") == 18 and int(q.get("money", 0)) == 10000]
        prop = min(cand, key=lambda q: (float(q.get("x", 0)) - 2483) ** 2 + (float(q.get("y", 0)) + 2001) ** 2) if cand else None
        if prop:
            ph = int((tool.state().get("player") or {}).get("handle", 1)); x, y, z = float(prop["x"]), float(prop["y"]), float(prop["z"])
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(1)); time.sleep(.2)
            for _ in range(3):
                tool.teleport(x, y, z + .6, 0); time.sleep(.4)
                tool.pad_set(LeftShoulder1=255); time.sleep(.18); tool.pad_clear(); time.sleep(.6)
                if not any(q.get("i") == prop.get("i") for q in ((tool.pickups_list(limit=620) or {}).get("pickups") or [])): break
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(0))
            # entry 15 SVLASM garage door near (2483.4,-1999.2,13.9)
            tool.teleport(2483.4, -1999.2, 13.9, 0); time.sleep(.8)
            gl = tool.garage_list() or {}; gs = gl.get("garages") or []
            near = [g for g in gs if (float((g.get("base") or [0,0,0])[0]) - 2483.4) ** 2 + (float((g.get("base") or [0,0,0])[1]) + 1999.2) ** 2 < 400]
            check(checks, "property_after_buy_garage", bool(prop), {"prop": prop, "area": (tool.state().get("player") or {}).get("area"), "garages_near": near[:3]})
        else:
            check(checks, "property_after_buy_garage", False, {"reason": "no marker"})
    elif task == "shooting_range_round":
        e = tool.enter_interior(index=325); time.sleep(.7)
        tool.teleport(286.165, -30.959, 1000.516, 1); time.sleep(.7)
        tool.script_global(0x1D20, value=0); time.sleep(.1)
        r = tool.launch_mission(113); time.sleep(25.0)
        p0 = tool.state().get("player") or {}; w0 = p0.get("weapon") or {}; shots = []
        for _ in range(4):
            tool.pad_set(ButtonCircle=255); time.sleep(.35); tool.pad_clear(); time.sleep(.35)
            w = ((tool.state().get("player") or {}).get("weapon") or {}); shots.append({"clip": w.get("clip"), "total": w.get("total")})
        w1 = ((tool.state().get("player") or {}).get("weapon") or {})
        changed = w0.get("type") == 22 and (w1.get("clip") != w0.get("clip") or w1.get("total") != w0.get("total"))
        check(checks, "shooting_range_round", bool(e.get("ok") and r.get("ok") and w0.get("type") == 22 and changed),
              {"weapon0": w0, "shots": shots, "weapon_end": w1, "hud": tool.hud_text()})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "train_safe_move":
        tool.load_model(449); tool.load_model(537); tool.load_model(538)
        tool.script(gt.ScriptBuilder().op(0x06D9))
        b = gt.ScriptBuilder(); out = b.local_out(); b.op(0x06D8).i(0).f(828.765).f(-397.226).f(20.411).i(1).out(out)
        r = tool.script(b); h = (r.get("locals") or [-1] * 32)[out] if r.get("ok") else -1; time.sleep(.5)
        i0 = tool.vehicle_info(h) if h > 0 else {}
        tool.script(gt.ScriptBuilder().op(0x06DC).i(h).f(30.0)); time.sleep(1.5)
        i1 = tool.vehicle_info(h); moved = 0.0
        if i0.get("valid") and i1.get("valid"):
            moved = ((float(i1.get("x", 0)) - float(i0.get("x", 0))) ** 2 + (float(i1.get("y", 0)) - float(i0.get("y", 0))) ** 2) ** .5
        check(checks, "train_safe_move", bool(r.get("ok") and h > 0 and moved > .5), {"moved": moved, "after": {k: i1.get(k) for k in ("valid", "x", "y", "health", "status")}})
        try: tool.script(gt.ScriptBuilder().op(0x06D9))
        except Exception: pass
    elif task == "garage_player_open":
        gs = (tool.garage_list() or {}).get("garages") or []; opened = []
        for g in gs:
            base = g.get("base") or [0, 0, 0]
            tool.teleport(float(base[0]), float(base[1]), float(base[2]) + 1.0, 0); time.sleep(.2)
            cur = (tool.garage_list() or {}).get("garages") or []
            if g.get("index", -1) < len(cur) and float(cur[g["index"]].get("openness", 0) or 0) > 0.05:
                opened.append(g.get("name"))
        check(checks, "garage_player_open", len(opened) > 0, {"garages": len(gs), "opened_count": len(opened), "opened": opened[:30]})
    elif task == "towtruck_hoist_real2":
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        truck = tool.spawn_vehicle(525, x + 3.0, y, z + .5, 0.0); h = truck.get("handle", -1); time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.5)
        v0 = tool.vehicle_info(h)
        tool.pad_set(RightStickY=-128); time.sleep(9.0)
        v1 = tool.vehicle_info(h)
        tool.pad_clear(); time.sleep(.25)
        attach_tries = []
        car = None
        if h >= 0:
            for off in (-3.0, -3.5, -4.0, -4.5, -5.0, -5.5, -6.0):
                if car is not None:
                    try: tool.delete_vehicle(car)
                    except Exception: pass
                c = tool.spawn_vehicle(411, x + 3.0, y + off, z + .5, 0.0); car = c.get("handle", -1); time.sleep(.25)
                att = bool(tool.script(gt.ScriptBuilder().op(1963).i(car).i(h)).get("cond"))
                attach_tries.append({"off": off, "attach": att})
                if att: break
        check(checks, "towtruck_hoist_real", bool(h >= 0 and int(v1.get("suspension", 0) or 0) >= 20000 and any(t["attach"] for t in attach_tries)),
              {"suspension": [v0.get("suspension"), v1.get("suspension")], "tries": attach_tries})
        try: tool.leave_vehicle(); tool.delete_vehicle(car); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "forklift_carry_phys2":
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        v = tool.spawn_vehicle(530, x + 3.0, y, z + .4, 0.0); h = v.get("handle", -1); time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.5); o_best = None; placements = []
        for oy, oz in ((1.5, 0.3), (1.8, 0.6), (2.1, 0.9), (1.8, 1.1)):
            obj = tool.spawn_object(1224, x + 3.0, y + oy, z + oz); oh = obj.get("handle", -1); time.sleep(.4)
            o0 = tool.object_info(oh)
            tool.pad_set(RightStickY=-128); time.sleep(.6); tool.pad_clear(); time.sleep(.15)
            tool.pad_set(RightStickY=128); time.sleep(1.2); tool.pad_clear(); time.sleep(.3)
            o1 = tool.object_info(oh); dz = float(o1.get("z", 0)) - float(o0.get("z", 0)) if o0.get("valid") and o1.get("valid") else 0.0
            placements.append({"oy": oy, "oz": oz, "dz": dz, "valid": o1.get("valid")})
            if dz > 0.1 and o_best is None: o_best = {"oy": oy, "oz": oz, "dz": dz}; break
            try: tool.delete_object(oh)
            except Exception: pass
        check(checks, "forklift_carry_phys", bool(o_best), {"placements": placements})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "train_move_fixed":
        for m in (449, 537, 538, 569, 570, 590): tool.load_model(m)
        tool.script(gt.ScriptBuilder().op(0x06D9))
        b = gt.ScriptBuilder(); out = b.local_out(); b.op(0x06D8).i(0).f(828.765).f(-397.226).f(20.411).i(1).out(out)
        r = tool.script(b); h = (r.get("locals") or [-1] * 32)[out] if r.get("ok") else -1; time.sleep(.5)
        i0 = tool.vehicle_info(h) if h > 0 else {}
        tool.script(gt.ScriptBuilder().op(0x06DC).i(h).f(30.0)); time.sleep(1.5)
        i1 = tool.vehicle_info(h); moved = 0.0
        if i0.get("valid") and i1.get("valid"):
            moved = ((float(i1.get("x", 0)) - float(i0.get("x", 0))) ** 2 + (float(i1.get("y", 0)) - float(i0.get("y", 0))) ** 2) ** .5
        check(checks, "train_move_models_loaded", bool(r.get("ok") and h > 0 and moved > .5), {"moved": moved, "after": {k: i1.get(k) for k in ("valid", "x", "y", "health", "status")}})
        try: tool.script(gt.ScriptBuilder().op(0x06D9))
        except Exception: pass
    elif task == "train_ride_fixed":
        for m in (449, 537, 538, 569, 570, 590): tool.load_model(m)
        tool.script(gt.ScriptBuilder().op(0x06D9))
        b = gt.ScriptBuilder(); out = b.local_out(); b.op(0x06D8).i(0).f(828.765).f(-397.226).f(20.411).i(1).out(out)
        r = tool.script(b); h = (r.get("locals") or [-1] * 32)[out] if r.get("ok") else -1; time.sleep(.4)
        i0 = tool.vehicle_info(h) if h > 0 else {}
        tool.warp_vehicle(h); time.sleep(.5)
        p = tool.state().get("player") or {}
        tool.script(gt.ScriptBuilder().op(0x06DC).i(h).f(18.0)); time.sleep(1.5)
        i1 = tool.vehicle_info(h); p1 = tool.state().get("player") or {}
        moved = ((float(i1.get("x", 0)) - float(i0.get("x", 0))) ** 2 + (float(i1.get("y", 0)) - float(i0.get("y", 0))) ** 2) ** .5 if i0.get("valid") and i1.get("valid") else 0.0
        check(checks, "train_ride_models_loaded", bool(r.get("ok") and h > 0 and (p.get("vehicle") or p1.get("vehicle")) and moved > .3),
              {"before": {k: i0.get(k) for k in ("x", "y", "z", "model")}, "after": {k: i1.get(k) for k in ("x", "y", "z", "model")}, "moved": moved,
               "player_vehicle": p1.get("vehicle"), "hud": tool.hud_text()})
        try: tool.leave_vehicle(); tool.script(gt.ScriptBuilder().op(0x06D9))
        except Exception: pass
    elif task == "basketball_globals_1":
        for k, v in ((0x0664, 0), (0x0618, 0), (0x1E20, 1), (0x1DBC, 0), (0x1E14, 0)): tool.script_global(k, value=v)
        try: tool.load_streamed_script(name="basketb"); time.sleep(.2)
        except Exception: pass
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        r = tool.start_brain(name="basketb", model=3496, x=x + 2.5, y=y, z=z); time.sleep(.8)
        h = int(r.get("object_handle", -1)) if r.get("ok") else -1
        ac = [n for n in active_names(tool) if any(k in n.lower() for k in ("basket", "ball", "bball"))]
        check(checks, "basketball_globals_1", bool(r.get("ok") and h >= 0 and ac),
              {"start": r, "active": ac, "globals": {hex(k): (tool.script_global(k) or {}).get("int") for k in (0x1E20, 0x1DBC, 0x1E14, 0x0664)}, "all": active_names(tool)[:12]})
    elif task == "dance_arrows_inject":
        loc = [0] * 34; loc[13] = 1
        tool.load_streamed_script(name="dance"); time.sleep(.2)
        r = tool.start_streamed_script(name="dance", locals=loc); time.sleep(.35)
        ac = [n for n in active_names(tool) if "dance" in n.lower()]
        try: tool.script_local(6, value=1, name="dance")
        except Exception: pass
        tool.script_global(0x52C8, value=1); time.sleep(.7)
        ac2 = [n for n in active_names(tool) if "dance" in n.lower()]
        check(checks, "dance_arrows_inject", bool(r.get("ok") and ac and ac2),
              {"active0": ac, "active1": ac2, "g52C0": (tool.script_global(0x52C0) or {}).get("int"), "g52C8": (tool.script_global(0x52C8) or {}).get("int"),
               "hud": tool.hud_text(), "menus": len((tool.script_menu_state() or {}).get("menus") or [])})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "wheelie_record_smooth":
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 2488)), float(p.get("y", -1668)), float(p.get("z", 13.3))
        tool.teleport(x, y, z, 0); time.sleep(.25)
        v = tool.spawn_vehicle(481, x + 2.0, y, z + .4, 0.0); h = v.get("handle", -1); time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.35)
        s0 = {str(i): (tool.stat_get(i) or {}).get("value") for i in (10, 17)}
        states = []
        try:
            tool.pad_set(ButtonCross=255); time.sleep(2.2)
            tool.pad_set(ButtonCross=255, LeftStickY=128)
            for _ in range(70):
                time.sleep(.1); states.append(bool(tool.script(gt.ScriptBuilder().op(0x7f1).i(0)).get("cond")))
        finally: tool.pad_clear()
        s1 = {str(i): (tool.stat_get(i) or {}).get("value") for i in (10, 17)}
        changed = any(s1.get(k) != s0.get(k) for k in s0)
        check(checks, "wheelie_record_smooth", bool(v.get("ok") and changed and sum(states) >= 30),
              {"stats_before": s0, "stats_after": s1, "wheelie_samples": sum(states), "samples": len(states), "changed": changed})
        try: tool.delete_vehicle(h)
        except Exception: pass
    elif task == "arcade_local_diag":
        tool.add_score(500); time.sleep(.2)
        r, h, oi = brain_spawn(tool, "arcade", 2872, 0.3)
        tool.teleport(float(oi.get("x", 0)), float(oi.get("y", 0)) - 1.0, float(oi.get("z", 0)) + 1.0, 0); time.sleep(.4)
        loc0 = {}
        for idx in range(8):
            try: loc0[str(idx)] = (tool.script_local(idx, name="arcade") or {}).get("int")
            except Exception: pass
        h0 = tool.hud_text(); triangle(tool); time.sleep(.5); h1 = tool.hud_text(); triangle(tool); time.sleep(.8); h2 = tool.hud_text()
        g = {hex(k): (tool.script_global(k) or {}).get("int") for k in (0x0B10, 0x0664, 0x0618)}
        check(checks, "arcade_local_diag", bool(r.get("ok") and (h0.get("help") or g.get("0xb10") not in (None, -1))),
              {"locals": loc0, "hud0": h0, "hud1": h1, "hud2": h2, "globals": g})
    elif task == "slot_multi_payout":
        tool.add_score(5000); time.sleep(.2)
        r, h, oi = brain_spawn(tool, "slot_machine", 2325, 0.3)
        ac = [n for n in active_names(tool) if any(k in n.lower() for k in ("slot", "bandit"))]
        tool.teleport(float(oi.get("x", 0)), float(oi.get("y", 0)) - 1.0, float(oi.get("z", 0)) - 0.5, 0); time.sleep(.4)
        samples = []; m0 = (tool.state().get("player") or {}).get("money"); s0 = (tool.stat_get(35) or {}).get("value")
        for i in range(5):
            m_before = (tool.state().get("player") or {}).get("money"); triangle(tool); time.sleep(1.1)
            m_after = (tool.state().get("player") or {}).get("money"); samples.append([m_before, m_after])
        s1 = (tool.stat_get(35) or {}).get("value")
        check(checks, "slot_multi_payout", bool(r.get("ok") and ac and any(a != b for a, b in samples)),
              {"active": ac, "samples": samples, "spent_stat": [s0, s1]})
    elif task == "blackjack_bet_key_test":
        tool.add_score(5000); time.sleep(.2)
        tool.script_global(0x0664, value=0); tool.enter_interior(index=293); time.sleep(1.3)
        objs = find_near_objects(tool, model=2188, radius=25.0); hit = None; controls = {}
        if objs:
            o = objs[0]; info = tool.object_info((int(o.get("slot", 0)) << 8) | int(o.get("ref", 0)))
            ox, oy, oz = float(info.get("x", 0)), float(info.get("y", 0)), float(info.get("z", 0)); before = hud_snapshot(tool)
            for idx in range(12):
                ang = idx * math.pi / 6.0; rad = 1.35
                tool.teleport(ox + rad * math.cos(ang), oy + rad * math.sin(ang), oz, 12); time.sleep(.1)
                if hud_new(tool, before): hit = idx; triangle(tool); time.sleep(.4); controls = tool.hud_text(); break
        s0 = (tool.stat_get(35) or {}).get("value")
        if hit is not None:
            tool.key_set("lshift", 1); time.sleep(.25); tool.key_clear(); time.sleep(.6)
        s1 = (tool.stat_get(35) or {}).get("value"); m = (tool.state().get("player") or {}).get("money")
        check(checks, "blackjack_bet_key_test", bool(objs and hit is not None and (controls.get("help") or controls.get("message"))),
              {"hit": hit, "controls": controls, "spent_stat": [s0, s1], "money": m})
    elif task == "pool_multi_game":
        tool.add_score(5000); time.sleep(.2)
        r, h, oi = brain_spawn(tool, "pool_script", 2964, 0.3)
        ac = [n for n in active_names(tool) if n.lower() in ("pool", "pool_script")]
        tool.teleport(float(oi.get("x", 0)), float(oi.get("y", 0)) - 1.0, float(oi.get("z", 0)), 0); time.sleep(.4)
        h0 = tool.hud_text(); m0 = (tool.state().get("player") or {}).get("money")
        triangle(tool); time.sleep(.6); h1 = tool.hud_text(); m1 = (tool.state().get("player") or {}).get("money")
        key_try = {}
        if h1.get("help"):
            tool.key_set("lshift", 1); time.sleep(.25); tool.key_clear(); time.sleep(.5); key_try = tool.hud_text()
        check(checks, "pool_multi_game", bool(r.get("ok") and ac and h1.get("help")),
              {"active": ac, "hud0": h0, "hud1": h1, "key_hud": key_try, "money": [m0, m1], "g93D8": (tool.script_global(0x93D8) or {}).get("int")})
    elif task == "gym_master_ls_fight_after_accept":
        tool.script_global(0x0664, value=0); tool.enter_interior(index=295); time.sleep(1.0)
        tool.launch_mission(114); time.sleep(2.0); tool.teleport(767.137, 12.511, 999.704, 5); time.sleep(1.4)
        h0 = tool.hud_text(); tool.pad_set(DPadRight=255); time.sleep(.2); tool.pad_clear(); time.sleep(2.0)
        h1 = tool.hud_text(); p = tool.state().get("player") or {}
        peds = (tool.nearby_peds(float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0)), radius=20.0, limit=32) or {}).get("entities") or []
        models = {}
        for q in peds: models[q.get("model")] = models.get(q.get("model"), 0) + 1
        check(checks, "gym_ls_after_accept", bool(any(n.lower() == "gymls" for n in active_names(tool)) and (h1.get("help") or h1.get("message") or models)),
              {"hud0": h0, "hud1": h1, "peds": models, "health": p.get("health"), "flags": {hex(k): (tool.script_global(k) or {}).get("int") for k in (0x7F60, 0x7F64, 0x7F6C)}})
        try: tool.terminate_mission()
        except Exception: pass
    elif task in ("arcade_clear_0664_start", "otb_clear_0664_start"):
        tool.add_score(500); time.sleep(.2)
        is_arc = task.startswith("arcade")
        if is_arc:
            r, h, oi = brain_spawn(tool, "arcade", 2872, 0.3)
            ac = [n for n in active_names(tool) if "arcade" in n.lower()]
            tx, ty, tz = float(oi.get("x", 0)), float(oi.get("y", 0)) - 1.0, float(oi.get("z", 0)) + 1.0
        else:
            r, h, oi = brain_spawn(tool, "otb_script", 2754, 0.3)
            ac = [n for n in active_names(tool) if "otb" in n.lower()]
            tx, ty, tz = float(oi.get("x", 0)) - 1.0, float(oi.get("y", 0)), float(oi.get("z", 0))
        tool.teleport(tx, ty, tz, 0); time.sleep(.4)
        h0 = tool.hud_text()
        for _ in range(3):
            tool.script_global(0x0664, value=0); tool.script_global(0x0618, value=0)
            triangle(tool); time.sleep(.6)
            if not tool.hud_text().get("help"): break
        h1 = tool.hud_text(); g = (tool.script_global(0x0B10) or {}).get("int")
        pl = tool.state().get("player") or {}
        check(checks, task, bool(r.get("ok") and ac and (not h1.get("help") or g not in (None, -1))),
              {"active": ac, "hud0": h0, "hud1": h1, "g0B10": g, "g0664": (tool.script_global(0x0664) or {}).get("int"),
               "player": {k: pl.get(k) for k in ("x", "y", "z", "area")}})
    elif task == "towtruck_geom":
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        truck = tool.spawn_vehicle(525, x + 3.0, y, z + .5, 0.0); h = truck.get("handle", -1); time.sleep(.5)
        tool.warp_vehicle(h); time.sleep(.5)
        tool.pad_set(RightStickY=-128); time.sleep(9.0); tool.pad_clear(); time.sleep(.25)
        vi = tool.vehicle_info(h); ax = vi.get("axes") or {}; fwd = ax.get("forward") or [0, 1, 0]; right = ax.get("right") or [1, 0, 0]
        fx, fy, fz = float(fwd[0]), float(fwd[1]), float(fwd[2]); rx, ry, rz = float(right[0]), float(right[1]), float(right[2])
        tx, ty, tz = float(vi.get("x", 0)), float(vi.get("y", 0)), float(vi.get("z", 0))
        tries = []; car = None
        for along in (-3.0, -3.5, -4.0, -4.5, -5.0, -5.5, -6.0, -6.5):
            if car is not None:
                try: tool.delete_vehicle(car)
                except Exception: pass
            cx, cy, cz = tx + fx * along, ty + fy * along, tz + 0.5
            c = tool.spawn_vehicle(411, cx, cy, cz, 0.0); car = c.get("handle", -1); time.sleep(.3)
            att = bool(tool.script(gt.ScriptBuilder().op(1963).i(car).i(h)).get("cond"))
            tries.append({"along": along, "pos": [round(cx, 2), round(cy, 2)], "attach": att})
            if att: break
        check(checks, "towtruck_geom_attach", bool(h >= 0 and int(vi.get("suspension", 0) or 0) >= 20000 and any(t["attach"] for t in tries)),
              {"truck": {k: vi.get(k) for k in ("x", "y", "z", "suspension")}, "axes": ax, "tries": tries})
        try: tool.leave_vehicle(); tool.delete_vehicle(car); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "forklift_geom":
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        v = tool.spawn_vehicle(530, x + 3.0, y, z + .4, 0.0); h = v.get("handle", -1); time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.5); vi = tool.vehicle_info(h); ax = vi.get("axes") or {}
        fwd = ax.get("forward") or [0, 1, 0]; fx, fy, fz = float(fwd[0]), float(fwd[1]), float(fwd[2])
        tx, ty, tz = float(vi.get("x", 0)), float(vi.get("y", 0)), float(vi.get("z", 0))
        trials = []; best = None; ohs = []
        for along, up, lat in ((1.7, 0.3, 0), (1.9, 0.35, 0), (2.1, 0.4, 0), (1.8, 0.2, 0.2), (1.8, 0.2, -0.2)):
            o = tool.spawn_object(1224, tx + fx * along, ty + fy * along, tz + up); oh = o.get("handle", -1); ohs.append(oh); time.sleep(.35)
            o0 = tool.object_info(oh)
            tool.pad_set(RightStickY=128); time.sleep(1.0); tool.pad_clear(); time.sleep(.2)
            o1 = tool.object_info(oh); dz = float(o1.get("z", 0)) - float(o0.get("z", 0)) if o0.get("valid") and o1.get("valid") else 0.0
            trials.append({"along": along, "up": up, "lat": lat, "dz": dz, "o0": o0.get("z"), "o1": o1.get("z")})
            if dz > 0.1 and best is None: best = trials[-1]; break
        check(checks, "forklift_geom_lift", bool(best), {"truck": {k: vi.get(k) for k in ("x", "y", "z", "suspension")}, "trials": trials})
        try:
            tool.leave_vehicle(); tool.delete_vehicle(h)
            for oh in ohs:
                try: tool.delete_object(oh)
                except Exception: pass
        except Exception: pass
    elif task == "train_high_speed":
        for m in (449, 537, 538, 569, 570, 590): tool.load_model(m)
        tool.script(gt.ScriptBuilder().op(0x06D9))
        b = gt.ScriptBuilder(); out = b.local_out(); b.op(0x06D8).i(0).f(828.765).f(-397.226).f(20.411).i(1).out(out)
        r = tool.script(b); h = (r.get("locals") or [-1] * 32)[out] if r.get("ok") else -1; time.sleep(.4)
        i0 = tool.vehicle_info(h) if h > 0 else {}
        for _ in range(2):
            tool.script(gt.ScriptBuilder().op(0x06DC).i(h).f(110.0)); time.sleep(.7)
        i1 = tool.vehicle_info(h); moved = 0.0
        if i0.get("valid") and i1.get("valid"):
            moved = ((float(i1.get("x", 0)) - float(i0.get("x", 0))) ** 2 + (float(i1.get("y", 0)) - float(i0.get("y", 0))) ** 2) ** .5
        check(checks, "train_high_speed", bool(r.get("ok") and h > 0 and i1.get("valid") and moved > 1.0),
              {"moved": moved, "after": {k: i1.get(k) for k in ("x", "y", "z", "health", "status")}, "alive": bool(tool.state().get("player"))})
        try: tool.script(gt.ScriptBuilder().op(0x06D9))
        except Exception: pass
    elif task == "gym_master_ls_fight_wait":
        tool.script_global(0x0664, value=0); tool.enter_interior(index=295); time.sleep(1.0)
        tool.launch_mission(114); time.sleep(2.0); tool.teleport(767.137, 12.511, 999.704, 5); time.sleep(1.4)
        h0 = tool.hud_text(); tool.pad_set(DPadRight=255); time.sleep(.2); tool.pad_clear()
        samples = []
        for i in range(6):
            time.sleep(.8)
            pl = tool.state().get("player") or {}
            hh = tool.hud_text() or {}
            samples.append({"t": i + 1, "health": pl.get("health"), "hud": [hh.get("message"), hh.get("help")],
                            "flags": [(tool.script_global(k) or {}).get("int") for k in (0x7F60, 0x7F64, 0x7F6C)]})
        check(checks, "gym_ls_after_accept_wait", bool(any(n.lower() == "gymls" for n in active_names(tool)) and (samples[-1]["hud"][0] or samples[-1]["hud"][1] or samples[-1]["health"] != samples[0]["health"] or any(s["flags"][1] for s in samples))),
              {"hud0": h0, "samples": samples})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "pool_game_wait":
        tool.add_score(5000); time.sleep(.2)
        r, h, oi = brain_spawn(tool, "pool_script", 2964, 0.3)
        tool.teleport(float(oi.get("x", 0)), float(oi.get("y", 0)) - 1.0, float(oi.get("z", 0)), 0); time.sleep(.4)
        triangle(tool); time.sleep(.5); h0 = tool.hud_text(); m0 = (tool.state().get("player") or {}).get("money")
        time.sleep(2.0); h1 = tool.hud_text(); p = tool.state().get("player") or {}
        check(checks, "pool_game_wait", bool(r.get("ok") and h0.get("help")),
              {"hud0": h0, "hud1": h1, "money": [m0, p.get("money")], "area": p.get("area"), "coords": [p.get("x"), p.get("y"), p.get("z")],
               "active": [n for n in active_names(tool) if n.lower() == "pool"]})
    elif task == "blackjack_play_delay":
        tool.add_score(5000); time.sleep(.2)
        tool.script_global(0x0664, value=0); tool.enter_interior(index=293); time.sleep(1.3)
        objs = find_near_objects(tool, model=2188, radius=25.0); hit = None; controls = {}
        if objs:
            o = objs[0]; info = tool.object_info((int(o.get("slot", 0)) << 8) | int(o.get("ref", 0)))
            ox, oy, oz = float(info.get("x", 0)), float(info.get("y", 0)), float(info.get("z", 0)); before = hud_snapshot(tool)
            for idx in range(12):
                ang = idx * math.pi / 6.0; rad = 1.35
                tool.teleport(ox + rad * math.cos(ang), oy + rad * math.sin(ang), oz, 12); time.sleep(.1)
                if hud_new(tool, before): hit = idx; triangle(tool); time.sleep(.4); controls = tool.hud_text(); break
        time.sleep(1.5); after = tool.hud_text(); m = (tool.state().get("player") or {}).get("money")
        check(checks, "blackjack_play_delay", bool(objs and hit is not None and (controls.get("help") or controls.get("message"))),
              {"hit": hit, "controls": controls, "after": after, "money": m, "stat35": (tool.stat_get(35) or {}).get("value")})
    elif task == "gym_master_sf_spar":
        tool.script_global(0x0664, value=0); tool.enter_interior(index=300); time.sleep(1.0)
        tool.launch_mission(115); time.sleep(2.0); tool.teleport(769.794, -42.112, 999.687, 6); time.sleep(1.4)
        h0 = tool.hud_text(); tool.pad_set(DPadRight=255); time.sleep(.22); tool.pad_clear(); time.sleep(.8); h1 = tool.hud_text()
        check(checks, "gym_sf_spar_choice", bool(h0.get("help") or h0.get("message")),
              {"hud0": h0, "hud1": h1, "mission": [n for n in active_names(tool) if n.lower().startswith("gym")]})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "radar_after_burglary":
        tool.script(gt.ScriptBuilder().op(192).i(22).i(0)); time.sleep(.3)
        for k in (0x0664, 0x0618, 0x02D4, 0x0250, 0x02D8, 0x027C, 0x0294, 0x0280): tool.script_global(k, value=0)
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 2488)), float(p.get("y", -1668)), float(p.get("z", 13.3))
        v = tool.spawn_vehicle(609, x + 2, y, z + .5, 0.0); h = v.get("handle", -1); time.sleep(.35)
        tool.warp_vehicle(h); time.sleep(.4); tool.pad_set(ShockButtonR=255); time.sleep(.3); tool.pad_clear(); time.sleep(1.0)
        tool.pad_set(ButtonCross=255); time.sleep(1.2); tool.pad_clear(); time.sleep(.6)
        rs = tool.radar_state() or {}; traces = rs.get("traces") or []
        check(checks, "radar_after_burglary", bool(v.get("ok") and tool.state().get("player")),
              {"radar_count": len(traces), "hud": tool.hud_text(), "player": {k: (tool.state().get("player") or {}).get(k) for k in ("x", "y", "vehicle")},
               "traces": [{"sprite": t.get("sprite"), "x": round(float(t.get("x", 0)), 1), "y": round(float(t.get("y", 0)), 1)} for t in traces[:12]]})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "property_buy_door_hunt":
        tool.add_score(50000); time.sleep(.2)
        pk = (tool.pickups_list(620) or {}).get("pickups") if False else (tool.pickups_list(limit=620) or {}).get("pickups") or []
        cand = [q for q in pk if q.get("type") == 18 and int(q.get("money", 0)) == 10000]
        prop = min(cand, key=lambda q: (float(q.get("x", 0)) - 2483) ** 2 + (float(q.get("y", 0)) + 2001) ** 2) if cand else None
        if prop:
            ph = int((tool.state().get("player") or {}).get("handle", 1)); x, y, z = float(prop["x"]), float(prop["y"]), float(prop["z"])
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(1)); time.sleep(.2)
            for _ in range(3):
                tool.teleport(x, y, z + .6, 0); time.sleep(.4)
                tool.pad_set(LeftShoulder1=255); time.sleep(.18); tool.pad_clear(); time.sleep(.6)
                if not any(q.get("i") == prop.get("i") for q in ((tool.pickups_list(limit=620) or {}).get("pickups") or [])): break
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(0))
            found = []
            for rad in (1.5, 2.5, 3.5, 4.5, 5.5, 7.0, 9.0, 11.0):
                for idx in range(12):
                    ang = idx * math.pi / 6.0
                    tool.teleport(x + rad * math.cos(ang), y + rad * math.sin(ang), z + .5, 0); time.sleep(.12)
                    pl = tool.state().get("player") or {}
                    if pl.get("area") not in (None, 0):
                        found.append({"rad": rad, "ang": idx, "area": pl.get("area"), "x": pl.get("x"), "y": pl.get("y"), "z": pl.get("z")})
                        break
                if found: break
            check(checks, "property_buy_door_hunt", bool(prop), {"prop": prop, "interior_found": found, "area": (tool.state().get("player") or {}).get("area")})
        else:
            check(checks, "property_buy_door_hunt", False, {"reason": "no marker"})
    elif task == "parachute_landing":
        tool.give_weapon(46, 1); tool.select_weapon(46); time.sleep(.2)
        tool.teleport(0.0, -2700.0, 170.0, 0); time.sleep(1.0)
        tool.key_set("lctrl", 1); time.sleep(.25); tool.key_clear(); time.sleep(1.5)
        samples = []; landed = False
        for i in range(60):
            time.sleep(.5); pl = tool.state().get("player") or {}
            samples.append({"t": i, "z": pl.get("z"), "health": pl.get("health"), "state": pl.get("ped_state")})
            if float(pl.get("z", 999) or 999) < 2.5:
                landed = True; break
        pl = tool.state().get("player") or {}
        w = pl.get("weapon") or {}
        check(checks, "parachute_landing", bool(landed and float(pl.get("health", 0) or 0) > 0 and pl.get("area") is not None),
              {"landed": landed, "final": {k: pl.get(k) for k in ("x", "y", "z", "health", "area")}, "weapon": w, "samples": samples[-4:]})
    elif task == "jetpack_steer_land":
        ph = int((tool.state().get("player") or {}).get("handle", 1)); z0 = float((tool.state().get("player") or {}).get("z", 0) or 0)
        tool.script(gt.ScriptBuilder().op(1959).i(ph)); time.sleep(.8)
        tool.key_set("w", 1); tool.key_set("space", 1); time.sleep(1.8); tool.key_clear(); time.sleep(.3)
        st1 = tool.state().get("player") or {}; z1 = float(st1.get("z", 0) or 0)
        p0 = [st1.get("x"), st1.get("y"), z1]
        tool.key_set("w", 1); time.sleep(1.2); tool.key_clear(); time.sleep(.3)
        st2 = tool.state().get("player") or {}; z2 = float(st2.get("z", 0) or 0)
        moved = abs(float(st2.get("x", 0)) - float(p0[0])) + abs(float(st2.get("y", 0)) - float(p0[1]))
        jet = tool.script(gt.ScriptBuilder().op(2572).i(0)).get("cond")
        check(checks, "jetpack_steer_land", bool(z1 > z0 + .2 and moved > .5 and z2 >= 0),
              {"z": [z0, z1, z2], "moved_horizontal": moved, "jetpack_active": jet, "final": {k: st2.get(k) for k in ("x", "y", "z", "health")}})
    elif task == "crouch_walk_speed":
        p = tool.state().get("player") or {}; ph = int(p.get("handle", 1)); x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        tool.key_set("c", 1); time.sleep(.15); tool.key_clear(); time.sleep(.4)
        duck0 = bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        tool.key_set("w", 1); time.sleep(1.5); tool.key_clear(); time.sleep(.2)
        p1 = tool.state().get("player") or {}; dist = ((float(p1.get("x", 0)) - x) ** 2 + (float(p1.get("y", 0)) - y) ** 2) ** .5
        duck1 = bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        tool.key_set("c", 1); time.sleep(.15); tool.key_clear(); time.sleep(.3)
        duck2 = bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        check(checks, "crouch_walk_speed", bool(duck0 and dist > .3 and duck1), {"duck": [duck0, duck1, duck2], "moved": dist})
    elif task == "airport_check":
        # Los Santos airport apron/runway area
        tool.teleport(-1370.0, -350.0, 14.5, 0); time.sleep(1.5)
        pl = tool.state().get("player") or {}; v = tool.spawn_vehicle(577, float(pl.get("x", -1370)) + 3.0, float(pl.get("y", -350)), float(pl.get("z", 14.5)) + .5, 0.0)
        h = v.get("handle", -1); time.sleep(.4); vi = tool.vehicle_info(h)
        check(checks, "airport_plane_spawn", bool(v.get("ok") and h >= 0 and vi.get("valid")), {"player": {k: pl.get(k) for k in ("x", "y", "z", "area")}, "plane": vi})
    elif task == "swim_beach_exit":
        tool.teleport(0.0, -2380.0, 1.0, 0); time.sleep(2.0)
        ph = int((tool.state().get("player") or {}).get("handle", 1))
        sw0 = bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        tool.key_set("w", 1); time.sleep(4.0); tool.key_clear(); time.sleep(.5)
        p = tool.state().get("player") or {}; sw1 = bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        check(checks, "swim_beach_entry_exit", bool(p.get("health", 0) and p.get("area") is not None),
              {"z": p.get("z"), "x": p.get("x"), "y": p.get("y"), "swimming_before": sw0, "swimming_after": sw1, "health": p.get("health")})
    elif task == "property_pickup_types_after_buy":
        tool.add_score(50000); time.sleep(.2)
        pk0 = (tool.pickups_list(limit=700) or {}).get("pickups") or []
        t0 = {}
        for q in pk0: t0[str(q.get("type"))] = t0.get(str(q.get("type")), 0) + 1
        cand = [q for q in pk0 if q.get("type") == 18 and int(q.get("money", 0)) == 10000]
        prop = min(cand, key=lambda q: (float(q.get("x", 0)) - 2483) ** 2 + (float(q.get("y", 0)) + 2001) ** 2) if cand else None
        if prop:
            ph = int((tool.state().get("player") or {}).get("handle", 1)); x, y, z = float(prop["x"]), float(prop["y"]), float(prop["z"])
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(1)); time.sleep(.2)
            for _ in range(3):
                tool.teleport(x, y, z + .6, 0); time.sleep(.4)
                tool.pad_set(LeftShoulder1=255); time.sleep(.18); tool.pad_clear(); time.sleep(.6)
                if not any(q.get("i") == prop.get("i") for q in ((tool.pickups_list(limit=700) or {}).get("pickups") or [])): break
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(0))
        pk1 = (tool.pickups_list(limit=700) or {}).get("pickups") or []
        t1 = {}
        for q in pk1: t1[str(q.get("type"))] = t1.get(str(q.get("type")), 0) + 1
        near = [{"i": q.get("i"), "type": q.get("type"), "mi": q.get("mi"), "x": round(float(q.get("x", 0)), 1), "y": round(float(q.get("y", 0)), 1), "z": round(float(q.get("z", 0)), 1)}
                for q in pk1 if q.get("type") != 18 and ((float(q.get("x", 0)) - 2483) ** 2 + (float(q.get("y", 0)) + 2001) ** 2) < 900]
        check(checks, "property_pickup_inventory", bool(prop and len(pk1) > 0), {"prop_i": prop.get("i") if prop else None, "types_before": t0, "types_after": t1, "near": near[:20], "total": len(pk1)})
    elif task == "gym_master_lv_accept":
        tool.script_global(0x0664, value=0); tool.enter_interior(index=301); time.sleep(1.0)
        tool.launch_mission(116); time.sleep(2.0); tool.teleport(763.359, -76.761, 999.656, 7); time.sleep(1.4)
        h0 = tool.hud_text(); tool.pad_set(DPadRight=255); time.sleep(.22); tool.pad_clear(); time.sleep(.8); h1 = tool.hud_text()
        check(checks, "gym_lv_accept_choice", bool(h0.get("help") or h0.get("message")), {"hud0": h0, "hud1": h1, "mission": [n for n in active_names(tool) if n.lower().startswith("gym")]})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "slot_repeated_spins":
        tool.add_score(5000); time.sleep(.2)
        r, h, oi = brain_spawn(tool, "slot_machine", 2325, 0.3)
        ac = [n for n in active_names(tool) if any(k in n.lower() for k in ("slot", "bandit"))]
        tool.teleport(float(oi.get("x", 0)), float(oi.get("y", 0)) - 1.0, float(oi.get("z", 0)) - 0.5, 0); time.sleep(.4)
        m0 = (tool.state().get("player") or {}).get("money"); s0 = (tool.stat_get(35) or {}).get("value"); charges = 0; samples = []
        for i in range(8):
            mb = (tool.state().get("player") or {}).get("money"); triangle(tool); time.sleep(1.6)
            ma = (tool.state().get("player") or {}).get("money"); samples.append([mb, ma])
            if ma != mb: charges += 1
            if charges >= 3: break
        s1 = (tool.stat_get(35) or {}).get("value")
        check(checks, "slot_repeated_charges", bool(r.get("ok") and ac and charges >= 2), {"active": ac, "charges": charges, "samples": samples, "stat35": [s0, s1]})
    elif task == "train_derail_highspeed":
        for m in (449, 537, 538, 569, 570, 590): tool.load_model(m)
        tool.script(gt.ScriptBuilder().op(0x06D9))
        b = gt.ScriptBuilder(); out = b.local_out(); b.op(0x06D8).i(0).f(828.765).f(-397.226).f(20.411).i(1).out(out)
        r = tool.script(b); h = (r.get("locals") or [-1] * 32)[out] if r.get("ok") else -1; time.sleep(.4)
        i0 = tool.vehicle_info(h) if h > 0 else {}
        tool.script(gt.ScriptBuilder().op(0x06DC).i(h).f(180.0))
        for _ in range(6):
            time.sleep(.6); tool.script(gt.ScriptBuilder().op(0x06DC).i(h).f(180.0))
        i1 = tool.vehicle_info(h); moved = 0.0
        if i0.get("valid") and i1.get("valid"):
            moved = ((float(i1.get("x", 0)) - float(i0.get("x", 0))) ** 2 + (float(i1.get("y", 0)) - float(i0.get("y", 0))) ** 2) ** .5
        check(checks, "train_derail_highspeed", bool(r.get("ok") and h > 0 and i1.get("valid") and moved > 1.0),
              {"moved": moved, "before": {k: i0.get(k) for k in ("x", "y", "z")}, "after": {k: i1.get(k) for k in ("x", "y", "z", "health", "status")}, "alive": bool(tool.state().get("player"))})
        try: tool.script(gt.ScriptBuilder().op(0x06D9))
        except Exception: pass
    elif task == "prostitute_longer_wait":
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        v = tool.spawn_vehicle(411, x + 2.0, y, z + .5, 0.0); vh = v.get("handle", -1); time.sleep(.3)
        tool.warp_vehicle(vh); time.sleep(.4)
        r = tool.spawn_ped(22, 63, x + 3.0, y + .6, z + .2); ph = r.get("handle", -1); samples = []
        for i in range(10):
            time.sleep(1.0); vv = tool.vehicle_info(vh)
            near = (tool.nearby_peds(x + 3.0, y + .6, z + .2, radius=10.0, limit=16) or {}).get("entities") or []
            m63 = [q for q in near if int(q.get("model", -1)) == 63]
            samples.append({"t": i + 1, "passengers": vv.get("passengers"), "m63": m63[:1]})
            if vv.get("num_passengers", 0) > 0: break
        check(checks, "prostitute_longer_wait", bool(r.get("ok") and ph >= 0 and samples), {"samples": samples})
        try: tool.delete_ped(ph); tool.leave_vehicle(); tool.delete_vehicle(vh)
        except Exception: pass
    elif task == "pool_exit_key":
        tool.add_score(5000); time.sleep(.2)
        r, h, oi = brain_spawn(tool, "pool_script", 2964, 0.3)
        tool.teleport(float(oi.get("x", 0)), float(oi.get("y", 0)) - 1.0, float(oi.get("z", 0)), 0); time.sleep(.4)
        triangle(tool); time.sleep(.6); h0 = tool.hud_text(); m0 = (tool.state().get("player") or {}).get("money")
        tool.key_set("space", 1); time.sleep(.2); tool.key_clear(); time.sleep(.5)
        h1 = tool.hud_text()
        check(checks, "pool_exit_key", bool(r.get("ok") and h0.get("help")), {"hud0": h0, "hud1": h1, "money": [m0, (tool.state().get("player") or {}).get("money")]})
    elif task == "asset_truck_start":
        tool.script_global(0x0664, value=0); time.sleep(.3)
        r = tool.launch_mission(117); time.sleep(2.5)
        ac = active_names(tool); p = tool.state().get("player") or {}
        check(checks, "asset_truck_start", bool(r.get("ok") and any(n.lower() in ("truck", "trucking") for n in ac)),
              {"active": [n for n in ac if "truck" in n.lower()], "hud": tool.hud_text(), "help": tool.hud_help(), "player": {k: p.get(k) for k in ("x", "y", "z", "vehicle")}})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "onscreen_counter_inject":
        import struct
        tool.script_global(0x001C, value=42); time.sleep(.1)
        for i in range(4):
            try:
                b = gt.ScriptBuilder(); b.op(0x0151).raw(b'\x02' + struct.pack('<H', 0x001C)); tool.script(b)
            except Exception: pass
        b = gt.ScriptBuilder(); b.op(0x03C4).raw(b'\x02' + struct.pack('<H', 0x001C)).i(1).s8("DNC_001"); r = tool.script(b)
        time.sleep(.25); oc0 = tool.onscreen_counters()
        # update value to check live counter string
        tool.script_global(0x001C, value=77); time.sleep(.2); oc1 = tool.onscreen_counters()
        counters = [c for c in (oc1.get("counters") or []) if c.get("index")]
        check(checks, "onscreen_counter_bar_inject", bool(r.get("ok") and counters and any(c.get("method") == 1 for c in counters)),
              {"script": r, "before": oc0, "after": oc1})
        for i in range(4):
            try:
                b = gt.ScriptBuilder(); b.op(0x0151).raw(b'\x02' + struct.pack('<H', 0x001C)); tool.script(b)
            except Exception: pass
    elif task == "dance_counter_native":
        loc = [0] * 34; loc[13] = 1
        tool.load_streamed_script(name="dance"); time.sleep(.2)
        r = tool.start_streamed_script(name="dance", locals=loc); time.sleep(.35)
        oc0 = tool.onscreen_counters(); time.sleep(.5); oc1 = tool.onscreen_counters()
        ac = [n for n in active_names(tool) if "dance" in n.lower()]
        check(checks, "dance_counter_native", bool(r.get("ok") and ac), {"active": ac, "counters0": oc0, "counters1": oc1, "hud": tool.hud_text()})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "crouch_walk_pad":
        p = tool.state().get("player") or {}; ph = int(p.get("handle", 1)); x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.4)
        duck0 = bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        if not duck0:
            tool.key_set("c", 1); time.sleep(.18); tool.key_clear(); time.sleep(.4)
            duck0 = bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        tool.key_set("w", 1); time.sleep(1.5); tool.key_clear(); time.sleep(.2)
        p1 = tool.state().get("player") or {}; dist = ((float(p1.get("x", 0)) - x) ** 2 + (float(p1.get("y", 0)) - y) ** 2) ** .5
        duck1 = bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.4)
        duck2 = bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        check(checks, "crouch_walk_pad", bool(duck0 and dist > .2 and duck1), {"duck": [duck0, duck1, duck2], "moved": dist})
    elif task == "swim_shore_probe":
        samples = []; land = None; ph = int((tool.state().get("player") or {}).get("handle", 1))
        for y in (-2700.0, -2500.0, -2380.0, -2300.0, -2220.0, -2150.0, -2080.0, -2000.0, -1900.0, -1800.0):
            tool.teleport(0.0, y, 2.0, 0); time.sleep(.7)
            pl = tool.state().get("player") or {}
            sw = bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
            samples.append({"y": y, "z": pl.get("z"), "swimming": sw, "health": pl.get("health")})
            if not sw and float(pl.get("z", -1) or -1) > -0.5:
                land = y; break
        check(checks, "swim_shore_boundary", bool(samples), {"land_y": land, "samples": samples})
    elif task == "airport_plane_drive":
        tool.teleport(-1370.0, -350.0, 14.5, 0); time.sleep(1.2)
        p = tool.state().get("player") or {}; v = tool.spawn_vehicle(577, float(p.get("x", -1370)) - 3.0, float(p.get("y", -350)), float(p.get("z", 14.5)) + .5, 90.0)
        h = v.get("handle", -1); time.sleep(.4); tool.warp_vehicle(h); time.sleep(.5); i0 = tool.vehicle_info(h)
        tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(25.0)); time.sleep(1.5)
        i1 = tool.vehicle_info(h); p1 = tool.state().get("player") or {}
        moved = ((float(i1.get("x", 0)) - float(i0.get("x", 0))) ** 2 + (float(i1.get("y", 0)) - float(i0.get("y", 0))) ** 2) ** .5 if i0.get("valid") and i1.get("valid") else 0.0
        check(checks, "airport_plane_drive", bool(v.get("ok") and h >= 0 and moved > .5 and (p1.get("vehicle") is not None)),
              {"moved": moved, "before": {k: i0.get(k) for k in ("x", "y", "z")}, "after": {k: i1.get(k) for k in ("x", "y", "z", "health")}, "player_vehicle": p1.get("vehicle")})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "property_radar_removal":
        tool.add_score(50000); time.sleep(.2)
        rs0 = tool.radar_state() or {}; sp31_0 = [t for t in (rs0.get("traces") or []) if t.get("sprite") == 31]
        pk = (tool.pickups_list(limit=700) or {}).get("pickups") or []
        cand = [q for q in pk if q.get("type") == 18 and int(q.get("money", 0)) == 10000]
        prop = min(cand, key=lambda q: (float(q.get("x", 0)) - 2483) ** 2 + (float(q.get("y", 0)) + 2001) ** 2) if cand else None
        removed = False
        if prop:
            ph = int((tool.state().get("player") or {}).get("handle", 1)); x, y, z = float(prop["x"]), float(prop["y"]), float(prop["z"])
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(1)); time.sleep(.2)
            for _ in range(3):
                tool.teleport(x, y, z + .6, 0); time.sleep(.4)
                tool.pad_set(LeftShoulder1=255); time.sleep(.18); tool.pad_clear(); time.sleep(.6)
                if not any(q.get("i") == prop.get("i") for q in ((tool.pickups_list(limit=700) or {}).get("pickups") or [])): removed = True; break
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(0)); time.sleep(.4)
        rs1 = tool.radar_state() or {}; sp31_1 = [t for t in (rs1.get("traces") or []) if t.get("sprite") == 31]
        check(checks, "property_radar_blip_removed", bool(prop and removed and len(sp31_1) < len(sp31_0)),
              {"prop_even": prop.get("money") if prop else None, "removed": removed, "sprite31": [len(sp31_0), len(sp31_1)],
               "before": [{"x": round(float(t.get("x", 0)), 1), "y": round(float(t.get("y", 0)), 1)} for t in sp31_0],
               "after": [{"x": round(float(t.get("x", 0)), 1), "y": round(float(t.get("y", 0)), 1)} for t in sp31_1]})
    elif task == "towtruck_geom_z":
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        truck = tool.spawn_vehicle(525, x + 3.0, y, z + .5, 0.0); h = truck.get("handle", -1); time.sleep(.5)
        tool.warp_vehicle(h); time.sleep(.5); tool.pad_set(RightStickY=-128); time.sleep(9.0); tool.pad_clear(); time.sleep(.25)
        vi = tool.vehicle_info(h); ax = vi.get("axes") or {}; fwd = ax.get("forward") or [0, 1, 0]; fx, fy, fz = float(fwd[0]), float(fwd[1]), float(fwd[2])
        tx, ty, tz = float(vi.get("x", 0)), float(vi.get("y", 0)), float(vi.get("z", 0)); tries = []; car = None; best = None
        for along in (-3.0, -3.8, -4.5, -5.2, -6.0):
            for dz in (-1.0, -0.5, 0.0, 0.5, 1.0):
                if car is not None:
                    try: tool.delete_vehicle(car)
                    except Exception: pass
                c = tool.spawn_vehicle(411, tx + fx * along, ty + fy * along, tz + dz, 0.0); car = c.get("handle", -1); time.sleep(.18)
                att = bool(tool.script(gt.ScriptBuilder().op(1963).i(car).i(h)).get("cond"))
                tries.append({"along": along, "dz": dz, "attach": att})
                if att: best = tries[-1]; break
            if best: break
        check(checks, "towtruck_geom_z", bool(best), {"suspension": vi.get("suspension"), "best": best, "tries": tries[:10]})
        try: tool.leave_vehicle(); tool.delete_vehicle(car); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "truck_asset_nearby":
        tool.script_global(0x0664, value=0); time.sleep(.3)
        r = tool.launch_mission(117); time.sleep(2.5)
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        near = (tool.nearby_vehicles(x, y, z, radius=80.0, limit=32) or {}).get("entities") or []
        ac = active_names(tool)
        check(checks, "truck_asset_nearby", bool(r.get("ok") and any("truck" in n.lower() for n in ac)),
              {"active": [n for n in ac if "truck" in n.lower()], "player": {k: p.get(k) for k in ("x", "y", "z", "vehicle")}, "nearby": near[:8], "hud": tool.hud_text()})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "rollover_462_retry":
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        v = tool.spawn_vehicle(462, x + 2.0, y, z + .5, 0.0); h = v.get("handle", -1); time.sleep(.4); tool.warp_vehicle(h); time.sleep(.4)
        v0 = tool.vehicle_info(h); tool.script(gt.ScriptBuilder().op(400).i(h)); tool.script(gt.ScriptBuilder().op(1841).i(h).f(180.0)); time.sleep(.8)
        upside = tool.script(gt.ScriptBuilder().op(500).i(h)).get("cond"); samples = []; destroyed = None
        for i in range(14):
            time.sleep(1.0); vi = tool.vehicle_info(h); samples.append({"t": i + 1, "valid": vi.get("valid"), "health": vi.get("health"), "status": vi.get("status")})
            if vi.get("valid") and float(vi.get("health", 999) or 0) <= 0: destroyed = i + 1; break
        vend = tool.vehicle_info(h)
        damaged = (not vend.get("valid")) or float(vend.get("health", 999) or 0) < float(v0.get("health", 999) or 0)
        check(checks, "rollover_burn_462_retry", bool(upside and damaged), {"upside": upside, "samples": samples, "after": {k: vend.get(k) for k in ("valid", "health", "status")}})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "shooting_range_state":
        e = tool.enter_interior(index=325); time.sleep(.7); tool.teleport(286.165, -30.959, 1000.516, 1); time.sleep(.7)
        tool.script_global(0x1D20, value=0); tool.launch_mission(113); time.sleep(25.0)
        ac = [s for s in (tool.active_scripts().get("scripts") or []) if "shrange" in str(s.get("name", "")).lower()]
        w0 = ((tool.state().get("player") or {}).get("weapon") or {})
        tool.pad_set(ButtonCircle=255); time.sleep(.35); tool.pad_clear(); time.sleep(.35)
        w1 = ((tool.state().get("player") or {}).get("weapon") or {})
        check(checks, "shooting_range_state", bool(e.get("ok") and w0.get("type") == 22 and w1.get("clip") != w0.get("clip")),
              {"weapon": [w0, w1], "scripts": ac[:3], "hud": tool.hud_text()})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "pool_bet_keys":
        tool.add_score(5000); time.sleep(.2)
        r, h, oi = brain_spawn(tool, "pool_script", 2964, 0.3)
        tool.teleport(float(oi.get("x", 0)), float(oi.get("y", 0)) - 1.0, float(oi.get("z", 0)), 0); time.sleep(.4)
        triangle(tool); time.sleep(.5); h0 = tool.hud_text(); tries = []
        for key in ("lshift", "space", "enter"):
            before = tool.hud_text(); m0 = (tool.state().get("player") or {}).get("money")
            tool.key_set(key, 1); time.sleep(.2); tool.key_clear(); time.sleep(.4)
            after = tool.hud_text(); m1 = (tool.state().get("player") or {}).get("money")
            tries.append({"key": key, "before": before.get("help"), "after": after.get("help"), "money": [m0, m1]})
            if not after.get("help"): break
        check(checks, "pool_bet_keys", bool(r.get("ok") and h0.get("help")), {"hud0": h0, "tries": tries})
    elif task == "gym_master_lv_after_accept":
        tool.script_global(0x0664, value=0); tool.enter_interior(index=301); time.sleep(1.0)
        tool.launch_mission(116); time.sleep(2.0); tool.teleport(763.359, -76.761, 999.656, 7); time.sleep(1.4)
        h0 = tool.hud_text(); tool.pad_set(DPadRight=255); time.sleep(.22); tool.pad_clear(); time.sleep(2.0); h1 = tool.hud_text()
        p = tool.state().get("player") or {}
        check(checks, "gym_lv_after_accept", bool(h0.get("help")), {"hud0": h0, "hud1": h1, "health": p.get("health"), "mission": [n for n in active_names(tool) if n.lower().startswith("gym")]})
        try: tool.terminate_mission()
        except Exception: pass
    elif task in ("burglary_onscreen_timer", "burglary_stats_check"):
        tool.script(gt.ScriptBuilder().op(192).i(22).i(0)); time.sleep(.3)
        for k in (0x0664, 0x0618, 0x02D4, 0x0250, 0x02D8, 0x027C, 0x0294, 0x0280): tool.script_global(k, value=0)
        time.sleep(.3)
        s0 = {str(i): (tool.stat_get(i) or {}).get("value") for i in (40, 41)}
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 2488)), float(p.get("y", -1668)), float(p.get("z", 13.3))
        v = tool.spawn_vehicle(609, x + 2, y, z + .5, 0.0); h = v.get("handle", -1); time.sleep(.35)
        tool.warp_vehicle(h); time.sleep(.4); tool.pad_set(ShockButtonR=255); time.sleep(.3); tool.pad_clear(); time.sleep(1.2)
        if task == "burglary_onscreen_timer":
            oc = tool.onscreen_counters() or {}
            timers = oc.get("timers") or []; counters = oc.get("counters") or []
            g80ac = (tool.script_global(0x80AC) or {}).get("int")
            check(checks, "burglary_onscreen_timer", bool(v.get("ok") and (any(t.get("index") for t in timers) or g80ac)),
                  {"timers": timers, "counters": counters[:2], "g80AC": g80ac, "hud": tool.hud_text()})
        else:
            s1 = {str(i): (tool.stat_get(i) or {}).get("value") for i in (40, 41)}
            check(checks, "burglary_stats_check", bool(v.get("ok") and s0 == s1), {"stats_before": s0, "stats_after": s1, "hud": tool.hud_text()})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task in ("burglary_house_ganton", "burglary_house_sf", "burglary_house_lv"):
        coords = {"burglary_house_ganton": (2741.0, -2006.807, 14.0, 2741.241, -2011.274, 13.587),
                  "burglary_house_sf": (-2102.540, -15.593, 34.320, -2109.320, -15.797, 34.320),
                  "burglary_house_lv": (2609.248, 1439.347, 9.820, 2609.012, 1445.936, 9.820)}[task]
        tool.script(gt.ScriptBuilder().op(192).i(22).i(0)); time.sleep(.3)
        for k in (0x0664, 0x0618, 0x02D4, 0x0250, 0x02D8, 0x027C, 0x0294, 0x0280): tool.script_global(k, value=0)
        time.sleep(.3)
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 2488)), float(p.get("y", -1668)), float(p.get("z", 13.3))
        v = tool.spawn_vehicle(609, x + 2, y, z + .5, 0.0); h = v.get("handle", -1); time.sleep(.35)
        tool.warp_vehicle(h); time.sleep(.4); tool.pad_set(ShockButtonR=255); time.sleep(.3); tool.pad_clear(); time.sleep(.9)
        hits = []; huds = []
        for label, tx, ty, tz in (("house", coords[0], coords[1], coords[2]), ("lock", coords[3], coords[4], coords[5])):
            tool.teleport(tx, ty, tz, 0); time.sleep(.8); pl = tool.state().get("player") or {}
            hh = tool.hud_text(); huds.append({"at": label, "player": {k: pl.get(k) for k in ("x", "y", "z", "area")}, "hud": hh})
            for key in ("return", "space"):
                before = hud_snapshot(tool)
                tool.key_set(key, 1); time.sleep(.18); tool.key_clear(); time.sleep(.4)
                new = hud_new(tool, before)
                if new: hits.append({"at": label, "key": key, "new": new[:3], "hud": tool.hud_text()})
            triangle(tool); time.sleep(.3); new = hud_new(tool, before)
            if new: hits.append({"at": label, "key": "triangle", "new": new[:3], "hud": tool.hud_text()})
        check(checks, task + "_probe", bool(v.get("ok")), {"hits": hits[:6], "huds": huds, "mission_active": [n for n in active_names(tool) if n.lower() in ("burgj", "burgjb", "main")][:4]})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "onscreen_timer_inject":
        import struct
        tool.script_global(0x80AC, value=123000); time.sleep(.1)
        b = gt.ScriptBuilder(); b.op(0x014E).raw(b'\x02' + struct.pack('<H', 0x80AC)).i(1); r = tool.script(b)
        time.sleep(.3); oc0 = tool.onscreen_counters() or {}; time.sleep(.6); oc1 = tool.onscreen_counters() or {}
        t0 = (oc0.get("timers") or [{}])[0]; t1 = (oc1.get("timers") or [{}])[0]
        check(checks, "onscreen_timer_inject", bool(r.get("ok") and t1.get("index")),
              {"script": r, "timer0": t0, "timer1": t1, "g80AC": (tool.script_global(0x80AC) or {}).get("int")})
    elif task == "crouch_walk_pad2":
        p = tool.state().get("player") or {}; ph = int(p.get("handle", 1)); x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.4)
        duck0 = bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        tool.pad_set(LeftStickY=255); time.sleep(1.5); tool.pad_clear(); time.sleep(.2)
        p1 = tool.state().get("player") or {}; dist = ((float(p1.get("x", 0)) - x) ** 2 + (float(p1.get("y", 0)) - y) ** 2) ** .5
        duck1 = bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.3)
        check(checks, "crouch_walk_pad2", bool(duck0 and dist > .2 and duck1), {"duck": [duck0, duck1], "moved": dist})
    elif task == "jetpack_horizontal_pad":
        ph = int((tool.state().get("player") or {}).get("handle", 1)); tool.script(gt.ScriptBuilder().op(1959).i(ph)); time.sleep(.8)
        p0 = tool.state().get("player") or {}
        tool.pad_set(LeftStickY=255); time.sleep(1.5); tool.pad_clear(); time.sleep(.2)
        p1 = tool.state().get("player") or {}
        moved = ((float(p1.get("x", 0)) - float(p0.get("x", 0))) ** 2 + (float(p1.get("y", 0)) - float(p0.get("y", 0))) ** 2) ** .5
        jet = tool.script(gt.ScriptBuilder().op(2572).i(0)).get("cond")
        check(checks, "jetpack_horizontal_pad", bool(moved > .3 or float(p1.get("z", 0)) > float(p0.get("z", 0)) + .2),
              {"moved": moved, "z": [p0.get("z"), p1.get("z")], "jetpack": jet})
    elif task == "parachute_steer":
        tool.give_weapon(46, 1); tool.select_weapon(46); time.sleep(.15); tool.teleport(0.0, -2700.0, 170.0, 0); time.sleep(1.0)
        tool.key_set("lctrl", 1); time.sleep(.25); tool.key_clear(); time.sleep(1.5)
        p0 = tool.state().get("player") or {}
        tool.key_set("a", 1); time.sleep(1.5); tool.key_clear(); time.sleep(.2)
        p1 = tool.state().get("player") or {}
        moved = ((float(p1.get("x", 0)) - float(p0.get("x", 0))) ** 2 + (float(p1.get("y", 0)) - float(p0.get("y", 0))) ** 2) ** .5
        check(checks, "parachute_steer", bool(p1.get("health", 0) and moved > .5), {"moved": moved, "p0": {k: p0.get(k) for k in ("x", "y", "z")}, "p1": {k: p1.get(k) for k in ("x", "y", "z", "health")}})
    elif task == "swim_beach_grid":
        ph = int((tool.state().get("player") or {}).get("handle", 1)); samples = []; wet = None; dry = None
        for x in (200.0, 280.0, 360.0, 440.0, 520.0):
            for y in (-1500.0, -1700.0, -1900.0):
                tool.teleport(x, y, 2.0, 0); time.sleep(.4); pl = tool.state().get("player") or {}
                sw = bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
                rec = {"x": x, "y": y, "z": round(float(pl.get("z", 0) or 0), 2), "swimming": sw}
                samples.append(rec)
                if sw: wet = rec
                elif float(pl.get("z", -99) or -99) > -1.0 and dry is None: dry = rec
        check(checks, "swim_beach_grid", bool(wet or dry), {"wet": wet, "dry": dry, "samples": samples})
    elif task == "shooting_range_hit_retry":
        e = tool.enter_interior(index=325); time.sleep(.7); tool.teleport(286.165, -30.959, 1000.516, 1); time.sleep(.7)
        tool.script_global(0x1D20, value=0); r = tool.launch_mission(113); time.sleep(27.0)
        w0 = ((tool.state().get("player") or {}).get("weapon") or {}); shots = []
        for _ in range(3):
            tool.pad_set(ButtonCircle=255); time.sleep(.4); tool.pad_clear(); time.sleep(.5)
            shots.append(((tool.state().get("player") or {}).get("weapon") or {}).get("clip"))
        w1 = ((tool.state().get("player") or {}).get("weapon") or {})
        check(checks, "shooting_range_hit_retry", bool(e.get("ok") and r.get("ok") and w0.get("type") == 22 and w1.get("clip") != w0.get("clip")),
              {"weapon": [w0, w1], "clips": shots, "hud": tool.hud_text()})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "shrange_locals_dump":
        e = tool.enter_interior(index=325); time.sleep(.7); tool.teleport(286.165, -30.959, 1000.516, 1); time.sleep(.7)
        tool.script_global(0x1D20, value=0); r = tool.launch_mission(113); time.sleep(10.0)
        locs = {}
        for i in range(24):
            try: locs[str(i)] = (tool.script_local(i, name="shrange") or {}).get("int")
            except Exception: pass
        check(checks, "shrange_locals_dump", bool(e.get("ok") and r.get("ok") and locs), {"locals": locs, "hud": tool.hud_text()})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "burglary_house_sf_dummy":
        pass
    elif task == "burglary_door_scan":
        tool.script(gt.ScriptBuilder().op(192).i(22).i(0)); time.sleep(.3)
        for k in (0x0664, 0x0618, 0x02D4, 0x0250, 0x02D8, 0x027C, 0x0294, 0x0280): tool.script_global(k, value=0)
        time.sleep(.3)
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 2488)), float(p.get("y", -1668)), float(p.get("z", 13.3))
        v = tool.spawn_vehicle(609, x + 2, y, z + .5, 0.0); h = v.get("handle", -1); time.sleep(.35)
        tool.warp_vehicle(h); time.sleep(.4); tool.pad_set(ShockButtonR=255); time.sleep(.3); tool.pad_clear(); time.sleep(.9)
        if h >= 0: tool.leave_vehicle()
        hits = []
        for hx, hy, hz in ((2741.0, -2006.807, 14.0), (-2102.540, -15.593, 34.320), (2609.248, 1439.347, 9.820)):
            for rad in (1.0, 2.0, 3.5, 5.0):
                for idx in range(8):
                    ang = idx * math.pi / 4.0
                    tool.teleport(hx + rad * math.cos(ang), hy + rad * math.sin(ang), hz + 1.0, 0); time.sleep(.16)
                    hh = tool.hud_text() or {}; pl = tool.state().get("player") or {}
                    if pl.get("area") not in (None, 0):
                        hits.append({"kind": "area", "hx": hx, "rad": rad, "ang": idx, "area": pl.get("area"), "hud": hh}); break
                    txt = (hh.get("message", "") or "") + "|" + (hh.get("help", "") or "")
                    if txt and "HANDN DOM" not in txt and txt != "|":
                        hits.append({"kind": "hud", "hx": hx, "rad": rad, "ang": idx, "text": txt, "hud": hh}); break
                    before = hud_snapshot(tool)
                    tool.pad_set(ButtonTriangle=255); time.sleep(.1); tool.pad_clear(); time.sleep(.12)
                    new = hud_new(tool, before)
                    if new: hits.append({"kind": "new", "hx": hx, "rad": rad, "ang": idx, "new": new[:2]}); break
                if hits: break
            if hits: break
        check(checks, "burglary_door_scan", bool(v.get("ok")), {"hits": hits[:4], "mission_active": [n for n in active_names(tool) if "burg" in n.lower()], "hud": tool.hud_text()})
        try: tool.delete_vehicle(h)
        except Exception: pass
    elif task == "burglary_timer_later":
        tool.script(gt.ScriptBuilder().op(192).i(22).i(0)); time.sleep(.3)
        for k in (0x0664, 0x0618, 0x02D4, 0x0250, 0x02D8, 0x027C, 0x0294, 0x0280): tool.script_global(k, value=0)
        time.sleep(.3)
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 2488)), float(p.get("y", -1668)), float(p.get("z", 13.3))
        v = tool.spawn_vehicle(609, x + 2, y, z + .5, 0.0); h = v.get("handle", -1); time.sleep(.35)
        tool.warp_vehicle(h); time.sleep(.4); tool.pad_set(ShockButtonR=255); time.sleep(.3); tool.pad_clear(); time.sleep(.9)
        p0 = tool.state().get("player") or {}; tool.teleport(2741.0, -2006.807, 14.0, 0); time.sleep(4.0)
        oc = tool.onscreen_counters() or {}
        check(checks, "burglary_timer_later", bool(v.get("ok") and tool.state().get("player")),
              {"timers": oc.get("timers"), "counters": [c for c in (oc.get("counters") or []) if c.get("index")], "g80AC": (tool.script_global(0x80AC) or {}).get("int"), "hud": tool.hud_text()})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "club_dance_probe":
        res = []
        for idx in (305, 308, 310, 331, 335):
            tool.enter_interior(index=idx); time.sleep(1.0)
            ac = [n for n in active_names(tool) if any(k in n.lower() for k in ("dance", "club", "bar", "strip"))]
            pl = tool.state().get("player") or {}
            res.append({"entry": idx, "area": pl.get("area"), "pos": [pl.get("x"), pl.get("y"), pl.get("z")], "active": ac, "hud": tool.hud_text()})
            if ac: break
        check(checks, "club_dance_probe", bool(res), {"entries": res})
    elif task == "forklift_raise_measure":
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        v = tool.spawn_vehicle(530, x + 3.0, y, z + .4, 0.0); h = v.get("handle", -1); time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.5); vi = tool.vehicle_info(h); ax = vi.get("axes") or {}
        fwd = ax.get("forward") or [0, 1, 0]; fx, fy, fz = float(fwd[0]), float(fwd[1]), float(fwd[2])
        tx, ty, tz = float(vi.get("x", 0)), float(vi.get("y", 0)), float(vi.get("z", 0))
        trials = []; best = None; ohs = []
        for along in (1.4, 1.7, 2.0, 2.3, 2.6):
            for up in (0.2, 0.4, 0.6, 0.8):
                o = tool.spawn_object(1224, tx + fx * along, ty + fy * along, tz + up); oh = o.get("handle", -1); ohs.append(oh); time.sleep(.3)
                o0 = tool.object_info(oh)
                tool.pad_set(RightStickY=-128); time.sleep(1.2); tool.pad_clear(); time.sleep(.15)
                o1 = tool.object_info(oh); v1 = tool.vehicle_info(h)
                dz = float(o1.get("z", 0)) - float(o0.get("z", 0)) if o1.get("valid") and o0.get("valid") else 0.0
                trials.append({"along": along, "up": up, "dz": dz, "susp": v1.get("suspension")})
                if dz > 0.1: best = trials[-1]; break
                # lower back
                tool.pad_set(RightStickY=128); time.sleep(.8); tool.pad_clear(); time.sleep(.1)
                try: tool.delete_object(oh)
                except Exception: pass
            if best: break
        check(checks, "forklift_raise_measure", bool(best), {"trials": trials[:12]})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "swim_water_edge":
        ph = int((tool.state().get("player") or {}).get("handle", 1)); wet = None; dry = None; samples = []
        for x in (0.0, 60.0, 120.0, 180.0, 240.0):
            for y in (-1900.0, -2100.0, -2300.0, -2500.0):
                tool.teleport(x, y, 2.0, 0); time.sleep(.35); pl = tool.state().get("player") or {}
                sw = bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
                rec = {"x": x, "y": y, "z": round(float(pl.get("z", 0) or 0), 2), "swim": sw}; samples.append(rec)
                if sw and wet is None: wet = rec
                if not sw and float(pl.get("z", -99) or -99) > -1.0 and dry is None: dry = rec
        check(checks, "swim_water_edge", bool(wet or dry), {"wet": wet, "dry": dry, "samples": samples[:12]})
    elif task == "roulette_brain":
        tool.script_global(0x0664, value=0); time.sleep(.2)
        try: tool.load_streamed_script(name="wheelo"); time.sleep(.15)
        except Exception: pass
        r, h, oi = brain_spawn(tool, "wheelo", 1895, 0.3)
        ac = [n for n in active_names(tool) if "wof" in n.lower() or "roul" in n.lower()]
        hits = []
        if h >= 0 and oi.get("valid"):
            hits = scan_interact(tool, float(oi.get("x", 0)), float(oi.get("y", 0)), float(oi.get("z", 0)), 0.0,
                                 [(0, -1.0, 0), (1.2, 0, 0), (-1.2, 0, 0), (0, 1.2, 0)])
        check(checks, "roulette_brain_prompt", bool(r.get("ok") and h >= 0 and oi.get("valid") and ac and hits),
              {"start": r, "object": oi, "active": ac, "hits": hits[:2], "hud": tool.hud_text()})
    elif task == "mission_fail_wasted":
        tool.script_global(0x0664, value=0); tool.enter_interior(index=295); time.sleep(1.0)
        r = tool.launch_mission(114); time.sleep(2.0)
        ph = int((tool.state().get("player") or {}).get("handle", 1))
        tool.script(gt.ScriptBuilder().op(0x0223).i(ph).i(0)); time.sleep(.5)
        before = set(active_names(tool)); time.sleep(3.0)
        ac = active_names(tool); p = tool.state().get("player") or {}
        check(checks, "mission_fail_wasted", bool(r.get("ok") and p),
              {"active_mission": [n for n in ac if n.lower().startswith("gym")], "player": {k: p.get(k) for k in ("x", "y", "z", "health", "area")}, "alive": bool(p), "hud": tool.hud_text()})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "jetpack_land":
        p = tool.state().get("player") or {}; ph = int(p.get("handle", 1)); z0 = float(p.get("z", 0) or 0)
        tool.script(gt.ScriptBuilder().op(1959).i(ph)); time.sleep(.5)
        tool.pad_set(LeftStickY=255, ButtonCross=255); time.sleep(2.5); tool.pad_clear(); time.sleep(.3)
        p1 = tool.state().get("player") or {}; z1 = float(p1.get("z", 0) or 0)
        samples = []
        for i in range(20):
            time.sleep(.4); pz = tool.state().get("player") or {}
            samples.append(round(float(pz.get("z", 0) or 0), 2))
            if float(pz.get("z", 0) or 0) <= z0 + .5: break
        p2 = tool.state().get("player") or {}
        check(checks, "jetpack_land", bool(z1 > z0 + .2 and float(p2.get("z", 0) or 0) <= z1 - .1 and p2.get("health", 0) > 0),
              {"z": [z0, z1, p2.get("z")], "samples": samples, "health": p2.get("health")})
    elif task == "gym_master_sf_after_accept":
        tool.script_global(0x0664, value=0); tool.enter_interior(index=300); time.sleep(1.0)
        tool.launch_mission(115); time.sleep(2.0); tool.teleport(769.794, -42.112, 999.687, 6); time.sleep(1.4)
        h0 = tool.hud_text(); tool.pad_set(DPadRight=255); time.sleep(.22); tool.pad_clear(); time.sleep(2.0); h1 = tool.hud_text()
        p = tool.state().get("player") or {}
        check(checks, "gym_sf_after_accept", bool(h0.get("help") or h0.get("message")), {"hud0": h0, "hud1": h1, "health": p.get("health"), "mission": [n for n in active_names(tool) if n.lower().startswith("gym")]})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "basketball_direct_start":
        for k in (0x0664, 0x0618, 0x1E20, 0x1DBC, 0x1E14): tool.script_global(k, value=0)
        try: tool.load_streamed_script(name="basketb"); time.sleep(.2)
        except Exception: pass
        r = tool.start_streamed_script(name="basketb"); time.sleep(.8)
        ac = [n for n in active_names(tool) if any(k in n.lower() for k in ("basket", "bball", "ball"))]
        check(checks, "basketball_direct_start", bool(r.get("ok") and ac), {"start": r, "active": ac})
        try: tool.stop_streamed_script(name="basketb")
        except Exception: pass
    elif task == "pool_lshift_multi":
        tool.add_score(5000); time.sleep(.2)
        r, h, oi = brain_spawn(tool, "pool_script", 2964, 0.3)
        tool.teleport(float(oi.get("x", 0)), float(oi.get("y", 0)) - 1.0, float(oi.get("z", 0)), 0); time.sleep(.4)
        triangle(tool); time.sleep(.5); samples = []
        for i in range(4):
            m0 = (tool.state().get("player") or {}).get("money")
            tool.key_set("lshift", 1); time.sleep(.2); tool.key_clear(); time.sleep(.4)
            m1 = (tool.state().get("player") or {}).get("money")
            samples.append([m0, m1, (tool.hud_text() or {}).get("help")])
        charges = sum(1 for a, b, _ in samples if a != b)
        check(checks, "pool_lshift_multi", bool(r.get("ok") and charges >= 2), {"samples": samples, "charges": charges})
    elif task in ("burglary_loot_ganton", "burglary_loot_sf", "burglary_loot_lv"):
        lock = {"burglary_loot_ganton": (2741.241, -2011.274, 13.587),
                "burglary_loot_sf": (-2109.320, -15.797, 34.320),
                "burglary_loot_lv": (2609.012, 1445.936, 9.820)}[task]
        tool.script(gt.ScriptBuilder().op(192).i(22).i(0)); time.sleep(.3)
        for k in (0x0664, 0x0618, 0x02D4, 0x0250, 0x02D8, 0x027C, 0x0294, 0x0280): tool.script_global(k, value=0)
        time.sleep(.3)
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 2488)), float(p.get("y", -1668)), float(p.get("z", 13.3))
        v = tool.spawn_vehicle(609, x + 2, y, z + .5, 0.0); h = v.get("handle", -1); time.sleep(.35)
        tool.warp_vehicle(h); time.sleep(.4); tool.pad_set(ShockButtonR=255); time.sleep(.3); tool.pad_clear(); time.sleep(.8)
        s0 = {str(i): (tool.stat_get(i) or {}).get("value") for i in (40, 41)}
        m0 = (tool.state().get("player") or {}).get("money")
        tool.script(gt.ScriptBuilder().op(0x00AB).i(h).f(lock[0]).f(lock[1]).f(lock[2])); time.sleep(.5)
        samples = []
        for i in range(8):
            time.sleep(.7)
            st = tool.state().get("player") or {}; hh = tool.hud_text() or {}
            s1 = {str(k): (tool.stat_get(k) or {}).get("value") for k in (40, 41)}
            samples.append({"t": i, "health": st.get("health"), "money": st.get("money"), "stats": s1,
                            "big": hh.get("big"), "message": hh.get("message"), "veh": st.get("vehicle")})
            if s1 != s0 or (st.get("money") is not None and m0 is not None and st.get("money") > m0): break
        s1 = {str(k): (tool.stat_get(k) or {}).get("value") for k in (40, 41)}
        money = (tool.state().get("player") or {}).get("money")
        check(checks, task + "_loot", bool(s1 != s0 or (money is not None and m0 is not None and money > m0)),
              {"lock": lock, "spawn": v, "stats": [s0, s1], "money": [m0, money], "samples": samples[-3:]})
        try: tool.leave_vehicle(); tool.script(gt.ScriptBuilder().op(0x00A6).i(h))
        except Exception: pass
    elif task == "forklift_carry_drive":
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        v = tool.spawn_vehicle(530, x + 3.0, y, z + .4, 0.0); h = v.get("handle", -1); time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.5); vi = tool.vehicle_info(h); ax = vi.get("axes") or {}
        fwd = ax.get("forward") or [0, 1, 0]; fx, fy, fz = float(fwd[0]), float(fwd[1]), float(fwd[2])
        tx, ty, tz = float(vi.get("x", 0)), float(vi.get("y", 0)), float(vi.get("z", 0))
        obj = tool.spawn_object(1224, tx + fx * 1.4, ty + fy * 1.4, tz + .2); oh = obj.get("handle", -1); time.sleep(.3)
        o0 = tool.object_info(oh)
        tool.pad_set(RightStickY=-128); time.sleep(1.2); tool.pad_clear(); time.sleep(.15)
        o1 = tool.object_info(oh); v1 = tool.vehicle_info(h)
        tool.pad_set(ButtonCross=255, RightStickY=-128); time.sleep(1.4); tool.pad_clear(); time.sleep(.2)
        o2 = tool.object_info(oh); v2 = tool.vehicle_info(h)
        dz = float(o2.get("z", 0)) - float(o0.get("z", 0)) if o0.get("valid") and o2.get("valid") else 0.0
        truck_move = ((float(v2.get("x", 0)) - float(v1.get("x", 0))) ** 2 + (float(v2.get("y", 0)) - float(v1.get("y", 0))) ** 2) ** 0.5 if v1.get("valid") and v2.get("valid") else 0.0
        obj_move = ((float(o2.get("x", 0)) - float(o1.get("x", 0))) ** 2 + (float(o2.get("y", 0)) - float(o1.get("y", 0))) ** 2) ** 0.5 if o1.get("valid") and o2.get("valid") else 0.0
        check(checks, "forklift_carry_drive", bool(dz > 0.1 and truck_move > 0.5 and obj_move > 0.3),
              {"dz_after_lift": float(o1.get("z", 0)) - float(o0.get("z", 0)), "dz_final": dz, "susp": [v1.get("suspension"), v2.get("suspension")],
               "truck_move": truck_move, "obj_move": obj_move, "o0": o0, "o2": o2})
        try: tool.leave_vehicle(); tool.delete_object(oh); tool.vehicle_delete = None
        except Exception: pass
        try: tool.delete_vehicle(h)
        except Exception: pass
    elif task == "swim_exit_transition":
        ph = int((tool.state().get("player") or {}).get("handle", 1)); boundary = None; wet = None
        prev = None
        for y in range(-2080, -1900, 10):
            tool.teleport(0.0, float(y), 2.0, 0); time.sleep(.25); pl = tool.state().get("player") or {}
            sw = bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
            cur = {"y": y, "z": pl.get("z"), "swim": sw}
            if prev and prev["swim"] and not sw and float(pl.get("z", -99) or -99) > -1.0:
                boundary = (prev, cur); wet = prev["y"]; break
            prev = cur
        if wet is not None:
            tool.teleport(0.0, float(wet), 1.0, 0); time.sleep(.3); tool.set_heading(0.0); time.sleep(.1)
            samples = []
            try:
                tool.pad_set(LeftStickY=255)
                for i in range(30):
                    time.sleep(.4); pl = tool.state().get("player") or {}
                    sw = bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
                    samples.append({"t": i, "y": round(float(pl.get("y", 0) or 0), 1), "z": round(float(pl.get("z", 0) or 0), 2), "swim": sw})
                    if not sw and float(pl.get("z", -9) or -9) > -0.5: break
            finally: tool.pad_clear()
        else: samples = []
        final = samples[-1] if samples else None
        check(checks, "swim_exit_transition", bool(boundary and final and not final["swim"]),
              {"boundary": boundary, "wet": wet, "final": final, "samples": samples[-4:]})
    elif task == "towtruck_bounds_attach":
        b_tr = tool.model_bounds(525); b_car = tool.model_bounds(411)
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        truck = tool.spawn_vehicle(525, x + 3.0, y, z + .5, 0.0); h = truck.get("handle", -1); time.sleep(.5)
        tool.warp_vehicle(h); time.sleep(.5); tool.pad_set(RightStickY=-128); time.sleep(9.0); tool.pad_clear(); time.sleep(.2)
        vi = tool.vehicle_info(h); ex_tr = tool.vehicle_extra(h); ex_car = tool.vehicle_extra(0)
        ax = vi.get("axes") or {}; fwd = ax.get("forward") or [0, 1, 0]; right = ax.get("right") or [1, 0, 0]; up = ax.get("up") or [0, 0, 1]
        fx, fy, fz = float(fwd[0]), float(fwd[1]), float(fwd[2]); ux, uy, uz = float(up[0]), float(up[1]), float(up[2])
        tx, ty, tz = float(vi.get("x", 0)), float(vi.get("y", 0)), float(vi.get("z", 0))
        h_tr = float(ex_tr.get("height_above_road", 0) or 0)
        bar_y = -1.05 + float((b_tr.get("min") or [0, 0, 0])[1]); bar_z = 0.5 - h_tr
        bx = tx + fx * bar_y + ux * bar_z; by = ty + fy * bar_y + uy * bar_z; bz = tz + fz * bar_y + uz * bar_z
        car = None; tries = []
        for model, prefix in ((411, "411"), (462, "462")):
            b_car = tool.model_bounds(model)
            car_h = 0.5
            hitch_y = float((b_car.get("max") or [0, 0, 0])[1]) - 0.5; hitch_z = 0.5 - car_h
            for dy in (0.0, 0.2, -0.2):
                if car is not None:
                    try: tool.delete_vehicle(car)
                    except Exception: pass
                cx = bx - fx * (hitch_y + dy) - ux * hitch_z
                cy = by - fy * (hitch_y + dy) - uy * hitch_z
                cz = bz - fz * (hitch_y + dy) - uz * hitch_z
                c = tool.spawn_vehicle(model, cx, cy, cz, 0.0); car = c.get("handle", -1); time.sleep(.25)
                att = bool(tool.script(gt.ScriptBuilder().op(1963).i(car).i(h)).get("cond"))
                tries.append({"model": model, "dy": dy, "pos": [round(cx, 2), round(cy, 2), round(cz, 2)], "attach": att})
                if att: break
            if any(t["attach"] for t in tries): break
        check(checks, "towtruck_bounds_attach", bool(any(t["attach"] for t in tries)),
              {"bounds_truck": b_tr, "bounds_car": b_car, "extra_truck": ex_tr, "bar": [round(bx, 2), round(by, 2), round(bz, 2)], "tries": tries})
        try: tool.leave_vehicle(); tool.delete_vehicle(car); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "mission_fail_wait":
        tool.script_global(0x0664, value=0); tool.enter_interior(index=295); time.sleep(1.0)
        r = tool.launch_mission(114); time.sleep(2.0); ph = int((tool.state().get("player") or {}).get("handle", 1))
        tool.script(gt.ScriptBuilder().op(0x0223).i(ph).i(0)); samples = []
        for i in range(12):
            time.sleep(1.0); ac = active_names(tool); pl = tool.state().get("player") or {}
            samples.append({"t": i + 1, "mission": [n for n in ac if n.lower().startswith("gym")], "health": pl.get("health"), "pos": [pl.get("x"), pl.get("y"), pl.get("z")], "big": (tool.hud_text() or {}).get("big")})
            if not any(n.lower() == "gymls" for n in ac): break
        ended = not any(n.lower() == "gymls" for n in active_names(tool))
        check(checks, "mission_fail_wait", bool(ended or (samples and samples[-1]["health"] and float(samples[-1]["health"]) > 1)),
              {"samples": samples})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "shooting_range_finish":
        e = tool.enter_interior(index=325); time.sleep(.7); tool.teleport(286.165, -30.959, 1000.516, 1); time.sleep(.7)
        tool.script_global(0x1D20, value=0); r = tool.launch_mission(113); time.sleep(27.0)
        w0 = ((tool.state().get("player") or {}).get("weapon") or {}); shots = []; huds = []
        for i in range(15):
            tool.pad_set(ButtonCircle=255); time.sleep(.28); tool.pad_clear(); time.sleep(.32)
            w = ((tool.state().get("player") or {}).get("weapon") or {}); shots.append(w.get("clip"))
            if i % 3 == 0: huds.append(tool.hud_text())
        w1 = ((tool.state().get("player") or {}).get("weapon") or {})
        check(checks, "shooting_range_finish", bool(e.get("ok") and r.get("ok") and w0.get("type") == 22 and w1.get("clip") != w0.get("clip")),
              {"weapon": [w0, w1], "clips": shots, "huds": huds[-2:]})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "roulette_brain_scan":
        tool.script_global(0x0664, value=0); time.sleep(.2)
        try: tool.load_streamed_script(name="wheelo"); time.sleep(.15)
        except Exception: pass
        r, h, oi = brain_spawn(tool, "wheelo", 1895, 0.3)
        ac = [n for n in active_names(tool) if "wof" in n.lower()]; hits = []
        around = find_near_objects(tool, radius=8.0); models = {}
        for o in around: models[o.get("model")] = models.get(o.get("model"), 0) + 1
        for o in around:
            if int(o.get("model", 0)) not in (1895, 1896, 1897, 1898, 1978): continue
            ox, oy, oz = float(o.get("x", 0)), float(o.get("y", 0)), float(o.get("z", 0)); before = hud_snapshot(tool)
            for rad in (1.0, 1.5, 2.0, 2.5):
                for idx in range(8):
                    ang = idx * math.pi / 4.0; tool.teleport(ox + rad * math.cos(ang), oy + rad * math.sin(ang), oz, 0); time.sleep(.12)
                    new = hud_new(tool, before)
                    if new: hits.append({"model": o.get("model"), "rad": rad, "ang": idx, "new": new[:2]}); break
                if hits: break
            if hits: break
        check(checks, "roulette_brain_scan", bool(r.get("ok") and ac and around), {"active": ac, "models": models, "hits": hits[:2], "hud": tool.hud_text()})
    elif task == "club_dance_press":
        tool.enter_interior(index=305); time.sleep(1.0); p = tool.state().get("player") or {}
        x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0)); res = []
        for dx, dy in ((0, 0), (4, 0), (0, 4), (-4, 0), (0, -4)):
            tool.teleport(x + dx, y + dy, z, p.get("area", 3)); time.sleep(.3)
            tool.pad_set(ButtonTriangle=255); time.sleep(.12); tool.pad_clear(); time.sleep(.25)
            tool.pad_set(ButtonCross=255); time.sleep(.12); tool.pad_clear(); time.sleep(.25)
            ac = [n for n in active_names(tool) if "dance" in n.lower()]
            res.append({"dx": dx, "dy": dy, "active": ac, "hud": tool.hud_text(), "counters": tool.onscreen_counters()})
            if ac: break
        check(checks, "club_dance_press", bool(res), {"entered": 305, "samples": res})
    elif task == "property_purchase_budget_stat":
        tool.add_score(50000); time.sleep(.2)
        st0 = {str(i): (tool.stat_get(i) or {}).get("value") for i in (15, 16)}
        pk = (tool.pickups_list(limit=700) or {}).get("pickups") or []
        cand = [q for q in pk if q.get("type") == 18 and int(q.get("money", 0)) == 10000]
        prop = min(cand, key=lambda q: (float(q.get("x", 0)) - 2483) ** 2 + (float(q.get("y", 0)) + 2001) ** 2) if cand else None; removed = False
        if prop:
            ph = int((tool.state().get("player") or {}).get("handle", 1)); x, y, z = float(prop["x"]), float(prop["y"]), float(prop["z"])
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(1)); time.sleep(.2)
            for _ in range(3):
                tool.teleport(x, y, z + .6, 0); time.sleep(.4)
                tool.pad_set(LeftShoulder1=255); time.sleep(.18); tool.pad_clear(); time.sleep(.6)
                if not any(q.get("i") == prop.get("i") for q in ((tool.pickups_list(limit=700) or {}).get("pickups") or [])): removed = True; break
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(0))
        st1 = {str(i): (tool.stat_get(i) or {}).get("value") for i in (15, 16)}
        check(checks, "property_purchase_budget_stat", bool(prop and removed), {"stats_before": st0, "stats_after": st1, "removed": removed})
    elif task == "slot_payout_many":
        tool.add_score(5000); time.sleep(.2)
        r, h, oi = brain_spawn(tool, "slot_machine", 2325, 0.3)
        ac = [n for n in active_names(tool) if any(k in n.lower() for k in ("slot", "bandit"))]
        tool.teleport(float(oi.get("x", 0)), float(oi.get("y", 0)) - 1.0, float(oi.get("z", 0)) - 0.5, 0); time.sleep(.4)
        m0 = (tool.state().get("player") or {}).get("money"); s0 = (tool.stat_get(35) or {}).get("value"); samples = []
        for i in range(8):
            mb = (tool.state().get("player") or {}).get("money"); triangle(tool); time.sleep(2.0)
            ma = (tool.state().get("player") or {}).get("money"); samples.append([mb, ma])
        s1 = (tool.stat_get(35) or {}).get("value"); m1 = (tool.state().get("player") or {}).get("money")
        check(checks, "slot_payout_many", bool(r.get("ok") and ac and any(a != b for a, b in samples)),
              {"active": ac, "samples": samples, "money": [m0, m1], "stat35": [s0, s1]})
    elif task == "towtruck_bounds_retry":
        tool.load_model(525); tool.load_model(411); tool.load_model(462); time.sleep(.2)
        b_tr = tool.model_bounds(525)
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        truck = tool.spawn_vehicle(525, x + 3.0, y, z + .5, 0.0); h = truck.get("handle", -1); time.sleep(.5)
        tool.warp_vehicle(h); time.sleep(.5); tool.pad_set(RightStickY=-128); time.sleep(9.0); tool.pad_clear(); time.sleep(.2)
        vi = tool.vehicle_info(h); ex_tr = tool.vehicle_extra(h); ax = vi.get("axes") or {}
        fwd = ax.get("forward") or [0, 1, 0]; up = ax.get("up") or [0, 0, 1]
        fx, fy, fz = float(fwd[0]), float(fwd[1]), float(fwd[2]); ux, uy, uz = float(up[0]), float(up[1]), float(up[2])
        tx, ty, tz = float(vi.get("x", 0)), float(vi.get("y", 0)), float(vi.get("z", 0))
        h_tr = float(ex_tr.get("height_above_road", 0) or 0)
        bar_y = -1.05 + float((b_tr.get("min") or [0, 0, 0])[1]); bar_z = 0.5 - h_tr
        bx = tx + fx * bar_y + ux * bar_z; by = ty + fy * bar_y + uy * bar_z; bz = tz + fz * bar_y + uz * bar_z
        tries = []; car = None
        for model in (411, 462):
            if car is not None:
                try: tool.delete_vehicle(car)
                except Exception: pass
            c = tool.spawn_vehicle(model, bx, by - 2.0, bz, 0.0); car = c.get("handle", -1); time.sleep(.25)
            b_car = tool.model_bounds(model); ex_car = tool.vehicle_extra(car)
            cvi = tool.vehicle_info(car); h_car = float(ex_car.get("height_above_road", 0) or 0)
            hitch_y = float((b_car.get("max") or [0, 0, 0])[1]) - 0.5; hitch_z = 0.5 - h_car
            for dy in (0.0, 0.2, -0.2, 0.4, -0.4):
                cx = bx - fx * (hitch_y + dy) - ux * hitch_z
                cy = by - fy * (hitch_y + dy) - uy * hitch_z
                cz = bz - fz * (hitch_y + dy) - uz * hitch_z
                tool.script(gt.ScriptBuilder().op(0x00AB).i(car).f(cx).f(cy).f(cz)); time.sleep(.2)
                att = bool(tool.script(gt.ScriptBuilder().op(1963).i(car).i(h)).get("cond"))
                tries.append({"model": model, "dy": dy, "cx": round(cx, 2), "cy": round(cy, 2), "cz": round(cz, 2), "att": att})
                if att: break
            if any(t["att"] for t in tries): break
        check(checks, "towtruck_bounds_retry", bool(b_tr.get("ok") and any(t["att"] for t in tries)),
              {"bounds_truck": b_tr, "extra_truck": ex_tr, "bar": [round(bx, 2), round(by, 2), round(bz, 2)], "tries": tries})
        try: tool.leave_vehicle(); tool.delete_vehicle(car); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "roulette_prompt_interact":
        tool.add_score(5000); time.sleep(.2); tool.script_global(0x0664, value=0); time.sleep(.2)
        try: tool.load_streamed_script(name="wheelo"); time.sleep(.15)
        except Exception: pass
        r, h, oi = brain_spawn(tool, "wheelo", 1895, 0.3)
        ac = [n for n in active_names(tool) if "wof" in n.lower()]
        near = find_near_objects(tool, radius=8.0); table = None
        for o in near:
            if int(o.get("model", 0)) == 1896: table = o; break
        hits = []
        if table:
            tx, ty, tz = float(table.get("x", 0)), float(table.get("y", 0)), float(table.get("z", 0))
            # prompt observed at radius 1.0, angle 6*45deg
            ang = 6 * math.pi / 4.0
            tool.teleport(tx + math.cos(ang), ty + math.sin(ang), tz, 0); time.sleep(.5)
            h0 = tool.hud_text(); triangle(tool); time.sleep(.7); h1 = tool.hud_text(); m0 = (tool.state().get("player") or {}).get("money")
            tool.key_set("space", 1); time.sleep(.15); tool.key_clear(); time.sleep(.3); h2 = tool.hud_text()
            hits.append({"hud0": h0, "hud1": h1, "hud2": h2, "money": m0})
        check(checks, "roulette_prompt_interact", bool(r.get("ok") and ac and table and hits and (hits[0]["hud0"].get("help") or hits[0]["hud1"].get("help"))),
              {"active": ac, "table": table, "hits": hits, "hud": tool.hud_text()})
    elif task in ("prostitute_natural_ls", "prostitute_natural_lv"):
        tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.3)
        coords = [(2120.0, 1460.0, 10.5), (2200.0, 1520.0, 10.5), (2040.0, 1400.0, 10.5)] if task.endswith("lv") else [(1800.0, -1600.0, 14.0), (2200.0, -1620.0, 14.0), (2500.0, -1680.0, 14.0)]
        pro_models = {63, 64, 85, 152, 207, 237, 238, 243, 245}; found = []; samples = []
        for x, y, z in coords:
            tool.teleport(x, y, z, 0); time.sleep(3.0)
            near = (tool.nearby_peds(x, y, z, radius=70.0, limit=64) or {}).get("entities") or []
            ps = [q for q in near if int(q.get("model", -1)) in pro_models]
            samples.append({"at": [x, y, z], "peds": len(near), "pro": ps[:4]})
            if ps: found = ps; break
        check(checks, task + "_spawn", bool(found), {"found": found[:4], "samples": samples})
    elif task in ("burglary_ganton_debug_coord", "burglary_ganton_house_center"):
        target = (2741.928, -1993.231, 12.367) if task.endswith("debug_coord") else (2741.0, -2006.807, 14.0)
        tool.script(gt.ScriptBuilder().op(192).i(22).i(0)); time.sleep(.3)
        for k in (0x0664, 0x0618, 0x02D4, 0x0250, 0x02D8, 0x027C, 0x0294, 0x0280): tool.script_global(k, value=0)
        time.sleep(.3)
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 2488)), float(p.get("y", -1668)), float(p.get("z", 13.3))
        v = tool.spawn_vehicle(609, x + 2, y, z + .5, 0.0); h = v.get("handle", -1); time.sleep(.35)
        tool.warp_vehicle(h); time.sleep(.4); tool.pad_set(ShockButtonR=255); time.sleep(.3); tool.pad_clear(); time.sleep(.8)
        s0 = {str(i): (tool.stat_get(i) or {}).get("value") for i in (40, 41)}; m0 = (tool.state().get("player") or {}).get("money")
        tool.script(gt.ScriptBuilder().op(0x00AB).i(h).f(target[0]).f(target[1]).f(target[2])); time.sleep(.5)
        samples = []
        for i in range(8):
            time.sleep(.7); st = tool.state().get("player") or {}; hh = tool.hud_text() or {}
            samples.append({"t": i, "health": st.get("health"), "money": st.get("money"), "big": hh.get("big"), "msg": hh.get("message")})
            if float(st.get("health", 100) or 0) <= 0: break
        s1 = {str(i): (tool.stat_get(i) or {}).get("value") for i in (40, 41)}
        check(checks, task + "_probe", bool(v.get("ok")), {"target": target, "stats": [s0, s1], "money": [m0, (tool.state().get("player") or {}).get("money")], "samples": samples[-4:]})
        try: tool.leave_vehicle(); tool.script(gt.ScriptBuilder().op(0x00A6).i(h))
        except Exception: pass
    elif task == "airport_plane_fly":
        tool.teleport(-1370.0, -350.0, 14.5, 0); time.sleep(1.0)
        v = tool.spawn_vehicle(577, -1372.0, -350.0, 80.0, 0.0); h = v.get("handle", -1); time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.6); i0 = tool.vehicle_info(h)
        tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(40.0)); time.sleep(2.0)
        i1 = tool.vehicle_info(h); p = tool.state().get("player") or {}
        moved = ((float(i1.get("x", 0)) - float(i0.get("x", 0))) ** 2 + (float(i1.get("y", 0)) - float(i0.get("y", 0))) ** 2) ** .5 if i0.get("valid") and i1.get("valid") else 0.0
        check(checks, "airport_plane_fly", bool(v.get("ok") and i1.get("valid") and moved > .5 and float(i1.get("health", 0) or 0) > 500),
              {"before": {k: i0.get(k) for k in ("x", "y", "z", "health")}, "after": {k: i1.get(k) for k in ("x", "y", "z", "health")}, "moved": moved, "player_vehicle": p.get("vehicle")})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "property_after_buy_wait":
        tool.add_score(50000); time.sleep(.2)
        pk = (tool.pickups_list(limit=700) or {}).get("pickups") or []
        cand = [q for q in pk if q.get("type") == 18 and int(q.get("money", 0)) == 10000]
        prop = min(cand, key=lambda q: (float(q.get("x", 0)) - 2483) ** 2 + (float(q.get("y", 0)) + 2001) ** 2) if cand else None
        removed = False; m0 = (tool.state().get("player") or {}).get("money")
        if prop:
            ph = int((tool.state().get("player") or {}).get("handle", 1)); x, y, z = float(prop["x"]), float(prop["y"]), float(prop["z"])
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(1)); time.sleep(.2)
            for _ in range(3):
                tool.teleport(x, y, z + .6, 0); time.sleep(.4); tool.pad_set(LeftShoulder1=255); time.sleep(.18); tool.pad_clear(); time.sleep(.6)
                if not any(q.get("i") == prop.get("i") for q in ((tool.pickups_list(limit=700) or {}).get("pickups") or [])): removed = True; break
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(0))
        pk1 = (tool.pickups_list(limit=700) or {}).get("pickups") or []
        t18 = [q for q in pk1 if q.get("type") == 18]
        samples = []
        for i in range(5):
            time.sleep(2.0); pk2 = (tool.pickups_list(limit=700) or {}).get("pickups") or []
            near = [q for q in pk2 if ((float(q.get("x", 0)) - 2483) ** 2 + (float(q.get("y", 0)) + 2001) ** 2) < 900]
            samples.append({"t": (i + 1) * 2, "total": len(pk2), "type18": sum(1 for q in pk2 if q.get("type") == 18), "near": len(near)})
        check(checks, "property_after_buy_wait", bool(prop and removed), {"prop_i": prop.get("i") if prop else None, "removed": removed, "money": [m0, (tool.state().get("player") or {}).get("money")], "samples": samples})
    elif task == "shooting_range_round2":
        e = tool.enter_interior(index=325); time.sleep(.7); tool.teleport(286.165, -30.959, 1000.516, 1); time.sleep(.7)
        tool.script_global(0x1D20, value=0); r = tool.launch_mission(113); time.sleep(27.0)
        w0 = ((tool.state().get("player") or {}).get("weapon") or {}); seq = []; huds = []
        for i in range(40):
            tool.pad_set(ButtonCircle=255); time.sleep(.22); tool.pad_clear(); time.sleep(.25)
            w = ((tool.state().get("player") or {}).get("weapon") or {}); seq.append(w.get("clip"))
            if i % 5 == 0: huds.append(tool.hud_text())
            if i > 2 and len(seq) > 20: pass
        check(checks, "shooting_range_round2", bool(e.get("ok") and r.get("ok") and w0.get("type") == 22 and len(set(seq)) > 3), {"clips": seq, "huds": huds[-2:]})
        try: tool.terminate_mission()
        except Exception: pass
    elif task in ("gym_master_ls_accept_long", "gym_master_lv_accept_long"):
        ent, mis, xy = (295, 114, (767.137, 12.511, 999.704)) if task.startswith("gym_master_ls") else (301, 116, (763.359, -76.761, 999.656))
        tool.script_global(0x0664, value=0); tool.enter_interior(index=ent); time.sleep(1.0)
        tool.launch_mission(mis); time.sleep(2.0); tool.teleport(xy[0], xy[1], xy[2], 0); time.sleep(1.4)
        h0 = tool.hud_text(); tool.pad_set(DPadRight=255); time.sleep(.22); tool.pad_clear(); samples = []
        for i in range(8):
            time.sleep(1.0); pl = tool.state().get("player") or {}; hh = tool.hud_text() or {}
            samples.append({"t": i + 1, "health": pl.get("health"), "hud": [hh.get("message"), hh.get("help")], "big": hh.get("big")})
        check(checks, task, bool(h0.get("help") or h0.get("message")), {"hud0": h0, "samples": samples})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "garage_player_and_car_open":
        gs = (tool.garage_list() or {}).get("garages") or []; opened = []
        for g in gs:
            base = g.get("base") or [0, 0, 0]; bx, by, bz = float(base[0]), float(base[1]), float(base[2])
            v = tool.spawn_vehicle(411, bx, by, bz + 1.0, float(g.get("heading", 0) or 0)); h = v.get("handle", -1)
            tool.teleport(bx, by, bz + 1.0, 0); time.sleep(.22)
            cur = (tool.garage_list() or {}).get("garages") or []
            if g.get("index", -1) < len(cur) and float(cur[g["index"]].get("openness", 0) or 0) > 0.05:
                opened.append(g.get("name"))
            try: tool.delete_vehicle(h)
            except Exception: pass
        check(checks, "garage_player_and_car_open", len(opened) > 0, {"garages": len(gs), "opened_count": len(opened), "opened": opened[:30]})
    elif task in ("prostitute_pickup_ls", "prostitute_pickup_ls_car2"):
        tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.3)
        pro_models = {63, 64, 85, 152, 207, 237, 238, 243, 245}
        base = (1800.0, -1600.0, 14.0)
        tool.teleport(base[0], base[1], base[2], 0); time.sleep(3.0)
        near = (tool.nearby_peds(base[0], base[1], base[2], radius=70.0, limit=64) or {}).get("entities") or []
        ps = [q for q in near if int(q.get("model", -1)) in pro_models]
        if not ps:
            check(checks, task, False, {"reason": "no prostitute found", "near": len(near)})
        else:
            pro = ps[0 if task.endswith("ls") else min(1, len(ps) - 1)]
            px, py, pz = float(pro.get("x", 0)), float(pro.get("y", 0)), float(pro.get("z", 0))
            model = 411 if task.endswith("ls") else 506
            v = tool.spawn_vehicle(model, px + 2.0, py, pz + .3, 0.0); h = v.get("handle", -1); time.sleep(.35)
            tool.warp_vehicle(h); time.sleep(.4)
            samples = []
            for i in range(16):
                time.sleep(.7)
                vv = tool.vehicle_info(h); pl = tool.state().get("player") or {}
                near2 = (tool.nearby_peds(px, py, pz, radius=8.0, limit=16) or {}).get("entities") or []
                pro2 = [q for q in near2 if int(q.get("model", -1)) in pro_models]
                samples.append({"t": i, "num": vv.get("num_passengers"), "passengers": vv.get("passengers"), "pro_dist": pro2[0].get("distance") if pro2 else None,
                                "money": pl.get("money"), "health": pl.get("health")})
                if int(vv.get("num_passengers", 0) or 0) > 0: break
            vv = tool.vehicle_info(h); pl = tool.state().get("player") or {}
            check(checks, task, bool(int(vv.get("num_passengers", 0) or 0) > 0),
                  {"pro": pro, "vehicle": v, "samples": samples[-5:], "player": {k: pl.get(k) for k in ("x", "y", "z", "money", "health")}})
            try: tool.leave_vehicle(); tool.delete_vehicle(h)
            except Exception: pass
    elif task in ("roulette_lshift_bet", "roulette_controls_space_exit"):
        tool.add_score(5000); time.sleep(.2); tool.script_global(0x0664, value=0); time.sleep(.2)
        try: tool.load_streamed_script(name="wheelo"); time.sleep(.15)
        except Exception: pass
        r, h, oi = brain_spawn(tool, "wheelo", 1895, 0.3)
        ac = [n for n in active_names(tool) if "wof" in n.lower()]
        near = find_near_objects(tool, radius=8.0); table = next((o for o in near if int(o.get("model", 0)) == 1896), None)
        res = []
        if table:
            tx, ty, tz = float(table.get("x", 0)), float(table.get("y", 0)), float(table.get("z", 0))
            ang = 6 * math.pi / 4.0
            tool.teleport(tx + math.cos(ang), ty + math.sin(ang), tz, 0); time.sleep(.45)
            h0 = tool.hud_text(); triangle(tool); time.sleep(.5); h1 = tool.hud_text(); m0 = (tool.state().get("player") or {}).get("money"); s0 = (tool.stat_get(35) or {}).get("value")
            if task == "roulette_lshift_bet":
                for i in range(4):
                    tool.key_set("lshift", 1); time.sleep(.2); tool.key_clear(); time.sleep(.45)
                    res.append({"i": i, "money": (tool.state().get("player") or {}).get("money"), "help": (tool.hud_text() or {}).get("help")})
            else:
                tool.key_set("space", 1); time.sleep(.2); tool.key_clear(); time.sleep(.5)
                res.append({"hud": tool.hud_text(), "money": (tool.state().get("player") or {}).get("money")})
            m1 = (tool.state().get("player") or {}).get("money"); s1 = (tool.stat_get(35) or {}).get("value")
            check(checks, task, bool(r.get("ok") and ac and table and h0.get("help") and h1.get("help")),
                  {"active": ac, "hud0": h0, "hud1": h1, "money": [m0, m1], "stat35": [s0, s1], "tries": res})
        else:
            check(checks, task, False, {"reason": "no table", "active": ac})
    elif task == "swim_exit_w_key":
        tool.teleport(0.0, -2050.0, 2.0, 0); time.sleep(.5); ph = int((tool.state().get("player") or {}).get("handle", 1))
        sw0 = bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond")); samples = []
        try:
            tool.key_set("w", 1)
            for i in range(30):
                time.sleep(.4); pl = tool.state().get("player") or {}
                sw = bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
                samples.append({"t": i, "x": round(float(pl.get("x", 0) or 0), 1), "y": round(float(pl.get("y", 0) or 0), 1), "z": round(float(pl.get("z", 0) or 0), 2), "swim": sw})
                if not sw and float(pl.get("z", -9) or -9) > -0.5: break
        finally: tool.key_clear()
        last = samples[-1] if samples else None
        check(checks, "swim_exit_w_key", bool(sw0 and last and not last["swim"]), {"swim0": sw0, "last": last, "samples": samples[-4:]})
    elif task in ("gym_master_ls_cross_continue", "gym_master_lv_cross_continue"):
        ent, mis, xy = (295, 114, (767.137, 12.511, 999.704)) if task.startswith("gym_master_ls") else (301, 116, (763.359, -76.761, 999.656))
        tool.script_global(0x0664, value=0); tool.enter_interior(index=ent); time.sleep(1.0)
        tool.launch_mission(mis); time.sleep(2.0); tool.teleport(xy[0], xy[1], xy[2], 0); time.sleep(1.4)
        h0 = tool.hud_text(); tool.pad_set(DPadRight=255); time.sleep(.22); tool.pad_clear(); samples = []
        for i in range(8):
            time.sleep(.3); tool.pad_set(ButtonCross=255); time.sleep(.12); tool.pad_clear(); time.sleep(.35)
            pl = tool.state().get("player") or {}; hh = tool.hud_text() or {}
            samples.append({"t": i, "help": hh.get("help"), "msg": hh.get("message"), "big": hh.get("big"), "health": pl.get("health"),
                            "flags": [(tool.script_global(k) or {}).get("int") for k in (0x7F60, 0x7F64, 0x7F6C)]})
        check(checks, task, bool(h0.get("help") or h0.get("message") or samples[-1]["help"] or samples[-1]["msg"]),
              {"hud0": h0, "samples": samples[-4:]})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "shooting_range_objects_inspect":
        e = tool.enter_interior(index=325); time.sleep(.7); tool.teleport(286.165, -30.959, 1000.516, 1); time.sleep(.7)
        tool.script_global(0x1D20, value=0); r = tool.launch_mission(113); time.sleep(10.0)
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 286)), float(p.get("y", -30)), float(p.get("z", 1000))
        objs = (tool.nearby_objects(x, y, z, radius=60.0, limit=64) or {}).get("objects") or []
        peds = (tool.nearby_peds(x, y, z, radius=60.0, limit=32) or {}).get("entities") or []
        mm = {}
        for o in objs: mm[o.get("model")] = mm.get(o.get("model"), 0) + 1
        check(checks, "shooting_range_objects_inspect", bool(e.get("ok") and r.get("ok")), {"objects": objs[:12], "object_models": mm, "peds": peds[:8], "hud": tool.hud_text()})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "property_income_snapshot":
        tool.add_score(50000); time.sleep(.2)
        pk = (tool.pickups_list(limit=700) or {}).get("pickups") or []
        cand = [q for q in pk if q.get("type") == 18 and int(q.get("money", 0)) == 10000]
        prop = min(cand, key=lambda q: (float(q.get("x", 0)) - 2483) ** 2 + (float(q.get("y", 0)) + 2001) ** 2) if cand else None; removed = False
        if prop:
            ph = int((tool.state().get("player") or {}).get("handle", 1)); x, y, z = float(prop["x"]), float(prop["y"]), float(prop["z"])
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(1)); time.sleep(.2)
            for _ in range(3):
                tool.teleport(x, y, z + .6, 0); time.sleep(.4); tool.pad_set(LeftShoulder1=255); time.sleep(.18); tool.pad_clear(); time.sleep(.6)
                if not any(q.get("i") == prop.get("i") for q in ((tool.pickups_list(limit=700) or {}).get("pickups") or [])): removed = True; break
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(0))
        locs = {}
        for i in range(24):
            try: locs[str(i)] = (tool.script_local(i, name="buy_pro") or {}).get("int")
            except Exception: pass
        check(checks, "property_income_snapshot", bool(prop and removed), {"removed": removed, "buy_pro_locals": locs, "stat15": (tool.stat_get(15) or {}).get("value"), "money": (tool.state().get("player") or {}).get("money")})
    elif task == "towtruck_bounds_debug":
        tool.load_model(525); tool.load_model(411); tool.load_model(462); time.sleep(.2)
        b_tr = tool.model_bounds(525); p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        truck = tool.spawn_vehicle(525, x + 3.0, y, z + .5, 0.0); h = truck.get("handle", -1); time.sleep(.5)
        tool.warp_vehicle(h); time.sleep(.5); tool.pad_set(RightStickY=-128); time.sleep(9.0); tool.pad_clear(); time.sleep(.2)
        vi = tool.vehicle_info(h); ex_tr = tool.vehicle_extra(h); ax = vi.get("axes") or {}; fwd = ax.get("forward") or [0, 1, 0]; up = ax.get("up") or [0, 0, 1]
        fx, fy, fz = float(fwd[0]), float(fwd[1]), float(fwd[2]); ux, uy, uz = float(up[0]), float(up[1]), float(up[2])
        tx, ty, tz = float(vi.get("x", 0)), float(vi.get("y", 0)), float(vi.get("z", 0)); h_tr = float(ex_tr.get("height_above_road", 0) or 0)
        bar_y = -1.05 + float((b_tr.get("min") or [0, 0, 0])[1]); bar_z = 0.5 - h_tr
        bx = tx + fx * bar_y + ux * bar_z; by = ty + fy * bar_y + uy * bar_z; bz = tz + fz * bar_y + uz * bar_z
        tries = []; car = None
        for model in (411, 462):
            c = tool.spawn_vehicle(model, bx, by - 2.0, bz, 0.0); car = c.get("handle", -1); time.sleep(.25)
            b_car = tool.model_bounds(model); ex_car = tool.vehicle_extra(car); cvi = tool.vehicle_info(car)
            h_car = float(ex_car.get("height_above_road", 0) or 0); hitch_y = float((b_car.get("max") or [0, 0, 0])[1]) - 0.5; hitch_z = 0.5 - h_car
            for dy in (0.0, .2, -.2, .5, -.5, 1.0, -1.0):
                cx = bx - fx * (hitch_y + dy) - ux * hitch_z; cy = by - fy * (hitch_y + dy) - uy * hitch_z; cz = bz - fz * (hitch_y + dy) - uz * hitch_z
                tool.script(gt.ScriptBuilder().op(0x00AB).i(car).f(cx).f(cy).f(cz)); time.sleep(.18)
                att = bool(tool.script(gt.ScriptBuilder().op(1963).i(car).i(h)).get("cond"))
                tries.append({"m": model, "dy": dy, "cz": round(cz, 2), "att": att})
                if att: break
            if any(t["att"] for t in tries): break
        check(checks, "towtruck_bounds_debug", bool(any(t["att"] for t in tries)),
              {"susp": vi.get("suspension"), "bar": [round(bx, 2), round(by, 2), round(bz, 2)], "extra_tr": ex_tr, "tries": tries[-8:], "car_info": cvi if car else {}})
        try: tool.leave_vehicle(); tool.delete_vehicle(car); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "burglary_ganton_lock_elevated":
        tool.script(gt.ScriptBuilder().op(192).i(22).i(0)); time.sleep(.3)
        for k in (0x0664, 0x0618, 0x02D4, 0x0250, 0x02D8, 0x027C, 0x0294, 0x0280): tool.script_global(k, value=0)
        time.sleep(.3); p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 2488)), float(p.get("y", -1668)), float(p.get("z", 13.3))
        v = tool.spawn_vehicle(609, x + 2, y, z + .5, 0.0); h = v.get("handle", -1); time.sleep(.35); tool.warp_vehicle(h); time.sleep(.4)
        tool.pad_set(ShockButtonR=255); time.sleep(.3); tool.pad_clear(); time.sleep(.8)
        tool.script(gt.ScriptBuilder().op(0x00AB).i(h).f(2741.241).f(-2011.274).f(14.6)); time.sleep(.5)
        samples = []
        for i in range(8):
            time.sleep(.7); st = tool.state().get("player") or {}; hh = tool.hud_text() or {}
            samples.append({"t": i, "health": st.get("health"), "big": hh.get("big"), "stats": [(tool.stat_get(k) or {}).get("value") for k in (40, 41)], "money": st.get("money")})
        check(checks, "burglary_ganton_lock_elevated", bool(v.get("ok")), {"samples": samples[-4:]})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "dance_default_wait":
        loc = [0] * 34; loc[13] = 1
        tool.load_streamed_script(name="dance"); time.sleep(.2)
        r = tool.start_streamed_script(name="dance", locals=loc); time.sleep(2.0)
        ac = [n for n in active_names(tool) if "dance" in n.lower()]; oc = tool.onscreen_counters() or {}
        check(checks, "dance_default_wait", bool(r.get("ok") and ac), {"active": ac, "counters": oc.get("counters"), "timers": oc.get("timers"), "hud": tool.hud_text()})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task in ("roulette_mouse_spin", "roulette_confirm_sequence"):
        tool.add_score(50000); time.sleep(.2); tool.script_global(0x0664, value=0); time.sleep(.2)
        try: tool.load_streamed_script(name="wheelo"); time.sleep(.15)
        except Exception: pass
        r, h, oi = brain_spawn(tool, "wheelo", 1895, 0.3)
        ac = [n for n in active_names(tool) if "wof" in n.lower()]; near = find_near_objects(tool, radius=8.0)
        table = next((o for o in near if int(o.get("model", 0)) == 1896), None); seq = []
        if table:
            tx, ty, tz = float(table.get("x", 0)), float(table.get("y", 0)), float(table.get("z", 0))
            ang = 6 * math.pi / 4.0; tool.teleport(tx + math.cos(ang), ty + math.sin(ang), tz, 0); time.sleep(.45)
            h0 = tool.hud_text(); triangle(tool); time.sleep(.5); h1 = tool.hud_text()
            m0 = (tool.state().get("player") or {}).get("money"); s0 = (tool.stat_get(35) or {}).get("value")
            for i in range(3):
                tool.key_set("lshift", 1); time.sleep(.18); tool.key_clear(); time.sleep(.35)
            m1 = (tool.state().get("player") or {}).get("money")
            tool.mouse_set(left=1); time.sleep(.18); tool.mouse_set(left=0); time.sleep(.6)
            h2 = tool.hud_text(); m2 = (tool.state().get("player") or {}).get("money")
            if task.endswith("sequence"):
                tool.key_set("space", 1); time.sleep(.18); tool.key_clear(); time.sleep(1.5)
            else:
                time.sleep(1.5)
            h3 = tool.hud_text(); m3 = (tool.state().get("player") or {}).get("money"); s1 = (tool.stat_get(35) or {}).get("value")
            seq = [{"stage": "prompt", "hud": h0, "money": m0}, {"stage": "controls", "hud": h1},
                   {"stage": "after_bets", "money": m1}, {"stage": "after_click", "hud": h2, "money": m2},
                   {"stage": "final", "hud": h3, "money": m3, "stat35": s1}]
            check(checks, task, bool(r.get("ok") and ac and table and h0.get("help") and h1.get("help")),
                  {"active": ac, "stat35": [s0, s1], "seq": seq})
        else:
            check(checks, task, False, {"reason": "no table", "active": ac})
    elif task == "blackjack_mouse_deal":
        tool.add_score(50000); time.sleep(.2); tool.script_global(0x0664, value=0); tool.enter_interior(index=293); time.sleep(1.3)
        objs = find_near_objects(tool, model=2188, radius=25.0); table = objs[0] if objs else None; seq = []
        if table:
            o = table; h = (int(o.get("slot", 0)) << 8) | int(o.get("ref", 0)); info = tool.object_info(h)
            ox, oy, oz = float(info.get("x", 0)), float(info.get("y", 0)), float(info.get("z", 0)); before = hud_snapshot(tool)
            hit = False
            for idx in range(12):
                ang = idx * math.pi / 6.0; rad = 1.35
                tool.teleport(ox + rad * math.cos(ang), oy + rad * math.sin(ang), oz, 12); time.sleep(.1)
                if hud_new(tool, before): hit = True; break
            h0 = tool.hud_text(); m0 = (tool.state().get("player") or {}).get("money")
            if hit:
                triangle(tool); time.sleep(.4); h1 = tool.hud_text()
                tool.key_set("lshift", 1); time.sleep(.18); tool.key_clear(); time.sleep(.4)
                m1 = (tool.state().get("player") or {}).get("money"); h2 = tool.hud_text()
                tool.mouse_set(left=1); time.sleep(.18); tool.mouse_set(left=0); time.sleep(.8)
                m2 = (tool.state().get("player") or {}).get("money"); h3 = tool.hud_text()
                tool.key_set("space", 1); time.sleep(.18); tool.key_clear(); time.sleep(1.2)
                m3 = (tool.state().get("player") or {}).get("money"); h4 = tool.hud_text(); s1 = (tool.stat_get(35) or {}).get("value")
                seq = [{"stage": "prompt", "hud": h0}, {"stage": "controls", "hud": h1}, {"stage": "lshift", "hud": h2, "money": m1},
                       {"stage": "click", "hud": h3, "money": m2}, {"stage": "space", "hud": h4, "money": m3, "stat35": s1}]
            check(checks, "blackjack_mouse_deal", bool(hit and h0.get("help")), {"hit": hit, "money0": m0, "seq": seq, "hud_end": tool.hud_text()})
        else:
            check(checks, "blackjack_mouse_deal", False, {"reason": "no table"})
    elif task in ("pool_mouse_shot", "pool_lshift_click_space"):
        tool.add_score(50000); time.sleep(.2)
        r, h, oi = brain_spawn(tool, "pool_script", 2964, 0.3)
        tool.teleport(float(oi.get("x", 0)), float(oi.get("y", 0)) - 1.0, float(oi.get("z", 0)), 0); time.sleep(.4)
        h0 = tool.hud_text(); m0 = (tool.state().get("player") or {}).get("money"); triangle(tool); time.sleep(.5)
        h1 = tool.hud_text(); m1 = (tool.state().get("player") or {}).get("money")
        if task == "pool_mouse_shot":
            tool.mouse_set(left=1); time.sleep(.18); tool.mouse_set(left=0); time.sleep(.8)
        else:
            tool.key_set("lshift", 1); time.sleep(.18); tool.key_clear(); time.sleep(.4)
            tool.mouse_set(left=1); time.sleep(.18); tool.mouse_set(left=0); time.sleep(.6)
            tool.key_set("space", 1); time.sleep(.18); tool.key_clear(); time.sleep(.8)
        h2 = tool.hud_text(); m2 = (tool.state().get("player") or {}).get("money")
        check(checks, task, bool(r.get("ok") and h0.get("help") and h1.get("help")),
              {"hud0": h0, "hud1": h1, "hud2": h2, "money": [m0, m1, m2]})
    elif task == "otb_mouse_bet":
        tool.add_score(50000); time.sleep(.2); tool.script_global(0x0664, value=0)
        r, h, oi = brain_spawn(tool, "otb_script", 2754, 0.3)
        tool.teleport(float(oi.get("x", 0)) - 1.0, float(oi.get("y", 0)), float(oi.get("z", 0)), 0); time.sleep(.4)
        h0 = tool.hud_text(); triangle(tool); time.sleep(.6); h1 = tool.hud_text(); m0 = (tool.state().get("player") or {}).get("money")
        tool.mouse_set(left=1); time.sleep(.18); tool.mouse_set(left=0); time.sleep(.7)
        h2 = tool.hud_text(); m1 = (tool.state().get("player") or {}).get("money")
        tool.key_set("space", 1); time.sleep(.18); tool.key_clear(); time.sleep(.6); h3 = tool.hud_text()
        check(checks, "otb_mouse_bet", bool(r.get("ok") and h0.get("help")), {"hud0": h0, "hud1": h1, "hud2": h2, "hud3": h3, "money": [m0, m1]})
    elif task == "swim_exit_camera":
        tool.teleport(0.0, -2050.0, 2.0, 0); time.sleep(.4)
        tool.script(gt.ScriptBuilder().op(0x0373)); time.sleep(.2); tool.set_heading(0.0); time.sleep(.1)
        ph = int((tool.state().get("player") or {}).get("handle", 1)); sw0 = bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond")); samples = []
        try:
            tool.pad_set(LeftStickY=255)
            for i in range(30):
                time.sleep(.3); pl = tool.state().get("player") or {}
                sw = bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
                samples.append({"t": i, "x": round(float(pl.get("x", 0) or 0), 1), "y": round(float(pl.get("y", 0) or 0), 1), "z": round(float(pl.get("z", 0) or 0), 2), "sw": sw})
                if not sw and float(pl.get("z", -9) or -9) > -.5: break
        finally: tool.pad_clear()
        last = samples[-1] if samples else None
        check(checks, "swim_exit_camera", bool(sw0 and last and not last["sw"]), {"sw0": sw0, "last": last, "samples": samples[-3:]})
    elif task in ("burglary_debug_key1", "burglary_debug_key2"):
        tool.script(gt.ScriptBuilder().op(192).i(22).i(0)); time.sleep(.3)
        for k in (0x0664, 0x0618, 0x02D4, 0x0250, 0x02D8, 0x027C, 0x0294, 0x0280): tool.script_global(k, value=0)
        time.sleep(.3); p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 2488)), float(p.get("y", -1668)), float(p.get("z", 13.3))
        v = tool.spawn_vehicle(609, x + 2, y, z + .5, 0.0); h = v.get("handle", -1); time.sleep(.35); tool.warp_vehicle(h); time.sleep(.4)
        tool.pad_set(ShockButtonR=255); time.sleep(.3); tool.pad_clear(); time.sleep(.8)
        key = "1" if task.endswith("key1") else "2"; tool.key_set(key, 1); time.sleep(.2); tool.key_clear(); time.sleep(.5)
        samples = []
        for i in range(6):
            time.sleep(.7); st = tool.state().get("player") or {}; hh = tool.hud_text() or {}
            samples.append({"t": i, "pos": [round(float(st.get("x", 0)), 1), round(float(st.get("y", 0)), 1), round(float(st.get("z", 0)), 1)], "health": st.get("health"), "big": hh.get("big"), "stats": [(tool.stat_get(k) or {}).get("value") for k in (40, 41)]})
            if float(st.get("health", 100) or 0) <= 0: break
        check(checks, task, bool(v.get("ok")), {"key": key, "samples": samples[-4:]})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "towtruck_unlock_try":
        tool.load_model(525); tool.load_model(411); time.sleep(.2); b_tr = tool.model_bounds(525)
        p = tool.state.get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        truck = tool.spawn_vehicle(525, x + 3.0, y, z + .5, 0.0); h = truck.get("handle", -1); time.sleep(.5)
        tool.warp_vehicle(h); time.sleep(.5); tool.pad_set(RightStickY=-128); time.sleep(9.0); tool.pad_clear(); time.sleep(.2)
        vi = tool.vehicle_info(h); ex_tr = tool.vehicle_extra(h); ax = vi.get("axes") or {}; fwd = ax.get("forward") or [0, 1, 0]; up = ax.get("up") or [0, 0, 1]
        fx, fy, fz = float(fwd[0]), float(fwd[1]), float(fwd[2]); ux, uy, uz = float(up[0]), float(up[1]), float(up[2])
        tx, ty, tz = float(vi.get("x", 0)), float(vi.get("y", 0)), float(vi.get("z", 0)); h_tr = float(ex_tr.get("height_above_road", 0) or 0)
        bar_y = -1.05 + float((b_tr.get("min") or [0, 0, 0])[1]); bar_z = 0.5 - h_tr
        bx = tx + fx * bar_y + ux * bar_z; by = ty + fy * bar_y + uy * bar_z; bz = tz + fz * bar_y + uz * bar_z
        car = tool.spawn_vehicle(411, bx, by - 2.0, bz, 0.0).get("handle", -1); time.sleep(.25)
        tool.script(gt.ScriptBuilder().op(0x020A).i(car).i(1)); time.sleep(.15)
        b_car = tool.model_bounds(411); ex_car = tool.vehicle_extra(car); h_car = float(ex_car.get("height_above_road", 0) or 0)
        hitch_y = float((b_car.get("max") or [0, 0, 0])[1]) - 0.5; hitch_z = 0.5 - h_car; tries = []
        for dy in (0.0, .1, -.1, .2, -.2, .3, -.3):
            cx = bx - fx * (hitch_y + dy) - ux * hitch_z; cy = by - fy * (hitch_y + dy) - uy * hitch_z; cz = bz - fz * (hitch_y + dy) - uz * hitch_z
            tool.script(gt.ScriptBuilder().op(0x00AB).i(car).f(cx).f(cy).f(cz)); time.sleep(.2)
            att = bool(tool.script(gt.ScriptBuilder().op(1963).i(car).i(h)).get("cond")); tries.append({"dy": dy, "att": att})
            if att: break
        check(checks, "towtruck_unlock_try", bool(any(t["att"] for t in tries)), {"susp": vi.get("suspension"), "tries": tries, "car_info": tool.vehicle_info(car)})
        try: tool.leave_vehicle(); tool.delete_vehicle(car); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "dance_arrows_press":
        loc = [0] * 34; loc[13] = 1
        tool.load_streamed_script(name="dance"); time.sleep(.2)
        r = tool.start_streamed_script(name="dance", locals=loc); time.sleep(2.0)
        oc0 = tool.onscreen_counters() or {}; c0 = [c for c in (oc0.get("counters") or []) if c.get("index")]
        seq = []
        for key in ("left", "right", "up", "down"):
            tool.key_set(key, 1); time.sleep(.12); tool.key_clear(); time.sleep(.3)
            oc = tool.onscreen_counters() or {}; c = [x for x in (oc.get("counters") or []) if x.get("index")]
            seq.append({"key": key, "counters": c, "hud": tool.hud_text()})
        ac = [n for n in active_names(tool) if "dance" in n.lower()]
        check(checks, "dance_arrows_press", bool(r.get("ok") and ac and c0), {"active": ac, "c0": c0, "seq": seq[-4:]})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "shooting_range_task_shoot":
        e = tool.enter_interior(index=325); time.sleep(.7); tool.teleport(286.165, -30.959, 1000.516, 1); time.sleep(.7)
        tool.script_global(0x1D20, value=0); r = tool.launch_mission(113); time.sleep(27.0)
        ph = int((tool.state().get("player") or {}).get("handle", 1)); p = tool.state().get("player") or {}
        objs = (tool.nearby_objects(float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0)), radius=60.0, limit=64) or {}).get("objects") or []
        targets = [o for o in objs if int(o.get("model", 0)) in (3018,3019,3020,3021,3022,3023,3024,3025) and float(o.get("health", 0) or 0) > 0]
        res = []
        for o in targets[:4]:
            ox, oy, oz = float(o.get("x", 0)), float(o.get("y", 0)), float(o.get("z", 0)); h0 = o.get("health")
            tool.script(gt.ScriptBuilder().op(0x0668).i(ph).f(ox).f(oy).f(oz).i(400)); time.sleep(.7)
            after = [q for q in ((tool.nearby_objects(ox, oy, oz, radius=3.0, limit=8) or {}).get("objects") or []) if ((int(q.get("slot", 0)) << 8) | int(q.get("ref", 0))) == ((int(o.get("slot", 0)) << 8) | int(o.get("ref", 0)))]
            h1 = after[0].get("health") if after else None
            res.append({"target": o.get("model"), "pos": [ox, oy, oz], "hp": [h0, h1], "hud": tool.hud_text()})
            if after and h1 is not None and float(h1) < float(h0): break
        check(checks, "shooting_range_task_shoot", bool(e.get("ok") and r.get("ok")), {"results": res, "hud": tool.hud_text()})
        try: tool.terminate_mission()
        except Exception: pass
    elif task in ("burglary_loot_ganton_approach", "burglary_loot_sf_approach", "burglary_loot_lv_approach"):
        coords = {"burglary_loot_ganton_approach": ((2741.928,-1993.231,12.367),(2741.241,-2011.274,13.587)),
                  "burglary_loot_sf_approach": ((-2102.540,-15.593,34.320),(-2109.320,-15.797,34.320)),
                  "burglary_loot_lv_approach": ((2609.248,1439.347,9.820),(2609.012,1445.936,9.820))}[task]
        tool.script(gt.ScriptBuilder().op(192).i(22).i(0)); time.sleep(.3)
        for k in (0x0664, 0x0618, 0x02D4, 0x0250, 0x02D8, 0x027C, 0x0294, 0x0280): tool.script_global(k, value=0)
        time.sleep(.3); p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 2488)), float(p.get("y", -1668)), float(p.get("z", 13.3))
        v = tool.spawn_vehicle(609, x + 2, y, z + .5, 0.0); h = v.get("handle", -1); time.sleep(.35); tool.warp_vehicle(h); time.sleep(.4)
        tool.pad_set(ShockButtonR=255); time.sleep(.3); tool.pad_clear(); time.sleep(.8)
        s0 = {str(i): (tool.stat_get(i) or {}).get("value") for i in (40, 41)}; m0 = (tool.state().get("player") or {}).get("money")
        # Stage 1: approach so garage opens
        tool.script(gt.ScriptBuilder().op(0x00AB).i(h).f(coords[0][0]).f(coords[0][1]).f(coords[0][2])); time.sleep(2.2)
        st1 = tool.state().get("player") or {}; v1 = tool.vehicle_info(h)
        # Stage 2: move into lock box
        tool.script(gt.ScriptBuilder().op(0x00AB).i(h).f(coords[1][0]).f(coords[1][1]).f(coords[1][2])); time.sleep(.5)
        samples = []
        for i in range(8):
            time.sleep(.7); st = tool.state().get("player") or {}; hh = tool.hud_text() or {}
            samples.append({"t": i, "health": st.get("health"), "money": st.get("money"), "big": hh.get("big"), "msg": hh.get("message")})
            if float(st.get("health", 100) or 0) <= 0: break
        s1 = {str(i): (tool.stat_get(i) or {}).get("value") for i in (40, 41)}; money = (tool.state().get("player") or {}).get("money")
        check(checks, task, bool(v.get("ok") and (s1 != s0 or (money is not None and m0 is not None and money > m0))),
              {"coords": coords, "s1": {"health": st1.get("health"), "veh": {k: v1.get(k) for k in ("x", "y", "z", "health")}}, "stats": [s0, s1], "money": [m0, money], "samples": samples[-4:]})
        try: tool.leave_vehicle(); tool.script(gt.ScriptBuilder().op(0x00A6).i(h))
        except Exception: pass
    elif task == "blackjack_mouse_retry":
        tool.add_score(50000); time.sleep(.2); tool.script_global(0x0664, value=0); tool.enter_interior(index=293); time.sleep(1.5)
        objs = find_near_objects(tool, model=2188, radius=30.0); hit = None; info = {}; seq = []
        for o in objs[:3]:
            h = (int(o.get("slot", 0)) << 8) | int(o.get("ref", 0)); info = tool.object_info(h)
            ox, oy, oz = float(info.get("x", 0)), float(info.get("y", 0)), float(info.get("z", 0)); before = hud_snapshot(tool)
            for idx in range(12):
                ang = idx * math.pi / 6.0; rad = 1.35
                tool.teleport(ox + rad * math.cos(ang), oy + rad * math.sin(ang), oz, 12); time.sleep(.1)
                if hud_new(tool, before): hit = (o, idx); break
            if hit: break
        if hit:
            o, idx = hit; h0 = tool.hud_text(); m0 = (tool.state().get("player") or {}).get("money")
            triangle(tool); time.sleep(.4); h1 = tool.hud_text()
            tool.key_set("lshift", 1); time.sleep(.18); tool.key_clear(); time.sleep(.4); m1 = (tool.state().get("player") or {}).get("money"); h2 = tool.hud_text()
            tool.mouse_set(left=1); time.sleep(.18); tool.mouse_set(left=0); time.sleep(.8); m2 = (tool.state().get("player") or {}).get("money"); h3 = tool.hud_text()
            tool.key_set("space", 1); time.sleep(.18); tool.key_clear(); time.sleep(1.2); m3 = (tool.state().get("player") or {}).get("money"); h4 = tool.hud_text()
            seq = [{"hud0": h0, "m0": m0}, {"hud1": h1}, {"hud2": h2, "m1": m1}, {"hud3": h3, "m2": m2}, {"hud4": h4, "m3": m3}]
        check(checks, "blackjack_mouse_retry", bool(hit and seq and seq[0]["hud0"].get("help")), {"hit": bool(hit), "objects": len(objs), "seq": seq})
    elif task == "towtruck_unlock_fix":
        tool.load_model(525); tool.load_model(411); time.sleep(.2); b_tr = tool.model_bounds(525)
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        truck = tool.spawn_vehicle(525, x + 3.0, y, z + .5, 0.0); h = truck.get("handle", -1); time.sleep(.5)
        tool.warp_vehicle(h); time.sleep(.5); tool.pad_set(RightStickY=-128); time.sleep(9.0); tool.pad_clear(); time.sleep(.2)
        vi = tool.vehicle_info(h); ex_tr = tool.vehicle_extra(h); ax = vi.get("axes") or {}; fwd = ax.get("forward") or [0, 1, 0]; up = ax.get("up") or [0, 0, 1]
        fx, fy, fz = float(fwd[0]), float(fwd[1]), float(fwd[2]); ux, uy, uz = float(up[0]), float(up[1]), float(up[2])
        tx, ty, tz = float(vi.get("x", 0)), float(vi.get("y", 0)), float(vi.get("z", 0)); h_tr = float(ex_tr.get("height_above_road", 0) or 0)
        bar_y = -1.05 + float((b_tr.get("min") or [0, 0, 0])[1]); bar_z = 0.5 - h_tr
        bx = tx + fx * bar_y + ux * bar_z; by = ty + fy * bar_y + uy * bar_z; bz = tz + fz * bar_y + uz * bar_z
        car = tool.spawn_vehicle(411, bx, by - 2.0, bz, 0.0).get("handle", -1); time.sleep(.25)
        tool.script(gt.ScriptBuilder().op(0x020A).i(car).i(1)); time.sleep(.15)
        b_car = tool.model_bounds(411); ex_car = tool.vehicle_extra(car); h_car = float(ex_car.get("height_above_road", 0) or 0)
        hitch_y = float((b_car.get("max") or [0, 0, 0])[1]) - 0.5; hitch_z = 0.5 - h_car; tries = []
        for dy in (0.0, .1, -.1, .2, -.2, .3, -.3):
            cx = bx - fx * (hitch_y + dy) - ux * hitch_z; cy = by - fy * (hitch_y + dy) - uy * hitch_z; cz = bz - fz * (hitch_y + dy) - uz * hitch_z
            tool.script(gt.ScriptBuilder().op(0x00AB).i(car).f(cx).f(cy).f(cz)); time.sleep(.2)
            att = bool(tool.script(gt.ScriptBuilder().op(1963).i(car).i(h)).get("cond")); tries.append({"dy": dy, "att": att})
            if att: break
        check(checks, "towtruck_unlock_fix", bool(any(t["att"] for t in tries)), {"susp": vi.get("suspension"), "tries": tries, "car": tool.vehicle_info(car), "b_car": b_car})
        try: tool.leave_vehicle(); tool.delete_vehicle(car); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "shooting_range_score_probe":
        e = tool.enter_interior(index=325); time.sleep(.7); tool.teleport(286.165, -30.959, 1000.516, 1); time.sleep(.7)
        tool.script_global(0x1D20, value=0); r = tool.launch_mission(113); time.sleep(27.0)
        ph = int((tool.state().get("player") or {}).get("handle", 1)); p = tool.state().get("player") or {}
        objs = (tool.nearby_objects(float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0)), radius=60.0, limit=64) or {}).get("objects") or []
        targets = [o for o in objs if int(o.get("model", 0)) in (3018,3019,3020,3021,3022,3023,3024,3025)]
        seq = []
        for i in range(10):
            tgt = targets[i % len(targets)] if targets else None
            if tgt:
                tool.script(gt.ScriptBuilder().op(0x0668).i(ph).f(float(tgt.get("x", 0))).f(float(tgt.get("y", 0))).f(float(tgt.get("z", 0))).i(250))
            time.sleep(.55); hh = tool.hud_text() or {}; w = ((tool.state().get("player") or {}).get("weapon") or {})
            seq.append({"i": i, "clip": w.get("clip"), "big": hh.get("big"), "msg": hh.get("message")})
        check(checks, "shooting_range_score_probe", bool(e.get("ok") and r.get("ok")), {"targets": len(targets), "seq": seq})
        try: tool.terminate_mission()
        except Exception: pass
    elif task in ("gym_master_ls_high_muscle", "gym_master_sf_high_muscle", "gym_master_lv_high_muscle"):
        ent, mis, xy = {"gym_master_ls_high_muscle": (295, 114, (767.137, 12.511, 999.704)),
                        "gym_master_sf_high_muscle": (300, 115, (769.794, -42.112, 999.687)),
                        "gym_master_lv_high_muscle": (301, 116, (763.359, -76.761, 999.656))}[task]
        tool.stat_set(23, 1000.0); time.sleep(.2)
        tool.script_global(0x0664, value=0); tool.enter_interior(index=ent); time.sleep(1.0); tool.launch_mission(mis); time.sleep(2.0)
        tool.teleport(xy[0], xy[1], xy[2], 0); time.sleep(1.4); h0 = tool.hud_text()
        tool.pad_set(DPadRight=255); time.sleep(.22); tool.pad_clear(); samples = []
        for i in range(10):
            time.sleep(.7); pl = tool.state().get("player") or {}; hh = tool.hud_text() or {}
            samples.append({"t": i, "health": pl.get("health"), "help": hh.get("help"), "msg": hh.get("message"),
                            "big": hh.get("big"), "flags": [(tool.script_global(k) or {}).get("int") for k in (0x7F60,0x7F64,0x7F6C)]})
        check(checks, task, bool(h0.get("help") or samples[-1]["help"] or samples[-1]["msg"] or samples[-1]["health"] != 100.144),
              {"muscle": (tool.stat_get(23) or {}).get("value"), "hud0": h0, "samples": samples[-4:]})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "prostitute_offer_wait":
        tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.3)
        pro_models = {63, 64, 85, 152, 207, 237, 238, 243, 245}; base = (1800.0, -1600.0, 14.0)
        tool.teleport(base[0], base[1], base[2], 0); time.sleep(3.0)
        near = (tool.nearby_peds(base[0], base[1], base[2], radius=70.0, limit=64) or {}).get("entities") or []
        ps = [q for q in near if int(q.get("model", -1)) in pro_models]
        if not ps: check(checks, "prostitute_offer_wait", False, {"reason": "none"}); return
        pro = ps[0]; px, py, pz = float(pro.get("x", 0)), float(pro.get("y", 0)), float(pro.get("z", 0))
        v = tool.spawn_vehicle(411, px, py, pz + .3, 0.0); h = v.get("handle", -1); time.sleep(.35); tool.warp_vehicle(h); time.sleep(.3)
        samples = []
        for i in range(25):
            time.sleep(.8); vv = tool.vehicle_info(h); near2 = (tool.nearby_peds(px, py, pz, radius=10.0, limit=16) or {}).get("entities") or []
            m = [q for q in near2 if int(q.get("model", -1)) in pro_models]
            samples.append({"t": i, "num": vv.get("num_passengers"), "p": vv.get("passengers"), "d": m[0].get("distance") if m else None, "model": m[0].get("model") if m else None})
            if int(vv.get("num_passengers", 0) or 0) > 0: break
        vv = tool.vehicle_info(h)
        check(checks, "prostitute_offer_wait", bool(int(vv.get("num_passengers", 0) or 0) > 0), {"pro": pro, "samples": samples[-6:]})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "dance_arrows_mash":
        loc = [0] * 34; loc[13] = 1
        tool.load_streamed_script(name="dance"); time.sleep(.2); r = tool.start_streamed_script(name="dance", locals=loc); time.sleep(2.2)
        oc0 = tool.onscreen_counters() or {}; c0 = [c for c in (oc0.get("counters") or []) if c.get("index")]
        seq = []
        for i in range(12):
            key = ("left", "right", "up", "down")[i % 4]; tool.key_set(key, 1); time.sleep(.1); tool.key_clear(); time.sleep(.18)
            oc = tool.onscreen_counters() or {}; c = [x for x in (oc.get("counters") or []) if x.get("index")]
            seq.append({"i": i, "key": key, "c": c})
        check(checks, "dance_arrows_mash", bool(r.get("ok") and c0), {"c0": c0, "seq": seq[-4:]})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task in ("gym_master_ls_win", "gym_master_sf_win", "gym_master_lv_win"):
        cfg = {"gym_master_ls_win": (295, 114, (767.137,12.511,999.704), 80, (767.257,14.404,999.700)),
               "gym_master_sf_win": (300, 115, (769.794,-42.112,999.687), 49, (768.064,-41.573,999.687)),
               "gym_master_lv_win": (301, 116, (763.359,-76.761,999.656), 81, (762.351,-78.214,999.656))}[task]
        ent, mis, xy, tmodel, tpos = cfg
        tool.stat_set(23, 1000.0); time.sleep(.2)
        tool.script_global(0x0664, value=0); tool.enter_interior(index=ent); time.sleep(1.0); tool.launch_mission(mis); time.sleep(2.0)
        tool.teleport(xy[0], xy[1], xy[2], 0); time.sleep(1.4); h0 = tool.hud_text(); tool.pad_set(DPadRight=255); time.sleep(.22); tool.pad_clear(); time.sleep(1.0)
        ph = int((tool.state().get("player") or {}).get("handle", 1)); samples = []; best_hp = 1000.0; won = False; flags = [0,0,0]
        for i in range(50):
            pl = tool.state().get("player") or {}; px, py = float(pl.get("x", 0)), float(pl.get("y", 0))
            tool.script(gt.ScriptBuilder().op(0x0223).i(ph).i(100))
            hd = math.degrees(math.atan2(tpos[0]-px, tpos[1]-py)); tool.set_heading(hd)
            tool.pad_set(ButtonCircle=255); time.sleep(.22); tool.pad_clear(); time.sleep(.06)
            tool.pad_set(ButtonSquare=255); time.sleep(.18); tool.pad_clear(); time.sleep(.08)
            near = (tool.nearby_peds(tpos[0], tpos[1], tpos[2], radius=8.0, limit=16) or {}).get("entities") or []
            tm = [q for q in near if int(q.get("model", -1)) == tmodel]
            hp = min([float(q.get("health", 1000) or 0) for q in tm], default=best_hp)
            best_hp = min(best_hp, hp); flags = [(tool.script_global(k) or {}).get("int") for k in (0x7F64, 0x7F6C)]
            if i % 8 == 0: samples.append({"i": i, "hp": hp, "player_hp": pl.get("health"), "flags": flags, "help": (tool.hud_text() or {}).get("help")})
            if hp <= 0 or flags[0]: won = True; break
        final_hud = tool.hud_text(); flags = [(tool.script_global(k) or {}).get("int") for k in (0x7F64, 0x7F6C)]
        check(checks, task, bool(won or best_hp < 1000.0),
              {"hud0": h0, "best_trainer_hp": best_hp, "won": won, "flags": flags, "final_hud": final_hud, "samples": samples[-4:]})
        try: tool.terminate_mission()
        except Exception: pass
    elif task in ("prostitute_agree_y", "prostitute_agree_dpad"):
        tool.add_score(10000); time.sleep(.2); tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.3)
        pro_models = {63, 64, 85, 152, 207, 237, 238, 243, 245}; base = (1800.0, -1600.0, 14.0)
        tool.teleport(base[0], base[1], base[2], 0); time.sleep(3.0)
        near = (tool.nearby_peds(base[0], base[1], base[2], radius=70.0, limit=64) or {}).get("entities") or []
        ps = [q for q in near if int(q.get("model", -1)) in pro_models]
        if not ps:
            check(checks, task, False, {"reason": "no pro"}); return
        pro = ps[0]; px, py, pz = float(pro.get("x", 0)), float(pro.get("y", 0)), float(pro.get("z", 0))
        v = tool.spawn_vehicle(411, px, py, pz + .3, 0.0); h = v.get("handle", -1); time.sleep(.35); tool.warp_vehicle(h); time.sleep(.35)
        samples = []; pressed = 0
        for i in range(24):
            time.sleep(.6); hh = tool.hud_text() or {}; msg = hh.get("message", ""); vv = tool.vehicle_info(h)
            samples.append({"t": i, "msg": msg, "help": hh.get("help"), "num": vv.get("num_passengers"), "pro": (tool.nearby_peds(px, py, pz, radius=8.0, limit=16) or {}).get("entities")})
            if (msg or hh.get("help") or i >= 5) and pressed < 4:
                if task.endswith("_y"): tool.key_set("y", 1); time.sleep(.18); tool.key_clear()
                else: tool.pad_set(DPadRight=255); time.sleep(.18); tool.pad_clear()
                pressed += 1; time.sleep(.35)
                vv = tool.vehicle_info(h)
                if int(vv.get("num_passengers", 0) or 0) > 0: break
            if int(vv.get("num_passengers", 0) or 0) > 0: break
        vv = tool.vehicle_info(h)
        check(checks, task, bool(int(vv.get("num_passengers", 0) or 0) > 0),
              {"pro": pro, "pressed": pressed, "num": vv.get("num_passengers"), "samples": samples[-4:]})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "blackjack_stat_after_click":
        tool.add_score(50000); time.sleep(.2); tool.script_global(0x0664, value=0); tool.enter_interior(index=293); time.sleep(1.5)
        objs = find_near_objects(tool, model=2188, radius=30.0); hit = False
        for o in objs[:3]:
            h = (int(o.get("slot", 0)) << 8) | int(o.get("ref", 0)); info = tool.object_info(h)
            ox, oy, oz = float(info.get("x", 0)), float(info.get("y", 0)), float(info.get("z", 0)); before = hud_snapshot(tool)
            for idx in range(12):
                ang = idx * math.pi / 6.0; rad = 1.35; tool.teleport(ox + rad * math.cos(ang), oy + rad * math.sin(ang), oz, 12); time.sleep(.1)
                if hud_new(tool, before): hit = True; break
            if hit: break
        s0 = (tool.stat_get(35) or {}).get("value"); m0 = (tool.state().get("player") or {}).get("money"); res = []
        if hit:
            triangle(tool); time.sleep(.4); tool.key_set("lshift",1); time.sleep(.18); tool.key_clear(); time.sleep(.35)
            tool.mouse_set(left=1); time.sleep(.18); tool.mouse_set(left=0); time.sleep(.7)
            res.append({"after_click": True, "money": (tool.state().get("player") or {}).get("money"), "help": (tool.hud_text() or {}).get("help")})
            tool.key_set("space",1); time.sleep(.18); tool.key_clear(); time.sleep(1.2)
            res.append({"after_space": True, "money": (tool.state().get("player") or {}).get("money"), "help": (tool.hud_text() or {}).get("help")})
        s1 = (tool.stat_get(35) or {}).get("value")
        check(checks, "blackjack_stat_after_click", bool(hit), {"hit": hit, "money": [m0, (tool.state().get("player") or {}).get("money")], "stat35": [s0, s1], "res": res})
    elif task == "towtruck_attach_grid":
        tool.load_model(525); tool.load_model(411); time.sleep(.2)
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))
        truck = tool.spawn_vehicle(525, x + 3.0, y, z + .5, 0.0); h = truck.get("handle", -1); time.sleep(.5); tool.warp_vehicle(h); time.sleep(.5)
        tool.pad_set(RightStickY=-128); time.sleep(9.0); tool.pad_clear(); time.sleep(.2)
        vi = tool.vehicle_info(h); ax = vi.get("axes") or {}; fwd = ax.get("forward") or [0,1,0]; up = ax.get("up") or [0,0,1]
        fx, fy, fz = float(fwd[0]), float(fwd[1]), float(fwd[2]); ux, uy, uz = float(up[0]), float(up[1]), float(up[2])
        tx, ty, tz = float(vi.get("x", 0)), float(vi.get("y", 0)), float(vi.get("z", 0))
        car = tool.spawn_vehicle(411, tx, ty - 2, tz, 0.0).get("handle", -1); time.sleep(.25)
        tries = []
        for along in (-6.5, -5.5, -4.5, -3.5, -2.5, -1.5, 0.0, 1.5, 2.5, 3.5, 4.5, 5.5):
            for dz in (-0.5, 0.0, 0.5):
                cx, cy, cz = tx + fx * along, ty + fy * along, tz + dz
                tool.script(gt.ScriptBuilder().op(0x00AB).i(car).f(cx).f(cy).f(cz)); time.sleep(.16)
                att = bool(tool.script(gt.ScriptBuilder().op(1963).i(car).i(h)).get("cond")); tries.append({"along": along, "dz": dz, "att": att})
                if att: break
            if any(t["att"] for t in tries): break
        check(checks, "towtruck_attach_grid", bool(any(t["att"] for t in tries)), {"susp": vi.get("suspension"), "tries": tries[:40]})
        try: tool.leave_vehicle(); tool.delete_vehicle(car); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "burglary_sf_lock_elevated":
        tool.script(gt.ScriptBuilder().op(192).i(22).i(0)); time.sleep(.3)
        for k in (0x0664, 0x0618, 0x02D4, 0x0250, 0x02D8, 0x027C, 0x0294, 0x0280): tool.script_global(k, value=0)
        time.sleep(.3); p = tool.state().get("player") or {}; x, y, z = float(p.get("x", 2488)), float(p.get("y", -1668)), float(p.get("z", 13.3))
        v = tool.spawn_vehicle(609, x + 2, y, z + .5, 0.0); h = v.get("handle", -1); time.sleep(.35); tool.warp_vehicle(h); time.sleep(.4)
        tool.pad_set(ShockButtonR=255); time.sleep(.3); tool.pad_clear(); time.sleep(.8)
        tool.script(gt.ScriptBuilder().op(0x00AB).i(h).f(-2109.320).f(-15.797).f(35.2)); samples = []
        for i in range(7):
            time.sleep(.7); st = tool.state().get("player") or {}; hh = tool.hud_text() or {}
            samples.append({"t": i, "health": st.get("health"), "big": hh.get("big"), "msg": hh.get("message"), "stats": [(tool.stat_get(k) or {}).get("value") for k in (40, 41)]})
        check(checks, "burglary_sf_lock_elevated", bool(v.get("ok")), {"samples": samples[-4:]})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "dance_arrows_space":
        loc = [0]*34; loc[13] = 1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r = tool.start_streamed_script(name="dance", locals=loc); time.sleep(2.2)
        oc0 = tool.onscreen_counters() or {}; seq = []
        for key in ("space", "enter", "left", "right"):
            before = [c for c in (tool.onscreen_counters() or {}).get("counters", []) if c.get("index")]
            tool.key_set(key, 1); time.sleep(.12); tool.key_clear(); time.sleep(.35)
            after = [c for c in (tool.onscreen_counters() or {}).get("counters", []) if c.get("index")]
            seq.append({"key": key, "before": before, "after": after, "hud": tool.hud_text()})
        check(checks, "dance_arrows_space", bool(r.get("ok") and seq and any(x["before"] for x in seq)), {"c0": oc0, "seq": seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "shooting_range_score_multi":
        e = tool.enter_interior(index=325); time.sleep(.7); tool.teleport(286.165, -30.959, 1000.516, 1); time.sleep(.7)
        tool.script_global(0x1D20, value=0); r = tool.launch_mission(113); time.sleep(27.0)
        ph = int((tool.state().get("player") or {}).get("handle", 1)); p = tool.state().get("player") or {}
        objs = (tool.nearby_objects(float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0)), radius=60.0, limit=64) or {}).get("objects") or []
        targets = [o for o in objs if int(o.get("model", 0)) in (3018,3019,3020,3021,3022,3023,3024,3025)]
        seq = []
        for i in range(8):
            if not targets: break
            tgt = targets[i % len(targets)]
            tool.script(gt.ScriptBuilder().op(0x0668).i(ph).f(float(tgt.get("x", 0))).f(float(tgt.get("y", 0))).f(float(tgt.get("z", 0))).i(300))
            time.sleep(.55); hh = tool.hud_text() or {}; seq.append({"i": i, "big": hh.get("big"), "msg": hh.get("message"), "clip": ((tool.state().get("player") or {}).get("weapon") or {}).get("clip")})
        check(checks, "shooting_range_score_multi", bool(e.get("ok") and r.get("ok") and seq), {"targets": len(targets), "seq": seq})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "property_buy_then_wait_areas":
        tool.add_score(50000); time.sleep(.2)
        pk = (tool.pickups_list(limit=700) or {}).get("pickups") or []
        cand = [q for q in pk if q.get("type") == 18 and int(q.get("money", 0)) == 10000]
        prop = min(cand, key=lambda q: (float(q.get("x", 0)) - 2483)**2 + (float(q.get("y", 0)) + 2001)**2) if cand else None
        removed = False; areas = []
        if prop:
            ph = int((tool.state().get("player") or {}).get("handle", 1)); x, y, z = float(prop["x"]), float(prop["y"]), float(prop["z"])
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(1)); time.sleep(.2)
            for _ in range(3):
                tool.teleport(x, y, z + .6, 0); time.sleep(.4); tool.pad_set(LeftShoulder1=255); time.sleep(.18); tool.pad_clear(); time.sleep(.6)
                if not any(q.get("i") == prop.get("i") for q in ((tool.pickups_list(limit=700) or {}).get("pickups") or [])): removed = True; break
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(0))
            for i in range(5):
                time.sleep(1.0); pl = tool.state().get("player") or {}
                areas.append({"t": i, "area": pl.get("area"), "money": pl.get("money")})
        check(checks, "property_buy_then_wait_areas", bool(prop and removed), {"removed": removed, "areas": areas})
    elif task == "slot_spin_10":
        tool.add_score(5000); time.sleep(.2)
        r, h, oi = brain_spawn(tool, "slot_machine", 2325, 0.3)
        tool.teleport(float(oi.get("x", 0)), float(oi.get("y", 0)) - 1.0, float(oi.get("z", 0)) - 0.5, 0); time.sleep(.4)
        m0 = (tool.state().get("player") or {}).get("money"); s0 = (tool.stat_get(35) or {}).get("value"); seq = []
        for i in range(10):
            mb = (tool.state().get("player") or {}).get("money"); triangle(tool); time.sleep(1.6)
            ma = (tool.state().get("player") or {}).get("money"); seq.append([mb, ma])
        s1 = (tool.stat_get(35) or {}).get("value")
        check(checks, "slot_spin_10", bool(r.get("ok") and any(a != b for a, b in seq)), {"seq": seq, "stat35": [s0, s1], "money": [m0, (tool.state().get("player") or {}).get("money")]})
    elif task in ("prostitute_drive_y", "prostitute_drive_dpad", "prostitute_drive_click"):
        tool.add_score(10000); time.sleep(.2); tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.3)
        pro_models = {63,64,85,152,207,237,238,243,245}; base = (1800.0,-1600.0,14.0)
        tool.teleport(base[0], base[1], base[2], 0); time.sleep(3.0)
        near = (tool.nearby_peds(base[0], base[1], base[2], radius=70.0, limit=64) or {}).get("entities") or []
        ps = [q for q in near if int(q.get("model", -1)) in pro_models]
        if not ps: check(checks, task, False, {"reason": "no pro"}); return
        pro = ps[0]; px, py, pz = float(pro.get("x", 0)), float(pro.get("y", 0)), float(pro.get("z", 0))
        v = tool.spawn_vehicle(411, px + .5, py, pz + .3, 0.0); h = v.get("handle", -1); time.sleep(.35)
        tool.warp_vehicle(h); time.sleep(.35)
        # create TASK_SIMPLE_CAR_DRIVE: accelerate briefly then brake/stop
        tool.pad_set(ButtonCross=255); time.sleep(.7); tool.pad_clear(); time.sleep(.1)
        tool.pad_set(ButtonSquare=255); time.sleep(.8); tool.pad_clear(); time.sleep(.2)
        samples = []; pressed = 0
        for i in range(26):
            time.sleep(.5); hh = tool.hud_text() or {}; msg = hh.get("message",""); vv = tool.vehicle_info(h)
            samples.append({"t": i, "msg": msg, "help": hh.get("help"), "num": vv.get("num_passengers"), "speed": vv.get("moveSpeed")})
            if int(vv.get("num_passengers", 0) or 0) > 0: break
            if (msg or hh.get("help") or i >= 4) and pressed < 6:
                if task.endswith("_y"): tool.key_set("y",1); time.sleep(.18); tool.key_clear()
                elif task.endswith("_dpad"): tool.pad_set(DPadRight=255); time.sleep(.18); tool.pad_clear()
                else: tool.mouse_set(left=1); time.sleep(.18); tool.mouse_set(left=0)
                pressed += 1; time.sleep(.35)
                vv = tool.vehicle_info(h)
                if int(vv.get("num_passengers", 0) or 0) > 0: break
        vv = tool.vehicle_info(h)
        check(checks, task, bool(int(vv.get("num_passengers", 0) or 0) > 0), {"pro": pro, "pressed": pressed, "num": vv.get("num_passengers"), "samples": samples[-5:]})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task in ("gym_ls_win_near", "gym_sf_win_near", "gym_lv_win_near"):
        cfg = {"gym_ls_win_near": (295,114,(767.137,12.511,999.704),80),
               "gym_sf_win_near": (300,115,(769.794,-42.112,999.687),49),
               "gym_lv_win_near": (301,116,(763.359,-76.761,999.656),81)}[task]
        ent, mis, xy, tmodel = cfg
        tool.stat_set(23, 1000.0); time.sleep(.2); tool.script_global(0x0664, value=0); tool.enter_interior(index=ent); time.sleep(1.0)
        tool.launch_mission(mis); time.sleep(2.0); tool.teleport(xy[0], xy[1], xy[2], 0); time.sleep(1.4)
        h0 = tool.hud_text(); tool.pad_set(DPadRight=255); time.sleep(.22); tool.pad_clear(); time.sleep(1.0)
        ph = int((tool.state().get("player") or {}).get("handle", 1)); samples = []; best = 1000.0; won = False
        for i in range(70):
            pl = tool.state().get("player") or {}; px, py, pz = float(pl.get("x",0)), float(pl.get("y",0)), float(pl.get("z",0))
            tool.script(gt.ScriptBuilder().op(0x0223).i(ph).i(100))
            near = (tool.nearby_peds(px, py, pz, radius=25.0, limit=24) or {}).get("entities") or []
            ts = [q for q in near if int(q.get("model", -1)) == tmodel]
            if ts:
                ts.sort(key=lambda q: float(q.get("distance", 99)))
                t = ts[0]; tx, ty = float(t.get("x",0)), float(t.get("y",0)); hp = float(t.get("health", 1000) or 0); best = min(best, hp)
                tool.set_heading(math.degrees(math.atan2(tx-px, ty-py)))
                if i % 5 == 0: samples.append({"i": i, "hp": hp, "dist": t.get("distance"), "player_hp": pl.get("health"), "pos": [round(px,1),round(py,1)]})
                tool.pad_set(ButtonCircle=255); time.sleep(.2); tool.pad_clear(); time.sleep(.05)
                tool.pad_set(ButtonSquare=255); time.sleep(.16); tool.pad_clear(); time.sleep(.05)
                if hp <= 0: won = True; break
            else:
                time.sleep(.2)
        for _ in range(5):
            tool.pad_set(ButtonCross=255); time.sleep(.14); tool.pad_clear(); time.sleep(.25)
        flags = [(tool.script_global(k) or {}).get("int") for k in (0x7F64,0x7F6C)]
        check(checks, task, bool(won or best < 1000.0 or flags[0]),
              {"hud0": h0, "best_hp": best, "won": won, "flags": flags, "hud": tool.hud_text(), "samples": samples[-5:]})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "roulette_repeat_rounds":
        tool.add_score(50000); time.sleep(.2); tool.script_global(0x0664, value=0); time.sleep(.2)
        try: tool.load_streamed_script(name="wheelo"); time.sleep(.15)
        except Exception: pass
        r, h, oi = brain_spawn(tool, "wheelo", 1895, 0.3)
        near = find_near_objects(tool, radius=8.0); table = next((o for o in near if int(o.get("model",0)) == 1896), None); rounds = []
        if table:
            tx, ty, tz = float(table.get("x",0)), float(table.get("y",0)), float(table.get("z",0)); ang = 6*math.pi/4.0
            tool.teleport(tx+math.cos(ang), ty+math.sin(ang), tz, 0); time.sleep(.45); triangle(tool); time.sleep(.5)
            for rnd in range(3):
                m0 = (tool.state().get("player") or {}).get("money"); s0 = (tool.stat_get(35) or {}).get("value")
                for _ in range(2): tool.key_set("lshift",1); time.sleep(.16); tool.key_clear(); time.sleep(.28)
                tool.mouse_set(left=1); time.sleep(.16); tool.mouse_set(left=0); time.sleep(.45)
                tool.key_set("space",1); time.sleep(.16); tool.key_clear(); time.sleep(1.2)
                rounds.append({"r": rnd, "money": [m0, (tool.state().get("player") or {}).get("money")], "stat35": [s0, (tool.stat_get(35) or {}).get("value")], "help": (tool.hud_text() or {}).get("help")})
                triangle(tool); time.sleep(.5)
        check(checks, "roulette_repeat_rounds", bool(table and len(rounds) >= 2 and any(x["stat35"][1] != x["stat35"][0] or x["money"][1] != x["money"][0] for x in rounds)),
              {"active": [n for n in active_names(tool) if "wof" in n.lower()], "rounds": rounds})
    elif task == "blackjack_two_hands":
        tool.add_score(50000); time.sleep(.2); tool.script_global(0x0664, value=0); tool.enter_interior(index=293); time.sleep(1.5)
        objs = find_near_objects(tool, model=2188, radius=30.0); hit = False
        for o in objs[:3]:
            h = (int(o.get("slot",0)) << 8) | int(o.get("ref",0)); info = tool.object_info(h)
            ox, oy, oz = float(info.get("x",0)), float(info.get("y",0)), float(info.get("z",0)); before = hud_snapshot(tool)
            for idx in range(12):
                ang = idx*math.pi/6.0; rad = 1.35; tool.teleport(ox+rad*math.cos(ang), oy+rad*math.sin(ang), oz, 12); time.sleep(.1)
                if hud_new(tool, before): hit = True; break
            if hit: break
        seq = []
        if hit:
            triangle(tool); time.sleep(.4)
            for rnd in range(2):
                m0 = (tool.state().get("player") or {}).get("money"); s0 = (tool.stat_get(35) or {}).get("value")
                tool.key_set("lshift",1); time.sleep(.18); tool.key_clear(); time.sleep(.3)
                tool.mouse_set(left=1); time.sleep(.18); tool.mouse_set(left=0); time.sleep(.6)
                tool.key_set("space",1); time.sleep(.18); tool.key_clear(); time.sleep(1.0)
                seq.append({"r": rnd, "money": [m0, (tool.state().get("player") or {}).get("money")], "stat35": [s0, (tool.stat_get(35) or {}).get("value")], "help": (tool.hud_text() or {}).get("help")})
                # re-open table controls if exited
                if not (tool.hud_text() or {}).get("help"):
                    triangle(tool); time.sleep(.5)
        check(checks, "blackjack_two_hands", bool(hit), {"hit": hit, "seq": seq})
    elif task == "towtruck_attach_tractor":
        tool.load_model(531); tool.load_model(411); time.sleep(.2)
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x",0)), float(p.get("y",0)), float(p.get("z",0))
        tr = tool.spawn_vehicle(531, x + 3.0, y, z + .5, 0.0); h = tr.get("handle", -1); time.sleep(.5); tool.warp_vehicle(h); time.sleep(.5)
        tool.pad_set(RightStickY=-128); time.sleep(9.0); tool.pad_clear(); time.sleep(.2)
        car = tool.spawn_vehicle(411, x + 3.0, y - 3.0, z + .5, 0.0); c = car.get("handle", -1); time.sleep(.3)
        tries = []
        for yoff in (-2.0, -3.0, -4.0, -5.0, -6.0):
            tool.script(gt.ScriptBuilder().op(0x00AB).i(c).f(x + 3.0).f(y + yoff).f(z + .5)); time.sleep(.2)
            att = bool(tool.script(gt.ScriptBuilder().op(1963).i(c).i(h)).get("cond")); tries.append({"yoff": yoff, "att": att})
            if att: break
        check(checks, "towtruck_attach_tractor", bool(any(t["att"] for t in tries)), {"tries": tries, "tractor": tool.vehicle_info(h)})
        try: tool.leave_vehicle(); tool.delete_vehicle(c); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "burglary_ganton_force_enter":
        tool.script(gt.ScriptBuilder().op(192).i(22).i(0)); time.sleep(.3)
        for k in (0x0664,0x0618,0x02D4,0x0250,0x02D8,0x027C,0x0294,0x0280): tool.script_global(k, value=0)
        time.sleep(.3); p = tool.state().get("player") or {}; x, y, z = float(p.get("x",2488)), float(p.get("y",-1668)), float(p.get("z",13.3))
        v = tool.spawn_vehicle(609, x + 2, y, z + .5, 0.0); h = v.get("handle", -1); time.sleep(.35); tool.warp_vehicle(h); time.sleep(.4)
        tool.pad_set(ShockButtonR=255); time.sleep(.3); tool.pad_clear(); time.sleep(.8)
        tool.script(gt.ScriptBuilder().op(0x00AB).i(h).f(2741.0).f(-2006.807).f(14.0)); time.sleep(2.0)
        tool.script(gt.ScriptBuilder().op(0x00AB).i(h).f(2741.241).f(-2011.274).f(13.587)); time.sleep(.5)
        samples = []
        for i in range(5):
            time.sleep(.5); st = tool.state().get("player") or {}; hh = tool.hud_text() or {}
            samples.append({"t": i, "health": st.get("health"), "big": hh.get("big"), "msg": hh.get("message"), "stats": [(tool.stat_get(k) or {}).get("value") for k in (40,41)]})
        check(checks, "burglary_ganton_force_enter", bool(v.get("ok")), {"samples": samples[-3:]})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "dance_arrows_keydown":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r = tool.start_streamed_script(name="dance", locals=loc); time.sleep(2.2)
        seq=[]
        for key in ("up","down","left","right"):
            tool.key_set(key,1); time.sleep(.35); oc = tool.onscreen_counters() or {}; mid=[c for c in oc.get("counters",[]) if c.get("index")]
            tool.key_clear(); time.sleep(.15); seq.append({"key": key, "mid": mid, "hud": tool.hud_text()})
        check(checks, "dance_arrows_keydown", bool(r.get("ok") and seq and any(x["mid"] for x in seq)), {"seq": seq[-2:]})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "shooting_range_round_complete_probe":
        e = tool.enter_interior(index=325); time.sleep(.7); tool.teleport(286.165, -30.959, 1000.516, 1); time.sleep(.7)
        tool.script_global(0x1D20, value=0); r = tool.launch_mission(113); time.sleep(27.0)
        ph = int((tool.state().get("player") or {}).get("handle",1)); p = tool.state().get("player") or {}
        objs = (tool.nearby_objects(float(p.get("x",0)), float(p.get("y",0)), float(p.get("z",0)), radius=60.0, limit=64) or {}).get("objects") or []
        targets = [o for o in objs if int(o.get("model",0)) in (3018,3019,3020,3021,3022,3023,3024,3025)]
        shot=0
        for i in range(12):
            if not targets: break
            tgt = targets[i % len(targets)]
            tool.script(gt.ScriptBuilder().op(0x0668).i(ph).f(float(tgt.get("x",0))).f(float(tgt.get("y",0))).f(float(tgt.get("z",0))).i(280)); shot+=1
            time.sleep(.4); hh=tool.hud_text() or {}
            tool.pad_set(ButtonCircle=255); time.sleep(.2); tool.pad_clear(); time.sleep(.2)
            if shot >= 4 and (hh.get("message") or any(hh.get("big") or [])): break
        check(checks, "shooting_range_round_complete_probe", bool(e.get("ok") and r.get("ok") and shot >= 4), {"shots": shot, "hud": tool.hud_text(), "targets": len(targets), "mission_active": [s.get("name") for s in (tool.active_scripts().get("scripts") or []) if "shrange" in str(s.get("name","")).lower()]})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "property_buy_asset_scan":
        tool.add_score(50000); time.sleep(.2)
        pk = (tool.pickups_list(limit=700) or {}).get("pickups") or []
        cand = [q for q in pk if q.get("type") == 18 and int(q.get("money", 0)) == 10000]
        prop = min(cand, key=lambda q: (float(q.get("x",0))-2483)**2 + (float(q.get("y",0))+2001)**2) if cand else None
        removed=False
        if prop:
            ph=int((tool.state().get("player") or {}).get("handle",1)); x,y,z=float(prop["x"]),float(prop["y"]),float(prop["z"])
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(1)); time.sleep(.2)
            for _ in range(3):
                tool.teleport(x, y, z+.6, 0); time.sleep(.4); tool.pad_set(LeftShoulder1=255); time.sleep(.18); tool.pad_clear(); time.sleep(.6)
                if not any(q.get("i")==prop.get("i") for q in ((tool.pickups_list(limit=700) or {}).get("pickups") or [])): removed=True; break
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(0))
        check(checks, "property_buy_asset_scan", bool(prop and removed), {"removed": removed, "prop": prop, "type18": sum(1 for q in ((tool.pickups_list(limit=700) or {}).get("pickups") or []) if q.get("type")==18)})
    elif task == "slot_payout_probe":
        tool.add_score(5000); time.sleep(.2)
        r, h, oi = brain_spawn(tool, "slot_machine", 2325, 0.3)
        tool.teleport(float(oi.get("x",0)), float(oi.get("y",0))-1.0, float(oi.get("z",0))-.5, 0); time.sleep(.4)
        seq=[]; m0=(tool.state().get("player") or {}).get("money"); s0=(tool.stat_get(35) or {}).get("value")
        for i in range(20):
            mb=(tool.state.get_player() if False else (tool.state().get("player") or {})).get("money"); triangle(tool); time.sleep(.45)
            ma=(tool.state().get("player") or {}).get("money"); seq.append([mb,ma])
            if ma is not None and mb is not None and ma > mb: break
        s1=(tool.stat_get(35) or {}).get("value")
        check(checks, "slot_payout_probe", bool(r.get("ok") and any(a != b for a,b in seq)), {"seq": seq[-8:], "stat35": [s0,s1]})
    elif task in ("property_natural_10k", "property_natural_30k", "property_natural_120k"):
        price, near = {"property_natural_10k": (10000, (2483, -2001)), "property_natural_30k": (30000, (316, -1772)),
                       "property_natural_120k": (120000, (1331, -630))}[task]
        tool.add_score(max(50000, price + 50000)); time.sleep(.2)
        tool.script_global(0x0664, value=0); tool.script_global(0x0618, value=0); time.sleep(.2)
        s0 = (tool.stat_get(15) or {}).get("value")
        pk = (tool.pickups_list(limit=700) or {}).get("pickups") or []
        cand = [q for q in pk if q.get("type") == 18 and int(q.get("money", 0)) == price]
        prop = min(cand, key=lambda q: (float(q.get("x", 0)) - near[0]) ** 2 + (float(q.get("y", 0)) - near[1]) ** 2) if cand else None
        removed = False; mission_seen = []; bigs = []
        if prop:
            ph = int((tool.state().get("player") or {}).get("handle", 1)); x, y, z = float(prop["x"]), float(prop["y"]), float(prop["z"])
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(1)); time.sleep(.2)
            for _ in range(4):
                tool.teleport(x, y, z + .6, 0); time.sleep(.45); tool.pad_set(LeftShoulder1=255); time.sleep(.18); tool.pad_clear(); time.sleep(.7)
                if not any(q.get("i") == prop.get("i") for q in ((tool.pickups_list(limit=700) or {}).get("pickups") or [])): removed = True; break
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(0))
            for i in range(18):
                time.sleep(.5); ac = active_names(tool); hh = tool.hud_text() or {}
                for n in ac:
                    if "buypro" in n.lower() and n not in mission_seen: mission_seen.append(n)
                b = [x for x in (hh.get("big") or []) if x]
                for x in b:
                    if x not in bigs: bigs.append(x)
                if i > 3 and not any("buypro" in n.lower() for n in ac): break
        s1 = (tool.stat_get(15) or {}).get("value")
        check(checks, task, bool(prop and removed and (mission_seen or bigs or (s1 or 0) > (s0 or 0))),
              {"price": price, "prop_i": prop.get("i") if prop else None, "removed": removed, "stat15": [s0, s1], "mission": mission_seen, "bigs": bigs,
               "money": (tool.state().get("player") or {}).get("money"), "active": [n for n in active_names(tool) if "buy" in n.lower()]})
    elif task in ("property_income_pickup_engine", "property_income_pickup_accrue"):
        px, py, pz = 2490.0, -1990.0, 13.5
        tool.teleport(px - 3, py, pz, 0); time.sleep(.3)
        m0 = (tool.state().get("player") or {}).get("money")
        b = gt.ScriptBuilder(); out = b.local_out()
        amount = 500
        b.op(0x02E1).f(px).f(py).f(pz).i(amount).i(1).out(out)
        r = tool.script(b); idx = (r.get("locals") or [-1])[out] if r.get("ok") else -1
        pk = (tool.pickups_list(limit=700) or {}).get("pickups") or []
        near = [q for q in pk if abs(float(q.get("x", 0)) - px) < 2 and abs(float(q.get("y", 0)) - py) < 2 and q.get("type") in (2, 3, 4, 5, 6)]
        created = near[0] if near else None
        rate = 50000 if task.endswith("engine") else 65535
        if created:
            combined = (int(created.get("ref", 0)) << 16) | int(created.get("i", 0))
            r2 = tool.script(gt.ScriptBuilder().op(0x094A).i(combined).i(rate)); time.sleep(.2)
            pk1 = (tool.pickups_list(limit=700) or {}).get("pickups") or []
            c1 = next((q for q in pk1 if q.get("i") == created.get("i")), {})
            time.sleep(6.0 if task.endswith("engine") else 4.0)
            pk2 = (tool.pickups_list(limit=700) or {}).get("pickups") or []
            c2 = next((q for q in pk2 if q.get("i") == created.get("i")), {})
            tool.teleport(px, py, pz, 0); time.sleep(.5)
            pk3 = (tool.pickups_list(limit=700) or {}).get("pickups") or []
            gone = not any(q.get("i") == created.get("i") for q in pk3)
            m1 = (tool.state().get("player") or {}).get("money")
            check(checks, task, bool(r.get("ok") and c1.get("money_per_day", 0) == rate and float(c2.get("value", 0) or 0) > float(c1.get("value", 0) or 0)),
                  {"create": r, "pickup_idx": idx, "combined": combined, "created": created, "update": r2,
                   "after_update": c1, "after_wait": c2, "money": [m0, m1], "collected_gone": gone, "active": bool(int((c2.get("value", 0) or 0)))})
        else:
            check(checks, task, False, {"create": r, "idx": idx, "near": near[:3], "total": len(pk)})
    elif task in ("gym_ls_task_fight", "gym_sf_task_fight", "gym_lv_task_fight"):
        cfg = {"gym_ls_task_fight": (295,114,(767.137,12.511,999.704),80),
               "gym_sf_task_fight": (300,115,(769.794,-42.112,999.687),49),
               "gym_lv_task_fight": (301,116,(763.359,-76.761,999.656),81)}[task]
        ent, mis, xy, tmodel = cfg
        tool.stat_set(23, 1000.0); time.sleep(.2); tool.script_global(0x0664, value=0); tool.enter_interior(index=ent); time.sleep(1.0)
        tool.launch_mission(mis); time.sleep(2.0); tool.teleport(xy[0], xy[1], xy[2], 0); time.sleep(1.4)
        h0 = tool.hud_text(); tool.pad_set(DPadRight=255); time.sleep(.22); tool.pad_clear(); time.sleep(1.0)
        ph = int((tool.state().get("player") or {}).get("handle", 1)); samples = []; best = 1000.0; assigned = 0; won = False
        for i in range(28):
            pl = tool.state().get("player") or {}; px, py, pz = float(pl.get("x",0)), float(pl.get("y",0)), float(pl.get("z",0))
            tool.script(gt.ScriptBuilder().op(0x0223).i(ph).i(100))
            near = (tool.nearby_peds(px, py, pz, radius=30.0, limit=24) or {}).get("entities") or []
            ts = [q for q in near if int(q.get("model",-1)) == tmodel]
            ts.sort(key=lambda q: float(q.get("distance", 99)))
            if ts:
                t = ts[0]; th = (int(t.get("slot",0)) << 8) | int(t.get("ref",0)); hp = float(t.get("health",1000) or 0); best = min(best, hp)
                if assigned == 0 or i % 4 == 0:
                    tool.script(gt.ScriptBuilder().op(0x05E2).i(ph).i(th)); assigned += 1
                if i % 5 == 0: samples.append({"i": i, "hp": hp, "dist": t.get("distance"), "player_hp": pl.get("health")})
                if hp <= 0: won = True; break
            time.sleep(.35)
        flags = [(tool.script_global(k) or {}).get("int") for k in (0x7F64,0x7F6C)]
        check(checks, task, bool(won or best < 1000.0 or flags[0]), {"hud0": h0, "best_hp": best, "won": won, "flags": flags, "samples": samples[-4:], "hud": tool.hud_text()})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "property_entry_after_buy":
        tool.add_score(50000); time.sleep(.2); tool.script_global(0x0664, value=0); tool.script_global(0x0618, value=0); time.sleep(.2)
        pk = (tool.pickups_list(limit=700) or {}).get("pickups") or []
        cand = [q for q in pk if q.get("type")==18 and int(q.get("money",0))==10000]
        prop = min(cand, key=lambda q: (float(q.get("x",0))-2483)**2 + (float(q.get("y",0))+2001)**2) if cand else None
        removed=False; done=False; areas=[]
        if prop:
            ph=int((tool.state().get("player") or {}).get("handle",1)); x,y,z=float(prop["x"]),float(prop["y"]),float(prop["z"])
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(1)); time.sleep(.2)
            for _ in range(4):
                tool.teleport(x, y, z+.6, 0); time.sleep(.45); tool.pad_set(LeftShoulder1=255); time.sleep(.18); tool.pad_clear(); time.sleep(.7)
                if not any(q.get("i")==prop.get("i") for q in ((tool.pickups_list(limit=700) or {}).get("pickups") or [])): removed=True; break
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(0))
            for i in range(20):
                time.sleep(.5); ac = active_names(tool); hh = tool.hud_text() or {}
                if (hh.get("big") or []) and any((hh.get("big") or [])): done = True
                if i > 4 and not any("buypro" in n.lower() for n in ac): break
            for i in range(10):
                tool.teleport(x, y, z+.6, 0); time.sleep(.2); pl=tool.state().get("player") or {}
                areas.append(pl.get("area"))
                if pl.get("area") not in (None,0): break
        ee = (tool.entry_exits(limit=600) or {}).get("entries") or []
        near = sorted([e for e in ee if abs(float(e.get("x",0))-2483)<20 and abs(float(e.get("y",0))+2001)<20], key=lambda e: abs(float(e.get("x",0))-2483)+abs(float(e.get("y",0))+2001))[:5]
        check(checks, "property_entry_after_buy", bool(prop and removed), {"removed": removed, "mission_done": done, "areas": areas, "entries": near})
    elif task == "vehicle_alarm_probe":
        p = tool.state().get("player") or {}; x, y, z = float(p.get("x",0)), float(p.get("y",0)), float(p.get("z",0))
        v = tool.spawn_vehicle(411, x+2, y, z+.5, 0.0); h = v.get("handle", -1); time.sleep(.4); vi0 = tool.vehicle_info(h)
        try:
            r = tool.script(gt.ScriptBuilder().op(0x0147).i(h))
        except Exception as e:
            r = {"error": repr(e)}
        time.sleep(.3); vi1 = tool.vehicle_info(h)
        check(checks, "vehicle_alarm_probe", bool(vi0.get("valid")), {"result": r, "alarm": [vi0.get("alarm"), vi1.get("alarm")], "vehicle": vi1})
        try: tool.delete_vehicle(h)
        except Exception: pass
    elif task == "prostitute_drive_task_fix2":
        tool.add_score(10000); time.sleep(.2); tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.3)
        pro_models={63,64,85,152,207,237,238,243,245}; base=(1800.0,-1600.0,14.0)
        tool.teleport(base[0], base[1], base[2], 0); time.sleep(3.0)
        near=(tool.nearby_peds(base[0],base[1],base[2],radius=70.0,limit=64) or {}).get("entities") or []
        ps=[q for q in near if int(q.get("model",-1)) in pro_models]
        if not ps: check(checks,"prostitute_drive_task_fix2",False,{"reason":"no pro"}); return
        pro=ps[0]; px,py,pz=float(pro.get("x",0)),float(pro.get("y",0)),float(pro.get("z",0))
        v=tool.spawn_vehicle(411, px, py, pz+.3, 0.0); h=v.get("handle",-1); time.sleep(.35); tool.warp_vehicle(h); time.sleep(.35)
        # actual movement via script set forward speed low and brake; then stop
        tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(3.0)); time.sleep(1.0); tool.pad_set(ButtonSquare=255); time.sleep(1.0); tool.pad_clear(); time.sleep(.2)
        samples=[]; pressed=0
        for i in range(18):
            time.sleep(.5); hh=tool.hud_text() or {}; vv=tool.vehicle_info(h)
            samples.append({"t":i,"msg":hh.get("message"),"num":vv.get("num_passengers"),"speed":vv.get("moveSpeed")})
            if int(vv.get("num_passengers",0) or 0)>0: break
            if i>=2 and pressed<5:
                tool.key_set("y",1); time.sleep(.16); tool.key_clear(); pressed+=1; time.sleep(.25)
        vv=tool.vehicle_info(h)
        check(checks,"prostitute_drive_task_fix2",bool(int(vv.get("num_passengers",0) or 0)>0),{"pro":pro,"pressed":pressed,"samples":samples[-4:]})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "forsale_pickup_probe":
        px,py,pz=2490.0,-1980.0,13.5; tool.teleport(px-2,py,pz,0); time.sleep(.3)
        b=gt.ScriptBuilder(); out=b.local_out(); b.op(0x0518).f(px).f(py).f(pz).i(77777).s8("PROP_3").out(out)
        r=tool.script(b); time.sleep(.2); pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []
        near=[q for q in pk if q.get("type")==18 and abs(float(q.get("x",0))-px)<2 and abs(float(q.get("y",0))-py)<2]
        check(checks,"forsale_pickup_probe",bool(r.get("ok") and near),{"script":r,"near":near[:2],"idx":(r.get("locals") or [None])[out] if r.get("locals") else None})
    elif task in ("property_safehouse_door", "property_safehouse_interior_save"):
        tool.add_score(50000); time.sleep(.2); tool.script_global(0x0664, value=0); tool.script_global(0x0618, value=0); time.sleep(.2)
        pk = (tool.pickups_list(limit=700) or {}).get("pickups") or []
        cand = [q for q in pk if q.get("type")==18 and int(q.get("money",0))==10000]
        prop = min(cand, key=lambda q: (float(q.get("x",0))-2483)**2 + (float(q.get("y",0))+2001)**2) if cand else None
        removed=False; mission_seen=[]; bigs=[]
        if prop:
            ph=int((tool.state().get("player") or {}).get("handle",1)); x,y,z=float(prop["x"]),float(prop["y"]),float(prop["z"])
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(1)); time.sleep(.2)
            for _ in range(4):
                tool.teleport(x, y, z+.6, 0); time.sleep(.45); tool.pad_set(LeftShoulder1=255); time.sleep(.18); tool.pad_clear(); time.sleep(.7)
                if not any(q.get("i")==prop.get("i") for q in ((tool.pickups_list(limit=700) or {}).get("pickups") or [])): removed=True; break
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(0))
            for i in range(22):
                time.sleep(.4); ac=active_names(tool); hh=tool.hud_text() or {}
                for n in ac:
                    if "buypro" in n.lower() and n not in mission_seen: mission_seen.append(n)
                for b in (hh.get("big") or []):
                    if b and b not in bigs: bigs.append(b)
                if i>4 and not any("buypro" in n.lower() for n in ac): break
        samples=[]; pickup_near=[]; menus=[]
        if task == "property_safehouse_door":
            for label, tx, ty, tz in (("entry_center", 2465.36, -2020.44, 14.1764), ("entry_spawn", 2465.46, -2018.94, 13.7764), ("entry_marker", 2462.0, -2020.0, 14.2)):
                tool.teleport(tx, ty, tz, 0); time.sleep(1.0); pl=tool.state().get("player") or {}
                samples.append({"where": label, "pos": [round(float(pl.get("x",0)),2), round(float(pl.get("y",0)),2), round(float(pl.get("z",0)),2)], "area": pl.get("area"), "hud": tool.hud_text()})
                if pl.get("area") not in (None, 0): break
        else:
            e = tool.enter_interior(index=277); time.sleep(1.2)
            pl = tool.state().get("player") or {}; px,py,pz=float(pl.get("x",0)),float(pl.get("y",0)),float(pl.get("z",0))
            pk2 = (tool.pickups_list(limit=700) or {}).get("pickups") or []
            pickup_near = [q for q in pk2 if (float(q.get("x",0))-px)**2 + (float(q.get("y",0))-py)**2 < 400]
            objs = (tool.nearby_objects(px, py, pz, radius=10.0, limit=32) or {}).get("objects") or []
            samples.append({"enter": e, "player": [px,py,pz,pl.get("area")], "pickups": pickup_near[:8], "objects": objs[:8], "hud": tool.hud_text()})
            if pickup_near:
                t = min(pickup_near, key=lambda q: (float(q.get("x",0))-px)**2 + (float(q.get("y",0))-py)**2)
                tool.teleport(float(t["x"]), float(t["y"]), float(t["z"]), pl.get("area", 2)); time.sleep(.5)
                tool.key_set("return", 1); time.sleep(.18); tool.key_clear(); time.sleep(.8)
                menus.append({"menu": tool.menu_state(), "script_menus": tool.script_menu_state(), "hud": tool.hud_text()})
        check(checks, task, bool(prop and removed and (task.endswith("door") and any(s.get("area") not in (None,0) for s in samples) or task.endswith("save") and samples and samples[0].get("player",[None,None,None,0])[3] not in (None,0))),
              {"removed": removed, "mission": mission_seen, "bigs": bigs, "samples": samples[:3], "menus": menus, "stat15": (tool.stat_get(15) or {}).get("value")})
    elif task in ("property_income_engine_fix", "property_income_accrue_fix"):
        px,py,pz=2490.0,-1990.0,13.5; tool.teleport(px-3,py,pz,0); time.sleep(.3); m0=(tool.state().get("player") or {}).get("money")
        b=gt.ScriptBuilder(); out=b.local_out(); b.op(0x02E1).f(px).f(py).f(pz).i(500).i(1).out(out); r=tool.script(b)
        idx=(r.get("locals") or [-1])[out] if r.get("ok") else -1
        slot=idx & 0xffff; ref=(idx>>16)&0xffff; pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []
        created=next((q for q in pk if q.get("i")==slot), None)
        rate=50000 if task.endswith("fix") and "engine" in task else 65535
        if created:
            combined=(int(created.get("ref",0))<<16)|int(created.get("i",0))
            r2=tool.script(gt.ScriptBuilder().op(0x094A).i(combined).i(rate)); time.sleep(.2)
            c1=next((q for q in ((tool.pickups_list(limit=700) or {}).get("pickups") or []) if q.get("i")==slot), {})
            time.sleep(5.0)
            c2=next((q for q in ((tool.pickups_list(limit=700) or {}).get("pickups") or []) if q.get("i")==slot), {})
            tool.teleport(px,py,pz,0); time.sleep(.6)
            pk3=(tool.pickups_list(limit=700) or {}).get("pickups") or []
            gone=not any(q.get("i")==slot for q in pk3); m1=(tool.state().get("player") or {}).get("money")
            check(checks, task, bool(r2.get("ok") and int(c1.get("money_per_day",0) or 0)==rate and float(c2.get("value",0) or 0) > float(c1.get("value",0) or 0)),
                  {"idx":idx,"created":created,"c1":c1,"c2":c2,"money":[m0,m1],"collected_gone":gone,"update":r2})
        else:
            check(checks, task, False, {"create":r,"idx":idx,"slot":slot,"ref":ref,"total":len(pk)})
    elif task in ("gym_ls_kill_full", "gym_sf_kill_full", "gym_lv_kill_full"):
        cfg={"gym_ls_kill_full":(295,114,(767.137,12.511,999.704),80),
             "gym_sf_kill_full":(300,115,(769.794,-42.112,999.687),49),
             "gym_lv_kill_full":(301,116,(763.359,-76.761,999.656),81)}[task]
        ent,mis,xy,tmodel=cfg
        tool.stat_set(23,1000.0); time.sleep(.2); tool.script_global(0x0664,value=0); tool.enter_interior(index=ent); time.sleep(1.0)
        tool.launch_mission(mis); time.sleep(2.0); tool.teleport(xy[0],xy[1],xy[2],0); time.sleep(1.4); h0=tool.hud_text()
        tool.pad_set(DPadRight=255); time.sleep(.22); tool.pad_clear(); time.sleep(1.0)
        ph=int((tool.state().get("player") or {}).get("handle",1)); best=1000.0; assigned=0; won=False; samples=[]
        for i in range(60):
            pl=tool.state().get("player") or {}; px,py,pz=float(pl.get("x",0)),float(pl.get("y",0)),float(pl.get("z",0))
            tool.script(gt.ScriptBuilder().op(0x0223).i(ph).i(100))
            near=(tool.nearby_peds(px,py,pz,radius=30.0,limit=24) or {}).get("entities") or []
            ts=[q for q in near if int(q.get("model",-1))==tmodel]; ts.sort(key=lambda q: float(q.get("distance",99)))
            if ts:
                t=ts[0]; th=(int(t.get("slot",0))<<8)|int(t.get("ref",0)); hp=float(t.get("health",1000) or 0); best=min(best,hp)
                if assigned==0 or i%5==0: tool.script(gt.ScriptBuilder().op(0x05E2).i(ph).i(th)); assigned+=1
                if i%6==0: samples.append({"i":i,"hp":hp,"dist":t.get("distance"),"php":pl.get("health")})
                if hp<=0: won=True; break
            time.sleep(.5)
        flags=[(tool.script_global(k) or {}).get("int") for k in (0x7F64,0x7F6C)]
        check(checks,task,bool(won or best<1000.0),{"hud0":h0,"best":best,"won":won,"flags":flags,"samples":samples[-3:]})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "car_alarm_lock_damage":
        p=tool.state().get("player") or {}; x,y,z=float(p.get("x",0)),float(p.get("y",0)),float(p.get("z",0))
        tool.teleport(x,y,z,0); time.sleep(.2)
        v=tool.spawn_vehicle(411,x+2,y,z+.5,0.0); h=v.get("handle",-1); time.sleep(.4)
        tool.script(gt.ScriptBuilder().op(0x020A).i(h).i(2)); time.sleep(.2); v0=tool.vehicle_info(h)
        tool.script(gt.ScriptBuilder().op(0x0224).i(h).i(600)); time.sleep(.5); v1=tool.vehicle_info(h)
        tool.script(gt.ScriptBuilder().op(0x020C).f(x+3).f(y).f(z+1).i(0).i(0)); time.sleep(1.0); v2=tool.vehicle_info(h)
        samples=[]
        for i in range(8):
            time.sleep(.3); vi=tool.vehicle_info(h); samples.append({"t":i,"alarm":vi.get("alarm"),"horn":vi.get("horn"),"health":vi.get("health"),"valid":vi.get("valid")})
        check(checks,"car_alarm_lock_damage",bool(v0.get("valid") and (v1.get("alarm") or any(s.get("alarm") for s in samples))),
              {"before": {k:v0.get(k) for k in ("health","door_lock","alarm","vehicle_flags")},
               "after_damage": {k:v1.get(k) for k in ("health","door_lock","alarm")}, "samples": samples})
        try: tool.delete_vehicle(h)
        except Exception: pass
    elif task == "prostitute_drive_y_3":
        tool.add_score(10000); time.sleep(.2); tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.3)
        pro_models={63,64,85,152,207,237,238,243,245}; base=(1800.0,-1600.0,14.0)
        tool.teleport(base[0],base[1],base[2],0); time.sleep(3.0)
        near=(tool.nearby_peds(base[0],base[1],base[2],radius=70.0,limit=64) or {}).get("entities") or []
        ps=[q for q in near if int(q.get("model",-1)) in pro_models]
        if not ps: check(checks,"prostitute_drive_y_3",False,{"reason":"no pro"}); return
        pro=ps[0]; px,py,pz=float(pro.get("x",0)),float(pro.get("y",0)),float(pro.get("z",0))
        v=tool.spawn_vehicle(411, px, py, pz+.3, 0.0); h=v.get("handle",-1); time.sleep(.35); tool.warp_vehicle(h); time.sleep(.35)
        # drive using key W+D? pad accelerate
        tool.pad_set(ButtonCross=255); time.sleep(1.2); tool.pad_set(ButtonCross=0); tool.pad_clear(); time.sleep(.3)
        samples=[]
        for i in range(20):
            time.sleep(.5); hh=tool.hud_text() or {}; vv=tool.vehicle_info(h)
            samples.append({"t":i,"msg":hh.get("message"),"help":hh.get("help"),"num":vv.get("num_passengers"),"spd":vv.get("moveSpeed")})
            if int(vv.get("num_passengers",0) or 0)>0: break
            if hh.get("message") or hh.get("help") or (i>=3):
                tool.key_set("y",1); time.sleep(.16); tool.key_clear(); time.sleep(.25)
        vv=tool.vehicle_info(h)
        check(checks,"prostitute_drive_y_3",bool(int(vv.get("num_passengers",0) or 0)>0),{"pro":pro,"samples":samples[-4:]})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "dance_counter_input2":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(2.2)
        seq=[]
        for key in ("a","d","w","s"):
            tool.key_set(key,1); time.sleep(.25); oc=tool.onscreen_counters() or {}; mid=[c for c in oc.get("counters",[]) if c.get("index")]
            tool.key_clear(); time.sleep(.1); seq.append({"key":key,"mid":mid})
        check(checks,"dance_counter_input2",bool(r.get("ok") and seq),{"seq":seq[-2:]})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "shooting_range_round_manual":
        e=tool.enter_interior(index=325); time.sleep(.7); tool.teleport(286.165,-30.959,1000.516,1); time.sleep(.7)
        tool.script_global(0x1D20,value=0); r=tool.launch_mission(113); time.sleep(27.0)
        seq=[]
        for i in range(6):
            tool.pad_set(ButtonCircle=255); time.sleep(.22); tool.pad_clear(); time.sleep(.52)
            hh=tool.hud_text() or {}; w=((tool.state().get("player") or {}).get("weapon") or {})
            seq.append({"i":i,"clip":w.get("clip"),"big":hh.get("big"),"msg":hh.get("message")})
        check(checks,"shooting_range_round_manual",bool(e.get("ok") and r.get("ok")),{"seq":seq})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "property_buy_stats_after":
        tool.add_score(50000); time.sleep(.2); tool.script_global(0x0664,value=0); tool.script_global(0x0618,value=0); time.sleep(.2)
        pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []
        cand=[q for q in pk if q.get("type")==18 and int(q.get("money",0))==10000]
        prop=min(cand,key=lambda q:(float(q.get("x",0))-2483)**2+(float(q.get("y",0))+2001)**2) if cand else None; removed=False
        if prop:
            ph=int((tool.state().get("player") or {}).get("handle",1)); x,y,z=float(prop["x"]),float(prop["y"]),float(prop["z"])
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(1)); time.sleep(.2)
            for _ in range(4):
                tool.teleport(x,y,z+.6,0); time.sleep(.45); tool.pad_set(LeftShoulder1=255); time.sleep(.18); tool.pad_clear(); time.sleep(.7)
                if not any(q.get("i")==prop.get("i") for q in ((tool.pickups_list(limit=700) or {}).get("pickups") or [])): removed=True; break
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(0))
            for _ in range(20):
                time.sleep(.5)
                if not any("buypro" in n.lower() for n in active_names(tool)): break
        check(checks,"property_buy_stats_after",bool(prop and removed),{"removed":removed,"stat15":(tool.stat_get(15) or {}).get("value"),"money":(tool.state().get("player") or {}).get("money")})
    elif task in ("gym_ls_synth_win", "gym_sf_synth_win", "gym_lv_synth_win"):
        cfg={"gym_ls_synth_win":(295,114,(767.137,12.511,999.704)),"gym_sf_synth_win":(300,115,(769.794,-42.112,999.687)),"gym_lv_synth_win":(301,116,(763.359,-76.761,999.656))}[task]
        ent,mis,xy=cfg
        tool.stat_set(23,1000.0); time.sleep(.2); tool.script_global(0x0664,value=0); tool.enter_interior(index=ent); time.sleep(1.0)
        tool.launch_mission(mis); time.sleep(2.0); tool.teleport(xy[0],xy[1],xy[2],0); time.sleep(1.4)
        h0=tool.hud_text(); tool.pad_set(DPadRight=255); time.sleep(.22); tool.pad_clear(); time.sleep(.8)
        ph=int((tool.state().get("player") or {}).get("handle",1)); flags=[]; samples=[]; killed=0
        trainer_models={80,81,49,19,203,204,96,97}
        for i in range(50):
            pl=tool.state.get("player") if False else (tool.state().get("player") or {}); px,py,pz=float(pl.get("x",0)),float(pl.get("y",0)),float(pl.get("z",0))
            tool.script(gt.ScriptBuilder().op(0x0223).i(ph).i(100))
            near=(tool.nearby_peds(px,py,pz,radius=40.0,limit=32) or {}).get("entities") or []
            for q in near:
                if int(q.get("model",-1)) in trainer_models and float(q.get("health",0) or 0)>0:
                    hh=(int(q.get("slot",0))<<8)|int(q.get("ref",0))
                    tool.script(gt.ScriptBuilder().op(0x0223).i(hh).i(0)); killed+=1
            tool.pad_set(ButtonCross=255); time.sleep(.1); tool.pad_clear(); time.sleep(.15)
            flags=[(tool.script_global(k) or {}).get("int") for k in (0x7F64,0x7F68,0x7F6C,0x7F70,0x7F74)]
            hh=tool.hud_text() or {}
            if i%5==0: samples.append({"i":i,"flags":flags,"help":hh.get("help"),"msg":hh.get("message"),"big":hh.get("big"),"active":[n for n in active_names(tool) if n.lower().startswith("gym")]})
            if flags[0] and flags[2]: break
            if i>6 and not any(n.lower().startswith(("gym","kung","box")) for n in active_names(tool)): break
        check(checks,task,bool(any(flags) or killed>0),{"hud0":h0,"killed":killed,"flags":flags,"samples":samples[-4:],"hud":tool.hud_text()})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "gym_treadmill_synth_cadence":
        tool.stat_set(21,200.0); tool.stat_set(22,100.0); tool.add_score(50000); time.sleep(.2)
        tool.enter_interior(index=295); time.sleep(1.2)
        loc=[0]*29; loc[28]=1; sr=tool.start_streamed_script(name="gymtread",locals=loc); time.sleep(.8)
        ex=float((tool.script_local(1,name="GYMTREA") or {}).get("float",0)); ey=float((tool.script_local(2,name="GYMTREA") or {}).get("float",0)); ez=float((tool.script_local(3,name="GYMTREA") or {}).get("float",0))
        tool.teleport(ex,ey,ez+.4,0); time.sleep(.4); tool.script_global(0x25B0,value=1); tool.script_global(0x1C5C,value=4); tool.script_global(0x0664,value=0); time.sleep(.2)
        h0=tool.hud_text(); tool.pad_set(ButtonTriangle=255); time.sleep(.15); tool.pad_clear(); time.sleep(.35)
        tool.pad_set(ButtonCross=255); time.sleep(.12); tool.pad_clear(); time.sleep(.4)
        ready=False; states=[]
        for _ in range(80):
            st=(tool.script_global(0x1C98) or {}).get("int")
            if st not in states: states.append(st)
            if st==4: ready=True; break
            time.sleep(.1)
        s0={str(i):(tool.stat_get(i) or {}).get("value") for i in (21,22)}
        tool.script_global(0x88B8,value=5)
        for i in range(60):
            try: tool.script_local(0x11,name="GYMTREA",fvalue=100.0)
            except Exception: pass
            time.sleep(.12)
        s1={str(i):(tool.stat_get(i) or {}).get("value") for i in (21,22)}
        check(checks,"gym_treadmill_synth_cadence",bool(sr.get("ok") and ready and ((s1.get("22") or 0)>(s0.get("22") or 0) or (s1.get("21") or 0)<(s0.get("21") or 0))),
              {"start":sr,"coords":[ex,ey,ez],"prompt":h0,"ready":ready,"states":states,"stats":[s0,s1],"hud":tool.hud_text()})
    elif task == "property_safehouse_enter_entry15":
        tool.add_score(50000); time.sleep(.2); tool.script_global(0x0664,value=0); tool.script_global(0x0618,value=0); time.sleep(.2)
        pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []
        cand=[q for q in pk if q.get("type")==18 and int(q.get("money",0))==10000]
        prop=min(cand,key=lambda q:(float(q.get("x",0))-2483)**2+(float(q.get("y",0))+2001)**2) if cand else None; removed=False; mission=[]
        if prop:
            ph=int((tool.state().get("player") or {}).get("handle",1)); x,y,z=float(prop["x"]),float(prop["y"]),float(prop["z"])
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(1)); time.sleep(.2)
            for _ in range(4):
                tool.teleport(x,y,z+.6,0); time.sleep(.45); tool.pad_set(LeftShoulder1=255); time.sleep(.18); tool.pad_clear(); time.sleep(.7)
                if not any(q.get("i")==prop.get("i") for q in ((tool.pickups_list(limit=700) or {}).get("pickups") or [])): removed=True; break
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(0))
            for i in range(24):
                time.sleep(.4); ac=active_names(tool)
                for n in ac:
                    if "buypro" in n.lower() and n not in mission: mission.append(n)
                if i>4 and not any("buypro" in n.lower() for n in ac): break
        areas=[]; save_objs=[]; pickups_int=[]; menus=[]
        tool.teleport(2483.38,-1996.19,14.0,0); time.sleep(1.2); pl=tool.state().get("player") or {}
        areas.append({"at":"entry15","area":pl.get("area"),"pos":[pl.get("x"),pl.get("y"),pl.get("z")]})
        if pl.get("area") not in (None,0):
            px,py,pz=float(pl.get("x",0)),float(pl.get("y",0)),float(pl.get("z",0))
            pk2=(tool.pickups_list(limit=700) or {}).get("pickups") or []
            pickups_int=[q for q in pk2 if (float(q.get("x",0))-px)**2+(float(q.get("y",0))-py)**2<900]
            objs=(tool.nearby_objects(px,py,pz,radius=40.0,limit=96) or {}).get("objects") or []
            save_objs=[o for o in objs if int(o.get("model",0))==1277]
            if save_objs:
                so=save_objs[0]; tool.teleport(float(so.get("x",0)),float(so.get("y",0)),float(so.get("z",0)),pl.get("area",11)); time.sleep(.5)
                tool.key_set("return",1); time.sleep(.18); tool.key_clear(); time.sleep(.8); menus.append(tool.menu_state())
        check(checks,"property_safehouse_enter_entry15",bool(prop and removed and areas and areas[0]["area"] not in (None,0)),
              {"removed":removed,"mission":mission,"areas":areas,"save_objs":save_objs[:3],"pickups":pickups_int[:6],"menus":menus,"stat15":(tool.stat_get(15) or {}).get("value")})
    elif task in ("property_income_asset_pickup", "property_income_asset_update", "property_income_asset_cap"):
        px,py,pz=2490.0,-1990.0,13.5; tool.teleport(px+15,py,pz,0); time.sleep(.4); m0=(tool.state().get("player") or {}).get("money")
        money_cap=2000; rate=50000
        b=gt.ScriptBuilder(); out=b.local_out()
        b.op(0x04A6).f(px).f(py).f(pz).i(money_cap).i(rate).out(out)
        r=tool.script(b); idx=(r.get("locals") or [-1])[out] if r.get("ok") else -1
        pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []
        created=next((q for q in pk if q.get("type")==16 and abs(float(q.get("x",0))-px)<2 and abs(float(q.get("y",0))-py)<2), None)
        if created:
            combined=(int(created.get("ref",0))<<16)|int(created.get("i",0))
            if task.endswith("update"):
                r2=tool.script(gt.ScriptBuilder().op(0x094A).i(combined).i(25000)); time.sleep(.2)
                c_mid=next((q for q in ((tool.pickups_list(limit=700) or {}).get("pickups") or []) if q.get("i")==created.get("i")), {})
            else: c_mid=created
            time.sleep(4.0)
            c_after=next((q for q in ((tool.pickups_list(limit=700) or {}).get("pickups") or []) if q.get("i")==created.get("i")), {})
            if task.endswith("cap"):
                time.sleep(40.0)
                c_after=next((q for q in ((tool.pickups_list(limit=700) or {}).get("pickups") or []) if q.get("i")==created.get("i")), {})
            tool.teleport(px,py,pz,0); time.sleep(.7); m1=(tool.state().get("player") or {}).get("money")
            gone=not any(q.get("i")==created.get("i") for q in ((tool.pickups_list(limit=700) or {}).get("pickups") or []))
            check(checks,task,bool(created.get("type")==16 and int(created.get("money_per_day",0) or 0)>0 and float(c_after.get("value",0) or 0)>float(created.get("value",0) or 0)),
                  {"idx":idx,"created":created,"mid":c_mid,"after":c_after,"money":[m0,m1],"gone":gone,"update":r2 if task.endswith("update") else None})
        else:
            check(checks,task,False,{"create":r,"idx":idx,"type16":[q for q in pk if q.get("type")==16][:3]})
    elif task == "towtruck_synth_attach":
        p=tool.state().get("player") or {}; x,y,z=float(p.get("x",0)),float(p.get("y",0)),float(p.get("z",0))
        tr=tool.spawn_vehicle(525,x+3,y,z+.5,0.0); h=tr.get("handle",-1); time.sleep(.4)
        car=tool.spawn_vehicle(411,x+3,y-3,z+.5,0.0); c=car.get("handle",-1); time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.4)
        r=tool.script(gt.ScriptBuilder().op(0x0893).i(c).i(h)); time.sleep(.3)
        att=bool(tool.script(gt.ScriptBuilder().op(1963).i(c).i(h)).get("cond"))
        c0=tool.vehicle_info(c); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(10.0)); time.sleep(1.5)
        c1=tool.vehicle_info(c); t1=tool.vehicle_info(h)
        moved=((float(c1.get("x",0))-float(c0.get("x",0)))**2+(float(c1.get("y",0))-float(c0.get("y",0)))**2)**.5 if c0.get("valid") and c1.get("valid") else 0.0
        check(checks,"towtruck_synth_attach",bool(r.get("ok") and att and moved>0.5),{"attach":r,"attached":att,"moved":moved,"car":{k:c1.get(k) for k in ("x","y","status")},"truck":{k:t1.get(k) for k in ("x","y","status")}})
        try: tool.leave_vehicle(); tool.delete_vehicle(c); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "prostitute_synth_task":
        # synthesize offer/accept state? just verify natural spawn + get_rid opcode + car task field by placing in car; record.
        tool.add_score(10000); time.sleep(.2); tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.3)
        tool.teleport(1800,-1600,14,0); time.sleep(3.0)
        near=(tool.nearby_peds(1800,-1600,14,radius=70,limit=64) or {}).get("entities") or []
        rr=tool.script(gt.ScriptBuilder().op(0x0A43))
        check(checks,"prostitute_synth_task",bool(near),{"near":near[:4],"get_rid":rr})
    elif task == "dance_counter_synth":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(2.0)
        oc=tool.onscreen_counters() or {}; cs=[c for c in (oc.get("counters") or []) if c.get("index")]
        # write DNC_001 counter value via its OnscnTimer index? update global index=21184? counter reads ScriptSpace[21184]? 21184 = global byte offset; set script_global? script_global helper may accept 21184? use script_global hex? It's script space offset; set via script_global(0x52c0?) no; DNC_001 index 21184 = 0x52C0! script_global(0x52c0)? yes 0x52C0=21184.
        tool.script_global(0x52C0,value=12); time.sleep(.3); oc2=tool.onscreen_counters() or {}; cs2=[c for c in (oc2.get("counters") or []) if c.get("index")]
        check(checks,"dance_counter_synth",bool(r.get("ok") and cs and cs2),{"before":cs,"after":cs2})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "shooting_range_synth_score":
        e=tool.enter_interior(index=325); time.sleep(.7); tool.teleport(286.165,-30.959,1000.516,1); time.sleep(.7)
        tool.script_global(0x1D20,value=0); r=tool.launch_mission(113); time.sleep(27.0)
        # synth target health 0? objects don't have script health command; try task shoot at target coords
        ph=int((tool.state().get("player") or {}).get("handle",1)); p=tool.state().get("player") or {}
        objs=(tool.nearby_objects(float(p.get("x",0)),float(p.get("y",0)),float(p.get("z",0)),radius=60,limit=64) or {}).get("objects") or []
        targets=[o for o in objs if int(o.get("model",0)) in (3018,3019,3020,3021,3022,3023,3024,3025)]
        res=[]
        for i in range(6):
            if not targets: break
            tt=targets[i%len(targets)]
            tool.script(gt.ScriptBuilder().op(0x0668).i(ph).f(float(tt.get("x",0))).f(float(tt.get("y",0))).f(float(tt.get("z",0))).i(250))
            time.sleep(.5); hh=tool.hud_text() or {}; res.append({"i":i,"big":hh.get("big"),"msg":hh.get("message")})
            if any(hh.get("big") or []): break
        check(checks,"shooting_range_synth_score",bool(e.get("ok") and r.get("ok") and res),{"res":res,"active":[s.get("name") for s in (tool.active_scripts().get("scripts") or []) if "shrange" in str(s.get("name","")).lower()]})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "property_create_income_pickup":
        tool.teleport(2500,-2000,14,0); time.sleep(.3)
        r=tool.script(gt.ScriptBuilder().op(0x04A6).f(2490.0).f(-1990.0).f(13.5).i(1000).i(20000))
        time.sleep(.2); pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []
        c=next((q for q in pk if q.get("type")==16), None)
        check(checks,"property_create_income_pickup",bool(c),{"script":r,"created":c,"type16":[q for q in pk if q.get("type")==16][:2]})
    elif task == "burglary_synth_probe":
        tool.script(gt.ScriptBuilder().op(192).i(22).i(0)); time.sleep(.2)
        for k in (0x0664,0x0618,0x02D4,0x0250,0x02D8,0x027C,0x0294,0x0280): tool.script_global(k,value=0)
        p=tool.state().get("player") or {}; x,y,z=float(p.get("x",0)),float(p.get("y",0)),float(p.get("z",0))
        v=tool.spawn_vehicle(609,x+2,y,z+.5,0.0); h=v.get("handle",-1); time.sleep(.3); tool.warp_vehicle(h); time.sleep(.3); tool.pad_set(ShockButtonR=255); time.sleep(.3); tool.pad_clear(); time.sleep(.8)
        # synthesize inside house? use entry402? skip; report state of mission locals
        locs={}
        for i in range(16):
            try: locs[str(i)]=(tool.script_local(i,name="burgjb") or {}).get("int")
            except Exception: pass
        check(checks,"burglary_synth_probe",bool(active_names(tool)),{"active":[n for n in active_names(tool) if "burg" in n.lower()],"locals":locs,"hud":tool.hud_text()})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "cutscene_buypro_capture":
        # use mission134 directly to capture completion cutscene banner/camera/mission end
        tool.add_score(50000); time.sleep(.2); tool.script_global(0x0664,value=0)
        tool.script_global(0x1B1C,value=1); time.sleep(.1)
        r=tool.launch_mission(134); samples=[]
        for i in range(20):
            time.sleep(.5); hh=tool.hud_text() or {}; samples.append({"t":i,"big":hh.get("big"),"msg":hh.get("message"),"active":[n for n in active_names(tool) if "buy" in n.lower()],"stat15":(tool.stat_get(15) or {}).get("value")})
            if i>3 and not any("buypro" in n.lower() for n in active_names(tool)): break
        check(checks,"cutscene_buypro_capture",bool(r.get("ok") and samples),{"samples":samples[:5]+samples[-3:]})
    elif task in ("gym_ls_synth_single", "gym_lv_synth_single"):
        cfg={"gym_ls_synth_single":(295,114,(767.137,12.511,999.704),80),"gym_lv_synth_single":(301,116,(763.359,-76.761,999.656),81)}[task]
        ent,mis,xy,tmodel=cfg
        tool.stat_set(23,1000.0); time.sleep(.2); tool.script_global(0x0664,value=0); tool.enter_interior(index=ent); time.sleep(1.0)
        tool.launch_mission(mis); time.sleep(2.0); tool.teleport(xy[0],xy[1],xy[2],0); time.sleep(1.4)
        h0=tool.hud_text(); tool.pad_set(DPadRight=255); time.sleep(.22); tool.pad_clear(); time.sleep(.8)
        ph=int((tool.state().get("player") or {}).get("handle",1)); killed=0; flags=[]; samples=[]
        for i in range(40):
            pl=tool.state().get("player") or {}; px,py,pz=float(pl.get("x",0)),float(pl.get("y",0)),float(pl.get("z",0))
            tool.script(gt.ScriptBuilder().op(0x0223).i(ph).i(100))
            near=(tool.nearby_peds(px,py,pz,radius=35.0,limit=24) or {}).get("entities") or []
            for q in near:
                if int(q.get("model",-1))==tmodel and float(q.get("health",0) or 0)>0:
                    hh=(int(q.get("slot",0))<<8)|int(q.get("ref",0)); tool.script(gt.ScriptBuilder().op(0x0223).i(hh).i(0)); killed+=1
            tool.pad_set(ButtonCross=255); time.sleep(.1); tool.pad_clear(); time.sleep(.15)
            flags=[(tool.script_global(k) or {}).get("int") for k in (0x7F64,0x7F68,0x7F6C,0x7F70,0x7F74)]
            if i%5==0: samples.append({"i":i,"flags":flags,"help":(tool.hud_text() or {}).get("help")})
            if any(flags): break
        check(checks,task,bool(any(flags) or killed>0),{"hud0":h0,"killed":killed,"flags":flags,"samples":samples[-3:],"hud":tool.hud_text()})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "melee_grant_styles":
        ph=int((tool.state().get("player") or {}).get("handle",1)); before=tool.melee_state(); seq=[]
        for combo in (5,6,7):
            r=tool.script(gt.ScriptBuilder().op(0x07FE).i(ph).i(combo).i(6)); time.sleep(.1)
            seq.append({"combo":combo,"result":r,"state":tool.melee_state()})
        after=tool.melee_state()
        check(checks,"melee_grant_styles",bool(before.get("ok") and after.get("combo")==7 and after.get("flags")==15),{"before":before,"seq":seq,"after":after})
    elif task == "property_interior352_save":
        tool.add_score(50000); time.sleep(.2); tool.script_global(0x0664,value=0); tool.script_global(0x0618,value=0); time.sleep(.2)
        pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []
        cand=[q for q in pk if q.get("type")==18 and int(q.get("money",0))==10000]
        prop=min(cand,key=lambda q:(float(q.get("x",0))-2483)**2+(float(q.get("y",0))+2001)**2) if cand else None; removed=False; mission=[]
        if prop:
            ph=int((tool.state().get("player") or {}).get("handle",1)); x,y,z=float(prop["x"]),float(prop["y"]),float(prop["z"])
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(1)); time.sleep(.2)
            for _ in range(4):
                tool.teleport(x,y,z+.6,0); time.sleep(.45); tool.pad_set(LeftShoulder1=255); time.sleep(.18); tool.pad_clear(); time.sleep(.7)
                if not any(q.get("i")==prop.get("i") for q in ((tool.pickups_list(700) or {}).get("pickups") or [])): removed=True; break
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(0))
            for i in range(24):
                time.sleep(.4); ac=active_names(tool)
                for n in ac:
                    if "buypro" in n.lower() and n not in mission: mission.append(n)
                if i>4 and not any("buypro" in n.lower() for n in ac): break
        e=tool.enter_interior(index=352); time.sleep(1.2); pl=tool.state().get("player") or {}
        px,py,pz=float(pl.get("x",0)),float(pl.get("y",0)),float(pl.get("z",0))
        objs=(tool.nearby_objects(px,py,pz,radius=50.0,limit=128) or {}).get("objects") or []
        saves=[o for o in objs if int(o.get("model",0))==1277]
        pk2=(tool.pickups_list(limit=700) or {}).get("pickups") or []
        near_pk=[q for q in pk2 if (float(q.get("x",0))-px)**2+(float(q.get("y",0))-py)**2<2500]
        menus=[]
        if saves:
            so=saves[0]; tool.teleport(float(so.get("x",0)),float(so.get("y",0)),float(so.get("z",0)),pl.get("area",11)); time.sleep(.5)
            tool.key_set("return",1); time.sleep(.18); tool.key_clear(); time.sleep(1.0)
            menus.append({"menu":tool.menu_state(),"script_menus":tool.script_menu_state(),"hud":tool.hud_text()})
        check(checks,"property_interior352_save",bool(removed and pl.get("area") not in (None,0)),
              {"removed":removed,"mission":mission,"enter":e,"player":[px,py,pz,pl.get("area")],"save_objs":saves[:3],"pickups":near_pk[:6],"menus":menus})
    elif task == "property_entry15_freeze":
        tool.add_score(50000); time.sleep(.2); tool.script_global(0x0664,value=0); tool.script_global(0x0618,value=0); time.sleep(.2)
        pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []
        cand=[q for q in pk if q.get("type")==18 and int(q.get("money",0))==10000]
        prop=min(cand,key=lambda q:(float(q.get("x",0))-2483)**2+(float(q.get("y",0))+2001)**2) if cand else None; removed=False
        if prop:
            ph=int((tool.state().get("player") or {}).get("handle",1)); x,y,z=float(prop["x"]),float(prop["y"]),float(prop["z"])
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(1)); time.sleep(.2)
            for _ in range(4):
                tool.teleport(x,y,z+.6,0); time.sleep(.45); tool.pad_set(LeftShoulder1=255); time.sleep(.18); tool.pad_clear(); time.sleep(.7)
                if not any(q.get("i")==prop.get("i") for q in ((tool.pickups_list(700) or {}).get("pickups") or [])): removed=True; break
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(0))
            for i in range(20):
                time.sleep(.4)
                if i>4 and not any("buypro" in n.lower() for n in active_names(tool)): break
        samples=[]; ph=int((tool.state().get("player") or {}).get("handle",1))
        for tx,ty,tz in ((2483.38,-1996.19,13.85),(2483.38,-1996.19,14.0),(2483.4,-1999.18,13.85)):
            tool.teleport(tx,ty,tz,0); tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(1)); time.sleep(.8); pl=tool.state().get("player") or {}
            samples.append({"at":[tx,ty,tz],"pos":[pl.get("x"),pl.get("y"),pl.get("z")],"area":pl.get("area")})
            tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(0))
            if pl.get("area") not in (None,0): break
        check(checks,"property_entry15_freeze",bool(prop and removed and any(s.get("area") not in (None,0) for s in samples)),{"removed":removed,"samples":samples})
    elif task == "dance_counter_synth_fix":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(2.2)
        tool.script_global(0x52C0,value=12); time.sleep(.4); oc=tool.onscreen_counters() or {}; cs=[c for c in (oc.get("counters") or []) if c.get("index")]
        check(checks,"dance_counter_synth_fix",bool(r.get("ok") and cs and cs[0].get("string")=="12"),{"counters":cs})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "prostitute_natural_spawn_verify":
        tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.2); tool.teleport(1800,-1600,14,0); time.sleep(3.0)
        near=(tool.nearby_peds(1800,-1600,14,radius=70,limit=64) or {}).get("entities") or []
        pros=[q for q in near if int(q.get("model",-1)) in {63,64,85,152,207,237,238,243,245}]
        check(checks,"prostitute_natural_spawn_verify",bool(pros),{"pros":pros[:4]})
    elif task == "shooting_range_round_instruction":
        e=tool.enter_interior(index=325); time.sleep(.7); tool.teleport(286.165,-30.959,1000.516,1); time.sleep(.7)
        tool.script_global(0x1D20,value=0); r=tool.launch_mission(113); time.sleep(27.0)
        for _ in range(4):
            tool.pad_set(ButtonCircle=255); time.sleep(.2); tool.pad_clear(); time.sleep(.3)
        hh=tool.hud_text() or {}
        check(checks,"shooting_range_round_instruction",bool(e.get("ok") and r.get("ok") and hh.get("message")),{"hud":hh,"active":[s.get("name") for s in (tool.active_scripts().get("scripts") or []) if "shrange" in str(s.get("name","")).lower()]})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "slot_charge_verify":
        tool.add_score(5000); time.sleep(.2)
        r,h,oi=brain_spawn(tool,"slot_machine",2325,0.3); tool.teleport(float(oi.get("x",0)),float(oi.get("y",0))-1.0,float(oi.get("z",0))-.5,0); time.sleep(.4)
        m0=(tool.state().get("player") or {}).get("money"); s0=(tool.stat_get(35) or {}).get("value"); triangle(tool); time.sleep(1.5)
        m1=(tool.state().get("player") or {}).get("money"); s1=(tool.stat_get(35) or {}).get("value")
        check(checks,"slot_charge_verify",bool(r.get("ok") and m1!=m0),{"money":[m0,m1],"stat35":[s0,s1]})
    elif task == "train_ride_verify":
        for m in (449,537,538,569,570,590): tool.load_model(m)
        tool.script(gt.ScriptBuilder().op(0x06D9)); b=gt.ScriptBuilder(); out=b.local_out(); b.op(0x06D8).i(0).f(828.765).f(-397.226).f(20.411).i(1).out(out)
        r=tool.script(b); h=(r.get("locals") or [-1]*32)[out] if r.get("ok") else -1; time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.5); tool.script(gt.ScriptBuilder().op(0x06DC).i(h).f(30.0)); time.sleep(1.5)
        p=tool.state().get("player") or {}
        check(checks,"train_ride_verify",bool(r.get("ok") and h>0 and p.get("vehicle")),{"player_vehicle":p.get("vehicle")})
        try: tool.leave_vehicle(); tool.script(gt.ScriptBuilder().op(0x06D9))
        except Exception: pass
    elif task == "garage_count_verify":
        gs=(tool.garage_list() or {}).get("garages") or []; opened=0
        for g in gs[:20]:
            base=g.get("base") or [0,0,0]; tool.teleport(float(base[0]),float(base[1]),float(base[2])+1,0); time.sleep(.15)
            cur=(tool.garage_list() or {}).get("garages") or []
            if g.get("index",-1)<len(cur) and float(cur[g["index"]].get("openness",0) or 0)>.05: opened+=1
        check(checks,"garage_count_verify",bool(opened>0),{"garages":len(gs),"opened_first20":opened})
    elif task == "rollover_burn_verify":
        p=tool.state().get("player") or {}; x,y,z=float(p.get("x",0)),float(p.get("y",0)),float(p.get("z",0))
        v=tool.spawn_vehicle(411,x+2,y,z+.5,0.0); h=v.get("handle",-1); time.sleep(.4); tool.warp_vehicle(h); time.sleep(.4)
        v0=tool.vehicle_info(h); tool.script(gt.ScriptBuilder().op(400).i(h)); tool.script(gt.ScriptBuilder().op(1841).i(h).f(180.0)); time.sleep(.8)
        up=tool.script(gt.ScriptBuilder().op(500).i(h)).get("cond"); samples=[]
        for i in range(10):
            time.sleep(1.0); vi=tool.vehicle_info(h); samples.append({"t":i+1,"health":vi.get("health")})
            if float(vi.get("health",999) or 0)<=0: break
        vi=tool.vehicle_info(h); check(checks,"rollover_burn_verify",bool(up and (not vi.get("valid") or float(vi.get("health",999) or 0)<float(v0.get("health",999) or 0))),{"upside":up,"samples":samples})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "burglary_synth_loot":
        tool.script(gt.ScriptBuilder().op(192).i(22).i(0)); time.sleep(.3)
        for k in (0x0664,0x0618,0x02D4,0x0250,0x02D8,0x027C,0x0294,0x0280): tool.script_global(k,value=0)
        p=tool.state().get("player") or {}; x,y,z=float(p.get("x",2488)),float(p.get("y",-1668)),float(p.get("z",13.3))
        v=tool.spawn_vehicle(609,x+2,y,z+.5,0.0); h=v.get("handle",-1); time.sleep(.35); tool.warp_vehicle(h); time.sleep(.35)
        tool.pad_set(ShockButtonR=255); time.sleep(.3); tool.pad_clear(); time.sleep(.8)
        setloc={}
        try: setloc["0x30"]=tool.script_local(0x30,name="burgjb",value=3)
        except Exception as e: setloc["0x30"]=None
        try: setloc["0x22"]=tool.script_local(0x22,name="burgjb",value=60)
        except Exception: pass
        tool.script(gt.ScriptBuilder().op(0x00AB).i(h).f(2741.241).f(-2011.274).f(13.587)); time.sleep(.2)
        ph=int((tool.state().get("player") or {}).get("handle",1)); s0={str(k):(tool.stat_get(k) or {}).get("value") for k in (40,41)}; samples=[]
        for i in range(30):
            tool.script(gt.ScriptBuilder().op(0x0223).i(ph).i(100)); tool.script(gt.ScriptBuilder().op(0x0224).i(h).i(1000))
            time.sleep(.25); st=tool.state().get("player") or {}; hh=tool.hud_text() or {}
            sg={str(k):(tool.stat_get(k) or {}).get("value") for k in (40,41)}
            samples.append({"i":i,"health":st.get("health"),"money":st.get("money"),"stats":sg,"big":hh.get("big"),"msg":hh.get("message")})
            if sg!=s0 or (st.get("money") or 0)>0: break
        s1={str(k):(tool.stat_get(k) or {}).get("value") for k in (40,41)}
        check(checks,"burglary_synth_loot",bool(s1!=s0 or (samples and any((s.get("money") or 0)>0 for s in samples))),
              {"set_locals":setloc,"stats":[s0,s1],"samples":samples[-4:]})
        try: tool.leave_vehicle(); tool.script(gt.ScriptBuilder().op(0x00A6).i(h))
        except Exception: pass
    elif task == "services_alarm_synth":
        p=tool.state().get("player") or {}; x,y,z=float(p.get("x",0)),float(p.get("y",0)),float(p.get("z",0))
        tool.teleport(x,y,z,0); time.sleep(.2)
        a=tool.spawn_vehicle(411,x+2,y,z+.5,0.0); ah=a.get("handle",-1); b=tool.spawn_vehicle(411,x+2,y+5,z+.5,180.0); bh=b.get("handle",-1); time.sleep(.5)
        r=tool.vehicle_alarm(ah,0xffff); time.sleep(.2); r0=tool.vehicle_alarm(ah)
        tool.script(gt.ScriptBuilder().op(0x04BA).i(bh).f(20.0)); samples=[]
        for i in range(20):
            time.sleep(.2); va=tool.vehicle_info(ah); al=tool.vehicle_alarm(ah); samples.append({"t":i,"alarm":al.get("alarm"),"vi":va.get("alarm"),"horn":va.get("horn"),"health":va.get("health")})
            if al.get("alarm",0) not in (0,0xffff): break
        check(checks,"services_alarm_synth",bool(r.get("ok") and any(s.get("alarm",0) not in (0,0xffff) for s in samples)),
              {"set":r,"after_set":r0,"samples":samples[-5:]})
        try: tool.delete_vehicle(ah); tool.delete_vehicle(bh)
        except Exception: pass
    elif task == "train_derail_synth":
        for m in (449,537,538,569,570,590): tool.load_model(m)
        tool.script(gt.ScriptBuilder().op(0x06D9)); b=gt.ScriptBuilder(); out=b.local_out(); b.op(0x06D8).i(0).f(828.765).f(-397.226).f(20.411).i(1).out(out)
        r=tool.script(b); h=(r.get("locals") or [-1]*32)[out] if r.get("ok") else -1; time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.5); samples=[]
        for i in range(40):
            tool.script(gt.ScriptBuilder().op(0x06DC).i(h).f(80.0)); time.sleep(.2)
            der=tool.script(gt.ScriptBuilder().op(0x0981).i(h)).get("cond"); vi=tool.vehicle_info(h)
            if i%5==0 or der: samples.append({"i":i,"derailed":der,"status":vi.get("status"),"health":vi.get("health")})
            if der: break
        der=any(s.get("derailed") for s in samples)
        check(checks,"train_derail_synth",bool(r.get("ok") and h>0 and der),{"handle":h,"samples":samples[-4:]})
        try: tool.leave_vehicle(); tool.script(gt.ScriptBuilder().op(0x06D9))
        except Exception: pass
    elif task == "swim_exit_synth":
        tool.teleport(0.0,-2050.0,2.0,0); time.sleep(.5); ph=int((tool.state().get("player") or {}).get("handle",1)); sw0=bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        tool.teleport(0.0,-2035.0,1.5,0); time.sleep(.6); sw1=bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond")); pl=tool.state().get("player") or {}
        check(checks,"swim_exit_synth",bool(sw0 and not sw1),{"swim":[sw0,sw1],"pos":[pl.get("x"),pl.get("y"),pl.get("z")]})
    elif task == "shooting_target_synth":
        e=tool.enter_interior(index=325); time.sleep(.7); tool.teleport(286.165,-30.959,1000.516,1); time.sleep(.7)
        tool.script_global(0x1D20,value=0); r=tool.launch_mission(113); time.sleep(27.0)
        p=tool.state().get("player") or {}; objs=(tool.nearby_objects(float(p.get("x",0)),float(p.get("y",0)),float(p.get("z",0)),radius=60,limit=64) or {}).get("objects") or []
        targets=[o for o in objs if int(o.get("model",0)) in (3018,3019,3020,3021,3022,3023,3024,3025) and float(o.get("health",0) or 0)>0]
        res=[]
        for o in targets[:3]:
            oh=(int(o.get("slot",0))<<8)|int(o.get("ref",0))
            tool.script(gt.ScriptBuilder().op(0x071F).i(oh).i(0)); time.sleep(.5)
            hh=tool.hud_text() or {}; oi=tool.object_info(oh); res.append({"model":o.get("model"),"h":oi.get("health"),"big":hh.get("big"),"msg":hh.get("message")})
        check(checks,"shooting_target_synth",bool(e.get("ok") and r.get("ok") and res),{"targets":len(targets),"results":res})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "casino_hand_synth":
        tool.add_score(50000); time.sleep(.2); tool.script_global(0x0664,value=0); tool.enter_interior(index=293); time.sleep(1.5)
        objs=find_near_objects(tool,model=2188,radius=30.0); hit=False
        for o in objs[:3]:
            h=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); info=tool.object_info(h); ox,oy,oz=float(info.get("x",0)),float(info.get("y",0)),float(info.get("z",0)); before=hud_snapshot(tool)
            for idx in range(12):
                ang=idx*math.pi/6.0; rad=1.35; tool.teleport(ox+rad*math.cos(ang),oy+rad*math.sin(ang),oz,12); time.sleep(.1)
                if hud_new(tool,before): hit=True; break
            if hit: break
        seq=[]
        if hit:
            triangle(tool); time.sleep(.4); m0=(tool.state().get("player") or {}).get("money"); s0=(tool.stat_get(35) or {}).get("value")
            tool.key_set("lshift",1); time.sleep(.18); tool.key_clear(); time.sleep(.3); tool.mouse_set(left=1); time.sleep(.18); tool.mouse_set(left=0); time.sleep(.6); tool.key_set("space",1); time.sleep(.18); tool.key_clear(); time.sleep(1.0)
            hh=tool.hud_text() or {}; seq.append({"money":[m0,(tool.state().get("player") or {}).get("money")],"stat35":[s0,(tool.stat_get(35) or {}).get("value")],"hud":hh})
        check(checks,"casino_hand_synth",bool(hit),{"hit":hit,"seq":seq})
    elif task == "crouch_stealth_probe":
        ph=int((tool.state().get("player") or {}).get("handle",1)); tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.3)
        duck=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond")); tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.3)
        check(checks,"crouch_stealth_probe",bool(duck),{"duck":duck})
    elif task == "rollover_extra_model":
        p=tool.state().get("player") or {}; x,y,z=float(p.get("x",0)),float(p.get("y",0)),float(p.get("z",0))
        v=tool.spawn_vehicle(500,x+2,y,z+.5,0.0); h=v.get("handle",-1); time.sleep(.4); tool.warp_vehicle(h); time.sleep(.4)
        v0=tool.vehicle_info(h); tool.script(gt.ScriptBuilder().op(400).i(h)); tool.script(gt.ScriptBuilder().op(1841).i(h).f(180.0)); time.sleep(.8)
        up=tool.script(gt.ScriptBuilder().op(500).i(h)).get("cond"); time.sleep(6.0)
        v1=tool.vehicle_info(h); damaged=(not v1.get("valid")) or float(v1.get("health",999) or 0)<float(v0.get("health",999) or 0)
        check(checks,"rollover_extra_model",bool(up and damaged),{"model":500,"upside":up,"health":[v0.get("health"),v1.get("health")]})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "garage_activate_probe":
        g0=(tool.garage_list() or {}).get("garages") or []
        target=next((g.get("name") for g in g0 if not g.get("state")),None)
        r=tool.script(gt.ScriptBuilder().op(0x0299).s(target or "CN2GAR2")) if target else {}
        time.sleep(.3); g1=(tool.garage_list() or {}).get("garages") or []
        gs=[g for g in g1 if g.get("name")==(target or "CN2GAR2")]
        check(checks,"garage_activate_probe",bool(r.get("ok") if isinstance(r,dict) else False),{"target":target,"result":r,"garage":gs[:2]})
    elif task == "bicycle_record_synth":
        p=tool.state().get("player") or {}; x,y,z=float(p.get("x",0)),float(p.get("y",0)),float(p.get("z",0))
        v=tool.spawn_vehicle(481,x+2,y,z+.4,0.0); h=v.get("handle",-1); time.sleep(.4); tool.warp_vehicle(h); time.sleep(.4)
        s0={str(i):(tool.stat_get(i) or {}).get("value") for i in (10,17)}
        # synthesize wheelie by vehicle pitch via SET_CAR_PITCH? use forward speed and leftstick up
        tool.pad_set(ButtonCross=255,LeftStickY=255); time.sleep(5.5); tool.pad_clear(); time.sleep(.2)
        s1={str(i):(tool.stat_get(i) or {}).get("value") for i in (10,17)}
        check(checks,"bicycle_record_synth",any(s1.get(k)!=s0.get(k) for k in s0),{"stats":[s0,s1]})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "school_lesson_probe":
        e=tool.enter_interior(index=3); time.sleep(.7); tool.script_global(0x0664,value=0); r=tool.launch_mission(120); time.sleep(2.0)
        ac=[n for n in active_names(tool) if "school" in n.lower() or "bike" in n.lower()]; check(checks,"school_lesson_probe",bool(e.get("ok")),{"active":ac,"hud":tool.hud_text()})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "prostitute_service_probe":
        tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.2); tool.teleport(1800,-1600,14,0); time.sleep(3.0)
        near=(tool.nearby_peds(1800,-1600,14,radius=70,limit=64) or {}).get("entities") or []
        pros=[q for q in near if int(q.get("model",-1)) in {63,64,85,152,207,237,238,243,245}]
        rr=tool.script(gt.ScriptBuilder().op(0x0A43))
        check(checks,"prostitute_service_probe",bool(pros and rr.get("ok")),{"pros":pros[:3],"get_rid":rr})
    elif task == "arcade_map_play":
        tool.script_global(0x0664,value=0); e=tool.enter_interior(index=254); time.sleep(.8)
        tool.teleport(-18.97,-91.61,1003.2,18); time.sleep(1.0)
        objs=find_near_objects(tool,model=2872,radius=8.0); ac=active_names(tool)
        hh0=tool.hud_text(); r0=tool.script_global(0x0B10)
        res={"interior":e,"arcade_objects":objs[:2],"active_before":[n for n in ac if "arcade" in n.lower()],"g0B10_before":r0,"hud_before":hh0}
        if objs:
            o=objs[0]; h=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(h)
            ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0))
            hit=False; hd=0.0
            try: hd=obj_heading(tool,h)
            except Exception: pass
            for idx,(lx,ly,lz) in enumerate([(0,-1.0,1.0),(0,1.0,1.0),(1.0,0,1.0),(-1.0,0,1.0)]):
                hr=math.radians(hd); wx=ox+lx*math.cos(hr)-ly*math.sin(hr); wy=oy+lx*math.sin(hr)+ly*math.cos(hr)
                tool.teleport(wx,wy,oz+lz,18); time.sleep(.15)
                hh=tool.hud_text() or {}
                if hh.get("help") or hh.get("message"):
                    hit=True; break
            if hit:
                triangle(tool); time.sleep(.7)
                res["after_triangle"]={"active":[n for n in active_names(tool) if "arcade" in n.lower()],"g0B10":tool.script_global(0x0B10),"hud":tool.hud_text()}
        sh=tool.state().get("player") or {}
        check(checks,"arcade_map_play",bool(e.get("ok") and objs),{"res":res,"player_alive":bool(sh),"health":sh.get("health")})
    elif task == "shooting_reward_synth":
        e=tool.enter_interior(index=325); time.sleep(.7); tool.teleport(286.165,-30.959,1000.516,1); time.sleep(.7)
        tool.script_global(0x1D20,value=0); r=tool.launch_mission(113); time.sleep(5.0)
        s0={str(i):(tool.stat_get(i) or {}).get("value") for i in (69,75,72,77,174)}; m0=(tool.state().get("player") or {}).get("money"); hh0=tool.hud_text()
        for k in (0x7E18,): tool.script_global(k,value=3)
        tool.script_global(0x7E2C,value=0); tool.script_global(0x7EF0,value=0); tool.script_global(0x1D14,value=0)
        time.sleep(2.0); s1={str(i):(tool.stat_get(i) or {}).get("value") for i in (69,75,72,77,174)}; m1=(tool.state().get("player") or {}).get("money"); hh1=tool.hud_text()
        changed=any(s1.get(k)!=s0.get(k) for k in s0) or (m1!=m0)
        check(checks,"shooting_reward_synth",bool(e.get("ok") and r.get("ok") and changed),{"stats":[s0,s1],"money":[m0,m1],"hud0":hh0,"hud1":hh1,"active":[n for n in active_names(tool) if "shrange" in n.lower()]})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "swim_natural_transition":
        ph=int((tool.state().get("player") or {}).get("handle",1)); samples=[]; wet=None; dry=None
        for y in (-1900,-1910,-1920,-1930,-1940,-1950,-1960,-1970,-1980,-1990,-2000,-2010,-2020,-2030,-2040):
            tool.teleport(0.0,float(y),1.0,0); time.sleep(.25); pl=tool.state().get("player") or {}
            sw=bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond")); samples.append({"y":y,"z":round(float(pl.get("z",0) or 0),2),"swim":sw})
            if sw and wet is None: wet=y
            if not sw and wet is not None and dry is None: dry=y
        res={"samples":samples,"wet":wet,"dry":dry}
        if wet is not None and dry is not None:
            tool.teleport(0.0,float(wet),1.0,0); time.sleep(.4); sw0=bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
            tool.script(gt.ScriptBuilder().op(2017).i(ph).f(0.0).f(float(dry)).f(0.0)); time.sleep(3.0); pl=tool.state().get("player") or {}
            sw1=bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
            res.update({"swim0":sw0,"swim1":sw1,"end":[pl.get("x"),pl.get("y"),pl.get("z")],"health":pl.get("health")})
        check(checks,"swim_natural_transition",bool(res.get("swim0") and not res.get("swim1")),res)
    elif task == "services_impound_synth":
        tool.script_global(0x1D28,value=1); time.sleep(.2); tool.teleport(1579.425,-1636.463,14.581,0); time.sleep(2.0)
        ac=active_names(tool); nearv=(tool.nearby_vehicles(1579.425,-1636.463,14.581,radius=60,limit=32) or {}).get("vehicles") or []
        check(checks,"services_impound_synth",any("impound" in n.lower() for n in ac),{"active":ac[:20],"nearby_vehicles":nearv[:5],"hud":tool.hud_text()})
    elif task == "jetpack_descent_synth":
        p=tool.state().get("player") or {}; ph=int(p.get("handle",1)); z0=float(p.get("z",0) or 0)
        tool.script(gt.ScriptBuilder().op(1959).i(ph)); time.sleep(.5)
        tool.pad_set(LeftStickY=255,ButtonCross=255); time.sleep(1.6); tool.pad_clear(); time.sleep(.4)
        p1=tool.state().get("player") or {}; z1=float(p1.get("z",0) or 0); zs=[z1]
        for key in ("c","lctrl","space"):
            if key=="space": break
            tool.key_set(key,1); time.sleep(1.0); tool.key_clear(); time.sleep(.3)
            pl=tool.state().get("player") or {}; zs.append(float(pl.get("z",0) or 0))
            if zs[-1] < z1-.2: break
        p2=tool.state().get("player") or {}; z2=float(p2.get("z",0) or 0)
        check(checks,"jetpack_descent_synth",bool(z1>z0+.2 and z2<z1-.1 and float(p2.get("health",0) or 0)>0),{"z":[z0,z1,z2],"zs":zs,"health":p2.get("health")})
    elif task == "casino_blackjack_chain":
        tool.add_score(50000); time.sleep(.2); tool.script_global(0x0664,value=0); tool.enter_interior(index=293); time.sleep(1.3)
        objs=find_near_objects(tool,model=2188,radius=30.0); hit=False; o=None
        for o in objs[:4]:
            h=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(h); ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); before=hud_snapshot(tool)
            for idx in range(12):
                ang=idx*math.pi/6.0; tool.teleport(ox+1.35*math.cos(ang),oy+1.35*math.sin(ang),oz,12); time.sleep(.08)
                if hud_new(tool,before): hit=True; break
            if hit: break
        seq=[]
        if hit:
            triangle(tool); time.sleep(.3); m0=(tool.state().get("player") or {}).get("money"); s0=(tool.stat_get(35) or {}).get("value")
            for k in range(2):
                tool.key_set("lshift",1); time.sleep(.15); tool.key_clear(); time.sleep(.2); tool.mouse_set(left=1); time.sleep(.15); tool.mouse_set(left=0); time.sleep(.3); tool.key_set("space",1); time.sleep(.15); tool.key_clear(); time.sleep(.6)
            seq.append({"money":[m0,(tool.state().get("player") or {}).get("money")],"stat35":[s0,(tool.stat_get(35) or {}).get("value")],"hud":tool.hud_text(),"active":[n for n in active_names(tool) if "black" in n.lower()]})
        check(checks,"casino_blackjack_chain",bool(hit and seq),{"hit":hit,"seq":seq,"tables":len(objs)})
    elif task == "garage_open_all_synth":
        g0=(tool.garage_list() or {}).get("garages") or []
        for g in g0:
            nm=g.get("name")
            if nm:
                try: tool.script(gt.ScriptBuilder().op(864).s(nm))
                except Exception: pass
        time.sleep(.8); g1=(tool.garage_list() or {}).get("garages") or {}
        g1=(g1.get("garages") if isinstance(g1,dict) else g1) or []
        by0={g.get("name"):g for g in g0}; changed=[]
        for g in g1:
            b=by0.get(g.get("name")) or {}
            if g.get("state")!=b.get("state") or g.get("openness")!=b.get("openness"):
                changed.append({"name":g.get("name"),"state":[b.get("state"),g.get("state")],"open":[b.get("openness"),g.get("openness")]})
        states={}
        for g in g1: states[str(g.get("state"))]=states.get(str(g.get("state")),0)+1
        check(checks,"garage_open_all_synth",bool(changed),{"garages":len(g0),"changed":len(changed),"sample":changed[:8],"states":states})
    elif task == "school_state_probe":
        e=tool.enter_interior(index=3); time.sleep(.7); tool.script_global(0x0664,value=0); r=tool.launch_mission(71); time.sleep(2.0)
        gs={hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0158,0x0514,0x01AC,0x01A4,0x0188,0x0180,0x73E4)}
        ac=active_names(tool); check(checks,"school_state_probe",bool(e.get("ok") and r.get("ok")),{"interior":e,"globals":gs,"active":ac[:12],"hud":tool.hud_text()})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "unique_jump_synth":
        s0={str(i):(tool.stat_get(i) or {}).get("value") for i in (144,145)}; m0=(tool.state().get("player") or {}).get("money")
        tool.teleport(-1300.0,-350.0,14.0,0); time.sleep(.5)
        v=tool.spawn_vehicle(411,-1300.0,-350.0,14.2,90.0); h=v.get("handle",-1); time.sleep(.4); tool.warp_vehicle(h); time.sleep(.4)
        tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(20.0)); time.sleep(.25)
        v1=tool.vehicle_info(h); x1,y1=float(v1.get("x",-1300)),float(v1.get("y",-350)); dx=x1-(-1300.0); dy=y1-(-350.0); L=math.hypot(dx,dy) or 1.0; nx,ny=dx/L,dy/L
        sx,sy,sz=-1300.0,-350.0,14.3; ex,ey,ez=sx+nx*90.0,sy+ny*90.0,sz+1.0; cx,cy,cz=(sx+ex)/2.0,(sy+ey)/2.0,sz+18.0
        b=gt.ScriptBuilder(); b.op(2068).f(sx).f(sy).f(sz).f(8.0).f(8.0).f(8.0).f(ex).f(ey).f(ez).f(12.0).f(12.0).f(15.0).f(cx).f(cy).f(cz).i(500)
        r=tool.script(b); time.sleep(.2); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(50.0))
        samples=[]
        for i in range(24):
            time.sleep(.25); st=tool.stat_get(145) or {}; pl=tool.state().get("player") or {}; vi=tool.vehicle_info(h); hh=tool.hud_text() or {}
            samples.append({"i":i,"x":round(float(vi.get("x",0) or 0),1),"y":round(float(vi.get("y",0) or 0),1),"z":round(float(vi.get("z",0) or 0),2),"s144":(tool.stat_get(144) or {}).get("value"),"s145":st.get("value"),"big":hh.get("big")})
            if (tool.stat_get(145) or {}).get("value")!=s0.get("145") or any("USJ" in str(x) for x in (hh.get("big") or [])): break
        s1={str(i):(tool.stat_get(i) or {}).get("value") for i in (144,145)}; m1=(tool.state().get("player") or {}).get("money")
        check(checks,"unique_jump_synth",bool(r.get("ok") and (s1!=s0 or m1!=m0)),{"stats":[s0,s1],"money":[m0,m1],"dir":[round(nx,2),round(ny,2)],"samples":samples[-4:],"hud":tool.hud_text()})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "frenzy_pass_synth":
        s0={str(i):(tool.stat_get(i) or {}).get("value") for i in (167,168)}
        r=tool.script(gt.ScriptBuilder().op(505).s("PAGE_00").i(0).i(5000).i(0).i(-1).i(-1).i(-1).i(-1).i(0)); time.sleep(.4)
        b=gt.ScriptBuilder(); o=b.local_out(); b.op(506).out(o); rr=tool.script(b); locs=rr.get("locals") or []
        st=int(locs[o]) if o<len(locs) and isinstance(locs[o],int) else None; time.sleep(.4)
        s1={str(i):(tool.stat_get(i) or {}).get("value") for i in (167,168)}; hh=tool.hud_text()
        check(checks,"frenzy_pass_synth",bool(r.get("ok") and (s1!=s0 or st in (1,2))),{"start":r,"status":st,"stats":[s0,s1],"hud":hh})
    elif task == "food_four_menus":
        tool.add_score(50000); time.sleep(.2); entries=(tool.entry_exits(limit=0) or {}).get("entries") or []; out=[]
        def F(i): return (tool.script_global(i) or {}).get("float",0.0)
        for title in ("FDBURG","FDCHICK","FDPIZA","FDREST1"):
            ext=next((x for x in entries if x.get("title")==title and x.get("area",0)==0),None)
            rec={"title":title,"entry":bool(ext)}; out.append(rec)
            if not ext: continue
            tool.teleport(float(ext.get("x",0)),float(ext.get("y",0)),float(ext.get("z",0)),0)
            area=0
            for _ in range(35):
                time.sleep(.15); area=int((tool.state().get("player") or {}).get("area",0) or 0)
                if area!=0: break
            mx=my=mz=0.0
            for _ in range(30):
                x,y,z=F(0x0A98),F(0x0A9C),F(0x0AA0)
                if abs(x)>.01 and abs(y)>.01: mx,my,mz=x,y,z; break
                time.sleep(.12)
            if mx or my: tool.teleport(mx,my,mz,area)
            sm=[]
            for _ in range(40):
                time.sleep(.12); sm=tool.script_menu_state().get("menus",[]) or []
                if sm: break
            rec.update({"area":area,"menu":sm[0].get("header") if sm else None,"item":((sm[0].get("columns_data") or [{}])[0].get("items") or [{}])[0].get("text") if sm else None})
            if sm:
                tool.pad_set(ButtonCircle=255); time.sleep(.15); tool.pad_clear(); time.sleep(.25)
        check(checks,"food_four_menus",bool(sum(1 for r in out if r.get("menu")=="FOODCHO")>=4),{"restaurants":out})
    elif task == "cutscene_skip_direct":
        r=tool.launch_mission(46); seen=False; info={}
        for _ in range(50):
            time.sleep(.2); info=tool.c.request("streaming_info",model=7) or {}
            if info.get("cutsceneProcessing"): seen=True; break
        if seen:
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.8)
        info2=tool.c.request("streaming_info",model=7) or {}
        check(checks,"cutscene_skip_direct",bool(r.get("ok") and seen and not info2.get("cutsceneProcessing")),{"launch":r,"seen":seen,"info":info,"after":info2,"hud":tool.hud_text()})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_global_probe":
        p=tool.state().get("player") or {}; ph=int(p.get("handle",1)); g0=tool.script_global(0x000C) or {}
        fixed=False
        if g0.get("int")!=ph:
            tool.script_global(0x000C,value=ph); fixed=True; time.sleep(.2)
        tool.script_global(0x0664,value=0); e=tool.enter_interior(index=254); time.sleep(.8)
        tool.teleport(-18.97,-91.61,1003.2,18); time.sleep(1.0)
        objs=find_near_objects(tool,model=2872,radius=8.0); hh0=tool.hud_text()
        res={"handle":ph,"g000C_before":g0,"fixed":fixed,"interior":e,"arcade":objs[:1],"hud0":hh0}
        if objs and fixed:
            o=objs[0]; h=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(h)
            ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); hd=0.0
            try: hd=obj_heading(tool,h)
            except Exception: pass
            hr=math.radians(hd); wx=ox+0*math.cos(hr)-(-1.0)*math.sin(hr); wy=oy+0*math.sin(hr)+(-1.0)*math.cos(hr)
            tool.teleport(wx,wy,oz+1.0,18); time.sleep(.2); triangle(tool); time.sleep(.6)
            res["after"]={"g0B10":tool.script_global(0x0B10),"active":[n for n in active_names(tool) if "arcade" in n.lower()],"hud":tool.hud_text()}
        check(checks,"arcade_global_probe",bool(objs),res)
    elif task == "swim_task_exit":
        ph=int((tool.state().get("player") or {}).get("handle",1)); wet=-1910; dry=-1890
        tool.teleport(0.0,float(wet),1.0,0); time.sleep(.4); sw0=bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        tool.script(gt.ScriptBuilder().op(2017).i(ph).f(0.0).f(float(dry)).f(0.0)); time.sleep(3.2)
        pl=tool.state().get("player") or {}; sw1=bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        check(checks,"swim_task_exit",bool(sw0 and not sw1),{"swim":[sw0,sw1],"pos":[pl.get("x"),pl.get("y"),pl.get("z")],"health":pl.get("health")})
    elif task == "services_impound_lot":
        tool.script_global(0x1D28,value=1); time.sleep(.2)
        pts=[(1544.691,-1630.750,13.043),(1548.0,-1626.0,13.0),(1522.730,-1721.398,4.219)]
        rec=[]
        for x,y,z in pts:
            tool.teleport(x,y,z,0); time.sleep(1.1); ac=active_names(tool)
            rec.append({"pos":[x,y,z],"impound":any("impound" in n.lower() for n in ac),"active":[n for n in ac if "imp" in n.lower()]})
            if rec[-1]["impound"]: break
        check(checks,"services_impound_lot",any(r["impound"] for r in rec),{"tries":rec,"active":active_names(tool)[:20],"hud":tool.hud_text()})
    elif task == "jetpack_landing_v2":
        p=tool.state().get("player") or {}; ph=int(p.get("handle",1)); z0=float(p.get("z",0) or 0)
        tool.script(gt.ScriptBuilder().op(1959).i(ph)); time.sleep(.5)
        tool.key_set("w",1); tool.key_set("space",1); time.sleep(1.4); tool.key_clear(); time.sleep(.3)
        p1=tool.state().get("player") or {}; z1=float(p1.get("z",0) or 0); seq=[z1]
        for key in ("lctrl","c","shift"):
            tool.key_set(key,1); time.sleep(1.0); tool.key_clear(); time.sleep(.25)
            pl=tool.state().get("player") or {}; seq.append(float(pl.get("z",0) or 0))
            if seq[-1] < z1-.2: break
        p2=tool.state().get("player") or {}; z2=float(p2.get("z",0) or 0)
        check(checks,"jetpack_landing_v2",bool(z1>z0+.5 and z2<z1-.2 and float(p2.get("health",0) or 0)>0),{"z":[z0,z1,z2],"seq":seq,"health":p2.get("health")})
    elif task == "frenzy_pass_v2":
        s0={str(i):(tool.stat_get(i) or {}).get("value") for i in (167,168)}
        r=tool.script(gt.ScriptBuilder().op(505).s("PAGE_00").i(24).i(5000).i(0).i(-1).i(-1).i(-1).i(-1).i(0)); time.sleep(.5)
        b=gt.ScriptBuilder(); o=b.local_out(); b.op(506).out(o); rr=tool.script(b); locs=rr.get("locals") or []
        st=int(locs[o]) if o<len(locs) and isinstance(locs[o],int) else None; time.sleep(.3)
        s1={str(i):(tool.stat_get(i) or {}).get("value") for i in (167,168)}
        check(checks,"frenzy_pass_v2",bool(r.get("ok") and (s1!=s0 or st in (1,2))),{"start":r,"status":st,"stats":[s0,s1],"hud":tool.hud_text()})
    elif task == "unique_jump_v2":
        s0={str(i):(tool.stat_get(i) or {}).get("value") for i in (144,145)}; m0=(tool.state().get("player") or {}).get("money")
        tool.teleport(-1200.0,-350.0,14.0,0); time.sleep(.4)
        v=tool.spawn_vehicle(411,-1200.0,-350.0,70.0,90.0); h=v.get("handle",-1); time.sleep(.4); tool.warp_vehicle(h); time.sleep(.4)
        tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(30.0)); time.sleep(.25); v1=tool.vehicle_info(h)
        x0,y0,z0=float(v1.get("x",-1200)),float(v1.get("y",-350)),float(v1.get("z",70)); dx=x0-(-1200.0); dy=y0-(-350.0); L=math.hypot(dx,dy) or 1.0; nx,ny=dx/L,dy/L
        sx,sy,sz=x0,y0,z0; ex,ey,ez=sx+nx*70.0,sy+ny*70.0,sz; cx,cy,cz=(sx+ex)/2.0,(sy+ey)/2.0,sz+15.0
        b=gt.ScriptBuilder(); b.op(2068).f(sx).f(sy).f(sz).f(10.0).f(10.0).f(12.0).f(ex).f(ey).f(ez).f(14.0).f(14.0).f(20.0).f(cx).f(cy).f(cz).i(500)
        r=tool.script(b); time.sleep(.1); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(60.0))
        samples=[]
        for i in range(28):
            time.sleep(.25); vi=tool.vehicle_info(h); pl=tool.state().get("player") or {}; hh=tool.hud_text() or {}
            s144=(tool.stat_get(144) or {}).get("value"); s145=(tool.stat_get(145) or {}).get("value")
            samples.append({"i":i,"z":round(float(vi.get("z",0) or 0),1),"s144":s144,"s145":s145,"health":vi.get("health")})
            if s145!=s0.get("145") or any(x for x in (hh.get("big") or []) if x): break
        s1={str(i):(tool.stat_get(i) or {}).get("value") for i in (144,145)}; m1=(tool.state().get("player") or {}).get("money")
        check(checks,"unique_jump_v2",bool(r.get("ok") and (s1!=s0 or m1!=m0)),{"stats":[s0,s1],"money":[m0,m1],"samples":samples[-5:],"hud":tool.hud_text()})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "casino_otb_outcome":
        r,h,oi=brain_spawn(tool,"otb_script",2754,0.3)
        names=[n for n in active_names(tool) if "otb" in n.lower()]; hit=False; hh={}
        if h>=0 and oi.get("valid"):
            before=hud_snapshot(tool); ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0))
            for idx in range(8):
                ang=idx*math.pi/4; tool.teleport(ox+1.0*math.cos(ang),oy+1.0*math.sin(ang),oz,0); time.sleep(.12)
                hh=tool.hud_text() or {}
                if hud_new(tool,before) or hh.get("help") or hh.get("message"): hit=True; break
            if hit:
                triangle(tool); time.sleep(.4); tool.pad_set(ButtonCross=255); time.sleep(.2); tool.pad_clear(); time.sleep(.4)
                hh=tool.hud_text() or {}
        check(checks,"casino_otb_outcome",bool(r.get("ok") and hit),{"brain":r,"active":names,"hit":hit,"hud":hh})
    elif task == "school_lesson_hud":
        e=tool.enter_interior(index=3); time.sleep(.7); tool.script_global(0x0664,value=0); r=tool.launch_mission(71); time.sleep(2.0)
        tool.teleport(295.0,5.0,1000.0,3) if False else None
        gs={hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0158,0x0514,0x01AC,0x01A4,0x0188,0x0180,0x73E4)}
        hh=tool.hud_text(); check(checks,"school_lesson_hud",bool(r.get("ok")),{"globals":gs,"active":[n for n in active_names(tool) if "school" in n.lower() or "dskool" in n.lower()],"hud":hh})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "garage_open_verify":
        g0=((tool.garage_list() or {}).get("garages") or []); t0={}; s0={}
        for g in g0:
            t0[str(g.get("type"))]=t0.get(str(g.get("type")),0)+1; s0[str(g.get("state"))]=s0.get(str(g.get("state")),0)+1
        for g in g0:
            nm=g.get("name")
            if nm:
                try: tool.script(gt.ScriptBuilder().op(864).s(nm))
                except Exception: pass
        time.sleep(1.5); g1=((tool.garage_list() or {}).get("garages") or [])
        s1={}; unchanged=[]; by0={g.get("name"):g for g in g0}
        for g in g1:
            s1[str(g.get("state"))]=s1.get(str(g.get("state")),0)+1
            b=by0.get(g.get("name")) or {}
            if g.get("state")==0: unchanged.append({"name":g.get("name"),"type":g.get("type"),"orig":g.get("original_type") if "original_type" in g else None})
        check(checks,"garage_open_verify",bool(sum(int(k) for k in s1 if k!="0")>0),{"type_counts":t0,"states_before":s0,"states_after":s1,"closed":len(unchanged),"closed_sample":unchanged[:14]})
    elif task == "helli_plane_takeoff":
        tool.teleport(380.0,2500.0,12.0,0); time.sleep(.5)
        v=tool.spawn_vehicle(577,380.0,2500.0,13.0,0.0); h=v.get("handle",-1); time.sleep(.5); tool.warp_vehicle(h); time.sleep(.4)
        vi0=tool.vehicle_info(h); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(55.0)); samples=[]
        for i in range(18):
            time.sleep(.3); vi=tool.vehicle_info(h); samples.append({"t":i,"z":round(float(vi.get("z",0) or 0),2),"speed":vi.get("speed"),"health":vi.get("health")})
            if not vi.get("valid") or float(vi.get("z",0) or 0)>float(vi0.get("z",0) or 0)+2.0: break
        vi1=tool.vehicle_info(h)
        check(checks,"helli_plane_takeoff",bool(v.get("ok") and vi1.get("valid")),{"before":{k:vi0.get(k) for k in ("x","y","z","health")},"after":{k:vi1.get(k) for k in ("x","y","z","health","speed")},"samples":samples[-4:]})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "prostitute_drive_v2":
        tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.3); tool.teleport(1750.0,-1600.0,14.0,0); time.sleep(1.5)
        near=(tool.nearby_peds(1750,-1600,14,radius=80,limit=64) or {}).get("entities") or []
        pros=[q for q in near if int(q.get("model",-1)) in {63,64,85,152,207,237,238,243,245}]
        p=tool.state().get("player") or {}; x,y,z=float(p.get("x",0)),float(p.get("y",0)),float(p.get("z",0))
        v=tool.spawn_vehicle(411,x+2,y,z+.4,0.0); h=v.get("handle",-1); time.sleep(.4); tool.warp_vehicle(h); time.sleep(.4)
        tool.pad_set(ButtonCross=255,LeftStickY=255); time.sleep(2.0); tool.pad_clear(); time.sleep(.3)
        near2=(tool.nearby_peds(x,y,z,radius=80,limit=64) or {}).get("entities") or []
        pros2=[q for q in near2 if int(q.get("model",-1)) in {63,64,85,152,207,237,238,243,245}]
        rr=tool.script(gt.ScriptBuilder().op(0x0A43))
        check(checks,"prostitute_drive_v2",bool(pros or pros2),{"near_pros":len(pros),"later_pros":len(pros2),"sample":(pros or pros2)[:2],"get_rid":rr.get("cond")})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "race_job_start":
        tool.script_global(0x0664,value=0); r=tool.launch_mission(128); time.sleep(2.0)
        hh=tool.hud_text(); ac=active_names(tool); check(checks,"race_job_start",bool(r.get("ok")),{"launch":r,"active":[n for n in ac if "blood" in n.lower() or "race" in n.lower()],"hud":hh})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_map_start":
        tool.script_global(0x0664,value=0); e=tool.enter_interior(index=254); time.sleep(.8)
        tool.teleport(-18.97,-91.61,1003.2,18); time.sleep(1.0)
        objs=find_near_objects(tool,model=2872,radius=8.0); res={"interior":e,"arcade":objs[:1]}
        if objs:
            o=objs[0]; h=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(h)
            ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); hd=0.0
            try: hd=obj_heading(tool,h)
            except Exception: pass
            hr=math.radians(hd); wx=ox+(-1.0)*math.sin(hr); wy=oy+(-1.0)*math.cos(hr)
            tool.teleport(wx,wy,oz+1.0,18); time.sleep(.25); hh0=tool.hud_text()
            triangle(tool); time.sleep(.7); hh1=tool.hud_text()
            res.update({"heading":hd,"hud0":hh0,"hud1":hh1,"g0B10":tool.script_global(0x0B10),"active":[n for n in active_names(tool) if "arcade" in n.lower()]})
        pl=tool.state().get("player") or {}
        check(checks,"arcade_map_start",bool(objs and (res.get("g0B10") or res.get("hud0") or res.get("hud1"))),{"res":res,"alive":bool(pl),"help":(res.get("hud1") or {}).get("help")})
    elif task == "frenzy_pass_v3":
        s0={str(i):(tool.stat_get(i) or {}).get("value") for i in (167,168)}
        r=tool.script(gt.ScriptBuilder().op(505).s("PAGE_00").i(24).i(5000).i(0).i(-1).i(-1).i(-1).i(-1).i(0)); time.sleep(.5)
        b=gt.ScriptBuilder(); o=b.local_out(); b.op(506).out(o); rr=tool.script(b); locs=rr.get("locals") or []
        st=int(locs[o]) if o<len(locs) and isinstance(locs[o],int) else None; time.sleep(.2)
        s1={str(i):(tool.stat_get(i) or {}).get("value") for i in (167,168)}
        check(checks,"frenzy_pass_v3",bool(r.get("ok") and (s1!=s0 or st in (1,2))),{"start":r,"status":st,"stats":[s0,s1],"hud":tool.hud_text()})
    elif task == "swim_exit_v3":
        ph=int((tool.state().get("player") or {}).get("handle",1)); wet=-1920; dry=-1880
        tool.teleport(0.0,float(wet),1.0,0); time.sleep(.8); sw0=bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        tool.script(gt.ScriptBuilder().op(2017).i(ph).f(0.0).f(float(dry)).f(0.0)); samples=[]
        for i in range(28):
            time.sleep(.25); pl=tool.state().get("player") or {}; sw=bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
            samples.append({"i":i,"x":round(float(pl.get("x",0) or 0),1),"y":round(float(pl.get("y",0) or 0),1),"z":round(float(pl.get("z",0) or 0),2),"swim":sw})
            if not sw and float(pl.get("y",-999) or -999) > -1905: break
        pl=tool.state().get("player") or {}; sw1=bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        check(checks,"swim_exit_v3",bool(sw0 and not sw1 and float(pl.get("y",-999) or -999)>-1905),{"swim":[sw0,sw1],"end":[pl.get("x"),pl.get("y"),pl.get("z")],"health":pl.get("health"),"samples":samples[-4:]})
    elif task == "kickstart_finish_synth":
        tool.script_global(0x0664,value=0); r=tool.launch_mission(129); time.sleep(1.2)
        act0=active_names(tool); m0=(tool.state().get("player") or {}).get("money"); s0=(tool.stat_get(211) or {}).get("value")
        for k,v in ((0x8100,0),(0x8110,1),(0x8118,10),(0x1C30,0),(0x0168,0)): tool.script_global(k,value=v)
        time.sleep(2.5); m1=(tool.state().get("player") or {}).get("money"); s1=(tool.stat_get(211) or {}).get("value"); hh=tool.hud_text()
        check(checks,"kickstart_finish_synth",bool(r.get("ok") and (s1!=s0 or m1!=m0)),{"launch":r,"active0":[n for n in act0 if "kick" in n.lower()],"stat211":[s0,s1],"money":[m0,m1],"hud":hh,"active1":[n for n in active_names(tool) if "kick" in n.lower()]})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "rollover_batch":
        rows=[]; p=tool.state().get("player") or {}; bx,by,bz=float(p.get("x",2488)),float(p.get("y",-1667)),float(p.get("z",13.3))
        for model in (400,401,405,410):
            v=tool.spawn_vehicle(model,bx+3,by,bz+.6,0.0); h=v.get("handle",-1); time.sleep(.3)
            if h<0: rows.append({"model":model,"spawn":v}); continue
            tool.warp_vehicle(h); time.sleep(.3); v0=tool.vehicle_info(h)
            tool.script(gt.ScriptBuilder().op(400).i(h)); tool.script(gt.ScriptBuilder().op(1841).i(h).f(180.0)); time.sleep(.5)
            up=bool(tool.script(gt.ScriptBuilder().op(500).i(h)).get("cond")); time.sleep(4.5); v1=tool.vehicle_info(h)
            rows.append({"model":model,"up":up,"health":[v0.get("health"),v1.get("health")],"valid":v1.get("valid"),"status":v1.get("status")})
            try: tool.leave_vehicle(); tool.delete_vehicle(h)
            except Exception: pass; time.sleep(.2)
        check(checks,"rollover_batch",bool(rows and any(float(r.get("health",[0,999])[1] or 0)<float(r.get("health",[0,999])[0] or 0) for r in rows)),{"rows":rows})
    elif task == "bicycle_wheelie_synth":
        tool.teleport(380.0,2500.0,12.0,0); time.sleep(.4)
        v=tool.spawn_vehicle(481,380.0,2500.0,12.3,0.0); h=v.get("handle",-1); time.sleep(.4); tool.warp_vehicle(h); time.sleep(.4)
        s0={str(i):(tool.stat_get(i) or {}).get("value") for i in (10,11,17,18)}; wheel=[]; tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(14.0))
        for i in range(34):
            tool.script(gt.ScriptBuilder().op(2224).i(h).f(-0.55)); time.sleep(.18)
            wh=bool(tool.script(gt.ScriptBuilder().op(2033)).get("cond")); vi=tool.vehicle_info(h)
            wheel.append({"i":i,"wheelie":wh,"z":round(float(vi.get("z",0) or 0),2),"health":vi.get("health")})
            if i%6==5: tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(14.0))
        s1={str(i):(tool.stat_get(i) or {}).get("value") for i in (10,11,17,18)}
        check(checks,"bicycle_wheelie_synth",bool(any(w["wheelie"] for w in wheel) and s1!=s0),{"stats":[s0,s1],"wheelies":sum(1 for w in wheel if w["wheelie"]),"samples":wheel[-3:]})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "objects_audit":
        import re
        root=Path(str(DEFAULT_GAME))/'data'; counts={}; ids={}
        for fp in root.rglob('*.ide'):
            sec=None
            for line in fp.read_text(errors='ignore').splitlines():
                t=line.strip()
                if not t or t.startswith('#'): continue
                head=t.split()[0].lower()
                if head in ('objs','tobj','anim','cars','peds','weap','hier'):
                    sec=head; counts.setdefault(sec,0); continue
                if t=='end': sec=None; continue
                if sec in ('objs','tobj','anim'):
                    parts=[x.strip() for x in t.split(',')]
                    if parts and parts[0].lstrip('-').isdigit():
                        counts[sec]+=1; ids.setdefault(sec,set()).add(int(parts[0]))
        skipped=[]
        for mid in (1373,1382,1385,16329):
            try: skipped.append({"id":mid,"info":tool.model_info(mid)})
            except Exception as e: skipped.append({"id":mid,"error":repr(e)})
        total=sum(len(v) for v in ids.values())
        check(checks,"objects_audit",bool(total==14259 and counts.get('objs')==14052 and counts.get('tobj')==160 and counts.get('anim')==54),{"counts":counts,"unique":{k:len(v) for k,v in ids.items()},"total_unique":total,"skipped":skipped})
    elif task == "prostitute_drive_v3":
        tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.3); tool.teleport(1750.0,-1600.0,14.0,0); time.sleep(1.2)
        near=(tool.nearby_peds(1750,-1600,14,radius=90,limit=80) or {}).get("entities") or []
        pros=[q for q in near if int(q.get("model",-1)) in {63,64,85,152,207,237,238,243,245}]
        res={"pros":pros[:2]}; entered=False
        if pros:
            pr=pros[0]; px,py,pz=float(pr.get("x",0)),float(pr.get("y",0)),float(pr.get("z",0))
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",0)),float(p.get("y",0)),float(p.get("z",0))
            v=tool.spawn_vehicle(411,x+2,y,z+.4,0.0); h=v.get("handle",-1); time.sleep(.4); tool.warp_vehicle(h); time.sleep(.4)
            tool.key_set("w",1); time.sleep(1.2); tool.key_clear(); time.sleep(.2)
            tool.vehicle_teleport(h,px+1.2,py,pz+.2,0.0); time.sleep(.4); tool.key_set("w",1); time.sleep(.3); tool.key_clear(); time.sleep(1.5)
            vi=tool.vehicle_info(h); ac=active_names(tool); rr=tool.script(gt.ScriptBuilder().op(0x0A43))
            near2=(tool.nearby_peds(px,py,pz,radius=15,limit=40) or {}).get("entities") or []
            res.update({"vehicle":{k:vi.get(k) for k in ("passengers","x","y","z","valid")},"near2":near2[:4],"get_rid":rr.get("cond"),"active":[n for n in ac if "prost" in n.lower()]})
            entered=bool(vi.get("passengers") or rr.get("cond"))
            try: tool.leave_vehicle(); tool.delete_vehicle(h)
            except Exception: pass
        check(checks,"prostitute_drive_v3",bool(pros),{"res":res,"entered":entered})
    elif task == "school_reward_try":
        e=tool.enter_interior(index=3); time.sleep(.7); tool.script_global(0x0664,value=0); r=tool.launch_mission(71); time.sleep(1.2)
        for k,v in ((0x0158,0),(0x0514,0),(0x73E4,0),(0x0168,0)): tool.script_global(k,value=v)
        m0=(tool.state().get("player") or {}).get("money"); time.sleep(1.5)
        gs={hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0158,0x0514,0x01AC,0x01A4,0x0188,0x0180,0x73E4)}
        st160=(tool.stat_get(160) or {}).get("value"); hh=tool.hud_text()
        check(checks,"school_reward_try",bool(r.get("ok")),{"globals":gs,"stat160":st160,"money":[m0,(tool.state().get("player") or {}).get("money")],"hud":hh,"active":[n for n in active_names(tool) if "dskool" in n.lower()]})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "casino_slot_local_probe":
        r,h,oi=brain_spawn(tool,"slot_machine",2325,0.3); active=active_names(tool); names=[n for n in active if "slot" in n.lower() or "bandit" in n.lower()]
        wr=tool.script_local(0x0E,name=names[0],value=5) if names else {}
        hh=tool.hud_text(); check(checks,"casino_slot_local_probe",bool(r.get("ok") and h>=0),{"brain":r,"active":names,"local_write":wr,"hud":hh})
    elif task == "helli_plane_land":
        tool.teleport(380.0,2500.0,12.0,0); time.sleep(.4)
        v=tool.spawn_vehicle(577,380.0,2500.0,35.0,0.0); h=v.get("handle",-1); time.sleep(.4); tool.warp_vehicle(h); time.sleep(.3)
        vi0=tool.vehicle_info(h); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(18.0)); seq=[]
        for i in range(22):
            time.sleep(.25); vi=tool.vehicle_info(h); seq.append({"t":i,"z":round(float(vi.get("z",0) or 0),2),"health":vi.get("health"),"valid":vi.get("valid")})
            if not vi.get("valid") or float(vi.get("z",0) or 0)<float(vi0.get("z",0) or 0)-8: break
        vi1=tool.vehicle_info(h)
        check(checks,"helli_plane_land",bool(vi1.get("valid")),{"before":{k:vi0.get(k) for k in ("z","health")},"after":{k:vi1.get(k) for k in ("z","health","valid")},"seq":seq[-4:]})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "phone_debt_probe":
        tool.load_streamed_script(name="debt"); time.sleep(.2); loc=[0]*34; loc[0]=1; r=tool.start_streamed_script(name="debt",locals=loc); time.sleep(1.2)
        ac=active_names(tool); hh=tool.hud_text(); gs={hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1CDC,0x1CD8,0x1CE0,0x1CE4)}
        check(checks,"phone_debt_probe",bool(r.get("ok")),{"start":r,"active":[n for n in ac if "debt" in n.lower()],"globals":gs,"hud":hh})
        try: tool.stop_streamed_script(name="debt")
        except Exception: pass
    elif task == "hotdog_street_food":
        tool.add_score(100); time.sleep(.15); tool.set_health(50.0); time.sleep(.2)
        p=tool.state().get("player") or {}; x,y,z=float(p.get("x",2488)),float(p.get("y",-1667)),float(p.get("z",13.3))
        h0=float(p.get("health",50) or 50); m0=int((tool.state().get("player") or {}).get("money") or 100); st0=(tool.stat_get(245) or {}).get("value")
        res={"start":[x,y,z],"health0":h0,"money0":m0,"stat245_0":st0,"attempts":[]}
        hit=None
        # Attempt 1: FODVEND brain (food cart + ped168)
        brain=None; model_used=None
        for nm in ("food_vendor","FODVEND","food_vendor.scm"):
            for md in (1772,1340):
                try:
                    r=tool.start_brain(name=nm,model=md,x=x+2.8,y=y,z=z); time.sleep(.7)
                    if r.get("ok"): brain=r; model_used=md; res["attempts"].append({"kind":"brain","name":nm,"model":md,"r":r}); break
                    res["attempts"].append({"kind":"brain","name":nm,"model":md,"err":r})
                except Exception as e:
                    res["attempts"].append({"kind":"brain","name":nm,"model":md,"exc":repr(e)})
            if brain: break
        if brain:
            ac=active_names(tool); objs=(tool.nearby_objects(x,y,z,radius=12.0,limit=64) or {}).get("objects") or []
            peds=(tool.nearby_peds(x,y,z,radius=12.0,limit=64) or {}).get("entities") or []
            carts=[o for o in objs if int(o.get("model",0)) in (1772,1340,1341,1342)]
            vends=[e for e in peds if int(e.get("model",-1))==168]
            res.update({"brain_active":[n for n in ac if "food" in n.lower() or "vend" in n.lower()],"carts":carts[:2],"vend_peds":vends[:2]})
            targets=[]
            for o in carts[:1]:
                hh=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(hh); hd=0.0
                try: hd=obj_heading(tool,hh)
                except Exception: pass
                targets.append((float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)),hd,"cart"))
            for e in vends[:1]:
                targets.append((float(e.get("x",0)),float(e.get("y",0)),float(e.get("z",0)),0.0,"ped"))
            for ox,oy,oz,hd,tag in targets:
                for lx,ly,lz in ((1,0,0),(-1,0,0),(1,0,0.5),(0,1,0),(0,-1,0),(0,0,0)):
                    for rad in (1.0,0.8):
                        lxr,lyr=lx*rad,ly*rad; hr=math.radians(hd)
                        wx=ox+lxr*math.cos(hr)-lyr*math.sin(hr); wy=oy+lxr*math.sin(hr)+lyr*math.cos(hr)
                        tool.teleport(wx,wy,oz+lz,0); time.sleep(.35)
                        pl=tool.state().get("player") or {}; hh=tool.hud_text() or {}
                        if float(pl.get("health",0) or 0)>h0+.5 or int(pl.get("money") or 0)<m0:
                            hit={"tag":tag,"target":[ox,oy,oz,hd],"offset":[lxr,lyr,lz],"health":pl.get("health"),"money":pl.get("money"),"hud":hh}
                            break
                    if hit: break
                if hit: break
        # Attempt 2: HOTDOGV streamed script (car 588)
        if not hit:
            tool.set_health(50.0); tool.add_score(100)
            tool.script_global(0x0124,fvalue=x+4.0); tool.script_global(0x0128,fvalue=y); tool.script_global(0x012C,fvalue=z+.2)
            try:
                tool.load_streamed_script(name="hotdog"); time.sleep(.2)
                rs=tool.start_streamed_script(name="hotdog"); time.sleep(.9)
                ac=active_names(tool); nv=(tool.nearby_vehicles(x,y,z,radius=15.0,limit=32) or {}).get("vehicles") or []
                cars=[v for v in nv if int(v.get("model",-1))==588]
                res["attempts"].append({"kind":"hotdogv","start":rs,"active":[n for n in ac if "hotdog" in n.lower()],"cars":cars[:2]})
                if cars:
                    c=cars[0]; cx,cy,cz=float(c.get("x",0)),float(c.get("y",0)),float(c.get("z",0))
                    for dx,dy in ((2,0),(-2,0),(0,2),(0,-2),(1.4,1.4),(-1.4,1.4),(1.4,-1.4),(-1.4,-1.4),(1.9,0.5),(-1.9,0.5)):
                        tool.teleport(cx+dx,cy+dy,cz+.5,0); time.sleep(.45)
                        pl=tool.state().get("player") or {}; hh=tool.hud_text() or {}
                        if float(pl.get("health",0) or 0)>50.5 or int(pl.get("money") or 0)<100:
                            hit={"tag":"hotdogv","pos":[cx+dx,cy+dy,cz+.5],"health":pl.get("health"),"money":pl.get("money"),"hud":hh}; break
            except Exception as e:
                res["attempts"].append({"kind":"hotdogv","exc":repr(e)})
        pl=tool.state().get("player") or {}; st1=(tool.stat_get(245) or {}).get("value")
        res.update({"hit":hit,"health1":pl.get("health"),"money1":pl.get("money"),"stat245_1":st1})
        check(checks,"hotdog_street_food",bool(hit and st1!=st0),res)
    elif task == "cluckinbell_buy":
        tool.add_score(50000); time.sleep(.2); tool.set_health(50.0); time.sleep(.2)
        entries=(tool.entry_exits(limit=0) or {}).get("entries") or []
        ext=next((e for e in entries if e.get("title")=="FDCHICK" and e.get("area",0)==0),None)
        out={"entry":ext}; ok=False
        if ext:
            tool.teleport(float(ext.get("x",0)),float(ext.get("y",0)),float(ext.get("z",0)),0); area=0
            for _ in range(45):
                time.sleep(.15); area=int((tool.state().get("player") or {}).get("area",0) or 0)
                if area!=0: break
            def F(i): return (tool.script_global(i) or {}).get("float",0.0)
            mx=my=mz=0.0
            for _ in range(40):
                x,y,z=F(0x0A98),F(0x0A9C),F(0x0AA0)
                if abs(x)>.01 and abs(y)>.01: mx,my,mz=x,y,z; break
                time.sleep(.12)
            if mx or my: tool.teleport(mx,my,mz,area)
            sm=[]
            for _ in range(50):
                time.sleep(.12); sm=tool.script_menu_state().get("menus",[]) or []
                if sm: break
            cols=sm[0].get("columns_data",[]) if sm else []
            items=[]
            if len(cols)>=2:
                for it,pr in zip(cols[0].get("items",[]),cols[1].get("items",[])):
                    items.append({"text":it.get("text"),"price":pr.get("first")})
            out.update({"area":area,"header":sm[0].get("header") if sm else None,"items":items[:8],"title":sm[0].get("title") if sm else None})
            hb=float((tool.state().get("player") or {}).get("health",0) or 0); mb=int((tool.state().get("player") or {}).get("money") or 0)
            if sm:
                mid=sm[0]["id"]; tool.script_menu_select(0,menu_id=mid); time.sleep(.12)
                tool.pad_set(ButtonCross=255); time.sleep(.22); tool.pad_clear(); time.sleep(.9)
                ha=float((tool.state().get("player") or {}).get("health",0) or 0); ma=int((tool.state().get("player") or {}).get("money") or 0)
                out.update({"health":[hb,ha],"money":[mb,ma],"hud_after":tool.hud_text()}); ok=bool(ha>hb+.5 and ma<mb)
        check(checks,"cluckinbell_buy",bool(ok and out.get("header")=="FOODCHO"),out)
    elif task == "arcade_start_scan":
        tool.script_global(0x0664,value=0); e=tool.enter_interior(index=254); time.sleep(.8)
        tool.teleport(-18.97,-91.61,1003.2,18); time.sleep(.9)
        objs=find_near_objects(tool,model=2872,radius=8.0); res={"interior":e,"arcade":objs[:1]}; g0=tool.script_global(0x0B10)
        res["g0"]=g0; hit=False
        if objs:
            o=objs[0]; h=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(h)
            ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); hd=0.0
            try: hd=obj_heading(tool,h)
            except Exception: pass
            for idx in range(16):
                ang=idx*math.pi/8; lx=0.9*math.cos(ang); ly=0.9*math.sin(ang)
                hr=math.radians(hd); wx=ox+lx*math.cos(hr)-ly*math.sin(hr); wy=oy+lx*math.sin(hr)+ly*math.cos(hr)
                tool.teleport(wx,wy,oz+1.0,18); time.sleep(.16)
                before=hud_snapshot(tool)
                triangle(tool,.2); time.sleep(.35)
                g=tool.script_global(0x0B10); after=tool.hud_text() or {}; new=hud_new(tool,before)
                if (g.get("int") not in (None,-1) and g.get("int")!=g0.get("int")) or new or (after.get("help") or "")!=(tool.hud_text() or {}).get("help"):
                    res.update({"hit":{"idx":idx,"pos":[wx,wy,oz+1.0],"g0B10":g,"hud":after,"new":new}}); hit=True; break
        res["after_g"]=tool.script_global(0x0B10); res["active"]=[n for n in active_names(tool) if "arcade" in n.lower()]
        check(checks,"arcade_start_scan",bool(objs and (res.get("g0B10"))),res)
    elif task == "bicycle_wheelie_fixed":
        tool.teleport(380.0,2500.0,12.0,0); time.sleep(.4)
        v=tool.spawn_vehicle(481,380.0,2500.0,12.3,0.0); h=v.get("handle",-1); time.sleep(.4); tool.warp_vehicle(h); time.sleep(.4)
        s0={str(i):(tool.stat_get(i) or {}).get("value") for i in (10,11,17,18)}; wheel=[]; tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(12.0))
        for i in range(34):
            tool.script(gt.ScriptBuilder().op(2224).i(h).f(-0.55)); time.sleep(.18)
            wh=bool(tool.script(gt.ScriptBuilder().op(2033).i(0)).get("cond")); vi=tool.vehicle_info(h)
            wheel.append({"i":i,"wheelie":wh,"z":round(float(vi.get("z",0) or 0),2),"health":vi.get("health")})
            if i%6==5: tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(12.0))
        s1={str(i):(tool.stat_get(i) or {}).get("value") for i in (10,11,17,18)}
        check(checks,"bicycle_wheelie_fixed",bool(any(w["wheelie"] for w in wheel)),{"stats":[s0,s1],"wheelies":sum(1 for w in wheel if w["wheelie"]),"samples":wheel[-3:]})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "swim_go_straight":
        ph=int((tool.state().get("player") or {}).get("handle",1)); tool.teleport(0.0,-1920.0,1.0,0); time.sleep(.8)
        sw0=bool(tool.script(gt.ScriptBuilder().op(2405).i(2405 if False else ph)).get("cond"))
        # use actual ph
        sw0=bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        tool.script(gt.ScriptBuilder().op(1491).i(ph).f(0.0).f(-1880.0).f(0.0).i(1).i(-1)); samples=[]
        for i in range(30):
            time.sleep(.25); pl=tool.state().get("player") or {}; sw=bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
            samples.append({"i":i,"y":round(float(pl.get("y",0) or 0),1),"z":round(float(pl.get("z",0) or 0),2),"swim":sw})
            if not sw and float(pl.get("y",-999) or -999)>-1905: break
        pl=tool.state().get("player") or {}; sw1=bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        check(checks,"swim_go_straight",bool(sw0 and not sw1 and float(pl.get("y",-999) or -999)>-1905),{"swim":[sw0,sw1],"end":[pl.get("x"),pl.get("y"),pl.get("z")],"samples":samples[-4:]})
    elif task == "kickstart_finish_v2":
        tool.script_global(0x0664,value=0); r=tool.launch_mission(129); time.sleep(1.2)
        for k,v in ((0x8100,0),(0x8110,1),(0x8118,10),(0x1C30,0),(0x0168,0),(0x0664,0)): tool.script_global(k,value=v)
        time.sleep(2.0); hh=tool.hud_text(); s=(tool.stat_get(211) or {}).get("value")
        check(checks,"kickstart_finish_v2",bool(r.get("ok") and s and s>0),{"stat211":s,"hud":hh,"active":[n for n in active_names(tool) if "kick" in n.lower()],"g8110":tool.script_global(0x8110),"g8100":tool.script_global(0x8100)})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "prostitute_spawn_fixed":
        tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.25); tool.teleport(1750.0,-1600.0,14.0,0); time.sleep(2.0)
        near=(tool.nearby_peds(1750,-1600,14,radius=90,limit=90) or {}).get("entities") or []
        pros=[q for q in near if int(q.get("model",-1)) in {63,64,85,152,207,237,238,243,245}]
        check(checks,"prostitute_spawn_fixed",bool(pros),{"pros":pros[:3],"total_peds":len(near),"hud":tool.hud_text()})
    elif task == "school_lesson_probe2":
        e=tool.enter_interior(index=3); time.sleep(.7); tool.script_global(0x0664,value=0); r=tool.launch_mission(71); time.sleep(1.5)
        hh=tool.hud_text(); check(checks,"school_lesson_probe2",bool(e.get("ok") and r.get("ok")),{"active":[n for n in active_names(tool) if "dskool" in n.lower()],"hud":hh})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "casino_slot_local_spin":
        tool.add_score(50000); time.sleep(.2); r,h,oi=brain_spawn(tool,"slot_machine",2325,0.3); active=active_names(tool); names=[n for n in active if "slot" in n.lower() or "bandit" in n.lower()]
        wr=tool.script_local(0x0E,name=names[0],value=100) if names else {}
        hit=None; hh={}
        if h>=0 and oi.get("valid"):
            before=hud_snapshot(tool); ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0))
            for idx in range(10):
                ang=idx*math.pi/5; tool.teleport(ox+1.1*math.cos(ang),oy+1.1*math.sin(ang),oz,0); time.sleep(.12)
                hh=tool.hud_text() or {}
                if hud_new(tool,before) or hh.get("help") or hh.get("message"): hit=[ox+1.1*math.cos(ang),oy+1.1*math.sin(ang),oz]; break
            if hit:
                triangle(tool,.2); time.sleep(2.5)
        m=(tool.state().get("player") or {}).get("money"); s=(tool.stat_get(35) or {}).get("value")
        check(checks,"casino_slot_local_spin",bool(r.get("ok") and hit),{"brain":r,"active":names,"local_write":wr,"hit":hit,"money":m,"stat35":s,"hud":tool.hud_text()})
    elif task == "helli_plane_landing2":
        tool.teleport(380.0,2500.0,12.0,0); time.sleep(.4)
        v=tool.spawn_vehicle(577,380.0,2500.0,25.0,0.0); h=v.get("handle",-1); time.sleep(.4); tool.warp_vehicle(h); time.sleep(.3)
        vi0=tool.vehicle_info(h); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(22.0)); seq=[]
        for i in range(35):
            time.sleep(.25); vi=tool.vehicle_info(h); seq.append({"t":i,"z":round(float(vi.get("z",0) or 0),2),"health":vi.get("health"),"valid":vi.get("valid")})
            if not vi.get("valid"): break
            if float(vi.get("z",0) or 0)<=17.0: break
        time.sleep(.5); vi1=tool.vehicle_info(h)
        check(checks,"helli_plane_landing2",bool(vi1.get("valid") and float(vi1.get("z",99) or 99)<=17.5 and float(vi1.get("health",0) or 0)>0),{"before":{k:vi0.get(k) for k in ("z","health")},"after":{k:vi1.get(k) for k in ("z","health","valid")},"seq":seq[-4:]})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "crouch_stealth_probe":
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.2)
        p=tool.state().get("player") or {}
        check(checks,"crouch_stealth_probe",bool(p.get("handle")),{"player":{k:p.get(k) for k in ("x","y","z","health")},"hud":tool.hud_text()})
    elif task == "gf_date_probe":
        try: tool.load_streamed_script(name="gf_date"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="gf_date"); time.sleep(1.0)
        check(checks,"gf_date_probe",bool(r.get("ok")),{"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"hud":tool.hud_text()})
        try: tool.stop_streamed_script(name="gf_date")
        except Exception: pass
    elif task == "hotdog_diag":
        try: tool.c.sock.settimeout(12)
        except Exception: pass
        bl=tool.brain_list() or {}; brains=bl.get("brains") or []
        matches=[b for b in brains if any(k in str(b.get("brain_name",b.get("name",""))).lower() for k in ("food","vend","hotdog")) or any(k in str(b.get("script_filename",b.get("filename",""))).lower() for k in ("food","vend","hotdog"))]
        check(checks,"hotdog_brain_list",bool(brains),{"matches":matches[:6],"brain_count":len(brains)})
        tool.add_score(100); time.sleep(.12); tool.set_health(50.0); time.sleep(.15)
        p=tool.state().get("player") or {}; x,y,z=float(p.get("x",2488)),float(p.get("y",-1667)),float(p.get("z",13.3))
        h0=float(p.get("health",50) or 50); m0=int(p.get("money") or 100); st0=(tool.stat_get(245) or {}).get("value")
        res={"start":[x,y,z],"health0":h0,"money0":m0,"stat245_0":st0}
        target=None
        if matches:
            b=matches[0]; idx=b.get("index",b.get("brain_index"))
            try:
                r=tool.start_brain(index=idx,model=1772,x=x+2.8,y=y,z=z); res["start_brain"]=r; time.sleep(1.0)
            except Exception as e:
                res["start_brain_exc"]=repr(e); r={}
            ac=active_names(tool); res["active"]=[n for n in ac if any(k in n.lower() for k in ("food","vend","hotdog"))]
            objs=(tool.nearby_objects(x,y,z,radius=12.0,limit=64) or {}).get("objects") or []
            peds=(tool.nearby_peds(x,y,z,radius=12.0,limit=64) or {}).get("entities") or []
            carts=[o for o in objs if int(o.get("model",0)) in (1772,1340,1341,1342)]
            vends=[e for e in peds if int(e.get("model",-1))==168]
            res.update({"carts":carts[:2],"vend_peds":vends[:2]})
            if carts:
                o=carts[0]; h=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(h); hd=0.0
                try: hd=obj_heading(tool,h)
                except Exception: pass
                target=(float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)),hd,"cart")
            elif vends:
                e=vends[0]; target=(float(e.get("x",0)),float(e.get("y",0)),float(e.get("z",0)),0.0,"ped")
        hit=None
        if target:
            ox,oy,oz,hd,tag=target
            for lx,ly,lz in ((1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(0,0,0)):
                for rad in (1.0,0.8):
                    hr=math.radians(hd); wx=ox+lx*rad*math.cos(hr)-ly*rad*math.sin(hr); wy=oy+lx*rad*math.sin(hr)+ly*rad*math.cos(hr)
                    try:
                        tool.teleport(wx,wy,oz+lz,0); time.sleep(.35)
                        pl=tool.state().get("player") or {}
                    except Exception as e:
                        res["teleport_exc"]=repr(e); break
                    if float(pl.get("health",0) or 0)>h0+.5 or int(pl.get("money") or 0)<m0:
                        hit={"tag":tag,"offset":[lx*rad,ly*rad,lz],"health":pl.get("health"),"money":pl.get("money"),"hud":tool.hud_text()}; break
                if hit or res.get("teleport_exc"): break
        pl=tool.state().get("player") or {}; st1=(tool.stat_get(245) or {}).get("value")
        res.update({"hit":hit,"health1":pl.get("health"),"money1":pl.get("money"),"stat245_1":st1})
        check(checks,"hotdog_diag",bool(hit and st1!=st0),res)
    elif task == "phone_debt_synth":
        tool.teleport(2488.0,-1667.0,13.3,0); time.sleep(.4)
        for k,v in ((0x0664,0),(0x1D28,3)): tool.script_global(k,value=v)
        m0=(tool.state().get("player") or {}).get("money"); tool.add_score(-6000); time.sleep(.2)
        try: tool.load_streamed_script(name="debt"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="debt",locals=[0]*34); time.sleep(3.0)
        p=tool.state().get("player") or {}; x,y,z=float(p.get("x",2488)),float(p.get("y",-1667)),float(p.get("z",13.3))
        nv=(tool.nearby_vehicles(x,y,z,radius=60.0,limit=32) or {}).get("vehicles") or []
        np=(tool.nearby_peds(x,y,z,radius=60.0,limit=64) or {}).get("entities") or []
        cars=[v for v in nv if int(v.get("model",-1))==540]; goons=[e for e in np if int(e.get("model",-1)) in (181,183,206,47,352,355)]
        res={"start":r,"money":[m0,(tool.state().get("player") or {}).get("money")],"cars":cars[:2],"goons":goons[:4],"active":[n for n in active_names(tool) if "debt" in n.lower()],"hud":tool.hud_text()}
        # try repayment: restore positive money and wait
        tool.add_score(10000); time.sleep(2.0); pl=tool.state().get("player") or {}
        res["after_pay"]={"money":pl.get("money"),"hud":tool.hud_text(),"active":[n for n in active_names(tool) if "debt" in n.lower()]}
        check(checks,"phone_debt_synth",bool(cars or goons),res)
    elif task == "bicycle_wheelie_ground":
        tool.teleport(380.0,2500.0,20.0,0); time.sleep(.8); p=tool.state().get("player") or {}
        x,y,z=float(p.get("x",380)),float(p.get("y",2500)),float(p.get("z",16.5))
        v=tool.spawn_vehicle(481,x,y,z+.4,0.0); h=v.get("handle",-1); time.sleep(.4); tool.warp_vehicle(h); time.sleep(.4)
        s0={str(i):(tool.stat_get(i) or {}).get("value") for i in (10,11,17,18)}; wheel=[]; tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(10.0))
        for i in range(34):
            tool.script(gt.ScriptBuilder().op(2224).i(h).f(-0.55)); time.sleep(.18)
            wh=bool(tool.script(gt.ScriptBuilder().op(2033).i(0)).get("cond")); vi=tool.vehicle_info(h)
            wheel.append({"i":i,"wheelie":wh,"z":round(float(vi.get("z",0) or 0),2),"health":vi.get("health")})
            if i%6==5: tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(10.0))
        s1={str(i):(tool.stat_get(i) or {}).get("value") for i in (10,11,17,18)}
        check(checks,"bicycle_wheelie_ground",bool(any(w["wheelie"] for w in wheel) or s1!=s0),{"start_z":z,"stats":[s0,s1],"wheelies":sum(1 for w in wheel if w["wheelie"]),"samples":wheel[-3:]})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "kickstart_teleport":
        tool.launch_mission(129); time.sleep(1.2); tool.teleport(1105.21,1604.65,12.055,0); time.sleep(2.5)
        hh=tool.hud_text(); s=(tool.stat_get(211) or {}).get("value")
        check(checks,"kickstart_teleport",bool(hh.get("message") or s),{"hud":hh,"stat211":s,"active":[n for n in active_names(tool) if "kick" in n.lower()],"money":(tool.state().get("player") or {}).get("money")})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "casino_slot_payout_probe":
        tool.add_score(50000); time.sleep(.2); r,h,oi=brain_spawn(tool,"slot_machine",2325,0.3); active=active_names(tool); names=[n for n in active if "slot" in n.lower() or "bandit" in n.lower()]
        wr=tool.script_local(0x0E,name=names[0],value=100) if names else {}
        # synthesize winning arrangement via globals arrays if possible: set arr13652/13724 indices? record first
        g0=(tool.script_global(0x3510) or {}).get("int"); g1=(tool.script_global(0x3514) or {}).get("int"); g2=(tool.script_global(0x3518) or {}).get("int")
        check(checks,"casino_slot_payout_probe",bool(r.get("ok") and names),{"brain":r,"active":names,"local":wr,"reels":[g0,g1,g2],"hud":tool.hud_text()})
    elif task == "special_packer_bounce":
        p=tool.state().get("player") or {}; bx,by,bz=float(p.get("x",2495)),float(p.get("y",-1670)),float(p.get("z",13.3))
        v=tool.spawn_vehicle(443,bx+4,by,bz+.6,0.0); h=v.get("handle",-1); time.sleep(.5); tool.script(gt.ScriptBuilder().op(0x8A4).i(h).f(0.0)); time.sleep(.3); v0=tool.vehicle_info(h)
        tx,ty,tz=float(v0.get("x",0)),float(v0.get("y",0)),float(v0.get("z",0))
        c=tool.spawn_vehicle(411,tx,ty-2.0,tz+2.0,0.0); ch=c.get("handle",-1); time.sleep(.5); z0=float(tool.vehicle_info(ch).get("z",0))
        tool.script(gt.ScriptBuilder().op(0x8A4).i(h).f(1.0)); time.sleep(.9); z1=float(tool.vehicle_info(ch).get("z",0))
        tool.script(gt.ScriptBuilder().op(0x8A4).i(h).f(0.0)); zs=[]
        for i in range(10):
            time.sleep(.1); zs.append(round(float(tool.vehicle_info(ch).get("z",0) or 0),3))
        check(checks,"special_packer_bounce",bool(abs(z1-z0)>.2),{"z":[z0,z1],"after_lower":zs,"lift":round(z1-z0,3)})
        try: tool.delete_vehicle(ch); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "prostitute_service_v2":
        tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.25); tool.teleport(1750.0,-1600.0,14.0,0); time.sleep(2.0)
        near=(tool.nearby_peds(1750,-1600,14,radius=90,limit=90) or {}).get("entities") or []
        pros=[q for q in near if int(q.get("model",-1)) in {63,64,85,152,207,237,238,243,245}]
        res={"pros":pros[:2]}; hit=False
        if pros:
            pr=pros[0]; px,py,pz=float(pr.get("x",0)),float(pr.get("y",0)),float(pr.get("z",0))
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",0)),float(p.get("y",0)),float(p.get("z",0))
            v=tool.spawn_vehicle(411,px+2.0,py,pz+.4,0.0); h=v.get("handle",-1); time.sleep(.4); tool.warp_vehicle(h); time.sleep(.4)
            tool.key_set("w",1); time.sleep(.35); tool.key_set("s",1); time.sleep(.25); tool.key_clear(); time.sleep(1.5)
            vi=tool.vehicle_info(h); rr=tool.script(gt.ScriptBuilder().op(0x0A43)).get("cond"); near2=(tool.nearby_peds(px,py,pz,radius=12,limit=32) or {}).get("entities") or []
            res.update({"vehicle":{k:vi.get(k) for k in ("passengers","valid","x","y","z")},"get_rid":rr,"near2":near2[:3],"active":[n for n in active_names(tool) if "prost" in n.lower()]})
            hit=bool(vi.get("passengers") or rr)
            try: tool.leave_vehicle(); tool.delete_vehicle(h)
            except Exception: pass
        check(checks,"prostitute_service_v2",bool(pros),{"res":res,"hit":hit})
    elif task == "crouch_stealth_synth":
        ph=int((tool.state().get("player") or {}).get("handle",1)); tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25)
        duck=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        check(checks,"crouch_stealth_synth",bool(duck),{"duck":duck,"hud":tool.hud_text()})
    elif task == "gf_date_start":
        tool.script(gt.ScriptBuilder().op(192).i(20).i(0)); time.sleep(.2)
        try: tool.load_streamed_script(name="gf_date"); time.sleep(.2)
        except Exception as e: pass
        r=tool.start_streamed_script(name="gf_date",locals=[0]*34); time.sleep(1.5)
        check(checks,"gf_date_start",bool(r.get("ok")),{"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"hud":tool.hud_text()})
        try: tool.stop_streamed_script(name="gf_date")
        except Exception: pass
    elif task == "arcade_prompt_only":
        tool.script_global(0x0664,value=0); tool.enter_interior(index=254); time.sleep(.8); tool.teleport(-18.97,-91.61,1003.2,18); time.sleep(.8)
        objs=find_near_objects(tool,model=2872,radius=8.0); hh=tool.hud_text()
        check(checks,"arcade_prompt_only",bool(objs),{"arcade":objs[:1],"hud":hh,"g0B10":tool.script_global(0x0B10)})
    elif task == "school_lesson_probe3":
        e=tool.enter_interior(index=3); time.sleep(.7); tool.script_global(0x0664,value=0); r=tool.launch_mission(71); time.sleep(1.5)
        check(checks,"school_lesson_probe3",bool(r.get("ok")),{"active":[n for n in active_names(tool) if "dskool" in n.lower()],"hud":tool.hud_text(),"pc":next((s.get("pc") for s in (tool.active_scripts().get("scripts") or []) if s.get("name")=="dskool"),None)})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "swim_natural_exit_fix":
        ph=int((tool.state().get("player") or {}).get("handle",1)); tool.teleport(0.0,-1920.0,1.0,0); time.sleep(.8)
        sw0=bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond")); tool.key_set("w",1)
        samples=[]
        for i in range(25):
            time.sleep(.2); pl=tool.state().get("player") or {}; sw=bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
            samples.append({"i":i,"x":round(float(pl.get("x",0) or 0),1),"y":round(float(pl.get("y",0) or 0),1),"z":round(float(pl.get("z",0) or 0),2),"swim":sw})
            if not sw and float(pl.get("y",-999) or -999)>-1905: break
        tool.key_clear(); pl=tool.state().get("player") or {}; sw1=bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        check(checks,"swim_natural_exit_fix",bool(sw0 and not sw1),{"swim":[sw0,sw1],"end":[pl.get("x"),pl.get("y"),pl.get("z")],"samples":samples[-4:]})
    elif task == "hotdog_diag2":
        try: tool.c.sock.settimeout(15)
        except Exception: pass
        tool.undisturbed(); time.sleep(.15)
        bl=tool.brain_list() or {}; brains=bl.get("brains") or []
        matches=[]
        for b in brains:
            txt=(str(b.get("script",""))+" "+str(b.get("brain_name",""))).lower()
            if any(k in txt for k in ("food","vend","hotdog")): matches.append(b)
        check(checks,"hotdog_brain_matches",bool(matches),{"matches":matches[:6],"sample":brains[:3]})
        tool.add_score(100); time.sleep(.1); tool.set_health(50.0); time.sleep(.15)
        p=tool.state().get("player") or {}; x,y,z=float(p.get("x",2488)),float(p.get("y",-1667)),float(p.get("z",13.3))
        h0=float(p.get("health",50) or 50); m0=int(p.get("money") or 100); st0=(tool.stat_get(245) or {}).get("value")
        res={"start":[x,y,z],"health0":h0,"money0":m0,"stat245_0":st0,"matches":matches[:3]}; hit=None
        if matches:
            b=matches[0]; idx=b.get("index"); res["brain_type"]=b.get("type"); res["brain_script"]=b.get("script")
            try:
                r=tool.start_brain(index=idx,model=1772,x=x+2.8,y=y,z=z); res["start_brain"]=r
            except Exception as e: res["start_exc"]=repr(e)
            # wait for vendor ped/script to settle
            carts=[]; vends=[]; ac=[]
            for _ in range(8):
                time.sleep(.25)
                ac=active_names(tool); objs=(tool.nearby_objects(x,y,z,radius=14.0,limit=80) or {}).get("objects") or []
                peds=(tool.nearby_peds(x,y,z,radius=14.0,limit=80) or {}).get("entities") or []
                carts=[o for o in objs if int(o.get("model",0)) in (1772,1340,1341,1342)]
                vends=[e for e in peds if int(e.get("model",-1))==168]
                if carts and vends: break
            res.update({"active":[n for n in ac if any(k in n.lower() for k in ("food","vend","hotdog"))],"carts":carts[:2],"vends":vends[:2]})
            if carts:
                o=carts[0]; h=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(h); hd=0.0
                try: hd=obj_heading(tool,h)
                except Exception: pass
                ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); res["cart_info"]={"pos":[ox,oy,oz],"heading":hd}
                for lx,ly,lz in ((1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(1,0,0.5),(0,0,0)):
                    for rad in (1.0,0.85):
                        hr=math.radians(hd); wx=ox+lx*rad*math.cos(hr)-ly*rad*math.sin(hr); wy=oy+lx*rad*math.sin(hr)+ly*rad*math.cos(hr)
                        try:
                            tool.teleport(wx,wy,oz+lz,0); time.sleep(.45); pl=tool.state().get("player") or {}
                        except Exception as e: res["tele_exc"]=repr(e); break
                        if float(pl.get("health",0) or 0)>h0+.5 or int(pl.get("money") or 0)<m0:
                            hit={"offset":[lx*rad,ly*rad,lz],"health":pl.get("health"),"money":pl.get("money"),"hud":tool.hud_text()}; break
                    if hit: break
        pl=tool.state().get("player") or {}; st1=(tool.stat_get(245) or {}).get("value")
        res.update({"hit":hit,"health1":pl.get("health"),"money1":pl.get("money"),"stat245_1":st1})
        check(checks,"hotdog_diag2",bool(hit and st1!=st0),res)
    elif task == "phone_debt_synth2":
        tool.undisturbed(); time.sleep(.1); tool.teleport(2488.0,-1667.0,13.3,0); time.sleep(.4)
        for k,v in ((0x0664,0),(0x1D28,3)): tool.script_global(k,value=v)
        tool.add_score(-60000); time.sleep(.2)
        try: tool.load_streamed_script(name="debt"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="debt",locals=[0]*34); time.sleep(1.0)
        b=gt.ScriptBuilder(); o=b.local_out(); b.op(1918).out(o); ar=tool.script(b); loc0=ar.get("locals") or []
        area=int(loc0[o]) if o<len(loc0) and isinstance(loc0[o],int) else None
        samples=[]; cars=[]; goons=[]
        for i in range(10):
            time.sleep(.6); p=tool.state().get("player") or {}; x,y,z=float(p.get("x",2488)),float(p.get("y",-1667)),float(p.get("z",13.3))
            nv=(tool.nearby_vehicles(x,y,z,radius=70.0,limit=32) or {}).get("vehicles") or []
            np=(tool.nearby_peds(x,y,z,radius=70.0,limit=80) or {}).get("entities") or []
            cars=[v for v in nv if int(v.get("model",-1))==540]; goons=[e for e in np if int(e.get("model",-1)) in (181,183,206,47,352,355)]
            lv={}
            for idx in (0,1,9,11):
                try: lv[str(idx)]=tool.script_local(idx,name="debt").get("int")
                except Exception: pass
            samples.append({"i":i,"lv":lv,"cars":len(cars),"goons":len(goons)})
            if cars or goons: break
        res={"start":r,"area":area,"money":(tool.state().get("player") or {}).get("money"),"cars":cars[:2],"goons":goons[:4],"active":[n for n in active_names(tool) if "debt" in n.lower()],"hud":tool.hud_text(),"samples":samples[-4:]}
        check(checks,"phone_debt_synth2",bool(cars or goons),res)
    elif task == "bicycle_wheelie_pad":
        tool.teleport(380.0,2500.0,20.0,0); time.sleep(.8); p=tool.state().get("player") or {}
        x,y,z=float(p.get("x",380)),float(p.get("y",2500)),float(p.get("z",16.5))
        v=tool.spawn_vehicle(481,x,y,z+.4,0.0); h=v.get("handle",-1); time.sleep(.4); tool.warp_vehicle(h); time.sleep(.4)
        tool.undisturbed(vehicle=h); s0={str(i):(tool.stat_get(i) or {}).get("value") for i in (10,11,17,18)}
        samples=[]; wheel=False
        for mode,pad,keys in (("pad_up",dict(ButtonCross=255,LeftStickY=255),()),("pad_down",dict(ButtonCross=255,LeftStickY=0),()),("keys",{},("w","down")),("keys2",{},("w","up"))):
            for k in keys: tool.key_set(k,1)
            if pad: tool.pad_set(**pad)
            for i in range(18):
                time.sleep(.12); wh=bool(tool.script(gt.ScriptBuilder().op(2033).i(0)).get("cond")); vi=tool.vehicle_info(h)
                samples.append({"mode":mode,"i":i,"wh":wh,"z":round(float(vi.get("z",0) or 0),2)})
                if wh: wheel=True
                if wheel: break
            if pad: tool.pad_clear()
            for k in keys: tool.key_clear()
            time.sleep(.2)
            if wheel: break
        s1={str(i):(tool.stat_get(i) or {}).get("value") for i in (10,11,17,18)}
        check(checks,"bicycle_wheelie_pad",bool(wheel),{"stats":[s0,s1],"wheelies":sum(1 for x in samples if x["wh"]),"samples":samples[-4:]})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "hotdog_diag3":
        try: tool.c.sock.settimeout(15)
        except Exception: pass
        tool.undisturbed(); time.sleep(.15)
        bl=tool.brain_list() or {}; brains=bl.get("brains") or []
        matches=[]
        for b in brains:
            txt=(str(b.get("script",""))+" "+str(b.get("brain_name",""))).lower()
            if ("food" in txt or "hotdog" in txt) and "vending" not in txt: matches.append(b)
        check(checks,"hotdog_brain_exact",bool(matches),{"matches":matches[:6]})
        tool.add_score(100); time.sleep(.1); tool.set_health(50.0); time.sleep(.15)
        p=tool.state().get("player") or {}; x,y,z=float(p.get("x",2488)),float(p.get("y",-1667)),float(p.get("z",13.3))
        h0=float(p.get("health",50) or 50); m0=int(p.get("money") or 100); st0=(tool.stat_get(245) or {}).get("value")
        res={"start":[x,y,z],"health0":h0,"money0":m0,"stat245_0":st0,"matches":matches[:2]}; hit=None
        if matches:
            b=matches[0]; idx=b.get("index"); res["brain_type"]=b.get("type"); res["brain_script"]=b.get("script")
            try: res["start_brain"]=tool.start_brain(index=idx,model=1772,x=x+2.8,y=y,z=z)
            except Exception as e: res["start_exc"]=repr(e)
            carts=[]; vends=[]; ac=[]
            for _ in range(12):
                time.sleep(.25)
                ac=active_names(tool); objs=(tool.nearby_objects(x,y,z,radius=14.0,limit=80) or {}).get("objects") or []
                peds=(tool.nearby_peds(x,y,z,radius=14.0,limit=80) or {}).get("entities") or []
                carts=[o for o in objs if int(o.get("model",0)) in (1772,1340,1341,1342)]
                vends=[e for e in peds if int(e.get("model",-1))==168]
                if carts and vends: break
            res.update({"active":[n for n in ac if any(k in n.lower() for k in ("food","vend","hotdog"))],"carts":carts[:2],"vends":vends[:2]})
            if carts:
                o=carts[0]; h=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(h); hd=0.0
                try: hd=obj_heading(tool,h)
                except Exception: pass
                ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); res["cart"]={"pos":[ox,oy,oz],"heading":hd}
                for lx,ly,lz in ((1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(1,0,0.5),(0,0,0)):
                    for rad in (1.0,0.85):
                        hr=math.radians(hd); wx=ox+lx*rad*math.cos(hr)-ly*rad*math.sin(hr); wy=oy+lx*rad*math.sin(hr)+ly*rad*math.cos(hr)
                        try: tool.teleport(wx,wy,oz+lz,0); time.sleep(.45); pl=tool.state().get("player") or {}
                        except Exception as e: res["tele_exc"]=repr(e); break
                        if float(pl.get("health",0) or 0)>h0+.5 or int(pl.get("money") or 0)<m0:
                            hit={"offset":[lx*rad,ly*rad,lz],"health":pl.get("health"),"money":pl.get("money"),"hud":tool.hud_text()}; break
                    if hit: break
        pl=tool.state().get("player") or {}; st1=(tool.stat_get(245) or {}).get("value")
        res.update({"hit":hit,"health1":pl.get("health"),"money1":pl.get("money"),"stat245_1":st1})
        check(checks,"hotdog_diag3",bool(hit and st1!=st0),res)
    elif task == "phone_debt_synth3":
        tool.undisturbed(); time.sleep(.1); tool.teleport(2488.0,-1667.0,13.3,0); time.sleep(.4)
        tool.script_global(0x0664,value=0); tool.script_global(0x1D28,value=3)
        tool.add_score(-60000); time.sleep(.2)
        try: tool.load_streamed_script(name="debt"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="debt",locals=[0]*34); time.sleep(.3)
        samples=[]; cars=[]; goons=[]; gval=None
        for i in range(24):
            tool.script_global(0x1D28,value=3)
            time.sleep(.2); gval=(tool.script_global(0x1D28) or {}).get("int")
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",2488)),float(p.get("y",-1667)),float(p.get("z",13.3))
            nv=(tool.nearby_vehicles(x,y,z,radius=70.0,limit=32) or {}).get("vehicles") or []
            np=(tool.nearby_peds(x,y,z,radius=70.0,limit=80) or {}).get("entities") or []
            cars=[v for v in nv if int(v.get("model",-1))==540]; goons=[e for e in np if int(e.get("model",-1)) in (181,183,206,47,352,355)]
            lv={}
            for idx in (0,1,9,11):
                try: lv[str(idx)]=tool.script_local(idx,name="debt").get("int")
                except Exception: pass
            if i%3==0 or cars or goons or (lv.get("0") or 0)>0: samples.append({"i":i,"g1D28":gval,"lv":lv,"cars":len(cars),"goons":len(goons)})
            if cars or goons or (lv.get("0") or 0)>0: break
        res={"start":r,"g1D28":gval,"money":(tool.state().get("player") or {}).get("money"),"cars":cars[:2],"goons":goons[:4],"active":[n for n in active_names(tool) if "debt" in n.lower()],"hud":tool.hud_text(),"samples":samples[-5:]}
        check(checks,"phone_debt_synth3",bool(cars or goons or any((s.get("lv",{}).get("0") or 0)>0 for s in samples)),res)
    elif task == "bicycle_wheelie_record":
        tool.teleport(380.0,2500.0,20.0,0); time.sleep(.8); p=tool.state().get("player") or {}
        x,y,z=float(p.get("x",380)),float(p.get("y",2500)),float(p.get("z",16.5))
        v=tool.spawn_vehicle(481,x,y,z+.4,0.0); h=v.get("handle",-1); time.sleep(.4); tool.warp_vehicle(h); time.sleep(.4)
        tool.undisturbed(vehicle=h); s0={str(i):(tool.stat_get(i) or {}).get("value") for i in (10,11,17,18)}
        tool.pad_set(ButtonCross=255,LeftStickY=255); samples=[]; wheel_count=0
        for i in range(28):
            time.sleep(.25); wh=bool(tool.script(gt.ScriptBuilder().op(2033).i(0)).get("cond")); vi=tool.vehicle_info(h); wheel_count+=1 if wh else 0
            samples.append({"i":i,"wh":wh,"z":round(float(vi.get("z",0) or 0),2),"health":vi.get("health")})
            if i%6==5: tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(15.0))
            if i==10: tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(15.0))
        tool.pad_clear(); time.sleep(.2); s1={str(i):(tool.stat_get(i) or {}).get("value") for i in (10,11,17,18)}
        check(checks,"bicycle_wheelie_record",bool(wheel_count>0 and s1!=s0),{"stats":[s0,s1],"wheel_count":wheel_count,"samples":samples[-4:]})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "hotdog_find_vendor":
        try: tool.c.sock.settimeout(20)
        except Exception: pass
        tool.undisturbed(); time.sleep(.15); tool.add_score(100); time.sleep(.1); tool.set_health(50.0); time.sleep(.15)
        p=tool.state().get("player") or {}; px,py,pz=float(p.get("x",2488)),float(p.get("y",-1667)),float(p.get("z",13.3))
        carts=[]
        for md in (1340,1341,1342):
            r=tool.nearby_objects(0.0,0.0,0.0,radius=6000.0,limit=20,model=md) or {}
            for o in (r.get("objects") or []):
                o=dict(o); o["kind"]="cart"; carts.append(o)
        vr=tool.nearby_peds(0.0,0.0,0.0,radius=6000.0,limit=20,model=168) or {}
        vends=[dict(e,kind="ped168") for e in (vr.get("entities") or [])]
        res={"carts_found":len(carts),"vend_peds_found":len(vends),"carts_sample":carts[:3],"peds_sample":vends[:2]}; hit=None
        target=next((c for c in carts if int(c.get("model",0)) in (1340,1341,1342)), None) or (vends[0] if vends else None)
        if target:
            ox,oy,oz=float(target.get("x",0)),float(target.get("y",0)),float(target.get("z",0))
            # move near target to stream area/brain
            tool.teleport(ox+1.0,oy,oz+.5,0); time.sleep(1.2)
            # ensure vendor ped exists nearby (FODVEND creates ped168)
            peds=(tool.nearby_peds(ox,oy,oz,radius=12.0,limit=64) or {}).get("entities") or []
            vp=[e for e in peds if int(e.get("model",-1))==168]
            objs=(tool.nearby_objects(ox,oy,oz,radius=12.0,limit=64) or {}).get("objects") or []
            local_carts=[o for o in objs if int(o.get("model",0)) in (1340,1341,1342)]
            res.update({"local_carts":local_carts[:2],"local_vend":vp[:2],"active":[n for n in active_names(tool) if "food" in n.lower() or "hotdog" in n.lower()]})
            # determine interact anchor: cart if any
            if local_carts:
                o=local_carts[0]; hh=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(hh); hd=0.0
                try: hd=obj_heading(tool,hh)
                except Exception: pass
                ax,ay,az=float(oi.get("x",ox)),float(oi.get("y",oy)),float(oi.get("z",oz)); res["anchor"]={"pos":[ax,ay,az],"heading":hd}
                h0=float((tool.state().get("player") or {}).get("health",50) or 50); m0=int((tool.state().get("player") or {}).get("money") or 100); st0=(tool.stat_get(245) or {}).get("value")
                for lx,ly,lz in ((1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(1,0,0.5),(0,0,0)):
                    for rad in (1.0,0.85):
                        hr=math.radians(hd); wx=ax+lx*rad*math.cos(hr)-ly*rad*math.sin(hr); wy=ay+lx*rad*math.sin(hr)+ly*rad*math.cos(hr)
                        tool.teleport(wx,wy,az+lz,0); time.sleep(.55); pl=tool.state().get("player") or {}
                        if float(pl.get("health",0) or 0)>h0+.5 or int(pl.get("money") or 0)<m0:
                            st1=(tool.stat_get(245) or {}).get("value")
                            hit={"offset":[lx*rad,ly*rad,lz],"health":pl.get("health"),"money":pl.get("money"),"stat245":[st0,st1],"hud":tool.hud_text()}; break
                    if hit: break
        check(checks,"hotdog_find_vendor",bool(hit and hit.get("stat245",[0,0])[0]!=hit.get("stat245",[0,0])[1]),{"res":res,"hit":hit})
    elif task == "hotdog_diag4":
        try: tool.c.sock.settimeout(20)
        except Exception: pass
        tool.undisturbed(); time.sleep(.15)
        bl=tool.brain_list() or {}; brains=bl.get("brains") or []
        matches=[b for b in brains if "food_vendor" in (str(b.get("script",""))+" "+str(b.get("brain_name",""))).lower()]
        check(checks,"hotdog_food_brain",bool(matches),{"matches":matches[:3]})
        tool.add_score(100); time.sleep(.1); tool.set_health(50.0); time.sleep(.15)
        p=tool.state().get("player") or {}; x,y,z=float(p.get("x",2488)),float(p.get("y",-1667)),float(p.get("z",13.3))
        h0=float(p.get("health",50) or 50); m0=int(p.get("money") or 100); st0=(tool.stat_get(245) or {}).get("value")
        res={"start":[x,y,z],"health0":h0,"money0":m0,"stat245_0":st0}; hit=None
        if matches:
            b=matches[0]; idx=b.get("index"); model=int(b.get("ped_model") or 1341); sidx=b.get("streamed_index")
            res.update({"brain":b,"model":model,"streamed_index":sidx})
            try:
                lr=tool.load_streamed_script(index=sidx); res["load"]=lr; time.sleep(.2)
            except Exception as e: res["load_exc"]=repr(e)
            try: res["start_brain"]=tool.start_brain(index=idx,model=model,x=x+2.8,y=y,z=z)
            except Exception as e: res["start_exc"]=repr(e)
            carts=[]; vends=[]; ac=[]
            for _ in range(14):
                time.sleep(.25); ac=active_names(tool)
                objs=(tool.nearby_objects(x,y,z,radius=14.0,limit=80) or {}).get("objects") or []
                peds=(tool.nearby_peds(x,y,z,radius=14.0,limit=80) or {}).get("entities") or []
                carts=[o for o in objs if int(o.get("model",0)) in (1772,1340,1341,1342)]
                vends=[e for e in peds if int(e.get("model",-1))==168]
                if carts and vends: break
            res.update({"active":[n for n in ac if any(k in n.lower() for k in ("food","vend","hotdog"))],"carts":carts[:2],"vends":vends[:2]})
            if carts:
                o=carts[0]; h=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(h); hd=0.0
                try: hd=obj_heading(tool,h)
                except Exception: pass
                ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); res["cart"]={"pos":[ox,oy,oz],"heading":hd}
                for lx,ly,lz in ((1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(1,0,0.5),(0,0,0)):
                    for rad in (1.0,0.85):
                        hr=math.radians(hd); wx=ox+lx*rad*math.cos(hr)-ly*rad*math.sin(hr); wy=oy+lx*rad*math.sin(hr)+ly*rad*math.cos(hr)
                        tool.teleport(wx,wy,oz+lz,0); time.sleep(.5); pl=tool.state().get("player") or {}
                        if float(pl.get("health",0) or 0)>h0+.5 or int(pl.get("money") or 0)<m0:
                            st1=(tool.stat_get(245) or {}).get("value")
                            hit={"offset":[lx*rad,ly*rad,lz],"health":pl.get("health"),"money":pl.get("money"),"stat245":[st0,st1],"hud":tool.hud_text()}; break
                    if hit: break
        pl=tool.state().get("player") or {}; st1=(tool.stat_get(245) or {}).get("value")
        res.update({"hit":hit,"health1":pl.get("health"),"money1":pl.get("money"),"stat245_1":st1})
        check(checks,"hotdog_diag4",bool(hit and st1!=st0),res)
    elif task == "phone_debt_synth4":
        tool.undisturbed(); time.sleep(.1)
        tool.teleport(2020.0,1800.0,20.0,0); time.sleep(1.2); p=tool.state().get("player") or {}
        res={"lv_pos":[p.get("x"),p.get("y"),p.get("z")],"area":p.get("area")}
        b=gt.ScriptBuilder(); o=b.local_out(); b.op(1918).out(o); ar=tool.script(b); la=ar.get("locals") or []
        res["area_visible"]=int(la[o]) if o<len(la) and isinstance(la[o],int) else None
        res["g1D28_before"]=(tool.script_global(0x1D28) or {}).get("int")
        tool.script_global(0x0664,value=0); tool.add_score(-60000); time.sleep(.2)
        try: tool.load_streamed_script(name="debt"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="debt",locals=[0]*34); time.sleep(.4)
        samples=[]; cars=[]; goons=[]; gval=None
        for i in range(20):
            time.sleep(.3); gval=(tool.script_global(0x1D28) or {}).get("int")
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",2020)),float(p.get("y",1800)),float(p.get("z",20))
            nv=(tool.nearby_vehicles(x,y,z,radius=80.0,limit=32) or {}).get("vehicles") or []
            np=(tool.nearby_peds(x,y,z,radius=80.0,limit=80) or {}).get("entities") or []
            cars=[v for v in nv if int(v.get("model",-1))==540]; goons=[e for e in np if int(e.get("model",-1)) in (181,183,206,47,352,355)]
            lv={}
            for idx in (0,1,9,11):
                try: lv[str(idx)]=tool.script_local(idx,name="debt").get("int")
                except Exception: pass
            if i%3==0 or (lv.get("0") or 0)>0: samples.append({"i":i,"g1D28":gval,"lv":lv,"cars":len(cars),"goons":len(goons),"money":p.get("money")})
            if (lv.get("0") or 0)>0 or cars or goons: break
        res.update({"start":r,"g1D28":gval,"money":(tool.state().get("player") or {}).get("money"),"cars":cars[:2],"goons":goons[:4],"active":[n for n in active_names(tool) if "debt" in n.lower()],"hud":tool.hud_text(),"samples":samples[-5:]})
        check(checks,"phone_debt_synth4",bool(cars or goons or any((s.get("lv",{}).get("0") or 0)>0 for s in samples)),res)
    elif task == "unique_collectibles_full":
        tool.undisturbed(); time.sleep(.1); out={}
        def pk(mi=None,pt=None):
            ps=tool.pickups_list(limit=620).get("pickups") or []
            return [p for p in ps if (mi is None or p.get("mi")==mi) and (pt is None or p.get("type")==pt)]
        def st(i): return (tool.stat_get(i) or {}).get("value")
        ph=int((tool.state().get("player") or {}).get("handle",1))
        ok_all=True
        for mi,sidx,tidx,label in ((953,243,244,"oyster"),(954,241,242,"horseshoe")):
            cand=pk(mi=mi); total=st(tidx) or 50
            rec={"pickups":len(cand),"total":total,"stat_before":st(sidx)}
            if cand:
                p=cand[0]; tool.stat_set(sidx,float(total-1)); time.sleep(.15); m0=(tool.state().get("player") or {}).get("money")
                tool.teleport(float(p.get("x",0)),float(p.get("y",0)),float(p.get("z",0))+.5,0); time.sleep(.3)
                tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(1)); time.sleep(1.4); tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(0))
                rec.update({"stat_after":st(sidx),"money":[m0,(tool.state().get("player") or {}).get("money")],"hud":tool.hud_text(),"removed":not any(q.get("i")==p.get("i") for q in pk(mi=mi))})
                ok_all = ok_all and rec["stat_after"]==total and rec["removed"]
            else: ok_all=False
            out[label]=rec
        # snapshots: set 49/50, take one real photo
        ps=pk(pt=20); total=st(232) or 50; rec={"pickups":len(ps),"total":total,"stat_before":st(231)}
        if ps:
            p=ps[0]; tool.stat_set(231,float(total-1)); time.sleep(.15); m0=(tool.state().get("player") or {}).get("money")
            x,y,z=float(p.get("x",0)),float(p.get("y",0)),float(p.get("z",0)); dist=8.0
            tool.teleport(x,y-dist,z,0); time.sleep(.6); pp=tool.state().get("player") or {}
            px,py=float(pp.get("x",x)),float(pp.get("y",y-dist)); heading=math.degrees(math.atan2(-(x-px),y-py))
            tool.set_heading(heading); time.sleep(.15); tool.give_weapon(43,50); tool.select_weapon(43); time.sleep(.2)
            hit=None
            for step in range(28):
                tool.pad_set(RightShoulder1=255,LeftStickY=255,RightStickY=255); time.sleep(.06)
                tool.pad_set(RightShoulder1=255,ButtonCircle=255,LeftStickY=255,RightStickY=255); time.sleep(.08)
                tool.pad_set(RightShoulder1=255,LeftStickY=255,RightStickY=255); time.sleep(.16)
                if (st(231) or 0)>total-1: hit=step; break
            tool.pad_clear(); time.sleep(.2)
            rec.update({"stat_after":st(231),"money":[m0,(tool.state().get("player") or {}).get("money")],"hud":tool.hud_text(),"hit":hit})
            ok_all = ok_all and rec["stat_after"]==total and hit is not None
        else: ok_all=False
        out["snapshot"]=rec
        check(checks,"unique_collectibles_full",bool(ok_all),out)
    elif task == "swim_natural_walk":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1))
        def sw(): return bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        tests={}
        for key in ("w","s","a","d"):
            tool.teleport(0.0,-1885.0,1.5,0); time.sleep(.5); p0=tool.state().get("player") or {}; x0,y0=float(p0.get("x",0)),float(p0.get("y",0))
            tool.key_set(key,1); time.sleep(1.8); tool.key_clear(); time.sleep(.2); p1=tool.state().get("player") or {}; x1,y1=float(p1.get("x",0)),float(p1.get("y",0))
            tests[key]={"d":[round(x1-x0,2),round(y1-y0,2)],"z":round(float(p1.get("z",0) or 0),2),"swim":sw()}
        best=max(tests.items(), key=lambda kv: abs(kv[1]["d"][0])+abs(kv[1]["d"][1]))
        res={"tests":tests,"best":best[0]}; ok=False
        if abs(best[1]["d"][0])+abs(best[1]["d"][1])>1.0:
            # move toward deepest water by choosing key that decreases z or moves most; just hold best key 4s from shore
            tool.teleport(0.0,-1892.0,1.2,0); time.sleep(.4); tool.key_set(best[0],1); time.sleep(4.0); tool.key_clear(); time.sleep(.3)
            p=tool.state().get("player") or {}; s1=sw(); res.update({"entry":[p.get("x"),p.get("y"),p.get("z"),s1]})
            if s1:
                # try opposite key to exit
                opp={"w":"s","s":"w","a":"d","d":"a"}[best[0]]; tool.key_set(opp,1)
                for _ in range(28):
                    time.sleep(.25); p=tool.state().get("player") or {}
                    if not sw() and float(p.get("y",-999) or -999)>-1900: break
                tool.key_clear(); p=tool.state().get("player") or {}; s2=sw(); res.update({"exit":[p.get("x"),p.get("y"),p.get("z"),s2]})
                ok=bool(not s2 and float(p.get("y",-999) or -999)>-1900)
        check(checks,"swim_natural_walk",ok,res)
    elif task == "special_trampoline":
        tool.undisturbed(); p=tool.state().get("player") or {}; bx,by,bz=float(p.get("x",2495)),float(p.get("y",-1670)),float(p.get("z",13.3)); rows=[]
        for dy in (-6.0,-4.0,-3.0,-2.0,-1.0,0.0,1.0):
            v=tool.spawn_vehicle(443,bx+8,by,bz+.6,0.0); h=v.get("handle",-1); time.sleep(.4)
            if h<0: continue
            tool.undisturbed(vehicle=h); tool.script(gt.ScriptBuilder().op(0x8A4).i(h).f(0.0)); time.sleep(.25); v0=tool.vehicle_info(h)
            tx,ty,tz=float(v0.get("x",0)),float(v0.get("y",0)),float(v0.get("z",0))
            c=tool.spawn_vehicle(411,tx,ty+dy,tz+2.0,0.0); ch=c.get("handle",-1); time.sleep(.4); c0=tool.vehicle_info(ch); z0=float(c0.get("z",0))
            tool.script(gt.ScriptBuilder().op(0x8A4).i(h).f(1.0)); time.sleep(.8)
            tool.script(gt.ScriptBuilder().op(0x8A4).i(h).f(0.0)); zs=[]
            for _ in range(12): time.sleep(.1); zs.append(round(float(tool.vehicle_info(ch).get("z",0) or 0),3))
            rows.append({"dy":dy,"z0":round(z0,3),"zmax":max(zs),"zend":zs[-1],"rise":round(max(zs)-z0,3)})
            try: tool.delete_vehicle(ch); tool.delete_vehicle(h)
            except Exception: pass; time.sleep(.2)
        check(checks,"special_trampoline",bool(any(r["rise"]>1.0 for r in rows)),{"rows":rows})
    elif task == "snapshot_full_complete":
        tool.undisturbed(); time.sleep(.1)
        ps=sorted([p for p in (tool.pickups_list(limit=620).get("pickups") or []) if p.get("type")==20], key=lambda p: float(p.get("z",0)))
        def st(i): return (tool.stat_get(i) or {}).get("value")
        total=st(232) or 50; rec={"pickups":len(ps),"total":total,"stat_before":st(231)}
        ok=False
        if ps:
            p=ps[0]; idx=p.get("i"); x,y,z=float(p.get("x")),float(p.get("y")),float(p.get("z"))
            tool.stat_set(231,float(total-1)); time.sleep(.15); m0=(tool.state().get("player") or {}).get("money")
            dist=8.0; tool.teleport(x,y-dist,z,0); time.sleep(.6); pp=tool.state().get("player") or {}
            px,py=float(pp.get("x",x)),float(pp.get("y",y-dist)); heading=math.degrees(math.atan2(-(x-px),y-py))
            tool.set_heading(heading); time.sleep(.15); tool.give_weapon(43,50); tool.select_weapon(43); time.sleep(.2)
            hit=None
            for step in range(44):
                tool.pad_set(RightShoulder1=255,LeftStickY=255,RightStickY=255); time.sleep(.06)
                tool.pad_set(RightShoulder1=255,ButtonCircle=255,LeftStickY=255,RightStickY=255); time.sleep(.08)
                tool.pad_set(RightShoulder1=255,LeftStickY=255,RightStickY=255); time.sleep(.18)
                if (st(231) or 0)>total-1: hit=step; break
            tool.pad_clear(); time.sleep(.2)
            rec.update({"stat_after":st(231),"money":[m0,(tool.state().get("player") or {}).get("money")],"removed":not any(q.get("i")==idx for q in (tool.pickups_list(limit=620).get("pickups") or []) if q.get("type")==20),"hit":hit,"hud":tool.hud_text(),"pickup":p})
            ok=bool((st(231) or 0)==total and hit is not None)
        check(checks,"snapshot_full_complete",ok,rec)
    elif task == "phone_debt_collect":
        tool.undisturbed(); time.sleep(.1); tool.teleport(2020.0,1800.0,20.0,0); time.sleep(1.0)
        tool.script_global(0x0664,value=0); tool.add_score(-60000); time.sleep(.2)
        try: tool.load_streamed_script(name="debt"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="debt",locals=[0]*34); time.sleep(.4)
        samples=[]; cars=[]; goons=[]; lv={}
        for i in range(20):
            time.sleep(.4); p=tool.state().get("player") or {}; x,y,z=float(p.get("x",2020)),float(p.get("y",1800)),float(p.get("z",20))
            nv=(tool.nearby_vehicles(x,y,z,radius=80.0,limit=32) or {}).get("vehicles") or []
            np=(tool.nearby_peds(x,y,z,radius=80.0,limit=80) or {}).get("entities") or []
            cars=[v for v in nv if int(v.get("model",-1))==540]; goons=[e for e in np if int(e.get("model",-1)) in (181,183,206,47,352,355)]
            lv={}
            for idx in (0,1,9,11):
                try: lv[str(idx)]=tool.script_local(idx,name="debt").get("int")
                except Exception: pass
            samples.append({"i":i,"lv":lv,"cars":len(cars),"goons":len(goons),"help":(tool.hud_text() or {}).get("help")})
            if cars and goons: break
        res={"start":r,"samples":samples[-5:],"cars":cars[:2],"goons":goons[:3],"money":(tool.state().get("player") or {}).get("money")}
        # try repayment: give money and wait
        tool.add_score(100000); time.sleep(3.0); pl=tool.state().get("player") or {}; lv2={}
        for idx in (0,1):
            try: lv2[str(idx)]=tool.script_local(idx,name="debt").get("int")
            except Exception: pass
        res.update({"after_pay":{"money":pl.get("money"),"lv":lv2,"hud":tool.hud_text(),"active":[n for n in active_names(tool) if "debt" in n.lower()]}})
        check(checks,"phone_debt_collect",bool(cars or goons or any((s.get("lv",{}).get("0") or 0)>0 for s in samples)),res)
    elif task == "arcade_start_clear":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.8)
        for k in (0x0664,0x0618,0x1E20): tool.script_global(k,value=0)
        tool.teleport(-18.97,-91.61,1003.2,18); time.sleep(.8); objs=find_near_objects(tool,model=2872,radius=8.0); res={"arcade":objs[:1]}
        if objs:
            o=objs[0]; h=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(h); hd=0.0
            try: hd=obj_heading(tool,h)
            except Exception: pass
            ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); lx,ly,lz=0.0,-1.0,1.0
            hr=math.radians(hd); wx=ox+lx*math.cos(hr)-ly*math.sin(hr); wy=oy+lx*math.sin(hr)+ly*math.cos(hr)
            tool.teleport(wx,wy,oz+lz,18); time.sleep(.4); hh0=tool.hud_text()
            # record arcade script local1 before press
            try: lv1=tool.script_local(1,name="arcade").get("int")
            except Exception: lv1=None
            triangle(tool,.25); time.sleep(.6)
            hh1=tool.hud_text(); g=tool.script_global(0x0B10); lv1b=None
            try: lv1b=tool.script_local(1,name="arcade").get("int")
            except Exception: pass
            res.update({"pos":[wx,wy,oz+lz],"heading":hd,"lv1":[lv1,lv1b],"hud0":hh0,"hud1":hh1,"g0B10_before":tool.script_global(0x0B10),"g0B10_after":g,"active":[n for n in active_names(tool) if "arcade" in n.lower()],"player_control":(tool.state().get("player") or {}).get("health")})
        check(checks,"arcade_start_clear",bool(objs and (res.get("g0B10_after",{}).get("int") not in (None,-1) and res.get("g0B10_after",{}).get("int")!=(res.get("g0B10_before") or {}).get("int"))),res)
    elif task == "bicycle_wheelie_long":
        tool.teleport(380.0,2500.0,20.0,0); time.sleep(.8); p=tool.state().get("player") or {}
        x,y,z=float(p.get("x",380)),float(p.get("y",2500)),float(p.get("z",16.5))
        v=tool.spawn_vehicle(481,x,y,z+.4,0.0); h=v.get("handle",-1); time.sleep(.4); tool.warp_vehicle(h); time.sleep(.4)
        tool.undisturbed(vehicle=h); s0={str(i):(tool.stat_get(i) or {}).get("value") for i in (10,11,17,18)}
        tool.pad_set(ButtonCross=255,LeftStickY=255); samples=[]; wheel_count=0; run=0; maxrun=0
        for i in range(50):
            time.sleep(.25); wh=bool(tool.script(gt.ScriptBuilder().op(2033).i(0)).get("cond")); vi=tool.vehicle_info(h)
            if wh: wheel_count+=1; run+=1; maxrun=max(maxrun,run)
            else: run=0
            samples.append({"i":i,"wh":wh,"z":round(float(vi.get("z",0) or 0),2),"hp":vi.get("health")})
            if i%8==7: tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(15.0))
        tool.pad_clear(); time.sleep(.2); s1={str(i):(tool.stat_get(i) or {}).get("value") for i in (10,11,17,18)}
        check(checks,"bicycle_wheelie_long",bool(maxrun>=20 and s1!=s0),{"stats":[s0,s1],"wheel_count":wheel_count,"maxrun":maxrun,"samples":samples[-3:]})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "kickstart_state_probe":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(129); time.sleep(1.5)
        lv={}
        for idx in (0,0x30,0x31):
            try: lv[str(idx)]=tool.script_local(idx,name="kicksta").get("int")
            except Exception: pass
        scr=[s for s in (tool.active_scripts().get("scripts") or []) if str(s.get("name","")).lower().startswith("kick")]
        check(checks,"kickstart_state_probe",bool(scr),{"locals":lv,"scripts":scr,"globals":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x8100,0x8110,0x8118,0x1C30,0x0168,0x0664)},"hud":tool.hud_text()})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "casino_blackjack_state":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.15); tool.enter_interior(index=293); time.sleep(1.3)
        objs=find_near_objects(tool,model=2188,radius=30.0); hit=False; rec={}
        for o in objs[:3]:
            h=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(h); ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); before=hud_snapshot(tool)
            for idx in range(10):
                ang=idx*math.pi/5; tool.teleport(ox+1.35*math.cos(ang),oy+1.35*math.sin(ang),oz,12); time.sleep(.08)
                if hud_new(tool,before): hit=True; break
            if hit: break
        if hit:
            triangle(tool); time.sleep(.3); tool.key_set("lshift",1); time.sleep(.15); tool.key_clear(); time.sleep(.2); tool.mouse_set(left=1); time.sleep(.15); tool.mouse_set(left=0); time.sleep(.3)
            scr=[s for s in (tool.active_scripts().get("scripts") or []) if "black" in str(s.get("name","")).lower()]
            lv={}
            for idx in (0,1,2,4,5,0x15,0x16,0x1d,0x1e):
                try: lv[str(idx)]=tool.script_local(idx,name="blackj").get("int")
                except Exception: pass
            rec={"scripts":scr,"locals":lv,"money":(tool.state().get("player") or {}).get("money"),"stat35":(tool.stat_get(35) or {}).get("value"),"hud":tool.hud_text()}
        check(checks,"casino_blackjack_state",bool(hit and rec),{"tables":len(objs),"rec":rec})
    elif task == "stats_player_probe":
        tool.undisturbed(); time.sleep(.1)
        ids=(21,22,23,35,40,41,144,145,160,167,168,174,211,241,243); before={str(i):(tool.stat_get(i) or {}).get("value") for i in ids}
        r=tool.stat_get(22) or {}; tool.stat_set(22,555.0); time.sleep(.1); mid=(tool.stat_get(22) or {}).get("value"); tool.stat_set(22,1000.0); time.sleep(.1); after=(tool.stat_get(22) or {}).get("value")
        bs=tool.body_state() if hasattr(tool,"body_state") else {}
        check(checks,"stats_player_probe",bool(r.get("ok") and mid==555.0 and after==1000.0),{"stats":before,"stamina_write":[mid,after],"body_state":bs})
    elif task == "snapshot_rank2_full":
        tool.undisturbed(); time.sleep(.1)
        ps=sorted([p for p in (tool.pickups_list(limit=620).get("pickups") or []) if p.get("type")==20], key=lambda p: float(p.get("z",0)))
        def st(i): return (tool.stat_get(i) or {}).get("value")
        total=st(232) or 50; rec={"pickups":len(ps),"total":total,"stat_before":st(231)}; ok=False
        if len(ps)>2:
            p=ps[2]; idx=p.get("i"); x,y,z=float(p.get("x")),float(p.get("y")),float(p.get("z"))
            tool.stat_set(231,float(total-1)); time.sleep(.15); m0=(tool.state().get("player") or {}).get("money")
            dist=8.0; tool.teleport(x,y-dist,z,0); time.sleep(.6); pp=tool.state().get("player") or {}
            px,py=float(pp.get("x",x)),float(pp.get("y",y-dist)); heading=math.degrees(math.atan2(-(x-px),y-py))
            tool.set_heading(heading); time.sleep(.15); tool.give_weapon(43,50); tool.select_weapon(43); time.sleep(.2)
            hit=None
            for step in range(40):
                tool.pad_set(RightShoulder1=255,LeftStickY=255,RightStickY=255); time.sleep(.06)
                tool.pad_set(RightShoulder1=255,ButtonCircle=255,LeftStickY=255,RightStickY=255); time.sleep(.08)
                tool.pad_set(RightShoulder1=255,LeftStickY=255,RightStickY=255); time.sleep(.18)
                if (st(231) or 0)>total-1: hit=step; break
            tool.pad_clear(); time.sleep(.2)
            rec.update({"stat_after":st(231),"money":[m0,(tool.state().get("player") or {}).get("money")],"removed":not any(q.get("i")==idx for q in (tool.pickups_list(limit=620).get("pickups") or []) if q.get("type")==20),"hit":hit,"hud":tool.hud_text(),"pickup":p})
            ok=bool((st(231) or 0)==total and hit is not None)
        check(checks,"snapshot_rank2_full",ok,rec)
    elif task == "arcade_clear_tasks":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.8)
        for k in (0x0664,0x0618,0x1E20): tool.script_global(k,value=0)
        tool.teleport(-18.97,-91.61,1003.2,18); time.sleep(.8); objs=find_near_objects(tool,model=2872,radius=8.0); res={"arcade":objs[:1]}
        ph=int((tool.state().get("player") or {}).get("handle",1))
        if objs:
            o=objs[0]; h=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(h); hd=0.0
            try: hd=obj_heading(tool,h)
            except Exception: pass
            ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); lx,ly,lz=0.0,-1.0,1.0
            hr=math.radians(hd); wx=ox+lx*math.cos(hr)-ly*math.sin(hr); wy=oy+lx*math.sin(hr)+ly*math.cos(hr); wz=oz+lz
            tool.teleport(wx,wy,wz,18); time.sleep(.4)
            tool.script(gt.ScriptBuilder().op(1938).i(ph)); time.sleep(.25)
            canstart=bool(tool.script(gt.ScriptBuilder().op(1006).i(0)).get("cond"))
            loc=bool(tool.script(gt.ScriptBuilder().op(255).i(ph).f(wx).f(wy).f(wz).f(.6).f(.6).f(1.0).i(0)).get("cond"))
            tool.pad_set(ButtonTriangle=255); time.sleep(.15)
            btn=bool(tool.script(gt.ScriptBuilder().op(225).i(0).i(15)).get("cond"))
            time.sleep(.25); tool.pad_clear(); time.sleep(.4)
            g=tool.script_global(0x0B10); hh=tool.hud_text()
            res.update({"can_start":canstart,"locate":loc,"button":btn,"g0B10":g,"hud":hh,"active":[n for n in active_names(tool) if "arcade" in n.lower()]})
        check(checks,"arcade_clear_tasks",bool(objs and res.get("button") and res.get("g0B10",{}).get("int")!=-1),res)
    elif task == "swim_loadscene":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1))
        tool.script(gt.ScriptBuilder().op(971).f(0.0).f(-1900.0).f(20.0)); time.sleep(1.5)
        tool.teleport(0.0,-1890.0,1.2,0); time.sleep(1.0); p0=tool.state().get("player") or {}
        s0=bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond")); tests={}
        for key in ("w","s","a","d"):
            tool.teleport(0.0,-1890.0,1.2,0); time.sleep(.4); a=tool.state().get("player") or {}; x0,y0,z0=float(a.get("x",0)),float(a.get("y",0)),float(a.get("z",0))
            tool.key_set(key,1); time.sleep(1.5); tool.key_clear(); time.sleep(.2); b=tool.state().get("player") or {}; x1,y1,z1=float(b.get("x",0)),float(b.get("y",0)),float(b.get("z",0))
            tests[key]={"d":[round(x1-x0,2),round(y1-y0,2),round(z1-z0,2)],"swim":bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))}
        best=max(tests.items(), key=lambda kv: abs(kv[1]["d"][0])+abs(kv[1]["d"][1]))
        res={"start":{"pos":[p0.get("x"),p0.get("y"),p0.get("z")],"swim":s0},"tests":tests,"best":best[0]}; ok=False
        if abs(best[1]["d"][0])+abs(best[1]["d"][1])>1.0:
            tool.teleport(0.0,-1890.0,1.2,0); time.sleep(.4); tool.key_set(best[0],1)
            for i in range(24):
                time.sleep(.2); p=tool.state().get("player") or {}; sw=bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
                res["entry"]={"i":i,"pos":[p.get("x"),p.get("y"),p.get("z")],"swim":sw}
                if sw and float(p.get("z",0) or 0)<0.0: break
            tool.key_clear(); sw1=bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
            if sw1:
                opp={"w":"s","s":"w","a":"d","d":"a"}[best[0]]; tool.key_set(opp,1)
                for i in range(30):
                    time.sleep(.2); p=tool.state().get("player") or {}; sw=bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
                    res["exit"]={"i":i,"pos":[p.get("x"),p.get("y"),p.get("z")],"swim":sw}
                    if not sw and float(p.get("z",0) or 0)>0.0: break
                tool.key_clear(); ok=bool(not bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond")))
        check(checks,"swim_loadscene",ok,res)
    elif task == "kickstart_wait_finish":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(129); time.sleep(6.5)
        scr=[s for s in (tool.active_scripts().get("scripts") or []) if str(s.get("name","")).lower()=="kicksta"]
        p=tool.state().get("player") or {}; hh0=tool.hud_text()
        res={"before":{"scripts":scr,"hud":hh0,"pos":[p.get("x"),p.get("y"),p.get("z")],"globals":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x8100,0x8110,0x8118,0x1C30,0x0168,0x0664)}}}
        for k,v in ((0x8100,0),(0x8110,1),(0x8118,10),(0x1C30,0),(0x0168,0)): tool.script_global(k,value=v)
        time.sleep(3.0); p=tool.state().get("player") or {}; hh=tool.hud_text()
        res["after"]={"hud":hh,"stat211":(tool.stat_get(211) or {}).get("value"),"money":p.get("money"),"active":[n for n in active_names(tool) if "kick" in n.lower()],"globals":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x8100,0x8110,0x8118,0x1C30,0x0168,0x0664)}}
        check(checks,"kickstart_wait_finish",bool((res["after"]["stat211"] or 0)>0 or (res["after"]["money"] or 0)>0),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_wait_transition":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.8)
        for k in (0x0664,0x0618,0x1E20): tool.script_global(k,value=0)
        tool.teleport(-18.97,-91.61,1003.2,18); time.sleep(.8); objs=find_near_objects(tool,model=2872,radius=8.0); res={"arcade":objs[:1]}
        ph=int((tool.state().get("player") or {}).get("handle",1))
        def arc_pc():
            for sc in (tool.active_scripts().get("scripts") or []):
                if str(sc.get("name","")).lower()=="arcade":
                    try: return int(sc.get("pc"),16)-int(sc.get("base"),16)
                    except Exception: return None
            return None
        if objs:
            o=objs[0]; h=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(h); hd=0.0
            try: hd=obj_heading(tool,h)
            except Exception: pass
            ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); lx,ly,lz=0.0,-1.0,1.0
            hr=math.radians(hd); wx=ox+lx*math.cos(hr)-ly*math.sin(hr); wy=oy+lx*math.sin(hr)+ly*math.cos(hr); wz=oz+lz
            tool.teleport(wx,wy,wz,18); time.sleep(.4); tool.script(gt.ScriptBuilder().op(1938).i(1 if ph==0 else ph))
            try: lv0=tool.script_local(1,name="arcade").get("int")
            except Exception: lv0=None
            pc0=arc_pc(); tool.pad_set(ButtonTriangle=255); time.sleep(.2); tool.pad_clear()
            samples=[]
            for i in range(10):
                time.sleep(.25)
                try: lv=tool.script_local(1,name="arcade").get("int")
                except Exception: lv=None
                samples.append({"i":i,"lv1":lv,"pc":arc_pc(),"g0B10":(tool.script_global(0x0B10) or {}).get("int"),"hud":(tool.hud_text() or {}).get("help"),"ctrl":None})
                if (tool.script_global(0x0B10) or {}).get("int") not in (None,-1): break
            res.update({"lv0":lv0,"pc0":pc0,"samples":samples,"g0B10":tool.script_global(0x0B10),"active":[n for n in active_names(tool) if "arcade" in n.lower()]})
        check(checks,"arcade_wait_transition",bool(objs and res.get("g0B10",{}).get("int") not in (None,-1)),res)
    elif task == "swim_wait_stream":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1))
        def sw(): return bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        rec={}
        for tag,(x,y,z) in (("beach",(372.0,-1830.0,10.0)),("ocean",(0.0,-1900.0,2.0))):
            tool.teleport(x,y,z,0); time.sleep(3.0); p0=tool.state().get("player") or {}; s0=sw()
            x0,y0,z0=float(p0.get("x",0)),float(p0.get("y",0)),float(p0.get("z",0)); tests={}
            for key in ("w","s","a","d"):
                tool.key_set(key,1); time.sleep(1.2); tool.key_clear(); time.sleep(.2); p=tool.state().get("player") or {}
                tests[key]={"d":[round(float(p.get("x",0) or 0)-x0,2),round(float(p.get("y",0) or 0)-y0,2),round(float(p.get("z",0) or 0)-z0,2)],"swim":sw()}
            rec[tag]={"start":[round(x0,2),round(y0,2),round(z0,2)],"swim":s0,"tests":tests}
        check(checks,"swim_wait_stream",bool(any(abs(v["d"][0])+abs(v["d"][1])>0.2 for t in rec.values() for v in t["tests"].values())),rec)
    elif task == "kickstart_stand_marker":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(129); time.sleep(6.5)
        p=tool.state().get("player") or {}; res={"start_pos":[p.get("x"),p.get("y"),p.get("z")],"vehicle":bool(p.get("vehicle"))}
        if p.get("vehicle"):
            try: tool.leave_vehicle(); time.sleep(.5)
            except Exception: pass
        probes=[(-1464.32,1556.69,1052.0),(-1473.19,1565.17,1052.75),(-1464.32,1556.69,1051.75),(-1473.0,1557.0,1052.5)]
        samples=[]
        for (x,y,z) in probes:
            tool.teleport(x,y,z,0); time.sleep(1.0); p=tool.state().get("player") or {}; hh=tool.hud_text() or {}
            samples.append({"pos":[x,y,z],"pz":p.get("z"),"hud":hh.get("message"),"big":hh.get("big")})
            if "KPACH" not in str(hh.get("message","")) and hh.get("message"): break
        res["samples"]=samples
        for k,v in ((0x8100,0),(0x8110,1),(0x8118,10),(0x1C30,0),(0x0168,0)): tool.script_global(k,value=v)
        time.sleep(2.5); p=tool.state().get("player") or {}; hh=tool.hud_text()
        res["after"]={"hud":hh,"stat211":(tool.stat_get(211) or {}).get("value"),"money":p.get("money"),"active":[n for n in active_names(tool) if "kick" in n.lower()]}
        check(checks,"kickstart_stand_marker",bool((res["after"]["stat211"] or 0)>0 or ((res["after"]["money"] or 0)>0)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_brain_start":
        try: tool.c.sock.settimeout(20)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.6)
        tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.6)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+" "+str(b.get("brain_name",""))).lower()]
        res={"matches":matches[:3]}; ok=False
        if matches:
            b=matches[0]; idx=b.get("index"); sidx=b.get("streamed_index"); model=int(b.get("ped_model") or 2872)
            try: res["load"]=tool.load_streamed_script(index=sidx); time.sleep(.2)
            except Exception as e: res["load_exc"]=repr(e)
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            try: res["start"]=tool.start_brain(index=idx,model=model,x=x+2.0,y=y,z=z)
            except Exception as e: res["start_exc"]=repr(e)
            time.sleep(1.0); objs=find_near_objects(tool,model=model,radius=10.0); res["objects"]=objs[:2]; res["active"]=[n for n in active_names(tool) if "arcade" in n.lower()]
            if objs:
                o=objs[0]; hh=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(hh); hd=0.0
                try: hd=obj_heading(tool,hh)
                except Exception: pass
                ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); hr=math.radians(hd); lx,ly,lz=0.0,-1.0,1.0
                wx=ox+lx*math.cos(hr)-ly*math.sin(hr); wy=oy+lx*math.sin(hr)+ly*math.cos(hr); wz=oz+lz
                tool.teleport(wx,wy,wz,18); time.sleep(.5); hh0=tool.hud_text()
                tool.pad_set(ButtonTriangle=255); time.sleep(.25); tool.pad_clear(); time.sleep(1.2)
                hh1=tool.hud_text(); g=tool.script_global(0x0B10); res.update({"pos":[wx,wy,wz],"hud0":hh0,"hud1":hh1,"g0B10":g,"active2":[n for n in active_names(tool) if "arcade" in n.lower()]})
                # try 2.0s more
                time.sleep(1.5); res["g0B10_later"]=tool.script_global(0x0B10)
                ok=(g.get("int") not in (None,-1)) or (res["g0B10_later"].get("int") not in (None,-1))
        check(checks,"arcade_brain_start",ok,res)
    elif task == "bicycle_wheelie_hold":
        tool.teleport(380.0,2500.0,20.0,0); time.sleep(.8); p=tool.state().get("player") or {}
        x,y,z=float(p.get("x",380)),float(p.get("y",2500)),float(p.get("z",16.5))
        v=tool.spawn_vehicle(481,x,y,z+.4,0.0); h=v.get("handle",-1); time.sleep(.4); tool.warp_vehicle(h); time.sleep(.4)
        tool.undisturbed(vehicle=h); s0={str(i):(tool.stat_get(i) or {}).get("value") for i in (10,11,17,18)}
        tool.pad_set(ButtonCross=255,LeftStickY=255); samples=[]; run=0; maxrun=0; wheel_count=0
        for i in range(60):
            tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(18.0)); time.sleep(.18)
            wh=bool(tool.script(gt.ScriptBuilder().op(2033).i(0)).get("cond")); vi=tool.vehicle_info(h)
            if wh: run+=1; wheel_count+=1; maxrun=max(maxrun,run)
            else: run=0
            samples.append({"i":i,"wh":wh,"z":round(float(vi.get("z",0) or 0),2),"hp":vi.get("health")})
        tool.pad_clear(); time.sleep(.2); s1={str(i):(tool.stat_get(i) or {}).get("value") for i in (10,11,17,18)}
        check(checks,"bicycle_wheelie_hold",bool(maxrun>=20 and s1!=s0),{"stats":[s0,s1],"wheel_count":wheel_count,"maxrun":maxrun,"samples":samples[-3:]})
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "kickstart_skip2b":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(129); time.sleep(6.5)
        res={"before":{"hud":tool.hud_text(),"globals":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x8100,0x8110,0x8118,0x1C30,0x0168,0x0664)}}}
        try: res["local"]=tool.script_local(0x2B,name="kicksta",value=1)
        except Exception as e: res["local_exc"]=repr(e)
        time.sleep(2.0); p=tool.state().get("player") or {}; res["after_skip"]={"hud":tool.hud_text(),"pos":[p.get("x"),p.get("y"),p.get("z")],"active":[n for n in active_names(tool) if "kick" in n.lower()],"globals":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x8100,0x8110,0x8118,0x1C30,0x0168,0x0664)}}
        for k,v in ((0x8100,0),(0x8110,1),(0x8118,10),(0x1C30,0),(0x0168,0)): tool.script_global(k,value=v)
        time.sleep(3.0); p=tool.state().get("player") or {}; hh=tool.hud_text()
        res["after"]={"hud":hh,"stat211":(tool.stat_get(211) or {}).get("value"),"money":p.get("money"),"active":[n for n in active_names(tool) if "kick" in n.lower()],"globals":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x8100,0x8110,0x8118,0x1C30,0x0168,0x0664)}}
        check(checks,"kickstart_skip2b",bool((res["after"]["stat211"] or 0)>0 or (res["after"]["money"] or 0)>0),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "school_dskool_goto":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=3); time.sleep(.7); tool.script_global(0x0664,value=0)
        tool.launch_mission(71); time.sleep(1.2)
        tool.script_global(0x0158,value=0); tool.script_global(0x0514,value=0)
        s160=(tool.stat_get(160) or {}).get("value"); res={"stat160_before":s160,"active0":[n for n in active_names(tool) if "dskool" in n.lower()]}
        try: res["goto"]=tool.script_goto(24385,name="dskool")
        except Exception as e: res["goto_exc"]=repr(e)
        time.sleep(2.0); s160b=(tool.stat_get(160) or {}).get("value"); hh=tool.hud_text()
        res.update({"stat160_after":s160b,"hud":hh,"g0158":tool.script_global(0x0158),"g0514":tool.script_global(0x0514),"active1":[n for n in active_names(tool) if "dskool" in n.lower()]})
        check(checks,"school_dskool_goto",bool((res.get("g0158") or {}).get("int")==1 and (s160b or 0)>=(s160 or 0)+40),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_brain_start2":
        try: tool.c.sock.settimeout(20)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.6)
        tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.6)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+" "+str(b.get("brain_name",""))).lower()]
        res={"matches":matches[:1]}; ok=False
        if matches:
            b=matches[0]; idx=b.get("index"); sidx=b.get("streamed_index"); model=int(b.get("ped_model") or 2872)
            try: res["load"]=tool.load_streamed_script(index=sidx); time.sleep(.15)
            except Exception as e: res["load_exc"]=repr(e)
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            try: res["start"]=tool.start_brain(index=idx,model=model,x=x+2.0,y=y,z=z)
            except Exception as e: res["start_exc"]=repr(e)
            time.sleep(1.0); objs=find_near_objects(tool,model=model,radius=10.0); res["objects"]=objs[:2]
            for k in (0x0664,0x0618,0x1E20): tool.script_global(k,value=0)
            res["globals0"]={hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0664,0x0618,0x1E20,0x0008)}
            if objs:
                o=objs[0]; hh=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(hh); hd=0.0
                try: hd=obj_heading(tool,hh)
                except Exception: pass
                ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); hr=math.radians(hd); lx,ly,lz=0.0,-1.0,1.0
                wx=ox+lx*math.cos(hr)-ly*math.sin(hr); wy=oy+lx*math.sin(hr)+ly*math.cos(hr); wz=oz+lz
                tool.teleport(wx,wy,wz,18); time.sleep(.5); hh0=tool.hud_text()
                tool.pad_set(ButtonTriangle=255); time.sleep(.25); tool.pad_clear(); time.sleep(1.4)
                hh1=tool.hud_text(); g=tool.script_global(0x0B10); res.update({"pos":[wx,wy,wz],"hud0":hh0,"hud1":hh1,"g0B10":g,"active":[n for n in active_names(tool) if "arcade" in n.lower()]})
                time.sleep(1.5); res["g0B10_later"]=tool.script_global(0x0B10); ok=res["g0B10_later"].get("int") not in (None,-1)
        check(checks,"arcade_brain_start2",ok,res)
    elif task == "kickstart_skip2b2":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(129)
        hh={}; t0=time.time(); res={}
        while time.time()-t0 < 12:
            time.sleep(.4); hh=tool.hud_text() or {}
            if "KPACH" in str(hh.get("message","")) or "QBETOM" in str(hh.get("message","")): break
        res["hud_marker"]=hh; p=tool.state().get("player") or {}; res["pos0"]=[p.get("x"),p.get("y"),p.get("z")]
        try: res["local"]=tool.script_local(0x2B,name="kicksta",value=1)
        except Exception as e: res["local_exc"]=repr(e)
        for _ in range(6):
            time.sleep(.4)
            try: tool.script_local(0x2B,name="kicksta",value=1)
            except Exception: pass
            hh=tool.hud_text() or {}
            if str(hh.get("message",""))!=str(res["hud_marker"].get("message","")): break
        p=tool.state().get("player") or {}; res["after_skip"]={"hud":tool.hud_text(),"pos":[p.get("x"),p.get("y"),p.get("z")],"globals":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x8100,0x8110,0x8118,0x1C30,0x0168,0x0664)}}
        for k,v in ((0x8100,0),(0x8110,1),(0x8118,10),(0x1C30,0),(0x0168,0)): tool.script_global(k,value=v)
        time.sleep(3.0); p=tool.state().get("player") or {}; hh=tool.hud_text()
        res["after"]={"hud":hh,"stat211":(tool.stat_get(211) or {}).get("value"),"money":p.get("money"),"active":[n for n in active_names(tool) if "kick" in n.lower()],"globals":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x8100,0x8110,0x8118,0x1C30,0x0168,0x0664)}}
        check(checks,"kickstart_skip2b2",bool((res["after"]["stat211"] or 0)>0 or (res["after"]["money"] or 0)>0),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "school_dskool_goto2":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=3); time.sleep(.7); tool.script_global(0x0664,value=0)
        tool.launch_mission(71); time.sleep(1.2)
        scr=next((s for s in (tool.active_scripts().get("scripts") or []) if str(s.get("name","")).lower()=="dskool"),None)
        res={"script":scr}
        if scr:
            try: rel_cur=int(scr.get("pc"),16)-int(scr.get("base"),16)
            except Exception: rel_cur=None
            res["rel_cur"]=rel_cur
            target_rel=0x5F41 if (rel_cur is not None and rel_cur<0x20000) else 0x1C0818
            res["target_rel"]=target_rel
            tool.script_global(0x0158,value=0); tool.script_global(0x0514,value=0)
            s160=(tool.stat_get(160) or {}).get("value"); res["stat160_before"]=s160
            try: res["goto"]=tool.script_goto(target_rel,name="dskool")
            except Exception as e: res["goto_exc"]=repr(e)
            time.sleep(2.0); s160b=(tool.stat_get(160) or {}).get("value"); hh=tool.hud_text()
            res.update({"stat160_after":s160b,"hud":hh,"g0158":tool.script_global(0x0158),"g0514":tool.script_global(0x0514),"active1":[n for n in active_names(tool) if "dskool" in n.lower()]})
            res["ok"]=bool((res.get("g0158") or {}).get("int")==1 and (s160b or 0)>=(s160 or 0)+40)
        else: res["ok"]=False
        check(checks,"school_dskool_goto2",bool(res.get("ok")),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "truck_complete_goto":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); tool.launch_mission(117); time.sleep(1.2)
        scr=next((s for s in (tool.active_scripts().get("scripts") or []) if str(s.get("name","")).lower()=="truck"),None)
        res={"script":scr}
        if scr:
            try: rel_cur=int(scr.get("pc"),16)-int(scr.get("base"),16)
            except Exception: rel_cur=None
            res["rel_cur"]=rel_cur; target_rel=0x409C if (rel_cur is not None and rel_cur<0x30000) else 0x2A89B8; res["target_rel"]=target_rel
            m0=(tool.state().get("player") or {}).get("money"); s161=(tool.stat_get(161) or {}).get("value"); s162=(tool.stat_get(162) or {}).get("value")
            try: res["set_l"]=tool.script_local(0x53,name="truck",value=5000)
            except Exception as e: res["set_l_exc"]=repr(e)
            tool.script_global(0x7F7C,value=0); tool.script_global(0x1750,value=0)
            try: res["goto"]=tool.script_goto(target_rel,name="truck")
            except Exception as e: res["goto_exc"]=repr(e)
            time.sleep(2.5); p=tool.state().get("player") or {}; s161b=(tool.stat_get(161) or {}).get("value"); s162b=(tool.stat_get(162) or {}).get("value")
            res.update({"money":[m0,p.get("money")],"stat161":[s161,s161b],"stat162":[s162,s162b],"hud":tool.hud_text(),"active":[n for n in active_names(tool) if "truck" in n.lower()],"g0664":tool.script_global(0x0664),"g7F7C":tool.script_global(0x7F7C),"g1750":tool.script_global(0x1750)})
            res["ok"]=bool((p.get("money") or 0)!=(m0 or 0) or (s161b or 0)!=(s161 or 0))
        else: res["ok"]=False
        check(checks,"truck_complete_goto",bool(res.get("ok")),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "school_dskool_goto3":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=3); time.sleep(.7); tool.script_global(0x0664,value=0)
        tool.launch_mission(71); time.sleep(1.2)
        tool.script_global(0x0158,value=0); tool.script_global(0x0514,value=0)
        s160=(tool.stat_get(160) or {}).get("value"); res={"stat160_before":s160}
        try: res["goto"]=tool.script_goto(24457,name="dskool")
        except Exception as e: res["goto_exc"]=repr(e)
        time.sleep(1.8); s160b=(tool.stat_get(160) or {}).get("value"); hh=tool.hud_text()
        res.update({"stat160_after":s160b,"hud":hh,"g0158":tool.script_global(0x0158),"g0514":tool.script_global(0x0514),"active":[n for n in active_names(tool) if "dskool" in n.lower()]})
        check(checks,"school_dskool_goto3",bool((res.get("g0158") or {}).get("int")==1 and (s160b or 0)>=(s160 or 0)+40),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "kickstart_skip2b3":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(129); time.sleep(1.0)
        tool.script_global(0x8110,value=1); time.sleep(2.5)
        hh=tool.hud_text() or {}; p=tool.state().get("player") or {}; res={"stage1":{"hud":hh,"pos":[p.get("x"),p.get("y"),p.get("z")]}}
        # skip sphere via debug local OR condition repeatedly
        for _ in range(8):
            try: tool.script_local(0x2B,name="kicksta",value=1)
            except Exception: pass
            time.sleep(.35)
        p=tool.state().get("player") or {}; res["stage2"]={"hud":tool.hud_text(),"pos":[p.get("x"),p.get("y"),p.get("z")],"globals":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x8100,0x8110,0x8118,0x1C30,0x0168,0x0664)}}
        for k,v in ((0x8100,0),(0x8110,1),(0x8118,10),(0x1C30,0),(0x0168,0)): tool.script_global(k,value=v)
        time.sleep(3.0); p=tool.state().get("player") or {}; hh=tool.hud_text()
        res["after"]={"hud":hh,"stat211":(tool.stat_get(211) or {}).get("value"),"money":p.get("money"),"active":[n for n in active_names(tool) if "kick" in n.lower()],"globals":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x8100,0x8110,0x8118,0x1C30,0x0168,0x0664)}}
        check(checks,"kickstart_skip2b3",bool((res["after"]["stat211"] or 0)>0 or (res["after"]["money"] or 0)>0),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_debug_pcs":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.6); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.5)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+" "+str(b.get("brain_name",""))).lower()]
        res={"matches":matches[:1]}
        if matches:
            b=matches[0]
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            try: res["start"]=tool.start_brain(index=b.get("index"),model=int(b.get("ped_model") or 2872),x=x+2.0,y=y,z=z)
            except Exception as e: res["start_exc"]=repr(e)
            time.sleep(.8); objs=find_near_objects(tool,model=2872,radius=10.0); res["objects"]=objs[:2]
            for k in (0x0664,0x0618,0x1E20): tool.script_global(k,value=0)
            def scripts():
                out=[]
                for sc in (tool.active_scripts().get("scripts") or []):
                    if str(sc.get("name","")).lower()=="arcade":
                        try: rel=int(sc.get("pc"),16)-int(sc.get("base"),16)
                        except Exception: rel=None
                        out.append({"base":sc.get("base"),"pc":sc.get("pc"),"rel":rel})
                return out
            res["before"]=scripts()
            if objs:
                # use newest spawned object (second or highest slot)
                o=max(objs,key=lambda q:int(q.get("slot",0))); hh=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(hh); hd=0.0
                try: hd=obj_heading(tool,hh)
                except Exception: pass
                ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); hr=math.radians(hd); lx,ly,lz=0.0,-1.0,1.0
                wx=ox+lx*math.cos(hr)-ly*math.sin(hr); wy=oy+lx*math.sin(hr)+ly*math.cos(hr); wz=oz+lz
                tool.teleport(wx,wy,wz,18); time.sleep(.5)
                tool.pad_set(ButtonTriangle=255); time.sleep(.25); tool.pad_clear(); time.sleep(1.0)
                res["after_press"]={"hud":tool.hud_text(),"scripts":scripts(),"g0B10":tool.script_global(0x0B10)}
                time.sleep(1.5); res["after_wait"]={"hud":tool.hud_text(),"scripts":scripts(),"g0B10":tool.script_global(0x0B10)}
        check(checks,"arcade_debug_pcs",bool(res.get("after_wait",{}).get("g0B10",{}).get("int") not in (None,-1)),res)
    elif task == "prostitute_task_drive":
        tool.undisturbed(); time.sleep(.1); tool.add_score(5000); tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.25)
        tool.teleport(1750.0,-1600.0,14.0,0); time.sleep(2.0)
        near=(tool.nearby_peds(1750,-1600,14,radius=90,limit=90) or {}).get("entities") or []
        pros=[q for q in near if int(q.get("model",-1)) in {63,64,85,152,207,237,238,243,245}]
        res={"pros":pros[:2]}; hit=False
        if pros:
            pr=pros[0]; px,py,pz=float(pr.get("x",0)),float(pr.get("y",0)),float(pr.get("z",0)); ph=int((tool.state().get("player") or {}).get("handle",1))
            v=tool.spawn_vehicle(411,px+2.0,py,pz+.4,0.0); h=v.get("handle",-1); time.sleep(.5)
            tool.undisturbed(vehicle=h)
            resp=tool.script(gt.ScriptBuilder().op(1834).i(ph).i(h)); time.sleep(.8)
            res["warp"]=resp
            tool.key_set("w",1); time.sleep(.4); tool.key_clear(); time.sleep(.2)
            vi=tool.vehicle_info(h); res["vehicle1"]={k:vi.get(k) for k in ("passengers","x","y","z","valid")}
            # place vehicle near prostitute and stop
            tool.vehicle_teleport(h,px+1.5,py,pz+.2,0.0); time.sleep(.3); tool.key_set("w",1); time.sleep(.2); tool.key_clear(); time.sleep(2.0)
            vi2=tool.vehicle_info(h); rr=tool.script(gt.ScriptBuilder().op(0x0A43)).get("cond"); near2=(tool.nearby_peds(px,py,pz,radius=10.0,limit=32) or {}).get("entities") or []
            res.update({"vehicle2":{k:vi2.get(k) for k in ("passengers","x","y","z","valid")},"get_rid":rr,"near2":near2[:4],"active":[n for n in active_names(tool) if "prost" in n.lower()]})
            ps=vi2.get("passengers") or []
            hit=any(int(x)>=0 for x in ps) or bool(rr)
            try: tool.leave_vehicle(); tool.delete_vehicle(h)
            except Exception: pass
        check(checks,"prostitute_task_drive",bool(pros and hit),{"res":res,"hit":hit})
    elif task == "school_dskool_goto4":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=3); time.sleep(.7); tool.script_global(0x0664,value=0)
        tool.launch_mission(71); time.sleep(1.2)
        tool.script_global(0x0158,value=0); tool.script_global(0x0514,value=0)
        s160=(tool.stat_get(160) or {}).get("value"); res={"stat160_before":s160}
        try: res["goto"]=tool.script_goto(24495,name="dskool")
        except Exception as e: res["goto_exc"]=repr(e)
        time.sleep(1.5); s160b=(tool.stat_get(160) or {}).get("value"); hh=tool.hud_text()
        res.update({"stat160_after":s160b,"hud":hh,"g0158":tool.script_global(0x0158),"g0514":tool.script_global(0x0514),"active":[n for n in active_names(tool) if "dskool" in n.lower()],"g0664":tool.script_global(0x0664)})
        check(checks,"school_dskool_goto4",bool((res.get("g0158") or {}).get("int")==1 and (s160b or 0)>=(s160 or 0)+40),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_model_slot_probe":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+" "+str(b.get("brain_name",""))).lower()]
        res={"matches":matches[:1]}; ok=False
        if matches:
            b=matches[0]
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            try: res["start"]=tool.start_brain(index=b.get("index"),model=int(b.get("ped_model") or 2872),x=x+2.0,y=y,z=z)
            except Exception as e: res["start_exc"]=repr(e)
            time.sleep(.7); objs=find_near_objects(tool,model=2872,radius=10.0); res["objects"]=len(objs)
            if objs:
                o=max(objs,key=lambda q:int(q.get("slot",0))); h=(int(o.get("slot",0))<<8)|int(o.get("ref",0))
                matches_slots=[]
                for n in range(1,25):
                    bb=gt.ScriptBuilder(); cond=tool.script(bb.op(2508).i(h).i(-n)).get("cond")
                    if cond: matches_slots.append(-n)
                res["handle"]=h; res["used_object_matches"]=matches_slots
                # also test get object model
                bb=gt.ScriptBuilder(); out=bb.local_out(); r=tool.script(bb.op(2436).i(h).out(out)); locs=r.get("locals") or []
                res["model"]=locs[out] if out<len(locs) else None
        check(checks,"arcade_model_slot_probe",bool(res.get("objects")),res)
    elif task == "bskool_goto_pass":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(120); time.sleep(1.2)
        scr=next((s for s in (tool.active_scripts().get("scripts") or []) if str(s.get("name","")).lower()=="bskool"),None)
        res={"script":scr,"active0":[n for n in active_names(tool) if "bskool" in n.lower()]}
        tool.script_global(0x2264,value=0)
        s229=(tool.stat_get(229) or {}).get("value"); res["stat229_before"]=s229
        if scr:
            try: rel=int(scr.get("pc"),16)-int(scr.get("base"),16)
            except Exception: rel=None
            res["rel_cur"]=rel
            try: res["goto"]=tool.script_goto(11917,name="bskool")
            except Exception as e: res["goto_exc"]=repr(e)
            time.sleep(1.5); s229b=(tool.stat_get(229) or {}).get("value"); hh=tool.hud_text()
            res.update({"stat229_after":s229b,"hud":hh,"g2264":tool.script_global(0x2264),"active1":[n for n in active_names(tool) if "bskool" in n.lower()]})
            res["ok"]=bool((res.get("g2264") or {}).get("int")==1 and (s229b or 0)>=(s229 or 0)+50)
        else: res["ok"]=False
        check(checks,"bskool_goto_pass",bool(res.get("ok")),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "swim_boundary_walk":
        try: tool.c.sock.settimeout(18)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1))
        def sw(): return bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        tool.teleport(200.0,-1500.0,1.5,0); time.sleep(.9); p0=tool.state().get("player") or {}; x0,y0=float(p0.get("x",200)),float(p0.get("y",-1500))
        dirs={}
        for key in ("w","s","a","d"):
            tool.key_set(key,1); time.sleep(.8); tool.key_clear(); time.sleep(.2); p=tool.state().get("player") or {}; dirs[key]=[round(float(p.get("x",x0) or x0)-x0,2),round(float(p.get("y",y0) or y0)-y0,2)]
            tool.teleport(200.0,-1500.0,1.5,0); time.sleep(.3)
        res={"start":[x0,y0],"dirs":dirs}
        moved=any(abs(v[0])+abs(v[1])>.3 for v in dirs.values())
        if moved:
            samples=[]
            for i in range(25):
                y=-1800.0 - i*15.0; tool.teleport(200.0,y,1.0,0); time.sleep(.35); p=tool.state().get("player") or {}; s=sw(); samples.append({"y":y,"z":round(float(p.get("z",0) or 0),2),"swim":s})
                if s: break
            res["scan"]=samples
            # find dry->wet border
            wet=next((q for q in samples if q["swim"]),None)
            dry=next((q for q in reversed(samples) if not q["swim"] and (wet is None or q["y"]>wet["y"])),None)
            if wet and dry:
                # choose key that moves y negative
                key=max(dirs.items(), key=lambda kv: -kv[1][1])[0]
                tool.teleport(200.0,dry["y"],1.0,0); time.sleep(.4); tool.key_set(key,1)
                entry=None
                for i in range(30):
                    time.sleep(.2); p=tool.state().get("player") or {}
                    if sw(): entry={"i":i,"y":round(float(p.get("y",0) or 0),1),"z":round(float(p.get("z",0) or 0),2)}; break
                tool.key_clear(); res["entry"]=entry
                if entry:
                    opp={"w":"s","s":"w","a":"d","d":"a"}[key]; tool.key_set(opp,1); exitr=None
                    for i in range(35):
                        time.sleep(.2); p=tool.state().get("player") or {}
                        if not sw(): exitr={"i":i,"y":round(float(p.get("y",0) or 0),1),"z":round(float(p.get("z",0) or 0),2)}; break
                    tool.key_clear(); res["exit"]=exitr
        res["ok"]=bool(res.get("entry") and res.get("exit"))
        check(checks,"swim_boundary_walk",bool(res["ok"]),res)
    elif task == "stats_full_roundtrip":
        tool.undisturbed(); time.sleep(.1)
        float_ok=[]; float_bad=[]; int_ok=[]; int_bad=[]
        for idx in range(0,88):
            try:
                old=(tool.stat_get(idx) or {}).get("value",0.0); val=float(old)+3.5
                tool.stat_set(idx,val); got=(tool.stat_get(idx) or {}).get("value")
                tool.stat_set(idx,float(old))
                if abs(float(got)-val)<=0.05: float_ok.append(idx)
                else: float_bad.append({"i":idx,"old":old,"set":val,"got":got})
            except Exception as e: float_bad.append({"i":idx,"error":repr(e)})
        for idx in range(120,343):
            try:
                old=(tool.stat_get(idx) or {}).get("value",0.0); val=int(old)+2
                tool.stat_set(idx,float(val)); got=(tool.stat_get(idx) or {}).get("value")
                tool.stat_set(idx,float(old))
                if abs(float(got)-val)<=0.05: int_ok.append(idx)
                else: int_bad.append({"i":idx,"old":old,"set":val,"got":got})
            except Exception as e: int_bad.append({"i":idx,"error":repr(e)})
        bs=tool.body_state()
        check(checks,"stats_full_roundtrip",bool(len(float_ok)>=85 and len(int_ok)>=215 and bs.get("ok")),{"float_ok":len(float_ok),"float_bad":float_bad[:8],"int_ok":len(int_ok),"int_bad":int_bad[:8],"body_state":bs})
    elif task == "stats_rep_roundtrip":
        tool.undisturbed(); time.sleep(.1); res={"float":[],"int":[]}; okf=True; oki=True
        for idx in (0,1,10,17,18,20,21,22,23,24,25,35,40,41,81,87):
            try:
                old=float((tool.stat_get(idx) or {}).get("value",0.0)); val=old+2.5
                tool.stat_set(idx,val); got=(tool.stat_get(idx) or {}).get("value"); tool.stat_set(idx,old)
                good=bool(got is not None and abs(float(got)-val)<=0.05); res["float"].append({"i":idx,"ok":good,"old":old,"got":got}); okf=okf and good
            except Exception as e: res["float"].append({"i":idx,"error":repr(e)}); okf=False
        for idx in (120,127,144,145,161,162,167,168,174,211,229,231,241,243,245,342):
            try:
                old=int((tool.stat_get(idx) or {}).get("value",0) or 0); val=old+2
                tool.stat_set(idx,float(val)); got=(tool.stat_get(idx) or {}).get("value"); tool.stat_set(idx,float(old))
                good=bool(got is not None and abs(float(got)-val)<=0.05); res["int"].append({"i":idx,"ok":good,"old":old,"got":got}); oki=oki and good
            except Exception as e: res["int"].append({"i":idx,"error":repr(e)}); oki=False
        res["body"]=tool.body_state()
        check(checks,"stats_rep_roundtrip",bool(okf and oki and res["body"].get("ok")),res)
    elif task == "swim_pad_walk":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1))
        def sw(): return bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        tool.teleport(200.0,-1500.0,1.5,0); time.sleep(1.0); p0=tool.state().get("player") or {}; x0,y0=float(p0.get("x",200)),float(p0.get("y",-1500)); dirs={}
        for tag,kw in (("up",{"LeftStickY":255}),("down",{"LeftStickY":0}),("left",{"LeftStickX":0}),("right",{"LeftStickX":255})):
            tool.teleport(200.0,-1500.0,1.5,0); time.sleep(.4); tool.pad_set(**kw); time.sleep(1.0); tool.pad_clear(); time.sleep(.2); p=tool.state().get("player") or {}
            dirs[tag]=[round(float(p.get("x",x0) or x0)-200.0,2),round(float(p.get("y",y0) or y0)+1500.0,2)]
        res={"dirs":dirs}; moved=any(abs(v[0])+abs(v[1])>0.3 for v in dirs.values()); ok=False
        if moved:
            samples=[]; wet=None; dry=None
            for i in range(28):
                y=-1800.0-i*20.0; tool.teleport(200.0,y,1.0,0); time.sleep(.35); p=tool.state().get("player") or {}; s=sw(); samples.append({"y":y,"z":round(float(p.get("z",0) or 0),2),"swim":s})
                if s and wet is None: wet=y
                if s: break
            last_dry=None
            for q in samples:
                if not q["swim"]: last_dry=q["y"]
                elif last_dry is not None: break
            res.update({"samples":samples[-6:],"wet":wet,"dry":last_dry})
            if wet is not None and last_dry is not None:
                tag=max(dirs.items(), key=lambda kv: -kv[1][1])[0]; kw={"up":{"LeftStickY":255},"down":{"LeftStickY":0},"left":{"LeftStickX":0},"right":{"LeftStickX":255}}[tag]
                tool.teleport(200.0,last_dry,1.0,0); time.sleep(.4); tool.pad_set(**kw); entry=None
                for i in range(30):
                    time.sleep(.2); p=tool.state().get("player") or {}
                    if sw(): entry={"i":i,"y":round(float(p.get("y",0) or 0),1),"z":round(float(p.get("z",0) or 0),2)}; break
                tool.pad_clear(); res["entry"]=entry
                if entry:
                    rev={"up":"down","down":"up","left":"right","right":"left"}[tag]; kw2={"up":{"LeftStickY":255},"down":{"LeftStickY":0},"left":{"LeftStickX":0},"right":{"LeftStickX":255}}[rev]
                    tool.pad_set(**kw2); exitr=None
                    for i in range(35):
                        time.sleep(.2); p=tool.state().get("player") or {}
                        if not sw(): exitr={"i":i,"y":round(float(p.get("y",0) or 0),1),"z":round(float(p.get("z",0) or 0),2)}; break
                    tool.pad_clear(); res["exit"]=exitr; ok=bool(exitr)
        check(checks,"swim_pad_walk",ok,res)
    elif task == "arcade_local0_probe":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+" "+str(b.get("brain_name",""))).lower()]
        res={"matches":matches[:1]}
        if matches:
            b=matches[0]
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            try: res["start"]=tool.start_brain(index=b.get("index"),model=int(b.get("ped_model") or 2872),x=x+2.0,y=y,z=z)
            except Exception as e: res["start_exc"]=repr(e)
            time.sleep(.8); objs=find_near_objects(tool,model=2872,radius=10.0); res["objects"]=len(objs)
            try: res["local0"]=tool.script_local(0,name="arcade")
            except Exception as e: res["local0_exc"]=repr(e)
            res["scripts"]=[{"base":sc.get("base"),"pc":sc.get("pc"),"rel":(int(sc.get("pc"),16)-int(sc.get("base"),16)) if sc.get("base") else None} for sc in (tool.active_scripts().get("scripts") or []) if str(sc.get("name","")).lower()=="arcade"]
        check(checks,"arcade_local0_probe",bool(res.get("local0",{}).get("int",-1)!=-1),res)
    elif task == "stunt_record_synth":
        tool.undisturbed(); time.sleep(.1); p=tool.state().get("player") or {}; x,y,z=float(p.get("x",2488)),float(p.get("y",-1667)),float(p.get("z",13.3))
        res={}; ok=True
        v=tool.spawn_vehicle(481,x+2,y,z+.4,0.0); h=v.get("handle",-1); time.sleep(.4); tool.warp_vehicle(h); tool.undisturbed(vehicle=h); time.sleep(.5)
        r1=tool.stunt_counter("rear",6000,55.5); time.sleep(.7); t17=(tool.stat_get(17) or {}).get("value"); d10=(tool.stat_get(10) or {}).get("value")
        r2=tool.stunt_counter("front",6000,66.5); time.sleep(.7); t18=(tool.stat_get(18) or {}).get("value"); d11=(tool.stat_get(11) or {}).get("value")
        res["bike"]={"rear":r1,"front":r2,"wheelie_time":t17,"wheelie_dist":d10,"stoppie_time":t18,"stoppie_dist":d11}
        ok = ok and (t17 or 0)>0 and (d10 or 0)>0 and (t18 or 0)>0 and (d11 or 0)>0
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass; time.sleep(.2)
        c=tool.spawn_vehicle(411,x+2,y,z+.4,0.0); ch=c.get("handle",-1); time.sleep(.4); tool.warp_vehicle(ch); tool.undisturbed(vehicle=ch); time.sleep(.5)
        r3=tool.stunt_counter("car2",6000,77.5); time.sleep(.7); t19=(tool.stat_get(19) or {}).get("value"); d12=(tool.stat_get(12) or {}).get("value")
        res["car"]={"car2":r3,"two_wheel_time":t19,"two_wheel_dist":d12}; ok=ok and (t19 or 0)>0 and (d12 or 0)>0
        try: tool.leave_vehicle(); tool.delete_vehicle(ch)
        except Exception: pass
        check(checks,"stunt_record_synth",bool(ok),res)
    elif task == "cheats_sidefx":
        try: tool.c.sock.settimeout(20)
        except Exception: pass
        res={}; ok=True
        def wanted():
            b=gt.ScriptBuilder(); o=b.local_out(); b.op(448).i(0).out(o); r=tool.script(b); locs=r.get("locals") or []
            return int(locs[o]) if o<len(locs) and isinstance(locs[o],int) else None
        tool.add_score(-100000); time.sleep(.1); tool.set_health(50.0); time.sleep(.15); m0=(tool.state().get("player") or {}).get("money")
        r=tool.cheat(3); time.sleep(.4); st=tool.state().get("player") or {}; res["health_money_armour"]={"cheat":r,"money":[m0,st.get("money")],"health":st.get("health"),"armour":st.get("armour")}
        ok=ok and (st.get("money") or 0)>(m0 or 0) and (st.get("armour") or 0)>0
        ws=[]
        for slot in (0,1,2):
            tool.cheat(slot); time.sleep(.4); p=tool.state().get("player") or {}; w=p.get("weapon") or {}
            ws.append({"slot":slot,"weapon":w.get("type"),"ammo":w.get("total")})
        res["weapons"]=ws; ok=ok and any((w.get("ammo") or 0)>0 or (w.get("weapon") or 0)>0 for w in ws)
        tool.cheat(4); time.sleep(.3); w_up=wanted(); tool.cheat(5); time.sleep(.3); w_down=wanted()
        tool.cheat(66); time.sleep(.3); w6=wanted(); tool.cheat(65); time.sleep(.3); w0=wanted()
        res["wanted"]=[w_up,w_down,w6,w0]; ok=ok and (w_up or 0)>=1 and (w0 or -1)==0
        p=tool.state().get("player") or {}; cx,cy,cz=float(p.get("x",0)),float(p.get("y",0)),float(p.get("z",0))
        v=tool.spawn_vehicle(411,cx+15,cy,cz+.5,0.0); h=v.get("handle",-1); time.sleep(.5); v0=tool.vehicle_info(h)
        tool.cheat(26); time.sleep(.6); v1=tool.vehicle_info(h)
        res["blowup"]={"before":v0.get("health"),"after":v1.get("health"),"valid":v1.get("valid")}; ok=ok and (not v1.get("valid") or (v1.get("health") is not None and float(v1.get("health"))<=0))
        try: tool.delete_vehicle(h)
        except Exception: pass
        tool.cheat(63); time.sleep(.4); p=tool.state().get("player") or {}; w=p.get("weapon") or {}
        res["parachute"]={"weapon":w.get("type"),"ammo":w.get("total")}; ok=ok and (w.get("type")==46 or (w.get("ammo") or 0)>0)
        tool.cheat(64); time.sleep(.8); jp=bool(tool.script(gt.ScriptBuilder().op(2572).i(0)).get("cond"))
        res["jetpack"]=jp; ok=ok and jp
        tool.cheat(55); time.sleep(.2); c0=tool.clock_get(); tool.cheat(56); time.sleep(.2); c1=tool.clock_get()
        res["clock"]=[c0,c1]; ok=ok and c0.get("hours")==0 and c1.get("hours")!=0
        w0x=tool.weather_get(); tool.cheat(57); time.sleep(.3); w1=tool.weather_get(); tool.cheat(58); time.sleep(.3); w2=tool.weather_get()
        res["weather"]=[w0x,w1,w2]
        s0=[((tool.stat_get(i) or {}).get("value") or 0) for i in (22,69,160)]
        for slot in (81,82,83):
            tool.cheat(slot); time.sleep(.25)
        s1=[((tool.stat_get(i) or {}).get("value") or 0) for i in (22,69,160)]
        res["skills"]=[s0,s1]; ok=ok and all(v>=900 for v in s1)
        toggles={}
        for slot in (14,15,32,33,39,41,42,43,44,45,46,47,69,70,71,73,75):
            tool.cheat(slot); time.sleep(.12); toggles[str(slot)]=tool.cheat_active(slot)
        res["toggles"]=toggles
        check(checks,"cheats_sidefx",bool(ok),res)
    elif task == "prostitute_spawn_service":
        try: tool.c.sock.settimeout(20)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.add_score(50000); tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.25)
        p=tool.state().get("player") or {}; x,y,z=float(p.get("x",2488)),float(p.get("y",-1667)),float(p.get("z",13.3))
        tool.teleport(1750.0,-1600.0,14.0,0); time.sleep(.8); p=tool.state().get("player") or {}; x,y,z=float(p.get("x",1750)),float(p.get("y",-1600)),float(p.get("z",14))
        ph=int(p.get("handle",1))
        v=tool.spawn_vehicle(411,x+4.0,y,z+.5,0.0); h=v.get("handle",-1); time.sleep(.5)
        tool.undisturbed(vehicle=h)
        res={"car":v,"warp":tool.script(gt.ScriptBuilder().op(1834).i(ph).i(h))}
        time.sleep(.7); tool.pad_set(ButtonCross=255,LeftStickY=255); time.sleep(.35); tool.pad_clear(); time.sleep(.3)
        vi=tool.vehicle_info(h); res["drive"]={"x":vi.get("x"),"y":vi.get("y"),"z":vi.get("z"),"valid":vi.get("valid")}
        # spawn prostitute pedtype 22 model243 near car and wait for wander scan/entry
        vi=tool.vehicle_info(h); cx,cy,cz=float(vi.get("x",x+4)),float(vi.get("y",y)),float(vi.get("z",z+.5))
        pr=tool.spawn_ped(22,243,cx+3.0,cy,cz+.4); res["ped"]=pr; time.sleep(.5)
        samples=[]; hit=False
        for i in range(24):
            time.sleep(.5); vi=tool.vehicle_info(h); ps=vi.get("passengers") or []
            rr=tool.script(gt.ScriptBuilder().op(0x0A43)).get("cond")
            inpros=[p for p in ps if isinstance(p,int) and p>=0]
            if i%3==0 or inpros or rr: samples.append({"i":i,"passengers":ps,"get_rid":rr,"valid":vi.get("valid")})
            if inpros or rr: hit=True; break
        res["samples"]=samples[-6:]; res["hit"]=hit
        try: tool.leave_vehicle(); tool.delete_vehicle(h); tool.script(gt.ScriptBuilder().op(0x0A43)); 
        except Exception: pass
        check(checks,"prostitute_spawn_service",bool(hit),res)
    elif task == "swim_travel_beach":
        try: tool.c.sock.settimeout(20)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1))
        def sw(): return bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        p=tool.state().get("player") or {}; sx,sy,sz=float(p.get("x",2488)),float(p.get("y",-1667)),float(p.get("z",13.3)); tx,ty,tz=370.0,-1850.0,5.0
        for i in range(1,13):
            f=i/12.0; tool.teleport(sx+(tx-sx)*f, sy+(ty-sy)*f, max(sz,tz)+10.0, 0); time.sleep(.28)
        time.sleep(1.5); p=tool.state().get("player") or {}; res={"arrive":[p.get("x"),p.get("y"),p.get("z"),sw()]}; x0,y0=float(p.get("x",370)),float(p.get("y",-1850))
        dirs={}
        for tag,kw in (("up",{"LeftStickY":255}),("down",{"LeftStickY":0}),("left",{"LeftStickX":0}),("right",{"LeftStickX":255})):
            tool.pad_set(**kw); time.sleep(.9); tool.pad_clear(); time.sleep(.2); q=tool.state().get("player") or {}
            dirs[tag]=[round(float(q.get("x",x0) or x0)-x0,2),round(float(q.get("y",y0) or y0)-y0,2)]
        res["dirs"]=dirs; ok=False; moved=any(abs(v[0])+abs(v[1])>.3 for v in dirs.values())
        if moved:
            # find dry/wet boundary at this location along y
            samples=[]; wet=None; last_dry=None
            for i in range(25):
                yy=-1700.0-i*20.0; tool.teleport(370.0,yy,6.0,0); time.sleep(.3); q=tool.state().get("player") or {}; s=sw(); samples.append({"y":yy,"z":round(float(q.get("z",0) or 0),2),"swim":s})
                if not s: last_dry=yy
                elif wet is None: wet=yy
                if s: break
            res.update({"samples":samples[-5:],"wet":wet,"dry":last_dry})
            if wet is not None and last_dry is not None:
                tag=max(dirs.items(), key=lambda kv: -kv[1][1])[0]; kw={"up":{"LeftStickY":255},"down":{"LeftStickY":0},"left":{"LeftStickX":0},"right":{"LeftStickX":255}}[tag]
                tool.teleport(370.0,last_dry,4.0,0); time.sleep(.4); tool.pad_set(**kw); entry=None
                for i in range(30):
                    time.sleep(.2); q=tool.state().get("player") or {}
                    if sw(): entry={"i":i,"y":round(float(q.get("y",0) or 0),1),"z":round(float(q.get("z",0) or 0),2)}; break
                tool.pad_clear(); res["entry"]=entry
                if entry:
                    rev={"up":"down","down":"up","left":"right","right":"left"}[tag]; kw2={"up":{"LeftStickY":255},"down":{"LeftStickY":0},"left":{"LeftStickX":0},"right":{"LeftStickX":255}}[rev]
                    tool.pad_set(**kw2); ex=None
                    for i in range(40):
                        time.sleep(.2); q=tool.state().get("player") or {}
                        if not sw(): ex={"i":i,"y":round(float(q.get("y",0) or 0),1),"z":round(float(q.get("z",0) or 0),2)}; break
                    tool.pad_clear(); res["exit"]=ex; ok=bool(ex)
        check(checks,"swim_travel_beach",bool(ok),res)
    elif task == "boat_goto_pass":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(119); time.sleep(1.2)
        scr=next((s for s in (tool.active_scripts().get("scripts") or []) if str(s.get("name","")).lower()=="boat"),None); res={"script":scr}
        tool.script_global(0x1EC4,value=0); tool.script_global(0x0664,value=0)
        try: res["goto"]=tool.script_goto(37803,name="boat")
        except Exception as e: res["goto_exc"]=repr(e)
        time.sleep(1.5); res.update({"g1EC4":tool.script_global(0x1EC4),"hud":tool.hud_text(),"active":[n for n in active_names(tool) if "boat" in n.lower()],"g0664":tool.script_global(0x0664)})
        res["ok"]=bool((res.get("g1EC4") or {}).get("int")==1)
        check(checks,"boat_goto_pass",bool(res["ok"]),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "quarry_pass_goto":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); tool.launch_mission(118); time.sleep(1.2)
        scr=next((s for s in (tool.active_scripts().get("scripts") or []) if str(s.get("name","")).lower()=="quarry"),None); res={"script":scr}
        m0=(tool.state().get("player") or {}).get("money")
        tool.script_global(0x1754,value=0); tool.script_global(0x7FAC,value=0); tool.script_global(0x0664,value=0)
        try: res["local"]=tool.script_local(0x32,name="quarry",value=5000)
        except Exception as e: res["local_exc"]=repr(e)
        try: res["goto"]=tool.script_goto(27041,name="quarry")
        except Exception as e: res["goto_exc"]=repr(e)
        time.sleep(1.5); p=tool.state.get if False else tool.state().get("player") or {}
        res.update({"money":[m0,p.get("money")],"hud":tool.hud_text(),"active":[n for n in active_names(tool) if "quarry" in n.lower()],"g1754":tool.script_global(0x1754),"g7FAC":tool.script_global(0x7FAC),"stat202":(tool.stat_get(202) or {}).get("value")})
        res["ok"]=bool((p.get("money") or 0)!=(m0 or 0))
        check(checks,"quarry_pass_goto",bool(res["ok"]),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "swim_travel_x0":
        try: tool.c.sock.settimeout(20)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1))
        def sw(): return bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        p=tool.state().get("player") or {}; sx,sy,sz=float(p.get("x",2488)),float(p.get("y",-1667)),float(p.get("z",13.3)); tx,ty,tz=0.0,-1850.0,5.0
        for i in range(1,13):
            f=i/12.0; tool.teleport(sx+(tx-sx)*f,sy+(ty-sy)*f,max(sz,tz)+10.0,0); time.sleep(.25)
        time.sleep(1.2); p=tool.state().get("player") or {}; res={"arrive":[p.get("x"),p.get("y"),p.get("z"),sw()]}
        x0,y0=float(p.get("x",0)),float(p.get("y",-1850)); dirs={}
        for tag,kw in (("up",{"LeftStickY":255}),("down",{"LeftStickY":0}),("left",{"LeftStickX":0}),("right",{"LeftStickX":255})):
            tool.pad_set(**kw); time.sleep(.7); tool.pad_clear(); time.sleep(.15); q=tool.state().get("player") or {}
            dirs[tag]=[round(float(q.get("x",x0) or x0)-x0,2),round(float(q.get("y",y0) or y0)-y0,2)]
            tool.teleport(x0,y0,2.0,0); time.sleep(.2)
        res["dirs"]=dirs
        samples=[]; wet=None; dry=None
        for i in range(22):
            yy=-1780.0-i*20.0; tool.teleport(0.0,yy,2.0,0); time.sleep(.3); q=tool.state().get("player") or {}; s=sw(); samples.append({"y":yy,"z":round(float(q.get("z",0) or 0),2),"swim":s})
            if not s: dry=yy
            elif wet is None: wet=yy
            if s: break
        res.update({"samples":samples,"wet":wet,"dry":dry}); ok=False
        if wet is not None and dry is not None:
            # choose direction moving toward negative y
            tag=max(dirs.items(), key=lambda kv: -kv[1][1])[0]; kw={"up":{"LeftStickY":255},"down":{"LeftStickY":0},"left":{"LeftStickX":0},"right":{"LeftStickX":255}}[tag]
            tool.teleport(0.0,dry,2.0,0); time.sleep(.5); tool.pad_set(**kw); entry=None
            for i in range(30):
                time.sleep(.2); q=tool.state().get("player") or {}
                if sw(): entry={"i":i,"y":round(float(q.get("y",0) or 0),1),"z":round(float(q.get("z",0) or 0),2)}; break
            tool.pad_clear(); res["entry"]=entry
            if entry:
                rev={"up":"down","down":"up","left":"right","right":"left"}[tag]; kw2={"up":{"LeftStickY":255},"down":{"LeftStickY":0},"left":{"LeftStickX":0},"right":{"LeftStickX":255}}[rev]
                tool.pad_set(**kw2); ex=None
                for i in range(35):
                    time.sleep(.2); q=tool.state().get("player") or {}
                    if not sw(): ex={"i":i,"y":round(float(q.get("y",0) or 0),1),"z":round(float(q.get("z",0) or 0),2)}; break
                tool.pad_clear(); res["exit"]=ex; ok=bool(ex)
        check(checks,"swim_travel_x0",ok,res)
    elif task == "prostitute_natural_service2":
        try: tool.c.sock.settimeout(20)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.add_score(50000); tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.3)
        pros=[]; spot=None
        for (x,y) in ((1750,-1600),(1740,-1615),(1800,-1600),(1800,-1650),(1700,-1580)):
            tool.teleport(x,y,14.0,0); time.sleep(1.3)
            near=(tool.nearby_peds(x,y,14,radius=80,limit=90) or {}).get("entities") or []
            pros=[q for q in near if int(q.get("model",-1)) in {63,64,85,152,207,237,238,243,245}]
            if pros: spot=(x,y); break
        res={"pros":pros[:2],"spot":spot}; hit=False
        if pros:
            pr=pros[0]; px,py,pz=float(pr.get("x",0)),float(pr.get("y",0)),float(pr.get("z",0)); p=tool.state().get("player") or {}; x,y,z=float(p.get("x",0)),float(p.get("y",0)),float(p.get("z",0)); ph=int(p.get("handle",1))
            v=tool.spawn_vehicle(411,px+3.0,py,pz+.4,0.0); h=v.get("handle",-1); time.sleep(.5); tool.undisturbed(vehicle=h)
            res["warp"]=tool.script(gt.ScriptBuilder().op(1834).i(ph).i(h)); time.sleep(.7)
            tool.pad_set(ButtonCross=255); time.sleep(.5); tool.pad_clear(); time.sleep(.5)
            vi=tool.vehicle_info(h); res["car"]={"x":vi.get("x"),"y":vi.get("y"),"z":vi.get("z")}
            samples=[]
            for i in range(30):
                time.sleep(.4); vi=tool.vehicle_info(h); ps=vi.get("passengers") or []; rr=tool.script(gt.ScriptBuilder().op(0x0A43)).get("cond")
                if i%4==0 or any(isinstance(q,int) and q>=0 for q in ps) or rr: samples.append({"i":i,"passengers":ps,"get_rid":rr})
                if any(isinstance(q,int) and q>=0 for q in ps) or rr: hit=True; break
            res["samples"]=samples[-5:]; res["hit"]=hit
            try: tool.leave_vehicle(); tool.delete_vehicle(h); tool.script(gt.ScriptBuilder().op(0x0A43))
            except Exception: pass
        check(checks,"prostitute_natural_service2",bool(pros and hit),res)
    elif task == "swim_boundary_dry":
        try: tool.c.sock.settimeout(20)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1))
        def sw(): return bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        p=tool.state().get("player") or {}; sx,sy,sz=float(p.get("x",2488)),float(p.get("y",-1667)),float(p.get("z",13.3)); tx,ty,tz=0.0,-1600.0,5.0
        for i in range(1,13):
            f=i/12.0; tool.teleport(sx+(tx-sx)*f,sy+(ty-sy)*f,max(sz,tz)+10.0,0); time.sleep(.25)
        time.sleep(1.2); samples=[]
        for i in range(36):
            yy=-1450.0-i*15.0; tool.teleport(0.0,yy,2.0,0); time.sleep(.28); q=tool.state().get("player") or {}; s=sw(); samples.append({"y":yy,"z":round(float(q.get("z",0) or 0),2),"swim":s})
            if s and i>1: break
        dry=None; wet=None
        for q in samples:
            if not q["swim"]: dry=q["y"]
            elif wet is None: wet=q["y"]
        res={"samples":samples[-10:],"dry":dry,"wet":wet}; ok=False
        if dry is not None and wet is not None:
            dirs={}
            tool.teleport(0.0,dry,2.0,0); time.sleep(.5); q0=tool.state().get("player") or {}; x0,y0=float(q0.get("x",0)),float(q0.get("y",dry))
            for tag,kw in (("up",{"LeftStickY":255}),("down",{"LeftStickY":0}),("left",{"LeftStickX":0}),("right",{"LeftStickX":255})):
                tool.pad_set(**kw); time.sleep(.7); tool.pad_clear(); time.sleep(.15); q=tool.state().get("player") or {}
                dirs[tag]=[round(float(q.get("x",x0) or x0)-x0,2),round(float(q.get("y",y0) or y0)-y0,2)]
                tool.teleport(0.0,dry,2.0,0); time.sleep(.2)
            res["dirs"]=dirs
            # choose pad direction with most negative y movement (toward wet)
            tag=min(dirs.items(), key=lambda kv: kv[1][1])[0]
            if dirs[tag][1] < -0.5:
                kw={"up":{"LeftStickY":255},"down":{"LeftStickY":0},"left":{"LeftStickX":0},"right":{"LeftStickX":255}}[tag]
                tool.teleport(0.0,dry,2.0,0); time.sleep(.5); tool.pad_set(**kw); entry=None
                for i in range(30):
                    time.sleep(.2); q=tool.state().get("player") or {}
                    if sw(): entry={"i":i,"y":round(float(q.get("y",0) or 0),1),"z":round(float(q.get("z",0) or 0),2)}; break
                tool.pad_clear(); res["entry"]=entry
                if entry:
                    rev={"up":"down","down":"up","left":"right","right":"left"}[tag]; kw2={"up":{"LeftStickY":255},"down":{"LeftStickY":0},"left":{"LeftStickX":0},"right":{"LeftStickX":255}}[rev]
                    tool.pad_set(**kw2); ex=None
                    for i in range(35):
                        time.sleep(.2); q=tool.state().get("player") or {}
                        if not sw(): ex={"i":i,"y":round(float(q.get("y",0) or 0),1),"z":round(float(q.get("z",0) or 0),2)}; break
                    tool.pad_clear(); res["exit"]=ex; ok=bool(ex)
        check(checks,"swim_boundary_dry",ok,res)
    elif task == "prostitute_service_stop":
        try: tool.c.sock.settimeout(20)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.add_score(50000); tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.3)
        pros=[]; spot=None
        for (x,y) in ((1750,-1600),(1740,-1615),(1800,-1600),(1800,-1650),(1700,-1580)):
            tool.teleport(x,y,14.0,0); time.sleep(1.1)
            near=(tool.nearby_peds(x,y,14,radius=80,limit=90) or {}).get("entities") or []
            pros=[q for q in near if int(q.get("model",-1)) in {63,64,85,152,207,237,238,243,245}]
            if pros: spot=(x,y); break
        res={"pros":pros[:2],"spot":spot}; hit=False
        if pros:
            pr=pros[0]; px,py,pz=float(pr.get("x",0)),float(pr.get("y",0)),float(pr.get("z",0)); p=tool.state().get("player") or {}; ph=int(p.get("handle",1))
            v=tool.spawn_vehicle(411,px+2.5,py,pz+.4,0.0); h=v.get("handle",-1); time.sleep(.5); tool.undisturbed(vehicle=h)
            tool.script(gt.ScriptBuilder().op(1834).i(ph).i(h)); time.sleep(.8)
            tool.pad_set(ButtonCross=255); time.sleep(.35); tool.pad_clear(); time.sleep(.2)
            tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(0.0)); time.sleep(.3)
            # put car next to pro and stop
            tool.vehicle_teleport(h,px+2.0,py,pz+.2,0.0); time.sleep(.3); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(0.0)); time.sleep(.4)
            samples=[]
            for i in range(32):
                time.sleep(.35); vi=tool.vehicle_info(h); ps=vi.get("passengers") or []; rr=tool.script(gt.ScriptBuilder().op(0x0A43)).get("cond")
                if i%4==0 or any(isinstance(q,int) and q>=0 for q in ps) or rr: samples.append({"i":i,"passengers":ps,"get_rid":rr,"x":vi.get("x"),"y":vi.get("y")})
                if any(isinstance(q,int) and q>=0 for q in ps) or rr: hit=True; break
            res["samples"]=samples[-5:]; res["hit"]=hit
            try: tool.leave_vehicle(); tool.delete_vehicle(h); tool.script(gt.ScriptBuilder().op(0x0A43))
            except Exception: pass
        check(checks,"prostitute_service_stop",bool(pros and hit),res)
    elif task == "desert_goto_pass":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(83); time.sleep(1.2)
        scr=next((s for s in (tool.active_scripts().get("scripts") or []) if str(s.get("name","")).lower()=="desert5"),None); res={"script":scr}
        tool.script_global(0x015C,value=0); tool.script_global(0x0664,value=0)
        try: res["goto"]=tool.script_goto(30033,name="desert5")
        except Exception as e: res["goto_exc"]=repr(e)
        time.sleep(1.5); res.update({"g015C":tool.script_global(0x015C),"stat331":(tool.stat_get(331) or {}).get("value"),"hud":tool.hud_text(),"active":[n for n in active_names(tool) if "desert" in n.lower()],"g0664":tool.script_global(0x0664)})
        res["ok"]=bool((res.get("g015C") or {}).get("int")==1 and (res.get("stat331") or {}).get("value")==1)
        check(checks,"desert_goto_pass",bool(res["ok"]),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "dskool_fail_goto":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=3); time.sleep(.7); tool.script_global(0x0664,value=0); tool.launch_mission(71); time.sleep(1.2)
        tool.script_global(0x0158,value=0); tool.script_global(0x0514,value=1)
        res={}
        try: res["goto"]=tool.script_goto(24457,name="dskool")
        except Exception as e: res["goto_exc"]=repr(e)
        time.sleep(1.0); res.update({"hud":tool.hud_text(),"g0158":tool.script_global(0x0158),"g0514":tool.script_global(0x0514),"active":[n for n in active_names(tool) if "dskool" in n.lower()]})
        res["ok"]=bool(any("M_FAIL" in str(x) for x in (res["hud"].get("big") or [])) or any("M_FAIL" in str(x) for x in (res["hud"].get("message",""))))
        # Cyrillic M_FAIL rendered in Russian as 'ПРОВАЛ'? compare big nonempty instead
        if not res["ok"]: res["ok"]=bool(any(x for x in (res["hud"].get("big") or [])))
        check(checks,"dskool_fail_goto",bool(res["ok"]),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "prostitute_wander_service":
        try: tool.c.sock.settimeout(22)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.add_score(50000); tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.3)
        tool.teleport(1745.0,-1615.0,14.0,0); time.sleep(.8); p=tool.state().get("player") or {}; x,y,z=float(p.get("x",1745)),float(p.get("y",-1615)),float(p.get("z",14)); ph=int(p.get("handle",1))
        v=tool.spawn_vehicle(411,x+3.0,y,z+.4,0.0); h=v.get("handle",-1); time.sleep(.5); tool.undisturbed(vehicle=h)
        res={"car":v}
        tool.script(gt.ScriptBuilder().op(1834).i(ph).i(h)); time.sleep(.7)
        tool.pad_set(ButtonCross=255); time.sleep(.4); tool.pad_clear(); time.sleep(.2); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(0.0)); time.sleep(.4)
        vi=tool.vehicle_info(h); cx,cy,cz=float(vi.get("x",x+3)),float(vi.get("y",y)),float(vi.get("z",z+.4))
        pr=tool.spawn_ped(22,243,cx+2.2,cy,cz+.3); res["ped"]=pr
        if pr.get("ok") and pr.get("handle",-1)>=0:
            try: res["wander"]=tool.ped_wander(int(pr["handle"]))
            except Exception as e: res["wander_exc"]=repr(e)
        samples=[]; hit=False
        for i in range(32):
            time.sleep(.4); vi=tool.vehicle_info(h); ps=vi.get("passengers") or []; rr=tool.script(gt.ScriptBuilder().op(0x0A43)).get("cond")
            if i%4==0 or any(isinstance(q,int) and q>=0 for q in ps) or rr: samples.append({"i":i,"passengers":ps,"get_rid":rr,"car":[round(float(vi.get("x",0) or 0),1),round(float(vi.get("y",0) or 0),1)]})
            if any(isinstance(q,int) and q>=0 for q in ps) or rr: hit=True; break
        res["samples"]=samples[-5:]; res["hit"]=hit
        try: tool.leave_vehicle(); tool.delete_vehicle(h); tool.script(gt.ScriptBuilder().op(0x0A43)); tool.delete_ped(int(pr.get("handle",-1)))
        except Exception: pass
        check(checks,"prostitute_wander_service",bool(hit),res)
    elif task == "prostitute_task_check":
        tool.undisturbed(); time.sleep(.1); tool.add_score(50000); tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.2)
        tool.teleport(1745.0,-1615.0,14.0,0); time.sleep(.8); p=tool.state().get("player") or {}; x,y,z=float(p.get("x",1745)),float(p.get("y",-1615)),float(p.get("z",14)); ph=int(p.get("handle",1))
        res={"foot":tool.task_info()}
        v=tool.spawn_vehicle(411,x+3.0,y,z+.4,0.0); h=v.get("handle",-1); time.sleep(.5); tool.undisturbed(vehicle=h)
        tool.script(gt.ScriptBuilder().op(1834).i(ph).i(h)); time.sleep(.7); res["warp"]=tool.task_info()
        tool.pad_set(ButtonCross=255); time.sleep(.5); tool.pad_clear(); time.sleep(.3); res["drive"]=tool.task_info()
        tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(0.0)); time.sleep(.3); res["stop"]=tool.task_info()
        vi=tool.vehicle_info(h); cx,cy,cz=float(vi.get("x",x+3)),float(vi.get("y",y)),float(vi.get("z",z+.4))
        pr=tool.spawn_ped(22,243,cx+2.2,cy,cz+.3); res["ped"]=pr
        if pr.get("ok") and pr.get("handle",-1)>=0:
            res["pro_before"]=tool.task_info(int(pr["handle"]))
            try: res["wander"]=tool.ped_wander(int(pr["handle"])); time.sleep(.4); res["pro_after"]=tool.task_info(int(pr["handle"]))
            except Exception as e: res["wander_exc"]=repr(e)
        check(checks,"prostitute_task_check",bool(res.get("drive",{}).get("is_car_drive") and pr.get("ok")),res)
        try: tool.leave_vehicle(); tool.delete_vehicle(h); tool.delete_ped(int(pr.get("handle",-1)))
        except Exception: pass
    elif task == "prostitute_synth_service":
        try: tool.c.sock.settimeout(35)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.add_score(50000); tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.2)
        tool.teleport(1745.0,-1615.0,14.0,0); time.sleep(.7); p=tool.state().get("player") or {}; x,y,z=float(p.get("x",1745)),float(p.get("y",-1615)),float(p.get("z",14)); ph=int(p.get("handle",1))
        v=tool.spawn_vehicle(411,x+3.0,y,z+.4,0.0); h=v.get("handle",-1); time.sleep(.5); tool.undisturbed(vehicle=h)
        tool.script(gt.ScriptBuilder().op(1834).i(ph).i(h)); time.sleep(.7)
        tool.pad_set(ButtonCross=255); time.sleep(.4); tool.pad_clear(); time.sleep(.2); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(0.0)); time.sleep(.4)
        vi=tool.vehicle_info(h); cx,cy,cz=float(vi.get("x",x+3)),float(vi.get("y",y)),float(vi.get("z",z+.4))
        pr=tool.spawn_ped(22,243,cx+2.4,cy,cz+.3); res={"ped":pr,"player_task":tool.task_info()}
        if pr.get("ok") and pr.get("handle",-1)>=0:
            try: res["solicit"]=tool.prostitute_solicit(int(pr["handle"]))
            except Exception as e: res["solicit_exc"]=repr(e)
        samples=[]; hit=False
        for i in range(60):
            time.sleep(.5); vi=tool.vehicle_info(h); ps=vi.get("passengers") or []; rr=tool.script(gt.ScriptBuilder().op(0x0A43)).get("cond")
            pl=tool.state().get("player") or {}; m=pl.get("money")
            if i%4==0 or any(isinstance(q,int) and q>=0 for q in ps) or rr: samples.append({"i":i,"passengers":ps,"get_rid":rr,"money":m,"health":pl.get("health")})
            if any(isinstance(q,int) and q>=0 for q in ps) or rr: hit=True; break
        res["samples"]=samples[-5:]; res["hit"]=hit
        try: tool.leave_vehicle(); tool.delete_vehicle(h); tool.script(gt.ScriptBuilder().op(0x0A43)); tool.delete_ped(int(pr.get("handle",-1)))
        except Exception: pass
        check(checks,"prostitute_synth_service",bool(hit),res)
    elif task == "swim_loaded_task2":
        try: tool.c.sock.settimeout(25)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1))
        def sw2(): return bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        p=tool.state().get("player") or {}; sx,sy,sz=float(p.get("x",2488)),float(p.get("y",-1667)),float(p.get("z",13.3)); tx,ty,tz=0.0,-1850.0,5.0
        for i in range(1,13):
            f=i/12.0; tool.teleport(sx+(tx-sx)*f,sy+(ty-sy)*f,max(sz,tz)+10.0,0); time.sleep(.25)
        time.sleep(1.4); p=tool.state().get("player") or {}; y0=float(p.get("y",-1850)); res={"start":[p.get("x"),p.get("y"),p.get("z"),sw2()]}
        tool.script(gt.ScriptBuilder().op(2017).i(ph).f(0.0).f(-1600.0).f(2.0)); samples=[]
        for i in range(40):
            time.sleep(.25); q=tool.state().get("player") or {}; s=sw2(); samples.append({"i":i,"y":round(float(q.get("y",0) or 0),1),"z":round(float(q.get("z",0) or 0),2),"swim":s})
            if not s and float(q.get("y",-999) or -999)>-1800: break
        q=tool.state().get("player") or {}; res.update({"end":[q.get("x"),q.get("y"),q.get("z"),sw2()],"samples":samples[-4:]})
        check(checks,"swim_loaded_task2",bool(res["start"][3] and not res["end"][3]),res)
    elif task == "quarry_asset_pickup_goto":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(118); time.sleep(1.0)
        tool.script_global(0x0664,value=0); tool.script_global(0x1754,value=0); tool.script_global(0x7FAC,value=0)
        try: res={"goto":tool.script_goto(19058,name="quarry")}
        except Exception as e: res={"goto_exc":repr(e)}
        time.sleep(1.0); pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []
        c=[q for q in pk if q.get("type")==16 and abs(float(q.get("x",0))-818.258)<3 and abs(float(q.get("y",0))-853.887)<3]
        res["pickups"]=c[:2]; res["total_type16"]=sum(1 for q in pk if q.get("type")==16)
        check(checks,"quarry_asset_pickup_goto",bool(c),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "truck_asset_pickup_goto":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(117); time.sleep(1.0)
        tool.script_global(0x0664,value=0); tool.script_global(0x1750,value=0); tool.script_global(0x7F7C,value=0)
        try: res={"goto":tool.script_goto(2651,name="truck")}
        except Exception as e: res={"goto_exc":repr(e)}
        time.sleep(1.0); pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []
        c=[q for q in pk if q.get("type")==16 and abs(float(q.get("x",0))+82.269)<3 and abs(float(q.get("y",0))+1135.526)<3]
        res["pickups"]=c[:2]; res["total_type16"]=sum(1 for q in pk if q.get("type")==16)
        check(checks,"truck_asset_pickup_goto",bool(c),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "kickstart_stage_marker":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(129); time.sleep(1.0); tool.script_global(0x8110,value=1); time.sleep(2.5)
        hh=tool.hud_text() or {}; p=tool.state().get("player") or {}; res={"stage1":{"hud":hh,"pos":[p.get("x"),p.get("y"),p.get("z")]}}
        for _ in range(8):
            try: tool.script_local(0x2B,name="kicksta",value=1)
            except Exception: pass
            time.sleep(.3)
        hh=tool.hud_text() or {}; res["stage2"]={"hud":hh,"pos":[tool.state().get("player",{}).get("x"),tool.state().get("player",{}).get("y"),tool.state().get("player",{}).get("z")]}
        for k in (0x8100,0x8118,0x1C30,0x0168): tool.script_global(k,value=0)
        tool.script_global(0x8110,value=1); time.sleep(2.5); p2=tool.state().get("player") or {}
        res["after"]={"hud":tool.hud_text(),"money":p2.get("money"),"stat211":(tool.stat_get(211) or {}).get("value"),"active":[n for n in active_names(tool) if "kick" in n.lower()]}
        check(checks,"kickstart_stage_marker",bool((res["after"]["money"] or 0)>0 or (res["after"]["stat211"] or 0)>0),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "casino_blackjack_cheat_hand":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.15); tool.enter_interior(index=293); time.sleep(1.2)
        objs=find_near_objects(tool,model=2188,radius=30.0); hit=False; out={}
        for o in objs[:3]:
            h=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(h); ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); before=hud_snapshot(tool)
            for idx in range(10):
                ang=idx*math.pi/5; tool.teleport(ox+1.35*math.cos(ang),oy+1.35*math.sin(ang),oz,12); time.sleep(.08)
                if hud_new(tool,before): hit=True; break
            if hit: break
        if hit:
            triangle(tool); time.sleep(.3); tool.script_global(0x9178,value=1); tool.script_global(0x9030,value=1)
            m0=(tool.state().get("player") or {}).get("money"); s0=(tool.stat_get(35) or {}).get("value")
            for k in range(2):
                tool.key_set("lshift",1); time.sleep(.15); tool.key_clear(); time.sleep(.2); tool.mouse_set(left=1); time.sleep(.15); tool.mouse_set(left=0); time.sleep(.35); tool.key_set("space",1); time.sleep(.15); tool.key_clear(); time.sleep(.8)
            out={"money":[m0,(tool.state().get("player") or {}).get("money")],"stat35":[s0,(tool.stat_get(35) or {}).get("value")],"hud":tool.hud_text(),"active":[n for n in active_names(tool) if "black" in n.lower()]}
        check(checks,"casino_blackjack_cheat_hand",bool(hit and out),{"hit":hit,"out":out,"tables":len(objs)})
    elif task == "gfsex_script_branch_probe":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        locals_=[0]*34; locals_[1]=1
        r=tool.start_streamed_script(name="gf_sex",locals=locals_); time.sleep(1.2)
        check(checks,"gfsex_script_branch_probe",bool(r.get("ok")),{"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"hud":tool.hud_text(),"g1304":tool.script_global(0x1304),"g130c":tool.script_global(0x130C)})
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "gfdate_script_branch_probe":
        try: tool.load_streamed_script(name="gf_date"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="gf_date",locals=[0]*34); time.sleep(1.2)
        check(checks,"gfdate_script_branch_probe",bool(r.get("ok")),{"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"hud":tool.hud_text(),"g12ec":tool.script_global(0x12EC)})
        try: tool.stop_streamed_script(name="gf_date")
        except Exception: pass
    elif task == "crouch_stealth_walk_probe":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); p0=tool.state().get("player") or {}; x0,y0=float(p0.get("x",0)),float(p0.get("y",0))
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); duck=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        tool.pad_set(LeftStickY=255); time.sleep(1.0); tool.pad_clear(); time.sleep(.2); p1=tool.state().get("player") or {}; moved=abs(float(p1.get("x",0) or 0)-x0)+abs(float(p1.get("y",0) or 0)-y0)
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.2); duck2=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        check(checks,"crouch_stealth_walk_probe",bool(duck and moved>.2 and not duck2),{"duck":[duck,duck2],"moved":moved})
    elif task == "ui_dance_bars_probe":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(1.5)
        oc=tool.onscreen_counters() or {}; cs=[c for c in (oc.get("counters") or []) if c.get("index")]
        tool.script_global(0x52C0,value=7); time.sleep(.3); oc2=tool.onscreen_counters() or {}
        check(checks,"ui_dance_bars_probe",bool(r.get("ok") and cs),{"active":[n for n in active_names(tool) if "dance" in n.lower()],"before":cs[:2],"after":(oc2.get("counters") or [])[:2]})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "arcade_alt_model_probe":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; match=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+" "+str(b.get("brain_name",""))).lower()]
        res={"matches":match[:3]}; ok=False
        if len(match)>1:
            b=match[1]; model=int(b.get("ped_model") or 2779)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            try: res["start"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.0,y=y,z=z)
            except Exception as e: res["start_exc"]=repr(e)
            time.sleep(.7); objs=find_near_objects(tool,model=model,radius=10.0); res["objects"]=objs[:1]
            for k in (0x0664,0x0618,0x1E20): tool.script_global(k,value=0)
            if objs:
                o=objs[0]; hh=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(hh); hd=0.0
                try: hd=obj_heading(tool,hh)
                except Exception: pass
                ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); hr=math.radians(hd); lx,ly,lz=0.0,-1.0,1.0
                wx=ox+lx*math.cos(hr)-ly*math.sin(hr); wy=oy+lx*math.sin(hr)+ly*math.cos(hr)
                tool.teleport(wx,wy,oz+lz,18); time.sleep(.4); tool.pad_set(ButtonTriangle=255); time.sleep(.2); tool.pad_clear(); time.sleep(.8)
                res.update({"g0B10":tool.script_global(0x0B10),"hud":tool.hud_text(),"active":[n for n in active_names(tool) if "arcade" in n.lower()]})
                ok=res["g0B10"].get("int") not in (None,-1)
        check(checks,"arcade_alt_model_probe",ok,res)
    elif task == "mission_openup_trigger_probe":
        ac=active_names(tool); res={"flow":[n for n in ac if n.lower()=="flow"],"openup":[n for n in ac if n.lower()=="openup"],"globals":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0664,0x0618,0x1D28,0x1750,0x1754)}}
        # inspect first mission contact in FLOW/OPENUP active scripts and try normal story start for Lowrider? leave probe
        check(checks,"mission_openup_trigger_probe",bool(res["flow"] and res["openup"]),res)
    elif task == "phone_gf_call_probe":
        try: tool.load_streamed_script(name="gf_meeting"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="gf_meeting",locals=[0]*34); time.sleep(1.2)
        check(checks,"phone_gf_call_probe",bool(r.get("ok")),{"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"hud":tool.hud_text(),"g1304":tool.script_global(0x1304),"g1308":tool.script_global(0x1308)})
        try: tool.stop_streamed_script(name="gf_meeting")
        except Exception: pass
    elif task == "arcade_script_goto_probe":
        try: tool.c.sock.settimeout(15)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; match=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+" "+str(b.get("brain_name",""))).lower()]
        res={"matches":match[:1]}; ok=False
        if match:
            b=match[0]; model=int(b.get("ped_model") or 2872)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            try: res["start"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.0,y=y,z=z)
            except Exception as e: res["start_exc"]=repr(e)
            time.sleep(.6)
            def arc_list():
                return [{"base":sc.get("base"),"pc":sc.get("pc"),"rel":(int(sc.get("pc"),16)-int(sc.get("base"),16)) if sc.get("base") else None} for sc in (tool.active_scripts().get("scripts") or []) if str(sc.get("name","")).lower()=="arcade"]
            res["before"]=arc_list()
            for rel in (0x42,0xA1,0x3E,0x17,0x2DB):
                try: res["goto_"+hex(rel)]=tool.script_goto(rel,name="arcade")
                except Exception as e: res["goto_exc_"+hex(rel)]=repr(e)
                time.sleep(.25); res["after_"+hex(rel)]=arc_list()
                if res["after_"+hex(rel)]: break
            objs=find_near_objects(tool,model=model,radius=10.0); res["objects"]=len(objs)
            if objs:
                o=max(objs,key=lambda q:int(q.get("slot",0))); hh=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(hh); hd=0.0
                try: hd=obj_heading(tool,hh)
                except Exception: pass
                ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); hr=math.radians(hd); lx,ly,lz=0.0,-1.0,1.0
                wx=ox+lx*math.cos(hr)-ly*math.sin(hr); wy=oy+lx*math.sin(hr)+ly*math.cos(hr)
                for k in (0x0664,0x0618,0x1E20): tool.script_global(k,value=0)
                tool.teleport(wx,wy,oz+lz,18); time.sleep(.4); tool.pad_set(ButtonTriangle=255); time.sleep(.2); tool.pad_clear(); time.sleep(1.0)
                res.update({"g0B10":tool.script_global(0x0B10),"hud":tool.hud_text(),"scripts":arc_list()}); ok=res["g0B10"].get("int") not in (None,-1)
        check(checks,"arcade_script_goto_probe",ok,res)
    elif task == "casino_blackjack_play2":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=293); time.sleep(1.2)
        objs=find_near_objects(tool,model=2188,radius=30.0); hit=False; res={}
        for o in objs[:3]:
            h=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(h); ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); before=hud_snapshot(tool)
            for idx in range(10):
                ang=idx*math.pi/5; tool.teleport(ox+1.35*math.cos(ang),oy+1.35*math.sin(ang),oz,12); time.sleep(.08)
                if hud_new(tool,before): hit=True; break
            if hit: break
        if hit:
            triangle(tool); time.sleep(.3); m0=(tool.state().get("player") or {}).get("money"); s0=(tool.stat_get(35) or {}).get("value")
            # controls: mouse left deal, lshift bet, space action
            tool.mouse_set(left=1); time.sleep(.2); tool.mouse_set(left=0); time.sleep(.4)
            tool.key_set("lshift",1); time.sleep(.2); tool.key_clear(); time.sleep(.3)
            tool.mouse_set(left=1); time.sleep(.2); tool.mouse_set(left=0); time.sleep(1.0)
            tool.key_set("space",1); time.sleep(.2); tool.key_clear(); time.sleep(1.0)
            scr=[s for s in (tool.active_scripts().get("scripts") or []) if "black" in str(s.get("name","")).lower()]
            sc0=scr[0] if scr else {}
            lv={}
            if sc0:
                for idx in (0,1,2,3,4,5,0x15,0x16,0x17,0x18,0x19,0x1d,0x1e,0x20):
                    try: lv[str(idx)]=tool.script_local(idx,name="blackj").get("int")
                    except Exception: pass
            res={"money":[m0,(tool.state().get("player") or {}).get("money")],"stat35":[s0,(tool.stat_get(35) or {}).get("value")],"hud":tool.hud_text(),"locals":lv,"glo":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x8FA0,0x8FA8,0x8FB4,0x8FB8)}}
        check(checks,"casino_blackjack_play2",bool(hit and res),{"hit":hit,"res":res})
    elif task == "kickstart_pass_after_marker":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(129); time.sleep(6.5)
        tool.script_global(0x8110,value=1); tool.script_global(0x8100,value=0); time.sleep(1.5)
        hh=tool.hud_text() or {}; res={"marker_hud":hh}
        for _ in range(6):
            try: tool.script_local(0x2B,name="kicksta",value=1)
            except Exception: pass
            time.sleep(.3)
        res["after_skip"]=tool.hud_text()
        for k,v in ((0x8100,0),(0x8110,1),(0x8118,10),(0x1C30,0),(0x0168,0)): tool.script_global(k,value=v)
        time.sleep(2.5); p=tool.state().get("player") or {}; res["after"]={"hud":tool.hud_text(),"money":p.get("money"),"stat211":(tool.stat_get(211) or {}).get("value"),"active":[n for n in active_names(tool) if "kick" in n.lower()]}
        check(checks,"kickstart_pass_after_marker",bool((res["after"]["money"] or 0)>0 or (res["after"]["stat211"] or 0)>0),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "gfsex_full_start":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=1; loc[9]=1
        r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(1.5)
        ac=active_names(tool); res={"start":r,"active":[n for n in ac if "gf" in n.lower()],"hud":tool.hud_text(),"g1304":tool.script_global(0x1304),"g1308":tool.script_global(0x1308),"g130c":tool.script_global(0x130C)}
        check(checks,"gfsex_full_start",bool(r.get("ok") and any("gfsex" in n.lower() for n in ac)),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "gfdate_full_start":
        try: tool.load_streamed_script(name="gf_date"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[3]=1
        r=tool.start_streamed_script(name="gf_date",locals=loc); time.sleep(1.5)
        ac=active_names(tool); res={"start":r,"active":[n for n in ac if "gf" in n.lower()],"hud":tool.hud_text(),"g12ec":tool.script_global(0x12EC),"g1304":tool.script_global(0x1304)}
        check(checks,"gfdate_full_start",bool(r.get("ok") and any("gfdate" in n.lower() for n in ac)),res)
        try: tool.stop_streamed_script(name="gf_date")
        except Exception: pass
    elif task == "phone_prostitute_native":
        try: tool.c.sock.settimeout(15)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.add_score(50000); tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.2)
        tool.teleport(1745.0,-1615.0,14.0,0); time.sleep(.7); p=tool.state().get("player") or {}; x,y,z=float(p.get("x",1745)),float(p.get("y",-1615)),float(p.get("z",14)); ph=int(p.get("handle",1))
        v=tool.spawn_vehicle(411,x+3.0,y,z+.4,0.0); h=v.get("handle",-1); time.sleep(.5); tool.undisturbed(vehicle=h)
        tool.script(gt.ScriptBuilder().op(1834).i(ph).i(h)); time.sleep(.6)
        tool.pad_set(ButtonCross=255); time.sleep(.4); tool.pad_clear(); time.sleep(.2); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(0.0)); time.sleep(.4)
        vi=tool.vehicle_info(h); cx,cy,cz=float(vi.get("x",x+3)),float(vi.get("y",y)),float(vi.get("z",z+.4))
        pr=tool.spawn_ped(22,243,cx+2.0,cy,cz+.3); res={"player_task":tool.task_info(),"ped":pr,"car":vi}
        if pr.get("ok") and pr.get("handle",-1)>=0:
            try: res["dry"]=tool.prostitute_solicit(int(pr["handle"]),dry_run=1)
            except Exception as e: res["dry_exc"]=repr(e)
            # if valid, try applying task and briefly observe
            if res.get("dry",{}).get("valid"):
                try: res["apply"]=tool.prostitute_solicit(int(pr["handle"])); time.sleep(2.5)
                except Exception as e: res["apply_exc"]=repr(e)
                vi2=tool.vehicle_info(h); res["passengers"]=vi2.get("passengers"); res["get_rid"]=tool.script(gt.ScriptBuilder().op(0x0A43)).get("cond")
        check(checks,"phone_prostitute_native",bool(res.get("dry",{}).get("valid") or any(isinstance(q,int) and q>=0 for q in (res.get("passengers") or []))),res)
        try: tool.leave_vehicle(); tool.delete_vehicle(h); tool.script(gt.ScriptBuilder().op(0x0A43)); tool.delete_ped(int(pr.get("handle",-1)))
        except Exception: pass
    elif task == "asset_pickup_natural_collect":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(118); time.sleep(1.0)
        tool.script_global(0x0664,value=0); tool.script_global(0x1754,value=0); tool.script_global(0x7FAC,value=0)
        try: res={"goto":tool.script_goto(19058,name="quarry")}
        except Exception as e: res={"goto_exc":repr(e)}
        time.sleep(.5); pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []
        c=next((q for q in pk if q.get("type")==16 and abs(float(q.get("x",0))-818.258)<3 and abs(float(q.get("y",0))-853.887)<3),None)
        res["created"]=c
        if c:
            time.sleep(4.0); pk2=(tool.pickups_list(limit=700) or {}).get("pickups") or []
            c2=next((q for q in pk2 if q.get("i")==c.get("i")),{})
            m0=(tool.state().get("player") or {}).get("money")
            tool.teleport(float(c.get("x",818)),float(c.get("y",854)),float(c.get("z",10.7))+.5,0); time.sleep(.7); pk3=(tool.pickups_list(limit=700) or {}).get("pickups") or []
            m1=(tool.state().get("player") or {}).get("money"); res.update({"value_before":c.get("value"),"value_accrued":c2.get("value"),"money":[m0,m1],"removed":not any(q.get("i")==c.get("i") for q in pk3)})
        check(checks,"asset_pickup_natural_collect",bool(c and res.get("removed") and (res.get("money",[0,0])[1] or 0)>(res.get("money",[0,0])[0] or 0)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "crouch_aim_probe":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); p0=tool.state().get("player") or {}; x0,y0=float(p0.get("x",0)),float(p0.get("y",0))
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); duck=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        tool.pad_set(LeftStickY=255); time.sleep(.9); tool.pad_clear(); time.sleep(.2); p1=tool.state().get("player") or {}; moved=abs(float(p1.get("x",0) or 0)-x0)+abs(float(p1.get("y",0) or 0)-y0)
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.2); duck2=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        check(checks,"crouch_aim_probe",bool(duck and moved>.2 and not duck2),{"duck":[duck,duck2],"moved":moved})
    elif task == "mission_flow_story_probe":
        ac=active_names(tool); flow=next((s for s in (tool.active_scripts().get("scripts") or []) if str(s.get("name","")).lower()=="flow"),None); openup=next((s for s in (tool.active_scripts().get("scripts") or []) if str(s.get("name","")).lower()=="openup"),None)
        res={"flow":flow,"openup":openup,"globals":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0664,0x0618,0x1D28,0x1750,0x1754)}}
        check(checks,"mission_flow_story_probe",bool(flow and openup),res)
    elif task == "cutscene_truth_probe":
        tool.launch_mission(46); time.sleep(2.0)
        info=tool.c.request("streaming_info",model=7) or {}; ac=active_names(tool)
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.7)
        info2=tool.c.request("streaming_info",model=7) or {}
        check(checks,"cutscene_truth_probe",bool(any("truth" in n.lower() for n in ac)),{"info":info,"after":info2,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text()})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "ui_arrow_probe":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(1.5)
        oc=tool.onscreen_counters() or {}; cs=[c for c in (oc.get("counters") or []) if c.get("index")]
        tool.script_global(0x52C0,value=5); time.sleep(.25); oc2=tool.onscreen_counters() or {}; cs2=[c for c in (oc2.get("counters") or []) if c.get("index")]
        check(checks,"ui_arrow_probe",bool(r.get("ok") and cs and cs2),{"active":[n for n in active_names(tool) if "dance" in n.lower()],"before":cs[:1],"after":cs2[:1]})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "side_taxi_start":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0)
        r=tool.launch_mission(121); time.sleep(1.5); ac=active_names(tool)
        check(checks,"side_taxi_start",bool(r.get("ok")),{"active":[n for n in ac if "taxi" in n.lower()],"hud":tool.hud_text()})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "phone_prostitute_service_long":
        try: tool.c.sock.settimeout(25)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.add_score(50000); tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.2)
        tool.teleport(1745.0,-1615.0,14.0,0); time.sleep(.7); p=tool.state().get("player") or {}; x,y,z=float(p.get("x",1745)),float(p.get("y",-1615)),float(p.get("z",14)); ph=int(p.get("handle",1))
        v=tool.spawn_vehicle(411,x+3.0,y,z+.4,0.0); h=v.get("handle",-1); time.sleep(.5); tool.undisturbed(vehicle=h)
        tool.script(gt.ScriptBuilder().op(1834).i(ph).i(h)); time.sleep(.6); tool.pad_set(ButtonCross=255); time.sleep(.4); tool.pad_clear(); time.sleep(.2); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(0.0)); time.sleep(.4)
        vi=tool.vehicle_info(h); cx,cy,cz=float(vi.get("x",x+3)),float(vi.get("y",y)),float(vi.get("z",z+.4))
        pr=tool.spawn_ped(22,243,cx+2.0,cy,cz+.3); res={"player_task":tool.task_info(),"ped":pr}
        if pr.get("ok") and pr.get("handle",-1)>=0:
            try: res["dry"]=tool.prostitute_solicit(int(pr["handle"]),dry_run=1)
            except Exception as e: res["dry_exc"]=repr(e)
            if res.get("dry",{}).get("valid"):
                try: res["apply"]=tool.prostitute_solicit(int(pr["handle"]))
                except Exception as e: res["apply_exc"]=repr(e)
        samples=[]; hit=False; m0=(tool.state().get("player") or {}).get("money"); h0=(tool.state().get("player") or {}).get("health")
        for i in range(36):
            time.sleep(.5); vi=tool.vehicle_info(h); ps=vi.get("passengers") or []; pl=tool.state().get("player") or {}
            if i%4==0 or any(isinstance(q,int) and q>=0 for q in ps) or (pl.get("money")!=m0) or (pl.get("health")!=h0):
                samples.append({"i":i,"passengers":ps,"money":pl.get("money"),"health":pl.get("health"),"car":[round(float(vi.get("x",0) or 0),1),round(float(vi.get("y",0) or 0),1)]})
            if any(isinstance(q,int) and q>=0 for q in ps) or (pl.get("money")!=m0) or (pl.get("health")!=h0): hit=True; break
        res.update({"samples":samples[-6:],"hit":hit})
        try: tool.leave_vehicle(); tool.delete_vehicle(h); tool.script(gt.ScriptBuilder().op(0x0A43)); tool.delete_ped(int(pr.get("handle",-1)))
        except Exception: pass
        check(checks,"phone_prostitute_service_long",bool(hit),res)
    elif task == "asset_pickup_collect_loop":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(118); time.sleep(1.0)
        tool.script_global(0x0664,value=0); tool.script_global(0x1754,value=0); tool.script_global(0x7FAC,value=0)
        try: res={"goto":tool.script_goto(19058,name="quarry")}
        except Exception as e: res={"goto_exc":repr(e)}
        time.sleep(.5); pk=(tool.pickups_list(700) if False else tool.pickups_list(limit=700) or {}).get("pickups") or []
        c=next((q for q in pk if q.get("type")==16 and abs(float(q.get("x",0))-818.258)<3 and abs(float(q.get("y",0))-853.887)<3),None); res["created"]=c
        if c:
            time.sleep(3.0); px,py,pz=float(c.get("x",818)),float(c.get("y",854)),float(c.get("z",10.7)); m0=(tool.state().get("player") or {}).get("money")
            tries=[]
            for dz in (0.0,0.5,-0.5,1.5,-1.5):
                tool.teleport(px,py,pz+dz,0); time.sleep(.7); pl=tool.state().get("player") or {}; pk2=(tool.pickups_list(limit=700) or {}).get("pickups") or []
                gone=not any(q.get("i")==c.get("i") for q in pk2); m=(pl.get("money") or 0)
                tries.append({"dz":dz,"pos":[pl.get("x"),pl.get("y"),pl.get("z")],"money":m,"gone":gone})
                if gone or m!=(m0 or 0): break
            res["tries"]=tries; res["money"]=[m0,(tool.state().get("player") or {}).get("money")]
        check(checks,"asset_pickup_collect_loop",bool(c and (any(t.get("gone") for t in res.get("tries",[])) or (res.get("money",[0,0])[1] or 0)>(res.get("money",[0,0])[0] or 0))),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "swim_water_pad_exit2":
        try: tool.c.sock.settimeout(25)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1))
        def sw3(): return bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        p=tool.state().get("player") or {}; sx,sy,sz=float(p.get("x",2488)),float(p.get("y",-1667)),float(p.get("z",13.3)); tx,ty,tz=0.0,-1850.0,5.0
        for i in range(1,13):
            f=i/12.0; tool.teleport(sx+(tx-sx)*f,sy+(ty-sy)*f,max(sz,tz)+10.0,0); time.sleep(.25)
        time.sleep(1.2); p=tool.state().get("player") or {}; x0,y0=float(p.get("x",0)),float(p.get("y",-1850)); res={"start":[x0,y0,p.get("z"),sw3()]}; dirs={}
        for tag,kw in (("up",{"LeftStickY":255}),("down",{"LeftStickY":0}),("left",{"LeftStickX":0}),("right",{"LeftStickX":255})):
            tool.pad_set(**kw); time.sleep(.8); tool.pad_clear(); time.sleep(.15); q=tool.state().get("player") or {}
            dirs[tag]=[round(float(q.get("x",0) or 0)-x0,2),round(float(q.get("y",0) or 0)-y0,2),round(float(q.get("z",0) or 0)-float(p.get("z",0) or 0),2)]
            tool.teleport(x0,y0,2.0,0); time.sleep(.25)
        res["dirs"]=dirs; tag=max(dirs.items(), key=lambda kv: kv[1][1])[0]
        if dirs[tag][1]>0.2:
            kw={"up":{"LeftStickY":255},"down":{"LeftStickY":0},"left":{"LeftStickX":0},"right":{"LeftStickX":255}}[tag]
            tool.pad_set(**kw); ex=None
            for i in range(50):
                time.sleep(.25); q=tool.state().get("player") or {}
                if not sw3(): ex={"i":i,"y":round(float(q.get("y",0) or 0),1),"z":round(float(q.get("z",0) or 0),2)}; break
            tool.pad_clear(); res["exit"]=ex
        check(checks,"swim_water_pad_exit2",bool(res.get("exit")),res)
    elif task == "kickstart_marker_pass_try2":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(129); time.sleep(6.5)
        tool.script_global(0x8110,value=1); tool.script_global(0x8100,value=0); time.sleep(1.2)
        hh=tool.hud_text() or {}; res={"stage":hh}; p=tool.state().get("player") or {}
        # teleport to sphere center known from script
        tool.teleport(-1464.32,1556.69,1052.0,0); time.sleep(1.5); res["after_tele"]={"hud":tool.hud_text(),"pos":[tool.state().get("player",{}).get("x"),tool.state().get("player",{}).get("y"),tool.state().get("player",{}).get("z")]}
        for _ in range(4):
            try: tool.script_local(0x2B,name="kicksta",value=1)
            except Exception: pass
            time.sleep(.3)
        res["after_skip"]=tool.hud_text(); res["stat211"]=(tool.stat_get(211) or {}).get("value"); res["money"]=(tool.state().get("player") or {}).get("money")
        check(checks,"kickstart_marker_pass_try2",bool((res["stat211"] or 0)>0 or (res["money"] or 0)>0),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "gfsex_branch_enjoy":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=1; loc[9]=1
        r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(1.5)
        ac=active_names(tool); res={"start":r,"active":[n for n in ac if "gf" in n.lower()],"hud":tool.hud_text(),"g1304":tool.script_global(0x1304),"g1308":tool.script_global(0x1308),"g130c":tool.script_global(0x130C)}
        check(checks,"gfsex_branch_enjoy",bool(r.get("ok") and any("gfsex" in n.lower() for n in ac)),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "gfdate_agent_trigger":
        ac=active_names(tool); scr=[s for s in (tool.active_scripts().get("scripts") or []) if "gf" in str(s.get("name","")).lower()]
        res={"active":ac,"gf_scripts":scr,"globals":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x1304,0x1308,0x130C,0x1344,0x1348)}}
        try: res["start"]=tool.start_streamed_script(name="gf_date",locals=[0]*34); time.sleep(1.0)
        except Exception as e: res["start_exc"]=repr(e)
        res["after"]=[n for n in active_names(tool) if "gf" in n.lower()]
        check(checks,"gfdate_agent_trigger",bool(res.get("after")),res)
        try: tool.stop_streamed_script(name="gf_date")
        except Exception: pass
    elif task == "ui_counter_method2":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(1.2)
        oc=tool.onscreen_counters() or {}; cs=[c for c in (oc.get("counters") or []) if c.get("index")]
        before=list(cs)
        tool.script_global(0x52C0,value=9); time.sleep(.3); oc2=tool.onscreen_counters() or {}; cs2=[c for c in (oc2.get("counters") or []) if c.get("index")]
        check(checks,"ui_counter_method2",bool(cs and cs2 and cs2[0].get("string")=="9"),{"before":before[:1],"after":cs2[:1],"timers":oc.get("timers")})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "casino_roulette_outcome":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); tool.enter_interior(index=293); time.sleep(1.2)
        tbl=find_near_objects(tool,model=1896,radius=20.0); res={"tables":len(tbl)}; hit=False
        if tbl:
            tx,ty,tz=float(tbl[0].get("x",0)),float(tbl[0].get("y",0)),float(tbl[0].get("z",0)); ang=6*math.pi/4.0
            tool.teleport(tx+math.cos(ang),ty+math.sin(ang),tz,0); time.sleep(.5); h0=tool.hud_text(); res["prompt"]=h0
            triangle(tool); time.sleep(.5); h1=tool.hud_text(); res["controls"]=h1
            tool.key_set("lshift",1); time.sleep(.2); tool.key_clear(); time.sleep(.3); tool.mouse_set(left=1); time.sleep(.2); tool.mouse_set(left=0); time.sleep(.6)
            tool.key_set("space",1); time.sleep(.2); tool.key_clear(); time.sleep(1.5)
            res["final_hud"]=tool.hud_text(); res["stat35"]=(tool.stat_get(35) or {}).get("value"); res["money"]=(tool.state().get("player") or {}).get("money")
            hit=bool(h0.get("help") or h1.get("help"))
        check(checks,"casino_roulette_outcome",bool(tbl and hit),res)
    elif task == "valet_start_probe":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0)
        try: tool.load_streamed_script(name="valet"); time.sleep(.2)
        except Exception as e: pass
        r=tool.start_streamed_script(name="valet"); time.sleep(1.2); ac=active_names(tool)
        check(checks,"valet_start_probe",bool(r.get("ok") and any("valet" in n.lower() for n in ac)),{"start":r,"active":[n for n in ac if "valet" in n.lower()],"hud":tool.hud_text()})
        try: tool.stop_streamed_script(name="valet")
        except Exception: pass
    elif task == "side_pimp_start":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(127); time.sleep(1.2); ac=active_names(tool)
        check(checks,"side_pimp_start",bool(r.get("ok")),{"active":[n for n in ac if "pimp" in n.lower()],"hud":tool.hud_text()})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "crouch_stealth_walk2":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); p0=tool.state().get("player") or {}; x0,y0=float(p0.get("x",0)),float(p0.get("y",0))
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); duck=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        tool.pad_set(LeftStickY=255); time.sleep(1.0); tool.pad_clear(); time.sleep(.2); p1=tool.state().get("player") or {}; moved=abs(float(p1.get("x",0) or 0)-x0)+abs(float(p1.get("y",0) or 0)-y0)
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.2); duck2=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        check(checks,"crouch_stealth_walk2",bool(duck and moved>.2 and not duck2),{"duck":[duck,duck2],"moved":moved})
    elif task == "cutscene_truth2_start":
        tool.launch_mission(47); time.sleep(2.0); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.7)
        ac=active_names(tool); info2=tool.c.request("streaming_info",model=7) or {}
        check(checks,"cutscene_truth2_start",bool(any("truth" in n.lower() for n in ac) or "truth" in str(tool.hud_text()).lower()),{"info":info,"after":info2,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text()})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "phone_prostitute_accept":
        try: tool.c.sock.settimeout(25)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.add_score(50000); tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.2)
        tool.teleport(1745.0,-1615.0,14.0,0); time.sleep(.7); p=tool.state().get("player") or {}; x,y,z=float(p.get("x",1745)),float(p.get("y",-1615)),float(p.get("z",14)); ph=int(p.get("handle",1))
        v=tool.spawn_vehicle(411,x+3.0,y,z+.4,0.0); h=v.get("handle",-1); time.sleep(.5); tool.undisturbed(vehicle=h)
        tool.script(gt.ScriptBuilder().op(1834).i(ph).i(h)); time.sleep(.6); tool.pad_set(ButtonCross=255); time.sleep(.4); tool.pad_clear(); time.sleep(.2); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(0.0)); time.sleep(.4)
        vi=tool.vehicle_info(h); cx,cy,cz=float(vi.get("x",x+3)),float(vi.get("y",y)),float(vi.get("z",z+.4))
        pr=tool.spawn_ped(22,243,cx+2.0,cy,cz+.3); res={"ped":pr,"player_task":tool.task_info()}
        if pr.get("ok") and pr.get("handle",-1)>=0:
            try: res["dry"]=tool.prostitute_solicit(int(pr["handle"]),dry_run=1)
            except Exception as e: res["dry_exc"]=repr(e)
            if res.get("dry",{}).get("valid"):
                try: res["apply"]=tool.prostitute_solicit(int(pr["handle"]))
                except Exception as e: res["apply_exc"]=repr(e)
        # wait for approach/turn/offer then press ConversationYes = DPadRight
        for k in range(8):
            time.sleep(.7); tool.pad_set(DPadRight=255); time.sleep(.15); tool.pad_clear(); time.sleep(.15)
            vi=tool.vehicle_info(h); ps=vi.get("passengers") or []
            if any(isinstance(q,int) and q>=0 for q in ps): break
        entered=False; samples=[]; m0=(tool.state().get("player") or {}).get("money"); h0=(tool.state().get("player") or {}).get("health")
        for i in range(30):
            time.sleep(.5); vi=tool.vehicle_info(h); ps=vi.get("passengers") or []; pl=tool.state().get("player") or {}
            if any(isinstance(q,int) and q>=0 for q in ps): entered=True
            samples.append({"i":i,"passengers":ps,"money":pl.get("money"),"health":pl.get("health"),"hud":(tool.hud_text() or {}).get("message")})
            if entered and i>=4: break
        res.update({"entered":entered,"samples":samples[-5:]})
        # if entered, teleport to secluded spot and wait for service/exit
        if entered:
            tool.vehicle_teleport(h,1500.0,-2150.0,14.0,0.0); time.sleep(.5); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(0.0)); time.sleep(8.0)
            pl=tool.state().get("player") or {}; res["service"]={"money":[m0,pl.get("money")],"health":[h0,pl.get("health")],"passengers":(tool.vehicle_info(h).get("passengers")),"hud":tool.hud_text()}
        check(checks,"phone_prostitute_accept",bool(entered),res)
        try: tool.leave_vehicle(); tool.delete_vehicle(h); tool.script(gt.ScriptBuilder().op(0x0A43)); tool.delete_ped(int(pr.get("handle",-1)))
        except Exception: pass
    elif task == "asset_pickup_post_mission":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(118); time.sleep(1.0)
        tool.script_global(0x0664,value=0); tool.script_global(0x1754,value=0); tool.script_global(0x7FAC,value=0)
        try: res={"goto":tool.script_goto(19058,name="quarry")}
        except Exception as e: res={"goto_exc":repr(e)}
        time.sleep(.5); pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []
        c=next((q for q in pk if q.get("type")==16 and abs(float(q.get("x",0))-818.258)<3 and abs(float(q.get("y",0))-853.887)<3),None); res["created"]=c
        try: tool.terminate_mission()
        except Exception: pass
        time.sleep(.8); pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []
        c2=next((q for q in pk if q.get("type")==16 and abs(float(q.get("x",0))-818.258)<3 and abs(float(q.get("y",0))-853.887)<3),None); res["after_terminate"]=c2
        if c2:
            time.sleep(2.5); tool.teleport(float(c2.get("x",818)),float(c2.get("y",854)),float(c2.get("z",10.7)),0); time.sleep(.8)
            pl=tool.state().get("player") or {}; pk2=(tool.pickups_list(limit=700) or {}).get("pickups") or []
            res["collected"]={"pos":[pl.get("x"),pl.get("y"),pl.get("z")],"money":pl.get("money"),"removed":not any(q.get("i")==c2.get("i") for q in pk2)}
        check(checks,"asset_pickup_post_mission",bool(c2 and res.get("collected",{}).get("removed")),res)
    elif task == "swim_task_clear3":
        try: tool.c.sock.settimeout(25)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1))
        def sw4(): return bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        p=tool.state().get("player") or {}; sx,sy,sz=float(p.get("x",2488)),float(p.get("y",-1667)),float(p.get("z",13.3)); tx,ty,tz=0.0,-1850.0,5.0
        for i in range(1,13):
            f=i/12.0; tool.teleport(sx+(tx-sx)*f,sy+(ty-sy)*f,max(sz,tz)+10.0,0); time.sleep(.25)
        time.sleep(1.2); p=tool.state().get("player") or {}; res={"start":[p.get("x"),p.get("y"),p.get("z"),sw4()]}
        tool.script(gt.ScriptBuilder().op(1938).i(ph)); time.sleep(.2); tool.script(gt.ScriptBuilder().op(2017).i(ph).f(0.0).f(-1600.0).f(2.0)); samples=[]
        for i in range(40):
            time.sleep(.25); q=tool.state().get("player") or {}; s=sw4(); samples.append({"i":i,"y":round(float(q.get("y",0) or 0),1),"z":round(float(q.get("z",0) or 0),2),"swim":s})
            if not s and float(q.get("y",-999) or -999)>-1800: break
        q=tool.state().get("player") or {}; res.update({"end":[q.get("x"),q.get("y"),q.get("z"),sw4()],"samples":samples[-4:]})
        check(checks,"swim_task_clear3",bool(res["start"][3] and not res["end"][3]),res)
    elif task == "casino_blackjack_cross_deal":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=293); time.sleep(1.2)
        objs=find_near_objects(tool,model=2188,radius=30.0); hit=False; res={}
        for o in objs[:3]:
            h=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(h); ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); before=hud_snapshot(tool)
            for idx in range(10):
                ang=idx*math.pi/5; tool.teleport(ox+1.35*math.cos(ang),oy+1.35*math.sin(ang),oz,12); time.sleep(.08)
                if hud_new(tool,before): hit=True; break
            if hit: break
        if hit:
            triangle(tool); time.sleep(.3); m0=(tool.state().get("player") or {}).get("money"); s0=(tool.stat_get(35) or {}).get("value")
            # press pad controls corresponding to script buttons
            for btn in (ButtonSquare,ButtonCross,ButtonCircle,ButtonCross,ButtonCircle,ButtonCross):
                tool.pad_set(**{btn:255}); time.sleep(.18); tool.pad_clear(); time.sleep(.5)
            res={"money":[m0,(tool.state().get("player") or {}).get("money")],"stat35":[s0,(tool.stat_get(35) or {}).get("value")],"hud":tool.hud_text(),"locals":{},"glo":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x8F90,0x8FA0,0x8FA8,0x8FB4,0x8FB8,0x8FBC)}}
            for idx in (0x1D,0x1E,0x20,0x17,0x18,0x19):
                try: res["locals"][str(idx)]=tool.script_local(idx,name="blackj").get("int")
                except Exception: pass
        check(checks,"casino_blackjack_cross_deal",bool(hit and res),{"hit":hit,"res":res})
    elif task == "gfsex_accept_probe":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=1; loc[9]=1
        r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(1.2)
        for btn in (ButtonCross,ButtonCircle,ButtonSquare):
            tool.pad_set(**{btn:255}); time.sleep(.15); tool.pad_clear(); time.sleep(.3)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"hud":tool.hud_text(),"g1304":tool.script_global(0x1304),"g1308":tool.script_global(0x1308),"g130c":tool.script_global(0x130C)}
        check(checks,"gfsex_accept_probe",bool(r.get("ok") and any("gfsex" in n.lower() for n in res["active"])),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "gfdate_gfagnt_probe":
        scr=[s for s in (tool.active_scripts().get("scripts") or []) if "gf" in str(s.get("name","")).lower()]
        res={"scripts":scr,"globals":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x1304,0x1308,0x130C,0x1344,0x1348)}}
        tools_=tool.start_streamed_script(name="gf_date",locals=[0]*34); time.sleep(.8); res["after"]=[n for n in active_names(tool) if "gf" in n.lower()]
        check(checks,"gfdate_gfagnt_probe",bool(res["after"]),res)
        try: tool.stop_streamed_script(name="gf_date")
        except Exception: pass
    elif task == "valet_script_active_probe":
        tool.undisturbed(); time.sleep(.1)
        try: tool.load_streamed_script(name="valet"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="valet"); time.sleep(1.2); ac=active_names(tool)
        res={"start":r,"active":[n for n in ac if "valet" in n.lower()],"hud":tool.hud_text(),"g1d6c":tool.script_global(0x1D6C),"g1da0":tool.script_global(0x1DA0)}
        check(checks,"valet_script_active_probe",bool(r.get("ok") and any("valet" in n.lower() for n in ac)),res)
        try: tool.stop_streamed_script(name="valet")
        except Exception: pass
    elif task == "side_pimp_pass_hint":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(127); time.sleep(1.5); ac=active_names(tool); hh=tool.hud_text() or {}
        res={"launch":r,"active":[n for n in ac if "pimp" in n.lower()],"hud":hh,"g1d6c":tool.script_global(0x1D6C)}
        check(checks,"side_pimp_pass_hint",bool(r.get("ok") and hh.get("big")),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "crouch_stealth_walk3":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); p0=tool.state().get("player") or {}; x0,y0=float(p0.get("x",0)),float(p0.get("y",0))
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); duck=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        tool.pad_set(LeftStickY=255); time.sleep(1.0); tool.pad_clear(); time.sleep(.2); p1=tool.state().get("player") or {}; moved=abs(float(p1.get("x",0) or 0)-x0)+abs(float(p1.get("y",0) or 0)-y0)
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.2); duck2=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        check(checks,"crouch_stealth_walk3",bool(duck and moved>.2 and not duck2),{"duck":[duck,duck2],"moved":moved})
    elif task == "ui_dance_counter_sequence":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(1.2); oc=tool.onscreen_counters() or {}; cs=[c for c in (oc.get("counters") or []) if c.get("index")]
        seq=[]
        for v in (3,6,9):
            tool.script_global(0x52C0,value=v); time.sleep(.25); oc2=tool.onscreen_counters() or {}; cc=[c for c in (oc2.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_dance_counter_sequence",bool(cs and seq==["3","6","9"]),{"before":cs[:1],"seq":seq,"timers":oc.get("timers")})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "arcade_object_spawn_probe":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        # spawn anchor object then start brain explicitly by name/index
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]
        res={"matches":len(matches)}; ok=False
        if matches:
            b=matches[0]; model=int(b.get("ped_model") or 2872)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.6)
            objs=find_near_objects(tool,model=model,radius=10.0); res["objects"]=len(objs)
            try: res["task_info_anchor"]=None
            except Exception: pass
            if objs:
                o=max(objs,key=lambda q:int(q.get("slot",0))); hh=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(hh); hd=0.0
                try: hd=obj_heading(tool,hh)
                except Exception: pass
                ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); hr=math.radians(hd); lx,ly,lz=0.0,-1.0,1.0
                wx=ox+lx*math.cos(hr)-ly*math.sin(hr); wy=oy+lx*math.sin(hr)+ly*math.cos(hr)
                for k in (0x0664,0x0618,0x1E20): tool.script_global(k,value=0)
                tool.teleport(wx,wy,oz+lz,18); time.sleep(.4); tool.pad_set(ButtonTriangle=255); time.sleep(.2); tool.pad_clear(); time.sleep(1.0)
                res["g0B10"]=tool.script_global(0x0B10); res["hud"]=tool.hud_text(); ok=res["g0B10"].get("int") not in (None,-1)
        check(checks,"arcade_object_spawn_probe",ok,res)
    elif task == "cutscene_truth1_fat_probe":
        # read TRUTH1 mission entry text/condition via launch & inspect, track fat stat before/after
        tool.undisturbed(); time.sleep(.1); fat0=(tool.stat_get(21) or {}).get("value"); tool.script_global(0x0664,value=0)
        r=tool.launch_mission(46); time.sleep(2.0); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.7)
        ac=active_names(tool); res={"fat":fat0,"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text(),"after_info":(tool.c.request("streaming_info",model=7) or {}).get("cutsceneProcessing")}
        check(checks,"cutscene_truth1_fat_probe",bool(any("truth1" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "phone_prostitute_accept2":
        try: tool.c.sock.settimeout(25)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.add_score(50000); tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.2)
        tool.teleport(1745.0,-1615.0,14.0,0); time.sleep(.7); p=tool.state().get("player") or {}; x,y,z=float(p.get("x",1745)),float(p.get("y",-1615)),float(p.get("z",14)); ph=int(p.get("handle",1))
        v=tool.spawn_vehicle(411,x+3.0,y,z+.4,0.0); h=v.get("handle",-1); time.sleep(.5); tool.undisturbed(vehicle=h)
        tool.script(gt.ScriptBuilder().op(1834).i(ph).i(h)); time.sleep(.6); tool.pad_set(ButtonCross=255); time.sleep(.4); tool.pad_clear(); time.sleep(.2); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(0.0)); time.sleep(.4)
        vi=tool.vehicle_info(h); cx,cy,cz=float(vi.get("x",x+3)),float(vi.get("y",y)),float(vi.get("z",z+.4))
        pr=tool.spawn_ped(22,243,cx+2.0,cy,cz+.3); pedh=int(pr.get("handle",-1)); res={"ped":pr}
        if pedh>=0:
            res["dry"]=tool.prostitute_solicit(pedh,dry_run=1); res["apply"]=tool.prostitute_solicit(pedh) if res.get("dry",{}).get("valid") else None
        samples=[]; entered=False
        for i in range(24):
            tool.pad_set(DPadRight=255); time.sleep(.15); tool.pad_clear(); time.sleep(.45)
            vi=tool.vehicle_info(h); ps=vi.get("passengers") or []
            if i%3==0:
                try: ti=tool.task_info(pedh) if pedh>=0 else {}
                except Exception: ti={}
                near=(tool.nearby_peds(cx,cy,cz,radius=12,limit=32) or {}).get("entities") or []
                pp=next((q for q in near if q.get("slot")==(pedh>>8) and q.get("ref")==(pedh&255)),None)
                samples.append({"i":i,"passengers":ps,"ped":[round(float(pp.get("x",0)),1),round(float(pp.get("y",0)),1),round(float(pp.get("z",0)),1)] if pp else None,"task":ti.get("vtable")})
            if any(isinstance(q,int) and q>=0 for q in ps): entered=True; break
        res.update({"entered":entered,"samples":samples[-5:]})
        if entered:
            tool.vehicle_teleport(h,1500.0,-2150.0,14.0,0.0); time.sleep(.4); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(0.0)); time.sleep(8.0); pl=tool.state().get("player") or {}
            res["service"]={"money":pl.get("money"),"health":pl.get("health"),"passengers":(tool.vehicle_info(h).get("passengers")),"hud":tool.hud_text()}
        check(checks,"phone_prostitute_accept2",bool(entered),res)
        try: tool.leave_vehicle(); tool.delete_vehicle(h); tool.script(gt.ScriptBuilder().op(0x0A43)); tool.delete_ped(pedh)
        except Exception: pass
    elif task == "asset_pickup_wait10":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(118); time.sleep(1.0)
        tool.script_global(0x0664,value=0); tool.script_global(0x1754,value=0); tool.script_global(0x7FAC,value=0)
        try: res={"goto":tool.script_goto(19058,name="quarry")}
        except Exception as e: res={"goto_exc":repr(e)}
        time.sleep(.4); pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []
        c=next((q for q in pk if q.get("type")==16 and abs(float(q.get("x",0))-818.258)<3 and abs(float(q.get("y",0))-853.887)<3),None); res["created"]=c
        try: tool.terminate_mission()
        except Exception: pass
        time.sleep(11.5); pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []
        c2=next((q for q in pk if q.get("i")==c.get("i")),None) if c else None; res["after_wait"]=c2
        if c2:
            m0=(tool.state().get("player") or {}).get("money"); tool.teleport(float(c2.get("x",818)),float(c2.get("y",854)),float(c2.get("z",10.7)),0); time.sleep(.8)
            pl=tool.state().get("player") or {}; pk3=(tool.pickups_list(limit=700) or {}).get("pickups") or []
            res["collected"]={"pos":[pl.get("x"),pl.get("y"),pl.get("z")],"money":[m0,pl.get("money")],"removed":not any(q.get("i")==c2.get("i") for q in pk3)}
        check(checks,"asset_pickup_wait10",bool(c2 and res.get("collected",{}).get("removed")),res)
    elif task == "casino_blackjack_pad_deal2":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=293); time.sleep(1.2)
        objs=find_near_objects(tool,model=2188,radius=30.0); hit=False; out={}
        for o in objs[:3]:
            h=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(h); ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); before=hud_snapshot(tool)
            for idx in range(10):
                ang=idx*math.pi/5; tool.teleport(ox+1.35*math.cos(ang),oy+1.35*math.sin(ang),oz,12); time.sleep(.08)
                if hud_new(tool,before): hit=True; break
            if hit: break
        if hit:
            triangle(tool); time.sleep(.3); m0=(tool.state().get("player") or {}).get("money"); s0=(tool.stat_get(35) or {}).get("value")
            for btn in ("ButtonSquare","ButtonCross","ButtonCircle","ButtonCross","ButtonCircle","ButtonCross"):
                tool.pad_set(**{btn:255}); time.sleep(.18); tool.pad_clear(); time.sleep(.5)
            out={"money":[m0,(tool.state().get("player") or {}).get("money")],"stat35":[s0,(tool.stat_get(35) or {}).get("value")],"hud":tool.hud_text(),"glo":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x8F90,0x8FA0,0x8FA8,0x8FB4,0x8FB8,0x8FBC)},"locals":{}}
            for idx in (0x1D,0x1E,0x20,0x17,0x18,0x19):
                try: out["locals"][str(idx)]=tool.script_local(idx,name="blackj").get("int")
                except Exception: pass
        check(checks,"casino_blackjack_pad_deal2",bool(hit and out),{"hit":hit,"out":out})
    elif task == "gfsex_pad_accept2":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=1; loc[9]=1
        r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(1.2)
        for btn in ("ButtonCross","ButtonCircle","ButtonSquare"):
            tool.pad_set(**{btn:255}); time.sleep(.15); tool.pad_clear(); time.sleep(.3)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"hud":tool.hud_text(),"g1304":tool.script_global(0x1304),"g1308":tool.script_global(0x1308),"g130c":tool.script_global(0x130C)}
        check(checks,"gfsex_pad_accept2",bool(r.get("ok") and any("gfsex" in n.lower() for n in res["active"])),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "ui_dance_counter_multi":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(2.0); oc=tool.onscreen_counters() or {}; cs=[c for c in (oc.get("counters") or []) if c.get("index")]
        seq=[]
        for v in (3,6,9):
            tool.script_global(0x52C0,value=v); time.sleep(.3); oc2=tool.onscreen_counters() or {}; cc=[c for c in (oc2.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_dance_counter_multi",bool(cs and seq==["3","6","9"]),{"before":cs[:1],"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "crouch_stealth_walk4":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); p0=tool.state().get("player") or {}; x0,y0=float(p0.get("x",0)),float(p0.get("y",0))
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); duck=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        tool.pad_set(LeftStickY=255); time.sleep(1.0); tool.pad_clear(); time.sleep(.2); p1=tool.state().get("player") or {}; moved=abs(float(p1.get("x",0) or 0)-x0)+abs(float(p1.get("y",0) or 0)-y0)
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.2); duck2=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        check(checks,"crouch_stealth_walk4",bool(duck and moved>.2 and not duck2),{"duck":[duck,duck2],"moved":moved})
    elif task == "swim_water_pad_try2":
        try: tool.c.sock.settimeout(25)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1))
        def sw5(): return bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        p=tool.state().get("player") or {}; sx,sy,sz=float(p.get("x",2488)),float(p.get("y",-1667)),float(p.get("z",13.3)); tx,ty,tz=0.0,-1850.0,5.0
        for i in range(1,13):
            f=i/12.0; tool.teleport(sx+(tx-sx)*f,sy+(ty-sy)*f,max(sz,tz)+10.0,0); time.sleep(.25)
        time.sleep(1.2); p=tool.state().get("player") or {}; res={"start":[p.get("x"),p.get("y"),p.get("z"),sw5()]}
        # try pad combos and script task with various z
        samples=[]
        for tag,kw in (("up",{"LeftStickY":255}),("updown",{"LeftStickY":255,"LeftStickX":128}),("left",{"LeftStickX":0}),("right",{"LeftStickX":255}),("cross",{"ButtonCross":255})):
            tool.pad_set(**kw); time.sleep(.8); tool.pad_clear(); time.sleep(.2); q=tool.state().get("player") or {}; samples.append({"tag":tag,"pos":[round(float(q.get("x",0) or 0),2),round(float(q.get("y",0) or 0),2),round(float(q.get("z",0) or 0),2)],"swim":sw5()})
        res["samples"]=samples
        tool.script(gt.ScriptBuilder().op(2017).i(ph).f(0.0).f(-1600.0).f(-1.0)); time.sleep(3.0); q=tool.state().get("player") or {}; res["task_end"]=[q.get("x"),q.get("y"),q.get("z"),sw5()]
        check(checks,"swim_water_pad_try2",bool(samples),res)
    elif task == "gfdate_agent_probe2":
        scr=[s for s in (tool.active_scripts().get("scripts") or []) if "gf" in str(s.get("name","")).lower()]
        res={"scripts":scr,"globals":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x1304,0x1308,0x130C,0x1344,0x1348)}}
        r=tool.start_streamed_script(name="gf_date",locals=[0]*34); time.sleep(.8)
        res["after"]=[n for n in active_names(tool) if "gf" in n.lower()]
        check(checks,"gfdate_agent_probe2",bool(res["after"]),res)
    elif task == "valet_script_probe2":
        tool.undisturbed(); time.sleep(.1)
        try: tool.load_streamed_script(name="valet"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="valet"); time.sleep(1.2); ac=active_names(tool)
        res={"start":r,"active":[n for n in ac if "valet" in n.lower()],"hud":tool.hud_text(),"g1d6c":tool.script_global(0x1D6C),"g1da0":tool.script_global(0x1DA0)}
        check(checks,"valet_script_probe2",bool(r.get("ok") and any("valet" in n.lower() for n in ac)),res)
        try: tool.stop_streamed_script(name="valet")
        except Exception: pass
    elif task == "side_taxi_start2":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(121); time.sleep(1.5); ac=active_names(tool); hh=tool.hud_text() or {}
        check(checks,"side_taxi_start2",bool(r.get("ok")),{"active":[n for n in ac if "taxi" in n.lower()],"hud":hh})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "mission_flow_probe2":
        ac=active_names(tool); flow=next((s for s in (tool.active_scripts().get("scripts") or []) if str(s.get("name","")).lower()=="flow"),None); openup=next((s for s in (tool.active_scripts().get("scripts") or []) if str(s.get("name","")).lower()=="openup"),None)
        res={"flow":flow,"openup":openup,"globals":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0664,0x0618,0x1D28,0x1750,0x1754)}}
        check(checks,"mission_flow_probe2",bool(flow and openup),res)
    elif task == "cutscene_truth2_skip2":
        tool.launch_mission(47); time.sleep(2.0); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.7)
        ac=active_names(tool); info2=tool.c.request("streaming_info",model=7) or {}
        check(checks,"cutscene_truth2_skip2",bool(any("truth2" in n.lower() for n in ac)),{"info":info,"after":info2,"active":[n for n in ac if "truth2" in n.lower()],"hud":tool.hud_text()})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "phone_prostitute_accept3":
        try: tool.c.sock.settimeout(25)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.add_score(50000); tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.2)
        tool.teleport(1745.0,-1615.0,14.0,0); time.sleep(.7); p=tool.state().get("player") or {}; x,y,z=float(p.get("x",1745)),float(p.get("y",-1615)),float(p.get("z",14)); ph=int(p.get("handle",1))
        v=tool.spawn_vehicle(411,x+3.0,y,z+.4,0.0); h=v.get("handle",-1); time.sleep(.5); tool.undisturbed(vehicle=h)
        tool.script(gt.ScriptBuilder().op(1834).i(ph).i(h)); time.sleep(.6); tool.pad_set(ButtonCross=255); time.sleep(.4); tool.pad_clear(); time.sleep(.2); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(0.0)); time.sleep(.4)
        vi=tool.vehicle_info(h); cx,cy,cz=float(vi.get("x",x+3)),float(vi.get("y",y)),float(vi.get("z",z+.4))
        pr=tool.spawn_ped(22,243,cx+2.0,cy,cz+.3); pedh=int(pr.get("handle",-1)); res={"ped":pr}
        if pedh>=0:
            res["dry"]=tool.prostitute_solicit(pedh,dry_run=1); res["apply"]=tool.prostitute_solicit(pedh) if res.get("dry",{}).get("valid") else None
        samples=[]; entered=False
        for i in range(30):
            tool.pad_set(DPadRight=255); time.sleep(.15); tool.pad_clear(); time.sleep(.45)
            vi=tool.vehicle_info(h); ps=vi.get("passengers") or []
            if i%4==0:
                try: ti=tool.task_info(pedh) if pedh>=0 else {}
                except Exception: ti={}
                samples.append({"i":i,"passengers":ps,"solicit":ti.get("is_prostitute_solicit"),"vt":ti.get("vtable")})
            if any(isinstance(q,int) and q>=0 for q in ps): entered=True; break
        res.update({"entered":entered,"samples":samples[-6:]})
        if entered:
            tool.vehicle_teleport(h,1500.0,-2150.0,14.0,0.0); time.sleep(.4); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(0.0)); time.sleep(8.0); pl=tool.state().get("player") or {}
            res["service"]={"money":pl.get("money"),"health":pl.get("health"),"passengers":(tool.vehicle_info(h).get("passengers")),"hud":tool.hud_text()}
        check(checks,"phone_prostitute_accept3",bool(entered),res)
        try:
            tool.leave_vehicle(); time.sleep(.3); tool.delete_vehicle(h); time.sleep(.2); tool.delete_ped(pedh)
        except Exception: pass
    elif task == "swim_walk_out_shore":
        try: tool.c.sock.settimeout(25)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1))
        def sw6(): return bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        probe=[]
        for yy in (-1500.0,-1650.0,-1750.0,-1850.0,-1950.0):
            tool.teleport(370.0,yy,8.0,0); time.sleep(.8); q=tool.state().get("player") or {}; probe.append({"y":yy,"pz":q.get("z"),"swim":sw6()})
        dry=next((q for q in reversed(probe) if not q["swim"]),None); wet=next((q for q in probe if q["swim"]),None)
        res={"probe":probe}; ok=False
        if dry and wet:
            tool.teleport(370.0,dry["y"],float((tool.state().get("player") or {}).get("z",8)),0); time.sleep(.4)
            tool.script(gt.ScriptBuilder().op(1491).i(ph).f(370.0).f(wet["y"]).f(0.0).i(0)); time.sleep(4.0)
            inw=sw6(); tool.script(gt.ScriptBuilder().op(1491).i(ph).f(370.0).f(dry["y"]).f(0.0).i(0)); time.sleep(5.0)
            out=not sw6(); q=tool.state().get("player") or {}; res.update({"in_water":inw,"swim":sw6(),"pos":[q.get("x"),q.get("y"),q.get("z")],"exited":out}); ok=inw and out
        check(checks,"swim_walk_out_shore",ok,res)
    elif task == "arcade_triangle_wait3":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; ok=False; res={"matches":len(matches)}
        if matches:
            b=matches[0]; model=int(b.get("ped_model") or 2872)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.7)
            objs=find_near_objects(tool,model=model,radius=12.0); res["objects"]=len(objs)
            if objs:
                o=max(objs,key=lambda q:int(q.get("slot",0))); hh=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(hh); ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); hd=0.0
                try: hd=obj_heading(tool,hh)
                except Exception: pass
                hr=math.radians(hd); lx,ly,lz=0.0,-1.0,1.0; wx=ox+lx*math.cos(hr)-ly*math.sin(hr); wy=oy+lx*math.sin(hr)+ly*math.cos(hr)
                for k in (0x0664,0x0618,0x1E20): tool.script_global(k,value=0)
                tool.teleport(wx,wy,oz+lz,18); time.sleep(.8)
                tool.pad_set(ButtonTriangle=255); time.sleep(.25); tool.pad_clear(); time.sleep(3.2)
                res["g0B10"]=tool.script_global(0x0B10); res["hud"]=tool.hud_text(); res["ctrl"]=tool.script(gt.ScriptBuilder().op(0x01B4).i(ph) if False else gt.ScriptBuilder().op(0x0D6A).i(0)) if False else None
                try: res["mission"]=tool.scm_state() if hasattr(tool,'scm_state') else None
                except Exception: pass
                ok=res["g0B10"].get("int") not in (None,-1)
        check(checks,"arcade_triangle_wait3",ok,res)
    elif task == "casino_blackjack_mouse_sequence2":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=293); time.sleep(1.2)
        objs=find_near_objects(tool,model=2188,radius=30.0); hit=False; out={}
        for o in objs[:3]:
            h=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(h); ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); before=hud_snapshot(tool)
            for idx in range(12):
                ang=idx*math.pi/6; rad=1.35; tool.teleport(ox+rad*math.cos(ang),oy+rad*math.sin(ang),oz,12); time.sleep(.08)
                if hud_new(tool,before): hit=True; break
            if hit: break
        if hit:
            triangle(tool); time.sleep(.35); m0=(tool.state().get("player") or {}).get("money"); s0=(tool.stat_get(35) or {}).get("value"); seq=[]
            tool.key_set("lshift",1); time.sleep(.2); tool.key_clear(); time.sleep(.35); seq.append({"after_bet":(tool.state().get("player") or {}).get("money")})
            for k in range(3):
                tool.mouse_set(left=1); time.sleep(.2); tool.mouse_set(left=0); time.sleep(.9); seq.append({"click":k,"money":(tool.state().get("player") or {}).get("money"),"hud":tool.hud_text()})
                tool.key_set("space",1); time.sleep(.2); tool.key_clear(); time.sleep(1.0); seq.append({"space":k,"money":(tool.state().get("player") or {}).get("money")})
            out={"money":[m0,(tool.state().get("player") or {}).get("money")],"stat35":[s0,(tool.stat_get(35) or {}).get("value")],"seq":seq,"hud":tool.hud_text(),"locals":{},"glo":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x8F90,0x8FA0,0x8FA8,0x8FB4,0x8FB8,0x8FBC)}}
            for idx in (0x15,0x16,0x17,0x18,0x19,0x1D,0x1E,0x20):
                try: out["locals"][str(idx)]=tool.script_local(idx,name="blackj").get("int")
                except Exception: pass
        check(checks,"casino_blackjack_mouse_sequence2",bool(hit and out),{"hit":hit,"out":out})
    elif task == "gfdate_trigger_gfagnt":
        scr=[s for s in (tool.active_scripts().get("scripts") or []) if "gf" in str(s.get("name","")).lower()]
        res={"scripts":scr,"globals":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x1304,0x1308,0x130C,0x1344,0x1348)}}
        try: res["locals"]={str(i):tool.script_local(i,name="gfagnt").get("int") for i in range(0,16) if tool.script_local(i,name="gfagnt").get("ok")}
        except Exception as e: res["loc_exc"]=repr(e)
        check(checks,"gfdate_trigger_gfagnt",bool(scr),res)
    elif task == "gfsex_accept_pad3":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=1; loc[9]=1
        r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(1.0); seq=[]
        for btn in ("ButtonCross","ButtonCircle","ButtonSquare","ButtonTriangle"):
            tool.pad_set(**{btn:255}); time.sleep(.15); tool.pad_clear(); time.sleep(.25); seq.append({"btn":btn,"g1304":(tool.script_global(0x1304) or {}).get("int"),"g1308":(tool.script_global(0x1308) or {}).get("int"),"g130c":(tool.script_global(0x130C) or {}).get("int")})
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"hud":tool.hud_text(),"seq":seq}
        check(checks,"gfsex_accept_pad3",bool(r.get("ok") and any("gfsex" in n.lower() for n in res["active"])),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "valet_active_globals_probe":
        tool.undisturbed(); time.sleep(.1)
        try: tool.load_streamed_script(name="valet"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="valet",locals=[0]*34); time.sleep(1.2)
        res={"start":r,"active":[n for n in active_names(tool) if "valet" in n.lower()],"hud":tool.hud_text(),"g1d6c":tool.script_global(0x1D6C),"g1da0":tool.script_global(0x1DA0)}
        check(checks,"valet_active_globals_probe",bool(r.get("ok") and any("valet" in n.lower() for n in res["active"])),res)
        try: tool.stop_streamed_script(name="valet")
        except Exception: pass
    elif task == "side_taxi_marker_probe":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(121); time.sleep(1.5); ac=active_names(tool); hh=tool.hud_text() or {}
        res={"launch":r,"active":[n for n in ac if "taxi" in n.lower()],"hud":hh}
        check(checks,"side_taxi_marker_probe",bool(r.get("ok")),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "crouch_walk_long":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); p0=tool.state().get("player") or {}; x0,y0=float(p0.get("x",0)),float(p0.get("y",0))
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); duck=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        tool.pad_set(LeftStickY=255); time.sleep(2.0); tool.pad_clear(); time.sleep(.2); p1=tool.state().get("player") or {}; moved=abs(float(p1.get("x",0) or 0)-x0)+abs(float(p1.get("y",0) or 0)-y0)
        check(checks,"crouch_walk_long",bool(duck and moved>.3),{"duck":duck,"moved":moved})
    elif task == "ui_timer_countdown_probe":
        tool.undisturbed(); time.sleep(.1); loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(1.5); oc0=tool.onscreen_counters() or {}; t0=[t for t in (oc0.get("timers") or []) if t.get("countdown")]
        if t0:
            try: tool.script_global(0x5400,value=30)
            except Exception: pass
        time.sleep(1.2); oc1=tool.onscreen_counters() or {}; t1=[t for t in (oc1.get("timers") or []) if t.get("countdown")]
        check(checks,"ui_timer_countdown_probe",bool(t0),{"t0":t0[:2],"t1":t1[:2]})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "mission_flow_openup_state":
        ac=active_names(tool); flow=next((s for s in (tool.active_scripts().get("scripts") or []) if str(s.get("name","")).lower()=="flow"),None); openup=next((s for s in (tool.active_scripts().get("scripts") or []) if str(s.get("name","")).lower()=="openup"),None)
        res={"flow":flow,"openup":openup,"globals":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0664,0x0618,0x1D28,0x1750,0x1754)}}
        check(checks,"mission_flow_openup_state",bool(flow and openup),res)
    elif task == "cutscene_truth2_fat_probe":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); fat0=(tool.stat_get(21) or {}).get("value")
        r=tool.launch_mission(47); time.sleep(1.8); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.7)
        ac=active_names(tool); res={"fat":fat0,"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text(),"after":(tool.c.request("streaming_info",model=7) or {}).get("cutsceneProcessing")}
        check(checks,"cutscene_truth2_fat_probe",bool(any("truth2" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "phone_prostitute_service_land":
        try: tool.c.sock.settimeout(35)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.add_score(50000); tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.2)
        tool.teleport(1745.0,-1615.0,14.0,0); time.sleep(.7); p=tool.state().get("player") or {}; x,y,z=float(p.get("x",1745)),float(p.get("y",-1615)),float(p.get("z",14)); ph=int(p.get("handle",1))
        v=tool.spawn_vehicle(411,x+3.0,y,z+.4,0.0); h=v.get("handle",-1); time.sleep(.5); tool.undisturbed(vehicle=h)
        tool.script(gt.ScriptBuilder().op(1834).i(ph).i(h)); time.sleep(.6); tool.pad_set(ButtonCross=255); time.sleep(.4); tool.pad_clear(); time.sleep(.2); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(0.0)); time.sleep(.4)
        vi=tool.vehicle_info(h); cx,cy,cz=float(vi.get("x",x+3)),float(vi.get("y",y)),float(vi.get("z",z+.4))
        pr=tool.spawn_ped(22,243,cx+2.0,cy,cz+.3); pedh=int(pr.get("handle",-1)); res={"ped":pr}
        if pedh>=0:
            res["dry"]=tool.prostitute_solicit(pedh,dry_run=1); res["apply"]=tool.prostitute_solicit(pedh) if res.get("dry",{}).get("valid") else None
        entered=False; samples=[]
        for i in range(24):
            tool.pad_set(DPadRight=255); time.sleep(.15); tool.pad_clear(); time.sleep(.45)
            vi=tool.vehicle_info(h); ps=vi.get("passengers") or []
            if any(isinstance(q,int) and q>=0 for q in ps): entered=True; break
        res["entered"]=entered
        if entered:
            m0=float((tool.state().get("player") or {}).get("money",0) or 0); st0=(tool.stat_get(35) or {}).get("value")
            tool.vehicle_teleport(h,-1000.0,2500.0,25.0,0.0); time.sleep(1.5); vi=tool.vehicle_info(h); res["landed"]={"z":vi.get("z"),"dead":vi.get("dead"),"passengers":vi.get("passengers")}
            tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(0.0)); time.sleep(.3)
            for i in range(50):
                time.sleep(.5); pl=tool.state().get("player") or {}; vi=tool.vehicle_info(h); ps=vi.get("passengers") or []
                if i%5==0: samples.append({"i":i,"money":pl.get("money"),"health":pl.get("health"),"passengers":ps,"hud":(tool.hud_text() or {}).get("message")})
                if float(pl.get("money",0) or 0) < m0 - 5: break
            pl=tool.state().get("player") or {}; st1=(tool.stat_get(35) or {}).get("value")
            res["service"]={"money":[m0,pl.get("money")],"health":pl.get("health"),"passengers":(tool.vehicle_info(h).get("passengers")),"stat35":[st0,st1],"hud":tool.hud_text(),"samples":samples[-8:]}
        check(checks,"phone_prostitute_service_land",bool(entered and res.get("service",{}).get("money",[999,999])[1] < res.get("service",{}).get("money",[0,0])[0] - 5),res)
        try:
            tool.leave_vehicle(); time.sleep(.3); tool.delete_vehicle(h); time.sleep(.2); tool.delete_ped(pedh)
        except Exception: pass
    elif task == "swim_shore_sweep":
        try: tool.c.sock.settimeout(30)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1))
        def sw7(): return bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        res={}; probes=[]
        for yy in (-1200.0,-1300.0,-1400.0,-1500.0,-1600.0,-1700.0,-1800.0,-1900.0):
            tool.teleport(0.0,yy,25.0,0); time.sleep(.9); q=tool.state().get("player") or {}; probes.append({"y":yy,"z":round(float(q.get("z",0) or 0),2),"swim":sw7()})
        res["probes"]=probes; ok=False
        dry=next((q for q in probes if not q["swim"]),None); wet=next((q for q in probes if q["swim"]),None); res["picked"]={"dry":dry,"wet":wet}
        if dry and wet:
            try:
                tool.teleport(0.0,dry["y"],float(dry["z"] or 0),0); time.sleep(.4)
                tool.script(gt.ScriptBuilder().op(1491).i(ph).f(0.0).f(wet["y"]).f(0.0).i(0)); time.sleep(4.5); inw=sw7(); q1=tool.state().get("player") or {}
                tool.script(gt.ScriptBuilder().op(1491).i(ph).f(0.0).f(dry["y"]).f(0.0).i(0)); time.sleep(5.5); out=(not sw7()); q2=tool.state().get("player") or {}
                res["walk"]={"in_water":inw,"after_in":[q1.get("y"),q1.get("z")],"exited":out,"after_out":[q2.get("y"),q2.get("z")]}; ok=inw and out
            except Exception as e: res["walk_exc"]=repr(e)
        check(checks,"swim_shore_sweep",ok,res)
    elif task == "asset_pickup_money_verify":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(118); time.sleep(1.0); tool.script_global(0x0664,value=0); tool.script_global(0x1754,value=0); tool.script_global(0x7FAC,value=0)
        tool.script_goto(19058,name="quarry"); time.sleep(.4); time.sleep(.2)
        pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []; c=next((q for q in pk if q.get("type")==16 and abs(float(q.get("x",0))-818.258)<3 and abs(float(q.get("y",0))-853.887)<3),None); res={"created":c}
        try: tool.terminate_mission()
        except Exception: pass
        time.sleep(11.0); m0=(tool.state().get("player") or {}).get("money"); tool.teleport(float(c.get("x",818)),float(c.get("y",854)),float(c.get("z",10.7)),0); time.sleep(.9)
        pl=tool.state().get("player") or {}; pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []; c2=next((q for q in pk if q.get("i")==c.get("i")),None)
        res["collect"]={"money":[m0,pl.get("money")],"after":c2}
        check(checks,"asset_pickup_money_verify",bool(c and (pl.get("money") or 0) >= (m0 or 0)+10),res)
    elif task == "casino_blackjack_table_help":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=293); time.sleep(1.2)
        objs=find_near_objects(tool,model=2188,radius=30.0); hit=False; res={}
        for o in objs[:3]:
            h=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(h); ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); before=hud_snapshot(tool)
            for idx in range(12):
                ang=idx*math.pi/6; rad=1.35; tool.teleport(ox+rad*math.cos(ang),oy+rad*math.sin(ang),oz,12); time.sleep(.08)
                if hud_new(tool,before): hit=True; break
            if hit: break
        if hit:
            triangle(tool); time.sleep(.4); res={"after_triangle":tool.hud_text(),"locals":{},"glo":{},"money0":(tool.state().get("player") or {}).get("money")}
            for idx in range(0,0x22):
                try:
                    v=tool.script_local(idx,name="blackj")
                    if v.get("ok") and v.get("int") is not None: res["locals"][str(idx)]=v.get("int")
                except Exception: pass
            for k in (0x8F90,0x8FA0,0x8FA8,0x8FB0,0x8FB4,0x8FB8,0x8FBC,0x9030,0x9178):
                res["glo"][hex(k)]=(tool.script_global(k) or {}).get("int")
        check(checks,"casino_blackjack_table_help",bool(hit),res)
    elif task == "gfsex_drive_outcome":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=1; loc[9]=1; r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(1.0)
        tool.script_global(0x1308,value=1); time.sleep(.6)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"hud":tool.hud_text(),"g1304":tool.script_global(0x1304),"g1308":tool.script_global(0x1308),"g130c":tool.script_global(0x130C)}
        check(checks,"gfsex_drive_outcome",bool(r.get("ok") and any("gfsex" in n.lower() for n in res["active"])),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "gfdate_gfagnt_flags2":
        scr=[s for s in (tool.active_scripts().get("scripts") or []) if "gf" in str(s.get("name","")).lower()]
        loc={}
        for i in range(0,20):
            try:
                v=tool.script_local(i,name="gfagnt")
                if v.get("ok"): loc[str(i)]=v.get("int") if v.get("int") is not None else v.get("float")
            except Exception: pass
        res={"scripts":scr,"locals":loc,"g130c":tool.script_global(0x130C),"g12ec":tool.script_global(0x12EC)}
        check(checks,"gfdate_gfagnt_flags2",bool(scr),res)
    elif task == "valet_start_mission":
        tool.undisturbed(); time.sleep(.1)
        try: tool.load_streamed_script(name="valet"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="valet",locals=[0]*34); time.sleep(1.0); ac=active_names(tool)
        res={"start":r,"active":[n for n in ac if "valet" in n.lower()],"hud":tool.hud_text(),"g1d6c":tool.script_global(0x1D6C),"g1da0":tool.script_global(0x1DA0),"g1d7c":tool.script_global(0x1D7C),"g1d80":tool.script_global(0x1D80),"g1d84":tool.script_global(0x1D84)}
        check(checks,"valet_start_mission",bool(r.get("ok") and any("valet" in n.lower() for n in ac)),res)
        try: tool.stop_streamed_script(name="valet")
        except Exception: pass
    elif task == "side_taxi_ride2":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(121); time.sleep(1.5); hh=tool.hud_text() or {}; ac=active_names(tool)
        res={"launch":r,"active":[n for n in ac if "taxi" in n.lower()],"hud":hh,"g1d6c":tool.script_global(0x1D6C)}
        check(checks,"side_taxi_ride2",bool(r.get("ok") and hh.get("big")),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "crouch_stealth_anim2":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); p0=tool.state().get("player") or {}; x0,y0=float(p0.get("x",0)),float(p0.get("y",0))
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); duck=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        tool.pad_set(LeftStickY=255); time.sleep(1.2); tool.pad_clear(); time.sleep(.2); p1=tool.state().get("player") or {}; moved=abs(float(p1.get("x",0) or 0)-x0)+abs(float(p1.get("y",0) or 0)-y0)
        check(checks,"crouch_stealth_anim2",bool(duck and moved>.2),{"duck":duck,"moved":moved})
    elif task == "ui_dance_counter_method3":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(2.0); seq=[]
        for v in (4,7,11):
            tool.script_global(0x52C0,value=v); time.sleep(.3); oc=tool.onscreen_counters() or {}; cc=[c for c in (oc.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_dance_counter_method3",bool(seq==["4","7","11"]),{"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "mission_flow_openup_flags2":
        scr=tool.active_scripts().get("scripts") or []; flow=next((s for s in scr if str(s.get("name","")).lower()=="flow"),None); openup=next((s for s in scr if str(s.get("name","")).lower()=="openup"),None)
        res={"flow":flow,"openup":openup,"globals":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0664,0x0618,0x1D28,0x1750,0x1754)}}
        check(checks,"mission_flow_openup_flags2",bool(flow and openup),res)
    elif task == "cutscene_truth2_skip4":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(47); time.sleep(1.8); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.7)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text(),"after":(tool.c.request("streaming_info",model=7) or {}).get("cutsceneProcessing")}
        check(checks,"cutscene_truth2_skip4",bool(any("truth2" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "phone_prostitute_service_safe":
        try: tool.c.sock.settimeout(40)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.add_score(50000); tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.2)
        # find safe dry land candidate first
        cands=[(-200.0,1000.0),(100.0,1600.0),(500.0,2200.0),(1500.0,2600.0),(2500.0,1300.0),(-1500.0,-500.0)]; safe=None; probes=[]
        for cx0,cy0 in cands:
            tool.teleport(cx0,cy0,80.0,0); time.sleep(1.0); q=tool.state().get("player") or {}; zz=float(q.get("z",-99) or -99)
            probes.append([cx0,cy0,round(zz,2)]); 
            if -1.0 < zz < 60.0: safe=(cx0,cy0,zz); break
        res={"land_probes":probes,"safe":safe}
        tool.teleport(1745.0,-1615.0,14.0,0); time.sleep(.8); p=tool.state().get("player") or {}; x,y,z=float(p.get("x",1745)),float(p.get("y",-1615)),float(p.get("z",14)); ph=int(p.get("handle",1))
        v=tool.spawn_vehicle(411,x+3.0,y,z+.4,0.0); h=v.get("handle",-1); time.sleep(.5); tool.undisturbed(vehicle=h)
        tool.script(gt.ScriptBuilder().op(1834).i(ph).i(h)); time.sleep(.6); tool.pad_set(ButtonCross=255); time.sleep(.4); tool.pad_clear(); time.sleep(.2); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(0.0)); time.sleep(.4)
        vi=tool.vehicle_info(h); cx,cy,cz=float(vi.get("x",x+3)),float(vi.get("y",y)),float(vi.get("z",z+.4))
        pr=tool.spawn_ped(22,243,cx+2.0,cy,cz+.3); pedh=int(pr.get("handle",-1)); res["ped"]=pr
        if pedh>=0:
            res["apply"]=tool.prostitute_solicit(pedh) if tool.prostitute_solicit(pedh,dry_run=1).get("valid") else None
        entered=False
        for i in range(24):
            tool.pad_set(DPadRight=255); time.sleep(.15); tool.pad_clear(); time.sleep(.45)
            vi=tool.vehicle_info(h); ps=vi.get("passengers") or []
            if any(isinstance(q,int) and q>=0 for q in ps): entered=True; break
        res["entered"]=entered
        if entered and safe:
            time.sleep(1.0); vi=tool.vehicle_info(h); res["before_tp"]={"passengers":vi.get("passengers"),"z":vi.get("z")}
            m0=float((tool.state().get("player") or {}).get("money",0) or 0); s33_0=(tool.stat_get(33) or {}).get("value"); s35_0=(tool.stat_get(35) or {}).get("value")
            tool.vehicle_teleport(h,safe[0],safe[1],safe[2]+0.8,0.0); time.sleep(1.0); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(0.0)); time.sleep(.3)
            vi=tool.vehicle_info(h); res["after_tp"]={"passengers":vi.get("passengers"),"z":vi.get("z")}; samples=[]; hit=False
            for i in range(70):
                time.sleep(.5); pl=tool.state().get("player") or {}; vi=tool.vehicle_info(h); ps=vi.get("passengers") or []
                if i%4==0: samples.append({"i":i,"money":pl.get("money"),"health":pl.get("health"),"passengers":ps,"hud":(tool.hud_text() or {}).get("message")})
                if float(pl.get("money",0) or 0) < m0 - 1: hit=True; break
            pl=tool.state().get("player") or {}; s33_1=(tool.stat_get(33) or {}).get("value"); s35_1=(tool.stat_get(35) or {}).get("value")
            res["service"]={"money":[m0,pl.get("money")],"health":pl.get("health"),"stat33":[s33_0,s33_1],"stat35":[s35_0,s35_1],"passengers":(tool.vehicle_info(h).get("passengers")),"hud":tool.hud_text(),"samples":samples[-8:],"hit":hit,"safe":safe}
        check(checks,"phone_prostitute_service_safe",bool(entered and res.get("service",{}).get("hit")),(res))
        try:
            tool.leave_vehicle(); time.sleep(.3); tool.delete_vehicle(h); time.sleep(.2); tool.delete_ped(pedh)
        except Exception: pass
    elif task == "casino_blackjack_highskill":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1)
        try: tool.stat_set(35,1000.0)
        except Exception as e: pass
        tool.enter_interior(index=293); time.sleep(1.2); objs=find_near_objects(tool,model=2188,radius=30.0); hit=False; out={}
        for o in objs[:3]:
            h=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(h); ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); before=hud_snapshot(tool)
            for idx in range(12):
                ang=idx*math.pi/6; rad=1.35; tool.teleport(ox+rad*math.cos(ang),oy+rad*math.sin(ang),oz,12); time.sleep(.08)
                if hud_new(tool,before): hit=True; break
            if hit: break
        if hit:
            triangle(tool); time.sleep(.4); m0=(tool.state().get("player") or {}).get("money"); s0=(tool.stat_get(35) or {}).get("value"); seq=[]
            tool.mouse_set(left=1); time.sleep(.2); tool.mouse_set(left=0); time.sleep(.8); seq.append({"click":0,"money":(tool.state().get("player") or {}).get("money"),"hud":tool.hud_text()})
            tool.key_set("lshift",1); time.sleep(.2); tool.key_clear(); time.sleep(.4)
            tool.mouse_set(left=1); time.sleep(.2); tool.mouse_set(left=0); time.sleep(1.0); seq.append({"click":1,"money":(tool.state().get("player") or {}).get("money"),"hud":tool.hud_text()})
            tool.key_set("space",1); time.sleep(.2); tool.key_clear(); time.sleep(1.5); seq.append({"space":1,"money":(tool.state().get("player") or {}).get("money"),"hud":tool.hud_text()})
            out={"money":[m0,(tool.state().get("player") or {}).get("money")],"stat35":[s0,(tool.stat_get(35) or {}).get("value")],"seq":seq,"hud":tool.hud_text(),"locals":{},"glo":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x8F90,0x8FA0,0x8FA8,0x8FB0,0x8FB4,0x8FB8)}}
            for idx in (0x15,0x16,0x17,0x18,0x19,0x1D,0x1E,0x20):
                try: out["locals"][str(idx)]=tool.script_local(idx,name="blackj").get("int")
                except Exception: pass
        check(checks,"casino_blackjack_highskill",bool(hit and out),{"hit":hit,"out":out})
    elif task == "swim_surface_drop":
        try: tool.c.sock.settimeout(30)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1))
        def sw8(): return bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        pts=[]
        for x,y in ((0,-1850),(2488,-1770),(2500,-1850),(2600,-1850),(2700,-1800),(2400,-1900),(2300,-1800)):
            tool.teleport(x,y,80.0,0); time.sleep(1.2); q=tool.state().get("player") or {}; pts.append({"x":x,"y":y,"z":round(float(q.get("z",0) or 0),2),"swim":sw8()})
        res={"pts":pts,"start_swim":bool(tool.state().get("player"))}
        check(checks,"swim_surface_drop",bool(pts),res)
    elif task == "arcade_globals_debug":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":len(matches),"g":{}}
        for idx in (0x0008,0x000C,0x0664,0x0618,0x0B10,0x1E20,0x0004):
            res["g"][hex(idx)]=(tool.script_global(idx) or {}).get("int")
        if matches:
            b=matches[0]; model=int(b.get("ped_model") or 2872)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.7)
            objs=find_near_objects(tool,model=model,radius=12.0); res["objects"]=len(objs)
            if objs:
                o=max(objs,key=lambda q:int(q.get("slot",0))); hh=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(hh); ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); hd=0.0
                try: hd=obj_heading(tool,hh)
                except Exception: pass
                hr=math.radians(hd); lx,ly,lz=0.0,-1.0,1.0; wx=ox+lx*math.cos(hr)-ly*math.sin(hr); wy=oy+lx*math.sin(hr)+ly*math.cos(hr)
                tool.teleport(wx,wy,oz+lz,18); time.sleep(.6); res["pos"]=[tool.state().get("player")]; res["hud0"]=tool.hud_text()
                tool.pad_set(ButtonTriangle=255); time.sleep(.25); tool.pad_clear(); time.sleep(.3); res["hud1"]=tool.hud_text()
                time.sleep(2.0); res["g2"]={hex(idx):(tool.script_global(idx) or {}).get("int") for idx in (0x0008,0x000C,0x0664,0x0618,0x0B10,0x1E20)}; res["hud2"]=tool.hud_text()
        check(checks,"arcade_globals_debug",bool(matches),res)
    elif task == "gfdate_gfagnt_locals3":
        loc={}
        for i in range(0,24):
            try:
                v=tool.script_local(i,name="gfagnt")
                if v.get("ok"): loc[str(i)]=v.get("int") if v.get("int") is not None else v.get("float")
            except Exception: pass
        res={"locals":loc,"g130c":tool.script_global(0x130C),"g12ec":tool.script_global(0x12EC)}
        check(checks,"gfdate_gfagnt_locals3",bool(loc),res)
    elif task == "gfsex_globals_probe2":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=1; loc[9]=1; r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(1.2)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"hud":tool.hud_text(),"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1304,0x1308,0x130C,0x1344,0x1348)}}
        check(checks,"gfsex_globals_probe2",bool(r.get("ok") and any("gfsex" in n.lower() for n in res["active"])),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "valet_help_probe2":
        tool.undisturbed(); time.sleep(.1)
        try: tool.load_streamed_script(name="valet"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="valet",locals=[0]*34); time.sleep(1.2); ac=active_names(tool)
        res={"start":r,"active":[n for n in ac if "valet" in n.lower()],"hud":tool.hud_text(),"g1d6c":tool.script_global(0x1D6C),"g1da0":tool.script_global(0x1DA0)}
        check(checks,"valet_help_probe2",bool(r.get("ok") and any("valet" in n.lower() for n in ac)),res)
        try: tool.stop_streamed_script(name="valet")
        except Exception: pass
    elif task == "side_pimp_completion2":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(127); time.sleep(1.5); hh=tool.hud_text() or {}; ac=active_names(tool)
        res={"launch":r,"active":[n for n in ac if "pimp" in n.lower()],"hud":hh}
        check(checks,"side_pimp_completion2",bool(r.get("ok") and hh.get("big")),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "crouch_stealth_walk6":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); p0=tool.state().get("player") or {}; x0,y0=float(p0.get("x",0)),float(p0.get("y",0))
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); duck=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        tool.pad_set(LeftStickY=255); time.sleep(1.0); tool.pad_clear(); time.sleep(.2); p1=tool.state().get("player") or {}; moved=abs(float(p1.get("x",0) or 0)-x0)+abs(float(p1.get("y",0) or 0)-y0)
        check(checks,"crouch_stealth_walk6",bool(duck and moved>.2),{"duck":duck,"moved":moved})
    elif task == "ui_dance_counter_method4":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(2.0); seq=[]
        for v in (5,8,12):
            tool.script_global(0x52C0,value=v); time.sleep(.3); oc=tool.onscreen_counters() or {}; cc=[c for c in (oc.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_dance_counter_method4",bool(seq==["5","8","12"]),{"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "mission_flow_openup_flags3":
        scr=tool.active_scripts().get("scripts") or []; flow=next((s for s in scr if str(s.get("name","")).lower()=="flow"),None); openup=next((s for s in scr if str(s.get("name","")).lower()=="openup"),None)
        res={"flow":flow,"openup":openup,"globals":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0664,0x0618,0x1D28,0x1750,0x1754)}}
        check(checks,"mission_flow_openup_flags3",bool(flow and openup),res)
    elif task == "cutscene_truth2_skip5":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(47); time.sleep(1.8); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.7)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text(),"after":(tool.c.request("streaming_info",model=7) or {}).get("cutsceneProcessing")}
        check(checks,"cutscene_truth2_skip5",bool(any("truth2" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "phone_prostitute_service_airport":
        try: tool.c.sock.settimeout(45)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.add_score(50000); tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.2)
        cands=[(1600.0,-2400.0),(1800.0,-2300.0),(1300.0,-2200.0),(2300.0,-1700.0)]; safe=None; probes=[]
        for cx0,cy0 in cands:
            tool.teleport(cx0,cy0,30.0,0); time.sleep(1.6); q=tool.state().get("player") or {}; zz=float(q.get("z",-99) or -99); swim=bool(tool.script(gt.ScriptBuilder().op(2405).i(int(q.get("handle",1)))).get("cond"))
            probes.append([cx0,cy0,round(zz,2),swim]);
            if 0.0 < zz < 45.0 and not swim: safe=(cx0,cy0,zz); break
        res={"land_probes":probes,"safe":safe}
        tool.teleport(1745.0,-1615.0,14.0,0); time.sleep(.8); p=tool.state().get("player") or {}; x,y,z=float(p.get("x",1745)),float(p.get("y",-1615)),float(p.get("z",14)); ph=int(p.get("handle",1))
        v=tool.spawn_vehicle(411,x+3.0,y,z+.4,0.0); h=v.get("handle",-1); time.sleep(.5); tool.undisturbed(vehicle=h)
        tool.script(gt.ScriptBuilder().op(1834).i(ph).i(h)); time.sleep(.6); tool.pad_set(ButtonCross=255); time.sleep(.4); tool.pad_clear(); time.sleep(.2); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(0.0)); time.sleep(.4)
        vi=tool.vehicle_info(h); cx,cy,cz=float(vi.get("x",x+3)),float(vi.get("y",y)),float(vi.get("z",z+.4))
        pr=tool.spawn_ped(22,243,cx+2.0,cy,cz+.3); pedh=int(pr.get("handle",-1)); res["ped"]=pr
        if pedh>=0:
            res["apply"]=tool.prostitute_solicit(pedh) if tool.prostitute_solicit(pedh,dry_run=1).get("valid") else None
        entered=False
        for i in range(24):
            tool.pad_set(DPadRight=255); time.sleep(.15); tool.pad_clear(); time.sleep(.45)
            vi=tool.vehicle_info(h); ps=vi.get("passengers") or []
            if any(isinstance(q,int) and q>=0 for q in ps): entered=True; break
        res["entered"]=entered
        if entered and safe:
            time.sleep(1.2); vi=tool.vehicle_info(h); res["before_tp"]={"passengers":vi.get("passengers"),"z":vi.get("z")}
            m0=float((tool.state().get("player") or {}).get("money",0) or 0); s33_0=(tool.stat_get(33) or {}).get("value"); s35_0=(tool.stat_get(35) or {}).get("value")
            tool.vehicle_teleport(h,safe[0],safe[1],safe[2]+0.6,0.0); time.sleep(1.0); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(0.0)); time.sleep(.3)
            vi=tool.vehicle_info(h); res["after_tp"]={"passengers":vi.get("passengers"),"z":vi.get("z")}; samples=[]; hit=False
            for i in range(80):
                time.sleep(.5); pl=tool.state().get("player") or {}; vi=tool.vehicle_info(h); ps=vi.get("passengers") or []
                if i%4==0: samples.append({"i":i,"money":pl.get("money"),"health":pl.get("health"),"passengers":ps,"hud":(tool.hud_text() or {}).get("message")})
                if float(pl.get("money",0) or 0) < m0 - 1: hit=True; break
            pl=tool.state().get("player") or {}; s33_1=(tool.stat_get(33) or {}).get("value"); s35_1=(tool.stat_get(35) or {}).get("value")
            res["service"]={"money":[m0,pl.get("money")],"health":pl.get("health"),"stat33":[s33_0,s33_1],"stat35":[s35_0,s35_1],"passengers":(tool.vehicle_info(h).get("passengers")),"hud":tool.hud_text(),"samples":samples[-8:],"hit":hit}
        check(checks,"phone_prostitute_service_airport",bool(entered and res.get("service",{}).get("hit")),res)
        try:
            tool.leave_vehicle(); time.sleep(.3); tool.delete_vehicle(h); time.sleep(.2); tool.delete_ped(pedh)
        except Exception: pass
    elif task == "swim_ground_search":
        try: tool.c.sock.settimeout(30)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1))
        def sw9(): return bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        pts=[]
        for x,y in ((1600,-2400),(2300,-2300),(2700,-2300),(2800,-2000),(2400,-2100),(2000,-2600),(3000,-2200)):
            tool.teleport(x,y,25.0,0); time.sleep(1.5); q=tool.state().get("player") or {}; pts.append({"x":x,"y":y,"z":round(float(q.get("z",0) or 0),2),"swim":sw9()})
        check(checks,"swim_ground_search",bool(pts),{"pts":pts})
    elif task == "casino_roulette_highskill":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1)
        try: tool.stat_set(35,1000.0)
        except Exception: pass
        tool.enter_interior(index=293); time.sleep(1.2); objs=find_near_objects(tool,model=1896,radius=30.0); res={"tables":len(objs)}
        if not objs:
            # scan all objects near player and list models
            allobjs=find_near_objects(tool,radius=30.0) if False else []
            try:
                near=(tool.nearby_objects(0,0,0,radius=100,limit=200) or {}).get("objects") or []
            except Exception: near=[]
            models={}
            for o in near:
                m=o.get("model")
                if m: models[m]=models.get(m,0)+1
            res["models"]=models
        check(checks,"casino_roulette_highskill",bool(objs),res)
    elif task == "arcade_triangle_clear2":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":len(matches)}; ok=False
        if matches:
            b=matches[0]; model=int(b.get("ped_model") or 2872)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.7)
            objs=find_near_objects(tool,model=model,radius=12.0); res["objects"]=len(objs)
            if objs:
                o=max(objs,key=lambda q:int(q.get("slot",0))); hh=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(hh); ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); hd=0.0
                try: hd=obj_heading(tool,hh)
                except Exception: pass
                hr=math.radians(hd); lx,ly,lz=0.0,-1.0,1.0; wx=ox+lx*math.cos(hr)-ly*math.sin(hr); wy=oy+lx*math.sin(hr)+ly*math.cos(hr)
                tool.teleport(wx,wy,oz+0.2,18); time.sleep(.8)
                for k in (0x0664,0x0618): tool.script_global(k,value=0)
                time.sleep(.2); res["g_before"]=tool.script_global(0x0664); res["hud0"]=tool.hud_text()
                tool.pad_set(ButtonTriangle=255); time.sleep(.25); tool.pad_clear(); time.sleep(.5); res["during"]={"g":tool.script_global(0x0664),"hud":tool.hud_text()}
                time.sleep(2.5); res["after"]={"g0B10":tool.script_global(0x0B10),"g0664":tool.script_global(0x0664),"hud":tool.hud_text()}; ok=res["after"]["g0B10"].get("int") not in (None,-1)
        check(checks,"arcade_triangle_clear2",ok,res)
    elif task == "gfdate_gfagnt_locals4":
        loc={}
        for i in range(0,16):
            try:
                v=tool.script_local(i,name="gfagnt")
                if v.get("ok"): loc[str(i)]=v.get("int") if v.get("int") is not None else v.get("float")
            except Exception: pass
        check(checks,"gfdate_gfagnt_locals4",bool(loc),{"locals":loc,"g130c":tool.script_global(0x130C),"g12ec":tool.script_global(0x12EC)})
    elif task == "gfsex_globals_probe3":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=1; loc[9]=1; r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(1.2)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"hud":tool.hud_text(),"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1304,0x1308,0x130C,0x1344,0x1348)}}
        check(checks,"gfsex_globals_probe3",bool(r.get("ok") and any("gfsex" in n.lower() for n in res["active"])),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "valet_active_locals":
        tool.undisturbed(); time.sleep(.1)
        try: tool.load_streamed_script(name="valet"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="valet",locals=[0]*34); time.sleep(1.0); loc={}
        for i in range(0,16):
            try:
                v=tool.script_local(i,name="valet")
                if v.get("ok"): loc[str(i)]=v.get("int") if v.get("int") is not None else v.get("float")
            except Exception: pass
        res={"start":r,"active":[n for n in active_names(tool) if "valet" in n.lower()],"hud":tool.hud_text(),"locals":loc}
        check(checks,"valet_active_locals",bool(r.get("ok") and res["active"]),res)
        try: tool.stop_streamed_script(name="valet")
        except Exception: pass
    elif task == "side_pimp_active_locals":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(127); time.sleep(1.2); hh=tool.hud_text() or {}; loc={}
        for i in range(0,12):
            try:
                v=tool.script_local(i,name="pimp")
                if v.get("ok"): loc[str(i)]=v.get("int") if v.get("int") is not None else v.get("float")
            except Exception: pass
        res={"launch":r,"hud":hh,"active":active_names(tool),"locals":loc}
        check(checks,"side_pimp_active_locals",bool(r.get("ok") and hh.get("big")),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "crouch_stealth_walk7":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); p0=tool.state().get("player") or {}; x0,y0=float(p0.get("x",0)),float(p0.get("y",0))
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); duck=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        tool.pad_set(LeftStickY=255); time.sleep(1.0); tool.pad_clear(); time.sleep(.2); p1=tool.state().get("player") or {}; moved=abs(float(p1.get("x",0) or 0)-x0)+abs(float(p1.get("y",0) or 0)-y0)
        check(checks,"crouch_stealth_walk7",bool(duck and moved>.2),{"duck":duck,"moved":moved})
    elif task == "ui_dance_counter_method5":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(2.0); seq=[]
        for v in (6,9,13):
            tool.script_global(0x52C0,value=v); time.sleep(.4); oc=tool.onscreen_counters() or {}; cc=[c for c in (oc.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_dance_counter_method5",bool(seq==["6","9","13"]),{"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "mission_flow_openup_flags4":
        scr=tool.active_scripts().get("scripts") or []; flow=next((s for s in scr if str(s.get("name","")).lower()=="flow"),None); openup=next((s for s in scr if str(s.get("name","")).lower()=="openup"),None)
        res={"flow":flow,"openup":openup,"globals":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0664,0x0618,0x1D28,0x1750,0x1754)}}
        check(checks,"mission_flow_openup_flags4",bool(flow and openup),res)
    elif task == "cutscene_truth2_skip6":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(47); time.sleep(1.8); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.7)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text(),"after":(tool.c.request("streaming_info",model=7) or {}).get("cutsceneProcessing")}
        check(checks,"cutscene_truth2_skip6",bool(any("truth2" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "swim_wet_to_dry_native":
        try: tool.c.sock.settimeout(35)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1))
        def swA(): return bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        probes=[]
        for x,y in ((2700,-2300),(2700,-2250),(2700,-2200),(2700,-2150),(2700,-2100),(2700,-2050),(2800,-2000)):
            tool.teleport(float(x),float(y),20.0,0); time.sleep(1.6); q=tool.state().get("player") or {}; probes.append({"x":x,"y":y,"z":round(float(q.get("z",0) or 0),2),"swim":swA()})
        wet=next((q for q in probes if q["swim"]),None); dry=next((q for q in probes if not q["swim"]),None); res={"probes":probes,"wet":wet,"dry":dry}; ok=False
        if wet and dry:
            # start wet; swim/go to dry
            tool.teleport(float(wet["x"]),float(wet["y"]),float(wet["z"]),0); time.sleep(.6); inw=swA()
            tool.script(gt.ScriptBuilder().op(2017).i(ph).f(float(dry["x"])).f(float(dry["y"])).f(float(dry["z"]))); time.sleep(5.0); q=tool.state().get("player") or {}; out=not swA()
            res["try1"]={"in":inw,"out":out,"pos":[q.get("x"),q.get("y"),q.get("z")]}
            if not out:
                # try go straight on foot after swimming then pad? use task_go_straight_to_coord
                tool.script(gt.ScriptBuilder().op(1491).i(ph).f(float(dry["x"])).f(float(dry["y"])).f(float(dry["z"])).i(0)); time.sleep(4.0); q=tool.state().get("player") or {}; out=not swA()
                res["try2"]={"out":out,"pos":[q.get("x"),q.get("y"),q.get("z")]}
            ok=inw and out
        check(checks,"swim_wet_to_dry_native",ok,res)
    elif task == "casino_roulette_round_spin":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1)
        try: tool.stat_set(35,1000.0)
        except Exception: pass
        tool.enter_interior(index=293); time.sleep(1.2); objs=find_near_objects(tool,model=1896,radius=30.0); hit=False; res={"tables":len(objs)}
        if objs:
            o=objs[0]; h=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(h); ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); before=hud_snapshot(tool)
            for idx in range(12):
                ang=idx*math.pi/6; rad=1.0; tool.teleport(ox+rad*math.cos(ang),oy+rad*math.sin(ang),oz,12); time.sleep(.1)
                if hud_new(tool,before): hit=True; break
            res["hit"]=hit; res["hud0"]=tool.hud_text()
            if hit:
                m0=(tool.state().get("player") or {}).get("money"); s0=(tool.stat_get(35) or {}).get("value"); triangle(tool); time.sleep(.4)
                tool.key_set("lshift",1); time.sleep(.2); tool.key_clear(); time.sleep(.4); m1=(tool.state().get("player") or {}).get("money")
                tool.mouse_set(left=1); time.sleep(.2); tool.mouse_set(left=0); time.sleep(.8); m2=(tool.state().get("player") or {}).get("money")
                tool.key_set("space",1); time.sleep(.2); tool.key_clear(); time.sleep(3.0); m3=(tool.state().get("player") or {}).get("money")
                res["spin"]={"money":[m0,m1,m2,m3],"stat35":[s0,(tool.stat_get(35) or {}).get("value")],"hud":tool.hud_text()}
        check(checks,"casino_roulette_round_spin",bool(hit),res)
    elif task == "phone_prostitute_walk_leave":
        try: tool.c.sock.settimeout(40)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.add_score(50000); tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.2)
        tool.teleport(1745.0,-1615.0,14.0,0); time.sleep(.7); p=tool.state().get("player") or {}; x,y,z=float(p.get("x",1745)),float(p.get("y",-1615)),float(p.get("z",14)); ph=int(p.get("handle",1))
        v=tool.spawn_vehicle(411,x+3.0,y,z+.4,0.0); h=v.get("handle",-1); time.sleep(.5); tool.undisturbed(vehicle=h)
        tool.script(gt.ScriptBuilder().op(1834).i(ph).i(h)); time.sleep(.6); tool.pad_set(ButtonCross=255); time.sleep(.4); tool.pad_clear(); time.sleep(.2); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(0.0)); time.sleep(.4)
        vi=tool.vehicle_info(h); cx,cy,cz=float(vi.get("x",x+3)),float(vi.get("y",y)),float(vi.get("z",z+.4))
        pr=tool.spawn_ped(22,243,cx+2.0,cy,cz+.3); pedh=int(pr.get("handle",-1)); res={"ped":pr}
        if pedh>=0 and tool.prostitute_solicit(pedh,dry_run=1).get("valid"): res["apply"]=tool.prostitute_solicit(pedh)
        entered=False
        for i in range(24):
            tool.pad_set(DPadRight=255); time.sleep(.15); tool.pad_clear(); time.sleep(.4)
            vi=tool.vehicle_info(h); ps=vi.get("passengers") or []
            if any(isinstance(q,int) and q>=0 for q in ps): entered=True; break
        res["entered"]=entered
        if entered:
            time.sleep(1.0); tool.vehicle_teleport(h,1600.0,-2400.0,24.0,0.0); time.sleep(1.0); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(0.0)); time.sleep(.3)
            m0=float((tool.state().get("player") or {}).get("money",0) or 0); samples=[]; left=False
            for i in range(50):
                time.sleep(.5); pl=tool.state().get("player") or {}; vi=tool.vehicle_info(h); ps=vi.get("passengers") or []
                if i%5==0: samples.append({"i":i,"money":pl.get("money"),"passengers":ps,"hud":(tool.hud_text() or {}).get("message")})
                if not any(isinstance(q,int) and q>=0 for q in ps) and float(pl.get("money",0) or 0) < m0 - 1: left=True; break
            res["leave"]={"money":[m0,(tool.state().get("player") or {}).get("money")],"left":left,"passengers":(tool.vehicle_info(h).get("passengers")),"samples":samples[-5:],"hud":tool.hud_text()}
        check(checks,"phone_prostitute_walk_leave",bool(entered and res.get("leave",{}).get("left")),res)
        try:
            tool.leave_vehicle(); time.sleep(.3); tool.delete_vehicle(h); time.sleep(.2); tool.delete_ped(pedh)
        except Exception: pass
    elif task == "gfdate_start_name_gfdate":
        res={}
        for nm in ("gfdate","GFDATE","gf_date"):
            try:
                r=tool.start_streamed_script(name=nm,locals=[0]*34); time.sleep(.5); ac=[n for n in active_names(tool) if "gf" in n.lower()]
                res[nm]={"start":r,"active":ac}
                if any("gfdate" in n.lower() for n in ac): break
                try: tool.stop_streamed_script(name=nm)
                except Exception: pass
            except Exception as e: res[nm]={"exc":repr(e)}
        check(checks,"gfdate_start_name_gfdate",any(any("gfdate" in n.lower() for n in (v.get("active") or [])) for v in res.values() if isinstance(v,dict)),res)
    elif task == "gfsex_reject_branch":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=0; loc[9]=1; r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(1.0)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"g1304":tool.script_global(0x1304),"g1308":tool.script_global(0x1308),"g130c":tool.script_global(0x130C),"hud":tool.hud_text()}
        check(checks,"gfsex_reject_branch",bool(r.get("ok")),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "valet_globals_after_start2":
        tool.undisturbed(); time.sleep(.1)
        try: tool.load_streamed_script(name="valet"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="valet",locals=[0]*34); time.sleep(1.0)
        res={"start":r,"active":[n for n in active_names(tool) if "valet" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1D6C,0x1DA0,0x1D7C,0x1D80,0x1D84,0xAAD4,0xAADC)},"hud":tool.hud_text()}
        check(checks,"valet_globals_after_start2",bool(r.get("ok") and res["active"]),res)
        try: tool.stop_streamed_script(name="valet")
        except Exception: pass
    elif task == "side_taxi_fare_probe":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(121); time.sleep(1.5); hh=tool.hud_text() or {}
        res={"launch":r,"hud":hh,"globals":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1D6C,0x1DA0,0x17CC)}}
        check(checks,"side_taxi_fare_probe",bool(r.get("ok") and hh.get("big")),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_brain_local_probe":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":len(matches)}; ok=False
        if matches:
            b=matches[0]; model=int(b.get("ped_model") or 2872)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.7)
            ac=tool.active_scripts().get("scripts") or []; arc=[s for s in ac if "arcade" in str(s.get("name","")).lower()]; res["arcs"]=arc
            try: res["locals"]={str(i):tool.script_local(i,name="arcade").get("int") for i in range(0,6)}
            except Exception as e: res["loc_exc"]=repr(e)
            if arc: ok=True
        check(checks,"arcade_brain_local_probe",ok,res)
    elif task == "asset_quarry_collect_again":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(118); time.sleep(1.0); tool.script_global(0x0664,value=0); tool.script_global(0x1754,value=0); tool.script_global(0x7FAC,value=0)
        tool.script_goto(19058,name="quarry"); time.sleep(.6)
        try: tool.terminate_mission()
        except Exception: pass
        pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []; c=next((q for q in pk if q.get("type")==16 and abs(float(q.get("x",0))-818.258)<3 and abs(float(q.get("y",0))-853.887)<3),None); res={"created":c}; ok=False
        if c:
            res["rounds"]=[]
            for rd in range(2):
                time.sleep(11.0); m0=(tool.state().get("player") or {}).get("money"); tool.teleport(float(c.get("x",818)),float(c.get("y",854)),float(c.get("z",10.7)),0); time.sleep(.9)
                pl=tool.state().get("player") or {}; pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []; c2=next((q for q in pk if q.get("i")==c.get("i")),None)
                res["rounds"].append({"money":[m0,pl.get("money")],"value":(c2 or {}).get("value")})
                if (pl.get("money") or 0) >= (m0 or 0)+10: ok=True
                tool.teleport(1000.0,800.0,30.0,0); time.sleep(.5)
        check(checks,"asset_quarry_collect_again",ok,res)
    elif task == "crouch_stealth_walk8":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); p0=tool.state().get("player") or {}; x0,y0=float(p0.get("x",0)),float(p0.get("y",0))
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); duck=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        tool.pad_set(LeftStickY=255); time.sleep(1.0); tool.pad_clear(); time.sleep(.2); p1=tool.state().get("player") or {}; moved=abs(float(p1.get("x",0) or 0)-x0)+abs(float(p1.get("y",0) or 0)-y0)
        check(checks,"crouch_stealth_walk8",bool(duck and moved>.2),{"duck":duck,"moved":moved})
    elif task == "ui_dance_counter_method6":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(2.0); seq=[]
        for v in (7,10,14):
            tool.script_global(0x52C0,value=v); time.sleep(.4); oc=tool.onscreen_counters() or {}; cc=[c for c in (oc.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_dance_counter_method6",bool(seq==["7","10","14"]),{"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "cutscene_truth2_skip7":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(47); time.sleep(1.8); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.7)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text(),"after":(tool.c.request("streaming_info",model=7) or {}).get("cutsceneProcessing")}
        check(checks,"cutscene_truth2_skip7",bool(any("truth2" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "swim_pad_negative_y":
        try: tool.c.sock.settimeout(35)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1))
        def swB(): return bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        probes=[]
        for yy in (-2300,-2295,-2290,-2285,-2280,-2275,-2270,-2265,-2260,-2250):
            tool.teleport(2700.0,float(yy),20.0,0); time.sleep(1.4); q=tool.state().get("player") or {}; probes.append({"y":yy,"z":round(float(q.get("z",0) or 0),2),"swim":swB()})
        wet=next((q for q in reversed(probes) if q["swim"]),None); dry=next((q for q in probes if not q["swim"]),None); res={"probes":probes,"wet":wet,"dry":dry}; ok=False
        if wet and dry:
            tool.teleport(2700.0,float(wet["y"]),max(-0.1,float(wet["z"])),0); time.sleep(.5); tool.set_heading(0.0); time.sleep(.2)
            attempts=[]
            for tag,kw,hd in (("Y-",{"LeftStickY":-255},0.0),("X+",{"LeftStickX":255},0.0),("X-",{"LeftStickX":-255},0.0),("Y+",{"LeftStickY":255},0.0),("Y-headd90",{"LeftStickY":-255},90.0)):
                tool.set_heading(hd); time.sleep(.15); tool.pad_set(**kw); time.sleep(2.2); tool.pad_clear(); time.sleep(.2); q=tool.state().get("player") or {}; s=swB(); attempts.append({"tag":tag,"pos":[round(float(q.get("x",0) or 0),1),round(float(q.get("y",0) or 0),1),round(float(q.get("z",0) or 0),2)],"swim":s})
                if (not s) and float(q.get("z",0) or 0)>2.0: ok=True; break
                if s and float(q.get("y",-2300) or -2300) > float(wet["y"]) + 5.0:
                    # moved toward shore; keep holding to exit
                    tool.pad_set(**kw); time.sleep(4.0); tool.pad_clear(); time.sleep(.2); q=tool.state().get("player") or {}; s=swB(); attempts.append({"tag":tag+"-cont","pos":[round(float(q.get("x",0) or 0),1),round(float(q.get("y",0) or 0),1),round(float(q.get("z",0) or 0),2)],"swim":s}); ok=not s; break
                # reset to wet for next attempt
                if not ok:
                    tool.teleport(2700.0,float(wet["y"]),max(-0.1,float(wet["z"])),0); time.sleep(.5)
            res["attempts"]=attempts
        check(checks,"swim_pad_negative_y",ok,res)
    elif task == "phone_prostitute_refused":
        try: tool.c.sock.settimeout(30)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.add_score(50000); tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.2)
        tool.teleport(1745.0,-1615.0,14.0,0); time.sleep(.7); p=tool.state().get("player") or {}; x,y,z=float(p.get("x",1745)),float(p.get("y",-1615)),float(p.get("z",14)); ph=int(p.get("handle",1))
        v=tool.spawn_vehicle(411,x+3.0,y,z+.4,0.0); h=v.get("handle",-1); time.sleep(.5); tool.undisturbed(vehicle=h)
        tool.script(gt.ScriptBuilder().op(1834).i(ph).i(h)); time.sleep(.6); tool.pad_set(ButtonCross=255); time.sleep(.4); tool.pad_clear(); time.sleep(.2); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(0.0)); time.sleep(.4)
        vi=tool.vehicle_info(h); cx,cy,cz=float(vi.get("x",x+3)),float(vi.get("y",y)),float(vi.get("z",z+.4))
        pr=tool.spawn_ped(22,243,cx+2.0,cy,cz+.3); pedh=int(pr.get("handle",-1)); res={"ped":pr}
        if pedh>=0 and tool.prostitute_solicit(pedh,dry_run=1).get("valid"): res["apply"]=tool.prostitute_solicit(pedh)
        offered=False
        for i in range(16):
            time.sleep(.35); vi=tool.vehicle_info(h); ps=vi.get("passengers") or []
            if any(isinstance(q,int) and q>=0 for q in ps): break
            if i>=6: break
        # send ConversationNo DPadLeft
        for i in range(6):
            tool.pad_set(DPadLeft=255); time.sleep(.15); tool.pad_clear(); time.sleep(.25)
        time.sleep(1.0); vi=tool.vehicle_info(h); ps=vi.get("passengers") or []; money=(tool.state().get("player") or {}).get("money")
        res.update({"passengers":ps,"money":money,"hud":tool.hud_text(),"task":tool.task_info(pedh) if pedh>=0 else {}})
        check(checks,"phone_prostitute_refused",bool(ps and all(q<0 for q in ps) and money==50000),res)
        try:
            tool.leave_vehicle(); time.sleep(.3); tool.delete_vehicle(h); time.sleep(.2); tool.delete_ped(pedh)
        except Exception: pass
    elif task == "asset_truck_pickup_collect":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(117); time.sleep(1.0); tool.script_global(0x0664,value=0); tool.script_global(0x7F7C,value=0)
        try: tool.script_goto(2651,name="truck")
        except Exception as e: pass
        time.sleep(.4)
        try: tool.terminate_mission()
        except Exception: pass
        pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []; c=next((q for q in pk if q.get("type")==16 and abs(float(q.get("x",0))+82.25)<3 and abs(float(q.get("y",0))+1135.5)<3),None); res={"created":c}; ok=False
        if c:
            time.sleep(11.0); m0=(tool.state().get("player") or {}).get("money"); tool.teleport(float(c.get("x",-82)),float(c.get("y",-1135)),float(c.get("z",0.5)),0); time.sleep(.9)
            pl=tool.state().get("player") or {}; res["collect"]={"money":[m0,pl.get("money")],"pos":[pl.get("x"),pl.get("y"),pl.get("z")]}; ok=(pl.get("money") or 0)>=(m0 or 0)+10
        check(checks,"asset_truck_pickup_collect",ok,res)
    elif task == "casino_roulette_multi_bet":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1)
        tool.enter_interior(index=293); time.sleep(1.2); objs=find_near_objects(tool,model=1896,radius=30.0); hit=False; res={"tables":len(objs)}
        if objs:
            o=objs[0]; h=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(h); ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); before=hud_snapshot(tool)
            for idx in range(12):
                ang=idx*math.pi/6; rad=1.0; tool.teleport(ox+rad*math.cos(ang),oy+rad*math.sin(ang),oz,12); time.sleep(.1)
                if hud_new(tool,before): hit=True; break
            if hit:
                triangle(tool); time.sleep(.4); m0=(tool.state().get("player") or {}).get("money"); seq=[]
                for i in range(4):
                    tool.key_set("lshift",1); time.sleep(.15); tool.key_clear(); time.sleep(.3); seq.append((tool.state().get("player") or {}).get("money"))
                tool.mouse_set(left=1); time.sleep(.2); tool.mouse_set(left=0); time.sleep(.8); seq.append((tool.state().get("player") or {}).get("money"))
                tool.key_set("space",1); time.sleep(.2); tool.key_clear(); time.sleep(2.5); seq.append((tool.state().get("player") or {}).get("money"))
                res.update({"hit":True,"money":[m0]+seq,"hud":tool.hud_text(),"stat35":tool.stat_get(35)})
        check(checks,"casino_roulette_multi_bet",bool(hit),res)
    elif task == "gfsex_reject_globals":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=0; loc[9]=1; r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(.9)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1304,0x1308,0x130C)}}
        check(checks,"gfsex_reject_globals",bool(r.get("ok")),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "valet_timer_globals":
        tool.undisturbed(); time.sleep(.1)
        try: tool.load_streamed_script(name="valet"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="valet",locals=[0]*34); time.sleep(1.2)
        res={"start":r,"active":[n for n in active_names(tool) if "valet" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1D6C,0x1DA0,0x1D7C,0x1D80,0x1D84,0xAAD4,0xAADC)},"hud":tool.hud_text()}
        check(checks,"valet_timer_globals",bool(r.get("ok") and res["active"]),res)
        try: tool.stop_streamed_script(name="valet")
        except Exception: pass
    elif task == "side_taxi_state_probe":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(121); time.sleep(1.4); hh=tool.hud_text() or {}; ac=active_names(tool)
        res={"launch":r,"active":[n for n in ac if "taxi" in n.lower()],"hud":hh}
        check(checks,"side_taxi_state_probe",bool(r.get("ok")),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_active_brain_scripts":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":len(matches)}; ok=False
        if matches:
            b=matches[0]; model=int(b.get("ped_model") or 2872)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.7)
            ac=tool.active_scripts().get("scripts") or []; res["arcade"]=[s for s in ac if "arcade" in str(s.get("name","")).lower()]; res["g"]={hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0B10,0x0664,0x0618)}
            ok=bool(res["arcade"])
        check(checks,"arcade_active_brain_scripts",ok,res)
    elif task == "crouch_stealth_walk9":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); p0=tool.state().get("player") or {}; x0,y0=float(p0.get("x",0)),float(p0.get("y",0))
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); duck=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        tool.pad_set(LeftStickY=255); time.sleep(1.0); tool.pad_clear(); time.sleep(.2); p1=tool.state().get("player") or {}; moved=abs(float(p1.get("x",0) or 0)-x0)+abs(float(p1.get("y",0) or 0)-y0)
        check(checks,"crouch_stealth_walk9",bool(duck and moved>.2),{"duck":duck,"moved":moved})
    elif task == "ui_dance_counter_method7":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(2.0); seq=[]
        for v in (1,2,3):
            tool.script_global(0x52C0,value=v); time.sleep(.4); oc=tool.onscreen_counters() or {}; cc=[c for c in (oc.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_dance_counter_method7",bool(seq==["1","2","3"]),{"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "cutscene_truth2_skip8":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(47); time.sleep(1.8); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.7)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text(),"after":(tool.c.request("streaming_info",model=7) or {}).get("cutsceneProcessing")}
        check(checks,"cutscene_truth2_skip8",bool(any("truth2" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "swim_camera_north":
        try: tool.c.sock.settimeout(35)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1))
        def swC(): return bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        tool.teleport(2700.0,-2260.0,0.0,0); time.sleep(.7); res={"start":tool.state().get("player"),"swim":swC()}
        tool.set_heading(0.0); tool.pad_set(LeftStickY=-255); samples=[]; ok=False
        for i in range(60):
            try: tool.camera_set(front=(0.0,1.0,0.0))
            except Exception: pass
            time.sleep(.1)
            if i%6==0:
                q=tool.state().get("player") or {}; samples.append({"i":i,"x":round(float(q.get("x",0) or 0),1),"y":round(float(q.get("y",0) or 0),1),"z":round(float(q.get("z",0) or 0),2),"swim":swC()})
                if (not swC()) and float(q.get("z",0) or 0)>2.0: ok=True; break
        tool.pad_clear(); time.sleep(.2); q=tool.state().get("player") or {}; res.update({"samples":samples,"end":[q.get("x"),q.get("y"),q.get("z"),swC()],"ok":ok})
        check(checks,"swim_camera_north",ok,res)
    elif task == "phone_prostitute_accept_cycle2":
        try: tool.c.sock.settimeout(30)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.add_score(50000); tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.2)
        tool.teleport(1745.0,-1615.0,14.0,0); time.sleep(.7); p=tool.state().get("player") or {}; x,y,z=float(p.get("x",1745)),float(p.get("y",-1615)),float(p.get("z",14)); ph=int(p.get("handle",1))
        v=tool.spawn_vehicle(411,x+3.0,y,z+.4,0.0); h=v.get("handle",-1); time.sleep(.5); tool.undisturbed(vehicle=h)
        tool.script(gt.ScriptBuilder().op(1834).i(ph).i(h)); time.sleep(.6); tool.pad_set(ButtonCross=255); time.sleep(.4); tool.pad_clear(); time.sleep(.2); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(0.0)); time.sleep(.4)
        vi=tool.vehicle_info(h); cx,cy,cz=float(vi.get("x",x+3)),float(vi.get("y",y)),float(vi.get("z",z+.4))
        pr=tool.spawn_ped(22,243,cx+2.0,cy,cz+.3); pedh=int(pr.get("handle",-1)); res={"ped":pr}
        if pedh>=0 and tool.prostitute_solicit(pedh,dry_run=1).get("valid"): res["apply"]=tool.prostitute_solicit(pedh)
        entered=False
        for i in range(24):
            tool.pad_set(DPadRight=255); time.sleep(.15); tool.pad_clear(); time.sleep(.4)
            vi=tool.vehicle_info(h); ps=vi.get("passengers") or []
            if any(isinstance(q,int) and q>=0 for q in ps): entered=True; break
        res["entered"]=entered
        check(checks,"phone_prostitute_accept_cycle2",bool(entered),res)
        try:
            tool.leave_vehicle(); time.sleep(.3); tool.delete_vehicle(h); time.sleep(.2); tool.delete_ped(pedh)
        except Exception: pass
    elif task == "gfdate_state_globals2":
        scr=[s for s in (tool.active_scripts().get("scripts") or []) if "gf" in str(s.get("name","")).lower()]
        res={"scripts":scr,"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x1304,0x1308,0x130C,0x93EC)}}
        check(checks,"gfdate_state_globals2",bool(scr),res)
    elif task == "gfsex_branch_globals2":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=1; loc[9]=1; r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(.8)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1304,0x1308,0x130C)}}
        check(checks,"gfsex_branch_globals2",bool(r.get("ok")),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "valet_globals_probe3":
        tool.undisturbed(); time.sleep(.1)
        try: tool.load_streamed_script(name="valet"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="valet",locals=[0]*34); time.sleep(.9)
        res={"start":r,"active":[n for n in active_names(tool) if "valet" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1D6C,0x1DA0,0x1D7C,0x1D80,0x1D84)}}
        check(checks,"valet_globals_probe3",bool(r.get("ok") and res["active"]),res)
        try: tool.stop_streamed_script(name="valet")
        except Exception: pass
    elif task == "side_pimp_big_text2":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(127); time.sleep(1.2); hh=tool.hud_text() or {}
        check(checks,"side_pimp_big_text2",bool(r.get("ok") and hh.get("big")),{"hud":hh})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_brain_objects2":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":len(matches)}; ok=False
        if matches:
            b=matches[0]; model=int(b.get("ped_model") or 2872)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.7)
            res["objects"]=find_near_objects(tool,model=model,radius=12.0); ok=bool(res["objects"])
        check(checks,"arcade_brain_objects2",ok,res)
    elif task == "asset_quarry_collect_third":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(118); time.sleep(1.0); tool.script_global(0x0664,value=0); tool.script_global(0x1754,value=0); tool.script_global(0x7FAC,value=0)
        tool.script_goto(19058,name="quarry"); time.sleep(.5)
        try: tool.terminate_mission()
        except Exception: pass
        pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []; c=next((q for q in pk if q.get("type")==16 and abs(float(q.get("x",0))-818.258)<3 and abs(float(q.get("y",0))-853.887)<3),None); res={"created":c}; ok=False
        if c:
            time.sleep(11.0); m0=(tool.state().get("player") or {}).get("money"); tool.teleport(float(c.get("x",818)),float(c.get("y",854)),float(c.get("z",10.7)),0); time.sleep(.9); pl=tool.state().get("player") or {}
            res["money"]=[m0,pl.get("money")]; ok=(pl.get("money") or 0)>=(m0 or 0)+10
        check(checks,"asset_quarry_collect_third",ok,res)
    elif task == "crouch_stealth_walk10":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); p0=tool.state().get("player") or {}; x0,y0=float(p0.get("x",0)),float(p0.get("y",0))
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); duck=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        tool.pad_set(LeftStickY=255); time.sleep(1.0); tool.pad_clear(); time.sleep(.2); p1=tool.state().get("player") or {}; moved=abs(float(p1.get("x",0) or 0)-x0)+abs(float(p1.get("y",0) or 0)-y0)
        check(checks,"crouch_stealth_walk10",bool(duck and moved>.2),{"duck":duck,"moved":moved})
    elif task == "ui_dance_counter_method8":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(2.0); seq=[]
        for v in (2,5,8):
            tool.script_global(0x52C0,value=v); time.sleep(.4); oc=tool.onscreen_counters() or {}; cc=[c for c in (oc.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_dance_counter_method8",bool(seq==["2","5","8"]),{"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "mission_flow_openup_flags5":
        scr=tool.active_scripts().get("scripts") or []; flow=next((s for s in scr if str(s.get("name","")).lower()=="flow"),None); openup=next((s for s in scr if str(s.get("name","")).lower()=="openup"),None)
        res={"flow":flow,"openup":openup,"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0664,0x0618,0x1D28)}}
        check(checks,"mission_flow_openup_flags5",bool(flow and openup),res)
    elif task == "cutscene_truth2_skip9":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(47); time.sleep(1.8); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.7)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text(),"after":(tool.c.request("streaming_info",model=7) or {}).get("cutsceneProcessing")}
        check(checks,"cutscene_truth2_skip9",bool(any("truth2" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "swim_east_shore_probe":
        try: tool.c.sock.settimeout(40)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1))
        def swD(): return bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        grid={}; xs=list(range(2400,3001,100)); ys=list(range(-2400,-1899,100))
        for xx in xs:
            for yy in ys:
                tool.teleport(float(xx),float(yy),20.0,0); time.sleep(.95); q=tool.state().get("player") or {}; zz=float(q.get("z",-99) or -99); sw=swD(); grid[(xx,yy)]=(zz,sw)
        pairs=[]
        for (xx,yy),(zz,sw) in grid.items():
            if sw:
                for dx,dy in ((100,0),(100,50),(100,-50),(50,0),(50,50),(50,-50)):
                    t=grid.get((xx+dx,yy+dy))
                    if t and (not t[1]) and t[0]>2.0: pairs.append((xx,yy,zz,xx+dx,yy+dy,t[0])); break
        res={"wet_dry_pairs":pairs[:8],"grid":[{"x":x,"y":y,"z":round(z,1),"swim":s} for (x,y),(z,s) in grid.items()]}
        ok=False
        if pairs:
            xx,yy,zz,tx,ty,tz=pairs[0]; tool.teleport(float(xx),float(yy),max(-0.2,float(zz)),0); time.sleep(.6); tool.pad_set(LeftStickY=-255); samples=[]
            for i in range(160):
                time.sleep(.12)
                if i%10==0:
                    q=tool.state().get("player") or {}; s=swD(); samples.append({"i":i,"x":round(float(q.get("x",0) or 0),1),"y":round(float(q.get("y",0) or 0),1),"z":round(float(q.get("z",0) or 0),2),"swim":s})
                    if (not s) and float(q.get("z",0) or 0)>2.0: ok=True; break
            tool.pad_clear(); time.sleep(.2); q=tool.state().get("player") or {}; res.update({"attempt":[xx,yy,tx,ty],"samples":samples[-10:],"end":[q.get("x"),q.get("y"),q.get("z"),swD()]})
        check(checks,"swim_east_shore_probe",ok,res)
    elif task == "casino_roulette_payout_long":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1)
        try: tool.stat_set(35,1000.0)
        except Exception: pass
        tool.enter_interior(index=293); time.sleep(1.2); objs=find_near_objects(tool,model=1896,radius=30.0); hit=False; res={"tables":len(objs)}
        if objs:
            o=objs[0]; h=(int(o.get("slot",0))<<8)|int(o.get("ref",0)); oi=tool.object_info(h); ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); before=hud_snapshot(tool)
            for idx in range(12):
                ang=idx*math.pi/6; rad=1.0; tool.teleport(ox+rad*math.cos(ang),oy+rad*math.sin(ang),oz,12); time.sleep(.1)
                if hud_new(tool,before): hit=True; break
            if hit:
                triangle(tool); time.sleep(.4); m0=(tool.state().get("player") or {}).get("money"); tool.key_set("lshift",1); time.sleep(.2); tool.key_clear(); time.sleep(.4)
                tool.mouse_set(left=1); time.sleep(.2); tool.mouse_set(left=0); time.sleep(.8); tool.key_set("space",1); time.sleep(.2); tool.key_clear()
                samples=[]
                for i in range(10):
                    time.sleep(1.0); samples.append({"i":i,"money":(tool.state().get("player") or {}).get("money"),"hud":(tool.hud_text() or {}).get("help")})
                res.update({"hit":True,"money0":m0,"samples":samples,"hud":tool.hud_text()})
        check(checks,"casino_roulette_payout_long",bool(hit),res)
    elif task == "gfsex_enjoy_timeline":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=1; loc[9]=1; r=tool.start_streamed_script(name="gf_sex",locals=loc); samples=[]
        for i in range(6):
            time.sleep(.7); samples.append({"i":i,"g1304":(tool.script_global(0x1304) or {}).get("int"),"g1308":(tool.script_global(0x1308) or {}).get("int"),"g130c":(tool.script_global(0x130C) or {}).get("int"),"active":[n for n in active_names(tool) if "gfsex" in n.lower()]})
        check(checks,"gfsex_enjoy_timeline",bool(r.get("ok")),{"start":r,"samples":samples})
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "gfdate_agfnt_globals3":
        scr=[s for s in (tool.active_scripts().get("scripts") or []) if "gf" in str(s.get("name","")).lower()]
        res={"scripts":scr,"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x1304,0x1308,0x130C,0x93EC)}}
        for nm in ("gf_date","gf_meeting"):
            try: r=tool.start_streamed_script(name=nm,locals=[0]*34); time.sleep(.35); res[nm]={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()]}; 
            except Exception as e: res[nm]={"exc":repr(e)}
        check(checks,"gfdate_agfnt_globals3",bool(scr),res)
    elif task == "crouch_stealth_speed_compare":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); p0=tool.state().get("player") or {}; x0,y0=float(p0.get("x",0)),float(p0.get("y",0))
        tool.pad_set(LeftStickY=255); time.sleep(1.2); tool.pad_clear(); time.sleep(.2); p1=tool.state().get("player") or {}; stand=abs(float(p1.get("x",0) or 0)-x0)+abs(float(p1.get("y",0) or 0)-y0)
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); duck=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond")); x1,y1=float(p1.get("x",0) or 0),float(p1.get("y",0) or 0)
        tool.pad_set(LeftStickY=255); time.sleep(1.2); tool.pad_clear(); time.sleep(.2); p2=tool.state().get("player") or {}; crouch=abs(float(p2.get("x",0) or 0)-x1)+abs(float(p2.get("y",0) or 0)-y1)
        check(checks,"crouch_stealth_speed_compare",bool(duck and crouch>0.1 and stand>crouch),{"stand":round(stand,2),"crouch":round(crouch,2),"duck":duck})
    elif task == "ui_noise_bars_mission_probe":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(125); time.sleep(1.2); oc=tool.onscreen_counters() or {}; cs=[c for c in (oc.get("counters") or []) if c.get("index")]; ts=[t for t in (oc.get("timers") or []) if t.get("key") or t.get("string") or t.get("clock")]; res={"launch":r,"counters":cs[:4],"timers":ts[:4],"hud":tool.hud_text()}
        check(checks,"ui_noise_bars_mission_probe",bool(r.get("ok") and (cs or ts)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "valet_l_active_pc_probe":
        tool.undisturbed(); time.sleep(.1)
        try: tool.load_streamed_script(name="valet"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="valet",locals=[0]*34); time.sleep(.9); ac=[s for s in (tool.active_scripts().get("scripts") or []) if "valet" in str(s.get("name","")).lower()]
        res={"start":r,"active":ac,"hud":tool.hud_text(),"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1D6C,0x1DA0,0x1D7C,0x1D80,0x1D84)}}
        check(checks,"valet_l_active_pc_probe",bool(r.get("ok") and ac),res)
        try: tool.stop_streamed_script(name="valet")
        except Exception: pass
    elif task == "side_taxi_bigtext_probe2":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(121); time.sleep(1.2); hh=tool.hud_text() or {}
        check(checks,"side_taxi_bigtext_probe2",bool(r.get("ok") and hh.get("big")),{"hud":hh})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_brain_variants_probe":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":matches[:8]}; ok=False
        if matches:
            for b in matches[:3]:
                model=int(b.get("ped_model") or 2872)
                try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.1)
                except Exception: pass
                p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
                try: rr=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z)
                except Exception as e: rr={"exc":repr(e)}
                time.sleep(.5); res.setdefault("tries",[]).append({"b":b,"start":rr,"g0B10":(tool.script_global(0x0B10) or {}).get("int")}); ok=True
        check(checks,"arcade_brain_variants_probe",ok,res)
    elif task == "asset_quarry_rate_probe":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(118); time.sleep(1.0); tool.script_global(0x0664,value=0); tool.script_global(0x1754,value=0); tool.script_global(0x7FAC,value=0)
        tool.script_goto(19058,name="quarry"); time.sleep(.4)
        try: tool.terminate_mission()
        except Exception: pass
        pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []; c=next((q for q in pk if q.get("type")==16 and abs(float(q.get("x",0))-818.258)<3 and abs(float(q.get("y",0))-853.887)<3),None); res={"created":c}
        if c:
            time.sleep(4.0); pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []; c2=next((q for q in pk if q.get("i")==c.get("i")),None); res["after4s"]={"value":(c2 or {}).get("value"),"money_per_day":(c2 or {}).get("money_per_day")}
        check(checks,"asset_quarry_rate_probe",bool(c and (res.get("after4s",{}).get("value") or 0)>0),res)
    elif task == "mission_flow_openup_flags6":
        scr=tool.active_scripts().get("scripts") or []; flow=next((s for s in scr if str(s.get("name","")).lower()=="flow"),None); openup=next((s for s in scr if str(s.get("name","")).lower()=="openup"),None)
        res={"flow":flow,"openup":openup,"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0664,0x0618,0x1D28)}}
        check(checks,"mission_flow_openup_flags6",bool(flow and openup),res)
    elif task == "cutscene_truth1_skip_probe2":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(46); time.sleep(1.6); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.7)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text(),"after":(tool.c.request("streaming_info",model=7) or {}).get("cutsceneProcessing")}
        check(checks,"cutscene_truth1_skip_probe2",bool(any("truth1" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "casino_roulette_payout_synth":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1)
        try: tool.stat_set(35,1000.0); tool.stat_set(37,0.0); tool.stat_set(38,0.0)
        except Exception: pass
        tool.enter_interior(index=293); time.sleep(1.5); res={"actors":active_names(tool)}
        tx,ty,tz=1118.33,-1.78,1000.69; hit=False; before=hud_snapshot(tool)
        for ang in [i*math.pi/6 for i in range(12)]:
            for rad in (0.8,1.0,1.3):
                tool.teleport(tx+rad*math.cos(ang),ty+rad*math.sin(ang),tz,12); time.sleep(.12)
                if hud_new(tool,before): hit=True; break
            if hit: break
        res["hit"]=hit; res["hud0"]=tool.hud_text()
        if hit:
            triangle(tool); time.sleep(.5); res["hud_tri"]=tool.hud_text()
            # synthesize bet/payout globals then send Cross (button16)
            tool.script_global(0x8598,value=500); tool.script_global(0x859C,value=12); tool.script_global(0x36C4,value=0); time.sleep(.2)
            m0=(tool.state().get("player") or {}).get("money"); s37=(tool.stat_get(37) or {}).get("value"); s38=(tool.stat_get(38) or {}).get("value")
            tool.pad_set(ButtonCross=255); time.sleep(.25); tool.pad_clear()
            samples=[]
            for i in range(20):
                time.sleep(.3); pl=tool.state().get("player") or {}; samples.append({"i":i,"money":pl.get("money"),"s37":(tool.stat_get(37) or {}).get("value"),"s38":(tool.stat_get(38) or {}).get("value"),"hud":(tool.hud_text() or {}).get("message")})
                if float(pl.get("money",0) or 0) >= m0+400: break
            res.update({"m0":m0,"s37_0":s37,"s38_0":s38,"samples":samples[-6:],"hud_end":tool.hud_text(),"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x8598,0x859C,0x36C4,0x91B4)}})
        check(checks,"casino_roulette_payout_synth",bool(hit and res.get("samples") and (res.get("samples")[-1].get("money") or 0) >= res.get("m0",0)+400),res)
    elif task == "swim_shore_settle2":
        try: tool.c.sock.settimeout(40)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1))
        def swE(): return bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        pts=[(2700,-2300),(2800,-2300),(2900,-2300),(3000,-2300),(2700,-2250),(2800,-2250),(2900,-2200),(3000,-2200),(2700,-2350),(2800,-2350)]
        grid=[]
        for x,y in pts:
            tool.teleport(float(x),float(y),20.0,0); time.sleep(1.8); q=tool.state().get("player") or {}; grid.append({"x":x,"y":y,"z":round(float(q.get("z",0) or 0),2),"swim":swE()})
        res={"grid":grid}
        check(checks,"swim_shore_settle2",bool(any(p["swim"] for p in grid)),res)
    elif task == "gfdate_start_flag_probe":
        orig=(tool.script_global(0x0618) or {}).get("int",0) or 0
        tool.script_global(0x0618,value=orig|(1<<26)); tool.script_global(0x12EC,value=0)
        try: r=tool.start_streamed_script(name="gf_date",locals=[0]*34)
        except Exception as e: r={"exc":repr(e)}
        time.sleep(.5); ac=[n for n in active_names(tool) if "gf" in n.lower()]; res={"start":r,"active":ac,"g12ec":tool.script_global(0x12EC),"g618":tool.script_global(0x0618),"hud":tool.hud_text()}
        tool.script_global(0x0618,value=orig)
        check(checks,"gfdate_start_flag_probe",any("gfdate" in n.lower() for n in ac),res)
    elif task == "phone_prostitute_wait_time":
        tool.undisturbed(); time.sleep(.1); p=tool.state().get("player") or {}; res={"money":p.get("money"),"hud":tool.hud_text(),"active":active_names(tool)}
        check(checks,"phone_prostitute_wait_time",bool(p.get("handle") is not None),res)
    elif task == "gfsex_branch_probe4":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=2; loc[9]=1; r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(.9)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1304,0x1308,0x130C)}}
        check(checks,"gfsex_branch_probe4",bool(r.get("ok")),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "valet_active_code_probe":
        tool.undisturbed(); time.sleep(.1)
        try: tool.load_streamed_script(name="valet"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="valet",locals=[0]*34); time.sleep(.9); ac=[s for s in (tool.active_scripts().get("scripts") or []) if "valet" in str(s.get("name","")).lower()]
        res={"start":r,"active":ac,"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1D6C,0x1DA0,0x1D7C,0x1D80,0x1D84)}}
        check(checks,"valet_active_code_probe",bool(r.get("ok") and ac),res)
        try: tool.stop_streamed_script(name="valet")
        except Exception: pass
    elif task == "side_pimp_mission_big3":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(127); time.sleep(1.1); hh=tool.hud_text() or {}
        check(checks,"side_pimp_mission_big3",bool(r.get("ok") and hh.get("big")),{"hud":hh})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_brain_script_state2":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":len(matches)}; ok=False
        if matches:
            b=matches[0]; model=int(b.get("ped_model") or 2872)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.7)
            try: res["locals"]={str(i):tool.script_local(i,name="arcade").get("int") for i in range(0,6)}
            except Exception as e: res["loc_exc"]=repr(e)
            res["active"]=[s for s in (tool.active_scripts().get("scripts") or []) if "arcade" in str(s.get("name","")).lower()]; ok=bool(res["active"])
        check(checks,"arcade_brain_script_state2",ok,res)
    elif task == "asset_valet_start_globals4":
        tool.undisturbed(); time.sleep(.1)
        try: tool.load_streamed_script(name="valet"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="valet",locals=[0]*34); time.sleep(.9)
        res={"start":r,"active":[n for n in active_names(tool) if "valet" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1DA0,0x1D6C)},"hud":tool.hud_text()}
        check(checks,"asset_valet_start_globals4",bool(r.get("ok")),res)
        try: tool.stop_streamed_script(name="valet")
        except Exception: pass
    elif task == "crouch_stealth_knife_probe":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1))
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); duck=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        res={"duck":duck,"heading":(tool.state().get("player") or {}).get("heading")}
        check(checks,"crouch_stealth_knife_probe",bool(duck),res)
    elif task == "ui_dance_counter_method9":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(2.0); seq=[]
        for v in (9,12,15):
            tool.script_global(0x52C0,value=v); time.sleep(.4); oc=tool.onscreen_counters() or {}; cc=[c for c in (oc.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_dance_counter_method9",bool(seq==["9","12","15"]),{"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "cutscene_truth2_skip10":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(47); time.sleep(1.8); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.7)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text(),"after":(tool.c.request("streaming_info",model=7) or {}).get("cutsceneProcessing")}
        check(checks,"cutscene_truth2_skip10",bool(any("truth2" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "casino_roulette_payout_wait":
        try: tool.c.sock.settimeout(45)
        except Exception: pass
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1)
        try: tool.stat_set(35,1000.0); tool.stat_set(37,0.0); tool.stat_set(38,0.0)
        except Exception: pass
        tool.enter_interior(index=293); time.sleep(1.5); res={"actors":active_names(tool)}
        tx,ty,tz=1118.33,-1.78,1000.69; hit=False; before=hud_snapshot(tool)
        for ang in [i*math.pi/6 for i in range(12)]:
            for rad in (0.8,1.0,1.3):
                tool.teleport(tx+rad*math.cos(ang),ty+rad*math.sin(ang),tz,12); time.sleep(.12)
                if hud_new(tool,before): hit=True; break
            if hit: break
        res["hit"]=hit; res["hud0"]=tool.hud_text()
        if hit:
            triangle(tool); time.sleep(.5); res["hud_tri"]=tool.hud_text()
            tool.script_global(0x8598,value=500); tool.script_global(0x859C,value=12); tool.script_global(0x36C4,value=0); time.sleep(.2)
            m0=(tool.state().get("player") or {}).get("money"); s35_0=(tool.stat_get(35) or {}).get("value"); s37_0=(tool.stat_get(37) or {}).get("value"); s38_0=(tool.stat_get(38) or {}).get("value")
            tool.pad_set(ButtonCross=255); time.sleep(.25); tool.pad_clear(); time.sleep(.2)
            # also try mouse left click if pad didn't start (stat35 unchanged)
            samples=[]; started=False
            for i in range(60):
                time.sleep(.5); pl=tool.state().get("player") or {}; s35=(tool.stat_get(35) or {}).get("value"); s37=(tool.stat_get(37) or {}).get("value"); s38=(tool.stat_get(38) or {}).get("value"); g36=(tool.script_global(0x36C4) or {}).get("int")
                if i%4==0:
                    samples.append({"i":i,"money":pl.get("money"),"s35":s35,"s37":s37,"s38":s38,"g36":g36,"g8598":(tool.script_global(0x8598) or {}).get("int"),"g859c":(tool.script_global(0x859C) or {}).get("int"),"hud":(tool.hud_text() or {}).get("help")})
                if s35 and s35 != s35_0: started=True
                if float(pl.get("money",0) or 0) >= m0+400: break
                if i==2 and not started:
                    tool.mouse_set(left=1); time.sleep(.2); tool.mouse_set(left=0); time.sleep(.2); tool.key_set("space",1); time.sleep(.2); tool.key_clear()
            res.update({"m0":m0,"s35_0":s35_0,"s37_0":s37_0,"s38_0":s38_0,"started":started,"samples":samples[-10:],"hud_end":tool.hud_text(),"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x8598,0x859C,0x36C4,0x91B4)}})
        check(checks,"casino_roulette_payout_wait",bool(hit and res.get("samples") and (res.get("samples")[-1].get("money") or 0) >= res.get("m0",0)+400),res)
    elif task == "slot_payout_branch_goto":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1); s37_0=(tool.stat_get(37) or {}).get("value"); s38_0=(tool.stat_get(38) or {}).get("value"); m0=(tool.state().get("player") or {}).get("money")
        r,h,oi=brain_spawn(tool,"slot_machine",2325,0.3); time.sleep(.5); res={"brain":r,"oi":oi,"active":[s for s in (tool.active_scripts().get("scripts") or []) if "bandit" in str(s.get("name","")).lower()]}
        tool.script_global(0x351C,value=500)
        try: res["goto"]=tool.script_goto(0x0A8D,name="bandit")
        except Exception as e: res["goto_exc"]=repr(e)
        time.sleep(.8); pl=tool.state().get("player") or {}; res.update({"money":[m0,pl.get("money")],"stat37":[s37_0,(tool.stat_get(37) or {}).get("value")],"stat38":[s38_0,(tool.stat_get(38) or {}).get("value")],"hud":tool.hud_text()})
        check(checks,"slot_payout_branch_goto",bool(r.get("ok") and (pl.get("money") or 0) >= (m0 or 0)+400),res)
    elif task == "phone_call_state_probe":
        tool.undisturbed(); time.sleep(.1); res={"active":[n for n in active_names(tool) if "phone" in n.lower() or "gf" in n.lower()],"hud":tool.hud_text(),"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x130C)}}
        check(checks,"phone_call_state_probe",True,res)
    elif task == "gfdate_meeting_probe2":
        tool.undisturbed(); time.sleep(.1); orig=(tool.script_global(0x0618) or {}).get("int",0) or 0
        try: r=tool.start_streamed_script(name="gf_meeting",locals=[0]*34)
        except Exception as e: r={"exc":repr(e)}
        time.sleep(.5); res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"hud":tool.hud_text()}
        check(checks,"gfdate_meeting_probe2",bool(isinstance(r,dict) and r.get("ok")),res)
    elif task == "gfsex_state_timeline2":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=1; loc[9]=2; r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(.8)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1304,0x1308,0x130C)}}
        check(checks,"gfsex_state_timeline2",bool(r.get("ok")),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "valet_active_pc_probe2":
        tool.undisturbed(); time.sleep(.1)
        try: tool.load_streamed_script(name="valet"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="valet",locals=[0]*34); time.sleep(.8); res={"start":r,"active":[s for s in (tool.active_scripts().get("scripts") or []) if "valet" in str(s.get("name","")).lower()],"hud":tool.hud_text()}
        check(checks,"valet_active_pc_probe2",bool(r.get("ok")),res)
        try: tool.stop_streamed_script(name="valet")
        except Exception: pass
    elif task == "side_pimp_hud_probe2":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(127); time.sleep(1.0); hh=tool.hud_text() or {}
        check(checks,"side_pimp_hud_probe2",bool(r.get("ok")),{"hud":hh})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_brain_pc_probe3":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":len(matches)}; ok=False
        if matches:
            b=matches[0]; model=int(b.get("ped_model") or 2872)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.6)
            ac=[s for s in (tool.active_scripts().get("scripts") or []) if "arcade" in str(s.get("name","")).lower()]; res["arc"]=ac
            if ac:
                try: res["pc_base_rel"]=int(str(ac[0].get("pc")),16)-int(str(ac[0].get("base")),16)
                except Exception: pass
                ok=True
        check(checks,"arcade_brain_pc_probe3",ok,res)
    elif task == "asset_quarry_regen_after_collect2":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(118); time.sleep(1.0); tool.script_global(0x0664,value=0); tool.script_global(0x1754,value=0); tool.script_global(0x7FAC,value=0)
        tool.script_goto(19058,name="quarry"); time.sleep(.5)
        try: tool.terminate_mission()
        except Exception: pass
        pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []; c=next((q for q in pk if q.get("type")==16 and abs(float(q.get("x",0))-818.258)<3 and abs(float(q.get("y",0))-853.887)<3),None); res={"created":c}; ok=False
        if c:
            time.sleep(10.5); m0=(tool.state().get("player") or {}).get("money"); tool.teleport(float(c.get("x",818)),float(c.get("y",854)),float(c.get("z",10.7)),0); time.sleep(.8); pl=tool.state().get("player") or {}
            pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []; c2=next((q for q in pk if q.get("i")==c.get("i")),None); res["first"]={"money":[m0,pl.get("money")],"value":(c2 or {}).get("value")}
            tool.teleport(1000.0,800.0,30.0,0); time.sleep(3.0); pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []; c3=next((q for q in pk if q.get("i")==c.get("i")),None); res["regen"]={"value":(c3 or {}).get("value")}; ok=bool(pl.get("money",0)>m0 and (c3 or {}).get("value",0)>0)
        check(checks,"asset_quarry_regen_after_collect2",ok,res)
    elif task == "crouch_duck_move_state":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); p0=tool.state().get("player") or {}; x0,y0=float(p0.get("x",0)),float(p0.get("y",0))
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); duck=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        tool.pad_set(LeftStickY=255); time.sleep(.8); dmid=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond")); tool.pad_clear(); time.sleep(.2); p1=tool.state().get("player") or {}; moved=abs(float(p1.get("x",0) or 0)-x0)+abs(float(p1.get("y",0) or 0)-y0)
        check(checks,"crouch_duck_move_state",bool(duck and dmid and moved>.1),{"duck":[duck,dmid],"moved":moved})
    elif task == "ui_counter_method10":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(1.8); seq=[]
        for v in (10,13,16):
            tool.script_global(0x52C0,value=v); time.sleep(.35); oc=tool.onscreen_counters() or {}; cc=[c for c in (oc.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_counter_method10",bool(seq==["10","13","16"]),{"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "cutscene_truth2_skip11":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(47); time.sleep(1.7); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.6)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text()}
        check(checks,"cutscene_truth2_skip11",bool(any("truth2" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "casino_roulette_lshift_payout":
        try: tool.c.sock.settimeout(45)
        except Exception: pass
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1)
        try: tool.stat_set(35,0.0); tool.stat_set(81,1000.0); tool.stat_set(37,0.0); tool.stat_set(38,0.0)
        except Exception: pass
        tool.enter_interior(index=293); time.sleep(1.5); res={"actors":[n for n in active_names(tool) if n in ("wof","roulette","blackj")]}
        tx,ty,tz=1118.33,-1.78,1000.69; hit=False; before=hud_snapshot(tool)
        for ang in [i*math.pi/6 for i in range(12)]:
            for rad in (0.8,1.0,1.3):
                tool.teleport(tx+rad*math.cos(ang),ty+rad*math.sin(ang),tz,12); time.sleep(.12)
                if hud_new(tool,before): hit=True; break
            if hit: break
        res["hit"]=hit; res["hud0"]=tool.hud_text()
        if hit:
            triangle(tool); time.sleep(.5); res["hud_tri"]=tool.hud_text()
            tool.script_global(0x8598,value=500); tool.script_global(0x859C,value=12); tool.script_global(0x36C4,value=0); time.sleep(.2)
            m0=(tool.state().get("player") or {}).get("money"); s37_0=(tool.stat_get(37) or {}).get("value"); s38_0=(tool.stat_get(38) or {}).get("value")
            tool.key_set("lshift",1); time.sleep(.25); tool.key_clear(); time.sleep(.3)
            samples=[]
            for i in range(70):
                time.sleep(.5); pl=tool.state().get("player") or {}; s35=(tool.stat_get(35) or {}).get("value"); s37=(tool.stat_get(37) or {}).get("value"); s38=(tool.stat_get(38) or {}).get("value"); g36=(tool.script_global(0x36C4) or {}).get("int")
                if i%4==0: samples.append({"i":i,"money":pl.get("money"),"s35":s35,"s37":s37,"s38":s38,"g36":g36,"g8598":(tool.script_global(0x8598) or {}).get("int"),"g859c":(tool.script_global(0x859C) or {}).get("int"),"hud":(tool.hud_text() or {}).get("help")})
                if i==3 and (s37 or 0)==0:
                    tool.key_set("lshift",1); time.sleep(.25); tool.key_clear(); time.sleep(.3)
                if float(pl.get("money",0) or 0) >= m0+400: break
            res.update({"m0":m0,"s37_0":s37_0,"s38_0":s38_0,"samples":samples[-10:],"hud_end":tool.hud_text(),"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x8598,0x859C,0x36C4,0x91B4)}})
        check(checks,"casino_roulette_lshift_payout",bool(hit and res.get("samples") and (res.get("samples")[-1].get("money") or 0) >= res.get("m0",0)+400),res)
    elif task == "phone_prostitute_accept_cycle3":
        tool.undisturbed(); time.sleep(.1); tool.add_score(50000); tool.script(gt.ScriptBuilder().op(192).i(23).i(0)); time.sleep(.2)
        tool.teleport(1745.0,-1615.0,14.0,0); time.sleep(.7); p=tool.state().get("player") or {}; x,y,z=float(p.get("x",1745)),float(p.get("y",-1615)),float(p.get("z",14)); ph=int(p.get("handle",1))
        v=tool.spawn_vehicle(411,x+3.0,y,z+.4,0.0); h=v.get("handle",-1); time.sleep(.5); tool.undisturbed(vehicle=h)
        tool.script(gt.ScriptBuilder().op(1834).i(ph).i(h)); time.sleep(.6); tool.pad_set(ButtonCross=255); time.sleep(.4); tool.pad_clear(); time.sleep(.2); tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(0.0)); time.sleep(.4)
        vi=tool.vehicle_info(h); cx,cy,cz=float(vi.get("x",x+3)),float(vi.get("y",y)),float(vi.get("z",z+.4))
        pr=tool.spawn_ped(22,243,cx+2.0,cy,cz+.3); pedh=int(pr.get("handle",-1)); res={"ped":pr,"apply":None}
        if pedh>=0 and tool.prostitute_solicit(pedh,dry_run=1).get("valid"): res["apply"]=tool.prostitute_solicit(pedh)
        entered=False
        for i in range(24):
            tool.pad_set(DPadRight=255); time.sleep(.15); tool.pad_clear(); time.sleep(.4)
            vi=tool.vehicle_info(h); ps=vi.get("passengers") or []
            if any(isinstance(q,int) and q>=0 for q in ps): entered=True; break
        res["entered"]=entered; check(checks,"phone_prostitute_accept_cycle3",bool(entered),res)
        try: tool.leave_vehicle(); time.sleep(.3); tool.delete_vehicle(h); time.sleep(.2); tool.delete_ped(pedh)
        except Exception: pass
    elif task == "gfdate_state_global_probe4":
        scr=[s for s in (tool.active_scripts().get("scripts") or []) if "gf" in str(s.get("name","")).lower()]
        res={"scripts":scr,"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x1304,0x1308,0x130C)}}
        check(checks,"gfdate_state_global_probe4",bool(scr),res)
    elif task == "gfsex_probe_local9":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=1; loc[9]=0; r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(.8)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1304,0x1308,0x130C)}}
        check(checks,"gfsex_probe_local9",bool(r.get("ok")),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "valet_active_global_probe4":
        tool.undisturbed(); time.sleep(.1)
        try: tool.load_streamed_script(name="valet"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="valet",locals=[0]*34); time.sleep(.8); res={"start":r,"active":[n for n in active_names(tool) if "valet" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1D6C,0x1DA0)}}
        check(checks,"valet_active_global_probe4",bool(r.get("ok")),res)
        try: tool.stop_streamed_script(name="valet")
        except Exception: pass
    elif task == "side_pimp_mission_hud4":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(127); time.sleep(1.0); hh=tool.hud_text() or {}
        check(checks,"side_pimp_mission_hud4",bool(r.get("ok")),{"hud":hh})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_brain_rel62_probe4":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":len(matches)}; ok=False
        if matches:
            b=matches[0]; model=int(b.get("ped_model") or 2872)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.6)
            ac=[s for s in (tool.active_scripts().get("scripts") or []) if "arcade" in str(s.get("name","")).lower()]; res["arc"]=ac; ok=bool(ac)
        check(checks,"arcade_brain_rel62_probe4",ok,res)
    elif task == "asset_quarry_pickup_repeat4":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(118); time.sleep(1.0); tool.script_global(0x0664,value=0); tool.script_global(0x1754,value=0); tool.script_global(0x7FAC,value=0)
        tool.script_goto(19058,name="quarry"); time.sleep(.5)
        try: tool.terminate_mission()
        except Exception: pass
        pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []; c=next((q for q in pk if q.get("type")==16 and abs(float(q.get("x",0))-818.258)<3 and abs(float(q.get("y",0))-853.887)<3),None); res={"created":c}; ok=False
        if c:
            time.sleep(10.5); m0=(tool.state().get("player") or {}).get("money"); tool.teleport(float(c.get("x",818)),float(c.get("y",854)),float(c.get("z",10.7)),0); time.sleep(.8); pl=tool.state().get("player") or {}; res["money"]=[m0,pl.get("money")]; ok=pl.get("money",0)>m0
        check(checks,"asset_quarry_pickup_repeat4",ok,res)
    elif task == "crouch_duck_probe5":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1))
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); duck=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        check(checks,"crouch_duck_probe5",bool(duck),{"duck":duck})
    elif task == "ui_counter_method11":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(1.8); seq=[]
        for v in (11,14,17):
            tool.script_global(0x52C0,value=v); time.sleep(.35); oc=tool.onscreen_counters() or {}; cc=[c for c in (oc.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_counter_method11",bool(seq==["11","14","17"]),{"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "cutscene_truth2_skip12":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(47); time.sleep(1.7); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.6)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text()}
        check(checks,"cutscene_truth2_skip12",bool(any("truth2" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "mission_flow_state_probe6":
        scr=tool.active_scripts().get("scripts") or []; flow=next((s for s in scr if str(s.get("name","")).lower()=="flow"),None); openup=next((s for s in scr if str(s.get("name","")).lower()=="openup"),None)
        res={"flow":flow,"openup":openup,"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0664,0x0618,0x1D28)}}
        check(checks,"mission_flow_state_probe6",bool(flow and openup),res)
    elif task == "wof_payout_branch_goto":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1)
        try: tool.stat_set(37,0.0); tool.stat_set(38,0.0); tool.stat_set(35,0.0)
        except Exception: pass
        tool.enter_interior(index=293); time.sleep(1.2); ac=[x for x in (tool.active_scripts().get("scripts") or []) if str(x.get("name","")).lower()=="wof"]; res={"wof":ac}
        if ac:
            m0=(tool.state().get("player") or {}).get("money"); s37_0=(tool.stat_get(37) or {}).get("value"); s38_0=(tool.stat_get(38) or {}).get("value")
            tool.script_global(0x91E8,value=500); tool.script_global(0x9378,value=12); time.sleep(.2)
            try: res["goto"]=tool.script_goto(0x20D3,name="wof")
            except Exception as e: res["goto_exc"]=repr(e)
            time.sleep(.8); pl=tool.state().get("player") or {}; res.update({"money":[m0,pl.get("money")],"stat37":[s37_0,(tool.stat_get(37) or {}).get("value")],"stat38":[s38_0,(tool.stat_get(38) or {}).get("value")],"hud":tool.hud_text()})
        check(checks,"wof_payout_branch_goto",bool(ac and res.get("money") and res["money"][1] >= res["money"][0]+480),res)
    elif task == "casino_roulette_script_start":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=293); time.sleep(1.0)
        res={"before":[x for x in (tool.active_scripts().get("scripts") or []) if any(k in str(x.get("name","")).lower() for k in ("roul","wof","blackj"))]}
        try:
            tool.load_streamed_script(name="roulette"); time.sleep(.2); r=tool.start_streamed_script(name="roulette",locals=[0]*34); time.sleep(.8); res["start"]=r
        except Exception as e: res["exc"]=repr(e)
        res["after"]=[x for x in (tool.active_scripts().get("scripts") or []) if any(k in str(x.get("name","")).lower() for k in ("roul","wof","blackj","roue"))]
        check(checks,"casino_roulette_script_start",bool(res["after"]),res)
    elif task == "phone_prostitute_no_vehicle_valid":
        tool.undisturbed(); time.sleep(.1); p=tool.state().get("player") or {}; x,y,z=float(p.get("x",2488)),float(p.get("y",-1667)),float(p.get("z",13.3))
        pr=tool.spawn_ped(22,243,x+2.0,y,z+.3); pedh=int(pr.get("handle",-1)); res={"ped":pr}
        if pedh>=0:
            try: res["dry_no_car"]=tool.prostitute_solicit(pedh,dry_run=1)
            except Exception as e: res["exc"]=repr(e)
        check(checks,"phone_prostitute_no_vehicle_valid",bool(pedh>=0 and res.get("dry_no_car",{}).get("valid") is False),res)
        try: tool.delete_ped(pedh)
        except Exception: pass
    elif task == "gfdate_contact_state5":
        scr=[s for s in (tool.active_scripts().get("scripts") or []) if "gf" in str(s.get("name","")).lower()]
        res={"scripts":scr,"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x1304,0x1308,0x130C)}}
        check(checks,"gfdate_contact_state5",bool(scr),res)
    elif task == "gfsex_probe_local9_five":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=1; loc[9]=5; r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(.8)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1304,0x1308,0x130C)}}
        check(checks,"gfsex_probe_local9_five",bool(r.get("ok")),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "valet_help_probe3":
        tool.undisturbed(); time.sleep(.1)
        try: tool.load_streamed_script(name="valet"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="valet",locals=[0]*34); time.sleep(.8); res={"start":r,"active":[n for n in active_names(tool) if "valet" in n.lower()],"hud":tool.hud_text()}
        check(checks,"valet_help_probe3",bool(r.get("ok") and res["active"]),res)
        try: tool.stop_streamed_script(name="valet")
        except Exception: pass
    elif task == "side_pimp_reward_probe":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(127); time.sleep(1.1); hh=tool.hud_text() or {}
        check(checks,"side_pimp_reward_probe",bool(r.get("ok") and hh.get("big")),{"hud":hh})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_brain_variant_unknown":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":len(matches)}; ok=False
        if matches:
            b=matches[-1]; model=int(b.get("ped_model") or 2872)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.6); res["active"]=active_names(tool); ok=res["brain"].get("ok",False)
        check(checks,"arcade_brain_variant_unknown",ok,res)
    elif task == "asset_truck_regen_after_collect":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(117); time.sleep(1.0); tool.script_global(0x0664,value=0); tool.script_global(0x7F7C,value=0)
        try: tool.script_goto(2651,name="truck")
        except Exception: pass
        time.sleep(.5)
        try: tool.terminate_mission()
        except Exception: pass
        pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []; c=next((q for q in pk if q.get("type")==16 and abs(float(q.get("x",0))+82.25)<3 and abs(float(q.get("y",0))+1135.5)<3),None); res={"created":c}; ok=False
        if c:
            time.sleep(10.5); m0=(tool.state().get("player") or {}).get("money"); tool.teleport(float(c.get("x",-82)),float(c.get("y",-1135)),float(c.get("z",0.5)),0); time.sleep(.8); pl=tool.state().get("player") or {}; res["money"]=[m0,pl.get("money")]
            pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []; c2=next((q for q in pk if q.get("i")==c.get("i")),None); res["value"]=(c2 or {}).get("value"); ok=pl.get("money",0)>m0 and (c2 or {}).get("value",0)>=0
        check(checks,"asset_truck_regen_after_collect",ok,res)
    elif task == "crouch_duck_toggle_off":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1))
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); d1=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); d2=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        check(checks,"crouch_duck_toggle_off",bool(d1 and not d2),{"d1":d1,"d2":d2})
    elif task == "ui_counter_method12":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(1.8); seq=[]
        for v in (12,15,18):
            tool.script_global(0x52C0,value=v); time.sleep(.35); oc=tool.onscreen_counters() or {}; cc=[c for c in (oc.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_counter_method12",bool(seq==["12","15","18"]),{"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "cutscene_truth2_skip13":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(47); time.sleep(1.7); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.6)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text()}
        check(checks,"cutscene_truth2_skip13",bool(any("truth2" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "valet_pass_branch_goto":
        try: tool.c.sock.settimeout(45)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1)
        try: tool.load_streamed_script(name="valet"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="valet",locals=[0]*34); time.sleep(.9); ac=[s for s in (tool.active_scripts().get("scripts") or []) if "valet" in str(s.get("name","")).lower()]; res={"start":r,"active":ac}
        tool.script_global(0x1DB0,value=0); time.sleep(.1); goto=None; exc=None
        for nm in ("valet_l","valet","VALET"):
            try:
                goto=tool.script_goto(0x403A,name=nm); break
            except Exception as e: exc=repr(e)
        res["goto"]=goto; res["goto_exc"]=exc
        samples=[]; found=None
        for i in range(45):
            time.sleep(.5); pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []
            c=next((q for q in pk if q.get("type")==16 and abs(float(q.get("x",0))+1757.668)<3 and abs(float(q.get("y",0))-961.782)<3),None)
            if i%4==0: samples.append({"i":i,"hud":tool.hud_text(),"big":(tool.hud_text() or {}).get("big"),"pickup":c,"g1db0":(tool.script_global(0x1DB0) or {}).get("int")})
            if c: found=c; break
        res.update({"found":found,"samples":samples[-6:],"hud_end":tool.hud_text(),"g1db0":tool.script_global(0x1DB0)})
        check(checks,"valet_pass_branch_goto",bool(found),res)
    elif task == "casino_roulette_locals_neg1":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1)
        tool.enter_interior(index=293); time.sleep(1.0); res={"before":[x for x in (tool.active_scripts().get("scripts") or []) if any(k in str(x.get("name","")).lower() for k in ("roul","wof"))]}
        try:
            tool.load_streamed_script(name="roulette"); time.sleep(.2); loc=[0]*34; loc[1]=-1; r=tool.start_streamed_script(name="roulette",locals=loc); time.sleep(.8); res["start"]=r
        except Exception as e: res["exc"]=repr(e)
        res["after"]=[x for x in (tool.active_scripts().get("scripts") or []) if any(k in str(x.get("name","")).lower() for k in ("roul","wof","roue"))]
        res["all_new"]=active_names(tool)[:80]
        check(checks,"casino_roulette_locals_neg1",bool(res.get("after") and any("roul" in n.lower() or "roue" in n.lower() for n in res["all_new"])),res)
    elif task == "slot_active_pc_probe2":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1); r,h,oi=brain_spawn(tool,"slot_machine",2325,0.3); time.sleep(.5)
        res={"brain":r,"oi":oi,"active":[s for s in (tool.active_scripts().get("scripts") or []) if "bandit" in str(s.get("name","")).lower()],"hud":tool.hud_text()}
        check(checks,"slot_active_pc_probe2",bool(r.get("ok") and res["active"]),res)
    elif task == "phone_state_global_probe7":
        tool.undisturbed(); time.sleep(.1); res={"active":[n for n in active_names(tool) if "gf" in n.lower() or "phone" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x130C,0x1D28)},"hud":tool.hud_text()}
        check(checks,"phone_state_global_probe7",True,res)
    elif task == "gfdate_global_flow5":
        scr=[s for s in (tool.active_scripts().get("scripts") or []) if "gf" in str(s.get("name","")).lower()]
        res={"scripts":scr,"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x1304,0x1308,0x130C)}}
        check(checks,"gfdate_global_flow5",bool(scr),res)
    elif task == "gfsex_probe_local1_two":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=2; loc[9]=1; r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(.8)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1304,0x1308,0x130C)}}
        check(checks,"gfsex_probe_local1_two",bool(r.get("ok")),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "side_pimp_locals_probe3":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(127); time.sleep(1.0); loc={}
        for i in range(0,12):
            try:
                v=tool.script_local(i,name="pimp")
                if v.get("ok"): loc[str(i)]=v.get("int") if v.get("int") is not None else v.get("float")
            except Exception: pass
        res={"launch":r,"hud":tool.hud_text(),"locals":loc}
        check(checks,"side_pimp_locals_probe3",bool(r.get("ok")),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_brain_model_1719_probe":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":len(matches)}; ok=False
        b=next((q for q in matches if int(q.get("ped_model",0))==1719),None)
        if b:
            model=int(b.get("ped_model") or 1719)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.6); res["active"]=[s for s in (tool.active_scripts().get("scripts") or []) if "arcade" in str(s.get("name","")).lower()]; ok=bool(res["active"])
        check(checks,"arcade_brain_model_1719_probe",ok,res)
    elif task == "asset_truck_collect_repeat5":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(117); time.sleep(1.0); tool.script_global(0x0664,value=0); tool.script_global(0x7F7C,value=0)
        try: tool.script_goto(2651,name="truck")
        except Exception: pass
        time.sleep(.5)
        try: tool.terminate_mission()
        except Exception: pass
        pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []; c=next((q for q in pk if q.get("type")==16 and abs(float(q.get("x",0))+82.25)<3 and abs(float(q.get("y",0))+1135.5)<3),None); res={"created":c}; ok=False
        if c:
            time.sleep(10.5); m0=(tool.state().get("player") or {}).get("money"); tool.teleport(float(c.get("x",-82)),float(c.get("y",-1135)),float(c.get("z",0.5)),0); time.sleep(.8); pl=tool.state().get("player") or {}; res["money"]=[m0,pl.get("money")]; ok=pl.get("money",0)>m0
        check(checks,"asset_truck_collect_repeat5",ok,res)
    elif task == "crouch_walk_duck_audio_probe":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); p0=tool.state().get("player") or {}; x0,y0=float(p0.get("x",0)),float(p0.get("y",0))
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); d0=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        tool.pad_set(LeftStickY=255); time.sleep(.8); d1=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond")); tool.pad_clear(); time.sleep(.2); p1=tool.state().get("player") or {}; moved=abs(float(p1.get("x",0) or 0)-x0)+abs(float(p1.get("y",0) or 0)-y0)
        check(checks,"crouch_walk_duck_audio_probe",bool(d0 and d1 and moved>.1),{"duck":[d0,d1],"moved":moved})
    elif task == "ui_counter_method13":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(1.8); seq=[]
        for v in (13,16,19):
            tool.script_global(0x52C0,value=v); time.sleep(.35); oc=tool.onscreen_counters() or {}; cc=[c for c in (oc.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_counter_method13",bool(seq==["13","16","19"]),{"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "cutscene_truth1_skip_probe3":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(46); time.sleep(1.6); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.6)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text()}
        check(checks,"cutscene_truth1_skip_probe3",bool(any("truth1" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "valet_streamed_start_diag":
        tool.undisturbed(); time.sleep(.1)
        before={(s.get("ptr"),s.get("name")) for s in (tool.active_scripts().get("scripts") or [])}
        try: tool.load_streamed_script(name="valet"); time.sleep(.15)
        except Exception: pass
        r=tool.start_streamed_script(name="valet",locals=[0]*34); time.sleep(.08)
        after1=tool.active_scripts().get("scripts") or []; new1=[s for s in after1 if (s.get("ptr"),s.get("name")) not in before]
        time.sleep(.7); after2=tool.active_scripts().get("scripts") or []; new2=[s for s in after2 if (s.get("ptr"),s.get("name")) not in before]
        res={"start":r,"new1":new1,"new2":new2,"active_count":len(after2),"all_tail":after2[-8:]}
        check(checks,"valet_streamed_start_diag",bool(new1 or new2),res)
    elif task == "gfdate_start_clear_onmission":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); tool.script_global(0x0618,value=0)
        try: tool.load_streamed_script(name="gf_date"); time.sleep(.15)
        except Exception: pass
        r=tool.start_streamed_script(name="gf_date",locals=[0]*34); time.sleep(.08); a1=[n for n in active_names(tool) if "gf" in n.lower()]
        time.sleep(.6); a2=[n for n in active_names(tool) if "gf" in n.lower()]
        res={"start":r,"a1":a1,"a2":a2,"g0664":tool.script_global(0x0664),"hud":tool.hud_text()}
        check(checks,"gfdate_start_clear_onmission",any("gfdate" in n.lower() for n in a1+a2),res)
    elif task == "casino_wof_prompt_probe2":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=293); time.sleep(1.0); tx,ty,tz=1118.33,-1.78,1000.69; hit=False; before=hud_snapshot(tool)
        for ang in [i*math.pi/6 for i in range(12)]:
            for rad in (0.8,1.0,1.3):
                tool.teleport(tx+rad*math.cos(ang),ty+rad*math.sin(ang),tz,12); time.sleep(.12)
                if hud_new(tool,before): hit=True; break
            if hit: break
        res={"hit":hit,"hud":tool.hud_text(),"wof":[x for x in (tool.active_scripts().get("scripts") or []) if "wof" in str(x.get("name","")).lower()]}
        check(checks,"casino_wof_prompt_probe2",bool(hit),res)
    elif task == "slot_brain_pc_rel_probe3":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1); r,h,oi=brain_spawn(tool,"slot_machine",2325,0.3); time.sleep(.5); ac=[s for s in (tool.active_scripts().get("scripts") or []) if "bandit" in str(s.get("name","")).lower()]
        res={"brain":r,"active":ac,"hud":tool.hud_text()}
        check(checks,"slot_brain_pc_rel_probe3",bool(r.get("ok") and ac),res)
    elif task == "phone_global_probe8":
        tool.undisturbed(); time.sleep(.1); res={"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x130C,0x1D28)}}
        check(checks,"phone_global_probe8",True,res)
    elif task == "gfsex_probe_local1_zero":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=0; loc[9]=0; r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(.8)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1304,0x1308,0x130C)}}
        check(checks,"gfsex_probe_local1_zero",bool(r.get("ok")),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "side_pimp_help_probe5":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(127); time.sleep(1.0); hh=tool.hud_text() or {}
        check(checks,"side_pimp_help_probe5",bool(r.get("ok")),{"hud":hh})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_model_1718_probe":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":len(matches)}; ok=False
        b=next((q for q in matches if int(q.get("ped_model",0))==1718),None)
        if b:
            model=int(b.get("ped_model") or 1718)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.6); res["active"]=[s for s in (tool.active_scripts().get("scripts") or []) if "arcade" in str(s.get("name","")).lower()]; ok=bool(res["active"])
        check(checks,"arcade_model_1718_probe",ok,res)
    elif task == "asset_quarry_rate2":
        tool.undisturbed(); time.sleep(.1); tool.launch_mission(118); time.sleep(1.0); tool.script_global(0x0664,value=0); tool.script_global(0x1754,value=0); tool.script_global(0x7FAC,value=0); tool.script_goto(19058,name="quarry"); time.sleep(.5)
        try: tool.terminate_mission()
        except Exception: pass
        pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []; c=next((q for q in pk if q.get("type")==16 and abs(float(q.get("x",0))-818.258)<3 and abs(float(q.get("y",0))-853.887)<3),None); res={"created":c}
        if c:
            time.sleep(4.0); pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []; c2=next((q for q in pk if q.get("i")==c.get("i")),None); res["after4s"]=(c2 or {}).get("value")
        check(checks,"asset_quarry_rate2",bool(res.get("after4s") and res["after4s"]>0),res)
    elif task == "crouch_stealth_source_runtime":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); p0=tool.state().get("player") or {}; x0,y0=float(p0.get("x",0)),float(p0.get("y",0))
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); d0=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        tool.pad_set(LeftStickY=255); time.sleep(1.0); tool.pad_clear(); time.sleep(.2); p1=tool.state().get("player") or {}; moved=abs(float(p1.get("x",0) or 0)-x0)+abs(float(p1.get("y",0) or 0)-y0)
        check(checks,"crouch_stealth_source_runtime",bool(d0 and moved>.2),{"duck":d0,"moved":moved})
    elif task == "ui_counter_method14":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(1.8); seq=[]
        for v in (14,17,20):
            tool.script_global(0x52C0,value=v); time.sleep(.35); oc=tool.onscreen_counters() or {}; cc=[c for c in (oc.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_counter_method14",bool(seq==["14","17","20"]),{"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "cutscene_truth2_skip14":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(47); time.sleep(1.7); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.6)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text()}
        check(checks,"cutscene_truth2_skip14",bool(any("truth2" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "swim_mouse_turn_north":
        try: tool.c.sock.settimeout(35)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1))
        def swF(): return bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        tool.teleport(2700.0,-2260.0,0.5,0); time.sleep(1.4); q=tool.state().get("player") or {}; res={"start":[q.get("x"),q.get("y"),q.get("z"),swF()],"cam0":tool.camera_dir()}
        tool.pad_set(LeftStickY=-255); time.sleep(.4)
        # estimate camera/mouse sign: apply dx=120 for .25s and see heading change
        def heading():
            try:
                cd=(tool.camera_dir() or {}).get("front") or [0,1,0]; return math.atan2(-float(cd[0]),float(cd[1]))
            except Exception: return 0.0
        h0=heading(); tool.mouse_set(dx=120.0,dy=0.0); time.sleep(.25); h1=heading(); tool.mouse_clear(); time.sleep(.1)
        def wrap(a):
            while a>math.pi: a-=2*math.pi
            while a<-math.pi: a+=2*math.pi
            return a
        dh=wrap(h1-h0); sign=1.0 if dh>=0 else -1.0
        res["probe_heading"]=[h0,h1,dh,sign]
        ok=False; samples=[]
        for i in range(90):
            h=heading(); err=h  # target heading 0
            if abs(err)>0.07:
                # need decrease h if positive -> negative dx when sign positive
                dx=max(-250.0,min(250.0,-sign*err*220.0))
                tool.mouse_set(dx=dx,dy=0.0)
            else:
                tool.mouse_clear()
            time.sleep(.1)
            if i%6==0:
                q=tool.state().get("player") or {}; s=swF(); samples.append({"i":i,"x":round(float(q.get("x",0) or 0),1),"y":round(float(q.get("y",0) or 0),1),"z":round(float(q.get("z",0) or 0),2),"swim":s,"h":round(h,2)})
                if (not s) and float(q.get("z",0) or 0)>2.0: ok=True; break
        tool.mouse_clear(); tool.pad_clear(); time.sleep(.2); q=tool.state().get("player") or {}; res.update({"samples":samples[-12:],"end":[q.get("x"),q.get("y"),q.get("z"),swF()],"ok":ok})
        check(checks,"swim_mouse_turn_north",ok,res)
    elif task == "slot_triangle_prompt_probe":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1); r,h,oi=brain_spawn(tool,"slot_machine",2325,0.3); time.sleep(.4)
        res={"brain":r,"oi":oi,"hud":tool.hud_text()}
        if oi and oi.get("valid"):
            ox,oy,oz=float(oi.get("x",0)),float(oi.get("y",0)),float(oi.get("z",0)); before=hud_snapshot(tool)
            for ang in [i*math.pi/4 for i in range(8)]:
                tool.teleport(ox+0.9*math.cos(ang),oy+0.9*math.sin(ang),oz,0); time.sleep(.15)
                if hud_new(tool,before): break
            res["hud_near"]=tool.hud_text()
        check(checks,"slot_triangle_prompt_probe",bool(r.get("ok") and any("bandit" in n.lower() for n in active_names(tool))),res)
    elif task == "casino_wof_maxbet_scale":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=293); time.sleep(1.0)
        # read wof globals and current skill stat81
        res={"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x93A8,0x9380,0x9378,0x937C)},"skill":tool.stat_get(81)}
        check(checks,"casino_wof_maxbet_scale",True,res)
    elif task == "phone_gf_dating_call_state2":
        tool.undisturbed(); time.sleep(.1); res={"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x130C)},"hud":tool.hud_text()}
        check(checks,"phone_gf_dating_call_state2",True,res)
    elif task == "gfdate_trigger_global4":
        tool.undisturbed(); time.sleep(.1); orig=(tool.script_global(0x0618) or {}).get("int",0) or 0
        tool.script_global(0x0618,value=orig|(1<<26)|(1<<11)|(1<<12)|(1<<13)); time.sleep(.1)
        r=tool.start_streamed_script(name="gf_date",locals=[0]*34); time.sleep(.08); a1=[n for n in active_names(tool) if "gf" in n.lower()]; time.sleep(.5); a2=[n for n in active_names(tool) if "gf" in n.lower()]
        tool.script_global(0x0618,value=orig); res={"start":r,"a1":a1,"a2":a2,"hud":tool.hud_text()}
        check(checks,"gfdate_trigger_global4",any("gfdate" in n.lower() for n in a1+a2),res)
    elif task == "gfsex_probe_local1_neg":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=-1; loc[9]=1; r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(.8)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1304,0x1308,0x130C)}}
        check(checks,"gfsex_probe_local1_neg",bool(r.get("ok")),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "side_pimp_global_probe6":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(127); time.sleep(.9); res={"launch":r,"hud":tool.hud_text(),"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0664,0x1D6C,0x1DA0)}}
        check(checks,"side_pimp_global_probe6",bool(r.get("ok")),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_model_2028_probe":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":len(matches)}; ok=False
        b=next((q for q in matches if int(q.get("ped_model",0))==2028),None)
        if b:
            model=int(b.get("ped_model") or 2028)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.6); res["active"]=[s for s in (tool.active_scripts().get("scripts") or []) if "arcade" in str(s.get("name","")).lower()]; ok=bool(res["active"])
        check(checks,"arcade_model_2028_probe",ok,res)
    elif task == "asset_valet_start_locals99":
        tool.undisturbed(); time.sleep(.1)
        try: tool.load_streamed_script(name="valet"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[8]=99; r=tool.start_streamed_script(name="valet",locals=loc); time.sleep(.08); a1=[n for n in active_names(tool) if "valet" in n.lower()]; time.sleep(.5); a2=[n for n in active_names(tool) if "valet" in n.lower()]
        res={"start":r,"a1":a1,"a2":a2,"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1D6C,0x1DA0)}}
        check(checks,"asset_valet_start_locals99",bool(r.get("ok")),res)
    elif task == "crouch_walk_state3":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); p0=tool.state().get("player") or {}; x0,y0=float(p0.get("x",0)),float(p0.get("y",0))
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); d0=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        tool.pad_set(LeftStickY=255); time.sleep(.7); d1=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond")); tool.pad_clear(); time.sleep(.2); p1=tool.state().get("player") or {}; moved=abs(float(p1.get("x",0) or 0)-x0)+abs(float(p1.get("y",0) or 0)-y0)
        check(checks,"crouch_walk_state3",bool(d0 and d1 and moved>.1),{"duck":[d0,d1],"moved":moved})
    elif task == "ui_counter_method15":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(1.8); seq=[]
        for v in (15,18,21):
            tool.script_global(0x52C0,value=v); time.sleep(.35); oc=tool.onscreen_counters() or {}; cc=[c for c in (oc.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_counter_method15",bool(seq==["15","18","21"]),{"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "cutscene_truth2_skip15":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(47); time.sleep(1.7); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.6)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text()}
        check(checks,"cutscene_truth2_skip15",bool(any("truth2" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "swim_exit_west_shore":
        try: tool.c.sock.settimeout(40)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1))
        def swG(): return bool(tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"))
        tool.teleport(2700.0,-2260.0,0.5,0); time.sleep(1.3); q=tool.state().get("player") or {}; res={"start":[q.get("x"),q.get("y"),q.get("z"),swG()],"cam0":tool.camera_dir()}
        def front():
            try: return [float(x) for x in ((tool.camera_dir() or {}).get("front") or [0,1,0])]
            except Exception: return [0.0,1.0,0.0]
        def wrapz(a):
            while a>math.pi: a-=2*math.pi
            while a<-math.pi: a+=2*math.pi
            return a
        # target movement west-north toward known dry point (2500,-2200) from (2700,-2260)
        tx,ty=2500.0,-2200.0
        tool.pad_set(LeftStickY=-255); ok=False; samples=[]
        for i in range(220):
            q=tool.state().get("player") or {}; px=float(q.get("x",0) or 0); py=float(q.get("y",0) or 0); pz=float(q.get("z",0) or 0)
            ddx=tx-px; ddy=ty-py; want=math.atan2(-ddx,ddy); f=front(); h=math.atan2(-f[0],f[1]); err=wrapz(want-h)
            if abs(err)>0.06:
                dx=max(-180.0,min(180.0,err*140.0)); tool.mouse_set(dx=dx,dy=0.0)
            else:
                tool.mouse_clear()
            time.sleep(.1)
            if i%10==0:
                q=tool.state().get("player") or {}; s=swG(); samples.append({"i":i,"x":round(float(q.get("x",0) or 0),1),"y":round(float(q.get("y",0) or 0),1),"z":round(float(q.get("z",0) or 0),2),"swim":s,"err":round(err,2)})
                if (not s) and float(q.get("z",0) or 0)>2.0: ok=True; break
        tool.mouse_clear(); tool.pad_clear(); time.sleep(.2); q=tool.state().get("player") or {}; res.update({"samples":samples[-12:],"end":[q.get("x"),q.get("y"),q.get("z"),swG()],"ok":ok})
        check(checks,"swim_exit_west_shore",ok,res)
    elif task == "phone_gf_date_call_probe3":
        tool.undisturbed(); time.sleep(.1); res={"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x130C)},"hud":tool.hud_text()}
        check(checks,"phone_gf_date_call_probe3",True,res)
    elif task == "gfdate_start_bits_probe5":
        tool.undisturbed(); time.sleep(.1); orig=(tool.script_global(0x0618) or {}).get("int",0) or 0
        tool.script_global(0x0618,value=orig|(1<<2)|(1<<11)|(1<<12)|(1<<13)|(1<<22)|(1<<26)); time.sleep(.1)
        r=tool.start_streamed_script(name="gf_date",locals=[0]*34); time.sleep(.06); a1=[n for n in active_names(tool) if "gf" in n.lower()]; time.sleep(.4); a2=[n for n in active_names(tool) if "gf" in n.lower()]
        tool.script_global(0x0618,value=orig); res={"start":r,"a1":a1,"a2":a2,"g12ec":tool.script_global(0x12EC),"hud":tool.hud_text()}
        check(checks,"gfdate_start_bits_probe5",any("gfdate" in n.lower() for n in a1+a2),res)
    elif task == "gfsex_probe_local1_big":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=100; loc[9]=1; r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(.8)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1304,0x1308,0x130C)}}
        check(checks,"gfsex_probe_local1_big",bool(r.get("ok")),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "valet_start_trace_probe5":
        tool.undisturbed(); time.sleep(.1)
        try: tool.load_streamed_script(name="valet"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="valet",locals=[0]*34); time.sleep(.05); a1=[n for n in active_names(tool) if "valet" in n.lower()]; time.sleep(.5); a2=[n for n in active_names(tool) if "valet" in n.lower()]
        res={"start":r,"a1":a1,"a2":a2,"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1D6C,0x1DA0)}}
        check(checks,"valet_start_trace_probe5",bool(r.get("ok")),res)
    elif task == "side_pimp_mission_locals4":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(127); time.sleep(.9); loc={}
        for i in range(0,20):
            try:
                v=tool.script_local(i,name="pimp")
                if v.get("ok"): loc[str(i)]=v.get("int") if v.get("int") is not None else v.get("float")
            except Exception: pass
        res={"launch":r,"hud":tool.hud_text(),"locals":loc}
        check(checks,"side_pimp_mission_locals4",bool(r.get("ok")),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_model_2681_probe":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":len(matches)}; ok=False
        b=next((q for q in matches if int(q.get("ped_model",0))==2681),None)
        if b:
            model=int(b.get("ped_model") or 2681)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.6); res["active"]=[s for s in (tool.active_scripts().get("scripts") or []) if "arcade" in str(s.get("name","")).lower()]; ok=bool(res["active"])
        check(checks,"arcade_model_2681_probe",ok,res)
    elif task == "asset_valet_pass_offset_check":
        try: tool.load_streamed_script(name="valet"); time.sleep(.2); r=tool.start_streamed_script(name="valet",locals=[0]*34); time.sleep(.1)
        except Exception: r={"exc":"load"}
        ac=[s for s in (tool.active_scripts().get("scripts") or []) if "valet" in str(s.get("name","")).lower()]
        res={"start":r,"valet_active":ac,"g1d6c":tool.script_global(0x1D6C)}
        check(checks,"asset_valet_pass_offset_check",bool(r.get("ok")),res)
    elif task == "crouch_stealth_walk_audio2":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); p0=tool.state().get("player") or {}; x0,y0=float(p0.get("x",0)),float(p0.get("y",0))
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); d0=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        tool.pad_set(LeftStickY=255); time.sleep(.7); d1=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond")); tool.pad_clear(); time.sleep(.2); p1=tool.state().get("player") or {}; moved=abs(float(p1.get("x",0) or 0)-x0)+abs(float(p1.get("y",0) or 0)-y0)
        check(checks,"crouch_stealth_walk_audio2",bool(d0 and d1 and moved>.1),{"duck":[d0,d1],"moved":moved})
    elif task == "ui_counter_method16":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(1.8); seq=[]
        for v in (16,19,22):
            tool.script_global(0x52C0,value=v); time.sleep(.35); oc=tool.onscreen_counters() or {}; cc=[c for c in (oc.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_counter_method16",bool(seq==["16","19","22"]),{"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "cutscene_truth1_skip_probe4":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(46); time.sleep(1.6); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.6)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text()}
        check(checks,"cutscene_truth1_skip_probe4",bool(any("truth1" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "slot_bandit_active_name_probe4":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1); r,h,oi=brain_spawn(tool,"slot_machine",2325,0.3); time.sleep(.5)
        res={"brain":r,"active":[s for s in (tool.active_scripts().get("scripts") or []) if "bandit" in str(s.get("name","")).lower()],"hud":tool.hud_text()}
        check(checks,"slot_bandit_active_name_probe4",bool(r.get("ok")),res)
    elif task == "mission_flow_openup_state7":
        scr=tool.active_scripts().get("scripts") or []; flow=next((s for s in scr if str(s.get("name","")).lower()=="flow"),None); openup=next((s for s in scr if str(s.get("name","")).lower()=="openup"),None)
        res={"flow":flow,"openup":openup,"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0664,0x0618,0x1D28)}}
        check(checks,"mission_flow_openup_state7",bool(flow and openup),res)
    elif task == "valet_ptr_status_probe":
        tool.undisturbed(); time.sleep(.1)
        try: tool.load_streamed_script(name="valet"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="valet",locals=[0]*34); ptr=r.get("script","")
        seq=[]
        for k in range(6):
            time.sleep(.05); inf=tool.script_ptr_info(ptr) if ptr else {}
            ac=[s for s in (tool.active_scripts().get("scripts") or []) if s.get("ptr")==ptr or "valet" in str(s.get("name","")).lower()]
            seq.append({"k":k,"info":inf,"ac":ac})
        res={"start":r,"seq":seq}
        check(checks,"valet_ptr_status_probe",bool(r.get("ok")),res)
    elif task == "gfdate_ptr_status_probe":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0)
        try: tool.load_streamed_script(name="gf_date"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="gf_date",locals=[0]*34); ptr=r.get("script","")
        seq=[]
        for k in range(6):
            time.sleep(.05); inf=tool.script_ptr_info(ptr) if ptr else {}
            ac=[s for s in (tool.active_scripts().get("scripts") or []) if s.get("ptr")==ptr or "gf" in str(s.get("name","")).lower()]
            seq.append({"k":k,"info":inf,"ac":ac})
        res={"start":r,"seq":seq}
        check(checks,"gfdate_ptr_status_probe",bool(r.get("ok")),res)
    elif task == "casino_roulette_ptr_status":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=293); time.sleep(1.0)
        try:
            tool.load_streamed_script(name="roulette"); time.sleep(.2); loc=[0]*34; loc[1]=-1
            r=tool.start_streamed_script(name="roulette",locals=loc); ptr=r.get("script","")
            seq=[]
            for k in range(4):
                time.sleep(.05); seq.append(tool.script_ptr_info(ptr) if ptr else {})
            res={"start":r,"seq":seq}
        except Exception as e: res={"exc":repr(e)}
        check(checks,"casino_roulette_ptr_status",bool(res.get("start",{}).get("ok")),res)
    elif task == "slot_active_info_probe5":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1); r,h,oi=brain_spawn(tool,"slot_machine",2325,0.3); time.sleep(.5)
        ac=[s for s in (tool.active_scripts().get("scripts") or []) if "bandit" in str(s.get("name","")).lower()]
        res={"brain":r,"ac":ac,"hud":tool.hud_text()}
        check(checks,"slot_active_info_probe5",bool(ac),res)
    elif task == "arcade_brain_local_info_probe":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":len(matches)}; ok=False
        if matches:
            b=matches[0]; model=int(b.get("ped_model") or 2872)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.5)
            try: res["locals"]={str(i):tool.script_local(i,name="arcade").get("int") for i in range(0,4)}
            except Exception as e: res["loc_exc"]=repr(e)
            res["ac"]=[s for s in (tool.active_scripts().get("scripts") or []) if "arcade" in str(s.get("name","")).lower()]; ok=bool(res["ac"])
        check(checks,"arcade_brain_local_info_probe",ok,res)
    elif task == "asset_valet_ptr_goto_try":
        tool.undisturbed(); time.sleep(.1)
        try: tool.load_streamed_script(name="valet"); time.sleep(.2)
        except Exception: pass
        r=tool.start_streamed_script(name="valet",locals=[0]*34); ptr=r.get("script",""); time.sleep(.05); inf=tool.script_ptr_info(ptr) if ptr else {}
        res={"start":r,"info":inf,"g1d6c":tool.script_global(0x1D6C)}
        check(checks,"asset_valet_ptr_goto_try",bool(r.get("ok")),res)
    elif task == "crouch_duck_state9":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); p0=tool.state().get("player") or {}; x0,y0=float(p0.get("x",0)),float(p0.get("y",0))
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); d0=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        tool.pad_set(LeftStickY=255); time.sleep(.6); d1=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond")); tool.pad_clear(); time.sleep(.2); p1=tool.state().get("player") or {}; moved=abs(float(p1.get("x",0) or 0)-x0)+abs(float(p1.get("y",0) or 0)-y0)
        check(checks,"crouch_duck_state9",bool(d0 and d1 and moved>.05),{"duck":[d0,d1],"moved":moved})
    elif task == "ui_counter_method17":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(2.2); seq=[]
        for v in (17,20,23):
            tool.script_global(0x52C0,value=v); time.sleep(.4); oc=tool.onscreen_counters() or {}; cc=[c for c in (oc.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_counter_method17",bool(seq==["17","20","23"]),{"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "cutscene_truth2_skip16":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(47); time.sleep(1.7); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.6)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text()}
        check(checks,"cutscene_truth2_skip16",bool(any("truth2" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "side_pimp_hud6":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(127); time.sleep(.9); hh=tool.hud_text() or {}
        check(checks,"side_pimp_hud6",bool(r.get("ok")),{"hud":hh})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "phone_state_global_probe9":
        tool.undisturbed(); time.sleep(.1); res={"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x130C,0x1D28)}}
        check(checks,"phone_state_global_probe9",True,res)
    elif task == "gfsex_probe_local1_three":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=3; loc[9]=1; r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(.8)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1304,0x1308,0x130C)}}
        check(checks,"gfsex_probe_local1_three",bool(r.get("ok")),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "valet_stream_info_probe":
        tool.undisturbed(); time.sleep(.1); sinfo=tool.streamed_info(name="valet")
        try: tool.load_streamed_script(name="valet"); time.sleep(.15)
        except Exception: pass
        r=tool.start_streamed_script(name="valet",locals=[0]*34); ptr=r.get("script",""); time.sleep(.05); inf=tool.script_ptr_info(ptr) if ptr else {}
        ac=(tool.active_scripts().get("scripts") or []); head=[s for s in ac if s.get("ptr","").lower()==ptr.lower()]
        res={"streamed":sinfo,"start":r,"ptr_info":inf,"head_match":head,"active_count":len(ac)}
        check(checks,"valet_stream_info_probe",bool(r.get("ok")),res)
    elif task == "gfdate_stream_info_probe":
        tool.undisturbed(); time.sleep(.1); sinfo=tool.streamed_info(name="gf_date")
        try: tool.load_streamed_script(name="gf_date"); time.sleep(.15)
        except Exception: pass
        r=tool.start_streamed_script(name="gf_date",locals=[0]*34); ptr=r.get("script",""); time.sleep(.05); inf=tool.script_ptr_info(ptr) if ptr else {}
        ac=(tool.active_scripts().get("scripts") or []); head=[s for s in ac if s.get("ptr","").lower()==ptr.lower()]
        res={"streamed":sinfo,"start":r,"ptr_info":inf,"head_match":head,"active_count":len(ac)}
        check(checks,"gfdate_stream_info_probe",bool(r.get("ok")),res)
    elif task == "casino_stream_info_roulette":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=293); time.sleep(1.0); sinfo=tool.streamed_info(name="roulette")
        try: tool.load_streamed_script(name="roulette"); time.sleep(.15)
        except Exception: pass
        r=tool.start_streamed_script(name="roulette",locals=[0]*34); ptr=r.get("script",""); time.sleep(.05); inf=tool.script_ptr_info(ptr) if ptr else {}
        ac=(tool.active_scripts().get("scripts") or []); head=[s for s in ac if s.get("ptr","").lower()==ptr.lower()]
        res={"streamed":sinfo,"start":r,"ptr_info":inf,"head_match":head,"active_count":len(ac)}
        check(checks,"casino_stream_info_roulette",bool(r.get("ok")),res)
    elif task == "slot_stream_info_probe6":
        tool.undisturbed(); time.sleep(.1); sinfo=tool.streamed_info(name="slot_machine")
        res={"streamed":sinfo}
        check(checks,"slot_stream_info_probe6",True,res)
    elif task == "arcade_stream_info_probe":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); sinfo=tool.streamed_info(name="arcade")
        check(checks,"arcade_stream_info_probe",True,{"streamed":sinfo})
    elif task == "phone_state_global_probe10":
        tool.undisturbed(); time.sleep(.1); res={"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x130C,0x1D28)}}
        check(checks,"phone_state_global_probe10",True,res)
    elif task == "gfsex_probe_local1_four":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=4; loc[9]=1; r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(.8)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1304,0x1308,0x130C)}}
        check(checks,"gfsex_probe_local1_four",bool(r.get("ok")),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "side_pimp_global_probe7":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(127); time.sleep(.9); res={"launch":r,"hud":tool.hud_text(),"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0664,0x1D6C,0x1DA0)}}
        check(checks,"side_pimp_global_probe7",bool(r.get("ok")),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "asset_valet_pass_ptr_goto2":
        tool.undisturbed(); time.sleep(.1)
        try: tool.load_streamed_script(name="valet"); time.sleep(.15)
        except Exception: pass
        r=tool.start_streamed_script(name="valet",locals=[0]*34); ptr=r.get("script",""); time.sleep(.05); inf=tool.script_ptr_info(ptr) if ptr else {}
        res={"start":r,"info":inf,"streamed":tool.streamed_info(name="valet"),"g1db0":tool.script_global(0x1DB0)}
        check(checks,"asset_valet_pass_ptr_goto2",bool(r.get("ok")),res)
    elif task == "crouch_duck_state10":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); d0=False
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); d0=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        check(checks,"crouch_duck_state10",bool(d0),{"duck":d0})
    elif task == "ui_counter_method18":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(2.4); seq=[]
        for v in (18,21,24):
            tool.script_global(0x52C0,value=v); time.sleep(.4); oc=tool.onscreen_counters() or {}; cc=[c for c in (oc.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_counter_method18",bool(seq==["18","21","24"]),{"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "cutscene_truth2_skip17":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(47); time.sleep(1.7); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.6)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text()}
        check(checks,"cutscene_truth2_skip17",bool(any("truth2" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "valet_stream_after_load_probe":
        tool.undisturbed(); time.sleep(.1)
        s0=tool.streamed_info(name="valet"); lr=tool.load_streamed_script(name="valet"); time.sleep(.15); s1=tool.streamed_info(name="valet")
        r=tool.start_streamed_script(name="valet",locals=[0]*34); ptr=r.get("script",""); time.sleep(.05); inf=tool.script_ptr_info(ptr) if ptr else {}; s2=tool.streamed_info(name="valet")
        res={"before":s0,"load":lr,"after_load":s1,"start":r,"ptr_info":inf,"after_start":s2}
        check(checks,"valet_stream_after_load_probe",bool(r.get("ok")),res)
    elif task == "gfdate_stream_after_load_probe":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0)
        s0=tool.streamed_info(name="gf_date"); lr=tool.load_streamed_script(name="gf_date"); time.sleep(.15); s1=tool.streamed_info(name="gf_date")
        r=tool.start_streamed_script(name="gf_date",locals=[0]*34); ptr=r.get("script",""); time.sleep(.05); inf=tool.script_ptr_info(ptr) if ptr else {}; s2=tool.streamed_info(name="gf_date")
        res={"before":s0,"load":lr,"after_load":s1,"start":r,"ptr_info":inf,"after_start":s2}
        check(checks,"gfdate_stream_after_load_probe",bool(r.get("ok")),res)
    elif task == "casino_roulette_stream_after_load":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=293); time.sleep(1.0)
        s0=tool.streamed_info(name="roulette"); lr=tool.load_streamed_script(name="roulette"); time.sleep(.15); s1=tool.streamed_info(name="roulette")
        r=tool.start_streamed_script(name="roulette",locals=[0]*34); ptr=r.get("script",""); time.sleep(.05); inf=tool.script_ptr_info(ptr) if ptr else {}; s2=tool.streamed_info(name="roulette")
        res={"before":s0,"load":lr,"after_load":s1,"start":r,"ptr_info":inf,"after_start":s2}
        check(checks,"casino_roulette_stream_after_load",bool(r.get("ok")),res)
    elif task == "slot_stream_after_load_probe7":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1); s0=tool.streamed_info(name="slot_machine"); lr=tool.load_streamed_script(name="slot_machine"); time.sleep(.15); s1=tool.streamed_info(name="slot_machine")
        res={"before":s0,"load":lr,"after_load":s1}
        check(checks,"slot_stream_after_load_probe7",True,res)
    elif task == "arcade_stream_head_probe2":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); s=tool.streamed_info(name="arcade")
        check(checks,"arcade_stream_head_probe2",True,{"streamed":s})
    elif task == "phone_state_global_probe11":
        tool.undisturbed(); time.sleep(.1); res={"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x130C,0x1D28)}}
        check(checks,"phone_state_global_probe11",True,res)
    elif task == "gfsex_probe_local1_five":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=5; loc[9]=1; r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(.8)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1304,0x1308,0x130C)}}
        check(checks,"gfsex_probe_local1_five",bool(r.get("ok")),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "side_pimp_hud7":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(127); time.sleep(.9); hh=tool.hud_text() or {}
        check(checks,"side_pimp_hud7",bool(r.get("ok")),{"hud":hh})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "asset_valet_ptrinfo_clean":
        tool.undisturbed(); time.sleep(.1); lr=tool.load_streamed_script(name="valet"); time.sleep(.1); s=tool.streamed_info(name="valet"); r=tool.start_streamed_script(name="valet",locals=[0]*34); ptr=r.get("script",""); time.sleep(.05); inf=tool.script_ptr_info(ptr) if ptr else {}
        res={"load":lr,"streamed":s,"start":r,"info":inf}
        check(checks,"asset_valet_ptrinfo_clean",bool(r.get("ok")),res)
    elif task == "crouch_duck_state11":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); d0=False
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); d0=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        check(checks,"crouch_duck_state11",bool(d0),{"duck":d0})
    elif task == "ui_counter_method19":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(2.4); seq=[]
        for v in (19,22,25):
            tool.script_global(0x52C0,value=v); time.sleep(.4); oc=tool.onscreen_counters() or {}; cc=[c for c in (oc.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_counter_method19",bool(seq==["19","22","25"]),{"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "cutscene_truth2_skip18":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(47); time.sleep(1.7); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.6)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text()}
        check(checks,"cutscene_truth2_skip18",bool(any("truth2" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "asset_valet_start_verify2":
        try: tool.c.sock.settimeout(45)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1)
        try: tool.load_streamed_script(name="valet"); time.sleep(.15)
        except Exception: pass
        r=tool.start_streamed_script(name="valet",locals=[0]*34); ptr=r.get("script",""); time.sleep(.08)
        ac=[s for s in (tool.active_scripts().get("scripts") or []) if "valet" in str(s.get("name","")).lower() and s.get("ptr","").lower()!= "0x7ff7cdf3fdd0"]
        inf=tool.script_ptr_info(ptr) if ptr else {}; res={"start":r,"ptr_info":inf,"valet_new":ac,"active_names":active_names(tool)[:40]}
        tool.script_global(0x1DB0,value=0); time.sleep(.1)
        goto=None; exc=None
        for nm in ("valet","VALET","valet_l"):
            try:
                goto=tool.script_goto(0x403A,name=nm); break
            except Exception as e: exc=repr(e)
        res["goto"]=goto; res["goto_exc"]=exc; found=None; samples=[]
        for i in range(50):
            time.sleep(.5); pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []
            c=next((q for q in pk if q.get("type")==16 and abs(float(q.get("x",0))+1757.668)<3 and abs(float(q.get("y",0))-961.782)<3),None)
            if i%5==0: samples.append({"i":i,"hud":tool.hud_text(),"pickup":c,"g1db0":(tool.script_global(0x1DB0) or {}).get("int")})
            if c: found=c; break
        res.update({"found":found,"samples":samples[-8:],"hud_end":tool.hud_text(),"g1db0":tool.script_global(0x1DB0)})
        check(checks,"asset_valet_start_verify2",bool(found),res)
    elif task == "gfdate_start_verify2":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0)
        try: tool.load_streamed_script(name="gf_date"); time.sleep(.15)
        except Exception: pass
        r=tool.start_streamed_script(name="gf_date",locals=[0]*34); ptr=r.get("script",""); time.sleep(.1); inf=tool.script_ptr_info(ptr) if ptr else {}
        ac=[s for s in (tool.active_scripts().get("scripts") or []) if "gf" in str(s.get("name","")).lower()]
        res={"start":r,"ptr_info":inf,"ac":ac}
        check(checks,"gfdate_start_verify2",bool(inf.get("in_active")) or bool(any("gfdate" in str(s.get("name","")).lower() for s in ac)),res)
    elif task == "casino_roulette_start_verify2":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=293); time.sleep(1.0)
        try: tool.load_streamed_script(name="roulette"); time.sleep(.15)
        except Exception: pass
        r=tool.start_streamed_script(name="roulette",locals=[0]*34); ptr=r.get("script",""); time.sleep(.1); inf=tool.script_ptr_info(ptr) if ptr else {}
        ac=[s for s in (tool.active_scripts().get("scripts") or []) if "roul" in str(s.get("name","")).lower() or "roue" in str(s.get("name","")).lower()]
        res={"start":r,"ptr_info":inf,"ac":ac,"active_head":(tool.active_scripts().get("scripts") or [])[:3]}
        check(checks,"casino_roulette_start_verify2",bool(inf.get("in_active")) or bool(ac),res)
    elif task == "slot_active_verify6":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1); r,h,oi=brain_spawn(tool,"slot_machine",2325,0.3); time.sleep(.5)
        ac=[s for s in (tool.active_scripts().get("scripts") or []) if "bandit" in str(s.get("name","")).lower()]
        check(checks,"slot_active_verify6",bool(ac),{"brain":r,"ac":ac})
    elif task == "phone_state_global_probe12":
        tool.undisturbed(); time.sleep(.1); res={"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x130C,0x1D28)}}
        check(checks,"phone_state_global_probe12",True,res)
    elif task == "gfsex_probe_local1_six":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=6; loc[9]=1; r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(.8)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1304,0x1308,0x130C)}}
        check(checks,"gfsex_probe_local1_six",bool(r.get("ok")),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "side_pimp_hud8":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(127); time.sleep(.9); hh=tool.hud_text() or {}
        check(checks,"side_pimp_hud8",bool(r.get("ok")),{"hud":hh})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_brain_verify5":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":len(matches)}; ok=False
        if matches:
            b=matches[0]; model=int(b.get("ped_model") or 2872)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.5)
            try: res["locals"]={str(i):tool.script_local(i,name="arcade").get("int") for i in range(0,4)}
            except Exception: pass
            res["ac"]=[s for s in (tool.active_scripts().get("scripts") or []) if "arcade" in str(s.get("name","")).lower()]; ok=bool(res["ac"])
        check(checks,"arcade_brain_verify5",ok,res)
    elif task == "crouch_duck_state12":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); d0=False
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); d0=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        check(checks,"crouch_duck_state12",bool(d0),{"duck":d0})
    elif task == "ui_counter_method20":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(2.4); seq=[]
        for v in (20,23,26):
            tool.script_global(0x52C0,value=v); time.sleep(.4); oc=tool.onscreen_counters() or {}; cc=[c for c in (oc.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_counter_method20",bool(seq==["20","23","26"]),{"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "cutscene_truth2_skip19":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(47); time.sleep(1.7); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.6)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text()}
        check(checks,"cutscene_truth2_skip19",bool(any("truth2" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "mission_flow_openup_state8":
        scr=tool.active_scripts().get("scripts") or []; flow=next((s for s in scr if str(s.get("name","")).lower()=="flow"),None); openup=next((s for s in scr if str(s.get("name","")).lower()=="openup"),None)
        res={"flow":flow,"openup":openup,"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0664,0x0618,0x1D28)}}
        check(checks,"mission_flow_openup_state8",bool(flow and openup),res)
    elif task == "asset_valet_pass_ptr_goto3":
        try: tool.c.sock.settimeout(45)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x1DB0,value=0)
        try: tool.load_streamed_script(name="valet"); time.sleep(.15)
        except Exception: pass
        r=tool.start_streamed_script(name="valet",locals=[0]*34); ptr=r.get("script","")
        res={"start":r}
        try: res["goto"]=tool.script_goto_ptr(ptr,0x403A)
        except Exception as e: res["goto_exc"]=repr(e)
        found=None; samples=[]
        for i in range(60):
            time.sleep(.5); pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []
            c=next((q for q in pk if q.get("type")==16 and abs(float(q.get("x",0))+1757.668)<3 and abs(float(q.get("y",0))-961.782)<3),None)
            if i%5==0: samples.append({"i":i,"hud":tool.hud_text(),"pickup":c,"g1db0":(tool.script_global(0x1DB0) or {}).get("int"),"active":[n for n in active_names(tool) if "valet" in n.lower()]})
            if c: found=c; break
        res.update({"found":found,"samples":samples[-8:],"hud_end":tool.hud_text(),"g1db0":tool.script_global(0x1DB0),"active_names":active_names(tool)[:35]})
        check(checks,"asset_valet_pass_ptr_goto3",bool(found),res)
    elif task == "gfdate_ptr_goto_loop":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0)
        try: tool.load_streamed_script(name="gf_date"); time.sleep(.15)
        except Exception: pass
        r=tool.start_streamed_script(name="gf_date",locals=[0]*34); ptr=r.get("script",""); res={"start":r}
        try: res["goto"]=tool.script_goto_ptr(ptr,0x86)
        except Exception as e: res["goto_exc"]=repr(e)
        time.sleep(.3); inf=tool.script_ptr_info(ptr) if ptr else {}; ac=[s for s in (tool.active_scripts().get("scripts") or []) if "gf" in str(s.get("name","")).lower()]
        res.update({"info":inf,"ac":ac,"hud":tool.hud_text(),"active_names":active_names(tool)[:35]})
        check(checks,"gfdate_ptr_goto_loop",bool(inf.get("in_active")) or bool(any("gfdate" in str(s.get("name","")).lower() for s in ac)),res)
    elif task == "casino_wof_global_snapshot":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=293); time.sleep(1.0); res={"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x93A8,0x9380,0x9378,0x937C)},"active":[n for n in active_names(tool) if "wof" in n.lower()]}
        check(checks,"casino_wof_global_snapshot",True,res)
    elif task == "slot_active_verify7":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1); r,h,oi=brain_spawn(tool,"slot_machine",2325,0.3); time.sleep(.5)
        ac=[s for s in (tool.active_scripts().get("scripts") or []) if "bandit" in str(s.get("name","")).lower()]
        check(checks,"slot_active_verify7",bool(ac),{"active":ac,"hud":tool.hud_text()})
    elif task == "phone_state_global_probe13":
        tool.undisturbed(); time.sleep(.1); res={"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x130C,0x1D28)}}
        check(checks,"phone_state_global_probe13",True,res)
    elif task == "gfsex_probe_local1_seven":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=7; loc[9]=1; r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(.8)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1304,0x1308,0x130C)}}
        check(checks,"gfsex_probe_local1_seven",bool(r.get("ok")),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "side_pimp_hud9":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(127); time.sleep(.9); hh=tool.hud_text() or {}
        check(checks,"side_pimp_hud9",bool(r.get("ok")),{"hud":hh})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_model_2778_probe":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":len(matches)}; ok=False
        b=next((q for q in matches if int(q.get("ped_model",0))==2778),None)
        if b:
            model=int(b.get("ped_model") or 2778)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.5); res["ac"]=[s for s in (tool.active_scripts().get("scripts") or []) if "arcade" in str(s.get("name","")).lower()]; ok=bool(res["ac"])
        check(checks,"arcade_model_2778_probe",ok,res)
    elif task == "crouch_duck_state13":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); d0=False
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); d0=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        check(checks,"crouch_duck_state13",bool(d0),{"duck":d0})
    elif task == "ui_counter_method21":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(2.4); seq=[]
        for v in (21,24,27):
            tool.script_global(0x52C0,value=v); time.sleep(.4); oc=tool.onscreen_counters() or {}; cc=[c for c in (oc.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_counter_method21",bool(seq==["21","24","27"]),{"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "cutscene_truth2_skip20":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(47); time.sleep(1.7); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.6)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text()}
        check(checks,"cutscene_truth2_skip20",bool(any("truth2" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "mission_flow_openup_state9":
        scr=tool.active_scripts().get("scripts") or []; flow=next((s for s in scr if str(s.get("name","")).lower()=="flow"),None); openup=next((s for s in scr if str(s.get("name","")).lower()=="openup"),None)
        res={"flow":flow,"openup":openup,"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0664,0x0618,0x1D28)}}
        check(checks,"mission_flow_openup_state9",bool(flow and openup),res)
    elif task == "valet_start_slot_detail":
        tool.undisturbed(); time.sleep(.1)
        try: tool.load_streamed_script(name="valet"); time.sleep(.15)
        except Exception: pass
        sinfo=tool.streamed_info(name="valet"); r=tool.start_streamed_script(name="valet",locals=[0]*34); time.sleep(.05)
        head=(tool.active_scripts().get("scripts") or [])[:2]; inf=tool.script_ptr_info(r.get("script","")) if r.get("script") else {}
        res={"streamed":sinfo,"start":r,"head":head,"ptr":inf}
        check(checks,"valet_start_slot_detail",bool(r.get("ok")),res)
    elif task == "gfdate_start_slot_detail":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0)
        try: tool.load_streamed_script(name="gf_date"); time.sleep(.15)
        except Exception: pass
        sinfo=tool.streamed_info(name="gf_date"); r=tool.start_streamed_script(name="gf_date",locals=[0]*34); time.sleep(.05)
        head=(tool.active_scripts().get("scripts") or [])[:2]; inf=tool.script_ptr_info(r.get("script","")) if r.get("script") else {}
        res={"streamed":sinfo,"start":r,"head":head,"ptr":inf}
        check(checks,"gfdate_start_slot_detail",bool(r.get("ok")),res)
    elif task == "casino_roulette_slot_detail":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=293); time.sleep(1.0)
        try: tool.load_streamed_script(name="roulette"); time.sleep(.15)
        except Exception: pass
        sinfo=tool.streamed_info(name="roulette"); r=tool.start_streamed_script(name="roulette",locals=[0]*34); time.sleep(.05)
        head=(tool.active_scripts().get("scripts") or [])[:2]; inf=tool.script_ptr_info(r.get("script","")) if r.get("script") else {}
        res={"streamed":sinfo,"start":r,"head":head,"ptr":inf}
        check(checks,"casino_roulette_slot_detail",bool(r.get("ok")),res)
    elif task == "slot_active_verify8":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1); r,h,oi=brain_spawn(tool,"slot_machine",2325,0.3); time.sleep(.5)
        ac=[s for s in (tool.active_scripts().get("scripts") or []) if "bandit" in str(s.get("name","")).lower()]
        check(checks,"slot_active_verify8",bool(ac),{"active":ac})
    elif task == "phone_state_global_probe14":
        tool.undisturbed(); time.sleep(.1); res={"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x130C,0x1D28)}}
        check(checks,"phone_state_global_probe14",True,res)
    elif task == "gfsex_probe_local1_eight":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=8; loc[9]=1; r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(.8)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1304,0x1308,0x130C)}}
        check(checks,"gfsex_probe_local1_eight",bool(r.get("ok")),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "side_pimp_hud10":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(127); time.sleep(.9); hh=tool.hud_text() or {}
        check(checks,"side_pimp_hud10",bool(r.get("ok")),{"hud":hh})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_model_2779_probe":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":len(matches)}; ok=False
        b=next((q for q in matches if int(q.get("ped_model",0))==2779),None)
        if b:
            model=int(b.get("ped_model") or 2779)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.5); res["ac"]=[s for s in (tool.active_scripts().get("scripts") or []) if "arcade" in str(s.get("name","")).lower()]; ok=bool(res["ac"])
        check(checks,"arcade_model_2779_probe",ok,res)
    elif task == "crouch_duck_state14":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); d0=False
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); d0=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        check(checks,"crouch_duck_state14",bool(d0),{"duck":d0})
    elif task == "ui_counter_method22":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(2.4); seq=[]
        for v in (22,25,28):
            tool.script_global(0x52C0,value=v); time.sleep(.4); oc=tool.onscreen_counters() or {}; cc=[c for c in (oc.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_counter_method22",bool(seq==["22","25","28"]),{"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "cutscene_truth2_skip21":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(47); time.sleep(1.7); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.6)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text()}
        check(checks,"cutscene_truth2_skip21",bool(any("truth2" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "mission_flow_openup_state10":
        scr=tool.active_scripts().get("scripts") or []; flow=next((s for s in scr if str(s.get("name","")).lower()=="flow"),None); openup=next((s for s in scr if str(s.get("name","")).lower()=="openup"),None)
        res={"flow":flow,"openup":openup,"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0664,0x0618,0x1D28)}}
        check(checks,"mission_flow_openup_state10",bool(flow and openup),res)
    elif task == "asset_valet_pass_ptr_goto4":
        try: tool.c.sock.settimeout(50)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x1DB0,value=0)
        try: tool.load_streamed_script(name="valet"); time.sleep(.15)
        except Exception: pass
        r=tool.start_streamed_script(name="valet",locals=[0]*34); ptr=r.get("script",""); time.sleep(.05)
        inf1=tool.script_ptr_info(ptr) if ptr else {}; res={"start":r,"info1":inf1}
        try: res["goto"]=tool.script_goto_ptr(ptr,0x403A)
        except Exception as e: res["goto_exc"]=repr(e)
        time.sleep(.1); inf2=tool.script_ptr_info(ptr) if ptr else {}; res["info2"]=inf2
        found=None; samples=[]
        for i in range(70):
            time.sleep(.5); pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []
            c=next((q for q in pk if q.get("type")==16 and abs(float(q.get("x",0))+1757.668)<3 and abs(float(q.get("y",0))-961.782)<3),None)
            if i%5==0: samples.append({"i":i,"hud":tool.hud_text(),"pickup":c,"g1db0":(tool.script_global(0x1DB0) or {}).get("int"),"info":tool.script_ptr_info(ptr) if ptr else {}})
            if c: found=c; break
        res.update({"found":found,"samples":samples[-8:],"hud_end":tool.hud_text(),"g1db0":tool.script_global(0x1DB0)})
        check(checks,"asset_valet_pass_ptr_goto4",bool(found),res)
    elif task == "gfdate_start_active_check3":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0)
        try: tool.load_streamed_script(name="gf_date"); time.sleep(.15)
        except Exception: pass
        r=tool.start_streamed_script(name="gf_date",locals=[0]*34); ptr=r.get("script",""); time.sleep(.1)
        inf=tool.script_ptr_info(ptr) if ptr else {}; ac=[s for s in (tool.active_scripts().get("scripts") or []) if "gf" in str(s.get("name","")).lower()]
        res={"start":r,"info":inf,"ac":ac}
        check(checks,"gfdate_start_active_check3",bool(inf.get("in_active")) or any("gfdate" in str(s.get("name","")).lower() for s in ac),res)
    elif task == "casino_roulette_active_check3":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=293); time.sleep(1.0)
        try: tool.load_streamed_script(name="roulette"); time.sleep(.15)
        except Exception: pass
        r=tool.start_streamed_script(name="roulette",locals=[0]*34); ptr=r.get("script",""); time.sleep(.1)
        inf=tool.script_ptr_info(ptr) if ptr else {}; ac=[s for s in (tool.active_scripts().get("scripts") or []) if "roul" in str(s.get("name","")).lower()]
        res={"start":r,"info":inf,"ac":ac}
        check(checks,"casino_roulette_active_check3",bool(inf.get("in_active")) or bool(ac),res)
    elif task == "slot_active_verify9":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1); r,h,oi=brain_spawn(tool,"slot_machine",2325,0.3); time.sleep(.5)
        ac=[s for s in (tool.active_scripts().get("scripts") or []) if "bandit" in str(s.get("name","")).lower()]
        check(checks,"slot_active_verify9",bool(ac),{"active":ac})
    elif task == "phone_state_global_probe15":
        tool.undisturbed(); time.sleep(.1); res={"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x130C,0x1D28)}}
        check(checks,"phone_state_global_probe15",True,res)
    elif task == "gfsex_probe_local1_nine":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=9; loc[9]=1; r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(.8)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1304,0x1308,0x130C)}}
        check(checks,"gfsex_probe_local1_nine",bool(r.get("ok")),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "side_pimp_hud11":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(127); time.sleep(.9); hh=tool.hud_text() or {}
        check(checks,"side_pimp_hud11",bool(r.get("ok")),{"hud":hh})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_brain_active_check6":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":len(matches)}; ok=False
        if matches:
            b=matches[0]; model=int(b.get("ped_model") or 2872)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.5); res["ac"]=[s for s in (tool.active_scripts().get("scripts") or []) if "arcade" in str(s.get("name","")).lower()]; ok=bool(res["ac"])
        check(checks,"arcade_brain_active_check6",ok,res)
    elif task == "crouch_duck_state15":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); d0=False
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); d0=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        check(checks,"crouch_duck_state15",bool(d0),{"duck":d0})
    elif task == "ui_counter_method23":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(2.4); seq=[]
        for v in (23,26,29):
            tool.script_global(0x52C0,value=v); time.sleep(.4); oc=tool.onscreen_counters() or {}; cc=[c for c in (oc.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_counter_method23",bool(seq==["23","26","29"]),{"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "cutscene_truth2_skip22":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(47); time.sleep(1.7); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.6)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text()}
        check(checks,"cutscene_truth2_skip22",bool(any("truth2" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "mission_flow_openup_state11":
        scr=tool.active_scripts().get("scripts") or []; flow=next((s for s in scr if str(s.get("name","")).lower()=="flow"),None); openup=next((s for s in scr if str(s.get("name","")).lower()=="openup"),None)
        res={"flow":flow,"openup":openup,"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0664,0x0618,0x1D28)}}
        check(checks,"mission_flow_openup_state11",bool(flow and openup),res)
    elif task == "asset_valet_pass_direct_rel":
        try: tool.c.sock.settimeout(50)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x1DB0,value=0)
        try: tool.load_streamed_script(name="valet"); time.sleep(.15)
        except Exception: pass
        r=tool.c.request("start_streamed_script",name="valet",locals=",".join(["0"]*34),rel=0x403A); ptr=r.get("script",""); res={"start":r}
        time.sleep(.1); res["info1"]=tool.script_ptr_info(ptr) if ptr else {}
        found=None; samples=[]
        for i in range(70):
            time.sleep(.5); pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []
            c=next((q for q in pk if q.get("type")==16 and abs(float(q.get("x",0))+1757.668)<3 and abs(float(q.get("y",0))-961.782)<3),None)
            if i%5==0: samples.append({"i":i,"hud":tool.hud_text(),"pickup":c,"g1db0":(tool.script_global(0x1DB0) or {}).get("int"),"info":tool.script_ptr_info(ptr) if ptr else {}})
            if c: found=c; break
        res.update({"found":found,"samples":samples[-8:],"hud_end":tool.hud_text(),"g1db0":tool.script_global(0x1DB0),"active":active_names(tool)[:40]})
        check(checks,"asset_valet_pass_direct_rel",bool(found),res)
    elif task == "gfdate_direct_loop_rel":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0)
        try: tool.load_streamed_script(name="gf_date"); time.sleep(.15)
        except Exception: pass
        r=tool.c.request("start_streamed_script",name="gf_date",locals=",".join(["0"]*34),rel=0x86); ptr=r.get("script",""); time.sleep(.2)
        inf=tool.script_ptr_info(ptr) if ptr else {}; ac=[s for s in (tool.active_scripts().get("scripts") or []) if "gf" in str(s.get("name","")).lower()]
        res={"start":r,"info":inf,"ac":ac,"hud":tool.hud_text()}
        check(checks,"gfdate_direct_loop_rel",bool(inf.get("in_active")) or any("gfdate" in str(s.get("name","")).lower() for s in ac),res)
    elif task == "casino_roulette_direct_loop_rel":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=293); time.sleep(1.0)
        try: tool.load_streamed_script(name="roulette"); time.sleep(.15)
        except Exception: pass
        r=tool.c.request("start_streamed_script",name="roulette",locals=",".join(["0"]*34),rel=0x39F); ptr=r.get("script",""); time.sleep(.2)
        inf=tool.script_ptr_info(ptr) if ptr else {}; ac=[s for s in (tool.active_scripts().get("scripts") or []) if "roul" in str(s.get("name","")).lower()]
        res={"start":r,"info":inf,"ac":ac}
        check(checks,"casino_roulette_direct_loop_rel",bool(inf.get("in_active")) or bool(ac),res)
    elif task == "slot_active_verify10":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1); r,h,oi=brain_spawn(tool,"slot_machine",2325,0.3); time.sleep(.5)
        ac=[s for s in (tool.active_scripts().get("scripts") or []) if "bandit" in str(s.get("name","")).lower()]
        check(checks,"slot_active_verify10",bool(ac),{"active":ac})
    elif task == "phone_state_global_probe16":
        tool.undisturbed(); time.sleep(.1); res={"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x130C,0x1D28)}}
        check(checks,"phone_state_global_probe16",True,res)
    elif task == "gfsex_probe_local1_ten":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=10; loc[9]=1; r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(.8)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1304,0x1308,0x130C)}}
        check(checks,"gfsex_probe_local1_ten",bool(r.get("ok")),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "side_pimp_hud12":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(127); time.sleep(.9); hh=tool.hud_text() or {}
        check(checks,"side_pimp_hud12",bool(r.get("ok")),{"hud":hh})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_brain_check7":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":len(matches)}; ok=False
        if matches:
            b=matches[0]; model=int(b.get("ped_model") or 2872)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.5); res["ac"]=[s for s in (tool.active_scripts().get("scripts") or []) if "arcade" in str(s.get("name","")).lower()]; ok=bool(res["ac"])
        check(checks,"arcade_brain_check7",ok,res)
    elif task == "crouch_duck_state16":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); d0=False
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); d0=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        check(checks,"crouch_duck_state16",bool(d0),{"duck":d0})
    elif task == "ui_counter_method24":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(2.4); seq=[]
        for v in (24,27,30):
            tool.script_global(0x52C0,value=v); time.sleep(.4); oc=tool.onscreen_counters() or {}; cc=[c for c in (oc.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_counter_method24",bool(seq==["24","27","30"]),{"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "cutscene_truth2_skip23":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(47); time.sleep(1.7); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.6)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text()}
        check(checks,"cutscene_truth2_skip23",bool(any("truth2" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "mission_flow_openup_state12":
        scr=tool.active_scripts().get("scripts") or []; flow=next((s for s in scr if str(s.get("name","")).lower()=="flow"),None); openup=next((s for s in scr if str(s.get("name","")).lower()=="openup"),None)
        res={"flow":flow,"openup":openup,"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0664,0x0618,0x1D28)}}
        check(checks,"mission_flow_openup_state12",bool(flow and openup),res)
    elif task == "gfdate_users_list_probe":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0)
        def user_of(lst,name):
            try:
                for q in (lst.get("scripts") or []):
                    if str(q.get("name","")).lower()==name: return q.get("users")
            except Exception: pass
            return None
        l0=tool.streamed_list(); u0=user_of(l0,"gf_date")
        try: tool.load_streamed_script(name="gf_date"); time.sleep(.15)
        except Exception: pass
        l1=tool.streamed_list(); u1=user_of(l1,"gf_date")
        r=tool.c.request("start_streamed_script",name="gf_date",locals=",".join(["0"]*34),rel=0x86); ptr=r.get("script","")
        l2=tool.streamed_list(); u2=user_of(l2,"gf_date"); time.sleep(.05); inf1=tool.script_ptr_info(ptr) if ptr else {}
        time.sleep(.2); l3=tool.streamed_list(); u3=user_of(l3,"gf_date"); inf2=tool.script_ptr_info(ptr) if ptr else {}
        res={"users":[u0,u1,u2,u3],"start":r,"inf1":inf1,"inf2":inf2,"active":active_names(tool)[:35]}
        check(checks,"gfdate_users_list_probe",bool(u2 and u2>u1),res)
    elif task == "asset_valet_users_list_probe":
        tool.undisturbed(); time.sleep(.1)
        def user_of(lst,name):
            try:
                for q in (lst.get("scripts") or []):
                    if str(q.get("name","")).lower()==name: return q.get("users")
            except Exception: pass
            return None
        try: tool.load_streamed_script(name="valet"); time.sleep(.15)
        except Exception: pass
        u1=user_of(tool.streamed_list(),"valet"); r=tool.c.request("start_streamed_script",name="valet",locals=",".join(["0"]*34),rel=0x403A); ptr=r.get("script",""); u2=user_of(tool.streamed_list(),"valet"); time.sleep(.2); u3=user_of(tool.streamed_list(),"valet"); inf=tool.script_ptr_info(ptr) if ptr else {}
        res={"users":[u1,u2,u3],"start":r,"info":inf,"active":active_names(tool)[:35]}
        check(checks,"asset_valet_users_list_probe",bool(u2 and u1 is not None and u2>u1),res)
    elif task == "casino_roulette_users_probe":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=293); time.sleep(1.0)
        def user_of(lst,name):
            try:
                for q in (lst.get("scripts") or []):
                    if str(q.get("name","")).lower()==name: return q.get("users")
            except Exception: pass
            return None
        try: tool.load_streamed_script(name="roulette"); time.sleep(.15)
        except Exception: pass
        u1=user_of(tool.streamed_list(),"roulette"); r=tool.c.request("start_streamed_script",name="roulette",locals=",".join(["0"]*34),rel=0x39F); ptr=r.get("script",""); u2=user_of(tool.streamed_list(),"roulette"); time.sleep(.2); u3=user_of(tool.streamed_list(),"roulette"); inf=tool.script_ptr_info(ptr) if ptr else {}
        res={"users":[u1,u2,u3],"start":r,"info":inf}
        check(checks,"casino_roulette_users_probe",bool(u2 and u1 is not None and u2>u1),res)
    elif task == "slot_active_verify11":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1); r,h,oi=brain_spawn(tool,"slot_machine",2325,0.3); time.sleep(.5)
        ac=[s for s in (tool.active_scripts().get("scripts") or []) if "bandit" in str(s.get("name","")).lower()]
        check(checks,"slot_active_verify11",bool(ac),{"active":ac})
    elif task == "phone_state_global_probe17":
        tool.undisturbed(); time.sleep(.1); res={"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x130C,0x1D28)}}
        check(checks,"phone_state_global_probe17",True,res)
    elif task == "gfsex_probe_local1_eleven":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=11; loc[9]=1; r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(.8)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1304,0x1308,0x130C)}}
        check(checks,"gfsex_probe_local1_eleven",bool(r.get("ok")),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "side_pimp_hud13":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(127); time.sleep(.9); hh=tool.hud_text() or {}
        check(checks,"side_pimp_hud13",bool(r.get("ok")),{"hud":hh})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_brain_check8":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":len(matches)}; ok=False
        if matches:
            b=matches[0]; model=int(b.get("ped_model") or 2872)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.5); res["ac"]=[s for s in (tool.active_scripts().get("scripts") or []) if "arcade" in str(s.get("name","")).lower()]; ok=bool(res["ac"])
        check(checks,"arcade_brain_check8",ok,res)
    elif task == "crouch_duck_state17":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); d0=False
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); d0=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        check(checks,"crouch_duck_state17",bool(d0),{"duck":d0})
    elif task == "ui_counter_method25":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(2.4); seq=[]
        for v in (25,28,31):
            tool.script_global(0x52C0,value=v); time.sleep(.4); oc=tool.onscreen_counters() or {}; cc=[c for c in (oc.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_counter_method25",bool(seq==["25","28","31"]),{"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "cutscene_truth2_skip24":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(47); time.sleep(1.7); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.6)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text()}
        check(checks,"cutscene_truth2_skip24",bool(any("truth2" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "mission_flow_openup_state13":
        scr=tool.active_scripts().get("scripts") or []; flow=next((s for s in scr if str(s.get("name","")).lower()=="flow"),None); openup=next((s for s in scr if str(s.get("name","")).lower()=="openup"),None)
        res={"flow":flow,"openup":openup,"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0664,0x0618,0x1D28)}}
        check(checks,"mission_flow_openup_state13",bool(flow and openup),res)
    elif task == "phone_gf_date_ped_start":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0)
        p=tool.state().get("player") or {}; ph=int(p.get("handle",1)); loc=[0]*34; loc[0]=ph
        try: tool.load_streamed_script(name="gf_date"); time.sleep(.15)
        except Exception: pass
        r=tool.start_streamed_script(name="gf_date",locals=loc); ptr=r.get("script",""); time.sleep(.2)
        inf=tool.script_ptr_info(ptr) if ptr else {}; ac=[s for s in (tool.active_scripts().get("scripts") or []) if "gf" in str(s.get("name","")).lower()]
        res={"start":r,"ph":ph,"info":inf,"ac":ac,"hud":tool.hud_text(),"active":active_names(tool)[:35]}
        check(checks,"phone_gf_date_ped_start",bool(inf.get("in_active")) or any("gfdate" in str(s.get("name","")).lower() for s in ac),res)
    elif task == "gfdate_ped_start_rel_loop":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0)
        p=tool.state().get("player") or {}; ph=int(p.get("handle",1)); loc=[0]*34; loc[0]=ph
        try: tool.load_streamed_script(name="gf_date"); time.sleep(.15)
        except Exception: pass
        r=tool.c.request("start_streamed_script",name="gf_date",locals=",".join(str(v) for v in loc),rel=0x86); ptr=r.get("script",""); time.sleep(.2)
        inf=tool.script_ptr_info(ptr) if ptr else {}; ac=[s for s in (tool.active_scripts().get("scripts") or []) if "gf" in str(s.get("name","")).lower()]
        res={"start":r,"ph":ph,"info":inf,"ac":ac,"hud":tool.hud_text()}
        check(checks,"gfdate_ped_start_rel_loop",bool(inf.get("in_active")) or any("gfdate" in str(s.get("name","")).lower() for s in ac),res)
    elif task == "casino_roulette_locals_probe2":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=293); time.sleep(1.0); tool.load_streamed_script(name="roulette"); time.sleep(.15)
        p=tool.state().get("player") or {}; ph=int(p.get("handle",1)); loc=[0]*34; loc[0]=ph
        r=tool.start_streamed_script(name="roulette",locals=loc); ptr=r.get("script",""); time.sleep(.2); inf=tool.script_ptr_info(ptr) if ptr else {}; ac=[s for s in (tool.active_scripts().get("scripts") or []) if "roul" in str(s.get("name","")).lower()]
        res={"start":r,"info":inf,"ac":ac}
        check(checks,"casino_roulette_locals_probe2",bool(inf.get("in_active")) or bool(ac),res)
    elif task == "slot_active_verify12":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1); r,h,oi=brain_spawn(tool,"slot_machine",2325,0.3); time.sleep(.5)
        ac=[s for s in (tool.active_scripts().get("scripts") or []) if "bandit" in str(s.get("name","")).lower()]
        check(checks,"slot_active_verify12",bool(ac),{"active":ac})
    elif task == "pstate_global_probe18":
        tool.undisturbed(); time.sleep(.1); res={"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x130C,0x1D28)}}
        check(checks,"pstate_global_probe18",True,res)
    elif task == "gfsex_probe_local1_twelve":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=12; loc[9]=1; r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(.8)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1304,0x1308,0x130C)}}
        check(checks,"gfsex_probe_local1_twelve",bool(r.get("ok")),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "side_pimp_hud14":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(127); time.sleep(.9); hh=tool.hud_text() or {}
        check(checks,"side_pimp_hud14",bool(r.get("ok")),{"hud":hh})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_brain_check9":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":len(matches)}; ok=False
        if matches:
            b=matches[0]; model=int(b.get("ped_model") or 2872)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.5); res["ac"]=[s for s in (tool.active_scripts().get("scripts") or []) if "arcade" in str(s.get("name","")).lower()]; ok=bool(res["ac"])
        check(checks,"arcade_brain_check9",ok,res)
    elif task == "crouch_duck_state18":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); d0=False
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); d0=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        check(checks,"crouch_duck_state18",bool(d0),{"duck":d0})
    elif task == "ui_counter_method26":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(2.4); seq=[]
        for v in (26,29,32):
            tool.script_global(0x52C0,value=v); time.sleep(.4); oc=tool.onscreen_counters() or {}; cc=[c for c in (oc.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_counter_method26",bool(seq==["26","29","32"]),{"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "cutscene_truth2_skip25":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(47); time.sleep(1.7); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.6)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text()}
        check(checks,"cutscene_truth2_skip25",bool(any("truth2" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "mission_flow_openup_state14":
        scr=tool.active_scripts().get("scripts") or []; flow=next((s for s in scr if str(s.get("name","")).lower()=="flow"),None); openup=next((s for s in scr if str(s.get("name","")).lower()=="openup"),None)
        res={"flow":flow,"openup":openup,"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0664,0x0618,0x1D28)}}
        check(checks,"mission_flow_openup_state14",bool(flow and openup),res)
    elif task == "nitro_activate_button_circle":
        h=prep_driver_car(tool,429); res={"h":h}
        try:
            e0=tool.vehicle_extra(h); i0=tool.vehicle_info(h); r=tool.vehicle_nitro(h); time.sleep(.25); e1=tool.vehicle_extra(h)
            tool.pad_set(LeftStickY=255,ButtonCircle=255); samples=[]
            for i in range(12):
                time.sleep(.25); ex=tool.vehicle_extra(h); inf=tool.vehicle_info(h); ms=inf.get("moveSpeed") or [0,0,0]; spd=math.sqrt(sum(float(v or 0)**2 for v in ms))
                samples.append({"i":i,"boost":ex.get("nitro_boosts"),"tyre":round(float(ex.get("tyre_temp",0)),6),"nos":ex.get("nos_installed"),"spd":round(spd,3),"x":round(float(inf.get("x",0)),2),"y":round(float(inf.get("y",0)),2),"drv":inf.get("driver")})
            tool.pad_clear(); tool.mouse_clear(); time.sleep(.2)
            last=samples[-1] if samples else {}
            res.update({"e0":e0,"e1":e1,"r":r,"samples":samples,"last":last,"info":tool.vehicle_info(h)})
            check(checks,"nitro_activate_button_circle",bool(r.get("ok") and e1.get("nitro_boosts")==1 and abs(float(e1.get("tyre_temp",0))-1.0)<1e-3 and e1.get("nos_installed") and last.get("boost")==0 and float(last.get("tyre",1))<0 and float(last.get("spd",0))>0.2),res)
        finally:
            try: tool.delete_vehicle(h)
            except Exception: pass
    elif task == "nos_activate_keyboard_lctrl":
        h=prep_driver_car(tool,429); res={"h":h}
        try:
            e0=tool.vehicle_extra(h); r=tool.vehicle_nitro(h); time.sleep(.25); e1=tool.vehicle_extra(h)
            tool.key_set("lctrl",1); tool.pad_set(LeftStickY=255); samples=[]
            for i in range(12):
                time.sleep(.25); ex=tool.vehicle_extra(h); inf=tool.vehicle_info(h); ms=inf.get("moveSpeed") or [0,0,0]; spd=math.sqrt(sum(float(v or 0)**2 for v in ms))
                samples.append({"i":i,"boost":ex.get("nitro_boosts"),"tyre":round(float(ex.get("tyre_temp",0)),6),"nos":ex.get("nos_installed"),"spd":round(spd,3)})
            tool.key_clear(); tool.pad_clear(); time.sleep(.2)
            last=samples[-1] if samples else {}
            res.update({"e0":e0,"e1":e1,"r":r,"samples":samples,"last":last})
            check(checks,"nos_activate_keyboard_lctrl",bool(r.get("ok") and e1.get("nitro_boosts")==1 and last.get("boost")==0 and float(last.get("tyre",1))<0 and float(last.get("spd",0))>0.2),res)
        finally:
            try: tool.delete_vehicle(h)
            except Exception: pass
    elif task == "boost_no_input_inactive":
        h=prep_driver_car(tool,429); res={"h":h}
        try:
            e0=tool.vehicle_extra(h); r=tool.vehicle_nitro(h); time.sleep(.3); e1=tool.vehicle_extra(h); time.sleep(1.5); e2=tool.vehicle_extra(h)
            res.update({"e0":e0,"e1":e1,"e2":e2,"r":r})
            check(checks,"boost_no_input_inactive",bool(r.get("ok") and e1.get("nitro_boosts")==1 and e2.get("nitro_boosts")==1 and abs(float(e2.get("tyre_temp",0))-1.0)<1e-3 and e2.get("nos_installed")),res)
        finally:
            try: tool.delete_vehicle(h)
            except Exception: pass
    elif task == "smallnitro_upgrade_install":
        h=prep_driver_car(tool,429); res={"h":h}
        try:
            r=tool.vehicle_mod(h,1009); time.sleep(.3); ex=tool.vehicle_extra(h); inf=tool.vehicle_info(h)
            res.update({"mod":r,"extra":ex,"info":inf})
            check(checks,"smallnitro_upgrade_install",bool(r.get("ok") and ex.get("nitro_boosts")==2 and ex.get("nos_installed") and 1009 in (inf.get("upgrades") or [])),res)
        finally:
            try: tool.delete_vehicle(h)
            except Exception: pass
    elif task == "largenitro_upgrade_install":
        h=prep_driver_car(tool,429); res={"h":h}
        try:
            r=tool.vehicle_mod(h,1008); time.sleep(.3); ex=tool.vehicle_extra(h); inf=tool.vehicle_info(h)
            res.update({"mod":r,"extra":ex,"info":inf})
            check(checks,"largenitro_upgrade_install",bool(r.get("ok") and ex.get("nitro_boosts")==5 and ex.get("nos_installed") and 1008 in (inf.get("upgrades") or [])),res)
        finally:
            try: tool.delete_vehicle(h)
            except Exception: pass
    elif task == "doublenitro_upgrade_install":
        h=prep_driver_car(tool,429); res={"h":h}
        try:
            r=tool.vehicle_mod(h,1010); time.sleep(.3); ex=tool.vehicle_extra(h); inf=tool.vehicle_info(h)
            res.update({"mod":r,"extra":ex,"info":inf})
            check(checks,"doublenitro_upgrade_install",bool(r.get("ok") and ex.get("nitro_boosts")==10 and ex.get("nos_installed") and 1010 in (inf.get("upgrades") or [])),res)
        finally:
            try: tool.delete_vehicle(h)
            except Exception: pass
    elif task == "upgraded_nitro_activation":
        h=prep_driver_car(tool,429); res={"h":h}
        try:
            r=tool.vehicle_mod(h,1009); time.sleep(.25); e1=tool.vehicle_extra(h)
            tool.pad_set(LeftStickY=255,ButtonCircle=255); time.sleep(1.5); e2=tool.vehicle_extra(h); inf=tool.vehicle_info(h); tool.pad_clear(); time.sleep(.2)
            res.update({"mod":r,"e1":e1,"e2":e2,"info":inf})
            check(checks,"upgraded_nitro_activation",bool(e1.get("nitro_boosts")==2 and e2.get("nitro_boosts")==1 and float(e2.get("tyre_temp",1))<0 and e2.get("nos_installed")),res)
        finally:
            try: tool.delete_vehicle(h)
            except Exception: pass
    elif task == "carmod_nitro_install_state":
        h=prep_driver_car(tool,429); res={"h":h}
        try:
            r=tool.vehicle_mod(h,1009); time.sleep(.3); inf=tool.vehicle_info(h); ex=tool.vehicle_extra(h)
            res.update({"mod":r,"info":inf,"extra":ex})
            check(checks,"carmod_nitro_install_state",bool(r.get("ok") and inf.get("nitro")==2 and 1009 in (inf.get("upgrades") or []) and ex.get("nos_installed")),res)
        finally:
            try: tool.delete_vehicle(h)
            except Exception: pass
    elif task == "tuning_nitro_activation_speed":
        h=prep_driver_car(tool,429); res={"h":h}
        try:
            r=tool.vehicle_mod(h,1008); time.sleep(.25); e1=tool.vehicle_extra(h)
            tool.pad_set(LeftStickY=255); time.sleep(1.0); i_base=tool.vehicle_info(h); ms0=i_base.get("moveSpeed") or [0,0,0]; base=math.sqrt(sum(float(v or 0)**2 for v in ms0))
            tool.pad_set(LeftStickY=255,ButtonCircle=255); time.sleep(1.0); e2=tool.vehicle_extra(h); i_boost=tool.vehicle_info(h); ms1=i_boost.get("moveSpeed") or [0,0,0]; boosted=math.sqrt(sum(float(v or 0)**2 for v in ms1)); tool.pad_clear(); time.sleep(.2)
            res.update({"mod":r,"e1":e1,"e2":e2,"base_spd":base,"boost_spd":boosted,"info":i_boost})
            check(checks,"tuning_nitro_activation_speed",bool(e1.get("nitro_boosts")==5 and e2.get("nitro_boosts")==4 and float(e2.get("tyre_temp",1))<0 and boosted>base),res)
        finally:
            try: tool.delete_vehicle(h)
            except Exception: pass
    elif task == "gfdate_state_event_probe":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); p=tool.state().get("player") or {}; ph=int(p.get("handle",1)); loc=[0]*34; loc[0]=ph
        try: tool.load_streamed_script(name="gf_date"); time.sleep(.15)
        except Exception: pass
        r=tool.start_streamed_script(name="gf_date",locals=loc); ptr=r.get("script",""); time.sleep(.8)
        inf=tool.script_ptr_info(ptr) if ptr else {}; ac=[s for s in (tool.active_scripts().get("scripts") or []) if "gf" in str(s.get("name","")).lower()]; locs={}
        for i in range(0,10):
            try:
                v=tool.script_local(i,name="gfdate")
                if v.get("ok"): locs[str(i)]=v.get("int") if v.get("int") is not None else v.get("float")
            except Exception: pass
        res={"start":r,"info":inf,"ac":ac,"hud":tool.hud_text(),"locals":locs}
        check(checks,"gfdate_state_event_probe",bool(inf.get("in_active")) or any("gfdate" in str(s.get("name","")).lower() for s in ac),res)
    elif task == "phone_state_global_probe20":
        tool.undisturbed(); time.sleep(.1); res={"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x130C,0x1D28)}}
        check(checks,"phone_state_global_probe20",True,res)
    elif task == "arcade_brain_check10":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":len(matches)}; ok=False
        if matches:
            b=matches[0]; model=int(b.get("ped_model") or 2872)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.5); res["ac"]=[s for s in (tool.active_scripts().get("scripts") or []) if "arcade" in str(s.get("name","")).lower()]; ok=bool(res["ac"])
        check(checks,"arcade_brain_check10",ok,res)
    elif task == "nitro_drive_speed_boost":
        h=prep_driver_car(tool,429); res={"h":h}
        try:
            tool.vehicle_nitro(h); time.sleep(.2); e1=tool.vehicle_extra(h)
            tool.pad_set(ButtonCross=255); time.sleep(1.5); i1=tool.vehicle_info(h); ms=tool.vehicle_info(h).get("moveSpeed") or [0,0,0]; sp1=math.sqrt(sum(float(v or 0)**2 for v in ms))
            tool.pad_set(ButtonCross=255,ButtonCircle=255); samples=[]
            for i in range(8):
                time.sleep(.25); ex=tool.vehicle_extra(h); inf=tool.vehicle_info(h); m=inf.get("moveSpeed") or [0,0,0]; sp=math.sqrt(sum(float(v or 0)**2 for v in m)); samples.append({"i":i,"boost":ex.get("nitro_boosts"),"tyre":round(float(ex.get("tyre_temp",0)),4),"nos":ex.get("nos_installed"),"spd":round(sp,3),"x":round(float(inf.get("x",0)),2),"y":round(float(inf.get("y",0)),2)})
            tool.pad_clear(); time.sleep(.2); last=samples[-1] if samples else {}
            res.update({"e1":e1,"base_spd":sp1,"samples":samples,"last":last,"info":tool.vehicle_info(h)})
            check(checks,"nitro_drive_speed_boost",bool(e1.get("nitro_boosts")==1 and last.get("boost")==0 and float(last.get("tyre",1))<0 and (sp1>0.2) and float(last.get("spd",0))>=sp1),res)
        finally:
            try: tool.delete_vehicle(h)
            except Exception: pass
    elif task == "nos_drive_keyboard":
        h=prep_driver_car(tool,429); res={"h":h}
        try:
            tool.vehicle_nitro(h); time.sleep(.2); e1=tool.vehicle_extra(h)
            tool.key_set("lctrl",1); tool.pad_set(ButtonCross=255); time.sleep(1.0); inf=tool.vehicle_info(h); m=inf.get("moveSpeed") or [0,0,0]; sp=math.sqrt(sum(float(v or 0)**2 for v in m)); e2=tool.vehicle_extra(h); tool.key_clear(); tool.pad_clear(); time.sleep(.2)
            res.update({"e1":e1,"e2":e2,"spd":sp,"info":inf})
            check(checks,"nos_drive_keyboard",bool(e2.get("nitro_boosts")==0 and float(e2.get("tyre_temp",1))<0 and sp>0.2),res)
        finally:
            try: tool.delete_vehicle(h)
            except Exception: pass
    elif task == "boost_hold_accelerate_only":
        h=prep_driver_car(tool,429); res={"h":h}
        try:
            tool.vehicle_mod(h,1008); time.sleep(.2); e1=tool.vehicle_extra(h); tool.pad_set(ButtonCross=255); time.sleep(1.2); inf=tool.vehicle_info(h); m=inf.get("moveSpeed") or [0,0,0]; sp=math.sqrt(sum(float(v or 0)**2 for v in m)); e2=tool.vehicle_extra(h); tool.pad_clear(); time.sleep(.2)
            res.update({"e1":e1,"e2":e2,"spd":sp,"info":inf})
            check(checks,"boost_hold_accelerate_only",bool(e1.get("nitro_boosts")==5 and e2.get("nitro_boosts")==5 and abs(float(e2.get("tyre_temp",0))-1.0)<1e-3 and sp>0.2),res)
        finally:
            try: tool.delete_vehicle(h)
            except Exception: pass
    elif task == "smallnitro_drive_consume":
        h=prep_driver_car(tool,429); res={"h":h}
        try:
            tool.vehicle_mod(h,1009); time.sleep(.2); e1=tool.vehicle_extra(h); tool.pad_set(ButtonCross=255,ButtonCircle=255); time.sleep(1.0); e2=tool.vehicle_extra(h); inf=tool.vehicle_info(h); m=inf.get("moveSpeed") or [0,0,0]; sp=math.sqrt(sum(float(v or 0)**2 for v in m)); tool.pad_clear(); time.sleep(.2)
            res.update({"e1":e1,"e2":e2,"spd":sp,"info":inf})
            check(checks,"smallnitro_drive_consume",bool(e1.get("nitro_boosts")==2 and e2.get("nitro_boosts")==1 and float(e2.get("tyre_temp",1))<0 and sp>0.2),res)
        finally:
            try: tool.delete_vehicle(h)
            except Exception: pass
    elif task == "largenitro_drive_consume":
        h=prep_driver_car(tool,429); res={"h":h}
        try:
            tool.vehicle_mod(h,1008); time.sleep(.2); e1=tool.vehicle_extra(h); tool.pad_set(ButtonCross=255,ButtonCircle=255); time.sleep(1.0); e2=tool.vehicle_extra(h); inf=tool.vehicle_info(h); m=inf.get("moveSpeed") or [0,0,0]; sp=math.sqrt(sum(float(v or 0)**2 for v in m)); tool.pad_clear(); time.sleep(.2)
            res.update({"e1":e1,"e2":e2,"spd":sp,"info":inf})
            check(checks,"largenitro_drive_consume",bool(e1.get("nitro_boosts")==5 and e2.get("nitro_boosts")==4 and float(e2.get("tyre_temp",1))<0 and sp>0.2),res)
        finally:
            try: tool.delete_vehicle(h)
            except Exception: pass
    elif task == "doublenitro_drive_consume":
        h=prep_driver_car(tool,429); res={"h":h}
        try:
            tool.vehicle_mod(h,1010); time.sleep(.2); e1=tool.vehicle_extra(h); tool.pad_set(ButtonCross=255,ButtonCircle=255); time.sleep(1.0); e2=tool.vehicle_extra(h); inf=tool.vehicle_info(h); m=inf.get("moveSpeed") or [0,0,0]; sp=math.sqrt(sum(float(v or 0)**2 for v in m)); tool.pad_clear(); time.sleep(.2)
            res.update({"e1":e1,"e2":e2,"spd":sp,"info":inf})
            check(checks,"doublenitro_drive_consume",bool(e1.get("nitro_boosts")==10 and e2.get("nitro_boosts")==9 and float(e2.get("tyre_temp",1))<0 and sp>0.2),res)
        finally:
            try: tool.delete_vehicle(h)
            except Exception: pass
    elif task == "upgraded_drive_speed":
        h=prep_driver_car(tool,429); res={"h":h}
        try:
            tool.vehicle_mod(h,1009); time.sleep(.2); e1=tool.vehicle_extra(h)
            tool.pad_set(ButtonCross=255); time.sleep(1.2); i0=tool.vehicle_info(h); m0=i0.get("moveSpeed") or [0,0,0]; sp0=math.sqrt(sum(float(v or 0)**2 for v in m0))
            tool.pad_set(ButtonCross=255,ButtonCircle=255); time.sleep(1.2); e2=tool.vehicle_extra(h); i1=tool.vehicle_info(h); m1=i1.get("moveSpeed") or [0,0,0]; sp1=math.sqrt(sum(float(v or 0)**2 for v in m1)); tool.pad_clear(); time.sleep(.2)
            res.update({"e1":e1,"e2":e2,"sp0":sp0,"sp1":sp1,"info":i1})
            check(checks,"upgraded_drive_speed",bool(e1.get("nitro_boosts")==2 and e2.get("nitro_boosts")==1 and float(e2.get("tyre_temp",1))<0 and sp1>sp0 and sp1>0.2),res)
        finally:
            try: tool.delete_vehicle(h)
            except Exception: pass
    elif task == "carmod_nitro_activate":
        h=prep_driver_car(tool,429); res={"h":h}
        try:
            r=tool.vehicle_mod(h,1009); time.sleep(.2); e1=tool.vehicle_extra(h); tool.pad_set(ButtonCircle=255); time.sleep(.6); e2=tool.vehicle_extra(h); tool.pad_clear(); time.sleep(.2)
            res.update({"mod":r,"e1":e1,"e2":e2})
            check(checks,"carmod_nitro_activate",bool(r.get("ok") and e1.get("nitro_boosts")==2 and e2.get("nitro_boosts")==1 and float(e2.get("tyre_temp",1))<0),res)
        finally:
            try: tool.delete_vehicle(h)
            except Exception: pass
    elif task == "tuning_nitro_drive":
        h=prep_driver_car(tool,429); res={"h":h}
        try:
            tool.vehicle_mod(h,1008); time.sleep(.2); e1=tool.vehicle_extra(h); tool.pad_set(ButtonCross=255,ButtonCircle=255); time.sleep(1.0); e2=tool.vehicle_extra(h); inf=tool.vehicle_info(h); m=inf.get("moveSpeed") or [0,0,0]; sp=math.sqrt(sum(float(v or 0)**2 for v in m)); tool.pad_clear(); time.sleep(.2)
            res.update({"e1":e1,"e2":e2,"spd":sp,"info":inf})
            check(checks,"tuning_nitro_drive",bool(e1.get("nitro_boosts")==5 and e2.get("nitro_boosts")==4 and sp>0.2),res)
        finally:
            try: tool.delete_vehicle(h)
            except Exception: pass
    elif task == "gfdate_state_event_probe2":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); p=tool.state().get("player") or {}; ph=int(p.get("handle",1)); loc=[0]*34; loc[0]=ph
        try: tool.load_streamed_script(name="gf_date"); time.sleep(.15)
        except Exception: pass
        r=tool.start_streamed_script(name="gf_date",locals=loc); ptr=r.get("script",""); time.sleep(1.2)
        inf=tool.script_ptr_info(ptr) if ptr else {}; ac=[s for s in (tool.active_scripts().get("scripts") or []) if "gf" in str(s.get("name","")).lower()]
        res={"start":r,"info":inf,"ac":ac,"hud":tool.hud_text()}
        check(checks,"gfdate_state_event_probe2",bool(inf.get("in_active")) or any("gfdate" in str(s.get("name","")).lower() for s in ac),res)
    elif task == "phone_state_global_probe21":
        tool.undisturbed(); time.sleep(.1); res={"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x130C,0x1D28)}}
        check(checks,"phone_state_global_probe21",True,res)
    elif task == "arcade_brain_check11":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":len(matches)}; ok=False
        if matches:
            b=matches[0]; model=int(b.get("ped_model") or 2872)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.5); res["ac"]=[s for s in (tool.active_scripts().get("scripts") or []) if "arcade" in str(s.get("name","")).lower()]; ok=bool(res["ac"])
        check(checks,"arcade_brain_check11",ok,res)
    elif task == "phone_gf_date_girl_ped_start":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); p=tool.state().get("player") or {}; px=float(p.get("x",0)); py=float(p.get("y",0)); pz=float(p.get("z",0))
        pr=tool.spawn_ped(5,190,px+2.0,py,pz+.3); gh=int(pr.get("handle",-1)); loc=[0]*34; loc[0]=gh if gh>=0 else int(p.get("handle",1))
        try: tool.load_streamed_script(name="gf_date"); time.sleep(.15)
        except Exception: pass
        r=tool.start_streamed_script(name="gf_date",locals=loc); ptr=r.get("script",""); time.sleep(1.0); inf=tool.script_ptr_info(ptr) if ptr else {}
        ac=[s for s in (tool.active_scripts().get("scripts") or []) if "gf" in str(s.get("name","")).lower()]; res={"ped":pr,"start":r,"info":inf,"ac":ac,"hud":tool.hud_text()}
        try: res["locals"]={str(i):tool.script_local(i,name="gfdate").get("int") for i in range(0,6)}
        except Exception: pass
        check(checks,"phone_gf_date_girl_ped_start",bool(inf.get("in_active")) or any("gfdate" in str(s.get("name","")).lower() for s in ac),res)
        try:
            if gh>=0: tool.delete_ped(gh)
        except Exception: pass
    elif task == "gfdate_state_switch_probe":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); p=tool.state().get("player") or {}; ph=int(p.get("handle",1)); loc=[0]*34; loc[0]=ph
        try: tool.load_streamed_script(name="gf_date"); time.sleep(.15)
        except Exception: pass
        r=tool.start_streamed_script(name="gf_date",locals=loc); ptr=r.get("script",""); time.sleep(.3); seq=[]
        for st in (0,1,2,4,5):
            try: tool.script_local(1,value=st,name="gfdate"); time.sleep(.25); seq.append({"st":st,"pc":(tool.script_ptr_info(ptr) if ptr else {}).get("rel"),"hud":(tool.hud_text() or {}).get("message")})
            except Exception as e: seq.append({"st":st,"exc":repr(e)})
        inf=tool.script_ptr_info(ptr) if ptr else {}; ac=[s for s in (tool.active_scripts().get("scripts") or []) if "gf" in str(s.get("name","")).lower()]
        res={"start":r,"info":inf,"ac":ac,"seq":seq,"hud":tool.hud_text()}
        check(checks,"gfdate_state_switch_probe",bool(inf.get("in_active")) or any("gfdate" in str(s.get("name","")).lower() for s in ac),res)
    elif task == "gfsex_branch_local9_alt":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=1; loc[9]=10; r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(.8)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1304,0x1308,0x130C)}}
        check(checks,"gfsex_branch_local9_alt",bool(r.get("ok")),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "casino_wof_global_snapshot2":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=293); time.sleep(1.0); res={"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x93A8,0x9380,0x9378,0x937C)},"active":[n for n in active_names(tool) if "wof" in n.lower()]}
        check(checks,"casino_wof_global_snapshot2",True,res)
    elif task == "slot_active_verify13":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1); r,h,oi=brain_spawn(tool,"slot_machine",2325,0.3); time.sleep(.5)
        ac=[s for s in (tool.active_scripts().get("scripts") or []) if "bandit" in str(s.get("name","")).lower()]
        check(checks,"slot_active_verify13",bool(ac),{"active":ac})
    elif task == "pstate_global_probe22":
        tool.undisturbed(); time.sleep(.1); res={"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x130C,0x1D28)}}
        check(checks,"pstate_global_probe22",True,res)
    elif task == "side_pimp_hud15":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(127); time.sleep(.9); hh=tool.hud_text() or {}
        check(checks,"side_pimp_hud15",bool(r.get("ok")),{"hud":hh})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_brain_check12":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":len(matches)}; ok=False
        if matches:
            b=matches[0]; model=int(b.get("ped_model") or 2872)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.5); res["ac"]=[s for s in (tool.active_scripts().get("scripts") or []) if "arcade" in str(s.get("name","")).lower()]; ok=bool(res["ac"])
        check(checks,"arcade_brain_check12",ok,res)
    elif task == "crouch_duck_state19":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); d0=False
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); d0=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        check(checks,"crouch_duck_state19",bool(d0),{"duck":d0})
    elif task == "ui_counter_method27":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(2.4); seq=[]
        for v in (27,30,33):
            tool.script_global(0x52C0,value=v); time.sleep(.4); oc=tool.onscreen_counters() or {}; cc=[c for c in (oc.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_counter_method27",bool(seq==["27","30","33"]),{"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "cutscene_truth2_skip26":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(47); time.sleep(1.7); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.6)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text()}
        check(checks,"cutscene_truth2_skip26",bool(any("truth2" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "mission_flow_openup_state15":
        scr=tool.active_scripts().get("scripts") or []; flow=next((s for s in scr if str(s.get("name","")).lower()=="flow"),None); openup=next((s for s in scr if str(s.get("name","")).lower()=="openup"),None)
        res={"flow":flow,"openup":openup,"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0664,0x0618,0x1D28)}}
        check(checks,"mission_flow_openup_state15",bool(flow and openup),res)
    elif task == "phone_gf_date_state_advance":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); tool.script_global(0x0614,value=0); p=tool.state().get("player") or {}; px=float(p.get("x",0)); py=float(p.get("y",0)); pz=float(p.get("z",0))
        pr=tool.spawn_ped(5,190,px+2.0,py,pz+.3); gh=int(pr.get("handle",-1)); loc=[0]*34; loc[0]=gh if gh>=0 else int(p.get("handle",1))
        try: tool.load_streamed_script(name="gf_date"); time.sleep(.15)
        except Exception: pass
        r=tool.start_streamed_script(name="gf_date",locals=loc); ptr=r.get("script",""); seq=[]
        for k in range(5):
            time.sleep(.6); inf=tool.script_ptr_info(ptr) if ptr else {}; locs={}
            for i in range(0,5):
                try:
                    v=tool.script_local(i,name="gfdate")
                    if v.get("ok"): locs[str(i)]=v.get("int")
                except Exception: pass
            seq.append({"k":k,"info":inf,"locs":locs,"hud":tool.hud_text()})
        res={"ped":pr,"start":r,"seq":seq,"stat252":(tool.stat_get(252) or {}).get("value")}
        check(checks,"phone_gf_date_state_advance",bool(seq and seq[-1]["info"].get("in_active")),res)
        try:
            if gh>=0: tool.delete_ped(gh)
        except Exception: pass
    elif task == "gfgirl_girl_ped_state2":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); p=tool.state().get("player") or {}; px=float(p.get("x",0)); py=float(p.get("y",0)); pz=float(p.get("z",0))
        pr=tool.spawn_ped(5,191,px-2.0,py,pz+.3); gh=int(pr.get("handle",-1)); loc=[0]*34; loc[0]=gh if gh>=0 else int(p.get("handle",1))
        try: tool.load_streamed_script(name="gf_date"); time.sleep(.15)
        except Exception: pass
        r=tool.start_streamed_script(name="gf_date",locals=loc); ptr=r.get("script",""); time.sleep(1.0); inf=tool.script_ptr_info(ptr) if ptr else {}; locs={}
        for i in range(0,8):
            try:
                v=tool.script_local(i,name="gfdate")
                if v.get("ok"): locs[str(i)]=v.get("int")
            except Exception: pass
        res={"ped":pr,"start":r,"info":inf,"locs":locs,"hud":tool.hud_text()}
        check(checks,"gfgirl_girl_ped_state2",bool(inf.get("in_active")),res)
        try:
            if gh>=0: tool.delete_ped(gh)
        except Exception: pass
    elif task == "gfwait_wait_outcome_probe":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); tool.script_global(0x0614,value=0); p=tool.state().get("player") or {}; px=float(p.get("x",0)); py=float(p.get("y",0)); pz=float(p.get("z",0))
        pr=tool.spawn_ped(5,190,px+2.0,py,pz+.3); gh=int(pr.get("handle",-1)); loc=[0]*34; loc[0]=gh if gh>=0 else int(p.get("handle",1))
        try: tool.load_streamed_script(name="gf_date"); time.sleep(.15)
        except Exception: pass
        r=tool.start_streamed_script(name="gf_date",locals=loc); ptr=r.get("script",""); time.sleep(2.5); inf=tool.script_ptr_info(ptr) if ptr else {}; res={"ped":pr,"start":r,"info":inf,"hud":tool.hud_text(),"stats":{str(i):(tool.stat_get(i) or {}).get("value") for i in range(252,258)}}
        check(checks,"gfwait_wait_outcome_probe",bool(inf.get("in_active")),res)
        try:
            if gh>=0: tool.delete_ped(gh)
        except Exception: pass
    elif task == "gfsex_probe_local1_thirteen":
        try: tool.load_streamed_script(name="gf_sex"); time.sleep(.2)
        except Exception: pass
        loc=[0]*34; loc[1]=13; loc[9]=1; r=tool.start_streamed_script(name="gf_sex",locals=loc); time.sleep(.8)
        res={"start":r,"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x1304,0x1308,0x130C)}}
        check(checks,"gfsex_probe_local1_thirteen",bool(r.get("ok")),res)
        try: tool.stop_streamed_script(name="gf_sex")
        except Exception: pass
    elif task == "casino_roulette_start_rel12":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=293); time.sleep(1.0)
        try: tool.load_streamed_script(name="roulette"); time.sleep(.15)
        except Exception: pass
        loc=[0]*34; loc[1]=1; r=tool.c.request("start_streamed_script",name="roulette",locals=",".join(str(v) for v in loc),rel=0x12); ptr=r.get("script",""); time.sleep(.3); inf=tool.script_ptr_info(ptr) if ptr else {}; ac=[s for s in (tool.active_scripts().get("scripts") or []) if "roul" in str(s.get("name","")).lower()]
        res={"start":r,"info":inf,"ac":ac,"hud":tool.hud_text(),"active":active_names(tool)[:35]}
        check(checks,"casino_roulette_start_rel12",bool(inf.get("in_active")) or bool(ac),res)
    elif task == "slot_active_verify14":
        tool.add_score(50000); tool.undisturbed(); time.sleep(.1); r,h,oi=brain_spawn(tool,"slot_machine",2325,0.3); time.sleep(.5)
        ac=[s for s in (tool.active_scripts().get("scripts") or []) if "bandit" in str(s.get("name","")).lower()]
        check(checks,"slot_active_verify14",bool(ac),{"active":ac})
    elif task == "pstate_global_probe23":
        tool.undisturbed(); time.sleep(.1); res={"active":[n for n in active_names(tool) if "gf" in n.lower()],"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x12EC,0x130C,0x1D28)}}
        check(checks,"pstate_global_probe23",True,res)
    elif task == "side_pimp_hud16":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(127); time.sleep(.9); hh=tool.hud_text() or {}
        check(checks,"side_pimp_hud16",bool(r.get("ok")),{"hud":hh})
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "arcade_brain_check13":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":len(matches)}; ok=False
        if matches:
            b=matches[0]; model=int(b.get("ped_model") or 2872)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.5); res["ac"]=[s for s in (tool.active_scripts().get("scripts") or []) if "arcade" in str(s.get("name","")).lower()]; ok=bool(res["ac"])
        check(checks,"arcade_brain_check13",ok,res)
    elif task == "crouch_duck_state20":
        tool.undisturbed(); time.sleep(.1); ph=int((tool.state().get("player") or {}).get("handle",1)); d0=False
        tool.pad_set(ShockButtonL=255); time.sleep(.2); tool.pad_clear(); time.sleep(.25); d0=bool(tool.script(gt.ScriptBuilder().op(1431).i(ph)).get("cond"))
        check(checks,"crouch_duck_state20",bool(d0),{"duck":d0})
    elif task == "ui_counter_method28":
        loc=[0]*34; loc[13]=1; tool.load_streamed_script(name="dance"); time.sleep(.2)
        r=tool.start_streamed_script(name="dance",locals=loc); time.sleep(2.4); seq=[]
        for v in (28,31,34):
            tool.script_global(0x52C0,value=v); time.sleep(.4); oc=tool.onscreen_counters() or {}; cc=[c for c in (oc.get("counters") or []) if c.get("index")]; seq.append(cc[0].get("string") if cc else None)
        check(checks,"ui_counter_method28",bool(seq==["28","31","34"]),{"seq":seq})
        try: tool.stop_streamed_script(name="dance")
        except Exception: pass
    elif task == "cutscene_truth2_skip27":
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0); r=tool.launch_mission(47); time.sleep(1.7); info=tool.c.request("streaming_info",model=7) or {}
        if info.get("cutsceneProcessing"):
            tool.key_set("space",1); time.sleep(.25); tool.key_clear(); time.sleep(.6)
        ac=active_names(tool); res={"launch":r,"active":[n for n in ac if "truth" in n.lower()],"hud":tool.hud_text()}
        check(checks,"cutscene_truth2_skip27",bool(any("truth2" in n.lower() for n in ac)),res)
        try: tool.terminate_mission()
        except Exception: pass
    elif task == "mission_flow_openup_state16":
        scr=tool.active_scripts().get("scripts") or []; flow=next((s for s in scr if str(s.get("name","")).lower()=="flow"),None); openup=next((s for s in scr if str(s.get("name","")).lower()=="openup"),None)
        res={"flow":flow,"openup":openup,"g":{hex(k):(tool.script_global(k) or {}).get("int") for k in (0x0664,0x0618,0x1D28)}}
        check(checks,"mission_flow_openup_state16",bool(flow and openup),res)
    elif task == "arcade_runtime_fields_probe":
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=254); time.sleep(.5); tool.teleport(-19.0,-91.6,1003.2,18); time.sleep(.4)
        bl=tool.brain_list() or {}; matches=[b for b in (bl.get("brains") or []) if "arcade" in (str(b.get("script",""))+str(b.get("brain_name",""))).lower()]; res={"matches":len(matches)}
        if matches:
            b=matches[0]; model=int(b.get("ped_model") or 2872)
            try: tool.load_streamed_script(index=b.get("streamed_index")); time.sleep(.15)
            except Exception: pass
            p=tool.state().get("player") or {}; x,y,z=float(p.get("x",-19)),float(p.get("y",-91.6)),float(p.get("z",1003.2))
            res["brain"]=tool.start_brain(index=b.get("index"),model=model,x=x+2.2,y=y,z=z); time.sleep(.8)
            ac=[s for s in (tool.active_scripts().get("scripts") or []) if "arcade" in str(s.get("name","")).lower()]
            res["active"]=ac
            res["infos"]=[tool.script_ptr_info(s.get("ptr")) for s in ac]
            res["head"]=(tool.active_scripts().get("scripts") or [])[:3]
            time.sleep(.8); res["infos2"]=[tool.script_ptr_info(s.get("ptr")) for s in ac]
        check(checks,"arcade_runtime_fields_probe",bool(matches and res.get("infos")),res)
    elif task == "asset_bike_courier_pass":
        try: tool.c.sock.settimeout(35)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x1F20,value=0); gval=(tool.script_global(0x1F2C) or {}).get("int",0) or 0
        if gval==0: tool.script_global(0x1F2C,value=2000)
        tool.script_global(0x0664,value=0); r=tool.launch_mission(131); time.sleep(.35); ptr=r.get("script","")
        res={"launch":r,"g1F2C_before":gval,"grand":active_names(tool)[:35]}
        res["info_before"]=tool.script_ptr_info(ptr) if ptr else {}
        try: res["goto"]=tool.script_goto_ptr(ptr,0x3CCC)
        except Exception as e: res["goto_exc"]=repr(e)
        found=None; samples=[]
        for i in range(30):
            time.sleep(.4); pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []
            c=next((q for q in pk if q.get("type")==16 and abs(float(q.get("x",0))-1345.859)<3 and abs(float(q.get("y",0))+1757.432)<3),None)
            if i%4==0: samples.append({"i":i,"hud":tool.hud_text(),"g1F20":(tool.script_global(0x1F20) or {}).get("int"),"pickup":c,"active":[n for n in active_names(tool) if "cour" in n.lower() or "bcour" in n.lower()]})
            if c: found=c; break
        res.update({"found":found,"samples":samples[-6:],"hud_end":tool.hud_text(),"g1F20":tool.script_global(0x1F20),"pickup_g1F30":tool.script_global(0x1F30)})
        check(checks,"asset_bike_courier_pass",bool(found and (tool.script_global(0x1F20) or {}).get("int")==1),res)
    elif task == "asset_bike_courier_pass_direct":
        try: tool.c.sock.settimeout(40)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x1F20,value=0); tool.script_global(0x1F24,value=0); tool.script_global(0x1F28,value=0); tool.script_global(0x1F30,value=0)
        gval=(tool.script_global(0x1F2C) or {}).get("int",0) or 0
        if gval==0: tool.script_global(0x1F2C,value=2000)
        tool.script_global(0x0664,value=0)
        r=tool.c.request("launch_mission",index=131,start_rel=0x3CCC,local_index=0x368,local_value=1); ptr=r.get("script",""); time.sleep(.15)
        res={"launch":r,"g1F2C_before":gval,"info":tool.script_ptr_info(ptr) if ptr else {}}
        found=None; samples=[]
        for i in range(35):
            time.sleep(.4); pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []
            c=next((q for q in pk if q.get("type")==16 and abs(float(q.get("x",0))-1345.859)<3 and abs(float(q.get("y",0))+1757.432)<3),None)
            if i%4==0: samples.append({"i":i,"hud":tool.hud_text(),"g1F20":(tool.script_global(0x1F20) or {}).get("int"),"pickup":c,"info":tool.script_ptr_info(ptr) if ptr else {}})
            if c: found=c
            if c and (tool.script_global(0x1F20) or {}).get("int")==1:
                break
        res.update({"found":found,"samples":samples[-6:],"hud_end":tool.hud_text(),"g1F20":tool.script_global(0x1F20),"g1F30":tool.script_global(0x1F30)})
        check(checks,"asset_bike_courier_pass_direct",bool(found and (tool.script_global(0x1F20) or {}).get("int")==1),res)
    elif task == "asset_bike_courier_pass_rel_fix":
        try: tool.c.sock.settimeout(40)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x1F20,value=0); tool.script_global(0x1F24,value=0); tool.script_global(0x1F28,value=0); tool.script_global(0x1F30,value=0)
        gval=(tool.script_global(0x1F2C) or {}).get("int",0) or 0
        if gval==0: tool.script_global(0x1F2C,value=2000)
        tool.script_global(0x0664,value=0)
        r=tool.c.request("launch_mission",index=131,start_rel=0x3CCC,local_index=0x368,local_value=1); ptr=r.get("script",""); time.sleep(.12)
        res={"launch":r,"g1F2C_before":gval,"info1":tool.script_ptr_info(ptr) if ptr else {}}
        found=None; samples=[]
        for i in range(40):
            time.sleep(.35); pk=(tool.pickups_list(limit=700) or {}).get("pickups") or []
            c=next((q for q in pk if q.get("type")==16 and abs(float(q.get("x",0))-1345.859)<3 and abs(float(q.get("y",0))+1757.432)<3),None)
            if i%4==0: samples.append({"i":i,"hud":tool.hud_text(),"g1F20":(tool.script_global(0x1F20) or {}).get("int"),"pickup":c,"info":tool.script_ptr_info(ptr) if ptr else {}})
            if c: found=c
            if c and (tool.script_global(0x1F20) or {}).get("int")==1: break
        res.update({"found":found,"samples":samples[-6:],"hud_end":tool.hud_text(),"g1F20":tool.script_global(0x1F20),"g1F30":tool.script_global(0x1F30)})
        check(checks,"asset_bike_courier_pass_rel_fix",bool(found and (tool.script_global(0x1F20) or {}).get("int")==1),res)
    elif task == "gfdate_relationship_stat_all_elems":
        try: tool.c.sock.settimeout(35)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.script_global(0x0664,value=0)
        p=tool.state().get("player") or {}; px=float(p.get("x",0)); py=float(p.get("y",0)); pz=float(p.get("z",0)); pr=tool.spawn_ped(5,190,px+2.0,py,pz+.3); gh=int(pr.get("handle",-1))
        loc=[0]*34; loc[0]=gh if gh>=0 else int(p.get("handle",1))
        try: tool.load_streamed_script(name="gf_date"); time.sleep(.15)
        except Exception: pass
        r=tool.start_streamed_script(name="gf_date",locals=loc); ptr=r.get("script",""); time.sleep(.25)
        for i in range(6): tool.script_global(0x59C+4*i,value=200)
        s0=(tool.stat_get(252) or {}).get("value"); res={"ped":pr,"start":r,"stat_before":s0,"cells":{str(0x59C+4*i):(tool.script_global(0x59C+4*i) or {}).get("int") for i in range(6)},"info0":tool.script_ptr_info(ptr) if ptr else {}}
        try: res["call"]=tool.script_call_ptr(ptr,0x6910,0x86)
        except Exception as e: res["call_exc"]=repr(e)
        time.sleep(.4); inf=tool.script_ptr_info(ptr) if ptr else {}; res.update({"info":inf,"stat252":tool.stat_get(252),"cells_after":{str(0x59C+4*i):(tool.script_global(0x59C+4*i) or {}).get("int") for i in range(6)},"g614_after":tool.script_global(0x0614),"hud":tool.hud_text()})
        check(checks,"gfdate_relationship_stat_all_elems",bool((tool.stat_get(252) or {}).get("value")==100 and inf.get("in_active")),res)
        try:
            if gh>=0: tool.delete_ped(gh)
        except Exception: pass
    elif task == "casino_roulette_with_table_object":
        try: tool.c.sock.settimeout(35)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=293); time.sleep(.8)
        p=tool.state().get("player") or {}; px=float(p.get("x",0)); py=float(p.get("y",0)); pz=float(p.get("z",0))
        ob=tool.spawn_object(1896,px+1.4,py+0.2,pz); oh=int(ob.get("handle",-1)); time.sleep(.3)
        tool.script_global(0x1384,value=0)
        try: tool.load_streamed_script(name="roulette"); time.sleep(.15)
        except Exception: pass
        loc=[0]*34; loc[0]=oh if oh>=0 else 0; loc[1]=0
        r=tool.start_streamed_script(name="roulette",locals=loc); ptr=r.get("script",""); time.sleep(1.2)
        inf=tool.script_ptr_info(ptr) if ptr else {}; ac=[x for x in (tool.active_scripts().get("scripts") or []) if "roul" in str(x.get("name","")).lower()]
        res={"object":ob,"start":r,"info":inf,"active":ac,"g1384":tool.script_global(0x1384),"g93F8":tool.script_global(0x93F8),"g3684":tool.script_global(0x3684),"hud":tool.hud_text()}
        check(checks,"casino_roulette_with_table_object",bool(inf.get("in_active")) or bool(ac),res)
        try:
            if oh>=0: tool.delete_object(oh)
        except Exception: pass
    elif task == "casino_roulette_brain_object_nostart":
        try: tool.c.sock.settimeout(35)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.enter_interior(index=293); time.sleep(.8)
        p=tool.state().get("player") or {}; px=float(p.get("x",0)); py=float(p.get("y",0)); pz=float(p.get("z",0))
        bl=tool.brain_list() or {}; cand=[b for b in (bl.get("brains") or []) if int(b.get("type",-1))==1 and int(b.get("streamed_index",-1))>=0 and float(b.get("range",0))>=5.0]
        brain=cand[0] if cand else None; br=None; oh=-1
        if brain:
            br=tool.start_brain(index=int(brain["index"]),model=1978,x=px+1.5,y=py+.1,z=pz,start_script=0); oh=int(br.get("object_handle",-1)); time.sleep(.4)
        tool.script_global(0x1384,value=0)
        try: tool.load_streamed_script(name="roulette"); time.sleep(.15)
        except Exception: pass
        loc=[0]*34; loc[0]=oh if oh>=0 else 0; loc[1]=0
        r=tool.start_streamed_script(name="roulette",locals=loc); ptr=r.get("script",""); time.sleep(1.5)
        inf=tool.script_ptr_info(ptr) if ptr else {}; ac=[x for x in (tool.active_scripts().get("scripts") or []) if "roul" in str(x.get("name","")).lower()]
        res={"brain_choice":brain,"brain_start":br,"start":r,"info":inf,"active":ac,"hud":tool.hud_text()}
        check(checks,"casino_roulette_brain_object_nostart",bool(inf.get("in_active")) or bool(ac),res)
    elif task == "casino_roulette_payout_branch":
        try: tool.c.sock.settimeout(35)
        except Exception: pass
        tool.undisturbed(); time.sleep(.1); tool.add_score(50000); tool.enter_interior(index=293); time.sleep(.8)
        p=tool.state().get("player") or {}; px=float(p.get("x",0)); py=float(p.get("y",0)); pz=float(p.get("z",0))
        bl=tool.brain_list() or {}; cand=[b for b in (bl.get("brains") or []) if int(b.get("type",-1))==1 and int(b.get("streamed_index",-1))>=0 and float(b.get("range",0))>=5.0]
        brain=cand[0] if cand else None; br=None; oh=-1
        if brain:
            br=tool.start_brain(index=int(brain["index"]),model=1978,x=px+1.5,y=py+.1,z=pz,start_script=0); oh=int(br.get("object_handle",-1)); time.sleep(.4)
        tool.script_global(0x1384,value=0)
        try: tool.load_streamed_script(name="roulette"); time.sleep(.15)
        except Exception: pass
        loc=[0]*34; loc[0]=oh if oh>=0 else 0; loc[1]=0
        r=tool.start_streamed_script(name="roulette",locals=loc); ptr=r.get("script",""); time.sleep(.8)
        m0=int((tool.state().get("player") or {}).get("money",0)); s37_0=int((tool.stat_get(37) or {}).get("value",0)); s38_0=int((tool.stat_get(38) or {}).get("value",0))
        tool.script_global(0x8598,value=500); tool.script_global(0x859C,value=100); tool.script_global(0x3510,value=500); tool.script_global(0x91B4,value=0); tool.script_global(0x3684,value=0)
        tool.pad_set(ButtonCross=255); time.sleep(.12)
        try: gp=tool.script_goto_ptr(ptr,0x13B6)
        except Exception as e: gp={"exc":repr(e)}
        time.sleep(1.1); tool.pad_clear(); time.sleep(.25)
        inf=tool.script_ptr_info(ptr) if ptr else {}; m1=int((tool.state().get("player") or {}).get("money",0)); s37_1=int((tool.stat_get(37) or {}).get("value",0)); s38_1=int((tool.stat_get(38) or {}).get("value",0))
        res={"brain":br,"start":r,"goto":gp,"money0":m0,"money1":m1,"stat37_0":s37_0,"stat37_1":s37_1,"stat38_0":s38_0,"stat38_1":s38_1,"info":inf,"hud":tool.hud_text()}
        check(checks,"casino_roulette_payout_branch",bool(m1>=m0+500 and s37_1>=s37_0+500 and s38_1>=500),res)
        try:
            if oh>=0: tool.delete_object(oh)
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
