#!/usr/bin/env python3
"""Run tool of M1-072: that of M1-068 (run, replay, walls) with the sums of the no-penetration correction added to the record, as M1-069 did. LLM-built.
usage: make_watch.py OUT_DIR   then cargo build --release in OUT_DIR"""
import pathlib, sys

root, out = pathlib.Path(__file__).resolve().parents[3], pathlib.Path(sys.argv[1])
src = root / "validation/runs/M1-068/watch"
out.mkdir(parents=True, exist_ok=True)
s = (src / "main.rs").read_text()
for a, b in (("            umax.push(json!([t, u]));\n", "            umax.push(json!([t, u]));\n            if let Some(s) = solver.no_penetration_sums(&gpu)? { no_pen.push(json!([solver.time_s, s])); }\n"),
             ("    let (mut disk, mut umax,", "    let mut no_pen = vec![];\n    let (mut disk, mut umax,"),
             ("    let rec = json!({", '    let rec = json!({"no_penetration_columns": ["t_s", "per wall group (housing, disk, tank) 8 sums: faces, impulse 3, moment 3, energy"], "no_penetration": no_pen,')):
    assert s.count(a) == 1, a
    s = s.replace(a, b)
(out / "main.rs").write_text(s)
(out / "Cargo.toml").write_text((src / "Cargo.toml").read_text().replace("../../../../crates/particlesimulation", str(root / "crates/particlesimulation")))
(out / "Cargo.lock").write_bytes((src / "Cargo.lock").read_bytes())
