#!/usr/bin/env python3
"""Time per step of the M1-035 base runs, preflight and hours of the seven Step 3/4 cases (R26/A51, LLM-built, not expert-reviewed).

usage: python3 step34_analyse.py R26_FOLDER        (needs numpy, scipy; no GPU)
Reads step34_evidence.json (committed snapshot), a fixed list of frames of the base runs, and cases/ and preflight/ of M1-035-step34.
Writes step34_summary.json beside itself. A second run gives the same bytes."""
import hashlib, json, math, pathlib, sys

import numpy as np
from scipy.spatial import cKDTree

HERE = pathlib.Path(__file__).resolve().parent
CASES = ["level_2mm", "noreturn_2mm", "housing_2mm", "width60_2mm", "width84_2mm", "length60_2mm", "length90_2mm"]
BOUNDS = {"program of the 2 mm runs (601d43c)": (1 << 30) // 56, "main": (4 << 30) // 56}      # MAX_MAP_NODES, wall_map.rs
SPACING = {"base_3mm": 3.0, "base_2mm": 2.0, "base_1.5mm": 1.5}
A, B = "M1-035-out", "M1-035-1.5mm-out"
FRAMES = {                                                     # (time [s], file)
    "base_3mm": [(0.075 * q, f"{A}/look_base_3mm/frame_{q}.csv") for q in range(5)] + [(0.75 * q, f"{A}/step2_base_3mm/frame_{q}.csv") for q in (1, 2, 3, 4)]
    + [(1.25 * q, f"{A}/ext5/frames_base_3mm/frame_{q}.csv") for q in (3, 4)],
    "base_2mm": [(0.075 * q, f"{A}/look_base_2mm/frame_{q}.csv") for q in range(5)] + [(0.75 * q, f"{A}/step2_base_2mm/frame_{q}.csv") for q in (1, 2, 3, 4)],
    "base_1.5mm": [(0.075 * q, f"{B}/look_base_1.5mm/frame_{q}.csv") for q in range(5)] + [(0.75 * q, f"{B}/step2_base_1.5mm/frame_{q}.csv") for q in (1, 2, 3)]}
WARP, LINE, WARPS = 32, 16, 400                                # threads that run together, doubles per 128-byte cache line, warps sampled


def spread(x, dp):
    """Cache lines of one position array that a warp of 32 neighbouring slots touches through its neighbour lists, per particle; pairs per particle."""
    n = len(x)
    tree = cKDTree(x)
    starts = np.linspace(0, n // WARP - 1, min(WARPS, n // WARP)).astype(int) * WARP
    lines = pairs = 0
    for s in starts:
        near = np.concatenate(tree.query_ball_point(x[s:s + WARP], 3.0 * dp))          # support 2h = 3 spacings
        pairs += len(near) - WARP
        lines += len(np.unique(near.astype(np.int64) // LINE))
    return lines / (len(starts) * WARP), pairs / (len(starts) * WARP)


def by_cell(x, dp):
    """The same particles in the order of the search cells, as a reorder would put them."""
    c = np.floor(x / (3.0 * dp)).astype(np.int64)
    return x[np.lexsort((c[:, 0], c[:, 1], c[:, 2]))]


def memory_order(root):
    out = {}
    for run, frames in FRAMES.items():
        dp, rows = SPACING[run] * 1e-3, []
        for t, f in frames:
            raw = (root / f).read_bytes()
            x = np.loadtxt(raw.decode().splitlines(), delimiter=",", skiprows=2, usecols=(1, 2, 3))
            a, pairs = spread(x, dp)
            b, _ = spread(by_cell(x, dp), dp)
            rows.append(dict(time_s=round(t, 4), particles=len(x), lines_per_particle=round(a, 3), lines_per_particle_if_in_cell_order=round(b, 3),
                             liquid_neighbours_per_particle=round(pairs, 2), file=f, sha256=hashlib.sha256(raw).hexdigest()))
        out[run] = rows
    return out


def rates(ev):
    """Time per step of every interval, also per million particles (initial count)."""
    recs = ev["records"].values()
    out = []
    for l in ev["legs"]:
        r = next(x for x in recs if x["run"] == l["run"])
        for p, q in zip(l["points"], l["points"][1:]):
            n, dt = q["step"] - p["step"], r["dt_s"]
            if n < 1000:
                continue                                       # frame and state of nearly the same step
            s = (q["elapsed_s"] - p["elapsed_s"]) / n
            out.append(dict(run=l["run"], gpu=l["gpu"], from_s=round(p["step"] * dt, 4), to_s=round(q["step"] * dt, 4), steps=n, steps_per_s=round(1 / s, 3),
                            us_per_step_per_1000_particles=round(s * 1e9 / r["particles"], 1)))
    return out


def against_order(rate, order):
    """Straight line: time per step per particle against the cache lines, mean of both ends of the interval."""
    x, y, run = [], [], []
    for r in rate:
        at = [(o["time_s"], o["lines_per_particle"]) for o in order[r["run"]]]
        if r["to_s"] <= at[-1][0] + 0.01:
            t, v = zip(*at)
            x.append(float(np.interp([r["from_s"], r["to_s"]], t, v).mean()))
            y.append(r["us_per_step_per_1000_particles"])
            run.append(r["run"])
    x, y, run = np.array(x), np.array(y), np.array(run)

    def line(pick):
        k, c = np.polyfit(x[pick], y[pick], 1)
        res = y[pick] - (k * x[pick] + c)
        return dict(intervals=int(pick.sum()), slope=round(float(k), 2), intercept=round(float(c), 1), r_squared=round(1 - float((res ** 2).sum() / ((y[pick] - y[pick].mean()) ** 2).sum()), 3),
                    largest_residual_percent=round(float(np.max(np.abs(res) / y[pick]) * 100), 1))
    return dict(all=line(run != ""), **{n: line(run == n) for n in SPACING}, note="a correlation; time and mixing grow together in every run, so it does not establish a cause")


def card_changes(rate):
    """Time per step on both sides of each change of card (us per 1000 particles)."""
    return [dict(run=p["run"], at_s=q["from_s"], cards=[p["gpu"], q["gpu"]], before=p["us_per_step_per_1000_particles"], after=q["us_per_step_per_1000_particles"])
            for p, q in zip(rate, rate[1:]) if p["run"] == q["run"] and p["gpu"] != q["gpu"]]


def map_nodes(case):
    """Nodes of each wall map, with the arithmetic of wall_map.rs map_size and scene.rs wall_shapes: half a spacing apart, padded by the kernel support."""
    s = case["scene"]
    dp = s["spacing_m"]
    step = dp / 2
    pad = math.ceil(2 * (s["wcsph"].get("h_ratio", 1.5) * dp) / step) + 1
    up = lambda v: math.ceil(v / step - 1e-9)
    space = [math.floor(v / dp * (1 + 1e-9)) * dp for v in s["housing"]["size_m"]]          # whole spacings
    out = [[up(v) + 2 * pad + 1 for v in space]]
    for b in s["bodies"]:
        if c := b["shape"].get("cylinder"):
            r, z = up(c["radius_m"]), up(c["length_m"] / 2)
            out.append([2 * (r + pad) + 1] * 2 + [2 * (z + pad) + 1])
        else:
            c, size = (b["shape"]["box"][k] for k in ("centre_m", "size_m"))
            out.append([up(min(c[d] + size[d] / 2, space[d]) - max(c[d] - size[d] / 2, 0.0)) + 2 * pad + 1 for d in range(3)])      # cut at the housing
    return out


def preflight(root, ev):
    looks = [ev["records"][k] for k in ("3mm to 0.3 s", "2mm to 0.3 s", "1.5mm to 0.3 s")]
    n, rest = [r["particles"] for r in looks], [r["peak_device_memory_mib"] - r["wall_map_bytes"] / 2 ** 20 for r in looks]
    k, c = np.polyfit(n, rest, 1)
    model = dict(form="peak MiB = wall maps + c + k x particles", k_bytes=round(float(k) * 2 ** 20, 1), c_mib=round(float(c), 1), from_records="peak_device_memory_mib of the three 0.30 s records",
                 largest_error_mib=round(float(max(abs(k * a + c - b) for a, b in zip(n, rest))), 1))
    for name, rec in (("base_3mm", looks[0]), ("base_2mm", looks[1])):                # the formula against what the solver wrote
        case = json.loads((root / f"{A}/cases/{name}.json").read_text())
        assert map_nodes(case) == rec["wall_map_nodes"], (name, map_nodes(case), rec["wall_map_nodes"])
    out = {}
    for name in CASES:
        raw = (root / f"M1-035-step34/cases/{name}.json").read_bytes()
        rec = json.loads((root / f"M1-035-step34/preflight/init_{name}.json").read_text())
        s, nodes = rec["scene"], map_nodes(json.loads(raw))
        biggest, total = max(math.prod(d) for d in nodes), sum(math.prod(d) for d in nodes) * 56
        ok = {b: biggest <= v for b, v in BOUNDS.items()}
        out[name] = dict(case_sha256=hashlib.sha256(raw).hexdigest(), program_revision=rec["code_revision"], init_only_pass=rec["pass"], rest_check_ok=s["rest_check"]["ok"], fluid_particles=s["fluid_particles"],
                         liquid_inside_bodies=s["fluid_inside_bodies"], liquid_outside_housing=s["rest_check"]["housing"]["liquid_outside"], fill_height_m=rec["case"]["fill_height_m"],
                         wall_map_nodes=nodes, largest_map_nodes=biggest, within_map_bound=ok, wall_map_mib=round(total / 2 ** 20), device_memory_mib_estimate=round(total / 2 ** 20 + float(c) + float(k) * s["fluid_particles"]),
                         refused=None if rec["pass"] and s["rest_check"]["ok"] and all(ok.values()) else "see the fields")
    return model, out


def cost(ev, rate, pre):
    two = [r for r in rate if r["run"] == "base_2mm"]
    r3 = [r for r in rate if r["run"] == "base_3mm"]
    n, recs = 344068, ev["records"]
    us = lambda rs: sum(r["us_per_step_per_1000_particles"] * r["steps"] for r in rs) / sum(r["steps"] for r in rs)
    hours = lambda v, steps, m: v * 1e-9 * m * steps / 3600
    first = two[0]["us_per_step_per_1000_particles"]
    # 0 to 3 s: measured. 3 to 5 s: forecast.
    to3 = sum(r["steps"] * r["us_per_step_per_1000_particles"] for r in two if r["to_s"] <= 3.001) * 1e-9 * n / 3600
    last, prev = [next(r for r in two if abs(r["to_s"] - t) < 1e-3)["us_per_step_per_1000_particles"] for t in (3.0, 2.25)]
    now = two[-1]["us_per_step_per_1000_particles"]
    like3 = us([r for r in r3 if r["from_s"] >= 2.999]) / next(r for r in r3 if abs(r["to_s"] - 3) < 1e-3)["us_per_step_per_1000_particles"]
    steps5 = 293334
    ext = {"low": now, "middle": last * like3, "high": last + (last - prev) / 0.75 * 1.625}     # held at the newest rate; grows like the 3 mm run; goes on growing as from 1.5-2.25 to 2.25-3 s
    e = {k: hours(v, steps5, n) for k, v in ext.items()}
    out = dict(basis=dict(steps_to_3s=440000, steps_to_5s=733334, newest_measured_us=now, growth_of_3mm_run_after_3s=round(like3, 3), us_per_step_per_1000_particles_3_to_5s={k: round(v, 1) for k, v in ext.items()}),
               base_2mm_hours=dict(to_0_3s=round(recs["2mm to 0.3 s"]["steps_done"] / 44000 * us(two[:4]) * 1e-9 * n * 44000 / 3600, 2), to_3s=round(to3, 1), from_3_to_5s={k: round(v, 1) for k, v in e.items()}), cases={})
    spread_ = {"low": 0.9, "middle": 1.0, "high": 1.1}          # assumed: another case of the same spacing may mix faster or slower; none was run
    total = {k: {"to_3s": 0.0, "to_5s": 0.0} for k in spread_}
    for name, p in pre.items():
        f = p["fluid_particles"] / n
        row = {k: {"to_3s": to3 * f * w, "to_5s": (to3 + e[k]) * f * w} for k, w in spread_.items()}
        for k in row:
            for t in row[k]:
                total[k][t] += row[k][t]
        out["cases"][name] = dict(particles=p["fluid_particles"], to_0_3s=round(out["base_2mm_hours"]["to_0_3s"] * f, 2), **{t: {k: round(row[k][t], 1) for k in row} for t in ("to_3s", "to_5s")})
    out["total_hours"] = {t: {k: round(total[k][t]) for k in total} for t in ("to_3s", "to_5s")}
    out["days_on_two_cards"] = {t: {k: round(total[k][t] / 48, 1) for k in total} for t in ("to_3s", "to_5s")}
    m = sum(p["fluid_particles"] for p in pre.values())
    out["if_the_first_rate_held"] = dict(total_hours_to_3s=round(hours(first, 440000, m)), total_hours_to_5s=round(hours(first, 733334, m)), note="a scenario, not a forecast: every step as fast as in 0-0.075 s of base_2mm")
    return out


def main(root):
    ev = json.loads((HERE / "step34_evidence.json").read_text())
    rate, order = rates(ev), memory_order(root)
    model, pre = preflight(root, ev)
    out = dict(note="LLM-built (R26/A51), not expert-reviewed; one run per spacing", evidence_taken_utc=ev["taken_utc"], time_per_step=rate, cards=ev["cards"], change_of_card=card_changes(rate), memory_order=order,
               time_against_memory_order=against_order(rate, order),
               pairs={k: dict(first_build=r["neighbour_pool"]["initial_build_demand"], largest_of_all_steps=r["neighbour_pool"]["max_demand_all_builds"]) for k, r in ev["records"].items()},
               guard_uses_per_step={k: round(r["guard_uses_per_step"], 2) for k, r in ev["records"].items()},
               saving_hours={k: round(r["saved_states"]["written"] * r["saved_states"]["seconds_per_save_mean"] / 3600, 4) for k, r in ev["records"].items()},
               device_memory_model=model, preflight=pre, cost=cost(ev, rate, pre))
    (HERE / "step34_summary.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main(pathlib.Path(sys.argv[1]))
