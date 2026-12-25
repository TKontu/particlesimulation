//! Dense rest-frame exact-wall map storage, builder, and trilinear interpolation.
use std::collections::HashMap;
use std::f64::consts::PI;

use crate::gear_sump::InvoluteGearDistance;
use crate::wcsph::ViscosityForm;

use super::integrate::{
    directions, integrate, integrate_gear, wall_lattice_anchor, wall_lattice_sum_with_distance,
    WallSample,
};
use super::shape::{involute_signed_distance, WallShape};
use super::sparse;
use super::{CENTRAL_FIELDS, DIRECTIONS, FIELDS, MAX_MAP_NODES, NODES_PER_SPACING};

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
        if n >= u32::MAX as f64 || n.is_nan() { return Err("exact wall map: the body is too large for its spacing".into()); }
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
    pub(super) fn cell(&self, p: [f64; 3]) -> ([usize; 3], [f64; 3]) {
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

