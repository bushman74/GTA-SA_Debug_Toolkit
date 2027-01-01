#!/usr/bin/env python3
"""Timed campaign: vehicle explosion damage and wasted/hospital respawn.

Spawns a car and a nearby target ped away from the player, explodes the car through
the script command and checks the vehicle is destroyed and the target ped is hurt/killed.
Then kills the player with SET_CHAR_HEALTH 0 and waits for the wasted fade and hospital
respawn, checking health returns and position moves.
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
    log_path = Path(args.runtime) / f"core_hazards_{stamp}.jsonl"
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
        tool.add_score(5000); time.sleep(0.25)
        p = (tool.state() or {}).get("player") or {}
        px, py, pz = float(p.get("x", 2495.0)), float(p.get("y", -1668.0)), float(p.get("z", 13.5))
        # ---- Vehicle explosion and nearby target ped damage ----
        vx, vy, vz = px + 28.0, py + 4.0, pz + 0.5
        v = tool.spawn_vehicle(411, vx, vy, vz, 0.0)
        vh = v.get("handle", -1)
        ped = tool.spawn_ped(4, 7, vx + 1.3, vy, vz)
        phealth_handle = ped.get("handle", -1)
        time.sleep(0.5)
        def health_near(x, y, z, r=5.0):
            best = None
            for ped in tool.nearby_peds(x, y, z, radius=r, limit=32).get("entities", []):
                if ped.get("local"):
                    continue
                dx, dy, dz = ped.get("x", 99) - x, ped.get("y", 99) - y, ped.get("z", 99) - z
                d = dx * dx + dy * dy + dz * dz
                if best is None or d < best[0]:
                    best = (d, ped.get("health"), ped)
            return best
        ped_before = health_near(vx + 1.3, vy, vz, 5.0)
        vi_before = tool.vehicle_info(vh) if vh >= 0 else {}
        health_before = float((vi_before.get("vehicle") or vi_before).get("health", 0) or 0) if isinstance(vi_before, dict) else 0
        explode = tool.script(gt.ScriptBuilder().op(523).i(vh)) if vh >= 0 else {"ok": False, "error": "no vehicle"}
        time.sleep(1.8)
        ped_after = health_near(vx + 1.3, vy, vz, 25.0)
        vi_after = tool.vehicle_info(vh) if vh >= 0 else {}
        after_health = None
        if isinstance(vi_after, dict):
            after_health = (vi_after.get("vehicle") or vi_after).get("health")
        check("vehicle_explode_destroys", bool(explode.get("ok") and (not vi_after.get("ok") or after_health is None or float(after_health) <= 0)),
              {"vehicle": {"spawn": v, "before": vi_before, "after": vi_after}, "explode": explode})
        p_before = float((ped_before[1] if ped_before else 0) or 0)
        p_after = float((ped_after[1] if ped_after else 0) or 0)
        check("explosion_damages_nearby_ped",
              bool(phealth_handle >= 0 and ped_before is not None and (ped_after is None or p_after < p_before)),
              {"ped_handle": phealth_handle, "before": ped_before[1] if ped_before else None,
               "after": ped_after[1] if ped_after else None, "after_present": ped_after is not None})
        # ---- Wasted / hospital respawn ----
        st0 = (tool.state() or {}).get("player") or {}
        death_spot = [st0.get("x"), st0.get("y"), st0.get("z")]
        money0 = st0.get("money")
        tool.set_health(0)
        died = False; respawn = None
        deadline = time.time() + 25
        while time.time() < deadline:
            time.sleep(0.4)
            try:
                st = (tool.state() or {}).get("player") or {}
                if float(st.get("health", 100) or 0) <= 1.0:
                    died = True
                if died and float(st.get("health", 0) or 0) >= 90.0:
                    respawn = st
                    break
            except Exception:
                pass
        moved = False
        if respawn and death_spot[0] is not None:
            moved = abs(respawn.get("x", 0) - death_spot[0]) > 5.0 or abs(respawn.get("y", 0) - death_spot[1]) > 5.0
        check("wasted_fade_and_respawn", bool(respawn and moved),
              {"death_spot": death_spot, "money_before": money0, "died": died,
               "respawn": {k: respawn.get(k) for k in ("x", "y", "z", "health", "money", "area")} if respawn else None, "moved": moved})
        summary = {"checks": checks, "passed": sum(1 for c in checks if c["ok"]), "total": len(checks), "log": str(log_path)}
        ev("done", "core_hazards", all(c["ok"] for c in checks), summary)
    except Exception as e:
        import traceback
        summary = {"checks": checks, "error": repr(e), "passed": sum(1 for c in checks if c["ok"]), "total": len(checks), "log": str(log_path)}
        ev("error", "core_hazards", False, {"error": repr(e), "traceback": traceback.format_exc()[-600:]})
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
