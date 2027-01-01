#!/usr/bin/env python3
"""Timed smoke verification for gta_toolkit against a pure sa_modern x64 game.

Temporarily backs up and switches the configured sa.ini to windowed 800x600/SkipDeviceWindow=1,
launches gta_sa.exe with gta_toolkit.dll, starts a new game without any input
emulation, exercises direct script/API commands, records each stage to JSONL,
then restores sa.ini and terminates the test process.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt

DEFAULT_DLL = Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll"
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(Path(__file__).resolve().parents[2] / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))


class RunLog:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = path.open("a", encoding="utf-8")

    def event(self, kind: str, name: str, ok: bool | None = None, detail=None, start=None):
        rec = {"t": round(time.time(), 3), "kind": kind, "name": name}
        if start is not None:
            rec["elapsed_s"] = round(time.time() - start, 3)
        if ok is not None:
            rec["ok"] = bool(ok)
        if detail is not None:
            rec["detail"] = detail
        line = json.dumps(rec, ensure_ascii=False)
        self.fh.write(line + "\n")
        self.fh.flush()
        print(line)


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
    return ok and code.value == 259  # STILL_ACTIVE


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log = RunLog(Path(args.runtime) / f"smoke_{stamp}.jsonl")
    sa_path = Path(args.sa_ini)
    sa_backup = None
    pid = None
    client = None
    t0 = time.time()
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
        log.event("launch", "game", True, {"pid": pid, "port": port}, start)
        client = gt.connect(port, timeout=20.0)
        tool = gt.Tool(client)
        start = time.time()
        info = tool.info()
        log.event("check", "info", info.get("ok") and info.get("symbols", 0) > 1000 and info.get("classes", 0) > 1000, info, start)
        start = time.time()
        st0 = tool.state()
        log.event("check", "initial_state", st0.get("ok"), st0, start)
        start = time.time()
        menu = gt.wait_for_menu(tool, timeout=20.0)
        log.event("check", "menu_ready", menu, None, start)
        if not menu:
            raise RuntimeError("main menu did not become active")
        start = time.time()
        ng = tool.new_game()
        log.event("check", "new_game", ng.get("ok"), ng, start)
        player = None
        deadline = time.time() + 45
        while time.time() < deadline:
            st = tool.state()
            if st.get("player"):
                player = st["player"]
                break
            time.sleep(0.5)
        log.event("check", "player_ready", player is not None, player)
        if not player:
            raise RuntimeError("new_game did not produce a player")
        tool.wait_freeplay()
        handle = player["handle"]
        log.event("observe", "initial_player", detail=player)
        start = time.time()
        r = tool.teleport(2495.0, -1665.0, 13.5, 0)
        time.sleep(0.5)
        st = tool.state()
        p = st.get("player", {})
        near = abs(p.get("x", 0) - 2495.0) < 5 and abs(p.get("y", 0) + 1665.0) < 5
        log.event("check", "teleport", r.get("ok") and near, {"result": r, "player": p}, start)
        start = time.time()
        r = tool.set_health(77)
        time.sleep(0.3)
        p = tool.state().get("player", {})
        log.event("check", "set_health", r.get("ok") and 75 <= p.get("health", 0) <= 79, {"result": r, "health": p.get("health")}, start)
        start = time.time()
        r = tool.spawn_vehicle(411, 2499.0, -1665.0, 13.5, 90.0)
        vh = r.get("handle", -1)
        log.event("check", "spawn_vehicle", r.get("ok") and vh >= 0, r, start)
        start = time.time()
        r = tool.give_weapon(22, 100)
        r2 = tool.select_weapon(22)
        log.event("check", "weapon_commands", r.get("ok") and r2.get("ok"), {"give": r, "select": r2}, start)
        start = time.time()
        b = gt.ScriptBuilder().op(0x0173).i(handle).f(45.0)
        r = tool.script(b)
        time.sleep(0.3)
        h = tool.state().get("player", {}).get("heading", 0.0)
        log.event("check", "generic_script_opcode", r.get("ok") and abs(h) > 0.1, {"result": r, "heading": h}, start)
        start = time.time()
        r = tool.spawn_ped(4, 7, 2501.0, -1665.0, 13.5)
        log.event("check", "spawn_ped", r.get("ok") and r.get("handle", -1) >= 0, r, start)
        start = time.time()
        r = tool.spawn_object(1484, 2502.0, -1665.0, 13.5)
        log.event("check", "spawn_object", r.get("ok") and r.get("handle", -1) >= 0, r, start)
        start = time.time()
        r = tool.spawn_pickup(1240, 2, 2503.0, -1665.0, 13.5)
        log.event("check", "spawn_pickup", r.get("ok") and r.get("handle", -1) >= 0, r, start)
        start = time.time()
        ee = tool.entry_exits()
        carls = [e for e in ee.get("entries", []) if e.get("title") == "CARLS"]
        inside = [e for e in carls if e.get("area") == 3]
        log.event("check", "entry_exits", ee.get("ok") and ee.get("count", 0) > 100 and bool(inside),
                  {"count": ee.get("count"), "carls": carls}, start)
        if inside:
            start = time.time()
            mk = tool.interior_markers(limit=8)
            log.event("check", "interior_markers", mk.get("ok") and mk.get("count", 0) > 0, mk, start)
            start = time.time()
            er = tool.enter_interior(index=inside[0]["index"])
            time.sleep(0.6)
            p2 = tool.state().get("player", {})
            ok = er.get("ok") and p2.get("area") == 3 and abs(p2.get("z", 0) - inside[0]["spawn"][2]) < 3
            log.event("check", "enter_interior", ok, {"result": er, "player": p2}, start)
            tool.clear_markers()
        log.event("check", "process_alive_final", pid_alive(pid))
        log.event("done", "smoke_basic", True, {"elapsed_s": round(time.time() - t0, 3)})
    except Exception as e:
        log.event("error", "smoke_basic", False, repr(e))
        raise
    finally:
        if client:
            try:
                client.close()
            except Exception:
                pass
        if pid:
            gt.terminate_pid(pid)
            time.sleep(0.5)
        if sa_backup is not None:
            sa_path.write_text(sa_backup, encoding="utf-8")


if __name__ == "__main__":
    main()
