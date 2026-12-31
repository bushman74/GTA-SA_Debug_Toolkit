#!/usr/bin/env python3
"""Oysters, horseshoes, snapshots and property-for-sale purchases (12 lanes).

Uses native pickups_list (CPickups::aPickUps) to select real active collectibles and
property markers. Collectibles are picked by teleporting the frozen player onto the
pickup; snapshots are photographed with the camera weapon aimed by the game's own
camera mode (target + pitch sweep); property purchases press LeftShoulder1
(CollectPickupJustDown) at the for-sale marker.
"""
from __future__ import annotations
import argparse, json, math, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_overlooks import DEFAULT_DLL, DEFAULT_GAME, DEFAULT_RUNTIME, launch

def check(checks, name, ok, detail=None):
    checks.append({"name": name, "ok": bool(ok), "detail": detail})
    print(json.dumps({"check": name, "ok": bool(ok), "detail": detail}, ensure_ascii=False)[:1100], flush=True)

def stat(tool, idx):
    return (tool.stat_get(idx) or {}).get("value")

def freeze(tool, on):
    ph = int((tool.state().get("player") or {}).get("handle", 1))
    tool.script(gt.ScriptBuilder().op(0x04D7).i(ph).i(1 if on else 0))

def pickups(tool, mi=None, ptype=None):
    ps = tool.pickups_list(limit=620).get("pickups") or []
    return [p for p in ps if (mi is None or p.get("mi") == mi) and (ptype is None or p.get("type") == ptype)]

def collect_task(tool, checks, mi, rank, stat_idx, label):
    cand = sorted(pickups(tool, mi=mi), key=lambda p: float(p.get("z", 0)))
    if not cand:
        check(checks, "pickup_present", False, {"mi": mi}); return
    p = cand[rank % len(cand)]; idx = p["i"]; x, y, z = float(p["x"]), float(p["y"]), float(p["z"])
    s0 = stat(tool, stat_idx)
    rem = True
    for attempt in range(3):
        tool.teleport(x, y, z + 0.5, 0); time.sleep(.15)
        if attempt == 0: freeze(tool, True)
        time.sleep(1.0 + 0.4 * attempt)
        rem = any(q.get("i") == idx for q in pickups(tool, mi=mi))
        if not rem: break
    s1 = stat(tool, stat_idx); freeze(tool, False)
    check(checks, label, bool((s1 or 0) > (s0 or 0) and not rem),
          {"mi": mi, "stat_index": stat_idx, "stat": [s0, s1], "removed": not rem,
           "pickup": p, "rank": rank, "attempts": attempt + 1})

def snapshot_task(tool, checks, rank, label):
    ps = sorted(pickups(tool, ptype=20), key=lambda p: float(p.get("z", 0)))
    if not ps:
        check(checks, "snapshot_present", False, {}); return
    p = ps[rank % len(ps)]; idx = p["i"]; x, y, z = float(p["x"]), float(p["y"]), float(p["z"])
    dist = 8.0; s0 = stat(tool, 231); n0 = len(ps)
    tool.teleport(x, y - dist, z, 0); time.sleep(.6)
    pp = (tool.state().get("player") or {})
    px, py, pz = float(pp.get("x", x)), float(pp.get("y", y - dist)), float(pp.get("z", z))
    heading = math.degrees(math.atan2(-(x - px), y - py))
    tool.set_heading(heading); time.sleep(.15)
    tool.give_weapon(43, 50); tool.select_weapon(43); time.sleep(.2)
    tool.pad_set(RightShoulder1=255); time.sleep(.5)
    hit = None
    for step in range(36):
        tool.pad_set(RightShoulder1=255, LeftStickY=255, RightStickY=255); time.sleep(.06)
        tool.pad_set(RightShoulder1=255, ButtonCircle=255, LeftStickY=255, RightStickY=255); time.sleep(.08)
        tool.pad_set(RightShoulder1=255, LeftStickY=255, RightStickY=255); time.sleep(.18)
        s = stat(tool, 231)
        if (s or 0) > (s0 or 0):
            hit = step; break
    tool.pad_clear(); time.sleep(.2)
    s1 = stat(tool, 231); n1 = len(pickups(tool, ptype=20))
    check(checks, label, bool((s1 or 0) > (s0 or 0) and n1 < n0),
          {"stat_index": 231, "stat": [s0, s1], "snapshot_count": [n0, n1], "hit_step": hit,
           "snapshot": p, "rank": rank, "distance": dist})

def property_task(tool, checks, price, rank, label):
    cand = sorted([p for p in pickups(tool, ptype=18) if int(p.get("money", 0)) == price],
                  key=lambda p: (float(p["x"]), float(p["y"])))
    if not cand:
        check(checks, "property_present", False, {"price": price}); return
    p = cand[rank % len(cand)]; idx = p["i"]; x, y, z = float(p["x"]), float(p["y"]), float(p["z"])
    tool.add_score(price + 50000); time.sleep(.25)
    m0 = int((tool.state().get("player") or {}).get("money", 0) or 0)
    tool.teleport(x, y, z + 0.4, 0); time.sleep(.15); freeze(tool, True)
    tool.teleport(x, y, z + 0.4, 0); time.sleep(1.8)
    tool.pad_set(LeftShoulder1=255); time.sleep(.18); tool.pad_clear(); time.sleep(.7)
    if any(q.get("i") == idx for q in pickups(tool, ptype=18)):
        time.sleep(1.2); tool.pad_set(LeftShoulder1=255); time.sleep(.2); tool.pad_clear(); time.sleep(.7)
    p1 = tool.state().get("player") or {}
    m1 = int(p1.get("money", 0) or 0)
    rem = any(q.get("i") == idx for q in pickups(tool, ptype=18))
    freeze(tool, False)
    check(checks, label, bool(m0 - m1 == price and not rem),
          {"price": price, "money": [m0, m1], "removed": not rem, "property": p, "rank": rank})

def run(task, tool, checks):
    if task.startswith("oyster"):
        collect_task(tool, checks, 953, int(task[6:]), 243, "oyster_collected")
    elif task.startswith("horseshoe"):
        collect_task(tool, checks, 954, int(task[9:]), 241, "horseshoe_collected")
    elif task.startswith("snapshot"):
        snapshot_task(tool, checks, int(task[8:]), "snapshot_photographed")
    elif task.startswith("prop"):
        price = 120000 if "120k" in task else 30000 if "30k" in task else 10000
        rank = int(task[-1])
        property_task(tool, checks, price, rank, "property_purchased")
    else:
        raise ValueError(task)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--task", required=True)
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME)); ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT); ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args(); stamp = time.strftime("%Y%m%d_%H%M%S")
    out = Path(args.runtime) / f"collectibles_{args.task}_{stamp}.json"; checks = []
    res = {"task": args.task, "ok": False, "checks": checks}; pid = client = None
    try:
        pid, client, tool = launch(args.port, args.game_dir, args.dll)
        try: client.sock.settimeout(50.0)
        except Exception: pass
        run(args.task, tool, checks); res["ok"] = bool(checks and all(c["ok"] for c in checks))
    except Exception as e:
        import traceback; res["error"] = repr(e); res["traceback"] = traceback.format_exc()[-1000:]
    finally:
        if client:
            try: client.close()
            except Exception: pass
        if pid:
            try: gt.terminate_pid(pid)
            except Exception: pass
        time.sleep(.25); out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"task": args.task, "ok": res.get("ok"), "failed": [c["name"] for c in checks if not c["ok"]],
                      "error": res.get("error")}, ensure_ascii=False)[:900], flush=True)
    sys.exit(0 if res.get("ok") else 1)

if __name__ == "__main__":
    main()
