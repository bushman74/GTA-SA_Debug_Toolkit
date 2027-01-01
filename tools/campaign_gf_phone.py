#!/usr/bin/env python3
"""Timed campaign: natural girlfriend (MOB_GF) incoming-call ring, button-4 answer and phone animations.

Starts the real main-script girlfriend caller script MOB_GF after satisfying the same
GF_CHECK phone preconditions the game uses (phone idle, player on foot, no wanted/minigame,
cooldown elapsed), then waits for the ring prompt (global $1610 = 130 for girlfriend 0),
presses the mapped answer key (Tab -> LeftShoulder1 -> button 4), and checks that the main
script enters answer state ($1618=1), sets the answered-call bit ($061C bit 10), and plays
phone_in then phone_talk.  No OS input is used; sa.ini is restored and the process killed.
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
MOB_GF_REL = 0x2E885


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.runtime) / f"gf_phone_{stamp}.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    lf = log_path.open("a", encoding="utf-8")
    checks = []

    def ev(kind, name, ok=None, detail=None):
        rec = {"t": round(time.time(), 3), "kind": kind, "name": name}
        if ok is not None:
            rec["ok"] = bool(ok)
        if detail is not None:
            rec["detail"] = detail
        lf.write(json.dumps(rec, ensure_ascii=False) + "\n")
        lf.flush()
        print(json.dumps(rec, ensure_ascii=False)[:600], flush=True)

    def check(name, ok, detail=None):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        ev("check", name, bool(ok), detail)

    sa_path = Path(args.sa_ini)
    sa_backup = None
    pid = client = tool = None
    summary = {}
    try:
        if sa_path.exists():
            sa_backup = sa_path.read_text(encoding="utf-8")
            t = sa_backup
            for k, v in [("Resolution", "Resolution=800x600x32"), ("WindowMode", "WindowMode=windowed"),
                         ("SkipDeviceWindow", "SkipDeviceWindow=1"), ("SkipIntro", "SkipIntro=1"),
                         ("RendererNote", "RendererNote="), ("RendererStarting", "RendererStarting="),
                         ("CrashReportShown", "CrashReportShown="), ("MenuStyle", "MenuStyle=0")]:
                t = re.sub(rf"(?m)^{k}=.*$", v, t)
            sa_path.write_text(t, encoding="utf-8")
        last_err = None
        for attempt in range(3):
            pid = client = tool = None
            try:
                pid, port = gt.launch(Path(args.game_dir), Path(args.dll), args.port + attempt * 7, timeout=40)
                client = gt.Client(port=port, timeout=25)
                tool = gt.Tool(client)
                time.sleep(0.9)
                deadline = time.time() + 15
                while time.time() < deadline:
                    try:
                        ms = tool.menu_state()
                        if ms.get("active") and ms.get("textures_loaded"):
                            break
                    except Exception:
                        pass
                    time.sleep(0.2)
                tool.new_game()
                deadline = time.time() + 45
                while time.time() < deadline:
                    if (tool.state() or {}).get("player"):
                        break
                    time.sleep(0.25)
                else:
                    raise RuntimeError("player never became ready")
                tool.wait_freeplay()
                time.sleep(0.3)
                break
            except Exception as e:
                last_err = repr(e)
                if client:
                    try:
                        client.close()
                    except Exception:
                        pass
                if pid:
                    try:
                        gt.terminate_pid(pid)
                    except Exception:
                        pass
                time.sleep(1.0)
        else:
            raise RuntimeError("launch failed: " + str(last_err))

        def G(i):
            return (tool.script_global(i) or {}).get("int", 0)

        def SG(i, v):
            return tool.script_global(i, value=v)

        # Same GF_CHECK preconditions as main.scm's 0x184DF phone-availability subroutine.
        for k, v in [(0x0664, 0), (0x003C, 0), (0x00AC, 0), (0x17A4, 0), (0x0618, 0),
                     (0x02E0, 0), (0x1630, 0), (0x0614, 0), (0x061C, 0)]:
            SG(k, v)
        time.sleep(0.1)
        start = tool.start_main_script(MOB_GF_REL)
        time.sleep(0.25)
        names = [s.get("name") for s in (tool.active_scripts() or {}).get("scripts", [])]
        check("mob_gf_script_active", bool(start.get("ok") and any(n and n.lower() == "mob_gf" for n in names)),
              {"start": start, "active": names})
        ring = None
        deadline = time.time() + 8
        while time.time() < deadline:
            if 70 <= G(0x1610) <= 135:
                ring = {"caller_id": G(0x1610), "phone_flag": G(0x009C), "ring_ticks": G(0x1604)}
                break
            time.sleep(0.1)
        check("girlfriend_ring_prompt", bool(ring and ring["caller_id"] in (70, 130) and ring["phone_flag"] == 1), ring)

        tool.key_set("tab", 1)
        time.sleep(0.18)
        tool.key_clear()
        answered = {"state_1618": G(0x1618), "active_flag_1624": G(0x1624)}
        check("answer_button_sets_1618", answered["state_1618"] == 1, answered)

        seen = []
        talk = False
        deadline = time.time() + 5
        while time.time() < deadline:
            a = {n: bool(tool.anim_active(n, "ped").get("active")) for n in ("phone_in", "phone_talk")}
            if not seen or seen[-1] != a:
                seen.append(a)
            if a.get("phone_talk"):
                talk = True
                break
            time.sleep(0.1)
        check("phone_in_animation", any(x.get("phone_in") for x in seen), {"seen": seen})
        check("phone_talk_animation", talk, {"seen": seen})
        time.sleep(0.25)
        bit10 = bool(G(0x061C) & (1 << 10))
        check("answered_call_bit_061c_10", bit10, {"061c": G(0x061C), "state_1618": G(0x1618)})
        summary = {"checks": checks, "passed": sum(1 for c in checks if c["ok"]), "total": len(checks),
                   "log": str(log_path)}
        ev("done", "gf_phone", all(c["ok"] for c in checks), summary)
    except Exception as e:
        summary = {"error": repr(e), "checks": checks,
                   "passed": sum(1 for c in checks if c["ok"]), "total": len(checks), "log": str(log_path)}
        ev("error", "gf_phone", False, summary)
        import traceback
        traceback.print_exc()
    finally:
        try:
            if client:
                client.close()
        except Exception:
            pass
        if pid:
            try:
                gt.terminate_pid(pid)
            except Exception:
                pass
        time.sleep(0.5)
        if sa_backup is not None:
            sa_path.write_text(sa_backup, encoding="utf-8")
        lf.close()
    print(json.dumps({"passed": summary.get("passed", 0), "total": summary.get("total", 0),
                      "failed": [c["name"] for c in checks if not c["ok"]]}, ensure_ascii=False), flush=True)
    sys.exit(0 if checks and all(c["ok"] for c in checks) else 1)


if __name__ == "__main__":
    main()
