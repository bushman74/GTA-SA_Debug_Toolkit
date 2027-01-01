#!/usr/bin/env python3
"""Timed campaign: launch every mission script registered in main.scm, verify/terminate, and recover from crashes."""
from __future__ import annotations

import argparse, json, os, re, shutil, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt

DEFAULT_DLL = Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll"
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(Path(__file__).resolve().parents[2] / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))


def mission_name(main_scm: bytes, offset: int) -> str:
    if offset < 0 or offset + 16 > len(main_scm):
        return ""
    if main_scm[offset:offset + 2] != b"\xa4\x03":
        return ""
    t = main_scm[offset + 2]
    if t == 9:
        return main_scm[offset + 3:offset + 11].split(b"\0")[0].decode("ascii", "ignore")
    if t == 14:
        ln = main_scm[offset + 3]
        return main_scm[offset + 4:offset + 4 + ln].split(b"\0")[0].decode("ascii", "ignore")
    return ""


def clear_crash_files(sa_path: Path, runtime: Path):
    folder = sa_path.parent
    dest = runtime / "crash_missions"
    moved = 0
    for pattern in ("crash-*.txt", "crash-*.dmp"):
        for f in folder.glob(pattern):
            try:
                dest.mkdir(parents=True, exist_ok=True)
                target = dest / f.name
                if target.exists():
                    target = dest / f"{f.stem}_{int(time.time())}{f.suffix}"
                shutil.move(str(f), str(target))
                moved += 1
            except Exception:
                pass
    return moved


def launch_ready(game_dir, dll, port, timeout=60.0, attempts=3):
    last = None
    for attempt in range(attempts):
        gt.archive_crash_reports()
        pid = None
        client = None
        try:
            pid, p = gt.launch(Path(game_dir), Path(dll), port, timeout=timeout)
            client = gt.connect(p, timeout=20.0)
            tool = gt.Tool(client)
            deadline = time.time() + 45
            next_new = 0.0
            while time.time() < deadline:
                if tool.state().get("player"):
                    break
                if time.time() >= next_new:
                    try:
                        tool.new_game()
                    except Exception:
                        pass
                    next_new = time.time() + 2.0
                time.sleep(0.5)
            else:
                raise RuntimeError("player never became ready")
            tool.wait_freeplay()
            return pid, client, tool
        except Exception as e:
            last = e
            if client:
                try:
                    client.close()
                except Exception:
                    pass
            if pid:
                gt.terminate_pid(pid)
            time.sleep(1.5)
    raise RuntimeError(f"launch_ready failed after {attempts} attempts: {last!r}")


def run_campaign(tool, game_dir, ev, delay=0.2, ids=None, shard=None, exclude=None):
    t0 = time.time()
    ml = tool.mission_list()
    missions = ml.get("missions", [])
    main_path = Path(game_dir) / "data" / "script" / "main.scm"
    main_bytes = main_path.read_bytes() if main_path.exists() else b""
    if ids:
        wanted = set(ids)
        missions = [m for m in missions if m.get("index") in wanted]
    if shard:
        idx, total = shard
        missions = [m for i, m in enumerate(missions) if i % total == idx]
    if exclude:
        ex = {int(x) for x in exclude}
        missions = [m for m in missions if m.get("index") not in ex]
    passed = failed = 0
    failures = []
    for m in missions:
        idx = m.get("index", -1)
        off = m.get("offset", 0)
        name = mission_name(main_bytes, off) if off > 0 else ""
        start = time.time()
        r = tool.launch_mission(idx)
        ok = bool(r.get("ok"))
        stayed = False
        term = None
        if ok:
            time.sleep(delay)
            st = tool.state()
            p = st.get("player") or {}
            alive = bool(st.get("ok") and p)
            a = tool.active_scripts()
            active = [x for x in a.get("scripts", []) if (x.get("ptr") or "").lower() == (r.get("script") or "").lower()]
            stayed = bool(active)
            term = tool.terminate_mission()
            ok = alive
        else:
            st = tool.state()
            alive = bool(st.get("ok") and st.get("player"))
            term = None
        if ok:
            passed += 1
        else:
            failed += 1
            failures.append({"index": idx, "name": name, "offset": off, "launch": r, "stayed": stayed, "term": term})
        ev("mission", f"{idx} {name or '?'} off={off}", ok,
           {"launch": r, "stayed_active": stayed, "terminate": term}, start)
    return {"total": len(missions), "passed": passed, "failed": failed, "failures": failures,
            "elapsed_s": round(time.time() - t0, 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--delay", type=float, default=0.2)
    ap.add_argument("--ids", default="")
    ap.add_argument("--exclude", default="")
    ap.add_argument("--start-index", type=int, default=0)
    ap.add_argument("--no-recover", action="store_true")
    ap.add_argument("--keep-sa-ini", action="store_true")
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.runtime) / f"missions_{stamp}.jsonl"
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
    runtime = Path(args.runtime)
    sa_backup = None
    pid = client = tool = None
    summary = {"total": 0, "passed": 0, "failed": 0, "crashed_missions": [], "elapsed_s": 0.0}
    t0 = time.time()
    try:
        if sa_path.exists() and not args.keep_sa_ini:
            sa_backup = sa_path.read_text(encoding="utf-8")
            t = sa_backup
            for k, v in [("Resolution", "Resolution=800x600x32"), ("WindowMode", "WindowMode=windowed"),
                         ("SkipDeviceWindow", "SkipDeviceWindow=1"), ("SkipIntro", "SkipIntro=1")]:
                t = re.sub(rf"(?m)^{k}=.*$", v, t)
            sa_path.write_text(t, encoding="utf-8")
        clear_crash_files(sa_path, runtime)
        start = time.time()
        pid, client, tool = launch_ready(args.game_dir, args.dll, args.port)
        ev("launch", "game", True, {"pid": pid, "port": args.port}, start)
        ml = tool.mission_list()
        missions = ml.get("missions", [])
        main_path = Path(args.game_dir) / "data" / "script" / "main.scm"
        main_bytes = main_path.read_bytes() if main_path.exists() else b""
        ids = [int(x) for x in args.ids.split(",") if x.strip()] if args.ids else None
        exclude = {int(x) for x in args.exclude.split(",") if x.strip()}
        if ids:
            wanted = set(ids)
            missions = [m for m in missions if m.get("index") in wanted]
        if args.start_index:
            missions = [m for m in missions if m.get("index", -1) >= args.start_index]
        summary["total"] = len(missions)
        for m in missions:
            idx = m.get("index", -1)
            off = m.get("offset", 0)
            if idx in exclude:
                continue
            name = mission_name(main_bytes, off) if off > 0 else ""
            start = time.time()
            try:
                r = tool.launch_mission(idx)
                ok = bool(r.get("ok"))
                stayed = False
                term = None
                if ok:
                    time.sleep(args.delay)
                    st = tool.state()
                    p = st.get("player") or {}
                    alive = bool(st.get("ok") and p)
                    a = tool.active_scripts()
                    active = [x for x in a.get("scripts", []) if (x.get("ptr") or "").lower() == (r.get("script") or "").lower()]
                    stayed = bool(active)
                    term = tool.terminate_mission()
                    ok = alive
                else:
                    st = tool.state()
                    alive = bool(st.get("ok") and st.get("player"))
                    term = None
                if ok:
                    summary["passed"] += 1
                else:
                    summary["failed"] += 1
                ev("mission", f"{idx} {name or '?'} off={off}", ok,
                   {"launch": r, "stayed_active": stayed, "terminate": term}, start)
            except Exception as e:
                summary["failed"] += 1
                summary["crashed_missions"].append({"index": idx, "name": name, "offset": off, "error": repr(e)})
                ev("mission_crash", f"{idx} {name or '?'} off={off}", False, {"error": repr(e)}, start)
                for obj, fn in ((client, "close"),):
                    try:
                        getattr(obj, fn)()
                    except Exception:
                        pass
                if pid:
                    gt.terminate_pid(pid)
                time.sleep(0.5)
                clear_crash_files(sa_path, runtime)
                if args.no_recover:
                    raise
                start2 = time.time()
                pid, client, tool = launch_ready(args.game_dir, args.dll, args.port)
                ev("relaunch", "game", True, {"pid": pid, "port": args.port}, start2)
        summary["elapsed_s"] = round(time.time() - t0, 3)
        ev("done", "missions", summary["failed"] == 0, summary)
    except Exception as e:
        ev("error", "missions", False, repr(e))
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
