#!/usr/bin/env python3
"""Timed campaign over all eWeaponType values 0..46: give + select each and verify active weapon."""
from __future__ import annotations
import argparse, json, os, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt

DEFAULT_DLL = Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll"
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(Path(__file__).resolve().parents[2] / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_RUNTIME = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(Path(__file__).resolve().parent.parent / "runtime")))


def weapon_names(data_dir: Path) -> dict[int, str]:
    # Names as used by weapon.dat's $ lines, in slot/skill order; only used as labels.
    path = data_dir / "weapon.dat"
    names: list[str] = []
    if path.exists():
        seen = set()
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("$ "):
                parts = line[2:].split()
                if len(parts) >= 1:
                    n = parts[0].lower()
                    if n not in seen:
                        seen.add(n); names.append(n)
    return {i: (names[i] if i < len(names) else str(i)) for i in range(47)}


def run_campaign(tool, game_dir, ev, delay=0.06, ids=None, shard=None):
    t_campaign = time.time()
    names = weapon_names(Path(game_dir) / "data")
    weapons = list(range(47))
    if ids:
        wanted = set(ids)
        weapons = [w for w in weapons if w in wanted]
    if shard:
        idx, total = shard
        weapons = [w for i, w in enumerate(weapons) if i % total == idx]
    summary = {"total": len(weapons), "passed": 0, "failed": 0, "failures": [], "elapsed_s": 0.0}
    for w in weapons:
        start = time.time()
        g = tool.give_weapon(w, 100)
        sel = tool.select_weapon(w)
        time.sleep(delay)
        st = tool.state()
        p = st.get("player") or {}
        weapon = p.get("weapon") or {}
        ok = bool(g.get("ok") and sel.get("ok") and p and weapon.get("type") == w)
        if ok:
            summary["passed"] += 1
        else:
            summary["failed"] += 1
            summary["failures"].append({"weapon": w, "name": names.get(w), "give": g, "select": sel, "state_weapon": weapon})
        ev("weapon", f"{w} {names.get(w)}", ok, {"give_ok": g.get("ok"), "select_ok": sel.get("ok"), "state_weapon": weapon}, start)
    summary["elapsed_s"] = round(time.time() - t_campaign, 3)
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME))
    ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--sa-ini", default=str(DEFAULT_SA_INI))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT)
    ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    ap.add_argument("--delay", type=float, default=0.06)
    args = ap.parse_args()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.runtime) / f"weapons_{stamp}.jsonl"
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
        ev("done", "weapons", summary["failed"] == 0, summary)
    except Exception as e:
        ev("error", "weapons", False, repr(e))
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
