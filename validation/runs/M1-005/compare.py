"""M1-005: compare the collector fill pair across spacings (1 mm M1-004 records vs 0.75 mm M1-005 records).

Usage: python3 -I validation/runs/M1-005/compare.py   (from the repository root)
Writes validation/runs/M1-005/comparison.json and validation/runs/M1-005/curves_spacing.png.
LLM-built analysis; no expert review.
"""
import csv
import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

RUNS = {
    "1mm": {
        "spacing_m": 0.001,
        "dry": "validation/runs/M1-004/dry_control/run_record.json",
        "19": "validation/runs/M1-004/fill_pair/run_record_fill19.json",
        "27": "validation/runs/M1-004/fill_pair/run_record_fill27.json",
    },
    "0.75mm": {
        "spacing_m": 0.00075,
        "dry": "validation/runs/M1-005/dp075/run_record_dry.json",
        "19": "validation/runs/M1-005/dp075/run_record_fill19.json",
        "27": "validation/runs/M1-005/dp075/run_record_fill27.json",
    },
}


def summary(path):
    r = json.load(open(path))
    g = r["gear_sump"]
    c = g["collector"]
    mb = c["mass_balance"]
    return {
        "record": path,
        "code_revision": r["code_revision"],
        "case_fnv1a64": r["case_fnv1a64"],
        "device": r["device"]["name"],
        "elapsed_wall_time_s": r["elapsed_wall_time_s"],
        "peak_device_memory_bytes": g["device_memory"]["peak_used_bytes"],
        "c0_m_s": g["derived"]["c0_m_s"],
        "dt_s": g["derived"]["dt_s"],
        "steps": g["derived"]["steps"],
        "revolutions_in_window": c["revolutions_in_window"],
        "particle_count": mb["initial_count"],
        "initial_mass_kg": mb["initial_mass_kg"],
        "mass_per_particle_kg": mb["mass_per_particle_kg"],
        "captured_count": mb["captured_count"],
        "captured_mass_kg": mb["captured_mass_kg"],
        "fraction_of_initial_liquid": mb["captured_mass_kg"] / mb["initial_mass_kg"],
        "count_balance_error": mb["count_balance_error"],
        "mass_balance_error_kg": mb["mass_balance_error_kg"],
        "acceptance_pass": g["acceptance"]["pass"],
        "no_non_finite": g["acceptance"]["no_non_finite"],
        "csv": c["csv_path"],
        "csv_rows": c["csv_rows"],
    }


def main():
    out = {"basis": "LLM-built comparison of simulation records (decision 0002: a simulation baseline, not a margin); "
           "population: one geometry, one opening, omega 25 rad/s, window 0.10-0.6027 s; metric: endpoint captured mass "
           "at the collector; reference: the same case at the other spacing.", "spacings": {}}
    for sp, runs in RUNS.items():
        s = {k: summary(v) for k, v in runs.items() if k != "spacing_m"}
        diff_kg = s["27"]["captured_mass_kg"] - s["19"]["captured_mass_kg"]
        diff_frac = s["27"]["fraction_of_initial_liquid"] - s["19"]["fraction_of_initial_liquid"]
        out["spacings"][sp] = {"spacing_m": runs["spacing_m"], "runs": s, "difference_27_minus_19_kg": diff_kg,
                               "difference_27_minus_19_fraction": diff_frac}
    a, b = out["spacings"]["1mm"], out["spacings"]["0.75mm"]
    d1, d2 = a["difference_27_minus_19_kg"], b["difference_27_minus_19_kg"]
    shift = d2 - d1
    rel = shift / d1
    survives = (d1 > 0) == (d2 > 0) and d2 != 0
    # todo.md rule: reversal, or a shift comparable to the effect, makes the ranking unresolved.
    # "Comparable" is taken as |shift| >= 0.5 * |effect at 1 mm| (executor choice, recorded).
    comparable = abs(shift) >= 0.5 * abs(d1)
    outcome = "reverses" if not survives else ("unresolved" if comparable else "survives")
    out["comparison"] = {
        "difference_kg": {"1mm": d1, "0.75mm": d2},
        "difference_shift_kg": shift,
        "difference_shift_relative": rel,
        "difference_fraction": {"1mm": a["difference_27_minus_19_fraction"], "0.75mm": b["difference_27_minus_19_fraction"]},
        "direction_survives": survives,
        "comparable_threshold": "|shift| >= 0.5 * |difference at 1 mm| (executor choice)",
        "shift_comparable_to_effect": comparable,
        "outcome": outcome,
    }
    json.dump(out, open("validation/runs/M1-005/comparison.json", "w"), indent=2)
    print(json.dumps(out["comparison"], indent=2))

    fig, axs = plt.subplots(1, 2, figsize=(11, 4.2), dpi=110)
    for sp, style in (("1mm", "--"), ("0.75mm", "-")):
        for fill in ("19", "27"):
            s = out["spacings"][sp]["runs"][fill]
            rows = list(csv.DictReader(open(s["csv"])))
            t = [float(r["t_s"]) for r in rows]
            m = [float(r["captured_mass_kg"]) for r in rows]
            lab = f"dp {sp}, fill {fill} mm"
            axs[0].plot(t, [x / s["initial_mass_kg"] * 100 for x in m], style, label=lab)
            axs[1].plot(t, [x * 1e3 for x in m], style, label=lab)
    axs[0].set_ylabel("captured / initial liquid [%]")
    axs[1].set_ylabel("cumulative captured mass [g]")
    for ax in axs:
        ax.set_xlabel("simulated time t [s] (observation window)")
        ax.grid(alpha=0.3)
        ax.legend()
    fig.suptitle(f"gear_sump collector, spacing refinement: outcome {outcome}")
    fig.tight_layout()
    fig.savefig("validation/runs/M1-005/curves_spacing.png")
    print("wrote validation/runs/M1-005/curves_spacing.png")


if __name__ == "__main__":
    main()
