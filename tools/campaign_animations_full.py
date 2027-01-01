#!/usr/bin/env python3
"""Timed campaign: parse all IFP animation blocks and play every animation name through the game VM."""
from __future__ import annotations

import argparse, json, os, re, struct, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt

DEFAULT_DLL = Path(os.environ.get("GTA_TOOLKIT_DLL", str(Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll")))
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(Path(__file__).resolve().parents[2] / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))


def parse_ifp(data: bytes):
    if len(data) < 36 or data[:4] not in (b"ANP2", b"ANP3"):
        return None, []
    anp3 = data[:4] == b"ANP3"
    block = data[8:32].split(b"\0")[0].decode("ascii", "ignore")
    n = struct.unpack_from("<I", data, 32)[0]
    pos = 36
    names = []
    try:
        for _ in range(n):
            if pos + 24 > len(data):
                break
            name = data[pos:pos + 24].split(b"\0")[0].decode("ascii", "ignore")
            pos += 24
            if anp3:
                if pos + 12 > len(data):
                    break
                nodes, _alloc, flags = struct.unpack_from("<III", data, pos)
                pos += 12
            else:
                if pos + 4 > len(data):
                    break
                nodes = struct.unpack_from("<I", data, pos)[0]
                pos += 4
                alloc = flags = 0
            names.append(name)
            for _j in range(nodes):
                if pos + 36 > len(data):
                    raise ValueError("truncated node")
                pos += 24
                typ, nkeys, _bone = struct.unpack_from("<III", data, pos)
                pos += 12
                if typ == 1:
                    pos += nkeys * 20
                elif typ == 2:
                    pos += nkeys * 32
                elif typ == 3:
                    pos += nkeys * 10
                elif typ == 4:
                    pos += nkeys * 16
                else:
                    raise ValueError(f"unknown key type {typ}")
    except Exception:
        pass
    return block, names


def collect_catalog(game_dir: Path):
    base = Path(game_dir) / "anim"
    out = []
    ped = base / "ped.ifp"
    if ped.exists():
        block, names = parse_ifp(ped.read_bytes())
        if block:
            out.append((block, names))
    img = base / "anim.img"
    if img.exists():
        b = img.read_bytes()
        n = struct.unpack_from("<I", b, 4)[0]
        for i in range(n):
            off, size = struct.unpack_from("<II", b, 8 + i * 32)
            block, names = parse_ifp(b[off * 2048:(off + size) * 2048])
            if block and names:
                out.append((block, names))
    return out


def run_campaign(tool, game_dir, ev, delay=0.015, ids=None, shard=None):
    t0 = time.time()
    catalog = collect_catalog(Path(game_dir))
    span = tool.spawn_ped(4, 7, 2495.0, -1660.0, 14.0)
    handle = span.get("handle", -1)
    if not (span.get("ok") and isinstance(handle, int) and handle >= 0):
        return {"total": 0, "passed": 0, "failed": 1, "failures": [{"stage": "spawn", "result": span}],
                "elapsed_s": round(time.time() - t0, 3)}
    passed = failed = 0
    failures = []
    for gi, (block, names) in enumerate(catalog):
        if shard:
            idx, total = shard
            if gi % total != idx:
                continue
        lr = tool.load_anim_block(block)
        block_loaded = bool(lr.get("ok") and lr.get("loaded"))
        for anim in names:
            start = time.time()
            r = tool.play_anim(handle, anim, block, delta=4.0, loop=1) if block_loaded else lr
            time.sleep(delay)
            st = tool.state()
            ok = bool(block_loaded and r.get("ok") and st.get("player"))
            if ok:
                passed += 1
            else:
                failed += 1
                if len(failures) < 200:
                    failures.append({"block": block, "anim": anim, "load": lr, "play": r})
            ev("animation", f"{block}/{anim}", ok, {"load": lr, "play": r}, start)
    tool.delete_ped(handle)
    return {"total": passed + failed, "passed": passed, "failed": failed, "blocks": len(catalog),
            "failures": failures, "elapsed_s": round(time.time() - t0, 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--delay", type=float, default=0.015)
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.runtime) / f"animations_full_{stamp}.jsonl"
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
        ev("done", "animations_full", summary["failed"] == 0, summary)
    except Exception as e:
        ev("error", "animations_full", False, repr(e))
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
