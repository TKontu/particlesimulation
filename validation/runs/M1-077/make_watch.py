#!/usr/bin/env python3
"""The runner and replay tool of M1-068 for the profile: make_watch.py OUT_DIR, then cargo build --release there. LLM-built.
validation/runs/M1-068/watch is copied; changed are only the reading of the case (the profile is filled in by the product's own parser) and the force split (split.rs)."""
import pathlib, sys

here, out = pathlib.Path(__file__).resolve().parent, pathlib.Path(sys.argv[1])
src = here.parent / "M1-068/watch"
out.mkdir(parents=True, exist_ok=True)
code = (src / "main.rs").read_text()
a, b = code.index("const TERMS: "), code.index("fn replay(")
code = code[:a] + (here / "split.rs").read_text() + code[b:]
check = code[code.index("    if w.wall_pressure != WallPressure::Pair"):code.index("    let last: u64 = a[3]")]
for old, new in (
    ("use particlesimulation::scene::{build_solver, circulate, SceneCase};", "use particlesimulation::case::{CaseFile, Shape};\nuse particlesimulation::scene::{build_solver, circulate, SceneCase};"),
    ("use particlesimulation::wcsph::{eos_pressure, kernel_sum_over_rest, pair_wall_pressure, tensile_cutoff, viscous_pair_acceleration, wall_approach_speed, wendland_dw, Snapshot, Solver, ViscosityForm, WallPressure, WallVelocity};",
     "use particlesimulation::wcsph::{eos_pressure, kernel_sum_over_rest, mirror_point_values, viscous_pair_acceleration, wendland_dw, MirrorWall, Snapshot, Solver, ViscosityForm};"),
    ("    let j: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(path)?)?;\n    Ok(serde_json::from_value(j[\"scene\"].clone())?)\n",
     "    match CaseFile::parse(&std::fs::read_to_string(path)?)? { CaseFile::Scene(c) => Ok(c), _ => Err(\"not a scene case\".into()) }\n"),
    ("    let w = &case.wcsph;\n" + check, "    if case.wcsph.scheme_profile.is_none() { return Err(\"the split is written for the profile only\".into()); }\n"),
    ("oil_neighbours,wall_neighbours", "oil_neighbours,wall_neighbours,wall_density_host_minus_device"),
    # the wall values of a step are read after it
    ("        let rows: Vec<_> = want.iter().filter_map(|id| (0..ids.len()).find(|&i| on[i] && ids[i] == *id).map(|i| (*id, i, split(&solver, &case, &q, &on, &walls, i)))).collect();\n", ""),
    ("        let next = solver.snapshot(&gpu)?;\n", "        let next = solver.snapshot(&gpu)?;\n        let values = solver.mirror_point_values(&gpu)?;\n        let rows: Vec<_> = want.iter().filter_map(|id| (0..ids.len()).find(|&i| on[i] && ids[i] == *id).map(|i| (*id, i, split(&solver, &case, t, &q, &on, &walls, &values, i)))).collect();\n"),
    ("for (id, i, (terms, sum, oil, wall)) in rows", "for (id, i, (terms, sum, oil, wall, check)) in rows"),
    ('write!(f, ",{oil},{wall}")?;', 'write!(f, ",{oil},{wall},{check:.3e}")?;'),
):
    assert code.count(old) == 1, old
    code = code.replace(old, new)
(out / "main.rs").write_text(code)
toml = (src / "Cargo.toml").read_text()
path = "../../../../crates/particlesimulation"
assert toml.count(path) == 1
(out / "Cargo.toml").write_text(toml.replace(path, str(here.parents[2] / "crates/particlesimulation")))
(out / "Cargo.lock").write_bytes((src / "Cargo.lock").read_bytes())
