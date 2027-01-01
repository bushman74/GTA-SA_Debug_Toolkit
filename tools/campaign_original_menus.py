#!/usr/bin/env python3
"""Timed campaign: verify all original GTA SA front-end menus, pages, text and navigation."""
from __future__ import annotations

import argparse, ctypes, ctypes.wintypes, json, os, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt

DEFAULT_DLL = Path(os.environ.get("GTA_TOOLKIT_DLL", str(Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll")))
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(Path(__file__).resolve().parents[2] / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))

# Screens whose display performs a file action (save/load/delete) or quits the process.
ACTION_SCREENS = {13, 14, 18, 43}
# Screen 5 (map) streams map sections and is only reachable in-game; it is verified in the in-game sweep.
FRONTEND_SKIP = {5} | ACTION_SCREENS
# One static table entry is only a placeholder replaced by the generic message screen at runtime.
KNOWN_DYNAMIC_KEYS = {("FET_SG", "FED_LWR")}


def wait_for(fn, timeout=20.0, interval=0.1):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = fn()
        if last:
            return last
        time.sleep(interval)
    return last


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.runtime) / f"original_menus_{stamp}.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    lf = log_path.open("a", encoding="utf-8")
    checks = []

    def ev(kind, name, ok=None, detail=None, start=None):
        rec = {"t": round(time.time(), 3), "kind": kind, "name": name}
        if start is not None:
            rec["elapsed_s"] = round(time.time() - start, 3)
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

    sa_path = Path(args.sa_ini)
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
        start = time.time()
        pid, port = gt.launch(Path(args.game_dir), Path(args.dll), args.port, timeout=60.0)
        ev("launch", "game", True, {"pid": pid, "port": port}, start)
        client = gt.connect(port, timeout=20.0)
        tool = gt.Tool(client)

        # Wait for the main menu to be active.
        st = wait_for(lambda: (lambda s: s if s.get("active") and s.get("textures_loaded") else None)(tool.menu_state()), timeout=30.0)
        check("main_menu_active", bool(st and st.get("main_menu")), st)

        ms = tool.menu_screens(True)
        screens = ms.get("screens", [])
        check("menu_table_56_screens", ms.get("ok") and ms.get("count") == 56 and len(screens) == 56,
              {"count": ms.get("count")})
        missing_text = []
        for s in screens:
            if s.get("titleKey") and not s.get("title"):
                missing_text.append({"screen": s["screen"], "key": s["titleKey"]})
            for e in s.get("entries", []):
                if e.get("key") and not e.get("text") and (s.get("titleKey"), e.get("key")) not in KNOWN_DYNAMIC_KEYS:
                    missing_text.append({"screen": s["screen"], "title": s.get("titleKey"), "key": e.get("key")})
        check("menu_text_resolved", not missing_text, {"missing": missing_text[:20]})

        # Enter the normal menu state (a real Enter + Back through ProcessUserInput).
        r1 = tool.menu_input(enter=1)
        time.sleep(0.12)
        st1 = tool.menu_state()
        check("menu_input_enter_load_screen", st1.get("current_screen") == 1, {"r": r1, "state": st1})
        tool.menu_input(back=1)
        st2 = wait_for(lambda: (lambda s: s if s.get("current_screen") == 34 else None)(tool.menu_state()), timeout=2.0)
        check("menu_input_back_to_mainmenu_screen", bool(st2), {"state": tool.menu_state()})

        # Front-end screens: display every screen that has no side effect on display.
        bad = []
        shown = 0
        for i in range(56):
            if i in FRONTEND_SKIP:
                continue
            r = tool.menu_show(i)
            time.sleep(0.10)
            s2 = tool.menu_state()
            resolved = s2.get("current_screen")
            ok = bool(r.get("ok") and s2.get("ok") and s2.get("active") and s2.get("textures_loaded")
                      and (resolved == i or (i == 42 and resolved == 34)))
            if ok:
                shown += 1
            else:
                bad.append({"screen": i, "resolved": resolved, "result": r, "state": s2})
                break
        check("frontend_screens_display", not bad and shown == 56 - len(FRONTEND_SKIP),
              {"shown": shown, "bad": bad[:2], "total_safe": 56 - len(FRONTEND_SKIP)})

        # Warning/action screen definitions are checked through the live screen table.
        defs = {}
        for i in sorted(ACTION_SCREENS):
            d = tool.menu_screen_info(i)
            defs[i] = d.get("info", {})
        check("action_screen_definitions", all(defs.get(i, {}).get("screen") == i for i in ACTION_SCREENS),
              {"screens": {str(k): {"title": v.get("titleKey"), "entries": [e.get("key") for e in v.get("entries", [])]} for k, v in defs.items()}})

        # Enter game and verify in-game pause menu and all screens including the map.
        r = tool.new_game()
        ev("new_game", "new_game", bool(r.get("ok")), r)
        player = wait_for(lambda: tool.state().get("player"), timeout=45.0, interval=0.4)
        check("player_ready", bool(player), player)
        tool.wait_freeplay()
        time.sleep(0.4)

        tool.menu_open()
        st = wait_for(lambda: (lambda s: s if s.get("active") else None)(tool.menu_state()), timeout=5.0)
        check("pause_menu_open", bool(st and st.get("active")), st)
        # The pause menu opens on the map page; go back to the pause root with real input.
        if st and st.get("current_screen") != 41:
            tool.menu_input(back=1)
            st = wait_for(lambda: (lambda s: s if s.get("current_screen") == 41 and s.get("active") else None)(tool.menu_state()), timeout=5.0)
        check("pause_menu_root", bool(st and st.get("current_screen") == 41), st)
        # Real navigation: Pause -> Options -> Display Setup -> Screen -> Back chain.
        tool.menu_option(5)  # Options
        r = tool.menu_input(enter=1)
        time.sleep(0.15)
        st = tool.menu_state()
        check("pause_to_options", st.get("current_screen") == 33, {"r": r, "state": st})
        tool.menu_option(2)  # Display Setup
        tool.menu_input(enter=1)
        time.sleep(0.15)
        st = tool.menu_state()
        check("options_to_display", st.get("current_screen") == 4, {"state": st})
        tool.menu_option(0)  # Screen
        tool.menu_input(enter=1)
        time.sleep(0.15)
        st = tool.menu_state()
        check("display_to_screen", st.get("current_screen") == 45, {"state": st})
        for want in (4, 33, 41):
            tool.menu_input(back=1)
            time.sleep(0.12)
            st = tool.menu_state()
            if st.get("current_screen") != want:
                break
        check("back_chain_returns_to_pause", st.get("current_screen") == 41, {"state": st})
        tool.menu_option(2)  # Map
        tool.menu_input(enter=1)
        time.sleep(0.15)
        st = tool.menu_state()
        check("pause_to_map", st.get("current_screen") == 5, {"state": st})
        tool.menu_input(back=1)
        time.sleep(0.15)
        st = tool.menu_state()
        check("map_back_to_pause", st.get("current_screen") == 41, {"state": st})

        # Native map legend menu: hold Space in the pause map screen.
        tool.menu_option(2)
        tool.menu_input(enter=1)
        wait_for(lambda: (lambda s: s if s.get("current_screen") == 5 else None)(tool.menu_state()), timeout=3.0)
        tool.key_set("space", 1)
        legend = wait_for(lambda: next((m for m in tool.script_menu_state().get("menus", [])
                                       if m.get("columns") == 2 and any(i.get("text") == "FED_BL1" for i in m.get("items", []))), None),
                          timeout=3.0, interval=0.1)
        check("map_legend_menu_open", bool(legend), legend)
        if legend:
            col1 = legend.get("columns_data", [{}, {}])[1].get("items", [])
            before_states = [i.get("text") for i in col1[:5]]
            tool.script_menu_select(0, menu_id=legend["id"], accept=True)
            time.sleep(0.25)
            legend2 = tool.script_menu_state()
            m2 = next((m for m in legend2.get("menus", []) if m.get("id") == legend["id"]), None)
            col1b = m2.get("columns_data", [{}, {}])[1].get("items", []) if m2 else []
            after_states = [i.get("text") for i in col1b[:5]]
            check("map_legend_menu_toggle", bool(m2 and before_states and after_states and before_states[0] != after_states[0]),
                  {"before": before_states, "after": after_states})
        else:
            check("map_legend_menu_toggle", False, {"reason": "menu did not open"})
        tool.key_clear()
        time.sleep(0.25)
        check("map_legend_menu_closes", not any(m.get("header") == "FEP_OPT" for m in tool.script_menu_state().get("menus", [])),
              tool.script_menu_state())
        tool.menu_input(back=1)
        st = wait_for(lambda: (lambda s: s if s.get("current_screen") == 41 else None)(tool.menu_state()), timeout=3.0)

        # In-game screen sweep: every screen except the three file-action screens and quit.
        bad = []
        shown = 0
        for i in range(56):
            if i in ACTION_SCREENS:
                continue
            r = tool.menu_show(i)
            time.sleep(0.10)
            s2 = tool.menu_state()
            resolved = s2.get("current_screen")
            ok = bool(r.get("ok") and s2.get("ok") and s2.get("active") and s2.get("textures_loaded")
                      and (resolved == i or (i == 42 and resolved == 41)))
            if ok:
                shown += 1
            else:
                bad.append({"screen": i, "resolved": resolved, "result": r, "state": s2})
                break
        check("ingame_screens_display", not bad and shown == 52, {"shown": shown, "bad": bad[:2]})

        tool.menu_show(41)
        time.sleep(0.15)
        tool.menu_close()
        st = wait_for(lambda: (lambda s: s if not s.get("active") else None)(tool.menu_state()), timeout=5.0)
        check("pause_menu_close", bool(st and not st.get("active")), st)

        # Real quit flow: reopen pause menu, choose Quit (row 6), confirm screen 35, choose Yes.
        tool.menu_open()
        st = wait_for(lambda: (lambda s: s if s.get("active") else None)(tool.menu_state()), timeout=5.0)
        if st and st.get("current_screen") != 41:
            tool.menu_input(back=1)
            wait_for(lambda: (lambda s: s if s.get("current_screen") == 41 else None)(tool.menu_state()), timeout=3.0)
        tool.menu_option(6)
        tool.menu_input(enter=1)
        st = wait_for(lambda: (lambda s: s if s.get("current_screen") == 35 else None)(tool.menu_state()), timeout=3.0)
        check("quit_confirm_screen", bool(st and st.get("screen", {}).get("titleKey") == "FET_QG"), st)
        tool.menu_option(2)  # Yes
        tool.menu_input(enter=1)
        deadline = time.time() + 8.0
        exited = False
        while time.time() < deadline:
            h = gt._kernel32.OpenProcess(0x1000, False, int(pid))
            if not h:
                exited = True
                break
            code = ctypes.wintypes.DWORD(0)
            gt._kernel32.GetExitCodeProcess(h, ctypes.byref(code))
            gt._kernel32.CloseHandle(h)
            if code.value != 259:
                exited = True
                break
            time.sleep(0.2)
        check("quit_screen_exits", exited, {"pid": pid})

        summary = {"checks": checks, "passed": sum(1 for c in checks if c["ok"]), "failed": sum(1 for c in checks if not c["ok"])}
        ev("done", "original_menus", summary["failed"] == 0, summary)
    except Exception as e:
        ev("error", "original_menus", False, repr(e))
        summary = {"checks": checks, "error": repr(e), "failed": sum(1 for c in checks if not c["ok"]) or 1}
        raise
    finally:
        if client:
            try:
                client.close()
            except Exception:
                pass
        if pid:
            gt.terminate_pid(pid)
        if sa_backup is not None:
            sa_path.write_text(sa_backup, encoding="utf-8")
        lf.close()
    return 0 if summary.get("failed", 1) == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
