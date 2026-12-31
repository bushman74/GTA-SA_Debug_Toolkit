#!/usr/bin/env python3
"""Timed campaign: natural Las Venturas debt-collector phone call when player money is negative.

The main script's debt scheduler runs when city player-is-in ($1D28) is 3 (Las Venturas),
score <= -499 and the debt phase flags are clear; it sets caller id 54..61 and rings through
the real phone handler. This teleports to Las Venturas, drives money negative, waits for the
ring, answers with Tab (button 4) and checks phone_in/phone_talk and the call phase flag.
"""
from __future__ import annotations
import argparse, json, os, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
DEFAULT_DLL = Path(os.environ.get("GTA_TOOLKIT_DLL", str(Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll")))
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", "gta_sa"))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", Path.home() / "Documents" / "GTA San Andreas User Files" / "sa.ini"))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))

def main():
    ap = argparse.ArgumentParser()
    for k, d in [("--game-dir", DEFAULT_GAME), ("--dll", DEFAULT_DLL), ("--sa-ini", DEFAULT_SA_INI), ("--runtime", DEFAULT_RUNTIME)]:
        ap.add_argument(k, default=str(d))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S"); log_path = Path(args.runtime) / f"debt_call_{stamp}.jsonl"; log_path.parent.mkdir(parents=True, exist_ok=True)
    lf = log_path.open("a", encoding="utf-8"); checks = []
    def ev(kind, name, ok=None, detail=None):
        rec = {"t": round(time.time(), 3), "kind": kind, "name": name}
        if ok is not None: rec["ok"] = bool(ok)
        if detail is not None: rec["detail"] = detail
        lf.write(json.dumps(rec, ensure_ascii=False) + "\n"); lf.flush(); print(json.dumps(rec, ensure_ascii=False)[:600], flush=True)
    def check(name, ok, detail=None):
        checks.append({"name": name, "ok": bool(ok), "detail": detail}); ev("check", name, bool(ok), detail)
    sa_path = Path(args.sa_ini); sa_backup = None; pid = client = tool = None
    try:
        if sa_path.exists():
            sa_backup = sa_path.read_text(encoding="utf-8"); t = sa_backup
            for k, v in [("Resolution", "Resolution=800x600x32"), ("WindowMode", "WindowMode=windowed"),
                         ("SkipDeviceWindow", "SkipDeviceWindow=1"), ("SkipIntro", "SkipIntro=1"),
                         ("RendererNote", "RendererNote="), ("RendererStarting", "RendererStarting="),
                         ("CrashReportShown", "CrashReportShown="), ("MenuStyle", "MenuStyle=0")]:
                t = re.sub(rf"(?m)^{k}=.*$", v, t)
            sa_path.write_text(t, encoding="utf-8")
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
        def G(i): return (tool.script_global(i) or {}).get("int", 0)
        def SG(i, v): return tool.script_global(i, value=v)
        # Find a Las Venturas point where GET_CITY_PLAYER_IS_IN ($1D28) is 3.
        city = 0; city_pt = None
        for pt in [(2472.68, 2033.88, 10.83), (2366.74, 2071.02, 10.83), (2441.15, 2065.15, 10.85), (1872.24, 2072.07, 10.83)]:
            tool.teleport(*pt, 0); time.sleep(0.8)
            city = G(0x1D28)
            if city == 3:
                city_pt = list(pt); break
        check("las_venturas_city_index", bool(city == 3 and city_pt), {"city": city, "teleport": city_pt})
        for k, v in [(0x1580, 0), (0x1584, 0), (0x15FC, 0), (0x1600, 0), (0x1618, 0), (0x1604, 0), (0x1610, 0), (0x0664, 0), (0x003C, 0), (0x00AC, 0), (0x17A4, 0), (0x0618, 0), (0x1614, 1), (0x02E0, -200000)]:
            SG(k, v)
        tool.script(gt.ScriptBuilder().op(272).i(0)); time.sleep(0.2)  # CLEAR_WANTED_LEVEL 0
        tool.add_score(-61000); tool.set_health(100); time.sleep(0.3)
        ph_d = tool.state()['player']['handle']
        def C(code, *args):
            b = gt.ScriptBuilder().op(code)
            for a in args: b.i(a)
            return bool(tool.script(b).get('cond'))
        ev('conds', 'pre', None, {'is_player_playing': C(0x256, 0), 'can_start_mission': C(0x3EE, 0),
            'on_foot': C(0x44B, ph_d), 'gang_war': C(0xA03), 'wanted_gt_0': C(0x10F, 0, 0), 'wanted_gt_5_after': C(0x10F, 0, 5), 'clear_then': None,
            'minigame': C(0x9BE), 'g0c': G(0x000C), 'g8': G(0x0008), 'ped_state': (tool.state().get('player') or {}).get('ped_state')})
        st0 = tool.state().get("player") or {}
        money = st0.get("money")
        check("negative_money_debt", bool(money is not None and int(money) <= -499), {"money": money})
        caller = 0; deadline = time.time() + 12; last_t = 0; dbg = {}
        while time.time() < deadline:
            time.sleep(0.2)
            caller = G(0x1610)
            if time.time() - last_t > 2:
                last_t = time.time()
                dbg = {hex(k): G(k) for k in (0x0B24, 0x0008, 0x1D28, 0x0664, 0x003C, 0x00AC, 0x17A4, 0x0618, 0x1580, 0x1618, 0x1604, 0x1614, 0x009C, 0x02E8, 0x02E0, 0x15FC)}
                dbg['player'] = tool.state().get('player')
                ev("debt_poll", "state", None, dbg)
            if 54 <= caller <= 61 and G(0x1604) > 0:
                break
        check("debt_call_rings", bool(54 <= caller <= 61), {"caller_id": caller, "flag_1604": G(0x1604), "city": G(0x1D28), "money": (tool.state().get("player") or {}).get("money"), "globals": dbg})
        tool.key_set("tab", 1); time.sleep(0.18); tool.key_clear()
        seen = []
        deadline = time.time() + 5
        while time.time() < deadline:
            time.sleep(0.12)
            a = {n: bool(tool.anim_active(n, "ped").get("active")) for n in ("phone_in", "phone_talk")}
            if not seen or seen[-1] != a: seen.append(a)
            if a.get("phone_talk"): break
        check("debt_call_answer_phone", any(x.get("phone_in") for x in seen) and any(x.get("phone_talk") for x in seen),
              {"seen": seen, "state_1618": G(0x1618), "phase_1580": G(0x1580)})
        summary = {"checks": checks, "passed": sum(1 for c in checks if c["ok"]), "total": len(checks), "log": str(log_path)}
        ev("done", "debt_call", all(c["ok"] for c in checks), summary)
    except Exception as e:
        import traceback
        ev("error", "debt_call", False, {"error": repr(e), "traceback": traceback.format_exc()[-600:]})
    finally:
        if client:
            try: client.close()
            except Exception: pass
        if pid:
            try: gt.terminate_pid(pid)
            except Exception: pass
        time.sleep(0.5)
        if sa_backup is not None:
            try: sa_path.write_text(sa_backup, encoding="utf-8")
            except Exception: pass
        lf.close()
    print(json.dumps({"passed": sum(1 for c in checks if c["ok"]), "total": len(checks),
                      "failed": [c["name"] for c in checks if not c["ok"]]}, ensure_ascii=False), flush=True)
    sys.exit(0 if checks and all(c["ok"] for c in checks) else 1)

if __name__ == "__main__":
    main()
