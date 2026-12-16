#!/usr/bin/env python3
"""Local watch runner generator for M1-109 (reuses M1-102 watch tool). LLM-built (R26/A39).

Usage: python3 make_watch.py OUT_DIR && (cd OUT_DIR && cargo build --release)"""
import pathlib
import sys

here = pathlib.Path(__file__).resolve().parent
root = here.parents[2]
out = pathlib.Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)

m102 = (root / "validation/runs/M1-102/make_watch.py").read_text()
patched = m102.replace("m1102-watch", "m1109-watch")
ns = {"__file__": str(here / "make_watch.py")}
orig_argv = sys.argv
try:
    sys.argv = [str(here / "make_watch.py"), str(out)]
    exec(compile(patched, "m1109_make_watch", "exec"), ns)
finally:
    sys.argv = orig_argv
