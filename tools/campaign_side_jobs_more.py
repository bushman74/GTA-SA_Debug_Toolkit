#!/usr/bin/env python3
"""More side activities / jobs: mission-script jobs and streamed GF/casino-area scripts.

12 lanes: TRUCK, QUARRY, BLOOD, FREIGHT, KICKSTA, POOL2, LOWR mission scripts; streamed DEBT,
GFSEX ($1304/$1308), DANCE, VALET initialization globals and GFDATE ($93EC/$93F0).
Clears side-job gating globals first. Checks the script label is active (or initialization globals
for streamed scripts that wait for a world object).
"""
from __future__ import annotations
import argparse, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_overlooks import DEFAULT_DLL, DEFAULT_GAME, DEFAULT_RUNTIME, launch

MISSIONS = {"truck": (117, "truck"), "quarry": (118, "quarry"), "blood": (128, "blood"),
            "freight": (126, "freight"), "kicksta": (129, "kicksta"), "pool": (8, "pool2"),
            "lowr": (9, "lowr")}
STREAMED = {"debt": "debt", "gf_sex": "gfsex", "dance": "dance", "valet": "valet", "gf_date": "gfdate"}

def check(checks, name, ok, detail=None):
    checks.append({"name": name, "ok": bool(ok), "detail": detail})
    print(json.dumps({"check": name, "ok": bool(ok), "detail": detail}, ensure_ascii=False)[:1000], flush=True)

def active_names(tool):
    return [str(s.get("name", "")).lower() for s in ((tool.active_scripts() or {}).get("scripts") or [])]

def run(task, tool, checks):
    for g in (0x0664, 0x0618, 0x02D4, 0x0250, 0x02D8, 0x027C, 0x0294, 0x0280):
        tool.script_global(g, value=0)
    time.sleep(.2)
    if task in MISSIONS:
        idx, want = MISSIONS[task]
        lr = tool.launch_mission(idx); time.sleep(1.0)
        ns = active_names(tool); hit = any(want in n for n in ns)
        p = tool.state().get("player") or {}
        check(checks, task + "_started", bool(lr.get("ok") and hit and p),
              {"mission": idx, "launch": lr, "want_label": want, "active": ns, "hit": hit,
               "hud": [tool.hud_text().get("message", ""), tool.hud_text().get("help", "")]})
    elif task in ("debt", "gf_sex", "dance"):
        script = task; want = STREAMED[task]
        lr = tool.load_streamed_script(name=script); time.sleep(.2)
        sr = tool.start_streamed_script(name=script); time.sleep(1.0)
        ns = active_names(tool); hit = any(want in n for n in ns)
        detail = {"script": script, "load": lr, "start": sr, "want_label": want, "active": ns, "hit": hit}
        ok = bool(lr.get("ok") and sr.get("ok") and hit)
        if task == "gf_sex":
            g1304 = (tool.script_global(0x1304) or {}).get("int")
            g1308 = (tool.script_global(0x1308) or {}).get("int")
            detail.update({"g1304": g1304, "g1308": g1308})
            ok = ok and g1304 == 50 and g1308 == 1
        check(checks, task + "_started", ok, detail)
    elif task == "valet":
        lr = tool.load_streamed_script(name="valet"); time.sleep(.2)
        sr = tool.start_streamed_script(name="valet"); time.sleep(.8)
        vals = {hex(g): (tool.script_global(g) or {}).get("int") for g in (0x1D6C, 0x1DA0, 0x1D7C, 0x1D80, 0x1D84)}
        ok = bool(lr.get("ok") and sr.get("ok") and vals["0x1d6c"] == 1 and vals["0x1da0"] == 0)
        check(checks, "valet_initialized", ok, {"load": lr, "start": sr, "globals": vals})
    elif task == "gf_date":
        lr = tool.load_streamed_script(name="gf_date"); time.sleep(.2)
        sr = tool.start_streamed_script(name="gf_date"); time.sleep(.8)
        gi = (tool.script_global(0x93EC) or {}).get("int")
        gf = (tool.script_global(0x93F0) or {}).get("float")
        ok = bool(lr.get("ok") and sr.get("ok") and gi == 30 and gf is not None and abs(float(gf) - 30.0) < 0.01)
        check(checks, "gf_date_initialized", ok, {"load": lr, "start": sr, "g93ec": gi, "g93f0": gf})
    else:
        raise ValueError(task)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--task", required=True)
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME)); ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT); ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args(); stamp = time.strftime("%Y%m%d_%H%M%S")
    out = Path(args.runtime) / f"sidejobs_{args.task}_{stamp}.json"; checks = []
    res = {"task": args.task, "ok": False, "checks": checks}; pid = client = None
    try:
        pid, client, tool = launch(args.port, args.game_dir, args.dll)
        try: client.sock.settimeout(45.0)
        except Exception: pass
        run(args.task, tool, checks); res["ok"] = bool(checks and all(c["ok"] for c in checks))
    except Exception as e:
        import traceback; res["error"] = repr(e); res["traceback"] = traceback.format_exc()[-800:]
    finally:
        if client:
            try: client.close()
            except Exception: pass
        if pid:
            try: gt.terminate_pid(pid)
            except Exception: pass
        time.sleep(.25); out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"task": args.task, "ok": res.get("ok"), "failed": [c["name"] for c in checks if not c["ok"]],
                      "error": res.get("error")}, ensure_ascii=False)[:700], flush=True)
    sys.exit(0 if res.get("ok") else 1)

if __name__ == "__main__":
    main()
