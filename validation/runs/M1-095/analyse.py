#!/usr/bin/env python3
"""M1-095 analysis by RULES.md (LLM-built). Usage: analyse.py <M1-095 raw dir> <M1-083 raw dir>
Writes records/, summary.json, results.png, and raw_sha256.txt.
Deterministic: running twice produces byte-identical outputs."""
import hashlib, json, os, sys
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
RAW83 = Path(sys.argv[2])

# Load M1-056 ring() function without executing its main block.
src = (HERE.parent / "M1-056/analyse.py").read_text()
R56, keep = {"__file__": str(HERE.parent / "M1-056/analyse.py"), "__name__": "m56"}, sys.argv
sys.argv = ["", ".", "."]
exec(compile(src[:src.index("VOLATILE")], "M1-056/analyse.py", "exec"), R56)
sys.argv = keep

(HERE / "records").mkdir(exist_ok=True)
n4 = lambda v: None if v is None else float(f"{v:.4g}")


def save_record(name, src_path, case_dir="validation/runs/M1-095/cases/"):
    r = json.loads(Path(src_path).read_text())
    if "case_path" in r and r["case_path"]:
        r["case_path"] = case_dir + Path(r["case_path"]).name
    (HERE / "records" / f"{name}.json").write_text(json.dumps(r, indent=1) + "\n")
    return r


def summarise_watch(run_dir, pick=1, ring_bounds=None, is_box=False):
    r, rows = G.read(run_dir, pick=pick, ring_bounds=ring_bounds, is_box=is_box)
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
        "inner_particles_end": int(r1["inner"]["particles"]),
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
                "pressure_lowest_pa": n4(q["pressure_lowest_pa"]),
                "clumped_pct": n4(100 * q["clumped"]),
                "volume_change_pct": n4(100 * q["volume_change"]),
            }
            for q in rows
        ],
    }
    if is_box:
        # Check deepest penetration across ALL stored states (not just picked)
        dp = r["spacing_m"]
        deepest = 0.0
        for f in sorted(Path(run_dir).glob("state_*.bin")):
            _, a, _ = G.state(f)
            pen = G.box_penetration_spacings(a[:, :3], dp)
            if pen > deepest:
                deepest = pen
        out["deepest_oil_in_wall_spacings"] = n4(deepest)
        out["wall_containment_ok"] = bool(deepest <= 0.5)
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


# 1. Closed full box (M1-083 baselines + M1-095 first_term with no_shift_at_walls)
box_dirs = {
    "noshift_m1083": (RAW83 / "premise/noshift", 5, False),
    "none_m1083": (RAW83 / "premise/none", 5, False),
    "first_term_m1083": (RAW83 / "watch_box_first_term", 1, False),
    "first_term_noshift_walls": (RAW / "watch_box_first_term_noshift_walls", 2, True),
}
box = {}
for k, (d, pick, save_rec) in box_dirs.items():
    box[k] = summarise_watch(d, pick=pick, is_box=True)
    if save_rec:
        save_record(f"watch_box_{k}", d / "run.json")

drift_none = box["none_m1083"]["inner_gap_drift_pp"]
for k in ("none_m1083", "first_term_m1083", "first_term_noshift_walls"):
    frac = abs(box[k]["inner_gap_drift_pp"]) / abs(drift_none) if drift_none else None
    box[k]["drift_fraction_of_none"] = n4(frac)
    box[k]["passed"] = bool(
        box[k]["stopped"] is None
        and box[k]["clumped_max_pct"] < 5.0
        and box[k]["wall_containment_ok"]
        and frac is not None
        and frac < 0.10
    )

# 2. Ring at 2 mm (M1-095 runs + M1-083 baselines from M1-083 summary.json)
ring_bounds = (0.0805, 0.0805 + 8 * 0.002, 0.002)
m83 = json.loads((HERE.parent / "M1-083/summary.json").read_text())
ring = {
    "wp_none_m1083": m83["ring"]["none"],
    "wp_first_term_m1083": m83["ring"]["first_term"],
}
for k, case_name in [
    ("wp_first_term_noshift_walls", "ring_2mm_wp_first_term_noshift_walls"),
    ("map_none", "ring_2mm_map_none"),
    ("map_first_term", "ring_2mm_map_first_term"),
]:
    rec_path = RAW / f"cli_{case_name}/r.json"
    rec = save_record(f"cli_{case_name}", rec_path)
    c = rec["couette"]
    v = R56["ring"](rec_path)
    watch = summarise_watch(RAW / f"watch_{case_name}", pick=4, ring_bounds=ring_bounds)
    save_record(f"watch_{case_name}", RAW / f"watch_{case_name}/run.json")
    steps = c["derived"]["steps"] if "derived" in c else c["steps"]
    ring[k] = {
        "drag_D": v["D"],
        "drag_D_28ms": v["D_28ms"],
        "drag_right": bool(v["right"]),
        "fastest_m_s": v["fastest_m_s"],
        "all_oil_inside_gap_at_end": bool(v["oil_inside_gap"]),
        "deepest_oil_in_wall_spacings": watch["deepest_oil_in_wall_spacings"],
        "wall_containment_ok": watch["wall_containment_ok"],
        "mass_balance_ok": bool(watch["mass_balance_count_delta"] == 0),
        "passed": bool(v["right"] and watch["wall_containment_ok"] and watch["stopped"] is None and watch["mass_balance_count_delta"] == 0),
        "cli_ms_per_step": n4(1e3 * c["wall_time_s"] / steps),
        "watch": watch,
    }

summary = {
    "note": "LLM-built (R26/A25 executor), not expert-reviewed. M1-095 evaluation of first_term with no_shift_at_walls and exact_wall_map.",
    "box": box,
    "ring": ring,
}
(HERE / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")

# Raw SHA-256 inventory (relative paths only, deterministic sort)
lines = []
for p in sorted(RAW.rglob("*")):
    if p.is_file():
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        lines.append(f"{h}  {p.relative_to(RAW).as_posix()}")
(HERE / "raw_sha256.txt").write_text("\n".join(lines) + "\n")

# Plot: 3-panel deterministic figure
fig, axes = plt.subplots(1, 3, figsize=(14.0, 4.3), dpi=150)
styles = {
    "noshift_m1083": ("#888888", "--", "shifting off (M1-083)"),
    "none_m1083": ("#d62728", "-", "none (M1-083)"),
    "first_term_m1083": ("#ff7f0e", ":", "first_term (M1-083, stops 0.198 s)"),
    "first_term_noshift_walls": ("#1f77b4", "-", "first_term + no_shift_at_walls"),
}

ax = axes[0]
for k in ("noshift_m1083", "none_m1083", "first_term_m1083", "first_term_noshift_walls"):
    s = box[k]["series"]
    col, ls, lab = styles[k]
    ax.plot([q["t_s"] for q in s], [q["inner_gap_pct"] for q in s], color=col, ls=ls, lw=2, label=lab)
g0 = box["none_m1083"]["inner_gap_start_pct"]
lim = 0.10 * abs(drift_none)
ax.axhspan(g0 - lim, g0 + lim, color="#1f77b4", alpha=0.10, label="10% drift band")
ax.set_title("Closed box (4 mm): inner gap")
ax.set_xlabel("time [s]")
ax.set_ylabel("carried rho/rho0 - kernel sum [%]")
ax.grid(True, alpha=0.3)
ax.legend(fontsize=7.5, loc="upper left")

ax = axes[1]
for k in ("noshift_m1083", "none_m1083", "first_term_m1083", "first_term_noshift_walls"):
    s = box[k]["series"]
    col, ls, lab = styles[k]
    ax.plot([q["t_s"] for q in s], [q["pressure_mean_pa"] / 1e3 for q in s], color=col, ls=ls, lw=2, label=lab)
ax.set_title("Closed box (4 mm): mean pressure")
ax.set_xlabel("time [s]")
ax.set_ylabel("mean pressure [kPa]")
ax.grid(True, alpha=0.3)
ax.legend(fontsize=7.5, loc="upper left")

ax = axes[2]
rkeys = ["wp_none_m1083", "wp_first_term_m1083", "wp_first_term_noshift_walls", "map_none", "map_first_term"]
rlabels = ["wp\nnone", "wp\n1st", "wp 1st\nno-w-sh", "map\nnone", "map\n1st"]
x = np.arange(len(rkeys))
w = 0.36
drag_vals = [ring[k]["drag_D"] for k in rkeys]
p_vals = [ring[k]["watch"]["pressure_mean_end_pa"] / 1e3 for k in rkeys]
ax.bar(x - w / 2, drag_vals, width=w, color="#9467bd", label="drag D (14 ms, band 0.75-1.25)")
ax.axhspan(0.75, 1.25, color="#9467bd", alpha=0.10)
ax.set_ylabel("drag D [-]", color="#9467bd")
ax.set_ylim(0, 1.35)
ax2 = ax.twinx()
ax2.bar(x + w / 2, p_vals, width=w, color="#17becf", alpha=0.85, label="mean pressure [kPa]")
ax2.axhline(0.0, color="#17becf", ls=":", lw=0.8)
ax2.set_ylabel("mean pressure [kPa]", color="#17becf")
ax.set_xticks(x)
ax.set_xticklabels(rlabels, fontsize=8)
ax.set_title("2 mm ring: drag D & false pressure")
ax.grid(True, axis="y", alpha=0.3)
h1, l1 = ax.get_legend_handles_labels()
h2, l2 = ax2.get_legend_handles_labels()
ax.legend(h1 + h2, l1 + l2, fontsize=7, loc="upper left")

fig.tight_layout()
fig.savefig(HERE / "results.png", metadata={"Software": "M1-095 analyse.py"})
plt.close(fig)
print("Wrote summary.json, raw_sha256.txt, records/, and results.png")
