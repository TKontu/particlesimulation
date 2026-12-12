#!/usr/bin/env python3
"""M1-030: raw run output -> tracked compact files (LLM-built). Usage: compact.py <out_dir>

histories/<case>.csv.gz: t, the named probes (line and area) [Pa] and force_N_m = sum of the w* gauges x 10 mm, rows at least
0.06 ms apart, no averaging. incoming.csv: per run and frame, the fluid 250-350 mm ahead of the wall (flux thickness
n dp^2 / 100 mm, median speed, mean squared speed, mean
pressure, lowest and highest y) and the tail x. runs.json: run record numbers without paths or device data.
"""
import csv, gzip, io, json, sys
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
LX, NEAR, FAR = 1.61, 0.25, 0.35


def num(s): return float(s) if s else float("nan")


if __name__ == "__main__":
    out = Path(sys.argv[1])
    (HERE / "histories").mkdir(exist_ok=True)
    inc, runs = [], {}
    for c in sorted(p.stem for p in (HERE / "cases").glob("*.json")):
        o = out / c
        dp = 0.0025 if "dp25" in c else 0.005
        with open(o / "p.csv") as f:
            r = csv.reader(f); head = next(r)
            gauge = [i for i, n in enumerate(head) if n.startswith("p_w")]
            main = [i for i, n in enumerate(head) if i > 1 and i not in gauge]
            buf, last = io.StringIO(), -1.0
            buf.write(",".join(["t_s"] + [head[i] for i in main] + ["force_N_m"]) + "\n")
            for row in r:
                t = float(row[0])
                if len(row) != len(head) or t - last < 0.06e-3: continue
                last = t
                force = np.nansum([num(row[i]) for i in gauge]) * 0.01
                buf.write(",".join([f"{t:.6f}"] + [f"{float(row[i]):.5g}" if row[i] else "" for i in main] + [f"{force:.5g}"]) + "\n")
        with open(HERE / "histories" / f"{c}.csv.gz", "wb") as f:
            f.write(gzip.compress(buf.getvalue().encode(), 9, mtime=0))
        for fr in sorted((o / "frames").glob("frame_t*.csv")):
            a = np.loadtxt(fr, delimiter=",", skiprows=2)
            d = LX - a[:, 0]
            s = a[(d > NEAR) & (d < FAR)]
            v = [len(s) * dp ** 2 / (FAR - NEAR), np.median(s[:, 2]), np.mean(s[:, 2] ** 2), s[:, 3].mean(), s[:, 1].min(), s[:, 1].max()] if len(s) else [0.0] + [float("nan")] * 5
            inc.append([c, fr.stem[7:]] + [f"{x:.6g}" for x in v] + [f"{a[:, 0].min():.5f}", f"{a[:, 1].max():.4f}"])
        rec = {"rc": int((o / "rc").read_text())}
        if (o / "r.json").exists():
            j = json.loads((o / "r.json").read_text()); b = j["dam_break"]
            rec |= {"code_revision": j["code_revision"], "case_fnv1a64": j["case_fnv1a64"], "fluid": b["fluid_particles"], "wall": b["wall_particles"],
                    "steps": b["steps"], "dt_s": b["derived"]["dt_s"], "max_speed_m_s": b["stability"]["max_speed_over_run_m_s"],
                    "wall_time_s": round(b["wall_time_s"]), "peak_device_bytes": b["device_memory"]["peak_used_bytes"]}
        runs[c] = rec
    with open(HERE / "incoming.csv", "w") as f:
        f.write("case,t_s,thickness_m,speed_median_m_s,speed2_mean_m2_s2,p_mean_pa,y_min_m,y_max_m,tail_x_m,y_top_m\n" + "".join(",".join(r) + "\n" for r in inc))
    (HERE / "runs.json").write_text(json.dumps(runs, indent=1) + "\n")
