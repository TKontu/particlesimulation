#!/usr/bin/env python3
"""The runner of M1-081 with a resume option: make_watch.py LIBRARY_CHECKOUT OUT_DIR, then cargo build --release in OUT_DIR. LLM-built.
LIBRARY_CHECKOUT is a clean checkout of 376c090; its own make_watch.py writes the runner that is changed here. The library is not touched.

m1068-watch run <case.json> <out_dir> <code revision> <end_time_s> <states> <saved state> <device hours>
  open, check (same case, same revision), keep the step size, restore; then the loop of M1-081, without the start frame, state and first reading of the window.
  The state is read back from the device after the restore and must have the bytes of the file.
  series.json (partial record) at each full state. The run ends at a full state once the device hours are used up.
  Its record starts at the step of the resume; only the ledger and the excluded list are those since 0 s."""
import pathlib, subprocess, sys

lib, out = (pathlib.Path(a).resolve() for a in sys.argv[1:3])
git = lambda *a: subprocess.run(["git", "-C", lib, *a], check=True, capture_output=True, text=True).stdout.strip()
assert git("rev-parse", "HEAD") == "376c090804eced58fe73b1c286484df024eabedd" and not git("status", "--porcelain", "--untracked-files=no"), "the library must be 376c090, unchanged"
subprocess.run([sys.executable, lib / "validation/runs/M1-081/make_watch.py", out], check=True)
code = (out / "main.rs").read_text()
for old, new in (
    ("use particlesimulation::saved_state::{SavedState, Saver};", "use particlesimulation::saved_state::{state_hash, Fnv, SavedState, Saver};"),
    ("fn run(a: &[String]) -> R<()> {", '''/// FNV-1a 64 of the arrays of a saved state without run-loop rows: what `state_hash` gives for the same state on the device.
fn arrays_hash(p: &Path) -> R<String> {
    let b = std::fs::read(p)?;
    let start = 20 + u64::from_le_bytes(b[12..20].try_into()?) as usize;
    let mut h = Fnv::default();
    h.add(&b[start..b.len() - 8]);
    Ok(h.hex())
}

fn run(a: &[String]) -> R<()> {'''),
    ("    let (mut solver, _, d) = build_solver(&gpu, &case)?;\n    let mut saver = Saver::new(&out.join(\"full.json\"), 0.05, None)?;\n    let t0 = std::time::Instant::now();\n"
     "    frame(&gpu, &solver, out, \"frame_0\")?;\n    state(&gpu, &solver, out, 0)?;\n    let mut flow = vec![circulate(&gpu, &c, &mut solver)?];\n"
     "    let (mut disk, mut umax, mut stopped, mut n) = (vec![], vec![], None::<String>, 0u64);\n",
     '''    let (mut solver, _, mut d) = build_solver(&gpu, &case)?;
    let from = Path::new(a.get(5).ok_or("no saved state")?);
    let hours: f64 = a.get(6).ok_or("no device hours")?.parse()?;
    let saved = SavedState::open(from)?;
    saved.check(&case, false)?;
    if !saved.host.is_empty() { return Err("this state has run-loop rows: it is one of the ordinary program".into()); }
    // As scene::run_with: the end time decides the step size of a new run; a run that goes on keeps the one it has.
    (d.dt_s, d.steps) = (saved.dt_s(), saved.steps_to(case.wcsph.end_time_s));
    solver.d = d;
    saved.restore(&gpu, &mut solver)?;
    let (in_file, on_device) = (arrays_hash(from)?, state_hash(&gpu, &mut solver)?);
    if in_file != on_device { return Err(format!("the restored state is not the saved one: {on_device}, {in_file}").into()); }
    let start = json!({"step": solver.steps_done, "time_s": solver.time_s, "state": from.file_name().and_then(|n| n.to_str()), "saved_by": saved.header.saved_by, "arrays_fnv1a64": in_file,
        "read_back_from_the_device_equal": true, "ledger": solver.ledger(&gpu)?, "excluded": solver.pool.as_ref().ok_or("no pool")?.excluded_rows(&gpu)?.len()});
    eprintln!("going on: {start}, dt {:e} s, {} steps to {} s", d.dt_s, d.steps, case.wcsph.end_time_s);
    let mut saver = Saver::new(&out.join("full.json"), 0.05, None)?;
    let t0 = std::time::Instant::now();
    let mut flow = vec![];
    let (mut disk, mut umax, mut stopped, mut n) = (vec![], vec![], None::<String>, solver.steps_done * states / d.steps);
'''),
    ("        if saver.due(k, d.steps, d.dt_s) { saver.save(&gpu, &case, &mut solver, &[], &[]); }\n",
     '''        if saver.due(k, d.steps, d.dt_s) {
            saver.save(&gpu, &case, &mut solver, &[], &[]);
            let (l, e, s) = (solver.ledger(&gpu)?, solver.pool.as_ref().ok_or("no pool")?.excluded_rows(&gpu)?, t0.elapsed().as_secs_f64());
            eprintln!("step {k}, t {:.4} s: excluded {}, counted {}, returned {}, {s:.0} s", solver.time_s, l.excluded, l.drained, l.emitted);
            std::fs::write(out.join("series.json"), serde_json::to_string(&json!({"resumed_from": start, "steps_done": k, "end_time_s": solver.time_s, "elapsed_s": s, "ledger": l, "excluded": e, "umax": umax, "disk": disk, "flow": flow}))? + "\\n")?;
            if s > 3600.0 * hours && k + 1 < d.steps { stopped = Some(format!("device time of {hours} h used up, ended at the full state of step {k}")); break; }
        }
'''),
    ('"excluded": excluded, "initial_particles"', '"excluded": excluded, "resumed_from": start, "initial_particles"'),
    ("[end_time_s] [states] | replay", "<end_time_s> <states> <saved state> <device hours> | replay"),
    ('Some("run") if n >= 4', 'Some("run") if n == 8'),
):
    assert code.count(old) == 1, old
    code = code.replace(old, new)
(out / "main.rs").write_text(code)
