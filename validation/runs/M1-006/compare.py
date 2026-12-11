"""M1-006: the collector fill pair at three spacings (1 mm M1-004, 0.75 mm M1-005, 0.5 mm M1-006 records).

Usage: python3 -I validation/runs/M1-006/compare.py   (from the repository root)
Writes validation/runs/M1-006/comparison.json and validation/runs/M1-006/curves_three_spacings.png.
LLM-built analysis; no expert review. Decision 0002: a simulation baseline, not a margin.
"""
import csv
import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

RUNS = {
    "1mm": {"spacing_m": 0.001,
            "19": "validation/runs/M1-004/fill_pair/run_record_fill19.json",
            "27": "validation/runs/M1-004/fill_pair/run_record_fill27.json"},
    "0.75mm": {"spacing_m": 0.00075,
               "19": "validation/runs/M1-005/dp075/run_record_fill19.json",
               "27": "validation/runs/M1-005/dp075/run_record_fill27.json"},
    "0.5mm": {"spacing_m": 0.0005,
              "19": "validation/runs/M1-006/dp05/run_record_fill19.json",
              "27": "validation/runs/M1-006/dp05/run_record_fill27.json"},
}
OUT = "validation/runs/M1-006/"


def summary(path):
    r = json.load(open(path))
    g = r["gear_sump"]
    c = g["collector"]
    mb = c["mass_balance"]
    return {
        "record": path, "code_revision": r["code_revision"], "case_fnv1a64": r["case_fnv1a64"],
        "device": r["device"]["name"], "elapsed_wall_time_s": r["elapsed_wall_time_s"],
        "peak_device_memory_bytes": g["device_memory"]["peak_used_bytes"],
        "c0_m_s": g["derived"]["c0_m_s"], "dt_s": g["derived"]["dt_s"], "steps": g["derived"]["steps"],
        "revolutions_in_window": c["revolutions_in_window"], "particle_count": mb["initial_count"],
        "initial_mass_kg": mb["initial_mass_kg"], "captured_count": mb["captured_count"],
        "captured_mass_kg": mb["captured_mass_kg"],
        "fraction_of_initial_liquid": mb["captured_mass_kg"] / mb["initial_mass_kg"],
        "count_balance_error": mb["count_balance_error"], "mass_balance_error_kg": mb["mass_balance_error_kg"],
        "acceptance_pass": g["acceptance"]["pass"], "no_non_finite": g["acceptance"]["no_non_finite"],
        "csv": c["csv_path"], "csv_rows": c["csv_rows"],
    }


def richardson(f1, f2, f3):
    """Coarse f1 (1 mm), f2 (0.75), f3 (0.5). Refinement ratios differ (1.333 vs 1.5), so solve
    the observed order p from (f2-f1)/(f3-f2) = h1^p - h2^p over h2^p - h3^p numerically (assumes monotone
    asymptotic convergence f(h) = f0 + C h^p). Returns None when the differences change sign (oscillatory)."""
    h = (1.0, 0.75, 0.5)
    e21, e32 = f2 - f1, f3 - f2
    if e21 == 0 or e32 == 0 or (e21 > 0) != (e32 > 0):
        return {"applicable": False, "reason": "differences change sign or vanish (not monotone)"}
    target = e21 / e32

    def g(p):
        return (h[0] ** p - h[1] ** p) / (h[1] ** p - h[2] ** p) - target

    lo, hi = 0.01, 12.0
    if g(lo) * g(hi) > 0:
        return {"applicable": False, "reason": f"no order p in [{lo}, {hi}] fits ratio {target:.3f} (divergent or too slow)"}
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if g(lo) * g(mid) <= 0:
            hi = mid
        else:
            lo = mid
    p = 0.5 * (lo + hi)
    C = e32 / (h[2] ** p - h[1] ** p)
    f0 = f3 - C * h[2] ** p
    return {"applicable": True, "observed_order_p": p, "extrapolated_h0": f0,
            "relative_gap_finest_to_extrapolated": (f3 - f0) / f0 if f0 else None}


def main():
    out = {"basis": "LLM-built comparison of simulation records (decision 0002: simulation baseline, not a margin); "
           "population: one geometry, one opening, omega 25 rad/s, window 0.10-0.6027 s; metric: endpoint captured mass "
           "at the collector (kg and fraction of the realised initial liquid); reference: the same case at the other spacings.",
           "spacings": {}}
    for sp, runs in RUNS.items():
        s = {k: summary(v) for k, v in runs.items() if k != "spacing_m"}
        out["spacings"][sp] = {
            "spacing_m": runs["spacing_m"], "runs": s,
            "difference_27_minus_19_kg": s["27"]["captured_mass_kg"] - s["19"]["captured_mass_kg"],
            "difference_27_minus_19_fraction": s["27"]["fraction_of_initial_liquid"] - s["19"]["fraction_of_initial_liquid"]}
    sps = list(RUNS)
    seq = lambda f: [f(out["spacings"][sp]) for sp in sps]
    diff_kg = seq(lambda x: x["difference_27_minus_19_kg"])
    survives = all(d > 0 for d in diff_kg)
    conv = {}
    for name, f in (("capture27_fraction", lambda x: x["runs"]["27"]["fraction_of_initial_liquid"]),
                    ("capture19_fraction", lambda x: x["runs"]["19"]["fraction_of_initial_liquid"]),
                    ("capture27_kg", lambda x: x["runs"]["27"]["captured_mass_kg"]),
                    ("difference_kg", lambda x: x["difference_27_minus_19_kg"]),
                    ("difference_fraction", lambda x: x["difference_27_minus_19_fraction"])):
        v = seq(f)
        steps = [v[1] - v[0], v[2] - v[1]]
        conv[name] = {"values": dict(zip(sps, v)), "change_1_to_075": steps[0], "change_075_to_05": steps[1],
                      "change_per_mm_1_to_075": steps[0] / 0.25, "change_per_mm_075_to_05": steps[1] / 0.25,
                      "richardson": richardson(*v)}
    # Converging (executor rule, LLM-built): the change over the second 0.25 mm refinement is smaller in magnitude
    # than over the first and the same sign (monotone, contracting). Otherwise not converging.
    def converging(c):
        a, b = c["change_1_to_075"], c["change_075_to_05"]
        return (a > 0) == (b > 0) and abs(b) < abs(a)
    out["comparison"] = {
        "difference_kg": dict(zip(sps, diff_kg)),
        "direction_survives_all_three": survives,
        "convergence": conv,
        "converging_rule": "same-sign change and |change 0.75->0.5| < |change 1->0.75| (equal 0.25 mm steps; executor choice, LLM-built)",
        "magnitude_converging": {k: converging(v) for k, v in conv.items()},
        "richardson_assumptions": "monotone asymptotic f(h)=f0+C*h^p with one p over 1, 0.75, 0.5 mm; same realised-mass effects "
                                  "folded in; one run per spacing (no run-to-run variance); LLM-built",
    }
    json.dump(out, open(OUT + "comparison.json", "w"), indent=2)
    print(json.dumps(out["comparison"], indent=2))

    fig, axs = plt.subplots(1, 2, figsize=(11, 4.4), dpi=110)
    colours = {"19": "tab:blue", "27": "tab:red"}
    for sp, style in zip(sps, (":", "--", "-")):
        for fill in ("19", "27"):
            s = out["spacings"][sp]["runs"][fill]
            rows = list(csv.DictReader(open(s["csv"])))
            t = [float(r["t_s"]) for r in rows]
            m = [float(r["captured_mass_kg"]) for r in rows]
            lab = f"dp {sp}, fill {fill} mm"
            axs[0].plot(t, [x / s["initial_mass_kg"] * 100 for x in m], style, color=colours[fill], label=lab)
            axs[1].plot(t, [x * 1e3 for x in m], style, color=colours[fill], label=lab)
    axs[0].set_ylabel("captured / initial liquid [%]")
    axs[1].set_ylabel("cumulative captured mass [g]")
    for ax in axs:
        ax.set_xlabel("simulated time t [s] (observation window)")
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8)
    mc = out["comparison"]["magnitude_converging"]["capture27_fraction"]
    fig.suptitle(f"gear_sump collector at three spacings: direction {'survives' if survives else 'reverses'}, "
                 f"27 mm magnitude {'converging' if mc else 'not converging'}")
    fig.tight_layout()
    fig.savefig(OUT + "curves_three_spacings.png")
    print("wrote " + OUT + "curves_three_spacings.png")


if __name__ == "__main__":
    main()
