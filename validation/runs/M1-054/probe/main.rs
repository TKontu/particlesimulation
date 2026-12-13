//! M1-054 (LLM-built): runs a tank_drain case with the unmodified library, reads the state back after every step and, when the solver stops
//! by its speed guard, follows the first too-fast particle back in time. The guard is read every step, so the run ends at the first exceeding step.
//! Usage: m1054-probe <case.json> <out_dir> [steps kept = 400] [most steps = planned]
//! Writes steps.csv (one row per step), stop.json (track of the particle; each pair term of its acceleration and density rate,
//! recomputed here with the formulas of kernels/wcsph.cu, beside what the solver did) and state_mNNN.csv (all active liquid, NNN steps before the stop).
use particlesimulation::tank_drain::{build_solver, TankDrainCase};
use particlesimulation::wcsph::{wendland, wendland_dw, WallPressure, WallVelocity, ViscosityForm};
use particlesimulation::Gpu;
use serde_json::json;
use std::collections::VecDeque;
use std::io::Write;
use std::path::Path;

type R<T> = Result<T, Box<dyn std::error::Error>>;
type V = [f64; 3];
fn dot(a: V, b: V) -> f64 { a[0] * b[0] + a[1] * b[1] + a[2] * b[2] }
fn sub(a: V, b: V) -> V { [a[0] - b[0], a[1] - b[1], a[2] - b[2]] }
fn norm(a: V) -> f64 { dot(a, a).sqrt() }

struct State { t: f64, pos: Vec<V>, vel: Vec<V>, rho: Vec<f64>, off: Vec<u32>, ids: Vec<u64> }

fn take(gpu: &Gpu, s: &particlesimulation::wcsph::Solver) -> R<State> {
    let snap = s.snapshot(gpu)?;
    let (ids, off) = s.pool_ids(gpu)?.ok_or("no pool")?;
    Ok(State { t: s.time_s, pos: snap.pos, vel: snap.vel, rho: snap.rho, off, ids })
}

fn main() -> R<()> {
    let a: Vec<String> = std::env::args().collect();
    if a.len() < 3 { return Err("usage: m1054-probe <case.json> <out_dir> [steps kept] [most steps]".into()); }
    if std::env::var_os("CUDA_VISIBLE_DEVICES").is_none_or(|v| v.is_empty()) { return Err("no lease: CUDA_VISIBLE_DEVICES is unset".into()); }
    let out = Path::new(&a[2]);
    std::fs::create_dir_all(out)?;
    let j: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(&a[1])?)?;
    let case: TankDrainCase = serde_json::from_value(j["tank_drain"].clone())?;
    let prm = case.wcsph.clone();
    if prm.wall_pressure != WallPressure::Pair || prm.wall_velocity != WallVelocity::Mirror || prm.viscosity_form != ViscosityForm::Morris || prm.wall_density_prescribed_velocity {
        return Err("the pair terms here cover pair walls with mirror velocity and Morris viscosity only".into());
    }
    let keep: usize = a.get(3).map_or(Ok(400), |x| x.parse())?;
    let gpu = Gpu::new(0)?;
    let (mut solver, st, d) = build_solver(&gpu, &case)?;
    let most: u64 = a.get(4).map_or(Ok(d.steps), |x| x.parse())?;
    let (rho0, c0, h, dt, dp) = (case.density_kg_m3, d.c0_m_s, d.h_m, d.dt_s, case.spacing_m);
    let e = &case.emitters[0];
    let press = |r: f64| c0 * c0 * (r - rho0);
    let mut ring: VecDeque<State> = VecDeque::with_capacity(keep + 1);
    ring.push_back(take(&gpu, &solver)?);
    let mut csv = std::io::BufWriter::new(std::fs::File::create(out.join("steps.csv"))?);
    writeln!(csv, "step,t_s,active,emitted_layers,umax,umax_x,umax_y,umax_z,pmin,pmax,above_level_umax,above_level_pmin,above_level_pmax")?;
    let above = case.initial_fill_m + 3.0 * dp; // the falling jet, before it reaches the liquid
    let mut reason = String::new();
    for _ in 0..most {
        solver.force_guard = true;
        let r = solver.step(&gpu);
        let s = take(&gpu, &solver)?;
        let (mut um, mut at, mut lo, mut hi, mut act) = (0.0, [0.0; 3], f64::MAX, f64::MIN, 0usize);
        let mut j3 = [0.0, 0.0, 0.0];
        for i in 0..s.pos.len() {
            if s.off[i] != 0 { continue; }
            act += 1;
            let (u, p) = (norm(s.vel[i]), press(s.rho[i]));
            if u > um { um = u; at = s.pos[i]; }
            lo = lo.min(p); hi = hi.max(p);
            if s.pos[i][2] > above { j3 = [f64::max(j3[0], u), f64::min(j3[1], p), f64::max(j3[2], p)]; }
        }
        let layers = solver.pool.as_ref().and_then(|p| p.emitters().next().map(|x| x.1.layers)).unwrap_or(0);
        writeln!(csv, "{},{:.7e},{act},{layers},{um:.5e},{:.5e},{:.5e},{:.5e},{lo:.5e},{hi:.5e},{:.5e},{:.5e},{:.5e}", solver.steps_done, s.t, at[0], at[1], at[2], j3[0], j3[1], j3[2])?;
        ring.push_back(s);
        if ring.len() > keep + 1 { ring.pop_front(); }
        if let Err(x) = r { reason = x.to_string(); break; }
    }
    csv.flush()?;
    let last = ring.len() - 1;
    let Some((slot, step)) = solver.first_exceed else {
        std::fs::write(out.join("stop.json"), serde_json::to_string_pretty(&json!({"stopped": !reason.is_empty(), "reason": reason, "steps": solver.steps_done, "t_s": solver.time_s}))? + "\n")?;
        return Ok(());
    };
    let i = slot as usize;
    let id = ring[last].ids[i];
    let walls = &st.walls;
    let floor = |p: f64| prm.tensile_pressure_floor_pa.map_or(p, |f| p.max(f));
    let mut track = vec![];
    let add = |x: &mut V, k: f64, e: V| for c in 0..3 { x[c] += k * e[c]; };
    for k in 0..last {
        let (s, n) = (&ring[k], &ring[k + 1]);
        if s.off[i] != 0 || n.off[i] != 0 || s.ids[i] != id { continue; }
        let (xi, ui, ri) = (s.pos[i], s.vel[i], s.rho[i]);
        let pi = press(ri);
        let (mut near, mut nf, mut nw, mut nc) = (f64::MAX, 0, 0, 0);
        let mut sum = dp.powi(3) * wendland(0.0, h);
        let [mut f_push, mut f_pull, mut f_dis, mut f_vis, mut w_prs, mut w_dis, mut w_vis] = [[0.0; 3]; 7];
        let [mut r_div, mut r_rie, mut r_dif, mut r_wall] = [0.0; 4]; // density rate
        // One pair: geometry, then the terms.
        let mut pair = |y: V, uj: V, rj: f64, pj: f64, vj: f64, wall: bool| {
            let dx = sub(y, xi);
            let r = norm(dx);
            if r >= 2.0 * h || r <= 1e-12 * h { return; }
            let (en, dw) = ([dx[0] / r, dx[1] / r, dx[2] / r], wendland_dw(r, h));
            let gd = -prm.gravity_m_s2 * dx[2];
            sum += dp.powi(3) * wendland(r, h);
            if wall { nw += 1 } else { nf += 1; if r < 0.6 * dp { nc += 1 }; near = near.min(r); }
            let (rj, pj) = if wall { let p = pi + ri * gd; (ri, if prm.wall_pressure_non_negative { p.max(0.0) } else { p }) } else { (rj, pj) };
            let uj = if wall { [-ui[0], -ui[1], -ui[2]] } else { uj };
            let du = dot(sub(ui, uj), en);
            let rb = 0.5 * (ri + rj);
            let beta = if prm.riemann_dissipation_limiter { (3.0 * du.max(0.0) / c0).min(1.0) } else { 1.0 };
            let pm = (rj * floor(pi) + ri * floor(pj)) / (ri + rj);
            let g = 2.0 * vj * dw / ri;
            let (fp, fd, fv) = (g * pm, g * 0.5 * beta * rb * c0 * du, 2.0 * prm.viscosity_pa_s * vj * dw / (r * ri));
            let uij = sub(ui, uj);
            if wall { add(&mut w_prs, fp, en); add(&mut w_dis, fd, en); add(&mut w_vis, fv, uij); }
            else { add(if pm > 0.0 { &mut f_push } else { &mut f_pull }, fp, en); add(&mut f_dis, fd, en); add(&mut f_vis, fv, uij); }
            let dpj = (pi - pj) + rb * gd;
            let (conv, rie) = (ri * vj * du * -dw, -ri * vj * dpj / (rb * c0) * -dw);
            if wall { r_wall += conv + rie } else {
                r_div += conv; r_rie += rie;
                if prm.density_diffusion_delta > 0.0 { r_dif += prm.density_diffusion_delta * h * c0 * 2.0 * ((rj - ri) - rho0 * gd / (c0 * c0)) * vj * -dw / r; }
            }
        };
        for q in 0..s.pos.len() {
            if q == i { continue; }
            if s.off[q] == 0 { pair(s.pos[q], s.vel[q], s.rho[q], press(s.rho[q]), case.particle_mass_kg() / s.rho[q], false); }
            else if n.off[q] == 0 { // emitted at the start of this step, so not yet in the stored state
                let v = e.flow_at(s.t + 0.5 * dt) / e.area(dp)?;
                let y: V = std::array::from_fn(|c| n.pos[q][c] - dt * n.vel[q][c]);
                pair(y, std::array::from_fn(|c| v * e.normal[c]), rho0, 0.0, dp.powi(3), false);
            }
        }
        for y in walls { pair(*y, [0.0; 3], 0.0, 0.0, dp.powi(3), true); }
        let acc: V = std::array::from_fn(|c| (n.vel[i][c] - ui[c]) / dt);
        let mine: V = std::array::from_fn(|c| f_push[c] + f_pull[c] + f_dis[c] + f_vis[c] + w_prs[c] + w_dis[c] + w_vis[c] - if c == 2 { prm.gravity_m_s2 } else { 0.0 });
        let rate = (n.rho[i] - ri) / dt;
        let t = case.tank_size_m;
        track.push(json!({"steps_before_stop": last - k, "t_s": s.t, "pos_m": xi, "vel_m_s": ui, "speed_m_s": norm(ui), "rho": ri, "p_pa": pi, "volume_sum": sum,
            "fluid_neighbours": nf, "wall_neighbours": nw, "nearest_fluid_over_dp": near / dp, "fluid_closer_than_0.6_dp": nc,
            "wall_distance_m": [xi[0], t[0] - xi[0], xi[1], t[1] - xi[1], xi[2]], "below_emitter_m": e.centre_m[2] - xi[2],
            "acc_m_s2": {"solver": acc, "sum_of_terms": mine, "fluid_push": f_push, "fluid_pull": f_pull, "fluid_dissipation": f_dis, "fluid_viscous": f_vis, "wall_pressure": w_prs, "wall_dissipation": w_dis, "wall_viscous": w_vis},
            "density_rate": {"solver": rate, "sum_of_terms": r_div + r_rie + r_dif + r_wall, "approach": r_div, "riemann": r_rie, "diffusion": r_dif, "wall": r_wall}}));
    }
    for m in [0usize, 1, 2, 5, 10, 20, 50, 100, 150, 200, 300, 400] {
        if m > last { break; }
        let s = &ring[last - m];
        let mut f = std::io::BufWriter::new(std::fs::File::create(out.join(format!("state_m{m:03}.csv")))?);
        writeln!(f, "# t_s={}\nslot,id,x,y,z,u,v,w,rho", s.t)?;
        for q in 0..s.pos.len() {
            if s.off[q] != 0 { continue; }
            let (p, v) = (s.pos[q], s.vel[q]);
            writeln!(f, "{q},{},{:.8e},{:.8e},{:.8e},{:.6e},{:.6e},{:.6e},{:.12e}", s.ids[q], p[0], p[1], p[2], v[0], v[1], v[2], s.rho[q])?;
        }
    }
    let initial = st.fluid.len() as u64;
    let rec = json!({"stopped": true, "reason": reason, "steps": solver.steps_done, "t_s": solver.time_s, "dt_s": dt, "first_slot": slot, "first_step": step, "first_id": id,
        "emitted": id >= initial, "emitted_layer": (id >= initial).then(|| (id - initial) / 36), "initial_liquid": initial, "device": gpu.device_name(), "params": prm, "track": track});
    Ok(std::fs::write(out.join("stop.json"), serde_json::to_string(&rec)? + "\n")?)
}
