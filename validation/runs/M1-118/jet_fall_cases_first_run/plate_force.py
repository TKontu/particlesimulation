#!/usr/bin/env python3
"""Force on the plate of jet_032, read two ways: from the pressure at the wall and from the momentum the liquid loses. LLM-built (R26, planner).

    python3 validation/runs/M1-118/jet_fall_cases_first_run/plate_force.py RUN_FOLDER      RUN_FOLDER/jet_fall of the first run; host only, prints JSON
"""
import csv
import json
import pathlib
import sys

import numpy as np


def main(folder, name="jet_032"):
    case = json.loads((folder / f"cases/{name}.json").read_text())["dam_break"]
    rho, dp, speed, height = case["density_kg_m3"], case["spacing_m"], case["initial_velocity_m_s"][0], case["column_m"][1]
    depth = dp * case["slab_layers"]
    flux = rho * speed**2 * height                                     # per metre of depth [N/m]
    t, momentum = [], []
    for p in sorted((folder / name / "record_states").glob("state_*.bin")):
        b = p.read_bytes()
        t.append(np.frombuffer(b[8:16], "<f8")[0])
        momentum.append(rho * dp**3 * np.frombuffer(b[16:], "<f4").reshape(-1, 7)[:, 3].astype(float).sum() / depth)
    t, momentum = np.array(t), np.array(momentum)
    assert abs(momentum[0] / (rho * speed * height * case["column_m"][0]) - 1) < 1e-6, "the first state is not the jet as filled"
    rows = list(csv.DictReader(open(folder / name / "record_probes.csv")))
    bins = [c for c in rows[0] if c.startswith("p_w")]                 # one probe every 10 mm along the plate
    probe_t = np.array([float(r["t_s"]) for r in rows])
    p = np.array([[float(r[c]) if r[c] else 0.0 for c in bins] for r in rows])
    out = []
    for lo, hi in ((0.05, 0.10), (0.10, 0.15), (0.15, 0.20), (0.20, 0.25), (0.25, 0.30), (0.15, 0.30)):
        k, q = (t >= lo - 1e-6) & (t <= hi + 1e-6), (probe_t >= lo) & (probe_t < hi)
        out.append({"window_s": [lo, hi], "from_lost_momentum": round(float(-np.polyfit(t[k], momentum[k], 1)[0] / flux), 4),
                    "from_pressure_all": round(float(p[q].sum(1).mean() * 0.01 / flux), 4), "from_pressure_positive_only": round(float(np.clip(p[q], 0, None).sum(1).mean() * 0.01 / flux), 4),
                    "negative_readings": round(float((p[q] < 0).mean()), 3)})
    return {"unit": "force over momentum flux of the jet; exact 1", "windows": out}


if __name__ == "__main__":
    print(json.dumps(main(pathlib.Path(sys.argv[1])), indent=1))
