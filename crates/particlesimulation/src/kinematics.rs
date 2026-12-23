//! Prescribed rigid-body kinematics (M1-002): a minimal one-body `KinematicTree` (architecture.md
//! §5.3) with rotation about a fixed axis through a fixed origin. Constant angular speed ω, reached
//! through an optional linear spin-up ramp of duration `ramp_s`.
//!
//! Production caller: `wcsph::Solver::step` updates the wall particles of group 1 from
//! [`RotatingBody::rotation_matrix`] and [`RotatingBody::angular_velocity`] at the start of every
//! step, before the neighbour search (architecture.md §6). M1-003 reuses it for a gear.
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RotatingBody {
    /// A point on the rotation axis [m].
    pub origin_m: [f64; 3],
    /// Axis direction (normalised on use).
    pub axis: [f64; 3],
    /// Final angular speed [rad/s] (right-handed about `axis`).
    pub omega_rad_s: f64,
    /// Linear spin-up from 0 to ω over [0, ramp_s]; 0 = impulsive start.
    #[serde(default)]
    pub ramp_s: f64,
}

fn unit(a: [f64; 3]) -> [f64; 3] {
    let n = (a[0] * a[0] + a[1] * a[1] + a[2] * a[2]).sqrt();
    [a[0] / n, a[1] / n, a[2] / n]
}

fn cross(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
}

impl RotatingBody {
    pub fn validate(&self) -> Result<(), String> {
        let n2: f64 = self.axis.iter().map(|v| v * v).sum();
        if !(n2.is_finite() && n2 > 0.0) { return Err("body axis must be a finite nonzero vector".into()); }
        if !self.omega_rad_s.is_finite() || !(self.ramp_s >= 0.0 && self.ramp_s.is_finite()) || !self.origin_m.iter().all(|v| v.is_finite()) {
            return Err("body omega_rad_s, ramp_s (>= 0) and origin_m must be finite".into());
        }
        Ok(())
    }
    pub fn unit_axis(&self) -> [f64; 3] { unit(self.axis) }

    /// Angular speed at time t.
    pub fn omega(&self, t: f64) -> f64 {
        if t <= 0.0 { 0.0 } else if t < self.ramp_s { self.omega_rad_s * t / self.ramp_s } else { self.omega_rad_s }
    }

    /// Rotation angle at time t (integral of [`Self::omega`]).
    pub fn angle(&self, t: f64) -> f64 {
        let (w, tr) = (self.omega_rad_s, self.ramp_s);
        if t <= 0.0 { 0.0 } else if t < tr { 0.5 * w * t * t / tr } else { 0.5 * w * tr + w * (t - tr) }
    }

    pub fn angular_velocity(&self, t: f64) -> [f64; 3] {
        let a = self.unit_axis();
        let w = self.omega(t);
        [a[0] * w, a[1] * w, a[2] * w]
    }

    /// Angular acceleration vector at time t (ω/ramp_s along the axis during the ramp, else 0).
    pub fn angular_acceleration(&self, t: f64) -> [f64; 3] {
        let a = self.unit_axis();
        let al = if t > 0.0 && t < self.ramp_s { self.omega_rad_s / self.ramp_s } else { 0.0 };
        [a[0] * al, a[1] * al, a[2] * al]
    }

    /// Rigid point acceleration a(x) = α × (x − x_o) + ω × (ω × (x − x_o)) at time t.
    pub fn point_acceleration(&self, x: [f64; 3], t: f64) -> [f64; 3] {
        let o = self.origin_m;
        let d = [x[0] - o[0], x[1] - o[1], x[2] - o[2]];
        let (al, w) = (self.angular_acceleration(t), self.angular_velocity(t));
        let (a, b) = (cross(al, d), cross(w, cross(w, d)));
        [a[0] + b[0], a[1] + b[1], a[2] + b[2]]
    }

    /// Rodrigues rotation matrix (row-major) for the angle at time t.
    pub fn rotation_matrix(&self, t: f64) -> [[f64; 3]; 3] {
        let [x, y, z] = self.unit_axis();
        let th = self.angle(t);
        let (s, c) = th.sin_cos();
        let k = 1.0 - c;
        [[c + x * x * k, x * y * k - z * s, x * z * k + y * s],
         [y * x * k + z * s, c + y * y * k, y * z * k - x * s],
         [z * x * k - y * s, z * y * k + x * s, c + z * z * k]]
    }

    /// Rotation matrix from canonical unrotated rest frame to world frame at time `t`, composing
    /// `R_total = self.rotation_matrix(t) * R_z(start_angle_rad)`.
    /// Fast-paths `start_angle_rad == 0.0` to `self.rotation_matrix(t)` bit-for-bit.
    /// Production caller: `wcsph::Solver::map_pose_at`.
    pub fn rotation_matrix_with_start_angle(&self, t: f64, start_angle_rad: f64) -> [[f64; 3]; 3] {
        let r = self.rotation_matrix(t);
        if start_angle_rad == 0.0 {
            return r;
        }
        let (s, c) = start_angle_rad.sin_cos();
        std::array::from_fn(|i| [
            r[i][0] * c + r[i][1] * s,
            -r[i][0] * s + r[i][1] * c,
            r[i][2],
        ])
    }

    /// Position at time t of the body point that was at `p0` at t = 0.
    pub fn position(&self, p0: [f64; 3], t: f64) -> [f64; 3] {
        let r = self.rotation_matrix(t);
        let o = self.origin_m;
        let d = [p0[0] - o[0], p0[1] - o[1], p0[2] - o[2]];
        std::array::from_fn(|i| o[i] + r[i][0] * d[0] + r[i][1] * d[1] + r[i][2] * d[2])
    }

    /// Rigid point velocity v(x) = ω × (x − x_o) at time t.
    pub fn point_velocity(&self, x: [f64; 3], t: f64) -> [f64; 3] {
        let o = self.origin_m;
        cross(self.angular_velocity(t), [x[0] - o[0], x[1] - o[1], x[2] - o[2]])
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::f64::consts::PI;

    fn body(ramp: f64) -> RotatingBody {
        RotatingBody { origin_m: [0.1, -0.2, 0.0], axis: [0.0, 0.0, 2.0], omega_rad_s: 3.0, ramp_s: ramp }
    }

    #[test]
    fn ramp_omega_and_angle() {
        let b = body(0.5);
        assert_eq!(b.omega(0.0), 0.0);
        assert!((b.omega(0.25) - 1.5).abs() < 1e-15);
        assert_eq!(b.omega(0.7), 3.0);
        assert!((b.angle(0.5) - 0.75).abs() < 1e-15);
        assert!((b.angle(1.5) - (0.75 + 3.0)).abs() < 1e-12);
        // angle is the integral of omega (midpoint rule).
        let n = 100_000; let t = 1.2; let dt = t / n as f64;
        let s: f64 = (0..n).map(|k| b.omega((k as f64 + 0.5) * dt) * dt).sum();
        assert!((s - b.angle(t)).abs() < 1e-8);
        assert_eq!(body(0.0).angle(2.0), 6.0);
    }

    #[test]
    fn position_after_rotation_and_point_velocity() {
        let b = RotatingBody { ramp_s: 0.0, omega_rad_s: PI / 2.0, ..body(0.0) };
        // Quarter turn about z through (0.1, -0.2): (0.2, -0.2, 0.3) -> (0.1, -0.1, 0.3).
        let p = b.position([0.2, -0.2, 0.3], 1.0);
        for (g, w) in p.iter().zip([0.1, -0.1, 0.3]) { assert!((g - w).abs() < 1e-14, "{p:?}"); }
        let v = b.point_velocity([0.2, -0.2, 0.3], 1.0);
        for (g, w) in v.iter().zip([0.0, 0.1 * PI / 2.0, 0.0]) { assert!((g - w).abs() < 1e-14, "{v:?}"); }
        // Rotation is orthonormal; velocity is the time derivative of position.
        let b = RotatingBody { axis: [1.0, 2.0, -0.5], ..body(0.3) };
        let r = b.rotation_matrix(0.9);
        for i in 0..3 { for j in 0..3 {
            let d: f64 = (0..3).map(|k| r[i][k] * r[j][k]).sum();
            assert!((d - if i == j { 1.0 } else { 0.0 }).abs() < 1e-14);
        }}
        let (p0, t, e) = ([0.3, 0.05, -0.1], 0.9, 1e-6);
        let (a, c) = (b.position(p0, t - e), b.position(p0, t + e));
        let v = b.point_velocity(b.position(p0, t), t);
        for i in 0..3 { assert!(((c[i] - a[i]) / (2.0 * e) - v[i]).abs() < 1e-7, "{i}"); }
    }

    #[test]
    fn point_acceleration_is_centripetal_plus_tangential() {
        let b = RotatingBody { origin_m: [0.0; 3], axis: [0.0, 0.0, 1.0], omega_rad_s: 4.0, ramp_s: 0.5 };
        // After the ramp: purely centripetal, -w^2 r.
        let a = b.point_acceleration([0.02, 0.0, 0.3], 1.0);
        assert!((a[0] + 16.0 * 0.02).abs() < 1e-14 && a[1].abs() < 1e-14 && a[2] == 0.0, "{a:?}");
        // During the ramp: matches the second time derivative of position.
        let (p0, t, e) = ([0.02, 0.01, 0.0], 0.3, 1e-5);
        let (m, c, p) = (b.position(p0, t - e), b.position(p0, t + e), b.position(p0, t));
        let a = b.point_acceleration(p, t);
        for i in 0..3 { assert!(((m[i] - 2.0 * p[i] + c[i]) / (e * e) - a[i]).abs() < 1e-4, "{i}: {a:?}"); }
    }

    #[test]
    fn validation_rejects_bad_axis() {
        assert!(RotatingBody { axis: [0.0; 3], ..body(0.0) }.validate().is_err());
        assert!(RotatingBody { ramp_s: -1.0, ..body(0.0) }.validate().is_err());
        assert!(body(0.1).validate().is_ok());
    }

    #[test]
    fn rotation_matrix_with_start_angle_matches_rz_composition_and_fast_path() {
        let b = RotatingBody { axis: [1.0, 2.0, -0.5], ..body(0.3) };
        // Bit-identical fast path for start_angle_rad == 0.0.
        assert_eq!(b.rotation_matrix_with_start_angle(0.9, 0.0), b.rotation_matrix(0.9));

        // Exact R_body(t) * R_z(start_angle) algebra for general axis and time.
        let a0 = PI / 24.0;
        let r = b.rotation_matrix(0.9);
        let (s, c) = a0.sin_cos();
        let rz = [[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]];
        let expected: [[f64; 3]; 3] = std::array::from_fn(|i| {
            std::array::from_fn(|j| (0..3).map(|k| r[i][k] * rz[k][j]).sum())
        });
        let got = b.rotation_matrix_with_start_angle(0.9, a0);
        for i in 0..3 {
            for j in 0..3 {
                assert!((got[i][j] - expected[i][j]).abs() < 1e-15, "({i},{j}): got={} expected={}", got[i][j], expected[i][j]);
            }
        }

        // At t = 0, R_total^T * (p - o) matches case::turn_back(p, o, start_angle_rad).
        let z_body = RotatingBody { origin_m: [0.17575, 0.0855, 0.028], axis: [0.0, 0.0, 1.0], omega_rad_s: -37.7, ramp_s: 0.05 };
        let r0 = z_body.rotation_matrix_with_start_angle(0.0, a0);
        let p = [0.21, 0.11, 0.025];
        let o = z_body.origin_m;
        let d = [p[0] - o[0], p[1] - o[1], p[2] - o[2]];
        let q: [f64; 3] = std::array::from_fn(|i| o[i] + r0[0][i] * d[0] + r0[1][i] * d[1] + r0[2][i] * d[2]);
        let turn_back = [o[0] + c * d[0] + s * d[1], o[1] - s * d[0] + c * d[1], p[2]];
        for i in 0..3 {
            assert!((q[i] - turn_back[i]).abs() < 1e-15, "axis {i}: q={q:?} turn_back={turn_back:?}");
        }
    }
}
