#!/usr/bin/env python3
"""Cases of M1-033 (RULES.md). `make_cases.py`: write them; `--check`: compare the files with the generator."""
import json, pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent
A, W, H0, TOP = 0.020, 0.140, 0.240, 0.260   # slot width, tank width, initial head, side-wall height [m]
FLOOR, SINK = 0.012, -0.040                  # floor thickness, height of the sink plane [m]
C0, LAYERS, T_END = 28.0, 10, 0.9
ACROSS = (5, 10, 20, 40)

# cases/dam_break/lobovsky_h300_limiter_delta_shift_pairnn_tc0.json, plus run controls.
SCHEME = dict(h_ratio=1.5, viscosity_pa_s=0.00089, gravity_m_s2=9.81, wall_layers=3, cfl=0.25, damping_time_s=0.0,
              damping_end_s=0.0, hydrostatic_init=True, riemann_dissipation_limiter=True, density_diffusion_delta=0.1,
              particle_shifting=2.0, wall_pressure="pair", wall_pressure_non_negative=True, tensile_pressure_floor_pa=0.0)


def case(n, precision="f32", emitter=False):
    dp = round(A / n, 9)
    lz = round(LAYERS * dp, 9)
    fluid = 0 if emitter else round(W / dp) * round(H0 / dp) * LAYERS
    box = lambda name, y0: dict(name=name, min_m=[-0.1, y0, 0.0], max_m=[W + 0.1, TOP, lz + dp])
    c = dict(
        slot=dict(floor_thickness_m=FLOOR), tank_size_m=[W, TOP, lz], spacing_m=dp, density_kg_m3=997.0, sound_speed_m_s=C0,
        initial_fill_m=0.0 if emitter else H0, pool_capacity=10 * n * n * LAYERS if emitter else fluid, max_particles=2_000_000, emitters=[],
        outlets=[dict(centre_m=[W / 2, SINK, lz / 2], normal=[0.0, -1.0, 0.0], axis_u=[1.0, 0.0, 0.0],
                      half_extents_m=[A / 2, lz / 2], hole_depth_m=0.0, capture_half_extents_m=[W, lz / 2])],
        gauges=[box("tank", 0.0)], max_holdup_m3=1.0, head_reference_z_m=0.0,
        steady=dict(window_s=0.001, outflow_tolerance=0.05, inventory_drift_tolerance=0.02),
        ledger_interval_steps=10 * n, ledger_tolerance_kg=1e-12,
        wcsph=dict(SCHEME, end_time_s=T_END, precision=precision, guard_interval_steps=50, max_neighbours=256))
    if emitter:
        # A 10 mm wide sheet at 1 m/s, 100 mm above the floor; it falls through the 20 mm slot to the sink.
        c["emitters"] = [dict(centre_m=[W / 2, 0.1, lz / 2], normal=[0.0, -1.0, 0.0], axis_u=[1.0, 0.0, 0.0],
                              half_extents_m=[A / 4, lz / 2], flow_m3_s=round(1.0 * A / 2 * lz, 12), ramp_s=0.0)]
        c["gauges"] = [box("above_20mm", 0.02), box("above_floor", 0.0)]
        c["wcsph"]["end_time_s"] = 1.3
        c["ledger_interval_steps"] = 20
    return {"tank_drain": c}


def files():
    out = {f"drain_n{n:02d}.json": case(n) for n in ACROSS}
    out["drain_n10_f64.json"] = case(10, "f64")
    for n in (10, 20):
        out[f"emitter_n{n}.json"] = case(n, emitter=True)
    return {k: json.dumps(v, indent=1) + "\n" for k, v in out.items()}


if __name__ == "__main__":
    for name, text in files().items():
        p = HERE / "cases" / name
        if "--check" in sys.argv:
            assert p.read_text() == text, name
        else:
            p.parent.mkdir(exist_ok=True)
            p.write_text(text)
    print("ok")
