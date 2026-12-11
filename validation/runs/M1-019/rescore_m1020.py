#!/usr/bin/env python3
"""M1-019 time treatments applied to the M1-020 DualSPHysics sensor-1 gauges (LLM-built, R24 planner).

The 4.2 mm area probe cannot be applied: M1-020 stored point gauges at sensor height only, no particle states.
Usage: rescore_m1020.py  -> rescore_m1020.json (this folder)
"""
import csv, gzip, json
from rescore import HERE, S1_BAND_MB, score, series

src = HERE.parent / "M1-020" / "probes_raw.csv.gz"
rows = list(csv.DictReader(gzip.open(src, "rt")))
res = {c[len("p_s1_off"):-len("_pa")]: score(*series(rows, c)) for c in rows[0] if c.startswith("p_s1_off")}
(HERE / "rescore_m1020.json").write_text(json.dumps({
    "basis": "LLM-built; M1-019 time treatments on validation/runs/M1-020/probes_raw.csv.gz; key = gauge offset from the wall "
             "particle line; null = no reading; peaks in mb", "band_mb": S1_BAND_MB, "offsets": res}, indent=1) + "\n")
for m in ("raw", "20kHz", "1ms"):
    v = [r[m]["peak_mb"] for r in res.values() if r]
    print(m, f"{min(v):.1f}-{max(v):.1f} mb over {len(v)} offsets, in band: {sum(r[m]['in_band'] for r in res.values() if r)}")
