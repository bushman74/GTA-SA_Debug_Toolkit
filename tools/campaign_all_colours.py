#!/usr/bin/env python3
"""Timed campaign: apply every carcols.dat colour pair (and car4 quads) to every vehicle model."""
from __future__ import annotations

import argparse, json, os, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_vehicles import parse_vehicles
from campaign_tuning import parse_carcols

DEFAULT_DLL = Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll"
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(Path(__file__).resolve().parents[2] / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))


def parse_car4(game_dir: Path) -> dict[str, list[tuple[int, int, int, int]]]:
    path = Path(game_dir) / "data" / "carcols.dat"
    out = {}
    section = None
    if not path.exists():
        return out
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if line in ("col", "car", "car4"):
            section = line
            continue
        if line == "end":
            section = None
            continue
        if section != "car4":
            continue
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 2:
            continue
        name = parts[0].lower()
        nums = [int(x) for x in re.findall(r"-?\d+", ",".join(parts[1:]))]
        quads = []
        for i in range(0, len(nums) - 3, 4):
            quads.append((nums[i], nums[i + 1], nums[i + 2], nums[i + 3]))
        if quads:
            out[name] = quads
    return out


def run_campaign(tool, game_dir, ev, delay=0.005, ids=None, shard=None):
    t_campaign = time.time()
    game_dir = Path(game_dir)
    vehicles = parse_vehicles(game_dir)
    colors = parse_carcols(game_dir)
    car4 = parse_car4(game_dir)
    if ids:
        wanted = set(ids)
        vehicles = [v for v in vehicles if v[0] in wanted]
    if shard:
        idx, total = shard
        vehicles = [v for i, v in enumerate(vehicles) if i % total == idx]
    passed = failed = 0
    failures = []
    for mid, name, vtype in vehicles:
        cname = name.lower()
        pairs = colors.get(cname, [])
        quads = car4.get(cname, [])
        start = time.time()
        s = tool.spawn_vehicle(mid, 2495.0, -1670.0, 14.0, 0.0)
        h = s.get("handle", -1)
        ok = bool(s.get("ok") and isinstance(h, int) and h >= 0)
        item_fail = []
        tested = 0
        if ok:
            for c1, c2 in pairs:
                tested += 1
                r = tool.vehicle_colour(h, c1, c2)
                info = tool.vehicle_info(h)
                if not (r.get("ok") and info.get("valid") and info.get("colour1") == c1 and info.get("colour2") == c2):
                    item_fail.append({"kind": "pair", "c": [c1, c2], "result": r, "info": info})
                if delay:
                    time.sleep(delay)
            for q in quads:
                tested += 1
                c1, c2, c3, c4 = q
                r = tool.vehicle_colour(h, c1, c2, c3, c4)
                info = tool.vehicle_info(h)
                if not (r.get("ok") and info.get("valid") and info.get("colour1") == c1 and
                        info.get("colour2") == c2 and info.get("colour3") == c3 and info.get("colour4") == c4):
                    item_fail.append({"kind": "quad", "c": list(q), "result": r, "info": info})
            d = tool.delete_vehicle(h)
            ok = bool(d.get("ok")) and not item_fail
        if ok:
            passed += 1
        else:
            failed += 1
            failures.append({"model": mid, "name": name, "type": vtype, "tested": tested,
                             "failures": item_fail[:8], "spawn": s})
        ev("vehicle_colours", f"{mid} {name} ({tested} colour variants)", ok,
           {"tested": tested, "failures": item_fail[:8]}, start)
    return {"total": len(vehicles), "passed": passed, "failed": failed, "failures": failures,
            "elapsed_s": round(time.time() - t_campaign, 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--delay", type=float, default=0.005)
    ap.add_argument("--ids", default="")
    ap.add_argument("--shard", default="")
    args = ap.parse_args()
    shard = None
    if args.shard:
        a, b = args.shard.split("/")
        shard = (int(a), int(b))
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.runtime) / f"all_colours_{stamp}.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    lf = log_path.open("a", encoding="utf-8")

    def ev(kind, name, ok=None, detail=None, start=None):
        rec = {"t": round(time.time(), 3), "kind": kind, "name": name}
        if start is not None:
            rec["elapsed_s"] = round(time.time() - start, 3)
        if ok is not None:
            rec["ok"] = bool(ok)
        if detail is not None:
            rec["detail"] = detail
        lf.write(json.dumps(rec, ensure_ascii=False) + "\n")
        lf.flush()
        print(json.dumps(rec, ensure_ascii=False)[:600])

    sa_path = Path(args.sa_ini)
    sa_backup = None
    pid = client = None
    summary = {}
    try:
        if sa_path.exists():
            sa_backup = sa_path.read_text(encoding="utf-8")
            t = sa_backup
            for k, v in [("Resolution", "Resolution=800x600x32"), ("WindowMode", "WindowMode=windowed"),
                         ("SkipDeviceWindow", "SkipDeviceWindow=1"), ("SkipIntro", "SkipIntro=1")]:
                t = re.sub(rf"(?m)^{k}=.*$", v, t)
            sa_path.write_text(t, encoding="utf-8")
        start = time.time()
        pid, port = gt.launch(Path(args.game_dir), Path(args.dll), args.port, timeout=60.0)
        ev("launch", "game", True, {"pid": pid, "port": port}, start)
        client = gt.connect(port, timeout=20.0)
        tool = gt.Tool(client)
        tool.new_game()
        deadline = time.time() + 45
        while time.time() < deadline:
            if tool.state().get("player"):
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("player never became ready")
        tool.wait_freeplay()
        ids = [int(x) for x in args.ids.split(",") if x.strip()] if args.ids else None
        summary = run_campaign(tool, Path(args.game_dir), ev, delay=args.delay, ids=ids, shard=shard)
        ev("done", "all_colours", summary["failed"] == 0, summary)
    except Exception as e:
        ev("error", "all_colours", False, repr(e))
        raise
    finally:
        if client:
            try:
                client.close()
            except Exception:
                pass
        if pid:
            gt.terminate_pid(pid)
            time.sleep(0.3)
        if sa_backup is not None:
            sa_path.write_text(sa_backup, encoding="utf-8")
        lf.close()
    return 0 if summary.get("failed") == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
