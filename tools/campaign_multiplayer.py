#!/usr/bin/env python3
"""Optional SA:COOP two-client probe: launch host+partner, inject the toolkit into both,
verify remote-player replication and toolkit commands while the network session is active.

SA:COOP is only an external launcher dependency selected via arguments/env; the toolkit
never links against or modifies SA:COOP sources or DLLs.
"""
from __future__ import annotations

import argparse, ctypes, json, os, re, shutil, socket, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt

DEFAULT_DLL = Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll"
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))


def gta_pids() -> set[int]:
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq gta_sa.exe", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True, errors="ignore").stdout
    pids: set[int] = set()
    for line in out.splitlines():
        parts = [p.strip().strip('"') for p in line.split('","')]
        if len(parts) >= 2 and parts[0].lower() == "gta_sa.exe":
            try:
                pids.add(int(parts[1]))
            except ValueError:
                pass
    return pids


def coop_server_pids_for(dirs: list[Path]) -> list[int]:
    pats = [str(d).lower().replace("'", "''") for d in dirs]
    filt = " -or ".join(f"$_.ExecutablePath -like '{p}*'" for p in pats)
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='coop-server.exe'\" | Where-Object { " + filt +
          " } | Select-Object -ExpandProperty ProcessId")
    out = subprocess.run(["powershell.exe", "-NoProfile", "-Command", ps],
                         capture_output=True, text=True, errors="ignore").stdout
    pids = []
    for tok in out.split():
        if tok.strip().isdigit():
            pids.append(int(tok.strip()))
    return pids


def kill_pid(pid: int | None):
    if not pid:
        return
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)
    try:
        gt.terminate_pid(pid)
    except Exception:
        pass


def inject_toolkit(pid: int, dll: Path) -> bool:
    h = gt._kernel32.OpenProcess(0x1F0FFF, False, int(pid))
    if not h:
        return False
    try:
        return bool(gt._inject_into_process(h, Path(dll)))
    finally:
        gt._kernel32.CloseHandle(h)


def user_files_dir(game_dir: Path) -> Path:
    ini = game_dir / "coop" / "coop.ini"
    if ini.exists():
        for line in ini.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.strip().startswith("user_dir") and "=" in line:
                v = line.split("=", 1)[1].strip()
                if v:
                    return Path(v) / "GTA San Andreas User Files"
    return game_dir / "GTA San Andreas User Files"


def archive_old_crashes(game_dir: Path, runtime: Path, label: str):
    ufd = user_files_dir(game_dir)
    dst = runtime / "crash_multiplayer" / label
    if ufd.exists():
        for pat in ("crash-*.txt", "crash-*.dmp"):
            for f in ufd.glob(pat):
                dst.mkdir(parents=True, exist_ok=True)
                try:
                    shutil.move(str(f), str(dst / f.name))
                except Exception:
                    pass
    coop_crash = game_dir / "coop" / "crash.log"
    if coop_crash.exists():
        dst.mkdir(parents=True, exist_ok=True)
        try:
            shutil.move(str(coop_crash), str(dst / f"coop_{label}.log"))
        except Exception:
            pass


def port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=0.5):
            return True
    except OSError:
        return False


def wait_port(port: int, timeout: float = 45.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if port_open(port):
            return True
        time.sleep(0.25)
    return False


def connect_tool(port: int, timeout: float = 90.0):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        c = None
        try:
            c = gt.Client(port=port, timeout=2.0)
            if c.request("ping").get("pong"):
                return gt.Tool(c)
            c.close()
        except Exception as e:
            last = e
            if c:
                try:
                    c.close()
                except Exception:
                    pass
        time.sleep(0.3)
    raise TimeoutError(f"toolkit did not answer on port {port}: {last!r}")


def start_client(label: str, game_dir: Path, injector: Path, coop_dll: Path, toolkit_dll: Path, port: int,
                 runtime: Path, ev, timeout: float = 120.0):
    archive_old_crashes(game_dir, runtime, label)
    # Always inject the DLL copy inside this game directory: SA:COOP resolves its coop/ config and
    # logs from the loaded DLL/exe location, so sharing the host DLL path would point the partner at host config.
    local_coop_dll = game_dir / coop_dll.name
    if not local_coop_dll.exists():
        raise FileNotFoundError(local_coop_dll)
    before = gta_pids()
    exe = game_dir / "gta_sa.exe"
    env = dict(os.environ)
    env["GTA_TOOLKIT_PORT"] = str(port)
    env["GTASA_RENDERER"] = "d3d9"
    env["GTASA_PORT_NO_MESSAGE_BOX"] = "1"
    proc = subprocess.Popen([str(injector), "--dll", str(local_coop_dll), str(exe)], cwd=str(game_dir), env=env)
    deadline = time.time() + 30
    pid = None
    while time.time() < deadline:
        new = gta_pids() - before
        if new:
            pid = next(iter(new))
            break
        if proc.poll() is not None:
            raise RuntimeError(f"{label}: SA:COOP injector exited early code {proc.returncode}")
        time.sleep(0.2)
    if not pid:
        raise RuntimeError(f"{label}: game process did not appear")
    injected = inject_toolkit(pid, toolkit_dll)
    ev("client_launch", label, injected, {"pid": pid, "injector_pid": proc.pid, "port": port, "toolkit_injected": injected})
    if not injected:
        raise RuntimeError(f"{label}: toolkit injection failed")
    tool = connect_tool(port, timeout=timeout)
    deadline = time.time() + timeout
    player = None
    last_err = None
    last_log = 0.0
    while time.time() < deadline:
        try:
            st = tool.state()
            player = st.get("player")
            last_err = None if player else st
            if player:
                break
        except Exception as e:
            last_err = repr(e)
            # A timed-out socket cannot be reused by the line-protocol client; reconnect.
            try:
                tool.c.close()
            except Exception:
                pass
            try:
                tool = connect_tool(port, timeout=min(5.0, max(0.5, deadline - time.time())))
            except Exception:
                pass
        if time.time() - last_log >= 5.0:
            last_log = time.time()
            ev("client_wait_player", label, False, {"state": last_err})
        time.sleep(0.5)
    if not player:
        raise RuntimeError(f"{label}: player never appeared; last={last_err!r}")
    ev("client_ready", label, True, {"pid": pid, "player": player}, start=time.time())
    return {"label": label, "game_dir": game_dir, "injector": proc, "pid": pid, "port": port, "tool": tool,
            "toolkit_dll": toolkit_dll}


def find_remote_ped(tool, target, radius=12.0, exclude_ptr=None):
    r = tool.nearby_peds(target[0], target[1], target[2], radius=radius, limit=64)
    if not r.get("ok"):
        return None, r
    cands = [e for e in r.get("entities", []) if not e.get("local") and (not exclude_ptr or e.get("ptr") != exclude_ptr)]
    if not cands:
        return None, r
    cands.sort(key=lambda e: e.get("distance", 1e9))
    return cands[0], r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host-dir", default=os.environ.get("GTA_TOOLKIT_COOP_HOST_DIR", ""))
    ap.add_argument("--partner-dir", default=os.environ.get("GTA_TOOLKIT_COOP_PARTNER_DIR", ""))
    ap.add_argument("--injector", default=os.environ.get("GTA_TOOLKIT_COOP_INJECTOR", ""))
    ap.add_argument("--coop-dll", default=os.environ.get("GTA_TOOLKIT_COOP_DLL", "coop64.dll"))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--host-port", type=int, default=56670)
    ap.add_argument("--partner-port", type=int, default=56671)
    ap.add_argument("--sync-timeout", type=float, default=120.0)
    ap.add_argument("--server-port", type=int, default=7788)
    ap.add_argument("--player-timeout", type=float, default=60.0)
    args = ap.parse_args()
    if not args.host_dir or not args.partner_dir or not args.injector:
        raise SystemExit("host-dir, partner-dir and injector are required (or set GTA_TOOLKIT_COOP_* env vars)")
    host_dir = Path(args.host_dir)
    partner_dir = Path(args.partner_dir)
    injector = Path(args.injector)
    toolkit_dll = Path(args.dll)
    runtime = Path(args.runtime)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = runtime / f"multiplayer_{stamp}.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    lf = log_path.open("a", encoding="utf-8")
    checks = []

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
        print(json.dumps(rec, ensure_ascii=False)[:600], flush=True)

    def check(name, ok, detail=None):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        ev("check", name, bool(ok), detail)

    host = partner = None
    launched_pids: list[int] = []
    injector_procs: list[subprocess.Popen] = []
    t0 = time.time()
    try:
        stale = gta_pids()
        if stale:
            raise RuntimeError(f"existing gta_sa.exe processes present: {sorted(stale)}; clean them first")
        coop_dll = Path(args.coop_dll)
        if not (host_dir / coop_dll.name).exists():
            raise FileNotFoundError(host_dir / coop_dll.name)
        if not injector.exists():
            raise FileNotFoundError(injector)

        if port_open(args.server_port):
            raise RuntimeError(f"SA:COOP server port {args.server_port} is already open; stale server?")
        host = start_client("host", host_dir, injector, coop_dll, toolkit_dll, args.host_port, runtime, ev, timeout=args.player_timeout)
        launched_pids.append(host["pid"]); injector_procs.append(host["injector"])
        check("host_toolkit_alive", bool(host["tool"].state().get("player")),
              {"state": host["tool"].state()})
        srv_up = wait_port(args.server_port, timeout=45.0)
        check("host_server_port_open", srv_up, {"port": args.server_port})
        if not srv_up:
            raise RuntimeError(f"SA:COOP host server port {args.server_port} did not open")
        # The host plugin starts its own new game once the server is up; clear that intro after,
        # not before, so the host enters shared free-play instead of playing the prologue cutscene.
        time.sleep(3.0)
        try:
            fp = host["tool"].wait_freeplay(initial_wait=2.0, timeout=15.0)
            ev("host_freeplay", "host", True, fp)
        except Exception as e:
            ev("host_freeplay", "host", False, {"error": repr(e)})
        time.sleep(1.0)
        partner = start_client("partner", partner_dir, injector, coop_dll, toolkit_dll, args.partner_port, runtime, ev, timeout=args.player_timeout)
        launched_pids.append(partner["pid"]); injector_procs.append(partner["injector"])
        check("partner_toolkit_alive", bool(partner["tool"].state().get("player")),
              {"state": partner["tool"].state()})
        try:
            fp = partner["tool"].wait_freeplay(initial_wait=0.5, timeout=8.0)
            ev("partner_freeplay", "partner", True, fp)
        except Exception as e:
            ev("partner_freeplay", "partner", False, {"error": repr(e)})

        htarget = [2495.0, -1665.0, 13.5]
        ptarget = [2497.5, -1665.0, 13.5]
        mid = [2496.25, -1665.0, 13.5]
        synced = False
        host_remote = partner_remote = None
        last_host_peds = last_partner_peds = None
        deadline = time.time() + args.sync_timeout
        last_tp = 0.0
        while time.time() < deadline:
            now = time.time()
            try:
                if now - last_tp >= 2.0:
                    host["tool"].teleport(*htarget)
                    partner["tool"].teleport(*ptarget)
                    last_tp = now
                hp, last_host_peds = find_remote_ped(host["tool"], ptarget, radius=12.0)
                pp, last_partner_peds = find_remote_ped(partner["tool"], htarget, radius=12.0)
                if hp and pp:
                    host_remote, partner_remote = hp, pp
                    synced = True
                    break
            except Exception as e:
                ev("sync_poll_error", "sync", False, {"error": repr(e)})
                break
            time.sleep(1.0)
        check("remote_player_sync", synced, {"host_remote": host_remote, "partner_remote": partner_remote,
                                              "host_entities": last_host_peds, "partner_entities": last_partner_peds})
        if synced:
            hs = host["tool"].state().get("player") or {}
            ps = partner["tool"].state().get("player") or {}
            check("teleport_positions",
                  abs(hs.get("x", 0) - htarget[0]) < 8 and abs(ps.get("x", 0) - ptarget[0]) < 8,
                  {"host": hs, "partner": ps, "host_remote": host_remote, "partner_remote": partner_remote})

            # Move the partner to a new point and verify the host's toolkit sees the replicated ped there.
            new_p = [2510.0, -1660.0, 13.5]
            moved_remote = None
            move_deadline = time.time() + 25
            next_tp = 0.0
            while time.time() < move_deadline:
                if time.time() >= next_tp:
                    partner["tool"].teleport(*new_p)
                    next_tp = time.time() + 2.0
                moved_remote, _ = find_remote_ped(host["tool"], new_p, radius=12.0)
                if moved_remote and moved_remote.get("distance", 99) < 8.0:
                    break
                time.sleep(0.5)
            check("remote_ped_follows_partner", bool(moved_remote and moved_remote.get("distance", 99) < 8.0),
                  {"host_sees": moved_remote, "target": new_p})

            # Spawn a vehicle via the host toolkit and check whether it replicates to the partner.
            vx, vy, vz = 2500.0, -1650.5, 13.5
            vr = host["tool"].spawn_vehicle(411, vx, vy, vz)
            check("host_spawn_vehicle_cmd", bool(vr.get("ok")), vr)
            host_veh = partner_veh = None
            vdeadline = time.time() + 20
            while time.time() < vdeadline:
                hv = host["tool"].nearby_vehicles(vx, vy, vz, radius=15.0, limit=32)
                if hv.get("ok") and hv.get("entities"):
                    host_veh = hv["entities"][0]
                pv = partner["tool"].nearby_vehicles(vx, vy, vz, radius=20.0, limit=32)
                if pv.get("ok"):
                    match = [e for e in pv.get("entities", []) if e.get("model") == 411]
                    if match:
                        partner_veh = match[0]
                        break
                time.sleep(0.5)
            check("spawned_vehicle_visible_on_partner", bool(partner_veh), {"host": host_veh, "partner": partner_veh})
            if vr.get("handle") is not None:
                host["tool"].delete_vehicle(int(vr["handle"]))

            # Friendly fire disabled in the test coop.ini: a host bullet aimed at the partner must not damage
            # the partner's local health state.
            hp0 = host["tool"].state().get("player") or {}
            pp0 = partner["tool"].state().get("player") or {}
            hp_before = float(pp0.get("health", 0) or 0)
            b = (gt.ScriptBuilder().op(0x06BC)
                 .f(float(hp0["x"])).f(float(hp0["y"])).f(float(hp0["z"]) + 0.6)
                 .f(float(pp0["x"])).f(float(pp0["y"])).f(float(pp0["z"]) + 0.6).i(15))
            shot = host["tool"].script(b)
            time.sleep(0.5)
            pp1 = partner["tool"].state().get("player") or {}
            hp_after = float(pp1.get("health", 0) or 0)
            check("friendly_fire_off_keeps_partner_health",
                  bool(shot.get("ok")) and hp_after >= hp_before - 0.01 and bool(pp1),
                  {"before": hp_before, "after": hp_after, "shot": shot})

            # Toolkit weapon/cheat/state commands remain functional while paired and do not crash either side.
            gw = host["tool"].give_weapon(24, 999)
            sw = host["tool"].select_weapon(24)
            st = host["tool"].state()
            check("toolkit_actions_while_paired",
                  bool(gw.get("ok") and sw.get("ok") and ((st.get("player") or {}).get("weapon") or {}).get("type") == 24),
                  {"give": gw, "select": sw, "weapon": (st.get("player") or {}).get("weapon")})
            check("both_alive_after_actions",
                  bool(host["tool"].state().get("player") and partner["tool"].state().get("player")),
                  {"host": host["tool"].state(), "partner": partner["tool"].state()})
    except Exception as e:
        ev("error", "multiplayer", False, {"error": repr(e)})
        checks.append({"name": "scenario", "ok": False, "detail": repr(e)})
    finally:
        for cl in (host, partner):
            if cl:
                try:
                    cl["tool"].c.close()
                except Exception:
                    pass
        for p in launched_pids:
            kill_pid(p)
        for p in injector_procs:
            kill_pid(p.pid)
        for pid in coop_server_pids_for([host_dir, partner_dir]):
            kill_pid(pid)
        time.sleep(0.5)
        # Safety sweep for any game process from this exact pair of directories still alive.
        leftover = gta_pids()
        if leftover:
            for pid in leftover:
                # Only terminate when no pre-existing game was present at start.
                kill_pid(pid)
        summary = {"stamp": stamp, "checks_total": len(checks),
                   "checks_passed": sum(1 for c in checks if c["ok"]),
                   "checks_failed": sum(1 for c in checks if not c["ok"]),
                   "checks": checks, "elapsed_s": round(time.time() - t0, 3),
                   "leftover_gta_pids": sorted(gta_pids())}
        ev("done", "multiplayer", summary["checks_failed"] == 0, summary)
        lf.close()
    return 0 if summary.get("checks_failed", 1) == 0 and summary.get("checks_total", 0) > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
