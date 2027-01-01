#!/usr/bin/env python3
"""Mandatory parallel dispatcher for independent single-game verification tasks.

Launches up to 12 concurrent game instances, one per task (distinct ports, distinct
campaign tasks), prepares a single test sa.ini and restores it in finally, kills
timed-out lanes and any gta_sa processes they started, and writes a work table.
Never uses a single lane when multiple independent tasks are supplied.

Usage:
  python tools/parallel_batch.py --script tools/campaign_overlooks.py \
      --tasks weather,time,combine,drowning,vehicle_water,horn_lights,rc,breakable,arrest_vehicle,garages,taxi,rollover
  # campaign scripts must accept: --task NAME --port PORT --game-dir DIR --dll DLL --runtime DIR
"""
from __future__ import annotations
import argparse, json, os, re, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
TOOLS = ROOT / "gta_toolkit" / "tools"
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(ROOT / "test_game_x64_v050")))
DEFAULT_DLL = Path(os.environ.get("GTA_TOOLKIT_DLL", str(ROOT / "gta_toolkit" / "build" / "gta_toolkit.dll")))
DEFAULT_SA = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(ROOT / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_RT = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(ROOT / "gta_toolkit" / "runtime")))
MAX_INSTANCES = 12

def gta_pids():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq gta_sa.exe", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True, errors="ignore").stdout
    pids = set()
    for line in out.splitlines():
        parts = [p.strip().strip('"') for p in line.split('","')]
        if len(parts) >= 2 and parts[0].lower() == "gta_sa.exe":
            try: pids.add(int(parts[1]))
            except ValueError: pass
    return pids

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--script", required=True, help="campaign script accepting --task/--port/--game-dir/--dll/--runtime")
    ap.add_argument("--tasks", required=True, help="comma-separated distinct tasks (12 concurrent minimum; no duplicate task unless --allow-shards)")
    ap.add_argument("--max-instances", type=int, default=MAX_INSTANCES)
    ap.add_argument("--base-port", type=int, default=56900)
    ap.add_argument("--timeout", type=float, default=150.0)
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA))
    ap.add_argument("--runtime", default=str(DEFAULT_RT))
    ap.add_argument("--allow-single", action="store_true", help="explicit reason required in --reason for inherently single-client/exclusive run; normal batches must launch 12")
    ap.add_argument("--reason", default="", help="why fewer than 2 lanes are used / why a shard repeats")
    ap.add_argument("--allow-shards", action="store_true", help="allow duplicate base task for explicit sharded batches")
    ap.add_argument("--allow-same-area", action="store_true", help="allow duplicate top-level area prefix only when field is monotonous/unavoidable; requires --reason")
    args = ap.parse_args()

    tasks = [t.strip() for t in args.tasks.split(",") if t.strip()]
    if not tasks:
        raise SystemExit("no tasks")
    if len(tasks) > MAX_INSTANCES or len(tasks) > args.max_instances:
        raise SystemExit(f"{len(tasks)} lanes requested; hard cap is {min(MAX_INSTANCES, args.max_instances)}")
    target = min(MAX_INSTANCES, args.max_instances)
    if len(tasks) < target and not args.allow_single:
        raise SystemExit(f"{len(tasks)} lanes refused: 12 concurrent game instances is the absolute minimum batch size; "
                         f"supply {target} distinct tasks/shards or pass --allow-single --reason ... for inherently exclusive work")
    if args.allow_single and not args.reason.strip():
        raise SystemExit("--allow-single requires a non-empty --reason")
    if len(set(tasks)) != len(tasks) and not args.allow_shards:
        raise SystemExit("duplicate tasks: use distinct activities or --allow-shards for explicit sharded groups")
    fams = {}
    for t in tasks:
        fam = t.split("_", 1)[0]
        fams.setdefault(fam, []).append(t)
    dups = {k: v for k, v in fams.items() if len(v) > 1}
    if dups and not (args.allow_same_area and args.reason.strip()):
        raise SystemExit(f"duplicate area families {dups}: use 12 distinct areas/prefixes per batch; only override with --allow-same-area --reason for genuinely monotonous fields")
    script = Path(args.script)
    if not script.exists():
        raise SystemExit(f"script not found: {script}")
    sa = Path(args.sa_ini)
    orig = sa.read_text(encoding="utf-8") if sa.exists() else None
    before = gta_pids()
    if before:
        raise SystemExit(f"stale gta_sa processes present: {sorted(before)}")
    rt = Path(args.runtime); rt.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    worktable = rt / f"worktable_{stamp}.jsonl"
    wt = worktable.open("w", encoding="utf-8")
    logs = []; procs = []
    try:
        if orig is not None:
            t = orig
            for k, v in [("Resolution", "Resolution=800x600x32"), ("WindowMode", "WindowMode=windowed"),
                         ("SkipDeviceWindow", "SkipDeviceWindow=1"), ("SkipIntro", "SkipIntro=1"),
                         ("RendererNote", "RendererNote="), ("RendererStarting", "RendererStarting="),
                         ("CrashReportShown", "CrashReportShown="), ("MenuStyle", "MenuStyle=0")]:
                t = re.sub(rf"(?m)^{k}=.*$", v, t)
            sa.write_text(t, encoding="utf-8")
        base_env = dict(os.environ, GTA_TOOLKIT_RENDERER="opengl", GTA_TOOLKIT_SKIP_ROADSIGN="1")
        for i, task in enumerate(tasks):
            env = dict(base_env, GTA_TOOLKIT_WINDOW_SLOT=str(i))
            log = rt / f"lane_{i}_{task}_{stamp}.log"
            lf = log.open("w", encoding="utf-8"); logs.append(lf)
            cmd = [sys.executable, str(script), "--task", task, "--port", str(args.base_port + i),
                   "--game-dir", args.game_dir, "--dll", args.dll, "--runtime", str(rt)]
            p = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, env=env)
            rec = {"t": round(time.time(), 3), "lane": i, "task": task, "port": args.base_port + i, "pid": p.pid, "status": "running"}
            wt.write(json.dumps(rec, ensure_ascii=False) + "\n"); wt.flush()
            procs.append((task, p, log))
        t0 = time.time(); deadline = t0 + args.timeout
        while time.time() < deadline and any(p.poll() is None for _, p, _ in procs):
            time.sleep(0.5)
        results = []
        for task, p, log in procs:
            if p.poll() is None:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
            lines = log.read_text(encoding="utf-8", errors="ignore").splitlines()
            last = lines[-1] if lines else ""
            rec = {"t": round(time.time(), 3), "task": task, "exit": p.returncode, "last": last[-1500:]}
            wt.write(json.dumps(rec, ensure_ascii=False) + "\n"); wt.flush()
            results.append(rec)
            print(json.dumps({"task": task, "exit": p.returncode, "last": last[:500]}, ensure_ascii=False)[:900], flush=True)
        print(json.dumps({"worktable": str(worktable), "lanes": len(tasks), "areas": sorted(fams), "tiled_windows": True, "elapsed_s": round(time.time() - t0, 1)}, ensure_ascii=False))
        return 0 if all(r["exit"] == 0 for r in results) else 1
    finally:
        for _, p, _ in procs:
            if p.poll() is None:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
        for pid in sorted(gta_pids() - before):
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)
        for lf in logs:
            try: lf.close()
            except Exception: pass
        if orig is not None:
            sa.write_text(orig, encoding="utf-8")
        wt.close()

if __name__ == "__main__":
    raise SystemExit(main())
