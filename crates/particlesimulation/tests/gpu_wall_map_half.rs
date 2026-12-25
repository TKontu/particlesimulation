//! M1-115 step 4: wall maps stored as half floats (`wcsph.wall_map_half`). What the device reads from such a map is what the host reads from the rounded map: at
//! places beside a housing, a disk and a block with a window that turns about a tilted axis, and beside a gear on a tilted axis; rates, loads, kernel sums and
//! shifts in both precisions. Then a ring and a scene over some hundred steps. Without the option the solver reads the map in single precision as before.
//! The host test checks that the places are worth reading and needs no device; the others need one (`--features gpu`).
use particlesimulation::gear_sump::InvoluteGear;
use particlesimulation::kinematics::RotatingBody;
use particlesimulation::wall_map::*;
use particlesimulation::wcsph::*;

const DP: f64 = 0.002;
const H: f64 = 1.5 * DP;
const C0: f64 = 60.0;
const RHO0: f64 = 885.0;
const MASS: f64 = RHO0 * DP * DP * DP;
/// Strong, so that the weight of the liquid beside the walls counts as much as the pressure.
const GRAVITY: [f64; 3] = [900.0, -2500.0, 400.0];
/// Start of the step: the bodies have turned and still speed up.
const T: f64 = 0.02;
/// Step size behind the shifts.
const DT: f64 = 1e-6;

struct Walls { shapes: Vec<(u32, WallShape)>, bodies: Vec<RotatingBody>, from: [f64; 3], to: [f64; 3] }

/// A corner of a housing (group 0), a turning disk (1) and a block with a window on a tilted axis (2). Every face lies between two points of the wall's lattice.
fn box_and_cylinder() -> Walls {
    Walls { shapes: vec![(0, WallShape::Outside { lo: [0.0; 3], hi: [0.08, 0.064, 0.056] }),
                         (1, WallShape::Cylinder { centre: [0.04, 0.03, 0.03], radius: 0.015, half_length: 0.01 }),
                         (2, WallShape::Box { lo: [0.052, 0.02, 0.02], hi: [0.07, 0.046, 0.04], hole: Some(([0.052, 0.026, 0.026], [0.06, 0.038, 0.034])) })],
            bodies: vec![RotatingBody { origin_m: [0.04, 0.03, 0.03], axis: [0.0, 0.0, 1.0], omega_rad_s: 160.0, ramp_s: 0.04 },
                         RotatingBody { origin_m: [0.06, 0.02, 0.03], axis: [0.2, -0.3, 0.9], omega_rad_s: -56.0, ramp_s: 0.04 }],
            from: [0.0; 3], to: [0.08, 0.064, 0.056] }
}

/// The pinion of the FZG C-PT case on a tilted axis.
fn gear() -> Walls {
    let c = [0.06, 0.06, 0.03];
    let g = InvoluteGear { centre_m: c, module_m: 4.5e-3, teeth: 16, pressure_angle_deg: 20.0, profile_shift: 0.1817, tip_diameter_m: 82.5e-3, root_diameter_m: 62.39e-3, face_width_m: 14.0e-3 };
    Walls { shapes: vec![(1, WallShape::InvoluteGear(g))], bodies: vec![RotatingBody { origin_m: c, axis: [0.1, 0.2, 1.0], omega_rad_s: 100.0, ramp_s: 0.04 }],
            from: [0.01, 0.01, 0.005], to: [0.11, 0.11, 0.055] }
}

fn dist(a: &[f64; 3], b: &[f64; 3]) -> f64 { (0..3).map(|k| (a[k] - b[k]).powi(2)).sum::<f64>().sqrt() }
fn len(v: &[f64; 3]) -> f64 { dist(v, &[0.0; 3]) }

struct Liquid { x: Vec<[f64; 3]>, v: Vec<[f64; 3]>, rho: Vec<f64> }

impl Walls {
    fn maps(&self) -> Vec<WallMap> { build_maps(&self.shapes, DP, H).unwrap() }
    #[cfg(feature = "gpu")]
    fn maps_for(&self, form: ViscosityForm) -> Vec<WallMap> { build_maps_for(&self.shapes, DP, H, form).unwrap() }

    fn body(&self, group: u32) -> Option<&RotatingBody> { (group as usize).checked_sub(1).map(|k| &self.bodies[k]) }

    /// Place of `x` in the rest frame of a wall, and the rotation of that wall.
    fn rest(&self, group: u32, x: [f64; 3]) -> ([f64; 3], [[f64; 3]; 3]) {
        let Some(b) = self.body(group) else { return (x, [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]) };
        let (r, o) = (b.rotation_matrix(T), b.origin_m);
        (std::array::from_fn(|k| o[k] + (0..3).map(|j| r[j][k] * (x[j] - o[j])).sum::<f64>()), r)
    }

    /// Liquid particles out of reach of each other, so that each sees the walls alone; their distance to the nearest wall in spacings lies between the two given
    /// (below 0: behind its surface, the housing's too).
    fn lonely(&self, maps: &[WallMap], nearest: f64, farthest: f64) -> Liquid {
        let u = |i: usize, k: usize| ([0.8191725134, 0.6710436067, 0.5497004779][k] * i as f64).fract();
        let mut l = Liquid { x: vec![], v: vec![], rho: vec![] };
        let out = (-nearest).max(0.0) * DP;
        for i in 1..=15_000 {
            let p: [f64; 3] = std::array::from_fn(|k| self.from[k] - out + u(i, k) * (self.to[k] - self.from[k] + 2.0 * out));
            let d = maps.iter().map(|m| m.distance(self.rest(m.group, p).0).0).fold(f64::INFINITY, f64::min);
            if d < nearest || d > farthest || l.x.iter().any(|y| dist(&p, y) < 3.01 * DP) { continue; }
            l.x.push(p);
            l.v.push(std::array::from_fn(|k| 3.0 * (u(i + 7, (k + 1) % 3) - 0.5)));
            l.rho.push(RHO0 * (1.0 + 4e-3 * (u(i + 31, 2) - 0.5))); // pressure and suction
        }
        l
    }

    /// Every wall at a particle, turned into the global frame, with the motion of the wall there.
    fn samples(&self, maps: &[WallMap], x: [f64; 3]) -> Vec<(u32, WallSample, WallMotion)> {
        maps.iter().map(|m| {
            let (p, r) = self.rest(m.group, x);
            let (b, w) = (self.body(m.group), m.read(p));
            let g = std::array::from_fn(|k| (0..3).map(|j| r[k][j] * w.g[j]).sum());
            let turned = |m: &[f64; 6]| {
                let col = |j: usize| -> [f64; 3] { let c = times(m, r[j]); std::array::from_fn(|k| (0..3).map(|i| r[k][i] * c[i]).sum()) };
                let c = [col(0), col(1), col(2)];
                [c[0][0], c[1][0], c[2][0], c[1][1], c[2][1], c[2][2]]
            };
            let a = b.map_or([0.0; 3], |b| b.point_acceleration(x, T));
            (m.group, WallSample { g, t: turned(&w.t), k: turned(&w.k), ..w },
             WallMotion { v: b.map_or([0.0; 3], |b| b.point_velocity(x, T)), omega: b.map_or([0.0; 3], |b| b.angular_velocity(T)), pull: std::array::from_fn(|k| GRAVITY[k] - a[k]) })
        }).collect()
    }

    /// The wall's kernel sum over its lattice as `ps_wall_map_sums` takes it: for boxes and gears the sign of the stored distance says which points are wall.
    fn lattice_sum(&self, m: &WallMap, shape: &WallShape, x: [f64; 3]) -> f64 {
        let p = self.rest(m.group, x).0;
        if m.read(p).l <= 0.0 { return 0.0; }
        if shape.cylindrical_params().0 != 0 { return wall_lattice_sum(shape, p, DP, H); }
        if m.distance(p).0 * DP >= 2.0 * H { return 0.0; }
        let at = |k: usize, n: i64| m.anchor[k] + (n as f64 + 0.5) * DP;
        let range = |k: usize| { let n = ((p[k] - m.anchor[k]) / DP).floor() as i64; n - 4..=n + 4 };
        let mut sum = 0.0;
        for a in range(0) { for b in range(1) { for c in range(2) {
            let q = [at(0, a), at(1, b), at(2, c)];
            let r = dist(&p, &q);
            if r < 2.0 * H && m.distance(q).0 < 0.0 { sum += wendland(r, H); }
        } } }
        DP.powi(3) * sum
    }

    /// What the solver should give for these maps.
    fn host(&self, maps: &[WallMap], prm: &WcsphParams, l: &Liquid) -> Host {
        let n = l.x.len();
        let mut h = Host { acceleration: vec![[0.0; 3]; n], rate: vec![0.0; n], loads: vec![[0.0; 6]; 1 + self.bodies.len()], sum: vec![0.0; n], lattice: vec![0.0; n], shift: vec![[0.0; 3]; n] };
        let (own, weight) = (kernel_sum_over_rest(&[], &[], MASS, DP.powi(3), H, RHO0), RHO0 / MASS / lattice_number_density(DP, H));
        for i in 0..n {
            let walls = self.samples(maps, l.x[i]);
            let (s, g) = (walls.iter().map(|w| w.1.s).sum::<f64>(), std::array::from_fn(|k| walls.iter().map(|w| w.1.g[k]).sum::<f64>()));
            for (group, w, motion) in &walls {
                let (push, friction, rate) = wall_rates(prm, RHO0, C0, 2.0 * H, &Oil { u: l.v[i], rho: l.rho[i], thin: false }, w, motion);
                let (f, m) = wall_load(l.x[i], MASS, push, friction, w, prm.viscosity_form);
                h.rate[i] += rate;
                for k in 0..3 { h.acceleration[i][k] += push[k] + friction[k]; h.loads[*group as usize][k] += f[k]; h.loads[*group as usize][k + 3] += m[k]; }
            }
            h.sum[i] = own + weight * s;
            h.lattice[i] = own + weight * maps.iter().zip(&self.shapes).map(|(m, shape)| self.lattice_sum(m, &shape.1, l.x[i])).sum::<f64>();
            // `shift_displacement` with the walls as the only neighbour: none along the surface normal, so none at all where the liquid counts as a surface.
            if MASS / l.rho[i] * wendland_alpha(H) + s < SHIFT_SURFACE_HI { continue; }
            let mut e: [f64; 3] = g.map(|g| -2.0 * H * len(&l.v[i]) * DT * g);
            let cap = SHIFT_MAX_FRACTION * DP;
            if len(&e) > cap { let c = cap / len(&e); e = e.map(|v| v * c); }
            // Then nothing along the slope of the distance (shift_wall_tangent_exact_normal), wall after wall.
            for m in maps {
                let (p, r) = self.rest(m.group, l.x[i]);
                let (d, a) = m.distance(p);
                if d >= 2.0 * H / DP || len(&a) <= 1e-12 { continue; }
                let normal: [f64; 3] = std::array::from_fn(|k| (0..3).map(|j| r[k][j] * a[j]).sum::<f64>() / len(&a));
                let along: f64 = (0..3).map(|k| e[k] * normal[k]).sum();
                for k in 0..3 { e[k] -= along * normal[k]; }
            }
            h.shift[i] = e;
        }
        h
    }
}

struct Host { acceleration: Vec<[f64; 3]>, rate: Vec<f64>, loads: Vec<[f64; 6]>, sum: Vec<f64>, lattice: Vec<f64>, shift: Vec<[f64; 3]> }

fn most(v: &[[f64; 3]]) -> f64 { v.iter().map(len).fold(0.0, f64::max) }
fn apart(a: &[[f64; 3]], b: &[[f64; 3]]) -> f64 { assert_eq!(a.len(), b.len()); a.iter().zip(b).map(|(p, q)| dist(p, q)).fold(0.0, f64::max) }
fn largest(v: &[f64]) -> f64 { v.iter().fold(0.0, |a, b| a.max(b.abs())) }
fn gap(a: &[f64], b: &[f64]) -> f64 { assert_eq!(a.len(), b.len()); a.iter().zip(b).map(|(p, q)| (p - q).abs()).fold(0.0, f64::max) }

fn options(half: bool) -> WcsphParams {
    WcsphParams {
        exact_wall_map: true,
        wall_map_sparse: false,
        wall_map_pinch_relief: false,
        wall_map_corner_exact_normal: false,
        wall_map_ksum_lattice: false,
        precision: if half { Precision::F32 } else { Precision::F64 },
        viscosity_pa_s: 0.1,
        damping_time_s: 0.0,
        hydrostatic_init: false,
        riemann_dissipation_limiter: true,
        particle_shifting: 0.0,
        shift_interval_steps: 1,
        shift_wall_tangent_exact_normal: false,
        density_reset_interval_steps: 0,
        density_reset_two_sided: false,
        density_reset_relaxation: 1.0,
        tensile_pressure_floor_pa: None,
        density_rate_from_new_velocity: false,
        ..Default::default()
    }
}

#[cfg(feature = "gpu")]
fn options_for(half: bool, form: ViscosityForm) -> WcsphParams {
    WcsphParams {
        viscosity_form: form,
        viscous_cfl: if form == ViscosityForm::MonaghanCentral { MAX_CENTRAL_VISCOUS_CFL } else { 0.125 },
        ..options(half)
    }
}

fn rounded(maps: &[WallMap]) -> Vec<WallMap> { maps.iter().cloned().map(|mut m| { m.round_to_half().unwrap(); m }).collect() }

/// The places lie at every wall, some shifts survive, and the rounding is large enough that a device reading other numbers than the host would be noticed.
#[test]
fn the_places_tell_rounded_maps_from_others() {
    for (name, walls) in [("box and cylinder", box_and_cylinder()), ("gear", gear())] {
        let maps = walls.maps();
        let small = rounded(&maps);
        let l = walls.lonely(&maps, 0.1, 2.9);
        let at: Vec<usize> = maps.iter().map(|m| l.x.iter().filter(|x| m.read(walls.rest(m.group, **x).0).l > 0.0).count()).collect();
        let (a, b) = (walls.host(&maps, &options(false), &l), walls.host(&small, &options(true), &l));
        let seen = [apart(&a.acceleration, &b.acceleration) / most(&a.acceleration), gap(&a.rate, &b.rate) / largest(&a.rate), gap(&a.sum, &b.sum)];
        let deep = walls.lonely(&maps, -1.2, -0.4);
        let (c, d) = (walls.host(&maps, &options(false), &deep), walls.host(&small, &options(true), &deep));
        let moved = d.shift.iter().filter(|s| len(s) > 1e-6 * most(&d.shift)).count();
        println!("{name}: {} places, at the walls {at:?}; rounding seen in acceleration, rate, sum {seen:?}; {} places for shifts, {moved} shifts, rounding seen {:.1e}; lattice sums {:.1e}",
            l.x.len(), deep.x.len(), apart(&c.shift, &d.shift) / most(&c.shift), gap(&a.lattice, &b.lattice));
        assert!(at.iter().all(|n| *n > 30), "{name}: {at:?}");
        assert!(seen.iter().all(|e| *e > 1e-6 && *e < 5e-3), "{name}: {seen:?}");
        assert!(moved > 20 && apart(&c.shift, &d.shift) > 1e-6 * most(&c.shift), "{name}: {moved} shifts");
        assert!(largest(&b.lattice) > 0.5, "{name}");
    }
}

#[cfg(feature = "gpu")]
mod gpu {
    use super::*;
    use particlesimulation::case::CaseFile;
    use particlesimulation::neighbours::Domain;
    use particlesimulation::Gpu;
    use serde_json::{json, Value};

    fn solver(gpu: &Gpu, walls: &Walls, maps: &[WallMap], l: &Liquid, prm: WcsphParams) -> Solver {
        let d = Derived { h_m: H, support_m: 2.0 * H, c0_m_s: C0, particle_mass_kg: MASS, wall_volume_m3: DP.powi(3), dt_s: DT, dt_acoustic_s: DT, dt_viscous_s: f64::INFINITY,
            dt_body_force_s: 1.0, steps: 10, depth_m: 0.03, pressure_scale_pa: 1.0, residual_velocity_threshold_m_s: 0.0 };
        let none = WallGeometry { groups: vec![], normals: vec![], depths: vec![] };
        let mut s = Solver::from_particles_with_maps(gpu, &l.x, &l.rho, &[], &none, Domain { min: [-0.02; 3], max: [0.13; 3] }, 0.0, &walls.bodies, RHO0, d, prm, maps.to_vec()).unwrap();
        s.gravity = GRAVITY;
        s.set_velocities(gpu, &l.v).unwrap();
        s.time_s = T;
        s
    }

    /// Bytes of the maps in the record: 56 per node, 28 with the option, which is then named.
    fn check_report(r: &Value, nodes: &[u64], half: bool) {
        let each = if half { 28 } else { 56 };
        let bytes: Vec<u64> = r["maps"].as_array().unwrap().iter().map(|m| m["bytes"].as_u64().unwrap()).collect();
        assert_eq!(bytes, nodes.iter().map(|n| n * each).collect::<Vec<_>>());
        assert_eq!(r["bytes"], bytes.iter().sum::<u64>());
        assert_eq!(r.get("stored_as").is_some(), half, "a record without the option is as before: {r}");
    }

    /// The device against the host with the map the device should hold. `other`: the host with the other map, from which double precision must tell it.
    fn check(walls: &Walls, half: bool) {
        check_form(walls, half, ViscosityForm::Morris);
    }

    fn check_form(walls: &Walls, half: bool, form: ViscosityForm) {
        let gpu = Gpu::new(0).unwrap();
        let single = walls.maps_for(form);
        let small = rounded(&single);
        let (held, other) = if half { (&small, &single) } else { (&single, &small) };
        let nodes: Vec<u64> = single.iter().map(|m| m.dims.iter().map(|d| *d as u64).product()).collect();
        let (near, deep) = (walls.lonely(&single, 0.1, 2.9), walls.lonely(&single, -1.2, -0.4));
        let precision = if half { Precision::F32 } else { Precision::F64 };
        {
            let prm = WcsphParams { precision, ..options_for(half, form) };
            let (tol, double) = if precision == Precision::F64 { (1e-11, true) } else { (3e-5, false) };
            let (want, not) = (walls.host(held, &prm, &near), walls.host(other, &prm, &near));
            let mut s = solver(&gpu, walls, &single, &near, prm.clone());
            s.record_loads = true;
            let rep = s.wall_map_report().unwrap();
            check_report(&rep, &nodes, half);
            if form == ViscosityForm::MonaghanCentral {
                let cv = &rep["central_viscosity"];
                assert_eq!(cv["numbers_per_node"], CENTRAL_FIELDS);
                assert_eq!(cv["bytes"], nodes.iter().sum::<u64>() * CENTRAL_FIELDS as u64 * 4);
            }
            let a: Vec<[f64; 3]> = s.rates_preview(&gpu).unwrap().iter().map(|a| std::array::from_fn(|k| a[k] - GRAVITY[k])).collect();
            let (rate, loads) = (s.density_rates(&gpu).unwrap(), s.wall_loads_by_body(&gpu).unwrap());
            let (top, top_rate) = (most(&want.acceleration), largest(&want.rate));
            assert!(apart(&a, &want.acceleration) < tol * top, "{precision:?}: acceleration {:e} of {top:e}", apart(&a, &want.acceleration));
            assert!(gap(&rate, &want.rate) < tol * top_rate, "{precision:?}: density rate {:e} of {top_rate:e}", gap(&rate, &want.rate));
            for (g, l) in std::iter::once(&loads.stationary).chain(&loads.bodies).enumerate() {
                let (f, m) = (want.loads[g][..3].try_into().unwrap(), want.loads[g][3..].try_into().unwrap());
                // The sums run over many particles of both signs: compare with the largest share of one of them.
                assert!(dist(&l.force_n, &f) < 30.0 * tol * MASS * top && dist(&l.moment_origin_nm, &m) < 3.0 * tol * MASS * top, "{precision:?}: load on group {g}: {l:?}, host {f:?} {m:?}");
            }
            // Kernel sums and shifts are taken in double precision from the map in both settings; the sum of the solver is not.
            let sums = |lattice: bool| solver(&gpu, walls, &single, &near, WcsphParams { density_reset_interval_steps: 1, wall_map_ksum_lattice: lattice, ..prm.clone() }).kernel_sum_preview(&gpu).unwrap();
            let (sum, lattice) = (sums(false), sums(true));
            let room = if double { 1e-10 } else { 1e-5 };
            assert!(gap(&sum, &want.sum) < room && gap(&lattice, &want.lattice) < room, "{precision:?}: kernel sums {:e} {:e}", gap(&sum, &want.sum), gap(&lattice, &want.lattice));
            let shift = solver(&gpu, walls, &single, &deep, WcsphParams { particle_shifting: 2.0, shift_wall_tangent_exact_normal: true, ..prm.clone() }).shift_preview(&gpu).unwrap();
            let (moved, not_moved) = (walls.host(held, &prm, &deep).shift, walls.host(other, &prm, &deep).shift);
            let shift_tol = if double { 1e-9 } else { 1e-5 };
            assert!(apart(&shift, &moved) < shift_tol * most(&moved), "{precision:?}: shifts {:e} of {:e}", apart(&shift, &moved), most(&moved));
            if double {
                assert!(apart(&a, &not.acceleration) > 100.0 * tol * top && gap(&rate, &not.rate) > 100.0 * tol * top_rate && gap(&sum, &not.sum) > 100.0 * room
                        && apart(&shift, &not_moved) > 1e-7 * most(&moved), "the device must hold this map and not the other");
            }
        }
    }

    #[test]
    fn gpu_half_maps_of_box_and_cylinder_read_as_on_the_host() { check(&box_and_cylinder(), true); }

    #[test]
    fn gpu_half_map_of_a_gear_reads_as_on_the_host() { check(&gear(), true); }

    /// M1-118: `wall_map_half` + `monaghan_central` (K stays in single precision) matches the host on box+cylinder and gear.
    #[test]
    fn gpu_half_maps_monaghan_central_read_as_on_the_host() {
        for half in [true, false] {
            check_form(&box_and_cylinder(), half, ViscosityForm::MonaghanCentral);
            check_form(&gear(), half, ViscosityForm::MonaghanCentral);
        }
    }

    /// Without the option the device holds and reads single precision, and the record is as before.
    #[test]
    fn gpu_maps_without_the_option_are_unchanged() { check(&box_and_cylinder(), false); check(&gear(), false); }

    /// A case with the options of the locked scheme of M1-035 and `own` in its block, in FP32 (half maps) or FP64 (single maps).
    fn case(text: &str, block: &str, own: &Value, half: bool) -> CaseFile {
        let mut v: Value = serde_json::from_str(text).unwrap();
        let w = v[block]["wcsph"].as_object_mut().unwrap();
        let scheme: Value = serde_json::from_str(include_str!("../../../validation/runs/M1-035/SCHEME.json")).unwrap();
        for (k, q) in scheme.as_object().unwrap().iter().chain(own.as_object().unwrap()) { w.insert(k.clone(), q.clone()); }
        w.insert("wall_map_sparse".into(), false.into());
        w.insert("precision".into(), if half { "f32" } else { "f64" }.into());
        CaseFile::parse(&v.to_string()).unwrap()
    }

    /// Liquid between a turning shaft and a fixed ring, 400 steps: it stays in the gap and moves as with the maps in single precision.
    #[test]
    fn gpu_ring_runs_on_half_maps() {
        let gpu = Gpu::new(0).unwrap();
        // wall_velocity and viscosity_form: the wall map refuses those of the case file.
        let own = json!({"wall_velocity": "mirror", "viscosity_form": "morris"});
        let mut wall_speed = 0.0;
        let [single, half] = [false, true].map(|half| {
            let CaseFile::Couette(c) = case(include_str!("../../../cases/couette/couette.json"), "couette", &own, half) else { panic!("couette") };
            let (g, d) = (c.geometry().unwrap(), c.derive().unwrap());
            let maps = build_maps(&c.wall_shapes(), c.spacing_m, d.h_m).unwrap();
            let nodes: Vec<u64> = maps.iter().map(|m| m.dims.iter().map(|d| *d as u64).product()).collect();
            let mut s = Solver::from_particles_with_maps(&gpu, &g.fluid, &vec![c.density_kg_m3; g.fluid.len()], &g.walls, &g.wall, g.domain, g.length_z_m, &[c.body()], c.density_kg_m3, d, c.wcsph.clone(), maps).unwrap();
            check_report(&s.wall_map_report().unwrap(), &nodes, half);
            for _ in 0..400 { s.step(&gpu).unwrap(); }
            let now = s.snapshot(&gpu).unwrap();
            for p in &now.pos { let r = p[0].hypot(p[1]); assert!(r > c.r_inner_m - 0.5 * c.spacing_m && r < c.r_outer_m + 0.5 * c.spacing_m, "oil at radius {r}"); }
            wall_speed = c.omega_rad_s * c.r_inner_m;
            now
        });
        assert_eq!(single.pos.len(), half.pos.len());
        let off = single.vel.iter().zip(&half.vel).map(|(a, b)| dist(a, b)).sum::<f64>() / half.vel.len() as f64;
        println!("ring: velocities apart {:.2e} of the wall speed on average", off / wall_speed);
        assert!(off > 0.0 && off < 0.01 * wall_speed, "{off} of {wall_speed}");
    }

    /// The splash case over some hundred steps through the path of the program: the count of liquid closes at every step, in both forms.
    #[test]
    fn gpu_scene_runs_on_half_maps() {
        let gpu = Gpu::new(0).unwrap();
        let text = include_str!("../../../cases/splash_collector/splash_collector.json").replace("\"ramp_s\": 0.1", "\"ramp_s\": 0.03");
        for half in [false, true] {
            let CaseFile::Scene(c) = case(&text, "scene", &json!({"end_time_s": 0.008}), half) else { panic!("scene") };
            let steps = c.derive().unwrap().steps;
            assert!((300..1000).contains(&steps), "{steps} steps");
            let nodes: Vec<u64> = c.wall_shapes().unwrap().iter().map(|(_, w)| map_size(w, c.spacing_m, c.derive().unwrap().h_m).unwrap().1.iter().map(|d| *d as u64).product()).collect();
            let free = gpu.ctx.mem_get_info().unwrap().0;
            let (r, _) = particlesimulation::scene::run(&gpu, &c, free, None).unwrap();
            check_report(&r["wall_map"], &nodes, half);
            let l = &r["circulation"];
            assert!(l["ledger_closes_every_step"] == true && l["ids_unique"] == true, "half {half}: {l}");
            assert!(r["acceptance"]["pass"] == true, "half {half}: {}", r["acceptance"]);
        }
    }

    /// M1-118: multi-step ring and splash scene evolution with `wall_map_half` + `monaghan_central` (`viscous_cfl = 0.05`).
    #[test]
    fn gpu_ring_and_scene_run_on_half_maps_monaghan_central() {
        let gpu = Gpu::new(0).unwrap();
        // 1. Multi-step ring (200 steps at viscous_cfl = 0.05)
        let own = json!({"wall_velocity": "mirror", "viscosity_form": "monaghan_central", "viscous_cfl": MAX_CENTRAL_VISCOUS_CFL});
        let mut wall_speed = 0.0;
        let [single, half] = [false, true].map(|half| {
            let CaseFile::Couette(c) = case(include_str!("../../../cases/couette/couette.json"), "couette", &own, half) else { panic!("couette") };
            let (g, d) = (c.geometry().unwrap(), c.derive().unwrap());
            let maps = build_maps_for(&c.wall_shapes(), c.spacing_m, d.h_m, c.wcsph.viscosity_form).unwrap();
            let nodes: Vec<u64> = maps.iter().map(|m| m.dims.iter().map(|d| *d as u64).product()).collect();
            let mut s = Solver::from_particles_with_maps(&gpu, &g.fluid, &vec![c.density_kg_m3; g.fluid.len()], &g.walls, &g.wall, g.domain, g.length_z_m, &[c.body()], c.density_kg_m3, d, c.wcsph.clone(), maps).unwrap();
            check_report(&s.wall_map_report().unwrap(), &nodes, half);
            for _ in 0..200 { s.step(&gpu).unwrap(); }
            let now = s.snapshot(&gpu).unwrap();
            for p in &now.pos { let r = p[0].hypot(p[1]); assert!(r > c.r_inner_m - 0.5 * c.spacing_m && r < c.r_outer_m + 0.5 * c.spacing_m, "oil at radius {r}"); }
            wall_speed = c.omega_rad_s * c.r_inner_m;
            now
        });
        assert_eq!(single.pos.len(), half.pos.len());
        let off = single.vel.iter().zip(&half.vel).map(|(a, b)| dist(a, b)).sum::<f64>() / half.vel.len() as f64;
        assert!(off > 0.0 && off < 0.01 * wall_speed, "monaghan_central ring vel diff {off} of {wall_speed}");

        // 2. Multi-step splash scene (0.004 s)
        let text = include_str!("../../../cases/splash_collector/splash_collector.json").replace("\"ramp_s\": 0.1", "\"ramp_s\": 0.03");
        let own_scene = json!({"end_time_s": 0.004, "viscosity_form": "monaghan_central", "viscous_cfl": MAX_CENTRAL_VISCOUS_CFL});
        for half in [false, true] {
            let CaseFile::Scene(c) = case(&text, "scene", &own_scene, half) else { panic!("scene") };
            let nodes: Vec<u64> = c.wall_shapes().unwrap().iter().map(|(_, w)| map_size(w, c.spacing_m, c.derive().unwrap().h_m).unwrap().1.iter().map(|d| *d as u64).product()).collect();
            let free = gpu.ctx.mem_get_info().unwrap().0;
            let (r, _) = particlesimulation::scene::run(&gpu, &c, free, None).unwrap();
            check_report(&r["wall_map"], &nodes, half);
            let l = &r["circulation"];
            assert!(l["ledger_closes_every_step"] == true && l["ids_unique"] == true, "central half {half}: {l}");
            assert!(r["acceptance"]["pass"] == true, "central half {half}: {}", r["acceptance"]);
        }
    }
}
