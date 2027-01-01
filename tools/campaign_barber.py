#!/usr/bin/env python3
"""Timed campaign: drive the real barber streamed script (barber.scm) through its menu.

Checks: enter BARBERS naturally, wait for the script-created HAIRCHO menu, verify its
columns/items/prices, navigate to a different row through the toolkit menu API, preview
the haircut with a real Cross press (pad override), verify the ped clothes/texture change,
then confirm with a second Cross press and verify the charge equals the menu price and
that the menu reopens.  No OS keyboard/mouse input is used.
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
    log_path = Path(args.runtime) / f"barber_{stamp}.jsonl"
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
            last = fn()
            if last:
                return last
            time.sleep(interval)
        return last

    def G(i):
        return (tool.script_global(i) or {}).get("int", 0)

    def menu_named(header, want_cols=None):
        sm = tool.script_menu_state()
        for m in sm.get("menus", []):
            if m.get("header") == header and (want_cols is None or m.get("columns") == want_cols):
                return m
        return None

    def pad_press(name="ButtonCross", hold=0.22, wait=0.3):
        tool.pad_set(**{name: 255})
        time.sleep(hold)
        tool.pad_clear()
        time.sleep(wait)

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
                         ("CrashReportShown", "CrashReportShown=")]:
                t = re.sub(rf"(?m)^{k}=.*$", v, t)
            sa_path.write_text(t, encoding="utf-8")
        stamp0 = time.time()
        pid, port = gt.launch(Path(args.game_dir), Path(args.dll), args.port, timeout=60.0)
        ev("launch", "game", True, {"pid": pid, "port": port})
        client = gt.connect(port, timeout=20.0)
        tool = gt.Tool(client)
        tool.new_game()
        player = wait_for(lambda: (tool.state().get("player") or None), timeout=45.0, interval=0.4)
        check("player_ready", bool(player), player)
        tool.wait_freeplay()
        time.sleep(0.4)
        tool.add_score(30000)
        time.sleep(0.25)
        money0 = tool.state()["player"]["money"]
        check("score_seeded", money0 == 30000, {"money": money0})

        # Walk into the BARBERS exterior marker; the game script moves us to the chair.
        tool.teleport(2070.9, -1793.8, 13.7, 0)
        inside = wait_for(lambda: tool.state()["player"]["area"] == 2, timeout=12.0, interval=0.25)
        check("barber_interior_entered", bool(inside), {"area": tool.state()["player"]["area"]})
        tool.teleport(414.3, -19.9, 1001.8, 2)
        menu = wait_for(lambda: menu_named("HAIRCHO", 2), timeout=15.0, interval=0.25)
        check("barber_menu_open", bool(menu), menu)
        if not menu:
            raise RuntimeError("HAIRCHO menu did not open")

        cols = menu.get("columns_data", [])
        header0 = cols[0].get("header", "") if cols else ""
        header1 = cols[1].get("header", "") if len(cols) > 1 else ""
        items = cols[0].get("items", []) if cols else []
        costs = cols[1].get("items", []) if len(cols) > 1 else []
        check("barber_menu_columns", menu.get("total") == 12 and header0 == "HAIRSTY" and header1 == "COST",
              {"header": menu.get("header"), "total": menu.get("total"), "columns": menu.get("columns"),
               "column_headers": [header0, header1]})
        names = [it.get("text", "") for it in items if it.get("text")]
        prices = [it.get("first") for it in costs]
        check("barber_menu_rows_and_prices", len(names) >= 8 and any(p and p > 0 for p in prices),
              {"names": names, "prices": prices})

        # Navigate to row 1 (TASH) through the toolkit menu API instead of only accepting default row 0.
        sel = tool.script_menu_select(1, menu_id=menu["id"])
        time.sleep(0.15)
        m2 = menu_named("HAIRCHO", 2)
        check("barber_menu_select_row", bool(sel.get("ok") and m2 and m2.get("selected") == 1 and m2.get("option") == -99),
              {"selected": m2.get("selected") if m2 else None, "option": m2.get("option") if m2 else None})

        clothes0 = tool.clothes_state()
        hair0 = list(clothes0.get("textures", []))
        money_before_first = tool.state()["player"]["money"]

        # First Cross: real CMenuSystem accept -> barber preview animation, clothes applied, not charged yet.
        pad_press()
        preview_done = wait_for(lambda: G(0x9840) == 7 and G(0x9914) == 0, timeout=14.0, interval=0.2)
        price = G(0x9810)
        clothes1 = tool.clothes_state()
        check("barber_preview_state", bool(preview_done and price > 0), {"state": G(0x9840), "sub": G(0x9914), "price": price})
        check("barber_preview_clothes_changed", clothes1.get("textures") != hair0,
              {"before_textures": hair0[:4], "after_textures": (clothes1.get("textures") or [])[:4]})
        check("barber_preview_not_charged", tool.state()["player"]["money"] == money_before_first,
              {"money": tool.state()["player"]["money"]})

        # Second Cross on the reopened/active script menu: purchase and charge.
        pad_press()
        paid = wait_for(lambda: tool.state()["player"]["money"] == money_before_first - price and G(0x9854) == 1,
                        timeout=14.0, interval=0.2)
        reopened = wait_for(lambda: menu_named("HAIRCHO", 2), timeout=8.0, interval=0.25)
        check("barber_purchase_charged", bool(paid),
              {"money": tool.state()["player"]["money"], "expected": money_before_first - price,
               "paid_flag": G(0x9854), "sub": G(0x9914)})
        check("barber_menu_reopened", bool(reopened and reopened.get("total") == 12),
              {"selected": reopened.get("selected") if reopened else None, "total": reopened.get("total") if reopened else None})
        clothes2 = tool.clothes_state()
        check("barber_haircut_persisted", clothes2.get("textures") == clothes1.get("textures"),
              {"textures": (clothes2.get("textures") or [])[:4]})

        summary = {"checks": checks, "passed": sum(1 for c in checks if c["ok"]),
                   "failed": sum(1 for c in checks if not c["ok"]),
                   "elapsed_s": round(time.time() - stamp0, 2)}
        ev("done", "barber", summary["failed"] == 0, summary)
    except Exception as e:
        ev("error", "barber", False, repr(e))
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
