//! General case schema (M1-013): one loader for every case file ([`CaseFile::parse`]), a [`Boundary`]
//! interface for immersed solids, and an N-body lattice builder ([`lattice_state`]) that turns a box
//! housing plus any number of (moving) solids into fluid and wall particles.
//!
//! Wall groups: 0 = stationary (housing), k >= 1 = the walls of body k - 1, moved by its
//! [`RotatingBody`] in [`crate::wcsph::Solver::step`] (one launch per body over its wall span; the
//! builder appends bodies one after another, so the spans are disjoint and the per-step kinematics work
//! is O(n_wall) for any number of bodies).
//!
//! Production callers: `main.rs` parses every case file through [`CaseFile::parse`]; the
//! `gear_sump` runner ([`crate::gear_sump::GearSumpCase::initial_state`]) and the `scene` runner
//! ([`crate::scene`]) build their particles with [`lattice_state`]. Existing case blocks (`couette`,
//! `gear_sump`, `dam_break`, `tank_drain`, plain tank) stay loadable unchanged; `scene` is the
//! data-driven N-body block.
use serde::{Deserialize, Serialize};

use crate::gear_sump::{Gear, GearDistance, Housing, InvoluteGear, InvoluteGearDistance};
use crate::kinematics::RotatingBody;
use crate::neighbours::Domain;

/// Upper bound on bodies per case: the builder tests each lattice point against every body's bounding
/// box once at initialisation (O(points x bodies)); the step cost does not depend on it.
pub const MAX_BODIES: usize = 64;

/// A solid immersed in the fluid lattice, at its rest pose (t = 0). [`Boundary::solid`] prepares the
/// distance queries once per build (`cap`: distances >= cap may be returned as any value >= cap).
pub trait Boundary {
    fn label(&self) -> &str;
    /// Prescribed motion (None: stationary solid, walls get group 0 semantics but their own group id).
    fn motion(&self) -> Option<RotatingBody>;
    fn solid(&self, cap: f64) -> Box<dyn Solid + '_>;
    /// Point-in-solid test with the body turned by `angle` about its axis (geometry checks).
    fn contains_turned(&self, p: [f64; 3], angle: f64) -> bool;
}

/// Prepared point queries of a [`Boundary`] at its rest pose.
pub trait Solid {
    /// Cheap bounding test: false only if p is farther than `margin` from the solid.
    fn near(&self, p: [f64; 3], margin: f64) -> bool;
    fn contains(&self, p: [f64; 3]) -> bool;
    /// Unsigned distance to the surface (exact below the cap given to [`Boundary::solid`]).
    fn distance(&self, p: [f64; 3]) -> f64;
}

fn turn_back(p: [f64; 3], c: [f64; 3], angle: f64) -> [f64; 3] {
    if angle == 0.0 { return p; }
    let (s, co) = angle.sin_cos();
    let (x, y) = (p[0] - c[0], p[1] - c[1]);
    [c[0] + co * x + s * y, c[1] - s * x + co * y, p[2]]
}

/// Shape of a scene body, centred on `centre_m`: gear and cylinder are extruded along z; a box is axis-aligned and fixed (M1-050).
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum Shape {
    Gear(Gear),
    InvoluteGear(InvoluteGear),
    Cylinder { centre_m: [f64; 3], radius_m: f64, length_m: f64 },
    Box { centre_m: [f64; 3], size_m: [f64; 3] },
}

impl Shape {
    pub fn centre(&self) -> [f64; 3] {
        match self {
            Shape::Gear(g) => g.centre_m,
            Shape::InvoluteGear(g) => g.centre_m,
            Shape::Cylinder { centre_m, .. } | Shape::Box { centre_m, .. } => *centre_m,
        }
    }
    /// Radius of the swept disc about the axis (box: of the circle around it) and the axial half length.
    pub fn extent(&self) -> (f64, f64) {
        match self {
            Shape::Gear(g) => (g.tip_radius_m, 0.5 * g.face_width_m),
            Shape::InvoluteGear(g) => (g.tip_radius_m(), 0.5 * g.face_width_m),
            Shape::Cylinder { radius_m, length_m, .. } => (*radius_m, 0.5 * length_m),
            Shape::Box { size_m, .. } => (0.5 * size_m[0].hypot(size_m[1]), 0.5 * size_m[2]),
        }
    }
    /// Axis-aligned bounds (min, max) of the shape over a full turn.
    pub fn bounds(&self) -> ([f64; 3], [f64; 3]) {
        let (c, (r, hz)) = (self.centre(), self.extent());
        let h = match self { Shape::Box { size_m, .. } => size_m.map(|s| 0.5 * s), _ => [r, r, hz] };
        (std::array::from_fn(|d| c[d] - h[d]), std::array::from_fn(|d| c[d] + h[d]))
    }
    pub fn validate(&self) -> Result<(), String> {
        match self {
            Shape::Gear(g) => g.validate(),
            Shape::InvoluteGear(g) => g.validate(),
            Shape::Cylinder { centre_m, radius_m, length_m } => {
                if !(radius_m.is_finite() && *radius_m > 0.0 && length_m.is_finite() && *length_m > 0.0 && centre_m.iter().all(|v| v.is_finite())) {
                    return Err("cylinder: radius_m, length_m must be finite and > 0, centre_m finite".into());
                }
                Ok(())
            }
            Shape::Box { centre_m, size_m } => {
                if !(size_m.iter().all(|v| v.is_finite() && *v > 0.0) && centre_m.iter().all(|v| v.is_finite())) {
                    return Err("box: size_m must be finite and > 0, centre_m finite".into());
                }
                Ok(())
            }
        }
    }
}

/// One body of a data-driven case: a shape, a starting angle about +z and an optional rotation about
/// the shape's own z axis.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BodySpec {
    pub label: String,
    pub shape: Shape,
    /// Starting angle [rad] about +z through the shape centre, applied before the fill.
    #[serde(default)]
    pub start_angle_rad: f64,
    /// Final angular speed [rad/s] about +z and linear ramp [s]; absent = stationary.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub omega_rad_s: Option<f64>,
    #[serde(default)]
    pub ramp_s: f64,
}

impl BodySpec {
    pub fn validate(&self) -> Result<(), String> {
        self.shape.validate().map_err(|e| format!("body {}: {e}", self.label))?;
        if !self.start_angle_rad.is_finite() || !(self.ramp_s >= 0.0 && self.ramp_s.is_finite()) || self.omega_rad_s.is_some_and(|w| !w.is_finite()) {
            return Err(format!("body {}: start_angle_rad, omega_rad_s finite and ramp_s >= 0", self.label));
        }
        if matches!(self.shape, Shape::Box { .. }) && (self.start_angle_rad != 0.0 || self.omega_rad_s.is_some()) {
            return Err(format!("body {}: a box is fixed and axis-aligned (no start_angle_rad, no omega_rad_s)", self.label));
        }
        Ok(())
    }
}

/// Distance to the faces of an axis-aligned box along each axis: negative inside.
fn box_offsets(p: [f64; 3], c: [f64; 3], size: [f64; 3]) -> [f64; 3] { std::array::from_fn(|d| (p[d] - c[d]).abs() - 0.5 * size[d]) }

/// Distance queries of a [`BodySpec`] (starting angle folded in).
struct BodySolid<'a> {
    spec: &'a BodySpec,
    gear: Option<GearDistance<'a>>,
    involute_gear: Option<InvoluteGearDistance<'a>>,
}

impl BodySolid<'_> {
    fn rest(&self, p: [f64; 3]) -> [f64; 3] { turn_back(p, self.spec.shape.centre(), self.spec.start_angle_rad) }
}

impl Solid for BodySolid<'_> {
    fn near(&self, p: [f64; 3], margin: f64) -> bool {
        let c = self.spec.shape.centre();
        let (r, hz) = self.spec.shape.extent();
        ((p[0] - c[0]).powi(2) + (p[1] - c[1]).powi(2)).sqrt() <= r + margin && (p[2] - c[2]).abs() <= hz + margin
    }
    fn contains(&self, p: [f64; 3]) -> bool {
        let q = self.rest(p);
        match &self.spec.shape {
            Shape::Gear(g) => g.contains(q),
            Shape::InvoluteGear(g) => g.contains(q),
            Shape::Cylinder { centre_m: c, radius_m, length_m } =>
                ((q[0] - c[0]).powi(2) + (q[1] - c[1]).powi(2)).sqrt() <= *radius_m && (q[2] - c[2]).abs() <= 0.5 * length_m,
            Shape::Box { centre_m, size_m } => box_offsets(q, *centre_m, *size_m).iter().all(|d| *d <= 0.0),
        }
    }
    fn distance(&self, p: [f64; 3]) -> f64 {
        let q = self.rest(p);
        match (&self.spec.shape, &self.gear, &self.involute_gear) {
            (Shape::Gear(_), Some(gd), _) => gd.distance(q),
            (Shape::InvoluteGear(_), _, Some(gd)) => gd.distance(q),
            (Shape::Cylinder { centre_m: c, radius_m, length_m }, _, _) => {
                let dr = ((q[0] - c[0]).powi(2) + (q[1] - c[1]).powi(2)).sqrt() - radius_m;
                let dz = (q[2] - c[2]).abs() - 0.5 * length_m;
                if dr <= 0.0 && dz <= 0.0 { (-dr).min(-dz) } else { (dr.max(0.0).powi(2) + dz.max(0.0).powi(2)).sqrt() }
            }
            (Shape::Box { centre_m, size_m }, _, _) => {
                let d = box_offsets(q, *centre_m, *size_m);
                if d.iter().all(|v| *v <= 0.0) { d.iter().fold(f64::INFINITY, |a, v| a.min(-v)) } else { d.iter().map(|v| v.max(0.0).powi(2)).sum::<f64>().sqrt() }
            }
            _ => unreachable!("gear distance prepared in solid()"),
        }
    }
}

impl Boundary for BodySpec {
    fn label(&self) -> &str { &self.label }
    fn motion(&self) -> Option<RotatingBody> {
        self.omega_rad_s.map(|w| RotatingBody { origin_m: self.shape.centre(), axis: [0.0, 0.0, 1.0], omega_rad_s: w, ramp_s: self.ramp_s })
    }
    fn solid(&self, cap: f64) -> Box<dyn Solid + '_> {
        let gear = match &self.shape { Shape::Gear(g) => Some(GearDistance::new(g, cap)), _ => None };
        let involute_gear = match &self.shape { Shape::InvoluteGear(g) => Some(InvoluteGearDistance::new(g, cap)), _ => None };
        Box::new(BodySolid { spec: self, gear, involute_gear })
    }
    fn contains_turned(&self, p: [f64; 3], angle: f64) -> bool {
        let s = BodySolid { spec: self, gear: None, involute_gear: None };
        s.contains(turn_back(p, self.shape.centre(), angle))
    }
}

/// Fluid and wall particles of a housing with N bodies.
#[derive(Debug, Clone, PartialEq)]
pub struct LatticeState {
    pub fluid: Vec<[f64; 3]>,
    /// Housing walls first, then each body's walls in body order.
    pub walls: Vec<[f64; 3]>,
    /// 0 for housing walls, k + 1 for the walls of body k.
    pub groups: Vec<u32>,
    pub housing_walls: usize,
    pub body_walls: Vec<usize>,
    /// Lattice points in the fill region left empty because they were inside a body / within the clearance.
    pub excluded_inside: usize,
    pub excluded_clearance: usize,
    pub domain: Domain,
}

/// Build the cell-centred lattice (spacing `dp`) of a closed box `housing` with `layers` wall layers
/// outside it. Interior points inside a body become that body's wall particles if they lie within
/// `layers · dp` of its surface; points where `fill(p)` holds become fluid unless they are inside a body
/// or closer than `clearance` to any surface. A point inside several bodies belongs to the first.
/// With one body this reproduces the M1-003 gear-sump builder point for point.
pub fn lattice_state(housing: &Housing, dp: f64, layers: u32, clearance: f64, bodies: &[&dyn Boundary],
                     fill: impl Fn([f64; 3]) -> bool) -> Result<LatticeState, String> {
    if bodies.len() > MAX_BODIES { return Err(format!("{} bodies exceed MAX_BODIES = {MAX_BODIES}", bodies.len())); }
    let n: [i64; 3] = std::array::from_fn(|d| (housing.size_m[d] / dp * (1.0 + 1e-9)).floor() as i64);
    let [nx, ny, nz] = n;
    let l = layers as i64;
    let at = |i: i64, j: i64, k: i64| [(i as f64 + 0.5) * dp, (j as f64 + 0.5) * dp, (k as f64 + 0.5) * dp];
    let shell = l as f64 * dp;
    let margin = clearance.max(shell) + dp;
    let solids: Vec<Box<dyn Solid + '_>> = bodies.iter().map(|b| b.solid(shell.max(clearance) + dp)).collect();
    let (mut fluid, mut ex_in, mut ex_cl) = (Vec::new(), 0usize, 0usize);
    let mut walls = Vec::new();
    let mut body_walls: Vec<Vec<[f64; 3]>> = vec![Vec::new(); bodies.len()];
    let mut near: Vec<usize> = Vec::with_capacity(bodies.len());
    for k in -l..nz + l {
        for j in -l..ny + l {
            for i in -l..nx + l {
                let p = at(i, j, k);
                let interior = i >= 0 && i < nx && j >= 0 && j < ny && k >= 0 && k < nz;
                if !interior { walls.push(p); continue; }
                near.clear();
                near.extend((0..solids.len()).filter(|&b| solids[b].near(p, margin)));
                let filled = fill(p);
                if let Some(&b) = near.iter().find(|&&b| solids[b].contains(p)) {
                    if solids[b].distance(p) < shell { body_walls[b].push(p); }
                    if filled { ex_in += 1; }
                    continue;
                }
                if !filled { continue; }
                let dist = near.iter().map(|&b| solids[b].distance(p)).fold(f64::INFINITY, f64::min);
                if dist < clearance || housing.interior_distance(p) < clearance { ex_cl += 1; continue; }
                fluid.push(p);
            }
        }
    }
    let housing_walls = walls.len();
    let mut groups = vec![0u32; housing_walls];
    let counts: Vec<usize> = body_walls.iter().map(Vec::len).collect();
    for (b, bw) in body_walls.into_iter().enumerate() {
        groups.extend(std::iter::repeat_n(b as u32 + 1, bw.len()));
        walls.extend(bw);
    }
    let pad = shell;
    let h = housing.size_m;
    Ok(LatticeState {
        fluid, walls, groups, housing_walls, body_walls: counts, excluded_inside: ex_in, excluded_clearance: ex_cl,
        domain: Domain { min: [-pad; 3], max: [h[0] + pad, h[1] + pad, h[2] + pad] },
    })
}

/// Every case file the CLI accepts, by its top-level block. Legacy blocks keep their M0/M1 schemas.
#[derive(Debug, Clone)]
pub enum CaseFile {
    Couette(crate::couette::CouetteCase),
    DamBreak(crate::dam_break::DamBreakCase),
    TankDrain(crate::tank_drain::TankDrainCase),
    GearSump(crate::gear_sump::GearSumpCase),
    Scene(crate::scene::SceneCase),
    /// Plain tank (M0-001 / M1-001 hydrostatic): the top level is the tank itself.
    Tank(crate::TankCase),
}

impl CaseFile {
    pub fn parse(text: &str) -> Result<Self, String> {
        let mut value: serde_json::Value = serde_json::from_str(text).map_err(|e| format!("invalid JSON: {e}"))?;
        // M1-074: a named profile becomes its terms here, where a contradiction in the file is still visible.
        let block_name = ["couette", "dam_break", "tank_drain", "gear_sump", "scene"].into_iter().find(|b| value.get(b).is_some());
        let holder = match block_name { Some(b) => &mut value[b], None => &mut value };
        let profile = holder.get("wcsph").is_some_and(|w| w.get("scheme_profile").is_some());
        if let Some(w) = holder.get_mut("wcsph") { crate::wcsph::expand_profile(w)?; }
        fn block<T: serde::de::DeserializeOwned>(v: &serde_json::Value, name: &str) -> Result<T, String> {
            serde_json::from_value(v.clone()).map_err(|e| format!("invalid {name} case: {e}"))
        }
        let case = if let Some(c) = value.get("couette") { CaseFile::Couette(block(c, "couette")?) }
        else if let Some(c) = value.get("dam_break") { CaseFile::DamBreak(block(c, "dam_break")?) }
        else if let Some(c) = value.get("tank_drain") { CaseFile::TankDrain(block(c, "tank_drain")?) }
        else if let Some(c) = value.get("gear_sump") { CaseFile::GearSump(block(c, "gear_sump")?) }
        else if let Some(c) = value.get("scene") { CaseFile::Scene(block(c, "scene")?) }
        else if profile { CaseFile::Tank(block(&value, "tank")?) }
        else { CaseFile::Tank(serde_json::from_str(text).map_err(|e| format!("invalid case: {e}"))?) };
        // M1-115: refused where particles have no ids.
        let (reorder_every, has_ids) = match &case {
            CaseFile::Scene(c) => (c.wcsph.reorder_every, c.circulation.is_some()),
            CaseFile::TankDrain(c) => (c.wcsph.reorder_every, true),
            CaseFile::Couette(c) => (c.wcsph.reorder_every, false),
            CaseFile::DamBreak(c) => (c.wcsph.reorder_every, false),
            CaseFile::GearSump(c) => (c.wcsph.reorder_every, false),
            CaseFile::Tank(c) => (c.wcsph.as_ref().map_or(0, |w| w.reorder_every), false),
        };
        crate::cell_order::check(reorder_every, has_ids)?;
        Ok(case)
    }
    pub fn kind(&self) -> &'static str {
        match self {
            CaseFile::Couette(_) => "couette", CaseFile::DamBreak(_) => "dam_break", CaseFile::TankDrain(_) => "tank_drain",
            CaseFile::GearSump(_) => "gear_sump", CaseFile::Scene(_) => "scene", CaseFile::Tank(_) => "tank",
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn read(p: &str) -> String { std::fs::read_to_string(format!("{}/../../{p}", env!("CARGO_MANIFEST_DIR"))).unwrap() }

    #[test]
    fn every_bundled_case_file_parses() {
        let root = format!("{}/../../cases", env!("CARGO_MANIFEST_DIR"));
        let mut n = 0;
        for dir in std::fs::read_dir(&root).unwrap() {
            for f in std::fs::read_dir(dir.unwrap().path()).unwrap() {
                let p = f.unwrap().path();
                if p.extension().and_then(|e| e.to_str()) != Some("json") { continue; }
                let c = CaseFile::parse(&std::fs::read_to_string(&p).unwrap()).unwrap_or_else(|e| panic!("{}: {e}", p.display()));
                let want = p.parent().unwrap().file_name().unwrap().to_str().unwrap();
                let want = match want { "hydrostatic" | "tank" => "tank", "two_body" | "splash_collector" => "scene", w => w };
                assert_eq!(c.kind(), want, "{}", p.display());
                n += 1;
            }
        }
        assert!(n >= 29, "{n} case files");
    }

    #[test]
    fn two_body_scene_case_builds_disjoint_contiguous_groups() {
        let CaseFile::Scene(s) = CaseFile::parse(&read("cases/two_body/two_gears.json")).unwrap() else { panic!() };
        let st = s.initial_state().unwrap();
        assert_eq!(st.body_walls.len(), 2);
        assert!(st.body_walls.iter().all(|&n| n > 100));
        let spans = crate::wcsph::body_spans(&st.groups, 2).unwrap();
        assert_eq!(spans[0], (st.housing_walls as u32, (st.housing_walls + st.body_walls[0]) as u32));
        assert_eq!(spans[1].1 as usize, st.walls.len());
        for (b, spec) in s.bodies.iter().enumerate() {
            let sol = spec.solid(1.0);
            assert!(st.fluid.iter().all(|p| !sol.contains(*p)), "fluid inside body {b}");
        }
    }

    #[test]
    fn cylinder_distance_and_containment() {
        let b = BodySpec { label: "c".into(), shape: Shape::Cylinder { centre_m: [0.0; 3], radius_m: 1.0, length_m: 2.0 }, start_angle_rad: 0.3, omega_rad_s: None, ramp_s: 0.0 };
        let s = b.solid(1.0);
        assert!(s.contains([0.5, 0.0, 0.0]) && !s.contains([1.1, 0.0, 0.0]));
        assert!((s.distance([0.5, 0.0, 0.0]) - 0.5).abs() < 1e-12);
        assert!((s.distance([2.0, 0.0, 0.0]) - 1.0).abs() < 1e-12);
        assert!((s.distance([0.0, 0.0, 0.9]) - 0.1).abs() < 1e-12);
        assert!(b.motion().is_none());
    }

    #[test]
    fn box_distance_and_containment() {
        let b = BodySpec { label: "b".into(), shape: Shape::Box { centre_m: [1.0, 2.0, 3.0], size_m: [2.0, 4.0, 6.0] }, start_angle_rad: 0.0, omega_rad_s: None, ramp_s: 0.0 };
        b.validate().unwrap();
        let s = b.solid(1.0);
        assert!(s.contains([0.1, 0.1, 0.1]) && s.contains([2.0, 4.0, 6.0]) && !s.contains([2.1, 2.0, 3.0]));
        assert!((s.distance([1.5, 2.0, 3.0]) - 0.5).abs() < 1e-12 && (s.distance([1.0, 3.8, 3.0]) - 0.2).abs() < 1e-12);
        assert!((s.distance([5.0, 8.0, 3.0]) - 5.0).abs() < 1e-12); // edge: 3-4-5
        assert!(s.near([0.0, 0.0, 0.0], 0.0) && s.near([2.05, 2.0, 3.0], 0.1));
        assert_eq!(b.shape.bounds(), ([0.0; 3], [2.0, 4.0, 6.0]));
        assert!(BodySpec { omega_rad_s: Some(1.0), ..b.clone() }.validate().is_err() && BodySpec { start_angle_rad: 0.1, ..b.clone() }.validate().is_err());
    }

    #[test]
    fn body_spans_reject_group_without_body() {
        assert!(crate::wcsph::body_spans(&[0, 1, 2], 1).is_err());
        assert_eq!(crate::wcsph::body_spans(&[0, 2, 2, 0], 2).unwrap(), vec![(0, 0), (1, 3)]);
    }

    #[test]
    fn involute_gear_body_spec_serde_and_solid() {
        let g = InvoluteGear {
            centre_m: [0.08425, 0.0855, 0.028],
            module_m: 4.5e-3,
            teeth: 16,
            pressure_angle_deg: 20.0,
            profile_shift: 0.182,
            tip_diameter_m: 82.5e-3,
            root_diameter_m: 62.39e-3,
            face_width_m: 14.0e-3,
        };
        let b = BodySpec { label: "pinion".into(), shape: Shape::InvoluteGear(g), start_angle_rad: 0.0, omega_rad_s: Some(56.5), ramp_s: 0.05 };
        b.validate().unwrap();
        let json = serde_json::to_string(&b).unwrap();
        assert!(json.contains("\"involute_gear\""), "{json}");
        let back: BodySpec = serde_json::from_str(&json).unwrap();
        assert_eq!(back, b);
        let s = b.solid(0.01);
        assert!(s.contains([0.08425 + 0.041, 0.0855, 0.028]));
        assert!(!s.contains([0.08425 + 0.042, 0.0855, 0.028]));
        assert!((s.distance([0.08425 + 0.04325, 0.0855, 0.028]) - 0.002).abs() < 2e-6);
        assert!(!b.contains_turned([0.08425 + 0.041, 0.0855, 0.028], std::f64::consts::PI / 16.0));
    }

    /// M1-115: only a case whose particles have ids may ask for the cell order, and a case file that does not ask says nothing about it.
    #[test]
    fn the_cell_order_is_for_cases_with_particle_ids() {
        let with = |path: &str, block: &str| {
            let mut v: serde_json::Value = serde_json::from_str(&read(path)).unwrap();
            v[block]["wcsph"]["reorder_every"] = 1000.into();
            CaseFile::parse(&v.to_string())
        };
        let CaseFile::Scene(c) = with("cases/splash_collector/splash_collector.json", "scene").unwrap() else { panic!("scene") };
        c.validate().unwrap();
        assert_eq!(serde_json::to_value(&c).unwrap()["wcsph"]["reorder_every"], 1000);
        with("cases/tank_drain/tank_drain_q70.json", "tank_drain").unwrap();
        let CaseFile::Scene(plain) = CaseFile::parse(&read("cases/splash_collector/splash_collector.json")).unwrap() else { panic!("scene") };
        assert!(serde_json::to_value(&plain).unwrap()["wcsph"].get("reorder_every").is_none(), "off: the record is as before");
        for (path, block) in [("cases/two_body/two_gears.json", "scene"), ("cases/gear_sump/gear_sump.json", "gear_sump"), ("cases/couette/couette.json", "couette"), ("cases/dam_break/lobovsky_h300.json", "dam_break")] {
            let e = with(path, block).unwrap_err();
            assert!(e.contains("wcsph.reorder_every") && e.contains("particle pool"), "{path}: {e}");
        }
    }
}
