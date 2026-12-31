#!/usr/bin/env python3
"""Homie camera (Grove Street crew photographs CJ) — 12 lanes.

Recruit 1-3 Grove Street Families members (pedtype 8, models 105/106/107) into the
player's group, select camera weapon 43, start streamed `camera` with its init local
(-100), and press Tab (PED_ANSWER_PHONE -> LeftShoulder1):
  1) help CAM_001 appears near a crew member; Tab starts the photo pose and the
     homie takes the camera (player weapon becomes 0, state lvar2=5, help CAM_002);
  2) second Tab takes the photo (state 6), and the camera returns to the player (weapon 43).
Extra crew members nearby are eligible for the hand-sign poses while the homie shoots.
"""
from __future__ import annotations
import argparse, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_overlooks import DEFAULT_DLL, DEFAULT_GAME, DEFAULT_RUNTIME, launch

def check(checks, name, ok, detail=None):
    checks.append({"name": name, "ok": bool(ok), "detail": detail})
    print(json.dumps({"check": name, "ok": bool(ok), "detail": detail}, ensure_ascii=False)[:1200], flush=True)

def active_names(tool):
    return [str(s.get("name", "")).lower() for s in ((tool.active_scripts() or {}).get("scripts") or [])]

def recruit(tool, handles, ph):
    b = gt.ScriptBuilder(); lg = b.local_out(); lf = b.local_out()
    b.op(0x07B4).i(0).i(1)            # set_player_group_recruitment 0, enable
    b.op(0x0A20).i(0).i(1)            # set_player_group_to_follow_always 0, 1
    b.op(0x07AF).i(0).out(lg)         # get_player_group 0 -> group handle
    for th in handles:
        b.op(0x0631).l(lg).i(th)      # set_group_member group, homie
    b.op(0x046D).i(ph).out(lf)        # get_number_of_followers player
    r = tool.script(b); vals = r.get("locals") or []
    return r, (vals[lf] if lf < len(vals) else None), (vals[lg] if lg < len(vals) else None)

def cam_locals(tool, idx):
    r = tool.script_local(idx, name="camera")
    return r.get("int") if r.get("ok") else None

def help_text(tool):
    return str((tool.hud_help() or {}).get("message", ""))

def wait_until(fn, timeout=2.5, interval=.1):
    end = time.time() + timeout; last = None
    while time.time() < end:
        last = fn()
        if last: return last
        time.sleep(interval)
    return last

def run(task, tool, checks):
    p = task.split("_")
    nh = int(p[1]); dist = float(p[2]); modelbase = int(p[3]) if len(p) > 3 else 105
    for g in (0x0664, 0x0618, 0x003C, 0x17A4, 0x1388):
        tool.script_global(g, value=0)
    time.sleep(.15)
    st = tool.state().get("player") or {}
    x0, y0, z0 = float(st.get("x", 2488)), float(st.get("y", -1668)), float(st.get("z", 13.3))
    tool.teleport(x0, y0, z0, 0); time.sleep(.35); tool.set_heading(0.0); time.sleep(.1)
    st = tool.state().get("player") or {}; ph = int(st.get("handle", 1))
    x, y, z = float(st.get("x", x0)), float(st.get("y", y0)), float(st.get("z", z0))
    handles = []
    for i in range(nh):
        dx = 0.0 if i == 0 else (-0.7 if i == 1 else 0.7)
        dy = dist if i == 0 else max(0.8, dist - 0.2)
        model = modelbase + (i % 3)
        q = tool.spawn_ped(8, model, x + dx, y + dy, z); th = q.get("handle", -1); handles.append(th); time.sleep(.2)
        tool.script(gt.ScriptBuilder().op(0x0223).i(th).i(1000.0))
    rec, followers, group_handle = recruit(tool, handles, ph); time.sleep(.25)
    check(checks, "crew_recruited", bool(rec.get("ok") and followers == nh),
          {"followers": followers, "expected": nh, "group_handle": group_handle, "homies": handles})
    tool.give_weapon(43, 100); tool.select_weapon(43); time.sleep(.3)
    # Main script starts the streamed camera activity automatically once the camera is held and
    # the free-play gates are clear (the synthetic skip_prologue leaves $0664=1).
    state0 = {}
    def ready():
        l2 = cam_locals(tool, 2); l4 = cam_locals(tool, 4); h = help_text(tool)
        state0.update({"l2": l2, "l4": l4, "help": h})
        return bool(l2 == 2 and h)
    rdy = wait_until(ready, timeout=3.0, interval=.15)
    check(checks, "camera_prompt_ready", bool(rdy and "camera" in active_names(tool)),
          {"locals": state0, "active": active_names(tool)})
    # First Tab: homie takes the camera and frames CJ.
    tool.pad_set(LeftShoulder1=255); time.sleep(.14); tool.pad_clear()
    held = {}
    def homie_has_camera():
        w = (tool.state().get("player") or {}).get("weapon") or {}
        l2 = cam_locals(tool, 2); h = help_text(tool)
        held.update({"weapon": w, "l2": l2, "help": h})
        return bool(int(w.get("type", -1) or 0) != 43 and l2 == 5 and h)
    got_cam = wait_until(homie_has_camera, timeout=3.0, interval=.12)
    check(checks, "homie_takes_camera", bool(got_cam), {"state": held})
    # Second Tab: take the photo; camera must come back to the player.
    tool.pad_set(LeftShoulder1=255); time.sleep(.14); tool.pad_clear()
    returned = {}
    def camera_returned():
        w = (tool.state().get("player") or {}).get("weapon") or {}
        l2 = cam_locals(tool, 2); l7 = cam_locals(tool, 7)
        returned.update({"weapon": w, "l2": l2, "l7": l7, "help": help_text(tool)})
        return bool(int(w.get("type", 0) or 0) == 43 and l2 == 2)
    back = wait_until(camera_returned, timeout=3.5, interval=.12)
    time.sleep(.25)
    w_end = (tool.state().get("player") or {}).get("weapon") or {}
    l2_end = cam_locals(tool, 2); l7_end = cam_locals(tool, 7)
    alive = ((tool.state().get("player") or {}).get("health") or 0)
    check(checks, "photo_taken_camera_returned", bool(back and int(w_end.get("type", 0) or 0) == 43),
          {"returned": returned, "weapon_end": w_end, "locals_end": {"l2": l2_end, "l7": l7_end},
           "extra_crew_reflected": l7_end, "state": state0, "alive": alive})

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--task", required=True)
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME)); ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT); ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args(); stamp = time.strftime("%Y%m%d_%H%M%S")
    out = Path(args.runtime) / f"homie_camera_{args.task}_{stamp}.json"; checks = []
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
