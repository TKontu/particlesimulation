#!/usr/bin/env python3
"""M1-035 Step 2, base_1.5mm from 0.30 s to 3.0 s: figures, checksums and pictures. LLM-built (R26/A46, written by the planner), not expert-reviewed.

Usage: step2_15mm_analyse.py      (no card, one thread, below a minute; two runs give byte-identical files)

Every figure comes from the functions of step2_3mm_2mm_analyse.py and verdict.py, so the three spacings are read in the same way. Only named files are read; a
missing one stops the script. The 3 mm and 2 mm figures are those of step2_3mm_2mm_summary.json. Writes step2_15mm_{summary.json,raw_sha256.txt,results.png,slices_3s.png}."""
import json, os, pathlib, sys, tempfile
os.environ.setdefault("OMP_NUM_THREADS", "1")
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import step2_3mm_2mm_analyse as two
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap

V, NAME = two.V, "base_1.5mm"
RAW = pathlib.Path("/work/particlesimulation/.agent-runs/R26/M1-035-1.5mm-out")
STATES = ("base_1.5mm.state_0000576902.bin", "base_1.5mm.state_0000586669.bin")
FILES = ("base_1.5mm.json", *STATES, "look_base_1.5mm.json", "run_step2_base_1.5mm.log", *(f"step2_base_1.5mm/frame_{k}.csv" for k in (1, 2, 3, 4)), "verdict_15mm.json", "verdict_three_spacings.json")
two.CHECKPOINTS_3S[NAME], two.STEP1_LOOK_RECORDS[NAME], two.GPU_ESTIMATE_H[NAME] = STATES, "look_base_1.5mm.json", 40.5
WHERE = {"base_3mm": two.DEFAULT_RAW, "base_2mm": two.DEFAULT_RAW, NAME: RAW}
COLOUR = {"base_3mm": two.AMBER, "base_2mm": two.BLUE, NAME: two.RED}


def summary():
    verdict = two.load_json(two.need(RAW, "verdict_three_spacings.json"))
    judged = next(r for r in verdict["runs"] if r["record"] == f"{NAME}.json")
    run = two.analyse_run(RAW, NAME, judged)
    flow = run.pop("flow_1_3s_provisional")
    assert run["steady_1_3s"] and judged["status"] == "counts", "the notes say that this run counts"
    flow["note"] = "Steady over 1-3 s by RULES.md, so this is the flow of the rules for this spacing. No verdict: the 2 mm run is not steady."
    run["flow_1_3s"] = flow
    lv = run["levels"]
    lv["near_wall_drop_1_3s_mm"] = lv.pop("near_wall_drop_1_3s_mm_provisional")
    inside = run["inside_at_3_0s"]                                                        # a run with a flow is held against the oil counted in its window
    n = flow["counted_particles_1_3s"]
    inside["basis"] = "particles at the end of the run; limit 1 % of the oil counted at the window over 1-3 s"
    inside["limit_particles"] = round(V.INSIDE_SHARE * n, 2)
    for q in (*inside["bodies"].values(), inside["housing_walls"]):
        q["pct_of_counted_1_3s"] = round(100 * q["inside"] / n, 5)
        del q["pct_of_all_counted"]
    inside["tank_within_limit"] = inside["bodies"]["collector_tank"]["inside"] <= inside["limit_particles"]
    inside["housing_walls_within_limit"] = inside["housing_walls"]["inside"] <= inside["limit_particles"]
    other = two.load_json(HERE / "step2_3mm_2mm_summary.json")["runs"]
    rows = {k: {"Q_mL_s": f["Q_mL_s"], "U_stat_mL_s": f["U_stat_mL_s"], "Q_over_measured_pct": f["Q_over_measured_pct"], "steady_1_3s": r["steady_1_3s"],
                "level_drift_mm": r["levels"]["level_drift_mm"], "torque_mean_1_3s_nm": r["churning_torque_nm"]["mean_1_3s"]}
            for k, r, f in (*((k, r, r["flow_1_3s_provisional"]) for k, r in other.items()), (NAME, run, flow))}
    q2, q15 = rows["base_2mm"]["Q_mL_s"], rows[NAME]["Q_mL_s"]
    return {"assignment": "R26/A46", "item": "M1-035 Step 2: base_1.5mm from 0.30 s to 3.0 s",
            "basis": "LLM-built, not expert-reviewed. One run per spacing, scheme of SCHEME.json. Reference: Leprince F047, 177.5 mL/s measured (validation/runs/M1-050/RULES.md)",
            "always_said": verdict["always_said"], "verdict_py": {"verdict": verdict["verdict"], "reasons": verdict["reasons"], "run": judged["status"]}, "run": run,
            "three_spacings_1_3s": {"note": "3 mm and 2 mm are not steady over 1-3 s, so their flows are diagnostics; 1.5 mm is steady", **rows},
            "if_the_2mm_flow_counted": {"note": "diagnostic only, the rules do not accept the 2 mm flow", "U_num_mL_s": round(3 * abs(q15 - q2), 2), "rule": "U_num = 3 |Q(1.5) - Q(2)|"}}


def checksums():
    return "\n".join(["# SHA-256 of the M1-035 Step 2 raw outputs of base_1.5mm (0.30 -> 3.0 s), R26/A46", f"# Folder, outside git: {RAW}",
                      f"{two.sha256_file(two.need(RAW, 'program'))}  program", *(f"{two.sha256_file(two.need(RAW, f))}  {f}" for f in sorted(FILES))]) + "\n"


def charts(data, records):
    fig, axes = plt.subplots(1, 3, figsize=(13.2, 4.3), constrained_layout=True)
    for ax, title, unit in zip(axes, ("Flow at the window, 0.25 s blocks", "Oil level at the near wall", "Flow over 1-3 s by spacing"), ("mL/s", "mm above the floor", "mL/s")):
        ax.set_title(title, fontsize=10.5)
        ax.set_ylabel(unit)
        ax.grid(alpha=0.25)
    for ax in axes[:2]:
        ax.axvspan(1, 3, color="#e8f1fb", alpha=0.55, zorder=0)
        ax.set(xlabel="time [s]", xlim=(0, 3))
    rows = data["three_spacings_1_3s"]
    for n, d in records.items():
        c, cm3 = d["scene"]["circulation"], float(d["case"]["spacing_m"])**3 * 1e6
        t, ml = [float(r[0]) for r in c["series"]], [float(r[1]) * cm3 for r in c["series"]]
        e = [0.25 * k for k in range(13)]
        q = [4 * (V.at(t, ml, b) - V.at(t, ml, a)) for a, b in zip(e, e[1:])]
        name = f"{float(d['case']['spacing_m']) * 1e3:g} mm" + ("" if rows[n]["steady_1_3s"] else ", not steady")
        axes[0].plot([a + 0.125 for a in e[:-1]], q, "o-", ms=3.5, lw=1.6, color=COLOUR[n], label=name)
        k = [g["name"] for g in d["case"]["circulation"]["gauges"]].index("near_wall")
        axes[1].plot([float(r[0]) for r in c["levels"]], [1e3 * float(r[1][k]) for r in c["levels"]], lw=1.2, color=COLOUR[n], label=f"{name}: drift {rows[n]['level_drift_mm']:.2f} mm")
        axes[2].errorbar(1e3 * float(d["case"]["spacing_m"]), rows[n]["Q_mL_s"], yerr=rows[n]["U_stat_mL_s"], fmt="o", ms=9, capsize=4, color=COLOUR[n], mfc=COLOUR[n] if rows[n]["steady_1_3s"] else "white")
        axes[2].annotate(f"{rows[n]['Q_mL_s']:.1f}", (1e3 * float(d["case"]["spacing_m"]), rows[n]["Q_mL_s"]), xytext=(9, 5), textcoords="offset points", fontsize=9.5)
    for ax in (axes[0], axes[2]):
        ax.axhspan(V.MEASURED - V.U_EXP, V.MEASURED + V.U_EXP, color="#dddddd", alpha=0.6, zorder=0)
        ax.axhline(V.MEASURED, color=two.INK, ls="--", lw=1.1)
        ax.text(0.03, V.MEASURED + 17, f"measured {V.MEASURED} ± {V.U_EXP}", transform=ax.get_yaxis_transform(), fontsize=8.5)
        ax.set_ylim(0, 215)
    axes[0].legend(frameon=False, fontsize=8.5, loc="lower right")
    axes[1].legend(frameon=False, fontsize=8.5, loc="lower right")
    axes[2].set(xlabel="particle spacing [mm] (filled: steady)", xlim=(1.2, 3.4), xticks=(1.5, 2, 3))
    fig.savefig(HERE / "step2_15mm_results.png", dpi=130, metadata={"CreationDate": None})
    plt.close(fig)


def slices(records):
    rs = two.load_module("render_2d_slices", two.ROOT / "scripts/render_2d_slices.py")
    blues = LinearSegmentedColormap.from_list("blues_from_0", plt.get_cmap("Blues")(np.linspace(0.15, 1.0, 256)))
    fig, axes = plt.subplots(1, 2, figsize=(12.1, 4.9), constrained_layout=True, sharex=True, sharey=True)
    with tempfile.TemporaryDirectory() as tmp:
        for ax, n in zip(axes, ("base_2mm", NAME)):
            case, state = records[n]["case"], pathlib.Path(tmp) / f"{n}.bin"
            t, rows = two.csv_frame_to_state(two.need(WHERE[n], f"step2_{n}/frame_4.csv"), state)
            assert rows == records[n]["scene"]["circulation"]["ledger"]["active"]
            sc, _, shown = rs.render_slice_panel(ax, state, case, plane="xy", color_by="speed", vmin=0.0, vmax=two.SPEED_VMAX)
            sc.set_cmap(blues)
            ax.set_title(f"{float(case['spacing_m']) * 1e3:g} mm, t = {t:.2f} s: {shown:,} of {rows:,} oil particles", fontsize=10)
            ax.set_xlabel("x [mm]")
    axes[0].set_ylabel("y [mm]")
    fig.colorbar(sc, ax=list(axes), label="oil speed [m/s]", shrink=0.82, pad=0.02, extend="max")
    fig.savefig(HERE / "step2_15mm_slices_3s.png", dpi=130, metadata={"CreationDate": None})


if __name__ == "__main__":
    data = summary()
    records = {n: two.load_json(two.need(w, f"{n}.json")) for n, w in WHERE.items()}
    (HERE / "step2_15mm_summary.json").write_text(json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    (HERE / "step2_15mm_raw_sha256.txt").write_text(checksums())
    charts(data, records)
    slices(records)
    print(json.dumps({"verdict": data["verdict_py"], "three": data["three_spacings_1_3s"], "if": data["if_the_2mm_flow_counted"]}, indent=1))
