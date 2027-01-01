#!/usr/bin/env python3
"""Parallel campaign: discover and drive every script-created menu (streamed shops/gyms, IE09, mission menus, phone).

Each task gets its own bounded instance and unique loopback port. Results and per-check evidence go to a JSONL file
under the runtime directory. sa.ini is configured once (MenuStyle=PC, windowed 800x600) and restored at the end.
"""
from __future__ import annotations

import argparse, concurrent.futures, json, os, re, sys, threading, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt

DEFAULT_DLL = Path(os.environ.get("GTA_TOOLKIT_DLL", str(Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll")))
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(Path(__file__).resolve().parents[2] / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))


def fmt_menus(tool, sm):
    out = []
    for m in sm:
        cols = []
        for cc in m.get("columns_data", []):
            hdr = cc.get("header", "")
            items = []
            for it in cc.get("items", []):
                k = it.get("text", "")
                items.append({"key": k, "text": (tool.menu_text(k).get("text") if k else ""),
                              "first": it.get("first"), "second": it.get("second")})
            cols.append({"header": hdr, "header_text": (tool.menu_text(hdr).get("text") if hdr else ""),
                         "items": items})
        out.append({"id": m.get("id"), "type": m.get("type"), "header": m.get("header"),
                    "header_text": (tool.menu_text(m.get("header", "")).get("text") if m.get("header") else ""),
                    "total": m.get("total"), "columns": m.get("columns"),
                    "selected": m.get("selected"), "option": m.get("option"),
                    "items": m.get("items"), "columns_data": cols, "grid_colors": m.get("grid_colors")})
    return out


def task_shop(ctx, label, title, marker_base):
    pid, c, tool = gt.launch_ready(ctx.game, ctx.dll, ctx.port, timeout=35, tries=2)
    try:
        tool.add_score(50000); time.sleep(0.25)
        entries = tool.entry_exits(limit=0).get("entries", [])
        ext = next(x for x in entries if x.get("title") == title and x.get("area", 0) == 0)
        tool.teleport(ext["x"], ext["y"], ext["z"], 0)
        area = 0
        for _ in range(50):
            time.sleep(0.2)
            st = tool.state().get("player", {})
            area = st.get("area", 0)
            if area != 0:
                break
        def F(i):
            return (tool.script_global(i) or {}).get("float", 0.0)
        mx = my = mz = 0.0
        for _ in range(60):
            x, y, z = F(marker_base), F(marker_base + 4), F(marker_base + 8)
            if abs(x) > 0.01 and abs(y) > 0.01:
                mx, my, mz = x, y, z; break
            time.sleep(0.2)
        if mx or my:
            tool.teleport(mx, my, mz, area)
        sm = []
        for _ in range(150):
            time.sleep(0.15)
            sm = tool.script_menu_state().get("menus", [])
            if sm:
                break
        detail = {"label": label, "interior_area": area, "marker": [mx, my, mz],
                  "menus": fmt_menus(tool, sm)}
        ok = bool(sm)
        if sm:
            mid, hdr, tot = sm[0]["id"], sm[0]["header"], sm[0]["total"]
            tool.script_menu_select(0, menu_id=mid); time.sleep(0.1)
            tool.pad_set(ButtonCross=255); time.sleep(0.2); tool.pad_clear(); time.sleep(0.4)
            sm2 = []
            for _ in range(80):
                time.sleep(0.15)
                cur = tool.script_menu_state().get("menus", [])
                if cur and (cur[0].get("header") != hdr or cur[0].get("total") != tot or cur[0].get("total", 0) > 0):
                    sm2 = cur
                    if cur[0].get("total", 0) > 0:
                        break
            detail["after_select"] = fmt_menus(tool, sm2)
            ok = bool(sm2 and sm2[0].get("total", 0) > 0)
        return {"name": f"shop:{label}", "ok": ok, "detail": detail}
    finally:
        gt.terminate_pid(pid)


def task_gym(ctx):
    pid, c, tool = gt.launch_ready(ctx.game, ctx.dll, ctx.port, timeout=35, tries=2)
    try:
        tool.add_score(50000); time.sleep(0.25)
        tool.enter_interior(index=295)
        active = []
        for _ in range(25):
            time.sleep(0.2)
            active = [s["name"] for s in tool.active_scripts().get("scripts", []) if s.get("streamed")]
            if all(x in active for x in ("gymtrea", "gymbenc", "gymbike", "gymdumb")):
                break
        detail = {"active": active, "menus": {}}
        ok = True
        for script, hdr, off in [("gymtrea", "GYM1_F", 0x04F6), ("gymbenc", "GYM1_E", 0x0552),
                                 ("gymbike", "GYM1_D", 0x06B2), ("gymdumb", "GYM1_G", 0x0663)]:
            g = tool.script_goto(off, name=script)
            sm = []
            for _ in range(30):
                time.sleep(0.1)
                sm = [m for m in tool.script_menu_state().get("menus", []) if m.get("header") == hdr]
                if sm:
                    break
            detail["menus"][hdr] = {"goto": g, "menus": fmt_menus(tool, sm)}
            ok = ok and bool(sm and sm[0].get("total") == 10)
            tool.script_menu_clear(); time.sleep(0.15)
        return {"name": "gym:GYM1_D/E/F/G", "ok": ok, "detail": detail}
    finally:
        gt.terminate_pid(pid)


def task_ie(ctx):
    pid, c, tool = gt.launch_ready(ctx.game, ctx.dll, ctx.port, timeout=35, tries=2)
    try:
        main = next(s for s in tool.active_scripts().get("scripts", []) if s["name"].lower() == "main")
        g = tool.script_goto(0x1E7EB, name="main")
        sm = []
        for _ in range(30):
            time.sleep(0.1)
            sm = [m for m in tool.script_menu_state().get("menus", []) if m.get("header") == "IE09"]
            if sm:
                break
        ok = bool(sm and sm[0].get("total") == 7)
        return {"name": "global:IE09", "ok": ok, "detail": {"main": main, "goto": g, "menus": fmt_menus(tool, sm)}}
    finally:
        gt.terminate_pid(pid)


def task_phone(ctx):
    pid, c, tool = gt.launch_ready(ctx.game, ctx.dll, ctx.port, timeout=35, tries=2)
    try:
        ph = tool.state()["player"]["handle"]
        tool.key_set("tab", 1); time.sleep(0.2)
        pad = tool.pad_state().get("pad", {}).get("new", {})
        button4 = tool.script(gt.ScriptBuilder().op(0x00E1).i(0).i(4))
        tool.key_clear(); time.sleep(0.25)
        r1 = tool.script(gt.ScriptBuilder().op(0x0729).i(ph).i(1))
        seen = []
        for _ in range(30):
            time.sleep(0.1)
            a = {n: bool(tool.anim_active(n, "ped").get("active")) for n in ("phone_in", "phone_talk", "phone_out")}
            if a not in seen:
                seen.append(a)
            if a.get("phone_talk"):
                break
        texts = {k: (tool.menu_text(k) or {}).get("text") for k in [f"ANSWER{i}" for i in range(6)]}
        r0 = tool.script(gt.ScriptBuilder().op(0x0729).i(ph).i(0))
        ok = bool(pad.get("LeftShoulder1", 0) == 255 and button4.get("cond") and
                  any(s.get("phone_talk") for s in seen) and texts.get("ANSWER0"))
        return {"name": "phone:answer", "ok": ok,
                "detail": {"pad": pad, "button4": button4, "task_start": r1, "anim_seen": seen,
                           "answer_texts": texts}}
    finally:
        gt.terminate_pid(pid)


def task_mission(ctx, name, idx, start_rel, patch_rel, text, expect_header):
    pid, c, tool = gt.launch_ready(ctx.game, ctx.dll, ctx.port, timeout=35, tries=2)
    try:
        mm = tool.mission_menu(idx, start_rel=start_rel, patch_rel=patch_rel, text=text)
        sm = []
        for _ in range(25):
            time.sleep(0.05)
            sm = tool.script_menu_state().get("menus", [])
            if sm:
                break
        want = [m for m in sm if m.get("header") == expect_header]
        return {"name": f"mission:{name}:{expect_header or '<blank>'}", "ok": bool(want),
                "detail": {"mission_menu": mm, "menus": fmt_menus(tool, sm)}}
    finally:
        gt.terminate_pid(pid)


class Ctx:
    def __init__(self, game, dll, port):
        self.game, self.dll, self.port = game, dll, port


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--port-base", type=int, default=56700)
    ap.add_argument("--max-instances", type=int, default=10)
    ap.add_argument("--only", default="", help="comma-separated task stems: shops,gym,ie,phone,missions")
    args = ap.parse_args()
    only = {x.strip() for x in args.only.split(",") if x.strip()}
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.runtime) / f"script_menus_{stamp}.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    lf = log_path.open("a", encoding="utf-8"); lock = threading.Lock()
    def ev(kind, name, ok=None, detail=None):
        rec = {"t": round(time.time(), 3), "kind": kind, "name": name}
        if ok is not None: rec["ok"] = bool(ok)
        if detail is not None: rec["detail"] = detail
        with lock:
            lf.write(json.dumps(rec, ensure_ascii=False) + "\n"); lf.flush()
    sa_path = Path(args.sa_ini); backup = None
    if sa_path.exists():
        backup = sa_path.read_text(encoding="utf-8"); t = backup
        for k, v in [("Resolution", "Resolution=800x600x32"), ("WindowMode", "WindowMode=windowed"),
                     ("SkipDeviceWindow", "SkipDeviceWindow=1"), ("SkipIntro", "SkipIntro=1"),
                     ("RendererNote", "RendererNote="), ("RendererStarting", "RendererStarting="),
                     ("CrashReportShown", "CrashReportShown="), ("MenuStyle", "MenuStyle=0")]:
            t = re.sub(rf"(?m)^{k}=.*$", v, t)
        sa_path.write_text(t, encoding="utf-8")
    jobs = []
    if not only or "shops" in only:
        for label, title, base in [("clothes", "CLOTHGP", 0x9C60), ("tattoo", "TATTOO", 0x0A98),
                                   ("ammu", "AMMUN1", 0x0A98), ("food", "FDBURG", 0x0A98)]:
            jobs.append((f"shops:{label}", lambda ctx, l=label, t=title, b=base: task_shop(ctx, l, t, b)))
    if not only or "gym" in only:
        jobs.append(("gym", task_gym))
    if not only or "ie" in only:
        jobs.append(("ie", task_ie))
    if not only or "phone" in only:
        jobs.append(("phone", task_phone))
    if not only or "missions" in only:
        for name, idx, start_rel, patch_rel, text, hdr in [
            ("TORENO1", 75, 0x20FD, 0x23D1, "TORENO1", "DES1_34"),
            ("DESERT5", 83, 0x6E5E, 0x7251, "DSERT5", ""),
            ("PIMP", 127, 0x72A0, 0x73B7, "PIMP", "PIMP_70"),
            ("BLOOD", 128, 0x42C6, 0x444C, "BLOOD", "BLOD_06"),
            ("BCOUR81", 131, 0x29B6, 0x2B7F, "BCOU", "BCOU_81"),
            ("BCOUR82", 131, 0x2A04, 0x2B7F, "BCOU", "BCOU_82"),
            ("BCOUR80", 131, 0x2A52, 0x2B7F, "BCOU", "BCOU_80")]:
            jobs.append((f"missions:{name}",
                         lambda ctx, n=name, i=idx, s=start_rel, pr=patch_rel, t=text, h=hdr:
                         task_mission(ctx, n, i, s, pr, t, h)))
    results = []
    def run_one(index, name, fn):
        start = time.time()
        r = None
        for attempt in range(2):
            ctx = Ctx(Path(args.game_dir), Path(args.dll), args.port_base + index + attempt * 100)
            try:
                r = fn(ctx)
            except Exception as e:
                r = {"name": name, "ok": False, "detail": {"error": repr(e)}}
            r["attempt"] = attempt + 1
            if r.get("ok"):
                break
            ev("retry", name, False, {"attempt": attempt + 1, "detail": r.get("detail")})
            # Never kill other lanes' game processes here: each task's finally/launch cleanup owns its PID.
            time.sleep(0.6)
        r["elapsed_s"] = round(time.time() - start, 2)
        ev("task", name, r.get("ok"), r)
        return r
    try:
        workers = max(1, min(args.max_instances, len(jobs)))
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(run_one, i, n, fn) for i, (n, fn) in enumerate(jobs)]
            for f in concurrent.futures.as_completed(futs):
                results.append(f.result())
        ev("done", "script_menus", all(r.get("ok") for r in results),
           {"passed": sum(1 for r in results if r.get("ok")), "total": len(results)})
    finally:
        if backup is not None:
            sa_path.write_text(backup, encoding="utf-8")
        try: gt.kill_test_processes(Path(args.game_dir).name)
        except Exception: pass
        lf.close()
    print(json.dumps({"passed": sum(1 for r in results if r.get("ok")), "total": len(results),
                      "failed": [r["name"] for r in results if not r.get("ok")]}, ensure_ascii=False), flush=True)
    return 0 if results and all(r.get("ok") for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
