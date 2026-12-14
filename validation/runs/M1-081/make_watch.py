#!/usr/bin/env python3
"""The runner of M1-068 as changed by M1-073, with the excluded oil in its record: make_watch.py OUT_DIR, then cargo build --release there. LLM-built.
Two more changes: the full state is saved every 0.05 s instead of every 5 ms (saving changes no step), and record.json lists every excluded particle."""
import pathlib, subprocess, sys

here, out = pathlib.Path(__file__).resolve().parent, pathlib.Path(sys.argv[1])
subprocess.run([sys.executable, here.parent / "M1-073/make_watch.py", out], check=True)
code = (out / "main.rs").read_text()
for old, new in (
    ('"full.json"), 0.005, None)', '"full.json"), 0.05, None)'),
    ("    let l = solver.ledger(&gpu)?;\n    let rec = json!({",
     "    let l = solver.ledger(&gpu)?;\n    let excluded = solver.pool.as_ref().ok_or(\"no pool\")?.excluded_rows(&gpu)?;\n"
     "    let rec = json!({\"excluded_columns\": [\"step\", \"id\", \"x\", \"y\", \"z\", \"u\", \"v\", \"w\"], \"excluded\": excluded, \"initial_particles\": solver.n_fluid, "),
):
    assert code.count(old) == 1, old
    code = code.replace(old, new)
(out / "main.rs").write_text(code)
