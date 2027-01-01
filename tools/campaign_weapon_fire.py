#!/usr/bin/env python3
"""Timed campaign: give, select, check state and fire every weapon type through script tasks."""
from __future__ import annotations

import argparse, json, os, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt

DEFAULT_DLL = Path(os.environ.get("GTA_TOOLKIT_DLL", str(Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll")))
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(Path(__file__).resolve().parents[2] / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))


def run_campaign(tool, game_dir, ev, delay=0.08, ids=None, shard=None):
    t0 = time.time()
    weapons = list(range(47))
    if ids:
        wanted = set(ids)
        weapons = [w for w in weapons if w in wanted]
    if shard:
        idx, total = shard
        weapons = [w for i, w in enumerate(weapons) if i % total == idx]
    passed = failed = 0
    failures = []
    for w in weapons:
        start = time.time()
        g = tool.give_weapon(w, 100)
        sel = tool.select_weapon(w)
        time.sleep(delay)
        p = (tool.state().get("player") or {})
        weapon = p.get("weapon") or {}
        ts = None
        if w != 0 and sel.get("ok"):
            # FIRE_SINGLE_BULLET (opcode 0x6BC): start xyz, end xyz, damage
            b = (gt.ScriptBuilder().op(0x06BC).f(2495.0).f(-1650.0).f(14.0)
                 .f(2500.0).f(-1640.0).f(14.0).i(20))
            ts = tool.script(b)
            time.sleep(delay)
            p2 = (tool.state().get("player") or {})
            p = p2 or p
        alive = bool(p)
        ok = bool(g.get("ok") and sel.get("ok") and weapon.get("type") == w and alive and (ts is None or ts.get("ok")))
        if ok:
            passed += 1
        else:
            failed += 1
            failures.append({"weapon": w, "give": g, "select": sel, "weapon_state": weapon, "task": ts})
        ev("weapon_fire", f"{w}", ok, {"give_ok": g.get("ok"), "select_ok": sel.get("ok"),
                                        "weapon": weapon, "task": ts, "health": p.get("health")}, start)
        if p and (p.get("health") or 0) < 1:
            tool.set_health(100)
    return {"total": len(weapons), "passed": passed, "failed": failed, "failures": failures,
            "elapsed_s": round(time.time() - t0, 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--delay", type=float, default=0.08)
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.runtime) / f"weapon_fire_{stamp}.jsonl"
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
        ev("done", "weapon_fire", summary["failed"] == 0, summary)
    except Exception as e:
        ev("error", "weapon_fire", False, repr(e))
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
