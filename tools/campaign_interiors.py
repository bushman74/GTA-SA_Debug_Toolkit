#!/usr/bin/env python3
"""Timed campaign: enter every interior entry from CEntryExitManager and place marker batches.

Writes JSONL progress to runtime/interiors_<stamp>.jsonl and prints a summary.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt

DEFAULT_DLL = Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll"
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", "gta_sa"))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", Path.home() / "Documents" / "GTA San Andreas User Files" / "sa.ini"))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))


def pid_alive(pid: int) -> bool:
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


class Log:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = path.open("a", encoding="utf-8")
        self.path = path

    def ev(self, kind: str, name, ok=None, detail=None, start=None):
        rec = {"t": round(time.time(), 3), "kind": kind, "name": name}
        if start is not None:
            rec["elapsed_s"] = round(time.time() - start, 3)
        if ok is not None:
            rec["ok"] = bool(ok)
        if detail is not None:
            rec["detail"] = detail
        self.fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self.fh.flush()
        print(json.dumps(rec, ensure_ascii=False)[:600])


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
    log = Log(Path(args.runtime) / f"interiors_{stamp}.jsonl")
    sa_path = Path(args.sa_ini)
    sa_backup = None
    pid = None
    client = None
    t0 = time.time()
    summary = {"total": 0, "passed": 0, "failed": 0, "failures": []}
    try:
        if sa_path.exists():
            sa_backup = sa_path.read_text(encoding="utf-8")
            t = sa_backup
            t = re.sub(r"(?m)^Resolution=.*$", "Resolution=800x600x32", t)
            t = re.sub(r"(?m)^WindowMode=.*$", "WindowMode=windowed", t)
            t = re.sub(r"(?m)^SkipDeviceWindow=.*$", "SkipDeviceWindow=1", t)
            t = re.sub(r"(?m)^SkipIntro=.*$", "SkipIntro=1", t)
            sa_path.write_text(t, encoding="utf-8")
        start = time.time()
        pid, port = gt.launch(Path(args.game_dir), Path(args.dll), args.port, timeout=60.0)
        log.ev("launch", "game", True, {"pid": pid, "port": port}, start)
        client = gt.connect(port, timeout=20.0)
        tool = gt.Tool(client)
        tool.new_game()
        player = None
        deadline = time.time() + 45
        while time.time() < deadline:
            st = tool.state()
            if st.get("player"):
                player = st["player"]
                break
            time.sleep(0.5)
        if not player:
            raise RuntimeError("player never became ready")
        log.ev("ready", "player", True, player)
        ee = tool.entry_exits()
        entries = ee.get("entries", [])
        # interior destination entries have a non-zero area code (their enter-marker is inside)
        targets = [e for e in entries if int(e.get("area", 0)) != 0]
        if args.limit > 0:
            targets = targets[: args.limit]
        summary["total"] = len(targets)
        log.ev("start", "interiors", True, {"entries": len(entries), "targets": len(targets)})
        # show a marker batch at a few clusters first
        for k in range(0, min(len(entries), 4)):
            mk = tool.interior_markers(limit=32)
            log.ev("markers", f"batch_{k}", mk.get("ok"), mk)
            tool.clear_markers()
        for idx, e in enumerate(targets):
            start = time.time()
            r = tool.enter_interior(index=e["index"])
            time.sleep(args.delay)
            alive = pid_alive(pid)
            st = tool.state() if alive else {}
            p = st.get("player") or {}
            ok = bool(r.get("ok") and alive and p.get("area") == e["area"])
            if ok:
                summary["passed"] += 1
            else:
                summary["failed"] += 1
                summary["failures"].append({"index": e["index"], "title": e["title"], "area": e["area"], "result": r, "state_area": p.get("area"), "alive": alive})
            log.ev("interior", f"{idx}/{len(targets)} {e['title']} area={e['area']}", ok,
                   {"index": e["index"], "spawn": e["spawn"], "result_ok": r.get("ok"), "area": p.get("area"), "expected": e["area"]}, start)
            if not alive:
                log.ev("crash", f"after {e['title']} index={e['index']}", False)
                break
        summary["elapsed_s"] = round(time.time() - t0, 3)
        log.ev("done", "interiors", summary["failed"] == 0, summary)
    except Exception as e:
        log.ev("error", "interiors", False, repr(e))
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
    return 0 if summary["failed"] == 0 and summary["total"] > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
