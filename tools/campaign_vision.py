#!/usr/bin/env python3
"""Timed campaign: night-vision, infrared/thermal vision and heat-haze script effects.

Uses script opcodes SET_NIGHT_VISION (2225), SET_INFRARED_VISION (2226),
SET_HEATHAZE_EFFECT (2301) and IS_NIGHT_VISION_ACTIVE (2461), checking the live
CPostEffects flags expose the requested vision mode and restore afterwards.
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
    for k, d in [("--game-dir", DEFAULT_GAME), ("--dll", DEFAULT_DLL), ("--sa-ini", DEFAULT_SA_INI), ("--runtime", DEFAULT_RUNTIME)]:
        ap.add_argument(k, default=str(d))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.runtime) / f"vision_{stamp}.jsonl"; log_path.parent.mkdir(parents=True, exist_ok=True)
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
        def op(code, *vals):
            b = gt.ScriptBuilder().op(code)
            for v in vals: b.i(v)
            return tool.script(b)
        base = tool.vision_state()
        op(2225, 1); time.sleep(0.15); night = tool.vision_state(); night_q = op(2461)
        op(2226, 1); time.sleep(0.15); ir = tool.vision_state(); ir_night_q = op(2461)
        op(2301, 1); time.sleep(0.15); hh = tool.vision_state()
        op(2226, 0); op(2301, 0); time.sleep(0.15); restored = tool.vision_state()
        check("night_vision_effect", bool(night.get("night_vision") and not night.get("infrared_vision") and night_q.get("cond")),
              {"base": base, "night": night, "is_night_vision_active": night_q})
        check("infrared_vision_effect", bool(ir.get("infrared_vision") and not ir.get("night_vision") and not ir_night_q.get("cond")),
              {"infrared": ir, "is_night_vision_active": ir_night_q})
        check("heat_haze_effect", bool(hh.get("heat_haze")), {"state": hh})
        check("vision_restored", bool(not restored.get("night_vision") and not restored.get("infrared_vision") and not restored.get("heat_haze")),
              {"state": restored})
        summary = {"checks": checks, "passed": sum(1 for c in checks if c["ok"]), "total": len(checks), "log": str(log_path)}
        ev("done", "vision", all(c["ok"] for c in checks), summary)
    except Exception as e:
        import traceback
        ev("error", "vision", False, {"error": repr(e), "traceback": traceback.format_exc()[-600:]})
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
