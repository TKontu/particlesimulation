#!/usr/bin/env python3
"""M1-042 cases (LLM-built): three M1-021 cases with only frame_times_s added: 0.440 ... 0.534 s, 1 ms apart."""
import json
from pathlib import Path
HERE = Path(__file__).resolve().parent
for n in ("nom", "p1e-6", "m2e-5"):
    c = json.loads((HERE.parent / f"M1-021/cases/dp5_c50_{n}.json").read_text())
    c["dam_break"]["frame_times_s"] = [round(0.440 + 0.001 * k, 3) for k in range(95)]
    (HERE / f"cases/{n}.json").write_text(json.dumps(c, indent=1) + "\n")
smoke = json.loads((HERE / "cases/nom.json").read_text())   # water column standing at the left wall, ends long before the impact
smoke["dam_break"]["frame_times_s"] = [0.005, 0.01, 0.02, 0.03]
(HERE / "cases/smoke.json").write_text(json.dumps(smoke, indent=1) + "\n")
