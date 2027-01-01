#!/usr/bin/env python3
"""Timed campaign: camera photo capture saves a JPEG in the user Gallery folder.

Gives and selects weapon 43 (camera), triggers script TAKE_PHOTO 1, waits for the
PostEffects photo frame, verifies a new Gallery/gallery*.jpg with JPEG header appears
and the game stays responsive. Existing user photos are untouched; only newly created
test JPEGs are removed in finally. sa.ini restored and process killed.
"""
from __future__ import annotations

import argparse, json, os, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt

DEFAULT_DLL = Path(os.environ.get("GTA_TOOLKIT_DLL", str(Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll")))
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(Path(__file__).resolve().parents[2] / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.runtime) / f"photo_{stamp}.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    lf = log_path.open("a", encoding="utf-8")
    checks = []
    def ev(kind, name, ok=None, detail=None):
        rec = {"t": round(time.time(), 3), "kind": kind, "name": name}
        if ok is not None: rec["ok"] = bool(ok)
        if detail is not None: rec["detail"] = detail
        lf.write(json.dumps(rec, ensure_ascii=False) + "\n"); lf.flush()
        print(json.dumps(rec, ensure_ascii=False)[:600], flush=True)
    def check(name, ok, detail=None):
        checks.append({"name": name, "ok": bool(ok), "detail": detail}); ev("check", name, bool(ok), detail)
    sa_path = Path(args.sa_ini); gallery = sa_path.parent / "Gallery"
    existing = set(gallery.glob("*.jpg")) if gallery.exists() else set()
    created = []
    sa_backup = None; pid = client = tool = None; summary = {}
    try:
        if sa_path.exists():
            sa_backup = sa_path.read_text(encoding="utf-8"); t = sa_backup
            for k, v in [("Resolution", "Resolution=800x600x32"), ("WindowMode", "WindowMode=windowed"),
                         ("SkipDeviceWindow", "SkipDeviceWindow=1"), ("SkipIntro", "SkipIntro=1"),
                         ("RendererNote", "RendererNote="), ("RendererStarting", "RendererStarting="),
                         ("CrashReportShown", "CrashReportShown="), ("MenuStyle", "MenuStyle=0"),
                         ("SavePhotosToGallery", "SavePhotosToGallery=1")]:
                t = re.sub(rf"(?m)^{k}=.*$", v, t)
            sa_path.write_text(t, encoding="utf-8")
        gallery.mkdir(parents=True, exist_ok=True)
        last_err = None
        for attempt in range(2):
            pid = client = tool = None
            try:
                pid, port = gt.launch(Path(args.game_dir), Path(args.dll), args.port + attempt * 7, timeout=40)
                client = gt.Client(port=port, timeout=25); tool = gt.Tool(client); time.sleep(0.9)
                deadline = time.time() + 15
                while time.time() < deadline:
                    try:
                        ms = tool.menu_state()
                        if ms.get("active") and ms.get("textures_loaded"): break
                    except Exception: pass
                    time.sleep(0.2)
                tool.new_game()
                deadline = time.time() + 45
                while time.time() < deadline:
                    if (tool.state() or {}).get("player"): break
                    time.sleep(0.25)
                else: raise RuntimeError("player never became ready")
                tool.wait_freeplay(); time.sleep(0.3); break
            except Exception as e:
                last_err = repr(e)
                if client:
                    try: client.close()
                    except Exception: pass
                if pid:
                    try: gt.terminate_pid(pid)
                    except Exception: pass
                time.sleep(1.0)
        else: raise RuntimeError("launch failed: " + str(last_err))
        gw = tool.give_weapon(43, 50); sw = tool.select_weapon(43)
        time.sleep(0.2)
        st = tool.state().get("player") or {}
        wtype = (st.get("weapon") or {}).get("type")
        check("camera_weapon_selected", bool(gw.get("ok") and sw.get("ok") and wtype == 43),
              {"give": gw, "select": sw, "weapon_type": wtype})
        shot = tool.script(gt.ScriptBuilder().op(2590).i(1))
        jpg = None
        deadline = time.time() + 4.0
        while time.time() < deadline:
            time.sleep(0.15)
            for f in gallery.glob("*.jpg"):
                if f not in existing and f.stat().st_size > 500:
                    jpg = f; break
            if jpg: break
        created = [f for f in gallery.glob("*.jpg") if f not in existing]
        head = jpg.read_bytes()[:2] if jpg else b""
        ping = client.request("ping")
        check("photo_jpeg_written", bool(jpg and head == b"\xff\xd8" and jpg.stat().st_size > 1000),
              {"shot": shot, "file": str(jpg) if jpg else None, "size": jpg.stat().st_size if jpg else None,
               "jpeg_soi": head.hex(), "new_files": [f.name for f in created]})
        check("photo_game_alive", bool(ping.get("pong")), ping)
        summary = {"checks": checks, "passed": sum(1 for c in checks if c["ok"]), "total": len(checks), "log": str(log_path)}
        ev("done", "photo", all(c["ok"] for c in checks), summary)
    except Exception as e:
        import traceback
        summary = {"checks": checks, "error": repr(e), "passed": sum(1 for c in checks if c["ok"]), "total": len(checks), "log": str(log_path)}
        ev("error", "photo", False, {"error": repr(e), "traceback": traceback.format_exc()[-600:]})
    finally:
        if client:
            try: client.close()
            except Exception: pass
        if pid:
            try: gt.terminate_pid(pid)
            except Exception: pass
        time.sleep(0.5)
        for f in gallery.glob("*.jpg"):
            if f not in existing:
                try: f.unlink()
                except Exception: pass
        if sa_backup is not None:
            try: sa_path.write_text(sa_backup, encoding="utf-8")
            except Exception: pass
        lf.close()
    print(json.dumps({"passed": sum(1 for c in checks if c["ok"]), "total": len(checks),
                      "failed": [c["name"] for c in checks if not c["ok"]]}, ensure_ascii=False), flush=True)
    sys.exit(0 if checks and all(c["ok"] for c in checks) else 1)


if __name__ == "__main__":
    main()
