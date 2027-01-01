#!/usr/bin/env python3
"""Reject repeated/filler task names against the worktable audit ledger."""
import argparse, json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT.parent / "scratch" / "task_ledger.json"
if not LEDGER.exists():
    LEDGER = ROOT / "scratch" / "task_ledger.json"

def normalize(t: str) -> str:
    t = t.lower()
    t = re.sub(r'(?:_probe|_check|_verify|_state|_test|_snapshot|_detail|_diag|_advance)\d*$', '', t)
    t = re.sub(r'\d+$', '', t)
    return t

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tasks", nargs="+")
    args = ap.parse_args()
    if not LEDGER.exists():
        print(f"missing ledger: {LEDGER}", file=sys.stderr); return 2
    led = json.loads(LEDGER.read_text(encoding="utf-8"))
    fams = led.get("families", {})
    raw = led.get("raw_tasks", {})
    bad = []
    for t in args.tasks:
        n = normalize(t)
        if t in raw or n in fams:
            bad.append((t, n, fams.get(n, {}).get("runs", raw.get(t))))
    if bad:
        for t,n,r in bad: print(f"REJECT {t} (family {n}, prior runs {r})")
        return 1
    print(f"OK {len(args.tasks)} new task names")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
