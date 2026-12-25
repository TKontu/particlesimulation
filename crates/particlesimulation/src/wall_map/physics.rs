//! Host-side exact-wall-map physics oracles: rates, guard, pinch relief, and loads.
use crate::wcsph::{ViscosityForm, WcsphParams};

use super::dense::WallMap;
use super::integrate::{times, WallSample};
use super::MAX_CENTRAL_VISCOUS_CFL;

/// Settings the map cannot serve are refused, not ignored (caller: `wcsph::validate_run_controls`).
pub fn check_settings(prm: &WcsphParams) -> Result<(), String> {
    use crate::wcsph::{WallPressure, WallVelocity};
    if !prm.exact_wall_map {
        if prm.wall_map_guard { return Err("wcsph.wall_map_guard needs exact_wall_map: it reads the surface from the map".into()); }
        if prm.wall_map_sparse { return Err("wcsph.wall_map_sparse needs exact_wall_map: it stores the wall maps in sparse 4x4x4 bricks".into()); }
        if prm.shift_wall_tangent_exact_normal { return Err("wcsph.shift_wall_tangent_exact_normal needs exact_wall_map: it reads the exact distance gradient from the map".into()); }
        if prm.wall_map_ksum_lattice { return Err("wcsph.wall_map_ksum_lattice needs exact_wall_map: it reads the discrete-lattice wall sum from the map".into()); }
        if prm.wall_map_corner_exact_normal { return Err("wcsph.wall_map_corner_exact_normal needs exact_wall_map: it acts in the wall-map rates kernel".into()); }
        if prm.wall_map_pinch_relief { return Err("wcsph.wall_map_pinch_relief needs exact_wall_map: it acts in the wall-map kernels".into()); }
        return Ok(());
    }
    let no = |what: &str, why: &str| Err(format!("wcsph.exact_wall_map cannot be combined with {what}: {why}"));
    if prm.wall_velocity != WallVelocity::Mirror { return no("this wall_velocity", "only mirror has a map form, the others need the velocity or depth of each wall particle"); }
    if prm.wall_pressure != WallPressure::Pair { return no("this wall_pressure", "only pair has a map form, the others need a pressure per wall particle"); }
    if prm.viscosity_form == ViscosityForm::MonaghanCentral && (prm.viscous_cfl > MAX_CENTRAL_VISCOUS_CFL || prm.viscous_cfl.is_nan()) {
        return Err(format!("wcsph.exact_wall_map with viscosity_form monaghan_central needs viscous_cfl <= {MAX_CENTRAL_VISCOUS_CFL} (got {}): 0.125 blew up within 12 steps (M1-002)", prm.viscous_cfl));
    }
    Ok(())
}

/// Exact closed-form 3D Wendland C2 flat half-space wall integral `S_flat(d / reach)` (M1-118):
/// `S_flat = 0.5 * s^6 * (7 - 9*s + 3*s^2)` with `s = clamp(1 - d / reach, 0, 1)`.
/// Locally convex solids satisfy `S < S_flat`, whereas locally concave solids satisfy `S > S_flat`.
/// Production callers: host oracle & tests for `wcsph.wall_map_corner_convex_only` (mirrors `kernels/wall_map.cu`).
pub fn wendland_c2_flat_wall_s(d: f64, reach: f64) -> f64 {
    let s = (1.0 - d / reach).clamp(0.0, 1.0);
    let s2 = s * s;
    let s6 = s2 * s2 * s2;
    0.5 * s6 * (7.0 - 9.0 * s + 3.0 * s2)
}

/// Half-space gate ratio `w.s < CORNER_CONVEX_S_RATIO * S_flat(w.d / reach)` for `wall_map_corner_convex_only` (M1-118).
pub const CORNER_CONVEX_S_RATIO: f64 = 0.95;

/// Text of a run record's `wall_model` with the map (the guard has its own block, `wall_map_guard`).
pub const WALL_MODEL: &str = "exact-wall map (M1-080, weight M1-087), no wall particles: S, G, L, M, T and the distance to the wall read from one map per body (nodes half a spacing apart, linear interpolation, sharp wall, body's own frame); p_wall = p_i + rho (g - a_wall).(r_wall - r_i), a_wall taken at the particle, wall pressure floors act on its mean along G; dissipation once along -G/|G|, no-slip mirror friction, density rate 2 rho (u - v_w).G";

/// A liquid particle as the wall terms see it.
#[derive(Debug, Clone, Copy)]
pub struct Oil { pub u: [f64; 3], pub rho: f64, pub thin: bool }

/// How the wall of a body moves at one liquid particle, and what pulls on the liquid there.
#[derive(Debug, Clone, Copy, Default)]
pub struct WallMotion {
    /// Wall velocity at the particle and angular velocity of the body.
    pub v: [f64; 3], pub omega: [f64; 3],
    /// Gravity minus the wall's acceleration at the particle.
    pub pull: [f64; 3],
}

/// Host oracle of `ps_wall_map_rates`: (acceleration by pressure and dissipation, acceleration by friction, density rate) of one liquid particle by one body.
/// `w`: the sample at the particle turned into the global frame. `reach`: 2 h.
/// The wall pressure is p_w(y) = p_i + rho pull.(y - x), y in the wall. Its mean along G is p_m = p_i + rho G.(T pull)/|G|^2 (held within rho |pull| reach).
/// The floors of `wcsph_rates_impl` act on p_m, not on every wall point; a floored wall has one pressure and no weight along it.
///   pressure     -(1/rho) [(p_i + p_w + beta rho c du) G + rho T pull],  du = 2 (u - v_w).G/|G|  (dissipation once, along the normal)
///   friction     -(4 mu/rho) [L (u - v_w) - omega x G]; central viscosity form (M1-118): -(20 mu/rho) K (u - v_w), where the turning of the wall drops out
///                because e.(omega x e) = 0
///   density rate 2 rho (u - v_w).G, half with the prescribed wall velocity; - (p_m - p_w)/c M, the pressure jump where the wall pressure is floored
pub fn wall_rates(prm: &WcsphParams, rho0: f64, c0: f64, reach: f64, oil: &Oil, w: &WallSample, motion: &WallMotion) -> ([f64; 3], [f64; 3], f64) {
    let dot = |a: [f64; 3], b: [f64; 3]| a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    let (rho, g, omega) = (oil.rho, w.g, motion.omega);
    let rel: [f64; 3] = std::array::from_fn(|k| oil.u[k] - motion.v[k]);
    let p = c0 * c0 * (rho - rho0);
    let (into, size) = (dot(rel, g), dot(g, g).sqrt());
    let weight = times(&w.t, motion.pull);
    let most = dot(motion.pull, motion.pull).sqrt() * reach;
    let pm = p + if size > 0.0 { rho * (dot(g, weight) / (size * size)).clamp(-most, most) } else { 0.0 };
    let pw = if (prm.wall_pressure_non_negative || oil.thin) && pm < 0.0 { 0.0 } else { pm };
    let floor = |q: f64| { let q = prm.tensile_pressure_floor_pa.map_or(q, |f| q.max(f)); if oil.thin { q.max(0.0) } else { q } };
    let pw_eff = if prm.wall_map_pinch_relief { floor(pw) } else { pw };
    let du = if size > 0.0 { 2.0 * into / size } else { 0.0 };
    let beta = if prm.riemann_dissipation_limiter {
        (3.0 * du.max(0.0) / c0).min(1.0)
    } else {
        1.0
    };
    let (mut b, share_w) = if floor(pw) > pm { (floor(pw), 0.0) } else { (p, 1.0) };
    let mut a = floor(p);
    let dp = reach / (2.0 * prm.h_ratio);
    if prm.wall_map_pinch_relief && w.d < 0.45 * dp {
        let s_c = ((w.d - 0.15 * dp) / (0.30 * dp)).clamp(0.0, 1.0);
        if a < 0.0 { a *= s_c; }
        if b < 0.0 { b *= s_c; }
    }
    let u_in = if size > 0.0 { into / size } else { 0.0 };
    let mut dp_bar = 0.0;
    if prm.wall_map_pinch_relief && w.d < 0.35 * dp {
        let s_bar = 1.0 - w.d.max(0.0) / (0.35 * dp);
        dp_bar += 0.001 * rho0 * c0 * c0 * s_bar * s_bar + 0.35 * rho * c0 * u_in.max(0.0) * s_bar;
    }
    let ps = a + b + 2.0 * dp_bar + beta * rho * c0 * du;
    let k = 4.0 * prm.viscosity_pa_s / rho;
    let wg = [omega[1] * g[2] - omega[2] * g[1], omega[2] * g[0] - omega[0] * g[2], omega[0] * g[1] - omega[1] * g[0]];
    let friction = match prm.viscosity_form {
        ViscosityForm::Morris => std::array::from_fn(|i| -k * (w.l * rel[i] - wg[i])),
        ViscosityForm::MonaghanCentral => times(&w.k, rel).map(|v| -5.0 * k * v),
    };
    (std::array::from_fn(|i| -ps / rho * g[i] - share_w * weight[i]), friction, 2.0 * rho * into - (pm - pw_eff) / c0 * w.m)
}

/// Host reference for the opposing-wall pinch gate `w_pinch` (M1-121, mirrors `wall_map_fast.cu` / `wall_map.cu`).
/// Identically `0` for `<= 1` active body and `0` at `90 deg` corners (`phi_pinch <= 0.293 < 0.35`); ramps to `1` for opposing walls (`phi_pinch >= 0.65`).
pub fn pinch_weight(g_bodies: &[[f64; 3]]) -> f64 {
    let mut g_vec = [0.0f64; 3];
    let mut g_sum = 0.0f64;
    let mut active = 0usize;
    for g in g_bodies {
        let mag = (g[0] * g[0] + g[1] * g[1] + g[2] * g[2]).sqrt();
        if mag > 0.0 {
            for k in 0..3 { g_vec[k] += g[k]; }
            g_sum += mag;
            active += 1;
        }
    }
    if active < 2 || g_sum <= 0.0 { return 0.0; }
    let g_vec_mag = (g_vec[0] * g_vec[0] + g_vec[1] * g_vec[1] + g_vec[2] * g_vec[2]).sqrt();
    let phi = 1.0 - g_vec_mag / g_sum;
    ((phi - 0.35) / 0.30).clamp(0.0, 1.0)
}

/// Host reference for the multi-body `ksum` solid-overlap cap (M1-121, mirrors `ps_wall_map_kernel_sum`):
/// adds the dominant wall `max_b S_b` normally and caps secondary-body overlap so rigid-body overlap alone cannot push `ksum > 1.0`.
pub fn ksum_overlap_cap(ksum_fluid: f64, s_bodies: &[f64], weight: f64) -> f64 {
    let sum_s: f64 = s_bodies.iter().copied().sum();
    let max_s: f64 = s_bodies.iter().copied().fold(0.0f64, f64::max);
    let w0 = weight * max_s;
    let w_extra = weight * (sum_s - max_s).max(0.0);
    let k0 = ksum_fluid + w0;
    let room = (1.0 - k0).max(0.0);
    k0 + w_extra.min(room)
}

/// Host reference for simultaneous 2-body `wall_map_guard` wedge pushback (M1-121, mirrors `ps_wall_map_guard_pushback_f64`):
/// given two opposing normals `n0, n1` (`n0 . n1 < -0.2`) and positive penetration depths `d0, d1`, returns the minimum-norm
/// displacement `dx` capped to `<= 0.5 * dp` (or bisecting/axial escape when `1 - (n0 . n1)^2 < 0.04`).
pub fn guard_wedge_displacement(d0: f64, n0: [f64; 3], d1: f64, n1: [f64; 3], dp: f64) -> [f64; 3] {
    let c = n0[0] * n1[0] + n0[1] * n1[1] + n0[2] * n1[2];
    let det = 1.0 - c * c;
    let max_step = 0.5 * dp;
    let mut dx = if det >= 0.04 {
        let a0 = ((d0 - c * d1) / det).max(0.0);
        let a1 = ((d1 - c * d0) / det).max(0.0);
        std::array::from_fn(|k| a0 * n0[k] + a1 * n1[k])
    } else {
        let mut b = [n0[0] + n1[0], n0[1] + n1[1], n0[2] + n1[2]];
        let bmag = (b[0] * b[0] + b[1] * b[1] + b[2] * b[2]).sqrt();
        if bmag > 1e-6 {
            for x in &mut b { *x /= bmag; }
        } else {
            let az = [-n0[2] * n0[0], -n0[2] * n0[1], 1.0 - n0[2] * n0[2]];
            let amag = (az[0] * az[0] + az[1] * az[1] + az[2] * az[2]).sqrt();
            b = if amag > 1e-6 { az.map(|v| v / amag) } else { [0.0, 1.0, 0.0] };
        }
        let step = d0.max(d1).max(0.1 * max_step).min(max_step);
        let center = 0.5 * (d0 - d1);
        std::array::from_fn(|k| step * b[k] + center * n0[k])
    };
    let way = (dx[0] * dx[0] + dx[1] * dx[1] + dx[2] * dx[2]).sqrt();
    if way > max_step && way > 0.0 {
        let s = max_step / way;
        for x in &mut dx { *x *= s; }
    }
    dx
}

/// Where the guard leaves the liquid: this far in front of the surface of the map [spacings], so that rounding does not leave it behind.
pub const GUARD_MARGIN: f64 = 1e-5;

/// Host oracle of `ps_wall_map_guard` (M1-087, decision 0016 item 5), all in the rest frame of the body: liquid at `p` behind the surface of the map goes
/// back to it along the slope of the distance (up to four steps: one on a face, more in an edge). Returns the new place and the unit vector of the way out;
/// None in front of the surface, and deep in a wall (2 h) where the map shows no way. `rel`: velocity relative to the wall; only its part into the wall is lost.
pub fn guard(map: &WallMap, p: [f64; 3], rel: [f64; 3]) -> Option<([f64; 3], [f64; 3])> {
    let mut x = p;
    for _ in 0..4 {
        let (d, s) = map.distance(x);
        let size = s.iter().map(|v| v * v).sum::<f64>().sqrt();
        if d >= 0.0 || size < 1e-6 { break; }
        for k in 0..3 { x[k] += (GUARD_MARGIN - d) * map.spacing * s[k] / size; }
    }
    let way: [f64; 3] = std::array::from_fn(|k| x[k] - p[k]);
    let size = way.iter().map(|v| v * v).sum::<f64>().sqrt();
    if size == 0.0 { return None; }
    let n = way.map(|v| v / size);
    let into = (0..3).map(|k| rel[k] * n[k]).sum::<f64>().min(0.0);
    Some((x, std::array::from_fn(|k| rel[k] - into * n[k])))
}

/// Sums of the guard on one body since the start.
#[derive(Debug, Clone, Copy, Default, PartialEq, serde::Serialize)]
pub struct GuardTotals {
    /// Times a liquid particle was put back.
    pub uses: u64,
    /// Impulse on the body [N s] and its moment about the global origin [N m s], taken where the particle was put.
    pub impulse_n_s: [f64; 3],
    pub moment_origin_nm_s: [f64; 3],
    /// Kinetic energy given to the liquid (negative: lost) [J].
    pub energy_j: f64,
    /// Sum of the ways the particles were moved [m].
    pub moved_m: f64,
}

/// Force and moment about the global origin on the body from one liquid particle at `x` with mass `mass`: the opposite of [`wall_rates`], the pressure
/// taken at the particle (its line of action passes through it), the friction at the nearest point of the surface, x + d G/|G|. With the central viscosity form
/// (M1-118) the friction too consists of forces along lines through the particle, so its moment is taken there.
pub fn wall_load(x: [f64; 3], mass: f64, push: [f64; 3], friction: [f64; 3], w: &WallSample, form: ViscosityForm) -> ([f64; 3], [f64; 3]) {
    let size = w.g.iter().map(|v| v * v).sum::<f64>().sqrt();
    let y: [f64; 3] = std::array::from_fn(|k| x[k] + if size > 0.0 && form == ViscosityForm::Morris { w.d * w.g[k] / size } else { 0.0 });
    let cross = |a: [f64; 3], b: [f64; 3]| [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
    let (p, f) = (push.map(|v| -mass * v), friction.map(|v| -mass * v));
    let (a, b) = (cross(x, p), cross(y, f));
    (std::array::from_fn(|k| p[k] + f[k]), std::array::from_fn(|k| a[k] + b[k]))
}

