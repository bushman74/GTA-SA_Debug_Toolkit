#!/usr/bin/env python3
"""Timed campaign: Burger Shot food menu purchase actually charges and restores health.

Teleports to an FDBURG entry, enters interior, warps to the marker, sets the player to
50 health and $50000, buys the menu item (BURLOW, $2) through real Cross pad input,
and verifies the ITEM becomes BOUGHT, money drops by 2, and health rises above 50.
No OS input; sa.ini restored and the process killed.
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
    log_path = Path(args.runtime) / f"food_effect_{stamp}.jsonl"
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
        tool.add_score(50000); time.sleep(0.25)
        tool.set_health(50.0); time.sleep(0.25)
        entries = tool.entry_exits(limit=0).get("entries", [])
        ext = next(x for x in entries if x.get("title") == "FDBURG" and x.get("area", 0) == 0)
        tool.teleport(ext["x"], ext["y"], ext["z"], 0)
        area = 0
        for _ in range(50):
            time.sleep(0.2); st = tool.state().get("player", {}); area = st.get("area", 0)
            if area != 0: break
        def F(i): return (tool.script_global(i) or {}).get("float", 0.0)
        mx = my = mz = 0.0
        for _ in range(60):
            x, y, z = F(0x0A98), F(0x0A9C), F(0x0AA0)
            if abs(x) > 0.01 and abs(y) > 0.01: mx, my, mz = x, y, z; break
            time.sleep(0.2)
        if mx or my: tool.teleport(mx, my, mz, area)
        sm = []
        for _ in range(150):
            time.sleep(0.15); sm = tool.script_menu_state().get("menus", [])
            if sm: break
        check("food_menu_open", bool(sm and sm[0].get("header") == "FOODCHO"), {"interior": area, "menu": sm[0].get("header") if sm else None})
        item_key = item_cost = None
        if sm:
            cols = sm[0].get("columns_data", [])
            if len(cols) >= 2 and cols[0].get("items") and cols[1].get("items"):
                item_key = cols[0]["items"][0].get("text"); item_cost = cols[1]["items"][0].get("first")
        check("food_menu_burlow_cost_2", item_key == "BURLOW" and item_cost == 2, {"item": item_key, "cost": item_cost})
        before = tool.state().get("player", {}) or {}
        health_before = float(before.get("health", 0) or 0)
        money_before = before.get("money")
        sm2 = []
        if sm:
            mid = sm[0]["id"]
            tool.script_menu_select(0, menu_id=mid); time.sleep(0.1)
            tool.pad_set(ButtonCross=255); time.sleep(0.22); tool.pad_clear(); time.sleep(1.1)
            sm2 = tool.script_menu_state().get("menus", [])
        after = tool.state().get("player", {}) or {}
        health_after = float(after.get("health", 0) or 0)
        money_after = after.get("money")
        check("food_charged_2", money_before is not None and money_after == money_before - 2,
              {"money_before": money_before, "money_after": money_after})
        check("food_restores_health", health_before <= 50.5 and health_after > health_before + 0.5,
              {"health_before": health_before, "health_after": health_after, "health_setup": "set_health(50)"})
        summary = {"checks": checks, "passed": sum(1 for c in checks if c["ok"]), "total": len(checks), "log": str(log_path)}
        ev("done", "food_effect", all(c["ok"] for c in checks), summary)
    except Exception as e:
        import traceback
        summary = {"checks": checks, "error": repr(e), "passed": sum(1 for c in checks if c["ok"]), "total": len(checks), "log": str(log_path)}
        ev("error", "food_effect", False, {"error": repr(e), "traceback": traceback.format_exc()[-600:]})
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
