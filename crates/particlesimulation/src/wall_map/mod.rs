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
use crate::wcsph::ViscosityForm;

pub mod half;
pub mod reach;
pub mod sparse;

mod dense;
mod integrate;
mod physics;
mod shape;

#[cfg(test)]
mod tests;

pub use dense::{map_size, WallMap};
pub use integrate::{exact_sample, times, wall_lattice_anchor, wall_lattice_sum, WallSample};
pub use physics::{
    check_settings, guard, guard_wedge_displacement, ksum_overlap_cap, pinch_weight, wall_load,
    wall_rates, wendland_c2_flat_wall_s, GuardTotals, Oil, WallMotion, CORNER_CONVEX_S_RATIO,
    GUARD_MARGIN, WALL_MODEL,
};
pub use shape::WallShape;

// Internal re-exports shared with `sparse` and `tests` submodules.
use integrate::{directions, integrate, integrate_gear, wall_lattice_sum_with_distance};
use shape::{involute_signed_distance, Part, INF3, NINF3};

pub const WALL_MAP_PTX: &str = include_str!(concat!(env!("OUT_DIR"), "/wall_map.ptx"));
/// Clean multi-body FP32 exact-wall map kernels for dense half-float maps (Decision 0038).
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

