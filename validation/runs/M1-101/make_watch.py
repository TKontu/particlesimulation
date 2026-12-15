#!/usr/bin/env python3
"""Local watch tool generator for M1-101: builds a host-check + GPU-run binary for splash runs.
Reuses M1-097's watch tool (saves full.state every 0.05 s + end, frames at 0/25/50/75/100%, N states). LLM-built (R26/A31).

Usage: python3 make_watch.py OUT_DIR && (cd OUT_DIR && cargo build --release)"""
import pathlib
import sys

here = pathlib.Path(__file__).resolve().parent
root = here.parents[2]
out = pathlib.Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)

m97 = (root / "validation/runs/M1-097/make_watch.py").read_text()
patched = m97.replace("m1097-watch", "m1101-watch")
ns = {"__file__": str(here / "make_watch.py")}
orig_argv = sys.argv
try:
    sys.argv = [str(here / "make_watch.py"), str(out)]
    exec(compile(patched, "m1101_make_watch", "exec"), ns)
finally:
    sys.argv = orig_argv
