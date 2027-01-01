#!/usr/bin/env python3
"""Timed campaign: enter every interior entry from CEntryExitManager and place marker batches."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt

DEFAULT_DLL = Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll"
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(Path(__file__).resolve().parents[2] / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))


def pid_alive(pid: int) -> bool:
    import ctypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    k32.GetExitCodeProcess.restype = ctypes.c_int
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    h = k32.OpenProcess(0x1000, False, pid)
    if not h:
        return False
    code = ctypes.c_uint32(0)
    ok = bool(k32.GetExitCodeProcess(h, ctypes.byref(code)))
    k32.CloseHandle(h)
    return ok and code.value == 259


def run_campaign(tool, game_dir, ev, delay=0.12, ids=None, shard=None):
    t_campaign = time.time()
    ee = tool.entry_exits()
    entries = ee.get("entries", [])
    targets = [e for e in entries if int(e.get("area", 0)) != 0]
    if ids:
        wanted = set(ids)
        targets = [e for e in targets if e["index"] in wanted]
    if shard:
        idx, total = shard
        targets = [e for i, e in enumerate(targets) if i % total == idx]
    summary = {"total": len(targets), "passed": 0, "failed": 0, "failures": [], "entries": len(entries), "elapsed_s": 0.0}
    for k in range(0, min(len(entries), 4)):
        mk = tool.interior_markers(limit=32)
        ev("markers", f"batch_{k}", mk.get("ok"), mk)
        tool.clear_markers()
    for idx, e in enumerate(targets):
        start = time.time()
        r = tool.enter_interior(index=e["index"])
        time.sleep(delay)
        st = tool.state()
        p = st.get("player") or {}
        ok = bool(r.get("ok") and p and p.get("area") == e["area"])
        if ok:
            summary["passed"] += 1
        else:
            summary["failed"] += 1
            summary["failures"].append({"index": e["index"], "title": e["title"], "area": e["area"],
                                        "result": r, "state_area": p.get("area")})
        ev("interior", f"{idx}/{len(targets)} {e['title']} area={e['area']}", ok,
           {"index": e["index"], "spawn": e["spawn"], "result_ok": r.get("ok"), "area": p.get("area"),
            "expected": e["area"]}, start)
    summary["elapsed_s"] = round(time.time() - t_campaign, 3)
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--delay", type=float, default=0.12)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.runtime) / f"interiors_{stamp}.jsonl"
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
        summary = run_campaign(tool, Path(args.game_dir), ev, delay=args.delay)
        ev("done", "interiors", summary["failed"] == 0, summary)
    except Exception as e:
        ev("error", "interiors", False, repr(e))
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
