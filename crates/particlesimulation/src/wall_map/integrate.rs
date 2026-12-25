//! Closed-form Wendland C2 ray integrals and discrete-lattice wall sums.
use std::f64::consts::PI;

use crate::gear_sump::InvoluteGearDistance;
use crate::wcsph::wendland_alpha;

use super::shape::{involute_signed_distance, Part, WallShape};
use super::DIRECTIONS;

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
pub(super) fn directions((nc, nf): (usize, usize)) -> Vec<([f64; 3], f64)> {
    // 8-point Gauss-Legendre rule on panels of [-1, 1].
    const X: [f64; 4] = [0.1834346424956498, 0.525532409916329, 0.7966664774136267, 0.9602898564975363];
    const W: [f64; 4] = [0.362683783378362, 0.3137066458778873, 0.2223810344533745, 0.1012285362903763];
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
pub(super) fn integrate(parts: &[Part], p: [f64; 3], h: f64, rays: &[([f64; 3], f64)], central: bool) -> WallSample {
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
pub(super) fn integrate_gear(dist: &InvoluteGearDistance<'_>, p: [f64; 3], h: f64, rays: &[([f64; 3], f64)], central: bool) -> WallSample {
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
///
/// Production caller: [`WallMap::build`].
pub fn wall_lattice_sum(shape: &WallShape, p: [f64; 3], spacing: f64, h: f64) -> f64 {
    wall_lattice_sum_with_distance(shape, p, shape.signed_distance(p), spacing, h)
}

pub(super) fn wall_lattice_sum_with_distance(shape: &WallShape, p: [f64; 3], d: f64, spacing: f64, h: f64) -> f64 {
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
                if if shape_kind == 1 { rq2 >= r_cyl2 || rq2.is_nan() } else { rq2 <= r_cyl2 || rq2.is_nan() } { continue; }
                for iz in z0..=z1 {
                    let qz = anc_z + (iz as f64 + 0.5) * spacing;
                    if shape_kind == 1 && hl >= 0.0 && ((qz - cz).abs() >= hl || (qz - cz).is_nan()) { continue; }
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

