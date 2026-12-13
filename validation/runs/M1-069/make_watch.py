#!/usr/bin/env python3
"""Run tools of M1-069: those of M1-062 (splash) and M1-052 (jet) with the sums of the no-penetration correction added to the record. LLM-built.
usage: make_watch.py OUT_DIR   then cargo build --release in OUT_DIR/splash and OUT_DIR/jet"""
import pathlib, sys

root, out = pathlib.Path(__file__).resolve().parents[3], pathlib.Path(sys.argv[1])
EDITS = {
    "splash": ("M1-062", [("            umax.push(json!([t, u]));\n", "            umax.push(json!([t, u]));\n            if let Some(s) = solver.no_penetration_sums(&gpu)? { no_pen.push(json!([solver.time_s, s])); }\n"),
                          ("    let (mut disk, mut umax,", "    let mut no_pen = vec![];\n    let (mut disk, mut umax,"),
                          ("    let rec = json!({", '    let rec = json!({"no_penetration_columns": ["t_s", "per wall group (housing, disk, tank) 8 sums: faces, impulse 3, moment 3, energy"], "no_penetration": no_pen,')]),
    "jet": ("M1-052", [("    let rec = serde_json::json!({", '    let rec = serde_json::json!({ "no_penetration": solver.no_penetration_totals(&gpu)?,')]),
}
for name, (item, edits) in EDITS.items():
    src, d = root / f"validation/runs/{item}/watch", out / name
    d.mkdir(parents=True, exist_ok=True)
    s = (src / "main.rs").read_text()
    for a, b in edits:
        assert s.count(a) == 1, a
        s = s.replace(a, b)
    (d / "main.rs").write_text(s)
    (d / "Cargo.toml").write_text((src / "Cargo.toml").read_text().replace("../../../../crates/particlesimulation", str(root / "crates/particlesimulation")))
    (d / "Cargo.lock").write_bytes((src / "Cargo.lock").read_bytes())
