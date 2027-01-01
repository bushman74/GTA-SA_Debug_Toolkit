#!/usr/bin/env python3
"""Parallel campaign: be a passenger in every seat of every vehicle model that has one."""
from __future__ import annotations
import argparse, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_vehicles import parse_vehicles

DEFAULT_DLL = Path(os.environ.get("GTA_TOOLKIT_DLL", str(Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll")))
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))

def launch(port, game_dir, dll):
    last = None
    for attempt in range(2):
        pid = 0; client = None
        try:
            pid, p = gt.launch(Path(game_dir), Path(dll), port + attempt * 37, timeout=45, clear_crash_reports=False)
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

def run_task(task, tool, game_dir):
    shard = None
    if "_" in task:
        a, b = task.rsplit("_", 1)
        if "/" in a:
            i, n = a.split("/"); shard = (int(i), int(n))
        elif a.startswith("pass"):
            shard = (int(a[4:]), int(b))
    veh = parse_vehicles(Path(game_dir))
    if shard:
        idx, total = shard
        veh = [v for i, v in enumerate(veh) if i % total == idx]
    rows = []; failures = []; skipped = []; passed = 0
    ph = int((tool.state().get("player") or {}).get("handle", -1))
    t0 = time.time()
    for vid, name, vtype in veh:
        detail = {"model": vid, "name": name, "type": vtype, "seats": [], "max_passengers": None}
        h = -1
        try:
            s = tool.spawn_vehicle(vid, 2495.0, -1670.0, 14.2, 0.0)
            h = s.get("handle", -1) if isinstance(s, dict) else -1
            detail["spawn"] = s
            if not (s.get("ok") and isinstance(h, int) and h >= 0):
                failures.append(detail); rows.append(detail); continue
            time.sleep(.06)
            vi = tool.vehicle_info(h)
            mp = int(vi.get("max_passengers", 0) or 0)
            detail["max_passengers"] = mp
            if vi.get("valid") and mp <= 0:
                detail["skip_reason"] = "no passenger seats"
                skipped.append(detail)
                tool.delete_vehicle(h); h = -1
                rows.append(detail); continue
            ok_all = True
            # Bus/coach ignore the script seat index (CVehicle::AddPassenger finds the first free seat) and a train maps
            # only its first doors: one player alone occupies seat 0 there. Other models test every passenger seat.
            one_seat_only = vid in (431, 437) or vtype.lower() == "train"
            detail["seat_policy"] = "seat0_only" if one_seat_only else "all_seats"
            for seat in ([0] if one_seat_only else range(min(mp, 8))):
                wr = tool.warp_passenger(h, seat)
                time.sleep(.10)
                info = tool.vehicle_info(h)
                st = tool.state(); pl = st.get("player") or {}
                model = (pl.get("vehicle") or {}).get("model") if isinstance(pl.get("vehicle"), dict) else None
                plist = info.get("passengers") if isinstance(info.get("passengers"), list) else []
                at = plist[seat] if seat < len(plist) else None
                if not (model == vid and at == ph):
                    time.sleep(.20)
                    info = tool.vehicle_info(h); st = tool.state(); pl = st.get("player") or {}
                    model = (pl.get("vehicle") or {}).get("model") if isinstance(pl.get("vehicle"), dict) else None
                    plist = info.get("passengers") if isinstance(info.get("passengers"), list) else []
                    at = plist[seat] if seat < len(plist) else None
                seat_ok = bool(wr.get("ok") and model == vid and at == ph)
                detail["seats"].append({"seat": seat, "ok": seat_ok, "warp": wr, "state_model": model,
                                        "occupant": at, "info": {"driver": info.get("driver"), "passengers": plist,
                                                                 "num": info.get("num_passengers"), "max": mp}})
                if not seat_ok: ok_all = False
                tool.leave_vehicle(); time.sleep(.08)
            if ok_all: passed += 1
            else: failures.append(detail)
            try: tool.delete_vehicle(h); h = -1
            except Exception: pass
        except Exception as e:
            detail["exception"] = repr(e); failures.append(detail)
        finally:
            if isinstance(h, int) and h >= 0:
                try: tool.leave_vehicle(); time.sleep(.05); tool.delete_vehicle(h)
                except Exception: pass
        rows.append(detail)
        print(json.dumps({"kind": "passenger", "task": task, "ok": detail not in failures,
                          "model": vid, "seats_ok": [x["ok"] for x in detail.get("seats", [])],
                          "max": detail.get("max_passengers")}, ensure_ascii=False), flush=True)
    return {"task": task, "total": len(veh), "passed": passed, "failed": len(failures),
            "skipped_no_seats": len(skipped), "failures": failures, "skipped": skipped,
            "rows": rows, "elapsed_s": round(time.time() - t0, 2)}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", required=True)
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args()
    out = Path(args.runtime) / f"passengers_{args.task}_{time.strftime('%Y%m%d_%H%M%S')}.json"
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
    print(json.dumps({k: result.get(k) for k in ("task", "total", "passed", "failed", "skipped_no_seats", "elapsed_s", "error")}, ensure_ascii=False), flush=True)
    raise SystemExit(0 if result.get("failed", 1) == 0 and not result.get("error") else 1)

if __name__ == "__main__":
    main()
