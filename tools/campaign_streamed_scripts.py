#!/usr/bin/env python3
"""Timed campaign: load, start, observe and stop every registered streamed script (side quests/shops/interactions)."""
from __future__ import annotations

import argparse, json, os, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt

DEFAULT_DLL = Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll"
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(Path(__file__).resolve().parents[2] / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))


def run_campaign(tool, game_dir, ev, delay=0.15, ids=None, shard=None, exclude=None):
    t0 = time.time()
    sl = tool.streamed_list()
    scripts = sl.get("scripts", [])
    # Preload every streamed script so scripts that start other streamed scripts
    # (e.g. shop/activity brains) do not hit an unloaded slot.
    preload_ok = preload_failed = 0
    for s in scripts:
        lr = tool.load_streamed_script(name=s.get("name", ""))
        if lr.get("ok") and lr.get("loaded"):
            preload_ok += 1
        else:
            preload_failed += 1
    ev("preload", f"{preload_ok} loaded, {preload_failed} failed", preload_failed == 0,
       {"loaded": preload_ok, "failed": preload_failed})
    if ids:
        wanted = set(ids)
        scripts = [s for s in scripts if s.get("index") in wanted]
    if shard:
        idx, total = shard
        scripts = [s for i, s in enumerate(scripts) if i % total == idx]
    if exclude is None:
        exclude = ["gf_date", "gf_meeting", "gf_sex"]
    if exclude:
        ex = {x.strip().lower() for x in exclude if x.strip()}
        scripts = [s for s in scripts if (s.get("name", "").lower() not in ex)]
    passed = failed = 0
    failures = []
    for s in scripts:
        start = time.time()
        name = s.get("name", "")
        r = tool.start_streamed_script(name=name)
        ok = bool(r.get("ok"))
        active = []
        if ok:
            time.sleep(delay)
            st = tool.state()
            p = st.get("player") or {}
            a = tool.active_scripts()
            active = [x for x in a.get("scripts", []) if (x.get("ptr") or "").lower() == (r.get("script") or "").lower()]
            stop = tool.stop_streamed_script(name=name)
            alive = bool(st.get("ok") and p)
            ok = alive and (bool(active) or bool(stop.get("ok")))
        else:
            alive = bool(tool.state().get("player"))
            active = []
            stop = None
        if ok:
            passed += 1
        else:
            failed += 1
            failures.append({"name": name, "index": s.get("index"), "start": r,
                             "active_seen": bool(active), "stop": stop})
        ev("streamed_script", f"{s.get('index')} {name}", ok,
           {"start": r, "active_seen": bool(active), "stop": stop, "script_meta": s}, start)
    return {"total": len(scripts), "passed": passed, "failed": failed, "failures": failures,
            "preload_loaded": preload_ok, "preload_failed": preload_failed,
            "elapsed_s": round(time.time() - t0, 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--delay", type=float, default=0.15)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--exclude", default="")
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.runtime) / f"streamed_scripts_{stamp}.jsonl"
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
        print(json.dumps(rec, ensure_ascii=False)[:500])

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
        exclude = [x for x in args.exclude.split(",") if x.strip()] if args.exclude else None
        summary = run_campaign(tool, Path(args.game_dir), ev, delay=args.delay, exclude=exclude)
        ev("done", "streamed_scripts", summary["failed"] == 0, summary)
    except Exception as e:
        ev("error", "streamed_scripts", False, repr(e))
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
