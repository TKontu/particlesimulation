#!/usr/bin/env python3
"""M1-030: block-of-water jet cases from lobovsky_h300_limiter_delta_shift_pairnn_tc0 (LLM-built).

Scheme block unchanged except gravity (1e-6 m/s2, the loader refuses zero) and the end time. At c0 = 50 the side jets of the
first impact pass the 0.1 c0 guard 7 ms into the run (smoke runs), so there the guard is 0.2 c0 and cfl is scaled by
1.2 / 1.1: the guard fraction enters only the stop and the time step, and this keeps the time step, so no step changes. The block starts GAP ahead of
the wall x = 1.61 m with speed U. floor: on the floor, thickness B. free: thickness 2 B, centred in a tank twice as high.
Probes: s1-s4 of the dam-break cases (floor); the same offsets from the jet axis (free: c, u*, d*). Force gauges w* every
10 mm along the wall. Usage: make_cases.py -> cases/<flow>_<group>.json
"""
import copy, json
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[2] / "cases/dam_break/lobovsky_h300_limiter_delta_shift_pairnn_tc0.json"
GROUPS = {"dp5_c50": (0.005, 10, 50.0), "dp5_c80": (0.005, 10, 80.0), "dp25_c50": (0.0025, 20, 50.0)}
LX, B, L, GAP, U = 1.61, 0.05, 1.2, 0.02, 2.8
HEIGHT = 2.4                 # above the floor (floor), above and below the axis (free)
T_END = 0.32
FRAMES = [round(0.01 * k, 3) for k in range(33)]
N_FORCE, D_FORCE = 40, 0.01


def make(flow, dp, layers, c0):
    case = copy.deepcopy(json.loads(BASE.read_text()))
    d = case["dam_break"]
    free = flow == "free"
    axis = HEIGHT if free else 0.0
    pr = [(n, axis + y) for n, y in (("s1", 0.003), ("s2", 0.015), ("s3", 0.03), ("s4", 0.08))]
    if free:
        pr = [("c", axis), ("u3", axis + 0.003)] + [(f"{s}{int(y * 1000)}", axis + g * y) for y in (0.015, 0.03, 0.08) for s, g in (("u", 1), ("d", -1))]
    probes = [{"name": n, "x_m": LX, "y_m": round(y, 6)} for n, y in pr]
    probes[0]["sensor_diameter_m"] = 0.0042
    for k in range(-N_FORCE if free else 0, N_FORCE):
        probes.append({"name": f"w{k}", "x_m": LX, "y_m": round(axis + (k + 0.5) * D_FORCE, 6)})
    d.update(tank_size_m=[LX, 2 * HEIGHT if free else HEIGHT], column_m=[L, 2 * B if free else B],
             column_origin_m=[round(LX - GAP - L, 6), round(axis - B, 6) if free else 0.0], initial_velocity_m_s=[U, 0.0],
             spacing_m=dp, slab_layers=layers, sound_speed_m_s=c0, probes=probes, frame_times_s=FRAMES)
    d["wcsph"].update(gravity_m_s2=1e-6, end_time_s=T_END)
    if c0 == 50.0:
        d["wcsph"].update(speed_guard_fraction=0.2, cfl=d["wcsph"]["cfl"] * 1.2 / 1.1)
    return case


if __name__ == "__main__":
    (HERE / "cases").mkdir(exist_ok=True)
    for g, (dp, layers, c0) in GROUPS.items():
        for flow in ("floor", "free"):
            (HERE / "cases" / f"{flow}_{g}.json").write_text(json.dumps(make(flow, dp, layers, c0), indent=1) + "\n")
