#!/usr/bin/env python3
"""M1-042: checks chosen AFTER the nominal run was read -> posthoc.json (LLM-built). They change no verdict of summary.json.
Why: the 5 mm box holds no particle in part of the early frames, so its reading is close to the measured median and its share, a ratio to that small excess, is very large.
(a) the share of every definition on its own, over the runs; (b) everything for 30-88 ms, when no part of the corner is empty."""
import json
import numpy as np
import evaluate as E

S, C = json.loads((E.HERE / "summary.json").read_text()), E.K.constants()
res = {}
for w, (a, b) in {"10-88": (10, 88), "30-88": (30, 88)}.items():
    rs, n5, dens, void = [], [], [], []
    for c, r in S["runs"].items():
        hist, push = E.history(c), E.table("push.csv", c)
        arr = float(hist[0][np.argmax(hist[1] > 5)])
        t, ser = E.series(push, C)
        if 1e3 * (t[-1] - arr) < b: continue
        rs.append(E.one(t, ser, hist, arr, a, b))
        k = [q for q in push if a <= 1e3 * (q["t_s"] - arr) <= b]
        n5.append(float(np.mean([q["n"] == 0 for q in k if q["height_m"] == 0.005])))
        dens.append(float(np.mean([q["density"] for q in k if q["height_m"] == 0.01]))); void.append(max(q["empty"] for q in k if q["height_m"] == 0.01))
    M = E.median(a, b)
    names = list(rs[0]["definitions"])
    res[w] = {"measured_median_mb": M, "runs": len(rs), "frames_without_particles_in_5mm_box": n5, "density_10mm_box": dens, "largest_empty_part_10mm_box": void,
              "lowest_share_of_any_run_and_definition": min(r["definitions"][n]["share"] for r in rs for n in names),
              "share_all_definitions": E.combine(rs), "share_without_5mm_box": E.combine([r | {"definitions": {n: q for n, q in r["definitions"].items() if n != "box_5mm"}} for r in rs]),
              "over_measured_median": {n: {k: [float(f([r["definitions"][n][k] / M for r in rs])) for f in (np.mean, np.min, np.max)] for k in ("reading", "push")} for n in names},
              "share_range_by_definition": {n: [float(f([r["definitions"][n]["share"] for r in rs])) for f in (np.min, np.max)] for n in names}}
(E.HERE / "posthoc.json").write_text(json.dumps({"made_by": "LLM-built (R25/A22); chosen after the nominal run was read; changes no verdict"} | E.R27.rounded(res), indent=1) + "\n")
print((E.HERE / "posthoc.json").read_text())
