#!/usr/bin/env python3
"""M1-038 checks chosen after the results were seen. usage: posthoc.py <runs dir> <M1-009 runs dir> <out.json>"""
import json, sys
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree

runs, old, res = Path(sys.argv[1]), Path(sys.argv[2]), {}


def liquid_mm(p):
    with open(p) as f:
        return np.array([l[2:].split(",") for l in f if l[0] == "f"], float) * 1e3


for n in ("base", "floor0_nb384"):  # which liquid is inside the z walls, and how bunched the liquid is
    a = liquid_mm(runs / f"half/{n}_fill19/frames/frame_2_end.csv")
    q = a[(a[:, 2] < 0) | (a[:, 2] > 20)]
    c = cKDTree(a[:, :3]).query_ball_point(a[:, :3], 3, return_length=True) - 1
    res[n] = {"inside_z_walls": len(q), "x_mm_p0_10_50_90_100": np.percentile(q[:, 0], [0, 10, 50, 90, 100]).round(1).tolist(),
              "median_speed_mm_s": round(float(np.median(q[:, 3])), 2), "liquid_neighbours_p50_99_100": np.percentile(c, [50, 99, 100]).tolist()}
for f in (19, 27):  # 0.75 mm: the wall particles at z = 20 mm start at 26 spacings = 19.5 mm
    a = liquid_mm(old / f"frames_dp075_fill{f}_m1/frame_2_end.csv")
    res[f"dp075_fill{f}"] = {"past_z_0": int((a[:, 2] < 0).sum()), "past_z_19.5": int((a[:, 2] > 19.5).sum()), "past_z_20": int((a[:, 2] > 20).sum())}
Path(sys.argv[3]).write_text(json.dumps(res, indent=1) + "\n")
