#!/usr/bin/env python3
"""The runner and replay tool of M1-068 for the cases of M1-073: make_watch.py OUT_DIR, then cargo build --release there. LLM-built.
validation/runs/M1-068/watch is copied and changed only where its force split is written for the mirror and for no cavitation floor."""
import pathlib, sys

here, out = pathlib.Path(__file__).resolve().parent, pathlib.Path(sys.argv[1])
src = here.parent / "M1-068/watch"
out.mkdir(parents=True, exist_ok=True)
code = (src / "main.rs").read_text()
for old, new in (
    ("use particlesimulation::wcsph::{eos_pressure,", "use particlesimulation::wcsph::{extrapolated_ghost_velocity, eos_pressure,"),
    ("normal: Vec<V>, group: Vec<u32>,", "normal: Vec<V>, depth: Vec<f64>, group: Vec<u32>,"),
    ("normal: case.wall_normals(&st)?.0, rest:", "normal: surface.0, depth: surface.1, rest:"),
    ("    let mut walls = Walls {", "    let surface = case.wall_surface(&st)?;\n    let mut walls = Walls {"),
    # the floor of every particle, below the one of M1-068 for particles with little oil
    ("let floor = |p: f64, s: f64| tensile_cutoff(p, (s < below).then_some(0.0));", "let floor = |p: f64, s: f64| tensile_cutoff(tensile_cutoff(p, (s < below).then_some(0.0)), case.wcsph.tensile_pressure_floor_pa);"),
    ("if below > 0.0 { floor(eos(q.rho[j]), sum(j)) } else { eos(q.rho[j]) }", "if below > 0.0 { floor(eos(q.rho[j]), sum(j)) } else { floor(eos(q.rho[j]), 1.0) }"),
    ("pair(x, std::array::from_fn(|q| 2.0 * v[q] - ui[q]), ri,", "let ghost = if case.wcsph.wall_velocity == WallVelocity::Extrapolated { extrapolated_ghost_velocity(ui, v, xi, x, n, w.depth[k], 0.5 * vw.cbrt()) } else { std::array::from_fn(|q| 2.0 * v[q] - ui[q]) };\n        pair(x, ghost, ri,"),
    ("w.wall_velocity != WallVelocity::Mirror", "w.wall_velocity == WallVelocity::Shepard || w.wall_pressure_non_negative"),
):
    assert code.count(old) == 1, old
    code = code.replace(old, new)
(out / "main.rs").write_text(code)
toml = (src / "Cargo.toml").read_text()
path = "../../../../crates/particlesimulation"
assert toml.count(path) == 1
(out / "Cargo.toml").write_text(toml.replace(path, str(here.parents[2] / "crates/particlesimulation")))
(out / "Cargo.lock").write_text((src / "Cargo.lock").read_text())
