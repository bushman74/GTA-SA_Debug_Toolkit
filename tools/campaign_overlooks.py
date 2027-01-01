#!/usr/bin/env python3
"""Parallel mechanics batch 2: one isolated task per game instance (12 lanes)."""
from __future__ import annotations
import argparse, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt

DEFAULT_DLL = Path(os.environ.get("GTA_TOOLKIT_DLL", str(Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll")))
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))

def launch(port, game_dir, dll, skip_intro=True):
    last = None
    for attempt in range(2):
        pid = 0; client = None
        try:
            pid, p = gt.launch(Path(game_dir), Path(dll), port + attempt * 37, timeout=45, clear_crash_reports=False)
            client = gt.Client(port=p, timeout=25); tool = gt.Tool(client); time.sleep(.6)
            ms = {}
            deadline = time.time() + 40
            while time.time() < deadline:
                try:
                    gt.accept_device_selection()
                    ms = tool.menu_state()
                    if ms.get("active") and ms.get("textures_loaded"): break
                except Exception: pass
                time.sleep(.25)
            if not (ms.get("active") and ms.get("textures_loaded")):
                raise RuntimeError("menu not ready")
            tool.new_game()
            st = {}
            deadline = time.time() + 50
            while time.time() < deadline:
                try:
                    st = tool.state()
                    if st.get("player"): break
                except Exception: pass
                time.sleep(.3)
            else: raise RuntimeError("player not ready")
            if skip_intro:
                tool.wait_freeplay()
                time.sleep(1.5)
                for _ in range(4):
                    try: tool.skip_prologue()
                    except Exception: pass
                    time.sleep(.35)
                tool.wait_freeplay(initial_wait=0.2, timeout=10)
                time.sleep(.3)
            return pid, client, tool
        except Exception as e:
            last = repr(e)
            if client:
                try: client.close()
                except Exception: pass
            if pid:
                try: gt.terminate_pid(pid)
                except Exception: pass
            time.sleep(1.0)
    raise RuntimeError("launch: " + str(last))

def run_checks(task, tool, game_dir, checks):
    def check(name, ok, detail=None):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        print(json.dumps({"task": task, "check": name, "ok": bool(ok), "detail": detail}, ensure_ascii=False)[:600], flush=True)
    if task == "weather":
        tool.script(gt.ScriptBuilder().op(439))  # RELEASE_WEATHER
        for wid in range(23):
            tool.script(gt.ScriptBuilder().op(438).i(wid)); time.sleep(.10)
            w = tool.weather_get()
            check(f"weather_{wid}", w.get("new_weather") == wid and w.get("forced_weather") == wid, w)
        tool.script(gt.ScriptBuilder().op(439)); time.sleep(.15)
        check("release_weather", tool.weather_get().get("forced_weather") == -1, tool.weather_get())
    elif task == "time":
        for h in range(24):
            tool.script(gt.ScriptBuilder().op(192).i(h).i(15)); time.sleep(.07)
            c = tool.clock_get()
            check(f"hour_{h:02d}", c.get("hours") == h and c.get("minutes") in (15, 16), c)
    elif task == "combine":
        st = tool.state().get("player") or {}
        x, y, z = float(st.get("x", 2488)), float(st.get("y", -1668)), float(st.get("z", 13.3))
        v = tool.spawn_vehicle(532, x, y + 2.0, z + 0.5, 0.0); h = v.get("handle", -1)
        time.sleep(.4); tool.warp_vehicle(h); time.sleep(.5)
        peds = []
        for off in (10.0, 16.0, 22.0):
            q = tool.spawn_ped(4, 7, x + (off - 12) * 0.12, y + off, z)
            if q.get("handle", -1) >= 0: peds.append(q["handle"])
        time.sleep(.4)
        def ped_health(handle):
            near = tool.nearby_peds(x, y + 15.0, z, radius=35.0, limit=64)
            for e in near.get("entities", []):
                if ((int(e.get("slot", -1)) << 8) | int(e.get("ref", 0))) == handle:
                    return e.get("health")
            return None
        before = {q: ped_health(q) for q in peds}
        tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(25.0))
        time.sleep(4.0)
        after = {q: ped_health(q) for q in peds}
        st2 = tool.state(); pl = st2.get("player") or {}
        vi = tool.vehicle_info(h)
        hit = []
        for q in peds:
            b = before[q]; a = after[q]
            if b is not None and (a is None or float(a) < float(b) - 1.0 or float(a or 0) <= 0):
                hit.append({"ped": q, "before": b, "after": a})
        check("combine_vehicle_entered", bool(v.get("ok") and (st2.get("player") or {}).get("vehicle")), {"spawn": v})
        check("combine_moved", bool(vi.get("valid") and abs(float(vi.get("y", 0)) - (y + 2)) > 1.0), {"vehicle": vi})
        check("combine_ped_hits", bool(hit), {"before": before, "after": after, "hits": hit})
        for q in peds:
            try: tool.delete_ped(q)
            except Exception: pass
        try: tool.delete_vehicle(h)
        except Exception: pass
    elif task == "drowning":
        st = tool.state().get("player") or {}; ph = st.get("handle")
        tool.set_health(100); tool.teleport(0.0, -2700.0, 1.0, 0)
        sw = False
        deadline = time.time() + 5
        while time.time() < deadline:
            time.sleep(.25)
            if tool.script(gt.ScriptBuilder().op(2405).i(ph)).get("cond"): sw = True; break
        tool.set_health(100); time.sleep(.1)
        tool.key_set("lctrl", 1); time.sleep(.15); tool.key_set("w", 1)
        min_h = 100.0; min_z = 99.0
        deadline = time.time() + 5
        while time.time() < deadline:
            time.sleep(.25)
            p = tool.state().get("player") or {}
            min_z = min(min_z, float(p.get("z", 0) or 0))
            if min_z < -1.0: break
        # Breath capacity is thousands of units; start from an exhausted breath gauge to observe damage promptly.
        b0 = tool.player_breath()
        bset = tool.player_breath(set=0.0)
        deadline = time.time() + 8
        while time.time() < deadline:
            time.sleep(.25)
            p = tool.state().get("player") or {}
            hval = float(p.get("health", 100) or 0); zval = float(p.get("z", 0) or 0)
            min_h = min(min_h, hval); min_z = min(min_z, zval)
            if hval < 95.0: break
        tool.key_clear()
        p = tool.state().get("player") or {}
        check("ocean_swim_entered", sw, {"swimming": sw})
        check("dive_underwater", min_z < -1.0, {"min_z": min_z, "breath_before": b0, "breath_set": bset})
        check("drowning_damage", min_h < 99.5, {"min_health": min_h, "final": p})
    elif task == "vehicle_water":
        v = tool.spawn_vehicle(411, 0.0, -2700.0, 25.0, 0.0); h = v.get("handle", -1)
        time.sleep(4.5)
        vi = tool.vehicle_info(h)
        cond = tool.script(gt.ScriptBuilder().op(703).i(h)).get("cond") if h >= 0 else False
        z = float(vi.get("z", 999)) if vi.get("valid") else 999
        check("spawn_over_ocean", bool(v.get("ok") and h >= 0), v)
        check("vehicle_fell_into_water", bool(z < 2.0 or cond), {"vehicle": vi, "is_car_in_water": cond, "z": z})
        if vi.get("valid"):
            try: tool.delete_vehicle(h)
            except Exception: pass
    elif task == "horn_lights":
        st = tool.state().get("player") or {}
        x, y, z = float(st.get("x")), float(st.get("y")), float(st.get("z"))
        v = tool.spawn_vehicle(596, x + 2, y, z + .5, 0.0); h = v.get("handle", -1); time.sleep(.3)
        tool.warp_vehicle(h); time.sleep(.5)
        v0 = tool.vehicle_info(h)
        tool.pad_set(ShockButtonL=255); time.sleep(.20); v1p = tool.vehicle_info(h); tool.pad_clear(); time.sleep(.15)
        horn_ok = int(v1p.get("horn", 0) or 0) > 0 or v1p.get("horn_pattern") != v0.get("horn_pattern")
        v1k = v1p
        if not horn_ok:
            tool.key_set("H", 1); time.sleep(.20); v1k = tool.vehicle_info(h); tool.key_clear(); time.sleep(.15)
            horn_ok = int(v1k.get("horn", 0) or 0) > 0 or v1k.get("horn_pattern") != v0.get("horn_pattern")
        v1 = v1k
        check("horn_triggered", bool(horn_ok),
              {"before": {k: v0.get(k) for k in ("horn", "horn_pattern", "no_horn")},
               "pad_held": {k: v1p.get(k) for k in ("horn", "horn_pattern", "no_horn")},
               "after": {k: v1.get(k) for k in ("horn", "horn_pattern", "no_horn")}})
        tool.script(gt.ScriptBuilder().op(919).i(h).i(1)); time.sleep(.25)
        v2 = tool.vehicle_info(h)
        tool.script(gt.ScriptBuilder().op(919).i(h).i(0)); time.sleep(.25)
        v3 = tool.vehicle_info(h)
        check("siren_flag_toggle", v2.get("vehicle_flags") != v0.get("vehicle_flags") and v3.get("vehicle_flags") != v2.get("vehicle_flags"),
              {"f0": v0.get("vehicle_flags"), "f_on": v2.get("vehicle_flags"), "f_off": v3.get("vehicle_flags")})
        tool.leave_vehicle(); time.sleep(.1); tool.delete_vehicle(h)
        v = tool.spawn_vehicle(420, x + 2, y, z + .5, 0.0); h2 = v.get("handle", -1); time.sleep(.3)
        tool.warp_vehicle(h2); time.sleep(.4)
        t0 = tool.vehicle_info(h2)
        tool.script(gt.ScriptBuilder().op(534).i(h2).i(1)); time.sleep(.25)
        t1 = tool.vehicle_info(h2)
        tool.script(gt.ScriptBuilder().op(534).i(h2).i(0)); time.sleep(.25)
        t2 = tool.vehicle_info(h2)
        check("taxi_lights_toggle", t1.get("auto_flags") != t0.get("auto_flags") and t2.get("auto_flags") != t1.get("auto_flags"),
              {"a0": t0.get("auto_flags"), "a1": t1.get("auto_flags"), "a2": t2.get("auto_flags")})
        tool.leave_vehicle(); tool.delete_vehicle(h2)
    elif task == "rc":
        st = tool.state().get("player") or {}; x, y, z = float(st.get("x")), float(st.get("y")), float(st.get("z"))
        v = tool.spawn_vehicle(441, x + 2, y, z + .5, 0.0); h = v.get("handle", -1); time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.5)
        p0 = tool.state().get("player") or {}
        model = ((p0.get("vehicle") or {}) if isinstance(p0.get("vehicle"), dict) else {}).get("model")
        vi0 = tool.vehicle_info(h)
        tool.script(gt.ScriptBuilder().op(0x04BA).i(h).f(15.0)); time.sleep(1.5)
        vi1 = tool.vehicle_info(h)
        moved = 0.0
        if vi0.get("valid") and vi1.get("valid"):
            moved = ((float(vi1.get("x", 0)) - float(vi0.get("x", 0))) ** 2 + (float(vi1.get("y", 0)) - float(vi0.get("y", 0))) ** 2) ** .5
        check("rc_entered", bool(v.get("ok") and model == 441), {"model": model, "state": p0.get("vehicle")})
        check("rc_drive_moved", moved > 0.5, {"moved": moved, "before": vi0, "after": vi1})
        tool.script(gt.ScriptBuilder().op(523).i(h)); time.sleep(.7)
        vi2 = tool.vehicle_info(h); st2 = tool.state()
        check("rc_exploded_or_destroyed", bool(not vi2.get("valid") or float(vi2.get("health", 0) or 0) <= 0), {"vehicle": vi2, "alive": bool(st2.get("player"))})
        try: tool.leave_vehicle()
        except Exception: pass
        if vi2.get("valid"):
            try: tool.delete_vehicle(h)
            except Exception: pass
    elif task == "breakable":
        st = tool.state().get("player") or {}; x, y, z = float(st.get("x")), float(st.get("y")), float(st.get("z"))
        s = tool.spawn_object(1224, x + 3.0, y, z); h = s.get("handle", -1); time.sleep(.4)
        o0 = tool.object_info(h)
        tool.script(gt.ScriptBuilder().op(1827).i(h).i(1)); time.sleep(1.2)
        o1 = tool.object_info(h)
        broken = (not o1.get("valid")) or o1.get("flags") != o0.get("flags") or float(o1.get("health", 0) or 0) <= 0
        check("breakable_spawned", bool(s.get("ok") and o0.get("valid")), {"spawn": s, "info": o0})
        check("breakable_destroyed", bool(broken), {"before": o0, "after": o1})
        if o1.get("valid"):
            try: tool.delete_object(h)
            except Exception: pass
    elif task == "arrest_vehicle":
        tool.add_score(5000); time.sleep(.2)
        st0 = tool.state().get("player") or {}
        x, y, z = float(st0.get("x")), float(st0.get("y")), float(st0.get("z"))
        v = tool.spawn_vehicle(411, x + 2, y, z + .5, 0.0); h = v.get("handle", -1); time.sleep(.3)
        tool.warp_vehicle(h); time.sleep(.5)
        in_car = bool((tool.state().get("player") or {}).get("vehicle"))
        ph = (tool.state().get("player") or {}).get("handle")
        tool.script(gt.ScriptBuilder().op(0x010D).i(0).i(2)); time.sleep(.2)
        cop = tool.spawn_ped(6, 280, x + 2.0, y + 2.0, z); ch = cop.get("handle", -1); time.sleep(.4)
        task_r = tool.script(gt.ScriptBuilder().op(1764).i(ch).i(ph)) if ch >= 0 else {"ok": False}
        time.sleep(7.0)
        st_chk = tool.state().get("player") or {}
        if abs(float(st_chk.get("x", x)) - x) < 5 and abs(float(st_chk.get("y", y)) - y) < 5:
            tool.script(gt.ScriptBuilder().op(0x010D).i(0).i(2))
            if ch >= 0: tool.script(gt.ScriptBuilder().op(1764).i(ch).i(ph))
        respawn = None; deadline = time.time() + 30
        while time.time() < deadline:
            time.sleep(.4); s2 = tool.state().get("player") or {}
            if float(s2.get("health", 0) or 0) >= 90 and (abs(float(s2.get("x", x)) - x) > 5 or abs(float(s2.get("y", y)) - y) > 5):
                respawn = s2; break
        check("arrested_in_vehicle_started", bool(v.get("ok") and in_car and task_r.get("ok")), {"in_car": in_car, "task": task_r})
        check("arrested_in_vehicle_respawned", bool(respawn and not (respawn.get("vehicle"))), {"respawn": {k: respawn.get(k) for k in ("x", "y", "z", "health", "money")} if respawn else None})
    elif task == "garages":
        gl = tool.garage_list(); gs = gl.get("garages", [])
        check("garage_list_full", bool(gl.get("ok") and len(gs) >= 40), {"count": gl.get("count"), "len": len(gs)})
        types = sorted({g.get("type") for g in gs}); names = [g.get("name") for g in gs]
        check("garage_types_and_names", len(types) >= 3 and all(names), {"types": types, "sample": names[:10]})
        # Attempt to open every garage by placing a vehicle and player inside its box.
        opened = []
        for g in gs:
            mn, mx, base = g.get("min") or [0, 0], g.get("max") or [0, 0], g.get("base") or [0, 0, 0]
            cx = (float(mn[0]) + float(mx[0])) * .5; cy = (float(mn[1]) + float(mx[1])) * .5; cz = float(base[2])
            tool.teleport(cx, cy, cz + 1.0, 0); time.sleep(.22)
            cur = tool.garage_list().get("garages", [])
            if g["index"] < len(cur) and float(cur[g["index"]].get("openness", 0) or 0) > 0.05:
                opened.append(g["name"])
        check("garage_open_attempted", len(opened) > 0, {"opened_count": len(opened), "opened": opened[:20]})
    elif task == "taxi":
        st = tool.state().get("player") or {}; x, y, z = float(st.get("x")), float(st.get("y")), float(st.get("z"))
        v = tool.spawn_vehicle(420, x + 2, y, z + .5, 0.0); h = v.get("handle", -1); time.sleep(.4)
        tool.warp_vehicle(h); time.sleep(.5)
        in_taxi = bool((tool.state().get("player") or {}).get("vehicle"))
        tool.key_set("2", 1); time.sleep(.20); tool.key_clear(); time.sleep(1.0)
        help1 = tool.script(gt.ScriptBuilder().op(2302)).get("cond")
        tool.pad_set(ShockButtonR=255); time.sleep(.25); help_held = tool.script(gt.ScriptBuilder().op(2302)).get("cond"); tool.pad_clear(); time.sleep(1.0)
        help2 = tool.script(gt.ScriptBuilder().op(2302)).get("cond")
        check("taxi_entered", bool(v.get("ok") and in_taxi), {"spawn": v})
        check("taxi_submission_started", bool(help1 or help2 or help_held), {"help1": help1, "help_held": help_held, "help2": help2, "alive": bool(tool.state().get("player"))})
    elif task == "rollover":
        st = tool.state().get("player") or {}; x, y, z = float(st.get("x")), float(st.get("y")), float(st.get("z"))
        v = tool.spawn_vehicle(411, x + 2, y, z + .5, 0.0); h = v.get("handle", -1); time.sleep(.3)
        tool.warp_vehicle(h); time.sleep(.5)
        v0 = tool.vehicle_info(h)
        tool.script(gt.ScriptBuilder().op(400).i(h))  # ADD_UPSIDEDOWN_CAR_CHECK
        tool.script(gt.ScriptBuilder().op(1841).i(h).f(180.0)); time.sleep(1.0)
        upside = tool.script(gt.ScriptBuilder().op(500).i(h)).get("cond")
        v1 = tool.vehicle_info(h)
        time.sleep(5.0)
        v2 = tool.vehicle_info(h); st2 = tool.state()
        damaged = (not v2.get("valid")) or float(v2.get("health", 1000) or 0) < float(v0.get("health", 1000) or 0) - 1.0
        check("vehicle_upside_down", bool(upside), {"is_car_upsidedown": upside, "v1": v1})
        check("upsidedown_damage_or_explosion", bool(damaged), {"v0": v0.get("health"), "v2": v2, "alive": bool(st2.get("player"))})
        try: tool.leave_vehicle()
        except Exception: pass
        if v2.get("valid"):
            try: tool.delete_vehicle(h)
            except Exception: pass
    else:
        raise ValueError("unknown task " + task)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", required=True)
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    out = Path(args.runtime) / f"overlook_{args.task}_{stamp}.json"
    checks = []; pid = client = None; res = {"task": args.task, "ok": False, "checks": checks}
    try:
        pid, client, tool = launch(args.port, args.game_dir, args.dll)
        run_checks(args.task, tool, args.game_dir, checks)
        res["ok"] = bool(checks and all(c["ok"] for c in checks))
    except Exception as e:
        import traceback
        res["error"] = repr(e); res["traceback"] = traceback.format_exc()[-1000:]
    finally:
        if client:
            try: client.close()
            except Exception: pass
        if pid:
            try: gt.terminate_pid(pid)
            except Exception: pass
        time.sleep(.4)
        out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"task": args.task, "ok": res.get("ok"), "passed": sum(1 for c in checks if c["ok"]), "total": len(checks), "failed": [c["name"] for c in checks if not c["ok"]], "error": res.get("error")}, ensure_ascii=False)[:700], flush=True)
    sys.exit(0 if res.get("ok") else 1)

if __name__ == "__main__":
    main()
