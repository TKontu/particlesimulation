#!/usr/bin/env python3
"""M1-021: case copies of lobovsky_h300_limiter_delta_shift_pairnn_tc0 with the 4.2 mm area probe on s1, no frames.

Only end_time_s (which sets dt = end_time_s / steps), spacing_m, slab_layers and sound_speed_m_s vary. The nominal end
time is (N - 0.5) dt_acoustic, the first one >= 0.56 s, so that every relative perturbation below 0.5 / N keeps the same
step count N and changes dt by exactly that relative amount. The slab is 50 mm deep at every spacing.
Usage: make_cases.py  -> cases/<group>_<eps>.json
"""
import json, math
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[2] / "cases/dam_break/lobovsky_h300_limiter_delta_shift_pairnn_tc0.json"
GROUPS = {"dp5_c50": (0.005, 10, 50.0), "dp333_c50": (0.01 / 3, 15, 50.0), "dp25_c50": (0.0025, 20, 50.0), "dp5_c80": (0.005, 10, 80.0)}
EPS = {"nom": 0.0, "p1e-6": 1e-6, "m1e-6": -1e-6, "p1e-5": 1e-5, "m1e-5": -1e-5, "p2e-5": 2e-5, "m2e-5": -2e-5}
# The step count N doubles at 2.5 mm, so the largest perturbation that keeps N is 0.5 / N = 1.5e-5 there.
EPS_FINE = {"nom": 0.0, "p1e-6": 1e-6, "m1e-6": -1e-6, "p1e-5": 1e-5, "m1e-5": -1e-5, "p1.4e-5": 1.4e-5, "m1.4e-5": -1.4e-5}

if __name__ == "__main__":
    (HERE / "cases").mkdir(exist_ok=True)
    for g, (dp, layers, c0) in GROUPS.items():
        for e, eps in (EPS if g == "dp5_c50" else EPS_FINE).items():
            case = json.loads(BASE.read_text())
            d = case["dam_break"]
            w = d["wcsph"]
            dt_ac = w["cfl"] * w["h_ratio"] * dp / (1.1 * c0)
            n = math.ceil(0.56 / dt_ac + 0.5)
            w["end_time_s"] = (n - 0.5) * dt_ac * (1.0 + eps)
            assert math.ceil(w["end_time_s"] / dt_ac) == n
            d.update(spacing_m=dp, slab_layers=layers, sound_speed_m_s=c0, frame_times_s=[])
            d["probes"][0]["sensor_diameter_m"] = 0.0042
            out, text = HERE / "cases" / f"{g}_{e}.json", json.dumps(case, indent=2) + "\n"
            if not out.exists() or out.read_text() != text:
                out.write_text(text)
        print(g, n, dt_ac)
