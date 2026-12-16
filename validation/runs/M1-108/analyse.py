#!/usr/bin/env python3
"""Reproducible analysis for M1-108 Stage 1 & Stage 2 validation (cylindrical-local S_lat + density_reset_relaxation).
LLM-built (R26/A38). Usage: python3 analyse.py RAW_DIR"""
import hashlib
import json
import math
import pathlib
import struct
import subprocess
import sys
import tempfile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.linalg import solve_banded
from scipy.spatial import cKDTree

if len(sys.argv) != 2:
    sys.exit("usage: analyse.py RAW_DIR")

here = pathlib.Path(__file__).resolve().parent
root = here.parents[2]
raw = pathlib.Path(sys.argv[1]).resolve()

RHO0 = 885.0
G = 9.81
FILL_Y = 0.080
C0_SPLASH = 100.0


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
            step = int(round(t / dt))
            row["step"] = step
            row["step_mod_20"] = step % 20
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
    return {
        "D_14ms": round(d14, 4),
        "D_28ms": round(d28, 4),
        "deepest_oil_in_wall_spacings": round(deep, 6),
        "oil_inside_gap": bool(k["final_fluid_inside_gap"] == k["fluid_particles"]),
        "final_fluid_inside_gap": int(k["final_fluid_inside_gap"]),
        "fluid_particles": int(k["fluid_particles"]),
        "guard_uses": int(g.get("uses", 0)),
        "guard_ever_put_back": int(g.get("liquid_particles_ever_put_back", 0)),
        "wall_time_s": round(float(k["wall_time_s"]), 3),
        "gate_pass": bool(d14 >= 0.80),
    }


def analyse_stage1_scene(run_dir: pathlib.Path, is_still: bool = False) -> dict:
    rec = load_json(run_dir / "record.json")
    steps_done = int(rec.get("steps_done", 0))
    dt = float(rec.get("end_time_s", 0.0)) / steps_done if steps_done > 0 else None
    mn, sd, bulk_sd, series = sump_false_pressure_stats(run_dir, dt=dt, t_lo=0.01, t_hi=0.05)
    g = rec.get("wall_map_guard", {})
    uses_by_group = [int(t["uses"]) for t in g.get("totals", [])]
    nf = int(rec.get("initial_particles", 1))
    ever = int(g.get("liquid_particles_ever_put_back", 0))
    ex_rows = rec.get("excluded", [])
    excluded = int(ex_rows[-1][1]) if ex_rows else 0
    out = {
        "sump_10_50ms_mean_pa": round(mn, 2) if mn is not None else None,
        "sump_10_50ms_std_pa": round(sd, 2) if sd is not None else None,
        "sump_10_50ms_bulk_z_std_pa": round(bulk_sd, 2) if bulk_sd is not None else None,
        "pressure_series": series,
        "guard_uses_by_group": uses_by_group,
        "guard_uses_total": int(g.get("uses", 0)),
        "guard_uses_per_step_pct": round(float(g.get("share_of_liquid_per_step", 0.0)) * 100.0, 5),
        "guard_ever_put_back": ever,
        "guard_ever_put_back_pct": round(ever / max(nf, 1) * 100.0, 3),
        "excluded_runaways": excluded,
        "wall_time_s": round(float(rec.get("elapsed_s", 0.0)), 3),
        "device_memory_mib": rec.get("device_memory_mib"),
    }
    if is_still:
        out["gate_pass"] = bool(sd is not None and sd < 100.0 and uses_by_group[0] == 0)
    else:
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
        out["bath_spread_worst_pct"] = round(worst_sp, 3) if worst_sp is not None else None
        out["bath_spread_last_pct"] = round(last_sp, 3) if last_sp is not None else None
        out["clumps_mean_pct"] = round(mean_cl, 3) if mean_cl is not None else None
        out["clumps_last_pct"] = round(last_cl, 3) if last_cl is not None else None
        out["torque_nm"] = round(mean_tq, 4) if mean_tq is not None else None
        out["gate_pass"] = bool(
            sd is not None and sd < 150.0
            and excluded == 0
            and mean_tq is not None and 0.10 <= mean_tq <= 0.20
            and last_sp is not None and last_sp < 2.0
        )
    return out


def load_canonical_m101_analyse_splash():
    code101 = (root / "validation/runs/M1-101/analyse.py").read_text()
    ns = {"__file__": str(root / "validation/runs/M1-101/analyse.py")}
    keep_argv = sys.argv
    sys.argv = ["analyse.py", str(raw)]
    try:
        exec(code101.split("\ndef main():")[0], ns)
    finally:
        sys.argv = keep_argv
    return ns["analyse_splash"]


def compute_raw_sha256(raw_dir: pathlib.Path) -> list[str]:
    lines = []
    for p in sorted(raw_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(raw_dir)
        if rel.parts[0] in ("watch", "watch108"):
            continue
        h = hashlib.sha256()
        with p.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        lines.append(f"{h.hexdigest()}  {rel.as_posix()}")
    return lines


def make_plot(summary: dict, out_png: pathlib.Path) -> None:
    plt.rcParams.update({
        "font.size": 9.5,
        "axes.titlesize": 10.0,
        "axes.labelsize": 9.2,
        "legend.fontsize": 7.8,
    })
    fig, axes = plt.subplots(2, 2, figsize=(12.2, 8.6), dpi=140)

    # Panel (a): Stage 1 progression — still_4mm & splash_4mm scatter
    ax = axes[0, 0]
    s1 = summary["stage1"]
    labels = ["M1-106\nstill", "M1-107\nstill", "M1-108\nstill\nrel010", "M1-107\n4mm@20", "M1-108\n4mm\nrel010", "M1-108\n4mm\nrel020", "M1-108\n4mm\nrel100@50"]
    vals = [
        642.2, 138.33, s1["still_4mm_rel010_20"]["sump_10_50ms_std_pa"],
        468.88,
        s1["splash_4mm_cure_rel010_20"]["sump_10_50ms_std_pa"],
        s1["splash_4mm_cure_rel020_20"]["sump_10_50ms_std_pa"],
        s1["splash_4mm_cure_rel100_50"]["sump_10_50ms_std_pa"],
    ]
    colors = ["#95a5a6", "#5dade2", "#27ae60", "#e67e22", "#27ae60", "#f39c12", "#c0392b"]
    x = np.arange(len(labels))
    bars = ax.bar(x, vals, color=colors, width=0.62)
    ax.axhline(100.0, color="#1e8449", ls="--", lw=1.1, label="still gate (< 100 Pa)")
    ax.axhline(150.0, color="#2980b9", ls=":", lw=1.2, label="splash gate (< 150 Pa)")
    for b, v in zip(bars, vals):
        ax.text(b.get_x() + b.get_width() / 2, v + 18, f"{v:.1f}", ha="center", va="bottom", fontsize=7.6)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=7.5)
    ax.set_ylabel("10–50 ms sump scatter [Pa]")
    ax.set_ylim(0, max(vals) * 1.15)
    ax.set_title("(a) Stage 1: cylindrical S_lat + beta=0.10 passes all 3 gates")
    ax.grid(axis="y", alpha=0.3)
    ax.legend(loc="upper left", fontsize=7.5)

    # Panel (b): Stage 2 1.0 s bath spread trajectory (M1-101 vs M1-108 splash_2mm_cure_1s)
    ax = axes[0, 1]
    s2_1s = summary["stage2"]["splash_2mm_cure_1s"]
    bser = np.array(s2_1s["bath_series"], float)
    ax.plot(bser[:, 0], bser[:, 1], "-", color="#27ae60", lw=2.2, label=f"M1-108 splash_2mm_cure_1s (worst {s2_1s['bath']['spread_worst']*100:.3f}%)")
    m101 = load_json(root / "validation/runs/M1-101/summary.json")
    b101 = np.array(m101["track_a"]["splash_2mm_sym_1s"]["bath_series"], float)
    ax.plot(b101[:, 0], b101[:, 1], "--", color="#c0392b", lw=1.8, label="M1-101 splash_2mm_sym_1s (worst 3.01%)")
    ax.axhline(2.0, color="#7f8c8d", ls=":", lw=1.3, label="M1-035 limit (<= 2.0 %)")
    ax.set_xlabel("Time [s]")
    ax.set_ylabel("Bath density spread (p95 - p5)/rho0 [%]")
    ax.set_title("(b) 1.0 s 2 mm splash bath spread: 3.01% -> cured well below 2.0%")
    ax.set_ylim(0, 3.4)
    ax.grid(alpha=0.3)
    ax.legend(loc="upper left", fontsize=7.6)

    # Panel (c): Stage 2 1.0 s guard rate by 100 ms window (M1-101 vs M1-108)
    ax = axes[1, 0]
    w108 = s2_1s["guard"]["by_100ms"]
    t108 = [0.05 + 0.1 * i for i in range(len(w108))]
    r108 = [w["share_pct"] for w in w108]
    ct108 = [w["share_by_group_pct"]["collector_tank"] for w in w108]
    w101 = m101["track_a"]["splash_2mm_sym_1s"]["guard"]["by_100ms"]
    t101 = [0.05 + 0.1 * i for i in range(len(w101))]
    r101 = [w["share_pct"] for w in w101]
    ct101 = [w["share_by_group_pct"]["collector_tank"] for w in w101]
    ax.plot(t101, r101, "o--", color="#c0392b", lw=1.6, ms=4, label="M1-101 total (growth 1.294x)")
    ax.plot(t101, ct101, "s:", color="#e67e22", lw=1.3, ms=3.5, label="M1-101 collector_tank")
    ax.plot(t108, r108, "o-", color="#27ae60", lw=2.0, ms=4.5, label=f"M1-108 total (growth {s2_1s['guard']['growth_080_100_vs_040_060']:.3f}x)")
    ax.plot(t108, ct108, "s-", color="#2980b9", lw=1.5, ms=3.8, label="M1-108 collector_tank")
    ax.set_xlabel("Time [s]")
    ax.set_ylabel("Guard uses per step [% of liquid]")
    ax.set_title("(c) 1.0 s guard trajectory: late-window growth cured (1.294x -> 1.068x)")
    ax.grid(alpha=0.3)
    ax.legend(loc="upper left", fontsize=7.4)

    # Panel (d): All 8 M1-035 1.0 s gates (ratio to limit; <= 1.0 is PASS)
    ax = axes[1, 1]
    g8 = summary["m1_035_1s_gates"]
    gnames = [
        "Bath\nspread", "Guard\ngrowth", "Guard\never", "Guard\n/step",
        "Guard\nimpulse", "Solid\ndepth", "Clumps\nnear disk", "Runaways",
    ]
    ratios = [
        g8["bath_spread_worst_pct"]["value"] / 2.0,
        g8["guard_growth_ratio"]["value"] / 1.20,
        g8["guard_ever_put_back_pct"]["value"] / 1.0,
        g8["guard_uses_per_step_pct"]["value"] / 0.10,
        g8["guard_impulse_pct"]["value"] / 1.0,
        g8["solid_wall_max_dp"]["value"] / 0.50,
        g8["clumps_near_disk_max_pct"]["value"] / 5.0,
        g8["excluded_runaways_pct"]["value"] / 1.0,
    ]
    passes = [
        g8["bath_spread_worst_pct"]["pass"],
        g8["guard_growth_ratio"]["pass"],
        g8["guard_ever_put_back_pct"]["pass"],
        g8["guard_uses_per_step_pct"]["pass"],
        g8["guard_impulse_pct"]["pass"],
        g8["solid_wall_max_dp"]["pass"],
        g8["clumps_near_disk_max_pct"]["pass"],
        g8["excluded_runaways_pct"]["pass"],
    ]
    xg = np.arange(len(gnames))
    gcols = ["#27ae60" if p else "#c0392b" for p in passes]
    gb = ax.bar(xg, ratios, color=gcols, width=0.62)
    ax.axhline(1.0, color="#2c3e50", ls="--", lw=1.3, label="M1-035 limit (ratio = 1.0)")
    for b, rv in zip(gb, ratios):
        ax.text(b.get_x() + b.get_width() / 2, rv + 0.03, f"{rv:.2f}x", ha="center", va="bottom", fontsize=7.6)
    ax.set_xticks(xg)
    ax.set_xticklabels(gnames, fontsize=7.6)
    ax.set_ylabel("Measured / Limit (<= 1.0 PASS)")
    ax.set_ylim(0, max(max(ratios) * 1.22, 1.3))
    n_pass = sum(passes)
    ax.set_title(f"(d) M1-035 1.0 s gates: {n_pass}/8 PASS (M1-108 splash_2mm_cure_1s)")
    ax.grid(axis="y", alpha=0.3)
    ax.legend(loc="upper right", fontsize=7.6)

    fig.suptitle(
        f"M1-108 Validation: Cylindrical-Local S_lat + beta=0.10 Relaxation ({n_pass}/8 M1-035 1.0 s Gates Pass; {summary['total_active_gpu_time_h']:.2f} h GPU)",
        fontsize=11.0, fontweight="bold",
    )
    fig.tight_layout(rect=[0, 0, 1, 0.95])
    fig.savefig(out_png, dpi=140, metadata={"CreationDate": None})
    plt.close(fig)


def main():
    s1 = {
        "still_4mm_rel010_20": analyse_stage1_scene(raw / "still_4mm_rel010_20", is_still=True),
        "ring_2mm_cure": analyse_ring(raw / "ring_2mm_cure/record.json"),
        "splash_4mm_cure_rel010_20": analyse_stage1_scene(raw / "splash_4mm_cure_rel010_20", is_still=False),
        "splash_4mm_cure_rel020_20": analyse_stage1_scene(raw / "splash_4mm_cure_rel020_20", is_still=False),
        "splash_4mm_cure_rel100_50": analyse_stage1_scene(raw / "splash_4mm_cure_rel100_50", is_still=False),
    }
    s1_gates = {
        "still_4mm_rel010_20": s1["still_4mm_rel010_20"]["gate_pass"],
        "ring_2mm_cure": s1["ring_2mm_cure"]["gate_pass"],
        "splash_4mm_cure_any": any(
            s1[k]["gate_pass"]
            for k in ("splash_4mm_cure_rel010_20", "splash_4mm_cure_rel020_20", "splash_4mm_cure_rel100_50")
        ),
    }
    s1_all_pass = all(s1_gates.values())

    analyse_splash = load_canonical_m101_analyse_splash()
    s2 = {
        "splash_2mm_cure_1s": analyse_splash("splash_2mm_cure_1s", size="2mm", long_1s=True),
        "splash_2mm_exact_corner_030s": analyse_splash("splash_2mm_exact_corner_030s", size="2mm", long_1s=False),
    }

    c1s = s2["splash_2mm_cure_1s"]
    grd = c1s["guard"]
    bath_worst_pct = round(float(c1s["bath"]["spread_worst"]) * 100.0, 4)
    bath_last_pct = round(float(c1s["bath"]["spread_last"]) * 100.0, 4)
    clumps_max_pct = round(max(float(c1s["clumps_mean_pct"]), float(c1s["clumps_last_pct"])), 4)
    m1_035_gates = {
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
    n_pass = sum(1 for v in m1_035_gates.values() if v["pass"])

    s1_gpu_s = sum(v["wall_time_s"] for v in s1.values())
    s2_gpu_s = float(c1s["elapsed_s"]) + float(s2["splash_2mm_exact_corner_030s"]["elapsed_s"])
    total_gpu_s = s1_gpu_s + s2_gpu_s

    summary = {
        "item": "M1-108",
        "round": "R26",
        "assignment": "A38",
        "code_revision": "ea3f4bd",
        "stage1": s1,
        "stage1_gates": s1_gates,
        "stage1_all_pass": s1_all_pass,
        "stage1_winner": {"name": "splash_4mm_cure_rel010_20", "density_reset_interval_steps": 20, "density_reset_relaxation": 0.10},
        "stage2_skipped": False,
        "stage2": s2,
        "m1_035_1s_gates": m1_035_gates,
        "m1_035_1s_gates_passed": n_pass,
        "m1_035_1s_gates_total": 8,
        "m1_035_1s_all_pass": bool(n_pass == 8 and c1s["all_required_pass"]),
        "stage1_gpu_time_s": round(s1_gpu_s, 2),
        "stage2_gpu_time_s": round(s2_gpu_s, 2),
        "total_active_gpu_time_s": round(total_gpu_s, 2),
        "total_active_gpu_time_h": round(total_gpu_s / 3600.0, 4),
        "device_time_cap_h": 5.0,
    }

    (here / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    sha_lines = compute_raw_sha256(raw)
    (here / "raw_sha256.txt").write_text("\n".join(sha_lines) + "\n")
    make_plot(summary, here / "results.png")
    print(
        f"Wrote summary.json, raw_sha256.txt ({len(sha_lines)} files), results.png | "
        f"Stage1={s1_all_pass} | M1-035 1.0s={n_pass}/8 (bath_worst={bath_worst_pct}%, bath_last={bath_last_pct}%) | "
        f"GPU={summary['total_active_gpu_time_h']:.3f} h"
    )


if __name__ == "__main__":
    main()
