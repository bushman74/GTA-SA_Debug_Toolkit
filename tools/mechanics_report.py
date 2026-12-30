#!/usr/bin/env python3
"""Report the toolkit's living mechanics catalog: totals, gaps, partials and coverage by category."""
from __future__ import annotations
import json, sys
from collections import Counter, defaultdict
from pathlib import Path

def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "mechanics.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    required = {"id", "name", "category", "status"}
    bad = [i for i, e in enumerate(data) if not required <= set(e) or e.get("status") not in ("covered", "partial", "gap")]
    if bad:
        raise SystemExit(f"invalid entries: {bad[:10]}")
    ids = [e["id"] for e in data]
    if len(ids) != len(set(ids)):
        raise SystemExit("duplicate ids")
    counts = Counter(e["status"] for e in data)
    cats = defaultdict(Counter)
    for e in data:
        cats[e["category"]][e["status"]] += 1
    out = {"total": len(data), "counts": dict(counts),
           "categories": {k: dict(v) for k, v in sorted(cats.items())},
           "gaps": [e["id"] for e in data if e["status"] == "gap"],
           "partial": [e["id"] for e in data if e["status"] == "partial"]}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
