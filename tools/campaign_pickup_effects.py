#!/usr/bin/env python3
"""Timed campaign: verify actual player pickup collection effects and all pickup type interactions.

For collectible health types the player is injured and teleported onto the pickup; the pickup must disappear and
restore health. Armour and weapon pickups must update the corresponding player state. Every pickup type 0..22 is
also spawned on the player to ensure the update path stays alive and controllable.
"""
from __future__ import annotations

import argparse, json, os, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt

DEFAULT_DLL = Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll"
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(Path(__file__).resolve().parents[2] / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))


def collected_flag(tool, handle: int) -> bool:
    b = gt.ScriptBuilder().op(0x0214).i(int(handle))
    r = tool.script(b)
    return bool(r.get("ok") and r.get("cond"))


def player_xy(tool):
    p = tool.state().get("player") or {}
    return float(p.get("x", 0)), float(p.get("y", 0)), float(p.get("z", 0))


def run_campaign(tool, game_dir, ev, delay=0.08, ids=None, shard=None):
    t0 = time.time()
    passed = failed = 0
    failures = []
    tests = []

    def record(name, ok, detail, start):
        nonlocal passed, failed
        if ok:
            passed += 1
        else:
            failed += 1
            failures.append({"test": name, "detail": detail})
        ev("pickup_effect", name, ok, detail, start)

    # 1. Health pickup collection over all player-collectible once/street types.
    for ptype in [2, 3, 4, 5, 15, 22]:
        start = time.time()
        tool.set_health(40)
        time.sleep(delay)
        x, y, z = player_xy(tool)
        s = tool.spawn_pickup(1240, ptype, x, y, z)
        h = s.get("handle", -1)
        ok = bool(s.get("ok") and isinstance(h, int) and h >= 0)
        detail = {"type": ptype, "spawn": s}
        if ok:
            time.sleep(max(0.35, delay * 2))
            p = tool.state().get("player") or {}
            coll = collected_flag(tool, h)
            hp = float(p.get("health", 0))
            detail.update({"health": hp, "collected": coll, "state_ok": bool(tool.state().get("ok"))})
            ok = bool(coll and hp > 50.0) and bool(p)
            try:
                tool.delete_pickup(h)
            except Exception:
                pass
        record(f"health_type_{ptype}", ok, detail, start)
        tool.set_health(100)
        time.sleep(0.05)

    # 2. Armour pickup.
    start = time.time()
    x, y, z = player_xy(tool)
    s = tool.spawn_pickup(1242, 3, x, y, z)
    h = s.get("handle", -1)
    detail = {"spawn": s}
    ok = bool(s.get("ok") and isinstance(h, int) and h >= 0)
    if ok:
        time.sleep(max(0.35, delay * 2))
        p = tool.state().get("player") or {}
        coll = collected_flag(tool, h)
        detail.update({"armour": p.get("armour"), "collected": coll})
        ok = bool(coll and float(p.get("armour", 0)) > 0.0)
        try:
            tool.delete_pickup(h)
        except Exception:
            pass
    record("armour_pickup", ok, detail, start)

    # 3. Weapon pickup (Colt45 model 346 -> weapon type 24).
    start = time.time()
    x, y, z = player_xy(tool)
    s = tool.spawn_pickup(346, 3, x, y, z)
    h = s.get("handle", -1)
    detail = {"spawn": s}
    ok = bool(s.get("ok") and isinstance(h, int) and h >= 0)
    if ok:
        time.sleep(max(0.35, delay * 2))
        p = tool.state().get("player") or {}
        coll = collected_flag(tool, h)
        w = p.get("weapon") or {}
        detail.update({"weapon": w, "collected": coll})
        ok = bool(coll and (w.get("type") == 24 or int(w.get("total", 0)) > 0))
        try:
            tool.delete_pickup(h)
        except Exception:
            pass
    record("weapon_pickup_colt45", ok, detail, start)

    # 4. Every pickup type 0..22 spawned on the player: process must survive, cleanup must work.
    for ptype in range(23):
        start = time.time()
        x, y, z = player_xy(tool)
        tool.set_health(100)
        s = tool.spawn_pickup(1240, ptype, x, y, z)
        h = s.get("handle", -1)
        ok = bool(s.get("ok") and isinstance(h, int) and h >= 0)
        detail = {"type": ptype, "spawn": s}
        if ok:
            time.sleep(delay)
            st = tool.state()
            alive = bool(st.get("ok") and st.get("player"))
            coll = collected_flag(tool, h)
            d = tool.delete_pickup(h)
            detail.update({"alive": alive, "collected": coll, "delete": d})
            ok = bool(alive and d.get("ok"))
        record(f"pickup_type_{ptype}", ok, detail, start)
        time.sleep(0.03)

    return {"total": passed + failed, "passed": passed, "failed": failed, "failures": failures,
            "tests": tests, "elapsed_s": round(time.time() - t0, 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--delay", type=float, default=0.08)
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.runtime) / f"pickup_effects_{stamp}.jsonl"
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
        print(json.dumps(rec, ensure_ascii=False)[:500], flush=True)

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
        gt.archive_crash_reports(sa_path, Path(args.runtime))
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
        summary = run_campaign(tool, Path(args.game_dir), ev, delay=args.delay)
        ev("done", "pickup_effects", summary["failed"] == 0, summary)
    except Exception as e:
        ev("error", "pickup_effects", False, repr(e))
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
    return 0 if summary.get("failed") == 0 and summary.get("total", 0) > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
