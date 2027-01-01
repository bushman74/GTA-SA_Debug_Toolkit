#!/usr/bin/env python3
"""Timed campaign: apply every clothes or haircut item from shopping.dat to CJ."""
from __future__ import annotations

import argparse, json, os, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt

DEFAULT_DLL = Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll"
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(Path(__file__).resolve().parents[2] / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))


def parse_items(game_dir: Path, section_name: str) -> list[tuple[str, str, int, str]]:
    path = Path(game_dir) / "data" / "shopping.dat"
    rows = []
    seen = set()
    section = None
    if not path.exists():
        return rows
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        low = line.lower()
        if low.startswith("section "):
            section = line.split(None, 1)[1].strip().lower()
            continue
        if section != section_name.lower():
            continue
        if low.startswith(("item", "type", "end")):
            continue
        cols = line.split()
        if len(cols) < 4:
            continue
        tex, tag, model, typetext = cols[0], cols[1], cols[2], cols[3]
        try:
            typ = int(typetext)
        except ValueError:
            continue
        if not tex or not model or tex == "-" or model == "-":
            continue
        key = (tex.lower(), model.lower(), typ)
        if key in seen:
            continue
        seen.add(key)
        rows.append((tex, model, typ, tag))
    return rows


def run_section(tool, game_dir, ev, section, delay=0.02, ids=None, shard=None):
    t0 = time.time()
    items = parse_items(Path(game_dir), section)
    if ids:
        wanted = set(ids)
        items = [it for i, it in enumerate(items) if i in wanted]
    if shard:
        idx, total = shard
        items = [it for i, it in enumerate(items) if i % total == idx]
    passed = failed = 0
    failures = []
    for tex, model, typ, tag in items:
        start = time.time()
        r = tool.clothes(tex, model, typ)
        if delay:
            time.sleep(delay)
        st = tool.state()
        p = st.get("player") or {}
        ok = bool(r.get("ok") and r.get("texture_stored") and r.get("model_stored") and p and p.get("model") == 0)
        if ok:
            passed += 1
        else:
            failed += 1
            if len(failures) < 100:
                failures.append({"texture": tex, "model": model, "type": typ, "tag": tag,
                                 "result": r, "player_model": p.get("model")})
        ev(section.lower(), f"{tex} {model} type={typ}", ok, {"result": r, "player_model": p.get("model")}, start)
    return {"total": len(items), "passed": passed, "failed": failed, "failures": failures,
            "elapsed_s": round(time.time() - t0, 3)}


def run_clothes(tool, game_dir, ev, delay=0.02, ids=None, shard=None):
    return run_section(tool, game_dir, ev, "Clothes", delay, ids, shard)


def run_haircuts(tool, game_dir, ev, delay=0.02, ids=None, shard=None):
    return run_section(tool, game_dir, ev, "Haircuts", delay, ids, shard)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--delay", type=float, default=0.02)
    ap.add_argument("--section", choices=["Clothes", "Haircuts"], default="Clothes")
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.runtime) / f"clothes_{args.section.lower()}_{stamp}.jsonl"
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
        fn = run_clothes if args.section == "Clothes" else run_haircuts
        summary = fn(tool, Path(args.game_dir), ev, delay=args.delay)
        ev("done", args.section.lower(), summary["failed"] == 0, summary)
    except Exception as e:
        ev("error", args.section.lower(), False, repr(e))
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
