#!/usr/bin/env python3
"""Parallel crane control campaign: dock/Doherty building-site ropes, magnet/wrecking-ball hook, controls, pickup."""
from __future__ import annotations
import argparse, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_overlooks import DEFAULT_DLL, DEFAULT_GAME, DEFAULT_RUNTIME, launch

def find_rope(state, rtype):
    for r in state.get("ropes", []):
        if int(r.get("type", 0)) == rtype: return r
    return None

def run(task, tool, checks):
    def check(name, ok, detail=None):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        print(json.dumps({"task": task, "check": name, "ok": bool(ok), "detail": detail}, ensure_ascii=False)[:700], flush=True)
    prefix = task.split("_", 1)[0]
    CRANES = {
        "dock": (4, 1949, 3053),
        "building": (5, 1950, 3054),
        "quarry": (6, 2041, 3053),     # PLAYER_ENTERED_QUARRY_CRANE 0x7F9
        "lasvegas": (7, 2042, 3053),   # PLAYER_ENTERED_LAS_VEGAS_CRANE 0x7FA
    }
    if prefix not in CRANES:
        raise ValueError(task)
    rtype, op_enter, hook_model_want = CRANES[prefix]
    def state():
        return tool.crane_state()
    def setup(enable=True):
        snap = state(); rope = find_rope(snap, rtype)
        if rope:
            z = float(rope.get("z", 35.0))
            tool.teleport(float(rope.get("x", 0)), float(rope.get("y", 0)), max(35.0, z + 5.0), 0); time.sleep(2.0)
        tool.script(gt.ScriptBuilder().op(op_enter)); time.sleep(.15)
        if enable:
            tool.script(gt.ScriptBuilder().op(2200).i(1).i(1).i(1)); time.sleep(.15)
    if task.endswith("_state") or task.endswith("_model"):
        s0 = state(); r = find_rope(s0, rtype)
        if r:
            tool.teleport(float(r.get("x", 0)), float(r.get("y", 0)), 35.0, 0); time.sleep(2.0)
            s0 = state(); r = find_rope(s0, rtype)
        check("rope_present", bool(r), {"type": rtype, "ropes": s0.get("ropes", [])})
        if task.endswith("_model"):
            want = hook_model_want
            check("hook_model", bool(r and int(r.get("hook_model", -1)) == want),
                  {"hook_model": r.get("hook_model") if r else None, "expected": want, "rope": r})
        else:
            check("rope_has_hook", bool(r and int(r.get("hook_model", -1)) > 0 and "winch_height" in (r or {})), {"rope": r})
    elif task.endswith("_raise") or task.endswith("_lower"):
        setup(); before = find_rope(state(), rtype)
        btn = "ButtonSquare" if task.endswith("_raise") else "ButtonCross"
        tool.pad_set(**{btn: 255}); time.sleep(1.6); tool.pad_clear(); time.sleep(.3)
        after = find_rope(state(), rtype)
        old = float(before.get("winch_height", 0)) if before else 0.0
        new = float(after.get("winch_height", 0)) if after else 0.0
        dz = 0.0
        if before and after:
            dz = float(after.get("hook_z", 0)) - float(before.get("hook_z", 0))
        check("rope_control_active", bool(before and after), {"before": before, "after": after})
        check("crane_winch_changed", bool(before and after and (abs(new - old) > 1e-6 or abs(dz) > 0.01)),
              {"before_height": old, "after_height": new, "hook_dz": dz, "button": btn})
    elif task.endswith("_pickup"):
        setup(); s0 = state(); r0 = find_rope(s0, rtype)
        if not r0:
            check("rope_present", False, {"state": s0}); return
        hx, hy, hz = float(r0.get("hook_x", 0)), float(r0.get("hook_y", 0)), float(r0.get("hook_z", 10))
        # put a car (enabled for winch pickup) under the hook
        car = tool.spawn_vehicle(411, hx, hy, max(hz - 1.5, 10.0), 0.0); ch = car.get("handle", -1); time.sleep(.4)
        if ch >= 0:
            tool.script(gt.ScriptBuilder().op(2213).i(ch).i(1))  # WINCH_CAN_PICK_VEHICLE_UP
        # lower a bit and wait for pickup
        tool.pad_set(ButtonCross=255); time.sleep(1.2); tool.pad_clear(); time.sleep(.8)
        s1 = state(); r1 = find_rope(s1, rtype)
        carried = bool(r1 and r1.get("carried"))
        check("car_spawned_under_hook", bool(car.get("ok") and ch >= 0), {"car": car, "hap": [hx, hy, hz]})
        check("crane_picked_up_car", carried, {"rope_before": r0, "rope_after": r1})
        if ch >= 0:
            try: tool.delete_vehicle(ch)
            except Exception: pass
    elif task == "crane_control_modes":
        tool.script(gt.ScriptBuilder().op(1951)); time.sleep(.1); m0 = int(state().get("control_mode", -99))
        setup(False)
        tool.script(gt.ScriptBuilder().op(1949)); time.sleep(.15); m1 = int(state().get("control_mode", -99))
        tool.script(gt.ScriptBuilder().op(1950)); time.sleep(.15); m2 = int(state().get("control_mode", -99))
        tool.script(gt.ScriptBuilder().op(1951)); time.sleep(.15); m3 = int(state().get("control_mode", -99))
        check("crane_modes_toggle", bool(m0 == 0 and m1 == 1 and m2 == 2 and m3 == 0),
              {"none": m0, "dock": m1, "building": m2, "released": m3})
    else:
        raise ValueError(task)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--task", required=True)
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME)); ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT); ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args(); stamp = time.strftime("%Y%m%d_%H%M%S")
    out = Path(args.runtime) / f"crane_control_{args.task}_{stamp}.json"; checks = []; pid = client = None
    res = {"task": args.task, "ok": False, "checks": checks}
    try:
        pid, client, tool = launch(args.port, args.game_dir, args.dll)
        run(args.task, tool, checks); res["ok"] = bool(checks and all(c["ok"] for c in checks))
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
        print(json.dumps({"task": args.task, "ok": res.get("ok"), "passed": sum(1 for c in checks if c["ok"]),
                          "total": len(checks), "failed": [c["name"] for c in checks if not c["ok"]], "error": res.get("error")}, ensure_ascii=False)[:700], flush=True)
    sys.exit(0 if res.get("ok") else 1)

if __name__ == "__main__":
    main()
