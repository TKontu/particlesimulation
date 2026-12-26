//! Pure-Rust host physics oracles and Wendland C2 kernel helpers.
use std::f64::consts::PI;

use super::params::ViscosityForm;

/// Thresholds and scan length [spacings] of the surface test (M1-078; source: kernels/wcsph.cu, `surface_flag_impl`).
pub const SURFACE_LAMBDA_LO: f64 = 0.2;
pub const SURFACE_LAMBDA_HI: f64 = 0.75;
pub const SURFACE_SCAN: f64 = 1.33;

/// Host oracle of `ps_surface_flags`: the smallest eigenvalue of sum_j V_j grad W (x) (x_j - x_i) and whether particle i is a surface particle.
/// `nb`: (x_j - x_i, V_j) of its oil and wall neighbours. The device compares leading minors instead of an eigenvalue.
pub fn surface_test(nb: &[([f64; 3], f64)], h: f64, dp: f64) -> (f64, bool) {
    let len = |d: &[f64; 3]| (d[0] * d[0] + d[1] * d[1] + d[2] * d[2]).sqrt();
    let near: Vec<_> = nb.iter().filter(|(d, _)| len(d) < 2.0 * h && len(d) > 1e-12 * h).collect();
    let (mut m, mut g) = ([[0.0; 3]; 3], [0.0; 3]);
    for (d, v) in &near {
        let w = -v * wendland_dw(len(d), h) / len(d);
        for a in 0..3 { g[a] += w * d[a]; for b in 0..3 { m[a][b] += w * d[a] * d[b]; } }
    }
    // Eigenvalues of a symmetric 3 x 3 matrix from its invariants.
    let det = |m: &[[f64; 3]; 3]| m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0]) + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]);
    let q = (m[0][0] + m[1][1] + m[2][2]) / 3.0;
    let dev: [[f64; 3]; 3] = std::array::from_fn(|a| std::array::from_fn(|b| m[a][b] - if a == b { q } else { 0.0 }));
    let s = (dev.iter().flatten().map(|v| v * v).sum::<f64>() / 6.0).sqrt();
    let lambda = if s == 0.0 { q } else { q + 2.0 * s * ((det(&dev) / (2.0 * s * s * s)).clamp(-1.0, 1.0).acos() / 3.0 + 2.0 * PI / 3.0).cos() };
    if lambda < SURFACE_LAMBDA_LO { return (lambda, true); }
    if lambda > SURFACE_LAMBDA_HI { return (lambda, false); }
    // n = -M^-1 g by Cramer's rule, made a unit vector.
    let dm = det(&m);
    let n: [f64; 3] = std::array::from_fn(|c| -det(&std::array::from_fn(|a| std::array::from_fn(|b| if b == c { g[a] } else { m[a][b] }))) / dm);
    let (l, big) = (len(&n), SURFACE_SCAN * dp);
    let seen = near.iter().any(|(d, _)| {
        let along = (0..3).map(|k| d[k] * n[k] / l).sum::<f64>();
        if len(d) <= 2f64.sqrt() * big { along >= 0.5f64.sqrt() * len(d) } else { len(&std::array::from_fn(|k| d[k] - big * n[k] / l)) <= big }
    });
    (lambda, !seen)
}

/// Host oracle of the M1-017 negative-pressure cut-off: the pressure used in the momentum flux.
pub fn tensile_cutoff(p: f64, floor: Option<f64>) -> f64 {
    match floor { Some(f) if p < f => f, _ => p }
}

/// Host oracle of the Riemann pressure acceleration of fluid i at rest (u = 0, mu = 0, g = 0; fluid neighbours
/// only): a_i = sum_j 2 p*_ij V_j dW_ij e_ij / rho_i, p* = (rho_j p_i' + rho_i p_j')/(rho_i + rho_j), p' the
/// [`tensile_cutoff`] pressures. `nb`: (r_j - r_i, rho_j). Used by the M1-017 GPU parity test.
pub fn rest_pressure_acceleration(rho_i: f64, nb: &[([f64; 3], f64)], mass: f64, h: f64, rho0: f64, c0: f64, floor: Option<f64>) -> [f64; 3] {
    let pi = tensile_cutoff(eos_pressure(rho_i, rho0, c0), floor);
    let mut a = [0.0; 3];
    for &(d, rho_j) in nb {
        let r = (d[0] * d[0] + d[1] * d[1] + d[2] * d[2]).sqrt();
        if r <= 1e-12 * h || r >= 2.0 * h { continue; }
        let pj = tensile_cutoff(eos_pressure(rho_j, rho0, c0), floor);
        let ps = (rho_j * pi + rho_i * pj) / (rho_i + rho_j);
        let f = 2.0 * ps * (mass / rho_j) * wendland_dw(r, h) / rho_i;
        for k in 0..3 { a[k] += f * d[k] / r; }
    }
    a
}

/// Host oracle of `ps_wall_pressure` (Adami et al. 2012 eq. 27). `nb`: (W_wf, p_f, rho_f, r_w - r_f) of the fluid
/// neighbours of wall particle w; `g_eff` = g - a_w. No neighbour: 0. `non_negative` floors the result at 0.
pub fn adami_wall_pressure(nb: &[(f64, f64, f64, [f64; 3])], g_eff: [f64; 3], non_negative: bool) -> f64 {
    let (mut sp, mut sw) = (0.0, 0.0);
    for &(w, p, rho, d) in nb {
        if w <= 0.0 { continue; }
        sp += w * p + w * rho * (g_eff[0] * d[0] + g_eff[1] * d[1] + g_eff[2] * d[2]);
        sw += w;
    }
    let p = if sw > 0.0 { sp / sw } else { 0.0 };
    if non_negative && p < 0.0 { 0.0 } else { p }
}

/// Wall pressure seen by fluid i in `pair` mode: p_i + rho_i g_eff.(r_w - r_i), floored at 0 if `non_negative`.
pub fn pair_wall_pressure(p_i: f64, rho_i: f64, g_eff: [f64; 3], r_wi: [f64; 3], non_negative: bool) -> f64 {
    let p = p_i + rho_i * (g_eff[0] * r_wi[0] + g_eff[1] * r_wi[1] + g_eff[2] * r_wi[2]);
    if non_negative && p < 0.0 { 0.0 } else { p }
}

/// Free-surface thresholds of particle shifting on the kernel completeness Gamma (bulk ~1): below
/// `SHIFT_SURFACE_LO` no shift; below `SHIFT_SURFACE_HI` the normal component is removed.
pub const SHIFT_SURFACE_LO: f64 = 0.4;
pub const SHIFT_SURFACE_HI: f64 = 0.9;
/// Cap on one step's shift, as a fraction of the particle spacing.
pub const SHIFT_MAX_FRACTION: f64 = 0.05;

/// One particle's shift (host oracle of `ps_particle_shift`): `nb` = (r_j - r_i, V_j) for neighbours within 2h,
/// `v_i` = V_i, `u` = |u_i|. Returns (dr, Gamma).
pub fn shift_displacement(nb: &[([f64; 3], f64)], v_i: f64, u: f64, h: f64, dp: f64, coef: f64, dt: f64) -> ([f64; 3], f64) {
    let alpha = wendland_alpha(h);
    let w_dp = wendland(dp, h);
    let mut gam = v_i * alpha;
    let (mut gg, mut gc) = ([0.0; 3], [0.0; 3]);
    for (d, vj) in nb {
        let r = (d[0] * d[0] + d[1] * d[1] + d[2] * d[2]).sqrt();
        if r <= 1e-12 * h || r >= 2.0 * h { continue; }
        let w = wendland(r, h);
        gam += vj * w;
        let g = -vj * wendland_dw(r, h) / r;
        let t = 1.0 + 0.2 * (w / w_dp).powi(4);
        for k in 0..3 { gg[k] += g * d[k]; gc[k] += g * t * d[k]; }
    }
    if gam < SHIFT_SURFACE_LO { return ([0.0; 3], gam); }
    let dd = coef * h * u * dt;
    let mut e: [f64; 3] = std::array::from_fn(|k| -dd * gc[k]);
    if gam < SHIFT_SURFACE_HI {
        let gn = (gg[0] * gg[0] + gg[1] * gg[1] + gg[2] * gg[2]).sqrt();
        if gn == 0.0 { return ([0.0; 3], gam); }
        let n: [f64; 3] = std::array::from_fn(|k| -gg[k] / gn);
        let d = (0..3).map(|k| e[k] * n[k]).sum::<f64>();
        for k in 0..3 { e[k] -= d * n[k]; }
    }
    let m = (e[0] * e[0] + e[1] * e[1] + e[2] * e[2]).sqrt();
    let cap = SHIFT_MAX_FRACTION * dp;
    if m > cap { for v in &mut e { *v *= cap / m; } }
    (e, gam)
}

/// Viscous acceleration of i from one pair (kernels/wcsph.cu `ps_wcsph_rates`, verification).
/// `e` = unit vector from i to j, `dw` = dW/dr at r, `vj` = V_j.
#[allow(clippy::too_many_arguments)] // host oracle mirrors CUDA ps_wcsph_rates pair-kernel arguments
pub fn viscous_pair_acceleration(form: ViscosityForm, mu: f64, vj: f64, rho_i: f64, dw: f64, r: f64, u_ij: [f64; 3], e: [f64; 3]) -> [f64; 3] {
    let fv = 2.0 * mu * vj * dw / (r * rho_i);
    match form {
        ViscosityForm::Morris => std::array::from_fn(|k| fv * u_ij[k]),
        ViscosityForm::MonaghanCentral => {
            let c = 5.0 * fv * (0..3).map(|k| u_ij[k] * e[k]).sum::<f64>();
            std::array::from_fn(|k| c * e[k])
        }
    }
}

/// Wendland C2 normalisation in 3D for support 2h: alpha = 21 / (16 pi h^3).
pub fn wendland_alpha(h: f64) -> f64 { 21.0 / (16.0 * PI * h.powi(3)) }

/// W(r, h), Wendland C2, 3D, support 2h (same as the device kernel).
pub fn wendland(r: f64, h: f64) -> f64 {
    let q = r / h;
    if q >= 2.0 { return 0.0; }
    let t = 1.0 - 0.5 * q;
    wendland_alpha(h) * t.powi(4) * (2.0 * q + 1.0)
}

/// dW/dr, identical to `wendland_dw` in kernels/wcsph.cu.
pub fn wendland_dw(r: f64, h: f64) -> f64 {
    let q = r / h;
    if q >= 2.0 { return 0.0; }
    let t = 1.0 - 0.5 * q;
    wendland_alpha(h) / h * (-5.0 * q) * t.powi(3)
}

/// Kernel sum of a full cubic lattice of spacing `dp`, the particle itself included [1/m^3]: the number density that stands for rest
/// density in [`reset_density`]. About 1 / dp^3, not exactly.
pub fn lattice_number_density(dp: f64, h: f64) -> f64 {
    let m = (2.0 * h / dp).floor() as i32 + 1;
    let line = || -m..=m;
    line().flat_map(|i| line().flat_map(move |j| line().map(move |k| ((i * i + j * j + k * k) as f64).sqrt() * dp))).map(|r| wendland(r, h)).sum()
}

/// Kernel sum of one liquid particle over its value on a full lattice (host oracle of `ps_kernel_sum`, M1-068; also that of the density
/// reset, M1-064): (W(0) + sum_f W + sum_w W V_w rho0 / m) / sigma0, sigma0 = [`lattice_number_density`] at the liquid's own spacing
/// (m / rho0)^(1/3). `fluid`, `walls`: distances to the other liquid and to the wall particles.
pub fn kernel_sum_over_rest(fluid: &[f64], walls: &[f64], mass: f64, v_wall: f64, h: f64, rho0: f64) -> f64 {
    let sum = |d: &[f64]| d.iter().map(|r| wendland(*r, h)).sum::<f64>();
    (wendland(0.0, h) + sum(fluid) + sum(walls) * v_wall * rho0 / mass) / lattice_number_density((mass / rho0).cbrt(), h)
}

/// Density of one liquid particle after a reset (host oracle of `ps_density_reset`, M1-064): max(rho0, rho0 times [`kernel_sum_over_rest`]).
pub fn reset_density(fluid: &[f64], walls: &[f64], mass: f64, v_wall: f64, h: f64, rho0: f64) -> f64 {
    (rho0 * kernel_sum_over_rest(fluid, walls, mass, v_wall, h, rho0)).max(rho0)
}

/// Density of one liquid particle after a Marrone-gated two-sided reset (host oracle of `ps_density_reset_two_sided`, M1-096):
/// inside the Marrone `2h` free-surface band keeps one-sided `max(rho0, rho0 * s)`; outside it uses two-sided `rho0 * s`,
/// clamped below at `eos_density(floor, rho0, c0)` when `tensile_pressure_floor_pa` is set.
/// Production caller: host/GPU parity oracle for [`Solver::launch_density_reset`] (`tests/density_reset.rs`).
pub fn reset_density_two_sided(s: f64, in_surface_band: bool, rho0: f64, c0: f64, tensile_pressure_floor_pa: Option<f64>) -> f64 {
    let raw = rho0 * s;
    if in_surface_band {
        raw.max(rho0)
    } else {
        match tensile_pressure_floor_pa {
            Some(floor) => raw.max(eos_density(floor, rho0, c0)),
            None => raw,
        }
    }
}

/// Blend current density `rho` toward reset target `rho_target` with relaxation factor `beta` in `(0, 1]` (M1-108).
/// When `beta == 1.0`, returns `rho_target` identically for bit-identical backwards compatibility.
/// Production caller: host/GPU parity oracle for [`Solver::launch_density_reset`] (`tests/wall_map_ksum_exact.rs`).
pub fn relax_reset_density(rho: f64, rho_target: f64, beta: f64) -> f64 {
    if beta == 1.0 { rho_target } else { (1.0 - beta) * rho + beta * rho_target }
}

/// Whether the step after `steps_done` steps starts with a density reset. It depends on the step count alone, so a run continued from
/// a saved state needs nothing more.
pub fn density_reset_due(interval_steps: u32, steps_done: u64) -> bool { interval_steps > 0 && steps_done.is_multiple_of(interval_steps as u64) }

/// Linear (Tait gamma = 1) equation of state, zero background pressure.
pub fn eos_pressure(rho: f64, rho0: f64, c0: f64) -> f64 { c0 * c0 * (rho - rho0) }
pub fn eos_density(p: f64, rho0: f64, c0: f64) -> f64 { rho0 + p / (c0 * c0) }

/// No-slip ghost velocity a fluid particle with velocity `u_i` sees at a wall particle moving with
/// `v_w`: u_ghost = 2 v_w − u_i (the mean of the pair is the wall velocity). With v_w = 0 this is the
/// M1-001 stationary rule −u_i. Mirrors the wall branch of `ps_wcsph_rates` in kernels/wcsph.cu.
pub fn ghost_velocity(u_i: [f64; 3], v_w: [f64; 3]) -> [f64; 3] {
    std::array::from_fn(|d| 2.0 * v_w[d] - u_i[d])
}

/// Density rate fluid i gains from one wall pair, pair wall pressure (host oracle of `ps_wcsph_rates`): 2 rho_i V_w (u_L - u*)(-dW/dr),
/// u* = (u_L + u_R)/2 + dP/(2 rho c0). `u_w`: wall ghost velocity; `r_ij` = r_w - r_i; `dp_jump` = dP [Pa], 0 unless the wall pressure is floored.
#[allow(clippy::too_many_arguments)]
pub fn wall_pair_density_rate(rho_i: f64, u_i: [f64; 3], u_w: [f64; 3], r_ij: [f64; 3], v_wall: f64, h: f64, c0: f64, dp_jump: f64) -> f64 {
    let r = (r_ij[0] * r_ij[0] + r_ij[1] * r_ij[1] + r_ij[2] * r_ij[2]).sqrt();
    let dot = |u: [f64; 3]| (0..3).map(|k| u[k] * r_ij[k] / r).sum::<f64>();
    let (ul, ur) = (dot(u_i), dot(u_w));
    let ustar = 0.5 * (ul + ur) + 0.5 * dp_jump / (rho_i * c0);
    2.0 * rho_i * v_wall * (ul - ustar) * -wendland_dw(r, h)
}

/// Approach speed du of a wall pair in the dissipation part of p* (M1-056): (u_i - u_ghost).e, or with the wall's unit normal `n`
/// into the liquid ([`WcsphParams::wall_dissipation_normal_only`]) ((u_i - u_ghost).n)(n.e). `e`: unit vector from i to the wall particle.
pub fn wall_approach_speed(n: Option<[f64; 3]>, u_i: [f64; 3], u_ghost: [f64; 3], e: [f64; 3]) -> f64 {
    let rel: [f64; 3] = std::array::from_fn(|k| u_i[k] - u_ghost[k]);
    let dot = |a: [f64; 3], b: [f64; 3]| a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    match n { Some(n) => dot(rel, n) * dot(n, e), None => dot(rel, e) }
}

/// Acceleration of liquid i by the dissipation part of p* of one wall pair with the limiter (host oracle of `ps_wcsph_rates`):
/// beta c0 du V_w dW/dr e, beta = min(3 max(du, 0) / c0, 1). `du`: [`wall_approach_speed`]; `r_ij` = r_w - r_i; rho_w = rho_i.
pub fn wall_dissipation_acceleration(du: f64, r_ij: [f64; 3], v_wall: f64, h: f64, c0: f64) -> [f64; 3] {
    let r = (r_ij[0] * r_ij[0] + r_ij[1] * r_ij[1] + r_ij[2] * r_ij[2]).sqrt();
    let f = (3.0 * du.max(0.0) / c0).min(1.0) * c0 * du * v_wall * wendland_dw(r, h) / r;
    r_ij.map(|d| f * d)
}

/// Unit normals into the liquid and depths of the wall particles around the box [0, size] (infinite: no wall along that axis). Beside an edge
/// or corner both point to the nearest liquid, along the diagonal.
pub fn box_wall_geometry(walls: &[[f64; 3]], size: [f64; 3]) -> (Vec<[f64; 3]>, Vec<f64>) {
    walls.iter().map(|p| {
        let to: [f64; 3] = std::array::from_fn(|d| p[d].clamp(0.0, size[d]) - p[d]);
        let l = to.iter().map(|v| v * v).sum::<f64>().sqrt();
        (to.map(|v| v / l), l)
    }).unzip()
}

/// Per-wall-particle variant (Adami et al. 2012): u_ghost = 2 v_w − ũ with ũ the W-weighted mean of
/// the fluid neighbour velocities (`(W_i, u_i)` pairs); without fluid neighbours the wall velocity.
/// Mirrors `ps_wall_ghost_velocity` in kernels/wcsph.cu.
pub fn shepard_ghost_velocity(neighbours: &[(f64, [f64; 3])], v_w: [f64; 3]) -> [f64; 3] {
    let sw: f64 = neighbours.iter().map(|n| n.0).sum();
    if sw <= 0.0 { return v_w; }
    let mean: [f64; 3] = std::array::from_fn(|d| neighbours.iter().map(|n| n.0 * n.1[d]).sum::<f64>() / sw);
    ghost_velocity(mean, v_w)
}

/// Morris et al. (1997) extrapolated ghost velocity: v_w − (d_j / max(d_i, d_floor)) (u_i − v_w), with
/// d_j the wall particle's depth below the surface and d_i = (r_i − r_j)·n_j − d_j the fluid particle's
/// height above the local tangent plane (n_j: unit normal into the fluid). Mirrors wall_mode 2 of
/// `ps_wcsph_rates`. A linear velocity profile u = v_w + γ·(height) is continued exactly.
pub fn extrapolated_ghost_velocity(u_i: [f64; 3], v_w: [f64; 3], r_i: [f64; 3], r_j: [f64; 3], n_j: [f64; 3], d_j: f64, d_floor: f64) -> [f64; 3] {
    let di = (0..3).map(|k| (r_i[k] - r_j[k]) * n_j[k]).sum::<f64>() - d_j;
    let ratio = d_j / di.max(d_floor);
    std::array::from_fn(|k| v_w[k] - ratio * (u_i[k] - v_w[k]))
}

/// Shepard-interpolated fluid pressure at `point` from host copies (verification only).
pub fn sample_pressure(point: [f64; 3], pos: &[[f64; 3]], p: &[f64], rho: &[f64], mass: f64, h: f64) -> Option<f64> {
    let (mut num, mut den) = (0.0, 0.0);
    for ((x, &pj), &rj) in pos.iter().zip(p).zip(rho) {
        let r = ((x[0] - point[0]).powi(2) + (x[1] - point[1]).powi(2) + (x[2] - point[2]).powi(2)).sqrt();
        let w = wendland(r, h) * mass / rj;
        num += pj * w;
        den += w;
    }
    (den > 0.0).then(|| num / den)
}

/// Balsara (1995) shear switch `f_B = |div v| / (|div v| + |curl v| + 0.001 * c0 / h)` (`M1-127` `C1a`).
/// Returns `0` in pure incompressible shear (`div v = 0, |curl v| > 0`) and approaches `1` in
/// irrotational compression (`|div v| >> |curl v|`).
/// Mirrors `kernels/listless_slim.cu`.
pub fn balsara_switch(div_v: f64, curl_v: [f64; 3], c0: f64, h: f64) -> f64 {
    let abs_div = div_v.abs();
    let abs_curl = (curl_v[0] * curl_v[0] + curl_v[1] * curl_v[1] + curl_v[2] * curl_v[2]).sqrt();
    let eps = 0.001 * c0 / h;
    abs_div / (abs_div + abs_curl + eps)
}

/// Smooth `ksum` tensile-suction gate `g_suc = smoothstep(0.65, 0.85, ksum)` (`M1-127` `C2_ksum_splash_gate`).
/// Zero for sparse airborne droplets (`ksum <= 0.65`), `1.0` for dense submerged fluid (`ksum >= 0.85`).
/// Mirrors `wall_map_rates_multi_f32_impl` in `kernels/wall_map_fast.cu`.
pub fn ksum_splash_suction_gate(ksum: f64) -> f64 {
    let t = ((ksum - 0.65) / 0.20).clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

/// Sparse-droplet inelastic wall-Riemann pressure cap (`M1-127` `C2_ksum_splash_gate`):
/// for `ksum < 0.75` and approaching `u_in > 0`, smoothly blends `p_riem` toward stagnation
/// `p_stag = 0.5 * rho * u_in^2` via `smoothstep(0.0, 0.75, ksum)` when `p_riem > p_stag`.
/// Mirrors `wall_map_rates_multi_f32_impl` in `kernels/wall_map_fast.cu`.
pub fn ksum_splash_riemann_pressure(ksum: f64, rho: f64, u_in: f64, p_riem: f64) -> f64 {
    if ksum < 0.75 && u_in > 0.0 {
        let t_r = (ksum / 0.75).clamp(0.0, 1.0);
        let g_r = t_r * t_r * (3.0 - 2.0 * t_r);
        let p_stag = 0.5 * rho * u_in * u_in;
        if p_riem > p_stag {
            return p_stag + g_r * (p_riem - p_stag);
        }
    }
    p_riem
}

/// Reichardt smooth-wall turbulent viscosity ratio `mu_eff / mu` as a function of wall-layer
/// Reynolds number `Re_d = u_t * max(d, 0.5 * dp) * rho / mu` (`M1-127` `C3a`).
/// Strictly `1.0` for `Re_d <= 130.0` (`0 ULP` laminar preservation); for `Re_d > 130.0`, solves
/// `y+ * u+(y+) = Re_d` via 4 guarded Newton iterations, normalized continuously at `Re_d = 130.0`
/// (`y+_130 / u+_130 = 1.3368719452`) and capped at `20.0` for viscous CFL safety.
/// Mirrors `wall_map_rates_multi_f32_impl` in `kernels/wall_map_fast.cu`.
pub fn turbulent_wall_viscosity_ratio(re_d: f64) -> f64 {
    if !re_d.is_finite() || re_d <= 130.0 {
        return 1.0;
    }
    const INV_BASE_130: f64 = 0.748_014_799_5; // 1.0 / (y+_130 / u+_130)
    let mut yp = re_d.sqrt().max(re_d / (2.439_024_39 * (1.0 + 0.41 * re_d).ln() + 5.0));
    for _ in 0..4 {
        let e11 = (-yp / 11.0).exp();
        let e3 = (-yp / 3.0).exp();
        let up = (1.0 / 0.41) * (1.0 + 0.41 * yp).ln() + 7.8 * (1.0 - e11 - (yp / 11.0) * e3);
        let dup = 1.0 / (1.0 + 0.41 * yp) + 7.8 * ((1.0 / 11.0) * e11 - (1.0 / 11.0) * e3 * (1.0 - yp / 3.0));
        let f = yp * up - re_d;
        let df = (up + yp * dup).max(1.0e-6);
        yp = (yp - f / df).max(1.0);
    }
    let up = re_d / yp;
    ((yp / up) * INV_BASE_130).clamp(1.0, 20.0)
}

/// Pairwise Smagorinsky SPS-LES eddy viscosity `mu_t` (`M1-127` `C3b`):
/// strictly `0.0` for laminar pairs (`rho * dv_mag * r <= 130.0 * mu`), else
/// `min(rho * (0.12 * dp)^2 * dv_mag / r, 20.0 * mu)`.
/// Mirrors `listless_rates_nodrho_slim_impl` in `kernels/listless_slim.cu`.
pub fn smagorinsky_eddy_viscosity(rho: f64, dv_mag: f64, r: f64, dp: f64, mu: f64) -> f64 {
    let lhs = rho * dv_mag * r;
    if !lhs.is_finite() || lhs <= 130.0 * mu || r <= 0.0 {
        return 0.0;
    }
    let cs_dp = 0.12 * dp;
    (rho * cs_dp * cs_dp * dv_mag / r).min(20.0 * mu)
}
