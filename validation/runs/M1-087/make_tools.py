#!/usr/bin/env python3
"""M1-087 (LLM-built): the watch tools of M1-052 (jet) and M1-080 (still water) with one addition: what the guard did, every 100 steps (guard.csv) and at the end
(guard.json). Without the guard neither file is written and everything else is as before. Usage: make_tools.py <new dir>; then cargo build --release in <new dir>."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
out = Path(sys.argv[1])
ADD = '''
fn guard_row(g: &mut String, s: &particlesimulation::wcsph::Solver, gpu: &Gpu, every: u64) -> Result<(), Box<dyn std::error::Error>> {
    if s.steps_done % every != 0 { return Ok(()); }
    if let Some(t) = s.guard_totals(gpu)? { let t = t[0]; *g += &format!("{:.6e},{},{:.6e},{:.6e},{:.6e},{:.6e},{:.6e}\\n", s.time_s, t.uses, t.impulse_n_s[0], t.impulse_n_s[1], t.impulse_n_s[2], t.energy_j, t.moved_m); }
    Ok(())
}
fn guard_end(g: &str, s: &particlesimulation::wcsph::Solver, gpu: &Gpu, out: &Path) -> Result<(), Box<dyn std::error::Error>> {
    let Some(r) = s.wall_map_guard_report(gpu)? else { return Ok(()) };
    std::fs::write(out.join("guard.csv"), "t_s,uses,impulse_x_n_s,impulse_y_n_s,impulse_z_n_s,energy_j,moved_m\\n".to_owned() + g)?;
    Ok(std::fs::write(out.join("guard.json"), serde_json::to_string_pretty(&r)? + "\\n")?)
}
'''


def tool(name, src, changes):
    s = (ROOT / src).read_text()
    for a, b in changes:
        assert s.count(a) == 1, (src, a)
        s = s.replace(a, b)
    (out / f"{name}.rs").write_text(s + ADD)


out.mkdir(parents=True)
tool("watch", "validation/runs/M1-052/watch/main.rs", [
    ("    for _ in 0..d.steps {\n", "    let mut g = String::new();\n    for _ in 0..d.steps {\n"),
    ("        let s = solver.snapshot(&gpu)?;\n", "        guard_row(&mut g, &solver, &gpu, 100)?;\n        let s = solver.snapshot(&gpu)?;\n"),
    ("    for f in [&mut p, &mut c, &mut b] { f.flush()?; }\n", "    for f in [&mut p, &mut c, &mut b] { f.flush()?; }\n    guard_end(&g, &solver, &gpu, out)?;\n")])
tool("still", "validation/runs/M1-080/still/main.rs", [
    ("    for k in 1..=s.d.steps {\n", "    let mut g = String::new();\n    for k in 1..=s.d.steps {\n"),
    ("        let save = times", "        guard_row(&mut g, &s, &gpu, 100)?;\n        let save = times"),
    ("    Ok(std::fs::write(out.join(\"count.csv\"), csv)?)", "    guard_end(&g, &s, &gpu, out)?;\n    Ok(std::fs::write(out.join(\"count.csv\"), csv)?)")])
(out / "Cargo.toml").write_text(f'''[package]
name = "m1087-tools"
version = "0.0.0"
edition = "2021"
publish = false
[[bin]]
name = "m1087-watch"
path = "watch.rs"
[[bin]]
name = "m1087-still"
path = "still.rs"
[dependencies]
particlesimulation = {{ path = "{ROOT}/crates/particlesimulation" }}
serde_json = "1"
[workspace]
''')
(out / "Cargo.lock").write_text((ROOT / "validation/runs/M1-052/watch/Cargo.lock").read_text().replace("m1052-watch", "m1087-tools"))
