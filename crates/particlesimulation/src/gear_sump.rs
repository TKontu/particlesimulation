//! Bundled simplified gear in a sump (M1-003): one rigid gear, generated in code from a few
//! parameters (no CAD), turning about a horizontal z axis, partly immersed in liquid inside a
//! closed stationary box housing, gravity along −y.
//!
//! Geometry is defined by plain point-in-solid predicates ([`Gear::contains`], [`Housing::contains_solid`]);
//! they are the source of truth for the initial-state geometry check ([`check_geometry`]). Both solids are
//! represented in the solver by dummy wall particles on the fluid lattice (M1-001 / M1-002 model): the
//! housing by `wall_layers` layers outside the interior box (group 0, stationary), the gear by the lattice
//! points inside it within `wall_layers · dp` of its surface (group 1, rotated rigidly by the M1-002 motion
//! path each step).
//!
//! Production caller: the CLI `run` path (`main.rs`) for a case file with a `"gear_sump"` block
//! (`--init-only` builds the initial state and reports it without a device).
//!
//! M1-004 adds an optional planar collector (`"collector"` block, [`crate::collector::Collector`]) with an
//! observation window, a cumulative capture CSV and a mass balance, and an optional starting gear angle.
//! Without a collector block the M1-003 run is unchanged.
use serde::{Deserialize, Serialize};
use serde_json::json;
use std::collections::HashMap;
use std::f64::consts::PI;

use crate::collector::{write_curve_csv, Collector, MassBalance};
use crate::kinematics::RotatingBody;
use crate::neighbours::Domain;
use crate::wcsph::{eos_density, Derived, Solver, WallGeometry, WcsphParams};
use crate::Gpu;

/// Spur gear with straight-sided (rectangular) teeth on a root disc, extruded along z.
/// Tooth k is the band |perpendicular distance to the ray at angle 2πk/teeth| ≤ tooth_width/2 on the
/// outward side, clipped to the tip circle.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Gear {
    /// Axis position (x, y) and the z of the gear's mid-plane [m].
    pub centre_m: [f64; 3],
    pub tip_radius_m: f64,
    pub root_radius_m: f64,
    pub teeth: u32,
    /// Chord width of each tooth [m] (constant from root to tip).
    pub tooth_width_m: f64,
    /// Axial length [m], centred on centre_m[2].
    pub face_width_m: f64,
}

impl Gear {
    pub fn validate(&self) -> Result<(), String> {
        for (n, v) in [("tip_radius_m", self.tip_radius_m), ("root_radius_m", self.root_radius_m),
                       ("tooth_width_m", self.tooth_width_m), ("face_width_m", self.face_width_m)] {
            if !(v.is_finite() && v > 0.0) { return Err(format!("gear.{n} must be finite and > 0 (got {v})")); }
        }
        if self.tip_radius_m <= self.root_radius_m || self.tip_radius_m.is_nan() || self.root_radius_m.is_nan() { return Err("gear.tip_radius_m must exceed root_radius_m".into()); }
        if self.teeth < 1 { return Err("gear.teeth must be >= 1".into()); }
        // Teeth must not overlap at the root: half-angle of a tooth at the root < half the pitch.
        let half = (0.5 * self.tooth_width_m / self.root_radius_m).asin();
        if self.tooth_width_m >= 2.0 * self.root_radius_m || self.tooth_width_m.is_nan() || self.root_radius_m.is_nan() || half >= PI / self.teeth as f64 || half.is_nan() {
            return Err("gear: teeth overlap at the root circle; lower teeth or tooth_width_m".into());
        }
        Ok(())
    }

    /// 2D point-in-profile test, (x, y) relative to the axis, gear at rest pose.
    pub fn contains_2d(&self, x: f64, y: f64) -> bool {
        let r = (x * x + y * y).sqrt();
        if r <= self.root_radius_m { return true; }
        if r > self.tip_radius_m { return false; }
        // Nearest tooth by angle; teeth are not overlapping, so it is the only candidate.
        let pitch = 2.0 * PI / self.teeth as f64;
        let th = y.atan2(x);
        let k = (th / pitch).round();
        let phi = th - k * pitch;
        let (s, c) = phi.sin_cos();
        c > 0.0 && (r * s).abs() <= 0.5 * self.tooth_width_m
    }

    /// Point-in-solid test at the rest pose (angle 0).
    pub fn contains(&self, p: [f64; 3]) -> bool {
        let c = self.centre_m;
        (p[2] - c[2]).abs() <= 0.5 * self.face_width_m && self.contains_2d(p[0] - c[0], p[1] - c[1])
    }

    /// Point-in-solid test with the gear turned by `angle` (right-handed about +z).
    pub fn contains_rotated(&self, p: [f64; 3], angle: f64) -> bool {
        let c = self.centre_m;
        let (s, co) = angle.sin_cos();
        let (x, y) = (p[0] - c[0], p[1] - c[1]);
        // Rotate the point back by -angle into the rest frame.
        self.contains([c[0] + co * x + s * y, c[1] - s * x + co * y, p[2]])
    }

    /// Boundary radius along the ray at angle θ (the profile is star-shaped about the axis).
    pub fn boundary_radius(&self, th: f64) -> f64 {
        let pitch = 2.0 * PI / self.teeth as f64;
        let phi = (th - (th / pitch).round() * pitch).abs();
        let s = phi.sin();
        let band = if s > 0.0 { 0.5 * self.tooth_width_m / s } else { f64::INFINITY };
        band.clamp(self.root_radius_m, self.tip_radius_m)
    }

    /// Closed boundary polygon at the rest pose, relative to the axis: `n` uniform angles plus the
    /// exact tooth corner angles (root and tip), sorted by angle.
    pub fn boundary_polygon(&self, n: usize) -> Vec<[f64; 2]> {
        let mut th: Vec<f64> = (0..n).map(|k| 2.0 * PI * k as f64 / n as f64 - PI).collect();
        let pitch = 2.0 * PI / self.teeth as f64;
        let (a_root, a_tip) = ((0.5 * self.tooth_width_m / self.root_radius_m).asin(), (0.5 * self.tooth_width_m / self.tip_radius_m).asin());
        for k in 0..self.teeth {
            let c = k as f64 * pitch;
            for a in [a_root, a_tip] {
                for sgn in [-1.0, 1.0] { th.push((c + sgn * a + PI).rem_euclid(2.0 * PI) - PI); }
            }
        }
        th.sort_by(|a, b| a.partial_cmp(b).unwrap());
        th.dedup();
        // r_b(θ) is continuous (root arc, straight flank r = w / (2 sin φ), tip arc), so with the corner
        // angles included the chords follow the flanks exactly and the arcs to O((Δθ)²).
        th.iter().map(|&t| { let r = self.boundary_radius(t); [r * t.cos(), r * t.sin()] }).collect()
    }

    /// Profile area by midpoint integration of ½ r_b(θ)² dθ (`n` intervals).
    pub fn profile_area(&self, n: usize) -> f64 {
        (0..n).map(|k| { let t = 2.0 * PI * (k as f64 + 0.5) / n as f64; 0.5 * self.boundary_radius(t).powi(2) }).sum::<f64>() * 2.0 * PI / n as f64
    }

    /// Area of the profile below the horizontal line y = `y_level` (absolute), gear at angle 0, by a
    /// square grid of cell `cell` over the tip disc (midpoint rule).
    pub fn profile_area_below(&self, y_level: f64, cell: f64) -> f64 {
        let r = self.tip_radius_m;
        let n = (2.0 * r / cell).ceil() as i64;
        let c = self.centre_m;
        let mut a = 0usize;
        for j in 0..n {
            let y = -r + (j as f64 + 0.5) * cell;
            if c[1] + y >= y_level { continue; }
            for i in 0..n {
                let x = -r + (i as f64 + 0.5) * cell;
                if self.contains_2d(x, y) { a += 1; }
            }
        }
        a as f64 * cell * cell
    }
}

/// Distance from a 2D point to a closed polygon boundary.
fn polygon_distance(p: [f64; 2], poly: &[[f64; 2]]) -> f64 {
    let mut best = f64::INFINITY;
    for k in 0..poly.len() {
        let (a, b) = (poly[k], poly[(k + 1) % poly.len()]);
        let (ex, ey) = (b[0] - a[0], b[1] - a[1]);
        let l2 = ex * ex + ey * ey;
        let t = if l2 > 0.0 { (((p[0] - a[0]) * ex + (p[1] - a[1]) * ey) / l2).clamp(0.0, 1.0) } else { 0.0 };
        let (dx, dy) = (p[0] - a[0] - t * ex, p[1] - a[1] - t * ey);
        best = best.min(dx * dx + dy * dy);
    }
    best.sqrt()
}

/// Gear surface distance helper: unsigned distance from p to the gear surface (rest pose).
/// Exact (for the boundary polygon) below `cap`; where the distance is provably >= `cap` (deep inside
/// the root disc, or outside the tip circle by more than `cap`) a lower bound >= `cap` is returned
/// without the O(polygon) search.
pub struct GearDistance<'a> {
    pub gear: &'a Gear,
    pub poly: Vec<[f64; 2]>,
    pub cap: f64,
}

impl<'a> GearDistance<'a> {
    pub fn new(gear: &'a Gear, cap: f64) -> Self { GearDistance { gear, poly: gear.boundary_polygon(8192), cap } }
    /// Unsigned distance to the surface of the extruded profile.
    pub fn distance(&self, p: [f64; 3]) -> f64 {
        let g = self.gear;
        let c = g.centre_m;
        let (x, y) = (p[0] - c[0], p[1] - c[1]);
        let dz_out = (p[2] - c[2]).abs() - 0.5 * g.face_width_m; // > 0 outside the slab
        let r = (x * x + y * y).sqrt();
        let inside2 = g.contains_2d(x, y);
        // Lower bounds: inside the root disc the 2D depth is >= root - r (the whole root disc is solid);
        // outside the tip circle the 2D distance is >= r - tip.
        let d2 = if inside2 && g.root_radius_m - r >= self.cap { g.root_radius_m - r }
            else if !inside2 && r - g.tip_radius_m >= self.cap { r - g.tip_radius_m }
            else { polygon_distance([x, y], &self.poly) };
        if inside2 && dz_out <= 0.0 { d2.min(-dz_out) }
        else if inside2 { dz_out }
        else if dz_out <= 0.0 { d2 }
        else { (d2 * d2 + dz_out * dz_out).sqrt() }
    }
}

/// Involute function: inv(α) = tan(α) − α.
#[inline]
fn involute(alpha_rad: f64) -> f64 { alpha_rad.tan() - alpha_rad }

/// Spur gear with DIN 3960 / ISO 21771 involute tooth flanks and profile shift, extruded along z.
/// Tooth 0 is centred along +x at rest pose (angle 0). Below the base circle (`r_f < r_b`), the
/// flank continues radially at the base-circle tooth half-angle down to the root circle.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct InvoluteGear {
    /// Axis position (x, y) and the z of the gear's mid-plane [m].
    pub centre_m: [f64; 3],
    /// Normal / transverse module m_n [m].
    pub module_m: f64,
    /// Number of teeth z.
    pub teeth: u32,
    /// Reference pressure angle α_n [deg].
    pub pressure_angle_deg: f64,
    /// Dimensionless profile shift coefficient x.
    pub profile_shift: f64,
    /// Tip (outside) diameter d_a [m].
    pub tip_diameter_m: f64,
    /// Root diameter d_f [m].
    pub root_diameter_m: f64,
    /// Axial face width b [m], centred on centre_m[2].
    pub face_width_m: f64,
}

impl InvoluteGear {
    pub fn pitch_radius_m(&self) -> f64 { 0.5 * self.module_m * self.teeth as f64 }
    pub fn base_radius_m(&self) -> f64 { self.pitch_radius_m() * self.pressure_angle_deg.to_radians().cos() }
    pub fn tip_radius_m(&self) -> f64 { 0.5 * self.tip_diameter_m }
    pub fn root_radius_m(&self) -> f64 { 0.5 * self.root_diameter_m }

    /// Tooth half-angle at the reference pitch circle [rad]: (π/2 + 2·x·tan(α_n)) / z.
    pub fn tooth_half_angle_pitch_rad(&self) -> f64 {
        (0.5 * PI + 2.0 * self.profile_shift * self.pressure_angle_deg.to_radians().tan()) / self.teeth as f64
    }

    /// Tooth half-angle [rad] at radius `r` (radial below base circle, involute above).
    pub fn tooth_half_angle_at_radius(&self, r: f64) -> f64 {
        let alpha_n = self.pressure_angle_deg.to_radians();
        let base_half = self.tooth_half_angle_pitch_rad() + involute(alpha_n);
        let rb = self.base_radius_m();
        if r <= rb {
            base_half
        } else {
            let alpha = (rb / r).clamp(-1.0, 1.0).acos();
            base_half - involute(alpha)
        }
    }

    pub fn validate(&self) -> Result<(), String> {
        if !self.centre_m.iter().all(|v| v.is_finite()) {
            return Err("involute_gear.centre_m must be finite".into());
        }
        for (n, v) in [("module_m", self.module_m), ("tip_diameter_m", self.tip_diameter_m),
                       ("root_diameter_m", self.root_diameter_m), ("face_width_m", self.face_width_m)] {
            if !(v.is_finite() && v > 0.0) {
                return Err(format!("involute_gear.{n} must be finite and > 0 (got {v})"));
            }
        }
        if !self.profile_shift.is_finite() {
            return Err("involute_gear.profile_shift must be finite".into());
        }
        if !(self.pressure_angle_deg.is_finite() && self.pressure_angle_deg > 0.0 && self.pressure_angle_deg < 45.0) {
            return Err(format!("involute_gear.pressure_angle_deg must lie in (0, 45) (got {})", self.pressure_angle_deg));
        }
        if self.teeth < 1 {
            return Err("involute_gear.teeth must be >= 1".into());
        }
        if self.tip_radius_m() <= self.root_radius_m() || self.tip_radius_m().is_nan() || self.root_radius_m().is_nan() {
            return Err("involute_gear.tip_diameter_m must exceed root_diameter_m".into());
        }
        let half_pitch = PI / self.teeth as f64;
        let psi_p = self.tooth_half_angle_pitch_rad();
        if !(psi_p > 0.0 && psi_p < half_pitch) {
            return Err("involute_gear: tooth half-angle at pitch circle must lie in (0, pi/teeth)".into());
        }
        let root_half = self.tooth_half_angle_at_radius(self.root_radius_m());
        if root_half >= half_pitch || root_half.is_nan() || half_pitch.is_nan() {
            return Err("involute_gear: teeth overlap at the root/base circle".into());
        }
        if self.tooth_half_angle_at_radius(self.tip_radius_m()) < 0.0 {
            return Err("involute_gear: tooth flanks cross below the tip circle (pointed/invalid tip)".into());
        }
        Ok(())
    }

    /// 2D point-in-profile test, (x, y) relative to the axis, gear at rest pose (angle 0).
    pub fn contains_2d(&self, x: f64, y: f64) -> bool {
        let r = x.hypot(y);
        if r <= self.root_radius_m() { return true; }
        if r > self.tip_radius_m() { return false; }
        let pitch = 2.0 * PI / self.teeth as f64;
        let th = y.atan2(x);
        let phi = (th - (th / pitch).round() * pitch).abs();
        phi <= self.tooth_half_angle_at_radius(r)
    }

    /// Point-in-solid test at the rest pose (angle 0).
    pub fn contains(&self, p: [f64; 3]) -> bool {
        let c = self.centre_m;
        (p[2] - c[2]).abs() <= 0.5 * self.face_width_m && self.contains_2d(p[0] - c[0], p[1] - c[1])
    }

    /// Point-in-solid test with the gear turned by `angle` (right-handed about +z).
    pub fn contains_rotated(&self, p: [f64; 3], angle: f64) -> bool {
        let c = self.centre_m;
        let (s, co) = angle.sin_cos();
        let (x, y) = (p[0] - c[0], p[1] - c[1]);
        self.contains([c[0] + co * x + s * y, c[1] - s * x + co * y, p[2]])
    }

    /// Boundary radius along the ray at angle θ (rest pose).
    pub fn boundary_radius(&self, th: f64) -> f64 {
        let pitch = 2.0 * PI / self.teeth as f64;
        let phi = (th - (th / pitch).round() * pitch).abs();
        let (rf, ra, rb) = (self.root_radius_m(), self.tip_radius_m(), self.base_radius_m());
        let psi_tip = self.tooth_half_angle_at_radius(ra);
        let psi_root = self.tooth_half_angle_at_radius(rf);
        if phi <= psi_tip { return ra; }
        if phi >= psi_root || ra <= rb { return rf; }
        let alpha_n = self.pressure_angle_deg.to_radians();
        let target = self.tooth_half_angle_pitch_rad() + involute(alpha_n) - phi;
        let r_start = rf.max(rb);
        let mut lo = (rb / r_start).clamp(-1.0, 1.0).acos();
        let mut hi = (rb / ra).clamp(-1.0, 1.0).acos();
        for _ in 0..64 {
            let mid = 0.5 * (lo + hi);
            if involute(mid) < target { lo = mid; } else { hi = mid; }
        }
        (rb / (0.5 * (lo + hi)).cos()).clamp(rf, ra)
    }

    /// Closed CCW boundary polygon at the rest pose, relative to the axis, with approximately `n`
    /// vertices distributed across all teeth (including exact root, base, and tip corners).
    pub fn boundary_polygon(&self, n: usize) -> Vec<[f64; 2]> {
        let z = self.teeth as usize;
        let per_tooth = (n / z.max(1)).max(16);
        let n_flank = (per_tooth / 3).max(6);
        let n_tip = (per_tooth / 6).max(2);
        let n_root = (per_tooth / 12).max(1);
        let pitch = 2.0 * PI / self.teeth as f64;
        let (rf, ra, rb) = (self.root_radius_m(), self.tip_radius_m(), self.base_radius_m());
        let alpha_n = self.pressure_angle_deg.to_radians();
        let base_half = self.tooth_half_angle_pitch_rad() + involute(alpha_n);
        let psi_root = self.tooth_half_angle_at_radius(rf);
        let psi_tip = self.tooth_half_angle_at_radius(ra);
        let r_start = rf.max(rb);
        let has_involute = ra > rb;
        let a_start = if has_involute { (rb / r_start).clamp(-1.0, 1.0).acos() } else { 0.0 };
        let a_tip = if has_involute { (rb / ra).clamp(-1.0, 1.0).acos() } else { 0.0 };

        let mut pts = Vec::with_capacity(z * (2 * n_flank + n_tip + 2 * n_root + 4));
        let pt = |r: f64, t: f64| [r * t.cos(), r * t.sin()];
        for k in 0..z {
            let c = k as f64 * pitch;
            // Root arc from c - pitch/2 up to (excluding) c - psi_root.
            for i in 0..n_root {
                let t = c - 0.5 * pitch + (0.5 * pitch - psi_root) * (i as f64 / n_root as f64);
                pts.push(pt(rf, t));
            }
            // Right flank: radial segment below base circle (if r_f < r_b) then involute to tip.
            if rf < rb {
                pts.push(pt(rf, c - base_half));
            }
            if has_involute {
                for i in 0..=n_flank {
                    let a = a_start + (a_tip - a_start) * (i as f64 / n_flank as f64);
                    let r = rb / a.cos();
                    let t = c - (base_half - involute(a));
                    pts.push(pt(r, t));
                }
            } else {
                pts.push(pt(ra, c - base_half));
            }
            // Tip arc (excluding endpoints already emitted).
            for i in 1..n_tip {
                let t = c - psi_tip + (2.0 * psi_tip) * (i as f64 / n_tip as f64);
                pts.push(pt(ra, t));
            }
            // Left flank: involute from tip down to base/root, then radial segment to root if r_f < r_b.
            if has_involute {
                for i in (0..=n_flank).rev() {
                    let a = a_start + (a_tip - a_start) * (i as f64 / n_flank as f64);
                    let r = rb / a.cos();
                    let t = c + (base_half - involute(a));
                    pts.push(pt(r, t));
                }
            } else {
                pts.push(pt(ra, c + base_half));
            }
            if rf < rb {
                pts.push(pt(rf, c + base_half));
            }
            // Root arc from c + psi_root to (excluding) c + pitch/2.
            for i in 1..n_root {
                let t = c + psi_root + (0.5 * pitch - psi_root) * (i as f64 / n_root as f64);
                pts.push(pt(rf, t));
            }
        }
        pts
    }
}

/// Involute gear surface distance helper: unsigned distance from p to the gear surface (rest pose).
/// Exact (for the boundary polygon) below `cap`; outside the tip circle or deep inside the root
/// disc by >= `cap`, returns a lower bound >= `cap` without scanning the polygon.
pub struct InvoluteGearDistance<'a> {
    pub gear: &'a InvoluteGear,
    pub poly: Vec<[f64; 2]>,
    pub cap: f64,
}

impl<'a> InvoluteGearDistance<'a> {
    pub fn new(gear: &'a InvoluteGear, cap: f64) -> Self {
        InvoluteGearDistance { gear, poly: gear.boundary_polygon(2048), cap }
    }
    /// Unsigned distance to the surface of the extruded involute profile.
    pub fn distance(&self, p: [f64; 3]) -> f64 {
        let g = self.gear;
        let c = g.centre_m;
        let (x, y) = (p[0] - c[0], p[1] - c[1]);
        let dz_out = (p[2] - c[2]).abs() - 0.5 * g.face_width_m;
        let r = x.hypot(y);
        let inside2 = g.contains_2d(x, y);
        let d2 = if inside2 && g.root_radius_m() - r >= self.cap { g.root_radius_m() - r }
            else if !inside2 && r - g.tip_radius_m() >= self.cap { r - g.tip_radius_m() }
            else { polygon_distance([x, y], &self.poly) };
        if inside2 && dz_out <= 0.0 { d2.min(-dz_out) }
        else if inside2 { dz_out }
        else if dz_out <= 0.0 { d2 }
        else { d2.hypot(dz_out) }
    }
}

/// Closed box housing; interior [0, size_x] × [0, size_y] × [0, size_z]. Everything outside is solid.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Housing {
    pub size_m: [f64; 3],
}

impl Housing {
    pub fn contains_solid(&self, p: [f64; 3]) -> bool { (0..3).any(|d| p[d] < 0.0 || p[d] > self.size_m[d]) }
    /// How deep a point lies in the housing walls: its distance to the interior, 0 for a point of the interior.
    pub fn depth_in_walls(&self, p: [f64; 3]) -> f64 {
        (0..3).map(|d| (-p[d]).max(p[d] - self.size_m[d]).max(0.0).powi(2)).sum::<f64>().sqrt()
    }
    /// Distance from an interior point to the nearest housing wall surface.
    pub fn interior_distance(&self, p: [f64; 3]) -> f64 { (0..3).map(|d| p[d].min(self.size_m[d] - p[d])).fold(f64::INFINITY, f64::min) }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GearSumpCase {
    pub housing: Housing,
    pub gear: Gear,
    /// Liquid level above the housing floor for a run [m]; `--fill-height` overrides it.
    pub fill_height_m: f64,
    /// Fill heights reported by `--init-only` (each gets realised and nominal mass) [m].
    pub report_fill_heights_m: Vec<f64>,
    pub spacing_m: f64,
    pub density_kg_m3: f64,
    pub sound_speed_m_s: f64,
    /// Final angular speed [rad/s] (about +z) and linear ramp time [s].
    pub omega_rad_s: f64,
    pub ramp_s: f64,
    /// Liquid lattice points closer than clearance_spacings · spacing_m to a solid surface are not filled.
    pub clearance_spacings: f64,
    pub max_particles: u64,
    /// Solver controls: gravity_m_s2 acts along −y; end_time_s is the run end.
    pub wcsph: WcsphParams,
    /// Starting gear angle [rad] about +z, applied to the generated gear before the fill (M1-004; default 0
    /// = tooth 0 along +x, the M1-003 pose).
    #[serde(default)]
    pub start_angle_rad: f64,
    /// Planar collector and observation window (M1-004; absent = no collection, the M1-003 run).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub collector: Option<Collector>,
}

/// Initial state: fluid then wall positions; wall groups (0 housing, 1 gear).
pub struct InitialState {
    pub fluid: Vec<[f64; 3]>,
    pub walls: Vec<[f64; 3]>,
    pub groups: Vec<u32>,
    pub housing_walls: usize,
    pub gear_walls: usize,
    /// Lattice points below the fill height that were left empty because they were inside a solid
    /// or within the clearance.
    pub excluded_inside_gear: usize,
    pub excluded_clearance: usize,
    pub domain: Domain,
}

/// Result of [`check_geometry`].
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct GeometryCheck {
    pub fluid_particles: usize,
    pub inside_gear: usize,
    pub inside_housing_solid: usize,
    /// Minimum distance from any fluid particle to any wall particle (None: no wall within the search cell).
    pub min_fluid_wall_particle_distance_m: Option<f64>,
    /// Minimum distance from a fluid particle to the true gear / housing surface (predicates' geometry).
    pub min_gear_surface_distance_m: Option<f64>,
    pub min_housing_surface_distance_m: Option<f64>,
    /// Fluid particles inside the gear deeper than one spacing (`cell` / 3) below its true surface,
    /// i.e. past the outermost gear wall-particle layer, and the largest depth of any inside particle.
    pub inside_gear_deeper_than_spacing: usize,
    pub max_depth_inside_gear_m: Option<f64>,
    pub pass: bool,
}

/// Check fluid positions against the solid predicates (gear turned by `angle`) and measure the minimum
/// fluid-to-wall-particle distance with a uniform cell grid of edge `cell` (O(N_fluid + N_wall)).
/// Fails (pass = false) if any fluid particle is inside a solid or non-finite.
pub fn check_geometry(fluid: &[[f64; 3]], walls: &[[f64; 3]], housing: &Housing, gear: &Gear, angle: f64, cell: f64) -> GeometryCheck {
    let key = |p: &[f64; 3]| -> (i64, i64, i64) { ((p[0] / cell).floor() as i64, (p[1] / cell).floor() as i64, (p[2] / cell).floor() as i64) };
    let mut grid: HashMap<(i64, i64, i64), Vec<u32>> = HashMap::new();
    for (k, w) in walls.iter().enumerate() { grid.entry(key(w)).or_default().push(k as u32); }
    let gd = GearDistance::new(gear, cell);
    let (mut in_gear, mut in_house) = (0, 0);
    let (mut dmin, mut gmin, mut hmin) = (f64::INFINITY, f64::INFINITY, f64::INFINITY);
    let (mut deep, mut dmax) = (0usize, f64::NEG_INFINITY);
    let (s, co) = angle.sin_cos();
    let c = gear.centre_m;
    for p in fluid {
        if !p.iter().all(|v| v.is_finite()) { in_house += 1; continue; }
        let (x, y) = (p[0] - c[0], p[1] - c[1]);
        let rest = [c[0] + co * x + s * y, c[1] - s * x + co * y, p[2]];
        if gear.contains(rest) {
            in_gear += 1;
            let depth = gd.distance(rest);
            dmax = dmax.max(depth);
            if depth > cell / 3.0 { deep += 1; }
        }
        if housing.contains_solid(*p) { in_house += 1; } else { hmin = hmin.min(housing.interior_distance(*p)); }
        if (x * x + y * y).sqrt() < gear.tip_radius_m + cell { gmin = gmin.min(gd.distance(rest)); }
        let (i, j, k) = key(p);
        for a in -1..=1 { for b in -1..=1 { for e in -1..=1 {
            if let Some(v) = grid.get(&(i + a, j + b, k + e)) {
                for &q in v {
                    let w = walls[q as usize];
                    let d2 = (w[0] - p[0]).powi(2) + (w[1] - p[1]).powi(2) + (w[2] - p[2]).powi(2);
                    dmin = dmin.min(d2);
                }
            }
        }}}
    }
    let opt = |v: f64| v.is_finite().then_some(v);
    GeometryCheck {
        fluid_particles: fluid.len(), inside_gear: in_gear, inside_housing_solid: in_house,
        min_fluid_wall_particle_distance_m: opt(dmin.sqrt()), min_gear_surface_distance_m: opt(gmin), min_housing_surface_distance_m: opt(hmin),
        inside_gear_deeper_than_spacing: deep, max_depth_inside_gear_m: opt(dmax),
        pass: in_gear == 0 && in_house == 0,
    }
}

impl GearSumpCase {
    pub fn validate(&self) -> Result<(), String> {
        self.gear.validate()?;
        for (n, v) in [("spacing_m", self.spacing_m), ("density_kg_m3", self.density_kg_m3), ("sound_speed_m_s", self.sound_speed_m_s),
                       ("wcsph.end_time_s", self.wcsph.end_time_s), ("wcsph.cfl", self.wcsph.cfl), ("wcsph.h_ratio", self.wcsph.h_ratio),
                       ("wcsph.viscosity_pa_s", self.wcsph.viscosity_pa_s), ("wcsph.viscous_cfl", self.wcsph.viscous_cfl),
                       ("wcsph.gravity_m_s2", self.wcsph.gravity_m_s2)] {
            if !(v.is_finite() && v > 0.0) { return Err(format!("gear_sump.{n} must be finite and > 0 (got {v})")); }
        }
        if !self.housing.size_m.iter().all(|v| v.is_finite() && *v > 0.0) { return Err("gear_sump.housing.size_m must be positive".into()); }
        if self.clearance_spacings < 0.0 || self.clearance_spacings.is_nan() { return Err("gear_sump.clearance_spacings must be >= 0".into()); }
        if !(self.ramp_s >= 0.0 && self.omega_rad_s.is_finite()) { return Err("gear_sump: ramp_s >= 0 and finite omega_rad_s".into()); }
        let g = &self.gear;
        let (c, h) = (g.centre_m, self.housing.size_m);
        let margin = self.wcsph.h_ratio * 2.0 * self.spacing_m; // one kernel support of liquid gap
        if c[0] - g.tip_radius_m < margin || c[0] + g.tip_radius_m > h[0] - margin || c[1] - g.tip_radius_m < margin
            || c[1] + g.tip_radius_m > h[1] - margin || c[2] - 0.5 * g.face_width_m < margin || c[2] + 0.5 * g.face_width_m > h[2] - margin {
            return Err(format!("gear_sump: the gear must stay at least one kernel support ({margin} m) inside the housing"));
        }
        for f in std::iter::once(self.fill_height_m).chain(self.report_fill_heights_m.iter().copied()) {
            if !(f > 0.0 && f <= h[1]) { return Err(format!("gear_sump: fill height {f} must lie in (0, housing height]")); }
        }
        if (self.wcsph.wall_layers as f64) * self.spacing_m < 2.0 * self.wcsph.h_ratio * self.spacing_m - 1e-12 {
            return Err("gear_sump: wall_layers do not cover the support 2h".into());
        }
        if g.tooth_width_m < 3.0 * self.spacing_m { return Err("gear_sump: fewer than 3 particles across a tooth width".into()); }
        if !self.start_angle_rad.is_finite() { return Err("gear_sump.start_angle_rad must be finite".into()); }
        if let Some(c) = &self.collector {
            c.validate()?;
            if c.observation_start_s >= self.wcsph.end_time_s || c.observation_start_s.is_nan() || self.wcsph.end_time_s.is_nan() {
                return Err(format!("gear_sump: collector.observation_start_s = {} must be before wcsph.end_time_s = {}", c.observation_start_s, self.wcsph.end_time_s));
            }
        }
        Ok(())
    }

    pub fn body(&self) -> RotatingBody {
        RotatingBody { origin_m: self.gear.centre_m, axis: [0.0, 0.0, 1.0], omega_rad_s: self.omega_rad_s, ramp_s: self.ramp_s }
    }

    /// A point turned back by the starting angle into the generated gear's rest frame (identity at angle 0).
    pub fn to_rest(&self, p: [f64; 3]) -> [f64; 3] {
        if self.start_angle_rad == 0.0 { return p; }
        let c = self.gear.centre_m;
        let (s, co) = self.start_angle_rad.sin_cos();
        let (x, y) = (p[0] - c[0], p[1] - c[1]);
        [c[0] + co * x + s * y, c[1] - s * x + co * y, p[2]]
    }

    /// Observation window [start, end] [s] and its length in revolutions at the run's ω (collector cases).
    pub fn observation_window(&self) -> Option<(f64, f64)> {
        self.collector.as_ref().map(|c| (c.observation_start_s, self.wcsph.end_time_s))
    }

    /// Lattice point counts per axis inside the housing (cell-centred, spacing dp).
    #[cfg(test)]
    fn cells(&self) -> [i64; 3] { std::array::from_fn(|d| (self.housing.size_m[d] / self.spacing_m * (1.0 + 1e-9)).floor() as i64) }

    /// Free-fall speed from the fill height and tip speed: the expected speed scale.
    pub fn speed_scale(&self, fill: f64) -> f64 { (2.0 * self.wcsph.gravity_m_s2 * fill).sqrt().max(self.omega_rad_s.abs() * self.gear.tip_radius_m) }

    /// Centripetal over hydrostatic pressure scale at the tip over one smoothing length:
    /// (ρ ω² R_tip h) / (ρ g h) = ω² R_tip / g.
    pub fn wall_acceleration_ratio(&self) -> f64 { self.omega_rad_s.powi(2) * self.gear.tip_radius_m / self.wcsph.gravity_m_s2 }

    /// The gear as a data-driven body (M1-013 schema): shape, starting angle and motion.
    pub fn body_spec(&self) -> crate::case::BodySpec {
        crate::case::BodySpec { label: "gear".into(), shape: crate::case::Shape::Gear(self.gear), start_angle_rad: self.start_angle_rad,
            omega_rad_s: Some(self.omega_rad_s), ramp_s: self.ramp_s }
    }

    /// Build fluid and wall particles at fill height `fill` (no device work) through the general
    /// N-body lattice builder [`crate::case::lattice_state`] with the gear as its one body.
    pub fn initial_state(&self, fill: f64) -> Result<InitialState, String> {
        self.validate()?;
        let dp = self.spacing_m;
        let nfill = ((fill / dp) * (1.0 + 1e-9)).floor() as i64;
        let spec = self.body_spec();
        let st = crate::case::lattice_state(&self.housing, dp, self.wcsph.wall_layers, self.clearance_spacings * dp, &[&spec],
            |p| ((p[1] / dp - 0.5).round() as i64) < nfill)?;
        let total = (st.fluid.len() + st.walls.len()) as u64;
        if total > self.max_particles.min(u32::MAX as u64) {
            return Err(format!("gear_sump needs {total} particles, above max_particles = {}", self.max_particles));
        }
        Ok(InitialState {
            gear_walls: st.body_walls[0], fluid: st.fluid, walls: st.walls, groups: st.groups, housing_walls: st.housing_walls,
            excluded_inside_gear: st.excluded_inside, excluded_clearance: st.excluded_clearance, domain: st.domain,
        })
    }

    /// Nominal liquid mass at fill height `fill`: (housing floor area · fill − immersed gear volume) · ρ.
    pub fn nominal_mass_kg(&self, fill: f64) -> (f64, f64) {
        let h = self.housing.size_m;
        let immersed = self.gear.profile_area_below(fill, self.spacing_m / 50.0) * self.gear.face_width_m;
        ((h[0] * h[2] * fill - immersed) * self.density_kg_m3, immersed)
    }

    pub fn particle_mass_kg(&self) -> f64 { self.density_kg_m3 * self.spacing_m.powi(3) }

    /// Mass report for one fill height: realised (count · ρ dp³) against nominal.
    pub fn mass_report(&self, fill: f64, st: &InitialState) -> serde_json::Value {
        let realised = st.fluid.len() as f64 * self.particle_mass_kg();
        let (nominal, immersed) = self.nominal_mass_kg(fill);
        json!({
            "fill_height_m": fill,
            "gear_immersion_m": fill - (self.gear.centre_m[1] - self.gear.tip_radius_m),
            "gear_immersion_over_tip_radius": (fill - (self.gear.centre_m[1] - self.gear.tip_radius_m)) / self.gear.tip_radius_m,
            "fluid_particles": st.fluid.len(),
            "realised_mass_kg": realised,
            "nominal_mass_kg": nominal,
            "immersed_gear_volume_m3": immersed,
            "difference_percent": 100.0 * (realised - nominal) / nominal,
            "excluded_inside_gear": st.excluded_inside_gear,
            "excluded_by_clearance": st.excluded_clearance,
            "nominal_definition": "(housing_x * housing_z * fill - gear profile area below fill (grid dp/50) * face width) * density",
            "realised_definition": "fluid particle count * density * spacing^3",
        })
    }

    /// Time step from acoustic (u_max = 0.1 c0), viscous and body-force criteria.
    pub fn derive(&self, fill: f64) -> Result<Derived, String> {
        self.validate()?;
        let prm = &self.wcsph;
        let dp = self.spacing_m;
        let h = prm.h_ratio * dp;
        let c0 = self.sound_speed_m_s;
        let u = self.speed_scale(fill);
        if c0 < 10.0 * u { return Err(format!("gear_sump: sound_speed_m_s = {c0} is below 10 x the speed scale {u} m/s")); }
        let g = prm.gravity_m_s2;
        let dt_acoustic = prm.cfl * h / (c0 + 0.1 * c0);
        let dt_viscous = prm.viscous_cfl * h * h * self.density_kg_m3 / prm.viscosity_pa_s;
        let dt_body = 0.25 * (h / g).sqrt();
        let dt = dt_acoustic.min(dt_viscous).min(dt_body);
        let steps = (prm.end_time_s / dt).ceil() as u64;
        Ok(Derived {
            h_m: h, support_m: 2.0 * h, c0_m_s: c0, particle_mass_kg: self.particle_mass_kg(), wall_volume_m3: dp.powi(3),
            dt_s: prm.end_time_s / steps as f64, dt_acoustic_s: dt_acoustic, dt_viscous_s: dt_viscous, dt_body_force_s: dt_body,
            steps, depth_m: fill, pressure_scale_pa: self.density_kg_m3 * g * fill, residual_velocity_threshold_m_s: 0.0,
        })
    }

    /// Revolutions at full speed after the ramp by `t`.
    pub fn full_speed_revolutions(&self, t: f64) -> f64 { ((t - self.ramp_s).max(0.0) * self.omega_rad_s.abs()) / (2.0 * PI) }
}

type DynErr = Box<dyn std::error::Error>;

/// One frame for the visual artifact: fluid positions and speeds, gear wall positions.
/// Captured particles (collector cases) are written as kind `c` at their position at capture.
#[allow(clippy::too_many_arguments)] // frame writer receives independent particle slices directly without extra wrapper allocation
fn write_frame(dir: &std::path::Path, name: &str, t: f64, angle: f64, pos: &[[f64; 3]], vel: &[[f64; 3]], gear_walls: &[[f64; 3]], captured: &[[f64; 3]]) -> Result<(), DynErr> {
    use std::io::Write;
    std::fs::create_dir_all(dir)?;
    let mut f = std::io::BufWriter::new(std::fs::File::create(dir.join(format!("{name}.csv")))?);
    writeln!(f, "# t_s={t} angle_rad={angle}")?;
    writeln!(f, "kind,x,y,z,speed")?;
    for (p, v) in pos.iter().zip(vel) { writeln!(f, "f,{:.6e},{:.6e},{:.6e},{:.4e}", p[0], p[1], p[2], (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt())?; }
    for p in gear_walls { writeln!(f, "g,{:.6e},{:.6e},{:.6e},0", p[0], p[1], p[2])?; }
    for p in captured { writeln!(f, "c,{:.6e},{:.6e},{:.6e},0", p[0], p[1], p[2])?; }
    Ok(())
}

/// Fluid state split by the collector's removal flags: active positions and velocities, and the
/// captured particles at their capture position (x stored at capture; y, z kept while parked).
struct Split { pos: Vec<[f64; 3]>, vel: Vec<[f64; 3]>, rho: Vec<f64>, captured: Vec<[f64; 3]> }

fn split_snapshot(gpu: &Gpu, solver: &Solver) -> Result<Split, DynErr> {
    let snap = solver.snapshot(gpu)?;
    let Some(c) = &solver.collector else { return Ok(Split { pos: snap.pos, vel: snap.vel, rho: snap.rho, captured: Vec::new() }) };
    let flags = solver.removed_flags(gpu)?;
    let cap_x = gpu.stream.clone_dtoh(&c.cap_x)?;
    let mut out = Split { pos: Vec::new(), vel: Vec::new(), rho: Vec::new(), captured: Vec::new() };
    for (i, &f) in flags.iter().enumerate() {
        if f != 0 { out.captured.push([cap_x[i], snap.pos[i][1], snap.pos[i][2]]); continue; }
        out.pos.push(snap.pos[i]); out.vel.push(snap.vel[i]); out.rho.push(snap.rho[i]);
    }
    Ok(out)
}

/// Run the case on the device for `wcsph.end_time_s`. `frames`: directory for start/mid/end CSV frames.
/// With a collector, `csv` receives the cumulative capture curve of the observation window.
pub fn run(gpu: &Gpu, case: &GearSumpCase, fill: f64, mem_free_at_start: usize, frames: Option<&std::path::Path>, csv: Option<&std::path::Path>) -> Result<serde_json::Value, DynErr> {
    let st = case.initial_state(fill)?;
    let d = case.derive(fill)?;
    let cell = 3.0 * case.spacing_m;
    let a0 = case.start_angle_rad;
    let check0 = check_geometry(&st.fluid, &st.walls, &case.housing, &case.gear, a0, cell);
    if !check0.pass { return Err(format!("initial geometry check failed: {check0:?}").into()); }
    let rho0 = case.density_kg_m3;
    let g = case.wcsph.gravity_m_s2;
    let rho_init: Vec<f64> = st.fluid.iter().map(|x| if case.wcsph.hydrostatic_init { eos_density(rho0 * g * (fill - x[1]), rho0, d.c0_m_s) } else { rho0 }).collect();
    let wg = WallGeometry { groups: st.groups.clone(), normals: vec![[0.0; 3]; st.walls.len()], depths: vec![0.0; st.walls.len()] };
    let body = case.body();
    let mut solver = Solver::from_particles(gpu, &st.fluid, &rho_init, &st.walls, &wg, st.domain, 0.0, &[body], rho0, d, case.wcsph.clone())?;
    solver.gravity = [0.0, -g, 0.0];
    if let Some(c) = &case.collector { solver.attach_collector(gpu, c.clone(), st.domain.max[0])?; }
    let mem_after_alloc = gpu.ctx.mem_get_info()?.0;
    let nf = solver.n_fluid as usize;
    eprintln!("gear_sump: fill {fill} m, {} fluid + {} wall ({} housing, {} gear) particles, dt = {:.3e} s, {} steps to t = {} s ({:.2} rev at full speed)",
        nf, solver.n_wall(), st.housing_walls, st.gear_walls, d.dt_s, d.steps, case.wcsph.end_time_s, case.full_speed_revolutions(case.wcsph.end_time_s));
    let gear_rest: Vec<[f64; 3]> = st.walls[st.housing_walls..].to_vec();
    if let Some(dir) = frames {
        write_frame(dir, "frame_0_start", 0.0, a0, &st.fluid, &vec![[0.0; 3]; nf], &gear_rest, &[])?;
    }
    // Collector: first step whose start time is in the window, CSV rows, extra frames in the window.
    let window = case.collector.as_ref().map(|c| {
        let k0 = ((c.observation_start_s / d.dt_s) * (1.0 - 1e-12)).ceil() as u64; // step k + 1 starts at k dt
        (c, k0)
    });
    let mut rows: Vec<(f64, u64)> = Vec::new();
    let mut next_row = f64::INFINITY;
    let window_frames: Vec<u64> = match window { Some((_, k0)) => [0.0, 0.25, 0.5, 0.75].iter().map(|q| k0 + ((d.steps - k0) as f64 * q) as u64).collect(), None => Vec::new() };
    let every = (d.steps / 400).max(1);
    let axis = body.unit_axis();
    let mut history = Vec::new();
    let mut min_free = mem_after_alloc;
    let (mut tq_sum, mut tq_n, mut tq_min, mut tq_max) = (0.0f64, 0u64, f64::INFINITY, f64::NEG_INFINITY);
    let mut umax_seen: f64 = 0.0;
    let mid = d.steps / 2;
    let wall = std::time::Instant::now();
    let mut umax = 0.0;
    for k in 1..=d.steps {
        let hist = k % every == 0 || k == d.steps;
        solver.record_loads = hist;
        if let (Some((c, k0)), Some(dc)) = (window, solver.collector.as_mut()) {
            if k - 1 == k0 && !dc.active {
                dc.active = true;
                rows.push((solver.time_s, 0));
                next_row = solver.time_s + c.csv_interval_s;
            }
        }
        umax = solver.step(gpu)?;
        let t_io = std::time::Instant::now();
        if let (Some((c, _)), Some(dc)) = (window, solver.collector.as_ref()) {
            if dc.active && (solver.time_s >= next_row - 0.5 * d.dt_s || k == d.steps) {
                rows.push((solver.time_s, dc.captured_count(gpu)?));
                while next_row <= solver.time_s + 0.5 * d.dt_s { next_row += c.csv_interval_s; }
            }
        }
        if let Some(q) = window_frames.iter().position(|&w| w == k) {
            if let Some(dir) = frames {
                let s = split_snapshot(gpu, &solver)?;
                let gw: Vec<_> = gear_rest.iter().map(|p| body.position(*p, solver.time_s)).collect();
                write_frame(dir, &format!("frame_w{q}"), solver.time_s, a0 + body.angle(solver.time_s), &s.pos, &s.vel, &gw, &s.captured)?;
            }
        }
        umax_seen = umax_seen.max(umax);
        if hist {
            let l = solver.wall_loads(gpu)?;
            // Loads of step k were computed with the walls at the step start time (k - 1) dt.
            let t_load = (k - 1) as f64 * d.dt_s;
            let tq = l[1].torque_about(body.origin_m, axis);
            if t_load >= case.ramp_s { tq_sum += tq; tq_n += 1; tq_min = tq_min.min(tq); tq_max = tq_max.max(tq); }
            history.push(json!([t_load, body.omega(t_load), umax, tq, l[1].force_n, l[0].force_n]));
            min_free = min_free.min(gpu.ctx.mem_get_info()?.0);
        }
        if k == mid {
            if let Some(dir) = frames {
                let s = split_snapshot(gpu, &solver)?;
                let a = a0 + body.angle(solver.time_s);
                let gw: Vec<_> = gear_rest.iter().map(|p| body.position(*p, solver.time_s)).collect();
                write_frame(dir, "frame_1_mid", solver.time_s, a, &s.pos, &s.vel, &gw, &s.captured)?;
            }
        }
        solver.timers.io_s += t_io.elapsed().as_secs_f64();
    }
    gpu.stream.synchronize()?;
    let wall_s = wall.elapsed().as_secs_f64();
    let snap = split_snapshot(gpu, &solver)?;
    let t_end = solver.time_s;
    let angle_end = a0 + body.angle(t_end);
    if let Some(dir) = frames {
        let gw: Vec<_> = gear_rest.iter().map(|p| body.position(*p, t_end)).collect();
        write_frame(dir, "frame_2_end", t_end, angle_end, &snap.pos, &snap.vel, &gw, &snap.captured)?;
    }
    // End state: the walls of the last step were placed at (steps - 1) dt; fluid positions are at t_end.
    // Check against the gear at both poses and report the larger count.
    let all = gpu.read_back(&solver.particles)?;
    let walls_now = &all[nf..];
    let check_end = check_geometry(&snap.pos, walls_now, &case.housing, &case.gear, angle_end, cell);
    let check_end_prev = check_geometry(&snap.pos, walls_now, &case.housing, &case.gear, a0 + body.angle(t_end - d.dt_s), cell);
    let finite = snap.pos.iter().zip(&snap.vel).zip(&snap.rho).filter(|((p, v), r)| p.iter().chain(v.iter()).all(|x| x.is_finite()) && r.is_finite()).count();
    let rho_range = snap.rho.iter().fold((f64::MAX, f64::MIN), |(a, b), &r| (a.min(r), b.max(r)));
    let speeds: Vec<f64> = snap.vel.iter().map(|v| (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt()).collect();
    let (smin, smax) = speeds.iter().fold((f64::MAX, 0.0f64), |(a, b), &s| (a.min(s), b.max(s)));
    let m = case.particle_mass_kg();
    let n_active = snap.pos.len();
    let (m0, m1) = (nf as f64 * m, finite as f64 * m);
    let collector = match (&case.collector, &solver.collector) {
        (Some(c), Some(dc)) => {
            let counted = dc.captured_count(gpu)?;
            let flagged = snap.captured.len() as u64;
            let bal = MassBalance::new(nf as u64, finite as u64, counted, m, c.mass_balance_tolerance_kg);
            if let Some(p) = csv { write_curve_csv(p, &rows, m)?; }
            let (ws, we) = (c.observation_start_s, t_end);
            Some(json!({
                "definition": c,
                "frame": dc.frame,
                "corners_m": c.corners()?,
                "capture_rule": "segment from the position before a step to the position after it crosses the opening plane in the normal direction (d0 < 0 <= d1) and the crossing point lies in the rectangle; device kernel ps_collector_capture (no FMA), host mirror Collector::captures",
                "removal": "flag per particle (removed once), parked at x = domain max x + 1 m + i * 10 * support (outside the neighbour grid, no neighbours), velocity zero, skipped by the integrator and later capture tests",
                "pre_window": "collector inactive before the observation window: crossings are neither removed nor counted",
                "observation_window_s": [ws, we],
                "observation_window_length_s": we - ws,
                "revolutions_in_window": (body.angle(we) - body.angle(ws)) / (2.0 * PI),
                "omega_at_window_start_rad_s": body.omega(ws),
                "csv_path": csv.map(|p| p.display().to_string()),
                "csv_rows": rows.len(),
                "csv_columns": ["t_s", "captured_count", "captured_mass_kg"],
                "captured_count": counted,
                "captured_flagged": flagged,
                "mass_per_particle_kg": m,
                "captured_mass_kg": counted as f64 * m,
                "remaining_fluid_mass_kg": bal.remaining_mass_kg,
                "initial_mass_kg": bal.initial_mass_kg,
                "mass_balance": bal,
                "final_curve_row": rows.last(),
            }))
        }
        _ => None,
    };
    let collector_ok = collector.as_ref().is_none_or(|c| c["mass_balance"]["pass"].as_bool() == Some(true)
        && c["captured_count"] == c["captured_flagged"]);
    let peak = mem_free_at_start.saturating_sub(min_free);
    let tq_mean = if tq_n > 0 { Some(tq_sum / tq_n as f64) } else { None };
    // Strict end-state count (any fluid inside the predicate) is reported; the end check fails only for
    // particles past the outermost wall layer (deeper than 1 dp) or in the housing solid: the dummy
    // gear walls are lattice points up to 1 dp inside the true surface, so the discrete wall sits there.
    let end_ok = check_end.inside_housing_solid == 0 && check_end.inside_gear_deeper_than_spacing == 0 && check_end_prev.inside_gear_deeper_than_spacing == 0;
    let pass = finite == n_active && end_ok && collector_ok;
    Ok(json!({
        "case_kind": "gear_sump",
        "solver": "Riemann WCSPH (acoustic Riemann p*/u*, limiter per params), Wendland C2, linear EOS, viscosity per params.viscosity_form, symplectic Euler; gravity -y",
        "wall_model": "dummy particles on the fluid lattice: housing wall_layers outside a closed box (group 0, stationary); gear = lattice points inside the gear within wall_layers*dp of its surface (group 1), moved rigidly by the prescribed rotation each step before the neighbour rebuild; ghost velocity per params.wall_velocity; p_w = p_i + rho_i (g - a_w).(r_w - r_i) when params.wall_acceleration_pressure, else g only",
        "body": body,
        "derived": d,
        "params": case.wcsph,
        "fill_height_m": fill,
        "mass_report": case.mass_report(fill, &st),
        "initial_geometry_check": check0,
        "fluid_particles": nf,
        "wall_particles": solver.n_wall(),
        "housing_wall_particles": st.housing_walls,
        "gear_wall_particles": st.gear_walls,
        "omega_rad_s": case.omega_rad_s,
        "tip_speed_m_s": case.omega_rad_s.abs() * case.gear.tip_radius_m,
        "ramp_s": case.ramp_s,
        "revolutions_total": body.angle(t_end) / (2.0 * PI),
        "revolutions_full_speed_after_ramp": case.full_speed_revolutions(t_end),
        "wall_acceleration_ratio_omega2_rtip_over_g": case.wall_acceleration_ratio(),
        "steps": solver.steps_done,
        "simulated_time_s": t_end,
        "wall_time_s": wall_s,
        "performance": solver.timers.report(solver.steps_done, nf as u64, solver.particles.count as u64, wall_s, case.wcsph.guard_interval_steps, &format!("{:?}", case.wcsph.precision).to_lowercase()),
        "device_memory": {
            "method": "cuMemGetInfo free at the start of this fill minus minimum free observed (after allocation and every history sample); includes CUDA module overhead, except what the context already holds from the first fill when this is the second fill of a pair",
            "peak_used_bytes": peak,
            "after_allocation_bytes": mem_free_at_start.saturating_sub(mem_after_alloc),
        },
        "history_columns": ["t_s (wall pose of the step)", "omega_rad_s", "max_speed_m_s", "gear_torque_z_nm", "gear_force_n", "housing_force_n"],
        "history": history,
        "torque_summary": {
            "note": "information only (not an acceptance figure): fluid torque on the gear about its axis (+z), f64 sum of r x F over fluid-gear wall pairs",
            "samples_after_ramp": tq_n, "mean_nm": tq_mean,
            "min_nm": tq_min.is_finite().then_some(tq_min), "max_nm": tq_max.is_finite().then_some(tq_max),
        },
        "stability": {
            "max_speed_over_run_m_s": umax_seen, "final_max_speed_from_step_m_s": umax,
            "final_speed_range_m_s": [smin, smax],
            "final_density_range_kg_m3": [rho_range.0, rho_range.1],
            "final_density_excursion_over_rho0": [rho_range.0 / rho0 - 1.0, rho_range.1 / rho0 - 1.0],
            "speed_limit_0_1_c0_m_s": 0.1 * d.c0_m_s,
        },
        "end_state": {
            "finite_fluid_particles": finite,
            "lost_particles_non_finite": n_active - finite,
            "captured_by_collector": snap.captured.len(),
            "geometry_check_at_end_angle": check_end,
            "inside_gear_at_previous_step_angle": check_end_prev.inside_gear,
            "inside_gear_deeper_than_spacing_at_previous_step_angle": check_end_prev.inside_gear_deeper_than_spacing,
        },
        "mass": { "initial_kg": m0, "final_kg": m1, "relative_change": (m1 - m0) / m0, "method": "finite fluid particles still in the liquid (not captured) * constant particle mass" },
        "start_angle_rad": a0,
        "revolutions_total_from_start": body.angle(t_end) / (2.0 * PI),
        "collector": collector,
        "acceptance": {
            "no_non_finite": finite == n_active,
            "collector_mass_balance_and_count": collector_ok,
            "no_fluid_inside_solids_at_end_strict": check_end.pass && check_end_prev.inside_gear == 0,
            "no_fluid_past_wall_layer_at_end": end_ok,
            "pass": pass,
        },
    }))
}

#[cfg(test)]
impl GearSumpCase {
    /// M1-003 builder kept verbatim as the oracle for the M1-013 refactor.
    pub(crate) fn initial_state_legacy(&self, fill: f64) -> Result<InitialState, String> {
        self.validate()?;
        let dp = self.spacing_m;
        let [nx, ny, nz] = self.cells();
        let l = self.wcsph.wall_layers as i64;
        let at = |i: i64, j: i64, k: i64| [(i as f64 + 0.5) * dp, (j as f64 + 0.5) * dp, (k as f64 + 0.5) * dp];
        let g = &self.gear;
        let clearance = self.clearance_spacings * dp;
        let shell = l as f64 * dp;
        let gd = GearDistance::new(g, shell.max(clearance) + dp);
        let tip = g.tip_radius_m;
        let c = g.centre_m;
        // Fluid: lattice points below the fill height, outside the gear and >= clearance from any surface.
        let nfill = ((fill / dp) * (1.0 + 1e-9)).floor() as i64;
        let (mut fluid, mut ex_in, mut ex_cl) = (Vec::new(), 0usize, 0usize);
        let mut walls = Vec::new();
        let mut gear_walls = Vec::new();
        for k in -l..nz + l {
            for j in -l..ny + l {
                for i in -l..nx + l {
                    let p = at(i, j, k);
                    let interior = i >= 0 && i < nx && j >= 0 && j < ny && k >= 0 && k < nz;
                    if !interior { walls.push(p); continue; }
                    let r = ((p[0] - c[0]).powi(2) + (p[1] - c[1]).powi(2)).sqrt();
                    let near_gear = r <= tip + clearance.max(shell) + dp && (p[2] - c[2]).abs() <= 0.5 * g.face_width_m + clearance.max(shell) + dp;
                    let pr = self.to_rest(p);
                    let inside = near_gear && g.contains(pr);
                    if inside {
                        if gd.distance(pr) < shell { gear_walls.push(p); }
                        if j < nfill { ex_in += 1; }
                        continue;
                    }
                    if j >= nfill { continue; }
                    let dist = if near_gear { gd.distance(pr) } else { f64::INFINITY };
                    if dist < clearance || self.housing.interior_distance(p) < clearance { ex_cl += 1; continue; }
                    fluid.push(p);
                }
            }
        }
        let housing_walls = walls.len();
        let gear_n = gear_walls.len();
        let mut groups = vec![0u32; housing_walls];
        groups.extend(std::iter::repeat_n(1u32, gear_n));
        walls.extend(gear_walls);
        let total = (fluid.len() + walls.len()) as u64;
        if total > self.max_particles.min(u32::MAX as u64) {
            return Err(format!("gear_sump needs {total} particles, above max_particles = {}", self.max_particles));
        }
        let pad = l as f64 * dp;
        let h = self.housing.size_m;
        Ok(InitialState {
            fluid, walls, groups, housing_walls, gear_walls: gear_n, excluded_inside_gear: ex_in, excluded_clearance: ex_cl,
            domain: Domain { min: [-pad; 3], max: [h[0] + pad, h[1] + pad, h[2] + pad] },
        })
    }

}

#[cfg(test)]
mod tests {
    use super::*;

    fn gear() -> Gear {
        Gear { centre_m: [0.05, 0.04, 0.01], tip_radius_m: 0.025, root_radius_m: 0.02, teeth: 12, tooth_width_m: 0.005, face_width_m: 0.01 }
    }

    pub(crate) fn bundled() -> GearSumpCase {
        let v: serde_json::Value = serde_json::from_str(include_str!("../../../cases/gear_sump/gear_sump.json")).unwrap();
        serde_json::from_value(v["gear_sump"].clone()).unwrap()
    }

    #[test]
    fn gear_predicate_tip_root_between_teeth_and_rotated() {
        let g = gear();
        let c = g.centre_m;
        let p = |r: f64, th: f64, z: f64| [c[0] + r * th.cos(), c[1] + r * th.sin(), c[2] + z];
        let pitch = 2.0 * PI / 12.0;
        // Tooth 0 points along +x: inside up to the tip, outside just beyond.
        assert!(g.contains(p(0.0249, 0.0, 0.0)));
        assert!(!g.contains(p(0.0251, 0.0, 0.0)));
        // Root disc: inside everywhere, including between teeth.
        assert!(g.contains(p(0.0199, 0.5 * pitch, 0.0)));
        // Between teeth above the root: outside.
        assert!(!g.contains(p(0.0225, 0.5 * pitch, 0.0)));
        // Tooth flank: half-width 2.5 mm at r = 22.5 mm.
        let ang_in = (0.0024f64 / 0.0225).asin();
        let ang_out = (0.0026f64 / 0.0225).asin();
        assert!(g.contains(p(0.0225, 3.0 * pitch + ang_in, 0.0)));
        assert!(!g.contains(p(0.0225, 3.0 * pitch + ang_out, 0.0)));
        // Axial extent.
        assert!(g.contains(p(0.01, 0.3, 0.0049)));
        assert!(!g.contains(p(0.01, 0.3, 0.0051)));
        // Rotated by half a pitch: the gap is now where a tooth was, and vice versa.
        assert!(!g.contains_rotated(p(0.0225, 0.0, 0.0), 0.5 * pitch));
        assert!(g.contains_rotated(p(0.0225, 0.5 * pitch, 0.0), 0.5 * pitch));
        // Rotation is consistent with the body kinematics.
        let b = RotatingBody { origin_m: c, axis: [0.0, 0.0, 1.0], omega_rad_s: 1.0, ramp_s: 0.0 };
        let q = p(0.0235, 0.02, 0.001);
        assert!(g.contains(q));
        assert!(g.contains_rotated(b.position(q, 0.7), b.angle(0.7)));
    }

    #[test]
    fn profile_area_and_distance() {
        let g = gear();
        // Exact area: root disc + 12 teeth of area (w x (tip - root)) to first order (chord corrections small).
        let a = g.profile_area(200_000);
        let approx = PI * 0.02f64.powi(2) + 12.0 * 0.005 * 0.005;
        assert!((a / approx - 1.0).abs() < 0.01, "{a} vs {approx}");
        // Polygon area (shoelace) matches the integral.
        let poly = g.boundary_polygon(8192);
        let sh: f64 = (0..poly.len()).map(|k| { let (p, q) = (poly[k], poly[(k + 1) % poly.len()]); p[0] * q[1] - q[0] * p[1] }).sum::<f64>() * 0.5;
        assert!((sh / a - 1.0).abs() < 1e-3, "{sh} vs {a}");
        // Below-level area: everything below the top, nothing below the bottom, half at the centre.
        assert!((g.profile_area_below(1.0, 1e-4) / a - 1.0).abs() < 2e-3);
        assert_eq!(g.profile_area_below(g.centre_m[1] - 0.03, 1e-4), 0.0);
        assert!((g.profile_area_below(g.centre_m[1], 1e-4) / a - 0.5).abs() < 0.02);
        // Distances: radially beyond the tip of tooth 0, beside the face, inside near the tip.
        let d = GearDistance::new(&g, 0.01);
        let c = g.centre_m;
        assert!((d.distance([c[0] + 0.027, c[1], c[2]]) - 0.002).abs() < 1e-6);
        assert!((d.distance([c[0], c[1], c[2] + 0.008]) - 0.003).abs() < 1e-9);
        assert!((d.distance([c[0] + 0.0245, c[1], c[2]]) - 0.0005).abs() < 1e-6);
    }

    #[test]
    fn geometry_check_rejects_overlapping_fixture() {
        let g = gear();
        let h = Housing { size_m: [0.1, 0.08, 0.02] };
        let walls = vec![[0.05, -0.001, 0.01]];
        // A clean fixture passes and reports the wall distance.
        let ok = check_geometry(&[[0.05, 0.001, 0.01]], &walls, &h, &g, 0.0, 0.003);
        assert!(ok.pass, "{ok:?}");
        assert!((ok.min_fluid_wall_particle_distance_m.unwrap() - 0.002).abs() < 1e-15);
        // A fluid particle inside the gear (root disc) fails, as does one inside the housing solid.
        let bad = check_geometry(&[[0.05, 0.01, 0.01], [0.05, 0.04, 0.01]], &walls, &h, &g, 0.0, 0.003);
        assert!(!bad.pass && bad.inside_gear == 1, "{bad:?}");
        let bad = check_geometry(&[[0.05, -0.0005, 0.01]], &walls, &h, &g, 0.0, 0.003);
        assert!(!bad.pass && bad.inside_housing_solid == 1);
        assert!((bad.min_fluid_wall_particle_distance_m.unwrap() - 0.0005).abs() < 1e-15);
        // The bundled case's own initial state with fluid deliberately overlapping the gear fails.
        let c = bundled();
        let mut st = c.initial_state(c.fill_height_m).unwrap();
        st.fluid.push(c.gear.centre_m);
        let chk = check_geometry(&st.fluid, &st.walls, &c.housing, &c.gear, 0.0, 3.0 * c.spacing_m);
        assert!(!chk.pass && chk.inside_gear == 1 && chk.inside_gear_deeper_than_spacing == 1);
        // A particle 0.3 dp inside the tip of tooth 0 counts as inside but not past the wall layer.
        let g0 = c.gear.centre_m;
        let shallow = [g0[0] + c.gear.tip_radius_m - 0.3 * c.spacing_m, g0[1], g0[2]];
        let chk = check_geometry(&[shallow], &st.walls, &c.housing, &c.gear, 0.0, 3.0 * c.spacing_m);
        assert!(!chk.pass && chk.inside_gear == 1 && chk.inside_gear_deeper_than_spacing == 0);
    }

    #[test]
    fn fill_exclusion_and_realised_mass() {
        let c = bundled();
        c.validate().unwrap();
        let dp = c.spacing_m;
        for &fill in &c.report_fill_heights_m {
            let st = c.initial_state(fill).unwrap();
            let chk = check_geometry(&st.fluid, &st.walls, &c.housing, &c.gear, 0.0, 3.0 * dp);
            assert!(chk.pass, "{chk:?}");
            assert!(chk.min_gear_surface_distance_m.unwrap() >= c.clearance_spacings * dp - 1e-12);
            assert!(chk.min_fluid_wall_particle_distance_m.unwrap() >= 0.99 * dp);
            assert!(st.fluid.iter().all(|p| p[1] < fill));
            assert!(st.excluded_inside_gear > 0, "the gear must be immersed");
            // Every gear wall particle is inside the gear and within the shell; housing walls outside.
            for (w, &grp) in st.walls.iter().zip(&st.groups) {
                if grp == 1 { assert!(c.gear.contains(*w)) } else { assert!(c.housing.contains_solid(*w)) }
            }
            // Realised mass = count * rho dp^3, near the nominal (lattice and clearance loss).
            let r = c.mass_report(fill, &st);
            let realised = r["realised_mass_kg"].as_f64().unwrap();
            assert!((realised - st.fluid.len() as f64 * c.density_kg_m3 * dp.powi(3)).abs() < 1e-15);
            assert!(r["difference_percent"].as_f64().unwrap().abs() < 5.0, "{r}");
        }
        // Without the gear the lattice fill equals the box volume below the fill exactly (fill = n dp).
        let mut far = c.clone();
        far.fill_height_m = 10.0 * dp;
        let st = far.initial_state(10.0 * dp).unwrap();
        let nx = (c.housing.size_m[0] / dp).round() as usize;
        let nz = (c.housing.size_m[2] / dp).round() as usize;
        assert_eq!(st.fluid.len(), nx * nz * 10, "below the gear nothing is excluded at clearance <= 0.5 dp");
        // More liquid at a higher fill.
        let f = &c.report_fill_heights_m;
        assert!(c.initial_state(f[1]).unwrap().fluid.len() > c.initial_state(f[0]).unwrap().fluid.len());
        // Wall-acceleration ratio is the centripetal over gravity scale.
        assert!((c.wall_acceleration_ratio() - c.omega_rad_s.powi(2) * c.gear.tip_radius_m / 9.81).abs() < 1e-12);
        let d = c.derive(c.fill_height_m).unwrap();
        assert!(d.dt_s <= d.dt_acoustic_s && d.dt_s <= d.dt_viscous_s && d.dt_s <= d.dt_body_force_s);
        assert!(c.full_speed_revolutions(c.wcsph.end_time_s) >= 1.0);
    }

    #[test]
    fn general_lattice_builder_reproduces_m1_003_builder() {
        for f in ["gear_sump.json", "gear_sump_collector.json", "gear_sump_collector_dp075.json"] {
            let v: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(format!("{}/../../cases/gear_sump/{f}", env!("CARGO_MANIFEST_DIR"))).unwrap()).unwrap();
            let mut c: GearSumpCase = serde_json::from_value(v["gear_sump"].clone()).unwrap();
            for (fill, a0) in c.report_fill_heights_m.clone().into_iter().flat_map(|f| [(f, 0.0), (f, 0.37)]) {
                c.start_angle_rad = a0;
                let (a, b) = (c.initial_state(fill).unwrap(), c.initial_state_legacy(fill).unwrap());
                assert_eq!((a.fluid, a.walls, a.groups), (b.fluid, b.walls, b.groups), "{f} fill {fill} angle {a0}");
                assert_eq!((a.housing_walls, a.gear_walls, a.excluded_inside_gear, a.excluded_clearance), (b.housing_walls, b.gear_walls, b.excluded_inside_gear, b.excluded_clearance));
                assert_eq!((a.domain.min, a.domain.max), (b.domain.min, b.domain.max));
            }
        }
    }

    fn fzg_pinion() -> InvoluteGear {
        InvoluteGear {
            centre_m: [0.08425, 0.0855, 0.028],
            module_m: 4.5e-3,
            teeth: 16,
            pressure_angle_deg: 20.0,
            profile_shift: 0.182,
            tip_diameter_m: 82.5e-3,
            root_diameter_m: 62.39e-3,
            face_width_m: 14.0e-3,
        }
    }

    fn fzg_wheel() -> InvoluteGear {
        InvoluteGear {
            centre_m: [0.17575, 0.0855, 0.028],
            module_m: 4.5e-3,
            teeth: 24,
            pressure_angle_deg: 20.0,
            profile_shift: 0.171,
            tip_diameter_m: 118.4e-3,
            root_diameter_m: 98.29e-3,
            face_width_m: 14.0e-3,
        }
    }

    #[test]
    fn fzg_cpt_involute_gear_geometry_and_distance() {
        for (name, g, want_rp, want_ra, want_rf) in [
            ("pinion", fzg_pinion(), 36.0e-3, 41.25e-3, 31.195e-3),
            ("wheel", fzg_wheel(), 54.0e-3, 59.2e-3, 49.145e-3),
        ] {
            g.validate().unwrap_or_else(|e| panic!("{name}: {e}"));
            assert!((g.pitch_radius_m() - want_rp).abs() < 1e-12, "{name}");
            assert!((g.tip_radius_m() - want_ra).abs() < 1e-12, "{name}");
            assert!((g.root_radius_m() - want_rf).abs() < 1e-12, "{name}");
            assert!((g.base_radius_m() - want_rp * 20.0_f64.to_radians().cos()).abs() < 1e-12, "{name}");
            // Tooth thickness at reference pitch circle: s = m * (pi/2 + 2*x*tan(alpha_n)).
            let s_expected = g.module_m * (0.5 * PI + 2.0 * g.profile_shift * 20.0_f64.to_radians().tan());
            let s_actual = 2.0 * g.pitch_radius_m() * g.tooth_half_angle_pitch_rad();
            assert!((s_actual - s_expected).abs() < 1e-12, "{name}: {s_actual} vs {s_expected}");

            // Involute flank monotonicity: tooth half-angle strictly decreases from r_b to r_a,
            // and is constant (radial) from r_f to r_b.
            let rb = g.base_radius_m();
            assert!(want_rf < rb, "{name} should have r_f < r_b");
            let psi_b = g.tooth_half_angle_at_radius(rb);
            assert!((g.tooth_half_angle_at_radius(want_rf) - psi_b).abs() < 1e-15);
            let mut prev = psi_b;
            for k in 1..=20 {
                let r = rb + (want_ra - rb) * (k as f64 / 20.0);
                let psi = g.tooth_half_angle_at_radius(r);
                assert!(psi < prev && psi > 0.0, "{name} flank not strictly decreasing at k={k}: {psi} vs {prev}");
                prev = psi;
            }

            // contains_2d agrees with boundary_polygon vertices (slightly inward -> inside, slightly outward -> outside).
            let poly = g.boundary_polygon(1024);
            assert!(poly.len() >= g.teeth as usize * 16, "{name}: {} pts", poly.len());
            for &[x, y] in &poly {
                let r = x.hypot(y);
                assert!(r >= want_rf - 1e-12 && r <= want_ra + 1e-12, "{name} vertex r={r}");
                // Check boundary_radius on involute flank and arcs.
                let th = y.atan2(x);
                let rb_ray = g.boundary_radius(th);
                assert!(rb_ray >= want_rf - 1e-12 && rb_ray <= want_ra + 1e-12);
            }
            // Test containment along tooth 0 and tooth space 0.
            let pitch = 2.0 * PI / g.teeth as f64;
            assert!(g.contains_2d(want_ra - 1e-5, 0.0));
            assert!(!g.contains_2d(want_ra + 1e-5, 0.0));
            assert!(g.contains_2d((want_rf - 1e-5) * (0.5 * pitch).cos(), (want_rf - 1e-5) * (0.5 * pitch).sin()));
            assert!(!g.contains_2d((want_rf + 1e-4) * (0.5 * pitch).cos(), (want_rf + 1e-4) * (0.5 * pitch).sin()));
            // Pitch circle flank check.
            let psi_p = g.tooth_half_angle_pitch_rad();
            assert!(g.contains_2d(want_rp * (psi_p - 1e-4).cos(), want_rp * (psi_p - 1e-4).sin()));
            assert!(!g.contains_2d(want_rp * (psi_p + 1e-4).cos(), want_rp * (psi_p + 1e-4).sin()));
            // Rotated containment.
            let c = g.centre_m;
            let p_tip = [c[0] + want_ra - 1e-4, c[1], c[2]];
            assert!(g.contains(p_tip));
            assert!(!g.contains_rotated(p_tip, 0.5 * pitch));
            let p_rot = [c[0] + (want_ra - 1e-4) * (0.5 * pitch).cos(), c[1] + (want_ra - 1e-4) * (0.5 * pitch).sin(), c[2]];
            assert!(g.contains_rotated(p_rot, 0.5 * pitch));

            // InvoluteGearDistance accuracy.
            let dist = InvoluteGearDistance::new(&g, 0.01);
            assert!((dist.distance([c[0] + want_ra + 0.002, c[1], c[2]]) - 0.002).abs() < 2e-6, "{name}");
            assert!((dist.distance([c[0] + want_ra - 0.0005, c[1], c[2]]) - 0.0005).abs() < 2e-6, "{name}");
            assert!((dist.distance([c[0], c[1], c[2] + 0.5 * g.face_width_m + 0.003]) - 0.003).abs() < 1e-9, "{name}");
            assert!((dist.distance([c[0], c[1], c[2] + 0.5 * g.face_width_m - 0.001]) - 0.001).abs() < 1e-9, "{name}");
        }

        // Invalid parameter rejection.
        let mut bad = fzg_pinion();
        bad.tip_diameter_m = bad.root_diameter_m;
        assert!(bad.validate().is_err());
        let mut bad2 = fzg_pinion();
        bad2.pressure_angle_deg = 0.0;
        assert!(bad2.validate().is_err());
        let mut bad3 = fzg_pinion();
        bad3.tip_diameter_m = 0.20; // flanks cross before tip
        assert!(bad3.validate().is_err());
    }
}
