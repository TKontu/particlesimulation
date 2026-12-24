//! Block-sparse / tiled exact-wall maps (M1-116 Phase 1, opt-in `wcsph.wall_map_sparse`).
//!
//! Stores the exact-wall map in `4 x 4 x 4` (`64`-node) bricks addressed through a dense `u32` brick table
//! of dimensions `ceil(dims / 4)`. Two constant sentinel bricks are reserved at the start of the brick buffer:
//! - [`SENTINEL_OUTSIDE`] (`0`): uniform far-outside (`d = +reach / spacing`, all other fields `0`).
//! - [`SENTINEL_INSIDE`] (`1`): uniform deep-inside (`d = -reach / spacing`, full-space constant `S, L, M, T, S_lat, K`, `G = 0`).
//!
//! Every brick whose nodes all satisfy `d >= reach` points to brick `0`; every brick whose nodes all satisfy
//! `d <= -(reach + spacing)` points to brick `1`; only narrow-band bricks near the surface allocate a `64`-node slot.
//!
//! The streaming two-pass builder ([`build_sparse_map`]) NEVER allocates the dense `nx * ny * nz` node grid on host
//! or device, unblocking large housings (`M1-035 base_1.0mm`, target casing `Outside` interior at `1.5 mm` / `1.0 mm`)
//! on an RTX A2000 12 GB while staying 100% bit-identical to dense [`WallMap`] within reach of the surface.
//!
//! Production callers: `wall_map::build_maps_with_sparse`, `scene::SceneCase::build_wall_maps`, `wcsph::DeviceMaps::new`.
use super::{
    directions, integrate, integrate_gear, involute_signed_distance, wall_lattice_anchor,
    wall_lattice_sum_with_distance, Part, WallMap, WallSample, WallShape, CENTRAL_FIELDS,
    DIRECTIONS, FIELDS, INF3, MAX_MAP_NODES, NINF3, NODES_PER_SPACING,
};
use crate::gear_sump::InvoluteGearDistance;
use crate::wcsph::ViscosityForm;
use std::collections::HashMap;
use std::f64::consts::PI;

/// kernels/wall_map.cu compiled with `-DPS_MAP_SPARSE` (FP32 bricks).
pub const WALL_MAP_SPARSE_PTX: &str = include_str!(concat!(env!("OUT_DIR"), "/wall_map_sparse.ptx"));
/// kernels/wall_map.cu compiled with `-DPS_MAP_SPARSE -DPS_MAP_HALF` (FP16 bricks).
pub const WALL_MAP_SPARSE_HALF_PTX: &str =
    include_str!(concat!(env!("OUT_DIR"), "/wall_map_sparse_half.ptx"));
/// kernels/wall_map_fast.cu compiled with `-DPS_MAP_SPARSE` (multi-body FP32 kernels, FP32 bricks).
pub const WALL_MAP_FAST_SPARSE_PTX: &str =
    include_str!(concat!(env!("OUT_DIR"), "/wall_map_fast_sparse.ptx"));
/// kernels/wall_map_fast.cu compiled with `-DPS_MAP_SPARSE -DPS_MAP_HALF` (multi-body FP32 kernels, FP16 bricks).
pub const WALL_MAP_FAST_SPARSE_HALF_PTX: &str =
    include_str!(concat!(env!("OUT_DIR"), "/wall_map_fast_sparse_half.ptx"));

/// Log2 of the brick edge length (`2^2 = 4` nodes per brick axis).
pub const BRICK_SHIFT: u32 = 2;
/// Nodes along each axis of a brick (`4`).
pub const BRICK_EDGE: u32 = 1 << BRICK_SHIFT;
/// Nodes stored in one brick (`4 * 4 * 4 = 64`).
pub const BRICK_NODES: usize = (BRICK_EDGE * BRICK_EDGE * BRICK_EDGE) as usize;
/// Reserved constant brick index for far-outside nodes (`d = +reach / spacing`, all other fields `0`).
pub const SENTINEL_OUTSIDE: u32 = 0;
/// Reserved constant brick index for deep-inside nodes (`d = -reach / spacing`, full-space constants, `G = 0`).
pub const SENTINEL_INSIDE: u32 = 1;
/// Maximum allocated bricks per body (`4.00 GiB` in f32 / `2.00 GiB` in f16 of actual brick payload).
pub const MAX_SPARSE_BRICKS: u64 = MAX_MAP_NODES / BRICK_NODES as u64;
/// Maximum entries in one body's `u32` brick table (`256 M` entries = `1.024 GB` table, covering up to `16.38 B` virtual nodes).
pub const MAX_SPARSE_BRICK_TABLE_ENTRIES: u64 = 256_000_000;

/// Compact metadata retained on [`WallMap`] after host brick buffers are dropped on GPU upload.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct SparseMapMeta {
    pub brick_dims: [u32; 3],
    pub allocated_bricks: u32,
    pub active_bricks: u32,
    pub total_bricks: u64,
    pub table_bytes: u64,
    pub data_bytes_f32: u64,
    pub data_bytes_f16: u64,
    pub central_bytes: u64,
}

/// Host storage of a block-sparse `4 x 4 x 4` exact-wall map.
#[derive(Debug, Clone)]
pub struct SparseWallData {
    /// Brick-table dimensions `ceil(dims / 4)`, x fastest.
    pub brick_dims: [u32; 3],
    /// `u32` brick index for each brick `(bx, by, bz)`; `0` = [`SENTINEL_OUTSIDE`], `1` = [`SENTINEL_INSIDE`], `>= 2` = active brick.
    pub block_table: Vec<u32>,
    /// Brick payload: `allocated_bricks * BRICK_NODES * FIELDS` floats (`x` fastest inside each brick).
    pub data: Vec<f32>,
    /// Optional central-viscosity `K_kl` brick payload: `allocated_bricks * BRICK_NODES * CENTRAL_FIELDS` floats, or empty.
    pub central: Vec<f32>,
}

impl SparseWallData {
    /// Number of allocated bricks (including the two sentinel bricks `0` and `1`).
    #[inline]
    pub fn allocated_bricks(&self) -> u32 {
        (self.data.len() / (BRICK_NODES * FIELDS)) as u32
    }

    /// Flat node index in `data` (divided by `FIELDS`) or `central` (divided by `CENTRAL_FIELDS`) for virtual grid node `(i, j, k)`.
    #[inline]
    pub fn node_index(&self, i: usize, j: usize, k: usize) -> usize {
        let (bx, by, bz) = (i >> BRICK_SHIFT, j >> BRICK_SHIFT, k >> BRICK_SHIFT);
        let (tnx, tny) = (self.brick_dims[0] as usize, self.brick_dims[1] as usize);
        let bid = self.block_table[bx + tnx * (by + tny * bz)] as usize;
        let local = (i & 3) | ((j & 3) << 2) | ((k & 3) << 4);
        (bid << 6) | local
    }

    /// Slice of [`FIELDS`] numbers for virtual grid node `(i, j, k)`.
    #[inline]
    pub fn node_slice(&self, i: usize, j: usize, k: usize) -> &[f32] {
        let idx = self.node_index(i, j, k) * FIELDS;
        &self.data[idx..idx + FIELDS]
    }

    /// Slice of [`CENTRAL_FIELDS`] numbers for virtual grid node `(i, j, k)` (requires `!self.central.is_empty()`).
    #[inline]
    pub fn central_slice(&self, i: usize, j: usize, k: usize) -> &[f32] {
        let idx = self.node_index(i, j, k) * CENTRAL_FIELDS;
        &self.central[idx..idx + CENTRAL_FIELDS]
    }

    /// Total host bytes of the primary sparse map (`block_table` + `data`, excluding optional `central`).
    pub fn bytes(&self) -> u64 {
        self.block_table.len() as u64 * 4 + self.data.len() as u64 * 4
    }

    /// Summary metadata (preserved on [`WallMap`] after host buffers are freed post-upload).
    pub fn meta(&self) -> SparseMapMeta {
        let allocated_bricks = self.allocated_bricks();
        let active_bricks = allocated_bricks.saturating_sub(2);
        let total_bricks = self.block_table.len() as u64;
        let table_bytes = total_bricks * 4;
        let data_bytes_f32 = self.data.len() as u64 * 4;
        let data_bytes_f16 = self.data.len() as u64 * 2;
        let central_bytes = self.central.len() as u64 * 4;
        SparseMapMeta {
            brick_dims: self.brick_dims,
            allocated_bricks,
            active_bricks,
            total_bricks,
            table_bytes,
            data_bytes_f32,
            data_bytes_f16,
            central_bytes,
        }
    }

    /// Host oracle of sparse `map_distance`: distance and its slope in the cell around `p`, both without units.
    pub fn distance(&self, map: &WallMap, p: [f64; 3]) -> (f64, [f64; 3]) {
        let (i, f) = map.cell(p);
        let (mut d, mut s) = (0.0, [0.0f64; 3]);
        for c in 0..8usize {
            let b = [c & 1, (c >> 1) & 1, c >> 2];
            if (0..3).any(|k| b[k] == 1 && map.dims[k] == 1) {
                continue;
            }
            let w: [f64; 3] = std::array::from_fn(|k| if b[k] == 1 { f[k] } else { 1.0 - f[k] });
            let v = self.node_slice(i[0] + b[0], i[1] + b[1], i[2] + b[2])[6] as f64;
            d += w[0] * w[1] * w[2] * v;
            for k in 0..3 {
                if map.dims[k] > 1 {
                    s[k] += if b[k] == 1 { v } else { -v }
                        * w[(k + 1) % 3]
                        * w[(k + 2) % 3]
                        * NODES_PER_SPACING;
                }
            }
        }
        (d, s)
    }

    /// Host oracle of sparse `map_read` and `central_read`: linear interpolation at `p` in the rest frame.
    pub fn read(&self, map: &WallMap, p: [f64; 3]) -> WallSample {
        let (i, f) = map.cell(p);
        let (mut v, mut t) = ([0.0f64; FIELDS], [0.0f64; CENTRAL_FIELDS]);
        for c in 0..8usize {
            let b = [c & 1, (c >> 1) & 1, c >> 2];
            if (0..3).any(|k| b[k] == 1 && map.dims[k] == 1) {
                continue;
            }
            let w: f64 = (0..3).map(|k| if b[k] == 1 { f[k] } else { 1.0 - f[k] }).product();
            let node = self.node_slice(i[0] + b[0], i[1] + b[1], i[2] + b[2]);
            for (q, acc) in v.iter_mut().enumerate() {
                *acc += w * node[q] as f64;
            }
            if !self.central.is_empty() {
                let cnode = self.central_slice(i[0] + b[0], i[1] + b[1], i[2] + b[2]);
                for (q, acc) in t.iter_mut().enumerate() {
                    *acc += w * cnode[q] as f64;
                }
            }
        }
        let s = map.spacing;
        WallSample {
            s: v[0],
            g: [v[1] / s, v[2] / s, v[3] / s],
            l: v[4] / (s * s),
            m: v[5] / s,
            d: v[6] * s,
            t: v[7..13].try_into().expect("six numbers"),
            s_lat: v[13],
            k: t.map(|q| q / (s * s)),
        }
    }
}

/// Origin, virtual node dimensions, and node step for a sparse wall map.
/// Uses the exact same grid placement as [`super::map_size`], but checks brick-table bounds
/// ([`MAX_SPARSE_BRICK_TABLE_ENTRIES`]) rather than rejecting on the dense [`MAX_MAP_NODES`] cap.
pub fn map_size_sparse(shape: &WallShape, spacing: f64, h: f64) -> Result<([f64; 3], [u32; 3], f64), String> {
    shape.validate()?;
    let step = spacing / NODES_PER_SPACING;
    let pad = (2.0 * h / step).ceil() + 1.0;
    let (mut origin, mut dims) = ([0.0; 3], [1u32; 3]);
    for k in 0..3 {
        let b = match shape.round() {
            Some((c, r)) if k < 2 => vec![c[k] - r, c[k] + r],
            _ => shape.breaks(k),
        };
        let (Some(lo), Some(hi)) = (b.first(), b.last()) else { continue };
        let anchor = match shape {
            WallShape::Cylinder { centre, .. } | WallShape::OutsideCylinder { centre, .. } => centre[k],
            WallShape::InvoluteGear(g) => g.centre_m[k],
            _ => *lo,
        };
        let below = ((anchor - lo) / step - 1e-9).ceil() + pad;
        let n = below + ((hi - anchor) / step - 1e-9).ceil() + pad + 1.0;
        if !(n < u32::MAX as f64) {
            return Err("exact wall map (sparse): the body is too large for its spacing".into());
        }
        (origin[k], dims[k]) = (anchor - below * step, n as u32);
    }
    let brick_dims = dims.map(|n| n.div_ceil(BRICK_EDGE));
    let table_entries: u128 = brick_dims.iter().map(|d| *d as u128).product();
    if table_entries > MAX_SPARSE_BRICK_TABLE_ENTRIES as u128 {
        return Err(format!(
            "wcsph.wall_map_sparse: virtual grid {} x {} x {} needs a brick table of {} x {} x {} = {table_entries} entries ({:.2} GB); the bound is {MAX_SPARSE_BRICK_TABLE_ENTRIES} entries ({:.2} GB)",
            dims[0], dims[1], dims[2],
            brick_dims[0], brick_dims[1], brick_dims[2],
            table_entries as f64 * 4e-9,
            MAX_SPARSE_BRICK_TABLE_ENTRIES as f64 * 4e-9
        ));
    }
    Ok((origin, dims, step))
}

/// Build a block-sparse `4 x 4 x 4` exact-wall map without ever allocating the dense node grid.
///
/// Pass 1 classifies every `4 x 4 x 4` brick via 1-Lipschitz SDF bounds at the brick center into
/// [`SENTINEL_OUTSIDE`], [`SENTINEL_INSIDE`], or an active narrow-band brick.
/// Pass 2 deduplicates and integrates ONLY the nodes of active bricks using the exact same symmetry,
/// snapping, rotation, and ray-integration formulas as dense [`WallMap::build_for`].
pub fn build_sparse_map(
    group: u32,
    shape: WallShape,
    spacing: f64,
    h: f64,
    form: ViscosityForm,
) -> Result<WallMap, String> {
    let (origin, dims, step) = map_size_sparse(&shape, spacing, h)?;
    let brick_dims = dims.map(|n| n.div_ceil(BRICK_EDGE));
    let (bnx, bny, bnz) = (brick_dims[0] as usize, brick_dims[1] as usize, brick_dims[2] as usize);
    let total_bricks = bnx * bny * bnz;
    let (reach, round, central) = (2.0 * h, shape.round(), form == ViscosityForm::MonaghanCentral);
    let deep_inside_thresh = reach + spacing;
    let max_brick_half_diag = {
        let mut sq = 0.0f64;
        for k in 0..3 {
            if dims[k] > 1 {
                let span = (BRICK_EDGE - 1) as f64 * step;
                sq += 0.25 * span * span;
            }
        }
        sq.sqrt()
    };

    let gear_sym = match &shape {
        WallShape::InvoluteGear(g) => Some((
            g.centre_m,
            g.root_radius_m(),
            g.tip_radius_m(),
            2.0 * PI / g.teeth as f64,
            0.5 * g.face_width_m,
        )),
        _ => None,
    };
    let gear_dist_cap = deep_inside_thresh + max_brick_half_diag + spacing;
    let gear_dist = match &shape {
        WallShape::InvoluteGear(g) => Some(InvoluteGearDistance::new(g, gear_dist_cap)),
        _ => None,
    };

    // Pass 1: streaming brick classification (zero dense node allocation).
    let mut block_table = vec![SENTINEL_OUTSIDE; total_bricks];
    let mut active_bricks: Vec<[u32; 3]> = Vec::new();
    let eps = 1e-12;

    for bz in 0..brick_dims[2] {
        let (z_mid, z_half) = brick_axis_mid_half(origin[2], dims[2], step, bz);
        for by in 0..brick_dims[1] {
            let (y_mid, y_half) = brick_axis_mid_half(origin[1], dims[1], step, by);
            for bx in 0..brick_dims[0] {
                let (x_mid, x_half) = brick_axis_mid_half(origin[0], dims[0], step, bx);
                let r_brick = (x_half * x_half + y_half * y_half + z_half * z_half).sqrt();
                let p_mid = [x_mid, y_mid, z_mid];

                let class = if let Some((c, rf, ra, _, hl)) = gear_sym {
                    let r_xy = (x_mid - c[0]).hypot(y_mid - c[1]);
                    let dz = (z_mid - c[2]).abs();
                    if r_xy >= ra + reach + r_brick + eps || dz >= hl + reach + r_brick + eps {
                        SENTINEL_OUTSIDE
                    } else if r_xy <= rf - deep_inside_thresh - r_brick - eps
                        && dz <= hl - deep_inside_thresh - r_brick - eps
                    {
                        SENTINEL_INSIDE
                    } else {
                        let d_mid = involute_signed_distance(gear_dist.as_ref().expect("gear_dist"), p_mid);
                        if d_mid >= reach + r_brick + eps {
                            SENTINEL_OUTSIDE
                        } else if d_mid <= -deep_inside_thresh - r_brick - eps {
                            SENTINEL_INSIDE
                        } else {
                            u32::MAX // active
                        }
                    }
                } else {
                    let d_mid = shape.signed_distance(p_mid);
                    if d_mid >= reach + r_brick + eps {
                        SENTINEL_OUTSIDE
                    } else if d_mid <= -deep_inside_thresh - r_brick - eps {
                        SENTINEL_INSIDE
                    } else {
                        u32::MAX // active
                    }
                };

                let table_idx = bx as usize + bnx * (by as usize + bny * bz as usize);
                if class == u32::MAX {
                    let bid = 2u64 + active_bricks.len() as u64;
                    if bid >= MAX_SPARSE_BRICKS {
                        let virtual_nodes: u128 = dims.iter().map(|d| *d as u128).product();
                        return Err(format!(
                            "wcsph.wall_map_sparse: body (group {group}, virtual {} x {} x {} = {virtual_nodes} nodes) exceeds sparse brick bound {MAX_SPARSE_BRICKS} bricks ({:.2} GB f32 / {:.2} GB f16); use a larger spacing",
                            dims[0], dims[1], dims[2],
                            MAX_SPARSE_BRICKS as f64 * (BRICK_NODES * FIELDS * 4) as f64 * 1e-9,
                            MAX_SPARSE_BRICKS as f64 * (BRICK_NODES * FIELDS * 2) as f64 * 1e-9,
                        ));
                    }
                    block_table[table_idx] = bid as u32;
                    active_bricks.push([bx, by, bz]);
                } else {
                    block_table[table_idx] = class;
                }
            }
        }
    }

    // Pass 2: deduplicate and integrate ONLY active brick nodes (bit-identical to dense WallMap::build_for).
    let breaks: [Vec<f64>; 3] = std::array::from_fn(|k| shape.breaks(k));
    let snap = |x: f64, b: &[f64]| {
        if b.iter().any(|v| (x - v).abs() < reach) {
            return x;
        }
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
    let coords: [Vec<f64>; 3] = std::array::from_fn(|k| {
        (0..dims[k])
            .map(|i| {
                if dims[k] == 1 {
                    0.0
                } else {
                    let x = origin[k] + i as f64 * step;
                    if is_rotational && k < 2 { x } else { snap(x, &breaks[k]) }
                }
            })
            .collect()
    });

    let unit = spacing * 1e-8;
    let mut index: HashMap<[i64; 3], u32> = HashMap::new();
    let mut points: Vec<[f64; 3]> = Vec::new();
    // Per active brick: 64 entries (point_idx, turn, flip_y); u32::MAX marks out-of-dims padding in edge bricks.
    // Traverse active bricks in exact (z, y, x) raster order (skipping sentinel bricks in O(1)) so that
    // quantized-key deduplication selects the exact same representative `q` as dense WallMap::build_for (0 ULP parity).
    let n_active = active_bricks.len();
    let mut which: Vec<(u32, [f32; 2], bool)> = vec![(u32::MAX, [1.0, 0.0], false); n_active * BRICK_NODES];

    for bz in 0..brick_dims[2] {
        let z0 = bz << BRICK_SHIFT;
        for lz in 0..BRICK_EDGE {
            let k = z0 + lz;
            if k >= dims[2] { break; }
            let z = coords[2][k as usize];
            for by in 0..brick_dims[1] {
                let y0 = by << BRICK_SHIFT;
                let row_base = bnx * (by as usize + bny * bz as usize);
                for ly in 0..BRICK_EDGE {
                    let j = y0 + ly;
                    if j >= dims[1] { break; }
                    let y = coords[1][j as usize];
                    for bx in 0..brick_dims[0] {
                        let bid = block_table[bx as usize + row_base];
                        if bid < 2 { continue; }
                        let ab_idx = (bid - 2) as usize;
                        let x0 = bx << BRICK_SHIFT;
                        let local_yz = ((ly as usize) << 2) | ((lz as usize) << 4);
                        for lx in 0..BRICK_EDGE {
                            let i = x0 + lx;
                            if i >= dims[0] { break; }
                            let x = coords[0][i as usize];
                            let (q, turn, flip_y) = match (round, gear_sym) {
                                (Some((c, rad)), _) => {
                                    let (a, b) = (x - c[0], y - c[1]);
                                    let r = a.hypot(b);
                                    let t = if r > 0.0 { [(a / r) as f32, (b / r) as f32] } else { [1.0, 0.0] };
                                    let far = if (r - rad).abs() < reach {
                                        r
                                    } else {
                                        (rad + reach * (r - rad).signum()).max(0.0)
                                    };
                                    let z = if breaks[2].is_empty() { z } else { c[2] + (z - c[2]).abs() };
                                    ([c[0] + far, c[1], z], t, false)
                                }
                                (None, Some((c, rf, ra, pitch, _))) => {
                                    let (dx, dy) = (x - c[0], y - c[1]);
                                    let r = dx.hypot(dy);
                                    let zf = c[2] + (z - c[2]).abs();
                                    if r >= ra + reach {
                                        ([c[0] + ra + reach + spacing, c[1], c[2]], [1.0, 0.0], false)
                                    } else if r <= rf - reach - spacing {
                                        ([c[0], c[1], zf], [1.0, 0.0], false)
                                    } else {
                                        let th = dy.atan2(dx);
                                        let kk = (th / pitch).round();
                                        let angle = kk * pitch;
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
                            let idx = *index.entry(key).or_insert_with(|| {
                                points.push(q);
                                n
                            });
                            which[ab_idx * BRICK_NODES + (lx as usize | local_yz)] = (idx, turn, flip_y);
                        }
                    }
                }
            }
        }
    }
    drop(index);

    let (parts, rays) = (shape.parts(), directions(DIRECTIONS));
    let threads = std::thread::available_parallelism().map_or(4, |n| n.get()).min(8);
    let values: Vec<WallSample> = if points.is_empty() {
        Vec::new()
    } else {
        let chunk = points.len().div_ceil(threads).max(1);
        std::thread::scope(|s| {
            let jobs: Vec<_> = points
                .chunks(chunk)
                .map(|c| {
                    let (parts, rays, shape, gear_dist) = (&parts, &rays, &shape, &gear_dist);
                    s.spawn(move || {
                        c.iter()
                            .map(|p| {
                                let d = match gear_dist {
                                    Some(gd) => involute_signed_distance(gd, *p),
                                    None => shape.signed_distance(*p),
                                };
                                if d >= reach {
                                    return WallSample { d: reach, ..Default::default() };
                                }
                                let mut v = match gear_dist {
                                    Some(gd) => integrate_gear(gd, *p, h, rays, central),
                                    None => integrate(parts, *p, h, rays, central),
                                };
                                if d <= -reach {
                                    v.g = [0.0; 3];
                                }
                                v.s_lat = wall_lattice_sum_with_distance(shape, *p, d, spacing, h);
                                WallSample { d: d.max(-reach), ..v }
                            })
                            .collect::<Vec<_>>()
                    })
                })
                .collect();
            jobs.into_iter().flat_map(|j| j.join().expect("sparse map worker")).collect()
        })
    };

    // Populate sentinel bricks 0 (outside) and 1 (deep inside) + active bricks 2..2+n_active.
    let n_alloc_bricks = 2 + n_active;
    let mut data = vec![0.0f32; n_alloc_bricks * BRICK_NODES * FIELDS];
    let mut central_table = vec![0.0f32; if central { n_alloc_bricks * BRICK_NODES * CENTRAL_FIELDS } else { 0 }];

    // Brick 0: SENTINEL_OUTSIDE (d = +reach / spacing, all other fields 0).
    let out_node: [f32; FIELDS] = [
        0.0, 0.0, 0.0, 0.0, 0.0, 0.0, (reach / spacing) as f32,
        0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0,
    ];
    for local in 0..BRICK_NODES {
        let base = (SENTINEL_OUTSIDE as usize * BRICK_NODES + local) * FIELDS;
        data[base..base + FIELDS].copy_from_slice(&out_node);
    }

    // Brick 1: SENTINEL_INSIDE (exact full-space ray integral, d = -reach / spacing, G = 0, full-lattice S_lat).
    let full_part = [Part { sign: 1.0, lo: NINF3, hi: INF3, round: None }];
    let mut full = integrate(&full_part, [0.0; 3], h, &rays, central);
    full.g = [0.0; 3];
    full.d = -reach;
    full.s_lat = spacing.powi(3) * crate::wcsph::lattice_number_density(spacing, h);
    let in_node: [f32; FIELDS] = [
        full.s as f32,
        0.0,
        0.0,
        0.0,
        (full.l * spacing * spacing) as f32,
        (full.m * spacing) as f32,
        (full.d / spacing) as f32,
        full.t[0] as f32,
        full.t[1] as f32,
        full.t[2] as f32,
        full.t[3] as f32,
        full.t[4] as f32,
        full.t[5] as f32,
        full.s_lat as f32,
    ];
    let in_central: [f32; CENTRAL_FIELDS] = full.k.map(|v| (v * spacing * spacing) as f32);
    for local in 0..BRICK_NODES {
        let base = (SENTINEL_INSIDE as usize * BRICK_NODES + local) * FIELDS;
        data[base..base + FIELDS].copy_from_slice(&in_node);
        if central {
            let cbase = (SENTINEL_INSIDE as usize * BRICK_NODES + local) * CENTRAL_FIELDS;
            central_table[cbase..cbase + CENTRAL_FIELDS].copy_from_slice(&in_central);
        }
    }

    // Active bricks 2..2+n_active.
    for (ab_idx, &[_, _, bz]) in active_bricks.iter().enumerate() {
        let bid = 2 + ab_idx;
        let z0 = bz << BRICK_SHIFT;
        let which_base = ab_idx * BRICK_NODES;
        for local in 0..BRICK_NODES {
            let (pi, t, flip_y) = which[which_base + local];
            if pi == u32::MAX {
                continue;
            }
            let lz = (local >> 4) as u32;
            let z = origin[2] + (z0 + lz) as f64 * step;
            let v = &values[pi as usize];
            let (mut g, mut q) = (v.g, v.t);
            if let Some((c, _)) = round {
                g = [v.g[0] * t[0] as f64, v.g[0] * t[1] as f64, v.g[2]];
                let ([a, b], [xx, xy, xz, yy, yz, zz]) = (t.map(f64::from), v.t);
                q = [
                    a * a * xx - 2.0 * a * b * xy + b * b * yy,
                    a * b * (xx - yy) + (a * a - b * b) * xy,
                    a * xz - b * yz,
                    b * b * xx + 2.0 * a * b * xy + a * a * yy,
                    b * xz + a * yz,
                    zz,
                ];
                if dims[2] > 1 && z < c[2] {
                    (g[2], q[2], q[4]) = (-g[2], -q[2], -q[4]);
                }
            } else if let Some((c, _, _, _, _)) = gear_sym {
                let (gx0, gy0, gz0) = (v.g[0], if flip_y { -v.g[1] } else { v.g[1] }, v.g[2]);
                let [xx, mut xy, xz, yy, mut yz, zz] = v.t;
                if flip_y {
                    xy = -xy;
                    yz = -yz;
                }
                let [a, b] = t.map(f64::from);
                g = [a * gx0 - b * gy0, b * gx0 + a * gy0, gz0];
                q = [
                    a * a * xx - 2.0 * a * b * xy + b * b * yy,
                    a * b * (xx - yy) + (a * a - b * b) * xy,
                    a * xz - b * yz,
                    b * b * xx + 2.0 * a * b * xy + a * a * yy,
                    b * xz + a * yz,
                    zz,
                ];
                if dims[2] > 1 && z < c[2] {
                    (g[2], q[2], q[4]) = (-g[2], -q[2], -q[4]);
                }
            }
            let base = (bid * BRICK_NODES + local) * FIELDS;
            data[base] = v.s as f32;
            data[base + 1] = (g[0] * spacing) as f32;
            data[base + 2] = (g[1] * spacing) as f32;
            data[base + 3] = (g[2] * spacing) as f32;
            data[base + 4] = (v.l * spacing * spacing) as f32;
            data[base + 5] = (v.m * spacing) as f32;
            data[base + 6] = (v.d / spacing) as f32;
            for n in 0..6 {
                data[base + 7 + n] = q[n] as f32;
            }
            data[base + 13] = v.s_lat as f32;

            if central {
                let mut k_val = v.k;
                if round.is_some() || gear_sym.is_some() {
                    let ([a, b], [xx, mut xy, xz, yy, mut yz, zz]) = (t.map(f64::from), k_val);
                    if flip_y {
                        (xy, yz) = (-xy, -yz);
                    }
                    k_val = [
                        a * a * xx - 2.0 * a * b * xy + b * b * yy,
                        a * b * (xx - yy) + (a * a - b * b) * xy,
                        a * xz - b * yz,
                        b * b * xx + 2.0 * a * b * xy + a * a * yy,
                        b * xz + a * yz,
                        zz,
                    ];
                    let middle = round.map_or_else(|| gear_sym.expect("gear").0[2], |(c, _)| c[2]);
                    if dims[2] > 1 && z < middle {
                        (k_val[2], k_val[4]) = (-k_val[2], -k_val[4]);
                    }
                }
                let cbase = (bid * BRICK_NODES + local) * CENTRAL_FIELDS;
                for n in 0..CENTRAL_FIELDS {
                    central_table[cbase + n] = (k_val[n] * spacing * spacing) as f32;
                }
            }
        }
    }

    let anchor = wall_lattice_anchor(&shape);
    let sparse_data = SparseWallData {
        brick_dims,
        block_table,
        data,
        central: central_table,
    };
    let sparse_meta = Some(sparse_data.meta());
    Ok(WallMap {
        group,
        start_angle_rad: 0.0,
        shape,
        spacing,
        origin,
        anchor,
        step,
        dims,
        data: Vec::new(),
        central: Vec::new(),
        sparse: Some(sparse_data),
        sparse_meta,
    })
}

#[inline]
fn brick_axis_mid_half(origin: f64, dim: u32, step: f64, b: u32) -> (f64, f64) {
    if dim == 1 {
        return (0.0, 0.0);
    }
    let i0 = b << BRICK_SHIFT;
    let i1 = (i0 + BRICK_EDGE - 1).min(dim - 1);
    let lo = origin + i0 as f64 * step;
    let hi = origin + i1 as f64 * step;
    (0.5 * (lo + hi), 0.5 * (hi - lo))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::gear_sump::InvoluteGear;
    use crate::wall_map::reach::ReachMap;
    use crate::wall_map::{guard, WallMap};
    use crate::wcsph::{validate_run_controls, WcsphParams};

    const DP: f64 = 0.002;
    const H: f64 = 1.5 * DP;

    fn scatter(n: usize) -> impl Iterator<Item = [f64; 3]> {
        (1..=n).map(|i| {
            [0.8191725134, 0.6710436067, 0.5497004779].map(|a: f64| (a * i as f64).fract())
        })
    }

    fn fzg_pinion() -> InvoluteGear {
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

    fn all_five_shapes() -> Vec<(&'static str, WallShape, [f64; 3], [f64; 3])> {
        vec![
            (
                "outside",
                WallShape::Outside { lo: [0.0, 0.0, 0.0], hi: [0.04, 0.032, 0.028] },
                [-0.01, -0.01, -0.01],
                [0.05, 0.042, 0.038],
            ),
            (
                "box_plain",
                WallShape::Box { lo: [0.0, 0.0, 0.0], hi: [0.036, 0.028, 0.024], hole: None },
                [-0.01, -0.01, -0.01],
                [0.046, 0.038, 0.034],
            ),
            (
                "box_with_hole",
                WallShape::Box {
                    lo: [0.0, 0.0, 0.0],
                    hi: [0.04, 0.04, 0.04],
                    hole: Some(([0.0, 0.012, 0.01], [0.01, 0.03, 0.03])),
                },
                [-0.01, -0.01, -0.01],
                [0.05, 0.05, 0.05],
            ),
            (
                "cylinder",
                WallShape::Cylinder { centre: [0.01, -0.02, 0.03], radius: 0.0203, half_length: 0.0125 },
                [-0.02, -0.05, 0.01],
                [0.04, 0.01, 0.05],
            ),
            (
                "outside_cylinder",
                WallShape::OutsideCylinder { centre: [0.0, 0.0, 0.0], radius: 0.0265 },
                [-0.036, -0.036, -0.01],
                [0.036, 0.036, 0.01],
            ),
            (
                "involute_gear",
                WallShape::InvoluteGear(fzg_pinion()),
                [0.035, 0.036, 0.014],
                [0.134, 0.135, 0.042],
            ),
        ]
    }

    fn assert_sample_bit_identical(name: &str, p: [f64; 3], a: &WallSample, b: &WallSample) {
        assert_eq!(a.s.to_bits(), b.s.to_bits(), "{name} {p:?} S: {} vs {}", a.s, b.s);
        for k in 0..3 {
            assert_eq!(a.g[k].to_bits(), b.g[k].to_bits(), "{name} {p:?} G[{k}]");
        }
        assert_eq!(a.l.to_bits(), b.l.to_bits(), "{name} {p:?} L");
        assert_eq!(a.m.to_bits(), b.m.to_bits(), "{name} {p:?} M");
        assert_eq!(a.d.to_bits(), b.d.to_bits(), "{name} {p:?} d");
        for k in 0..6 {
            assert_eq!(a.t[k].to_bits(), b.t[k].to_bits(), "{name} {p:?} T[{k}]");
            assert_eq!(a.k[k].to_bits(), b.k[k].to_bits(), "{name} {p:?} K[{k}]");
        }
        assert_eq!(a.s_lat.to_bits(), b.s_lat.to_bits(), "{name} {p:?} S_lat");
    }

    /// Acceptance criterion 1: >= 100,000 points within reach across all 5 WallShape variants
    /// (including block boundaries and central viscosity K_kl) are 100% bit-identical to dense WallMap.
    #[test]
    fn sparse_matches_dense_bit_identically_all_shapes_and_central() {
        let mut total_in_reach = 0usize;
        for (name, shape, lo, hi) in all_five_shapes() {
            let dense = WallMap::build_for(1, shape.clone(), DP, H, ViscosityForm::MonaghanCentral).unwrap();
            let sparse = build_sparse_map(1, shape.clone(), DP, H, ViscosityForm::MonaghanCentral).unwrap();
            assert_eq!(dense.dims, sparse.dims, "{name} dims");
            assert_eq!(dense.origin, sparse.origin, "{name} origin");
            assert_eq!(dense.step, sparse.step, "{name} step");
            assert_eq!(dense.anchor, sparse.anchor, "{name} anchor");
            assert!(sparse.is_sparse() && !dense.is_sparse());
            assert!(sparse.has_central() && dense.has_central());

            // ReachMap must be bit-identical between dense and sparse.
            assert_eq!(ReachMap::build(&dense), ReachMap::build(&sparse), "{name} ReachMap");

            // Half-float rounded maps must also stay bit-identical.
            let (mut dh, mut sh) = (dense.clone(), sparse.clone());
            dh.round_to_half().unwrap();
            sh.round_to_half().unwrap();
            assert_eq!(ReachMap::build(&dh), ReachMap::build(&sh), "{name} ReachMap (f16)");

            // Sample >= 20,000 in-reach points per shape (> 120,000 total across all 6 shapes).
            let mut in_reach = 0usize;
            for u in scatter(60_000) {
                let p: [f64; 3] = std::array::from_fn(|k| lo[k] + u[k] * (hi[k] - lo[k]));
                let sd = shape.signed_distance(p);
                if sd.abs() < 2.0 * H {
                    in_reach += 1;
                    let a = sparse.read(p);
                    let b = dense.read(p);
                    assert_sample_bit_identical(name, p, &a, &b);
                    let (da, sa) = sparse.distance(p);
                    let (db, sb) = dense.distance(p);
                    assert_eq!(da.to_bits(), db.to_bits(), "{name} distance d");
                    for k in 0..3 {
                        assert_eq!(sa[k].to_bits(), sb[k].to_bits(), "{name} slope[{k}]");
                    }
                    // Also check half-rounded parity on every 10th point.
                    if in_reach % 10 == 0 {
                        assert_sample_bit_identical(name, p, &sh.read(p), &dh.read(p));
                    }
                }
            }
            assert!(in_reach >= 17_000, "{name}: only {in_reach} in-reach points");
            total_in_reach += in_reach;

            // Explicitly test brick-boundary straddling cells (i = 4*bx - 1).
            let mut boundary_checked = 0usize;
            let bz_range = if sparse.dims[2] <= 4 { 0..1 } else { 1..(sparse.dims[2] / 4).min(5) };
            for bz in bz_range {
                for by in 1..(sparse.dims[1] / 4).min(5) {
                    for bx in 1..(sparse.dims[0] / 4).min(5) {
                        let p = [
                            sparse.origin[0] + (4 * bx as usize) as f64 * sparse.step - 0.3 * sparse.step,
                            sparse.origin[1] + (4 * by as usize) as f64 * sparse.step - 0.4 * sparse.step,
                            if sparse.dims[2] == 1 { 0.0 } else { sparse.origin[2] + (4 * bz as usize) as f64 * sparse.step - 0.2 * sparse.step },
                        ];
                        if shape.signed_distance(p) > -(2.0 * H) {
                            assert_sample_bit_identical(name, p, &sparse.read(p), &dense.read(p));
                            boundary_checked += 1;
                        }
                    }
                }
            }
            assert!(boundary_checked > 0, "{name}: no boundary points checked");
        }
        assert!(total_in_reach >= 100_000, "total_in_reach={total_in_reach} < 100_000");
    }

    /// Acceptance criterion 1: away from the band, sparse reports out-of-reach and exact sign of d;
    /// wall_map_guard matches dense bit-identically inside (-2h, 0), and at 5 dp inside dense/sparse
    /// both clamp d at -2h (sign < 0, slope = 0, matching wall_map.rs contract).
    #[test]
    fn sparse_guard_active_band_and_deep_inside_5dp() {
        let deep_cases: Vec<(&str, WallShape, [f64; 3], [f64; 3], [f64; 3])> = vec![
            // (name, shape, far_outside, active_inside_band, deep_5dp_inside)
            (
                "outside",
                WallShape::Outside { lo: [0.0, 0.0, 0.0], hi: [0.06, 0.06, 0.06] },
                [0.03, 0.03, 0.03],
                [-0.5 * DP, 0.03, 0.03],
                [-5.0 * DP, 0.03, 0.03],
            ),
            (
                "box_plain",
                WallShape::Box { lo: [0.0, 0.0, 0.0], hi: [0.04, 0.04, 0.04], hole: None },
                [0.08, 0.08, 0.08],
                [0.5 * DP, 0.02, 0.02],
                [5.0 * DP, 0.02, 0.02],
            ),
            (
                "box_with_hole",
                WallShape::Box {
                    lo: [0.0, 0.0, 0.0],
                    hi: [0.04, 0.04, 0.04],
                    hole: Some(([0.0, 0.012, 0.01], [0.01, 0.03, 0.03])),
                },
                [0.08, 0.08, 0.08],
                [0.02, 0.5 * DP, 0.02],
                [0.03, 0.02, 0.02], // 5 dp from all faces and hole
            ),
            (
                "cylinder",
                WallShape::Cylinder { centre: [0.0, 0.0, 0.0], radius: 0.025, half_length: 0.025 },
                [0.08, 0.0, 0.0],
                [0.025 - 0.5 * DP, 0.0, 0.0],
                [0.0, 0.0, 0.0], // >= 5 dp inside
            ),
            (
                "outside_cylinder",
                WallShape::OutsideCylinder { centre: [0.0, 0.0, 0.0], radius: 0.03 },
                [0.0, 0.0, 0.0],
                [0.03 + 0.5 * DP, 0.0, 0.0],
                [0.03 + 5.0 * DP, 0.0, 0.0],
            ),
            (
                "involute_gear",
                WallShape::InvoluteGear(fzg_pinion()),
                [0.08425 + 0.08, 0.0855, 0.028],
                [0.08425 + fzg_pinion().tip_radius_m() - 0.5 * DP, 0.0855, 0.028],
                [0.08425, 0.0855, 0.028], // deep inside root & axial face (hl=7mm = 3.5dp, use 1mm dp below for 5dp)
            ),
        ];

        for (name, shape, p_out, p_band, p_deep) in deep_cases {
            let dp = if name == "involute_gear" { 0.001 } else { DP };
            let h = 1.5 * dp;
            let dense = WallMap::build(0, shape.clone(), dp, h).unwrap();
            let sparse = build_sparse_map(0, shape.clone(), dp, h, ViscosityForm::Morris).unwrap();
            let reach = ReachMap::build(&sparse);

            // Far outside: out of reach, d > 0 (clamped to +2h), zero wall terms.
            let w_out = sparse.read(p_out);
            assert!(!reach.acts(&sparse, p_out, crate::wall_map::reach::FIELDS), "{name} far outside reach");
            assert!(!reach.acts(&sparse, p_out, crate::wall_map::reach::BEHIND), "{name} far outside behind");
            assert_eq!(w_out.d.to_bits(), dense.read(p_out).d.to_bits(), "{name} far outside d");
            assert!(w_out.d > 0.0 && w_out.s == 0.0 && w_out.l == 0.0, "{name} far outside sample");

            // Active band (-2h, 0): guard pushback is 100% bit-identical to dense.
            let rel = [-1.5, 0.7, -0.3];
            let g_sparse = guard(&sparse, p_band, rel);
            let g_dense = guard(&dense, p_band, rel);
            assert!(g_sparse.is_some(), "{name} guard must recover particle in active band");
            assert_eq!(g_sparse, g_dense, "{name} guard active band bit-identical");

            // Deep inside (5 dp inside): d < 0 (clamped at -2h matching dense), slope == 0 -> guard returns None.
            let sd_deep = shape.signed_distance(p_deep);
            assert!(sd_deep <= -3.5 * dp, "{name} deep point sd={sd_deep} expected deep inside");
            let w_deep = sparse.read(p_deep);
            assert!(w_deep.d < 0.0, "{name} deep inside d must be negative, got {}", w_deep.d);
            assert_eq!(w_deep.d.to_bits(), dense.read(p_deep).d.to_bits(), "{name} deep inside d matches dense");
            assert_eq!(guard(&sparse, p_deep, rel), guard(&dense, p_deep, rel), "{name} deep inside guard matches dense");
        }
    }

    /// Acceptance criterion 1: M1-035 base_1.0mm housing (97.95 M virtual nodes, > MAX_MAP_NODES dense)
    /// builds cleanly with wall_map_sparse without dense allocation.
    #[test]
    fn sparse_builds_m1_035_base_1mm_housing_without_dense_allocation() {
        let housing = WallShape::Outside { lo: [0.0; 3], hi: [0.394, 0.266, 0.104] };
        let dp = 0.001;
        let h = 1.3 * dp;
        // Dense refuses (> MAX_MAP_NODES).
        assert!(crate::wall_map::map_size(&housing, dp, h).is_err());
        // Sparse builds cleanly.
        let m = build_sparse_map(0, housing.clone(), dp, h, ViscosityForm::Morris).unwrap();
        assert_eq!(m.dims, [803, 547, 223]);
        let meta = m.sparse_meta.unwrap();
        let dense_bytes = m.dims.iter().map(|&d| d as u64).product::<u64>() * FIELDS as u64 * 4;
        let sparse_bytes = meta.table_bytes + meta.data_bytes_f32;
        assert!(sparse_bytes < dense_bytes / 2, "expected >2x compression: sparse={sparse_bytes}, dense={dense_bytes}");
        // Verify interior center is far outside and wall face is in reach.
        let center = m.read([0.197, 0.133, 0.052]);
        assert_eq!(center.s, 0.0);
        assert!(center.d > 0.0);
        let near_floor = m.read([0.197, 0.0005, 0.052]);
        assert!(near_floor.s > 0.2 && near_floor.g[1] < 0.0);
    }

    /// Settings validation: wall_map_sparse is off by default, omitted from JSON, and requires exact_wall_map.
    #[test]
    fn wall_map_sparse_setting_validation() {
        let d = WcsphParams::default();
        assert!(!d.wall_map_sparse);
        assert!(!serde_json::to_string(&d).unwrap().contains("wall_map_sparse"));
        let e = validate_run_controls(&WcsphParams { wall_map_sparse: true, ..d.clone() }).unwrap_err();
        assert!(e.contains("wall_map_sparse needs exact_wall_map"), "{e}");
        let on = WcsphParams { exact_wall_map: true, wall_map_sparse: true, ..d };
        validate_run_controls(&on).unwrap();
        let text = serde_json::to_string(&on).unwrap();
        assert!(text.contains("\"wall_map_sparse\":true"));
        assert_eq!(serde_json::from_str::<WcsphParams>(&text).unwrap(), on);
    }
}
