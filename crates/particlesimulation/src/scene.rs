//! Data-driven N-body case (M1-013): a closed box housing, liquid up to a fill level along +y (gravity
//! along −y, as the gear sump), and any number of bodies ([`crate::case::BodySpec`]: gear or cylinder,
//! each optionally rotating about its own z axis). Particles come from [`crate::case::lattice_state`];
//! body k drives wall group k + 1.
//!
//! Production caller: the CLI `run` path (`main.rs`) for a case file with a `"scene"` block
//! (`--init-only` builds the initial state and reports it without a device).
//!
//! The run checks what the schema adds, not physics: every body's wall particles follow its own
//! prescribed rotation (pose error against the host kinematics at the end), no fluid particle is inside a
//! body deeper than one spacing at the end pose, the state stays finite and the fluid count is conserved.
//!
//! Optional `circulation` (M1-050, [`Circulation`]): a window in the face of a fixed box body. Liquid that crosses the
//! window plane inwards is counted and leaves through the particle pool ([`crate::pool::Outlet`]); it comes back through
//! a return that follows the count ([`crate::pool::ReturnFlow`]). Without the block a run is the same as before.
//! With it, oil above the speed limit is taken out and counted instead of stopping the run, up to 1 % of the initial oil (M1-081).
use serde::{Deserialize, Serialize};
use serde_json::json;
use std::f64::consts::PI;

use crate::case::{lattice_state, Boundary, BodySpec, LatticeState, Shape};
use crate::gear_sump::Housing;
use crate::kinematics::RotatingBody;
use crate::neighbours::Domain;
use crate::pool::{DevicePool, LevelGauge, Outlet, Parking, PoolLayout, ReturnFlow, EXCLUDED_LIMIT_PERCENT, EXCLUDED_LOG, PARK_PAD_CELLS};
use crate::saved_state::{self, SavedState, Saver};
use crate::wall_map::WallShape;
use crate::wcsph::{eos_density, Derived, Solver, WallGeometry, WallVelocity, WcsphParams};
use crate::Gpu;

type DynErr = Box<dyn std::error::Error>;

fn is_false(v: &bool) -> bool { !*v }

/// Open window in one face of a fixed box body: a rectangle in the face, `normal` pointing into the body. The wall
/// particles behind it are left out, and liquid crossing it inwards is counted and taken out of the bath.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Window {
    /// Label of the box body.
    pub body: String,
    pub centre_m: [f64; 3],
    pub normal: [f64; 3],
    pub axis_u: [f64; 3],
    /// Half extents along axis_u and normal x axis_u [m].
    pub half_extents_m: [f64; 2],
}

impl Window {
    /// The pool outlet that counts the liquid (nothing is cut on its inflow side).
    pub fn outlet(&self) -> Outlet {
        Outlet { centre_m: self.centre_m, normal: self.normal, axis_u: self.axis_u, half_extents_m: self.half_extents_m, hole_depth_m: 0.0, capture_half_extents_m: None }
    }
    /// The planes that count liquid and take it out: the window, and one spacing behind it the same rectangle widened by one
    /// spacing. The opening between the wall particles is wider than the rectangle by part of a spacing; what slips in there is
    /// counted at the second plane. A particle leaves at the first plane it crosses, so it counts once.
    pub fn outlets(&self, dp: f64) -> Result<Vec<Outlet>, String> {
        let (w, n) = (self.outlet(), self.outlet().frame()?.n);
        let late = Outlet { centre_m: std::array::from_fn(|d| w.centre_m[d] + dp * n[d]), half_extents_m: w.half_extents_m.map(|h| h + dp), ..w.clone() };
        Ok(vec![w, late])
    }
    /// The wall volume cut out behind the window, `depth` deep, as the hole of the outlet seen from inside the body.
    fn cut(&self, depth: f64) -> Outlet { Outlet { normal: self.normal.map(|v| -v), hole_depth_m: depth, ..self.outlet() } }
}

/// Liquid taken out at a window and brought back to the bath (M1-050).
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Circulation {
    pub window: Window,
    /// Absent: the liquid is counted and not returned.
    #[serde(default, rename = "return", skip_serializing_if = "Option::is_none")]
    pub return_flow: Option<ReturnFlow>,
    /// Boxes whose liquid volume over their x-z area gives a level.
    pub gauges: Vec<LevelGauge>,
    /// The count and the gauges are read, and the return is updated, every this many steps.
    pub readback_interval_steps: u32,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SceneCase {
    pub housing: Housing,
    pub bodies: Vec<BodySpec>,
    /// Window with count and return; absent = closed housing, no particle pool.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub circulation: Option<Circulation>,
    /// Liquid level above the housing floor (y) [m].
    pub fill_height_m: f64,
    pub spacing_m: f64,
    pub density_kg_m3: f64,
    pub sound_speed_m_s: f64,
    /// Liquid lattice points closer than clearance_spacings · spacing_m to a solid surface are not filled.
    pub clearance_spacings: f64,
    pub max_particles: u64,
    /// History samples (loads, max |u|) every this many steps.
    pub sample_every_steps: u64,
    /// Opt-in step-averaged `body_loads` across every step in each `sample_every_steps` interval (M1-118).
    /// Default `false` (omitted from JSON; zero behavior or hash change when `false`).
    /// Production caller: [`run_with`].
    #[serde(default, skip_serializing_if = "is_false")]
    pub step_average_body_loads: bool,
    /// Solver controls: gravity_m_s2 acts along −y; end_time_s is the run end.
    pub wcsph: WcsphParams,
}

impl SceneCase {
    pub fn validate(&self) -> Result<(), String> {
        for (n, v) in [("spacing_m", self.spacing_m), ("density_kg_m3", self.density_kg_m3), ("sound_speed_m_s", self.sound_speed_m_s),
                       ("wcsph.end_time_s", self.wcsph.end_time_s), ("wcsph.cfl", self.wcsph.cfl), ("wcsph.h_ratio", self.wcsph.h_ratio),
                       ("wcsph.viscosity_pa_s", self.wcsph.viscosity_pa_s), ("wcsph.viscous_cfl", self.wcsph.viscous_cfl),
                       ("wcsph.gravity_m_s2", self.wcsph.gravity_m_s2)] {
            if !(v.is_finite() && v > 0.0) { return Err(format!("scene.{n} must be finite and > 0 (got {v})")); }
        }
        let h = self.housing.size_m;
        if !h.iter().all(|v| v.is_finite() && *v > 0.0) { return Err("scene.housing.size_m must be positive".into()); }
        if !(self.fill_height_m > 0.0 && self.fill_height_m <= h[1]) { return Err("scene.fill_height_m must lie in (0, housing height]".into()); }
        if !(self.clearance_spacings >= 0.0) { return Err("scene.clearance_spacings must be >= 0".into()); }
        if self.sample_every_steps == 0 { return Err("scene.sample_every_steps must be >= 1".into()); }
        if self.bodies.is_empty() || self.bodies.len() > crate::case::MAX_BODIES {
            return Err(format!("scene.bodies: 1..={} bodies", crate::case::MAX_BODIES));
        }
        let support = 2.0 * self.wcsph.h_ratio * self.spacing_m;
        if (self.wcsph.wall_layers as f64) * self.spacing_m < support - 1e-12 { return Err("scene: wall_layers do not cover the support 2h".into()); }
        for (k, b) in self.bodies.iter().enumerate() {
            b.validate()?;
            if let Shape::Box { .. } = b.shape { self.validate_box(k, support)?; continue; }
            let (c, (r, hz)) = (b.shape.centre(), b.shape.extent());
            if c[0] - r < support || c[0] + r > h[0] - support || c[1] - r < support || c[1] + r > h[1] - support
                || c[2] - hz < support || c[2] + hz > h[2] - support {
                return Err(format!("scene: body {} must stay at least one kernel support ({support} m) inside the housing", b.label));
            }
            // Swept discs (rotation about z) must keep one support of liquid between bodies,
            // except meshing gear pairs whose kinematics and 2D tooth profiles clear cleanly.
            for o in self.bodies[k + 1..].iter().filter(|o| !matches!(o.shape, Shape::Box { .. })) {
                let (co, (ro, _)) = (o.shape.centre(), o.shape.extent());
                if ((c[0] - co[0]).powi(2) + (c[1] - co[1]).powi(2)).sqrt() < r + ro + support {
                    validate_meshing_pair(b, o, support)?;
                }
            }
        }
        crate::cell_order::check(self.wcsph.reorder_every, self.circulation.is_some())?;
        if let Some(c) = &self.circulation { self.validate_circulation(c, support)?; }
        Ok(())
    }

    /// A box lies inside the housing, each side either on the housing wall or one support away from it, and one support
    /// away from every other body.
    fn validate_box(&self, k: usize, support: f64) -> Result<(), String> {
        let (b, tol) = (&self.bodies[k], 1e-9);
        let (lo, hi) = b.shape.bounds();
        for d in 0..3 {
            for gap in [lo[d], self.housing.size_m[d] - hi[d]] {
                if gap.abs() > tol && gap < support - tol {
                    return Err(format!("scene: each side of box {} must lie on the housing wall or at least one kernel support ({support} m) inside it", b.label));
                }
            }
        }
        for (j, o) in self.bodies.iter().enumerate() {
            let (c, (r, _), (olo, ohi)) = (o.shape.centre(), o.shape.extent(), o.shape.bounds());
            let out = |d: usize| (lo[d] - c[d]).max(c[d] - hi[d]).max(0.0);
            let gap = match o.shape {
                _ if j == k => continue,
                Shape::Box { .. } => (0..3).map(|d| (lo[d] - ohi[d]).max(olo[d] - hi[d])).fold(f64::NEG_INFINITY, f64::max),
                _ => out(0).hypot(out(1)) - r,
            };
            if gap < support - tol { return Err(format!("scene: box {} and body {} overlap or are closer than one kernel support", b.label, o.label)); }
        }
        Ok(())
    }

    fn validate_circulation(&self, c: &Circulation, support: f64) -> Result<(), String> {
        let (w, dp, tol) = (&c.window, self.spacing_m, 1e-9);
        w.outlet().validate().map_err(|e| e.replace("outlet", "scene.circulation.window"))?;
        let Some(b) = self.bodies.iter().find(|b| b.label == w.body && matches!(b.shape, Shape::Box { .. })) else {
            return Err(format!("scene.circulation.window.body: no box body is called {}", w.body));
        };
        let (lo, hi) = b.shape.bounds();
        let f = w.outlet().frame()?;
        let Some(axis) = (0..3).find(|&d| (f.n[d].abs() - 1.0).abs() < 1e-12) else { return Err("scene.circulation.window.normal must be along a coordinate axis".into()) };
        let face = if f.n[axis] > 0.0 { lo[axis] } else { hi[axis] };
        if (w.centre_m[axis] - face).abs() > tol { return Err(format!("scene.circulation.window must lie in the face of {} that its normal enters", w.body)); }
        for d in (0..3).filter(|&d| d != axis) {
            let half = f.u[d].abs() * w.half_extents_m[0] + f.v[d].abs() * w.half_extents_m[1];
            if w.centre_m[d] - half < lo[d] + support - tol || w.centre_m[d] + half > hi[d] - support + tol {
                return Err(format!("scene.circulation.window must stay one kernel support ({support} m) inside the edges of its face"));
            }
        }
        if let Some(r) = &c.return_flow {
            r.validate(dp).map_err(|e| format!("scene.circulation.{e}"))?;
            for p in r.emitter().points(dp)? {
                let clear = self.bodies.iter().all(|b| { let s = b.solid(dp); !s.contains(p) && s.distance(p) >= 0.49 * dp });
                if !clear || self.housing.contains_solid(p) || self.housing.interior_distance(p) < 0.49 * dp { return Err("scene.circulation.return: the rectangle must lie inside the housing and outside every body".into()); }
                if p[1] < self.fill_height_m + dp - tol { return Err("scene.circulation.return must lie at least one spacing above the liquid level (it would push particles into the bath)".into()); }
            }
        }
        for g in &c.gauges { g.validate()?; }
        if c.readback_interval_steps == 0 { return Err("scene.circulation.readback_interval_steps must be >= 1".into()); }
        let layers = self.fill_height_m / dp;
        if (layers - layers.round()).abs() > 1e-6 { return Err("scene with circulation: fill_height_m must be a whole number of spacings, or the level is not the stated one".into()); }
        Ok(())
    }

    pub fn motions(&self) -> Vec<RotatingBody> {
        self.bodies.iter().map(|b| b.motion().unwrap_or(RotatingBody { origin_m: b.shape.centre(), axis: [0.0, 0.0, 1.0], omega_rad_s: 0.0, ramp_s: 0.0 })).collect()
    }

    pub fn particle_mass_kg(&self) -> f64 { self.density_kg_m3 * self.spacing_m.powi(3) }

    pub fn speed_scale(&self) -> f64 {
        let tip = self.bodies.iter().map(|b| b.omega_rad_s.unwrap_or(0.0).abs() * b.shape.extent().0).fold(0.0, f64::max);
        (2.0 * self.wcsph.gravity_m_s2 * self.fill_height_m).sqrt().max(tip)
    }

    pub fn initial_state(&self) -> Result<LatticeState, String> {
        self.validate()?;
        let dp = self.spacing_m;
        let nfill = ((self.fill_height_m / dp) * (1.0 + 1e-9)).floor() as i64;
        let bodies: Vec<&dyn Boundary> = self.bodies.iter().map(|b| b as &dyn Boundary).collect();
        let mut st = lattice_state(&self.housing, dp, self.wcsph.wall_layers, self.clearance_spacings * dp, &bodies,
            |p| ((p[1] / dp - 0.5).round() as i64) < nfill)?;
        if let Some(c) = &self.circulation {
            let cut = self.cut_window(&mut st, &c.window)?;
            if cut == 0 { return Err("scene.circulation.window cut no wall particle".into()); }
            // Room for parked pool slots beyond every real particle (crate::pool::Parking).
            st.domain.max[0] += PARK_PAD_CELLS * 2.0 * self.wcsph.h_ratio * dp * (1.0 + 1e-6);
        }
        if self.wcsph.exact_wall_map { // M1-080: no wall particles; the shapes must have a map
            self.wall_shapes()?;
            (st.housing_walls, st.body_walls) = (0, vec![0; self.bodies.len()]);
            st.walls.clear();
            st.groups.clear();
        }
        let total = (st.fluid.len() + st.walls.len()) as u64;
        if total > self.max_particles.min(u32::MAX as u64) {
            return Err(format!("scene needs {total} particles, above max_particles = {}", self.max_particles));
        }
        Ok(st)
    }

    /// Take the wall particles behind the window out of its body; returns their number.
    fn cut_window(&self, st: &mut LatticeState, w: &Window) -> Result<usize, String> {
        let b = self.bodies.iter().position(|b| b.label == w.body).ok_or("scene.circulation.window.body")?;
        let cut = w.cut((self.wcsph.wall_layers + 1) as f64 * self.spacing_m);
        let f = cut.frame()?;
        let first = st.housing_walls + st.body_walls[..b].iter().sum::<usize>();
        let old = first..first + st.body_walls[b];
        let kept: Vec<[f64; 3]> = st.walls[old.clone()].iter().copied().filter(|p| !cut.in_hole(&f, *p)).collect();
        let n = old.len() - kept.len();
        st.body_walls[b] = kept.len();
        st.groups.drain(old.start..old.start + n);
        st.walls.splice(old, kept);
        Ok(n)
    }

    /// The walls without wall particles (M1-080), per wall group: the housing from its last whole spacing on (as its wall particles), then every body, cut
    /// at the housing so that no wall counts twice; the box with the window has the hole of [`Window`]. Legacy `Shape::Gear` is refused; `Shape::InvoluteGear` uses `WallShape::InvoluteGear` (M1-114).
    /// Exact-wall shapes for all walls of the scene, in canonical unrotated rest frames.
    pub fn wall_shapes(&self) -> Result<Vec<(u32, WallShape)>, String> {
        let dp = self.spacing_m;
        let space: [f64; 3] = std::array::from_fn(|d| (self.housing.size_m[d] / dp * (1.0 + 1e-9)).floor() * dp); // as lattice_state
        let mut v = vec![(0, WallShape::Outside { lo: [0.0; 3], hi: space })];
        for (k, b) in self.bodies.iter().enumerate() {
            let cut = |(lo, hi): ([f64; 3], [f64; 3])| -> ([f64; 3], [f64; 3]) { (lo.map(|x| x.max(0.0)), std::array::from_fn(|d| hi[d].min(space[d]))) };
            v.push((k as u32 + 1, match &b.shape {
                Shape::Gear(_) => return Err(format!("wcsph.exact_wall_map: no wall map for the gear {}; gears keep wall particles", b.label)),
                Shape::InvoluteGear(g) => WallShape::InvoluteGear(*g),
                Shape::Cylinder { centre_m, radius_m, length_m } => WallShape::Cylinder { centre: *centre_m, radius: *radius_m, half_length: 0.5 * *length_m },
                Shape::Box { .. } => {
                    let (lo, hi) = cut(b.shape.bounds());
                    let hole = match self.circulation.as_ref().map(|c| &c.window).filter(|w| w.body == b.label) {
                        None => None,
                        Some(w) => {
                            let (f, depth) = (w.outlet().frame()?, (self.wcsph.wall_layers + 1) as f64 * dp);
                            let side = |s: f64| -> [f64; 3] { std::array::from_fn(|d| w.centre_m[d] + s * (f.u[d].abs() * w.half_extents_m[0] + f.v[d].abs() * w.half_extents_m[1])
                                + (f.n[d] * depth).max(0.0) * (s > 0.0) as i32 as f64 + (f.n[d] * depth).min(0.0) * (s < 0.0) as i32 as f64) };
                            let (a, z) = (side(-1.0), side(1.0));
                            Some((std::array::from_fn(|d| a[d].max(lo[d])), std::array::from_fn(|d| z[d].min(hi[d]))))
                        }
                    };
                    WallShape::Box { lo, hi, hole }
                }
            }));
        }
        Ok(v)
    }

    /// Build exact-wall maps for all walls of the scene, propagating each body's `start_angle_rad`
    /// onto its map (`group >= 1`) while leaving the housing map (`group == 0`) at `0.0`.
    /// Production caller: [`build_solver`].
    pub fn build_wall_maps(&self, h_m: f64) -> Result<Vec<crate::wall_map::WallMap>, String> {
        let mut maps = crate::wall_map::build_maps_with_sparse(
            &self.wall_shapes()?,
            self.spacing_m,
            h_m,
            self.wcsph.viscosity_form,
            self.wcsph.wall_map_sparse,
        )?;
        for m in &mut maps {
            if m.group >= 1 {
                m.start_angle_rad = self.bodies[m.group as usize - 1].start_angle_rad;
            }
        }
        Ok(maps)
    }

    /// Whether a rule of this case reads the wall normals; a case that cannot give them is refused then.
    fn needs_wall_normals(&self) -> bool {
        self.wcsph.wall_dissipation_normal_only || self.wcsph.wall_no_penetration || self.wcsph.wall_velocity == WallVelocity::Extrapolated
            || self.wcsph.scheme_profile.is_some() // M1-074: mirror points need normals and depths
    }

    /// Unit normal into the liquid at every wall particle (M1-056), and how many lie at an edge or corner.
    ///
    /// Body: the outward normal of the nearest face. Faces equally near share it (their normals added), and a box face on the housing
    /// wall, where no liquid can be, does not count (the particles along it deep in the body are out of reach). Housing: towards the nearest point of the liquid space, so along the diagonal
    /// beside an edge or corner. "At an edge": the normal is not that of one face, or a second face is within the kernel support, so
    /// liquid beyond that face also sees this normal.
    pub fn wall_normals(&self, st: &LatticeState) -> Result<(Vec<[f64; 3]>, usize), String> { self.wall_surface(st).map(|(n, _, edge)| (n, edge)) }

    /// [`SceneCase::wall_normals`] with the depth of every wall particle below its nearest face, edge or corner between them (M1-069).
    pub fn wall_surface(&self, st: &LatticeState) -> Result<(Vec<[f64; 3]>, Vec<f64>, usize), String> {
        let (dp, tol) = (self.spacing_m, 1e-9);
        let support = 2.0 * self.wcsph.h_ratio * dp;
        let space: [f64; 3] = std::array::from_fn(|d| (self.housing.size_m[d] / dp * (1.0 + 1e-9)).floor() * dp); // as lattice_state
        let unit = |v: [f64; 3]| { let l = v.iter().map(|x| x * x).sum::<f64>().sqrt(); v.map(|x| x / l) };
        let mut edge = 0;
        let (mut out, mut depths) = (Vec::with_capacity(st.walls.len()), Vec::with_capacity(st.walls.len()));
        for (p, &g) in st.walls.iter().zip(&st.groups) {
            if g == 0 {
                let to: [f64; 3] = std::array::from_fn(|d| p[d].clamp(0.0, space[d]) - p[d]);
                edge += (to.iter().filter(|v| **v != 0.0).count() > 1) as usize;
                out.push(unit(to));
                depths.push(to.iter().map(|v| v * v).sum::<f64>().sqrt());
                continue;
            }
            let b = &self.bodies[g as usize - 1];
            let c = b.shape.centre();
            let q: [f64; 3] = std::array::from_fn(|d| p[d] - c[d]);
            // (depth below the face, its normal)
            let faces: Vec<(f64, [f64; 3])> = match b.shape {
                Shape::Gear(_) | Shape::InvoluteGear(_) => return Err(format!("wcsph.wall_dissipation_normal_only, wall_no_penetration and wall_velocity = extrapolated: no wall normals for the gear {}", b.label)),
                Shape::Cylinder { radius_m, length_m, .. } => {
                    let r = q[0].hypot(q[1]);
                    let side = if r > 0.0 { [q[0] / r, q[1] / r, 0.0] } else { [1.0, 0.0, 0.0] };
                    vec![(radius_m - r, side), (0.5 * length_m - q[2].abs(), [0.0, 0.0, 1f64.copysign(q[2])])]
                }
                Shape::Box { size_m, .. } => (0..3).flat_map(|d| [-1.0, 1.0].map(|s| (d, s))).filter(|&(d, s)| {
                    let face = c[d] + s * 0.5 * size_m[d];
                    face > tol && face < self.housing.size_m[d] - tol
                }).map(|(d, s)| { let mut n = [0.0; 3]; n[d] = s; (0.5 * size_m[d] - s * q[d], n) }).collect(),
            };
            let near = faces.iter().map(|f| f.0).fold(f64::INFINITY, f64::min);
            let mut n = [0.0; 3];
            // Opposite faces equally near: the first one, or they would cancel.
            for (t, f) in &faces { if t - near < tol && (0..3).all(|k| n[k] * f[k] >= 0.0) { for k in 0..3 { n[k] += f[k]; } } }
            if n == [0.0; 3] { return Err(format!("body {} has no face inside the housing", b.label)); }
            edge += (faces.iter().filter(|f| f.0 < support).count() > 1) as usize;
            out.push(unit(n));
            depths.push(near);
        }
        Ok((out, depths, edge))
    }

    /// Time step from acoustic (u_max = 0.1 c0), viscous and body-force criteria (as gear_sump).
    pub fn derive(&self) -> Result<Derived, String> {
        self.validate()?;
        let prm = &self.wcsph;
        let dp = self.spacing_m;
        let h = prm.h_ratio * dp;
        let c0 = self.sound_speed_m_s;
        let u = self.speed_scale();
        if c0 < 10.0 * u { return Err(format!("scene: sound_speed_m_s = {c0} is below 10 x the speed scale {u} m/s")); }
        let g = prm.gravity_m_s2;
        let dt_acoustic = prm.cfl * h / (c0 + 0.1 * c0);
        let dt_viscous = prm.viscous_cfl * h * h * self.density_kg_m3 / prm.viscosity_pa_s;
        let dt_body = 0.25 * (h / g).sqrt();
        let dt = dt_acoustic.min(dt_viscous).min(dt_body);
        let steps = (prm.end_time_s / dt).ceil() as u64;
        if let Some((c, r)) = self.circulation.as_ref().and_then(|c| c.return_flow.as_ref().map(|r| (c, r))) {
            if c.readback_interval_steps as f64 * dt > 0.1 * r.averaging_s { return Err("scene.circulation: readback_interval_steps must span at most a tenth of return.averaging_s".into()); }
        }
        Ok(Derived {
            h_m: h, support_m: 2.0 * h, c0_m_s: c0, particle_mass_kg: self.particle_mass_kg(), wall_volume_m3: dp.powi(3),
            dt_s: prm.end_time_s / steps as f64, dt_acoustic_s: dt_acoustic, dt_viscous_s: dt_viscous, dt_body_force_s: dt_body,
            steps, depth_m: self.fill_height_m, pressure_scale_pa: self.density_kg_m3 * g * self.fill_height_m, residual_velocity_threshold_m_s: 0.0,
        })
    }

    /// Per body: fluid particles inside it turned by `angles[k]` (beyond its start angle) and those deeper than `depth` below its surface.
    pub fn inside_counts(&self, fluid: &[[f64; 3]], angles: &[f64], depth: f64) -> Vec<(usize, usize)> {
        self.bodies.iter().zip(angles).map(|(b, &a)| {
            let sol = b.solid(depth + self.spacing_m);
            let mut n = (0usize, 0usize);
            for p in fluid {
                if sol.near(*p, 0.0) && b.contains_turned(*p, a) {
                    n.0 += 1;
                    // Distance in the rest frame of the turned body.
                    let c = b.shape.centre();
                    let (s, co) = a.sin_cos();
                    let (x, y) = (p[0] - c[0], p[1] - c[1]);
                    if sol.distance([c[0] + co * x + s * y, c[1] - s * x + co * y, p[2]]) > depth { n.1 += 1; }
                }
            }
            n
        }).collect()
    }

    /// Liquid inside the housing walls, measured from the stated housing size: particles, those deeper than one spacing, greatest depth.
    /// Report only; it takes no part in the pass or fail of a run.
    fn inside_housing_walls(&self, fluid: &[[f64; 3]]) -> serde_json::Value {
        let (mut inside, mut deeper, mut max) = (0usize, 0usize, 0.0f64);
        for p in fluid.iter().filter(|p| self.housing.contains_solid(**p)) {
            let depth = self.housing.depth_in_walls(*p);
            inside += 1;
            deeper += (depth > self.spacing_m) as usize;
            max = max.max(depth);
        }
        json!({"inside": inside, "deeper_than_spacing": deeper, "max_depth_m": max})
    }

    /// Check of the state at rest from both sides of every wall: no liquid in a solid (for a box body its hollow inside
    /// counts as solid), no wall particle on the liquid side, the smallest distance between liquid and each surface, and the level.
    pub fn rest_check(&self, st: &LatticeState) -> serde_json::Value {
        let (dp, tol, m) = (self.spacing_m, 1e-9, 4.0 * self.spacing_m);
        let mut ok = true;
        let mut off = st.housing_walls;
        let bodies: Vec<_> = self.bodies.iter().zip(&st.body_walls).map(|(b, &n)| {
            let sol = b.solid(m);
            let inside = st.fluid.iter().filter(|p| sol.near(**p, 0.0) && sol.contains(**p)).count();
            let nearest = st.fluid.iter().filter(|p| sol.near(**p, m)).map(|p| sol.distance(*p)).fold(f64::INFINITY, f64::min);
            let walls_outside = st.walls[off..off + n].iter().filter(|p| !sol.contains(**p)).count();
            off += n;
            ok &= inside == 0 && walls_outside == 0 && nearest >= self.clearance_spacings * dp - tol;
            json!({"label": b.label, "liquid_inside": inside, "wall_particles_on_the_liquid_side": walls_outside, "nearest_liquid_m": nearest.is_finite().then_some(nearest)})
        }).collect();
        let outside = st.fluid.iter().filter(|p| self.housing.contains_solid(**p)).count();
        let nearest = st.fluid.iter().map(|p| self.housing.interior_distance(*p)).fold(f64::INFINITY, f64::min);
        // Housing walls start at the last whole spacing, so they may stand up to one spacing inside the nominal size.
        let walls_inside = st.walls[..st.housing_walls].iter().filter(|p| !self.housing.contains_solid(**p) && self.housing.interior_distance(**p) >= dp).count();
        let level = st.fluid.iter().map(|p| p[1]).fold(f64::MIN, f64::max) + 0.5 * dp;
        ok &= outside == 0 && walls_inside == 0 && nearest >= self.clearance_spacings * dp - tol && (level - self.fill_height_m).abs() < tol;
        json!({"ok": ok, "bodies": bodies,
            "housing": {"liquid_outside": outside, "wall_particles_on_the_liquid_side": walls_inside, "nearest_liquid_m": nearest},
            "level_m": level, "stated_level_m": self.fill_height_m})
    }

    /// Initial-state report (no device).
    pub fn init_report(&self, st: &LatticeState) -> serde_json::Value {
        let inside = self.inside_counts(&st.fluid, &vec![0.0; self.bodies.len()], self.spacing_m / 3.0);
        let mut r = json!({
            "fluid_particles": st.fluid.len(),
            "wall_particles": st.walls.len(),
            "housing_wall_particles": st.housing_walls,
            "body_wall_particles": self.bodies.iter().zip(&st.body_walls).map(|(b, n)| json!({"label": b.label, "walls": n})).collect::<Vec<_>>(),
            "excluded_inside_bodies": st.excluded_inside,
            "excluded_by_clearance": st.excluded_clearance,
            "fluid_inside_bodies": inside.iter().map(|x| x.0).sum::<usize>(),
            "realised_mass_kg": st.fluid.len() as f64 * self.particle_mass_kg(),
        });
        if self.circulation.is_some() { r["rest_check"] = self.rest_check(st); }
        if self.needs_wall_normals() {
            r["wall_normals"] = match self.wall_normals(st) {
                Ok((n, edge)) => json!({"walls": n.len(), "at_an_edge_or_corner": edge}),
                Err(e) => json!({"error": e}),
            };
        }
        r
    }
}

fn gear_teeth(shape: &Shape) -> Option<u32> {
    match shape {
        Shape::Gear(g) => Some(g.teeth),
        Shape::InvoluteGear(g) => Some(g.teeth),
        _ => None,
    }
}

fn gear_root_radius(shape: &Shape) -> f64 {
    match shape {
        Shape::Gear(g) => g.root_radius_m,
        Shape::InvoluteGear(g) => g.root_radius_m(),
        _ => unreachable!("called only on gear shapes"),
    }
}

fn gear_polygon(shape: &Shape, n: usize) -> Vec<[f64; 2]> {
    match shape {
        Shape::Gear(g) => g.boundary_polygon(n),
        Shape::InvoluteGear(g) => g.boundary_polygon(n),
        _ => unreachable!("called only on gear shapes"),
    }
}

fn gear_contains_2d(shape: &Shape, x: f64, y: f64) -> bool {
    match shape {
        Shape::Gear(g) => g.contains_2d(x, y),
        Shape::InvoluteGear(g) => g.contains_2d(x, y),
        _ => unreachable!("called only on gear shapes"),
    }
}

fn cross2(a: [f64; 2], b: [f64; 2], c: [f64; 2]) -> f64 {
    (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
}

fn on_segment(a: [f64; 2], b: [f64; 2], p: [f64; 2]) -> bool {
    p[0] >= a[0].min(b[0]) - 1e-15 && p[0] <= a[0].max(b[0]) + 1e-15
        && p[1] >= a[1].min(b[1]) - 1e-15 && p[1] <= a[1].max(b[1]) + 1e-15
}

fn segments_intersect(a: [f64; 2], b: [f64; 2], c: [f64; 2], d: [f64; 2]) -> bool {
    let (d1, d2, d3, d4) = (cross2(a, b, c), cross2(a, b, d), cross2(c, d, a), cross2(c, d, b));
    if ((d1 > 0.0 && d2 < 0.0) || (d1 < 0.0 && d2 > 0.0))
        && ((d3 > 0.0 && d4 < 0.0) || (d3 < 0.0 && d4 > 0.0)) {
        return true;
    }
    (d1 == 0.0 && on_segment(a, b, c))
        || (d2 == 0.0 && on_segment(a, b, d))
        || (d3 == 0.0 && on_segment(c, d, a))
        || (d4 == 0.0 && on_segment(c, d, b))
}

fn point_segment_dist2(p: [f64; 2], a: [f64; 2], b: [f64; 2]) -> f64 {
    let (ex, ey) = (b[0] - a[0], b[1] - a[1]);
    let l2 = ex * ex + ey * ey;
    let t = if l2 > 0.0 { (((p[0] - a[0]) * ex + (p[1] - a[1]) * ey) / l2).clamp(0.0, 1.0) } else { 0.0 };
    let (dx, dy) = (p[0] - a[0] - t * ex, p[1] - a[1] - t * ey);
    dx * dx + dy * dy
}

fn segment_segment_dist2(a: [f64; 2], b: [f64; 2], c: [f64; 2], d: [f64; 2]) -> f64 {
    if segments_intersect(a, b, c, d) { return 0.0; }
    point_segment_dist2(a, c, d)
        .min(point_segment_dist2(b, c, d))
        .min(point_segment_dist2(c, a, b))
        .min(point_segment_dist2(d, a, b))
}

fn max_edge_len(poly: &[[f64; 2]]) -> f64 {
    (0..poly.len()).map(|k| {
        let (a, b) = (poly[k], poly[(k + 1) % poly.len()]);
        (b[0] - a[0]).hypot(b[1] - a[1])
    }).fold(0.0, f64::max)
}

/// Validate two bodies whose swept tip circles are closer than one kernel support: allowed only for
/// a meshing gear pair with compatible kinematics and strictly positive 2D tooth clearance across a
/// full tooth pitch (or separated axially by at least `support`).
fn validate_meshing_pair(b: &BodySpec, o: &BodySpec, support: f64) -> Result<(), String> {
    let (Some(z1), Some(z2)) = (gear_teeth(&b.shape), gear_teeth(&o.shape)) else {
        return Err(format!("scene: bodies {} and {} overlap or are closer than one kernel support", b.label, o.label));
    };
    let both_stationary = matches!((b.omega_rad_s, o.omega_rad_s), (None, None))
        || matches!((b.omega_rad_s, o.omega_rad_s), (Some(w1), Some(w2)) if w1 == 0.0 && w2 == 0.0);
    if !both_stationary {
        let (Some(w1), Some(w2)) = (b.omega_rad_s, o.omega_rad_s) else {
            return Err(format!("scene: meshing gears {} and {} must both be stationary or both rotate in opposite directions", b.label, o.label));
        };
        if !(w1 * w2 < 0.0) {
            return Err(format!("scene: meshing gears {} and {} must counter-rotate (got omega {} and {})", b.label, o.label, w1, w2));
        }
        let (z1f, z2f) = (z1 as f64, z2 as f64);
        let rel = (z1f * w1 + z2f * w2).abs() / (z1f * w1.abs() + z2f * w2.abs());
        if rel > 1e-6 {
            return Err(format!("scene: meshing gears {} and {} have mismatched speed ratio (relative error {rel:.3e} > 1e-6)", b.label, o.label));
        }
        if (b.ramp_s - o.ramp_s).abs() > 1e-9 {
            return Err(format!("scene: meshing gears {} and {} must have matching ramp_s ({} vs {})", b.label, o.label, b.ramp_s, o.ramp_s));
        }
    }
    let (c1, (ra1, hz1)) = (b.shape.centre(), b.shape.extent());
    let (c2, (ra2, hz2)) = (o.shape.centre(), o.shape.extent());
    if (c1[2] - c2[2]).abs() - (hz1 + hz2) >= support {
        return Ok(());
    }
    let dist = (c1[0] - c2[0]).hypot(c1[1] - c2[1]);
    let (rf1, rf2) = (gear_root_radius(&b.shape), gear_root_radius(&o.shape));
    if dist <= rf1 + rf2 {
        return Err(format!("scene: meshing gears {} and {} collide (centre distance {dist} m <= root radii sum {} m)", b.label, o.label, rf1 + rf2));
    }
    let poly1 = gear_polygon(&b.shape, (z1 as usize * 32).max(256));
    let poly2 = gear_polygon(&o.shape, (z2 as usize * 32).max(256));
    let d_upper = (dist - rf1 - rf2).max(0.0) + 1e-6;
    let cut1 = ra2 + d_upper + max_edge_len(&poly1);
    let cut2 = ra1 + d_upper + max_edge_len(&poly2);
    const PHASES: usize = 64;
    let mut w1: Vec<[f64; 2]> = vec![[0.0; 2]; poly1.len()];
    let mut w2: Vec<[f64; 2]> = vec![[0.0; 2]; poly2.len()];
    let mut e1: Vec<([f64; 2], [f64; 2])> = Vec::new();
    let mut e2: Vec<([f64; 2], [f64; 2])> = Vec::new();
    for k in 0..PHASES {
        let dth1 = (2.0 * PI / z1 as f64) * (k as f64 / PHASES as f64);
        let dth2 = -(z1 as f64 / z2 as f64) * dth1;
        let (th1, th2) = (b.start_angle_rad + dth1, o.start_angle_rad + dth2);
        let ((s1, co1), (s2, co2)) = (th1.sin_cos(), th2.sin_cos());
        for (dst, &[x, y]) in w1.iter_mut().zip(&poly1) {
            *dst = [c1[0] + co1 * x - s1 * y, c1[1] + s1 * x + co1 * y];
            let (dx, dy) = (dst[0] - c2[0], dst[1] - c2[1]);
            if dx.hypot(dy) <= ra2 && gear_contains_2d(&o.shape, co2 * dx + s2 * dy, -s2 * dx + co2 * dy) {
                return Err(format!("scene: meshing gears {} and {} tooth profiles overlap at phase {k}/{PHASES}", b.label, o.label));
            }
        }
        for (dst, &[x, y]) in w2.iter_mut().zip(&poly2) {
            *dst = [c2[0] + co2 * x - s2 * y, c2[1] + s2 * x + co2 * y];
            let (dx, dy) = (dst[0] - c1[0], dst[1] - c1[1]);
            if dx.hypot(dy) <= ra1 && gear_contains_2d(&b.shape, co1 * dx + s1 * dy, -s1 * dx + co1 * dy) {
                return Err(format!("scene: meshing gears {} and {} tooth profiles overlap at phase {k}/{PHASES}", b.label, o.label));
            }
        }
        e1.clear();
        for i in 0..w1.len() {
            let (p, q) = (w1[i], w1[(i + 1) % w1.len()]);
            if (p[0] - c2[0]).hypot(p[1] - c2[1]) <= cut1 || (q[0] - c2[0]).hypot(q[1] - c2[1]) <= cut1 {
                e1.push((p, q));
            }
        }
        e2.clear();
        for i in 0..w2.len() {
            let (p, q) = (w2[i], w2[(i + 1) % w2.len()]);
            if (p[0] - c1[0]).hypot(p[1] - c1[1]) <= cut2 || (q[0] - c1[0]).hypot(q[1] - c1[1]) <= cut2 {
                e2.push((p, q));
            }
        }
        let mut best_d2 = f64::INFINITY;
        for &(a, b_pt) in &e1 {
            for &(c, d) in &e2 {
                best_d2 = best_d2.min(segment_segment_dist2(a, b_pt, c, d));
                if best_d2 == 0.0 {
                    return Err(format!("scene: meshing gears {} and {} tooth boundaries touch or intersect at phase {k}/{PHASES}", b.label, o.label));
                }
            }
        }
        if !(best_d2 > 0.0 && best_d2.is_finite()) {
            return Err(format!("scene: meshing gears {} and {} have zero tooth clearance at phase {k}/{PHASES}", b.label, o.label));
        }
    }
    Ok(())
}

/// Build the solver of a scene case; with `circulation` its liquid slots are a particle pool (also used by the GPU tests).
/// The pool holds exactly the initial liquid: only counted liquid comes back, so there is never more.
pub fn build_solver(gpu: &Gpu, case: &SceneCase) -> Result<(Solver, LatticeState, Derived), DynErr> {
    let st = case.initial_state()?;
    let d = case.derive()?;
    let (rho0, g, fill) = (case.density_kg_m3, case.wcsph.gravity_m_s2, case.fill_height_m);
    let rho_init: Vec<f64> = st.fluid.iter().map(|x| if case.wcsph.hydrostatic_init { eos_density(rho0 * g * (fill - x[1]), rho0, d.c0_m_s) } else { rho0 }).collect();
    let (mut normals, mut depths) = (vec![[0.0; 3]; st.walls.len()], vec![0.0; st.walls.len()]);
    if case.needs_wall_normals() {
        let (n, d, _) = case.wall_surface(&st)?;
        normals = n;
        // Extrapolated with depth 0 would silently take the wall velocity itself (M1-073).
        if case.wcsph.wall_no_penetration || case.wcsph.wall_velocity == WallVelocity::Extrapolated || case.wcsph.scheme_profile.is_some() { depths = d; }
    }
    let wg = WallGeometry { groups: st.groups.clone(), normals, depths };
    let maps = if case.wcsph.exact_wall_map { case.build_wall_maps(d.h_m)? } else { Vec::new() };
    let mut solver = Solver::from_particles_with_maps(gpu, &st.fluid, &rho_init, &st.walls, &wg, st.domain, 0.0, &case.motions(), rho0, d, case.wcsph.clone(), maps)?;
    solver.gravity = [0.0, -g, 0.0];
    if let Some(c) = &case.circulation {
        let n = u32::try_from(st.fluid.len())?;
        let pad = case.wcsph.wall_layers as f64 * case.spacing_m;
        let bounds = Domain { min: [-pad; 3], max: case.housing.size_m.map(|s| s + pad) };
        let layout = PoolLayout::new(n, n)?;
        let emitters: Vec<_> = c.return_flow.iter().map(ReturnFlow::emitter).collect();
        let mut pool = DevicePool::new(gpu, &layout, n, Parking::new(&st.domain, d.support_m), bounds, case.spacing_m, rho0, &emitters, &c.window.outlets(case.spacing_m)?, &c.gauges)?;
        if let Some(r) = &c.return_flow { pool.update_return(0, r, 0); }
        pool.exclude_runaways(gpu, EXCLUDED_LOG)?;
        solver.attach_pool(gpu, &layout, pool)?;
    }
    Ok((solver, st, d))
}

/// Read the count and the gauges and update the return: one row [t, counted, returned, active, return flow, gauge counts..].
/// Fails when the return asked for a particle and the pool had none.
pub fn circulate(gpu: &Gpu, c: &Circulation, solver: &mut Solver) -> Result<Vec<f64>, DynErr> {
    let l = solver.ledger(gpu)?;
    if l.emit_deficit > 0 { return Err(format!("particle pool empty at t = {} s: {} particles could not be returned", solver.time_s, l.emit_deficit).into()); }
    let q = match (&c.return_flow, solver.pool.as_mut()) { (Some(r), Some(p)) => p.update_return(0, r, l.drained), _ => 0.0 };
    let mut row = vec![solver.time_s, l.drained as f64, l.emitted as f64, l.active as f64, q];
    row.extend(solver.gauge_counts(gpu)?.iter().map(|g| *g as f64));
    Ok(row)
}

/// The per-body loads and the moving-body total add the same terms in a different order: they may differ by
/// summation round-off only (M1-018).
const SUM_CHECK_RTOL: f64 = 1e-12;

#[derive(Debug, Clone, Copy, Default)]
struct SumCheck { max_abs: f64, max_rel: f64 }

impl SumCheck {
    fn add(&mut self, bodies: impl Iterator<Item = [f64; 3]>, total: [f64; 3]) {
        let (mut sum, mut scale) = ([0.0; 3], 0.0);
        for b in bodies {
            for q in 0..3 { sum[q] += b[q]; }
            scale += b.iter().map(|x| x * x).sum::<f64>().sqrt();
        }
        let d = (0..3).map(|q| (sum[q] - total[q]).abs()).fold(0.0, f64::max);
        self.max_abs = self.max_abs.max(d);
        // Dry bodies (scale 0) must match exactly: a nonzero difference gives infinity.
        if d > 0.0 { self.max_rel = self.max_rel.max(d / scale); }
    }
}

/// Step-by-step load accumulator for opt-in `step_average_body_loads` (M1-118).
struct StepLoadAccum {
    count: u64,
    moving_force: [f64; 3],
    moving_moment: [f64; 3],
    stationary_force: [f64; 3],
    body_force: Vec<[f64; 3]>,
    body_torque: Vec<f64>,
    body_moment: Vec<[f64; 3]>,
}

impl StepLoadAccum {
    fn new(n_bodies: usize) -> Self {
        Self {
            count: 0,
            moving_force: [0.0; 3],
            moving_moment: [0.0; 3],
            stationary_force: [0.0; 3],
            body_force: vec![[0.0; 3]; n_bodies],
            body_torque: vec![0.0; n_bodies],
            body_moment: vec![[0.0; 3]; n_bodies],
        }
    }
    fn add(&mut self, l: &crate::wcsph::BodyLoads, motions: &[RotatingBody]) {
        self.count += 1;
        for q in 0..3 {
            self.moving_force[q] += l.moving_total.force_n[q];
            self.moving_moment[q] += l.moving_total.moment_origin_nm[q];
            self.stationary_force[q] += l.stationary.force_n[q];
        }
        for (idx, (b, m)) in l.bodies.iter().zip(motions).enumerate() {
            for q in 0..3 {
                self.body_force[idx][q] += b.force_n[q];
                self.body_moment[idx][q] += b.moment_origin_nm[q];
            }
            self.body_torque[idx] += b.torque_about(m.origin_m, m.unit_axis());
        }
    }
    fn flush_into(&mut self, t_start: f64, umax: f64, log: &mut RunLog) {
        let inv = 1.0 / self.count.max(1) as f64;
        let [a, b, c] = self.moving_force.map(|v| v * inv);
        let [p, q, r] = self.stationary_force.map(|v| v * inv);
        log.history.extend([t_start, umax, a, b, c, p, q, r]);
        log.total_moment.extend(self.moving_moment.map(|v| v * inv));
        for (idx, rows) in log.bodies.iter_mut().enumerate() {
            let f = self.body_force[idx].map(|v| v * inv);
            let o = self.body_moment[idx].map(|v| v * inv);
            rows.extend([t_start, f[0], f[1], f[2], self.body_torque[idx] * inv, o[0], o[1], o[2]]);
            self.body_force[idx] = [0.0; 3];
            self.body_moment[idx] = [0.0; 3];
            self.body_torque[idx] = 0.0;
        }
        self.count = 0;
        self.moving_force = [0.0; 3];
        self.moving_moment = [0.0; 3];
        self.stationary_force = [0.0; 3];
    }
}

/// What the run loop collects for the record; saved and restored with the state (M1-063). Rows lie one after another.
struct RunLog {
    /// [t, max |u|, force on the moving bodies (3), on the housing (3)]
    history: Vec<f64>,
    total_moment: Vec<f64>,
    /// [`circulate`] rows.
    flow: Vec<f64>,
    /// Per body: [t, force (3), torque, moment (3)] (M1-018).
    bodies: Vec<Vec<f64>>,
    /// Largest |sum of bodies - moving total| (force, moment) with the scale sum_k |load of body k| it is judged against.
    sum_check: [SumCheck; 2],
    shared_max: usize,
    umax_all: f64,
    /// Run time of the parts before this one [s].
    elapsed: f64,
    /// Per sample t, then per wall group the sums of the no-penetration correction so far, 8 each (M1-069; empty without the option).
    no_pen: Vec<f64>,
    /// Per sample t and the 20 numbers of the tension control (M1-078; empty without the option).
    tension: Vec<f64>,
    /// Per sample t, then per wall group how often the guard at the wall map put liquid back so far (M1-087; empty without the option).
    guard: Vec<f64>,
    /// Neighbour pool: largest demand of a step and its time, before this part.
    pool_peak: (u64, f64),
}

impl RunLog {
    fn new(bodies: usize) -> Self {
        RunLog { history: Vec::new(), total_moment: Vec::new(), flow: Vec::new(), bodies: vec![Vec::new(); bodies], sum_check: Default::default(),
            shared_max: 0, umax_all: 0.0, elapsed: 0.0, no_pen: Vec::new(), tension: Vec::new(), guard: Vec::new(), pool_peak: (0, 0.0) }
    }
    /// Larger of the two demands; the earlier one when equal.
    fn peak(&self, now: (u64, f64)) -> (u64, f64) { if now.0 > self.pool_peak.0 { now } else { self.pool_peak } }
    /// All rows and figures as arrays, `elapsed` and the figures of the neighbour search included.
    fn to_arrays(&self, gpu: &Gpu, solver: &Solver, elapsed: f64) -> Result<Vec<Vec<f64>>, DynErr> {
        let (s, p) = (&self.sum_check, self.peak(solver.search.pool_peak(gpu)?));
        let figures = vec![s[0].max_abs, s[0].max_rel, s[1].max_abs, s[1].max_rel, self.shared_max as f64, self.umax_all, elapsed,
            p.0 as f64, p.1, solver.search.pool_used as f64, solver.search.longest_list as f64];
        let no_pen = solver.no_penetration_sums(gpu)?.map_or(vec![], |sums| vec![sums, self.no_pen.clone()]);
        let guard = solver.guard_state(gpu)?.map_or(vec![], |state| vec![state, self.guard.clone()]);
        Ok([vec![figures, self.history.clone(), self.total_moment.clone(), self.flow.clone()], self.bodies.clone(), no_pen, if solver.prm.tension_control { vec![self.tension.clone()] } else { vec![] }, guard].concat())
    }
    fn from_arrays(gpu: &Gpu, a: &[Vec<f64>], bodies: usize, solver: &mut Solver) -> Result<Self, DynErr> {
        let [f, history, total_moment, flow, rows @ ..] = a else { return Err("saved state: rows missing".into()) };
        let (rows, guard) = match rows {
            [rows @ .., state, series] if solver.prm.wall_map_guard => { solver.restore_guard(gpu, state)?; (rows, series.clone()) }
            _ => (rows, Vec::new()),
        };
        let (rows, tension) = match rows {
            [rows @ .., series] if solver.prm.tension_control => (rows, series.clone()),
            _ => (rows, Vec::new()),
        };
        let (rows, no_pen) = match rows {
            [rows @ .., sums, series] if solver.prm.wall_no_penetration => { solver.restore_no_penetration(gpu, sums)?; (rows, series.clone()) }
            _ => (rows, Vec::new()),
        };
        if f.len() != 11 || rows.len() != bodies { return Err("saved state: rows do not fit the case".into()); }
        solver.search.pool_used = f[9] as u64;
        solver.search.longest_list = solver.search.longest_list.max(f[10] as u32);
        Ok(RunLog { history: history.clone(), total_moment: total_moment.clone(), flow: flow.clone(), bodies: rows.to_vec(),
            sum_check: [SumCheck { max_abs: f[0], max_rel: f[1] }, SumCheck { max_abs: f[2], max_rel: f[3] }],
            shared_max: f[4] as usize, umax_all: f[5], elapsed: f[6], no_pen, tension, guard, pool_peak: (f[7] as u64, f[8]) })
    }
}

/// Saving and going on (M1-063); both off by default.
#[derive(Default)]
pub struct Continuation {
    pub save: Option<Saver>,
    /// State to go on from; the caller has run [`SavedState::check`] or [`SavedState::check_with_options`].
    pub resume: Option<SavedState>,
    /// Opt-in (`--allow-other-cfl`, default `false`): continue with the new case's derived `dt_s`
    /// when resuming from a state whose `wcsph.cfl` differed.
    pub allow_other_cfl: bool,
}

/// [`run_with`] without saving.
pub fn run(gpu: &Gpu, case: &SceneCase, mem_free_at_start: usize, frames: Option<&std::path::Path>) -> Result<(serde_json::Value, bool), DynErr> {
    run_with(gpu, case, mem_free_at_start, frames, Continuation::default())
}

/// Run a scene case on the device; returns the result block and whether its checks passed.
/// `frames`: directory for five CSV frames of the liquid (only with `circulation`).
/// `cont`: save the state at an interval, or go on from a saved one. The record then also names the saved states, every resume and
/// a hash of the final state. The step times of [`run_timed`] are left out: they differ between two equal runs, and the callers (the GPU tests) compare records.
pub fn run_with(gpu: &Gpu, case: &SceneCase, mem_free_at_start: usize, frames: Option<&std::path::Path>, cont: Continuation) -> Result<(serde_json::Value, bool), DynErr> {
    run_timed(gpu, case, mem_free_at_start, frames, cont).map(|(result, pass, _)| (result, pass))
}

/// [`run_with`] and where the time of its steps went ([`crate::timing::StepTimers::step_times`]), for the `performance` block of the record. After a
/// resume they cover the steps since then, while `elapsed_s` goes on from the parts before. Production caller: `main.rs`.
pub fn run_timed(gpu: &Gpu, case: &SceneCase, mem_free_at_start: usize, frames: Option<&std::path::Path>, cont: Continuation)
    -> Result<(serde_json::Value, bool, serde_json::Map<String, serde_json::Value>), DynErr> {
    let Continuation { save: mut saver, resume, allow_other_cfl } = cont;
    let (mut solver, st, mut d) = build_solver(gpu, case)?;
    let mut resumes: Vec<serde_json::Value> = Vec::new();
    let mut intervals = resume.as_ref().map_or(Vec::new(), |s| s.header.cell_order.clone());
    if let Some(s) = &resume {
        let dt_changed = allow_other_cfl && (d.dt_s - s.dt_s()).abs() > 0.0;
        if dt_changed {
            let remaining_s = (case.wcsph.end_time_s - s.header.time_s).max(0.0);
            d.steps = s.header.step + (remaining_s / d.dt_s - 1e-6).ceil().max(0.0) as u64;
        } else {
            // The end time decides the step size of a new run; a run that goes on keeps the one it has.
            (d.dt_s, d.steps) = (s.dt_s(), s.steps_to(case.wcsph.end_time_s));
        }
        solver.d = d;
        s.restore(gpu, &mut solver)?;
        if dt_changed {
            solver.time_offset_s = s.header.time_s;
            solver.step_offset = s.header.step;
            solver.steps_done = s.header.step;
            solver.time_s = s.header.time_s;
        }
        resumes.clone_from(&s.header.resumes);
        let mut entry = json!({"step": s.header.step, "time_s": s.header.time_s, "state": s.path.file_name().and_then(|n| n.to_str()),
            "stopped": s.header.saved_by, "resumed": saved_state::whoami(gpu), "end_time_before_s": s.end_time_s(), "end_time_s": case.wcsph.end_time_s});
        if dt_changed {
            entry["dt_before_s"] = json!(s.dt_s());
            entry["dt_s"] = json!(d.dt_s);
        }
        resumes.push(entry);
    }
    crate::cell_order::note_part(&mut intervals, solver.steps_done, case.wcsph.reorder_every);
    let init = case.init_report(&st);
    if init["fluid_inside_bodies"].as_u64() != Some(0) { return Err(format!("initial state has fluid inside a body: {init}").into()); }
    if init.get("rest_check").is_some_and(|r| r["ok"] != true) { return Err(format!("the state at rest is wrong: {init}").into()); }
    let motions = case.motions();
    let nf = solver.n_fluid as usize;
    eprintln!("scene: {} bodies, {} fluid + {} wall particles, dt = {:.3e} s, {} steps to t = {} s",
        case.bodies.len(), nf, solver.n_wall(), d.dt_s, d.steps, case.wcsph.end_time_s);
    let t0 = std::time::Instant::now();
    let mut log = match &resume {
        Some(s) => {
            eprintln!("scene: going on from step {} (t = {} s) of {}", solver.steps_done, solver.time_s, s.path.display());
            RunLog::from_arrays(gpu, &s.host, case.bodies.len(), &mut solver)?
        }
        None => RunLog::new(case.bodies.len()),
    };
    let mut mem_min = gpu.ctx.mem_get_info()?.0;
    let frame = |name: &str, solver: &Solver| -> Result<(), DynErr> {
        let Some(dir) = frames else { return Ok(()) };
        let Some((ids, rem)) = solver.pool_ids(gpu)? else { return Ok(()) };
        let s = solver.snapshot(gpu)?;
        crate::tank_drain::write_frame(dir, name, solver.time_s, &s.pos, &s.vel, &ids, &rem)
    };
    if resume.is_none() {
        frame("frame_0", &solver)?;
        if let Some(c) = &case.circulation { log.flow.extend(circulate(gpu, c, &mut solver)?); }
    }
    let mut stopped: Option<String> = None;
    let mut step_loads = StepLoadAccum::new(case.bodies.len());
    let (first_step, loop_start) = (solver.steps_done, std::time::Instant::now());
    while solver.steps_done < d.steps {
        let k = solver.steps_done + 1;
        let sample = k % case.sample_every_steps == 0 || k == d.steps;
        solver.record_loads = sample || case.step_average_body_loads;
        let t_start = solver.time_s;
        let umax = match solver.step(gpu) {
            Ok(u) => u,
            // With circulation a stopped run is recorded with its reason and last state.
            Err(e) if case.circulation.is_some() => { stopped = Some(e.to_string()); break; }
            Err(e) => return Err(e),
        };
        let t_io = std::time::Instant::now();
        log.umax_all = log.umax_all.max(umax);
        if case.step_average_body_loads {
            let l = solver.wall_loads_by_body(gpu)?;
            step_loads.add(&l, &motions);
            log.sum_check[0].add(l.bodies.iter().map(|b| b.force_n), l.moving_total.force_n);
            log.sum_check[1].add(l.bodies.iter().map(|b| b.moment_origin_nm), l.moving_total.moment_origin_nm);
            log.shared_max = log.shared_max.max(solver.shared_contacts().map_or(0, |s| s.0));
        }
        if sample {
            if case.step_average_body_loads {
                step_loads.flush_into(t_start, umax, &mut log);
            } else {
                let l = solver.wall_loads_by_body(gpu)?;
                let ([a, b, c], [p, q, r]) = (l.moving_total.force_n, l.stationary.force_n);
                log.history.extend([t_start, umax, a, b, c, p, q, r]);
                log.total_moment.extend(l.moving_total.moment_origin_nm);
                for ((b, m), rows) in l.bodies.iter().zip(&motions).zip(&mut log.bodies) {
                    let (f, o) = (b.force_n, b.moment_origin_nm);
                    rows.extend([t_start, f[0], f[1], f[2], b.torque_about(m.origin_m, m.unit_axis()), o[0], o[1], o[2]]);
                }
                log.sum_check[0].add(l.bodies.iter().map(|b| b.force_n), l.moving_total.force_n);
                log.sum_check[1].add(l.bodies.iter().map(|b| b.moment_origin_nm), l.moving_total.moment_origin_nm);
                log.shared_max = log.shared_max.max(solver.shared_contacts().map_or(0, |s| s.0));
            }
            if let Some(sums) = solver.no_penetration_sums(gpu)? { log.no_pen.push(solver.time_s); log.no_pen.extend(sums); }
            if let Some(t) = solver.guard_totals(gpu)? { log.guard.push(solver.time_s); log.guard.extend(t.iter().map(|g| g.uses as f64)); }
            if let Some(q) = solver.tension_totals(gpu)? {
                log.tension.extend([t_start, q.switched as f64]);
                for l in [q.oil_pairs_net, q.walls[0], q.walls[1]] { log.tension.extend(l.force_n.iter().chain(&l.moment_origin_nm)); }
                log.tension.push(q.oil_pairs_size_n);
            }
            mem_min = mem_min.min(gpu.ctx.mem_get_info()?.0);
        }
        if let Some(c) = &case.circulation {
            if k % c.readback_interval_steps as u64 == 0 || k == d.steps { log.flow.extend(circulate(gpu, c, &mut solver)?); }
            if let Some(q) = (1..4).find(|q| k == q * d.steps / 4) { frame(&format!("frame_{q}"), &solver)?; }
        }
        if let Some(s) = saver.as_mut().filter(|s| s.due(k, d.steps, d.dt_s)) {
            match solver.check_lists(gpu) {
                Err(e) if case.circulation.is_some() => { stopped = Some(e.to_string()); break; }
                r => r?,
            }
            let rows = log.to_arrays(gpu, &solver, log.elapsed + t0.elapsed().as_secs_f64())?;
            s.save(gpu, case, &mut solver, &rows, &resumes, &intervals);
        }
        solver.timers.io_s += t_io.elapsed().as_secs_f64();
    }
    let times = solver.timers.step_times(solver.steps_done - first_step, nf as u64, loop_start.elapsed().as_secs_f64());
    frame(if stopped.is_some() { "frame_stopped" } else { "frame_4" }, &solver)?;
    let elapsed = log.elapsed + t0.elapsed().as_secs_f64();
    let t_end = solver.time_s;
    // The last kinematics update ran at the start of the last step.
    let t_pose = t_end - d.dt_s;
    let all = gpu.read_back(&solver.particles)?;
    let mut snap = solver.snapshot(gpu)?;
    let ids = solver.pool_ids(gpu)?;
    if let Some((_, removed)) = &ids {
        // Parked slots are not liquid.
        let mut k = 0..;
        let keep: Vec<bool> = removed.iter().map(|r| *r == 0).collect();
        snap.pos.retain(|_| keep[k.next().unwrap()]);
        let mut k = 0..;
        snap.vel.retain(|_| keep[k.next().unwrap()]);
        let mut k = 0..;
        snap.rho.retain(|_| keep[k.next().unwrap()]);
    }
    let walls_now = &all[nf..];
    let mut pose = Vec::new();
    let mut pose_ok = true;
    let mut off = st.housing_walls;
    for (b, (spec, m)) in case.bodies.iter().zip(&motions).enumerate() {
        let n = st.body_walls[b];
        let err = (off..off + n).map(|k| (0..3).map(|q| (walls_now[k][q] - m.position(st.walls[k], t_pose)[q]).abs()).fold(0.0, f64::max)).fold(0.0, f64::max);
        let moved = (off..off + n).map(|k| (0..3).map(|q| (walls_now[k][q] - st.walls[k][q]).powi(2)).sum::<f64>().sqrt()).fold(0.0, f64::max);
        pose_ok &= err <= 1e-12;
        pose.push(json!({"label": spec.label, "wall_particles": n, "angle_rad": m.angle(t_pose), "revolutions": m.angle(t_pose) / (2.0 * PI),
            "max_pose_error_m": err, "max_wall_displacement_m": moved}));
        off += n;
    }
    let housing_err = (0..st.housing_walls).map(|k| (0..3).map(|q| (walls_now[k][q] - st.walls[k][q]).abs()).fold(0.0, f64::max)).fold(0.0, f64::max);
    let angles: Vec<f64> = motions.iter().map(|m| m.angle(t_pose)).collect();
    let inside = case.inside_counts(&snap.pos, &angles, case.spacing_m);
    let finite = snap.pos.iter().chain(&snap.vel).all(|v| v.iter().all(|x| x.is_finite())) && snap.rho.iter().all(|r| r.is_finite());
    let deep: usize = inside.iter().map(|x| x.1).sum();
    let mut pass = pose_ok && housing_err == 0.0 && deep == 0 && finite;
    let circulation = match (&case.circulation, &ids) {
        (Some(c), Some((ids, removed))) => {
            let (r, ok) = circulation_report(gpu, case, c, &solver, log.flow.chunks_exact(5 + c.gauges.len()).map(<[f64]>::to_vec).collect(), ids, removed, stopped, elapsed)?;
            pass &= ok;
            Some(r)
        }
        _ => { pass &= snap.pos.len() == st.fluid.len(); None }
    };
    let mut result = json!({
        "bodies": case.bodies.len(),
        "initial_state": init,
        "steps": d.steps, "dt_s": d.dt_s, "end_time_s": t_end,
        "max_speed_m_s": log.umax_all, "guard_speed_m_s": 0.1 * d.c0_m_s,
        "body_poses": pose,
        "housing_max_displacement_m": housing_err,
        "fluid_inside_bodies_end": inside.iter().zip(&case.bodies).map(|(x, b)| json!({"label": b.label, "inside": x.0, "deeper_than_spacing": x.1})).collect::<Vec<_>>(),
        "fluid_inside_housing_walls_end": case.inside_housing_walls(&snap.pos),
        "history_columns": ["t_s", "max_u_m_s", "moving_bodies_force_n", "housing_force_n"],
        "history": log.history.chunks_exact(8).map(|r| json!([r[0], r[1], r[2..5], r[5..8]])).collect::<Vec<_>>(),
        "performance": {"neighbour_lists": solver.timers.neighbour_lists, "neighbour_pool": solver.timers.neighbour_pool.map(|mut u| {
            (u.max_step_demand, u.max_step_time_s) = log.peak((u.max_step_demand, u.max_step_time_s));
            u.report(solver.particles.count as u64)
        }), "elapsed_s": elapsed, "steps_per_s": solver.steps_done as f64 / elapsed,
            "peak_device_memory_mib": (mem_free_at_start.saturating_sub(mem_min)) as f64 / 1048576.0},
        "acceptance": {
            "pass": pass,
            "criteria": "each body's walls at its prescribed pose (max error <= 1e-12 m), housing walls unmoved, no fluid deeper than one spacing inside a body at the end pose, finite state, fluid count conserved",
            "pose_ok": pose_ok, "finite": finite, "fluid_deeper_than_spacing_inside_bodies": deep,
        },
        "loads_note": "history holds [housing, all moving bodies together]; body_loads holds each body's own load (M1-018)",
        "body_loads": {
            "series_columns": ["t_s", "force_n", "torque_about_axis_nm", "moment_about_global_origin_nm"],
            "definition": "force and moment the fluid exerts on the body's wall particles; torque = moment about the axis through torque_axis.origin_m along torque_axis.direction (right-handed), the body's own rotation axis",
            "bodies": case.bodies.iter().zip(&motions).zip(&log.bodies).map(|((b, m), rows)| json!({
                "label": b.label, "torque_axis": {"origin_m": m.origin_m, "direction": m.unit_axis()},
                "series": rows.chunks_exact(8).map(|r| json!([r[0], r[1..4], r[4], r[5..8]])).collect::<Vec<_>>()})).collect::<Vec<_>>(),
            "moving_bodies_moment_about_global_origin_nm": log.total_moment.chunks_exact(3).map(|r| json!(r)).collect::<Vec<_>>(),
            "max_shared_contact_records": log.shared_max,
            "sum_check": {
                "definition": "largest |sum over bodies - moving-body total| of any component and sample, relative to the sum of the bodies' load magnitudes in that sample",
                "relative_tolerance": SUM_CHECK_RTOL,
                "force_max_abs_n": log.sum_check[0].max_abs, "force_max_relative": log.sum_check[0].max_rel,
                "moment_max_abs_nm": log.sum_check[1].max_abs, "moment_max_relative": log.sum_check[1].max_rel,
                "within_tolerance": log.sum_check.iter().all(|c| c.max_rel <= SUM_CHECK_RTOL),
            },
        },
    });
    if case.step_average_body_loads {
        result["body_loads"]["step_averaged"] = json!(true);
    }
    if let Some(t) = solver.no_penetration_totals(gpu)? {
        result["no_penetration"] = json!({
            "definition": "correction of liquid closing within a quarter spacing of a wall surface: mirrored faces, impulse on the wall, its moment about the global origin and the energy given to the liquid, summed from the start and each against the same steps without it; not contained in body_loads, to be added to them",
            "wall_groups": std::iter::once("housing").chain(case.bodies.iter().map(|b| b.label.as_str())).collect::<Vec<_>>(),
            "totals": t,
            "series_columns": ["t_s", "per wall group: corrections, impulse x y z [N s], moment x y z [N m s], energy [J]"],
            "series": log.no_pen.chunks_exact(1 + 8 * t.len()).map(|r| json!([r[0], r[1..].chunks_exact(8).collect::<Vec<_>>()])).collect::<Vec<_>>(),
        });
    }
    if let Some(m) = solver.wall_map_report() { result["wall_map"] = m; }
    if let Some(mut g) = solver.wall_map_guard_report(gpu)? {
        g["wall_groups"] = json!(std::iter::once("housing").chain(case.bodies.iter().map(|b| b.label.as_str())).collect::<Vec<_>>());
        g["series_columns"] = json!(["t_s", "uses so far, per wall group"]);
        g["series"] = json!(log.guard.chunks_exact(2 + case.bodies.len()).map(|r| json!([r[0], r[1..]])).collect::<Vec<_>>());
        result["wall_map_guard"] = g;
    }
    if case.wcsph.tension_control {
        result["tension_control"] = json!({
            "definition": "liquid under suction outside the free-surface region feels p_j - p_i. oil_net: net force of the oil pairs on the liquid (the momentum error, 0 without the switch) and its moment about the global origin; housing, bodies: change of the wall load by the switch, already in body_loads; oil_size: sum of the sizes of the oil part over the particles",
            "series_columns": ["t_s", "switched particles", "oil_net force (3) [N], moment (3) [N m]", "housing force, moment", "all moving bodies force, moment", "oil_size [N]"],
            "series": log.tension.chunks_exact(21).map(|r| json!([r[0], r[1], r[2..8], r[8..14], r[14..20], r[20]])).collect::<Vec<_>>(),
        });
    }
    if let Some(c) = circulation {
        result["steps_done"] = json!(solver.steps_done);
        result["circulation"] = c;
    }
    if !intervals.is_empty() {
        let c = solver.cell_order.as_ref();
        result["cell_order"] = json!({
            "definition": "particles moved in memory into the order of the grid cells where their order is lost (M1-115): looked at in the first step after a start or a resume, then `every` steps after the last look; every 0: off from that step on",
            "intervals": intervals, "reorders_since_start_or_resume": c.map_or(0, |c| c.done), "extra_device_bytes": c.map_or(0, |c| c.extra_bytes())});
        if let Some(c) = c { result["cell_order"]["looks"] = c.looks.report(); }
    }
    if let Some(s) = &saver { result["saved_states"] = s.report(d.dt_s, nf as u64); }
    if !resumes.is_empty() { result["resumes"] = json!(resumes); }
    if saver.is_some() || resume.is_some() { result["final_state_fnv1a64"] = json!(saved_state::state_hash(gpu, &mut solver)?); }
    Ok((result, pass, times))
}

/// Removed (over the speed limit) beside collected oil (counted at the window), from 0 to `t` (validation/runs/M1-084/RULES.md).
fn removed_and_collected(removed: u64, collected: u64, particle_kg: f64, t: f64) -> serde_json::Value {
    let kg = |n: u64| n as f64 * particle_kg;
    let rate = |n: u64| (t > 0.0).then(|| kg(n) / t);
    json!({
        "definition": "removed: taken out for passing the speed limit (ledger excluded). collected: counted at the window (ledger drained). Both since the start; rates are means over the time given",
        "whole_run": {
            "from_s": 0.0, "to_s": t, "removed_kg": kg(removed), "collected_kg": kg(collected), "removed_kg_s": rate(removed), "collected_kg_s": rate(collected),
            "removed_over_collected": (collected > 0).then(|| removed as f64 / collected as f64),
            "removed_over_collected_note": (collected == 0).then_some("not defined: nothing was collected"),
        },
        "steady_window": null,
        "steady_window_note": "the program knows no steady window; validation/runs/M1-035/verdict.py finds it and adds its figures",
    })
}

/// Record block of a run with circulation and whether its checks passed.
#[allow(clippy::too_many_arguments)]
fn circulation_report(gpu: &Gpu, case: &SceneCase, c: &Circulation, solver: &Solver, rows: Vec<Vec<f64>>, ids: &[u64], removed: &[u32],
                      stopped: Option<String>, elapsed: f64) -> Result<(serde_json::Value, bool), DynErr> {
    let (l, n0, vp) = (solver.ledger(gpu)?, solver.n_fluid as u64, case.spacing_m.powi(3));
    let (active, duplicates) = crate::tank_drain::id_check(ids, removed);
    let ledger_ok = l.max_abs_residual == 0 && l.steps_checked == solver.steps_done && l.active + l.drained + l.excluded == n0 + l.emitted && l.emitted <= l.drained;
    let ids_ok = duplicates == 0 && active as u64 == l.active;
    let pass = ledger_ok && ids_ok && l.max_escaped == 0 && l.emit_deficit == 0 && stopped.is_none();
    let levels: Vec<_> = rows.iter().map(|r| json!([r[0], c.gauges.iter().zip(&r[5..]).map(|(g, n)| g.level_y(*n as u64, vp)).collect::<Vec<_>>()])).collect();
    let particles = solver.particles.count as u64;
    let excluded: Vec<_> = solver.pool.as_ref().map_or(Ok(Vec::new()), |p| p.excluded_rows(gpu))?.iter().map(|r| {
        json!([r[0] * solver.d.dt_s, r[1] as u64, r[2], r[3], r[4], (r[5] * r[5] + r[6] * r[6] + r[7] * r[7]).sqrt()])
    }).collect();
    let report = json!({
        "window_rule": "a particle whose step crosses the window plane along the normal inside the rectangle is counted once and leaves the pool (Outlet::drains); one that slips in at the edge of the opening is counted one spacing behind it, in the rectangle widened by one spacing; start of the step = stored position with particle shifting, else x - dt u",
        "return_rule": "return flow = (counted - returned) x particle volume / averaging_s, at most max_flow_m3_s, updated every readback; whole lattice layers, never more than counted; a returned particle gets a new id",
        "particle_volume_m3": vp,
        "ledger": l, "ledger_closes_every_step": ledger_ok, "ids_unique": ids_ok,
        "initial_particles": n0, "counted_m3": l.drained as f64 * vp, "returned_m3": l.emitted as f64 * vp, "outside_the_bath_at_end_m3": (l.drained - l.emitted) as f64 * vp,
        "readback_interval_steps": c.readback_interval_steps,
        "series_columns": ["t_s", "counted", "returned", "active", "return_flow_m3_s", "gauge counts..."],
        "series": rows,
        "levels_columns": ["t_s", "level of each gauge above the floor [m]"],
        "levels": levels,
        "stopped": stopped,
        "excluded_oil": {
            "rule": "oil above the speed limit after a step's velocity update is taken out in that step and for good: not captured, not drained, and not brought back by the return, so the bath holds that much less; the run fails above the limit share, checked at every guard readback. max_speed_m_s and history contain the last speed of such oil",
            "speed_limit_m_s": solver.prm.speed_guard_fraction * solver.d.c0_m_s, "limit_share": EXCLUDED_LIMIT_PERCENT as f64 / 100.0,
            "particles": l.excluded, "volume_m3": l.excluded as f64 * vp, "share": l.excluded as f64 / n0 as f64,
            "series_columns": ["t_s", "excluded since the start"],
            // The ledger closes on every step, so the rest of the balance is the excluded oil.
            "series": rows.iter().map(|r| json!([r[0], (n0 as f64 + r[2] - r[1] - r[3]) as u64])).collect::<Vec<_>>(),
            "each_columns": ["t_s (end of the step)", "id", "x_m", "y_m", "z_m", "speed_m_s"],
            "each_at_most": EXCLUDED_LOG, "each": excluded,
        },
        "removed_and_collected": removed_and_collected(l.excluded, l.drained, case.particle_mass_kg(), solver.time_s),
        "memory": {
            "pool_bytes_per_liquid_slot": 12 + solver.pool.as_ref().map_or(0, |p| p.step_start_bytes_per_slot()),
            "note": "id 8 and free-stack entry 4; with particle shifting also the start of the step, 24; plus 1 bit per slot, and 1 MiB for the list of excluded oil. Cases without circulation allocate none of it",
        },
        "particles_total": particles, "particle_steps_per_s": particles as f64 * solver.steps_done as f64 / elapsed,
        "pass": pass,
    });
    Ok((report, pass))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::case::CaseFile;

    fn splash() -> SceneCase {
        let p = format!("{}/../../cases/splash_collector/splash_collector.json", env!("CARGO_MANIFEST_DIR"));
        match CaseFile::parse(&std::fs::read_to_string(p).unwrap()).unwrap() { CaseFile::Scene(c) => c, _ => panic!("scene") }
    }

    /// M1-084: 2 mm of 885 kg/m3 is 7.08e-6 kg each. The counts are those of the 2 mm run of M1-081.
    #[test]
    fn removed_and_collected_oil_have_mass_rate_and_ratio() {
        let m = splash().density_kg_m3 * 0.002f64.powi(3);
        let r = removed_and_collected(18, 4022, m, 0.3);
        let (w, near) = (&r["whole_run"], |v: &serde_json::Value, x: f64| (v.as_f64().unwrap() / x - 1.0).abs() < 1e-9);
        assert!(near(&w["removed_kg"], 1.2744e-4) && near(&w["collected_kg"], 0.02847576), "{w}");
        assert!(near(&w["removed_kg_s"], 4.248e-4) && near(&w["collected_kg_s"], 0.0949192), "{w}");
        assert!(near(&w["removed_over_collected"], 18.0 / 4022.0) && near(&w["to_s"], 0.3), "{w}");
        assert!(r["steady_window"].is_null() && r["steady_window_note"].as_str().unwrap().contains("verdict.py"), "{r}");
        // Nothing collected: not defined, never 0. Nothing removed: 0.
        for removed in [0, 18] {
            let w = &removed_and_collected(removed, 0, m, 0.3)["whole_run"];
            assert!(w["removed_over_collected"].is_null() && w["removed_over_collected_note"].as_str().unwrap().contains("not defined"), "{w}");
        }
        let w = &removed_and_collected(0, 5, m, 0.3)["whole_run"];
        assert!(w["removed_over_collected"] == 0.0 && w["removed_over_collected_note"].is_null(), "{w}");
        // Stopped in the first step: no time, no rate.
        assert!(removed_and_collected(1, 0, m, 0.0)["whole_run"]["removed_kg_s"].is_null());
    }

    #[test]
    fn splash_case_at_rest_is_clean_from_both_sides_of_every_wall() {
        let c = splash();
        let st = c.initial_state().unwrap();
        c.derive().unwrap();
        let r = c.rest_check(&st);
        assert_eq!(r["ok"], true, "{r}");
        assert!((r["level_m"].as_f64().unwrap() - (0.1364 - 0.0604)).abs() < 1e-9, "{r}");
        // Liquid reaches each wall it should touch: the first layer is half a spacing away, not more.
        for b in r["bodies"].as_array().unwrap() { assert!(b["nearest_liquid_m"].as_f64().unwrap() < 0.75 * c.spacing_m, "{b}"); }
        // The tank is hollow behind the window and has wall all around it.
        let w = &c.circulation.as_ref().unwrap().window;
        let tank = &st.walls[st.housing_walls + st.body_walls[0]..];
        assert!(tank.iter().all(|p| !(p[0] < 0.28 && (p[1] - w.centre_m[1]).abs() < 0.0475 && (p[2] - 0.052).abs() < 0.02)));
        let front = |y: f64, z: f64| tank.iter().filter(|p| p[0] < 0.276 && (p[1] - y).abs() < 0.002 && (p[2] - z).abs() < 0.002).count();
        assert!(front(0.1501, 0.0501) >= 3 && front(0.2001, 0.0261) >= 3 && front(0.2001, 0.0781) >= 3 && front(0.2581, 0.0501) >= 3);
        assert_eq!(st.groups.len(), st.walls.len());
        assert_eq!(crate::wcsph::body_spans(&st.groups, 2).unwrap()[1], ((st.housing_walls + st.body_walls[0]) as u32, st.walls.len() as u32));
        // Parked slots lie beyond every particle.
        assert!(st.domain.max[0] - st.walls.iter().map(|p| p[0]).fold(f64::MIN, f64::max) >= PARK_PAD_CELLS * 2.0 * 1.5 * c.spacing_m);
        // The check sees liquid on the wrong side: in the hollow tank, in the disk, outside the housing.
        for p in [[0.304, 0.05, 0.052], [0.134, 0.08, 0.052], [-0.002, 0.05, 0.05]] {
            let mut bad = st.clone();
            bad.fluid.push(p);
            assert_eq!(c.rest_check(&bad)["ok"], false, "{p:?}");
        }
    }

    /// M1-067: liquid in the housing walls is counted at the end of a run, with its depth behind a face, an edge and a corner.
    #[test]
    fn liquid_inside_the_housing_walls_is_counted_with_its_depth() {
        let c = splash();
        let ([x, y, z], dp) = (c.housing.size_m, c.spacing_m);
        let check = |fluid: &[[f64; 3]], inside: u64, deeper: u64, depth: f64| {
            let r = c.inside_housing_walls(fluid);
            assert_eq!((r["inside"].as_u64(), r["deeper_than_spacing"].as_u64()), (Some(inside), Some(deeper)), "{r}");
            assert!((r["max_depth_m"].as_f64().unwrap() - depth).abs() < 1e-12, "{r} instead of {depth}");
        };
        // The liquid at rest, the middle, points on the surface, and one in the disk: none is in a housing wall.
        check(&c.initial_state().unwrap().fluid, 0, 0, 0.0);
        let clean = [[0.5 * x, 0.5 * y, 0.5 * z], [0.0, 0.0, 0.0], [x, y, z], c.bodies[0].shape.centre()];
        check(&clean, 0, 0, 0.0);
        // Each of the six faces.
        for d in 0..3 {
            for (wall, out) in [(0.0, -1.0), (c.housing.size_m[d], 1.0)] {
                let mut p = clean[0];
                p[d] = wall + out * 0.5 * dp;
                check(&[p], 1, 0, 0.5 * dp);
                p[d] = wall + out * 1.5 * dp;
                check(&[p], 1, 1, 1.5 * dp);
            }
        }
        // Edge 3-4-5 and corner 1-2-2: the straight distance to the edge or corner, not the largest part of it.
        let u = 0.3 * dp;
        check(&[[-3.0 * u, y + 4.0 * u, 0.5 * z]], 1, 1, 5.0 * u);
        check(&[[x + u, -2.0 * u, z + 2.0 * u]], 1, 0, 3.0 * u);
        // All together: only what is in a wall counts, and the deepest gives the depth.
        let mixed = [clean[0], [-0.5 * dp, 0.5 * y, 0.5 * z], clean[3], [-3.0 * u, y + 4.0 * u, 0.5 * z], [x + u, -2.0 * u, z + 2.0 * u], [0.5 * x, y + 1.2 * dp, 0.5 * z]];
        check(&mixed, 4, 2, 1.5 * dp);
    }

    /// M1-056: every wall particle of the splash case has a unit normal that points to the liquid side.
    #[test]
    fn wall_normals_point_into_the_liquid() {
        let mut c = splash();
        c.wcsph.wall_dissipation_normal_only = true;
        let st = c.initial_state().unwrap();
        let (n, edge) = c.wall_normals(&st).unwrap();
        assert_eq!(n.len(), st.walls.len());
        assert!(n.iter().all(|v| (v.iter().map(|x| x * x).sum::<f64>().sqrt() - 1.0).abs() < 1e-12));
        println!("{} walls, {edge} at an edge", n.len());
        // Walking along the normal leaves the wall (a diagonal out of a corner is sqrt 3 times as long).
        let solids: Vec<_> = c.bodies.iter().map(|b| b.solid(1.0)).collect();
        let (tc, shell) = (c.bodies[1].shape.centre(), 3.0 * c.spacing_m);
        for ((p, v), &g) in st.walls.iter().zip(&n).zip(&st.groups) {
            let deep = 4.5 * c.spacing_m;
            // The tank is also filled deep inside along the floor and lid, out of reach of any liquid.
            if g == 2 && (p[0] - tc[0]).abs() < 0.04 - shell && (p[2] - tc[2]).abs() < 0.032 - shell { continue; }
            let inside = |s: f64| { let q: [f64; 3] = std::array::from_fn(|d| p[d] + s * v[d]);
                if g == 0 { (0..3).any(|d| q[d] < 0.0 || q[d] > (c.housing.size_m[d] / c.spacing_m).floor() * c.spacing_m) } else { solids[g as usize - 1].contains(q) } };
            assert!(!inside(3f64.sqrt() * deep), "{p:?} {v:?}");
        }
        // The disk only slides: its velocity has no part along any of its normals. The tank's faces on the floor and lid are no faces.
        let disk = st.housing_walls..st.housing_walls + st.body_walls[0];
        let o = c.bodies[0].shape.centre();
        for k in disk.clone() { let p = st.walls[k]; assert!((-(p[1] - o[1]) * n[k][0] + (p[0] - o[0]) * n[k][1]).abs() < 1e-15); }
        assert!(n[disk.end..].iter().all(|v| v[1] == 0.0));
        let at = |p: [f64; 3]| n[st.walls.iter().position(|w| (0..3).all(|d| (w[d] - p[d]).abs() < 1e-9)).unwrap()];
        assert_eq!(at([0.202, -0.002, 0.05]), [0.0, 1.0, 0.0]);
        assert_eq!(at([0.394, 0.102, 0.05]), [-1.0, 0.0, 0.0]);
        let corner = at([0.394, -0.002, 0.05]);
        assert!((corner[0] + 0.5f64.sqrt()).abs() < 1e-12 && (corner[1] - 0.5f64.sqrt()).abs() < 1e-12 && corner[2] == 0.0, "{corner:?}");
        assert_eq!(c.init_report(&st)["wall_normals"]["at_an_edge_or_corner"], edge);
        // Gears give none.
        let CaseFile::Scene(gears) = CaseFile::parse(include_str!("../../../cases/two_body/two_gears.json")).unwrap() else { panic!() };
        assert!(gears.wall_normals(&gears.initial_state().unwrap()).unwrap_err().contains("no wall normals for the gear"));
    }

    /// The opening between wall particles is up to a spacing wider than the rectangle: liquid that slips in at the edge is
    /// counted too, liquid that only presses against the wall beside the window is not.
    #[test]
    fn liquid_entering_at_the_window_edge_is_counted() {
        let c = splash();
        let (w, dp) = (&c.circulation.as_ref().unwrap().window, c.spacing_m);
        let outlets = w.outlets(dp).unwrap();
        // Steps of 0.1 mm along +x from 1 mm in front of the face to `depth` behind it, at (y, z) off the window centre.
        let count = |y: f64, z: f64, depth: f64| -> usize {
            let at = |k: i32| [w.centre_m[0] - 0.00103 + k as f64 * 1e-4, w.centre_m[1] + y, w.centre_m[2] + z];
            let steps = ((depth + 0.00103) / 1e-4) as i32;
            (0..steps).any(|k| outlets.iter().any(|o| o.drains(&o.frame().unwrap(), at(k), at(k + 1)))) as usize
        };
        assert_eq!((count(0.0, 0.0, 0.0005), count(0.0475 + 0.002, 0.0, 0.006), count(0.0, 0.0215, 0.006)), (1, 1, 1));
        assert_eq!((count(0.0, 0.0215, 0.5 * dp), count(0.0, 0.02 + 1.5 * dp, 0.006)), (0, 0));
    }

    #[test]
    fn circulation_is_validated() {
        let ok = splash();
        ok.validate().unwrap();
        let bad = |f: &dyn Fn(&mut SceneCase)| { let mut c = ok.clone(); f(&mut c); c.derive().is_err() };
        fn circ(c: &mut SceneCase) -> &mut Circulation { c.circulation.as_mut().unwrap() }
        assert!(bad(&|c| circ(c).window.body = "disk".into()));
        assert!(bad(&|c| circ(c).window.centre_m[0] = 0.27)); // not in the face
        assert!(bad(&|c| circ(c).window.normal = [-1.0, 0.0, 0.0])); // the far face
        assert!(bad(&|c| circ(c).window.half_extents_m[1] = 0.025)); // too close to the edge
        assert!(bad(&|c| circ(c).return_flow.as_mut().unwrap().centre_m[1] = 0.07)); // below the level
        assert!(bad(&|c| circ(c).return_flow.as_mut().unwrap().centre_m[0] = 0.33)); // in the tank
        assert!(bad(&|c| circ(c).readback_interval_steps = 5000)); // slower than the averaging
        assert!(bad(&|c| c.fill_height_m = 0.0775)); // level not on a lattice plane
        assert!(bad(&|c| if let Shape::Box { centre_m, .. } = &mut c.bodies[1].shape { centre_m[0] = 0.22 })); // into the disk
        assert!(bad(&|c| if let Shape::Box { centre_m, .. } = &mut c.bodies[1].shape { centre_m[2] = 0.036 })); // 4 mm gap to the wall
        // Counting without a return is allowed, and old cases have no new key.
        assert!(!bad(&|c| circ(c).return_flow = None));
        let CaseFile::Scene(old) = CaseFile::parse(include_str!("../../../cases/two_body/two_gears.json")).unwrap() else { panic!() };
        assert!(old.circulation.is_none() && serde_json::to_value(&old).unwrap().get("circulation").is_none());
    }

    fn fzg_cpt_scene() -> SceneCase {
        use crate::gear_sump::InvoluteGear;
        let omega1 = 2.0 * PI * 540.0 / 60.0; // OP-03: 540 rpm CCW
        let omega2 = -omega1 * (16.0 / 24.0); // 360 rpm CW
        SceneCase {
            housing: Housing { size_m: [0.260, 0.171, 0.056] },
            bodies: vec![
                BodySpec {
                    label: "pinion".into(),
                    shape: Shape::InvoluteGear(InvoluteGear {
                        centre_m: [0.08425, 0.0855, 0.028],
                        module_m: 4.5e-3,
                        teeth: 16,
                        pressure_angle_deg: 20.0,
                        profile_shift: 0.182,
                        tip_diameter_m: 82.5e-3,
                        root_diameter_m: 62.39e-3,
                        face_width_m: 14.0e-3,
                    }),
                    start_angle_rad: 0.0,
                    omega_rad_s: Some(omega1),
                    ramp_s: 0.05,
                },
                BodySpec {
                    label: "wheel".into(),
                    shape: Shape::InvoluteGear(InvoluteGear {
                        centre_m: [0.17575, 0.0855, 0.028],
                        module_m: 4.5e-3,
                        teeth: 24,
                        pressure_angle_deg: 20.0,
                        profile_shift: 0.171,
                        tip_diameter_m: 118.4e-3,
                        root_diameter_m: 98.29e-3,
                        face_width_m: 14.0e-3,
                    }),
                    start_angle_rad: PI / 24.0,
                    omega_rad_s: Some(omega2),
                    ramp_s: 0.05,
                },
            ],
            circulation: None,
            fill_height_m: 0.0533,
            spacing_m: 0.004,
            density_kg_m3: 864.0,
            sound_speed_m_s: 25.0,
            clearance_spacings: 0.5,
            max_particles: 500_000,
            sample_every_steps: 200,
            step_average_body_loads: false,
            wcsph: WcsphParams {
                h_ratio: 1.5,
                viscosity_pa_s: 864.0 * 95e-6,
                gravity_m_s2: 9.81,
                wall_layers: 3,
                cfl: 0.25,
                viscous_cfl: 0.125,
                end_time_s: 1.0,
                ..WcsphParams::default()
            },
        }
    }

    #[test]
    fn meshing_fzg_cpt_gear_pair_validates_and_initialises() {
        let c = fzg_cpt_scene();
        c.validate().unwrap();
        let st = c.initial_state().unwrap();
        let rep = c.init_report(&st);
        assert_eq!(rep["fluid_inside_bodies"], 0, "{rep}");
        assert!(st.fluid.len() > 10_000);
        assert_eq!(st.body_walls.len(), 2);
        assert!(st.body_walls[0] > 100 && st.body_walls[1] > 100);
        // Stationary meshing pair also passes.
        let mut still = c.clone();
        still.bodies[0].omega_rad_s = None;
        still.bodies[1].omega_rad_s = None;
        still.validate().unwrap();
    }

    #[test]
    fn meshing_validation_rejects_bad_phase_ratio_direction_and_non_gears() {
        let base = fzg_cpt_scene();
        // Bad start_angle_rad: tooth-on-tooth collision.
        let mut bad_phase = base.clone();
        bad_phase.bodies[1].start_angle_rad = 0.0;
        assert!(bad_phase.validate().unwrap_err().contains("overlap"), "tooth-on-tooth should fail");
        // Wrong speed ratio.
        let mut bad_ratio = base.clone();
        bad_ratio.bodies[1].omega_rad_s = Some(bad_ratio.bodies[1].omega_rad_s.unwrap() * 1.01);
        assert!(bad_ratio.validate().unwrap_err().contains("speed ratio"));
        // Same-direction gears.
        let mut same_dir = base.clone();
        same_dir.bodies[1].omega_rad_s = Some(same_dir.bodies[1].omega_rad_s.unwrap().abs());
        assert!(same_dir.validate().unwrap_err().contains("counter-rotate"));
        // Mismatched ramp_s.
        let mut bad_ramp = base.clone();
        bad_ramp.bodies[1].ramp_s = 0.10;
        assert!(bad_ramp.validate().unwrap_err().contains("ramp_s"));
        // One moving, one stationary.
        let mut one_still = base.clone();
        one_still.bodies[1].omega_rad_s = None;
        assert!(one_still.validate().is_err());
        // Overlapping non-gear cylinders still fail.
        let mut cyls = base.clone();
        cyls.bodies[0].shape = Shape::Cylinder { centre_m: [0.08425, 0.0855, 0.028], radius_m: 0.04125, length_m: 0.014 };
        cyls.bodies[1].shape = Shape::Cylinder { centre_m: [0.17575, 0.0855, 0.028], radius_m: 0.0592, length_m: 0.014 };
        assert!(cyls.validate().unwrap_err().contains("overlap or are closer than one kernel support"));
    }

    #[test]
    fn fzg_cpt_scene_wall_shapes_and_build_maps() {
        let mut c = fzg_cpt_scene();
        c.spacing_m = 0.002;
        c.wcsph.h_ratio = 1.3;
        c.wcsph.exact_wall_map = true;
        c.validate().unwrap();
        let shapes = c.wall_shapes().expect("FZG C-PT involute gears should produce wall shapes");
        assert_eq!(shapes.len(), 3, "housing + pinion + wheel");
        assert_eq!(shapes[0].0, 0);
        assert_eq!(shapes[1].0, 1);
        assert_eq!(shapes[2].0, 2);
        let h = c.wcsph.h_ratio * c.spacing_m;
        let t0 = std::time::Instant::now();
        let maps = c.build_wall_maps(h)
            .expect("build_wall_maps should succeed within MAX_MAP_NODES");
        println!("FZG C-PT build_wall_maps (housing + pinion + wheel, dp=2mm, h=2.6mm): elapsed={:.2?}", t0.elapsed());
        assert_eq!(maps.len(), 3);
        assert_eq!(maps[0].group, 0);
        assert_eq!(maps[0].start_angle_rad, 0.0);
        assert_eq!(maps[1].group, 1);
        assert_eq!(maps[1].start_angle_rad, 0.0);
        assert_eq!(maps[2].group, 2);
        assert_eq!(maps[2].start_angle_rad, PI / 24.0);
        for m in &maps {
            let nodes: u64 = m.dims.iter().map(|&d| d as u64).product();
            assert!(nodes <= crate::wall_map::MAX_MAP_NODES);
        }
        // Legacy Shape::Gear remains refused by wall_shapes().
        let CaseFile::Scene(gears) = CaseFile::parse(include_str!("../../../cases/two_body/two_gears.json")).unwrap() else { panic!() };
        assert!(gears.wall_shapes().unwrap_err().contains("no wall map for the gear"));
    }
}
