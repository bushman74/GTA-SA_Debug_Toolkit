#!/usr/bin/env python3
"""Timed campaign over tunable vehicles: carmods upgrades, wheels, colours, hydraulics, nitro, paintjobs."""
from __future__ import annotations

import argparse, json, os, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_vehicles import parse_vehicles

DEFAULT_DLL = Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll"
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(Path(__file__).resolve().parents[2] / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))


def parse_veh_mods(game_dir: Path) -> dict[str, int]:
    out = {}
    path = Path(game_dir) / "data" / "maps" / "veh_mods" / "veh_mods.ide"
    if path.exists():
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            m = re.match(r"^\s*(\d+)\s*,\s*([^,]+)", line)
            if m:
                out[m.group(2).strip().lower()] = int(m.group(1))
    return out


def parse_carmods(game_dir: Path) -> tuple[dict[str, list[str]], list[str]]:
    path = Path(game_dir) / "data" / "carmods.dat"
    mods: dict[str, list[str]] = {}
    wheels: list[str] = []
    seen_wheel = set()
    section = None
    if not path.exists():
        return mods, wheels
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if line in ("link", "mods", "wheel"):
            section = line
            continue
        if line == "end":
            section = None
            continue
        parts = [p.strip().lower() for p in line.split(",") if p.strip()]
        if section == "mods" and len(parts) >= 2:
            mods.setdefault(parts[0], [])
            for m in parts[1:]:
                if m not in mods[parts[0]]:
                    mods[parts[0]].append(m)
        elif section == "wheel" and len(parts) >= 2:
            for w in parts[1:]:
                if w not in seen_wheel:
                    seen_wheel.add(w)
                    wheels.append(w)
    return mods, wheels


def parse_carcols(game_dir: Path) -> dict[str, list[tuple[int, int]]]:
    path = Path(game_dir) / "data" / "carcols.dat"
    out: dict[str, list[tuple[int, int]]] = {}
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
        if section != "car":
            continue
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 2:
            continue
        name = parts[0].lower()
        nums = [int(x) for x in re.findall(r"-?\d+", ",".join(parts[1:]))]
        pairs = []
        for i in range(0, len(nums) - 1, 2):
            pairs.append((nums[i], nums[i + 1]))
        if pairs:
            out.setdefault(name, []).extend(pairs)
    return out


def run_campaign(tool, game_dir, ev, delay=0.01, ids=None, shard=None):
    t_campaign = time.time()
    game_dir = Path(game_dir)
    vehicles = parse_vehicles(game_dir)
    by_name = {name.lower(): mid for mid, name, _ in vehicles}
    by_id = {mid: name for mid, name, _ in vehicles}
    mods_by_car, wheel_names = parse_carmods(game_dir)
    vehmods = parse_veh_mods(game_dir)
    colors = parse_carcols(game_dir)
    # tunable vehicle ids in deterministic order
    tunable_ids = []
    missing_cars = []
    for car in sorted(mods_by_car):
        mid = by_name.get(car)
        if mid is None:
            missing_cars.append(car)
        elif mid not in tunable_ids:
            tunable_ids.append(mid)
    if ids:
        tunable_ids = [mid for mid in tunable_ids if mid in set(ids)]
    if shard:
        idx, total = shard
        tunable_ids = [mid for i, mid in enumerate(tunable_ids) if i % total == idx]

    passed = failed = 0
    failures = []
    for mid in tunable_ids:
        name = by_id.get(mid, str(mid))
        carname = name.lower()
        mod_names = mods_by_car.get(carname, [])
        # 1) colours (fresh vehicle)
        start = time.time()
        s = tool.spawn_vehicle(mid, 2495.0, -1670.0, 14.0, 0.0)
        h = s.get("handle", -1)
        ok = bool(s.get("ok") and isinstance(h, int) and h >= 0)
        colour_fail = []
        tested = 0
        if ok:
            for c1, c2 in colors.get(carname, []):
                tested += 1
                r = tool.script(gt.ScriptBuilder().op(0x229).i(h).i(c1).i(c2))
                info = tool.vehicle_info(h) if r.get("ok") else {}
                if not (r.get("ok") and info.get("valid") and info.get("colour1") == c1 and info.get("colour2") == c2):
                    colour_fail.append({"pair": [c1, c2], "result": r, "info": info})
                if delay:
                    time.sleep(delay)
            d = tool.delete_vehicle(h)
            ok = bool(d.get("ok")) and not colour_fail
        if ok:
            passed += 1
        else:
            failed += 1
            failures.append({"model": mid, "name": name, "stage": "colours", "tested": tested, "failures": colour_fail, "spawn": s})
        ev("colours", f"{mid} {name} ({tested} pairs)", ok, {"tested": tested, "failures": colour_fail[:8], "spawn": s if not s.get("ok") else None}, start)

        # 2) each carmods upgrade on its own fresh vehicle
        for modname in mod_names:
            modid = vehmods.get(modname.lower())
            start = time.time()
            detail = {"model": mid, "name": name, "mod": modname, "mod_id": modid}
            if modid is None:
                ok = False
            else:
                s = tool.spawn_vehicle(mid, 2495.0, -1670.0, 14.0, 0.0)
                h = s.get("handle", -1)
                detail["spawn"] = s
                ok = bool(s.get("ok") and isinstance(h, int) and h >= 0)
                if ok:
                    r = tool.vehicle_mod(h, modid)
                    info = tool.vehicle_info(h)
                    detail["mod_result"] = r
                    detail["upgrades"] = info.get("upgrades")
                    ok = bool(r.get("ok") and info.get("valid") and modid in (info.get("upgrades") or []))
                    d = tool.delete_vehicle(h)
                    detail["delete"] = d
                    ok = ok and bool(d.get("ok"))
            if ok:
                passed += 1
            else:
                failed += 1
                failures.append(dict(detail, stage="mod"))
            ev("mod", f"{mid} {name} {modname} {modid}", ok, detail, start)
            if delay:
                time.sleep(delay)

        # 3) wheels (fresh vehicle, sequential replacements)
        start = time.time()
        s = tool.spawn_vehicle(mid, 2495.0, -1670.0, 14.0, 0.0)
        h = s.get("handle", -1)
        ok = bool(s.get("ok") and isinstance(h, int) and h >= 0)
        wheel_fail = []
        if ok:
            for wname in wheel_names:
                wid = vehmods.get(wname.lower())
                if wid is None:
                    wheel_fail.append({"wheel": wname, "error": "missing id"})
                    continue
                r = tool.vehicle_mod(h, wid)
                info = tool.vehicle_info(h)
                if not (r.get("ok") and info.get("valid") and wid in (info.get("upgrades") or [])):
                    wheel_fail.append({"wheel": wname, "id": wid, "result": r, "upgrades": info.get("upgrades")})
                if delay:
                    time.sleep(delay)
            d = tool.delete_vehicle(h)
            ok = bool(d.get("ok")) and not wheel_fail
        if ok:
            passed += 1
        else:
            failed += 1
            failures.append({"model": mid, "name": name, "stage": "wheels", "failures": wheel_fail[:8], "spawn": s})
        ev("wheels", f"{mid} {name} ({len(wheel_names)} wheels)", ok, {"failures": wheel_fail[:8]}, start)

        # 4) hydraulics, stereo, nitro, paintjobs (fresh vehicle)
        start = time.time()
        s = tool.spawn_vehicle(mid, 2495.0, -1670.0, 14.0, 0.0)
        h = s.get("handle", -1)
        ok = bool(s.get("ok") and isinstance(h, int) and h >= 0)
        extra_fail = []
        if ok:
            for modname in ("stereo", "hydralics"):
                modid = vehmods.get(modname)
                if modid is None:
                    extra_fail.append({"item": modname, "error": "missing id"})
                    continue
                r = tool.vehicle_mod(h, modid)
                info = tool.vehicle_info(h)
                if not (r.get("ok") and info.get("valid") and modid in (info.get("upgrades") or [])):
                    extra_fail.append({"item": modname, "id": modid, "result": r, "upgrades": info.get("upgrades")})
            r = tool.vehicle_nitro(h)
            info = tool.vehicle_info(h)
            if not (r.get("ok") and info.get("valid") and info.get("nitro", 0) != 0):
                extra_fail.append({"item": "nitro", "result": r, "nitro": info.get("nitro")})
            for pj in range(4):
                r = tool.vehicle_paintjob(h, pj)
                if not r.get("ok"):
                    extra_fail.append({"item": "paintjob", "value": pj, "result": r})
                if delay:
                    time.sleep(delay)
            d = tool.delete_vehicle(h)
            ok = bool(d.get("ok")) and not extra_fail
        if ok:
            passed += 1
        else:
            failed += 1
            failures.append({"model": mid, "name": name, "stage": "extras", "failures": extra_fail[:8], "spawn": s})
        ev("extras", f"{mid} {name}", ok, {"failures": extra_fail[:8]}, start)

    return {"total": len(tunable_ids), "passed": passed, "failed": failed, "missing_cars": missing_cars,
            "failures": failures, "elapsed_s": round(time.time() - t_campaign, 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--delay", type=float, default=0.01)
    ap.add_argument("--ids", default="")
    ap.add_argument("--shard", default="")
    args = ap.parse_args()
    shard = None
    if args.shard:
        a, b = args.shard.split("/")
        shard = (int(a), int(b))
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.runtime) / f"tuning_{stamp}.jsonl"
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
        ev("done", "tuning", summary["failed"] == 0, summary)
    except Exception as e:
        ev("error", "tuning", False, repr(e))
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
