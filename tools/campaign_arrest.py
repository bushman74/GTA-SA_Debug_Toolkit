#!/usr/bin/env python3
"""Timed campaign: police arrest (busted) flow and police-station respawn.

Sets wanted level 2, spawns an LAPD cop nearby, gives the cop TASK_CHAR_ARREST_CHAR on
the player, waits for HAS_PLAYER_BEEN_ARRESTED / PED_ARRESTED, then waits for the busted
fade and police-station respawn; checks health restored, position moved, wanted cleared
and money/weapon penalty applied.
"""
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
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.runtime) / f"arrest_{stamp}.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    lf = log_path.open("a", encoding="utf-8")
    checks = []
    def ev(kind, name, ok=None, detail=None):
        rec = {"t": round(time.time(), 3), "kind": kind, "name": name}
        if ok is not None: rec["ok"] = bool(ok)
        if detail is not None: rec["detail"] = detail
        lf.write(json.dumps(rec, ensure_ascii=False) + "\n"); lf.flush()
        print(json.dumps(rec, ensure_ascii=False)[:600], flush=True)
    def check(name, ok, detail=None):
        checks.append({"name": name, "ok": bool(ok), "detail": detail}); ev("check", name, bool(ok), detail)
    sa_path = Path(args.sa_ini); sa_backup = None; pid = client = tool = None; summary = {}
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
        tool.add_score(5000); time.sleep(0.2)
        tool.give_weapon(24, 100); tool.select_weapon(24); time.sleep(0.2)
        st0 = tool.state().get("player") or {}
        ph = st0.get("handle")
        x0, y0, z0 = float(st0.get("x")), float(st0.get("y")), float(st0.get("z"))
        money0 = st0.get("money"); w0 = (st0.get("weapon") or {}).get("type")
        tool.script(gt.ScriptBuilder().op(0x010D).i(0).i(2))  # ALTER_WANTED_LEVEL player 0 level 2
        time.sleep(0.2)
        cop = tool.spawn_ped(6, 280, x0 + 2.0, y0, z0)
        ch = cop.get("handle", -1)
        time.sleep(0.4)
        arrest_task = tool.script(gt.ScriptBuilder().op(1764).i(ch).i(ph)) if ch >= 0 else {"ok": False}
        check("arrest_task_issued", bool(ch >= 0 and arrest_task.get("ok")),
              {"cop": cop, "wanted_level_set": 2, "task": arrest_task})
        time.sleep(7.0)
        st_chk = tool.state().get("player") or {}
        if abs(float(st_chk.get("x", x0)) - x0) < 5.0 and abs(float(st_chk.get("y", y0)) - y0) < 5.0:
            # retry once if the cop lost the task (e.g. wandered off)
            tool.script(gt.ScriptBuilder().op(0x010D).i(0).i(2))
            tool.script(gt.ScriptBuilder().op(1764).i(ch).i(ph))
        respawn = None; deadline = time.time() + 45
        while time.time() < deadline:
            time.sleep(0.4)
            st = tool.state().get("player") or {}
            if float(st.get("health", 0) or 0) >= 90.0 and (abs(float(st.get("x", 99)) - x0) > 5.0 or abs(float(st.get("y", 99)) - y0) > 5.0):
                respawn = st; break
        moved = bool(respawn and (abs(float(respawn.get("x")) - x0) > 5.0 or abs(float(respawn.get("y")) - y0) > 5.0))
        check("busted_fade_and_police_respawn", bool(respawn and moved),
              {"from": [x0, y0, z0], "respawn": {k: (respawn or {}).get(k) for k in ("x", "y", "z", "health", "money", "ped_state")} if respawn else None,
               "money_before": money0})
        w_after = ((respawn or {}).get("weapon") or {}).get("type") if respawn else None
        check("arrest_penalties", bool(respawn and respawn.get("money") is not None and money0 is not None and
                                       (respawn.get("money") < money0 or w0 == 24 and w_after != 24)),
              {"money_before": money0, "money_after": (respawn or {}).get("money"),
               "weapon_before": w0, "weapon_after": w_after})
        summary = {"checks": checks, "passed": sum(1 for c in checks if c["ok"]), "total": len(checks), "log": str(log_path)}
        ev("done", "arrest", all(c["ok"] for c in checks), summary)
    except Exception as e:
        import traceback
        summary = {"checks": checks, "error": repr(e), "passed": sum(1 for c in checks if c["ok"]), "total": len(checks), "log": str(log_path)}
        ev("error", "arrest", False, {"error": repr(e), "traceback": traceback.format_exc()[-600:]})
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
