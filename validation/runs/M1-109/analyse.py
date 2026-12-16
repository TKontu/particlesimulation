#!/usr/bin/env python3
"""Reproducible analysis for M1-109 Stage 1 & Stage 2 validation (gentler density-reset cadence/relaxation).
LLM-built (R26/A39).

Usage:
  python3 analyse.py RAW_DIR --stage1-only
  python3 analyse.py RAW_DIR
"""
import argparse
import hashlib
import importlib.util
import json
import math
import pathlib
import struct
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.linalg import solve_banded
from scipy.spatial import cKDTree

here = pathlib.Path(__file__).resolve().parent
root = here.parents[2]

RHO0 = 885.0
G = 9.81
FILL_Y = 0.080
C0_SPLASH = 100.0

STAGE1_CANDIDATES = [
    ("splash_4mm_rel005_50", "rel005_50", 50, 0.05),
    ("splash_4mm_rel005_100", "rel005_100", 100, 0.05),
    ("splash_4mm_rel010_50", "rel010_50", 50, 0.10),
    ("splash_4mm_rel002_100", "rel002_100", 100, 0.02),
]


def load_json(p: pathlib.Path) -> dict:
    return json.loads(p.read_text())


def read_state(p: pathlib.Path):
    b = p.read_bytes()
    n, t = struct.unpack("<dd", b[:16])
    arr = np.frombuffer(b[16:], dtype="<f4").reshape(int(n), 7).astype(np.float64)
    return float(t), arr


def sump_false_pressure_stats(run_dir: pathlib.Path, dt: float | None = None, t_lo=0.01, t_hi=0.05):
    series = []
    pooled = []
    pooled_bulk_z = []
    for p in sorted(run_dir.glob("state_*.bin")):
        t, arr = read_state(p)
        x, y, z, pr = arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 6]
        p_h = RHO0 * G * np.maximum(0.0, FILL_Y - y)
        fp = pr - p_h
        m = (y > 0.008) & (y < 0.052) & (x > 0.012) & (x < 0.250)
        mb = m & (z > 0.016) & (z < 0.088)
        if m.sum() == 0:
            continue
        row = {
            "t_s": round(t, 6),
            "sump_mean_pa": round(float(fp[m].mean()), 3),
            "sump_std_pa": round(float(fp[m].std()), 3),
            "bulk_z_std_pa": round(float(fp[mb].std()), 3) if mb.sum() > 0 else None,
            "all_min_pa": round(float(pr.min()), 2),
            "all_max_pa": round(float(pr.max()), 2),
        }
        if dt is not None and dt > 0:
            row["step"] = int(round(t / dt))
        series.append(row)
        if t_lo - 1e-6 <= t <= t_hi + 1e-6:
            pooled.append(fp[m])
            if mb.sum() > 0:
                pooled_bulk_z.append(fp[mb])
    if pooled:
        allp = np.concatenate(pooled)
        mean_pa, std_pa = float(allp.mean()), float(allp.std())
    else:
        mean_pa, std_pa = None, None
    bulk_std = float(np.concatenate(pooled_bulk_z).std()) if pooled_bulk_z else None
    return mean_pa, std_pa, bulk_std, series


def bath_spread_and_clumps_4mm(run_dir: pathlib.Path, dp=0.004, t_lo=0.10):
    spreads, clumps = [], []
    for p in sorted(run_dir.glob("state_*.bin")):
        t, arr = read_state(p)
        if t < t_lo - 1e-6:
            continue
        x, y, z, pr = arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 6]
        m = (y > 0.008) & (y < 0.052) & (x > 0.012) & (x < 0.250)
        if m.sum() > 0:
            rho = RHO0 + pr[m] / (C0_SPLASH * C0_SPLASH)
            sp = float((np.percentile(rho, 95) - np.percentile(rho, 5)) / RHO0 * 100.0)
            spreads.append((t, sp))
        pos = arr[:, :3]
        d2 = cKDTree(pos).query(pos, 2)[0][:, 1] / dp
        clumps.append((t, float((d2 < 0.5).mean() * 100.0)))
    return spreads, clumps


def exact_ring_startup(r1: float, r2: float, t_out: float, rho=885.0, mu=0.103545, omega=104.71975511965977) -> float:
    n = 1500
    q = np.linspace(0.0, 1.0, n + 1)
    r = r1 + (r2 - r1) * (np.exp(6.0 * q) - 1.0) / (math.exp(6.0) - 1.0)
    f = 0.5 * (r[1:] + r[:-1])
    u = np.zeros(n + 1)
    u[0] = omega * r1
    t, dt, lost = 0.0, 1e-9, 0.0
    nu = mu / rho
    k = nu * (f ** 3) / np.diff(r)
    vol = (f[1:] ** 4 - f[:-1] ** 4) / 4.0 / r[1:-1]
    while t < t_out * (1.0 - 1e-12):
        d = min(dt, t_out - t)
        ab = np.zeros((3, n - 1))
        ab[1] = vol / d + (k[1:] + k[:-1]) / r[1:-1]
        ab[0, 1:] = -k[1:-1] / r[2:-1]
        ab[2, :-1] = -k[1:-1] / r[1:-2]
        b = vol * u[1:-1] / d
        b[0] += k[0] * omega
        u[1:-1] = solve_banded((1, 1), ab, b)
        lost += d * 2.0 * math.pi * rho * k[-1] * u[-2] / r[-2]
        t += d
        dt = min(dt * 1.02, 2e-5)
    return float(2.0 * math.pi * rho * (vol * u[1:-1]).sum() + lost)


def analyse_ring(p: pathlib.Path) -> dict:
    rec = load_json(p)
    c, k = rec["case"], rec["couette"]
    h = np.array([[q[0], -q[2]] for q in k["history"]])
    t = np.concatenate([[0.0], h[:, 0]])
    j = np.concatenate([[0.0], np.cumsum(h[:, 1] * np.diff(t))])
    d14 = float(np.interp(0.014, t, j) / exact_ring_startup(c["r_inner_m"], c["r_outer_m"], 0.014))
    d28 = float(np.interp(0.028, t, j) / exact_ring_startup(c["r_inner_m"], c["r_outer_m"], 0.028))
    deep = float(k["wall_map"]["deepest_oil_in_a_wall_spacings"])
    g = k.get("wall_map_guard", {})
    uses = int(g.get("uses", 0))
    return {
        "D_14ms": round(d14, 4),
        "D_28ms": round(d28, 4),
        "deepest_oil_in_wall_spacings": round(deep, 6),
        "oil_inside_gap": bool(k["final_fluid_inside_gap"] == k["fluid_particles"]),
        "final_fluid_inside_gap": int(k["final_fluid_inside_gap"]),
        "fluid_particles": int(k["fluid_particles"]),
        "guard_uses": uses,
        "guard_ever_put_back": int(g.get("liquid_particles_ever_put_back", 0)),
        "wall_time_s": round(float(k["wall_time_s"]), 3),
        "gate_pass": bool(d14 >= 0.80 and uses == 0),
    }


def analyse_stage1_4mm(run_dir: pathlib.Path, tag: str, interval: int, beta: float) -> dict:
    rec = load_json(run_dir / "record.json")
    steps_done = int(rec.get("steps_done", 0))
    dt = float(rec.get("end_time_s", 0.0)) / steps_done if steps_done > 0 else None
    mn, sd, bulk_sd, series = sump_false_pressure_stats(run_dir, dt=dt, t_lo=0.01, t_hi=0.05)
    g = rec.get("wall_map_guard", {})
    uses_by_group = [int(t["uses"]) for t in g.get("totals", [])]
    nf = int(rec.get("initial_particles", 1))
    ever = int(g.get("liquid_particles_ever_put_back", 0))
    ever_pct = ever / max(nf, 1) * 100.0
    ex_rows = rec.get("excluded", [])
    excluded = len(ex_rows)
    if rec.get("ledger") and "excluded" in rec["ledger"]:
        excluded = int(rec["ledger"]["excluded"])

    spreads, clumps = bath_spread_and_clumps_4mm(run_dir, dp=0.004, t_lo=0.10)
    worst_sp = max(v for _, v in spreads) if spreads else None
    last_sp = spreads[-1][1] if spreads else None
    mean_cl = float(np.mean([v for _, v in clumps])) if clumps else None
    last_cl = clumps[-1][1] if clumps else None

    dcols = rec.get("disk_columns", [])
    drows = rec.get("disk", [])
    tq_vals = []
    if drows and "t_s" in dcols:
        ti = dcols.index("t_s")
        tqi = next((i for i, c in enumerate(dcols) if "torque" in c or "mz" in c), None)
        if tqi is not None:
            tq_vals = [abs(float(r[tqi])) for r in drows if float(r[ti]) >= 0.10 - 1e-6]
    mean_tq = float(np.mean(tq_vals)) if tq_vals else None

    checks = {
        "scatter_lt_124_pa": bool(sd is not None and sd < 124.0),
        "zero_runaways": bool(excluded == 0),
        "torque_in_010_020_nm": bool(mean_tq is not None and 0.10 <= mean_tq <= 0.20),
        "late_bath_spread_lt_05_pct": bool(last_sp is not None and last_sp < 0.5),
        "ever_put_back_lt_0161_pct": bool(ever_pct < 0.161),
    }

    return {
        "tag": tag,
        "density_reset_interval_steps": interval,
        "density_reset_relaxation": beta,
        "sump_10_50ms_mean_pa": round(mn, 2) if mn is not None else None,
        "sump_10_50ms_std_pa": round(sd, 2) if sd is not None else None,
        "sump_10_50ms_bulk_z_std_pa": round(bulk_sd, 2) if bulk_sd is not None else None,
        "pressure_series": series,
        "guard_uses_by_group": uses_by_group,
        "guard_uses_total": int(g.get("uses", 0)),
        "guard_uses_per_step_pct": round(float(g.get("share_of_liquid_per_step", 0.0)) * 100.0, 5),
        "guard_ever_put_back": ever,
        "guard_ever_put_back_pct": round(ever_pct, 4),
        "excluded_runaways": excluded,
        "bath_spread_worst_pct": round(worst_sp, 4) if worst_sp is not None else None,
        "bath_spread_last_pct": round(last_sp, 4) if last_sp is not None else None,
        "clumps_mean_pct": round(mean_cl, 3) if mean_cl is not None else None,
        "clumps_last_pct": round(last_cl, 3) if last_cl is not None else None,
        "torque_nm": round(mean_tq, 4) if mean_tq is not None else None,
        "wall_time_s": round(float(rec.get("elapsed_s", 0.0)), 3),
        "device_memory_mib": rec.get("device_memory_mib"),
        "checks": checks,
        "gate_pass": all(checks.values()),
    }


def rank_stage1_passing(s1: dict) -> list[str]:
    """Rank passing Stage 1 candidates by lowest guard_ever_put_back_pct,
    breaking ties within 0.01 % by lowest sump_10_50ms_std_pa (RULES.md)."""
    passing = [k for k, v in s1.items() if v["gate_pass"]]

    def better(a: str, b: str) -> bool:
        ea, eb = s1[a]["guard_ever_put_back_pct"], s1[b]["guard_ever_put_back_pct"]
        if abs(ea - eb) <= 0.01:
            return s1[a]["sump_10_50ms_std_pa"] < s1[b]["sump_10_50ms_std_pa"]
        return ea < eb

    # Simple insertion sort using pairwise comparator per tie-break rule
    ranked: list[str] = []
    for k in passing:
        placed = False
        for i, cur in enumerate(ranked):
            if better(k, cur):
                ranked.insert(i, k)
                placed = True
                break
        if not placed:
            ranked.append(k)
    return ranked


def load_canonical_m101_analyse_splash(raw_dir: pathlib.Path):
    code101 = (root / "validation/runs/M1-101/analyse.py").read_text()
    ns = {"__file__": str(root / "validation/runs/M1-101/analyse.py")}
    keep_argv = sys.argv
    sys.argv = ["analyse.py", str(raw_dir)]
    try:
        exec(code101.split("\ndef main():")[0], ns)
    finally:
        sys.argv = keep_argv
    return ns["analyse_splash"]


def load_m1084_check():
    spec = importlib.util.spec_from_file_location("m1084_check", root / "validation/runs/M1-084/check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def analyse_m1084_removal(run_dir: pathlib.Path, m84) -> dict:
    rec = load_json(run_dir / "record.json")
    r = m84.read(rec)
    figs = m84.figures(r)
    ref = load_json(root / "validation/runs/M1-084/reference_2mm.json")
    dt = float(rec["dt_s"])
    ex_rows = rec.get("excluded", [])
    removed_030s = sum(1 for row in ex_rows if float(row[0]) * dt <= 0.30 + 1e-6)
    verdict_030s = m84.word(int(ref["removed_particles"]), int(removed_030s))
    return {
        "from_s": round(float(figs["from_s"]), 6),
        "to_s": round(float(figs["to_s"]), 6),
        "removed_particles_full": int(r["removed_particles"]),
        "collected_particles_full": int(r["collected_particles"]),
        "removed_kg_full": round(float(figs["removed_kg"]), 8),
        "collected_kg_full": round(float(figs["collected_kg"]), 6),
        "removed_over_collected_full": round(float(figs["removed_over_collected"]), 8) if figs["removed_over_collected"] is not None else None,
        "removed_particles_030s": int(removed_030s),
        "reference_2mm_030s_removed": int(ref["removed_particles"]),
        "verdict_030s_vs_m1081_ref": verdict_030s,
        "pass": bool(verdict_030s != m84.WORSE),
    }


def extract_m1_035_gates(c1s: dict) -> dict:
    grd = c1s["guard"]
    bath_worst_pct = round(float(c1s["bath"]["spread_worst"]) * 100.0, 4)
    clumps_max_pct = round(max(float(c1s["clumps_mean_pct"]), float(c1s["clumps_last_pct"])), 4)
    return {
        "bath_spread_worst_pct": {"value": bath_worst_pct, "limit": 2.0, "pass": bool(bath_worst_pct <= 2.0)},
        "guard_growth_ratio": {
            "value": float(grd["growth_080_100_vs_040_060"]),
            "limit": 1.20,
            "pass": bool(grd["met"]["growth"]),
        },
        "guard_ever_put_back_pct": {
            "value": float(grd["ever_put_back_pct"]),
            "limit": 1.0,
            "pass": bool(grd["met"]["ever_put_back"]),
        },
        "guard_uses_per_step_pct": {
            "value": float(grd["uses_per_step_pct"]),
            "limit": 0.10,
            "pass": bool(grd["met"]["uses_per_step"]),
        },
        "guard_impulse_pct": {
            "value": float(grd["impulse_pct"]),
            "limit": 1.0,
            "pass": bool(grd["met"]["impulse"]),
        },
        "solid_wall_max_dp": {
            "value": float(c1s["solid_wall_max_dp"]),
            "limit": 0.50,
            "pass": bool(c1s["splash_met"]["solid_wall_le_0.5_dp"]),
        },
        "clumps_near_disk_max_pct": {
            "value": clumps_max_pct,
            "limit": 5.0,
            "pass": bool(c1s["splash_met"]["clumps_near_the_disk"]),
        },
        "excluded_runaways_pct": {
            "value": float(c1s["excluded_pct"]),
            "limit": 1.0,
            "pass": bool(c1s["splash_met"]["oil_excluded"]),
        },
    }


def compute_raw_sha256(raw_dir: pathlib.Path) -> list[str]:
    lines = []
    for p in sorted(raw_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(raw_dir)
        if rel.parts[0] in ("watch", "watch109"):
            continue
        if p.suffix == ".log":
            continue
        h = hashlib.sha256()
        with p.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        lines.append(f"{h.hexdigest()}  {rel.as_posix()}")
    return lines


def make_plot(summary: dict, out_png: pathlib.Path) -> None:
    plt.rcParams.update({
        "font.size": 9.3,
        "axes.titlesize": 9.8,
        "axes.labelsize": 9.0,
        "legend.fontsize": 7.6,
    })
    fig, axes = plt.subplots(2, 2, figsize=(12.6, 8.8), dpi=140)

    # Panel (a): Stage 1 4 mm sweep (scatter + ever_put_back vs M1-108)
    ax = axes[0, 0]
    s1 = summary["stage1"]
    s1_keys = [name for name, _, _, _ in STAGE1_CANDIDATES]
    labels = ["M1-108\n@20\nb=0.10"] + [f"@{s1[k]['density_reset_interval_steps']}\nb={s1[k]['density_reset_relaxation']:.2f}" for k in s1_keys]
    scatters = [124.24] + [s1[k]["sump_10_50ms_std_pa"] for k in s1_keys]
    evers = [0.161] + [s1[k]["guard_ever_put_back_pct"] for k in s1_keys]
    x = np.arange(len(labels))
    w = 0.36
    b1 = ax.bar(x - w / 2, scatters, width=w, color=["#95a5a6"] + ["#27ae60" if s1[k]["gate_pass"] else "#c0392b" for k in s1_keys], label="10–50 ms scatter [Pa]")
    ax.axhline(124.0, color="#1e8449", ls="--", lw=1.0, label="scatter gate (< 124 Pa)")
    ax.set_ylabel("10–50 ms sump scatter [Pa]")
    ax.set_ylim(0, max(scatters) * 1.25)
    for b, v in zip(b1, scatters):
        ax.text(b.get_x() + b.get_width() / 2, v + 2.5, f"{v:.1f}", ha="center", va="bottom", fontsize=7.4)
    ax2 = ax.twinx()
    b2 = ax2.bar(x + w / 2, evers, width=w, color=["#bdc3c7"] + ["#2980b9" if s1[k]["checks"]["ever_put_back_lt_0161_pct"] else "#e67e22" for k in s1_keys], alpha=0.85, label="guard ever [%]")
    ax2.axhline(0.161, color="#2980b9", ls=":", lw=1.1, label="ever gate (< 0.161%)")
    ax2.set_ylabel("Guard ever put back [%]")
    ax2.set_ylim(0, max(max(evers) * 1.35, 0.22))
    for b, v in zip(b2, evers):
        ax2.text(b.get_x() + b.get_width() / 2, v + 0.004, f"{v:.3f}", ha="center", va="bottom", fontsize=7.2)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=7.6)
    ax.set_title("(a) Stage 1 4 mm sweep: scatter & guard ever put back vs M1-108")
    ax.grid(axis="y", alpha=0.25)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper right", fontsize=6.9)

    # Panel (b): Stage 2 1.0 s bath spread trajectory (M1-101, M1-108, M1-109 candidates)
    ax = axes[0, 1]
    m101 = load_json(root / "validation/runs/M1-101/summary.json")
    m108 = load_json(root / "validation/runs/M1-108/summary.json")
    b101 = np.array(m101["track_a"]["splash_2mm_sym_1s"]["bath_series"], float)
    b108 = np.array(m108["stage2"]["splash_2mm_cure_1s"]["bath_series"], float)
    ax.plot(b101[:, 0], b101[:, 1], "--", color="#c0392b", lw=1.4, label="M1-101 no reset (worst 3.01%)")
    ax.plot(b108[:, 0], b108[:, 1], ":", color="#7f8c8d", lw=1.6, label="M1-108 @20 b=0.10 (worst 0.622%)")
    cand_colors = ["#27ae60", "#2980b9"]
    for idx, cname in enumerate(summary["stage2_candidates"]):
        c = summary["stage2"][cname]
        bser = np.array(c["bath_series"], float)
        lbl = f"M1-109 {c['tag']} (worst {c['bath']['spread_worst']*100:.3f}%)"
        ax.plot(bser[:, 0], bser[:, 1], "-", color=cand_colors[idx % len(cand_colors)], lw=2.1, label=lbl)
    ax.axhline(2.0, color="#2c3e50", ls="--", lw=1.1, label="M1-035 limit (<= 2.0%)")
    ax.set_xlabel("Time [s]")
    ax.set_ylabel("Bath density spread (p95 - p5)/rho0 [%]")
    ax.set_title("(b) 1.0 s 2 mm splash bath spread trajectory")
    ax.set_ylim(0, 3.4)
    ax.grid(alpha=0.3)
    ax.legend(loc="upper left", fontsize=7.2)

    # Panel (c): Stage 2 1.0 s guard rate by 100 ms window
    ax = axes[1, 0]
    w101 = m101["track_a"]["splash_2mm_sym_1s"]["guard"]["by_100ms"]
    w108 = m108["stage2"]["splash_2mm_cure_1s"]["guard"]["by_100ms"]
    ax.plot([0.05 + 0.1 * i for i in range(len(w101))], [w["share_pct"] for w in w101], "o--", color="#c0392b", lw=1.3, ms=3.5, label="M1-101 no reset (1.294x)")
    ax.plot([0.05 + 0.1 * i for i in range(len(w108))], [w["share_pct"] for w in w108], "s:", color="#7f8c8d", lw=1.5, ms=3.5, label="M1-108 @20 b=0.10 (1.068x, ever 1.055%)")
    for idx, cname in enumerate(summary["stage2_candidates"]):
        c = summary["stage2"][cname]
        wc = c["guard"]["by_100ms"]
        ax.plot(
            [0.05 + 0.1 * i for i in range(len(wc))],
            [w["share_pct"] for w in wc],
            "o-",
            color=cand_colors[idx % len(cand_colors)],
            lw=2.0,
            ms=4.2,
            label=f"M1-109 {c['tag']} ({c['guard']['growth_080_100_vs_040_060']:.3f}x, ever {c['guard']['ever_put_back_pct']:.3f}%)",
        )
    ax.set_xlabel("Time [s]")
    ax.set_ylabel("Guard uses per step [% of liquid]")
    ax.set_title("(c) 1.0 s guard rate by 100 ms window (spin-up + late growth)")
    ax.grid(alpha=0.3)
    ax.legend(loc="upper left", fontsize=7.1)

    # Panel (d): All 8 M1-035 1.0 s gates for winning Stage 2 candidate vs M1-108
    ax = axes[1, 1]
    win_key = summary["stage2_winner"]
    g8 = summary["stage2_gates"][win_key]
    g108 = m108["m1_035_1s_gates"]
    gnames = [
        "Bath\nspread", "Guard\ngrowth", "Guard\never", "Guard\n/step",
        "Guard\nimpulse", "Solid\ndepth", "Clumps\nnear disk", "Runaways",
    ]
    gkeys = [
        ("bath_spread_worst_pct", 2.0),
        ("guard_growth_ratio", 1.20),
        ("guard_ever_put_back_pct", 1.0),
        ("guard_uses_per_step_pct", 0.10),
        ("guard_impulse_pct", 1.0),
        ("solid_wall_max_dp", 0.50),
        ("clumps_near_disk_max_pct", 5.0),
        ("excluded_runaways_pct", 1.0),
    ]
    r108 = [g108[k]["value"] / lim for k, lim in gkeys]
    r109 = [g8[k]["value"] / lim for k, lim in gkeys]
    passes = [g8[k]["pass"] for k, _ in gkeys]
    xg = np.arange(len(gnames))
    ax.bar(xg - 0.19, r108, width=0.36, color="#bdc3c7", label="M1-108 @20 b=0.10 (7/8)")
    gb = ax.bar(xg + 0.19, r109, width=0.36, color=["#27ae60" if p else "#c0392b" for p in passes], label=f"M1-109 {summary['stage2'][win_key]['tag']} ({sum(passes)}/8)")
    ax.axhline(1.0, color="#2c3e50", ls="--", lw=1.2, label="M1-035 limit (1.0x)")
    for b, rv in zip(gb, r109):
        ax.text(b.get_x() + b.get_width() / 2, rv + 0.025, f"{rv:.2f}x", ha="center", va="bottom", fontsize=7.2)
    ax.set_xticks(xg)
    ax.set_xticklabels(gnames, fontsize=7.4)
    ax.set_ylabel("Measured / Limit (<= 1.0 PASS)")
    ax.set_ylim(0, max(max(r108 + r109) * 1.22, 1.3))
    ax.set_title(f"(d) M1-035 1.0 s gates: {sum(passes)}/8 PASS ({summary['stage2'][win_key]['tag']})")
    ax.grid(axis="y", alpha=0.3)
    ax.legend(loc="upper right", fontsize=7.2)

    n_pass = sum(passes)
    fig.suptitle(
        f"M1-109 Validation: Gentler Density-Reset Cadence/Relaxation ({n_pass}/8 M1-035 1.0 s Gates Pass; {summary['total_active_gpu_time_h']:.2f} h GPU)",
        fontsize=11.0, fontweight="bold",
    )
    fig.tight_layout(rect=[0, 0, 1, 0.95])
    fig.savefig(out_png, dpi=140, metadata={"CreationDate": None})
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("raw_dir")
    ap.add_argument("--stage1-only", action="store_true")
    args = ap.parse_args()
    raw = pathlib.Path(args.raw_dir).resolve()

    s1 = {}
    for name, tag, iv, beta in STAGE1_CANDIDATES:
        s1[name] = analyse_stage1_4mm(raw / name, tag, iv, beta)

    ranked = rank_stage1_passing(s1)
    s1_any_pass = len(ranked) > 0
    selected = ranked[:2]

    if args.stage1_only:
        out = {
            "stage1": s1,
            "stage1_any_pass": s1_any_pass,
            "stage1_ranked_passing": ranked,
            "stage2_selected": selected,
            "stage1_gpu_time_s": round(sum(v["wall_time_s"] for v in s1.values()), 2),
        }
        print(json.dumps(out, indent=2, sort_keys=True))
        return

    analyse_splash = load_canonical_m101_analyse_splash(raw)
    m84 = load_m1084_check()

    s2 = {}
    s2_gates = {}
    s2_removal = {}
    s2_cands = []
    for idx, s1_name in enumerate(selected, start=1):
        cand_key = f"splash_2mm_1s_cand{idx}"
        if not (raw / cand_key / "record.json").exists():
            continue
        res = analyse_splash(cand_key, size="2mm", long_1s=True)
        res["tag"] = s1[s1_name]["tag"]
        res["stage1_source"] = s1_name
        res["density_reset_interval_steps"] = s1[s1_name]["density_reset_interval_steps"]
        res["density_reset_relaxation"] = s1[s1_name]["density_reset_relaxation"]
        s2[cand_key] = res
        s2_gates[cand_key] = extract_m1_035_gates(res)
        s2_removal[cand_key] = analyse_m1084_removal(raw / cand_key, m84)
        s2_cands.append(cand_key)

    # Pick Stage 2 winner: highest gate count, tie-break by lowest guard_ever_put_back_pct
    def s2_sort_key(k: str):
        n_p = sum(1 for v in s2_gates[k].values() if v["pass"])
        ever = s2_gates[k]["guard_ever_put_back_pct"]["value"]
        return (-n_p, ever)

    win_key = min(s2_cands, key=s2_sort_key)
    win_gates = s2_gates[win_key]
    win_n_pass = sum(1 for v in win_gates.values() if v["pass"])

    ring_rec = raw / "ring_2mm_win/record.json"
    ring_res = analyse_ring(ring_rec) if ring_rec.exists() else None

    s1_gpu_s = sum(v["wall_time_s"] for v in s1.values())
    s2_gpu_s = sum(float(s2[k]["elapsed_s"]) for k in s2_cands) + (float(ring_res["wall_time_s"]) if ring_res else 0.0)
    total_gpu_s = s1_gpu_s + s2_gpu_s

    summary = {
        "item": "M1-109",
        "round": "R26",
        "assignment": "A39",
        "code_revision": "a4b1eb3",
        "rules_revision": "1ee4fd2",
        "stage1": s1,
        "stage1_any_pass": s1_any_pass,
        "stage1_ranked_passing": ranked,
        "stage2_selected_from_stage1": selected,
        "stage2_skipped": False,
        "stage2_candidates": s2_cands,
        "stage2": s2,
        "stage2_gates": s2_gates,
        "stage2_m1_084_removal": s2_removal,
        "stage2_winner": win_key,
        "stage2_winner_config": {
            "tag": s2[win_key]["tag"],
            "density_reset_interval_steps": s2[win_key]["density_reset_interval_steps"],
            "density_reset_relaxation": s2[win_key]["density_reset_relaxation"],
        },
        "m1_035_1s_gates": win_gates,
        "m1_035_1s_gates_passed": win_n_pass,
        "m1_035_1s_gates_total": 8,
        "m1_035_1s_all_pass": bool(win_n_pass == 8 and s2[win_key]["all_required_pass"] and s2_removal[win_key]["pass"]),
        "ring_2mm_win": ring_res,
        "stage1_gpu_time_s": round(s1_gpu_s, 2),
        "stage2_gpu_time_s": round(s2_gpu_s, 2),
        "total_active_gpu_time_s": round(total_gpu_s, 2),
        "total_active_gpu_time_h": round(total_gpu_s / 3600.0, 4),
        "device_time_cap_h": 8.0,
    }

    (here / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    sha_lines = compute_raw_sha256(raw)
    (here / "raw_sha256.txt").write_text("\n".join(sha_lines) + "\n")
    make_plot(summary, here / "results.png")
    print(
        f"Wrote summary.json, raw_sha256.txt ({len(sha_lines)} files), results.png | "
        f"Winner={win_key} ({s2[win_key]['tag']}) | M1-035 1.0s={win_n_pass}/8 | "
        f"Ring D_14ms={ring_res['D_14ms'] if ring_res else None} | "
        f"GPU={summary['total_active_gpu_time_h']:.3f} h"
    )


if __name__ == "__main__":
    main()
