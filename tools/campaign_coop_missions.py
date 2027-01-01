#!/usr/bin/env python3
"""SA:COOP two-client side-mission and mission-marker teleport verification.

External optional test using the test-only coop64_test.dll on host (test_game_x64_v050) and partner
(test_game_x64_v050_b). Modes:
  side   - host starts Taxi (TAXIODD), offers it to partner, partner accepts and joins; host owns
           the shared side activity and partner is brought into the host's taxi.
  marker - partner stands at a story contact marker; host sees the "waiting at mission marker"
           prompt with teleport hint and answers Y; host is moved to the partner's marker.

The synthetic new game in this harness skips the intro before main.scm's FLOW thread starts, so
after trying the real ShockButtonR input the side mode falls back to LOAD_AND_LAUNCH_MISSION_INTERNAL
(0x0417) for TAXIODD, which is the same script main.scm launches. Both modes restore coop.ini and
sa.ini, terminate all launched processes and reject pre-existing gta_sa processes.
"""
from __future__ import annotations

import argparse, json, os, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import campaign_coop_voice as cv

ROOT = Path(os.environ.get("GTA_TOOLKIT_WORKSPACE", str(Path(__file__).resolve().parent.parent.parent)))
HOST_DIR = Path(os.environ.get("GTA_TOOLKIT_COOP_HOST_DIR", str(ROOT / "test_game_x64_v050")))
PARTNER_DIR = Path(os.environ.get("GTA_TOOLKIT_COOP_PARTNER_DIR", str(ROOT / "test_game_x64_v050_b")))
INJECTOR = Path(os.environ.get("GTA_TOOLKIT_COOP_INJECTOR", str(ROOT / "repos" / "sa_coop" / "dist" / "SA-COOP" / "SA-COOP-x64.exe")))
SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(ROOT / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))


def wait_host_port(port: int, timeout: float = 30.0):
    end = time.time() + timeout
    while time.time() < end and not cv.port_open(port):
        cv.accept_device_dialogs(); time.sleep(.3)


def configure_pair():
    sa_backup = SA_INI.read_text(encoding="utf-8") if SA_INI.exists() else None
    inis = {}
    for d in (HOST_DIR, PARTNER_DIR):
        p = d / "coop" / "coop.ini"
        inis[p] = p.read_text(encoding="utf-8", errors="ignore") if p.exists() else None
    if sa_backup is not None:
        t = sa_backup
        for k, v in [("Resolution", "Resolution=800x600x32"), ("WindowMode", "WindowMode=windowed"),
                     ("SkipDeviceWindow", "SkipDeviceWindow=1"), ("SkipIntro", "SkipIntro=1"),
                     ("RendererNote", "RendererNote="), ("RendererStarting", "RendererStarting="),
                     ("CrashReportShown", "CrashReportShown="), ("MenuStyle", "MenuStyle=0")]:
            t = re.sub(rf"(?m)^{k}=.*$", v, t)
        SA_INI.write_text(t, encoding="utf-8")
    host_ini = HOST_DIR / "coop" / "coop.ini"
    if host_ini.exists():
        t = re.sub(r"(?m)^auto_connect\s*=.*$", "auto_connect = 1", inis[host_ini])
        t = re.sub(r"(?m)^mode\s*=.*$", "mode = host", t)
        t = re.sub(r"(?m)^port\s*=.*$", "port = 7788", t)
        host_ini.write_text(t, encoding="utf-8")
    part_ini = PARTNER_DIR / "coop" / "coop.ini"
    if part_ini.exists():
        t = re.sub(r"(?m)^auto_connect\s*=.*$", "auto_connect = 1", inis[part_ini])
        t = re.sub(r"(?m)^mode\s*=.*$", "mode = join", t)
        t = re.sub(r"(?m)^host\s*=.*$", "host = 127.0.0.1", t)
        t = re.sub(r"(?m)^port\s*=.*$", "port = 7788", t)
        t = re.sub(r"(?m)^password\s*=.*$", "password = ", t)
        part_ini.write_text(t, encoding="utf-8")
    return sa_backup, inis


def launch_pair(ev):
    if cv.gta_pids():
        raise RuntimeError(f"stale gta_sa processes present: {sorted(cv.gta_pids())}")
    if cv.port_open(7788):
        raise RuntimeError("port 7788 already open before launch")
    host = cv.Peer("host", HOST_DIR, INJECTOR, HOST_DIR / "coop64_test.dll", ev)
    wait_host_port(7788)
    ping = None
    end = time.time() + 55
    while time.time() < end:
        cv.accept_device_dialogs(); ping = host.request("ping", timeout=1.2)
        if ping.get("pong"): break
        time.sleep(.25)
    if not (ping and ping.get("pong")):
        raise RuntimeError("host testbot did not answer")
    hs = {}
    end = time.time() + 50
    while time.time() < end:
        cv.accept_device_dialogs(); hs = cv.data(host.request("state"))
        if hs.get("online") and hs.get("player_ready"): break
        time.sleep(.4)
    if not hs.get("player_ready"):
        host.request("new_game")
        end = time.time() + 35
        while time.time() < end:
            cv.accept_device_dialogs(); hs = cv.data(host.request("state"))
            if hs.get("online") and hs.get("player_ready"): break
            time.sleep(.4)
    if not hs.get("player_ready"):
        raise RuntimeError("host never became ready")
    time.sleep(3.0)
    end = time.time() + 25
    while time.time() < end:
        hs = cv.data(host.request("state", timeout=3.0))
        if hs.get("in_prologue") or hs.get("on_mission"):
            host.request("skip_prologue"); time.sleep(.6)
        elif hs.get("player_ready") and not hs.get("on_mission"):
            break
        else:
            time.sleep(.4)
    partner = cv.Peer("partner", PARTNER_DIR, INJECTOR, PARTNER_DIR / "coop64_test.dll", ev)
    end = time.time() + 55; pp = None
    while time.time() < end:
        cv.accept_device_dialogs(); pp = partner.request("ping", timeout=1.2)
        if pp.get("pong"): break
        time.sleep(.25)
    if not (pp and pp.get("pong")):
        raise RuntimeError("partner testbot did not answer")
    ps = {}; hs = {}
    end = time.time() + 70
    while time.time() < end:
        cv.accept_device_dialogs()
        try:
            ps = cv.data(partner.request("state", timeout=3.0))
            hs = cv.data(host.request("state", timeout=3.0))
        except Exception:
            pass
        if ps.get("player_ready") and ps.get("in_game") and ps.get("in_host_world") and ps.get("in_shared_world"):
            break
        if ps.get("can_load_anyway"):
            partner.request("load_anyway")
        time.sleep(.5)
    if not (ps.get("player_ready") and ps.get("in_host_world") and ps.get("in_shared_world")):
        raise RuntimeError("partner did not join host's shared world")
    ev("ready", "pair", True, {"host": {k: hs.get(k) for k in ("online", "my_id", "peers", "in_host_world", "in_shared_world")},
                               "partner": {k: ps.get(k) for k in ("online", "my_id", "peers", "in_host_world", "in_shared_world")}})
    return host, partner, hs, ps


def side_run(host, partner, hs, ps, ev):
    res = {"steps": {}}
    pid_host = int(hs.get("my_id", 0)); pid_partner = int(ps.get("my_id", 1))
    def rec(name, obj):
        res["steps"][name] = obj
        ev("step", name, None, obj)
    for peer in (host, partner):
        for g in (1636, 1560, 724, 592, 728, 636, 660, 640):
            peer.request(f"script_global index={g} value=0")
    time.sleep(.3)
    rec("globals_after_clear", {str(g): host.request(f"script_global index={g}") for g in (1636, 1560, 724, 592, 728, 636, 660, 640)})
    x, y, z = float(hs.get("x", 2488)), float(hs.get("y", -1668)), float(hs.get("z", 13.3))
    spawn = host.request(f"spawn_vehicle 420 {x + 2.0} {y} {z + 0.5}")
    rec("spawn_taxi", spawn)
    taxi = int((spawn or {}).get("handle", -1))
    rec("warp", host.request(f"warp_vehicle {taxi}"))
    time.sleep(.8)
    rec("host_before_press", {k: cv.data(host.request("state")).get(k) for k in ("side_leading", "side_leader", "side_call_open", "side_call_text", "in_vehicle", "veh_model", "controls_disabled", "on_mission")})
    host.request("pad_set ShockButtonR=255"); time.sleep(.7); host.request("pad_clear")
    started = False; host_state = {}; g728 = 0
    end = time.time() + 5
    while time.time() < end:
        host_state = cv.data(host.request("state"))
        g728 = int((host.request("script_global index=728") or {}).get("value", 0))
        if host_state.get("side_call_open") or g728 == 1 or host_state.get("on_mission"):
            started = True; break
        time.sleep(.25)
    rec("host_after_press", {**{k: host_state.get(k) for k in ("side_leading", "side_leader", "side_call_open", "side_call_text", "in_vehicle", "veh_model")}, "g728": g728, "started": started})
    launch = None
    if not started:
        # The synthetic skip_prologue ends intro before FLOW starts; launch the side job script directly.
        launch = host.request("launch_mission index=121")  # TAXIODD
        rec("host_launch_taxiodd", launch)
        end = time.time() + 8
        while time.time() < end:
            host_state = cv.data(host.request("state"))
            if host_state.get("side_call_open") or host_state.get("on_mission") or host_state.get("side_call_text"):
                started = True; break
            time.sleep(.25)
        rec("host_after_launch", {**{k: host_state.get(k) for k in ("side_leading", "side_leader", "side_call_open", "side_call_text", "in_vehicle", "veh_model", "on_mission")}, "started": started})
    call = host.request("side_call yes=1") if started else {"ok": False}
    rec("host_call", call)
    time.sleep(1.2)
    p_mid = cv.data(partner.request("state"))
    rec("partner_after_call", {k: p_mid.get(k) for k in ("side_leading", "side_leader", "side_call_open", "side_call_text", "in_vehicle", "veh_model", "x", "y", "z")})
    accept = partner.request("side_call yes=1") if started else {"ok": False}
    rec("partner_accept", accept)
    time.sleep(2.0)
    hs2 = cv.data(host.request("state")); ps2 = cv.data(partner.request("state"))
    rec("host_after_accept", {k: hs2.get(k) for k in ("side_leading", "side_leader", "side_call_open", "side_call_text", "in_vehicle", "veh_model", "x", "y", "z")})
    rec("partner_after_accept", {k: ps2.get(k) for k in ("side_leading", "side_leader", "side_call_open", "side_call_text", "in_vehicle", "veh_model", "x", "y", "z")})
    rec("host_globals_final", {str(g): host.request(f"script_global index={g}") for g in (1636, 1560, 728, 636, 660, 640)})
    rec("partner_globals_final", {str(g): partner.request(f"script_global index={g}") for g in (1636, 1560, 728, 636, 660, 640)})
    text = str(p_mid.get("side_call_text", ""))
    checks = {
        "host_taxi_job_started": bool(started),
        "host_call_answered": bool(call.get("ok") and call.get("answered")),
        "partner_offer_seen": bool(text and ("invites" in text.lower() or "зовёт" in text.lower())),
        "partner_accepted": bool(accept.get("ok") and accept.get("answered")),
        "host_side_leading": bool(hs2.get("side_leading")),
        "partner_joined_leader": int(ps2.get("side_leader", -1)) == pid_host,
        "partner_in_host_taxi": bool(ps2.get("in_vehicle")) and int(ps2.get("veh_model", 0) or 0) == 420,
        "both_alive": bool(hs2.get("player_ready") and ps2.get("player_ready")),
    }
    res["checks"] = checks
    return res


def marker_run(host, partner, hs, ps, ev):
    res = {"steps": {}}
    pid_host = int(hs.get("my_id", 0)); pid_partner = int(ps.get("my_id", 1))
    def rec(name, obj):
        res["steps"][name] = obj
        ev("step", name, None, obj)
    contacts_r = host.request("contacts")
    rec("contacts", contacts_r)
    contacts = contacts_r.get("contacts") or []
    if not contacts:
        raise RuntimeError("host has no mission contact markers")
    hx, hy = float(hs.get("x", 2488)), float(hs.get("y", -1668))
    c = max(contacts, key=lambda q: (float(q["x"]) - hx) ** 2 + (float(q["y"]) - hy) ** 2)
    cx, cy, cz = float(c["x"]), float(c["y"]), float(c["z"])
    rec("chosen_contact", c)
    partner.request(f"teleport {cx} {cy} {cz + 0.8}")
    time.sleep(2.0)
    ps_m = cv.data(partner.request("state"))
    rec("partner_at_marker", {k: ps_m.get(k) for k in ("x", "y", "z", "in_vehicle", "player_ready", "in_game", "in_host_world", "area")})
    pdist = ((float(ps_m.get("x", 0)) - cx) ** 2 + (float(ps_m.get("y", 0)) - cy) ** 2) ** 0.5
    mw = {}; end = time.time() + 6
    while time.time() < end:
        mw = host.request("mission_wait")
        if mw.get("text"): break
        time.sleep(.25)
    rec("host_mission_wait", mw)
    hs0 = cv.data(host.request("state"))
    hx0, hy0 = float(hs0.get("x", 0)), float(hs0.get("y", 0))
    answer = host.request("side_call yes=1")
    rec("host_answer", answer)
    time.sleep(1.0)
    hs1 = cv.data(host.request("state"))
    hx1, hy1 = float(hs1.get("x", 0)), float(hs1.get("y", 0))
    hdist = ((hx1 - cx) ** 2 + (hy1 - cy) ** 2) ** 0.5
    rec("host_after_answer", {k: hs1.get(k) for k in ("x", "y", "z", "on_mission", "player_ready", "in_game", "side_leading", "in_vehicle")})
    time.sleep(1.0)
    hs2 = cv.data(host.request("state")); ps2 = cv.data(partner.request("state"))
    rec("host_later", {k: hs2.get(k) for k in ("x", "y", "z", "on_mission", "controls_disabled", "player_ready")})
    rec("partner_later", {k: ps2.get(k) for k in ("x", "y", "z", "on_mission", "player_ready")})
    checks = {
        "partner_at_marker": pdist < 3.0,
        "host_mission_wait_seen": bool(mw.get("text")),
        "host_wait_hint_teleport": bool("переместиться" in (mw.get("hint") or "").lower() or "teleport" in (mw.get("hint") or "").lower()),
        "host_answered_yes": bool(answer.get("ok") and answer.get("answered")),
        "host_teleported_to_marker": hdist < 4.0 and ((hx1 - hx0) ** 2 + (hy1 - hy0) ** 2) > 4.0,
        "both_alive_after": bool(hs2.get("player_ready") and ps2.get("player_ready")),
    }
    res["checks"] = checks
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("side", "marker"), default="side")
    ap.add_argument("--runtime", default=str(RUNTIME))
    args = ap.parse_args()
    rt = Path(args.runtime); rt.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log = rt / f"coop_{args.mode}_{stamp}.jsonl"
    lf = log.open("a", encoding="utf-8")
    events = []
    def ev(kind, name, ok=None, detail=None):
        rec = {"t": round(time.time(), 3), "kind": kind, "name": name}
        if ok is not None: rec["ok"] = bool(ok)
        if detail is not None: rec["detail"] = detail
        lf.write(json.dumps(rec, ensure_ascii=False) + "\n"); lf.flush()
        events.append(rec)
        print(json.dumps(rec, ensure_ascii=False)[:700], flush=True)
    result = {"mode": args.mode, "ok": False, "checks": {}, "steps": {}}
    host = partner = None
    sa_backup = inis = None
    try:
        if cv.gta_pids():
            raise RuntimeError(f"stale gta_sa processes present: {sorted(cv.gta_pids())}")
        sa_backup, inis = configure_pair()
        host, partner, hs, ps = launch_pair(ev)
        run = side_run if args.mode == "side" else marker_run
        out = run(host, partner, hs, ps, ev)
        result["steps"] = out["steps"]; result["checks"] = out["checks"]
        result["ok"] = bool(out["checks"]) and all(out["checks"].values())
    except Exception as e:
        import traceback
        result["error"] = repr(e); result["traceback"] = traceback.format_exc()[-1500:]
        ev("error", args.mode, False, result["traceback"])
    finally:
        for p in (partner, host):
            if p:
                try: p.stop()
                except Exception: pass
        try: cv.kill_dir_processes([HOST_DIR, PARTNER_DIR])
        except Exception: pass
        if inis:
            for p, bak in inis.items():
                try:
                    if bak is not None: p.write_text(bak, encoding="utf-8")
                except Exception: pass
        if sa_backup is not None:
            try: SA_INI.write_text(sa_backup, encoding="utf-8")
            except Exception: pass
        lf.close()
    out_path = rt / f"coop_{args.mode}_{stamp}.json"
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    result["result_path"] = str(out_path)
    print(json.dumps({"mode": args.mode, "ok": result["ok"], "checks": result["checks"], "error": result.get("error")}, ensure_ascii=False)[:1200], flush=True)
    sys.exit(0 if result["ok"] else 1)

if __name__ == "__main__":
    main()
