#!/usr/bin/env python3
"""The runner of M1-085 with one setting changed on request: make_watch.py LIBRARY_CHECKOUT OUT_DIR, then cargo build --release in OUT_DIR. LLM-built.
LIBRARY_CHECKOUT is a clean checkout of 376c090, unchanged.

m1068-watch run <case.json> <out_dir> <code revision> <end_time_s> <states> <saved state> <device hours> <setting> <last step> <pair interval>
  setting: none, particle_shifting=<number> or density_diffusion_delta=<number>. The saved state is checked against the UNCHANGED case first, so nothing else can differ.
  The run ends after <last step>; end time and number of states stay those of the stored run, so states fall on the same steps.
  pair_<step>.bin, at the first step, every <pair interval> steps and at the last one: all slots before and after one step, f64, for the budget:
  header [slots, step before, t before, dt], then x y z u v w rho (f64) and taken-out (u32) before, the same after.
m1068-watch walls <case.json> <out.bin>: wall particles at rest, f64 x y z group nx ny nz depth."""
import pathlib, subprocess, sys

here, (lib, out) = pathlib.Path(__file__).resolve().parent, (pathlib.Path(a).resolve() for a in sys.argv[1:3])
subprocess.run([sys.executable, here.parent / "M1-085/make_watch.py", lib, out], check=True)
code = (out / "main.rs").read_text()
for old, new in (
    ("fn run(a: &[String]) -> R<()> {", '''/// All slots, f64 x y z u v w rho and u32 taken-out.
fn slots(gpu: &Gpu, s: &Solver, b: &mut Vec<u8>) -> R<()> {
    let (snap, (_, off)) = (s.snapshot(gpu)?, s.pool_ids(gpu)?.ok_or("no pool")?);
    for k in 0..3 { for p in &snap.pos { b.extend(p[k].to_le_bytes()); } }
    for k in 0..3 { for v in &snap.vel { b.extend(v[k].to_le_bytes()); } }
    for r in &snap.rho { b.extend(r.to_le_bytes()); }
    for o in &off { b.extend(o.to_le_bytes()); }
    Ok(())
}

fn run(a: &[String]) -> R<()> {'''),
    ("    let (mut solver, _, mut d) = build_solver(&gpu, &case)?;\n    let from = Path::new(a.get(5).ok_or(\"no saved state\")?);\n", '''    let from = Path::new(a.get(5).ok_or("no saved state")?);
    let (last, every): (u64, u64) = (a[8].parse()?, a[9].parse()?);
    let stored_case = case.clone();
    match a[7].split_once('=') {
        None if a[7] == "none" => {}
        Some(("particle_shifting", v)) => case.wcsph.particle_shifting = v.parse()?,
        Some(("density_diffusion_delta", v)) => case.wcsph.density_diffusion_delta = v.parse()?,
        _ => return Err(format!("unknown setting {}", a[7]).into()),
    }
    case.validate()?;
    let (mut solver, _, mut d) = build_solver(&gpu, &case)?;
'''),
    ("    saved.check(&case, false)?;\n", "    saved.check(&stored_case, false)?;\n"),
    ('let start = json!({"step"', 'let start = json!({"setting": a[7], "last_step": last, "step"'),
    ("        let t = solver.time_s;\n        let u = match solver.step(&gpu) { Ok(u) => u, Err(e) => { stopped = Some(e.to_string()); break; } };\n",
     '''        let t = solver.time_s;
        let mut pair = vec![];
        if k % every == 0 || k == start["step"].as_u64().unwrap_or(0) + 1 || k == last {
            for h in [solver.n_fluid as f64, (k - 1) as f64, t, d.dt_s] { pair.extend(h.to_le_bytes()); }
            slots(&gpu, &solver, &mut pair)?;
        }
        let u = match solver.step(&gpu) { Ok(u) => u, Err(e) => { stopped = Some(e.to_string()); break; } };
        if !pair.is_empty() {
            slots(&gpu, &solver, &mut pair)?;
            std::fs::write(out.join(format!("pair_{:07}.bin", k - 1)), pair)?;
        }
'''),
    ("state(&gpu, &solver, out, n as usize)?; }\n", "state(&gpu, &solver, out, n as usize)?; }\n        if k == last { break; }\n"),
    ("flat_map(|(w, g)| [w[0], w[1], w[2], *g as f64])", "zip(surface.0.iter().zip(&surface.1)).flat_map(|((w, g), (n, d))| [w[0], w[1], w[2], *g as f64, n[0], n[1], n[2], *d])"),
    ("    let st = read_case(&a[0])?.initial_state()?;\n", "    let case = read_case(&a[0])?;\n    let st = case.initial_state()?;\n    let surface = case.wall_surface(&st)?;\n"),
    ("<saved state> <device hours> | replay", "<saved state> <device hours> <setting> <last step> <pair interval> | replay"),
    ('Some("run") if n == 8', 'Some("run") if n == 11'),
):
    assert code.count(old) == 1, old
    code = code.replace(old, new)
(out / "main.rs").write_text(code)
