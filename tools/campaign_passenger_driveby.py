#!/usr/bin/env python3
"""Parallel campaign: passenger firing from every passenger-capable vehicle with all drive-by weapons.

Game drive-by rule (CPed::RemoveWeaponWhenEnteringVehicle / CVehicle::DoDriveByShootings): the SMG slot's
Micro Uzi (28), MP5 (29) and Tec-9 (32) are the weapons a vehicle allows; CVehicle::CanPedLeanOut decides
whether a given vehicle allows leaning out at all. Each allowed weapon must consume ammo through TASK_DRIVE_BY.
"""
from __future__ import annotations
import argparse, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_vehicles import parse_vehicles

DEFAULT_DLL = Path(os.environ.get("GTA_TOOLKIT_DLL", str(Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll")))
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))
WEAPONS = (28, 29, 32)

def launch(port, game_dir, dll):
    last = None
    for attempt in range(2):
        pid = 0; client = None
        try:
            pid, p = gt.launch(Path(game_dir), Path(dll), port + attempt * 41, timeout=45, clear_crash_reports=False)
            client = gt.Client(port=p, timeout=25); tool = gt.Tool(client); time.sleep(.5)
            ms = {}; deadline = time.time() + 40
            while time.time() < deadline:
                try:
                    gt.accept_device_selection()
                    ms = tool.menu_state()
                    if ms.get("active") and ms.get("textures_loaded"): break
                except Exception: pass
                time.sleep(.25)
            if not (ms.get("active") and ms.get("textures_loaded")): raise RuntimeError("menu not ready")
            tool.new_game(); deadline = time.time() + 50
            while time.time() < deadline:
                try:
                    if tool.state().get("player"): break
                except Exception: pass
                time.sleep(.3)
            else: raise RuntimeError("player not ready")
            tool.wait_freeplay(); time.sleep(1.2)
            for _ in range(4):
                try: tool.skip_prologue()
                except Exception: pass
                time.sleep(.3)
            tool.wait_freeplay(initial_wait=0.2, timeout=10); time.sleep(.3)
            return pid, client, tool
        except Exception as e:
            last = repr(e)
            if client:
                try: client.close()
                except Exception: pass
            if pid:
                try: gt.terminate_pid(pid)
                except Exception: pass
            time.sleep(.8)
    raise RuntimeError("launch: " + str(last))

def select_weapon(tool, w):
    tool.select_weapon(w); time.sleep(.10)

def run_task(task, tool, game_dir):
    shard = None
    if "_" in task:
        a, b = task.rsplit("_", 1)
        if a.startswith("pdb"):
            shard = (int(a[3:]), int(b))
    veh = parse_vehicles(Path(game_dir))
    if shard:
        idx, total = shard
        veh = [v for i, v in enumerate(veh) if i % total == idx]
    ph = int((tool.state().get("player") or {}).get("handle", -1))
    tool.teleport(1700.0, -2300.0, 15.0); time.sleep(.9)
    st0 = tool.state().get("player") or {}
    BX, BY, BZ = float(st0.get("x", 1700.0)), float(st0.get("y", -2300.0)), float(st0.get("z", 15.0))
    rows = []; failures = []; passed = 0; skipped = 0; blocked_models = 0; tested_weapons = 0
    t0 = time.time()
    def cleanup_car(h, tgts, drv=-1):
        try:
            if h >= 0:
                b = gt.ScriptBuilder()
                for t in tgts: b.op(0x009B).i(t)
                if drv >= 0:
                    b.op(0x9C9).i(drv).i(h).op(0x009B).i(drv)
                b.op(0x9C9).i(ph).i(h)
                b.op(0x00A1).i(ph).f(BX).f(BY).f(BZ - 1.0)  # SET_CHAR_COORDINATES back to the base
                b.op(0x0687).i(ph)                            # CLEAR_CHAR_TASKS
                b.op(0x0223).i(ph).i(100)                     # SET_CHAR_HEALTH
                tool.script(b); time.sleep(.04)
                tool.delete_vehicle(h)
        except Exception: pass
    for vid, name, vtype in veh:
        detail = {"model": vid, "name": name, "type": vtype, "weapons": []}
        car_h = -1; targets = []; driver = -1
        try:
            car = tool.spawn_vehicle(vid, BX + 2.0, BY, BZ + 0.8, 0.0); car_h = car.get("handle", -1)
            detail["spawn"] = car
            if not (car.get("ok") and isinstance(car_h, int) and car_h >= 0):
                failures.append(detail); rows.append(detail); continue
            time.sleep(.04)
            vi0 = tool.vehicle_info(car_h)
            mp = int(vi0.get("max_passengers", 0) or 0)
            detail["max_passengers"] = mp
            if mp <= 0:
                skipped += 1; detail["skip_reason"] = "no passenger seats"
                tool.delete_vehicle(car_h); car_h = -1; rows.append(detail); continue
            dq = tool.spawn_ped(4,7,BX - 2.0,BY,BZ); driver = int(dq.get("handle", -1) or -1)
            detail["driver"] = driver
            if driver >= 0:
                b = gt.ScriptBuilder().op(0x02AB).i(driver).i(1).i(1).i(1).i(1).i(1).op(0x060B).i(driver).i(65542)
                b.op(0x036A).i(driver).i(car_h).op(0x0519).i(car_h).i(1)
                tool.script(b); time.sleep(.06)
            wr = tool.warp_passenger(car_h, 0); time.sleep(.10)
            pos = tool.state().get("player") or {}
            in_model = (pos.get("vehicle") or {}).get("model") if isinstance(pos.get("vehicle"), dict) else None
            detail["seated"] = bool(wr.get("ok") and in_model == vid)
            if not detail["seated"]:
                detail["seat_warp"] = wr; failures.append(detail); rows.append(detail); continue
            vi = tool.vehicle_info(car_h)
            can = bool(vi.get("can_lean_out"))
            detail["can_lean_out"] = can
            if not can:
                blocked_models += 1
                tb = gt.ScriptBuilder().op(1811).i(ph).i(-1).i(-1).f(0.0).f(0.0).f(0.0).f(50.0).i(0).i(1).i(0)
                taskr = tool.script(tb); time.sleep(.08)
                step = tool.driveby_task_step(front=(0.0, 1.0, 0.0))
                fire = tool.driveby_task_fire(front=(0.0, 1.0, 0.0))
                st = tool.state(); pl = st.get("player") or {}
                blocked_ok = bool(taskr.get("ok") and not step.get("ok") and
                                  step.get("error") == "no active drive-by task" and not fire.get("ok"))
                detail["blocked"] = {"task": taskr, "step": step, "fire": fire, "ok": blocked_ok}
                if blocked_ok: passed += 1
                else: failures.append(detail)
                cleanup_car(car_h, [], driver); car_h = -1
                rows.append(detail); continue
            px, py, pz = float(pos.get("x", BX + 2.0)), float(pos.get("y", BY)), float(pos.get("z", BZ))
            for dx, dy in ((0.0, 6.0), (3.0, 5.0), (-3.0, 5.0)):
                q = tool.spawn_ped(4, 7, px + dx, py + dy, pz + 1.0); time.sleep(.08)
                if q.get("ok") and isinstance(q.get("handle"), int) and q.get("handle", -1) >= 0:
                    targets.append(q["handle"])
            detail["targets"] = targets
            ok_all = len(targets) == 3
            for wi, w in enumerate(WEAPONS):
                wd = {"weapon": w}
                if ((tool.state().get("player") or {}).get("vehicle") or {}).get("model") != vid:
                    tool.warp_passenger(car_h, 0); time.sleep(.08)
                tool.give_weapon(w, 120)
                select_weapon(tool, w)
                tgt = targets[wi] if wi < len(targets) else -1
                tb = gt.ScriptBuilder().op(1811).i(ph).i(tgt).i(-1).f(0.0).f(0.0).f(0.0).f(50.0).i(0).i(1).i(0)
                wd["task"] = tool.script(tb); time.sleep(.04)
                wd["step"] = tool.driveby_task_step(front=(0.0, 1.0, 0.0)); time.sleep(.16)
                wd["fire"] = tool.driveby_task_fire(front=(0.0, 1.0, 0.0))
                st_after = tool.state(); after = st_after.get("player") or {}
                wd["after_weapon"] = after.get("weapon") or {}
                wd["after_health"] = after.get("health")
                wd["after_vehicle"] = after.get("vehicle")
                wd["alive"] = bool((after.get("vehicle") or {}).get("model") == vid and
                                   (after.get("weapon") or {}).get("type") == w)
                fr = wd["fire"] if isinstance(wd["fire"], dict) else {}
                consumed = bool(fr.get("ok") and wd.get("step", {}).get("ok") and
                                (int(fr.get("total_after", 0) or 0) < int(fr.get("total_before", 0) or 0) or
                                 int(fr.get("clip_after", 0) or 0) < int(fr.get("clip_before", 0) or 0)))
                wd["ok"] = bool(consumed and wd["alive"])
                tested_weapons += 1
                if not wd["ok"]: ok_all = False
                detail["weapons"].append(wd)
            if ok_all: passed += 1
            else: failures.append(detail)
            cleanup_car(car_h, targets, driver); car_h = -1
        except Exception as e:
            detail["exception"] = repr(e); failures.append(detail)
        finally:
            if isinstance(car_h, int) and car_h >= 0:
                cleanup_car(car_h, targets, driver)
        rows.append(detail)
        print(json.dumps({"kind": "paxdriveby", "task": task, "model": vid, "name": name,
                          "seated": detail.get("seated"), "can": detail.get("can_lean_out"),
                          "weapons_ok": [x.get("ok") for x in detail.get("weapons", [])],
                          "blocked": detail.get("blocked", {}).get("ok"), "ok": detail not in failures},
                         ensure_ascii=False), flush=True)
    return {"task": task, "total": len(veh), "passed": passed, "failed": len(failures),
            "skipped_no_seats": skipped, "blocked_models": blocked_models,
            "weapon_tests": tested_weapons, "failures": failures, "rows": rows,
            "elapsed_s": round(time.time() - t0, 2)}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", required=True)
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args()
    out = Path(args.runtime) / f"paxdriveby_{args.task}_{time.strftime('%Y%m%d_%H%M%S')}.json"
    pid = client = tool = None; result = {}
    try:
        pid, client, tool = launch(args.port, args.game_dir, args.dll)
        result = run_task(args.task, tool, args.game_dir)
    except Exception as e:
        import traceback; result = {"task": args.task, "error": repr(e), "tb": traceback.format_exc()[-1200:]}
    finally:
        if client:
            try: client.close()
            except Exception: pass
        if pid:
            try: gt.terminate_pid(pid)
            except Exception: pass
            time.sleep(.3)
        out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: result.get(k) for k in ("task", "total", "passed", "failed", "skipped_no_seats",
                                                  "blocked_models", "weapon_tests", "elapsed_s", "error")}, ensure_ascii=False), flush=True)
    raise SystemExit(0 if result.get("failed", 1) == 0 and not result.get("error") else 1)

if __name__ == "__main__":
    main()
