#!/usr/bin/env python3
"""Timed campaign: exercise every registered script brain (CScriptsForBrains).

Type 0/2 ped brains spawn their linked ped model, type 1/4 object brains spawn the
linked object model, and type 3/5 code-ped/attractor brains start on the player.
Every start is checked for process survival, active-script observation and cleanup.
"""
from __future__ import annotations

import argparse, json, os, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt

DEFAULT_DLL = Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll"
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(Path(__file__).resolve().parents[2] / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))


def run_campaign(tool, ev, delay=0.2):
    t0 = time.time()
    for s in tool.streamed_list().get("scripts", []):
        tool.load_streamed_script(name=s.get("name", ""))
    bl = tool.brain_list()
    brains = bl.get("brains", [])
    ev("brain_list", "brains", bool(bl.get("ok")), {"count": len(brains)})
    passed = failed = active_seen = 0
    failures = []
    for b in brains:
        start_t = time.time()
        idx = b.get("index", -1)
        typ = b.get("type", -1)
        script = b.get("script", "")
        model = b.get("ped_model", 0)
        before = {x.get("ptr") for x in tool.active_scripts().get("scripts", [])}
        r = {}
        new = []
        entity_handle = None
        entity_kind = None
        try:
            if typ in (0, 2) and model > 0:
                r = tool.start_brain(index=idx, model=model)
                entity_handle = r.get("ped_handle")
                entity_kind = "ped"
            elif typ in (1, 4) and model > 0:
                r = tool.start_brain(index=idx, model=model)
                entity_handle = r.get("object_handle")
                entity_kind = "object"
            elif typ in (3, 5):
                r = tool.start_brain(index=idx, attractor=0)
            else:
                r = {"ok": False, "error": f"unsupported brain type {typ} model {model}"}
            started = bool(r.get("ok"))
            time.sleep(delay)
            st = tool.state()
            alive = bool(st.get("ok") and st.get("player"))
            after = tool.active_scripts().get("scripts", [])
            new = [x for x in after if x.get("ptr") not in before]
            if new:
                active_seen += 1
            if new:
                tool.stop_streamed_script(name=script)
            cleanup_ok = True
            if entity_handle is not None:
                if entity_kind == "ped":
                    dc = tool.delete_ped(int(entity_handle))
                else:
                    dc = tool.delete_object(int(entity_handle))
                cleanup_ok = bool(dc.get("ok"))
            ok = started and alive and cleanup_ok
            if ok:
                passed += 1
            else:
                failed += 1
                failures.append({"index": idx, "type": typ, "script": script, "start": r,
                                 "alive": alive, "cleanup_ok": cleanup_ok, "new": new})
            ev("brain", f"{idx} {script} type={typ} model={model}", ok,
               {"start": r, "active_seen": bool(new), "new_scripts": new, "alive": alive,
                "cleanup_ok": cleanup_ok, "brain": b}, start_t)
        except Exception as e:
            failed += 1
            failures.append({"index": idx, "type": typ, "script": script, "error": repr(e)})
            ev("brain", f"{idx} {script} type={typ} model={model}", False, {"error": repr(e), "brain": b}, start_t)
            break
        time.sleep(0.05)
    return {"total": len(brains), "passed": passed, "failed": failed, "active_seen": active_seen,
            "failures": failures, "elapsed_s": round(time.time() - t0, 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--delay", type=float, default=0.2)
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.runtime) / f"brains_{stamp}.jsonl"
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
        gt.archive_crash_reports(sa_path, Path(args.runtime))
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
        summary = run_campaign(tool, ev, args.delay)
        ev("done", "brains", summary["failed"] == 0, summary)
    except Exception as e:
        ev("error", "brains", False, repr(e))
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
