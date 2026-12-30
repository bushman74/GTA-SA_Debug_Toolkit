#!/usr/bin/env python3
"""Timed campaign: real sprint movement and stamina drain/regeneration.

Reads float stat STAMINA (index 22), sets it to 1000 if readable, holds real W +
Space (GO_FORWARD + PED_SPRINT) through in-process key overrides for ~2.2 s, verifies
the player moves and the sprint animation (SPRINT_civi) runs, reads the stamina drop,
releases keys and checks stamina recovers after a rest.
"""
from __future__ import annotations

import argparse, json, math, os, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt

DEFAULT_DLL = Path(os.environ.get("GTA_TOOLKIT_DLL", str(Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll")))
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", "gta_sa"))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", Path.home() / "Documents" / "GTA San Andreas User Files" / "sa.ini"))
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
    log_path = Path(args.runtime) / f"sprint_{stamp}.jsonl"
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
        init_stat = tool.stat_get(22)
        tool.stat_set(22, 1000.0)
        time.sleep(0.15)
        st0 = tool.state().get("player") or {}
        x0, y0, z0 = float(st0.get("x", 0)), float(st0.get("y", 0)), float(st0.get("z", 0))
        stamina0 = float(tool.stat_get(22).get("value", 0) or 0)
        tool.key_set("w", 1); tool.key_set("space", 1)
        anim_seen = {}
        deadline = time.time() + 2.4
        while time.time() < deadline:
            time.sleep(0.15)
            for block in ("player", "ped"):
                for name in ("SPRINT_civi", "run_player", "walk_player"):
                    if tool.anim_active(name, block).get("active"):
                        anim_seen[f"{block}:{name}"] = True
        st1 = tool.state().get("player") or {}
        x1, y1, z1 = float(st1.get("x", 0)), float(st1.get("y", 0)), float(st1.get("z", 0))
        stamina1 = float(tool.stat_get(22).get("value", 0) or 0)
        tool.key_clear()
        moved = math.sqrt((x1 - x0) ** 2 + (y1 - y0) ** 2)
        check("sprint_moves_player", moved > 4.0, {"from": [x0, y0, z0], "to": [x1, y1, z1], "moved": moved})
        check("sprint_animation", bool(anim_seen.get("player:SPRINT_civi") or anim_seen.get("ped:SPRINT_civi")),
              {"seen": sorted(anim_seen.keys())})
        check("sprint_drains_stamina", stamina1 < stamina0 - 1.0,
              {"stamina_init": init_stat, "stamina_start": stamina0, "stamina_after": stamina1})
        time.sleep(1.8)
        stamina2 = float(tool.stat_get(22).get("value", 0) or 0)
        check("stamina_regenerates_after_rest", stamina2 > stamina1 + 0.5,
              {"stamina_after": stamina1, "stamina_rested": stamina2})
        summary = {"checks": checks, "passed": sum(1 for c in checks if c["ok"]), "total": len(checks), "log": str(log_path)}
        ev("done", "sprint", all(c["ok"] for c in checks), summary)
    except Exception as e:
        import traceback
        summary = {"checks": checks, "error": repr(e), "passed": sum(1 for c in checks if c["ok"]), "total": len(checks), "log": str(log_path)}
        ev("error", "sprint", False, {"error": repr(e), "traceback": traceback.format_exc()[-600:]})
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
