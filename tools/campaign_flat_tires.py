#!/usr/bin/env python3
"""Parallel campaign: every vehicle model that supports burst tyres gets all its tyres burst (flat)."""
from __future__ import annotations
import argparse, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_vehicles import parse_vehicles
from campaign_overlooks import DEFAULT_DLL, DEFAULT_GAME, DEFAULT_RUNTIME, launch

# VehicleType enum: NONE=-1 CAR=0 MONSTERTRUCK=1 QUADBIKE=2 HELI=3 PLANE=4 BOAT=5 TRAIN=6
# NOT_USED=7 FAKE_PLANE=8 BIKE=9 BMX=10 TRAILER=11. Only CAutomobile/CBike accept tyres; the
# other classes override BurstTyre() to false or inherit the base false.
ELIGIBLE_TYPES = {0, 2, 9, 11}
NO_BURST_MODELS = {432, 444, 556, 557}  # Rhino and monster trucks deliberately override BurstTyre false

def run(task, tool, game_dir):
    shard = None
    if "_" in task:
        a, b = task.rsplit("_", 1)
        if a.startswith("flattire"):
            shard = (int(a[8:]), int(b))
    veh = parse_vehicles(Path(game_dir))
    if shard:
        idx, total = shard
        veh = [v for i, v in enumerate(veh) if i % total == idx]
    ph = int((tool.state().get("player") or {}).get("handle", -1))
    rows = []; failures = []; passed = 0; skipped = []
    for vid, name, vtype in veh:
        detail = {"model": vid, "name": name, "type": vtype, "wheels": []}
        h = -1
        try:
            s = tool.spawn_vehicle(vid, 2495.0, -1670.0, 14.0, 0.0); h = s.get("handle", -1)
            if not (s.get("ok") and isinstance(h, int) and h >= 0):
                detail["spawn"] = s; failures.append(detail); rows.append(detail); continue
            time.sleep(.04)
            vi = tool.vehicle_info(h)
            bt = int(vi.get("base_type", -1) if vi.get("base_type") is not None else -1)
            vt = int(vi.get("vehicle_type", bt) if vi.get("vehicle_type") is not None else bt)
            detail["base_type"] = bt; detail["vehicle_type"] = vt
            if vt not in ELIGIBLE_TYPES or vid in NO_BURST_MODELS:
                detail["skip_reason"] = ("model override cannot burst tyres" if vid in NO_BURST_MODELS
                                         else f"vehicle type {vt} cannot have burst tyres")
                skipped.append(detail)
                try: tool.delete_vehicle(h)
                except Exception: pass
                h = -1; rows.append(detail); continue
            tool.script(gt.ScriptBuilder().op(0x53F).i(h).i(1)); time.sleep(.04)  # SET_CAN_BURST_CAR_TYRES true
            nwheels = 2 if bt == 9 else 4
            ok_all = True
            for w in range(nwheels):
                b = bool(tool.script(gt.ScriptBuilder().op(0x4FE).i(h).i(w)).get("ok"))
                time.sleep(.04)
                burst = bool(tool.script(gt.ScriptBuilder().op(0x496).i(h).i(w)).get("cond"))
                detail["wheels"].append({"wheel": w, "burst": burst})
                if not burst: ok_all = False
            anyb = bool(tool.script(gt.ScriptBuilder().op(0x496).i(h).i(4)).get("cond"))
            detail["any_wheel_burst"] = anyb
            if anyb: ok_all = True
            if ok_all: passed += 1
            else: failures.append(detail)
            try: tool.delete_vehicle(h)
            except Exception: pass
            h = -1
        except Exception as e:
            detail["exception"] = repr(e); failures.append(detail)
        finally:
            if isinstance(h, int) and h >= 0:
                try: tool.delete_vehicle(h)
                except Exception: pass
        rows.append(detail)
        print(json.dumps({"kind": "flat_tires", "task": task, "model": vid, "name": name,
                          "base_type": detail.get("base_type"), "burst": [x["burst"] for x in detail.get("wheels", [])],
                          "any": detail.get("any_wheel_burst"), "skip": detail.get("skip_reason"),
                          "ok": detail not in failures}, ensure_ascii=False), flush=True)
    return {"task": task, "total": len(veh), "passed": passed, "failed": len(failures),
            "skipped": len(skipped), "failures": failures, "skipped_rows": skipped, "rows": rows}

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--task", required=True)
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME)); ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME)); args = ap.parse_args()
    out = Path(args.runtime) / f"flat_tires_{args.task}_{time.strftime('%Y%m%d_%H%M%S')}.json"
    pid = client = tool = None; res = {}
    try:
        pid, client, tool = launch(args.port, args.game_dir, args.dll)
        res = run(args.task, tool, args.game_dir)
    except Exception as e:
        import traceback; res = {"task": args.task, "error": repr(e), "tb": traceback.format_exc()[-1000:]}
    finally:
        if client:
            try: client.close()
            except Exception: pass
        if pid:
            try: gt.terminate_pid(pid)
            except Exception: pass
            time.sleep(.25)
        out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: res.get(k) for k in ("task", "total", "passed", "failed", "skipped", "error")}, ensure_ascii=False), flush=True)
    raise SystemExit(0 if res.get("failed", 1) == 0 and not res.get("error") else 1)

if __name__ == "__main__":
    main()
