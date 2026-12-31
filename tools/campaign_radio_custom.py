#!/usr/bin/env python3
"""Parallel custom radio campaign: User Tracks folder scan, RS_MP3 retune and playback state."""
from __future__ import annotations
import argparse, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtatool as gt
from campaign_overlooks import DEFAULT_DLL, DEFAULT_GAME, DEFAULT_RUNTIME, launch

def ensure_tracks(tool):
    tool.radio_action("scan")
    st = None
    for _ in range(30):
        time.sleep(0.2)
        st = tool.radio_state()
        if (st.get("user") or {}).get("scan_state") in (2, 3): break
    ld = tool.radio_action("load_tracks"); time.sleep(0.25)
    return tool.radio_state(), ld

def run(task, tool, checks):
    def check(name, ok, detail=None):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
    time.sleep(0.5)
    if task == "scan":
        st, ld = ensure_tracks(tool); u = st.get("user") or {}; tracks = u.get("tracks") or []
        ok = bool(st.get("ok") and u.get("num_tracks", 0) >= 1 and any("zz_toolkit_custom_track.wav" in str(p) for p in tracks))
        check("user_tracks_scanned", ok, {"user": u, "station": st.get("station_id"), "load": ld})
        return
    pre, ld = ensure_tracks(tool)
    tool.radio_action("reset_station", station=12)
    # spawn a vehicle and enter it so the vehicle radio can run
    p = tool.state().get("player") or {}
    x, y, z = float(p.get("x", 2488)), float(p.get("y", -1668)), float(p.get("z", 13))
    v = tool.spawn_vehicle(411, x + 3.0, y, z + 0.5, 0.0); time.sleep(0.5)
    h = v.get("handle", -1)
    if h >= 0:
        tool.warp_vehicle(h); time.sleep(0.8)
    st0 = tool.radio_state(); u = st0.get("user") or {}
    pv = tool.state().get("player") or {}
    detail = {"vehicle": v, "player_vehicle": pv.get("vehicle"), "pre": pre, "load": ld, "initial": st0}
    ok_scan = bool(u.get("num_tracks", 0) >= 1 and any("zz_toolkit_custom_track.wav" in str(p) for p in (u.get("tracks") or [])))
    if task == "full":
        # scan folder + drive + reset old station tracking + start user station with user track
        tool.radio_action("set_user_track", track=0)
        tool.radio_action("stop_radio"); time.sleep(1.0)
        st_stop = tool.radio_state()
        tool.radio_action("start_radio", station=12); time.sleep(4.5)
        st_play = tool.radio_state()
        u2 = st_play.get("user") or {}
        tracks = u2.get("tracks") or []
        ok = bool(ok_scan and st_stop.get("status") == 7 and u2.get("num_tracks", 0) >= 1 and
                  any("zz_toolkit_custom_track.wav" in str(p) for p in tracks) and
                  st_play.get("station_id") == 12 and st_play.get("playing_track_type") == 7 and
                  st_play.get("track_length_ms", 0) > 0 and st_play.get("play_time", 0) >= 0 and
                  st_play.get("act_track_types", [None])[0] == 7)
        check("custom_radio_full", ok, {"pre": pre, "initial": st0, "stopped": st_stop, "after": st_play, "load": ld})
        return
    if task == "retune_user":
        tool.radio_action("set_user_track", track=0)
        tool.radio_action("retune", station=12); time.sleep(4.8)
        st1 = tool.radio_state()
        ok = bool(ok_scan and st1.get("station_id") == 12 and st1.get("requested_station") == 12 and
                  st1.get("status") in (0, 1, 2) and st1.get("playing_track_type") == 7)
        check("custom_user_track_plays", ok, dict(detail, after=st1))
    elif task == "station_switch":
        tool.radio_action("retune", station=1); time.sleep(4.2); st_a = tool.radio_state()
        tool.radio_action("reset_station", station=12)
        tool.radio_action("set_user_track", track=0)
        tool.radio_action("retune", station=12); time.sleep(4.8); st_b = tool.radio_state()
        check("radio_station_switch_user", bool(ok_scan and st_a.get("station_id") == 1 and st_b.get("station_id") == 12 and st_b.get("playing_track_type") == 7),
              dict(detail, station1=st_a, station12=st_b))
    elif task == "stop_start":
        tool.radio_action("stop_radio"); time.sleep(1.0); st_stop = tool.radio_state()
        tool.radio_action("start_radio", station=12); time.sleep(4.5); st1 = tool.radio_state()
        check("stop_then_start_user_track", bool(ok_scan and st_stop.get("status") == 7 and st1.get("station_id") == 12 and st1.get("playing_track_type") == 7),
              dict(detail, stopped=st_stop, after=st1))
    elif task == "user_track_id":
        tool.radio_action("set_user_track", track=0)
        tool.radio_action("retune", station=12); time.sleep(4.8)
        st1 = tool.radio_state()
        check("user_track_retune_again", bool(ok_scan and st1.get("station_id") == 12 and st1.get("playing_track_type") == 7),
              dict(detail, after=st1))

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--task", required=True, choices=["scan", "retune_user", "station_switch", "user_track_id", "stop_start", "full"])
    ap.add_argument("--game-dir", default=str(DEFAULT_GAME)); ap.add_argument("--dll", default=str(DEFAULT_DLL))
    ap.add_argument("--port", type=int, default=gt.DEFAULT_PORT); ap.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    args = ap.parse_args(); stamp = time.strftime("%Y%m%d_%H%M%S")
    out = Path(args.runtime) / f"radio_custom_{args.task}_{stamp}.json"; checks = []; pid = client = None
    res = {"task": args.task, "ok": False, "checks": checks}
    try:
        pid, client, tool = launch(args.port, args.game_dir, args.dll)
        run(args.task, tool, checks); res["ok"] = bool(checks and all(c["ok"] for c in checks))
    except Exception as e:
        import traceback; res["error"] = repr(e); res["traceback"] = traceback.format_exc()[-700:]
    finally:
        if client:
            try: client.close()
            except Exception: pass
        if pid:
            try: gt.terminate_pid(pid)
            except Exception: pass
        time.sleep(0.35); out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"task": args.task, "ok": res.get("ok"), "checks": checks, "error": res.get("error")},
                         ensure_ascii=False)[:2000], flush=True)
    sys.exit(0 if res.get("ok") else 1)

if __name__ == "__main__":
    main()
