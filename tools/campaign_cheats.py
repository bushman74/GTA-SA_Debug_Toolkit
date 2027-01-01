#!/usr/bin/env python3
"""Timed campaign: invoke every CCheat effect slot 0..91 and log player survival/state."""
from __future__ import annotations

import argparse, json, os, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt

DEFAULT_DLL = Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll"
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(Path(__file__).resolve().parents[2] / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))

# Cheat code labels from the game's CheatKeys table; slots without a text have None.
CHEATS = {
 0: "THUGSARMOURY", 1: "PROFESSIONALSKIT", 2: "NUTTERSTOYS", 3: "INEEDSOMEHELP",
 4: "TURNUPTHEHEAT", 5: "TURNDOWNTHEHEAT", 6: "PLEASANTLYWARM", 7: "TOODAMNHOT",
 8: "DULLDULLDAY", 9: "STAYINANDWATCHTV", 10: "CANTSEEWHEREIMGOING", 11: "TIMEJUSTFLIESBY",
 12: "SPEEDITUP", 13: "SLOWITDOWN", 14: "ROUGHNEIGHBOURHOOD", 15: "STOPPICKINGONME",
 16: "SURROUNDEDBYNUTTERS", 17: "TIMETOKICKASS", 18: "OLDSPEEDDEMON", 20: "NOTFORPUBLICROADS",
 21: "JUSTTRYANDSTOPME", 22: "WHERESTHEFUNERAL", 23: "CELEBRITYSTATUS", 24: "TRUEGRIME",
 25: "18HOLES", 26: "ALLCARSGOBOOM", 27: "WHEELSONLYPLEASE", 28: "STICKLIKEGLUE",
 29: "GOODBYECRUELWORLD", 30: "DONTTRYANDSTOPME", 31: "ALLDRIVERSARECRIMINALS",
 32: "PINKISTHENEWCOOL", 33: "SOLONGASITSBLACK", 35: "FLYINGFISH", 36: "WHOATEALLTHEPIES",
 37: "BUFFMEUP", 38: "LEANANDMEAN", 39: "BLUESUEDESHOES", 40: "ATTACKOFTHEVILLAGEPEOPLE",
 41: "LIFESABEACH", 42: "ONLYHOMIESALLOWED", 43: "BETTERSTAYINDOORS", 44: "NINJATOWN",
 45: "LOVECONQUERSALL", 46: "EVERYONEISPOOR", 47: "EVERYONEISRICH", 48: "CHITTYCHITTYBANGBANG",
 49: "CJPHONEHOME", 50: "JUMPJET", 51: "IWANTTOHOVER", 52: "TOUCHMYCARYOUDIE",
 53: "SPEEDFREAK", 54: "BUBBLECARS", 55: "NIGHTPROWLER", 56: "DONTBRINGONTHENIGHT",
 57: "SCOTTISHSUMMER", 58: "SANDINMYEARS", 60: "KANGAROO", 61: "NOONECANHURTME",
 62: "MANFROMATLANTIS", 63: "LETSGOBASEJUMPING", 64: "ROCKETMAN", 65: "IDOASIPLEASE",
 66: "BRINGITON", 67: "STINGLIKEABEE", 68: "IAMNEVERHUNGRY", 69: "STATEOFEMERGENCY",
 70: "CRAZYTOWN", 71: "TAKEACHILLPILL", 72: "FULLCLIP", 73: "IWANNADRIVEBY",
 74: "GHOSTTOWN", 75: "HICKSVILLE", 76: "WANNABEINMYGANG", 77: "NOONECANSTOPUS",
 78: "ROCKETMAYHEM", 79: "WORSHIPME", 80: "HELLOLADIES", 81: "ICANGOALLNIGHT",
 82: "PROFESSIONALKILLER", 83: "NATURALTALENT", 84: "OHDUDE", 85: "FOURWHEELFUN",
 86: "HITTHEROADJACK", 87: "ITSALLBULL", 88: "FLYINGTOSTUNT", 89: "MONSTERMASH",
}


def run_campaign(tool, game_dir, ev, delay=0.05, ids=None, shard=None):
    t0 = time.time()
    slots = list(range(92))
    if ids:
        wanted = set(ids)
        slots = [s for s in slots if s in wanted]
    if shard:
        idx, total = shard
        slots = [s for i, s in enumerate(slots) if i % total == idx]
    passed = failed = 0
    failures = []
    for slot in slots:
        start = time.time()
        r = tool.cheat(slot)
        if delay:
            time.sleep(delay)
        st = tool.state()
        p = st.get("player") or {}
        alive = bool(st.get("ok") and p)
        ok = bool(r.get("ok") and alive)
        if ok:
            passed += 1
        else:
            failed += 1
            failures.append({"slot": slot, "code": CHEATS.get(slot), "result": r, "player": p})
        ev("cheat", f"{slot} {CHEATS.get(slot, '(none)')}", ok,
           {"result": r, "health": p.get("health"), "money": p.get("money"), "vehicle": p.get("vehicle")}, start)
        if alive and (p.get("health") or 0) < 1:
            tool.set_health(100)
    return {"total": len(slots), "passed": passed, "failed": failed, "failures": failures,
            "elapsed_s": round(time.time() - t0, 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--delay", type=float, default=0.05)
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.runtime) / f"cheats_{stamp}.jsonl"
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
        ev("done", "cheats", summary["failed"] == 0, summary)
    except Exception as e:
        ev("error", "cheats", False, repr(e))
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
