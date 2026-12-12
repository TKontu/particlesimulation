//! GPU dam-break probe tests (M1-019): need a CUDA device; built only with `--features gpu`.
#![cfg(feature = "gpu")]
use particlesimulation::dam_break::*;
use particlesimulation::*;

fn lobovsky() -> DamBreakCase {
    let v: serde_json::Value = serde_json::from_str(include_str!("../../../cases/dam_break/lobovsky_h300.json")).unwrap();
    serde_json::from_value(v["dam_break"].clone()).unwrap()
}

/// The area-averaged sensor (`ps_dam_break_area_probes`) matches a host oracle built from the snapshot: a sensor
/// inside the hydrostatic column, one straddling the column's free surface (partly dry face) and the dry far-wall s1.
#[test]
fn gpu_area_probe_matches_oracle() {
    let mut c = lobovsky();
    c.probes = vec![
        PressureProbe { name: "in".into(), x_m: 0.3012, y_m: 0.1007, sensor_diameter_m: Some(4.2e-3) },
        PressureProbe { name: "surf".into(), x_m: 0.3, y_m: 0.311, sensor_diameter_m: Some(8.0e-3) },
        PressureProbe { name: "line".into(), x_m: 0.3, y_m: 0.1, sensor_diameter_m: None },
        PressureProbe { name: "s1".into(), x_m: 1.61, y_m: 0.003, sensor_diameter_m: Some(4.2e-3) },
    ];
    let gpu = Gpu::new(0).unwrap();
    let (solver, st, d) = build_solver(&gpu, &c).unwrap();
    let mut area = DeviceAreaProbes::new(&gpu, &c.probes, st.period_z_m).unwrap();
    let got = area.read(&gpu, &solver, c.density_kg_m3).unwrap();
    let snap = solver.snapshot(&gpu).unwrap();
    let (h, per) = (d.h_m, st.period_z_m);
    let oracle = |p: &PressureProbe| -> Option<f64> {
        let dm = p.sensor_diameter_m?;
        let pts = disk_quadrature(0.5 * dm);
        let (mut sum, mut wet) = (0.0, false);
        for o in &pts {
            let q = [p.x_m, p.y_m + o[0], 0.5 * per + o[1]];
            let (mut a, mut b) = (0.0, 0.0);
            for (x, rho) in snap.pos.iter().zip(&snap.rho) {
                let mut dz = x[2] - q[2];
                dz -= per * (dz / per).round();
                let r = ((x[0] - q[0]).powi(2) + (x[1] - q[1]).powi(2) + dz * dz).sqrt() / h;
                if r >= 2.0 { continue; }
                let t = 1.0 - 0.5 * r;
                let w = t.powi(4) * (2.0 * r + 1.0) * d.particle_mass_kg / rho;
                a += solver.pressure(*rho) * w;
                b += w;
            }
            if b > 0.0 { wet = true; sum += a / b; }
        }
        wet.then(|| sum / pts.len() as f64)
    };
    for (p, g) in c.probes.iter().zip(&got) {
        match (oracle(p), g) {
            (Some(o), Some(g)) => assert!((o - g).abs() <= 1e-9 * o.abs().max(1.0), "{}: oracle {o} device {g}", p.name),
            (o, g) => assert_eq!(o, *g, "{}", p.name),
        }
    }
    // Inside the hydrostatic column the face reads about rho g (H - y) (Shepard smoothing over 2h, 2 % allowed).
    let hyd = c.density_kg_m3 * c.wcsph.gravity_m_s2 * (c.column_m[1] - 0.1007);
    let g0 = got[0].unwrap();
    assert!((g0 / hyd - 1.0).abs() < 0.02, "in-column area probe {g0} vs hydrostatic {hyd}");
    assert!(got[1].is_some(), "surface sensor partly wet");
    assert_eq!(got[2], None, "no diameter: no area reading");
    assert_eq!(got[3], None, "far wall dry at t = 0");
}

/// M1-030: the block's initial velocity is on the device before the first step, and free flight keeps it.
#[test]
fn gpu_block_starts_with_its_velocity() {
    let mut c = lobovsky();
    (c.column_m, c.tank_size_m) = ([0.1, 0.1], [0.6, 0.3]);
    (c.column_origin_m, c.initial_velocity_m_s) = (Some([0.2, 0.1]), Some([2.0, -0.5]));
    c.wcsph.gravity_m_s2 = 1e-6;
    c.wcsph.end_time_s = 0.005;
    for p in c.probes.iter_mut() { p.x_m = 0.6; }
    let gpu = Gpu::new(0).unwrap();
    let (mut solver, st, d) = build_solver(&gpu, &c).unwrap();
    let s0 = solver.snapshot(&gpu).unwrap();
    assert!(s0.vel.iter().all(|v| *v == [2.0, -0.5, 0.0]));
    // Hydrostatic start at this gravity: at most rho g H / c0^2 = 1e-7 kg/m3 above rho0.
    assert!(s0.rho.iter().all(|r| (r - c.density_kg_m3).abs() < 1e-6));
    for _ in 0..d.steps { solver.step(&gpu).unwrap(); }
    let s1 = solver.snapshot(&gpu).unwrap();
    for (p, q) in s1.pos.iter().zip(&st.fluid) {
        assert!((p[0] - q[0] - 0.01).abs() < 1e-6 && (p[1] - q[1] + 0.0025).abs() < 1e-6, "{q:?} -> {p:?}");
    }
}
