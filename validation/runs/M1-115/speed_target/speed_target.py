#!/usr/bin/env python3
"""Arithmetic behind decision 0033: what a run costs today, what an FZG study may cost, and which gains lead there.
LLM-built (R26/A70), not expert-reviewed. Nothing is measured here; every gain is a calculation on measured stage times.

usage: python3 validation/runs/M1-115/speed_target/speed_target.py [R26_FOLDER]        (numpy; no GPU, about 5 s)
Writes summary.json beside itself. With R26_FOLDER it also counts the calm oil of base_2mm at 3.0 s from a saved frame (read only,
SHA-256 checked); without it that block is copied from the summary.json that is there. Limits: NOTES.md."""
import csv, hashlib, importlib.util, json, math, pathlib, subprocess, sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[3]
RUNS = REPO / "validation/runs"
spec = importlib.util.spec_from_file_location("fzg_estimate", REPO / "validation/data/fzg_cpt/estimate.py")
fzg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fzg)

# Measured by the first whole check of the cell order. The file is not on main yet, so its figures stand here and are compared with it where git has it.
ORDER = {"commit": "ddfac82ea858b2c49bbffbe43db9bd913a76c835", "path": "validation/runs/M1-115/cell_order_first_result/summary.json",
         "rate_before": 1221790.453557924, "rate_sorted": 3543425.65029732, "rate_sorted_2000_steps": 3526976.42730904,
         # seconds on the card in 400 steps of mixed_2mm, runs B1 and B2 (sorted) and the sum of A1 and A2 (as saved)
         "sorted_s": {"shift": (20.0544, 19.4766), "fluid_rates": (4.8706, 4.994), "second_density_rate": (4.0937, 4.0799), "neighbour_list": (3.8703, 3.982),
                      "map_rates": (1.7776, 1.771), "map_sums": (1.3476, 1.3919), "map_guard": (1.2654, 1.2606), "shift_projection": (1.0783, 1.0707)},
         "sorted_sum_s": (39.11, 38.78), "before_sum_s": (110.98, 110.78)}
FRAME = ("M1-035-out/step2_base_2mm/frame_4.csv", "30d7ac1271dcec2d2616facea2c07cafddd042c043eb716670176964ce34f336")
PARTICLES, STEPS_PER_S = 344068, 44000 / 0.3                          # base_2mm: slots, steps per simulated second
READS_SKIPPED = 0.868                                                # step_bounds/NOTES.md: share of the wall-map reads that do nothing
MAP = ("map_rates", "map_sums", "map_guard", "shift_projection")
TARGETS = {"today": 1.0, "looser": 5.0, "proposed": 10.0, "stricter": 20.0}


def mean(x):
    return sum(x) / len(x)


def compare_with_git():
    r = subprocess.run(["git", "-C", str(REPO), "show", f"{ORDER['commit']}:{ORDER['path']}"], capture_output=True)
    if r.returncode:
        return "not compared: the commit is not in this clone"
    d = json.loads(r.stdout)
    m, st = d["check"]["speed"]["mixed_2mm"]["psps"], d["stages"]["mixed_2mm"]
    ok = m["A"] == ORDER["rate_before"] and m["B"] == ORDER["rate_sorted"] and d["check"]["long"]["1000"]["psps"] == ORDER["rate_sorted_2000_steps"]
    ok &= all((st["stages"][k]["seconds"]["B1"], st["stages"][k]["seconds"]["B2"]) == v for k, v in ORDER["sorted_s"].items())
    g = st["gpu_stage_sum_s"]
    ok &= (g["B1"], g["B2"]) == ORDER["sorted_sum_s"] and (g["A1"], g["A2"]) == ORDER["before_sum_s"]
    if not ok:
        sys.exit("the figures of the cell-order check differ from the recorded ones")
    return "equal"


def hours_per_s(rate):
    return PARTICLES * STEPS_PER_S / rate / 3600


# ---- the study ------------------------------------------------------------------------------------------------------------------------------
def work(tip, dp):
    """Particle-steps of one simulated second, from the M1-111 cost model."""
    gears = fzg.FACE_W * sum(fzg.circle_segment_area(r, max(0.0, r - fzg.Z_OIL_REL)) for r in (fzg.R_W1, fzg.R_W2))
    n = (fzg.LX * fzg.LZ * fzg.H_OIL - gears) / dp ** 3
    c0, dt, limit = fzg.solver_dt(dp, tip, fzg.NU_FVA3)
    return n * math.ceil(1 / dt), limit, dt, fzg.VISCOUS_CFL * (fzg.H_RATIO * dp) ** 2 / fzg.NU_FVA3


def study(penalty):
    ops = {r["id"]: float(r["vtip1_m_s"]) for r in csv.DictReader(open(REPO / "validation/data/fzg_cpt/operating_points.csv"))}
    hours, limits = {}, {}
    for op in ("OP-03", "OP-10", "OP-11", "OP-12"):
        t = 1.0 if op == "OP-03" else 0.5
        for dp in (2.0, 1.5, 1.0):
            w, limit, dt, viscous = work(ops[op], dp * 1e-3)
            hours[f"{op} {dp}"] = w * t / ORDER["rate_before"] / 3600 * (penalty if dp == 1.0 else 1.0)
            limits[f"{op} {dp}"] = {"limit": limit, "step_us": round(dt * 1e6, 2), "viscous_limit_over_step": round(viscous / dt)}
    churn = {dp: sum(hours[f"{op} {dp}"] for op in ("OP-10", "OP-11", "OP-12")) for dp in (2.0, 1.5, 1.0)}
    first = sum(hours[f"OP-03 {dp}"] for dp in churn)
    total = {"one churning point, finest (OP-11, 1.0 mm, 0.5 s)": hours["OP-11 1.0"],
             "three churning points x three spacings, once, and OP-03": sum(churn.values()) + first,
             "the same, churning points three times": 3 * sum(churn.values()) + first,
             "the same without 1.0 mm": 3 * (churn[2.0] + churn[1.5]) + hours["OP-03 2.0"] + hours["OP-03 1.5"]}
    table = {k: {n: round(v / g, 1) for n, g in TARGETS.items()} | {"sorted": round(v * ORDER["rate_before"] / ORDER["rate_sorted"], 1)} for k, v in total.items()}
    whole = total["the same, churning points three times"]
    return {"hours": table, "gain_needed_for_the_study_in_60_h": round(whole / 60, 2), "step_limits": limits,
            "share_of_the_study_at_1_0_mm": round((3 * churn[1.0] + hours["OP-03 1.0"]) / whole, 3)}


# ---- the gains ------------------------------------------------------------------------------------------------------------------------------
def ladder():
    """Stage times of sorted mixed oil [s per 400 steps], changed one gain after the other. 'gain' counts from the solver before cell order."""
    s0 = {k: mean(v) for k, v in ORDER["sorted_s"].items()}
    s0["rest"] = mean(ORDER["sorted_sum_s"]) - sum(s0.values())
    total0, order = sum(s0.values()), ORDER["rate_sorted"] / ORDER["rate_before"]
    slow = ("shift", "map_sums", "shift_projection")                  # once per slow step; the list is built every step as today

    def after(single, reach, every, courant=0.25, free_list=False):
        s = dict(s0)
        if single:
            s["shift"] = s["second_density_rate"]                     # same pairs, single precision, about as many numbers read
        if reach:
            s |= {k: s[k] * (1 - READS_SKIPPED) for k in MAP}
        s |= {k: s[k] / every for k in slow}
        if free_list:
            s["neighbour_list"] /= every
        return order * total0 / sum(s.values()) * courant / 0.25

    def needed(goal, **k):
        return round(0.25 * goal / after(**k), 3)

    base = dict(single=False, reach=False, every=1)
    out = {"stage_s_per_400_steps": {k: round(v, 3) for k, v in s0.items()}, "shift_share": round(s0["shift"] / total0, 3),
           "map_share": round(sum(s0[k] for k in MAP) / total0, 3), "order_measured": round(order, 3),
           "bounds_alone_on_sorted_oil": {
               "shift for nothing": round(total0 / (total0 - s0["shift"]), 2),
               "shift in single precision": round(total0 / (total0 - s0["shift"] + s0["second_density_rate"]), 2),
               "reach test": round(after(**base | dict(reach=True)) / order, 2), "half-precision map": round(total0 / (total0 - 0.5 * sum(s0[k] for k in MAP)), 2),
               "list for nothing": round(total0 / (total0 - s0["neighbour_list"]), 2), "second density rate for nothing": round(total0 / (total0 - s0["second_density_rate"]), 2),
               "shift every 4 steps, double": round(after(**base | dict(every=4)) / order, 2)},
           "steps": {}}
    for name, k in {"cell order": base, "+ shift in single precision": base | dict(single=True), "+ shift every 4 steps": dict(single=True, reach=False, every=4),
                    "+ reach test at its bound": dict(single=True, reach=True, every=4)}.items():
        g = after(**k)
        out["steps"][name] = {"gain": round(g, 2), "hours_per_simulated_second": round(hours_per_s(ORDER["rate_before"]) / g, 2),
                              "courant_needed_for_10": needed(10, **k), "courant_needed_for_20": needed(20, **k)}
    g = after(**base | dict(reach=True))
    out["foundation steps only: cell order and reach test at its bound"] = {"gain": round(g, 2), "hours_per_simulated_second": round(hours_per_s(ORDER["rate_before"]) / g, 2)}
    g = after(single=True, reach=True, every=1)
    out["ordinary steps only: the same and the shift in single precision"] = {"gain": round(g, 2), "hours_per_simulated_second": round(hours_per_s(ORDER["rate_before"]) / g, 2)}
    one = dict(single=True, reach=False, every=1)
    out["shift every 4 steps after single precision"] = round(after(**one | dict(every=4)) / after(**one), 2)
    out["without the slow clock, with the reach test"] = {"gain": round(after(single=True, reach=True, every=1), 2), "courant_needed_for_10": needed(10, single=True, reach=True, every=1)}
    out["double shift every 4 steps"] = {"gain": round(after(**base | dict(every=4)), 2), "courant_needed_for_10": needed(10, **base | dict(every=4))}
    out["courant_0.5"] = round(after(single=True, reach=False, every=4, courant=0.5), 1)
    out["all at their bounds, Courant 0.6, list also every 4"] = round(after(True, True, 4, 0.6, True), 1)
    return out


def single_precision_evidence():
    """M1-007, RTX A2000, rates stage, ms per step in double and single precision."""
    pairs = {"19 mm": (7.77, 1.93), "27 mm": (9.50, 2.32), "hydrostatic": (4.60, 0.94), "Couette": (14.75, 4.10)}
    f = {k: round(a / b, 1) for k, (a, b) in pairs.items()}
    s = mean(ORDER["sorted_s"]["shift"])
    prof = json.loads((RUNS / "M1-115/stage_marks/profile.json").read_text())["runs"]
    ms = lambda r, k: round(prof[r]["stages"][k]["ms_per_step"], 1)
    return {"rates_double_over_single": f, "shift_then_s_per_400_steps": [round(s / max(f.values()), 2), round(s / min(f.values()), 2)],
            "taken_s_per_400_steps": round(mean(ORDER["sorted_s"]["second_density_rate"]), 2),
            "ms_per_step_fresh_and_mixed_unsorted": {k: [ms("base_2mm_start", k), ms("base_2mm_late", k)] for k in ("shift", "fluid_rates", "second_density_rate")}}


# ---- fewer particles ------------------------------------------------------------------------------------------------------------------------
def cylinder(p, c, r, half):
    q, z = np.hypot(p[:, 0] - c[0], p[:, 1] - c[1]) - r, abs(p[:, 2] - c[2]) - half
    return np.minimum(np.maximum(q, z), 0) + np.hypot(np.maximum(q, 0), np.maximum(z, 0))


def calm(far, band, margin_mm=10, bands=(4, 6)):
    """Share of the oil that could have twice the spacing: more than margin_mm from what turns and more than 'band' mm from walls and surface."""
    out = {}
    for b in bands:
        share = float(((far > margin_mm) & (band > b)).mean())
        out[f"{b} mm kept fine at walls and surface"] = {"calm_share": round(share, 2), "particles_left": round(1 - share * 7 / 8, 2), "gain_at_most": round(1 / (1 - share * 7 / 8), 1)}
    return out


def calm_fzg():
    dp = 1.0
    grid = [np.arange(dp / 2, e, dp) for e in (260, 53.3, 56)]
    p = np.stack(np.meshgrid(*grid, indexing="ij"), -1).reshape(-1, 3)
    far = np.minimum(cylinder(p, (130 - 45.75, 85.5, 28), 59.2, 7), cylinder(p, (130 + 45.75, 85.5, 28), 41.25, 7))
    p, far = p[far > 0], far[far > 0]
    return calm(far, np.minimum(np.minimum(p, np.array([260, 1e9, 56]) - p).min(1), 53.3 - p[:, 1]))


def calm_base(folder):
    raw = (pathlib.Path(folder) / FRAME[0]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != FRAME[1]:
        sys.exit("the frame of base_2mm is another file")
    v = np.array([line.split(",") for line in raw.decode().split("\n")[2:] if line], dtype=float)
    x = v[:, 1:4] * 1e3
    size = np.array([394.0, 266.0, 104.0])
    tank = np.linalg.norm(np.maximum(abs(x - np.array([304.0, 133.0, 52.0])) - np.array([40.0, 133.0, 32.0]), 0), axis=1)
    col = (x[:, 0] // 4).astype(int) * 1000 + (x[:, 2] // 4).astype(int)         # columns of 4 mm: the bath ends at the first gap above 4 mm
    o = np.lexsort((x[:, 1], col))
    top, cuts = np.empty(len(x)), np.flatnonzero(np.diff(col[o])) + 1
    for a, e in zip(np.r_[0, cuts], np.r_[cuts, len(x)]):
        y = x[o[a:e], 1]
        gap = np.flatnonzero(np.diff(y) > 4.0)
        top[o[a:e]] = y[gap[0] if len(gap) else -1]
    band = np.minimum(np.minimum(np.minimum(x, size - x).min(1), tank), top - x[:, 1])
    return calm(cylinder(x, (134.0, 138.4, 52.0), 80.5, 12.5), band)


# ---- the rest -------------------------------------------------------------------------------------------------------------------------------
def film():
    """Centrifugal over gravity at the outer radius: v^2 / (g R)."""
    g = 9.81
    out = {"film_roll": 0.1 ** 2 / (g * 0.080), "disk of base_2mm": (104.71975511965977 * 0.0805) ** 2 / (g * 0.0805)}
    for op, tip in (("OP-03", 2.333), ("OP-11", 17.715)):
        ratio = 16 / 24
        out[f"{op} pinion"] = tip ** 2 / (g * fzg.R_A1)
        out[f"{op} wheel"] = (tip / fzg.R_A1 * ratio) ** 2 * fzg.R_A2 / g
    return {k: float(f"{v:.2g}") for k, v in out.items()}


def published():
    """Particle-steps per second worked out from what the sources print; see NOTES.md."""
    wb = {"dam break": (4.30, 7.59, 79.40), "cylinder entry": (15.16, 17.53, 270.31), "ditching": (11.85, 15.45, 179.00)}   # million real, million all, s per 1000 steps
    return {"RTX 3090, single precision, million per s (real / with wall particles)": {k: [round(a / t * 1000, 1), round(b / t * 1000, 1)] for k, (a, b, t) in wb.items()},
            "DualSPHysics workshop, card not named, million per s": {"basic": round(1 / 2.19e-3), "advanced": round(1 / 6.47e-3)},
            "GTX 480 (2011), one million particles, million per s": 10.1,
            "single-precision speed, RTX 3090 over A2000": round(35.58 / 7.987, 2),
            "ours, sorted, million per s": round(ORDER["rate_sorted"] / 1e6, 2),
            "RTX 3090 figure, real particles, per A2000 of single-precision speed, over ours": round(4.30e6 / 79.40 * 1000 / (35.58 / 7.987) / ORDER["rate_sorted"], 1),
            "implicit against explicit on one processor": {"step_ratio": round(0.0015 / 0.00002), "cost_per_step_ratio": round(306.114 / 75.704, 1), "gain": 18.52,
                                                             "our step bound 11 over that cost": round(11 / (306.114 / 75.704), 1)}}


def minutes():
    """Card time of the two candidates, from the estimates in cases.json (today's speed and step)."""
    case = json.loads((REPO / "validation/metrics/small_set/cases.json").read_text())["cases"]
    t = lambda *names: sum(case[c]["estimate_s"] for c in names) / 60
    quick = t("rest_4mm", "ring_2mm", "splash_4mm", "mixed_2mm")
    return {"rarer shift, one variant: quick part, speed comparison (27), both films, still water in five orders": round(quick + 27 + t("film_thin", "film_roll") + 5 * t("tank_h40")),
            "longer step, control and three Courant numbers: quick part, film_thin, still water": round(4 * (quick + t("film_thin", "tank_h40")))}


def main():
    kept = json.loads((HERE / "summary.json").read_text()) if (HERE / "summary.json").exists() else {}
    penalty = json.loads((RUNS / "M1-115/step_bounds/summary.json").read_text())["rates"]["size_penalty_1_5mm_against_2mm_fresh"]
    today = hours_per_s(ORDER["rate_before"])
    window = 2000 / STEPS_PER_S
    out = {"note": "LLM-built (R26/A70), not expert-reviewed. Calculated; only the inputs named in speed_target.py were measured",
           "cell_order_figures_against_git": compare_with_git(),
           "measure": {"window_s": round(window, 6), "hours_per_simulated_second": {
               "today": round(today, 2), "sorted": round(hours_per_s(ORDER["rate_sorted"]), 2), "at 2.8 million particle-steps per s": round(hours_per_s(2.8e6), 2),
               **{k: round(today / g, 2) for k, g in TARGETS.items() if k != "today"}},
               "minutes_per_run": {k: round(today / g * window * 60, 1) for k, g in (TARGETS | {"sorted": ORDER["rate_sorted"] / ORDER["rate_before"]}).items()},
               "million_particle_steps_per_s_that_equal_the_target_at_todays_step": round(ORDER["rate_before"] * 10 / 1e6, 1)},
           "study": study(penalty), "gains": ladder(), "single_precision": single_precision_evidence(),
           "flow_speed_step_over_todays": {"at Courant 0.25": round(0.25 / (0.25 / 11)), "acoustic steps of Courant 0.6 in it": round(0.25 * 11 / 0.6, 1)},
           "fine_as_coarse_1mm_by_2mm": round(work(17.715, 1e-3)[0] / work(17.715, 2e-3)[0], 1),
           "two_spacings": {"FZG at rest, 1.0 mm": calm_fzg(), "base_2mm at 3.0 s": calm_base(sys.argv[1]) if len(sys.argv) > 1 else kept["two_spacings"]["base_2mm at 3.0 s"]},
           "centrifugal_over_gravity": film(), "published": published(),
           "experiment_minutes": minutes()}
    (HERE / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
