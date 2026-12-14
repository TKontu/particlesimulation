#!/usr/bin/env python3
"""Tries split.py on made-up baths with a known answer: check_split.py STATE_000_2MM STATE_000_4MM. LLM-built."""
import pathlib, sys
import numpy as np
from split import F, Split

for f, dp, cy in ((sys.argv[1], 0.002, 0.1384), (sys.argv[2], 0.004, 0.1364)):
    x0 = F.state(pathlib.Path(f))[1][:, :3]
    s, rng = Split(x0, dp, [0.134, cy, 0.052]), np.random.default_rng(0)
    shake = lambda x: x + rng.uniform(-0.45, 0.45, x.shape) * dp                          # no lattice left
    keep = rng.random(len(x0)) > 0.04
    slope = x0[:, 1] < 0.050 + 0.04 * x0[:, 0]
    bubble = np.linalg.norm(x0 - [0.05, 0.03, 0.02], axis=1) > 0.0151
    for n, x in dict(start=x0, shaken=shake(x0), tilted_surface=shake(x0[slope]), four_percent_thinned=shake(x0[keep]), both=shake(x0[slope & keep]), bubble=shake(x0[bubble])).items():
        print(f"{1e3 * dp:.0f} mm {n:22s}", {k: round(100 * v, 2) for k, v in s(x).items()})
