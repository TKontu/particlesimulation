#!/usr/bin/env python3
"""M1-029 step 1: still-water copies of lobovsky_h300_limiter_delta_shift_pairnn_tc0 -> cases/*.json. LLM-built (R25/A12).

Changed against the base case: column width = tank width, c0 (50 or 80 m/s), hydrostatic_init (hyd: true, flat: false),
end time, frame times, the 4.2 mm area probe on every gauge and three gauges more. Everything else is the base case.
Usage: make_cases.py                   the four full cases (END: RULES.md)
       make_cases.py --smoke <dir>     0.01 s smoke case, written outside the tree
"""
import json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[3] / "cases/dam_break/lobovsky_h300_limiter_delta_shift_pairnn_tc0.json"
END = {(50, "hyd"): 1.0, (80, "hyd"): 1.0, (50, "flat"): 2.0, (80, "flat"): 1.25}
EXTRA = {"w120": 0.12, "w160": 0.16, "w200": 0.20}


def case(c0, hyd, end):
    c = json.loads(BASE.read_text())
    d = c["dam_break"]
    d["column_m"][0] = d["tank_size_m"][0]
    d["sound_speed_m_s"] = float(c0)
    d["probes"] += [{"name": n, "x_m": 1.61, "y_m": y} for n, y in EXTRA.items()]
    for p in d["probes"]:
        p["sensor_diameter_m"] = 0.0042
    d["wcsph"]["hydrostatic_init"] = hyd
    d["wcsph"]["end_time_s"] = end
    d["frame_times_s"] = [0.0, round(end / 2, 6), end]
    return json.dumps(c, indent=2) + "\n"


if __name__ == "__main__":
    if sys.argv[1:2] == ["--smoke"]:
        (Path(sys.argv[2]) / "smoke_c50_hyd.json").write_text(case(50, True, 0.01))
    else:
        (HERE / "cases").mkdir(exist_ok=True)
        for c0 in (50, 80):
            for k, hyd in (("hyd", True), ("flat", False)):
                (HERE / "cases" / f"c{c0}_{k}.json").write_text(case(c0, hyd, END[c0, k]))
