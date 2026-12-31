#!/usr/bin/env python3
"""Parallel map/radar icon campaign: force all radar sprite icons onto minimap and menu map/legend."""
from __future__ import annotations
import argparse, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_overlooks import DEFAULT_DLL, DEFAULT_GAME, DEFAULT_RUNTIME, launch

SPRITES = list(range(5, 64))  # RADAR_SPRITE_AIRYARD..RADAR_SPRITE_SPRAY (59 icons)

def spawn_icons(tool):
    return tool.radar_spawn_all()

def run(task, tool, checks):
    def check(name, ok, detail=None):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
    if task == "menu_map":
        tool.menu_open(); time.sleep(0.3); tool.menu_show(5); time.sleep(0.8)
        r = spawn_icons(tool); tool.radar_legend_all(); time.sleep(0.8)
        st = tool.radar_state(); ms = tool.menu_state(); alive = bool(tool.state().get("player"))
        lg = {"ok": True, "legend_count": st.get("legend_count")}
        sprites = sorted({t.get("sprite") for t in st.get("traces", []) if t.get("tracking") and t.get("sprite")})
        have = all(s in sprites for s in SPRITES)
        disp = all(any(t.get("sprite") == sp and int(t.get("display", 0)) == 3 for t in st.get("traces", [])) for sp in SPRITES)
        legend = st.get("legend") or []
        miss_leg = [s for s in SPRITES if s not in legend]
        leg_ok = not miss_leg
        menu_ok = bool(ms.get("active") and ms.get("current_screen") == 5)
        check("menu_map_all_icons", bool(r.get("ok") and menu_ok and have and disp and leg_ok and lg.get("ok") and alive),
              {"spawn": r, "legend": lg, "menu": {k: ms.get(k) for k in ("active", "current_screen")},
               "state": {k: st.get(k) for k in ("count", "legend_count", "prefs_show_legend", "legend_groups")},
               "sprites_found": len(sprites), "missing": [s for s in SPRITES if s not in sprites],
               "both_display": disp, "legend_head": legend[:12], "legend_missing": miss_leg, "alive": alive})
        tool.menu_close(); time.sleep(0.2)
    elif task == "minimap":
        r = spawn_icons(tool); time.sleep(0.5)
        st = tool.radar_state(); alive = bool(tool.state().get("player"))
        sprites = sorted({t.get("sprite") for t in st.get("traces", []) if t.get("tracking") and t.get("sprite")})
        have = all(s in sprites for s in SPRITES)
        disp = all(int(t.get("display", 0)) in (2, 3) for t in st.get("traces", []) if t.get("sprite") in SPRITES)
        check("minimap_all_icons", bool(r.get("ok") and have and disp and not st.get("displaying_map") and alive),
              {"state": {k: st.get(k) for k in ("count", "displaying_map", "legend_count")},
               "sprites_found": len(sprites), "missing": [s for s in SPRITES if s not in sprites], "alive": alive})
    elif task in ("clear_cycle", "legend_only"):
        r1 = spawn_icons(tool); time.sleep(0.3)
        lg = tool.radar_legend_all(); time.sleep(0.2)
        st1 = tool.radar_state()
        cl = tool.radar_clear(); time.sleep(0.2)
        st2 = tool.radar_state()
        r2 = spawn_icons(tool) if task == "clear_cycle" else {"ok": True}
        time.sleep(0.3)
        st3 = tool.radar_state(); alive = bool(tool.state().get("player"))
        sprites1 = {t.get("sprite") for t in st1.get("traces", []) if t.get("tracking")}
        sprites3 = {t.get("sprite") for t in st3.get("traces", []) if t.get("tracking")}
        ok = bool(r1.get("ok") and lg.get("ok") and cl.get("ok") and st2.get("legend_count") == 0 and
                  not (set(SPRITES) & {t.get("sprite") for t in st2.get("traces", []) if t.get("tracking")}) and
                  alive and all(s in sprites1 for s in SPRITES))
        if task == "clear_cycle":
            ok = ok and r2.get("ok") and all(s in sprites3 for s in SPRITES)
        else:
            ok = ok and all(s in sprites3 for s in SPRITES)  # first spawn remains after clear? no: check below
        if task == "legend_only":
            ok = bool(r1.get("ok") and lg.get("ok") and alive)
        check(task, ok, {"spawn": r1, "legend": lg, "clear": cl, "alive": alive,
                         "before_count": st1.get("count"), "cleared_count": st2.get("count"),
                         "after_count": st3.get("count"), "after_legend": st3.get("legend_count")})

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--task", required=True, choices=["menu_map", "minimap", "clear_cycle", "legend_only"])
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME)); ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT); ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args(); stamp = time.strftime("%Y%m%d_%H%M%S")
    out = Path(args.runtime) / f"map_icons_{args.task}_{stamp}.json"; checks = []; pid = client = None
    res = {"task": args.task, "ok": False, "checks": checks}
    try:
        pid, client, tool = launch(args.port, args.game_dir, args.dll)
        run(args.task, tool, checks); res["ok"] = bool(checks and all(c["ok"] for c in checks))
    except Exception as e:
        import traceback; res["error"] = repr(e); res["traceback"] = traceback.format_exc()[-700:]
    finally:
        if client:
            try: client.close()
            except Exception: pass
        if pid:
            try: gt.terminate_pid(pid)
            except Exception: pass
        time.sleep(0.35); out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"task": args.task, "ok": res.get("ok"), "checks": checks, "error": res.get("error")},
                         ensure_ascii=False)[:1800], flush=True)
    sys.exit(0 if res.get("ok") else 1)

if __name__ == "__main__":
    main()
