#!/usr/bin/env python3
"""Timed campaign over peds.ide models: spawn and delete every ped model."""
from __future__ import annotations

import argparse, json, os, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt

DEFAULT_DLL = Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll"
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(Path(__file__).resolve().parents[2] / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))

PEDTYPES = {
    "PLAYER1": 0, "PLAYER2": 1, "PLAYER_NETWORK": 2, "PLAYER_UNUSED": 3,
    "CIVMALE": 4, "CIVFEMALE": 5, "COP": 6,
    **{f"GANG{i}": 6 + i for i in range(1, 11)},
    "DEALER": 17, "MEDIC": 18, "FIRE": 19, "CRIMINAL": 20, "BUM": 21,
    "PROSTITUTE": 22, "SPECIAL": 23,
    **{f"MISSION{i}": 23 + i for i in range(1, 9)},
}


def parse_peds(game_dir: Path) -> list[tuple[int, str, int]]:
    path = Path(game_dir) / "data" / "peds.ide"
    out = []
    seen = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            m = re.match(r"^\s*(\d+)\s*,\s*([^,]+)\s*,\s*([^,]+)\s*,\s*([^,]+)", line)
            if not m:
                continue
            pid = int(m.group(1))
            if pid in seen:
                continue
            name = m.group(2).strip()
            ptype = m.group(4).strip().upper()
            seen.add(pid)
            if pid == 0 or name.lower() == "null":
                continue
            out.append((pid, name, PEDTYPES.get(ptype, 4)))
    return out


def run_campaign(tool, game_dir, ev, delay=0.03, ids=None, shard=None):
    t_campaign = time.time()
    peds = parse_peds(Path(game_dir))
    if ids:
        wanted = set(ids)
        peds = [p for p in peds if p[0] in wanted]
    if shard:
        idx, total = shard
        peds = [p for i, p in enumerate(peds) if i % total == idx]
    passed = failed = placeholders = 0
    failures = []
    for pid, name, ptype in peds:
        start = time.time()
        s = tool.spawn_ped(ptype, pid, 2495.0, -1670.0, 14.0)
        h = s.get("handle", -1)
        ok = bool(s.get("ok") and isinstance(h, int) and h >= 0)
        d = None
        placeholder = False
        if ok:
            d = tool.delete_ped(h)
            ok = bool(d.get("ok"))
        elif "model not loaded" in str(s.get("error", "")) and 290 <= pid <= 299:
            info = tool.c.request("streaming_info", model=pid)
            if info.get("ok") and info.get("cdSize", 0) == 0 and info.get("txdCdSize", 0) == 0:
                placeholder = True
                ok = True
                placeholders += 1
                d = {"placeholder": True, "note": "special model slot with no default DFF/TXD"}
        if ok:
            passed += 1
        else:
            failed += 1
            failures.append({"model": pid, "name": name, "pedtype": ptype, "spawn": s, "delete": d})
        ev("ped_placeholder" if placeholder else "ped", f"{pid} {name} (pedtype {ptype})", ok,
           {"spawn": s, "delete": d, "placeholder": placeholder} if placeholder else {"spawn": s, "delete": d}, start)
        if delay:
            time.sleep(delay)
    return {"total": len(peds), "passed": passed, "failed": failed, "placeholders": placeholders,
            "failures": failures, "elapsed_s": round(time.time() - t_campaign, 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--delay", type=float, default=0.03)
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.runtime) / f"peds_{stamp}.jsonl"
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
    t0 = time.time()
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
        summary["elapsed_s"] = round(time.time() - t0, 3)
        ev("done", "peds", summary["failed"] == 0, summary)
    except Exception as e:
        ev("error", "peds", False, repr(e))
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
