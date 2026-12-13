#!/usr/bin/env python3
"""M1-052 summary by RULES.md (LLM-built). usage: analyse.py <out_dir> <M1-038 raw> <raw M1-041 base> <raw M1-047 walldens>
<out_dir> holds runs/ from run_jobs.sh. Writes summary.json and histories/. The raw directories are only read. Film and gear counts come from M1-038 offline.py."""
import csv, gzip, importlib.util, json, sys
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("offline", HERE.parent / "M1-038/offline.py")
K = importlib.util.module_from_spec(spec); spec.loader.exec_module(K)
DP, STAG = 0.005, 0.5 * 997.0 * 2.8 ** 2
(HERE / "histories").mkdir(exist_ok=True)
r3 = lambda v: round(float(v), 3)
q = lambda a: [r3(v) for v in np.percentile(a, [0, 10, 50, 90, 100])] if len(a) else None


def gz(src, name, pick=None):
    data = src.read_bytes() if pick is None else pick
    (HERE / "histories" / name).write_bytes(gzip.compress(data, 9, mtime=0))


def gauges(p):
    """Means over 0.15-0.30 s: centre gauge and the sum of the 80 line gauges clamped at 0, over stagnation."""
    with open(p) as f:
        head = f.readline().strip().split(",")
        a = np.array([[float(v) if v else np.nan for v in l.rstrip("\n").split(",")] for l in f])
    a = a[(a[:, 0] >= 0.15) & (a[:, 0] <= 0.30)]
    w = [i for i, n in enumerate(head) if n.startswith("p_w")]
    return np.nanmean(a[:, head.index("p_c_pa")]) / STAG, np.maximum(np.nan_to_num(a[:, w]), 0).sum(1).mean() / STAG


def jet_state(f):
    b = np.fromfile(f, "<f4")
    return b[2:].reshape(-1, 7).astype(float)


def jet(d, case, old_p, old_name):
    c = json.loads((HERE / f"cases/{case}.json").read_text())["dam_break"]
    (lx, ly), axis = c["tank_size_m"], c["column_origin_m"][1] + c["column_m"][1] / 2
    res = {"rc": int((d / "rc").read_text())}
    if (d / "r.json").exists():
        r = json.loads((d / "r.json").read_text())
        res |= {k: r[k] for k in ("fluid", "wall", "steps", "dt_s", "max_speed_m_s", "wall_time_s", "peak_device_bytes", "fluid_beyond_a_wall_most_any_step")}
    else: res["log"] = [l.strip()[:300] for l in open(d / "log") if l.startswith("error")]
    # how long it is a jet
    tail, speed = {}, {}
    for f in sorted(d.glob("state_t*.bin")):
        t, s = int(round(1e3 * float(f.stem[7:]))), jet_state(f)
        y = np.abs(s[:, 1] - axis)
        up = lx - s[:, 0]
        col, pr = y < 0.04, (y < 0.04) & (up > 0.1) & (up < 0.2)
        tail[t] = float(up[col].max())
        speed[t] = float(s[pr, 3].mean()) if pr.any() else 0.0
    ref = np.mean([v for t, v in speed.items() if 150 <= t <= 300])
    good = [t for t in tail if t >= 50 and tail[t] >= 0.2 and speed[t] >= 0.9 * ref]
    bad = [t for t in tail if t >= 50 and t not in good]
    end = (min(bad) - 10) if bad else max(tail)
    last = max(tail)
    res["jet"] = {"still_a_jet_until_ms": end, "last_saved_ms": last, "tail_to_plate_m_at_last": r3(tail[last]), "speed_100_200mm_from_plate_0.15_0.30": r3(ref), "speed_there_at_last": r3(speed[last]),
                  "lowest_speed_over_reference": r3(min(speed[t] for t in speed if 50 <= t <= end) / ref)}
    new, old = gauges(d / "p.csv"), gauges(old_p)
    res["same_jet"] = {"centre_gauge_over_stagnation_old_new": [r3(old[0]), r3(new[0])], "line_gauges_new_over_old": round(new[1] / old[1], 4),
                       "same": bool(abs(new[0] - old[0]) <= 0.05 and abs(new[1] / old[1] - 1) <= 0.03)}
    # counts every 1 ms, whole list from the ids
    rows = [l.split(",") for l in (d / "beyond.csv").read_text().splitlines()[1:]]
    a = np.array(rows, float).reshape(-1, 9)
    a = a[a[:, 0] <= end]
    t = np.arange(1, end + 1)
    n = np.bincount(a[:, 0].astype(int), minlength=end + 1)[1:]
    plate = np.bincount(a[a[:, 2] > lx, 0].astype(int), minlength=end + 1)[1:]
    with open(HERE.parent / "M1-047/walls.csv") as f: ow = [(round(1e3 * float(r["t_s"])), int(r["fluid_beyond_a_wall"])) for r in csv.DictReader(f) if r["case"] == old_name]
    om = lambda lo, hi: max(v for k, v in ow if lo < k <= hi)
    edges = list(range(0, end + 1, 80))
    most = int(n.max())
    stopped = "r.json" not in {p.name for p in d.iterdir()}
    word = "not kept" if most >= 48 else "cannot be told" if most > 4 or (stopped and end < 640) else "kept"
    m = [n[(t > lo) & (t <= lo + (end - 320) / 4)].mean() for lo in (320 + (end - 320) * np.arange(4) / 4)]
    ids = {}
    for k, i in a[:, :2].astype(int): ids.setdefault(i, []).append(k)
    last_in = set(a[a[:, 0] == end, 1].astype(int))
    res["count"] = {
        "word": word, "most_at_once": most, "at_end": int(n[-1]), "most_beyond_plate": int(plate.max()), "first_time_at_48_ms": int(t[n >= 48][0]) if most >= 48 else None,
        "most_by_80_ms": {f"{lo}-{lo + 80}": int(n[(t > lo) & (t <= lo + 80)].max()) for lo in edges if lo + 80 <= end},
        "first_320_ms_by_80_old_new": {f"{lo}-{lo + 80}": [om(lo, lo + 80), int(n[(t > lo) & (t <= lo + 80)].max())] for lo in (0, 80, 160, 240)},
        "mean_by_quarter_from_320_ms": [r3(v) for v in m], "levels_off": bool(m[3] <= m[2] + max(2.0, 0.1 * m[2])),
        "different_particles": len(ids), "back_inside_at_end": len(set(ids) - last_in), "ms_beyond_per_particle_p0_10_50_90_100": q([len(v) for v in ids.values()]),
        "depth_mm_p0_10_50_90_100": q(1e3 * (a[:, 2] - lx)), "distance_from_axis_mm_p0_10_50_90_100": q(1e3 * np.abs(a[:, 3] - axis)),
        "speed_m_s_p0_10_50_90_100": q(np.linalg.norm(a[:, 5:8], axis=1)),
    }
    gz(None, f"{case}_count.csv.gz", ("t_ms,beyond_any_wall,beyond_plate\n" + "".join(f"{i},{j},{k}\n" for i, j, k in zip(t, n, plate))).encode())
    # the last jet state: who is beyond, film or not (definition of M1-038, plate only), entry place
    s = jet_state(d / f"state_t{end / 1e3:.3f}.bin")
    s = s[s[:, 0] > lx - 4 * DP]
    s = np.concatenate([s + np.array([0, 0, dz, 0, 0, 0, 0]) for dz in (0, -10 * DP, 10 * DP)])   # periodic along z
    tree, film, nb = cKDTree(s[:, :3]), 0, []
    out = np.flatnonzero((s[:, 0] > lx) & (s[:, 2] >= 0) & (s[:, 2] < 10 * DP))
    for i in out:
        d3 = s[:, :3] - s[i, :3]
        film += not np.any((np.hypot(d3[:, 1], d3[:, 2]) < 1.5 * DP) & (-d3[:, 0] > DP) & (-d3[:, 0] < 3 * DP))
        nb.append(len(tree.query_ball_point(s[i, :3], 3 * DP)) - 1)
    dep = s[out, 0] - lx
    res["last_state"] = {"t_ms": end, "beyond_plate": len(out), "in_film": film, "deeper_than_half_spacing": int((dep > DP / 2).sum()), "liquid_neighbours_within_2h_p0_10_50_90_100": q(nb),
                         "depth_over_dp": q(dep / DP), "distance_from_axis_mm": q(1e3 * np.abs(s[out, 1] - axis)), "density_over_rest_minus_1": q(s[out, 6] / 997.0 - 1)}
    return res


def gear(d, hist, base=None):
    if not (d / "r.json").exists():
        return {"status": "stopped", "log": [l.strip()[:300] for l in open(d / "log") if l.startswith("error")]}
    g = json.loads((d / "r.json").read_text())["gear_sump"]
    e, chk = g["end_state"], g["end_state"]["geometry_check_at_end_angle"]
    if hist: gz(d / "p.csv", hist)
    fr = {n: K.frame(d / "frames" / f"{n}.csv", 0.001) for n in K.ORDER}
    for n in K.ORDER:
        with open(d / "frames" / f"{n}.csv") as f: p = np.array([l[2:].split(",")[:3] for l in f if l[0] == "f"], float)
        fr[n]["closest_liquid_to_a_housing_wall_over_dp"] = round(float(-np.concatenate([-p, p - K.SIZE], axis=1).max() / 0.001), 3)
    r = {"status": "completed", "end_check_pass": g["acceptance"]["pass"], "t_s": g["simulated_time_s"], "steps": g["steps"], "inside_housing": chk["inside_housing_solid"], "inside_gear": chk["inside_gear"],
         "gear_deeper_than_spacing": max(chk["inside_gear_deeper_than_spacing"], e["inside_gear_deeper_than_spacing_at_previous_step_angle"]), "lost": e["lost_particles_non_finite"],
         "captured": g["collector"]["captured_count"], "captured_g": round(g["collector"]["captured_mass_kg"] * 1e3, 4), "max_speed_m_s": r3(g["stability"]["max_speed_over_run_m_s"]),
         "density_excursion": [round(v, 5) for v in g["stability"]["final_density_excursion_over_rho0"]], "mean_torque_nm": g["torque_summary"]["mean_nm"],
         "options": {k: g["params"].get(k) for k in ("wall_pressure_non_negative", "wall_density_prescribed_velocity", "wall_pressure", "precision")},
         "frames": fr}
    if base:
        i, j = r["inside_housing"], base["inside_housing"]
        r["against"] = {"inside_housing": j, "captured": base["captured"], "captured_ratio": r3(r["captured"] / base["captured"]),
                        "word": "none inside" if i == 0 else "reduces" if i <= j / 2 else "worse" if i >= 2 * j else "no clear effect"}
    return r


def main(out, m38, old_off, old_on):
    runs, res = out / "runs", {"made_by": "LLM-built (R25/A29); not expert-reviewed"}
    res["jet"] = {c: jet(runs / f"jet_{c}_full", c, p / "p.csv", o) for c, p, o in (("jet_off", old_off, "base"), ("jet_on", old_on, "walldens")) if (runs / f"jet_{c}_full/rc").exists()}
    a, b = runs / "gear_gear_base_19_1.5329645", m38 / "half/base_fill19"
    ca, cb = (a / "p.csv").read_text().splitlines(), (b / "p.csv").read_text().splitlines()
    res["old_gear_runs_valid"] = {"frame_bytes_identical": (a / "frames/frame_2_end.csv").read_bytes() == (b / "frames/frame_1_mid.csv").read_bytes(), "curve_rows": len(ca) - 1,
                                  "curve_rows_identical_from_start": next((i for i in range(1, len(ca)) if ca[i] != cb[i]), len(ca)) - 1}
    g = res["gear"] = {}
    for n, p in (("12rev_base_19", "half/base_fill19"), ("12rev_wallnn_19", "half/wallnn_fill19"), ("24rev_wallnn_19", "full/wallnn_fill19"), ("24rev_wallnn_27", "full/wallnn_fill27")): g[n] = gear(m38 / p, None)
    for f in ("19", "27"):  # 24 revolutions without any option: the committed M1-009 runs
        m = json.loads((HERE / f"../M1-009/records/dp1_fill{f}_m1.json").read_text())["gear_sump"]
        g[f"24rev_base_{f}"] = {"source": "M1-009 record", "inside_housing": m["end_state"]["geometry_check_at_end_angle"]["inside_housing_solid"], "captured": m["collector"]["captured_count"], "end_check_pass": m["acceptance"]["pass"]}
    for end, rev in (("3.065929", "12rev"), ("6.131858", "24rev")):
        for f in ("19", "27"):
            for c, o in (("gear_on", "base"), ("gear_on+wallnn", "wallnn")):
                d = runs / f"gear_{c}_{f}_{end}"
                if (d / "rc").exists(): g[f"{rev}_{c[5:]}_{f}"] = gear(d, f"{c}_{f}_{rev}.csv.gz", g[f"{rev}_{o}_{f}"])
    words = {}
    for c in ("on", "on+wallnn"):
        h, l = g.get(f"12rev_{c}_19"), g.get(f"24rev_{c}_19")
        done = [x for x in (h, l) if x]
        words[c] = "cannot be told" if any(x["status"] == "stopped" for x in done) else "not kept" if any(not x["end_check_pass"] for x in done) else "kept" if h and l else "cannot be told"
        z = g.get(f"24rev_{c}_27")
        if words[c] == "kept" and z and not z.get("end_check_pass"): words[c] = "kept at 19 mm only"
    res["words"] = {"jet": {c: v["count"]["word"] for c, v in res["jet"].items()}, "gear": words}
    secs = {d.name: r for d in sorted(runs.iterdir()) if (d / "rc").exists() for r in [span(d)]}
    res["device_hours"] = {"runs_s": secs, "smoke_s": {d.name: span(d) for d in sorted((out / "smoke").iterdir()) if (d / "rc").exists()}}
    res["device_hours"]["total_h"] = round(sum(sum(v.values()) for k, v in res["device_hours"].items() if k != "total_h") / 3600, 2)
    (HERE / "summary.json").write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps({"words": res["words"], "old": res["old_gear_runs_valid"], "hours": res["device_hours"]["total_h"]}, indent=1))
    for c, v in res["jet"].items(): print(c, json.dumps({k: v[k] for k in v if k != "log"}, indent=1))
    for n, r in g.items(): print(n, {k: v for k, v in r.items() if k not in ("frames", "options")}, [(x["t_s"], x["inside_housing"], x["in_film"], x["deeper_than_half_spacing"], x["inside_gear"], x["closest_liquid_to_a_housing_wall_over_dp"]) for x in r.get("frames", {}).values()])


def span(d):
    from datetime import datetime
    t = [datetime.fromisoformat(l.split()[1]) for l in (d / "log").read_text().splitlines() if l.startswith(("start ", "end "))]
    return int((t[-1] - t[0]).total_seconds())


if __name__ == "__main__": main(*map(Path, sys.argv[1:5]))
