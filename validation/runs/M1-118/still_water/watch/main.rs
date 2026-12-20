//! M1-118 (LLM-built, R26/A66): a plain tank case with the solver and the steps of the command line, and the places of the liquid beside it.
//!
//!   m1118-still-water CASE.json --check          reads and checks the case, prints revision, particles and steps; no card
//!   m1118-still-water CASE.json OUT_DIR ORDER    the run. ORDER 0: the particles in memory as the program fills them; k > 0: shuffled with seed k
//!
//! The record of the program keeps no places (main.rs, advance_wcsph). This tool repeats its loop: guard readback on the same steps, the same samples.
//! It builds the solver as `Solver::new` does, but with the order of the particles free. So with ORDER 0 the fastest speeds must be those of the
//! program, digit for digit; still_water.py compares them with the record of the first run.
//!
//! OUT_DIR/history.csv: at each sample the fastest speed as the program reports it, and from the liquid read back then: number (in the fill order), place
//! and velocity of the fastest particle, how many are above the limit of the case, and the root mean square. OUT_DIR/state_NNNN.bin: all liquid at the
//! times below (dam_break::write_state). OUT_DIR/result.json: the end, or why the run stopped.
use particlesimulation::{case::CaseFile, dam_break::write_state, wall_map::{build_maps, WallShape}, wcsph::{derive, eos_density, sample_pressure, solver_domain, Solver, WallGeometry, WcsphParams}, Gpu, TankCase, CODE_REVISION};
use serde_json::json;
use std::{fs::File, io::Write, path::Path};

type Res<T> = Result<T, Box<dyn std::error::Error>>;

/// Start, build-up, end of the damping (1.0 s), and the undamped part.
const STATES_S: [f64; 10] = [0.0, 0.0075, 0.1, 0.5, 1.0, 1.1, 1.2, 1.3, 1.4, 1.5];

/// Places in memory: `order[i]` is the number in the fill order of the particle stored at i. Fisher-Yates with SplitMix64.
fn order_of(n: usize, seed: u64) -> Vec<usize> {
    let mut v: Vec<usize> = (0..n).collect();
    if seed == 0 { return v; }
    let mut s = seed;
    for i in (1..n).rev() {
        s = s.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = s;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        v.swap(i, ((z ^ (z >> 31)) % (i as u64 + 1)) as usize);
    }
    v
}

/// `Solver::new` for a case with the wall map, with the particles in the order asked for.
fn solver(gpu: &Gpu, case: &TankCase, prm: &WcsphParams, order: &[usize]) -> Res<Solver> {
    let d = derive(case, prm)?;
    let filled = gpu.read_back(&gpu.fill(&case.plan()?, case.spacing_m)?)?;
    if filled.len() != order.len() { return Err(format!("{} particles filled, {} planned", filled.len(), order.len()).into()); }
    let pos: Vec<[f64; 3]> = order.iter().map(|&i| filled[i]).collect();
    let (rho0, g) = (case.density_kg_m3, prm.gravity_m_s2);
    let rho: Vec<f64> = pos.iter().map(|x| if prm.hydrostatic_init { eos_density(rho0 * g * (d.depth_m - x[2]), rho0, d.c0_m_s) } else { rho0 }).collect();
    let whole = |ext: f64| (ext / case.spacing_m * (1.0 + 1e-9)).floor() * case.spacing_m;
    let space = WallShape::Outside { lo: [0.0; 3], hi: [whole(case.tank_length_x_m), whole(case.tank_width_y_m), f64::INFINITY] };
    let maps = build_maps(&[(0, space)], case.spacing_m, d.h_m)?;
    Solver::from_particles_with_maps(gpu, &pos, &rho, &[], &WallGeometry::default(), solver_domain(case, prm.wall_layers), 0.0, &[], rho0, d, prm.clone(), maps)
}

fn run(case: &TankCase, prm: &WcsphParams, out: &Path, seed: u64) -> Res<bool> {
    if std::env::var_os("CUDA_VISIBLE_DEVICES").is_none_or(|v| v.is_empty()) { return Err("no lease: CUDA_VISIBLE_DEVICES is unset".into()); }
    let order = order_of(case.plan()?.count as usize, seed);
    let gpu = Gpu::new(0)?;
    let mut s = solver(&gpu, case, prm, &order)?;
    let (d, limit) = (s.d, s.d.residual_velocity_threshold_m_s);
    let size = |v: &[f64; 3]| (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt();
    let mut csv = File::create(out.join("history.csv"))?;
    writeln!(csv, "t_s,fastest_m_s,particle,x_m,y_m,z_m,u_m_s,v_m_s,w_m_s,above_limit,rms_m_s")?;
    let every = (d.steps / 200).max(1);                                  // as advance_wcsph in main.rs
    let (mut next, mut stopped) = (0, None);
    for k in 0..=d.steps {
        let sample = k > 0 && (k % every == 0 || k == d.steps);
        let mut fastest = 0.0;
        if k > 0 {
            s.force_guard = sample;
            match s.step(&gpu) { Ok(v) => fastest = v, Err(e) => { stopped = Some(e.to_string()); break; } }
        }
        let save = STATES_S.get(next).is_some_and(|t| s.time_s >= t - 1e-6 * d.dt_s);
        if !sample && !save { continue; }
        let q = s.snapshot(&gpu)?;
        if save {
            write_state(File::create(out.join(format!("state_{next:04}.bin")))?, s.time_s, &q, |rho| s.pressure(rho))?;
            next += 1;
        }
        if sample {
            let v: Vec<f64> = q.vel.iter().map(size).collect();
            let i = (0..v.len()).max_by(|&a, &b| v[a].total_cmp(&v[b])).ok_or("no liquid")?;
            let (x, u) = (q.pos[i], q.vel[i]);
            writeln!(csv, "{},{fastest},{},{:.6e},{:.6e},{:.6e},{:.5e},{:.5e},{:.5e},{},{:.5e}", s.time_s, order[i], x[0], x[1], x[2], u[0], u[1], u[2],
                     v.iter().filter(|v| **v > limit).count(), (v.iter().map(|v| v * v).sum::<f64>() / v.len() as f64).sqrt())?;
        }
    }
    // The end as the program judges it (main.rs, advance_wcsph).
    let q = s.snapshot(&gpu)?;
    let p: Vec<f64> = q.rho.iter().map(|&r| s.pressure(r)).collect();
    let samples: Vec<_> = prm.sample_depth_fractions.iter().map(|f| {
        let (depth, want) = (f * d.depth_m, case.density_kg_m3 * prm.gravity_m_s2 * f * d.depth_m);
        let got = sample_pressure([case.tank_length_x_m / 2.0, case.tank_width_y_m / 2.0, d.depth_m - depth], &q.pos, &p, &q.rho, d.particle_mass_kg, d.h_m);
        json!({ "depth_fraction": f, "expected_pa": want, "measured_pa": got, "relative_error": got.map(|v| (v - want) / want) })
    }).collect();
    let inside = q.pos.iter().filter(|x| x.iter().all(|v| v.is_finite()) && x[0] >= 0.0 && x[0] <= case.tank_length_x_m && x[1] >= 0.0 && x[1] <= case.tank_width_y_m && x[2] >= 0.0).count();
    let whole = stopped.is_none();
    let rec = json!({ "note": "M1-118 still water, evidence tool; LLM-built", "code_revision": CODE_REVISION, "device": gpu.device_name(), "order_seed": seed, "case": case, "steps": d.steps, "steps_done": s.steps_done,
        "stopped": stopped, "simulated_time_s": s.time_s, "particles": q.pos.len(), "inside_tank": inside, "limit_m_s": limit, "fastest_at_end_m_s": q.vel.iter().map(size).fold(0.0, f64::max),
        "pressure_samples": samples, "wall_map_guard": s.wall_map_guard_report(&gpu)?, "states_written": next });
    std::fs::write(out.join("result.json"), serde_json::to_string_pretty(&rec)? + "\n")?;
    Ok(whole)
}

fn main() -> Res<()> {
    let a: Vec<String> = std::env::args().collect();
    if !(a.len() == 4 || a.len() == 3 && a[2] == "--check") { return Err("usage: m1118-still-water CASE.json (--check | OUT_DIR ORDER)".into()); }
    let CaseFile::Tank(case) = CaseFile::parse(&std::fs::read_to_string(&a[1])?)? else { return Err("not a tank".into()) };
    let prm = case.wcsph.clone().ok_or("no wcsph block")?;
    if !prm.exact_wall_map { return Err("the case has no exact_wall_map".into()); }
    let d = derive(&case, &prm)?;                                        // refuses what the program refuses
    if a.len() == 3 {
        println!("{}", json!({ "code_revision": CODE_REVISION, "particles": case.plan()?.count, "steps": d.steps }));
        return Ok(());
    }
    if !run(&case, &prm, Path::new(&a[2]), a[3].parse()?)? { return Err("the run stopped early; see result.json".into()); }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::order_of;

    #[test]
    fn an_order_is_a_permutation_and_its_seed_fixes_it() {
        assert_eq!(order_of(5, 0), [0, 1, 2, 3, 4]);
        let (a, b) = (order_of(16000, 1), order_of(16000, 2));
        let mut sorted = a.clone();
        sorted.sort_unstable();
        assert_eq!(sorted, order_of(16000, 0));
        assert!(a == order_of(16000, 1) && a != b);
        assert!(a.iter().enumerate().filter(|(i, v)| i == *v).count() < 20);
    }
}
