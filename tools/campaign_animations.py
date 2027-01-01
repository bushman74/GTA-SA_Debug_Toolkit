#!/usr/bin/env python3
"""Timed campaign: play every animation from animgrp.dat on a matching ped model."""
from __future__ import annotations

import argparse, json, os, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_peds import parse_peds

DEFAULT_DLL = Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll"
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(Path(__file__).resolve().parents[2] / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))


def parse_animgrp(game_dir: Path) -> list[dict]:
    path = Path(game_dir) / "data" / "animgrp.dat"
    groups = []
    cur = None
    if not path.exists():
        return groups
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        if s == "end":
            if cur:
                groups.append(cur)
                cur = None
            continue
        if "," in s and cur is None:
            parts = [x.strip() for x in s.split(",")]
            if len(parts) >= 4:
                cur = {"name": parts[0], "file": parts[1], "type": parts[2], "anims": []}
            continue
        if cur is not None:
            cur["anims"].append(s)
    return groups


def parse_ped_animgroups(game_dir: Path) -> dict[str, list[tuple[int, str]]]:
    out: dict[str, list[tuple[int, str]]] = {}
    path = Path(game_dir) / "data" / "peds.ide"
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"^\s*(\d+)\s*,\s*([^,]+)\s*,\s*([^,]+)\s*,\s*([^,]+)\s*,\s*([^,]+)\s*,\s*([^,]+)", line)
        if m:
            mid = int(m.group(1))
            name = m.group(2).strip()
            group = m.group(6).strip().lower()
            ptype = m.group(4).strip().upper()
            if mid and name.lower() != "null":
                out.setdefault(group, []).append((mid, ptype))
    return out


def run_campaign(tool, game_dir, ev, delay=0.04, ids=None, shard=None):
    t0 = time.time()
    groups = parse_animgrp(Path(game_dir))
    pedgroups = parse_ped_animgroups(Path(game_dir))
    pedtype_map = {"CIVMALE": 4, "CIVFEMALE": 5, "COP": 6, "GANG1": 7, "GANG2": 8, "GANG3": 9,
                   "GANG4": 10, "GANG5": 11, "GANG6": 12, "GANG7": 13, "GANG8": 14, "GANG9": 15,
                   "GANG10": 16, "DEALER": 17, "MEDIC": 18, "FIRE": 19, "CRIMINAL": 20,
                   "BUM": 21, "PROSTITUTE": 22, "SPECIAL": 23}
    passed = failed = 0
    failures = []
    for gi, group in enumerate(groups):
        if ids and gi not in set(ids):
            continue
        if shard:
            idx, total = shard
            if gi % total != idx:
                continue
        # choose a ped model that uses this animation group when available
        candidates = [c for c in (pedgroups.get(group["name"].lower()) or []) if not (290 <= c[0] <= 299)]
        model = candidates[0][0] if candidates else 7
        rawptype = candidates[0][1] if candidates else "CIVMALE"
        ptype = pedtype_map.get(rawptype, 4)
        start = time.time()
        spawn = tool.spawn_ped(ptype, model, 2495.0, -1660.0, 14.0)
        h = spawn.get("handle", -1)
        ok = bool(spawn.get("ok") and isinstance(h, int) and h >= 0)
        for anim in group["anims"]:
            start2 = time.time()
            r = tool.play_anim(h, anim, group["file"], delta=4.0, loop=1) if ok else spawn
            time.sleep(delay)
            st = tool.state()
            alive_ok = bool(st.get("player"))
            if not (r.get("ok") and alive_ok):
                ok = False
                failures.append({"group": group["name"], "anim": anim, "block": group["file"],
                                 "result": r, "spawn": spawn})
            ev("anim", f"{group['name']}/{anim} ({group['file']})", r.get("ok") and alive_ok,
               {"group": group["name"], "block": group["file"], "anim": anim, "result": r}, start2)
        if ok:
            d = tool.delete_ped(h)
            ok = bool(d.get("ok"))
        if ok:
            passed += 1
        else:
            failed += 1
            if not failures:
                failures.append({"group": group["name"], "spawn": spawn})
        ev("anim_group", f"{gi} {group['name']} ({len(group['anims'])} anims, block {group['file']})", ok,
           {"model": model, "pedtype": ptype, "anims": group["anims"], "spawn": spawn}, start)
    return {"total": len(groups), "passed": passed, "failed": failed, "failures": failures[:100],
            "elapsed_s": round(time.time() - t0, 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--delay", type=float, default=0.04)
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.runtime) / f"animations_{stamp}.jsonl"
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
        summary = run_campaign(tool, Path(args.game_dir), ev, delay=args.delay)
        ev("done", "animations", summary["failed"] == 0, summary)
    except Exception as e:
        ev("error", "animations", False, repr(e))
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
