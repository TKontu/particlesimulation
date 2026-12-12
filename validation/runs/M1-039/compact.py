#!/usr/bin/env python3
"""M1-039: raw run output -> tracked compact files (LLM-built). Usage: compact.py <out_dir> <M1-030 raw free_dp25_c50 dir>

histories/<case>.csv.gz: as in M1-030 (rows at least 0.06 ms apart, no averaging) plus force_clamped_N_m = the same gauge sum with negative
readings set to zero. incoming.csv: as in M1-030. profile.csv: per run and frame, fluid within 10 mm of the jet axis: particles, mean pressure and
mean squared speed per particle spacing from the wall (bins 0-7) and at 40-60 mm (bin far); and within 25 mm of the axis, near (0-4 spacings) and
far (40-60 mm): share of the area filled (n dp^2 / area) and the spread of the nearest-neighbour distance over its mean (x-y, one particle
layer of the slab). runs.json: record numbers without paths or device data. ref_dp25 is the M1-030 run free_dp25_c50, not a new run.
baseline.json: base and ref_dp25 against the histories committed by M1-030."""
import csv, gzip, io, json, sys
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
M30 = HERE.parent / "M1-030"
LX, AXIS, NEAR, FAR, FMT = 1.61, 2.4, 0.25, 0.35, "{:.6g}"


def num(s): return float(s) if s else float("nan")


def history(p_csv):
    """-> (text in the M1-030 format, the same text with the clamped force as last column)"""
    with open(p_csv) as f:
        r = csv.reader(f); head = next(r)
        gauge = [i for i, n in enumerate(head) if n.startswith("p_w")]
        main = [i for i, n in enumerate(head) if i > 1 and i not in gauge]
        names = ["t_s"] + [head[i] for i in main] + ["force_N_m"]
        a, b, last = [",".join(names)], [",".join(names + ["force_clamped_N_m"])], -1.0
        for row in r:
            if len(row) != len(head) or float(row[0]) - last < 0.06e-3: continue
            last = float(row[0])
            g = np.array([num(row[i]) for i in gauge])
            line = ",".join([f"{last:.6f}"] + [f"{float(row[i]):.5g}" if row[i] else "" for i in main] + [f"{np.nansum(g) * 0.01:.5g}"])
            a.append(line); b.append(line + f",{np.nansum(np.maximum(g, 0.0)) * 0.01:.5g}")
    return "\n".join(a) + "\n", "\n".join(b) + "\n"


def nn_spread(xy):
    if len(xy) < 3: return float("nan")
    d = np.hypot(*(xy[:, None] - xy[None]).transpose(2, 0, 1))
    np.fill_diagonal(d, np.inf)
    m = d.min(1)
    return m.std() / m.mean()


def profile(a, dp):
    """a: frame rows x, y, speed, p. -> [(bin, n, p, u2)], [fill_near, fill_far, spread_near, spread_far]"""
    d, y = LX - a[:, 0], np.abs(a[:, 1] - AXIS)
    far = (d >= 0.04) & (d < 0.06)
    bins = [(str(k), (y < 0.01) & (d >= k * dp) & (d < (k + 1) * dp)) for k in range(8)] + [("far", (y < 0.01) & far)]
    rows = [(n, int(s.sum()), a[s, 3].mean() if s.any() else np.nan, (a[s, 2] ** 2).mean() if s.any() else np.nan) for n, s in bins]
    w = y < 0.025
    n, f = w & (d >= 0) & (d < 4 * dp), w & far
    return rows, [n.sum() * dp / (4 * 0.05), f.sum() * dp ** 2 / (0.02 * 0.05), nn_spread(a[n, :2]), nn_spread(a[f, :2])]


def read_frame(f): return np.loadtxt(f, delimiter=",", skiprows=2, ndmin=2)


if __name__ == "__main__":
    out, ref = Path(sys.argv[1]), Path(sys.argv[2])
    (HERE / "histories").mkdir(exist_ok=True)
    todo = [(p.stem, out / p.stem, json.loads(p.read_text())["dam_break"]) for p in sorted((HERE / "cases").glob("*.json")) if (out / p.stem / "rc").exists()]
    todo.append(("ref_dp25", ref, json.loads((M30 / "cases/free_dp25_c50.json").read_text())["dam_break"]))
    inc, prof, order, runs, same = [], [], [], {}, {}
    for c, o, case in todo:
        dp = case["spacing_m"]
        old, new = history(o / "p.csv")
        known = {"base": "free_dp5_c50", "ref_dp25": "free_dp25_c50"}.get(c)
        if known: same[c] = {"committed_history": known, "identical": gzip.open(M30 / "histories" / f"{known}.csv.gz", "rt").read() == old}
        (HERE / "histories" / f"{c}.csv.gz").write_bytes(gzip.compress(new.encode(), 9, mtime=0))
        for fr in sorted((o / "frames").glob("frame_t*.csv")):
            a, t = read_frame(fr), fr.stem[7:]
            s = a[(LX - a[:, 0] > NEAR) & (LX - a[:, 0] < FAR)]
            v = [len(s) * dp ** 2 / (FAR - NEAR), np.median(s[:, 2]), np.mean(s[:, 2] ** 2), s[:, 3].mean(), s[:, 1].min(), s[:, 1].max()] if len(s) else [0.0] + [np.nan] * 5
            inc.append([c, t] + [FMT.format(x) for x in v] + [f"{a[:, 0].min():.5f}", f"{a[:, 1].max():.4f}"])
            rows, q = profile(a, dp)
            prof += [[c, t, n, str(k), FMT.format(p), FMT.format(u)] for n, k, p, u in rows]
            order.append([c, t] + [f"{x:.4f}" for x in q])
        rec = {"rc": int((o / "rc").read_text()), "last_time_s": float(old.rstrip().rsplit("\n", 1)[1].split(",")[0]), "guard_fraction": case["wcsph"]["speed_guard_fraction"]}
        if (o / "r.json").exists():
            j = json.loads((o / "r.json").read_text()); b = j["dam_break"]
            rec |= {"code_revision": j["code_revision"], "case_fnv1a64": j["case_fnv1a64"], "fluid": b["fluid_particles"], "wall": b["wall_particles"],
                    "steps": b["steps"], "dt_s": b["derived"]["dt_s"], "max_speed_m_s": b["stability"]["max_speed_over_run_m_s"],
                    "wall_time_s": round(b["wall_time_s"]), "peak_device_bytes": b["device_memory"]["peak_used_bytes"]}
        runs[c] = rec
    def put(name, head, rows): (HERE / name).write_text(head + "\n" + "".join(",".join(r) + "\n" for r in rows))
    put("incoming.csv", "case,t_s,thickness_m,speed_median_m_s,speed2_mean_m2_s2,p_mean_pa,y_min_m,y_max_m,tail_x_m,y_top_m", inc)
    put("profile.csv", "case,t_s,bin,n,p_mean_pa,speed2_mean_m2_s2", prof)
    put("order.csv", "case,t_s,fill_near,fill_far,nn_spread_near,nn_spread_far", order)
    (HERE / "runs.json").write_text(json.dumps(runs, indent=1) + "\n")
    (HERE / "baseline.json").write_text(json.dumps(same, indent=1) + "\n")
    print(json.dumps(same))
