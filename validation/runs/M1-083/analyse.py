#!/usr/bin/env python3
"""M1-083 analysis by RULES.md (LLM-built). Usage: analyse.py <raw out dir>
Reads premise/{noshift,none}, watch_box_{first_term,both_terms}, {cli,watch}_{tank,ring}_{none,first_term,both_terms}.
Writes records/, summary.json and results.png. Deterministic: running twice produces byte-identical outputs."""
import hashlib, json, math, os, sys
from pathlib import Path

os.environ.setdefault("NUMBA_NUM_THREADS", "4")
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gap as G

RAW = Path(sys.argv[1])

# Load M1-056 ring() function without executing its main block.
src = (HERE.parent / "M1-056/analyse.py").read_text()
R56, keep = {"__file__": str(HERE.parent / "M1-056/analyse.py"), "__name__": "m56"}, sys.argv
sys.argv = ["", ".", "."]
exec(compile(src[:src.index("VOLATILE")], "M1-056/analyse.py", "exec"), R56)
sys.argv = keep

(HERE / "records").mkdir(exist_ok=True)
n4 = lambda v: None if v is None else float(f"{v:.4g}")


def save_record(name, src_path):
    r = json.loads(Path(src_path).read_text())
    if "case_path" in r and r["case_path"]:
        r["case_path"] = "validation/runs/M1-083/cases/" + Path(r["case_path"]).name
    (HERE / "records" / f"{name}.json").write_text(json.dumps(r, indent=1) + "\n")
    return r


def summarise_watch(run_dir, pick=1, hydro=None, ring_bounds=None):
    r, rows = G.read(run_dir, pick=pick)
    r0, r1 = rows[0], rows[-1]
    out = {
        "stopped": r["stopped"],
        "steps": r["steps"],
        "steps_planned": r["steps_planned"],
        "oil": r["oil"],
        "walls": r["walls"],
        "ms_per_step": n4(r["ms_per_step"]),
        "t_end_s": n4(r1["t_s"]),
        "fastest_end_m_s": n4(r1["fastest_m_s"]),
        "fastest_max_m_s": n4(max(q["fastest_m_s"] for q in rows)),
        "clumped_end_pct": n4(100 * r1["clumped"]),
        "clumped_max_pct": n4(100 * max(q["clumped"] for q in rows)),
        "volume_change_end_pct": n4(100 * r1["volume_change"]),
        "pressure_mean_end_pa": n4(r1["pressure_mean_pa"]),
        "pressure_scatter_end_pa": n4(r1["pressure_scatter_pa"]),
        "pressure_lowest_end_pa": n4(r1["pressure_lowest_pa"]),
        "pressure_highest_end_pa": n4(r1["pressure_highest_pa"]),
        "inner_gap_start_pct": n4(100 * r0["inner"]["gap"]),
        "inner_gap_end_pct": n4(100 * r1["inner"]["gap"]),
        "inner_gap_drift_pp": n4(100 * (r1["inner"]["gap"] - r0["inner"]["gap"])),
        "inner_carried_end_pct": n4(100 * (r1["inner"]["carried"] - 1)),
        "inner_kernel_sum_end_pct": n4(100 * (r1["inner"]["kernel_sum"] - 1)),
        "all_gap_start_pct": n4(100 * r0["all"]["gap"]),
        "all_gap_end_pct": n4(100 * r1["all"]["gap"]),
        "all_gap_drift_pp": n4(100 * (r1["all"]["gap"] - r0["all"]["gap"])),
        "mass_balance_count_delta": int(r1["all"]["particles"] - r0["all"]["particles"]),
        "series": [
            {
                "t_s": n4(q["t_s"]),
                "inner_gap_pct": n4(100 * q["inner"]["gap"]),
                "all_gap_pct": n4(100 * q["all"]["gap"]),
                "pressure_mean_pa": n4(q["pressure_mean_pa"]),
                "pressure_scatter_pa": n4(q["pressure_scatter_pa"]),
                "clumped_pct": n4(100 * q["clumped"]),
                "volume_change_pct": n4(100 * q["volume_change"]),
            }
            for q in rows
        ],
    }
    if hydro is not None:
        rho0, g_acc, fill_h = hydro
        c0 = r["c0_m_s"]
        last_bin = sorted(Path(run_dir).glob("state_*.bin"))[-1]
        _, a, _ = G.state(last_bin)
        p = c0**2 * (a[:, 6] - rho0)
        p_hyd = rho0 * g_acc * np.maximum(fill_h - a[:, 2], 0.0)
        fp = p - p_hyd
        out["false_pressure_mean_end_pa"] = n4(float(fp.mean()))
        out["false_pressure_scatter_end_pa"] = n4(float(fp.std()))
    if ring_bounds is not None:
        r_in, r_out, dp = ring_bounds
        deepest = 0.0
        for f in sorted(Path(run_dir).glob("state_*.bin")):
            _, a, _ = G.state(f)
            rad = np.hypot(a[:, 0], a[:, 1])
            pen = max(float((r_in - rad).max()), float((rad - r_out).max()), 0.0)
            if pen > deepest:
                deepest = pen
        out["deepest_oil_in_wall_spacings"] = n4(deepest / dp)
        out["wall_containment_ok"] = bool(deepest / dp <= 0.5)
    return out


# 1. Closed full box (premise 2 + candidate forms)
box_dirs = {
    "noshift": (RAW / "premise/noshift", 5),
    "none": (RAW / "premise/none", 5),
    "first_term": (RAW / "watch_box_first_term", 1),
    "both_terms": (RAW / "watch_box_both_terms", 1),
}
box = {}
for k, (d, pick) in box_dirs.items():
    box[k] = summarise_watch(d, pick=pick)
    save_record(f"watch_box_{k}", d / "run.json")

drift_none = box["none"]["inner_gap_drift_pp"]
for k in ("none", "first_term", "both_terms"):
    frac = abs(box[k]["inner_gap_drift_pp"]) / abs(drift_none) if drift_none else None
    box[k]["drift_fraction_of_none"] = n4(frac)
    box[k]["passed"] = bool(
        box[k]["stopped"] is None
        and box[k]["clumped_max_pct"] < 5.0
        and frac is not None
        and frac < 0.10
    )

# 2. Still water (tank_h40 with particle_shifting = 2.0)
tank = {}
for k in ("none", "first_term", "both_terms"):
    rec = save_record(f"cli_tank_{k}", RAW / f"cli_tank_{k}/r.json")
    w = rec["wcsph"]
    a = w["acceptance"]
    err = [p["relative_error"] for p in w["pressure_samples"]]
    watch = summarise_watch(RAW / f"watch_tank_{k}", pick=3, hydro=(1000.0, 9.81, 0.1))
    save_record(f"watch_tank_{k}", RAW / f"watch_tank_{k}/run.json")
    tank[k] = {
        "pressure_error_at_three_depths": [n4(e) for e in err],
        "worst_pressure_error": n4(max(map(abs, err))),
        "fastest_at_end_mm_s": n4(1e3 * a["residual_velocity_m_s"]),
        "liquid_behind_a_wall_at_end": int(a["initial_count"] - a["final_count_inside_tank"]),
        "mass_conserved": bool(a["mass_conserved"]),
        "words": {
            "pressure within 2 %": bool(a["pressure_within_tolerance"]),
            "fastest at most 9.9 mm/s": bool(a["residual_velocity_ok"]),
            "mass kept, all in the tank": bool(a["mass_conserved"]),
        },
        "passed": bool(a["pressure_within_tolerance"] and a["residual_velocity_ok"] and a["mass_conserved"]),
        "cli_ms_per_step": n4(1e3 * w["wall_time_s"] / w["steps"]),
        "watch": watch,
    }

# 3. Ring at 2 mm (M1-056 "new" / M1-080 ring_2mm)
ring = {}
for k in ("none", "first_term", "both_terms"):
    rec_path = RAW / f"cli_ring_{k}/r.json"
    rec = save_record(f"cli_ring_{k}", rec_path)
    c = rec["couette"]
    v = R56["ring"](rec_path)
    watch = summarise_watch(RAW / f"watch_ring_{k}", pick=4, ring_bounds=(0.0805, 0.0805 + 8 * 0.002, 0.002))
    save_record(f"watch_ring_{k}", RAW / f"watch_ring_{k}/run.json")
    steps = c["derived"]["steps"] if "derived" in c else c["steps"]
    ring[k] = {
        "drag_D": v["D"],
        "drag_D_28ms": v["D_28ms"],
        "drag_right": bool(v["right"]),
        "fastest_m_s": v["fastest_m_s"],
        "all_oil_inside_gap_at_end": bool(v["oil_inside_gap"]),
        "deepest_oil_in_wall_spacings": watch["deepest_oil_in_wall_spacings"],
        "wall_containment_ok": watch["wall_containment_ok"],
        "passed": bool(v["right"] and watch["wall_containment_ok"] and watch["stopped"] is None),
        "cli_ms_per_step": n4(1e3 * c["wall_time_s"] / steps),
        "watch": watch,
    }

summary = {
    "note": "LLM-built (R26/A22 executor), not expert-reviewed. M1-083 small-case evaluation of wcsph.density_follows_shift.",
    "box": box,
    "tank": tank,
    "ring": ring,
}
(HERE / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")

# Plot: 3-panel figure (deterministic metadata)
fig, axes = plt.subplots(1, 3, figsize=(13.5, 4.2), dpi=150)
styles = {
    "noshift": ("#888888", "--", "shifting off"),
    "none": ("#d62728", "-", "none (baseline)"),
    "first_term": ("#1f77b4", "-", "first_term"),
    "both_terms": ("#ff7f0e", "-", "both_terms"),
}

ax = axes[0]
for k in ("noshift", "none", "first_term", "both_terms"):
    s = box[k]["series"]
    col, ls, lab = styles[k]
    ax.plot([q["t_s"] for q in s], [q["inner_gap_pct"] for q in s], color=col, ls=ls, lw=2, label=lab)
g0 = box["none"]["inner_gap_start_pct"]
lim = 0.10 * abs(drift_none)
ax.axhspan(g0 - lim, g0 + lim, color="#1f77b4", alpha=0.10, label="10% drift band")
ax.set_title("Closed box (4 mm): inner gap")
ax.set_xlabel("time [s]")
ax.set_ylabel("carried rho/rho0 - kernel sum [%]")
ax.grid(True, alpha=0.3)
ax.legend(fontsize=8, loc="upper left")

ax = axes[1]
for k in ("noshift", "none", "first_term", "both_terms"):
    s = box[k]["series"]
    col, ls, lab = styles[k]
    ax.plot([q["t_s"] for q in s], [q["pressure_mean_pa"] / 1e3 for q in s], color=col, ls=ls, lw=2, label=lab)
ax.set_title("Closed box (4 mm): mean pressure")
ax.set_xlabel("time [s]")
ax.set_ylabel("mean pressure [kPa]")
ax.grid(True, alpha=0.3)
ax.legend(fontsize=8, loc="upper left")

ax = axes[2]
forms = ["none", "first_term", "both_terms"]
x = np.arange(len(forms))
w = 0.25
tank_p = [100 * tank[k]["worst_pressure_error"] for k in forms]
ring_d = [ring[k]["drag_D"] for k in forms]
ring_g = [abs(ring[k]["watch"]["inner_gap_end_pct"]) for k in forms]
ax.bar(x - w, tank_p, width=w, color="#2ca02c", label="tank max p err [%] (lim 2)")
ax.bar(x, ring_d, width=w, color="#9467bd", label="ring drag D (0.75-1.25)")
ax.bar(x + w, ring_g, width=w, color="#17becf", label="ring |inner gap| [%]")
ax.axhline(2.0, color="#2ca02c", ls=":", lw=1)
ax.axhspan(0.75, 1.25, color="#9467bd", alpha=0.10)
ax.set_xticks(x)
ax.set_xticklabels(forms, fontsize=9)
ax.set_title("Still water & ring (2 mm)")
ax.grid(True, axis="y", alpha=0.3)
ax.legend(fontsize=7.5, loc="upper right")

fig.tight_layout()
fig.savefig(HERE / "results.png", metadata={"Software": "M1-083 analyse.py"})
plt.close(fig)
print("Wrote summary.json and results.png")
