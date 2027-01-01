#!/usr/bin/env python3
"""Timed campaign: extract and play every cutscene ANPK animation from anim/cuts.img.

Each IFP entry is loaded into CAnimManager through RwStreamOpen + LoadAnimFile, every actor animation in
its ANPK NAME chunks is played on a spawned ped via TASK_PLAY_ANIM, then the ped tasks are cleared and the
temporary block is removed with RemoveLastAnimFile so the 148 cutscene blocks stay within the block arrays.
"""
from __future__ import annotations

import argparse, json, os, re, struct, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt

DEFAULT_DLL = Path(os.environ.get("GTA_TOOLKIT_DLL", str(Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll")))
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(Path(__file__).resolve().parents[2] / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))


def dgan_has_bad_times(data: bytes) -> bool:
    # ANPK DGAN side: nested INFO then CPAN(ANIM + KRT? keyframes). Out-of-order key times make the game's
    # CAnimBlendNode::NextKeyFrame loop forever in a looped animation, so those get loop=0.
    pos = 0
    while pos + 8 <= len(data):
        tag = data[pos:pos + 4]
        sz = struct.unpack_from("<I", data, pos + 4)[0]
        pos += 8 + ((sz + 3) & ~3)
        if tag == b"INFO":
            break
    while pos + 8 <= len(data):
        tag = data[pos:pos + 4]
        sz = struct.unpack_from("<I", data, pos + 4)[0]
        a = pos + 8
        if tag == b"CPAN" and a + 8 <= len(data) and data[a:a + 4] == b"ANIM":
            anim_sz = struct.unpack_from("<I", data, a + 4)[0]
            frames = struct.unpack_from("<I", data, a + 8 + 28)[0] if a + 8 + 32 <= len(data) else 0
            keys = a + 8 + ((anim_sz + 3) & ~3)
            # Single-frame / zero-duration cutscene clips can loop forever in NextKeyFrame when looped.
            if frames == 1:
                return True
            if frames and keys + 8 <= len(data):
                ktag = data[keys:keys + 4]
                has_t = len(ktag) > 2 and ktag[2] == ord("T")
                has_s = len(ktag) > 3 and ktag[3] == ord("S")
                stride = 4 * (5 + (3 if has_t else 0) + (3 if has_s else 0))
                if keys + 8 + frames * stride <= len(data):
                    prev = -1e30
                    t_off = 4 * (4 + (3 if has_t else 0) + (3 if has_s else 0))
                    for i in range(frames):
                        tm = struct.unpack_from("<f", data, keys + 8 + i * stride + t_off)[0]
                        if tm < prev - 1e-7:
                            return True
                        prev = tm
        pos += 8 + ((sz + 3) & ~3)
    return False


def collect_cutscene_catalog(game_dir: Path, cache_dir: Path):
    img = game_dir / "anim" / "cuts.img"
    b = img.read_bytes()
    if b[:4] != b"VER2":
        raise ValueError("cuts.img is not VER2")
    n = struct.unpack_from("<I", b, 4)[0]
    cache_dir.mkdir(parents=True, exist_ok=True)
    catalog = []
    for i in range(n):
        off, size = struct.unpack_from("<II", b, 8 + i * 32)
        name = b[16 + i * 32:40 + i * 32].split(b"\0")[0].decode("ascii", "ignore")
        if not name.lower().endswith(".ifp"):
            continue
        raw = b[off * 2048:(off + size) * 2048]
        if raw[:4] != b"ANPK":
            continue
        end = min(len(raw), struct.unpack_from("<I", raw, 4)[0] + 8)
        pos = 8
        if raw[pos:pos + 4] != b"INFO":
            continue
        sz = struct.unpack_from("<I", raw, pos + 4)[0]
        data = pos + 8
        num = struct.unpack_from("<I", raw, data)[0]
        block = raw[data + 4:data + sz].split(b"\0")[0].decode("ascii", "ignore")
        pos = data + ((sz + 3) & ~3)
        names = []
        bads = []
        pending_name = False
        while pos + 8 <= end:
            tag = raw[pos:pos + 4]
            sz = struct.unpack_from("<I", raw, pos + 4)[0]
            data = pos + 8
            if data + sz > end:
                break
            if tag == b"NAME":
                names.append(raw[data:data + sz].split(b"\0")[0].decode("ascii", "ignore"))
                pending_name = True
            elif tag == b"DGAN" and pending_name:
                bads.append(dgan_has_bad_times(raw[data:data + sz]))
                pending_name = False
            pos = data + ((sz + 3) & ~3)
        if len(names) != num:
            raise ValueError(f"{name}: INFO count {num} != NAME chunks {len(names)}")
        loops = [0 if (i < len(bads) and bads[i]) else 1 for i in range(len(names))]
        out = cache_dir / name
        if not out.exists() or out.stat().st_size != len(raw):
            out.write_bytes(raw)
        catalog.append({"entry": name, "block": block, "num_anims": num, "names": names,
                        "loops": loops, "path": str(out)})
    return catalog


def run_catalog(tool, catalog, ev, delay=0.015, shard=None, start_index=0, limit_blocks=0, limit_anims=0):
    t0 = time.time()
    selected = []
    for gi, item in enumerate(catalog):
        if gi < start_index:
            continue
        if shard:
            idx, total = shard
            if gi % total != idx:
                continue
        selected.append((gi, item))
    if limit_blocks > 0:
        selected = selected[:limit_blocks]
    span = tool.spawn_ped(4, 7, 2495.0, -1660.0, 14.0)
    handle = span.get("handle", -1)
    if not (span.get("ok") and isinstance(handle, int) and handle >= 0):
        return {"total": 0, "passed": 0, "failed": 1, "failures": [{"stage": "spawn", "result": span}],
                "elapsed_s": round(time.time() - t0, 3)}
    passed = failed = blocks_loaded = 0
    anims_attempted = 0
    failures = []
    ev("spawn_ped", "MALE01", True, {"handle": handle}, time.time())
    for gi, item in selected:
        block = item["block"]
        start = time.time()
        lr = tool.load_ifp_file(item["path"], block)
        ok_load = bool(lr.get("ok") and lr.get("loaded"))
        if ok_load:
            blocks_loaded += 1
        ev("ifp_load", f"{gi} {item['entry']} {block}", ok_load, lr, start)
        if not ok_load:
            failed += 1
            failures.append({"block": block, "entry": item["entry"], "stage": "load", "result": lr})
            break
        names = item["names"]
        if limit_anims > 0:
            names = names[:limit_anims]
        loops = item.get("loops") or []
        for ai, anim in enumerate(names):
            anims_attempted += 1
            st0 = time.time()
            anim_loop = loops[ai] if ai < len(loops) else 1
            r = tool.play_anim(handle, anim, block, delta=4.0, loop=anim_loop)
            time.sleep(delay)
            st = tool.state()
            ok = bool(r.get("ok") and st.get("ok") and st.get("player"))
            if ok:
                passed += 1
            else:
                failed += 1
                if len(failures) < 200:
                    failures.append({"block": block, "anim": anim, "play": r, "state_ok": st.get("ok")})
            ev("cutscene_anim", f"{block}/{anim}", ok, {"play": r, "state_ok": st.get("ok")}, st0)
            if not ok:
                break
        if failed:
            break
        # Clear the ped's animation task before freeing the temporary block hierarchies.
        cb = gt.ScriptBuilder().op(0x0687).i(int(handle))
        cr = tool.script(cb)
        time.sleep(0.08)
        ur = tool.unload_last_anim_file()
        time.sleep(0.05)
        alive = bool(tool.state().get("player"))
        ok_unload = bool(cr.get("ok") and ur.get("ok") and alive)
        ev("ifp_unload", f"{gi} {block}", ok_unload, {"clear": cr, "unload": ur, "alive": alive}, start)
        if not ok_unload:
            failed += 1
            failures.append({"block": block, "stage": "unload", "clear": cr, "unload": ur, "alive": alive})
            break
    try:
        tool.delete_ped(int(handle))
    except Exception:
        pass
    return {"total": passed + failed, "blocks": len(selected), "blocks_loaded": blocks_loaded,
            "anims_attempted": anims_attempted, "passed": passed, "failed": failed,
            "failures": failures, "elapsed_s": round(time.time() - t0, 3)}


def run_campaign(tool, game_dir, ev, delay=0.015, ids=None, shard=None):
    runtime = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(DEFAULT_RUNTIME)))
    catalog = collect_cutscene_catalog(Path(game_dir), runtime / "ifp_cache")
    return run_catalog(tool, catalog, ev, delay=delay, shard=shard)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--delay", type=float, default=0.015)
    ap.add_argument("--shard", default="")
    ap.add_argument("--start-index", type=int, default=0)
    ap.add_argument("--limit-blocks", type=int, default=0)
    ap.add_argument("--limit-anims", type=int, default=0)
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    runtime = Path(args.runtime)
    runtime.mkdir(parents=True, exist_ok=True)
    log_path = runtime / f"cutscene_anims_{stamp}.jsonl"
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

    shard = None
    if args.shard:
        a, b = args.shard.split("/")
        shard = (int(a), int(b))
    sa_path = Path(args.sa_ini)
    sa_backup = None
    pid = client = None
    summary = {}
    try:
        catalog = collect_cutscene_catalog(Path(args.game_dir), runtime / "ifp_cache")
        ev("catalog", "cuts.img", True, {"blocks": len(catalog), "anims": sum(x["num_anims"] for x in catalog)})
        if sa_path.exists():
            sa_backup = sa_path.read_text(encoding="utf-8")
            t = sa_backup
            for k, v in [("Resolution", "Resolution=800x600x32"), ("WindowMode", "WindowMode=windowed"),
                         ("SkipDeviceWindow", "SkipDeviceWindow=1"), ("SkipIntro", "SkipIntro=1")]:
                t = re.sub(rf"(?m)^{k}=.*$", v, t)
            sa_path.write_text(t, encoding="utf-8")
        gt.archive_crash_reports(sa_path, runtime)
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
        summary = run_catalog(tool, catalog, ev, args.delay, shard, args.start_index,
                              args.limit_blocks, args.limit_anims)
        ev("done", "cutscene_anims", summary["failed"] == 0, summary)
    except Exception as e:
        ev("error", "cutscene_anims", False, repr(e))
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
    return 0 if summary.get("failed") == 0 and summary.get("passed", 0) > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
