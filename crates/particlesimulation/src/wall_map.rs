//! Exact-wall map (M1-080, opt-in `wcsph.exact_wall_map`): walls without wall particles. For each body one grid holds what the wall contributes at a point:
//! S = integral of W over the wall, G = grad S (points into the wall), L = integral of |W'|/r, M = integral of |W'|, the distance d to the surface,
//! and the six numbers of T_kl = integral of r_k r_l |W'|/r (r from the liquid to the wall point), which carry the weight of the liquid beside the wall (M1-087).
//! For the central viscosity form (M1-118) a second table holds K_kl = integral of e_k e_l |W'|/r, e = r/|r| ([`WallMap::central`]).
//! The liquid reads the eight nodes around it (linear interpolation, nodes half a spacing apart) in the body's own frame, so a turning body needs no update.
//! Form: docs/research/wall-model-comparison.md ("exact-wall map", the idea of the static confinement of SPHinXsys, Apache-2.0; written independently). The
//! terms are our own pair formulas integrated over the wall ([`wall_rates`]); validation/runs/M1-080/premises.py checks them against fine wall particles,
//! validation/runs/M1-087/premises.py the weight. The opt-in guard ([`guard`], `wcsph.wall_map_guard`) puts liquid behind the surface back onto it.
//!
//! The wall is sharp and described by convex parts with a sign ([`Part`]): along each ray from a node the stretch inside a part is found exactly and the
//! kernel is integrated over it in closed form; only the sum over directions is numerical.
//!
//! Grids are dense, so their size is bounded ([`MAX_MAP_NODES`]); blocks around the surface only are a later step.
//! Production callers: `scene::build_solver`, `couette::run`, `dam_break::build_solver` and `Solver::new` (plain tank), all through
//! [`crate::wcsph::Solver::from_particles_with_maps`].
use crate::gear_sump::{InvoluteGear, InvoluteGearDistance};
use crate::wcsph::{wendland_alpha, ViscosityForm, WcsphParams};
use std::collections::HashMap;
use std::f64::consts::PI;

pub mod reach;
pub mod sparse;

pub const WALL_MAP_PTX: &str = include_str!(concat!(env!("OUT_DIR"), "/wall_map.ptx"));
/// Clean multi-body FP32 exact-wall map kernels (M1-115 CUDA floor sprint Lane 1, opt-in `wcsph.wall_map_fast_f32`).
pub const WALL_MAP_FAST_PTX: &str = include_str!(concat!(env!("OUT_DIR"), "/wall_map_fast.ptx"));
/// The same multi-body FP32 kernels for half-float maps (`wcsph.wall_map_fast_f32` + `wcsph.wall_map_half`).
pub const WALL_MAP_FAST_HALF_PTX: &str = include_str!(concat!(env!("OUT_DIR"), "/wall_map_fast_half.ptx"));

/// Nodes per spacing. One node per spacing misses the limits of M1-079.
pub const NODES_PER_SPACING: f64 = 2.0;
/// Numbers per node: S, G (3), L, M, d, T (xx, xy, xz, yy, yz, zz), S_lat (M1-103).
pub const FIELDS: usize = 14;
/// Largest map of one body: 4 GiB in single precision, 5.7 GiB with the table of the central viscosity form ([`CENTRAL_FIELDS`]).
pub const MAX_MAP_NODES: u64 = (4u64 << 30) / (FIELDS as u64 * 4);
/// Numbers per node of the second table, K (xx, xy, xz, yy, yz, zz; M1-118), which a map has only for the central viscosity form. 24 bytes beside 56, so the bound
/// of [`MAX_MAP_NODES`] means at most 1.7 GiB more per body.
pub const CENTRAL_FIELDS: usize = 6;
/// Largest `viscous_cfl` with the central viscosity form at the wall map: 0.125 blew up within 12 steps (validation/runs/M1-002/NOTES.md).
/// Production caller: [`check_settings`].
pub const MAX_CENTRAL_VISCOUS_CFL: f64 = 0.05;
const DIRECTIONS: (usize, usize) = (96, 96);

/// The solid of one wall body at rest. Infinite bounds mean that it does not change along that axis.
#[derive(Debug, Clone, PartialEq)]
pub enum WallShape {
    /// Everything outside the box [lo, hi]: housing, tank, slab.
    Outside { lo: [f64; 3], hi: [f64; 3] },
    /// Box, optionally without the part `hole` (which must lie in it).
    Box { lo: [f64; 3], hi: [f64; 3], hole: Option<([f64; 3], [f64; 3])> },
    /// Cylinder along z.
    Cylinder { centre: [f64; 3], radius: f64, half_length: f64 },
    /// Everything outside an endless cylinder along z (the concave outer wall of a ring).
    OutsideCylinder { centre: [f64; 3], radius: f64 },
    /// Extruded involute spur gear along z (DIN 3960 / ISO 21771, M1-114).
    InvoluteGear(InvoluteGear),
}

/// A convex piece of a solid, counted `sign` times: an axis-aligned box cut with a cylinder about z (centre x, y and radius).
struct Part { sign: f64, lo: [f64; 3], hi: [f64; 3], round: Option<([f64; 2], f64)> }

const INF3: [f64; 3] = [f64::INFINITY; 3];
const NINF3: [f64; 3] = [f64::NEG_INFINITY; 3];

/// Signed distance to a box, negative inside.
fn box_distance(p: [f64; 3], lo: &[f64; 3], hi: &[f64; 3]) -> f64 {
    let q: [f64; 3] = std::array::from_fn(|k| (lo[k] - p[k]).max(p[k] - hi[k]));
    q.iter().map(|v| v.max(0.0).powi(2)).sum::<f64>().sqrt() + q.iter().fold(f64::NEG_INFINITY, |a, v| a.max(*v)).min(0.0)
}

impl WallShape {
    fn parts(&self) -> Vec<Part> {
        let part = |sign, lo, hi, round| Part { sign, lo, hi, round };
        match *self {
            WallShape::Outside { lo, hi } => vec![part(1.0, NINF3, INF3, None), part(-1.0, lo, hi, None)],
            WallShape::Box { lo, hi, hole } => std::iter::once(part(1.0, lo, hi, None)).chain(hole.map(|(a, b)| part(-1.0, a, b, None))).collect(),
            WallShape::Cylinder { centre: c, radius, half_length: l } =>
                vec![part(1.0, [f64::NEG_INFINITY, f64::NEG_INFINITY, c[2] - l], [f64::INFINITY, f64::INFINITY, c[2] + l], Some(([c[0], c[1]], radius)))],
            WallShape::OutsideCylinder { centre: c, radius } => vec![part(1.0, NINF3, INF3, None), part(-1.0, NINF3, INF3, Some(([c[0], c[1]], radius)))],
            WallShape::InvoluteGear(_) => Vec::new(),
        }
    }

    /// Distance to the surface, negative inside the solid.
    pub fn signed_distance(&self, p: [f64; 3]) -> f64 {
        match self {
            WallShape::Outside { lo, hi } => -box_distance(p, lo, hi),
            WallShape::Box { lo, hi, hole: None } => box_distance(p, lo, hi),
            WallShape::Box { lo, hi, hole: Some((a, b)) } => {
                let (outer, inner) = (box_distance(p, lo, hi), box_distance(p, a, b));
                // Strictly inside: in the mouth of the hole both are 0, and there is no wall there.
                if outer < 0.0 && inner > 0.0 { return outer.max(-inner); }
                // Outside: the nearest of the boxes that make up what the hole leaves.
                let (mut l, mut h, mut near) = (*lo, *hi, f64::INFINITY);
                for k in 0..3 {
                    for (from, to) in [(l[k], a[k]), (b[k], h[k])] {
                        if to > from { let (mut s, mut t) = (l, h); (s[k], t[k]) = (from, to); near = near.min(box_distance(p, &s, &t)); }
                    }
                    (l[k], h[k]) = (a[k], b[k]);
                }
                near
            }
            WallShape::Cylinder { centre: c, radius, half_length } => {
                let q = [(p[0] - c[0]).hypot(p[1] - c[1]) - radius, (p[2] - c[2]).abs() - half_length];
                q[0].max(0.0).hypot(q[1].max(0.0)) + q[0].max(q[1]).min(0.0)
            }
            WallShape::OutsideCylinder { centre: c, radius } => radius - (p[0] - c[0]).hypot(p[1] - c[1]),
            WallShape::InvoluteGear(g) => involute_signed_distance(&InvoluteGearDistance::new(g, f64::INFINITY), p),
        }
    }

    fn is_inside(&self, p: [f64; 3]) -> bool {
        match self {
            WallShape::InvoluteGear(g) => g.contains(p),
            _ => self.signed_distance(p) < 0.0,
        }
    }

    fn validate(&self) -> Result<(), String> {
        if let WallShape::InvoluteGear(g) = self { return g.validate(); }
        let ok = match self {
            WallShape::Outside { lo, hi } | WallShape::Box { lo, hi, hole: None } => (0..3).all(|k| lo[k] < hi[k]),
            WallShape::Box { lo, hi, hole: Some((a, b)) } => (0..3).all(|k| lo[k] <= a[k] && a[k] < b[k] && b[k] <= hi[k]),
            WallShape::Cylinder { centre, radius, half_length } => centre.iter().all(|v| v.is_finite()) && *radius > 0.0 && *half_length > 0.0,
            WallShape::OutsideCylinder { centre, radius } => centre.iter().all(|v| v.is_finite()) && *radius > 0.0 && radius.is_finite(),
            WallShape::InvoluteGear(_) => unreachable!(),
        };
        if ok { Ok(()) } else { Err(format!("exact wall map: bad shape {self:?}")) }
    }

    /// Coordinates along axis `k` where the solid begins or ends (box faces, ends of a cylinder; not the round surface).
    fn breaks(&self, k: usize) -> Vec<f64> {
        if let WallShape::InvoluteGear(g) = self {
            let c = g.centre_m;
            return if k == 2 {
                let hl = 0.5 * g.face_width_m;
                vec![c[2] - hl, c[2] + hl]
            } else {
                let r = g.tip_radius_m();
                vec![c[k] - r, c[k] + r]
            };
        }
        let mut v: Vec<f64> = self.parts().iter().flat_map(|p| [p.lo[k], p.hi[k]]).filter(|v| v.is_finite()).collect();
        v.sort_by(f64::total_cmp);
        v
    }

    fn round(&self) -> Option<([f64; 3], f64)> {
        match *self { WallShape::Cylinder { centre, radius, .. } | WallShape::OutsideCylinder { centre, radius } => Some((centre, radius)), _ => None }
    }

    /// Compact cylindrical shape parameters for direct GPU `S_lat` evaluation (M1-108):
    /// `(shape_kind, cx, cy, cz, radius, half_length)` with `0 = Box/Outside`, `1 = Cylinder`,
    /// `2 = OutsideCylinder`, and `half_length = -1.0` when infinite or unused.
    /// Production callers: [`wall_lattice_sum`], [`crate::wcsph::Solver::launch_map_sums`].
    pub fn cylindrical_params(&self) -> (i32, f64, f64, f64, f64, f64) {
        match *self {
            WallShape::Cylinder { centre, radius, half_length } => {
                let hl = if half_length.is_finite() { half_length } else { -1.0 };
                (1, centre[0], centre[1], centre[2], radius, hl)
            }
            WallShape::OutsideCylinder { centre, radius } => (2, centre[0], centre[1], centre[2], radius, -1.0),
            WallShape::Outside { .. } | WallShape::Box { .. } | WallShape::InvoluteGear(_) => (0, 0.0, 0.0, 0.0, 0.0, -1.0),
        }
    }
}

fn involute_signed_distance(dist: &InvoluteGearDistance<'_>, p: [f64; 3]) -> f64 {
    let d = dist.distance(p);
    if dist.gear.contains(p) { -d } else { d }
}

/// What the wall contributes at one point, in SI units.
#[derive(Debug, Clone, Copy, Default, PartialEq)]
pub struct WallSample { pub s: f64, pub g: [f64; 3], pub l: f64, pub m: f64, pub d: f64,
    /// T of the module text: xx, xy, xz, yy, yz, zz. The unit tensor where the wall is all around.
    pub t: [f64; 6],
    /// Discrete-lattice-consistent wall kernel sum `dp^3 * sum_{q in wall} W(|q - p|, h)` (M1-103); 0 for continuous-only [`exact_sample`].
    pub s_lat: f64,
    /// K = integral of |W'|/r e e over the wall, e from the liquid to the wall point (M1-118): xx, xy, xz, yy, yz, zz, trace L. For the friction of the central
    /// viscosity form; 0 when read from a map without that table.
    pub k: [f64; 6] }

/// T b for the six numbers of [`WallSample::t`].
pub fn times(t: &[f64; 6], b: [f64; 3]) -> [f64; 3] {
    [t[0] * b[0] + t[1] * b[1] + t[2] * b[2], t[1] * b[0] + t[3] * b[1] + t[4] * b[2], t[2] * b[0] + t[4] * b[1] + t[5] * b[2]]
}

/// Directions (unit vectors) and weights: Gauss points in the cosine to x, even steps around it.
fn directions((nc, nf): (usize, usize)) -> Vec<([f64; 3], f64)> {
    // 8-point Gauss-Legendre rule on panels of [-1, 1].
    const X: [f64; 4] = [0.1834346424956498, 0.5255324099163290, 0.7966664774136267, 0.9602898564975363];
    const W: [f64; 4] = [0.3626837833783620, 0.3137066458778873, 0.2223810344533745, 0.1012285362903763];
    let panels = nc / 8;
    let mut v = Vec::with_capacity(nc * nf);
    for p in 0..panels {
        let (half, mid) = (1.0 / panels as f64, -1.0 + (2 * p + 1) as f64 / panels as f64);
        for (x, w) in X.iter().zip(W).flat_map(|(x, w)| [(-x, w), (*x, w)]) {
            let c: f64 = mid + half * x;
            let s = (1.0 - c * c).sqrt();
            for k in 0..nf {
                let f = (k as f64 + 0.5) * 2.0 * PI / nf as f64;
                v.push(([c, s * f.cos(), s * f.sin()], half * w * 2.0 * PI / nf as f64));
            }
        }
    }
    v
}

/// Integrals from 0 to q of the kernel (Wendland C2, alpha = 1, h = 1): W q^2, -W' q^2, -W' q, -W' q^3.
fn radial(q: f64) -> [f64; 4] {
    let q = q.min(2.0);
    let (q2, q3) = (q * q, q * q * q);
    // W = (1 - q/2)^4 (2 q + 1) = 1 - 5/2 q^2 + 5/2 q^3 - 15/16 q^4 + 1/8 q^5;  -W' = 5 q (1 - q/2)^3 = 5 q - 15/2 q^2 + 15/4 q^3 - 5/8 q^4
    [q3 * (1.0 / 3.0 + q2 * (-0.5 + q * (5.0 / 12.0 + q * (-15.0 / 112.0 + q / 64.0)))),
     q2 * q2 * (1.25 + q * (-1.5 + q * (0.625 - q * 5.0 / 56.0))),
     q3 * (5.0 / 3.0 + q * (-1.875 + q * (0.75 - q * 5.0 / 48.0))),
     q2 * q3 * (1.0 + q * (-1.25 + q * (15.0 / 28.0 - q * 5.0 / 64.0)))]
}

/// Places of the six numbers of a symmetric tensor.
const SIX: [(usize, usize); 6] = [(0, 0), (0, 1), (0, 2), (1, 1), (1, 2), (2, 2)];

/// The wall's integrals at `p` by rays, lengths in metres (`h`: smoothing length). `rays`: [`directions`]. `central`: also K.
fn integrate(parts: &[Part], p: [f64; 3], h: f64, rays: &[([f64; 3], f64)], central: bool) -> WallSample {
    let reach = 2.0 * h;
    let mut sum = [0.0f64; 12];
    let mut sum_k = [0.0f64; 6];
    for (e, w) in rays {
        for part in parts {
            let (mut a, mut b) = (0.0f64, reach);
            for k in 0..3 {
                if part.lo[k] == f64::NEG_INFINITY && part.hi[k] == f64::INFINITY { continue; }
                if e[k].abs() < 1e-14 { if p[k] < part.lo[k] || p[k] > part.hi[k] { b = -1.0; } continue; }
                let (s, t) = ((part.lo[k] - p[k]) / e[k], (part.hi[k] - p[k]) / e[k]);
                a = a.max(s.min(t)); b = b.min(s.max(t));
            }
            if let Some((c, r)) = part.round {
                let (x, y) = (p[0] - c[0], p[1] - c[1]);
                let (aa, bb, cc) = (e[0] * e[0] + e[1] * e[1], e[0] * x + e[1] * y, x * x + y * y - r * r);
                if aa < 1e-28 { if cc > 0.0 { b = -1.0; } }
                else {
                    let disc = bb * bb - aa * cc;
                    if disc <= 0.0 { b = -1.0; } else { a = a.max((-bb - disc.sqrt()) / aa); b = b.min((-bb + disc.sqrt()) / aa); }
                }
            }
            if b <= a { continue; }
            let (u, v) = (radial(a / h), radial(b / h));
            let f = part.sign * w;
            sum[0] += f * (v[0] - u[0]);
            let g = f * (v[1] - u[1]);
            for k in 0..3 { sum[1 + k] += g * e[k]; }
            sum[4] += f * (v[2] - u[2]);
            sum[5] += g;
            let t = f * (v[3] - u[3]);
            for (n, (k, l)) in [(0, 0), (0, 1), (0, 2), (1, 1), (1, 2), (2, 2)].into_iter().enumerate() { sum[6 + n] += t * e[k] * e[l]; }
            if central { for (s, (k, l)) in sum_k.iter_mut().zip(SIX) { *s += f * (v[2] - u[2]) * e[k] * e[l]; } }
        }
    }
    let a = wendland_alpha(h);
    let (cs, cg, cl) = (a * h.powi(3), a * h * h, a * h);
    WallSample { s: cs * sum[0], g: [cg * sum[1], cg * sum[2], cg * sum[3]], l: cl * sum[4], m: cg * sum[5], d: 0.0, t: std::array::from_fn(|n| cs * sum[6 + n]), s_lat: 0.0, k: sum_k.map(|v| cl * v) }
}

/// Ray integration over an extruded involute gear profile at `p`, using its prebuilt boundary polygon.
fn integrate_gear(dist: &InvoluteGearDistance<'_>, p: [f64; 3], h: f64, rays: &[([f64; 3], f64)], central: bool) -> WallSample {
    let g = dist.gear;
    let c = g.centre_m;
    let reach = 2.0 * h;
    let hl = 0.5 * g.face_width_m;
    let (z_lo, z_hi) = (c[2] - hl, c[2] + hl);
    let (x0, y0) = (p[0] - c[0], p[1] - c[1]);
    let (rf, ra) = (g.root_radius_m(), g.tip_radius_m());
    let (rf2, ra2) = (rf * rf, ra * ra);
    let inside2 = g.contains_2d(x0, y0);

    let poly = &dist.poly;
    let n_poly = poly.len();
    let reach2 = reach * reach;
    let mut local_edges: Vec<[f64; 4]> = Vec::new();
    let r_p = x0.hypot(y0);
    if r_p < ra + reach && !(inside2 && r_p + reach <= rf) {
        for i in 0..n_poly {
            let a = poly[i];
            let b = poly[(i + 1) % n_poly];
            let (ax, ay) = (a[0] - x0, a[1] - y0);
            let (bx, by) = (b[0] - x0, b[1] - y0);
            let (dx, dy) = (bx - ax, by - ay);
            let len2 = dx * dx + dy * dy;
            let u = if len2 > 0.0 { (-(ax * dx + ay * dy) / len2).clamp(0.0, 1.0) } else { 0.0 };
            let (cx, cy) = (ax + u * dx, ay + u * dy);
            if cx * cx + cy * cy <= reach2 {
                local_edges.push([ax, ay, bx, by]);
            }
        }
    }

    if local_edges.is_empty() && !inside2 {
        return WallSample::default();
    }

    let mut sum = [0.0f64; 12];
    let mut sum_k = [0.0f64; 6];
    let mut ts: Vec<f64> = Vec::with_capacity(16);
    let mut accum = |sum: &mut [f64; 12], a: f64, b: f64, e: &[f64; 3], w: f64| {
        if b <= a { return; }
        let (u, v) = (radial(a / h), radial(b / h));
        sum[0] += w * (v[0] - u[0]);
        let g_val = w * (v[1] - u[1]);
        for k in 0..3 { sum[1 + k] += g_val * e[k]; }
        sum[4] += w * (v[2] - u[2]);
        sum[5] += g_val;
        let t_val = w * (v[3] - u[3]);
        for (n, (k, l)) in [(0, 0), (0, 1), (0, 2), (1, 1), (1, 2), (2, 2)].into_iter().enumerate() {
            sum[6 + n] += t_val * e[k] * e[l];
        }
        if central { for (s, (k, l)) in sum_k.iter_mut().zip(SIX) { *s += w * (v[2] - u[2]) * e[k] * e[l]; } }
    };

    for (e, w) in rays {
        let (mut a, mut b) = (0.0f64, reach);
        if e[2].abs() < 1e-14 {
            if p[2] < z_lo || p[2] > z_hi { continue; }
        } else {
            let (s, t) = ((z_lo - p[2]) / e[2], (z_hi - p[2]) / e[2]);
            a = a.max(s.min(t));
            b = b.min(s.max(t));
            if b <= a { continue; }
        }

        if local_edges.is_empty() {
            accum(&mut sum, a, b, e, *w);
            continue;
        }

        let (ex, ey) = (e[0], e[1]);
        let aa = ex * ex + ey * ey;
        let bb = ex * x0 + ey * y0;
        let cc_a = x0 * x0 + y0 * y0 - ra2;
        if aa < 1e-28 {
            if inside2 { accum(&mut sum, a, b, e, *w); }
            continue;
        }
        let disc = bb * bb - aa * cc_a;
        if disc <= 0.0 { continue; }
        let sq = disc.sqrt();
        a = a.max((-bb - sq) / aa);
        b = b.min((-bb + sq) / aa);
        if b <= a { continue; }

        let (x_a, y_a) = (x0 + a * ex, y0 + a * ey);
        let (x_b, y_b) = (x0 + b * ex, y0 + b * ey);
        if x_a * x_a + y_a * y_a <= rf2 && x_b * x_b + y_b * y_b <= rf2 {
            accum(&mut sum, a, b, e, *w);
            continue;
        }

        ts.clear();
        let inv_aa = 1.0 / aa;
        for &[ax, ay, bx, by] in &local_edges {
            let sa = ay * ex - ax * ey;
            let sb = by * ex - bx * ey;
            if (sa > 0.0) != (sb > 0.0) {
                let u = sa / (sa - sb);
                let px = ax + u * (bx - ax);
                let py = ay + u * (by - ay);
                let t = (px * ex + py * ey) * inv_aa;
                if t > a && t < b {
                    ts.push(t);
                }
            }
        }
        if ts.len() > 1 {
            ts.sort_by(f64::total_cmp);
        }
        let mut prev = a;
        for &t in &ts {
            if t - prev > 1e-12 {
                let tm = 0.5 * (prev + t);
                if g.contains_2d(x0 + tm * ex, y0 + tm * ey) {
                    accum(&mut sum, prev, t, e, *w);
                }
            }
            prev = t;
        }
        if b - prev > 1e-12 {
            let tm = 0.5 * (prev + b);
            if g.contains_2d(x0 + tm * ex, y0 + tm * ey) {
                accum(&mut sum, prev, b, e, *w);
            }
        }
    }

    let alpha = wendland_alpha(h);
    let (cs, cg, cl) = (alpha * h.powi(3), alpha * h * h, alpha * h);
    WallSample {
        s: cs * sum[0],
        g: [cg * sum[1], cg * sum[2], cg * sum[3]],
        l: cl * sum[4],
        m: cg * sum[5],
        d: 0.0,
        t: std::array::from_fn(|n| cs * sum[6 + n]),
        s_lat: 0.0,
        k: sum_k.map(|v| cl * v),
    }
}

/// Fixed half-integer lattice anchor in the body's rest frame (M1-107, shared by host [`wall_lattice_sum`] and GPU `ps_wall_map_sums`).
/// Production callers: [`wall_lattice_sum`], [`WallMap::build`].
pub fn wall_lattice_anchor(shape: &WallShape) -> [f64; 3] {
    match *shape {
        WallShape::Outside { lo, hi } | WallShape::Box { lo, hi, .. } => {
            std::array::from_fn(|k| if lo[k].is_finite() { lo[k] } else if hi[k].is_finite() { hi[k] } else { 0.0 })
        }
        WallShape::Cylinder { centre, half_length, .. } => {
            [centre[0], centre[1], if half_length.is_finite() { centre[2] - half_length } else { 0.0 }]
        }
        WallShape::OutsideCylinder { centre, .. } => [centre[0], centre[1], 0.0],
        WallShape::InvoluteGear(g) => [g.centre_m[0], g.centre_m[1], g.centre_m[2] - 0.5 * g.face_width_m],
    }
}

/// Wall-fixed discrete-lattice kernel sum at `p` in the body's rest frame (M1-106/M1-108, behind opt-in `wcsph.wall_map_ksum_lattice`):
/// - For `Box`/`Outside`: `dp^3 * sum_{sd(q) < 0, |p - q| < 2h} W(|p - q|, h)` over the fixed 3D Cartesian half-integer lattice
///   `q = anchor + (ix + 0.5, iy + 0.5, iz + 0.5) * dp` anchored to `lo` (`0.0 Pa` on flat walls, 2-wall edges, and 3-wall corners).
/// - For `Cylinder`/`OutsideCylinder` (M1-108): evaluated in the particle's local cylindrical frame rotated to `theta = 0`,
///   `p' = (r_p, 0, z_p)`, with radial lattice `qx = R + (ix + 0.5) * dp`, tangential lattice `qy = iy * dp`, and axial lattice
///   `qz = anc_z + (iz + 0.5) * dp`, giving `0.0 Pa` azimuthal staircase error across all `theta` and exact curvature/rim solid angle.
/// Production caller: [`WallMap::build`].
pub fn wall_lattice_sum(shape: &WallShape, p: [f64; 3], spacing: f64, h: f64) -> f64 {
    wall_lattice_sum_with_distance(shape, p, shape.signed_distance(p), spacing, h)
}

fn wall_lattice_sum_with_distance(shape: &WallShape, p: [f64; 3], d: f64, spacing: f64, h: f64) -> f64 {
    let reach = 2.0 * h;
    let dp3 = spacing.powi(3);
    if d >= reach { return 0.0; }
    if d <= -(reach + spacing) { return dp3 * crate::wcsph::lattice_number_density(spacing, h); }
    let anchor = wall_lattice_anchor(shape);
    let reach2 = reach * reach;
    let (shape_kind, cx, cy, cz, radius, hl) = shape.cylindrical_params();
    if shape_kind != 0 {
        let r_p = (p[0] - cx).hypot(p[1] - cy);
        let z_p = p[2];
        let anc_z = anchor[2];
        let x0 = ((r_p - radius - reach) / spacing - 0.5).floor() as i64;
        let x1 = ((r_p - radius + reach) / spacing - 0.5).ceil() as i64;
        let my = (reach / spacing).ceil() as i64;
        let z0 = ((z_p - anc_z - reach) / spacing - 0.5).floor() as i64;
        let z1 = ((z_p - anc_z + reach) / spacing - 0.5).ceil() as i64;
        let r_cyl2 = radius * radius;
        let mut sum = 0.0f64;
        for ix in x0..=x1 {
            let qx = radius + (ix as f64 + 0.5) * spacing;
            let dx = r_p - qx;
            let dx2 = dx * dx;
            if dx2 >= reach2 { continue; }
            let qx2 = qx * qx;
            for iy in -my..=my {
                let qy = iy as f64 * spacing;
                let dxy2 = dx2 + qy * qy;
                if dxy2 >= reach2 { continue; }
                let rq2 = qx2 + qy * qy;
                if if shape_kind == 1 { !(rq2 < r_cyl2) } else { !(rq2 > r_cyl2) } { continue; }
                for iz in z0..=z1 {
                    let qz = anc_z + (iz as f64 + 0.5) * spacing;
                    if shape_kind == 1 && hl >= 0.0 && !((qz - cz).abs() < hl) { continue; }
                    let dz = z_p - qz;
                    let r2 = dxy2 + dz * dz;
                    if r2 >= reach2 { continue; }
                    sum += crate::wcsph::wendland(r2.sqrt(), h);
                }
            }
        }
        return dp3 * sum;
    }
    let bounds = |k: usize| -> (i64, i64) {
        let lo = ((p[k] - anchor[k] - reach) / spacing - 0.5).floor() as i64;
        let hi = ((p[k] - anchor[k] + reach) / spacing - 0.5).ceil() as i64;
        (lo, hi)
    };
    let ((x0, x1), (y0, y1), (z0, z1)) = (bounds(0), bounds(1), bounds(2));
    let mut sum = 0.0f64;
    for ix in x0..=x1 {
        let qx = anchor[0] + (ix as f64 + 0.5) * spacing;
        let dx = p[0] - qx;
        let dx2 = dx * dx;
        if dx2 >= reach2 { continue; }
        for iy in y0..=y1 {
            let qy = anchor[1] + (iy as f64 + 0.5) * spacing;
            let dy = p[1] - qy;
            let dxy2 = dx2 + dy * dy;
            if dxy2 >= reach2 { continue; }
            for iz in z0..=z1 {
                let qz = anchor[2] + (iz as f64 + 0.5) * spacing;
                let dz = p[2] - qz;
                let r2 = dxy2 + dz * dz;
                if r2 >= reach2 { continue; }
                if shape.is_inside([qx, qy, qz]) {
                    sum += crate::wcsph::wendland(r2.sqrt(), h);
                }
            }
        }
    }
    dp3 * sum
}

/// The wall's integrals at `p` without a map (verification and node values); d is held within the support.
pub fn exact_sample(shape: &WallShape, p: [f64; 3], h: f64) -> WallSample {
    let rays = directions(DIRECTIONS);
    if let WallShape::InvoluteGear(g) = shape {
        let dist = InvoluteGearDistance::new(g, 2.0 * h);
        let d = involute_signed_distance(&dist, p).clamp(-2.0 * h, 2.0 * h);
        return WallSample { d, ..integrate_gear(&dist, p, h, &rays, true) };
    }
    WallSample { d: shape.signed_distance(p).clamp(-2.0 * h, 2.0 * h), ..integrate(&shape.parts(), p, h, &rays, true) }
}

/// The map of one body in its rest frame. Values are stored without units (lengths in spacings).
#[derive(Debug, Clone)]
pub struct WallMap {
    /// Wall group: 0 = stationary, k >= 1 = moves with body k - 1.
    pub group: u32,
    /// Starting angle [rad] about +z applied on top of the canonical unrotated rest frame (`angle = 0`).
    pub start_angle_rad: f64,
    pub shape: WallShape,
    pub spacing: f64,
    /// Position of node 0; nodes lie `step` apart. One node along an axis: the wall does not change along it.
    pub origin: [f64; 3],
    /// Fixed half-integer lattice anchor in the body's rest frame (M1-107, for direct GPU `S_lat` evaluation).
    pub anchor: [f64; 3],
    pub step: f64,
    pub dims: [u32; 3],
    /// [`FIELDS`] numbers per node, x fastest.
    pub data: Vec<f32>,
    /// [`CENTRAL_FIELDS`] numbers per node in the same order; empty unless built for the central viscosity form (M1-118).
    pub central: Vec<f32>,
    /// Block-sparse 4x4x4 tiled storage (M1-116 Phase 1, opt-in `wcsph.wall_map_sparse`). `None` for dense maps.
    pub sparse: Option<sparse::SparseWallData>,
    /// Retained sparse metadata after host buffers are dropped upon GPU upload (`None` for dense maps).
    pub sparse_meta: Option<sparse::SparseMapMeta>,
}

/// Origin, nodes per axis and node distance of the map of `shape`; an error above [`MAX_MAP_NODES`].
pub fn map_size(shape: &WallShape, spacing: f64, h: f64) -> Result<([f64; 3], [u32; 3], f64), String> {
    shape.validate()?;
    let step = spacing / NODES_PER_SPACING;
    let pad = (2.0 * h / step).ceil() + 1.0;
    let (mut origin, mut dims) = ([0.0; 3], [1u32; 3]);
    for k in 0..3 {
        let b = match shape.round() { Some((c, r)) if k < 2 => vec![c[k] - r, c[k] + r], _ => shape.breaks(k) };
        let (Some(lo), Some(hi)) = (b.first(), b.last()) else { continue };
        // Nodes on the lower face, or on the axis of a round wall or gear.
        let anchor = match shape {
            WallShape::Cylinder { centre, .. } | WallShape::OutsideCylinder { centre, .. } => centre[k],
            WallShape::InvoluteGear(g) => g.centre_m[k],
            _ => *lo,
        };
        let below = ((anchor - lo) / step - 1e-9).ceil() + pad;
        let n = below + ((hi - anchor) / step - 1e-9).ceil() + pad + 1.0;
        if !(n < u32::MAX as f64) { return Err("exact wall map: the body is too large for its spacing".into()); }
        (origin[k], dims[k]) = (anchor - below * step, n as u32);
    }
    let nodes: u128 = dims.iter().map(|d| *d as u128).product();
    if nodes > MAX_MAP_NODES as u128 {
        let gb = |nodes: f64, fields: usize| nodes * fields as f64 * 4e-9;
        return Err(format!("wcsph.exact_wall_map: one body needs a map of {} x {} x {} = {nodes} nodes, {:.1} GB ({:.1} GB with viscosity_form monaghan_central); the bound is {MAX_MAP_NODES} nodes, {:.1} GB ({:.1} GB) (dense map; a sparse one is a later step). Use a larger spacing or wall particles",
            dims[0], dims[1], dims[2], gb(nodes as f64, FIELDS), gb(nodes as f64, FIELDS + CENTRAL_FIELDS), gb(MAX_MAP_NODES as f64, FIELDS), gb(MAX_MAP_NODES as f64, FIELDS + CENTRAL_FIELDS)));
    }
    Ok((origin, dims, step))
}

impl WallMap {
    /// Compute the map. Nodes that see the same wall up to a shift along it or a turn about the axis share one integration.
    pub fn build(group: u32, shape: WallShape, spacing: f64, h: f64) -> Result<Self, String> { Self::build_for(group, shape, spacing, h, ViscosityForm::Morris) }

    /// [`WallMap::build`] for a viscosity form: the central one also needs the table of K. Production caller: [`build_maps_for`].
    pub fn build_for(group: u32, shape: WallShape, spacing: f64, h: f64, form: ViscosityForm) -> Result<Self, String> {
        let (origin, dims, step) = map_size(&shape, spacing, h)?;
        let (reach, round, central) = (2.0 * h, shape.round(), form == ViscosityForm::MonaghanCentral);
        let gear_sym = match &shape {
            WallShape::InvoluteGear(g) => Some((g.centre_m, g.root_radius_m(), g.tip_radius_m(), 2.0 * PI / g.teeth as f64)),
            _ => None,
        };
        let breaks: [Vec<f64>; 3] = std::array::from_fn(|k| shape.breaks(k));
        // Out of reach of every face along an axis the place does not matter up to its lattice phase (mod spacing).
        let snap = |x: f64, b: &[f64]| {
            if b.iter().any(|v| (x - v).abs() < reach) { return x; }
            match (b.iter().rev().find(|v| **v < x), b.first()) {
                (Some(v), _) => {
                    let rem = (x - (*v + reach)).rem_euclid(spacing);
                    *v + reach + rem
                }
                (None, Some(v)) => {
                    let rem = ((*v - reach) - x).rem_euclid(spacing);
                    *v - reach - rem
                }
                _ => 0.0,
            }
        };
        let is_rotational = round.is_some() || gear_sym.is_some();
        let coords: [Vec<f64>; 3] = std::array::from_fn(|k| (0..dims[k]).map(|i| if dims[k] == 1 { 0.0 } else {
            let x = origin[k] + i as f64 * step;
            if is_rotational && k < 2 { x } else { snap(x, &breaks[k]) }
        }).collect());
        let unit = spacing * 1e-8;
        let mut index: HashMap<[i64; 3], u32> = HashMap::new();
        let mut points: Vec<[f64; 3]> = Vec::new();
        let total = dims.iter().map(|d| *d as usize).product::<usize>();
        let mut which: Vec<(u32, [f32; 2], bool)> = Vec::with_capacity(total); // place in `points`, direction of its x axis (round walls / gear), y-reflection (gear)
        for &z in &coords[2] { for &y in &coords[1] { for &x in &coords[0] {
            let (q, turn, flip_y) = match (round, gear_sym) {
                (Some((c, rad)), _) => {
                    let (a, b) = (x - c[0], y - c[1]);
                    let r = a.hypot(b);
                    let t = if r > 0.0 { [(a / r) as f32, (b / r) as f32] } else { [1.0, 0.0] };
                    let far = if (r - rad).abs() < reach { r } else { (rad + reach * (r - rad).signum()).max(0.0) };
                    let z = if breaks[2].is_empty() { z } else { c[2] + (z - c[2]).abs() };
                    ([c[0] + far, c[1], z], t, false)
                }
                (None, Some((c, rf, ra, pitch))) => {
                    let (dx, dy) = (x - c[0], y - c[1]);
                    let r = dx.hypot(dy);
                    let zf = c[2] + (z - c[2]).abs();
                    if r >= ra + reach {
                        ([c[0] + ra + reach + spacing, c[1], c[2]], [1.0, 0.0], false)
                    } else if r <= rf - reach - spacing {
                        ([c[0], c[1], zf], [1.0, 0.0], false)
                    } else {
                        let th = dy.atan2(dx);
                        let k = (th / pitch).round();
                        let angle = k * pitch;
                        let (s, co) = angle.sin_cos();
                        let qx = co * dx + s * dy;
                        let qy = -s * dx + co * dy;
                        let flip_y = qy < 0.0;
                        ([c[0] + qx, c[1] + qy.abs(), zf], [co as f32, s as f32], flip_y)
                    }
                }
                (None, None) => ([x, y, z], [1.0, 0.0], false),
            };
            let key = q.map(|v| (v / unit).round() as i64);
            let n = points.len() as u32;
            let i = *index.entry(key).or_insert_with(|| { points.push(q); n });
            which.push((i, turn, flip_y));
        } } }
        let (parts, rays) = (shape.parts(), directions(DIRECTIONS));
        let gear_dist = match &shape {
            WallShape::InvoluteGear(g) => Some(InvoluteGearDistance::new(g, reach + spacing)),
            _ => None,
        };
        let threads = std::thread::available_parallelism().map_or(4, |n| n.get()).min(8);
        let chunk = points.len().div_ceil(threads).max(1);
        let values: Vec<WallSample> = std::thread::scope(|s| {
            let jobs: Vec<_> = points.chunks(chunk).map(|c| { let (parts, rays, shape, gear_dist) = (&parts, &rays, &shape, &gear_dist);
                s.spawn(move || c.iter().map(|p| {
                    let d = match gear_dist {
                        Some(gd) => involute_signed_distance(gd, *p),
                        None => shape.signed_distance(*p),
                    };
                    // Out of reach of the surface the integrals are those of no wall or of wall all around.
                    if d >= reach { return WallSample { d: reach, ..Default::default() }; }
                    let mut v = match gear_dist {
                        Some(gd) => integrate_gear(gd, *p, h, rays, central),
                        None => integrate(parts, *p, h, rays, central),
                    };
                    if d <= -reach { v.g = [0.0; 3]; }
                    v.s_lat = wall_lattice_sum_with_distance(shape, *p, d, spacing, h);
                    WallSample { d: d.max(-reach), ..v }
                }).collect::<Vec<_>>()) }).collect();
            jobs.into_iter().flat_map(|j| j.join().expect("map worker")).collect()
        });
        let mut data = Vec::with_capacity(total * FIELDS);
        let mut central_table = Vec::with_capacity(if central { total * CENTRAL_FIELDS } else { 0 });
        for (n, (i, t, flip_y)) in which.iter().enumerate() {
            let v = &values[*i as usize];
            let (mut g, mut q) = (v.g, v.t);
            if let Some((c, _)) = round {
                g = [v.g[0] * t[0] as f64, v.g[0] * t[1] as f64, v.g[2]];
                let z = origin[2] + (n / (dims[0] as usize * dims[1] as usize)) as f64 * step;
                // T of the stored place turned about the axis; below the middle it is mirrored in z.
                let ([a, b], [xx, xy, xz, yy, yz, zz]) = (t.map(f64::from), v.t);
                q = [a * a * xx - 2.0 * a * b * xy + b * b * yy, a * b * (xx - yy) + (a * a - b * b) * xy, a * xz - b * yz, b * b * xx + 2.0 * a * b * xy + a * a * yy, b * xz + a * yz, zz];
                if dims[2] > 1 && z < c[2] { (g[2], q[2], q[4]) = (-g[2], -q[2], -q[4]); }
            } else if let Some((c, _, _, _)) = gear_sym {
                let (gx0, gy0, gz0) = (v.g[0], if *flip_y { -v.g[1] } else { v.g[1] }, v.g[2]);
                let [xx, mut xy, xz, yy, mut yz, zz] = v.t;
                if *flip_y { xy = -xy; yz = -yz; }
                let [a, b] = t.map(f64::from);
                g = [a * gx0 - b * gy0, b * gx0 + a * gy0, gz0];
                q = [a * a * xx - 2.0 * a * b * xy + b * b * yy, a * b * (xx - yy) + (a * a - b * b) * xy, a * xz - b * yz, b * b * xx + 2.0 * a * b * xy + a * a * yy, b * xz + a * yz, zz];
                let z = origin[2] + (n / (dims[0] as usize * dims[1] as usize)) as f64 * step;
                if dims[2] > 1 && z < c[2] { (g[2], q[2], q[4]) = (-g[2], -q[2], -q[4]); }
            }
            data.extend([v.s, g[0] * spacing, g[1] * spacing, g[2] * spacing, v.l * spacing * spacing, v.m * spacing, v.d / spacing].into_iter().chain(q).chain(std::iter::once(v.s_lat)).map(|x| x as f32));
            if central {
                let mut k = v.k;
                if round.is_some() || gear_sym.is_some() {
                    // Turned and mirrored as T above.
                    let ([a, b], [xx, mut xy, xz, yy, mut yz, zz]) = (t.map(f64::from), k);
                    if *flip_y { (xy, yz) = (-xy, -yz); }
                    k = [a * a * xx - 2.0 * a * b * xy + b * b * yy, a * b * (xx - yy) + (a * a - b * b) * xy, a * xz - b * yz, b * b * xx + 2.0 * a * b * xy + a * a * yy, b * xz + a * yz, zz];
                    let (z, middle) = (origin[2] + (n / (dims[0] as usize * dims[1] as usize)) as f64 * step, round.map_or_else(|| gear_sym.expect("gear").0[2], |(c, _)| c[2]));
                    if dims[2] > 1 && z < middle { (k[2], k[4]) = (-k[2], -k[4]); }
                }
                central_table.extend(k.map(|v| (v * spacing * spacing) as f32));
            }
        }
        let anchor = wall_lattice_anchor(&shape);
        Ok(WallMap { group, start_angle_rad: 0.0, shape, spacing, origin, anchor, step, dims, data, central: central_table, sparse: None, sparse_meta: None })
    }

    /// Whether this map uses block-sparse `4 x 4 x 4` tiled storage (`wcsph.wall_map_sparse`).
    pub fn is_sparse(&self) -> bool { self.sparse_meta.is_some() || self.sparse.is_some() }

    /// Whether this map includes the central-viscosity `K_kl` table (`ViscosityForm::MonaghanCentral`).
    pub fn has_central(&self) -> bool {
        !self.central.is_empty() || self.sparse.as_ref().is_some_and(|s| !s.central.is_empty())
    }

    /// Set the body's starting angle [rad] about +z relative to the canonical rest frame.
    /// Production caller: `scene::SceneCase::build_wall_maps`.
    pub fn with_start_angle(mut self, start_angle_rad: f64) -> Self {
        self.start_angle_rad = start_angle_rad;
        self
    }

    pub fn bytes(&self) -> u64 {
        if let Some(sp) = &self.sparse { sp.bytes() }
        else if let Some(meta) = self.sparse_meta { meta.table_bytes + meta.data_bytes_f32 }
        else { self.data.len() as u64 * 4 }
    }

    /// First node of the cell around `p` and the place in it, 0 to 1 per axis; beyond the grid the place at its edge.
    fn cell(&self, p: [f64; 3]) -> ([usize; 3], [f64; 3]) {
        let (mut i, mut f) = ([0usize; 3], [0.0f64; 3]);
        for k in 0..3 {
            let n = self.dims[k];
            if n == 1 { continue; }
            let q = ((p[k] - self.origin[k]) / self.step).clamp(0.0, (n - 1) as f64);
            i[k] = (q as usize).min(n as usize - 2);
            f[k] = q - i[k] as f64;
        }
        (i, f)
    }

    /// Host oracle of `map_distance` in kernels/wall_map.cu: distance and its slope in the same cell, in the rest frame; both without units. The slope is
    /// that of the interpolated distance, so a step along it lands on the surface that the map shows.
    pub fn distance(&self, p: [f64; 3]) -> (f64, [f64; 3]) {
        if let Some(sp) = &self.sparse { return sp.distance(self, p); }
        let (i, f) = self.cell(p);
        let (nx, ny) = (self.dims[0] as usize, self.dims[1] as usize);
        let (mut d, mut s) = (0.0, [0.0f64; 3]);
        for c in 0..8usize {
            let b = [c & 1, c >> 1 & 1, c >> 2];
            if (0..3).any(|k| b[k] == 1 && self.dims[k] == 1) { continue; }
            let w: [f64; 3] = std::array::from_fn(|k| if b[k] == 1 { f[k] } else { 1.0 - f[k] });
            let v = self.data[FIELDS * ((i[0] + b[0]) + nx * ((i[1] + b[1]) + ny * (i[2] + b[2]))) + 6] as f64;
            d += w[0] * w[1] * w[2] * v;
            for k in 0..3 { if self.dims[k] > 1 { s[k] += if b[k] == 1 { v } else { -v } * w[(k + 1) % 3] * w[(k + 2) % 3] * NODES_PER_SPACING; } }
        }
        (d, s)
    }

    /// Host oracle of `map_read` and `central_read` in kernels/wall_map.cu: linear interpolation at `p` in the rest frame; beyond the grid the value at its edge.
    pub fn read(&self, p: [f64; 3]) -> WallSample {
        if let Some(sp) = &self.sparse { return sp.read(self, p); }
        let (i, f) = self.cell(p);
        let (nx, ny) = (self.dims[0] as usize, self.dims[1] as usize);
        let (mut v, mut t) = ([0.0f64; FIELDS], [0.0f64; CENTRAL_FIELDS]);
        for c in 0..8usize {
            let b = [c & 1, c >> 1 & 1, c >> 2];
            if (0..3).any(|k| b[k] == 1 && self.dims[k] == 1) { continue; }
            let w: f64 = (0..3).map(|k| if b[k] == 1 { f[k] } else { 1.0 - f[k] }).product();
            let n = (i[0] + b[0]) + nx * ((i[1] + b[1]) + ny * (i[2] + b[2]));
            for (q, v) in v.iter_mut().enumerate() { *v += w * self.data[FIELDS * n + q] as f64; }
            if !self.central.is_empty() { for (q, t) in t.iter_mut().enumerate() { *t += w * self.central[CENTRAL_FIELDS * n + q] as f64; } }
        }
        let s = self.spacing;
        WallSample { s: v[0], g: [v[1] / s, v[2] / s, v[3] / s], l: v[4] / (s * s), m: v[5] / s, d: v[6] * s, t: v[7..13].try_into().expect("six numbers"), s_lat: v[13], k: t.map(|v| v / (s * s)) }
    }
}

/// Build the maps of all bodies; refused if one of them is too large, before any is computed.
pub fn build_maps(shapes: &[(u32, WallShape)], spacing: f64, h: f64) -> Result<Vec<WallMap>, String> { build_maps_for(shapes, spacing, h, ViscosityForm::Morris) }

/// [`build_maps`] for the viscosity form of a case (M1-118). Production callers: those of the module text.
pub fn build_maps_for(shapes: &[(u32, WallShape)], spacing: f64, h: f64, form: ViscosityForm) -> Result<Vec<WallMap>, String> {
    build_maps_with_sparse(shapes, spacing, h, form, false)
}

/// Build dense (`sparse = false`) or block-sparse `4 x 4 x 4` (`sparse = true`, M1-116 Phase 1) wall maps for all bodies.
/// Production callers: `scene::SceneCase::build_wall_maps`, `wcsph::Solver::new`, `couette::run`, `dam_break::build_solver`, `film::run`.
pub fn build_maps_with_sparse(shapes: &[(u32, WallShape)], spacing: f64, h: f64, form: ViscosityForm, sparse: bool) -> Result<Vec<WallMap>, String> {
    if sparse {
        for (_, s) in shapes { sparse::map_size_sparse(s, spacing, h)?; }
        return shapes.iter().map(|(g, s)| sparse::build_sparse_map(*g, s.clone(), spacing, h, form)).collect();
    }
    for (_, s) in shapes { map_size(s, spacing, h)?; }
    shapes.iter().map(|(g, s)| WallMap::build_for(*g, s.clone(), spacing, h, form)).collect()
}

/// Settings the map cannot serve are refused, not ignored (caller: `wcsph::validate_run_controls`).
pub fn check_settings(prm: &WcsphParams) -> Result<(), String> {
    use crate::wcsph::{WallPressure, WallVelocity};
    if !prm.exact_wall_map {
        if prm.wall_map_guard { return Err("wcsph.wall_map_guard needs exact_wall_map: it reads the surface from the map".into()); }
        if prm.wall_map_half { return Err("wcsph.wall_map_half needs exact_wall_map: it says how the numbers of the map are stored".into()); }
        if prm.wall_map_sparse { return Err("wcsph.wall_map_sparse needs exact_wall_map: it stores the wall maps in sparse 4x4x4 bricks".into()); }
        if prm.shift_tangent_at_walls { return Err("wcsph.shift_tangent_at_walls needs exact_wall_map: it reads the wall normal from the map".into()); }
        if prm.shift_wall_tangent_symmetric { return Err("wcsph.shift_wall_tangent_symmetric needs exact_wall_map: it reads the wall normal from the map".into()); }
        if prm.shift_wall_tangent_exact_normal { return Err("wcsph.shift_wall_tangent_exact_normal needs exact_wall_map: it reads the exact distance gradient from the map".into()); }
        if prm.wall_map_ksum_lattice { return Err("wcsph.wall_map_ksum_lattice needs exact_wall_map: it reads the discrete-lattice wall sum from the map".into()); }
        if prm.wall_map_inward_damping { return Err("wcsph.wall_map_inward_damping needs exact_wall_map: it acts in the wall-map rates kernel".into()); }
        if prm.wall_map_corner_exact_normal { return Err("wcsph.wall_map_corner_exact_normal needs exact_wall_map: it acts in the wall-map rates kernel".into()); }
        if prm.wall_map_corner_convex_only { return Err("wcsph.wall_map_corner_convex_only needs exact_wall_map and wall_map_corner_exact_normal".into()); }
        if prm.wall_map_reach_test { return Err("wcsph.wall_map_reach_test needs exact_wall_map: it skips reads of the map".into()); }
        if prm.wall_map_pinch_relief { return Err("wcsph.wall_map_pinch_relief needs exact_wall_map: it acts in the wall-map kernels".into()); }
        return Ok(());
    }
    if prm.wall_map_corner_convex_only && !prm.wall_map_corner_exact_normal {
        return Err("wcsph.wall_map_corner_convex_only needs wall_map_corner_exact_normal".into());
    }
    let no = |what: &str, why: &str| Err(format!("wcsph.exact_wall_map cannot be combined with {what}: {why}"));
    if prm.scheme_profile.is_some() { return no("scheme_profile", "its walls are wall particles with mirror points"); }
    if prm.tension_control { return no("tension_control", "its free-surface test needs sums over the wall that are not in the map"); }
    if prm.wall_no_penetration { return no("wall_no_penetration", "the correction searches the nearest wall particle"); }
    if prm.wall_velocity != WallVelocity::Mirror { return no("this wall_velocity", "only mirror has a map form, the others need the velocity or depth of each wall particle"); }
    if prm.wall_pressure != WallPressure::Pair { return no("this wall_pressure", "only pair has a map form, the others need a pressure per wall particle"); }
    if prm.viscosity_form == ViscosityForm::MonaghanCentral && !(prm.viscous_cfl <= MAX_CENTRAL_VISCOUS_CFL) {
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
pub const WALL_MODEL: &str = "exact-wall map (M1-080, weight M1-087), no wall particles: S, G, L, M, T and the distance to the wall read from one map per body (nodes half a spacing apart, linear interpolation, sharp wall, body's own frame); p_wall = p_i + rho (g - a_wall).(r_wall - r_i), a_wall taken at the particle, wall pressure floors act on its mean along G; dissipation once along -G/|G|, no-slip mirror friction, density rate 2 rho (u - v_w).G or half of it with wall_density_prescribed_velocity";

/// A liquid particle as the wall terms see it. `thin`: below `no_suction_below_kernel_sum`.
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
        if prm.wall_map_inward_damping { if du > 0.0 { 1.0 } else { 0.0 } } else { (3.0 * du.max(0.0) / c0).min(1.0) }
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
    let wall_vnear = prm.wall_density_ghost_within_spacings * dp;
    let wall_vramp = prm.wall_density_ghost_ramp_spacings * dp;
    let ramp = if wall_vramp > 0.0 { (1.0 - w.d / wall_vramp).clamp(0.0, 1.0) } else { 0.0 };
    let u_in = if size > 0.0 { into / size } else { 0.0 };
    let impact = if wall_vnear > 0.0 && w.d < wall_vnear && u_in > prm.wall_density_ghost_impact_mach * c0 { 1.0 } else { 0.0 };
    let share = if prm.wall_density_prescribed_velocity { 1.0 + ramp.max(impact) } else { 2.0 };
    let wall_bar_r = prm.wall_barrier_spacings * dp;
    let mut dp_bar = 0.0;
    if wall_bar_r > 0.0 && w.d < wall_bar_r {
        let sb = 1.0 - w.d.max(0.0) / wall_bar_r;
        let sb2 = sb * sb;
        dp_bar = prm.wall_barrier_stiffness * rho0 * c0 * c0 * if prm.wall_barrier_exponent == 3 { sb2 * sb } else { sb2 };
        if u_in > 0.0 && prm.wall_barrier_damping > 0.0 {
            dp_bar += prm.wall_barrier_damping * rho * c0 * u_in * sb2;
        }
    }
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
    (std::array::from_fn(|i| -ps / rho * g[i] - share_w * weight[i]), friction, share * rho * into - (pm - pw_eff) / c0 * w.m)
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
            for k in 0..3 { b[k] /= bmag; }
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
        for k in 0..3 { dx[k] *= s; }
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

pub mod half;

#[cfg(test)]
mod tests {
    use super::*;
    use crate::wcsph::{validate_run_controls, SchemeProfile, WallPressure, WallVelocity};

    mod half_floats;
    mod central_viscosity;

    const DP: f64 = 0.002;
    const H: f64 = 1.5 * DP;
    const G0: f64 = 0.5 / DP; // push of a flat wall at its surface is 0.49 / spacing

    fn disk() -> WallShape { WallShape::Cylinder { centre: [0.01, -0.02, 0.03], radius: 0.0203, half_length: 0.0125 } }
    fn floor() -> WallShape { WallShape::Outside { lo: [f64::NEG_INFINITY, 0.0, f64::NEG_INFINITY], hi: INF3 } }
    fn len(v: [f64; 3]) -> f64 { v.iter().map(|x| x * x).sum::<f64>().sqrt() }

    /// Even but irregular points in [0, 1)^3.
    fn scatter(n: usize) -> impl Iterator<Item = [f64; 3]> { (1..=n).map(|i| [0.8191725134, 0.6710436067, 0.5497004779].map(|a: f64| (a * i as f64).fract())) }

    /// Very small wall particles around `x`: offset from x and volume.
    fn fine_walls(s: &WallShape, x: [f64; 3]) -> Vec<([f64; 3], f64)> {
        let c = DP / 10.0;
        let m = (2.0 * H / c).ceil() as i32;
        let gear_dist = match s {
            WallShape::InvoluteGear(g) => Some(InvoluteGearDistance::new(g, 2.0 * c)),
            _ => None,
        };
        let sd_at = |y: [f64; 3]| match &gear_dist {
            Some(gd) => involute_signed_distance(gd, y),
            None => s.signed_distance(y),
        };
        let mut v = Vec::new();
        for i in -m..m { for j in -m..m { for k in -m..m {
            let d = [i, j, k].map(|a| (a as f64 + 0.5) * c);
            if len(d) >= 2.0 * H { continue; }
            let y: [f64; 3] = std::array::from_fn(|q| x[q] + d[q]);
            let sd = sd_at(y);
            let share = if sd.abs() > c { (sd < 0.0) as u32 as f64 } else {
                let mut n = 0;
                for a in 0..10 { for b in 0..10 { for e in 0..10 { let o = [a, b, e].map(|t| ((t as f64 + 0.5) / 10.0 - 0.5) * c); n += s.is_inside(std::array::from_fn(|q| y[q] + o[q])) as u32; } } }
                n as f64 / 1000.0
            };
            if share > 0.0 { v.push((d, share * c * c * c)); }
        } } }
        v
    }

    /// Distance of 0.2 to 2.5 spacings at places around each kind of wall.
    fn sites() -> Vec<(&'static str, WallShape, [f64; 3])> {
        let s = 0.5f64.sqrt();
        let hole = WallShape::Box { lo: [0.0; 3], hi: [0.04; 3], hole: Some(([0.0, 0.012, 0.01], [0.01, 0.03, 0.03])) };
        let mut v = Vec::new();
        for d in [0.2, 0.5, 1.1, 2.0].map(|d| d * DP) {
            v.push(("floor", floor(), [0.3 * DP, d, 0.0]));
            v.push(("rim", disk(), [0.01 + 0.6 * (0.0203 + d), -0.02 + 0.8 * (0.0203 + d), 0.0313]));
            v.push(("disk edge", disk(), [0.01 - 0.0203 - d * s, -0.02, 0.0175 - d * s]));
            v.push(("ring outer wall", WallShape::OutsideCylinder { centre: [0.0; 3], radius: 0.0965 }, [0.0, -(0.0965 - d), 0.4]));
            v.push(("corner", WallShape::Outside { lo: [0.0; 3], hi: [0.1, 0.1, f64::INFINITY] }, [d, 0.1 - d, 0.05]));
            v.push(("window edge", hole.clone(), [-d * s, 0.012 + d * s, 0.02]));
        }
        v
    }

    #[test]
    fn integrals_agree_with_very_small_wall_particles() {
        let window = &sites().pop().unwrap().1;
        assert!((window.signed_distance([0.0, 0.021, 0.02]) - 0.009).abs() < 1e-12, "no wall in the mouth of the window");
        for (name, shape, x) in sites() {
            let w = exact_sample(&shape, x, H);
            let mut t = WallSample::default();
            for (d, v) in fine_walls(&shape, x) {
                let (r, dw) = (len(d), -crate::wcsph::wendland_dw(len(d), H));
                t.s += v * crate::wcsph::wendland(r, H);
                for k in 0..3 { t.g[k] += v * dw * d[k] / r; }
                t.l += v * dw / r;
                t.m += v * dw;
                for (n, (k, l)) in [(0, 0), (0, 1), (0, 2), (1, 1), (1, 2), (2, 2)].into_iter().enumerate() { t.t[n] += v * dw * d[k] * d[l] / r; }
            }
            let eg = len(std::array::from_fn(|k| w.g[k] - t.g[k])) / G0;
            assert!((w.s - t.s).abs() < 1.5e-3 && eg < 3e-3, "{name} {x:?}: S {} {} G {:?} {:?}", w.s, t.s, w.g, t.g);
            assert!((w.l - t.l).abs() * DP * DP < 3e-3 && (w.m - t.m).abs() * DP < 3e-3, "{name}: L {} {} M {} {}", w.l, t.l, w.m, t.m);
            for n in 0..6 { assert!((w.t[n] - t.t[n]).abs() < 3e-3, "{name}: T {:?} {:?}", w.t, t.t); }
            assert!((shape.signed_distance(x) - w.d).abs() < 1e-15);
        }
    }

    /// The maps meet the limits of M1-079 (0.02 in S, 0.10 of a full push in G) at every kind of wall, and L, M and d are as close.
    #[test]
    fn map_reads_the_true_wall() {
        for (name, shape, at) in [("disk", disk(), [0.01, -0.02, 0.03]), ("ring", WallShape::OutsideCylinder { centre: [0.0; 3], radius: 0.0265 }, [0.0; 3]),
                              ("tank", WallShape::Outside { lo: [0.0; 3], hi: [0.04, 0.03, f64::INFINITY] }, [0.02, 0.015, 0.0]),
                              ("box with a window", WallShape::Box { lo: [0.0; 3], hi: [0.04; 3], hole: Some(([0.0, 0.012, 0.01], [0.01, 0.03, 0.03])) }, [0.02; 3])] {
            let map = WallMap::build(0, shape.clone(), DP, H).unwrap();
            assert_eq!(map.data.len(), FIELDS * map.dims.iter().map(|d| *d as usize).product::<usize>());
            let (mut worst, mut n) = ([0.0f64; 6], 0);
            for u in scatter(4000) {
                let p: [f64; 3] = std::array::from_fn(|k| at[k] + (u[k] - 0.5) * 0.06);
                let d = shape.signed_distance(p);
                if d < 0.5 * DP || d > 3.2 * DP { continue; }
                n += 1;
                let (a, b) = (map.read(p), exact_sample(&shape, p, H));
                let e = [(a.s - b.s).abs(), len(std::array::from_fn(|k| a.g[k] - b.g[k])) / G0, (a.l - b.l).abs() * DP * DP, (a.m - b.m).abs() * DP, (a.d - b.d).abs() / DP, (0..6).map(|q| (a.t[q] - b.t[q]).abs()).fold(0.0, f64::max)];
                for k in 0..6 { worst[k] = worst[k].max(e[k]); }
            }
            println!("{name}: {n} places, worst S, G, L, M, d, T {worst:.4?}");
            assert!(n > 300 && worst[0] < 0.02 && worst[1] < 0.10 && worst[2] < 0.06 && worst[3] < 0.06 && worst[4] < 0.2 && worst[5] < 0.04, "{name}: {worst:?}");
        }
    }

    /// Beyond the grid and deep in the wall nothing pushes; a wall that does not change along an axis has one node there.
    #[test]
    fn map_ends_quietly() {
        let m = WallMap::build(1, disk(), DP, H).unwrap();
        assert_eq!(m.read([1.0, 1.0, 1.0]), WallSample { d: 2.0 * H, ..Default::default() });
        assert!((m.read([0.01, -0.02, 0.03]).s - 1.0).abs() < 1e-4 && len(m.read([0.01, -0.02, 0.03]).g) == 0.0);
        let m = WallMap::build(0, floor(), DP, H).unwrap();
        assert_eq!((m.dims[0], m.dims[2]), (1, 1));
        let w = m.read([5.0, -1.0, 3.0]);
        assert!((w.s - 1.0).abs() < 1e-4 && len(w.g) == 0.0 && w.d < 0.0);
    }

    /// Sliding or turning along a round wall gives no push and no density; oil that turns with it feels no friction beyond the curvature term.
    #[test]
    fn turning_along_the_rim_gives_no_push() {
        let (shape, omega) = (disk(), [0.0, 0.0, 100.0]);
        let map = WallMap::build(1, shape.clone(), DP, H).unwrap();
        let prm = WcsphParams { riemann_dissipation_limiter: true, viscosity_pa_s: 0.1, ..Default::default() };
        for k in 0..50 {
            let (a, r) = (k as f64 * 0.7, 0.0203 + 0.5 * DP);
            let x = [0.01 + r * a.cos(), -0.02 + r * a.sin(), 0.03];
            let v = [-omega[2] * (x[1] + 0.02), omega[2] * (x[0] - 0.01), 0.0];
            let oil = Oil { u: [0.0; 3], rho: 885.0, thin: false };
            for (w, tol) in [(exact_sample(&shape, x, H), 5e-4), (map.read(x), 0.01)] {
                let (push, f, rate) = wall_rates(&prm, 885.0, 100.0, 2.0 * H, &oil, &w, &WallMotion { v, omega, pull: [0.0; 3] });
                let full = 2.0 * 885.0 * len(v) * G0;
                assert!(rate.abs() < tol * full, "density {rate} of {full}");
                // With the limiter the dissipation is quadratic in the approach.
                assert!(len(push) < 3.0 * 4.0 * (tol * len(v)).powi(2) * 2.0 * G0 + 1e-9, "push {push:?}");
                assert!(f[0] * v[0] + f[1] * v[1] > 0.9 * len(f) * len(v), "friction drags along");
            }
        }
    }

    /// Oil at rest in a tank: what the liquid side leaves of gravity, the wall's weight term makes up for, at a wall, an edge and a round wall alike; also when
    /// the wall itself is accelerated and the oil falls with it. Without the weight a quarter of gravity is missing beside a side wall.
    #[test]
    fn the_weight_makes_up_for_the_missing_liquid() {
        let prm = WcsphParams::default();
        let pull = [0.0, -9.81, 0.0];
        for (name, shape, x) in sites() {
            let w = exact_sample(&shape, x, H);
            // Liquid everywhere but in the wall, hydrostatic, particle pressure 0: -(unit tensor - T) pull, so the wall has to give -T pull.
            let (push, f, rate) = wall_rates(&prm, 885.0, 100.0, 2.0 * H, &Oil { u: [0.0; 3], rho: 885.0, thin: false }, &w, &WallMotion { pull, ..Default::default() });
            let mut want = [0.0f64; 3];
            for (d, v) in fine_walls(&shape, x) { for k in 0..3 { want[k] += v * crate::wcsph::wendland_dw(len(d), H) * d[k] / len(d) * (pull[1] * d[1]); } }
            assert!(len(std::array::from_fn(|k| push[k] - want[k])) < 0.004 * 9.81, "{name}: {push:?} {want:?}");
            assert!(len(f) == 0.0 && rate.abs() < 1e-9, "weight alone changes no density");
        }
        let side = exact_sample(&WallShape::Outside { lo: [0.0, f64::NEG_INFINITY, f64::NEG_INFINITY], hi: INF3 }, [0.5 * DP, 0.0, 0.0], H);
        assert!((side.t[3] - 0.265).abs() < 0.002, "a quarter of gravity: {}", side.t[3]);
    }

    /// The floors act on the mean wall pressure: a floored wall gives its floor times G and nothing along the wall, and the density takes the jump.
    #[test]
    fn a_floored_wall_has_no_weight() {
        let prm = WcsphParams { wall_pressure_non_negative: true, tensile_pressure_floor_pa: Some(0.0), ..Default::default() };
        let w = exact_sample(&floor(), [0.0, 0.5 * DP, 0.0], H);
        let rates = |pull, p: f64| wall_rates(&prm, 885.0, 100.0, 2.0 * H, &Oil { u: [0.0; 3], rho: 885.0 + p / 1e4, thin: false }, &w, &WallMotion { pull, ..Default::default() });
        let (a, _, r) = rates([3.0, 9.81, 0.0], 0.0); // the wall lies above the liquid
        assert!(len(a) == 0.0 && r > 0.0, "{a:?} {r}");
        let (a, _, r) = rates([3.0, -9.81, 0.0], 0.0);
        assert!(a[1] > 0.4 * 9.81 && a[0] < 0.0 && r.abs() < 1e-9, "{a:?} {r}");
        let (a, _, _) = rates([0.0, -9.81, 0.0], -1e4);
        assert!(len(a) == 0.0, "far below the floor the weight does not help: {a:?}");
    }

    /// The guard puts oil on the true surface: on a face exactly, at edges within 0.2 spacings, and takes only the speed into the wall.
    #[test]
    fn guard_puts_oil_back_on_the_surface() {
        let hole = ([0.0, 0.0123, 0.01], [0.01, 0.0301, 0.03]);
        for (name, shape, at, faces) in [("tank", WallShape::Outside { lo: [0.0; 3], hi: [0.04, 0.03, f64::INFINITY] }, [0.0, 0.03, 0.02], 0.0), ("disk", disk(), [0.01, 0.0003, 0.0425], 0.2),
                                        ("box with a window", WallShape::Box { lo: [0.0; 3], hi: [0.04; 3], hole: Some(hole) }, [0.0, 0.0123, 0.02], 0.2)] {
            let map = WallMap::build(0, shape.clone(), DP, H).unwrap();
            let (mut behind, mut worst, mut left) = (0, 0.0f64, 0.0f64);
            for (i, u) in scatter(6000).enumerate() {
                let p: [f64; 3] = std::array::from_fn(|k| at[k] + (u[k] - 0.5) * 4.0 * DP);
                let d = shape.signed_distance(p);
                let rel = [0, 1, 2].map(|k| ((i * 37 + k * 101) % 17) as f64 - 8.0);
                match guard(&map, p, rel) {
                    None => assert!(d > -0.2 * DP, "{name}: {p:?} stays {d} behind"),
                    Some((x, v)) => {
                        assert!(d < 0.2 * DP, "{name}: free oil moved");
                        behind += 1;
                        worst = worst.max(-shape.signed_distance(x) / DP);
                        let way: [f64; 3] = std::array::from_fn(|k| (x[k] - p[k]) / len(std::array::from_fn(|k| x[k] - p[k])));
                        let part = |q: [f64; 3]| (0..3).map(|k| q[k] * way[k]).sum::<f64>();
                        assert!((part(v) - part(rel).max(0.0)).abs() < 1e-9 && len(v) <= len(rel) + 1e-9);
                        assert!((len(std::array::from_fn(|k| v[k] - part(v) * way[k])) - len(std::array::from_fn(|k| rel[k] - part(rel) * way[k]))).abs() < 1e-9, "the speed along the wall stays");
                        left = left.max(-map.distance(x).0);
                    }
                }
            }
            println!("{name}: {behind} put back, deepest afterwards {worst}, behind the surface of the map {left}");
            assert!(behind > 1000 && left < 0.05 && worst <= faces, "{name}: {worst}");
        }
        let map = WallMap::build(0, WallShape::Box { lo: [0.0; 3], hi: [0.04; 3], hole: Some(hole) }, DP, H).unwrap();
        for u in scatter(2000) { // oil on its way through the window
            let p = [-0.002 + u[0] * 0.01, 0.0133 + u[1] * 0.0158, 0.011 + u[2] * 0.018];
            assert!(guard(&map, p, [1.0, 0.0, 0.0]).is_none(), "{p:?}");
        }
        assert!(guard(&map, [0.02, 0.005, 0.02], [0.0; 3]).is_some() && guard(&map, [0.03, 0.02, 0.02], [0.0; 3]).is_none(), "no way out is shown deep in a wall");
    }

    /// Two boxes side by side are one wall: their S and G add up, also at the joint.
    #[test]
    fn touching_bodies_add_up() {
        let b = |x0, x1| WallShape::Box { lo: [x0, -0.02, -0.02], hi: [x1, 0.0, 0.02], hole: None };
        let maps = [b(-0.02, 0.0), b(0.0, 0.02), b(-0.02, 0.02)].map(|s| WallMap::build(0, s, DP, H).unwrap());
        for u in scatter(200) {
            let p = [(u[0] - 0.5) * 0.01, u[1] * 0.006, (u[2] - 0.5) * 0.01];
            let [l, r, one] = [0, 1, 2].map(|k| maps[k].read(p));
            assert!((l.s + r.s - one.s).abs() < 1e-5);
            for k in 0..6 { assert!((l.t[k] + r.t[k] - one.t[k]).abs() < 1e-4, "{p:?}"); }
            for k in 0..3 { assert!((l.g[k] + r.g[k] - one.g[k]).abs() < 1e-4 * G0, "{p:?}"); }
        }
    }

    #[test]
    fn settings_it_cannot_serve_are_refused() {
        let on = WcsphParams { exact_wall_map: true, ..Default::default() };
        assert!(!WcsphParams::default().exact_wall_map, "off by default");
        assert!(!serde_json::to_string(&WcsphParams::default()).unwrap().contains("exact_wall_map"), "earlier records keep their text");
        validate_run_controls(&on).unwrap();
        validate_run_controls(&WcsphParams { riemann_dissipation_limiter: true, particle_shifting: 2.0, no_shift_at_walls: true, density_reset_interval_steps: 5, no_suction_below_kernel_sum: 0.7,
            density_rate_from_new_velocity: true, wall_density_prescribed_velocity: true, wall_dissipation_normal_only: true, ..on.clone() }).unwrap();
        // The map always holds the wall's acceleration; the option of the wall particles may say so too.
        validate_run_controls(&WcsphParams { wall_acceleration_pressure: true, ..on.clone() }).unwrap();
        assert!(!serde_json::to_string(&on).unwrap().contains("wall_map_guard"), "off by default, earlier records keep their text");
        validate_run_controls(&WcsphParams { wall_map_guard: true, ..on.clone() }).unwrap();
        assert!(validate_run_controls(&WcsphParams { wall_map_guard: true, ..Default::default() }).unwrap_err().contains("needs exact_wall_map"));
        validate_run_controls(&WcsphParams { wall_density_prescribed_velocity: true, wall_density_ghost_within_spacings: 0.5, ..on.clone() }).unwrap();
        assert!(validate_run_controls(&WcsphParams { wall_density_prescribed_velocity: false, wall_density_ghost_within_spacings: 0.5, ..on.clone() }).unwrap_err().contains("wall_density_prescribed_velocity"));
        for (p, word) in [(WcsphParams { wall_no_penetration: true, ..on.clone() }, "wall_no_penetration"), (WcsphParams { wall_velocity: WallVelocity::Extrapolated, ..on.clone() }, "wall_velocity"),
                          (WcsphParams { wall_velocity: WallVelocity::Shepard, ..on.clone() }, "wall_velocity"), (WcsphParams { wall_pressure: WallPressure::Adami, ..on.clone() }, "wall_pressure"),
                          (WcsphParams { tension_control: true, ..on.clone() }, "tension_control"),
                          (WcsphParams { exact_wall_map: true, ..SchemeProfile::DualsphysicsLike.on(&on) }, "scheme_profile")] {
            let e = validate_run_controls(&p).unwrap_err();
            assert!(e.contains("exact_wall_map") && e.contains(word), "{word}: {e}");
        }
    }

    #[test]
    fn a_map_beyond_the_bound_is_refused_with_its_size() {
        let e = build_maps(&[(0, WallShape::Outside { lo: [0.0; 3], hi: [1.0, 0.6, 0.6] })], 0.001, 0.0015).unwrap_err();
        assert!(e.contains("nodes") && e.contains("bound"), "{e}");
    }

    #[test]
    fn housing_1_5mm_fits_and_0_5mm_is_refused() {
        let housing = WallShape::Outside { lo: [0.0; 3], hi: [0.394, 0.266, 0.104] };
        let dp = 0.0015;
        let (_, dims, _) = map_size(&housing, dp, 1.3 * dp).expect("1.5 mm housing fits within MAX_MAP_NODES");
        assert_eq!(dims, [541, 370, 154]);
        let nodes = dims.iter().map(|&d| d as u64).product::<u64>();
        assert_eq!(nodes, 30_826_180);
        assert!(nodes > (1u64 << 30) / (FIELDS as u64 * 4) && nodes <= MAX_MAP_NODES);

        let dp_fine = 0.0005;
        let e = map_size(&housing, dp_fine, 1.3 * dp_fine).unwrap_err();
        let expected_gb = format!("{:.1} GB", MAX_MAP_NODES as f64 * FIELDS as f64 * 4e-9);
        assert!(e.contains("nodes") && e.contains(&expected_gb), "{e}");
        // 20 numbers per node with the table of K (M1-118): 80 bytes, not 56.
        assert!(e.contains(&format!("{:.1} GB)", MAX_MAP_NODES as f64 * 80e-9)) && e.contains("GB with viscosity_form monaghan_central"), "{e}");
    }

    fn fzg_cpt_pinion() -> InvoluteGear {
        InvoluteGear {
            centre_m: [0.08425, 0.0855, 0.028],
            module_m: 4.5e-3,
            teeth: 16,
            pressure_angle_deg: 20.0,
            profile_shift: 0.1817,
            tip_diameter_m: 82.5e-3,
            root_diameter_m: 62.39e-3,
            face_width_m: 14.0e-3,
        }
    }

    #[test]
    fn involute_gear_exact_sample_matches_fine_walls() {
        let g = fzg_cpt_pinion();
        let shape = WallShape::InvoluteGear(g);
        let c = g.centre_m;
        let (ra, rf, rp, hl) = (g.tip_radius_m(), g.root_radius_m(), g.pitch_radius_m(), 0.5 * g.face_width_m);
        let pitch = 2.0 * PI / g.teeth as f64;
        let psi_p = g.tooth_half_angle_pitch_rad();
        // Sites: tooth tip, tooth flank (just outside at pitch radius), root valley, and axial face edge.
        let flank_th = psi_p + 0.03;
        let valley_th = 0.5 * pitch;
        let gear_sites = [
            ("tooth tip", [c[0] + ra + 0.5 * DP, c[1], c[2]]),
            ("tooth flank", [c[0] + rp * flank_th.cos(), c[1] + rp * flank_th.sin(), c[2]]),
            ("root valley", [c[0] + (rf + 0.6 * DP) * valley_th.cos(), c[1] + (rf + 0.6 * DP) * valley_th.sin(), c[2]]),
            ("axial face edge", [c[0] + (ra + 0.4 * DP), c[1], c[2] + hl + 0.4 * DP]),
        ];
        for (name, x) in gear_sites {
            let w = exact_sample(&shape, x, H);
            let mut t = WallSample::default();
            for (d, v) in fine_walls(&shape, x) {
                let (r, dw) = (len(d), -crate::wcsph::wendland_dw(len(d), H));
                t.s += v * crate::wcsph::wendland(r, H);
                for k in 0..3 { t.g[k] += v * dw * d[k] / r; }
                t.l += v * dw / r;
                t.m += v * dw;
                for (n, (k, l)) in [(0, 0), (0, 1), (0, 2), (1, 1), (1, 2), (2, 2)].into_iter().enumerate() { t.t[n] += v * dw * d[k] * d[l] / r; }
            }
            let eg = len(std::array::from_fn(|k| w.g[k] - t.g[k])) / G0;
            assert!((w.s - t.s).abs() < 2.5e-3 && eg < 5e-3, "{name} {x:?}: S {} {} G {:?} {:?}", w.s, t.s, w.g, t.g);
            assert!((w.l - t.l).abs() * DP * DP < 5e-3 && (w.m - t.m).abs() * DP < 5e-3, "{name}: L {} {} M {} {}", w.l, t.l, w.m, t.m);
            for n in 0..6 { assert!((w.t[n] - t.t[n]).abs() < 5e-3, "{name}: T {:?} {:?}", w.t, t.t); }
            assert!((shape.signed_distance(x) - w.d).abs() < 1e-12, "{name}: d {} {}", shape.signed_distance(x), w.d);
        }
    }

    #[test]
    fn involute_gear_wall_map_symmetry_and_read_accuracy() {
        let g = fzg_cpt_pinion();
        let shape = WallShape::InvoluteGear(g);
        let dp = 0.002;
        let h = 1.3 * dp;
        let t0 = std::time::Instant::now();
        let map = WallMap::build(1, shape.clone(), dp, h).unwrap();
        let elapsed = t0.elapsed();
        println!("FZG C-PT pinion WallMap::build (dp=2mm, h=2.6mm): dims={:?}, bytes={}, elapsed={elapsed:.2?}", map.dims, map.bytes());
        assert_eq!(map.data.len(), FIELDS * map.dims.iter().map(|d| *d as usize).product::<usize>());
        assert_eq!(shape.cylindrical_params(), (0, 0.0, 0.0, 0.0, 0.0, -1.0));
        assert_eq!(map.anchor, [g.centre_m[0], g.centre_m[1], g.centre_m[2] - 0.5 * g.face_width_m]);

        let c = g.centre_m;
        let (ra, rf, rp, hl) = (g.tip_radius_m(), g.root_radius_m(), g.pitch_radius_m(), 0.5 * g.face_width_m);
        let pitch = 2.0 * PI / g.teeth as f64;
        let psi_p = g.tooth_half_angle_pitch_rad();
        let g0 = 0.5 / dp;

        // Check across multiple teeth (k = 0, 1, 3, 7, 11, 15) and both z > cz and z < cz sides,
        // including positive and negative local angles (testing both flip_y = false and flip_y = true).
        let mut worst = [0.0f64; 6];
        let mut n = 0usize;
        for &k in &[0usize, 1, 3, 7, 11, 15] {
            for &z_off in &[-hl - 0.6 * dp, -0.5 * hl, 0.0, 0.5 * hl, hl + 0.6 * dp] {
                for &(r, dth) in &[
                    (ra + 0.6 * dp, 0.0),
                    (ra + 0.8 * dp, 0.25 * pitch),
                    (rp, psi_p + 0.03),
                    (rp, -(psi_p + 0.03)),
                    (rf + 0.7 * dp, 0.5 * pitch),
                    (rf + 0.7 * dp, -0.5 * pitch),
                ] {
                    let th = k as f64 * pitch + dth;
                    let p = [c[0] + r * th.cos(), c[1] + r * th.sin(), c[2] + z_off];
                    let (a, b) = (map.read(p), exact_sample(&shape, p, h));
                    let e = [
                        (a.s - b.s).abs(),
                        len(std::array::from_fn(|j| a.g[j] - b.g[j])) / g0,
                        (a.l - b.l).abs() * dp * dp,
                        (a.m - b.m).abs() * dp,
                        (a.d - b.d).abs() / dp,
                        (0..6).map(|q| (a.t[q] - b.t[q]).abs()).fold(0.0, f64::max),
                    ];
                    for j in 0..6 { worst[j] = worst[j].max(e[j]); }
                    // Verify G_z sign matches on both z > cz and z < cz sides whenever |G_z| is significant.
                    if b.g[2].abs() > 0.05 * g0 {
                        assert_eq!(a.g[2].signum(), b.g[2].signum(), "G_z sign mismatch at k={k} z_off={z_off}: map={:?} exact={:?}", a.g, b.g);
                    }
                    n += 1;
                }
            }
        }
        println!("FZG C-PT pinion read accuracy: {n} sites across 6 teeth & +/-z, worst S, G, L, M, d, T = {worst:.4?}");
        assert!(worst[0] < 0.02 && worst[1] < 0.10 && worst[2] < 0.06 && worst[3] < 0.06 && worst[4] < 0.2 && worst[5] < 0.04,
            "pinion map read accuracy exceeded M1-079 bounds: {worst:?}");
    }

    #[test]
    fn pinch_relief_floored_wall_cavitation_and_helpers() {
        // 1. Validation: wall_map_pinch_relief requires exact_wall_map.
        let mut bad = WcsphParams::default();
        bad.wall_map_pinch_relief = true;
        assert!(check_settings(&bad).is_err());
        bad.exact_wall_map = true;
        assert!(check_settings(&bad).is_ok());

        // 2. Floored-wall Riemann cavitation jump in wall_rates (Fix 1).
        let rho0 = 864.0;
        let c0 = 200.0;
        let reach = 2.0 * H;
        let w = WallSample { s: 0.4, g: [0.0, -G0, 0.0], l: 1.0 / (DP * DP), m: 0.5 / DP, d: 0.5 * DP, t: [0.0; 6], s_lat: 0.4, k: [0.0; 6] };
        let oil = Oil { u: [0.0; 3], rho: rho0 - 500_000.0 / (c0 * c0), thin: false }; // p = -500 kPa
        let motion = WallMotion::default();
        let mut prm = WcsphParams { exact_wall_map: true, tensile_pressure_floor_pa: Some(-100_000.0), ..WcsphParams::default() };
        let (_, _, drho_off) = wall_rates(&prm, rho0, c0, reach, &oil, &w, &motion);
        assert_eq!(drho_off, 0.0, "baseline omits pfloor from continuity");
        prm.wall_map_pinch_relief = true;
        let (acc_on_rest, _, drho_on) = wall_rates(&prm, rho0, c0, reach, &oil, &w, &motion);
        let expected = -(-500_000.0 - (-100_000.0)) / c0 * w.m; // > 0, pulls density up out of cavitation
        assert!((drho_on - expected).abs() < 1e-9, "drho_on={drho_on} expected={expected}");
        assert!(drho_on > 0.0);

        // 2b. M1-122 contact-layer non-tensile ramp (w.d < 0.45*dp) & steric barrier (w.d < 0.35*dp).
        // At w.d = 0.50*dp (>= 0.45*dp), pressure acceleration is identical to pinch_relief = false.
        let mut prm_off = prm.clone();
        prm_off.wall_map_pinch_relief = false;
        let (acc_off_rest, _, _) = wall_rates(&prm_off, rho0, c0, reach, &oil, &w, &motion);
        assert_eq!(acc_on_rest, acc_off_rest, "must be 0 change at w.d = 0.50*dp");
        // At w.d = 0.10*dp (< 0.15*dp), negative pressure is zeroed and steric barrier pushes away (+y).
        let w_close = WallSample { d: 0.10 * DP, ..w };
        let (acc_off_close, _, _) = wall_rates(&prm_off, rho0, c0, reach, &oil, &w_close, &motion);
        let (acc_on_close, _, _) = wall_rates(&prm, rho0, c0, reach, &oil, &w_close, &motion);
        assert!(acc_off_close[1] < 0.0, "pre-fix pulls particle into solid (-y)");
        assert!(acc_on_close[1] > 0.0, "M1-122 pushes particle away from solid (+y)");

        // 3. Opposing-wall pinch gate w_pinch (Fix 2): 0 for <=1 body and 90-deg corner, 1 for opposing walls.
        assert_eq!(pinch_weight(&[]), 0.0);
        assert_eq!(pinch_weight(&[[1.0, 0.0, 0.0]]), 0.0);
        assert_eq!(pinch_weight(&[[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]), 0.0, "90-deg corner must have w_pinch == 0");
        assert_eq!(pinch_weight(&[[1.0, 0.0, 0.0], [-1.0, 0.0, 0.0]]), 1.0, "opposing walls must have w_pinch == 1");

        // 4. Multi-body ksum overlap cap (Fix 3): single body unchanged, two overlapping bodies capped at 1.0.
        assert!((ksum_overlap_cap(0.6, &[0.5], 1.0) - 1.1).abs() < 1e-12, "single body must add normally");
        assert!((ksum_overlap_cap(0.6, &[0.3, 0.3], 1.0) - 1.0).abs() < 1e-12, "overlap must cap at 1.0");
        assert!((ksum_overlap_cap(0.8, &[0.4, 0.4], 1.0) - 1.2).abs() < 1e-12, "dominant wall adds normally, secondary capped at 0");

        // 5. Simultaneous 2-body wedge pushback (Fix 4): satisfies both planes for obtuse wedge, bounded for anti-parallel.
        let n0 = [1.0, 0.0, 0.0];
        let n1 = [-0.5, (0.75f64).sqrt(), 0.0]; // 120-deg obtuse wedge, c = -0.5 < -0.2
        let dx = guard_wedge_displacement(1e-4, n0, 1e-4, n1, DP);
        assert!((dx[0] * n0[0] + dx[1] * n0[1] - 1e-4).abs() < 1e-12);
        assert!((dx[0] * n1[0] + dx[1] * n1[1] - 1e-4).abs() < 1e-12);
        let dx_anti = guard_wedge_displacement(5e-4, [1.0, 0.0, 0.0], 5e-4, [-1.0, 0.0, 0.0], DP);
        let way_anti = (dx_anti[0] * dx_anti[0] + dx_anti[1] * dx_anti[1] + dx_anti[2] * dx_anti[2]).sqrt();
        assert!(way_anti <= 0.5 * DP + 1e-12 && dx_anti[2].abs() > 0.0, "anti-parallel must escape axially <= 0.5 dp");
    }
}
