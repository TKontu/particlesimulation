#!/usr/bin/env python3
"""The runner and replay tool of M1-068, as changed by M1-073, with the tension control: make_watch.py OUT_DIR, then cargo build --release there. LLM-built.
run: record.json also gets the sums of the tension control at every sample. replay: the eight terms stay those of the form p_j + p_i; two more hold what the switch takes away (the
particle's own pressure, from oil and from wall pairs), so that all together are the change of velocity. The flags are those of the device at the start of the step."""
import pathlib, subprocess, sys

here, out = pathlib.Path(__file__).resolve().parent, pathlib.Path(sys.argv[1])
subprocess.run([sys.executable, str(here.parent / "M1-073/make_watch.py"), str(out)], check=True)
code = (out / "main.rs").read_text()
for old, new in (
    # run
    ("let (mut disk, mut umax, mut stopped, mut n) = (vec![], vec![], None::<String>, 0u64);", "let (mut disk, mut umax, mut stopped, mut n) = (vec![], vec![], None::<String>, 0u64);\n    let mut tension = vec![];"),
    ("            umax.push(json!([t, u]));", "            umax.push(json!([t, u]));\n            if let Some(q) = solver.tension_totals(&gpu)? { tension.push(json!([t, q])); }"),
    ('"disk": disk, "flow_columns"', '"disk": disk, "tension": tension, "flow_columns"'),
    # replay
    ('const TERMS: [&str; 8] = ["push_oil",', 'const TERMS: [&str; 10] = ["push_oil",'),
    ('"viscosity_oil", "viscosity_wall"];', '"viscosity_oil", "viscosity_wall", "switch_oil", "switch_wall"];'),
    ("w: &Walls, i: usize) -> ([V; 8], f64, usize, usize)", "w: &Walls, i: usize, switched: bool) -> ([V; 10], f64, usize, usize)"),
    ("let mut a = [[0.0; 3]; 8];", "let mut a = [[0.0; 3]; 10];"),
    ("            a[6 + side][k] += t[k];", "            a[6 + side][k] += t[k];\n            if switched { a[8 + side][k] -= f * floor(eos(ri), si) * e[k]; }"),
    ("        let rows: Vec<_> = want", "        let (surface, switched) = if case.wcsph.tension_control { solver.tension_preview(&gpu)? } else { (vec![false; ids.len()], vec![false; ids.len()]) };\n        let rows: Vec<_> = want"),
    ("split(&solver, &case, &q, &on, &walls, i))", "split(&solver, &case, &q, &on, &walls, i, switched[i]))"),
    ("oil_neighbours,wall_neighbours\")?;", "oil_neighbours,wall_neighbours,surface,switched\")?;"),
    ('write!(f, ",{oil},{wall}")?;', 'write!(f, ",{oil},{wall},{},{}", surface[i] as u8, switched[i] as u8)?;'),
):
    assert code.count(old) == 1, (code.count(old), old)
    code = code.replace(old, new)
(out / "main.rs").write_text(code)
