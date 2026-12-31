#!/usr/bin/env python3
"""User-addition verification batch (12 lanes):
- weed plantation burn mission TRUTH2 (44 grassplant weed objects destroyed)
- RC Goblin magnet pick-up/drop in ZERO4 (plank and bomb)
- armed RC vehicles RC Baron / RC Tiger firing and damaging targets
- driving, boat, bike and flying school first-lesson triggers/controls
- all four Ammu-Nation shooting ranges (pistol rounds and live firing)
- Packer rising rear platform lifting a car and Dumper bed raising/lowering
"""
from __future__ import annotations
import argparse, json, math, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_overlooks import DEFAULT_DLL, DEFAULT_GAME, DEFAULT_RUNTIME, launch

PLANTS = [
    (-1062.1, -1631.7, 75.3), (-1052.3, -1631.7, 75.3), (-1042.4, -1631.7, 75.3),
    (-1032.6, -1631.7, 75.3), (-1023.1, -1631.7, 75.3), (-1062.1, -1622.2, 75.3),
    (-1052.3, -1622.2, 75.3), (-1042.4, -1622.2, 75.3), (-1032.6, -1622.2, 75.3),
    (-1023.1, -1622.2, 75.3), (-991.92, -1703.1, 75.3), (-982.38, -1703.1, 75.3),
    (-991.92, -1693.6, 75.3), (-982.38, -1693.6, 75.3), (-991.92, -1684.1, 75.3),
    (-982.38, -1684.1, 75.3), (-1011.8, -1667.6, 75.3), (-1011.8, -1658.1, 75.3),
    (-1011.8, -1648.7, 75.3), (-1000.7, -1667.6, 75.3), (-1000.7, -1658.1, 75.3),
    (-1000.7, -1648.7, 75.3), (-1011.8, -1672.3, 75.3), (-991.92, -1688.8, 75.3),
    (-982.38, -1688.8, 75.3), (-982.38, -1698.2, 75.3), (-991.92, -1698.2, 75.3),
    (-982.38, -1707.7, 75.3), (-1011.8, -1662.8, 75.3), (-1000.7, -1672.3, 75.3),
    (-1011.8, -1653.4, 75.3), (-1032.6, -1636.3, 75.3), (-1052.3, -1636.3, 75.3),
    (-1042.4, -1636.3, 75.3), (-1062.1, -1626.8, 75.3), (-991.92, -1707.7, 75.3),
    (-1023.1, -1626.8, 75.3), (-1000.7, -1662.8, 75.3), (-1000.7, -1653.4, 75.3),
    (-1032.6, -1626.8, 75.3), (-1042.4, -1626.8, 75.3), (-1052.3, -1626.8, 75.3),
    (-1062.1, -1636.3, 75.3), (-1023.1, -1636.3, 75.3),
]

def check(checks, name, ok, detail=None):
    checks.append({"name": name, "ok": bool(ok), "detail": detail})
    print(json.dumps({"check": name, "ok": bool(ok), "detail": detail}, ensure_ascii=False)[:1200], flush=True)

def obj_handle(e):
    return (int(e.get("slot", 0)) << 8) | int(e.get("ref", 0))

def active_pc(tool, name):
    for s in tool.active_scripts().get("scripts", []):
        if s.get("name") == name:
            try:
                return int(s.get("pc"), 16) - int(s.get("base"), 16)
            except Exception:
                return -1
    return None

def skip_cutscene(tool, max_s=8.0):
    seen = False; end = time.time() + max_s
    while time.time() < end:
        try:
            cp = bool(tool.c.request("streaming_info", model=7).get("cutsceneProcessing"))
        except Exception:
            cp = False
        if cp:
            seen = True
            tool.key_set("space", 1); time.sleep(.25); tool.key_clear(); time.sleep(.25)
        else:
            if seen: break
            time.sleep(.15)
    tool.key_clear()
    return seen

def plant_destroyed(tool, x, y, z):
    sb = gt.ScriptBuilder().op(0x716).f(x).f(y).f(z).f(1.0).i(-201).i(0).i(1)
    return bool(tool.script(sb).get("cond"))

def obj_attached(tool, handle):
    return bool(tool.script(gt.ScriptBuilder().op(0x685).i(handle)).get("cond"))

def globals_get(tool, ids):
    return {hex(i): (tool.script_global(i) or {}).get("int") for i in ids}

def poll_capture(tool, seconds, press_key=None, cond=None, interval=.5):
    log = []; end = time.time() + seconds; t0 = time.time()
    while time.time() < end:
        if press_key:
            try: tool.key_set(press_key, 1); time.sleep(.10); tool.key_clear()
            except Exception: pass
        time.sleep(interval)
        st = tool.state(); p = st.get("player") or {}
        h = tool.hud_text(); hh = tool.hud_help()
        v = p.get("vehicle"); vm = v.get("model") if isinstance(v, dict) else None
        rec = {"t": round(time.time()-t0, 1), "vehicle": vm, "pos": [round(p.get("x", 0), 2), round(p.get("y", 0), 2), round(p.get("z", 0), 2)],
               "hud": h.get("message"), "help": hh.get("message"), "big": h.get("big")}
        log.append(rec)
        if cond and cond(rec, tool): break
    return log

# ---------------------------------------------------------------------------
# Weed plantation burn mission TRUTH2
# ---------------------------------------------------------------------------
def task_weed_burn(tool, checks):
    r = tool.launch_mission(47); time.sleep(.5)
    check(checks, "truth2_launch", bool(r.get("ok")), r)
    skip_cutscene(tool, 8.0); time.sleep(1.0)
    tool.set_health(500); time.sleep(.2)
    w = (tool.state().get("player") or {}).get("weapon") or {}
    check(checks, "truth2_flamethrower_given", w.get("type") == 37 and (w.get("total") or 0) >= 3000, {"weapon": w})
    # Stream the whole field around its centre, then burn every weed object with the game's fire system
    tool.teleport(-1015.0, -1655.0, 75.6, 0); time.sleep(2.0)
    for (x, y, z) in PLANTS:
        tool.fire_spawn(x, y, z + 0.4, 1.0)
    time.sleep(12.0)
    destroyed = 0; remaining = []
    for i, (x, y, z) in enumerate(PLANTS):
        ok = plant_destroyed(tool, x, y, z)
        if ok: destroyed += 1
        else: remaining.append(i)
    check(checks, "truth2_all_44_weeds_destroyed", destroyed == len(PLANTS), {"destroyed": destroyed, "total": len(PLANTS), "remaining": remaining})
    active = "truth2" in [s.get("name") for s in tool.active_scripts().get("scripts", [])]
    check(checks, "truth2_mission_active", active, {"active": active, "hud": tool.hud_text(), "timer_global": globals_get(tool, (0x6D90,))})

# ---------------------------------------------------------------------------
# ZERO4 RC Goblin magnet pick-up / drop
# ---------------------------------------------------------------------------
def pick_drop_zero4(tool, checks, mode):
    nv = tool.nearby_vehicles(-973.0, 1077.0, 1345.0, radius=80.0, limit=64)
    cands = [e for e in nv.get("entities", []) if int(e.get("model", 0)) == 501] if nv.get("ok") else []
    if not cands:
        check(checks, f"zero4_{mode}_goblin_found", False, nv); return
    g = min(cands, key=lambda e: abs(float(e.get("x", 0)) + 973.7) + abs(float(e.get("y", 0)) - 1077.2))
    goblin = obj_handle(g)
    no = tool.nearby_objects(-973.0, 1068.0, 1344.0, radius=40.0, limit=80)
    objs = no.get("objects", []) if no.get("ok") else []
    want = 2937 if mode == "plank" else 1636
    cands = [e for e in objs if int(e.get("model", 0)) == want]
    check(checks, f"zero4_{mode}_object_found", bool(cands), {"model": want, "objects": objs[:12]})
    if not cands: return
    # the y=1064 plank is the one that can be picked from above; pick first by y for planks
    target = min(cands, key=lambda e: float(e.get("y", 0))) if mode == "plank" else min(cands, key=lambda e: float(e.get("distance", 0)))
    ox, oy, oz = float(target["x"]), float(target["y"]), float(target["z"])
    oh = obj_handle(target)
    before = tool.object_info(oh)
    lift = 1.8 if mode == "plank" else 1.3
    tool.vehicle_teleport(goblin, ox, oy, oz + lift, 90.0); time.sleep(.45)
    tool.pad_set(ButtonCircle=255); time.sleep(.30); tool.pad_clear(); time.sleep(.55)
    att1 = obj_attached(tool, oh)
    mid = tool.object_info(oh)
    check(checks, f"zero4_{mode}_picked_up", att1, {"target": {"model": target.get("model"), "x": ox, "y": oy, "z": oz}, "before": before, "after": mid})
    if not att1: return
    tool.vehicle_teleport(goblin, ox + 4.0, oy, oz + 5.0, 90.0); time.sleep(.55)
    g3 = tool.vehicle_info(goblin); carry = tool.object_info(oh); still = obj_attached(tool, oh)
    follow_ok = bool(carry.get("valid") and abs(float(carry.get("x", 0)) - float(g3.get("x", 0))) < 2.5 and abs(float(carry.get("z", 0)) - (float(g3.get("z", 0)) - 1.2)) < 2.5)
    check(checks, f"zero4_{mode}_carried_with_goblin", still and follow_ok, {"goblin": {k: g3.get(k) for k in ("x","y","z")}, "object": carry, "attached": still})
    tool.pad_set(ButtonCircle=255); time.sleep(.30); tool.pad_clear(); time.sleep(.55)
    att_drop = obj_attached(tool, oh); drop = tool.object_info(oh)
    tool.vehicle_teleport(goblin, ox + 9.0, oy, oz + 9.0, 90.0); time.sleep(.55)
    att_after = obj_attached(tool, oh)
    drop_ok = (not att_drop) and (not att_after)
    if mode == "plank":
        drop_ok = drop_ok and bool(drop.get("valid"))
    check(checks, f"zero4_{mode}_dropped", drop_ok, {"attached_after_drop": att_drop, "drop_object": drop, "attached_after_move": att_after})

def task_rc_goblin(tool, checks):
    r = tool.launch_mission(74); time.sleep(.5)
    skip_cutscene(tool, 6.0); time.sleep(1.2)
    tool.pad_set(ButtonCross=255); time.sleep(2.5); tool.pad_clear(); time.sleep(.5)
    rem = False; t0 = time.time()
    while time.time() - t0 < 10:
        try: rem = bool(tool.script(gt.ScriptBuilder().op(0x241).i(0)).get("cond"))
        except Exception: rem = False
        if rem: break
        time.sleep(.3)
    check(checks, "zero4_remote_mode", rem, {"launch": r, "remote": rem, "seconds": round(time.time()-t0, 2), "help": tool.hud_help()})
    if not rem: return
    pick_drop_zero4(tool, checks, "plank")
    pick_drop_zero4(tool, checks, "bomb")

# ---------------------------------------------------------------------------
# Armed RC vehicles: RC Baron and RC Tiger
# ---------------------------------------------------------------------------
def task_rc_guns(tool, checks):
    st = tool.state().get("player") or {}
    bx, by, bz = float(st.get("x", 2495)), float(st.get("y", -1670)), float(st.get("z", 13.3))
    tool.script(gt.ScriptBuilder().op(0x48A).i(0).op(0x4D6).i(0)); time.sleep(.1)
    results = []
    for model, name in ((464, "rc_baron"), (564, "rc_tiger")):
        v = tool.spawn_vehicle(model, bx + 2.0, by, bz + .8, 0.0); h = v.get("handle", -1); time.sleep(.4)
        tgt = tool.spawn_vehicle(411, bx + 2.0, by + 6.0, bz + .8, 0.0); th = tgt.get("handle", -1); time.sleep(.4)
        tool.script(gt.ScriptBuilder().op(0x519).i(th).i(1).op(0x519).i(h).i(1)); time.sleep(.15)
        tool.vehicle_teleport(h, bx + 2.0, by, bz + .8, 0.0); time.sleep(.2)
        ti0 = tool.vehicle_info(th); rc0 = tool.vehicle_info(h)
        rc = tool.script(gt.ScriptBuilder().op(0x715).i(0).i(h)); time.sleep(.4)
        rem = bool(tool.script(gt.ScriptBuilder().op(0x241).i(0)).get("cond"))
        if model == 464:
            tool.pad_set(LeftShoulder1=255); time.sleep(1.5); tool.pad_clear(); time.sleep(.15)
            if tool.vehicle_info(th).get("health") == ti0.get("health"):
                tool.pad_set(ButtonCircle=255); time.sleep(1.2); tool.pad_clear(); time.sleep(.15)
        else:
            for _ in range(12):
                tool.pad_set(ButtonCircle=255); time.sleep(.07); tool.pad_clear(); time.sleep(.10)
        time.sleep(.35)
        ti1 = tool.vehicle_info(th); rc1 = tool.vehicle_info(h)
        h0 = ti0.get("health"); h1 = ti1.get("health")
        damaged = bool((ti0.get("valid") and not ti1.get("valid")) or (h0 is not None and h1 is not None and float(h1) < float(h0) - .5))
        results.append({"model": model, "spawn_ok": bool(v.get("ok") and h >= 0 and tgt.get("ok")), "remote": bool(rc.get("ok") and rem),
                        "damaged": damaged, "target_health": [h0, h1], "target_valid": ti1.get("valid"),
                        "selected_weapon": rc0.get("selected_weapon"), "last_shot": rc1.get("last_shot"), "player_alive": bool(tool.state().get("player"))})
        for x in (th, h):
            if x >= 0:
                try: tool.delete_vehicle(x)
                except Exception: pass
    check(checks, "rc_armed_vehicles_fire", all(r["spawn_ok"] and r["remote"] and r["damaged"] and r["player_alive"] for r in results), {"results": results})

# ---------------------------------------------------------------------------
# Schools: driving, boat, bike, flying first lessons
# ---------------------------------------------------------------------------
def task_school_drive(tool, checks):
    e = tool.enter_interior(index=231); time.sleep(.7)
    tool.script_global(0x510C, value=1)
    r = tool.launch_mission(71); time.sleep(1.8)
    # select and start the first driving-school lesson; retry until the school car appears
    for attempt in range(6):
        tool.pad_set(DPadRight=255); time.sleep(.15); tool.pad_clear(); time.sleep(.35)
        tool.pad_set(ButtonCross=255); time.sleep(.18); tool.pad_clear(); time.sleep(1.0)
        pchk = tool.state().get("player") or {}
        vm = (pchk.get("vehicle") or {}).get("model") if isinstance(pchk.get("vehicle"), dict) else None
        if vm == 411:
            break
    time.sleep(1.2)
    st0 = tool.state(); p0 = st0.get("player") or {}; h0 = tool.hud_text()
    v0 = p0.get("vehicle") if isinstance(p0.get("vehicle"), dict) else {}
    try:
        tool.key_set("W", 1); time.sleep(2.2); tool.key_clear()
    except Exception: pass
    time.sleep(.4)
    st1 = tool.state(); p1 = st1.get("player") or {}; h1 = tool.hud_text()
    v1 = p1.get("vehicle") if isinstance(p1.get("vehicle"), dict) else {}
    active = active_pc(tool, "dskool") is not None
    ok = bool(r.get("ok") and e.get("ok") and v0.get("model") == 411 and (h0.get("message") or any(h0.get("big") or [])) and active)
    check(checks, "school_driving_first_lesson", ok, {"launch": r, "enter_ok": e.get("ok"), "vehicle0": v0, "vehicle1": v1,
          "hud0": h0, "hud1": h1, "dskool_pc": active_pc(tool, "dskool"), "active": active, "globals": globals_get(tool, (0x00D4,0x03DC,0x510C))})

def task_school_fly(tool, checks):
    tool.script_global(0x1E88, value=1)
    r = tool.launch_mission(83); time.sleep(.5)
    tool.pad_set(ButtonCross=255); time.sleep(.15); tool.pad_clear(); time.sleep(.6)
    tool.pad_set(DPadRight=255); time.sleep(.15); tool.pad_clear(); time.sleep(.6)
    tool.pad_set(ButtonCross=255); time.sleep(.15); tool.pad_clear(); time.sleep(2.5)
    st0 = tool.state(); p0 = st0.get("player") or {}; h0 = tool.hud_text()
    v0 = p0.get("vehicle") if isinstance(p0.get("vehicle"), dict) else {}
    try:
        tool.key_set("W", 1); time.sleep(2.5); tool.key_clear()
    except Exception: pass
    time.sleep(.4)
    st1 = tool.state(); p1 = st1.get("player") or {}; h1 = tool.hud_text()
    v1 = p1.get("vehicle") if isinstance(p1.get("vehicle"), dict) else {}
    moved = abs(float(v1.get("x", 0)) - float(v0.get("x", 0)))
    ok = bool(r.get("ok") and v0.get("model") == 476 and (h0.get("message") or "") and moved > 5.0 and active_pc(tool, "desert5") is not None)
    check(checks, "school_flying_first_lesson", ok, {"launch": r, "vehicle0": v0, "vehicle1": v1, "hud0": h0, "hud1": h1,
          "moved_x": round(moved, 1), "desert5_pc": active_pc(tool, "desert5")})

def task_school_boat(tool, checks):
    r = tool.launch_mission(119); time.sleep(.3)
    log0 = poll_capture(tool, 8.0, press_key="space",
                        cond=lambda rec, t: rec.get("vehicle") == 472 and bool(rec.get("hud")), interval=.5)
    p0 = tool.state().get("player") or {}; v0 = p0.get("vehicle") if isinstance(p0.get("vehicle"), dict) else {}
    try:
        tool.key_set("W", 1); time.sleep(3.0); tool.key_clear()
    except Exception: pass
    time.sleep(.3)
    p1 = tool.state().get("player") or {}; v1 = p1.get("vehicle") if isinstance(p1.get("vehicle"), dict) else {}
    moved = abs(float(v1.get("x", 0)) - float(v0.get("x", 0)))
    seen_hud = any(rec.get("hud") or rec.get("help") for rec in log0)
    ok = bool(r.get("ok") and v0.get("model") == 472 and seen_hud and moved > 5.0 and active_pc(tool, "boat") is not None)
    check(checks, "school_boat_first_lesson", ok, {"launch": r, "vehicle0": v0, "vehicle1": v1, "moved_x": round(moved, 1), "log_tail": log0[-3:], "boat_pc": active_pc(tool, "boat")})

def task_school_bike(tool, checks):
    r = tool.launch_mission(120); time.sleep(.3)
    log0 = poll_capture(tool, 8.0, press_key="space",
                        cond=lambda rec, t: rec.get("vehicle") == 581 and bool(rec.get("hud")), interval=.5)
    p0 = tool.state().get("player") or {}; v0 = p0.get("vehicle") if isinstance(p0.get("vehicle"), dict) else {}
    pc0 = active_pc(tool, "bskool"); h0 = tool.hud_text()
    try:
        tool.key_set("W", 1); tool.key_set("S", 1); time.sleep(1.0); tool.key_clear()
    except Exception: pass
    time.sleep(.5)
    pc1 = active_pc(tool, "bskool"); h1 = tool.hud_text(); p1 = tool.state().get("player") or {}
    started = bool(pc1 is not None and pc1 != pc0)
    ok = bool(r.get("ok") and v0.get("model") == 581 and (h0.get("message") or "") and started)
    check(checks, "school_bike_first_maneuver", ok, {"launch": r, "vehicle0": v0, "hud0": h0, "pc0": pc0, "pc1": pc1, "hud1": h1, "player_after": p1, "log_tail": log0[-3:]})

# ---------------------------------------------------------------------------
# Ammu-Nation shooting ranges (two ranges per lane)
# ---------------------------------------------------------------------------
RANGES = {
    0: (325, 1, (286.165, -30.959, 1000.516)),
    1: (338, 4, (301.888, -77.259, 1000.523)),
    2: (339, 6, (306.488, -141.905, 1003.055)),
    3: (340, 7, (307.092, -159.220, 998.601)),
}

def task_ranges(tool, checks, ids):
    results = []
    for idx in ids:
        entry, area, coord = RANGES[idx]
        e = tool.enter_interior(index=entry); time.sleep(.7)
        tool.teleport(coord[0], coord[1], coord[2], area); time.sleep(.7)
        tool.script_global(0x1D20, value=idx); time.sleep(.1)
        r = tool.launch_mission(113); time.sleep(.4)
        time.sleep(25.0)
        p0 = tool.state().get("player") or {}; w0 = p0.get("weapon") or {}
        h0 = tool.hud_text()
        shots = []; changed = False
        for _ in range(5):
            tool.pad_set(ButtonCircle=255); time.sleep(.35); tool.pad_clear(); time.sleep(.35)
            w = ((tool.state().get("player") or {}).get("weapon") or {})
            shots.append({"clip": w.get("clip"), "total": w.get("total")})
            if w.get("type") == 22 and w0.get("type") == 22 and (w.get("clip") != w0.get("clip") or w.get("total") != w0.get("total")):
                changed = True; break
        h1 = tool.hud_text()
        results.append({"range": idx, "enter": e, "launch": r, "weapon0": w0, "weapon_shots": shots,
                        "hud0": h0, "hud1": h1, "pc": active_pc(tool, "shrange"),
                        "ok": bool(e.get("ok") and r.get("ok") and w0.get("type") == 22 and changed)})
        try: tool.terminate_mission()
        except Exception: pass
        time.sleep(.4)
    check(checks, f"shooting_ranges_{'_'.join(map(str, ids))}", all(r["ok"] for r in results), {"ranges": results})

# ---------------------------------------------------------------------------
# Packer rising rear platform and Dumper bed
# ---------------------------------------------------------------------------
def task_truck_packer(tool, checks):
    st = tool.state().get("player") or {}
    bx, by, bz = float(st.get("x", 2495)), float(st.get("y", -1670)), float(st.get("z", 13.3))
    v = tool.spawn_vehicle(443, bx + 4.0, by, bz + .6, 0.0); h = v.get("handle", -1); time.sleep(.6)
    if not (v.get("ok") and h >= 0):
        check(checks, "packer_platform", False, v); return
    tool.script(gt.ScriptBuilder().op(0x8A4).i(h).f(0.0)); time.sleep(.3)
    v0 = tool.vehicle_info(h); tx, ty, tz = float(v0["x"]), float(v0["y"]), float(v0["z"])
    c = tool.spawn_vehicle(411, tx, ty - 2.0, tz + 2.0, 0.0); ch = c.get("handle", -1); time.sleep(.6)
    z0 = float(tool.vehicle_info(ch).get("z", 0))
    tool.script(gt.ScriptBuilder().op(0x8A4).i(h).f(1.0)); time.sleep(1.0)
    v1 = tool.vehicle_info(h); c1 = tool.vehicle_info(ch)
    z1 = float(c1.get("z", 0))
    tool.script(gt.ScriptBuilder().op(0x8A4).i(h).f(0.0)); time.sleep(.9)
    v2 = tool.vehicle_info(h); c2 = tool.vehicle_info(ch)
    z2 = float(c2.get("z", 0))
    results = {"truck": {k: v0.get(k) for k in ("x","y","z","suspension")}, "suspension": [v0.get("suspension"), v1.get("suspension"), v2.get("suspension")],
               "car_z": [round(z0, 3), round(z1, 3), round(z2, 3)], "lift": round(z1 - z0, 3), "car_after": c2}
    ok = bool(v.get("ok") and results["suspension"][1] and results["suspension"][1] > 0 and results["suspension"][2] == 0 and abs(z1 - z0) > 0.2)
    check(checks, "packer_platform_lifts_car", ok, results)
    try: tool.delete_vehicle(ch); tool.delete_vehicle(h)
    except Exception: pass

def task_truck_dumper(tool, checks):
    st = tool.state().get("player") or {}
    bx, by, bz = float(st.get("x", 2495)), float(st.get("y", -1670)), float(st.get("z", 13.3))
    v = tool.spawn_vehicle(406, bx + 4.0, by, bz + .6, 0.0); h = v.get("handle", -1); time.sleep(.6)
    if not (v.get("ok") and h >= 0):
        check(checks, "dumper_bed", False, v); return
    tool.script(gt.ScriptBuilder().op(0x8A4).i(h).f(0.0)); time.sleep(.3)
    v0 = tool.vehicle_info(h); tx, ty, tz = float(v0["x"]), float(v0["y"]), float(v0["z"])
    trials = []
    for dy in (-4.0, -2.0, 0.0):
        c = tool.spawn_vehicle(411, tx, ty + dy, tz + 2.0, 0.0); ch = c.get("handle", -1); time.sleep(.5)
        c0 = tool.vehicle_info(ch)
        tool.script(gt.ScriptBuilder().op(0x8A4).i(h).f(1.0)); time.sleep(.9)
        c1 = tool.vehicle_info(ch); v1 = tool.vehicle_info(h)
        tool.script(gt.ScriptBuilder().op(0x8A4).i(h).f(0.0)); time.sleep(.9)
        c2 = tool.vehicle_info(ch); v2 = tool.vehicle_info(h)
        moved = abs(float(c1.get("z", 0)) - float(c0.get("z", 0))) + abs(float(c1.get("y", 0)) - float(c0.get("y", 0))) + abs(float(c1.get("x", 0)) - float(c0.get("x", 0)))
        trials.append({"dy": dy, "car_z": [c0.get("z"), c1.get("z"), c2.get("z")], "car_pos": [(c0.get("x"),c0.get("y")), (c1.get("x"),c1.get("y")), (c2.get("x"),c2.get("y"))],
                       "suspension": [v0.get("suspension"), v1.get("suspension"), v2.get("suspension")], "moved": round(moved, 3)})
        try: tool.delete_vehicle(ch)
        except Exception: pass
    ok = any((t["suspension"][1] and t["suspension"][1] > 0 and t["suspension"][2] == 0 and t["moved"] > 0.2) for t in trials)
    check(checks, "dumper_bed_moves_car", ok, {"truck": {k: v0.get(k) for k in ("x","y","z","suspension")}, "trials": trials})
    try: tool.delete_vehicle(h)
    except Exception: pass

def task_trucks(tool, checks):
    # Packer first, then Dumper in the same game instance
    st = tool.state().get("player") or {}
    bx, by, bz = float(st.get("x", 2495)), float(st.get("y", -1670)), float(st.get("z", 13.3))
    vp = tool.spawn_vehicle(443, bx + 4.0, by, bz + .6, 0.0); h = vp.get("handle", -1); time.sleep(.6)
    pack = {"spawn_ok": bool(vp.get("ok") and h >= 0)}
    if pack["spawn_ok"]:
        tool.script(gt.ScriptBuilder().op(0x8A4).i(h).f(0.0)); time.sleep(.3)
        v0 = tool.vehicle_info(h); tx, ty, tz = float(v0["x"]), float(v0["y"]), float(v0["z"])
        c = tool.spawn_vehicle(411, tx, ty - 2.0, tz + 2.0, 0.0); ch = c.get("handle", -1); time.sleep(.6)
        z0 = float(tool.vehicle_info(ch).get("z", 0))
        tool.script(gt.ScriptBuilder().op(0x8A4).i(h).f(1.0)); time.sleep(1.0)
        v1 = tool.vehicle_info(h); c1 = tool.vehicle_info(ch); z1 = float(c1.get("z", 0))
        tool.script(gt.ScriptBuilder().op(0x8A4).i(h).f(0.0)); time.sleep(.9)
        v2 = tool.vehicle_info(h); c2 = tool.vehicle_info(ch); z2 = float(c2.get("z", 0))
        pack.update({"suspension": [v0.get("suspension"), v1.get("suspension"), v2.get("suspension")],
                     "car_z": [round(z0, 3), round(z1, 3), round(z2, 3)], "lift": round(z1 - z0, 3)})
        pack["ok"] = bool(pack["suspension"][1] and pack["suspension"][1] > 0 and pack["suspension"][2] == 0 and abs(z1 - z0) > 0.2)
        try: tool.delete_vehicle(ch); tool.delete_vehicle(h)
        except Exception: pass
    check(checks, "packer_platform_lifts_car", pack.get("ok", False), pack)
    vd = tool.spawn_vehicle(406, bx - 4.0, by, bz + .6, 0.0); hd = vd.get("handle", -1); time.sleep(.6)
    dump = {"spawn_ok": bool(vd.get("ok") and hd >= 0)}
    if dump["spawn_ok"]:
        tool.script(gt.ScriptBuilder().op(0x8A4).i(hd).f(0.0)); time.sleep(.3)
        v0 = tool.vehicle_info(hd); tx, ty, tz = float(v0["x"]), float(v0["y"]), float(v0["z"])
        trials = []
        for dy in (-4.0, -2.0, 0.0):
            c = tool.spawn_vehicle(411, tx, ty + dy, tz + 2.0, 0.0); ch = c.get("handle", -1); time.sleep(.5)
            c0 = tool.vehicle_info(ch)
            tool.script(gt.ScriptBuilder().op(0x8A4).i(hd).f(1.0)); time.sleep(.9)
            c1 = tool.vehicle_info(ch); v1 = tool.vehicle_info(hd)
            tool.script(gt.ScriptBuilder().op(0x8A4).i(hd).f(0.0)); time.sleep(.9)
            c2 = tool.vehicle_info(ch); v2 = tool.vehicle_info(hd)
            moved = abs(float(c1.get("z", 0)) - float(c0.get("z", 0))) + abs(float(c1.get("y", 0)) - float(c0.get("y", 0))) + abs(float(c1.get("x", 0)) - float(c0.get("x", 0)))
            trials.append({"dy": dy, "car_z": [c0.get("z"), c1.get("z"), c2.get("z")],
                           "suspension": [v0.get("suspension"), v1.get("suspension"), v2.get("suspension")], "moved": round(moved, 3)})
            try: tool.delete_vehicle(ch)
            except Exception: pass
        dump["trials"] = trials
        dump["ok"] = any((t["suspension"][1] and t["suspension"][1] > 0 and t["suspension"][2] == 0 and t["moved"] > 0.2) for t in trials)
        try: tool.delete_vehicle(hd)
        except Exception: pass
    check(checks, "dumper_bed_moves_car", dump.get("ok", False), dump)


def run(task, tool, checks):
    if task == "weed_burn": task_weed_burn(tool, checks)
    elif task == "rc_goblin": task_rc_goblin(tool, checks)
    elif task == "rc_guns": task_rc_guns(tool, checks)
    elif task == "school_drive": task_school_drive(tool, checks)
    elif task == "school_fly": task_school_fly(tool, checks)
    elif task == "school_boat": task_school_boat(tool, checks)
    elif task == "school_bike": task_school_bike(tool, checks)
    elif task.startswith("range") and task[5:].isdigit(): task_ranges(tool, checks, (int(task[5:]),))
    elif task == "trucks": task_trucks(tool, checks)
    else: raise ValueError(task)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--task", required=True)
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME)); ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT); ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args(); stamp = time.strftime("%Y%m%d_%H%M%S")
    out = Path(args.runtime) / f"user_additions_{args.task}_{stamp}.json"; checks = []
    res = {"task": args.task, "ok": False, "checks": checks}; pid = client = None
    try:
        pid, client, tool = launch(args.port, args.game_dir, args.dll)
        try: client.sock.settimeout(90.0)
        except Exception: pass
        run(args.task, tool, checks)
        res["ok"] = bool(checks and all(c["ok"] for c in checks))
    except Exception as e:
        import traceback; res["error"] = repr(e); res["traceback"] = traceback.format_exc()[-1000:]
    finally:
        if client:
            try: client.close()
            except Exception: pass
        if pid:
            try: gt.terminate_pid(pid)
            except Exception: pass
        time.sleep(.3); out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"task": args.task, "ok": res.get("ok"), "passed": sum(1 for c in checks if c["ok"]),
                      "total": len(checks), "failed": [c["name"] for c in checks if not c["ok"]],
                      "error": res.get("error")}, ensure_ascii=False)[:900], flush=True)
    sys.exit(0 if res.get("ok") else 1)

if __name__ == "__main__":
    main()
