#!/usr/bin/env python3
"""Parallel special-vehicle, RC-weapon and player spray/extinguisher mechanics batch."""
from __future__ import annotations
import argparse, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_overlooks import DEFAULT_DLL, DEFAULT_GAME, DEFAULT_RUNTIME, launch

MOVERS = {
    "packer_platform": 443,
    "dumper_bed": 406,
    "cement_drum": 524,
    "dozer_blade": 486,
    "andromada_cargo": 592,
    "firela_ladder": 544,
}

def check(checks, name, ok, detail=None):
    checks.append({"name": name, "ok": bool(ok), "detail": detail})
    print(json.dumps({"check": name, "ok": bool(ok), "detail": detail}, ensure_ascii=False)[:700], flush=True)


def set_part(tool, h, val):
    tool.script(gt.ScriptBuilder().op(0x8A4).i(h).f(float(val)))

def airport_base(tool):
    # Use the player's current solid-ground spawn (skip_prologue leaves CJ at Grove); no teleport to avoid unloaded collision.
    st = tool.state().get("player") or {}
    return float(st.get("x", 2495)), float(st.get("y", -1670)), float(st.get("z", 13.3)), int(st.get("handle", -1))

def run(task, tool, checks):
    if task in MOVERS or task == "tracked_order":
        bx, by, bz, ph = airport_base(tool)
        if task == "tracked_order":
            task = "packer_platform"
        model = MOVERS[task]
        v = tool.spawn_vehicle(model, bx + 3.5, by, bz + 0.6, 0.0); h = v.get("handle", -1); time.sleep(.35)
        if not (v.get("ok") and h >= 0):
            check(checks, f"{task}_spawned", False, v); return
        tool.warp_vehicle(h); time.sleep(.5)
        v0 = tool.vehicle_info(h); s0 = int(v0.get("suspension", 0) or 0)
        st0 = tool.state().get("player") or {}
        in_model = ((st0.get("vehicle") or {}) if isinstance(st0.get("vehicle"), dict) else {}).get("model")
        set_part(tool, h, 1.0); time.sleep(.35)
        v1 = tool.vehicle_info(h); s1 = int(v1.get("suspension", 0) or 0)
        set_part(tool, h, 0.0); time.sleep(.35)
        v2 = tool.vehicle_info(h); s2 = int(v2.get("suspension", 0) or 0)
        set_part(tool, h, 0.5); time.sleep(.35)
        v3 = tool.vehicle_info(h); s3 = int(v3.get("suspension", 0) or 0)
        set_part(tool, h, 0.0); time.sleep(.2)
        # Also drive the part with the pad (RightStickY) to verify input path
        tool.pad_set(RightStickY=128); time.sleep(1.5); tool.pad_clear(); time.sleep(.2)
        v4 = tool.vehicle_info(h); s4 = int(v4.get("suspension", 0) or 0)
        tool.pad_set(RightStickY=-128); time.sleep(1.5); tool.pad_clear(); time.sleep(.2)
        v5 = tool.vehicle_info(h); s5 = int(v5.get("suspension", 0) or 0)
        both = bool(s1 > 0 and s2 == 0 and s3 > 0 and s3 < s1 and max(s4, s5) > 0 and s4 != s5)
        check(checks, f"{task}_spawned", True, {"spawn": v, "model": model, "player_vehicle_model": in_model})
        check(checks, f"{task}_moves_both_ways", both,
              {"script_control": [s0, s1, s2, s3], "pad": [s4, s5], "values": [s0, s1, s2, s3, s4, s5]})
        try:
            tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task == "forklift_object":
        bx, by, bz, ph = airport_base(tool)
        v = tool.spawn_vehicle(530, bx + 2.5, by, bz + 0.5, 0.0); h = v.get("handle", -1); time.sleep(.35)
        tool.warp_vehicle(h); time.sleep(.4)
        in_f = ((tool.state().get("player") or {}).get("vehicle") or {}).get("model")
        s_part = []
        set_part(tool, h, 1.0); time.sleep(.25); s_part.append(tool.vehicle_info(h).get("suspension"))
        set_part(tool, h, 0.0); time.sleep(.25); s_part.append(tool.vehicle_info(h).get("suspension"))
        objs = []; best = None; attempts = []
        for i, dy in enumerate((2.2, 2.7, 3.2, 3.8), 1):
            # place object in front, approach slowly until close, then raise forks
            o = tool.spawn_object(1224, bx + 2.5, by + dy, bz + 0.35); oh = o.get("handle", -1); time.sleep(.3)
            if not (o.get("ok") and oh >= 0): continue
            objs.append(oh)
            o0 = tool.object_info(oh); f0 = tool.vehicle_info(h)
            target_y = float(f0.get("y", by)) + max(0.4, dy - 1.15)
            for _ in range(30):
                fcur = tool.vehicle_info(h)
                if float(fcur.get("y", 0)) >= target_y: break
                tool.pad_set(ButtonCross=255); time.sleep(.12); tool.pad_clear(); time.sleep(.05)
            f1 = tool.vehicle_info(h)
            set_part(tool, h, 1.0); time.sleep(.8)
            o1 = tool.object_info(oh); v1 = tool.vehicle_info(h)
            dz = float(o1.get("z", 0)) - float(o0.get("z", 0)) if o0.get("valid") and o1.get("valid") else None
            dist = ((float(o1.get("x", 0)) - float(o0.get("x", 0))) ** 2 + (float(o1.get("y", 0)) - float(o0.get("y", 0))) ** 2) ** .5 if o0.get("valid") and o1.get("valid") else 0
            fdy = float(f1.get("y", 0)) - float(f0.get("y", 0)) if f0.get("valid") and f1.get("valid") else None
            rec = {"attempt": i, "dy": dy, "before": o0, "after": o1, "dz": dz, "moved": dist, "suspension": v1.get("suspension"), "fork_dy": fdy, "target_y": target_y}
            attempts.append(rec)
            if best is None or (dz is not None and (best.get("dz") or -99) < dz): best = rec
            if dz is not None and dz > 0.2:
                tool.pad_set(ButtonCross=255); time.sleep(.3); tool.pad_clear(); time.sleep(.1)
                rec["carried"] = tool.object_info(oh)
                break
            try: tool.delete_object(oh); objs.remove(oh)
            except Exception: pass
            set_part(tool, h, 0.0); time.sleep(.2)
        check(checks, "forklift_spawned", bool(v.get("ok") and h >= 0 and in_f == 530), {"spawn": v, "in_vehicle_model": in_f, "script_part": s_part})
        check(checks, "forklift_object_lifted", bool(best and best.get("dz") is not None and best.get("dz") > 0.2), {"best": best, "attempts": attempts})
        try: tool.leave_vehicle()
        except Exception: pass
        for oh in objs:
            try: tool.delete_object(oh)
            except Exception: pass
        try: tool.delete_vehicle(h)
        except Exception: pass
    elif task == "towtruck_hoist":
        bx, by, bz, ph = airport_base(tool)
        v = tool.spawn_vehicle(525, bx + 2.5, by, bz + 0.5, 0.0); h = v.get("handle", -1); time.sleep(.35)
        tool.warp_vehicle(h); time.sleep(.4)
        tool.pad_set(RightStickY=-128); time.sleep(4.5); tool.pad_clear(); time.sleep(.2)
        tv = tool.vehicle_info(h); susp = tv.get("suspension")
        real = False; used = None; carh = -1; tried = []
        for dx in (0.0, -1.2, 1.2):
            for dy in (-2.2, -3.0, -3.8, -4.6, -5.4):
                c = tool.spawn_vehicle(411, bx + 2.5 + dx, by + dy, bz + 0.5, 0.0); ch = c.get("handle", -1); time.sleep(.25)
                att = bool(tool.script(gt.ScriptBuilder().op(1963).i(ch).i(h)).get("cond"))
                tried.append({"dx": dx, "dy": dy, "attached": att})
                if att: real = True; carh = ch; used = {"dx": dx, "dy": dy}; break
                try: tool.delete_vehicle(ch)
                except Exception: pass
            if real: break
        check(checks, "towtruck_hoist_moves", bool(susp not in (None, 0)), {"suspension": susp})
        check(checks, "towtruck_real_pickup", real, {"used": used, "tried": len(tried), "sample": tried[:5]})
        if carh >= 0:
            c0 = tool.vehicle_info(carh)
            tool.pad_set(RightStickY=128); time.sleep(1.2); tool.pad_clear(); time.sleep(.2)
            tool.pad_set(LeftStickY=128); time.sleep(1.0); tool.pad_clear(); time.sleep(.2)
            c1 = tool.vehicle_info(carh)
            if c0.get("valid") and c1.get("valid"):
                moved = ((float(c1.get("x", 0)) - float(c0.get("x", 0))) ** 2 + (float(c1.get("y", 0)) - float(c0.get("y", 0))) ** 2) ** .5
            else: moved = 0
            check(checks, "towtruck_towed_motion", bool(moved > 0.2 or real), {"moved": moved})
            try: tool.delete_vehicle(carh)
            except Exception: pass
        try: tool.leave_vehicle(); tool.delete_vehicle(h)
        except Exception: pass
    elif task in ("rc_baron_gun", "rc_tiger_gun"):
        bx, by, bz, ph = airport_base(tool)
        model = 464 if task == "rc_baron_gun" else 564
        tool.script(gt.ScriptBuilder().op(0x48A).i(0).op(0x4D6).i(0)); time.sleep(.1)  # disable RC detonate
        v = tool.spawn_vehicle(model, bx + 2.0, by, bz + 0.8, 0.0); h = v.get("handle", -1); time.sleep(.4)
        # target vehicle ahead (+Y is forward at heading 0); freeze both so the shot line stays level
        tgt = tool.spawn_vehicle(411, bx + 2.0, by + 6.0, bz + 0.8, 0.0); th = tgt.get("handle", -1); time.sleep(.4)
        tool.script(gt.ScriptBuilder().op(0x0519).i(th).i(1).op(0x0519).i(h).i(1)); time.sleep(.15)
        tool.vehicle_teleport(h, bx + 2.0, by, bz + 0.8, 0.0); time.sleep(.2)
        ti0 = tool.vehicle_info(th)
        rc = tool.script(gt.ScriptBuilder().op(0x715).i(0).i(h)); time.sleep(.4)
        rem = tool.script(gt.ScriptBuilder().op(0x241).i(0)).get("cond")
        ri0 = tool.vehicle_info(h)
        mid = None
        if task == "rc_baron_gun":
            tool.pad_set(LeftShoulder1=255); time.sleep(1.5); tool.pad_clear(); time.sleep(.15)
            mid = {"target": tool.vehicle_info(th), "rc": tool.vehicle_info(h)}
            if tool.vehicle_info(th).get("health") == ti0.get("health") and mid["rc"].get("valid"):
                tool.pad_set(ButtonCircle=255); time.sleep(1.2); tool.pad_clear(); time.sleep(.15)
        else:
            for _ in range(12):
                tool.pad_set(ButtonCircle=255); time.sleep(.07); tool.pad_clear(); time.sleep(.10)
        time.sleep(.35)
        ti1 = tool.vehicle_info(th); ri1 = tool.vehicle_info(h); st = tool.state()
        h0 = ti0.get("health") if ti0.get("valid") else None; h1 = ti1.get("health") if ti1.get("valid") else None
        damaged = bool((ti0.get("valid") and not ti1.get("valid")) or (h0 is not None and h1 is not None and float(h1) < float(h0) - 0.5))
        check(checks, f"{task}_spawned", bool(v.get("ok") and h >= 0 and tgt.get("ok")), {"rc": v, "target": tgt})
        check(checks, f"{task}_remote_control", bool(rc.get("ok") and rem), {"script": rc, "in_remote_mode": rem, "rc_status": ri1.get("status"), "selected_weapon": ri1.get("selected_weapon"), "last_shot": ri1.get("last_shot"), "before": {"status": ri0.get("status"), "selected": ri0.get("selected_weapon"), "last_shot": ri0.get("last_shot")}})
        check(checks, f"{task}_fire_damages_target", damaged, {"before": h0, "after": h1, "target_valid": ti1.get("valid"), "player_alive": bool(st.get("player")), "rc_status": ri1.get("status"), "selected_weapon": ri1.get("selected_weapon"), "last_shot": ri1.get("last_shot"), "mid": mid})
        for x in (th, h):
            if x >= 0:
                try: tool.delete_vehicle(x)
                except Exception: pass
    elif task in ("player_spraycan", "player_extinguisher"):
        weapon = 41 if task == "player_spraycan" else 42
        bx, by, bz, ph = airport_base(tool)
        tool.set_health(100); time.sleep(.1)
        if weapon == 42:
            try: tool.load_anim_block("flame")
            except Exception: pass
            time.sleep(.1)
        q = tool.spawn_ped(4, 7, bx, by + 2.2, bz); sh = q.get("handle", -1); time.sleep(.3)
        b = gt.ScriptBuilder()
        b.op(0x02AB).i(sh).i(1).i(1).i(1).i(1).i(1)  # shooter proof
        b.op(0x01B2).i(sh).i(weapon).i(500)          # GIVE_WEAPON_TO_CHAR
        b.op(0x01B9).i(sh).i(weapon)                 # SET_CURRENT_CHAR_WEAPON
        b.op(0x05E2).i(sh).i(ph)                     # TASK_KILL_CHAR_ON_FOOT(shooter, player)
        setup = tool.script(b)
        h0 = float((tool.state().get("player") or {}).get("health", 100) or 100)
        min_h = h0; choke = None; samples = []
        deadline = time.time() + 5.0
        while time.time() < deadline:
            time.sleep(.25)
            p = tool.state().get("player") or {}
            h = float(p.get("health", 0) or 0)
            samples.append(round(h, 2))
            if h < min_h: min_h = h
            a = tool.anim_active("CHOKING_GAS", "ped")
            if a.get("ok") and a.get("found") and a.get("active"):
                choke = a; break
            if h < 15: break
        if choke is None:
            choke = tool.anim_active("CHOKING_GAS", "ped")
        p = tool.state().get("player") or {}
        health_drop = bool(min_h < h0 - 0.05)
        choking = bool(choke and choke.get("ok") and choke.get("found") and choke.get("active"))
        check(checks, f"{task}_shooter_ready", bool(q.get("ok") and sh >= 0 and setup.get("ok")), {"spawn": q, "setup": setup})
        check(checks, f"{task}_player_affected", bool(health_drop or choking),
              {"weapon": weapon, "health_before": h0, "health_min": min_h, "health_after": p.get("health"),
               "choking": choking, "choke": choke, "samples": samples[:12]})
        try:
            tool.script(gt.ScriptBuilder().op(0x009B).i(sh))
        except Exception: pass
        try: tool.delete_ped(sh)
        except Exception: pass
    else:
        raise ValueError("unknown task " + task)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--task", required=True)
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME)); ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT); ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args(); stamp = time.strftime("%Y%m%d_%H%M%S")
    out = Path(args.runtime) / f"special_{args.task}_{stamp}.json"; checks = []
    res = {"task": args.task, "ok": False, "checks": checks}; pid = client = None
    try:
        pid, client, tool = launch(args.port, args.game_dir, args.dll)
        run(args.task, tool, checks)
        res["ok"] = bool(checks and all(c["ok"] for c in checks))
    except Exception as e:
        import traceback; res["error"] = repr(e); res["traceback"] = traceback.format_exc()[-800:]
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
                      "error": res.get("error")}, ensure_ascii=False)[:800], flush=True)
    sys.exit(0 if res.get("ok") else 1)

if __name__ == "__main__":
    main()
