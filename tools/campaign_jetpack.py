#!/usr/bin/env python3
"""Timed campaign: give the player the jetpack task and verify jetpack state and flight movement."""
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
    stamp = time.strftime("%Y%m%d_%H%M%S"); log_path = Path(args.runtime) / f"jetpack_{stamp}.jsonl"; log_path.parent.mkdir(parents=True, exist_ok=True)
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
        ph = tool.state()["player"]["handle"]
        st0 = tool.state().get("player") or {}
        z0 = float(st0.get("z", 0) or 0)
        task = tool.script(gt.ScriptBuilder().op(1959).i(ph))
        time.sleep(0.8)
        jet = tool.script(gt.ScriptBuilder().op(2572).i(0))
        st1 = tool.state().get("player") or {}
        z1 = float(st1.get("z", 0) or 0)
        check("jetpack_task_active", bool(task.get("ok") and jet.get("cond")),
              {"task": task, "is_player_using_jetpack": jet, "z_before": z0, "z_after": z1})
        # Fly upward/forward with W + Space.
        tool.key_set("w", 1); tool.key_set("space", 1); time.sleep(1.6); tool.key_clear()
        st2 = tool.state().get("player") or {}
        z2 = float(st2.get("z", z1) or z1)
        jet2 = tool.script(gt.ScriptBuilder().op(2572).i(0))
        check("jetpack_flight_moves", bool(z2 > z1 + 0.2 or abs(float(st2.get("x", st1.get("x", 0))) - float(st1.get("x", 0))) > 1.0),
              {"z_before": z1, "z_after": z2, "pos": [st2.get("x"), st2.get("y"), st2.get("z")], "jetpack": jet2})
        summary = {"checks": checks, "passed": sum(1 for c in checks if c["ok"]), "total": len(checks), "log": str(log_path)}
        ev("done", "jetpack", all(c["ok"] for c in checks), summary)
    except Exception as e:
        import traceback
        ev("error", "jetpack", False, {"error": repr(e), "traceback": traceback.format_exc()[-600:]})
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
