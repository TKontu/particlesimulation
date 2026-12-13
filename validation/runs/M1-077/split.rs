// Force split of M1-077 for scheme_profile = dualsphysics_like (LLM-built); make_watch.py puts it in the place of the split of M1-068.
// The first six add up to the acceleration without gravity. The last two are read beside them: the part of the wall force that comes from the wall's own
// acceleration in the mirror pressure, and what the pairs with a wall under suction would be without that part, all else equal.
const TERMS: [&str; 8] = ["push_oil", "suction_oil", "push_wall", "suction_wall", "viscosity_oil", "viscosity_wall", "of_the_wall_acceleration", "suction_wall_without_it"];

/// Acceleration of particle i split by [`TERMS`], the kernel sum around it over rest, its oil and wall neighbours within 2 h, and the largest difference
/// [kg/m^3] between the density the device gave a wall particle in reach and the host rule. `values`: what the device used in this step
/// (`Solver::mirror_point_values`). push, suction: pairs whose mean pressure is above or below that of the air.
fn split(s: &Solver, case: &SceneCase, t: f64, q: &Snapshot, on: &[bool], w: &Walls, values: &[(f64, V)], i: usize) -> ([V; 8], f64, usize, usize, f64) {
    let (h, c0, rho0, m, mu) = (s.d.h_m, s.d.c0_m_s, case.density_kg_m3, s.d.particle_mass_kg, case.wcsph.viscosity_pa_s);
    let Shape::Cylinder { centre_m, radius_m, length_m } = case.bodies[0].shape else { panic!("the first body is the disk") };
    let motions = case.motions();
    let (xi, ui, ri) = (q.pos[i], q.vel[i], q.rho[i]);
    let far = |p: V| norm(sub(p, xi));
    let pool: Vec<usize> = (0..q.pos.len()).filter(|&j| on[j] && far(q.pos[j]) < 8.0 * h).collect(); // all that a mirror point in reach can see
    let oil: Vec<usize> = pool.iter().copied().filter(|&j| j != i && far(q.pos[j]) < 2.0 * h).collect();
    let wall: Vec<usize> = (0..w.now.len()).filter(|&k| far(w.now[k].0) < 2.0 * h).collect();
    let mut a = [[0.0; 3]; 8];
    let mut check = 0f64;
    let mut pair = |x: V, uj: V, rj: f64, side: usize, part: f64| {
        let (d, vol) = (sub(x, xi), m / rj);
        let r = norm(d);
        let (e, dw) = (d.map(|c| c / r), wendland_dw(r, h));
        let mean = |pj: f64| (rj * eos_pressure(ri, rho0, c0) + ri * pj) / (ri + rj);
        let (pj, f) = (eos_pressure(rj, rho0, c0), 2.0 * vol * dw / ri);
        let visc = viscous_pair_acceleration(ViscosityForm::Morris, mu, vol, ri, dw, r, sub(ui, uj), e);
        for k in 0..3 {
            a[2 * side + (mean(pj) < 0.0) as usize][k] += f * mean(pj) * e[k];
            a[4 + side][k] += visc[k];
            if side == 1 {
                a[6][k] += f * (mean(pj) - mean(pj - part)) * e[k];
                a[7][k] += f * mean(pj - part).min(0.0) * e[k];
            }
        }
    };
    for &j in &oil { pair(q.pos[j], q.vel[j], q.rho[j], 0, 0.0); }
    for &k in &wall {
        let ((x, v, n), (rho, ghost)) = (w.now[k], values[k]);
        // Depth and acceleration matter for the turning disk only; housing and tank stand still.
        let (mut part, g) = (0.0, w.group[k]);
        if g == 1 {
            let o = sub(w.rest[k], centre_m);
            let depth = (radius_m - o[0].hypot(o[1])).min(0.5 * length_m - o[2].abs());
            let acc = motions[0].point_acceleration(x, t);
            part = 2.0 * depth * rho0 * dot(acc, n);
            let at: V = std::array::from_fn(|c| x[c] + 2.0 * depth * n[c]);
            let nb: Vec<(V, V, f64)> = pool.iter().map(|&j| (sub(q.pos[j], at), q.vel[j], q.rho[j])).filter(|b| norm(b.0) < 2.0 * h).collect();
            let host = mirror_point_values(&nb, m, h, rho0, c0, &MirrorWall { normal: n, depth, velocity: v, g_eff: sub(s.gravity, acc) });
            check = check.max((host.density - rho).abs());
        }
        if rho > 0.0 { pair(x, ghost, rho, 1, part); }
    }
    let dist = |p: V| norm(sub(p, xi));
    let sum = kernel_sum_over_rest(&oil.iter().map(|&j| dist(q.pos[j])).collect::<Vec<_>>(), &wall.iter().map(|&k| dist(w.now[k].0)).collect::<Vec<_>>(), m, s.d.wall_volume_m3, h, rho0);
    (a, sum, oil.len(), wall.len(), check)
}

