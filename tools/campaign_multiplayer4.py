#!/usr/bin/env python3
"""Optional SA:COOP four-client probe (host + three partners, the server's maximum).

Uses only external SA:COOP installations selected by arguments/environment; injects the standalone toolkit into all
four game processes and checks that each sees the other three remote players, that all remain controllable, and that
a host-spawned vehicle replicates. All processes are terminated in finally.
"""
from __future__ import annotations

import argparse, json, os, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
import campaign_multiplayer as cm

DEFAULT_DLL = Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll"
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host-dir", default=os.environ.get("GTA_TOOLKIT_COOP_HOST_DIR", ""))
    ap.add_argument("--partner-dir", default=os.environ.get("GTA_TOOLKIT_COOP_PARTNER_DIR", ""))
    ap.add_argument("--partner2-dir", default=os.environ.get("GTA_TOOLKIT_COOP_PARTNER2_DIR", ""))
    ap.add_argument("--partner3-dir", default=os.environ.get("GTA_TOOLKIT_COOP_PARTNER3_DIR", ""))
    ap.add_argument("--injector", default=os.environ.get("GTA_TOOLKIT_COOP_INJECTOR", ""))
    ap.add_argument("--coop-dll", default=os.environ.get("GTA_TOOLKIT_COOP_DLL", "coop64.dll"))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--host-port", type=int, default=56710)
    ap.add_argument("--partner1-port", type=int, default=56711)
    ap.add_argument("--partner2-port", type=int, default=56712)
    ap.add_argument("--partner3-port", type=int, default=56713)
    ap.add_argument("--server-port", type=int, default=7788)
    ap.add_argument("--player-timeout", type=float, default=90.0)
    ap.add_argument("--sync-timeout", type=float, default=100.0)
    args = ap.parse_args()
    if not all((args.host_dir, args.partner_dir, args.partner2_dir, args.partner3_dir, args.injector)):
        raise SystemExit("host-dir and three partner dirs plus injector are required")
    host_dir = Path(args.host_dir)
    partner_dirs = [Path(args.partner_dir), Path(args.partner2_dir), Path(args.partner3_dir)]
    injector = Path(args.injector)
    toolkit_dll = Path(args.dll)
    runtime = Path(args.runtime)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = runtime / f"multiplayer4_{stamp}.jsonl"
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

    clients = []
    launched_pids = []
    injector_procs = []
    t0 = time.time()
    summary = {}
    try:
        coop_dll = Path(args.coop_dll)
        if not (host_dir / coop_dll.name).exists():
            raise FileNotFoundError(host_dir / coop_dll.name)
        if not injector.exists():
            raise FileNotFoundError(injector)
        stale = cm.gta_pids()
        if stale:
            raise RuntimeError(f"existing gta_sa.exe processes present: {sorted(stale)}")
        if cm.port_open(args.server_port):
            raise RuntimeError(f"SA:COOP server port {args.server_port} is already open")
        host = cm.start_client("host", host_dir, injector, coop_dll, toolkit_dll, args.host_port, runtime, ev,
                               timeout=args.player_timeout)
        clients.append(host)
        launched_pids.append(host["pid"]); injector_procs.append(host["injector"])
        check("host_toolkit_alive", bool(host["tool"].state().get("player")), {"state": host["tool"].state()})
        srv_up = cm.wait_port(args.server_port, timeout=45.0)
        check("host_server_port_open", srv_up, {"port": args.server_port})
        if not srv_up:
            raise RuntimeError("SA:COOP server port did not open")
        time.sleep(3.0)
        try:
            fp = host["tool"].wait_freeplay(initial_wait=2.0, timeout=15.0)
            ev("host_freeplay", "host", True, fp)
        except Exception as e:
            ev("host_freeplay", "host", False, {"error": repr(e)})
        time.sleep(1.0)
        ports = [args.partner1_port, args.partner2_port, args.partner3_port]
        for n, (pdir, port) in enumerate(zip(partner_dirs, ports), start=1):
            label = f"partner{n}"
            cl = cm.start_client(label, pdir, injector, coop_dll, toolkit_dll, port, runtime, ev,
                                 timeout=args.player_timeout)
            clients.append(cl)
            launched_pids.append(cl["pid"]); injector_procs.append(cl["injector"])
            check(f"{label}_toolkit_alive", bool(cl["tool"].state().get("player")), {"state": cl["tool"].state()})
            try:
                fp = cl["tool"].wait_freeplay(initial_wait=0.5, timeout=8.0)
                ev(f"{label}_freeplay", label, True, fp)
            except Exception as e:
                ev(f"{label}_freeplay", label, False, {"error": repr(e)})
            time.sleep(0.5)

        targets = [[2495.0, -1665.0, 13.5], [2497.5, -1665.0, 13.5],
                   [2500.0, -1665.0, 13.5], [2502.5, -1665.0, 13.5]]
        mid = [2498.75, -1665.0, 13.5]
        synced = False
        counts = [0, 0, 0, 0]
        host_entities = None
        deadline = time.time() + args.sync_timeout
        last_tp = 0.0
        while time.time() < deadline:
            now = time.time()
            try:
                if now - last_tp >= 2.0:
                    for cl, tgt in zip(clients, targets):
                        cl["tool"].teleport(*tgt)
                    last_tp = now
                counts = []
                for ci, cl in enumerate(clients):
                    r = cl["tool"].nearby_peds(mid[0], mid[1], mid[2], radius=18.0, limit=64)
                    ents = r.get("entities", []) if r.get("ok") else []
                    remote = [e for e in ents if not e.get("local")]
                    counts.append(len(remote))
                    if ci == 0:
                        host_entities = r
                if all(c >= 3 for c in counts):
                    synced = True
                    break
            except Exception as e:
                ev("sync_poll_error", "sync", False, {"error": repr(e)})
                break
            time.sleep(1.0)
        check("four_clients_each_see_three_remote_players", synced,
              {"counts": counts, "host_entities": host_entities})

        # Host-spawned vehicle replication to one partner.
        vx, vy, vz = 2500.0, -1650.5, 13.5
        vr = host["tool"].spawn_vehicle(411, vx, vy, vz)
        check("host_spawn_vehicle_cmd", bool(vr.get("ok")), vr)
        partner_veh = None
        vdeadline = time.time() + 20
        while time.time() < vdeadline:
            pv = clients[1]["tool"].nearby_vehicles(vx, vy, vz, radius=20.0, limit=32)
            if pv.get("ok"):
                match = [e for e in pv.get("entities", []) if e.get("model") == 411]
                if match:
                    partner_veh = match[0]
                    break
            time.sleep(0.5)
        check("spawned_vehicle_visible_on_partner1", bool(partner_veh), {"partner1": partner_veh})
        if vr.get("handle") is not None:
            host["tool"].delete_vehicle(int(vr["handle"]))

        gw = host["tool"].give_weapon(24, 999)
        sw = host["tool"].select_weapon(24)
        all_alive = all(bool(cl["tool"].state().get("player")) for cl in clients)
        weapon = ((host["tool"].state().get("player") or {}).get("weapon") or {})
        check("toolkit_actions_four_clients",
              bool(gw.get("ok") and sw.get("ok") and weapon.get("type") == 24 and all_alive),
              {"weapon": weapon, "all_alive": all_alive})
    except Exception as e:
        ev("error", "multiplayer4", False, {"error": repr(e)})
        checks.append({"name": "scenario", "ok": False, "detail": repr(e)})
    finally:
        for cl in clients:
            try:
                cl["tool"].c.close()
            except Exception:
                pass
        for p in launched_pids:
            cm.kill_pid(p)
        for p in injector_procs:
            cm.kill_pid(p.pid)
        for pid in cm.coop_server_pids_for([host_dir] + partner_dirs):
            cm.kill_pid(pid)
        time.sleep(0.5)
        leftover = cm.gta_pids()
        for pid in leftover:
            cm.kill_pid(pid)
        summary = {"stamp": stamp, "checks_total": len(checks),
                   "checks_passed": sum(1 for c in checks if c["ok"]),
                   "checks_failed": sum(1 for c in checks if not c["ok"]),
                   "checks": checks, "elapsed_s": round(time.time() - t0, 3),
                   "leftover_gta_pids": sorted(cm.gta_pids())}
        ev("done", "multiplayer4", summary["checks_failed"] == 0, summary)
        lf.close()
    return 0 if summary.get("checks_failed", 1) == 0 and summary.get("checks_total", 0) > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
