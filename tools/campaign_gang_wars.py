#!/usr/bin/env python3
"""Parallel gang-war campaign: gang areas on minimap/menu map and offensive/defensive state stages."""
from __future__ import annotations
import argparse, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_overlooks import DEFAULT_DLL, DEFAULT_GAME, DEFAULT_RUNTIME, launch

def gs(tool):
    return tool.gang_state()

def best_enemy_zone(st):
    cand = []
    for z in st.get("active_zone_overlays", []):
        g = z.get("gangs") or [0, 0, 0]
        enemy = int(g[0]) + int(g[2])
        if enemy > 0:
            cand.append((enemy, z))
    cand.sort(key=lambda x: -x[0])
    return cand[0][1] if cand else None

def run(task, tool, checks):
    def check(name, ok, detail=None):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
    if task == "overlay_minimap":
        on = tool.gang_action("overlay_on"); time.sleep(0.5)
        st = gs(tool); alive = bool(tool.state().get("player"))
        zones = st.get("active_zone_overlays", [])
        ok = bool(on.get("ok") and st.get("active") and st.get("zones_on", 0) + st.get("zones_flashing", 0) > 0 and
                  st.get("legend_group_gang") == 1 and len(zones) > 0 and alive)
        check("gang_overlay_minimap", ok, {"state": st, "alive": alive})
        off = tool.gang_action("overlay_off"); time.sleep(0.4); st2 = gs(tool)
        check("gang_overlay_off", bool(off.get("ok") and not st2.get("active") and st2.get("zones_on", 0) == 0 and st2.get("zones_flashing", 0) == 0 and tool.state().get("player")),
              {"state2": {k: st2.get(k) for k in ("active", "zones_on", "zones_flashing")}})
    elif task == "overlay_map":
        on = tool.gang_action("overlay_on"); time.sleep(0.3)
        tool.menu_open(); time.sleep(0.3); tool.menu_show(5); time.sleep(0.9)
        st = gs(tool); rs = tool.radar_state(); ms = tool.menu_state(); alive = bool(tool.state().get("player"))
        ok = bool(on.get("ok") and ms.get("active") and ms.get("current_screen") == 5 and st.get("active") and
                  st.get("zones_on", 0) + st.get("zones_flashing", 0) > 0 and st.get("legend_group_gang") == 1 and alive)
        check("gang_overlay_menu_map", ok, {"menu": {k: ms.get(k) for k in ("active", "current_screen")},
              "gang": {k: st.get(k) for k in ("active", "state", "zones_on", "zones_flashing", "zones_gang_total", "legend_group_gang")},
              "radar": {k: rs.get(k) for k in ("gang_active", "zones_revealed")}, "alive": alive})
        tool.menu_close(); time.sleep(0.2)
    elif task == "offensive":
        # Fill zone overlays while inactive so the defensive war timer does not fire first.
        tool.gang_action("fill_zones", off=0); time.sleep(0.3)
        st0 = gs(tool); z = best_enemy_zone(st0)
        if not z:
            check("offensive_zone_available", False, {"state": {k: st0.get(k) for k in ("zones_gang_total", "active")}}); return
        tool.teleport(z["cx"], z["cy"], 20.0, 0); time.sleep(0.8)
        tool.gang_action("set_state", state2=0, next_attack=999999.0)
        tool.gang_action("active_on")
        tool.gang_action("start_offensive"); time.sleep(0.5)
        st1 = gs(tool); seen = [st1.get("state")]
        check("offensive_started", bool(st1.get("active") and st1.get("state") == 1 and st1.get("fight_zone")),
              {"zone_choice": z, "state": {k: st1.get(k) for k in ("active", "state", "state2", "gang1", "gang2", "war_ferocity", "fight_zone", "fight_zone_info")}})
        # let game Update create wave 1 after the 10 s delay (streaming may need a few retries)
        tool.gang_action("elapse", value=11000); time.sleep(2.0)
        st2 = gs(tool); seen.append(st2.get("state"))
        for _ in range(6):
            if st2.get("state") == 2: break
            tool.gang_action("elapse", value=11000); tool.gang_action("update"); time.sleep(0.7)
            st2 = gs(tool); seen.append(st2.get("state"))
        check("offensive_wave1", bool(st2.get("state") == 2), {"state": {k: st2.get(k) for k in ("state", "war_ferocity", "fight_timer", "state2")}, "seen": seen})
        if st2.get("state") != 2:
            res = {"seen": seen}; return
        # wave1 cleared -> WAIT2 -> wave2 -> WAIT3 -> wave3 -> victory
        tool.gang_action("release_wave"); time.sleep(0.25); tool.gang_action("update"); time.sleep(0.4)
        st3 = gs(tool); seen.append(st3.get("state"))
        check("offensive_wait_wave2", bool(st3.get("state") == 3), {"state": st3.get("state"), "seen": seen})
        if st3.get("state") == 3:
            tool.gang_action("elapse", value=11000); time.sleep(2.0)
            st4 = gs(tool); seen.append(st4.get("state"))
            for _ in range(6):
                if st4.get("state") == 4: break
                tool.gang_action("elapse", value=11000); tool.gang_action("update"); time.sleep(0.7)
                st4 = gs(tool); seen.append(st4.get("state"))
        else:
            st4 = st3
        check("offensive_wave2_reached", bool(st4.get("state") == 4), {"state": st4.get("state"), "seen": seen})
        if st4.get("state") == 4:
            tool.gang_action("release_wave"); time.sleep(0.25); tool.gang_action("update"); time.sleep(0.4)
            st5 = gs(tool); seen.append(st5.get("state"))
            check("offensive_wait_wave3", bool(st5.get("state") == 5), {"state": st5.get("state"), "seen": seen})
            if st5.get("state") == 5:
                tool.gang_action("elapse", value=11000); time.sleep(2.0)
                st6 = gs(tool); seen.append(st6.get("state"))
                for _ in range(6):
                    if st6.get("state") == 6: break
                    tool.gang_action("elapse", value=11000); tool.gang_action("update"); time.sleep(0.7)
                    st6 = gs(tool); seen.append(st6.get("state"))
            else:
                st6 = st5
            check("offensive_wave3_reached", bool(st6.get("state") == 6), {"state": st6.get("state"), "seen": seen})
            if st6.get("state") == 6:
                tool.gang_action("release_wave"); time.sleep(0.25); tool.gang_action("update"); time.sleep(0.8)
        stf = gs(tool); seen.append(stf.get("state"))
        check("offensive_stages_complete", bool(1 in seen and 2 in seen and 3 in seen and 4 in seen and 5 in seen and 6 in seen and stf.get("state") == 0),
              {"seen": seen, "final": {k: stf.get(k) for k in ("state", "active", "territory_pct")}})
    elif task == "defensive":
        tool.gang_action("set_state", state=0, state2=0, next_attack=999999.0)
        tool.gang_action("active_on"); time.sleep(0.2)
        tool.gang_action("set_state", next_attack=-5.0)
        for _ in range(8):
            tool.gang_action("update"); time.sleep(0.25)
            st = gs(tool)
            if st.get("state2") == 1: break
        st = gs(tool); seen = [st.get("state2")]
        detail = {"state": {k: st.get(k) for k in ("active", "state", "state2", "gang1", "point_of_attack", "radar_blip", "fight_timer", "time_till_next_attack")}}
        if st.get("state2") == 1:
            poa = st.get("point_of_attack") or [0, 0, 0]
            # Stand 55 m from the attack point (within the 70 m trigger, beyond the 40 m node margin).
            tool.teleport(poa[0] + 55.0, poa[1], poa[2] + 2.0, 0); time.sleep(0.8)
            for _ in range(16):
                tool.gang_action("elapse", value=0); tool.gang_action("update"); time.sleep(0.4)
                st = gs(tool); seen.append(st.get("state2"))
                if st.get("state2") != 1: break
        st2 = gs(tool); seen.append(st2.get("state2"))
        check("defensive_started_or_fought", bool(st2.get("state2") == 2), dict(detail, now={k: st2.get(k) for k in ("state2", "point_of_attack", "radar_blip", "gang1", "fight_timer")}, seen=seen))
        if st2.get("state2") == 2:
            tool.gang_action("release_wave"); time.sleep(0.2); tool.gang_action("update"); time.sleep(0.6)
            st3 = gs(tool); seen.append(st3.get("state2"))
            check("defensive_wave_cleared", bool(st3.get("state2") == 0), {"state2": st3.get("state2"), "seen": seen})
        else:
            check("defensive_wave_cleared", False, {"state2": st2.get("state2"), "seen": seen})

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--task", required=True, choices=["overlay_minimap", "overlay_map", "offensive", "defensive"])
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME)); ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT); ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args(); stamp = time.strftime("%Y%m%d_%H%M%S")
    out = Path(args.runtime) / f"gang_wars_{args.task}_{stamp}.json"; checks = []; pid = client = None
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
                         ensure_ascii=False)[:2200], flush=True)
    sys.exit(0 if res.get("ok") else 1)

if __name__ == "__main__":
    main()
