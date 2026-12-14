//! M1-080 (LLM-built): a plain tank case, same solver and steps as the command line. Usage: m1080-still <case.json> <out_dir>
//! state_t*.bin at the times below, f32: n, t, then x y z u v w rho per particle. count.csv every 100 steps: t, particles behind a wall, deepest [m], fastest [m/s].
use particlesimulation::{case::CaseFile, wcsph::Solver, Gpu};
use std::path::Path;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let a: Vec<String> = std::env::args().collect();
    if std::env::var_os("CUDA_VISIBLE_DEVICES").is_none_or(|v| v.is_empty()) { return Err("no lease: CUDA_VISIBLE_DEVICES is unset".into()); }
    let CaseFile::Tank(case) = CaseFile::parse(&std::fs::read_to_string(&a[1])?)? else { return Err("not a tank".into()) };
    let (out, gpu) = (Path::new(&a[2]), Gpu::new(0)?);
    std::fs::create_dir_all(out)?;
    let mut s = Solver::new(&gpu, &case, &case.plan()?, case.wcsph.clone().ok_or("no wcsph block")?)?;
    let size = [case.tank_length_x_m, case.tank_width_y_m, f64::INFINITY];
    let mut times = vec![0.02, 0.1, 0.5, 1.0, 1.5];
    let mut csv = String::from("t_s,behind_a_wall,deepest_m,fastest_m_s\n");
    for k in 1..=s.d.steps {
        let fastest = s.step(&gpu)?;
        let save = times.first().is_some_and(|t| s.time_s >= t - 0.5 * s.d.dt_s);
        if k % 100 != 0 && !save { continue; }
        let q = s.snapshot(&gpu)?;
        let deep: Vec<f64> = q.pos.iter().map(|x| (0..3).map(|d| (-x[d]).max(x[d] - size[d])).fold(f64::MIN, f64::max)).collect();
        csv += &format!("{:.6e},{},{:.4e},{fastest:.4e}\n", s.time_s, deep.iter().filter(|d| **d > 0.0).count(), deep.iter().copied().fold(f64::MIN, f64::max));
        if save {
            let mut b: Vec<u8> = [q.pos.len() as f32, s.time_s as f32].iter().flat_map(|v| v.to_le_bytes()).collect();
            for i in 0..q.pos.len() { for v in q.pos[i].iter().chain(&q.vel[i]).chain([&q.rho[i]]) { b.extend((*v as f32).to_le_bytes()); } }
            std::fs::write(out.join(format!("state_t{:.2}.bin", times.remove(0))), b)?;
        }
    }
    Ok(std::fs::write(out.join("count.csv"), csv)?)
}
