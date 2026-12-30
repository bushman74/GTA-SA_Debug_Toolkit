#!/usr/bin/env python3
"""Generate tools/opcodes.json from sa_modern's src/Game/Control/commands.h.

Usage: python tools/gen_opcodes.py <commands.h> [out.json]
"""
from __future__ import annotations
import json, re, sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    src = Path(sys.argv[1]).read_text(encoding="utf-8", errors="ignore")
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().with_name("opcodes.json")
    start = src.find("enum {")
    end = src.find("\n};", start)
    if start < 0 or end < 0:
        raise SystemExit("enum { ... }; not found")
    body = src[start + len("enum {"):end]
    body = re.sub(r"//[^\n]*", "", body)
    body = re.sub(r"/\*.*?\*/", "", body, flags=re.S)
    names = [x.strip() for x in body.split(",") if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", x.strip())]
    table = {n.removeprefix("COMMAND_").lower(): i for i, n in enumerate(names)}
    out.write_text(json.dumps(table, indent=1), encoding="utf-8")
    print(f"wrote {out}: {len(table)} opcode names")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
