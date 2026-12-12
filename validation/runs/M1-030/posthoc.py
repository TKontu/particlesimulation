#!/usr/bin/env python3
"""M1-030: diagnostics chosen AFTER the results were seen (LLM-built). Not part of RULES.md; they change no word there.
Usage: posthoc.py <out_dir>  (needs the raw output) -> posthoc.json

force_clamped: the gauge force with negative readings set to zero, since the scheme applies no negative wall pressure.
axis: free jet, frames in the window, |y| < 10 mm: distance from the wall in spacings, pressure, squared speed and their sum (total head),
all over the stagnation pressure, beside the ideal pressure. Frames hold the first z layer only.
"""
import csv, json, sys
from pathlib import Path
import numpy as np
import ideal
from analyse import B, BLOCKS, HERE, LX, RHO, T0, T1, block_means

AXIS = 2.4

if __name__ == "__main__":
    out, S, res = Path(sys.argv[1]), json.loads((HERE / "summary.json").read_text())["runs"], {}
    for c, r in S.items():
        dp, u, free = 0.0025 if "dp25" in c else 0.005, r["incoming"]["speed_m_s"], c.startswith("free")
        with open(out / c / "p.csv") as f:
            rd = csv.reader(f); head = next(rd)
            gi = [i for i, n in enumerate(head) if n.startswith("p_w")]
            t, F = [], []
            for row in rd:
                if float(row[0]) < T0 - 0.001 or len(row) != len(head): continue
                t.append(float(row[0])); F.append(sum(max(float(row[i]), 0.0) for i in gi if row[i]) * 0.01)
        bm = block_means(np.array(t), np.array(F)) / r["force"]["reference_N_m"]
        e = {"force_clamped_over_reference": [round(float(x), 4) for x in bm], "mean": round(float(bm.mean()), 4)}
        fr = np.vstack([np.loadtxt(out / c / "frames" / f"frame_t{k / 100:.3f}.csv", delimiter=",", skiprows=2) for k in range(15, 30)])
        if free:
            d, y, ps, e["axis"] = LX - fr[:, 0], fr[:, 1] - AXIS, 0.5 * RHO * u * u, []
            near = np.abs(y) < 0.01
            for k in [*range(8), *range(8, int(round(0.16 / dp)), 4)]:
                w = 1 if k < 8 else 4
                s = near & (d >= k * dp) & (d < (k + w) * dp)
                if not s.any(): continue
                p, q = fr[s, 3].mean() / ps, (fr[s, 2] ** 2).mean() / u ** 2
                e["axis"].append({"distance_mm": round((k + w / 2) * dp * 1e3, 2), "p": round(float(p), 3), "u2": round(float(q), 3), "head": round(float(p + q), 3),
                                  "ideal_p": round(float(ideal.pressure([(k + w / 2) * dp], [0.0], 2 * B)[0]), 3)})
        res[c] = e
    (HERE / "posthoc.json").write_text(json.dumps({"made_by": "LLM-built (R25/A13), chosen after the results", "runs": res}, indent=1) + "\n")
    for c, e in res.items():
        print(c, e["force_clamped_over_reference"])
        for a in e.get("axis", []): print("  ", a)
