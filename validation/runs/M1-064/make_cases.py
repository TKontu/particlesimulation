#!/usr/bin/env python3
"""Cases of M1-064 (RULES.md): the M1-065 cases with the density reset switched on, and nothing else. LLM-built.

usage: python3 make_cases.py M1_065_CASES OUT_DIR   (M1_065_CASES: output of validation/runs/M1-065/make_cases.py, branch task/m1-065-disk-new-order)

Interval: the advection step of SPHinXsys, 0.25 h / U (fluid_time_step.cpp:117-121, fluid_time_step.h:132), over our time step, to the nearest
whole step; U = speed of the rim, the fastest speed expected."""
import json, math, pathlib, sys


def interval(h, u, dt):
    return round(0.25 * h / u / dt)


if __name__ == "__main__":
    src, out = map(pathlib.Path, sys.argv[1:3])
    out.mkdir(parents=True, exist_ok=True)
    for name in ("both_off_4mm", "both_off_2mm"):
        c = json.loads((src / f"{name}.json").read_text())
        s, w = c["scene"], c["scene"]["wcsph"]
        assert w["density_rate_from_new_velocity"] and "density_reset_interval_steps" not in w
        h = 1.5 * s["spacing_m"]
        dt = w["end_time_s"] / math.ceil(w["end_time_s"] / (0.25 * h / (1.1 * s["sound_speed_m_s"])))       # as SceneCase::derive
        disk = s["bodies"][0]
        u = disk["omega_rad_s"] * disk["shape"]["cylinder"]["radius_m"]
        w["density_reset_interval_steps"] = interval(h, u, dt)
        print(name, f"h {h} m, U {u:.3f} m/s, dt {dt:.4e} s, advection step {0.25 * h / u:.3e} s = {0.25 * h / u / dt:.2f} steps ->", w["density_reset_interval_steps"])
        (out / f"reset_{name[-3:]}.json").write_text(json.dumps(c, indent=1))
    # The jet of M1-055 with the M1-047 wall rule: jet_on of M1-052 (limiter already on) plus the new update order and the reset. U = jet speed.
    c = json.loads((pathlib.Path(__file__).resolve().parents[1] / "M1-052/cases/jet_on.json").read_text())
    s, w = c["dam_break"], c["dam_break"]["wcsph"]
    assert w["wall_density_prescribed_velocity"] and w["riemann_dissipation_limiter"] and "wall_density_ghost_within_spacings" not in w
    h, dt, u = 1.5 * s["spacing_m"], 3.408969851922872e-05, s["initial_velocity_m_s"][0]                           # dt: M1-055 summary.json
    w["density_rate_from_new_velocity"], w["density_reset_interval_steps"] = True, interval(h, u, dt)
    print("jet", f"advection step {0.25 * h / u:.3e} s = {0.25 * h / u / dt:.2f} steps ->", w["density_reset_interval_steps"])
    (out / "jet_reset.json").write_text(json.dumps(c, indent=1))
