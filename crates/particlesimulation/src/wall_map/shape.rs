//! Exact-wall geometry shapes, convex-part decomposition, and signed distance.
use crate::gear_sump::{InvoluteGear, InvoluteGearDistance};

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
pub(super) struct Part { pub(super) sign: f64, pub(super) lo: [f64; 3], pub(super) hi: [f64; 3], pub(super) round: Option<([f64; 2], f64)> }

pub(super) const INF3: [f64; 3] = [f64::INFINITY; 3];
pub(super) const NINF3: [f64; 3] = [f64::NEG_INFINITY; 3];

/// Signed distance to a box, negative inside.
fn box_distance(p: [f64; 3], lo: &[f64; 3], hi: &[f64; 3]) -> f64 {
    let q: [f64; 3] = std::array::from_fn(|k| (lo[k] - p[k]).max(p[k] - hi[k]));
    q.iter().map(|v| v.max(0.0).powi(2)).sum::<f64>().sqrt() + q.iter().fold(f64::NEG_INFINITY, |a, v| a.max(*v)).min(0.0)
}

impl WallShape {
    pub(super) fn parts(&self) -> Vec<Part> {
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

    pub(super) fn is_inside(&self, p: [f64; 3]) -> bool {
        match self {
            WallShape::InvoluteGear(g) => g.contains(p),
            _ => self.signed_distance(p) < 0.0,
        }
    }

    pub(super) fn validate(&self) -> Result<(), String> {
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
    pub(super) fn breaks(&self, k: usize) -> Vec<f64> {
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

    pub(super) fn round(&self) -> Option<([f64; 3], f64)> {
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

pub(super) fn involute_signed_distance(dist: &InvoluteGearDistance<'_>, p: [f64; 3]) -> f64 {
    let d = dist.distance(p);
    if dist.gear.contains(p) { -d } else { d }
}

