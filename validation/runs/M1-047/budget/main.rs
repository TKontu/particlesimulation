//! M1-047 (LLM-built): copy of ../../M1-043/budget with three additions, all read-only for the solver:
//! - the expected ghost term follows `wall_density_prescribed_velocity`: 0 with the option on, the closing rate of the wall pairs with it off.
//!   The term itself was already taken from the solver's own density rate, so it needed no change;
//! - the gauges (p.csv), frames/ and state_t*.bin of ../../M1-041/dump, so that one run serves the gap, the head and the wall force;
//! - fluid beyond a wall plane (x, y of the tank), counted after every step.
//! Usage: m1047-budget <case.json> <out_dir> [end_time_s|full] [threads]
//! track_t*.bin every 1 ms, f32: n, then per particle x y z u v w (rho - rho0) ln(S/L) and the 7 sums a b c d e_ghost e_jump t.
//! pair_t*.bin at the frame times, f64: n, t, dt, then x y z u v w rho before, the same after one step, and the 7 terms of that step.
use particlesimulation::dam_break::{build_solver, DamBreakCase, DeviceAreaProbes, DeviceProbes, Reading};
use particlesimulation::wcsph::{wendland_alpha, Snapshot};
use particlesimulation::Gpu;
use std::io::Write;
use std::path::Path;

type R<T> = Result<T, Box<dyn std::error::Error>>;
const NT: usize = 7;
/// Only particles that have stayed this close to the jet axis (y) are followed; the others get NaN for good. The regions end at 10 mm.
const STRIP: f64 = 0.025;

/// Cells over the fluid's bounding box, ids sorted by cell. z is periodic with at least three cells.
struct Grid { lo: [f64; 2], cs: f64, n: [i64; 3], start: Vec<u32>, ids: Vec<u32>, pos: Vec<[f64; 3]> }
impl Grid {
    fn cell(&self, p: &[f64; 3]) -> Option<usize> {
        let (i, j) = (((p[0] - self.lo[0]) / self.cs).floor() as i64, ((p[1] - self.lo[1]) / self.cs).floor() as i64);
        let k = ((p[2] / self.cs).floor() as i64).rem_euclid(self.n[2]);
        (i >= 0 && i < self.n[0] && j >= 0 && j < self.n[1]).then(|| ((i * self.n[1] + j) * self.n[2] + k) as usize)
    }
    fn new(lo: [f64; 2], n: [i64; 3], cs: f64, pos: &[[f64; 3]]) -> Grid {
        let mut g = Grid { lo, cs, n, start: vec![0; (n[0] * n[1] * n[2]) as usize + 1], ids: vec![], pos: vec![] };
        let c: Vec<Option<usize>> = pos.iter().map(|p| g.cell(p)).collect();
        for &c in c.iter().flatten() { g.start[c + 1] += 1; }
        for q in 1..g.start.len() { g.start[q] += g.start[q - 1]; }
        let mut at = g.start.clone();
        g.ids = vec![0; *g.start.last().unwrap() as usize];
        for (i, c) in c.iter().enumerate() { if let Some(c) = c { g.ids[at[*c] as usize] = i as u32; at[*c] += 1; } }
        g.pos = g.ids.iter().map(|&i| pos[i as usize]).collect();
        g
    }
    /// Calls f(id, r_j - r_i, r^2) for every particle within sqrt(reach2) of p (nearest image along z).
    fn around(&self, p: &[f64; 3], reach2: f64, mut f: impl FnMut(usize, [f64; 3], f64)) {
        let lz = self.cs * self.n[2] as f64;
        let b = [((p[0] - self.lo[0]) / self.cs).floor() as i64, ((p[1] - self.lo[1]) / self.cs).floor() as i64, (p[2] / self.cs).floor() as i64];
        for i in (b[0] - 1).max(0)..=(b[0] + 1).min(self.n[0] - 1) { for j in (b[1] - 1).max(0)..=(b[1] + 1).min(self.n[1] - 1) { for k in b[2] - 1..=b[2] + 1 {
            let c = ((i * self.n[1] + j) * self.n[2] + k.rem_euclid(self.n[2])) as usize;
            for q in self.start[c] as usize..self.start[c + 1] as usize {
                let y = &self.pos[q];
                let (dx, dy, mut dz) = (y[0] - p[0], y[1] - p[1], y[2] - p[2]);
                if dz > 0.5 * lz { dz -= lz } else if dz < -0.5 * lz { dz += lz }
                let r2 = dx * dx + dy * dy + dz * dz;
                if r2 < reach2 { f(self.ids[q] as usize, [dx, dy, dz], r2); }
            }
        } } }
    }
}

struct Par { h: f64, alpha: f64, v0: f64, rho0: f64, c0: f64, delta: f64, gy: f64, lz: f64, clamp: bool, real: bool, lat: f64 }
impl Par {
    fn w(&self, r2: f64) -> f64 { let q = r2.sqrt() / self.h; if q >= 2.0 { 0.0 } else { let t = 1.0 - 0.5 * q; self.alpha * t * t * t * t * (2.0 * q + 1.0) } }
    /// ln S_i at the start, ln S_i after the step, the 7 terms, and |solver - formulas| of the density rate (1/s) with mirror and pair walls.
    fn one(&self, i: usize, a: &Snapshot, b: &Snapshot, walls: &[[f64; 3]], gf: &Grid, gw: &Grid, dt: f64, reach2: f64) -> ([f64; 2], [f64; NT], f64) {
        let (xi, vi, ri) = (a.pos[i], a.vel[i], a.rho[i]);
        let pi = self.c0 * self.c0 * (ri - self.rho0);
        let wrap = |mut d: [f64; 3]| { d[2] -= self.lz * (d[2] / self.lz).round(); d };
        let n2 = |d: [f64; 3]| d[0] * d[0] + d[1] * d[1] + d[2] * d[2];
        let (mut s, mut sd, mut s1) = (self.alpha, self.alpha, self.alpha);
        let (mut cff, mut cw, mut rie, mut dif, mut jump, mut nn) = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
        let dw = |r: f64| { let q = r / self.h; let t = 1.0 - 0.5 * q; 5.0 * self.alpha / self.h * q * t * t * t }; // -dW/dr
        gf.around(&xi, reach2, |j, d, r2| {
            if j == i { return; }
            s += self.w(r2);
            sd += self.w(n2(std::array::from_fn(|c| d[c] + dt * (b.vel[j][c] - b.vel[i][c]))));
            s1 += self.w(n2(wrap(std::array::from_fn(|c| b.pos[j][c] - b.pos[i][c]))));
            if r2 >= 4.0 * self.h * self.h { return; }
            let r = r2.sqrt();
            let (g, rj) = (dw(r), a.rho[j]);
            let vj = self.rho0 * self.v0 / rj;
            let du = ((vi[0] - a.vel[j][0]) * d[0] + (vi[1] - a.vel[j][1]) * d[1] + (vi[2] - a.vel[j][2]) * d[2]) / r;
            let (rb, gd) = (0.5 * (ri + rj), self.gy * d[1]);
            let dp = pi - self.c0 * self.c0 * (rj - self.rho0) + rb * gd;
            cff += vj * du * g;
            nn += self.v0 * du * g;
            rie -= vj * dp / (rb * self.c0) * g;
            dif += self.delta * self.h * self.c0 * 2.0 * ((rj - ri) - self.rho0 * gd / (self.c0 * self.c0)) * vj * g / (r * ri);
        });
        gw.around(&xi, reach2, |j, d, r2| {
            let y = walls[j];
            s += self.w(r2);
            sd += self.w(n2(std::array::from_fn(|c| d[c] - dt * b.vel[i][c])));
            s1 += self.w(n2(wrap(std::array::from_fn(|c| y[c] - b.pos[i][c]))));
            if r2 >= 4.0 * self.h * self.h { return; }
            let r = r2.sqrt();
            let (g, gd) = (dw(r), self.gy * d[1]);
            let un = (vi[0] * d[0] + vi[1] * d[1] + vi[2] * d[2]) / r;
            let mut pj = pi + ri * gd;
            if self.clamp && pj < 0.0 { pj = 0.0; }
            cw += self.v0 * un * g;
            nn += self.v0 * un * g;
            jump -= self.v0 * (pi - pj + ri * gd) / (ri * self.c0) * g;
        });
        let x = b.rho[i] / ri - 1.0;
        let f = if x == 0.0 { 1.0 } else { x.ln_1p() / x };
        let total = x / dt;
        let nn = nn / (self.v0 * s);
        let ghost = total - (cff + cw + rie + dif + jump);             // what the solver adds at the wall beyond the real wall velocity
        let lin = dt * nn;
        ([(s * self.v0 / self.lat).ln(), (s1 * self.v0 / self.lat).ln()],
         [dt * f * (cff + cw) - lin, dt * f * rie, dt * f * dif, -(s1 / sd).ln(), dt * f * ghost, dt * f * jump, lin - (sd / s).ln()], (ghost - if self.real { 0.0 } else { cw }).abs())
    }
}

fn put32(b: &mut Vec<u8>, v: f64) { b.extend((v as f32).to_le_bytes()); }

fn row(f: &mut impl Write, t: f64, r: &Reading, a: &[Option<f64>], case: &DamBreakCase) -> R<()> {
    let s = |v: Option<f64>| v.map(|x| format!("{x:.6e}")).unwrap_or_default();
    write!(f, "{t:.7e},{}", s(r.front_x_m))?;
    for p in &r.pressure_pa { write!(f, ",{}", s(*p))?; }
    for (v, p) in a.iter().zip(&case.probes) { if p.sensor_diameter_m.is_some() { write!(f, ",{}", s(*v))?; } }
    Ok(writeln!(f)?)
}

fn main() -> R<()> {
    let a: Vec<String> = std::env::args().collect();
    if a.len() < 3 { return Err("usage: m1047-budget <case.json> <out_dir> [end_time_s] [threads]".into()); }
    if std::env::var_os("CUDA_VISIBLE_DEVICES").is_none_or(|v| v.is_empty()) { return Err("no lease: CUDA_VISIBLE_DEVICES is unset".into()); }
    let out = Path::new(&a[2]);
    let j: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(&a[1])?)?;
    let mut case: DamBreakCase = serde_json::from_value(j["dam_break"].clone())?;
    if let Some(e) = a.get(3).filter(|e| *e != "full") { case.wcsph.end_time_s = e.parse()?; }
    let threads: usize = a.get(4).map_or(Ok(4), |t| t.parse())?;
    std::fs::create_dir_all(out.join("frames"))?;
    let gpu = Gpu::new(0)?;
    let free0 = gpu.ctx.mem_get_info()?.0;
    let (mut solver, st, d) = build_solver(&gpu, &case)?;
    let (dp, h, dt, lz) = (case.spacing_m, d.h_m, d.dt_s, st.period_z_m);
    let mut par = Par { h, alpha: wendland_alpha(h), v0: dp.powi(3), rho0: case.density_kg_m3, c0: d.c0_m_s, delta: case.wcsph.density_diffusion_delta,
        gy: -case.wcsph.gravity_m_s2, lz, clamp: case.wcsph.wall_pressure_non_negative, real: case.wcsph.wall_density_prescribed_velocity, lat: 1.0 };
    let m = (2.0 * h / dp).ceil() as i64;
    par.lat = (-m..=m).flat_map(|i| (-m..=m).flat_map(move |j| (-m..=m).map(move |k| ((i * i + j * j + k * k) as f64) * dp * dp))).map(|r2| par.w(r2)).sum::<f64>() * par.v0;
    let nz = (lz / (2.0 * h)).floor() as i64;
    if nz < 3 { return Err("slab too thin for three cells".into()); }
    let cs = lz / nz as f64;
    let n = st.fluid.len();
    let axis = case.column_origin_m.map_or(0.0, |o| o[1]) + 0.5 * case.column_m[1];
    let mut sum = vec![[0f64; NT]; n];
    let mut prev = solver.snapshot(&gpu)?;
    let mut times = case.frame_times_s.clone();
    times.sort_by(f64::total_cmp);
    let (mut next, mut ms, mut worst, mut largest, mut close, mut umax) = (0usize, 1u32, 0f64, 0f64, 0f64, 0f64);
    let mut g0: Vec<f64> = vec![];
    let mut line = DeviceProbes::new(&gpu, &case.probes)?;
    let mut area = DeviceAreaProbes::new(&gpu, &case.probes, st.period_z_m)?;
    let mut csv = std::io::BufWriter::new(std::fs::File::create(out.join("p.csv"))?);
    write!(csv, "t_s,front_x_m")?;
    for p in &case.probes { write!(csv, ",p_{}_pa", p.name)?; }
    for p in case.probes.iter().filter(|p| p.sensor_diameter_m.is_some()) { write!(csv, ",pa_{}_pa", p.name)?; }
    writeln!(csv)?;
    let r = line.read(&gpu, &solver, par.rho0, case.front_band_m)?;
    row(&mut csv, 0.0, &r, &area.read(&gpu, &solver, par.rho0)?, &case)?;
    let (mut most_out, mut last_out, mut deepest, min_free) = (0usize, 0usize, f64::MIN, gpu.ctx.mem_get_info()?.0);
    let start = std::time::Instant::now();
    for k in 0..d.steps {
        let t = solver.time_s;
        umax = umax.max(solver.step(&gpu).inspect_err(|_| { let _ = csv.flush(); })?);
        let cur = solver.snapshot(&gpu)?;
        let reading = line.read(&gpu, &solver, par.rho0, case.front_band_m)?;
        row(&mut csv, solver.time_s, &reading, &area.read(&gpu, &solver, par.rho0)?, &case)?;
        let [lx, ly] = case.tank_size_m;
        let depth = |x: &[f64; 3]| (-x[0]).max(x[0] - lx).max(-x[1]).max(x[1] - ly);
        last_out = cur.pos.iter().filter(|x| depth(x) > 0.0).count();
        most_out = most_out.max(last_out);
        deepest = cur.pos.iter().map(depth).fold(deepest, f64::max);
        for i in 0..n { if (prev.pos[i][1] - axis).abs() > STRIP { sum[i] = [f64::NAN; NT]; } }
        let mut far = 0f64;
        let (mut lo, mut hi) = ([f64::MAX; 2], [f64::MIN; 2]);
        for i in 0..n {
            let mut r2 = 0.0;
            for c in 0..3 { let mut e = cur.pos[i][c] - prev.pos[i][c]; if c == 2 { e -= lz * (e / lz).round(); } r2 += e * e; }
            let v2: f64 = cur.vel[i].iter().map(|v| v * v).sum::<f64>() * dt * dt;
            far = far.max(r2).max(v2);
            for c in 0..2 { lo[c] = lo[c].min(prev.pos[i][c]); hi[c] = hi[c].max(prev.pos[i][c]); }
        }
        let reach = 2.0 * h + 2.0 * far.sqrt();
        if reach > cs { return Err(format!("step {k}: particles move {} m, beyond the cell margin", far.sqrt()).into()); }
        let dim = [((hi[0] - lo[0]) / cs) as i64 + 3, ((hi[1] - lo[1]) / cs) as i64 + 3, nz];
        let org = [lo[0] - cs, lo[1] - cs];
        let (gf, gw) = (Grid::new(org, dim, cs, &prev.pos), Grid::new(org, dim, cs, &st.walls));
        let mut res = vec![([0f64; 2], [0f64; NT], 0f64); n];
        std::thread::scope(|s| {
            for (c, part) in res.chunks_mut(n.div_ceil(threads)).enumerate() {
                let (par, prev, cur, walls, gf, gw, sum, off) = (&par, &prev, &cur, &st.walls, &gf, &gw, &sum, c * n.div_ceil(threads));
                s.spawn(move || for (q, r) in part.iter_mut().enumerate() { if sum[off + q][0].is_nan() { *r = ([f64::NAN; 2], [f64::NAN; NT], 0.0); continue; } *r = par.one(off + q, prev, cur, walls, gf, gw, dt, reach * reach); });
            }
        });
        if k == 0 { g0 = (0..n).map(|i| (prev.rho[i] / par.rho0).ln() - res[i].0[0]).collect(); }
        if next < times.len() && t >= times[next] - 0.5 * dt {
            let mut b: Vec<u8> = Vec::with_capacity(8 * (3 + 21 * n));
            for v in [n as f64, t, dt] { b.extend(v.to_le_bytes()); }
            for s in [&prev, &cur] { for i in 0..n { for v in s.pos[i].iter().chain(&s.vel[i]).chain([&s.rho[i]]) { b.extend(v.to_le_bytes()); } } }
            for r in &res { for v in r.1 { b.extend(v.to_le_bytes()); } }
            std::fs::write(out.join(format!("pair_t{:.3}.bin", times[next])), b)?;
            let mut b: Vec<u8> = Vec::with_capacity(8 * (3 + 10 * n));
            for v in [n as f64, t, dt] { b.extend(v.to_le_bytes()); }
            for i in 0..n { for v in prev.pos[i].iter().chain(&prev.vel[i]).chain([&prev.rho[i]]) { b.extend(v.to_le_bytes()); } }
            for v in cur.vel.iter().flatten() { b.extend(v.to_le_bytes()); }
            std::fs::write(out.join(format!("state_t{:.3}.bin", times[next])), b)?;
            let mut f = std::io::BufWriter::new(std::fs::File::create(out.join(format!("frames/frame_t{:.3}.csv", times[next])))?);
            writeln!(f, "# t_s={}; fluid of the first z layer (z < spacing)\nx,y,speed,p", times[next])?;
            for (i, (p, v)) in prev.pos.iter().zip(&prev.vel).enumerate() {
                if p[2] >= dp { continue; }
                writeln!(f, "{:.5e},{:.5e},{:.4e},{:.4e}", p[0], p[1], (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt(), solver.pressure(prev.rho[i]))?;
            }
            next += 1;
        }
        if k == 0 { track(out, 0.0, &prev, &res.iter().map(|r| r.0[0]).collect::<Vec<_>>(), &sum, par.rho0)?; }
        for i in 0..n {
            for q in 0..NT { sum[i][q] += res[i].1[q]; }
            worst = worst.max(res[i].2);
            if !sum[i][0].is_nan() { largest = largest.max((cur.rho[i] / prev.rho[i] - 1.0).abs() / dt); }
        }
        if solver.time_s >= ms as f64 * 1e-3 - 0.5 * dt || k + 1 == d.steps {
            let ln_s: Vec<f64> = res.iter().map(|r| r.0[1]).collect();
            for i in 0..n { close = close.max(((cur.rho[i] / par.rho0).ln() - ln_s[i] - g0[i] - sum[i].iter().sum::<f64>()).abs()); }
            if solver.time_s >= ms as f64 * 1e-3 - 0.5 * dt { track(out, ms as f64 * 1e-3, &cur, &ln_s, &sum, par.rho0)?; ms += 1; }
        }
        prev = cur;
    }
    csv.flush()?;
    let rec = serde_json::json!({ "fluid": n, "wall": st.walls.len(), "steps": solver.steps_done, "dt_s": dt, "max_speed_m_s": umax, "lattice_sum": par.lat,
        "wall_time_s": start.elapsed().as_secs_f64().round(), "max_density_rate_1_s": largest, "max_rate_difference_mirror_pair_walls_1_s": worst,
        "max_closing_error": close, "peak_device_bytes": free0.saturating_sub(min_free),
        "fluid_beyond_a_wall_most": most_out, "fluid_beyond_a_wall_at_end": last_out, "deepest_beyond_a_wall_m": deepest, "device": gpu.device_name(), "params": case.wcsph });
    Ok(std::fs::write(out.join("r.json"), serde_json::to_string_pretty(&rec)? + "\n")?)
}

fn track(out: &Path, t: f64, s: &Snapshot, ln_s: &[f64], sum: &[[f64; NT]], rho0: f64) -> R<()> {
    let mut b = Vec::with_capacity(4 * (1 + 15 * s.pos.len()));
    put32(&mut b, s.pos.len() as f64);
    for i in 0..s.pos.len() {
        for v in s.pos[i].iter().chain(&s.vel[i]).chain(&[s.rho[i] - rho0, ln_s[i]]).chain(&sum[i]) { put32(&mut b, *v); }
    }
    Ok(std::fs::write(out.join(format!("track_t{t:.3}.bin")), b)?)
}
