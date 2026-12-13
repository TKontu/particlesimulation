//! M1-061 (LLM-built): torque.rs of M1-054, its torque terms unchanged, plus the liquid away from the walls (12 to 18 mm): the fit u = A r + B / r over all
//! samples (B over the exact B is the shear that is really there), and at the first, middle and last sample the kernel sum
//! 5 sum V |dW| r (e.e_r)^2 (e.e_t)^2 around some particles: the share of the viscosity that the central pair form carries there.
//! M1-054 (LLM-built): a Couette case with the unmodified library, at the samples of `couette::run`. At every sample the torque on the inner
//! cylinder is recomputed on the host from the state before the step, split into mean pressure, Riemann dissipation and viscosity (formulas of
//! kernels/wcsph.cu), and compared with the solver's own wall load. Usage: m1061-torque <case.json> <out.json>
use particlesimulation::couette::CouetteCase;
use particlesimulation::wcsph::{extrapolated_ghost_velocity, wendland_dw, Solver, ViscosityForm, WallPressure, WallVelocity};
use particlesimulation::Gpu;
use serde_json::json;

type V = [f64; 3];
fn dot(a: V, b: V) -> f64 { a[0] * b[0] + a[1] * b[1] + a[2] * b[2] }

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let a: Vec<String> = std::env::args().collect();
    if a.len() != 3 { return Err("usage: m1061-torque <case.json> <out.json>".into()); }
    if std::env::var_os("CUDA_VISIBLE_DEVICES").is_none_or(|v| v.is_empty()) { return Err("no lease: CUDA_VISIBLE_DEVICES is unset".into()); }
    let j: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(&a[1])?)?;
    let case: CouetteCase = serde_json::from_value(j["couette"].clone())?;
    let prm = case.wcsph.clone();
    if prm.wall_pressure != WallPressure::Pair || prm.wall_velocity != WallVelocity::Extrapolated || prm.viscosity_form != ViscosityForm::MonaghanCentral || prm.wall_acceleration_pressure {
        return Err("the terms here cover pair walls, extrapolated wall velocity and central viscosity only".into());
    }
    let gpu = Gpu::new(0)?;
    let (started, free) = (std::time::Instant::now(), gpu.ctx.mem_get_info()?.0);
    let (geo, d, body) = (case.geometry()?, case.derive()?, case.body());
    let rho0 = case.density_kg_m3;
    let mut s = Solver::from_particles(&gpu, &geo.fluid, &vec![rho0; geo.fluid.len()], &geo.walls, &geo.wall, geo.domain, geo.length_z_m, &[body], rho0, d, prm.clone())?;
    let used = free.saturating_sub(gpu.ctx.mem_get_info()?.0);
    let t_an = case.analytic().torque_per_length(prm.viscosity_pa_s);
    let from = (case.average_from_s / d.dt_s).ceil() as u64;
    let inner: Vec<usize> = (0..geo.walls.len()).filter(|&k| geo.wall.groups[k] == 1).collect();
    let (h, c0, lz, dp, m) = (d.h_m, d.c0_m_s, geo.length_z_m, case.spacing_m, d.particle_mass_kg);
    let floor = |p: f64| prm.tensile_pressure_floor_pa.map_or(p, |f| p.max(f));
    let (mut rows, mut worst) = (vec![], 0f64);
    let (mut fit, mut sums) = ([0f64; 5], vec![]); // sums of r^2, 1, 1/r^2, r u, u/r
    let samples = (d.steps - from) / case.sample_every_steps + 1;
    for k in 1..=d.steps {
        let sample = k >= from && (k - from) % case.sample_every_steps == 0;
        s.record_loads = sample;
        let before = if sample { Some((s.time_s, s.snapshot(&gpu)?)) } else { None };
        s.step(&gpu)?;
        let Some((t, b)) = before else { continue };
        let own = s.wall_loads(&gpu)?[1].torque_about([0.0; 3], [0.0, 0.0, 1.0]) / lz;
        let (r, w) = (body.rotation_matrix(t), body.angular_velocity(t));
        let turn = |p: V| -> V { std::array::from_fn(|c| dot(r[c], p)) };
        let walls: Vec<(V, V, V, f64)> = inner.iter().map(|&q| {
            let x = turn(geo.walls[q]);
            (x, [w[1] * x[2] - w[2] * x[1], w[2] * x[0] - w[0] * x[2], w[0] * x[1] - w[1] * x[0]], turn(geo.wall.normals[q]), geo.wall.depths[q])
        }).collect();
        let (mut tp, mut td, mut tv, mut np, mut sp, mut close) = (0.0, 0.0, 0.0, 0u64, 0.0, f64::MAX);
        let mut near = 0u64;
        let middle: Vec<usize> = (0..b.pos.len()).filter(|&i| { let q = b.pos[i][0].hypot(b.pos[i][1]); (0.012..=0.018).contains(&q) }).collect();
        for &i in &middle {
            let (x, u) = (b.pos[i], b.vel[i]);
            let q = x[0].hypot(x[1]);
            let ut = (x[0] * u[1] - x[1] * u[0]) / q;
            for (s, v) in fit.iter_mut().zip([q * q, 1.0, 1.0 / (q * q), q * ut, ut / q]) { *s += v; }
        }
        if [0, samples / 2, samples - 1].contains(&(rows.len() as u64)) {
            let some: Vec<usize> = middle.iter().copied().step_by((middle.len() / 2000).max(1)).collect();
            let mut sum = 0.0;
            for &i in &some {
                let x = b.pos[i];
                let q = x[0].hypot(x[1]);
                for (y, rj) in b.pos.iter().zip(&b.rho) {
                    let mut e = [y[0] - x[0], y[1] - x[1], y[2] - x[2]];
                    e[2] -= lz * (e[2] / lz).round();
                    let dist = dot(e, e).sqrt();
                    if dist >= 2.0 * h || dist <= 1e-12 * h { continue; }
                    let (er, et) = ((e[0] * x[0] + e[1] * x[1]) / (q * dist), (x[0] * e[1] - x[1] * e[0]) / (q * dist));
                    sum += 5.0 * m / rj * wendland_dw(dist, h).abs() * dist * er * er * et * et;
                }
            }
            sums.push(json!({"t_s": t, "particles": some.len(), "kernel_sum": sum / some.len() as f64}));
        }
        for (x, (u, &ri)) in b.pos.iter().zip(b.vel.iter().zip(&b.rho)) {
            let rad = (x[0] * x[0] + x[1] * x[1]).sqrt();
            if rad > case.r_inner_m + 2.0 * h { continue; }
            near += 1;
            let pi = c0 * c0 * (ri - rho0);
            sp += pi;
            close = close.min(rad - case.r_inner_m);
            for (y, vw, n, dep) in &walls {
                let mut e = [y[0] - x[0], y[1] - x[1], y[2] - x[2]];
                e[2] -= lz * (e[2] / lz).round();
                let dist = dot(e, e).sqrt();
                if dist >= 2.0 * h || dist <= 1e-12 * h { continue; }
                np += 1;
                let xj: V = std::array::from_fn(|c| x[c] + e[c]);
                let uj = extrapolated_ghost_velocity(*u, *vw, *x, xj, *n, *dep, 0.5 * dp);
                let en: V = std::array::from_fn(|c| e[c] / dist);
                let du = dot([u[0] - uj[0], u[1] - uj[1], u[2] - uj[2]], en);
                let dw = wendland_dw(dist, h);
                let beta = if prm.riemann_dissipation_limiter { (3.0 * du.max(0.0) / c0).min(1.0) } else { 1.0 };
                let pw = if prm.wall_pressure_non_negative { pi.max(0.0) } else { pi };
                let g = 2.0 * dp.powi(3) * dw / ri;
                // central forces: torque of F = -m a e at the wall particle
                let arm = -m * (y[0] * en[1] - y[1] * en[0]) / lz;
                tp += arm * g * 0.5 * (floor(pi) + floor(pw));
                td += arm * g * 0.5 * beta * ri * c0 * du;
                tv += arm * 5.0 * 2.0 * prm.viscosity_pa_s * dp.powi(3) * dw / (dist * ri) * du;
            }
        }
        worst = worst.max((tp + td + tv - own).abs() / t_an);
        rows.push([t, own, tp, td, tv, np as f64 / near as f64, sp / near as f64, close / dp]);
    }
    let shear = (fit[0] * fit[4] - fit[1] * fit[3]) / (fit[0] * fit[2] - fit[1] * fit[1]) / case.analytic().b;
    let mean = |c: usize| rows.iter().map(|r| r[c]).sum::<f64>() / rows.len() as f64;
    let rec = json!({"steps": s.steps_done, "samples": rows.len(), "analytic_torque_n": t_an, "inner_relative_error": (-mean(1) - t_an) / t_an,
        "mean_over_analytic": {"solver": -mean(1) / t_an, "mean_pressure": -mean(2) / t_an, "dissipation": -mean(3) / t_an, "viscous": -mean(4) / t_an},
        "liquid": {"shear_over_analytic": shear, "kernel_sums": sums},
        "dt_s": d.dt_s, "fluid_particles": geo.fluid.len(), "wall_particles": geo.walls.len(), "length_z_m": lz, "wall_time_s": started.elapsed().as_secs_f64(),
        "device_memory_bytes": used, "largest_difference_to_solver_over_analytic": worst, "wall_pairs_per_near_particle": mean(5), "mean_pressure_near_wall_pa": mean(6), "closest_particle_over_dp": rows.iter().map(|r| r[7]).fold(f64::MAX, f64::min),
        "columns": ["t_s", "solver_torque_per_length_n", "mean_pressure", "dissipation", "viscous", "wall_pairs_per_near_particle", "mean_pressure_near_wall_pa", "closest_particle_over_dp"], "rows": rows,
        "device": gpu.device_name(), "params": prm});
    Ok(std::fs::write(&a[2], serde_json::to_string(&rec)? + "\n")?)
}
