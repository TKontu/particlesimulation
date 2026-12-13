#!/usr/bin/env python3
"""Verdicts of RULES.md from the committed records, and the plot. LLM-built (M1-061).
Usage: analyse.py --collect RAW_DIR   copies the run records into records/ and the place of the tank stop into stop.json
       analyse.py                     records/, stop.json, formula.json -> summary.json, torque.png"""
import json, math, sys
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
REC = HERE / "records"
COUETTE = ("couette_050_6mm", "couette_050", "couette_025")
TANK = ("tank_default", "tank_LSF")
INTEGRITY = ("ledger_closes_every_step", "ids_unique", "no_non_finite", "no_escaped", "no_emit_deficit")


def collect(raw):
    REC.mkdir(exist_ok=True)
    for n in COUETTE + TANK:
        case = json.loads((raw / f"{n}.case.json").read_text())
        f = raw / f"{n}.json"
        if f.exists():
            r = json.loads(f.read_text())
            if n in COUETTE:
                r["case"] = case
            else:
                r["case_path"] = f"{n}.case.json"
        else:
            r = {"stopped": True, "reason": next(x for x in reversed((raw / f"{n}.log").read_text().splitlines()) if x.startswith("error")), "case": case["tank_drain"]}
        (REC / f"{n}.json").write_text(json.dumps(r) + "\n")
    s = json.loads((raw / "replay_default/stop.json").read_text())
    c = json.loads((raw / "tank_default.case.json").read_text())["tank_drain"]
    g, e = s["params"]["gravity_m_s2"], c["emitters"][0]
    keep = ("steps_before_stop", "t_s", "pos_m", "vel_m_s", "speed_m_s", "rho", "p_pa", "fluid_neighbours", "wall_neighbours", "nearest_fluid_over_dp", "below_emitter_m", "wall_distance_m", "acc_m_s2")
    track = [{k: x[k] for k in keep} for x in s["track"] if x["steps_before_stop"] in (1, 2, 5, 10, 20, 50, 100, 200, 400)]
    last = track[-1]
    full = (e["flow_m3_s"] / (4 * e["half_extents_m"][0] * e["half_extents_m"][1])) ** 2
    last["free_fall_speed_at_full_flow_m_s"] = math.sqrt(full + 2 * g * max(last["below_emitter_m"], 0))
    # Particle volume over space in the 12 x 12 mm below the emitter, 400 steps and 1 step before the stop (a full tank has 1)
    (cx, cy, cz), (a, b) = e["centre_m"], e["half_extents_m"]
    fill = {}
    for m in (400, 1):
        x = np.loadtxt(raw / f"replay_default/state_m{m:03}.csv", delimiter=",", skiprows=2)[:, 2:5]
        jet = (abs(x[:, 0] - cx) < a) & (abs(x[:, 1] - cy) < b)
        fill[f"{m} steps before"] = {f"{lo}-{lo + 10} mm": round(float((jet & (x[:, 2] >= lo * 1e-3) & (x[:, 2] < (lo + 10) * 1e-3)).sum() * c["spacing_m"] ** 3 / (4 * a * b * 0.01)), 2) for lo in range(0, round(cz * 1e3), 10)}
    u = np.loadtxt(raw / "replay_default/steps.csv", delimiter=",", skiprows=1)[:, 4]
    (HERE / "stop.json").write_text(json.dumps({**{k: s[k] for k in ("reason", "steps", "t_s", "first_step", "first_slot", "emitted", "emitted_layer")},
        "fastest_particle_m_s": {"steps 1-11000": float(u[:11000].max()), "after": float(u[11000:].max())}, "filling_below_emitter": fill, "track": track}, indent=1) + "\n")


def couette(n):
    r = json.loads((REC / f"{n}.json").read_text())
    t, v = np.array([x[0] for x in r["rows"]]), -np.array([x[4] for x in r["rows"]]) / r["analytic_torque_n"]
    mid = len(v) // 2
    halves = abs(v[:mid].mean() - v[mid:].mean())
    m = r["mean_over_analytic"]
    shear = r["liquid"]["shear_over_analytic"]
    return {"spacing_mm": r["case"]["couette"]["spacing_m"] * 1e3, "length_mm": r["length_z_m"] * 1e3, "steps": r["steps"], "samples": r["samples"], "window_s": [float(t[0]), float(t[-1])],
            "viscous_share": m["viscous"], "dissipation_share": m["dissipation"], "mean_pressure_share": m["mean_pressure"], "total_share": m["solver"], "error_E": abs(1 - m["viscous"]),
            "halves_differ_by": float(halves), "largest_difference_to_solver_over_analytic": r["largest_difference_to_solver_over_analytic"],
            "counts": bool(halves < 0.002 and r["largest_difference_to_solver_over_analytic"] < 1e-6 and r["samples"] > 1),
            "shear_in_liquid": shear, "viscosity_in_liquid": m["viscous"] / shear, "kernel_sum_on_positions": [x["kernel_sum"] for x in r["liquid"]["kernel_sums"]],
            "fluid_particles": r["fluid_particles"], "wall_particles": r["wall_particles"], "device_memory_mb_after_allocation": r["device_memory_bytes"] / 1e6, "wall_time_s": r["wall_time_s"]}


def tank(n):
    r = json.loads((REC / f"{n}.json").read_text())
    if r.get("stopped"):
        return {"stopped": True, "reason": r["reason"], "passes": False}
    b = r["tank_drain"]
    ok = all(b["acceptance"][k] is True for k in INTEGRITY)
    return {"stopped": False, "verdict": b["verdict"], "integrity": ok, "steps": b["steps"], "t_s": b["simulated_time_s"], "flooded_at_s": b["flooding"]["flagged_at_s"], "passes": ok and b["verdict"] == "flooding",
            "passed_0.099_s": b["simulated_time_s"] > 0.099, "wall_time_s": b["wall_time_s"], "peak_memory_mb": b["device_memory"]["peak_used_bytes"] / 1e6}


def main():
    c = {n: couette(n) for n in COUETTE}
    a, b = c["couette_050"], c["couette_025"]
    length = abs(a["viscous_share"] - c["couette_050_6mm"]["viscous_share"])
    counts = all(x["counts"] for x in c.values()) and length < 0.002
    q = b["error_E"] / a["error_E"]
    liquid = all(1 - x["viscosity_in_liquid"] >= 2 / 3 * x["error_E"] for x in (a, b))
    wall = all(1 - x["shear_in_liquid"] >= 2 / 3 * x["error_E"] for x in (a, b))
    out = {"couette": c, "length_changes_viscous_share_by": length, "all_count": counts, "error_ratio_025_over_050": q,
           "verdict_spacing": "cannot be told" if not counts else "closes with the spacing" if q <= 0.5 else "does not close" if q >= 0.8 else "cannot be told",
           "verdict_place": "in the liquid" if counts and liquid and not wall else "at the wall" if counts and wall and not liquid else "cannot be told",
           "tank_160_ml_s_at_18_m_s": {n: tank(n) for n in TANK}}
    (HERE / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k != "couette"}, indent=1))
    for n, x in c.items():
        print(n, {k: x[k] for k in ("viscous_share", "dissipation_share", "shear_in_liquid", "viscosity_in_liquid", "kernel_sum_on_positions", "halves_differ_by", "wall_time_s")})
    plot(c)


def plot(c):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    f = json.loads((HERE / "formula.json").read_text())["h = 1.5 spacings"]["liquid"]
    x = [c["couette_050"], c["couette_025"]]
    series = (("torque on the wall", [v["viscous_share"] for v in x], "#2a78d6"),
              ("shear in the liquid", [v["shear_in_liquid"] for v in x], "#8a8a86"),
              ("kernel sum on the positions", [float(np.mean(v["kernel_sum_on_positions"])) for v in x], "#eb6834"))
    marks = iter("osD")
    fig, ax = plt.subplots(figsize=(7.2, 4.2), dpi=130)
    for k, (name, y, col) in enumerate(series):
        at = np.arange(2) + (k - 1) * 0.2
        ax.plot(at, [100 * v for v in y], color=col, lw=1, marker=next(marks), ms=9, label=name)
        for p, v in zip(at, y):
            ax.text(p, 100 * v - 0.38, f"{100 * v:.1f}", ha="center", va="top", fontsize=9)
    ax.axhline(100, color="#333", lw=1); ax.axhline(97, color="#333", lw=1, ls="--"); ax.axhline(100 * f, color="#eb6834", lw=1, ls=":")
    for y, t in ((100, "exact"), (97, "limit 3 %"), (100 * f, "regular lattice")):
        ax.text(1.46, y + 0.1, t, fontsize=8.5, ha="left", va="bottom")
    ax.set_xlim(-0.5, 1.85); ax.set_ylim(92, 102)
    ax.set_xticks([0, 1], ["0.5 mm", "0.25 mm"]); ax.set_xlabel("spacing"); ax.set_ylabel("share of the exact value, %")
    ax.set_title("Couette, limiter on: the missing torque and the spacing", loc="left", fontsize=11)
    ax.legend(frameon=False, fontsize=8.5, ncol=3, loc="upper left")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout(); fig.savefig(HERE / "torque.png", metadata={"Software": None}); plt.close(fig)


if __name__ == "__main__":
    collect(Path(sys.argv[2])) if sys.argv[1:2] == ["--collect"] else main()
