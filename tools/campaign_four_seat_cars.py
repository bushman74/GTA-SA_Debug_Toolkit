#!/usr/bin/env python3
"""SA:COOP four-client occupancy: 12 game instances (3 groups x 4 clients) fill every seat of all
large 4-seat cars at once (host driver + 3 passengers) on separate servers.
"""
from __future__ import annotations
import argparse, json, os, re, shutil, socket, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
import campaign_multiplayer as cm

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DLL = ROOT / "gta_toolkit" / "build" / "gta_toolkit.dll"
DEFAULT_TEMPLATE = ROOT / "test_game_x64_v050"
DEFAULT_USER_TEMPLATE = ROOT / "ud_v050_host" / "GTA San Andreas User Files"
DEFAULT_INJECTOR = ROOT / "repos" / "sa_coop" / "dist" / "SA-COOP" / "SA-COOP-x64.exe"
DEFAULT_RUNTIME = ROOT / "gta_toolkit" / "runtime"

# Cars with 4 seats total = driver + 3 passengers (max_passengers == 3), excluding the two 4-seat helis.
CARS = [400,404,405,409,413,416,418,420,421,426,427,428,438,440,445,458,459,466,467,470,479,482,490,492,498,507,516,529,
        540,546,547,550,551,560,561,566,567,579,580,582,585,596,597,598,604,609]

def port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.25):
            return True
    except OSError:
        return False

def find_veh_handle(tool, model: int, x: float, y: float, z: float, radius: float = 40.0):
    r = tool.nearby_vehicles(x, y, z, radius=radius, limit=64)
    for e in r.get("entities", []) if r.get("ok") else []:
        if int(e.get("model", -1)) == model:
            return (int(e.get("slot", 0)) << 8) | int(e.get("ref", 0))
    return -1

def link_or_copy(src: Path, dst: Path):
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)

def clone_game_dir(src: Path, dst: Path):
    if dst.exists(): shutil.rmtree(dst)
    for r, dirs, files in os.walk(src):
        rel = Path(r).relative_to(src)
        # do not hardlink mutable logs/worlds/tests
        if rel.parts and rel.parts[0] == "gtasamf":
            continue
        for d in dirs:
            (dst / rel / d).mkdir(parents=True, exist_ok=True)
        (dst / rel).mkdir(parents=True, exist_ok=True)
        for f in files:
            rp = (rel / f).as_posix()
            if rp == "coop/coop.ini" or rp.startswith("coop/coop.log") or rp.startswith("coop/coop.old") or \
               rp.startswith("coop/crash") or rp.startswith("coop/world/") or rp.startswith("coop/test/") or \
               rp in ("launcher.log", "coop/testbot.log"):
                continue
            link_or_copy(Path(r) / f, dst / rel / f)
    for d in ("coop/world", "coop/test", "gtasamf/logs"):
        (dst / d).mkdir(parents=True, exist_ok=True)

def prepare(root: Path, template: Path, user_template: Path, injector: Path, toolkit: Path):
    if root.exists():
        # only remove our previous scratch tree
        shutil.rmtree(root)
    root.mkdir(parents=True)
    host_ini = (template / "coop" / "coop.ini").read_text(encoding="utf-8", errors="ignore")
    join_ini = (ROOT / "test_game_x64_v050_b" / "coop" / "coop.ini").read_text(encoding="utf-8", errors="ignore")
    clients = []
    for g in range(3):
        server = 7900 + 2 * g
        for c in range(4):
            idx = g * 4 + c
            label = f"g{g}c{c}"
            gd = root / "game" / label
            clone_game_dir(template, gd)
            ud = root / "ud" / label
            ufd = ud / "GTA San Andreas User Files"
            shutil.copytree(user_template, ufd, dirs_exist_ok=True)
            # normalise the isolated user sa.ini
            sap = ufd / "sa.ini"
            if sap.exists():
                t = sap.read_text(encoding="utf-8", errors="ignore")
                for k, v in [("Resolution", "Resolution=800x600x32"), ("WindowMode", "WindowMode=windowed"),
                             ("SkipDeviceWindow", "SkipDeviceWindow=1"), ("SkipIntro", "SkipIntro=1"),
                             ("Renderer", "Renderer=opengl")]:
                    t = re.sub(rf"(?m)^{k}=.*$", v, t)
                sap.write_text(t, encoding="utf-8")
            ini = host_ini if c == 0 else join_ini
            def setv(text, key, val):
                pat = rf"(?m)^{re.escape(key)}\s*=.*$"
                if re.search(pat, text):
                    return re.sub(pat, lambda _m, k=key, v=val: f"{k} = {v}", text)
                return text
            ini = setv(ini, "name", f"Seat{g}H{1 if c==0 else c}" if c == 0 else f"Seat{g}P{c}")
            ini = setv(ini, "mode", "host" if c == 0 else "join")
            ini = setv(ini, "host", "127.0.0.1")
            ini = setv(ini, "port", str(server))
            ini = setv(ini, "password", "")
            ini = setv(ini, "max_players", "4")
            ini = setv(ini, "user_dir", str(ud))
            ini = setv(ini, "last_host", "")
            ini = setv(ini, "last_join", "")
            ini = setv(ini, "last_port", "")
            (gd / "coop" / "coop.ini").write_text(ini, encoding="utf-8")
            clients.append({"g": g, "c": c, "idx": idx, "dir": gd, "ud": ud, "server": server,
                            "toolkit_port": 58700 + idx, "name": f"g{g}c{c}", "pid": None, "proc": None, "tool": None})
    return clients

def start_game(cl: dict, injector: Path, toolkit: Path):
    before = cm.gta_pids()
    env = dict(os.environ)
    env["GTA_TOOLKIT_PORT"] = str(cl["toolkit_port"])
    env["GTASA_RENDERER"] = "opengl"
    env["GTA_TOOLKIT_RENDERER"] = "opengl"
    env["GTASA_PORT_NO_MESSAGE_BOX"] = "1"
    local_dll = cl["dir"] / "coop64_test.dll"
    proc = subprocess.Popen([str(injector), "--dll", str(local_dll), str(cl["dir"] / "gta_sa.exe")],
                            cwd=str(cl["dir"]), env=env)
    cl["proc"] = proc
    deadline = time.time() + 25
    pid = None
    while time.time() < deadline:
        new = cm.gta_pids() - before
        if new:
            pid = next(iter(new)); break
        if proc.poll() is not None: raise RuntimeError(f"{cl['name']}: injector exited {proc.returncode}")
        time.sleep(.04)
    if not pid: raise RuntimeError(f"{cl['name']}: game pid not found")
    cl["pid"] = pid
    return cl

def inject_clients(clients: list, toolkit: Path, timeout: float = 35.0):
    results = {}
    def one(cl):
        try: results[cl["name"]] = bool(cm.inject_toolkit(cl["pid"], toolkit))
        except Exception as e: results[cl["name"]] = False
    threads = [threading.Thread(target=one, args=(cl,), daemon=True) for cl in clients]
    for t in threads: t.start()
    end = time.time() + timeout
    while any(t.is_alive() for t in threads) and time.time() < end:
        gt.accept_device_selection()
        time.sleep(.15)
    for t in threads: t.join(max(.1, end - time.time()))
    bad = [cl["name"] for cl in clients if not results.get(cl["name"])]
    if bad: raise RuntimeError(f"toolkit inject failed: {bad}")

def wait_ready(cl: dict, timeout=70.0):
    deadline = time.time() + timeout
    tool = None; next_new = 0.0
    while time.time() < deadline:
        try:
            gt.accept_device_selection()
            if tool is None:
                tool = cm.connect_tool(cl["toolkit_port"], timeout=5.0)
            st = tool.state()
            if st.get("player"):
                cl["tool"] = tool
                if cl["c"] == 0:
                    try: tool.wait_freeplay(initial_wait=3.0, timeout=16.0)
                    except Exception: pass
                    time.sleep(.8)
                    for _ in range(4):
                        try: tool.skip_prologue()
                        except Exception: pass
                        time.sleep(.3)
                    try: tool.wait_freeplay(initial_wait=.2, timeout=10.0)
                    except Exception: pass
                else:
                    try: tool.wait_freeplay(initial_wait=.5, timeout=8.0)
                    except Exception: pass
                return cl
            if cl["c"] == 0 and time.time() >= next_new:
                try:
                    ms = tool.menu_state()
                    if ms.get("active") and ms.get("textures_loaded"):
                        tool.new_game()
                        next_new = time.time() + 2.5
                except Exception: pass
        except Exception:
            try:
                if tool and tool.c: tool.c.close()
            except Exception: pass
            tool = None
        time.sleep(.4)
    raise RuntimeError(f"{cl['name']}: player never ready")

def run_parallel(fn, items, timeout=140.0):
    threads = []; errors = []
    def wrap(it):
        try: fn(it)
        except Exception as e: errors.append((it.get("name"), repr(e)))
    for it in items:
        t = threading.Thread(target=wrap, args=(it,), daemon=True); t.start(); threads.append(t)
    end = time.time() + timeout
    for t in threads:
        t.join(max(0.1, end - time.time()))
    return errors

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT / "scratch" / "four_seat_clients"))
    ap.add_argument("--template", default=str(DEFAULT_TEMPLATE))
    ap.add_argument("--user-template", default=str(DEFAULT_USER_TEMPLATE))
    ap.add_argument("--injector", default=str(DEFAULT_INJECTOR))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--offset", type=int, default=0)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    if cm.gta_pids():
        raise SystemExit(f"stale gta_sa processes present: {sorted(cm.gta_pids())}")
    for p in (7900, 7902, 7904):
        if port_open(p): raise SystemExit(f"SA:COOP port {p} already open")
    root = Path(args.root)
    clients = prepare(root, Path(args.template), Path(args.user_template), Path(args.injector), Path(args.dll))
    models = CARS[args.offset:args.offset + args.limit] if args.limit else CARS[args.offset:]
    # start 3 hosts, open their servers, then 9 joiners
    results = {"groups": {}, "checks_total": 0, "checks_passed": 0, "checks_failed": 0, "rows": []}
    t0 = time.time()
    try:
        hosts = [cl for cl in clients if cl["c"] == 0]
        for cl in hosts:
            start_game(cl, Path(args.injector), Path(args.dll)); time.sleep(.25)
        inject_clients(hosts, Path(args.dll))
        herr = run_parallel(lambda cl: wait_ready(cl, 60.0), hosts, timeout=100.0)
        if herr: raise RuntimeError(f"host wait failed: {herr}")
        for p in (7900, 7902, 7904):
            deadline = time.time() + 45
            while time.time() < deadline and not port_open(p):
                gt.accept_device_selection(); time.sleep(.3)
            if not port_open(p): raise RuntimeError(f"server port {p} did not open")
        time.sleep(1.5)
        partners_all = [cl for cl in clients if cl["c"] != 0]
        for cl in partners_all:
            start_game(cl, Path(args.injector), Path(args.dll)); time.sleep(.18)
        inject_clients(partners_all, Path(args.dll))
        perr = run_parallel(lambda cl: wait_ready(cl, 55.0), partners_all, timeout=85.0)
        if perr: raise RuntimeError(f"partner wait failed: {perr}")
        # wait for each group's four clients to be online and see three remote peds near a meeting point
        center = (2498.0, -1665.0, 13.5)
        group_ready = {}
        for g in range(3):
            gcl = [cl for cl in clients if cl["g"] == g]
            ok = False; counts = [0,0,0,0]
            deadline = time.time() + 70
            last_tp = 0
            while time.time() < deadline:
                gt.accept_device_selection()
                now = time.time()
                if now - last_tp >= 2.0:
                    for j, cl in enumerate(gcl):
                        cl["tool"].teleport(center[0] + (j - 1.5) * 1.2, center[1], center[2])
                    last_tp = now
                counts = []
                for cl in gcl:
                    try:
                        r = cl["tool"].nearby_peds(center[0], center[1], center[2], radius=25.0, limit=64)
                        ents = r.get("entities", []) if r.get("ok") else []
                        remote = [e for e in ents if not e.get("local")]
                        counts.append(len(remote))
                    except Exception:
                        counts.append(0)
                if all(c >= 3 for c in counts):
                    ok = True; break
                time.sleep(.8)
            group_ready[g] = (ok, counts)
            results["groups"][f"g{g}_ready"] = {"ok": ok, "remote_counts": counts}
            if ok:
                results["checks_total"] += 1; results["checks_passed"] += 1
            else:
                results["checks_total"] += 1; results["checks_failed"] += 1
        # run each group's models in parallel threads
        group_models = {g: [m for i, m in enumerate(models) if i % 3 == g] for g in range(3)}
        def run_group(g):
            gcl = [cl for cl in clients if cl["g"] == g]
            ready, counts = group_ready[g]
            out = results["groups"].setdefault(f"g{g}", {"ready": ready, "remote_counts": counts, "models": []})
            if not ready:
                out["skipped_reason"] = "clients not synced"
                return
            for j, cl in enumerate(gcl):
                try: cl["tool"].teleport(center[0] + (j-1.5)*1.2, center[1], center[2])
                except Exception: pass
            time.sleep(.4)
            offsets = [(0.0, 0.0), (14.0, 0.0), (14.0, 12.0), (0.0, 12.0)]
            def place(idx):
                ox, oy = offsets[idx % 4]
                return (center[0] + ox, center[1] + oy, center[2])
            prefetch = None
            gmodels = group_models[g]
            for mi, model in enumerate(gmodels):
                detail = {"model": model, "members": []}
                host = gcl[0]; partners = gcl[1:]
                h = -1; ph = int((host["tool"].state().get("player") or {}).get("handle", -1))
                try:
                    tm = {"t0": time.time()}
                    if prefetch and prefetch.get("model") == model and prefetch.get("ok"):
                        sv = prefetch["sv"]; pos = prefetch["pos"]; tm["spawn"] = prefetch["spawn_done"]
                        detail["prefetched"] = True
                    else:
                        pos = place(mi)
                        sv = host["tool"].spawn_vehicle(model, pos[0], pos[1], pos[2] + 0.4, 0.0)
                        tm["spawn"] = time.time()
                    prefetch = None
                    h = sv.get("handle", -1); detail["spawn"] = sv
                    if not (sv.get("ok") and isinstance(h, int) and h >= 0):
                        out["models"].append(detail); results["rows"].append(detail); continue
                    host["tool"].warp_vehicle(h); time.sleep(.22)
                    hs = host["tool"].state(); hpl = hs.get("player") or {}
                    detail["host_driver"] = (hpl.get("vehicle") or {}).get("model") if isinstance(hpl.get("vehicle"), dict) else None
                    # partners find mirror and warp into seats 0,1,2 concurrently
                    def join_partner(pair):
                        j, cl = pair; pv = -1
                        deadline = time.time() + 3.5
                        while time.time() < deadline:
                            pv = find_veh_handle(cl["tool"], model, pos[0], pos[1], pos[2], 35.0)
                            if pv >= 0: break
                            time.sleep(.07)
                        if pv >= 0:
                            cl["tool"].warp_passenger(pv, j)
                        return {"client": cl["name"], "find": pv}
                    with ThreadPoolExecutor(max_workers=3) as ex:
                        detail["members"] = list(ex.map(join_partner, list(enumerate(partners))))
                    tm["join"] = time.time()
                    time.sleep(.12)
                    # poll host occupancy; check partner states concurrently only once host shows 3 passenger slots
                    ok = False; last = {}
                    deadline = time.time() + 4.0
                    while time.time() < deadline:
                        hv = host["tool"].vehicle_info(h)
                        pax = hv.get("passengers") if isinstance(hv.get("passengers"), list) else []
                        n_pass = sum(1 for x in pax[:8] if isinstance(x, int) and x >= 0)
                        host_st = host["tool"].state().get("player") or {}
                        host_in = isinstance(host_st.get("vehicle"), dict) and (host_st.get("vehicle") or {}).get("model") == model
                        if host_in and n_pass == 3 and hv.get("driver", -1) >= 0:
                            def pstate(cl):
                                st = cl["tool"].state().get("player") or {}
                                return (st.get("vehicle") or {}).get("model") if isinstance(st.get("vehicle"), dict) else None
                            with ThreadPoolExecutor(max_workers=3) as ex:
                                mem_states = list(ex.map(pstate, partners))
                            all_in = all(vm == model for vm in mem_states)
                            last = {"host_in": True, "host_info": {k: hv.get(k) for k in ("valid", "model", "driver", "passengers", "num_passengers", "max_passengers")},
                                    "partner_models": mem_states, "all_partners_in": all_in, "passenger_slots_full": True}
                            if all_in: ok = True; break
                        else:
                            last = {"host_in": host_in, "host_info": {k: hv.get(k) for k in ("valid", "model", "driver", "passengers", "num_passengers", "max_passengers")},
                                    "partner_models": None, "all_partners_in": False, "passenger_slots_full": n_pass == 3}
                        time.sleep(.08)
                    tm["occ"] = time.time()
                    detail["result"] = last
                    detail["timing"] = {"spawn": round(tm["spawn"] - tm["t0"], 2), "join": round(tm["join"] - tm["t0"], 2), "occ": round(tm["occ"] - tm["t0"], 2)}
                    # each partner's local vehicle layout snapshot
                    for cl in partners:
                        try:
                            pv2 = find_veh_handle(cl["tool"], model, pos[0], pos[1], pos[2], 35.0)
                            if pv2 >= 0:
                                vi = cl["tool"].vehicle_info(pv2)
                                detail.setdefault("member_info", []).append({k: vi.get(k) for k in ("model", "driver", "passengers", "num_passengers", "max_passengers")})
                        except Exception: pass
                    detail["ok"] = bool(ok)
                    results["checks_total"] += 1
                    if ok: results["checks_passed"] += 1
                    else: results["checks_failed"] += 1
                    out["models"].append(detail); results["rows"].append(detail)
                    # pre-spawn the next model before cleanup so its network mirror replicates while we leave
                    if mi + 1 < len(gmodels):
                        nmodel = gmodels[mi + 1]; npos = place(mi + 1)
                        try:
                            nsv = host["tool"].spawn_vehicle(nmodel, npos[0], npos[1], npos[2] + 0.4, 0.0)
                            prefetch = {"model": nmodel, "sv": nsv, "pos": npos,
                                        "ok": bool(nsv.get("ok") and isinstance(nsv.get("handle"), int) and nsv.get("handle", -1) >= 0),
                                        "spawn_done": time.time()}
                        except Exception:
                            prefetch = None
                    # cleanup in parallel: all clients leave, then host deletes the current car
                    def leave(cl):
                        try: cl["tool"].leave_vehicle()
                        except Exception: pass
                    with ThreadPoolExecutor(max_workers=4) as ex:
                        list(ex.map(leave, gcl))
                    time.sleep(.05)
                    try: host["tool"].delete_vehicle(h)
                    except Exception: pass
                    h = -1
                    tm["end"] = time.time()
                    detail["timing"]["total"] = round(tm["end"] - tm["t0"], 2)
                    print(f"[g{g}] model {model} ok={ok} timing={detail['timing']}", flush=True)
                    time.sleep(.06)
                except Exception as e:
                    detail["exception"] = repr(e); detail["ok"] = False
                    out["models"].append(detail); results["rows"].append(detail)
                    results["checks_total"] += 1; results["checks_failed"] += 1
                    if isinstance(h, int) and h >= 0:
                        try: host["tool"].leave_vehicle(); host["tool"].delete_vehicle(h)
                        except Exception: pass
        threads = [threading.Thread(target=run_group, args=(g,), daemon=True) for g in range(3)]
        for t in threads: t.start()
        for t in threads: t.join()
        results["elapsed_s"] = round(time.time() - t0, 2)
        results["ok"] = results["checks_failed"] == 0 and results["checks_total"] > 0
        results["passed_models"] = sum(1 for r in results["rows"] if r.get("ok"))
        results["failed_models"] = [r["model"] for r in results["rows"] if not r.get("ok")]
    except Exception as e:
        import traceback; results["error"] = repr(e); results["traceback"] = traceback.format_exc()[-1200:]
        results["ok"] = False
    finally:
        for cl in clients:
            try:
                if cl.get("tool") and cl["tool"].c: cl["tool"].c.close()
            except Exception: pass
            try: cm.kill_pid(cl.get("pid"))
            except Exception: pass
            try:
                if cl.get("proc") and cl["proc"].poll() is None: cm.kill_pid(cl["proc"].pid)
            except Exception: pass
        try:
            for pid in cm.coop_server_pids_for([c["dir"] for c in clients]):
                cm.kill_pid(pid)
        except Exception: pass
        time.sleep(.5)
        for pid in cm.gta_pids():
            cm.kill_pid(pid)
        outfile = Path(args.runtime) / f"four_seat_cars_{time.strftime('%Y%m%d_%H%M%S')}.json"
        outfile.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"ok": results.get("ok"), "elapsed_s": results.get("elapsed_s"), "checks_total": results.get("checks_total"),
                          "checks_passed": results.get("checks_passed"), "checks_failed": results.get("checks_failed"),
                          "groups": {k: {"ok": v.get("ok") if isinstance(v, dict) else v, "remote_counts": v.get("remote_counts") if isinstance(v, dict) else None} for k, v in results.get("groups", {}).items()},
                          "passed_models": results.get("passed_models"), "failed_models": results.get("failed_models"),
                          "error": results.get("error"), "file": str(outfile)}, ensure_ascii=False), flush=True)
    raise SystemExit(0 if results.get("ok") else 1)

if __name__ == "__main__":
    main()
