#!/usr/bin/env python3
"""M1-026: quantiles of the impulse ecdf in Lobovsky et al. (2014) Fig. 24, from the PDF's vector paths -> reference.json.

LLM-built (R25/A9). Rules: DEFINITIONS.md. Needs pymupdf and the PDF from validation/data/dam_break/fetch.sh (not committed).
Usage: read_fig24.py <lobovsky2014_arxiv1308.0115.pdf>
"""
import hashlib, json, math, sys
from pathlib import Path
import numpy as np
import pymupdf

HERE = Path(__file__).resolve().parent
TEXT = {"impulse": 5.15, "triangular": 4.04}  # medians in section 5.1.3, mb s
FACTOR = 997.0 * math.sqrt(9.81) * 0.3 ** (1 / 3) / 100  # axis label taken literally, in mb s

pdf = Path(sys.argv[1])
draw = pymupdf.open(pdf)[27].get_drawings()
black = [d for d in draw if d["type"] == "s" and d["color"] == (0, 0, 0) and len(d["items"]) == 1 and d["dashes"] != "[] 0"]
lines = [d["items"][0][1:3] for d in black]
gx = sorted({round(a.x, 4) for a, b in lines if abs(a.x - b.x) < 1e-6 and abs(a.y - b.y) > 100})
gy = sorted({round(a.y, 4) for a, b in lines if abs(a.y - b.y) < 1e-6 and abs(a.x - b.x) > 200}, reverse=True)
assert len(gx) == 11 and len(gy) == 5, (gx, gy)  # dashed grid lines at the labelled ticks
vx, vy = np.arange(11) * 0.04, np.array([0.025, 0.25, 0.5, 0.75, 0.975])
ax, ay = np.polyfit(gx, vx, 1), np.polyfit(gy, vy, 1)
res_x = float(np.abs(np.polyval(ax, gx) - vx).max()) * FACTOR
res_y = float(np.abs(np.polyval(ay, gy) - vy).max())

out = {"basis": "LLM-built (R25/A9, M1-026) reading of Lobovsky et al. 2014 (arXiv:1308.0115) Fig. 24, 100 tests; medians_text from section 5.1.3",
       "pdf_sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(), "factor_mb_s": round(FACTOR, 4), "text_median_mb_s": TEXT,
       "tick_fit_max_residual": {"x_mb_s": round(res_x, 4), "ecdf": round(res_y, 5)}}
for name, color in (("impulse", (0, 0, 1)), ("triangular", (1, 0, 0))):
    path = max((d for d in draw if d["type"] == "s" and d["color"] == color), key=lambda d: len(d["items"]))
    pts = [path["items"][0][1]] + [i[2] for i in path["items"]]
    x, y = np.polyval(ax, [p.x for p in pts]) * FACTOR, np.polyval(ay, [p.y for p in pts])
    # k-th ordered test = where the curve passes ecdf (k - 0.5) / 100
    v = [float(x[np.argmax(y > (k - 0.5) / 100)]) for k in range(1, 101)]
    steps = np.diff(y)
    med = (v[49] + v[50]) / 2
    out[name] = {"p2_5": round(v[2], 3), "median": round(med, 3), "p97_5": round(v[97], 3), "min": round(v[0], 3), "max": round(v[99], 3),
                 "median_misfit_to_text": round(med - TEXT[name], 4), "median_misfit_percent": round(100 * (med / TEXT[name] - 1), 2),
                 "vertical_steps": int((steps > 0.005).sum()), "ecdf_range": [round(float(y[0]), 4), round(float(y[-1]), 4)],
                 "neighbours_of_p2_5": [round(v[1], 3), round(v[3], 3)], "neighbours_of_p97_5": [round(v[96], 3), round(v[98], 3)]}
pt = FACTOR * ax[0]
out["coordinate_error_mb_s"] = {"half_line_width": round(0.5 * 0.895 * pt, 4), "note": "upper bound; the reading uses path vertices, not the drawn line"}
out["reading_error_mb_s"] = round(max(0.5 * 0.895 * pt, *(abs(out[n]["median_misfit_to_text"]) for n in TEXT)), 3)
(HERE / "reference.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps(out, indent=1))
