#!/usr/bin/env python3
"""Timed campaign: drive the real Los Santos vehicle modification script (carmod1.scm).

Checks the garage trigger, main UPGRADE menu (available categories), colour submenu and
8x8 colour grid, navigation of the grid (preview colour), confirmation and money charge,
menu re-entry, and one real vehicle upgrade category (e.g. nitrous) with upgrade slot and
price verification.  Uses real Cross presses through the toolkit pad override hook.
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
    log_path = Path(args.runtime) / f"carmod_{stamp}.jsonl"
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
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        ev("check", name, bool(ok), detail)

    def wait_for(fn, timeout=15.0, interval=0.12):
        deadline = time.time() + timeout; last = None
        while time.time() < deadline:
            last = fn()
            if last: return last
            time.sleep(interval)
        return last

    def G(i):
        return (tool.script_global(i) or {}).get("int", 0)

    def menus():
        return tool.script_menu_state().get("menus", [])

    def main_menu():
        for m in menus():
            if m.get("header") == "UPGRADE" and m.get("columns") == 1 and m.get("total") > 1:
                return m
        return None

    def pad_press(name="ButtonCross", hold=0.22, wait=0.35):
        tool.pad_set(**{name: 255}); time.sleep(hold); tool.pad_clear(); time.sleep(wait)

    sa_path = Path(args.sa_ini); sa_backup = None; pid = client = tool = None; summary = {}
    try:
        if sa_path.exists():
            sa_backup = sa_path.read_text(encoding="utf-8"); t = sa_backup
            for k, v in [("Resolution", "Resolution=800x600x32"), ("WindowMode", "WindowMode=windowed"),
                         ("SkipDeviceWindow", "SkipDeviceWindow=1"), ("SkipIntro", "SkipIntro=1"),
                         ("RendererNote", "RendererNote="), ("RendererStarting", "RendererStarting="),
                         ("CrashReportShown", "CrashReportShown=")]:
                t = re.sub(rf"(?m)^{k}=.*$", v, t)
            sa_path.write_text(t, encoding="utf-8")
        stamp0 = time.time()
        pid, port = gt.launch(Path(args.game_dir), Path(args.dll), args.port, timeout=60.0)
        ev("launch", "game", True, {"pid": pid, "port": port})
        client = gt.connect(port, timeout=20.0); tool = gt.Tool(client)
        tool.new_game()
        player = wait_for(lambda: (tool.state().get("player") or None), timeout=45.0, interval=0.4)
        check("player_ready", bool(player), player)
        tool.wait_freeplay(); time.sleep(0.4)
        tool.add_score(30000); time.sleep(0.25)
        money0 = tool.state()["player"]["money"]
        check("score_seeded", money0 == 30000, {"money": money0})

        x, y, z = 1042.013, -1019.927, 31.127
        tool.teleport(x, y, z + 0.5, 0); time.sleep(1.2)
        v = tool.spawn_vehicle(411, x, y, z, 90.0)
        vh = v.get("handle", -1)
        check("car_spawned", bool(v.get("ok") and vh >= 0), v)
        tool.warp_vehicle(vh); time.sleep(1.0)
        # Let the car settle on the garage floor; the script's locate-stopped car check needs it stationary.
        settled = False
        for _ in range(32):
            vi = tool.vehicle_info(vh)
            spd = sum(abs(n) for n in (vi.get("moveSpeed") or [0, 0, 0]))
            if vi.get("valid") and vi.get("z", 99) < 32.4 and spd < 0.08:
                settled = True; break
            time.sleep(0.25)
        ev("settle", "vehicle", settled, {"z": tool.vehicle_info(vh).get("z"), "speed": tool.vehicle_info(vh).get("moveSpeed")})
        st = tool.state().get("player") or {}
        check("in_vehicle", bool(st.get("vehicle")), {"vehicle": st.get("vehicle")})
        tool.load_streamed_script(name="carmod1")
        sr = tool.start_streamed_script(name="carmod1")
        menu = wait_for(lambda: main_menu(), timeout=25.0, interval=0.25)
        check("carmod_menu_open", bool(menu), {"start": sr, "area": tool.state().get("player", {}).get("area")})
        if not menu:
            raise RuntimeError("carmod main menu did not open")

        rows = [it.get("text", "") for it in menu.get("columns_data", [{}])[0].get("items", []) if it.get("text")]
        check("carmod_main_categories", len(rows) >= 2,
              {"rows": rows[:12], "state_main": G(0x9D88), "state_sub": G(0x9D8C)})

        # --- Colour purchase (row 0 = CARM1, submenu CARCOL1 $150, 8x8 colour grid) ---
        color0 = tool.vehicle_info(vh).get("colour1")
        sel0 = tool.script_menu_select(0, menu_id=menu["id"])
        time.sleep(0.15)
        pad_press()  # open colour submenu
        sub = wait_for(lambda: next((m for m in menus() if m.get("header") == "UPGRADE" and m.get("columns") == 2 and m.get("total") == 1), None), timeout=5.0, interval=0.2)
        sub_items = (sub.get("columns_data") or [{}])[0].get("items", []) if sub else []
        sub_costs = (sub.get("columns_data") or [{}, {}])[1].get("items", []) if sub and len(sub.get("columns_data", [])) > 1 else []
        color_price = sub_costs[0].get("first") if sub_costs else None
        check("carmod_color_submenu", bool(sub and sub_items and sub_items[0].get("text") == "CARCOL1" and color_price == 150),
              {"items": [i.get("text") for i in sub_items], "price": color_price, "state_main": G(0x9D88), "state_sub": G(0x9D8C)})

        pad_press()  # choose colour row -> colour grid preview
        grid = wait_for(lambda: next((m for m in menus() if m.get("type") == 1 and m.get("total") == 64 and m.get("columns") == 8), None), timeout=6.0, interval=0.2)
        grid_colors = grid.get("grid_colors", []) if grid else []
        check("carmod_color_grid_open", bool(grid and len(grid_colors) == 64 and G(0x9D88) == 5 and G(0x9D8C) == 2),
              {"type": grid.get("type") if grid else None, "total": grid.get("total") if grid else None,
               "grid_first": grid_colors[:8], "state": [G(0x9D88), G(0x9D8C)]})
        # Reject grid cells are colour indexes; move to cell 1 with the menu API and check preview follows.
        gsel = tool.script_menu_select(1, menu_id=grid["id"]) if grid else {}
        time.sleep(0.4)
        grid_now = next((m for m in menus() if m.get("type") == 1), None)
        color_preview = tool.vehicle_info(vh).get("colour1")
        expected_preview = grid_colors[1] if len(grid_colors) > 1 else None
        check("carmod_color_grid_preview", bool(grid_now and grid_now.get("selected") == 1 and expected_preview is not None and color_preview == expected_preview),
              {"selected": grid_now.get("selected") if grid_now else None,
               "colour1": color_preview, "expected": expected_preview, "before": color0})

        pad_press()  # confirm colour purchase (charges 150 and applies)
        paid_color = wait_for(lambda: tool.state()["player"]["money"] == money0 - 150 and G(0x9D88) == 3 and main_menu(), timeout=12.0, interval=0.2)
        vi1 = tool.vehicle_info(vh)
        check("carmod_color_purchased", bool(paid_color and vi1.get("colour1") == expected_preview),
              {"money": tool.state()["player"]["money"], "colour1": vi1.get("colour1"),
               "expected": expected_preview, "state": [G(0x9D88), G(0x9D8C)]})

        # --- Real upgrade purchase: pick the nitrous category row (CARM6) and buy a part ---
        main2 = main_menu()
        upg_rows = [it.get("text", "") for it in main2.get("columns_data", [{}])[0].get("items", []) if it.get("text")] if main2 else []
        upg_ok = False
        upg_detail = {"available_rows": upg_rows}
        if main2 and len(upg_rows) >= 2:
            before_upgrades = tool.vehicle_info(vh).get("upgrades", [])
            money_before_upg = tool.state()["player"]["money"]
            tool.script_menu_select(1, menu_id=main2["id"]); time.sleep(0.15)
            pad_press()  # open nitro parts submenu
            sub2 = wait_for(lambda: next((m for m in menus() if m.get("header") == "UPGRADE"
                                          and any(it.get("text") and not it.get("text", "").startswith("CARM")
                                                  for it in m.get("items", []))), None), timeout=6.0, interval=0.2)
            parts = [it.get("text") for it in sub2.get("items", []) if it.get("text")] if sub2 else []
            upg_detail.update({"parts": parts, "total": sub2.get("total") if sub2 else None})
            if sub2 and parts:
                tool.script_menu_select(0, menu_id=sub2["id"]); time.sleep(0.15)
                pad_press()  # preview / request mod
                time.sleep(0.5)
                preview_upg = tool.vehicle_info(vh).get("upgrades", [])
                preview_added = [u for u in preview_upg if u not in before_upgrades and u >= 0]
                upg_detail.update({"preview_upgrades": preview_upg, "preview_added": preview_added,
                                   "preview_state": [G(0x9D88), G(0x9D8C)]})
                pad_press()  # confirm purchase
                paid_upg = wait_for(lambda: tool.state()["player"]["money"] < money_before_upg and G(0x9D88) == 3 and main_menu(), timeout=12.0, interval=0.2)
                vi2 = tool.vehicle_info(vh)
                after_upgrades = vi2.get("upgrades", [])
                added = [u for u in after_upgrades if u not in before_upgrades and u >= 0]
                cost_paid = money_before_upg - tool.state()["player"]["money"]
                upg_ok = bool(paid_upg and added and cost_paid > 0 and preview_added == added)
                upg_detail.update({"money_after": tool.state()["player"]["money"], "cost_paid": cost_paid,
                                   "before_upgrades": before_upgrades, "after_upgrades": after_upgrades,
                                   "added": added, "state": [G(0x9D88), G(0x9D8C)]})
            check("carmod_upgrade_purchased", upg_ok, upg_detail)
        else:
            check("carmod_upgrade_available", False, upg_detail)

        summary = {"checks": checks, "passed": sum(1 for c in checks if c["ok"]),
                   "failed": sum(1 for c in checks if not c["ok"]),
                   "elapsed_s": round(time.time() - stamp0, 2)}
        ev("done", "carmod", summary["failed"] == 0, summary)
    except Exception as e:
        ev("error", "carmod", False, repr(e))
        summary = {"checks": checks, "error": repr(e), "failed": sum(1 for c in checks if not c["ok"]) or 1}
        raise
    finally:
        if client:
            try: client.close()
            except Exception: pass
        if pid:
            try: gt.terminate_pid(pid)
            except Exception: pass
        if sa_backup is not None:
            sa_path.write_text(sa_backup, encoding="utf-8")
        lf.close()
    return 0 if summary.get("failed", 1) == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
