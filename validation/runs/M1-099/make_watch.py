#!/usr/bin/env python3
"""Local watch tool generator for M1-099: builds a host-check + GPU-run binary for splash runs.
Extends M1-097's watch tool by preserving full.state at 0.25 s (full_025.state) as well as 0.30 s (full.state). LLM-built.

Usage: python3 make_watch.py OUT_DIR && (cd OUT_DIR && cargo build --release)"""
import pathlib
import sys

here = pathlib.Path(__file__).resolve().parent
root = here.parents[2]
out = pathlib.Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)

# Reuse M1-097's watch generator and patch in 0.25 s snapshot preservation.
m97 = (root / "validation/runs/M1-097/make_watch.py").read_text()
old_block = '''        if saver.due(k, d.steps, d.dt_s) {
            saver.save(&gpu, &case, &mut solver, &[], &[]);
        }'''
new_block = '''        if saver.due(k, d.steps, d.dt_s) {
            saver.save(&gpu, &case, &mut solver, &[], &[]);
            if (solver.time_s - 0.25).abs() < 0.002 && out.join("full.state").exists() && !out.join("full_025.state").exists() {
                let _ = std::fs::copy(out.join("full.state"), out.join("full_025.state"));
                let _ = std::fs::copy(out.join("full.json"), out.join("full_025.json"));
            }
        }'''
assert old_block in m97, "expected saver block in M1-097/make_watch.py"
patched = m97.replace(old_block, new_block).replace("m1097-watch", "m1099-watch")
ns = {"__file__": str(here / "make_watch.py")}
# Write the generated crate directly by executing the patched script with sys.argv.
orig_argv = sys.argv
try:
    sys.argv = [str(here / "make_watch.py"), str(out)]
    exec(compile(patched, "m1099_make_watch", "exec"), ns)
finally:
    sys.argv = orig_argv
