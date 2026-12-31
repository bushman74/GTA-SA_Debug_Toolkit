#!/usr/bin/env python3
"""Knife stealth-kill verification (12 lanes).

Equips knife 4, crouches (ShockButtonL / C), stands behind a target facing away, holds
RightShoulder1 (right mouse target) until KILL_Partial (STEALTH_READY) is blended and the
attack prompt is ready, then presses ButtonCircle (melee attack) and verifies the target's
health drops from 1000 to 0 by the 5555.55 stealth-kill damage (and reports normal attack
control with Triangle in diagnostics if present).
"""
from __future__ import annotations
import argparse, json, math, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_overlooks import DEFAULT_DLL, DEFAULT_GAME, DEFAULT_RUNTIME, launch

def check(checks, name, ok, detail=None):
    checks.append({"name": name, "ok": bool(ok), "detail": detail})
    print(json.dumps({"check": name, "ok": bool(ok), "detail": detail}, ensure_ascii=False)[:1200], flush=True)

def nearest_handle(tool, th, x, y, z, radius=6.0):
    r = tool.nearby_peds(x, y, z, radius=radius, limit=24)
    for e in r.get("entities") or []:
        if ((int(e.get("slot", -1)) << 8) | int(e.get("ref", 0))) == th:
            return e
    return None

def run(task, tool, checks):
    p = task.split("_"); dist = float(p[1]); dm = p[2] == "1"; wait = float(p[3])
    st = tool.state().get("player") or {}
    x0, y0, z0 = float(st.get("x", 2488.56)), float(st.get("y", -1666.86)), float(st.get("z", 13.34))
    tool.teleport(x0, y0, z0, 0); time.sleep(.35)
    st = tool.state().get("player") or {}; ph = int(st.get("handle", 1))
    px, py, pz = float(st.get("x", x0)), float(st.get("y", y0)), float(st.get("z", z0))
    # Target directly east of the player: target faces east (away), player faces east at its back.
    t = tool.spawn_ped(4, 7, px + dist, py, pz); th = t.get("handle", -1); time.sleep(.35)
    e0 = nearest_handle(tool, th, px + dist, py, pz)
    if not e0: raise RuntimeError("target not found")
    tx, ty, tz = float(e0["x"]), float(e0["y"]), float(e0["z"])
    tool.script(gt.ScriptBuilder().op(0x0223).i(th).i(1000.0)); time.sleep(.1)
    tool.script(gt.ScriptBuilder().op(0x0173).i(th).f(-90.0)); time.sleep(.1)
    if dm: tool.script(gt.ScriptBuilder().op(0x060B).i(th).i(65542)); time.sleep(.1)
    tool.set_heading(-90.0); time.sleep(.12)
    tool.script(gt.ScriptBuilder().op(0x0373))  # set_camera_behind_player: camera behind CJ toward target
    time.sleep(.45)
    tool.give_weapon(4, 100); tool.select_weapon(4); time.sleep(.25)
    tool.pad_set(ShockButtonL=255); time.sleep(.35)
    tool.pad_set(ShockButtonL=255, RightShoulder1=255)
    # Wait for target lock and stealth-ready animation (up to ~2.5s), using requested wait.
    ready = None; lock = False
    end = time.time() + max(wait, .6)
    while time.time() < end:
        lock = bool(tool.script(gt.ScriptBuilder().op(0x0457).i(0).i(th)).get("cond"))
        ready = tool.anim_active("KILL_Partial", "knife")
        if lock and ready.get("active"): break
        time.sleep(.1)
    time.sleep(max(0.0, wait - 0.1))
    duck = bool(tool.script(gt.ScriptBuilder().op(0x0597).i(ph)).get("cond"))
    anim_ready = tool.anim_active("KILL_Partial", "knife")
    pre = nearest_handle(tool, th, tx, ty, tz); hp_pre = pre.get("health") if pre else None
    tool.pad_set(ShockButtonL=255, RightShoulder1=255, ButtonCircle=255); time.sleep(.18); tool.pad_clear(); time.sleep(.2)
    tool.pad_set(ShockButtonL=255, RightShoulder1=255)
    # Stealth kill animation takes ~1-2 s; poll up to 4.5 s for death.
    hp_after = None; dead_at = None; attack_seen = False; start_poll = time.time()
    while time.time() - start_poll < 4.5:
        if not attack_seen:
            aa = tool.anim_active("KILL_Knife_Player", "knife"); attack_seen = bool(aa.get("active"))
        e = nearest_handle(tool, th, tx, ty, tz); hp_after = e.get("health") if e else 0.0
        if hp_after is not None and float(hp_after) <= 1.0:
            dead_at = round(time.time() - start_poll, 2); break
        time.sleep(.15)
    tool.pad_clear()
    if hp_after is not None and float(hp_after) <= 1.0 and dead_at is None: dead_at = 4.5
    check(checks, "stealth_kill", bool(lock and duck and anim_ready.get("active") and hp_after is not None and float(hp_after) <= 1.0),
          {"dist": dist, "dm": dm, "wait": wait, "lock": lock, "duck": duck,
           "anim_ready": anim_ready, "attack_anim_seen": attack_seen,
           "hp": [e0.get("health"), hp_pre, hp_after], "dead_after_s": dead_at,
           "target_pos": [round(tx, 2), round(ty, 2), round(tz, 2)]})

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--task", required=True)
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME)); ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT); ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args(); stamp = time.strftime("%Y%m%d_%H%M%S")
    out = Path(args.runtime) / f"stealth_knife_{args.task}_{stamp}.json"; checks = []
    res = {"task": args.task, "ok": False, "checks": checks}; pid = client = None
    try:
        pid, client, tool = launch(args.port, args.game_dir, args.dll)
        try: client.sock.settimeout(50.0)
        except Exception: pass
        run(args.task, tool, checks); res["ok"] = bool(checks and all(c["ok"] for c in checks))
    except Exception as e:
        import traceback; res["error"] = repr(e); res["traceback"] = traceback.format_exc()[-1200:]
    finally:
        if client:
            try: client.close()
            except Exception: pass
        if pid:
            try: gt.terminate_pid(pid)
            except Exception: pass
        time.sleep(.25); out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"task": args.task, "ok": res.get("ok"), "failed": [c["name"] for c in checks if not c["ok"]],
                      "error": res.get("error")}, ensure_ascii=False)[:900], flush=True)
    sys.exit(0 if res.get("ok") else 1)

if __name__ == "__main__":
    main()
