#!/usr/bin/env python3
"""Overlook batch 4 verification (12 parallel lanes):
- firetruck (407) and SWAT van (601) player water cannons: live stream and
  extinguishing a script fire at an observed stream drop (opcode 720)
- spraycan tag painting to completion: tag alpha 0 -> 248 and
  find_number_tags_tagged 0 -> 1 via TASK_SHOOT_AT_COORD
- headshot vs body: task-aimed shot at head kills a 1000-health ped, body hit
  only wounds
- BMX wheelie / stoppie state opcodes (0x7F1 / 0x7F2)
- sprint energy drain and recovery
- flying cars cheat (slot 48) lifting a car under pad pitch input
"""
from __future__ import annotations
import argparse, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_overlooks import DEFAULT_DLL, DEFAULT_GAME, DEFAULT_RUNTIME, launch

def check(checks, name, ok, detail=None):
    checks.append({"name": name, "ok": bool(ok), "detail": detail})
    print(json.dumps({"check": name, "ok": bool(ok), "detail": detail}, ensure_ascii=False)[:1400], flush=True)

def is_ext(tool, h):
    return bool(tool.script(gt.ScriptBuilder().op(720).i(h)).get("cond"))

def spawn_player_car(tool, model):
    st = tool.state().get("player") or {}
    bx, by, bz = float(st.get("x", 2488)), float(st.get("y", -1668)), float(st.get("z", 13.3))
    tool.teleport(bx, by, bz, 0); time.sleep(.3)
    v = tool.spawn_vehicle(model, bx + 2.0, by, bz + 0.5, 0.0); h = v.get("handle", -1); time.sleep(.5)
    tool.warp_vehicle(h); time.sleep(.5)
    vi = tool.vehicle_info(h)
    return h, vi

def water_task(tool, checks, model, label):
    h, vi = spawn_player_car(tool, model)
    vx, vy, vz = float(vi.get("x", 0)), float(vi.get("y", 0)), float(vi.get("z", 0))
    fwd = (vi.get("axes") or {}).get("forward") or [0, 1, 0]
    tool.camera_set(mode=18, front=(float(fwd[0]), float(fwd[1]), 0.0), source=(vx, vy, vz + 1.5)); time.sleep(.35)
    tool.pad_set(ButtonCircle=255); time.sleep(.8)
    ws = tool.water_cannon_state()
    tool.pad_clear()
    used = [c for c in (ws.get("cannons") or []) if c.get("used")]
    if not used:
        check(checks, f"water_{label}", False, {"reason": "no water cannon drops", "state": ws}); return
    c = max(used, key=lambda x: x.get("used", 0))
    pts = c.get("points") or []
    cand = []
    for p in pts:
        along = (float(p["x"]) - vx) * float(fwd[0]) + (float(p["y"]) - vy) * float(fwd[1])
        if 3.0 <= along <= 9.0: cand.append((abs(along - 5.5), p, along))
    if not cand:
        cand = [(0.0, p, (float(p["x"]) - vx) * float(fwd[0]) + (float(p["y"]) - vy) * float(fwd[1])) for p in pts]
    cand.sort(key=lambda t: t[0]); _, p, along = cand[0]
    px, py, pz = float(p["x"]), float(p["y"]), float(p["z"])
    # let residual drops clear (32 slots, one retired every 40ms of game clock)
    clears = 1
    for _ in range(24):
        time.sleep(.1)
        stw = tool.water_cannon_state()
        clears = sum(int(cc.get("used", 0)) for cc in (stw.get("cannons") or []))
        if clears == 0: break
    f = tool.fire_spawn(px, py, pz, 1.0); time.sleep(.15); fh = f.get("handle", -1)
    e0 = is_ext(tool, fh)
    tool.pad_set(ButtonCircle=255); time.sleep(1.3); tool.pad_clear(); time.sleep(.15)
    e1 = is_ext(tool, fh)
    ws2 = tool.water_cannon_state(); drops = sum(int(cc.get("used", 0)) for cc in (ws2.get("cannons") or []))
    check(checks, f"water_{label}", bool(not e0 and e1 and drops > 0),
          {"model": model, "vehicle": [round(vx, 2), round(vy, 2), round(vz, 2)],
           "stream_drops_while_firing": c.get("used"), "drop_point": [round(px, 2), round(py, 2), round(pz, 2)],
           "drop_along": round(along, 2), "residual_drops_before_fire": clears,
           "extinguish_before": e0, "extinguish_after": e1, "drops_after": drops, "cannon_id": c.get("id")})

def spray_task(tool, checks):
    st = tool.state().get("player") or {}
    px, py, pz = float(st.get("x", 2488)), float(st.get("y", -1668)), float(st.get("z", 13.3))
    ts0 = tool.tag_state(); tags = ts0.get("tags") or []
    if not tags:
        check(checks, "tag_state", False, {"num_tags": ts0.get("num_tags")}); return
    near = min(tags, key=lambda t: (float(t["x"]) - px) ** 2 + (float(t["y"]) - py) ** 2)
    idx = int(near["i"]); tx, ty, tz = float(near["x"]), float(near["y"]), float(near["z"])
    p = tool.state().get("player") or {}; ph = int(p.get("handle", 1))
    tool.give_weapon(41, 2000); tool.select_weapon(41); time.sleep(.2)
    best_alpha = int(near["alpha"]); result = None
    for side in ("north", "south"):
        tool.teleport(tx, ty + (1.5 if side == "north" else -1.5), 13.3, 0); time.sleep(.3)
        trace = []
        for _ in range(18):
            tool.script(gt.ScriptBuilder().op(0x0668).i(ph).f(tx).f(ty).f(tz).i(700)); time.sleep(.35)
            ts = tool.tag_state(); cur = (ts.get("tags") or [])[idx] if idx < len(ts.get("tags") or []) else {}
            a = int(cur.get("alpha", -1)); nt = int(ts.get("num_tagged", 0))
            trace.append([a, nt]); best_alpha = max(best_alpha, a)
            if a > 228 and nt >= 1:
                result = {"side": side, "alpha": a, "num_tagged": nt, "trace": trace}; break
            tool.script(gt.ScriptBuilder().op(0x0687).i(ph)); time.sleep(.05)
        tool.script(gt.ScriptBuilder().op(0x0687).i(ph)); time.sleep(.1)
        if result: break
    ts1 = tool.tag_state()
    cur1 = (ts1.get("tags") or [])[idx] if idx < len(ts1.get("tags") or []) else {}
    ok = result is not None and int(cur1.get("alpha", 0)) > 228 and int(ts1.get("num_tagged", 0)) >= 1
    check(checks, "spraycan_tag", ok, {"tag_index": idx, "tag": [tx, ty, tz],
          "alpha_before": int(near["alpha"]), "alpha_after": int(cur1.get("alpha", -1)),
          "num_tagged_before": ts0.get("num_tagged"), "num_tagged_after": ts1.get("num_tagged"), "result": result})

def headshot_task(tool, checks, mode):
    st = tool.state().get("player") or {}
    bx, by, bz = float(st.get("x", 2488)), float(st.get("y", -1668)), float(st.get("z", 13.3))
    tool.teleport(bx, by, bz, 0); time.sleep(.35)
    p = tool.state().get("player") or {}; ph = int(p.get("handle", 1))
    bx, by, bz = float(p.get("x", bx)), float(p.get("y", by)), float(p.get("z", bz))
    tool.set_heading(0.0); time.sleep(.1)
    tool.give_weapon(22, 500); tool.select_weapon(22); time.sleep(.15)
    bone = 5 if mode == "head" else 3
    t = tool.spawn_ped(4, 7, bx, by + 3.0, bz); th = t.get("handle", -1); time.sleep(.3)
    tool.script(gt.ScriptBuilder().op(0x04D7).i(th).i(1)); time.sleep(.15)
    bp = tool.ped_bone_pos(th, bone)
    aim = (float(bp.get("x", bx)), float(bp.get("y", by + 3.0)), float(bp.get("z", bz + 0.7)))
    results = []
    for burst in range(10):
        tool.script(gt.ScriptBuilder().op(0x0223).i(th).i(1000.0)); time.sleep(.15)
        np = tool.nearby_peds(bx, by + 3.0, bz, radius=5.0, limit=16)
        hp0 = None
        for e in np.get("entities") or []:
            if ((int(e.get("slot", -1)) << 8) | int(e.get("ref", 0))) == th: hp0 = e.get("health")
        w0 = ((tool.state().get("player") or {}).get("weapon") or {}).get("clip")
        tool.script(gt.ScriptBuilder().op(0x0668).i(ph).f(aim[0]).f(aim[1]).f(aim[2]).i(350)); time.sleep(.55)
        w1 = ((tool.state().get("player") or {}).get("weapon") or {}).get("clip")
        np = tool.nearby_peds(bx, by + 3.0, bz, radius=5.0, limit=16)
        hp1 = None
        for e in np.get("entities") or []:
            if ((int(e.get("slot", -1)) << 8) | int(e.get("ref", 0))) == th: hp1 = e.get("health")
        rec = {"burst": burst, "bone": bone, "aim": [round(aim[0], 3), round(aim[1], 3), round(aim[2], 3)],
               "hp0": hp0, "hp1": hp1, "ammo": [w0, w1],
               "damage": (float(hp0) - float(hp1)) if (hp0 is not None and hp1 is not None) else None}
        results.append(rec)
        if mode == "head" and hp1 is not None and float(hp1) <= 0.0: break
        if mode == "body" and hp1 is not None and 0 < float(hp1) < 1000: break
    try: tool.delete_ped(th)
    except Exception: pass
    if mode == "head":
        ok = any(r["hp1"] is not None and float(r["hp1"]) <= 0.0 for r in results)
        check(checks, "headshot_head", ok, {"results": results})
    else:
        ok = any(r["hp1"] is not None and 0 < float(r["hp1"]) < 1000 for r in results)
        check(checks, "headshot_body", ok, {"results": results})

def bmx_task(tool, checks, mode):
    results = []
    for attempt in range(2):
        st = tool.state().get("player") or {}
        bx, by, bz = float(st.get("x", 2488)), float(st.get("y", -1668)), float(st.get("z", 13.3))
        tool.teleport(bx, by, bz, 0); time.sleep(.25)
        v = tool.spawn_vehicle(481, bx + 2.0, by, bz + 0.4, 0.0); h = v.get("handle", -1); time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.35)
        states = []; tilts = []
        try:
            tool.pad_set(ButtonCross=255); time.sleep(1.3)
            if mode == "wheelie":
                tool.pad_set(ButtonCross=255, LeftStickY=255)
                for _ in range(20):
                    time.sleep(.1); states.append(bool(tool.script(gt.ScriptBuilder().op(0x7f1).i(0)).get("cond")))
            else:
                tool.pad_set(ButtonSquare=255, LeftStickY=-255)
                for _ in range(20):
                    time.sleep(.1); states.append(bool(tool.script(gt.ScriptBuilder().op(0x7f2).i(0)).get("cond")))
        finally:
            tool.pad_clear()
        try: tool.delete_vehicle(h)
        except Exception: pass
        results.append({"attempt": attempt, "any_true": any(states), "true_count": sum(states)})
        if any(states): break
        time.sleep(.2)
    check(checks, f"bmx_{mode}", any(r["any_true"] for r in results), {"results": results})

def sprint_task(tool, checks):
    st = tool.state().get("player") or {}
    bx, by, bz = float(st.get("x", 2488)), float(st.get("y", -1668)), float(st.get("z", 13.3))
    tool.teleport(bx, by, bz, 0); time.sleep(.3)
    e0 = tool.player_breath().get("sprint_energy")
    tool.pad_set(ButtonCross=255); time.sleep(3.5); e1 = tool.player_breath().get("sprint_energy")
    tool.pad_clear(); time.sleep(2.0); e2 = tool.player_breath().get("sprint_energy")
    check(checks, "sprint_energy", bool(e0 is not None and e1 is not None and e2 is not None and e1 < e0 and e2 > e1),
          {"energy": [round(float(e0), 2), round(float(e1), 2), round(float(e2), 2)]})

def flying_task(tool, checks):
    st = tool.state().get("player") or {}
    bx, by, bz = float(st.get("x", 2488)), float(st.get("y", -1668)), float(st.get("z", 13.3))
    tool.teleport(bx, by, bz, 0); time.sleep(.25)
    v = tool.spawn_vehicle(411, bx + 2.0, by, bz + 0.5, 0.0); h = v.get("handle", -1); time.sleep(.4)
    tool.warp_vehicle(h); time.sleep(.4)
    ch = tool.cheat_active(48, 1); act = tool.cheat_active(48)
    try: tool.script(gt.ScriptBuilder().op(0x04BA).i(int(h)).f(25.0))
    except Exception: pass
    v0 = tool.vehicle_info(h); samples = []
    try:
        tool.pad_set(RightStickY=255)
        for _ in range(14):
            time.sleep(.15); vi = tool.vehicle_info(h)
            samples.append({"z": vi.get("z"), "up": (vi.get("axes") or {}).get("up")})
    finally:
        tool.pad_clear()
    v1 = tool.vehicle_info(h)
    max_air = max([float(s["z"]) - float(v0.get("z", 0)) for s in samples if s.get("z") is not None] + [0])
    tilts = [abs(float((s.get("up") or [0, 0, 1])[2]) - 1.0) for s in samples if s.get("up")]
    check(checks, "flying_cars", bool(ch.get("ok") and act.get("active") and (max_air > 0.3 or max(tilts or [0]) > 0.05)),
          {"cheat_active": act, "max_air": round(max_air, 3), "max_tilt": round(max(tilts or [0]), 3),
           "z": [v0.get("z"), v1.get("z")]})

def run(task, tool, checks):
    if task == "water_firetruck": water_task(tool, checks, 407, "firetruck")
    elif task == "water_swatvan": water_task(tool, checks, 601, "swatvan")
    elif task in ("spraycan_tag", "spraycan_tag2"): spray_task(tool, checks)
    elif task in ("headshot", "headshot2"): headshot_task(tool, checks, "head")
    elif task in ("headshot_body", "headshot_body2"): headshot_task(tool, checks, "body")
    elif task == "bmx_wheelie": bmx_task(tool, checks, "wheelie")
    elif task == "bmx_stoppie": bmx_task(tool, checks, "stoppie")
    elif task == "sprint_energy": sprint_task(tool, checks)
    elif task == "flying_cars": flying_task(tool, checks)
    else: raise ValueError(task)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--task", required=True)
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME)); ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT); ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args(); stamp = time.strftime("%Y%m%d_%H%M%S")
    out = Path(args.runtime) / f"overlooks4_{args.task}_{stamp}.json"; checks = []
    res = {"task": args.task, "ok": False, "checks": checks}; pid = client = None
    try:
        pid, client, tool = launch(args.port, args.game_dir, args.dll)
        try: client.sock.settimeout(60.0)
        except Exception: pass
        run(args.task, tool, checks)
        res["ok"] = bool(checks and all(c["ok"] for c in checks))
    except Exception as e:
        import traceback; res["error"] = repr(e); res["traceback"] = traceback.format_exc()[-1200:]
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
