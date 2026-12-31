#!/usr/bin/env python3
"""Verified parallel batch 3: fire extinguisher, cutscene skip, overeating vomit, all restaurants, garages."""
from __future__ import annotations
import argparse, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_overlooks import DEFAULT_DLL, DEFAULT_GAME, DEFAULT_RUNTIME, launch

def run_task(task, tool, checks):
    def check(name, ok, detail=None):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        print(json.dumps({"task": task, "check": name, "ok": bool(ok), "detail": detail}, ensure_ascii=False)[:600], flush=True)
    st = tool.state().get("player") or {}
    px, py, pz = float(st.get("x", 2488)), float(st.get("y", -1668)), float(st.get("z", 13.3))
    if task == "fire_extinguisher":
        fx, fy, fz = px, py + 3.0, pz
        s = tool.fire_spawn(fx, fy, fz, 0.8); hf = s.get("handle", -1); time.sleep(.4)
        def is_ext(h):
            return bool(tool.script(gt.ScriptBuilder().op(720).i(h)).get("cond"))
        c0 = is_ext(hf)
        tool.give_weapon(42, 1000); tool.select_weapon(42); tool.set_heading(0.0); time.sleep(.2)
        tool.camera_set(mode=53, front=(fx, fy, fz), source=(px, py, pz + .7)); time.sleep(.2)
        tool.pad_set(ButtonCircle=255); time.sleep(2.0); tool.pad_clear(); time.sleep(.4)
        c1 = is_ext(hf)
        check("fire_spawned", bool(s.get("ok") and hf >= 0 and not c0), {"spawn": s, "extinguished": c0})
        check("extinguisher_extinguished_fire", bool(not c0 and c1), {"before": c0, "after": c1})
        tool.script(gt.ScriptBuilder().op(2432).f(fx).f(fy).f(fz).f(6.0))
    elif task == "cutscene_skip":
        seen = False; info = {}
        deadline = time.time() + 20
        while time.time() < deadline:
            info = tool.c.request("streaming_info", model=7)
            if info.get("cutsceneProcessing"): seen = True; break
            time.sleep(.25)
        if seen:
            tool.key_set("space", 1); time.sleep(.25); tool.key_clear(); time.sleep(1.0)
        info2 = tool.c.request("streaming_info", model=7); st2 = tool.state().get("player") or {}
        check("intro_cutscene_started", bool(seen), {"cutsceneProcessing": info.get("cutsceneProcessing")})
        check("space_skipped_cutscene", bool(seen and not bool(info2.get("cutsceneProcessing"))),
              {"after_cutsceneProcessing": info2.get("cutsceneProcessing"), "player_alive": bool(st2)})
    elif task == "overeating":
        tool.add_score(50000); tool.set_health(200); time.sleep(.2); tool.stat_set(21, 1000.0)
        entries = tool.entry_exits(limit=0).get("entries", [])
        ext = next((e for e in entries if e.get("title") == "FDBURG" and e.get("area", 0) == 0), None)
        check("food_place_found", bool(ext), {"entry": ext})
        bought = 0; vomit = False; menu_seen = 0
        if ext:
            for attempt in range(14):
                tool.teleport(ext["x"], ext["y"], ext["z"], 0)
                area = 0; deadline = time.time() + 3
                while time.time() < deadline:
                    time.sleep(.2); area = (tool.state().get("player") or {}).get("area", 0)
                    if area: break
                mx = my = mz = 0.0; deadline = time.time() + 5
                while time.time() < deadline:
                    def F(i): return (tool.script_global(i) or {}).get("float", 0.0)
                    mx, my, mz = F(0x0A98), F(0x0A9C), F(0x0AA0)
                    if abs(mx) > .01 and abs(my) > .01: break
                    time.sleep(.2)
                if mx or my: tool.teleport(mx, my, mz, area)
                sm = []; deadline = time.time() + 8
                while time.time() < deadline:
                    time.sleep(.2); sm = tool.script_menu_state().get("menus", [])
                    if sm: break
                if not sm: continue
                menu_seen += 1; mid = sm[0].get("id")
                tool.script_menu_select(0, menu_id=mid); time.sleep(.1)
                tool.pad_set(ButtonCross=255); time.sleep(.22); tool.pad_clear(); time.sleep(.6); bought += 1
                if tool.anim_active("EAT_Vomit_P", "FOOD").get("active") or tool.anim_active("Vomit", "FOOD").get("active"):
                    vomit = True; break
        check("food_purchases_attempted", bought >= 5 and menu_seen >= 1, {"bought": bought, "menus": menu_seen})
        check("overeating_vomit_triggered", bool(vomit), {"bought": bought, "fat_stat": tool.stat_get(21)})
    elif task == "restaurants_all":
        entries = tool.entry_exits(limit=0).get("entries", [])
        results = []; tool.add_score(50000); time.sleep(.2)
        for title in ("FDBURG", "FDCHICK", "FDPIZA", "FDREST1"):
            ext = next((e for e in entries if e.get("title") == title and e.get("area", 0) == 0), None)
            if not ext:
                results.append({"title": title, "found": False}); continue
            tool.teleport(ext["x"], ext["y"], ext["z"], 0)
            area = 0; deadline = time.time() + 4
            while time.time() < deadline:
                time.sleep(.2); area = (tool.state().get("player") or {}).get("area", 0)
                if area: break
            mx = my = mz = 0.0; deadline = time.time() + 5
            while time.time() < deadline:
                def F(i): return (tool.script_global(i) or {}).get("float", 0.0)
                mx, my, mz = F(0x0A98), F(0x0A9C), F(0x0AA0)
                if abs(mx) > .01 and abs(my) > .01: break
                time.sleep(.2)
            if mx or my: tool.teleport(mx, my, mz, area)
            sm = []; deadline = time.time() + 8
            while time.time() < deadline:
                time.sleep(.2); sm = tool.script_menu_state().get("menus", [])
                if sm: break
            if not sm:
                results.append({"title": title, "found": True, "menu": False}); continue
            m = sm[0]; results.append({"title": title, "found": True, "menu": True, "header": m.get("header"), "columns": len(m.get("columns_data", []))})
        check("restaurants_opened", len([r for r in results if r.get("menu")]) >= 3, {"results": results})
    elif task == "garages_remaining":
        gs = tool.garage_list().get("garages", [])
        opened = []
        for g in gs:
            mn, mx, base = g.get("min") or [0, 0], g.get("max") or [0, 0], g.get("base") or [0, 0, 0]
            cx = (float(mn[0]) + float(mx[0])) * .5; cy = (float(mn[1]) + float(mx[1])) * .5; cz = float(base[2])
            tool.teleport(cx, cy, cz + 1.0, 0); time.sleep(.25)
            cur = tool.garage_list().get("garages", [])
            if g["index"] < len(cur) and float(cur[g["index"]].get("openness", 0) or 0) > .05:
                opened.append(g["name"])
        check("garage_list_full", bool(gs and len(gs) == 50), {"count": len(gs)})
        check("garages_opened_by_player_placement", len(opened) >= 14, {"opened": len(opened), "names": opened})
    else:
        raise ValueError("unknown task " + task)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", required=True); ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL)); ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args(); stamp = time.strftime("%Y%m%d_%H%M%S")
    out = Path(args.runtime) / f"overlook3_{args.task}_{stamp}.json"
    checks = []; pid = client = None; res = {"task": args.task, "ok": False, "checks": checks}
    try:
        pid, client, tool = launch(args.port, args.game_dir, args.dll, skip_intro=(args.task != "cutscene_skip"))
        run_task(args.task, tool, checks)
        res["ok"] = bool(checks and all(c["ok"] for c in checks))
    except Exception as e:
        import traceback; res["error"] = repr(e); res["traceback"] = traceback.format_exc()[-1000:]
    finally:
        if client:
            try: client.close()
            except Exception: pass
        if pid:
            try: gt.terminate_pid(pid)
            except Exception: pass
        time.sleep(.4); out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"task": args.task, "ok": res.get("ok"), "passed": sum(1 for c in checks if c["ok"]), "total": len(checks), "failed": [c["name"] for c in checks if not c["ok"]], "error": res.get("error")}, ensure_ascii=False)[:700], flush=True)
    sys.exit(0 if res.get("ok") else 1)

if __name__ == "__main__":
    main()
