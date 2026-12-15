#!/usr/bin/env python3
"""Local watch & replay tool generator for M1-103 (reuses M1-102 watch tool, allowing cross-flag full.state replay
for replay_high_095s_exact from M1-101's 0.950 s checkpoint). LLM-built (R26/A33).

Usage: python3 make_watch.py OUT_DIR && (cd OUT_DIR && cargo build --release)"""
import pathlib
import sys

here = pathlib.Path(__file__).resolve().parent
root = here.parents[2]
out = pathlib.Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)

m102 = (root / "validation/runs/M1-102/make_watch.py").read_text()
patched = (
    m102.replace("m1102-watch", "m1103-watch")
    .replace(
        "ss.check(&case, true)?;",
        "assert_eq!(ss.header.n_fluid, solver.n_fluid, \"fluid count mismatch\"); // cross-flag replay: shift_wall_tangent_exact_normal vs M1-101 sym",
    )
)
ns = {"__file__": str(here / "make_watch.py")}
orig_argv = sys.argv
try:
    sys.argv = [str(here / "make_watch.py"), str(out)]
    exec(compile(patched, "m1103_make_watch", "exec"), ns)
finally:
    sys.argv = orig_argv
