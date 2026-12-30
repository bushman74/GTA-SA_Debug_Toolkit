#!/usr/bin/env python3
"""Build gta_toolkit.dll with an LLVM-MinGW (or compatible) C++ compiler."""
from __future__ import annotations
import argparse, os, shutil, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_CC = Path(os.environ.get("GTA_TOOLKIT_CXX", shutil.which("x86_64-w64-mingw32-clang++") or "x86_64-w64-mingw32-clang++"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cc", default=str(DEFAULT_CC))
    ap.add_argument("--out", default=str(ROOT / "build" / "gta_toolkit.dll"))
    args = ap.parse_args()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [args.cc, "-std=c++17", "-O2", "-shared", "-static", "-D_WIN32_WINNT=0x0601",
           "-o", str(out), str(ROOT / "native" / "gta_toolkit.cpp"), "-lws2_32"]
    print(" ".join(cmd), flush=True)
    r = subprocess.run(cmd)
    if r.returncode != 0:
        return r.returncode
    print(f"built {out} ({out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
