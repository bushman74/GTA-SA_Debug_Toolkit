#!/usr/bin/env python3
"""Timed campaign: Pay 'n' Spray garage resprays and repairs the player's vehicle for $100."""
from __future__ import annotations
import argparse, json, os, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
DEFAULT_DLL = Path(os.environ.get("GTA_TOOLKIT_DLL", str(Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll")))
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(Path(__file__).resolve().parents[2] / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))

def main():
    ap = argparse.ArgumentParser()
    for k, d in [("--game-dir", DEFAULT_GAME), ("--dll", DEFAULT_DLL), ("--sa-ini", DEFAULT_SA_INI), ("--runtime", DEFAULT_RUNTIME)]:
        ap.add_argument(k, default=str(d))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S"); log_path = Path(args.runtime) / f"paynspray_{stamp}.jsonl"; log_path.parent.mkdir(parents=True, exist_ok=True)
    lf = log_path.open("a", encoding="utf-8"); checks = []
    def ev(kind, name, ok=None, detail=None):
        rec = {"t": round(time.time(), 3), "kind": kind, "name": name}
        if ok is not None: rec["ok"] = bool(ok)
        if detail is not None: rec["detail"] = detail
        lf.write(json.dumps(rec, ensure_ascii=False) + "\n"); lf.flush(); print(json.dumps(rec, ensure_ascii=False)[:600], flush=True)
    def check(name, ok, detail=None):
        checks.append({"name": name, "ok": bool(ok), "detail": detail}); ev("check", name, bool(ok), detail)
    sa_path = Path(args.sa_ini); sa_backup = None; pid = client = tool = None
    try:
        if sa_path.exists():
            sa_backup = sa_path.read_text(encoding="utf-8"); t = sa_backup
            for k, v in [("Resolution", "Resolution=800x600x32"), ("WindowMode", "WindowMode=windowed"),
                         ("SkipDeviceWindow", "SkipDeviceWindow=1"), ("SkipIntro", "SkipIntro=1"),
                         ("RendererNote", "RendererNote="), ("RendererStarting", "RendererStarting="),
                         ("CrashReportShown", "CrashReportShown="), ("MenuStyle", "MenuStyle=0")]:
                t = re.sub(rf"(?m)^{k}=.*$", v, t)
            sa_path.write_text(t, encoding="utf-8")
        last_err = None
        for attempt in range(2):
            pid = client = tool = None
            try:
                pid, port = gt.launch(Path(args.game_dir), Path(args.dll), args.port + attempt * 7, timeout=40)
                client = gt.Client(port=port, timeout=25); tool = gt.Tool(client); time.sleep(0.9)
                deadline = time.time() + 15
                while time.time() < deadline:
                    try:
                        ms = tool.menu_state()
                        if ms.get("active") and ms.get("textures_loaded"): break
                    except Exception: pass
                    time.sleep(0.2)
                tool.new_game()
                deadline = time.time() + 45
                while time.time() < deadline:
                    if (tool.state() or {}).get("player"): break
                    time.sleep(0.25)
                else: raise RuntimeError("player never became ready")
                tool.wait_freeplay(); time.sleep(0.3); break
            except Exception as e:
                last_err = repr(e)
                if client:
                    try: client.close()
                    except Exception: pass
                if pid:
                    try: gt.terminate_pid(pid)
                    except Exception: pass
                time.sleep(1.0)
        else: raise RuntimeError("launch failed: " + str(last_err))
        garages = tool.garage_list().get("garages", [])
        chosen = next((g for g in garages if g.get("type") == 5 and g.get("state") == 1), None)
        if not chosen:
            raise RuntimeError("no open respray garage")
        x = (chosen["min"][0] + chosen["max"][0]) * 0.5
        y = (chosen["min"][1] + chosen["max"][1]) * 0.5
        z = chosen["base"][2] + 0.5
        tool.add_score(5000); time.sleep(0.2)
        # Move the player and stream collisions around the garage before spawning the car there.
        tool.teleport(x, y, chosen["base"][2] + 0.3, 0)
        time.sleep(1.2)
        veh = tool.spawn_vehicle(411, x, y, chosen["base"][2] + 0.5, 90.0)
        vh = veh.get("handle", -1)
        time.sleep(0.3)
        warp = tool.warp_vehicle(vh)
        time.sleep(0.3)
        tool.script(gt.ScriptBuilder().op(548).i(vh).i(400))  # SET_CAR_HEALTH
        col = tool.vehicle_colour(vh, 1, 1)
        time.sleep(0.3)
        before_veh = tool.vehicle_info(vh)
        before = tool.state().get("player") or {}
        money0 = before.get("money")
        h0 = float(((before_veh.get("vehicle") or before_veh) if isinstance(before_veh, dict) else {}).get("health", 0) or 0)
        c0 = ((before_veh.get("vehicle") or before_veh) if isinstance(before_veh, dict) else {}).get("colour1")
        check("paynspray_entered", bool(chosen and veh.get("ok") and warp.get("ok") and h0 <= 500),
              {"garage": chosen, "spawn": veh, "warp": warp, "colour_set": col, "health": h0, "colour1": c0})
        repaired = False; after_veh = None; after = None; deadline = time.time() + 12; tick = 0
        while time.time() < deadline:
            time.sleep(0.4); tick += 1
            vi = tool.vehicle_info(vh); st = tool.state().get("player") or {}
            v = (vi.get("vehicle") or vi) if isinstance(vi, dict) else {}
            h = float(v.get("health", 0) or 0); m = st.get("money")
            g = next((x for x in tool.garage_list().get("garages", []) if x.get("index") == chosen["index"]), {})
            if tick % 2 == 0:
                ev("paynspray_poll", "state", None, {"tick": tick, "health": h, "money": m, "colour1": v.get("colour1"),
                    "pos": [v.get("x"), v.get("y"), v.get("z")], "player_vehicle": bool(st.get("vehicle")),
                    "garage_state": g.get("state"), "garage_openness": g.get("openness")})
            if h > 900 or (m is not None and money0 is not None and m < money0) or v.get("colour1") != c0:
                after_veh = vi; after = st
                if h > 900 and m is not None and money0 is not None and m < money0: repaired = True; break
        v_after = (after_veh.get("vehicle") or after_veh) if isinstance(after_veh, dict) else {}
        h_after = float(v_after.get("health", 0) or 0)
        c_after = v_after.get("colour1")
        m_after = (after or {}).get("money")
        check("paynspray_repaired_and_charged",
              bool(h0 <= 500 and h_after > 900 and m_after == money0 - 100 and c_after != c0),
              {"health_before": h0, "health_after": h_after, "money_before": money0, "money_after": m_after,
               "colour_before": c0, "colour_after": c_after, "colour1_tool": c_after})
        summary = {"checks": checks, "passed": sum(1 for c in checks if c["ok"]), "total": len(checks), "log": str(log_path)}
        ev("done", "paynspray", all(c["ok"] for c in checks), summary)
    except Exception as e:
        import traceback
        ev("error", "paynspray", False, {"error": repr(e), "traceback": traceback.format_exc()[-600:]})
    finally:
        if client:
            try: client.close()
            except Exception: pass
        if pid:
            try: gt.terminate_pid(pid)
            except Exception: pass
        time.sleep(0.5)
        if sa_backup is not None:
            try: sa_path.write_text(sa_backup, encoding="utf-8")
            except Exception: pass
        lf.close()
    print(json.dumps({"passed": sum(1 for c in checks if c["ok"]), "total": len(checks),
                      "failed": [c["name"] for c in checks if not c["ok"]]}, ensure_ascii=False), flush=True)
    sys.exit(0 if checks and all(c["ok"] for c in checks) else 1)

if __name__ == "__main__":
    main()
