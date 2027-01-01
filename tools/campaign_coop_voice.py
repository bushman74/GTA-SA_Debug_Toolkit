#!/usr/bin/env python3
"""Optional external SA:COOP two-client voice-strip check (host + partner, test-only coop64_test.dll).

Launches host and partner game directories with their own coop.ini/testbot files,
dismisses Device Selection dialogs, waits for SA:COOP connection (host server port + peer count),
then opens the Players menu on each side and verifies the voice strip targets the connected
peer (`players_voice` returns peer id, `players_voice_for` state equals it) as well as the
gift target. Restores coop.ini/sa.ini and terminates all launched processes.
"""
from __future__ import annotations

import argparse, ctypes, json, os, re, socket, subprocess, sys, time
from ctypes import wintypes
from pathlib import Path

DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))


def gta_pids() -> set[int]:
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq gta_sa.exe", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True, errors="ignore").stdout
    pids = set()
    for line in out.splitlines():
        parts = [p.strip().strip('"') for p in line.split('","')]
        if len(parts) >= 2 and parts[0].lower() == "gta_sa.exe":
            try:
                pids.add(int(parts[1]))
            except ValueError:
                pass
    return pids


def kill_pid(pid: int | None):
    if not pid:
        return
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, timeout=10)


def kill_dir_processes(dirs: list[Path]):
    pats = " -or ".join("$_.ExecutablePath -like '%s*'" % str(d).replace("'", "''") for d in dirs)
    ps = f"Get-CimInstance Win32_Process | Where-Object {{ $_.ExecutablePath -and ({pats}) }} | ForEach-Object {{ Stop-Process -Id $_.ProcessId -Force }}"
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=12)


def accept_device_dialogs():
    u = ctypes.windll.user32
    found = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, l):
        n = u.GetWindowTextLengthW(h)
        if n > 0:
            b = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(h, b, n + 1)
            if "device selection" in b.value.lower():
                found.append(h)
        return True
    u.EnumWindows(WNDENUMPROC(cb), 0)
    for h in found:
        u.PostMessageW(h, 0x0111, 1, 0)
        u.PostMessageW(h, 0x0100, 0x0D, 0)
        u.PostMessageW(h, 0x0101, 0x0D, 0)
    return len(found)


def port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=0.5):
            return True
    except OSError:
        return False


class Peer:
    def __init__(self, label, game_dir, injector, coop_dll, ev):
        self.label, self.game_dir = label, game_dir
        self.cmd = game_dir / "coop" / "test" / "cmd.txt"
        self.resp = game_dir / "coop" / "test" / "res.txt"
        self.testdir = self.cmd.parent
        self.testdir.mkdir(parents=True, exist_ok=True)
        for f in (self.cmd, self.resp):
            try:
                f.unlink()
            except FileNotFoundError:
                pass
        env = dict(os.environ)
        env["GTASA_RENDERER"] = "opengl"
        env["GTASA_PORT_NO_MESSAGE_BOX"] = "1"
        before = gta_pids()
        self.proc = subprocess.Popen([str(injector), "--dll", str(coop_dll), str(game_dir / "gta_sa.exe")],
                                     cwd=str(game_dir), env=env,
                                     stdout=open(self.testdir / "launcher.log", "w", encoding="utf-8"),
                                     stderr=subprocess.STDOUT)
        ev("launch", label, True, {"injector_pid": self.proc.pid})
        self.pid = None
        deadline = time.time() + 25
        while time.time() < deadline:
            new = gta_pids() - before
            if new:
                self.pid = next(iter(new)); break
            if self.proc.poll() is not None:
                raise RuntimeError(f"{label}: injector exited {self.proc.returncode}")
            time.sleep(0.2)
        if not self.pid:
            raise RuntimeError(f"{label}: no gta_sa process")
        ev("process", label, True, {"pid": self.pid})

    def request(self, command: str, timeout: float = 8.0):
        try:
            self.resp.unlink()
        except FileNotFoundError:
            pass
        tmp = self.cmd.with_suffix(".tmp")
        tmp.write_text(command, encoding="utf-8")
        os.replace(tmp, self.cmd)
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.resp.exists():
                try:
                    txt = self.resp.read_text(encoding="utf-8").strip()
                    if txt:
                        return json.loads(txt)
                except Exception:
                    pass
            time.sleep(0.05)
        return {"ok": False, "error": "testbot timeout"}

    def stop(self):
        try:
            self.proc.terminate()
        except Exception:
            pass
        kill_pid(self.pid)
        kill_pid(self.proc.pid)


def data(r):
    return r.get("data", {}) if isinstance(r, dict) else {}


def main():
    root = Path(os.environ.get("GTA_TOOLKIT_WORKSPACE", str(Path(__file__).resolve().parent.parent.parent)))
    host_dir = Path(os.environ.get("GTA_TOOLKIT_COOP_HOST_DIR", str(root / "test_game_x64_v050")))
    partner_dir = Path(os.environ.get("GTA_TOOLKIT_COOP_PARTNER_DIR", str(root / "test_game_x64_v050_b")))
    injector = Path(os.environ.get("GTA_TOOLKIT_COOP_INJECTOR", str(root / "repos" / "sa_coop" / "dist" / "SA-COOP" / "SA-COOP-x64.exe")))
    coop_dll_name = os.environ.get("GTA_TOOLKIT_COOP_TEST_DLL_NAME", "coop64_test.dll")
    sa_ini = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(root / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_RUNTIME / "coop_voice.json"
    res = {"lane": "coop_voice", "ok": False, "checks": {}, "steps": {}}
    stamp = time.strftime("%Y%m%d_%H%M%S")
    DEFAULT_RUNTIME.mkdir(parents=True, exist_ok=True)
    log = DEFAULT_RUNTIME / f"coop_voice_{stamp}.jsonl"
    lf = log.open("a", encoding="utf-8")
    def ev(kind, name, ok=None, detail=None):
        rec = {"t": round(time.time(), 3), "kind": kind, "name": name}
        if ok is not None: rec["ok"] = bool(ok)
        if detail is not None: rec["detail"] = detail
        lf.write(json.dumps(rec, ensure_ascii=False) + "\n"); lf.flush()
        print(json.dumps(rec, ensure_ascii=False)[:500], flush=True)
    sa_bak = sa_ini.read_text(encoding="utf-8") if sa_ini.exists() else None
    inis = {}
    for d in (host_dir, partner_dir):
        p = d / "coop" / "coop.ini"
        inis[p] = p.read_text(encoding="utf-8", errors="ignore") if p.exists() else None
    host = partner = None
    try:
        if gta_pids():
            raise RuntimeError(f"stale gta_sa processes present: {sorted(gta_pids())}")
        if sa_bak is not None:
            t = sa_bak
            for k, v in [("Resolution", "Resolution=800x600x32"), ("WindowMode", "WindowMode=windowed"),
                         ("SkipDeviceWindow", "SkipDeviceWindow=1"), ("SkipIntro", "SkipIntro=1"),
                         ("RendererNote", "RendererNote="), ("RendererStarting", "RendererStarting="),
                         ("CrashReportShown", "CrashReportShown="), ("MenuStyle", "MenuStyle=0")]:
                t = re.sub(rf"(?m)^{k}=.*$", v, t)
            sa_ini.write_text(t, encoding="utf-8")
        # Configure host/partner: host starts server 7788; partner joins loopback.
        host_ini = host_dir / "coop" / "coop.ini"
        if host_ini.exists():
            t = re.sub(r"(?m)^auto_connect\s*=.*$", "auto_connect = 1", inis[host_ini])
            t = re.sub(r"(?m)^mode\s*=.*$", "mode = host", t)
            t = re.sub(r"(?m)^port\s*=.*$", "port = 7788", t)
            host_ini.write_text(t, encoding="utf-8")
        part_ini = partner_dir / "coop" / "coop.ini"
        if part_ini.exists():
            t = re.sub(r"(?m)^auto_connect\s*=.*$", "auto_connect = 1", inis[part_ini])
            t = re.sub(r"(?m)^mode\s*=.*$", "mode = join", t)
            t = re.sub(r"(?m)^host\s*=.*$", "host = 127.0.0.1", t)
            t = re.sub(r"(?m)^port\s*=.*$", "port = 7788", t)
            t = re.sub(r"(?m)^password\s*=.*$", "password = ", t)
            part_ini.write_text(t, encoding="utf-8")
        if port_open(7788):
            raise RuntimeError("port 7788 already open before launch")
        host = Peer("host", host_dir, injector, host_dir / coop_dll_name, ev)
        deadline = time.time() + 55
        ping = None
        while time.time() < deadline:
            accept_device_dialogs()
            ping = host.request("ping", timeout=1.2)
            if ping.get("pong"):
                break
            time.sleep(0.25)
        ev("host_ping", "host", bool(ping and ping.get("pong")), ping)
        if not (ping and ping.get("pong")):
            raise RuntimeError("host testbot did not answer")
        # wait host server port
        deadline = time.time() + 30
        while time.time() < deadline and not port_open(7788):
            accept_device_dialogs(); time.sleep(0.3)
        ev("host_port", "host", port_open(7788), {"port": 7788})
        # host auto-starts new game in host mode; wait for player/freeplay
        deadline = time.time() + 50
        hs = {}
        while time.time() < deadline:
            accept_device_dialogs()
            hs = data(host.request("state"))
            if hs.get("online") and hs.get("player_ready"):
                break
            time.sleep(0.4)
        ev("host_ready", "host", bool(hs.get("online") and hs.get("player_ready")), {k: hs.get(k) for k in ("online", "is_host", "peers", "player_ready", "in_game", "in_host_world")})
        if not hs.get("player_ready"):
            host.request("new_game")
            deadline = time.time() + 30
            while time.time() < deadline:
                hs = data(host.request("state"))
                if hs.get("online") and hs.get("player_ready"):
                    break
                time.sleep(0.4)
        # The new game's intro script starts a moment after the player is ready. Let it start, then end it with
        # skip_prologue so the host is in free play and can upload a world the partner can actually load.
        time.sleep(3.0)
        cleared = 0
        deadline = time.time() + 25
        while time.time() < deadline:
            hs = data(host.request("state", timeout=3.0))
            if hs.get("in_prologue") or hs.get("on_mission"):
                r = host.request("skip_prologue")
                if data(r).get("cleared", 0):
                    cleared += int(data(r).get("cleared", 0))
                time.sleep(0.6)
            elif hs.get("player_ready") and not hs.get("on_mission"):
                break
            else:
                time.sleep(0.4)
        hs = data(host.request("state", timeout=3.0))
        ev("host_prologue_clear", "host", not bool(hs.get("in_prologue")) and not bool(hs.get("on_mission")),
           {k: hs.get(k) for k in ("online", "peers", "player_ready", "in_game", "in_prologue", "on_mission", "in_host_world", "in_shared_world")})
        res["steps"]["host_skip_prologue"] = {"cleared": cleared}
        partner = Peer("partner", partner_dir, injector, partner_dir / coop_dll_name, ev)
        deadline = time.time() + 55
        while time.time() < deadline:
            accept_device_dialogs()
            pp = partner.request("ping", timeout=1.2)
            if pp.get("pong"):
                break
            time.sleep(0.25)
        ev("partner_ping", "partner", bool(pp and pp.get("pong")), pp)
        if not (pp and pp.get("pong")):
            raise RuntimeError("partner testbot did not answer")
        # wait partner connected to host with peer count >=1
        deadline = time.time() + 60
        ps = {}
        while time.time() < deadline:
            accept_device_dialogs()
            try:
                ps = data(partner.request("state", timeout=3.0))
                hs = data(host.request("state", timeout=3.0))
            except Exception:
                time.sleep(0.5); continue
            if ps.get("online") and (ps.get("peers") or 0) >= 1 and (hs.get("peers") or 0) >= 1:
                break
            time.sleep(0.5)
        ev("connected", "pair", bool(ps.get("online") and (ps.get("peers") or 0) >= 1 and (hs.get("peers") or 0) >= 1),
           {"host": {k: hs.get(k) for k in ("online", "is_host", "my_id", "peers", "player_ready", "in_game", "in_host_world", "in_shared_world")},
            "partner": {k: ps.get(k) for k in ("online", "is_host", "my_id", "peers", "player_ready", "in_game", "in_host_world", "in_shared_world", "can_load_anyway")}})
        if not (ps.get("online") and (ps.get("peers") or 0) >= 1 and (hs.get("peers") or 0) >= 1):
            raise RuntimeError("pair did not connect")
        # A joining follower enters once the host's world is shared; drive the F9 "load anyway" path if needed.
        deadline = time.time() + 45
        while time.time() < deadline and not (ps.get("player_ready") and ps.get("in_game") and ps.get("in_shared_world") and ps.get("in_host_world")):
            accept_device_dialogs()
            if ps.get("can_load_anyway"):
                res["steps"]["partner_load_anyway"] = partner.request("load_anyway")
            time.sleep(0.7)
            try:
                ps = data(partner.request("state", timeout=3.0))
                hs = data(host.request("state", timeout=3.0))
            except Exception:
                pass
        ev("partner_ready", "partner", bool(ps.get("player_ready") and ps.get("in_game") and ps.get("in_shared_world")),
           {k: ps.get(k) for k in ("online", "peers", "player_ready", "in_game", "in_shared_world", "in_host_world", "can_load_anyway", "flow_phase", "in_prologue", "host_world_loading")})
        host_in_shared = bool(hs.get("player_ready") and hs.get("in_game") and hs.get("in_shared_world") and hs.get("in_host_world"))
        partner_in_shared = bool(ps.get("player_ready") and ps.get("in_game") and ps.get("in_shared_world") and ps.get("in_host_world"))
        pid_host = int(hs.get("my_id", 0))
        pid_partner = int(ps.get("my_id", 1)) if ps.get("my_id") is not None else 1
        # ---- Skin selection (real skins menu Wear path) and replication to partner ----
        skin_wear = host.request("skins_wear item=7")
        h_skin = p_skin = {}
        partner_sees_skin = False
        h_model = 0
        deadline = time.time() + 10
        while time.time() < deadline:
            h_skin = data(host.request("state")); p_skin = data(partner.request("state"))
            h_model = int(h_skin.get("model", 0) or 0)
            partner_sees_skin = any(int(r.get("id", -1)) == pid_host and int(r.get("model", 0) or 0) == 7
                                    for r in (p_skin.get("remote") or []))
            if h_model == 7 and partner_sees_skin:
                break
            time.sleep(0.35)
        res["steps"]["skin_wear"] = {"wear": skin_wear, "host_model": h_model, "partner_sees_skin": partner_sees_skin}
        # ---- Emote selection (same Play action as the Animations menu Play button) ----
        emote_play = host.request("anims_play emote=5")
        emote_seen = False
        h_emote = {}
        deadline = time.time() + 8
        while time.time() < deadline:
            h_emote = data(host.request("state"))
            if int(h_emote.get("emote_id", 0) or 0) == 5:
                emote_seen = True
                break
            time.sleep(0.15)
        emote_ended = False
        deadline = time.time() + 8
        while time.time() < deadline:
            he = data(host.request("state"))
            if int(he.get("emote_id", 0) or 0) == 0:
                emote_ended = True
                break
            time.sleep(0.2)
        res["steps"]["emote_play"] = {"play": emote_play, "emote_id": h_emote.get("emote_id"), "seen": emote_seen, "ended": emote_ended}
        # Host: players menu, gift, voice strip targeting partner
        res["steps"]["host_players_show"] = host.request("players_menu 1"); time.sleep(0.2)
        res["steps"]["host_state_players"] = data(host.request("state"))
        res["steps"]["host_gift"] = host.request(f"players_gift to={pid_partner} amount=100"); time.sleep(0.15)
        res["steps"]["host_state_after_gift"] = data(host.request("state"))
        res["steps"]["host_voice"] = host.request(f"players_voice to={pid_partner} pct=75"); time.sleep(0.2)
        res["steps"]["host_state_after"] = data(host.request("state"))
        host.request("players_menu 0")
        # Partner: players menu, voice strip targeting host
        res["steps"]["partner_players_show"] = partner.request("players_menu 1"); time.sleep(0.2)
        res["steps"]["partner_state_players"] = data(partner.request("state"))
        res["steps"]["partner_voice"] = partner.request(f"players_voice to={pid_host} pct=50"); time.sleep(0.2)
        res["steps"]["partner_state_after"] = data(partner.request("state"))
        partner.request("players_menu 0")
        # ---- Real money gift over the network: host gives 125 of 1000 to partner ----
        host.request("add_money 1000"); time.sleep(0.5)
        h0 = data(host.request("state")); p0 = data(partner.request("state"))
        host.request("players_menu 1")
        money_give = host.request(f"players_give_money to={pid_partner} amount=125")
        h1 = p1 = {}
        deadline = time.time() + 8
        while time.time() < deadline:
            h1 = data(host.request("state")); p1 = data(partner.request("state"))
            if int(h1.get("money", 0)) == int(h0.get("money", 0)) - 125 and int(p1.get("money", 0)) == int(p0.get("money", 0)) + 125:
                break
            time.sleep(0.35)
        host.request("players_menu 0")
        res["steps"]["money_gift"] = {"give": money_give, "host_before": h0.get("money"), "host_after": h1.get("money"),
                                      "partner_before": p0.get("money"), "partner_after": p1.get("money")}
        # ---- Real weapon gift: host gives its pistol (150) to partner ----
        host.request("give_weapon 22 150"); host.request("select_weapon 22"); time.sleep(0.4)
        hw0 = data(host.request("state"))
        host.request("players_menu 1")
        gun_give = host.request(f"players_give_weapon to={pid_partner} gun=22 amount=150")
        deadline = time.time() + 8
        p_has_gun = False
        while time.time() < deadline:
            partner.request("select_weapon 22"); time.sleep(0.25)
            p_gun = data(partner.request("state"))
            if int(p_gun.get("weapon_type", 0) or 0) == 22 and int(p_gun.get("weapon_ammo", 0) or 0) >= 150:
                p_has_gun = True
                break
            time.sleep(0.35)
        host.request("players_menu 0")
        hw1 = data(host.request("state"))
        res["steps"]["weapon_gift"] = {"give": gun_give, "host_before": {"type": hw0.get("weapon_type"), "ammo": hw0.get("weapon_ammo")},
                                       "host_after": {"type": hw1.get("weapon_type"), "ammo": hw1.get("weapon_ammo")},
                                       "partner_after": {"type": p_gun.get("weapon_type"), "ammo": p_gun.get("weapon_ammo")},
                                       "partner_has_gun": p_has_gun}
        # ---- Real network chat send/receive between the connected clients ----
        host.request("chat_open"); partner.request("chat_open"); time.sleep(0.15)
        h_before = data(host.request("state")).get("chat_lines", 0)
        p_before = data(partner.request("state")).get("chat_lines", 0)
        res["steps"]["host_chat_send"] = host.request("chat coop-host-ping-731")
        time.sleep(0.9)
        p_after_host_send = data(partner.request("state")).get("chat_lines", 0)
        h_after_host_send = data(host.request("state")).get("chat_lines", 0)
        res["steps"]["partner_chat_send"] = partner.request("chat coop-partner-pong-419")
        time.sleep(0.9)
        h_after_partner_send = data(host.request("state")).get("chat_lines", 0)
        p_after_partner_send = data(partner.request("state")).get("chat_lines", 0)
        host.request("chat_close"); partner.request("chat_close")
# ---- SA:COOP F4 skins menu (on foot), F4 in vehicle HUD error and partner radio under host driver ----
        res["notes"] = {}
        h_cur = data(host.request("state")); p_cur = data(partner.request("state"))
        f4_open = host.request("skins_toggle"); time.sleep(0.35)
        f4_open_state = data(host.request("state"))
        f4_close = host.request("skins_toggle"); time.sleep(0.35)
        f4_close_state = data(host.request("state"))
        res["steps"]["f4_on_foot"] = {"open": f4_open, "open_state": f4_open_state, "close": f4_close, "close_state": f4_close_state}
        hx, hy, hz = float(h_cur.get("x", 0)), float(h_cur.get("y", 0)), float(h_cur.get("z", 0))
        spawn_v = host.request(f"spawn_vehicle 411 {hx + 5.0} {hy} {hz}")
        veh_h = int(spawn_v.get("handle", -1) or -1)
        if veh_h >= 0:
            host.request(f"warp_vehicle {veh_h}")
            deadline = time.time() + 6
            while time.time() < deadline:
                h_cur = data(host.request("state"))
                if h_cur.get("in_vehicle"): break
                time.sleep(0.25)
        h_before_f4 = data(host.request("state"))
        chat_before_vehicle = int(h_before_f4.get("chat_lines", 0) or 0)
        veh_skin_toggle = host.request("skins_toggle"); time.sleep(0.4)
        h_after_vehicle_toggle = data(host.request("state"))
        time.sleep(0.5)
        h_alive_vehicle = data(host.request("state"))
        veh_skin_wear = host.request("skins_wear item=7"); time.sleep(0.25)
        h_after_vehicle_wear = data(host.request("state"))
        res["steps"]["f4_in_vehicle_error"] = {"toggle": veh_skin_toggle, "before": h_before_f4,
                                       "after_toggle": h_after_vehicle_toggle, "after_wait": h_alive_vehicle,
                                       "wear_attempt": veh_skin_wear, "after_wear": h_after_vehicle_wear}
        partner.request(f"teleport {hx - 3.5} {hy} {hz}")
        time.sleep(0.6)
        find_v = {}
        deadline = time.time() + 8
        while time.time() < deadline:
            find_v = partner.request(f"find_vehicle 411 {hx} {hy} 45")
            if int(find_v.get("handle", -1) or -1) >= 0: break
            time.sleep(0.4)
        p_veh = int(find_v.get("handle", -1) or -1)
        p_enter = partner.request("try_passenger") if p_veh >= 0 else {"ok": False, "error": "no vehicle"}
        deadline = time.time() + 10
        p_in = h_in = {}
        while time.time() < deadline:
            p_in = data(partner.request("state")); h_in = data(host.request("state"))
            if p_in.get("in_vehicle") and h_in.get("in_vehicle"): break
            time.sleep(0.3)
        time.sleep(2.5)
        h_radio0 = host.request("radio_probe"); p_radio0 = partner.request("radio_probe")
        deadline = time.time() + 8
        while time.time() < deadline:
            if int(h_radio0.get("requested_station", -2)) == int(p_radio0.get("requested_station", -99)): break
            time.sleep(0.6); h_radio0 = host.request("radio_probe"); p_radio0 = partner.request("radio_probe")
        p_chat_before = int(data(partner.request("state")).get("chat_lines", 0) or 0)
        partner.request("pad_set DPadUp=255"); time.sleep(0.2); partner.request("pad_clear"); time.sleep(0.8)
        p_state_try = data(partner.request("state")); p_radio_try = partner.request("radio_probe")
        h_state_try = data(host.request("state")); h_radio_try = host.request("radio_probe")
        time.sleep(0.5)
        p_alive_try = data(partner.request("state")); h_alive_try = data(host.request("state"))
        h_before_driver = host.request("radio_probe")
        host.request("pad_set DPadUp=255"); time.sleep(0.2); host.request("pad_clear"); time.sleep(3.5)
        h_after_driver = host.request("radio_probe"); p_after_driver = partner.request("radio_probe")
        res["steps"]["partner_radio_under_driver"] = {
            "host_vehicle": veh_h, "find_vehicle": find_v, "partner_enter": p_enter, "partner_in": p_in, "host_in": h_in,
            "host_radio0": h_radio0, "partner_radio0": p_radio0,
            "partner_chat_before": p_chat_before, "partner_try_state": p_state_try, "partner_radio_try": p_radio_try,
            "host_radio_try": h_radio_try, "partner_alive": p_alive_try, "host_alive": h_alive_try,
            "driver_before": h_before_driver, "driver_after": h_after_driver, "partner_after_driver": p_after_driver}
        f4_open_ok = bool(f4_open.get("handled") and f4_open.get("visible") and f4_open_state.get("skins_menu") and
                  f4_close.get("handled") and not f4_close_state.get("skins_menu"))
        f4_vehicle_ok = bool(veh_skin_toggle.get("handled") and not veh_skin_toggle.get("visible") and
                     not h_after_vehicle_toggle.get("skins_menu") and
                     int(h_after_vehicle_toggle.get("chat_lines", 0) or 0) > chat_before_vehicle and
                     int(h_after_vehicle_toggle.get("chat_last_color", 0) or 0) == 0xFFFF6464 and
                     bool(h_after_vehicle_toggle.get("chat_last")) and h_alive_vehicle.get("player_ready") and
                     not veh_skin_wear.get("ok", False) and
                     int(h_after_vehicle_wear.get("model", 0) or 0) == int(h_before_f4.get("model", 0) or 0))
        partner_seated = bool(p_enter.get("ok") and p_in.get("in_vehicle") and h_in.get("in_vehicle"))
        radio_message = str(p_state_try.get("chat_last", ""))
        radio_blocked = bool(radio_message and ("Only the driver can change the station." in radio_message or
                                        "Радио переключает только водитель." in radio_message))
        partner_radio_ok = bool(partner_seated and int(p_chat_before or 0) < int(p_state_try.get("chat_lines", 0) or 0) and
                        radio_blocked and p_radio_try.get("requested_station") == p_radio0.get("requested_station") and
                        h_radio_try.get("requested_station") == h_radio0.get("requested_station") and
                        p_alive_try.get("player_ready") and h_alive_try.get("player_ready") and
                        p_alive_try.get("in_vehicle") and h_alive_try.get("in_vehicle"))
        driver_sync_ok = bool(h_after_driver.get("requested_station") == p_after_driver.get("requested_station"))
        res["notes"]["f4_on_foot"] = f4_open_ok
        res["notes"]["f4_in_vehicle_error"] = f4_vehicle_ok
        res["notes"]["partner_radio_under_driver"] = partner_radio_ok
        res["notes"]["driver_radio_sync"] = driver_sync_ok
        res["notes"]["partner_radio_message"] = radio_message
        checks = {
            "host_players_menu": bool(res["steps"]["host_state_players"].get("players_menu")),
            "host_gift_peer": res["steps"]["host_state_after_gift"].get("players_gift_to") == pid_partner,
            "host_voice_peer": res["steps"]["host_state_after"].get("players_voice_for") == pid_partner,
            "host_voice_response": res["steps"]["host_voice"].get("voice_for") == pid_partner,
            "host_voice_pct": res["steps"]["host_state_after"].get("players_voice_pct") == 75,
            "partner_players_menu": bool(res["steps"]["partner_state_players"].get("players_menu")),
            "partner_voice_host": res["steps"]["partner_state_after"].get("players_voice_for") == pid_host,
            "partner_voice_response": res["steps"]["partner_voice"].get("voice_for") == pid_host,
            "partner_voice_pct": res["steps"]["partner_state_after"].get("players_voice_pct") == 50,
            "host_in_shared_world": host_in_shared,
            "partner_joined_shared_world": partner_in_shared,
            "host_money_gift_sent": int(h1.get("money", 0)) == int(h0.get("money", 0)) - 125,
            "partner_money_gift_received": int(p1.get("money", 0)) == int(p0.get("money", 0)) + 125,
            "host_weapon_gift_sent": bool(gun_give.get("ok")) and int(hw0.get("weapon_ammo", 0) or 0) >= 150 and int(hw1.get("weapon_ammo", 0) or 0) < 150,
            "partner_weapon_gift_received": p_has_gun,
            "skin_wear_applied": bool(skin_wear.get("ok")) and h_model == 7,
            "partner_sees_skin": partner_sees_skin,
            "emote_play_started": bool(emote_play.get("ok")) and emote_seen,
            "emote_play_finished": emote_ended,
            "peer_ids_distinct": pid_host != pid_partner,
            "host_chat_reaches_partner": p_after_host_send > p_before,
            "partner_chat_reaches_host": h_after_partner_send > h_after_host_send,
            "host_chat_echoed": h_after_host_send > h_before,
            "f4_skins_menu_on_foot": f4_open_ok,
            "f4_vehicle_hud_error_no_crash": f4_vehicle_ok,
            "partner_radio_blocked_message": partner_radio_ok,
            "driver_radio_sync_partner": driver_sync_ok,
        }
        res["checks"] = checks; res["ok"] = all(checks.values())
        res["ids"] = {"host": pid_host, "partner": pid_partner}
        ev("done", "coop_voice", res["ok"], {"checks": checks, "ids": res["ids"]})
    except Exception as e:
        import traceback
        res["error"] = repr(e); res["traceback"] = traceback.format_exc()
        ev("error", "coop_voice", False, res["traceback"][-800:])
    finally:
        for p in (partner, host):
            if p:
                p.stop()
        kill_dir_processes([host_dir, partner_dir])
        for p, bak in inis.items():
            try:
                if bak is not None: p.write_text(bak, encoding="utf-8")
            except Exception:
                pass
        try:
            if sa_bak is not None: sa_ini.write_text(sa_bak, encoding="utf-8")
        except Exception:
            pass
        lf.close()
        out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"passed": sum(1 for v in res.get("checks", {}).values() if v),
                      "total": len(res.get("checks", {})),
                      "failed": [k for k, v in res.get("checks", {}).items() if not v]}, ensure_ascii=False), flush=True)
    sys.exit(0 if res.get("ok") else 1)


if __name__ == "__main__":
    main()
