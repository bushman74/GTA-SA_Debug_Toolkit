#!/usr/bin/env python3
"""Timed campaign: in-game MAP screen and isolated save/load/delete warning/action menus.

Uses a high isolated slot (default 900 -> GTASAsf901.b) in the user's GTA San Andreas
User Files folder, never touches existing saves (restores/removes only that slot) and
never accesses D:\\User Files\\Saved Games\\GTA SA. It verifies:
  * pause MAP screen 5 in-game (streaming initialized): stays active and responsive;
  * SCR_SAVE_WARNING_SCR (18) -> SCR_SAVE_SUCCESS (19) creates the isolated save file;
  * state change after save, then SCR_LOAD_WARNING (13) reloads the saved state and restores money;
  * SCR_DELETE_WARNING (14) -> SCR_DELETE_SUCCESS (15) deletes the isolated save file.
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
    ap.add_argument("--slot", type=int, default=900)
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.runtime) / f"menu_file_actions_{stamp}.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    lf = log_path.open("a", encoding="utf-8")
    checks = []

    def ev(kind, name, ok=None, detail=None):
        rec = {"t": round(time.time(), 3), "kind": kind, "name": name}
        if ok is not None:
            rec["ok"] = bool(ok)
        if detail is not None:
            rec["detail"] = detail
        lf.write(json.dumps(rec, ensure_ascii=False) + "\n")
        lf.flush()
        print(json.dumps(rec, ensure_ascii=False)[:600], flush=True)

    def check(name, ok, detail=None):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        ev("check", name, bool(ok), detail)

    def wait_for(fn, timeout=15.0, interval=0.12):
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            try:
                last = fn()
                if last:
                    return last
            except Exception:
                pass
            time.sleep(interval)
        return last

    sa_path = Path(args.sa_ini)
    save_dir = sa_path.parent
    slot = int(args.slot)
    slot_file = save_dir / f"GTASAsf{slot + 1}.b"
    slot_backup = None
    sa_backup = None
    pid = client = tool = None
    summary = {}
    try:
        if sa_path.exists():
            sa_backup = sa_path.read_text(encoding="utf-8")
            t = sa_backup
            for k, v in [("Resolution", "Resolution=800x600x32"), ("WindowMode", "WindowMode=windowed"),
                         ("SkipDeviceWindow", "SkipDeviceWindow=1"), ("SkipIntro", "SkipIntro=1"),
                         ("RendererNote", "RendererNote="), ("RendererStarting", "RendererStarting="),
                         ("CrashReportShown", "CrashReportShown="), ("MenuStyle", "MenuStyle=0")]:
                t = re.sub(rf"(?m)^{k}=.*$", v, t)
            sa_path.write_text(t, encoding="utf-8")
        if slot_file.exists():
            slot_backup = slot_file.read_bytes()
            slot_file.unlink()
        last_err = None
        for attempt in range(2):
            pid = client = tool = None
            try:
                pid, port = gt.launch(Path(args.game_dir), Path(args.dll), args.port + attempt * 7, timeout=40)
                client = gt.Client(port=port, timeout=25)
                tool = gt.Tool(client)
                time.sleep(0.9)
                wait_for(lambda: (lambda s: s if s.get("active") and s.get("textures_loaded") else None)(tool.menu_state()), timeout=15.0, interval=0.2)
                tool.new_game()
                if not wait_for(lambda: (tool.state() or {}).get("player"), timeout=45.0, interval=0.25):
                    raise RuntimeError("player never became ready")
                tool.wait_freeplay()
                time.sleep(0.3)
                break
            except Exception as e:
                last_err = repr(e)
                if client:
                    try: client.close()
                    except Exception: pass
                if pid:
                    try: gt.terminate_pid(pid)
                    except Exception: pass
                time.sleep(1.0)
        else:
            raise RuntimeError("launch failed: " + str(last_err))

        # ---- MAP screen 5 in-game (streaming initialized, player exists) ----
        tool.menu_open()
        st_open = wait_for(lambda: (lambda s: s if s.get("active") else None)(tool.menu_state()), timeout=5.0)
        tool.menu_show(5)
        time.sleep(0.8)
        st_map = tool.menu_state()
        ping = client.request("ping")
        check("ingame_map_screen5", bool(st_open and st_map.get("active") and st_map.get("current_screen") == 5 and ping.get("pong")),
              {"state": {k: st_map.get(k) for k in ("active", "current_screen", "displaying_map", "textures_loaded")}, "ping": ping})
        tool.menu_show(41)
        time.sleep(0.15)

        # ---- Save warning screen 18 -> success 19, isolated slot file ----
        tool.menu_set_slot(slot)
        r_set = tool.menu_state()
        r_save = tool.menu_show(18)
        save_warning_screen = r_save.get("current_screen")
        st_save = wait_for(lambda: (lambda s: s if s.get("current_screen") == 19 else None)(tool.menu_state()), timeout=15.0, interval=0.15)
        save_file_ok = slot_file.exists() and slot_file.stat().st_size > 1000
        check("save_warning_to_success", bool(save_warning_screen == 18 and st_save and save_file_ok),
              {"slot": slot, "file": str(slot_file), "warning_screen": save_warning_screen,
               "final_screen": (tool.menu_state() or {}).get("current_screen"), "save_slot_state": r_set.get("save_slot"),
               "file_size": slot_file.stat().st_size if slot_file.exists() else None})

        # ---- Change state (money), then load warning screen 13 restores saved state ----
        st_before = tool.state().get("player") or {}
        money_before = st_before.get("money")
        tool.add_score(12345)
        time.sleep(0.3)
        st_changed = tool.state().get("player") or {}
        money_changed = st_changed.get("money")
        tool.menu_set_slot(slot)
        r_load = tool.menu_show(13)
        load_warning_screen = r_load.get("current_screen")
        loaded = None
        deadline = time.time() + 35
        while time.time() < deadline:
            try:
                pm = (tool.state() or {}).get("player")
                ms = tool.menu_state()
                if pm and (pm.get("money") != money_changed or not ms.get("active")):
                    loaded = {"player": pm, "menu_active": ms.get("active"), "current_screen": ms.get("current_screen")}
                    break
            except Exception:
                pass
            time.sleep(0.4)
        check("load_warning_restores_save", bool(load_warning_screen == 13 and loaded and loaded["player"].get("money") == money_before),
              {"warning_screen": load_warning_screen, "money_before": money_before, "money_changed": money_changed,
               "loaded_money": (loaded or {}).get("player", {}).get("money"), "loaded": loaded})

        # ---- Delete warning screen 14 -> success 15 removes isolated slot file ----
        try:
            tool.menu_open()
        except Exception:
            pass
        wait_for(lambda: (lambda s: s if s.get("active") else None)(tool.menu_state()), timeout=6.0)
        tool.menu_show(41)
        time.sleep(0.15)
        tool.menu_set_slot(slot)
        r_del = tool.menu_show(14)
        delete_warning_screen = r_del.get("current_screen")
        st_del = wait_for(lambda: (lambda s: s if s.get("current_screen") == 15 else None)(tool.menu_state()), timeout=12.0, interval=0.15)
        deleted = not slot_file.exists()
        check("delete_warning_to_success", bool(delete_warning_screen == 14 and st_del and deleted),
              {"warning_screen": delete_warning_screen, "final_screen": (tool.menu_state() or {}).get("current_screen"), "file_exists": slot_file.exists()})

        summary = {"checks": checks, "passed": sum(1 for c in checks if c["ok"]), "total": len(checks), "log": str(log_path)}
        ev("done", "menu_file_actions", all(c["ok"] for c in checks), summary)
    except Exception as e:
        import traceback
        summary = {"checks": checks, "error": repr(e), "passed": sum(1 for c in checks if c["ok"]), "total": len(checks), "log": str(log_path)}
        ev("error", "menu_file_actions", False, {"error": repr(e), "traceback": traceback.format_exc()[-600:]})
    finally:
        if client:
            try: client.close()
            except Exception: pass
        if pid:
            try: gt.terminate_pid(pid)
            except Exception: pass
        time.sleep(0.5)
        try:
            if slot_file.exists():
                slot_file.unlink()
            if slot_backup is not None:
                slot_file.write_bytes(slot_backup)
        except Exception:
            pass
        if sa_backup is not None:
            try: sa_path.write_text(sa_backup, encoding="utf-8")
            except Exception: pass
        lf.close()
    print(json.dumps({"passed": sum(1 for c in checks if c["ok"]), "total": len(checks),
                      "failed": [c["name"] for c in checks if not c["ok"]]}, ensure_ascii=False), flush=True)
    sys.exit(0 if checks and all(c["ok"] for c in checks) else 1)


if __name__ == "__main__":
    main()
