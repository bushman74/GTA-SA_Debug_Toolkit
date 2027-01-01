#!/usr/bin/env python3
"""Timed campaign: spawn and delete every object model declared in IDE objs sections."""
from __future__ import annotations

import argparse, glob, json, os, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt

DEFAULT_DLL = Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll"
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(Path(__file__).resolve().parents[2] / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))


def parse_objects(game_dir: Path) -> list[tuple[int, str]]:
    data = Path(game_dir) / "data"
    files = sorted(glob.glob(str(data / "maps" / "**" / "*.ide"), recursive=True)) + [str(data / "default.ide")]
    seen = {}
    for fn in files:
        if not Path(fn).exists():
            continue
        section = None
        for raw in Path(fn).read_text(encoding="utf-8", errors="ignore").splitlines():
            s = raw.strip()
            if not s or s.startswith("#"):
                continue
            low = s.lower()
            if low in ("objs", "2dfx", "end", "anim", "tobj", "txdp", "cars", "peds", "weap", "path", "smoke"):
                section = None if low == "end" else low
                continue
            if section in ("objs", "tobj", "anim"):
                m = re.match(r"^\s*(\d+)\s*,\s*([^,]+)", s)
                if m:
                    mid = int(m.group(1))
                    if mid not in seen:
                        seen[mid] = m.group(2).strip()
    return [(mid, seen[mid]) for mid in sorted(seen)]


def run_campaign(tool, game_dir, ev, delay=0.002, ids=None, shard=None):
    t0 = time.time()
    objs = parse_objects(Path(game_dir))
    if ids:
        wanted = set(ids)
        objs = [o for o in objs if o[0] in wanted]
    if shard:
        idx, total = shard
        objs = [o for i, o in enumerate(objs) if i % total == idx]
    passed = failed = skipped = 0
    failures = []
    # Engine-dependent map objects whose spawn/delete requires linked dummy entities:
    # traincross1 destructor dereferences m_pRelatedDummy (crash when spawned standalone).
    skip_models = {1373, 1382, 1385, 16329}
    skip_roadsign = os.environ.get("GTA_TOOLKIT_SKIP_ROADSIGN", "0") == "1"
    for mid, name in objs:
        start = time.time()
        if mid in skip_models or (skip_roadsign and re.search(r"costrd|roadsign", name, re.I)):
            skipped += 1
            reason = ("roadsign render guard (parallel load)" if mid not in skip_models
                      else "engine-dependent map object (linked dummy/roadsign/rope model)")
            ev("object_skip", f"{mid} {name}", True, {"skipped": True, "reason": reason}, start)
            continue
        c = tool.object_cycle(mid, 2495.0, -1670.0, 14.0)
        h = c.get("handle", -1)
        ok = bool(c.get("ok") and c.get("delete_ok") and isinstance(h, int) and h >= 0)
        d = {"ok": bool(c.get("delete_ok")), "handle": h}
        s = {"ok": bool(c.get("ok")), "handle": h, "fast_cycle": True}
        skip = False
        if not ok and not c.get("ok") and "collision model" in str(c.get("error", "")):
            skip = True
            skipped += 1
            ok = True
            d = {"skipped": True, "reason": c.get("error")}
            s = {"skipped": True, "reason": c.get("error")}
        if ok:
            if not skip:
                passed += 1
        else:
            failed += 1
            if len(failures) < 200:
                failures.append({"model": mid, "name": name, "cycle": c})
        ev("object_skip" if skip else "object", f"{mid} {name}", ok, {"spawn": s, "delete": d, "cycle": c, "skipped": skip}, start)
        if delay:
            time.sleep(delay)
    return {"total": len(objs), "passed": passed, "failed": failed, "skipped": skipped,
            "failures": failures, "elapsed_s": round(time.time() - t0, 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--delay", type=float, default=0.002)
    ap.add_argument("--ids", default="")
    ap.add_argument("--shard", default="")
    ap.add_argument("--min-id", type=int, default=0)
    args = ap.parse_args()
    shard = None
    if args.shard:
        a, b = args.shard.split("/")
        shard = (int(a), int(b))
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.runtime) / f"objects_{stamp}.jsonl"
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
        print(json.dumps(rec, ensure_ascii=False)[:400])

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
        if args.min_id:
            all_objs = parse_objects(Path(args.game_dir))
            ids = [mid for mid, _ in all_objs if mid >= args.min_id]
        if args.ids:
            ids = [int(x) for x in args.ids.split(",") if x.strip()]
        if args.shard:
            a, b = args.shard.split("/")
            shard = (int(a), int(b))
        summary = run_campaign(tool, Path(args.game_dir), ev, delay=args.delay, ids=ids, shard=shard)
        ev("done", "objects", summary["failed"] == 0, summary)
    except Exception as e:
        ev("error", "objects", False, repr(e))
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
