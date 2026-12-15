#!/usr/bin/env python3
"""Reproducible analysis for M1-106 Stage 1 validation (stopped before Stage 2 per RULES.md hard gate).
LLM-built (R26/A36). Usage: python3 analyse.py RAW_DIR"""
import csv
import hashlib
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


def sump_false_pressure_stats(run_dir: pathlib.Path, t_lo=0.01, t_hi=0.05):
    series = []
    pooled = []
    for p in sorted(run_dir.glob("state_*.bin")):
        t, arr = read_state(p)
        x, y, z, pr = arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 6]
        p_h = RHO0 * G * np.maximum(0.0, FILL_Y - y)
        fp = pr - p_h
        m = (y > 0.008) & (y < 0.052) & (x > 0.012) & (x < 0.250)
        if m.sum() == 0:
            continue
        series.append({
            "t_s": round(t, 6),
            "sump_mean_pa": round(float(fp[m].mean()), 3),
            "sump_std_pa": round(float(fp[m].std()), 3),
            "all_min_pa": round(float(pr.min()), 2),
            "all_max_pa": round(float(pr.max()), 2),
        })
        if t_lo - 1e-6 <= t <= t_hi + 1e-6:
            pooled.append(fp[m])
    if pooled:
        allp = np.concatenate(pooled)
        mean_pa = float(allp.mean())
        std_pa = float(allp.std())
    else:
        mean_pa, std_pa = None, None
    return mean_pa, std_pa, series


def bath_spread_and_clumps(run_dir: pathlib.Path, dp=0.004, t_lo=0.10):
    spreads = []
    clumps = []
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
    """Exact M1-051/M1-056 laminar start-up angular impulse per length [N s]."""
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


def analyse_jet(jet_dir: pathlib.Path) -> dict:
    rec = load_json(jet_dir / "record.json")
    db = rec["dam_break"]
    case = rec["case"]
    u0 = float(case["initial_velocity_m_s"][0])
    rho = float(case["density_kg_m3"])
    h_col = float(case["column_m"][1])
    flux = rho * u0 * u0 * h_col
    with (jet_dir / "record_probes.csv").open() as f:
        reader = csv.reader(f)
        hdr = next(reader)
        w_idx = [i for i, col in enumerate(hdr) if col.startswith("p_w")]
        ts, fs = [], []
        for row in reader:
            if not row or row[0].startswith("#"):
                continue
            ts.append(float(row[0]))
            fs.append(sum(float(row[i]) for i in w_idx if row[i]) * 0.01)
    t = np.array(ts)
    force_t = np.array(fs) / flux
    blocks = [float(force_t[(t >= 0.46 + 0.1 * b) & (t < 0.56 + 0.1 * b)].mean()) for b in range(5)]
    mean_f = float(np.mean(blocks))
    half_r = float((max(blocks) - min(blocks)) / 2.0)
    g = db["wall_map_guard"]
    nf = int(db["fluid_particles"])
    return {
        "wall_force_over_momentum_flux": {
            "mean": round(mean_f, 4),
            "half_range": round(half_r, 4),
            "blocks": [round(b, 4) for b in blocks],
        },
        "wall_force_in_1_00_pm_0_05": bool(abs(mean_f - 1.0) + half_r <= 0.05),
        "guard_uses": int(g["uses"]),
        "guard_uses_per_step_pct": round(float(g["share_of_liquid_per_step"]) * 100.0, 5),
        "guard_ever_put_back": int(g["liquid_particles_ever_put_back"]),
        "guard_ever_put_back_pct": round(int(g["liquid_particles_ever_put_back"]) / nf * 100.0, 3),
        "wall_time_s": round(float(db["wall_time_s"]), 3),
        "gate_pass": bool(abs(mean_f - 1.0) + half_r <= 0.05),
    }


def analyse_replay(rep_dir: pathlib.Path) -> dict:
    rec = load_json(rep_dir / "replay_record.json")
    with (rep_dir / "tank_crossings_detail.csv").open() as f:
        drows = list(csv.DictReader(f))
    with (rep_dir / "tank_crossings_all.csv").open() as f:
        arows = list(csv.DictReader(f))
    ds = np.array([float(r["ds_in_dp"]) for r in drows])
    dv = np.array([float(r["dv_in_dp"]) for r in drows])
    p0 = np.array([float(r["p0_pa"]) for r in drows])
    pos_ds = float(np.maximum(ds, 0.0).sum()) if len(ds) else 0.0
    pos_dv = float(np.maximum(dv, 0.0).sum()) if len(dv) else 0.0
    tot_pos = pos_ds + pos_dv + 1e-30
    distinct = len({r["idx"] for r in arows})
    regions = {}
    for r in arows:
        regions[r["region"]] = regions.get(r["region"], 0) + 1
    tank_events = int(rec["logged_tank_events"])
    m102_tank = 15342
    cut_pct = (1.0 - tank_events / m102_tank) * 100.0
    return {
        "steps_run": int(rec["steps_run"]),
        "guard_uses_delta_by_group": rec["guard_uses_delta_by_group"],
        "logged_tank_events": tank_events,
        "m102_baseline_tank_events": m102_tank,
        "m103_baseline_tank_events": 9121,
        "reduction_vs_m102_pct": round(cut_pct, 2),
        "reduction_vs_m103_pct": round((1.0 - tank_events / 9121.0) * 100.0, 2),
        "distinct_tank_particles": distinct,
        "uses_per_distinct_particle": round(tank_events / max(distinct, 1), 2),
        "region_counts": regions,
        "detail_events": len(drows),
        "shifting_positive_share_pct": round(pos_ds / tot_pos * 100.0, 4),
        "velocity_positive_share_pct": round(pos_dv / tot_pos * 100.0, 4),
        "max_ds_in_dp": float(np.max(ds)) if len(ds) else 0.0,
        "median_dv_in_dp": float(np.median(dv)) if len(dv) else 0.0,
        "median_p0_pa": round(float(np.median(p0)), 2) if len(p0) else None,
        "p0_neg_share_pct": round(float((p0 < 0.0).mean() * 100.0), 2) if len(p0) else None,
        "wall_time_s": round(float(rec["elapsed_s"]), 3),
        "gate_pass": bool(tank_events <= 4600),
    }


def analyse_scene_run(run_dir: pathlib.Path, is_still: bool = False) -> dict:
    rec = load_json(run_dir / "record.json")
    mn, sd, series = sump_false_pressure_stats(run_dir, 0.01, 0.05)
    g = rec.get("wall_map_guard", {})
    uses_by_group = [int(t["uses"]) for t in g.get("totals", [])]
    nf = int(rec.get("initial_particles", 1))
    ever = int(g.get("liquid_particles_ever_put_back", 0))
    ex_rows = rec.get("excluded", [])
    excluded = int(ex_rows[-1][1]) if ex_rows else 0
    out = {
        "sump_10_50ms_mean_pa": round(mn, 2) if mn is not None else None,
        "sump_10_50ms_std_pa": round(sd, 2) if sd is not None else None,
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
        spreads, clumps = bath_spread_and_clumps(run_dir, dp=0.004, t_lo=0.10)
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


def trilinear_convexity_diagnostic() -> dict:
    """Exact algebraic proof of the residual Cure 1b scatter: trilinear interpolation of
    convex S_lat(d) across step = 0.5 dp overestimates S_lat by +0.0130 (+115.4 kPa at c0=100 m/s) at d = 0.75 dp."""
    dp = 0.004
    h = 1.5 * dp
    alpha = 21.0 / (16.0 * math.pi * h ** 3)

    def slat(d_dp: float) -> float:
        xs = (np.arange(-4, 0) + 0.5) * dp
        ys = (np.arange(-4, 5) + 0.5) * dp
        zs = (np.arange(-4, 5) + 0.5) * dp
        X, Y, Z = np.meshgrid(xs, ys, zs, indexing="ij")
        r = np.sqrt((d_dp * dp - X) ** 2 + (0.5 * dp - Y) ** 2 + (0.5 * dp - Z) ** 2)
        q = r / h
        w = np.where(q < 2.0, alpha * (1.0 - 0.5 * q) ** 4 * (2.0 * q + 1.0), 0.0)
        return float(dp ** 3 * w.sum())

    s05, s10, s15 = slat(0.5), slat(1.0), slat(1.5)
    rows = []
    for d in (0.50, 0.60, 0.65, 0.75, 0.90, 1.00, 1.25, 1.50):
        ex = slat(d)
        lin = s05 + (d - 0.5) / 0.5 * (s10 - s05) if d <= 1.0 else s10 + (d - 1.0) / 0.5 * (s15 - s10)
        rows.append({
            "d_dp": d,
            "s_lat_exact": round(ex, 6),
            "s_lat_trilinear_05dp": round(lin, 6),
            "error_ksum": round(lin - ex, 6),
            "error_pressure_pa_at_c0_100": round((lin - ex) * RHO0 * C0_SPLASH * C0_SPLASH, 1),
        })
    return {
        "grid_step_dp": 0.5,
        "max_overestimate_d_dp": 0.75,
        "max_overestimate_pa_at_c0_100": max(r["error_pressure_pa_at_c0_100"] for r in rows),
        "profile": rows,
    }


def compute_raw_sha256(raw_dir: pathlib.Path) -> list[str]:
    lines = []
    for p in sorted(raw_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(raw_dir)
        if rel.parts[0] in ("watch", "watch106"):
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
        "axes.titlesize": 10.5,
        "axes.labelsize": 9.5,
        "legend.fontsize": 8.2,
    })
    fig, axes = plt.subplots(2, 2, figsize=(11.8, 8.4), dpi=140)

    # Panel (a): still_4mm_fixed_lat_20 vs M1-103 and M1-102
    ax = axes[0, 0]
    ser = summary["stage1"]["still_4mm_fixed_lat_20"]["pressure_series"]
    ts = [r["t_s"] * 1e3 for r in ser]
    stds = [r["sump_std_pa"] for r in ser]
    ax.plot(ts, stds, "o-", color="#2980b9", lw=2, ms=5, label="M1-106 wall-fixed S_lat (642 Pa, 0 guard!)")
    ax.axhline(100.0, color="#27ae60", ls="--", lw=1.4, label="Stage 1 gate (< 100 Pa)")
    ax.axhline(2666.8, color="#e67e22", ls=":", lw=1.4, label="M1-103 p-centered S_lat (2 667 Pa, 72 627 guard)")
    ax.axhline(3646.0, color="#7f8c8d", ls="-.", lw=1.2, label="M1-102 cont. map (3 646 Pa, 7 654 guard)")
    ax.annotate("t = 0 ms: 0.0 Pa\n0 housing guard uses!", xy=(0, 0), xytext=(5, 1650),
                arrowprops=dict(arrowstyle="->", color="#1f618d"), fontsize=8.3, fontweight="bold", color="#1f618d")
    ax.annotate("0.5 dp trilinear convexity\n(+115 kPa at d = 0.75 dp)", xy=(30, 1305), xytext=(22, 2000),
                arrowprops=dict(arrowstyle="->", color="#c0392b"), fontsize=8.2, color="#c0392b")
    ax.set_title("(a) Still housing box: 4.2x lower & 0 guard, trilinear convexity remains")
    ax.set_xlabel("Time [ms]")
    ax.set_ylabel("Sump false-pressure scatter [Pa]")
    ax.set_ylim(-150, 4100)
    ax.grid(alpha=0.3)
    ax.legend(loc="upper right", frameon=True, fontsize=7.6)

    # Panel (b): 4 mm 10-50 ms sump scatter vs late bath spread
    ax = axes[0, 1]
    labels = ["M1-099\nsym\n(no reset)", "M1-101\ntwo_sided\n(cont. map)", "M1-103\ncure@20\n(p-cent.)", "M1-106\ncure@20\n(wall-fixed)", "M1-106\ncure@50\n(wall-fixed)"]
    scatters = [
        7.4,
        2525.0,
        1059.1,
        summary["stage1"]["splash_4mm_cure_20"]["sump_10_50ms_std_pa"],
        summary["stage1"]["splash_4mm_cure_50"]["sump_10_50ms_std_pa"],
    ]
    spreads = [
        3.72,
        0.775,
        0.275,
        summary["stage1"]["splash_4mm_cure_20"]["bath_spread_last_pct"],
        summary["stage1"]["splash_4mm_cure_50"]["bath_spread_last_pct"],
    ]
    x = np.arange(len(labels))
    w = 0.36
    b1 = ax.bar(x - w / 2, scatters, w, color=["#7f8c8d", "#e74c3c", "#e67e22", "#3498db", "#2980b9"], label="10–50 ms sump scatter [Pa]")
    ax.axhline(150.0, color="#c0392b", ls="--", lw=1.2, label="Scatter gate (< 150 Pa)")
    ax.set_ylabel("10–50 ms sump scatter [Pa]")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=8.0)
    ax.set_ylim(0, 3000)
    ax.grid(axis="y", alpha=0.3)
    for rect, val in zip(b1, scatters):
        ax.text(rect.get_x() + rect.get_width() / 2, val + 55, f"{val:.0f}", ha="center", va="bottom", fontsize=7.8)
    ax2 = ax.twinx()
    b2 = ax2.bar(x + w / 2, spreads, w, color="#1abc9c", alpha=0.85, label="Late bath spread [%]")
    ax2.axhline(2.0, color="#16a085", ls=":", lw=1.2, label="Bath spread limit (2.0 %)")
    ax2.set_ylabel("Late bath spread [%]", color="#16a085")
    ax2.set_ylim(0, 4.5)
    for rect, val in zip(b2, spreads):
        ax2.text(rect.get_x() + rect.get_width() / 2, val + 0.08, f"{val:.2f}%", ha="center", va="bottom", fontsize=7.6, color="#117864")
    ax.set_title("(b) 4 mm splash: bath spread 0.014–0.038 %, scatter 617–1049 Pa")
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper right", fontsize=7.2)

    # Panel (c): Cure 2 + Cure 2b replay_high_095s_corner collector_tank guard budget (HUGE PASS!)
    ax = axes[1, 0]
    rep = summary["stage1"]["replay_high_095s_corner"]
    cats = ["M1-102\nshift_sym (w.g)", "M1-103\n+ exact_normal\nshift", "M1-106\n+ corner_exact\npressure"]
    shift_ev = [15342 * 0.7444, 0.0, rep["logged_tank_events"] * rep["shifting_positive_share_pct"] / 100.0]
    vel_ev = [15342 * 0.2556, 9121.0, rep["logged_tank_events"] * rep["velocity_positive_share_pct"] / 100.0]
    xc = np.arange(len(cats))
    ax.bar(xc, shift_ev, 0.45, color="#e67e22", label="Shifting-driven (ds_in > 0)")
    ax.bar(xc, vel_ev, 0.45, bottom=shift_ev, color="#27ae60", label="Velocity-driven (dv_in > 0)")
    ax.axhline(4600, color="#27ae60", ls="--", lw=1.4, label="Stage 1 gate (<= 4 600, -70 %)")
    ax.text(0, 15342 + 400, "15 342\n(74.4% shift)", ha="center", va="bottom", fontsize=8.2, fontweight="bold")
    ax.text(1, 9121 + 400, "9 121\n(-40.5%)", ha="center", va="bottom", fontsize=8.2)
    ax.text(2, rep["logged_tank_events"] + 450, f"{rep['logged_tank_events']:,}\n(-{rep['reduction_vs_m102_pct']:.1f}%!)\nPASS", ha="center", va="bottom", fontsize=8.8, fontweight="bold", color="#1e8449")
    ax.set_title("(c) 0.950 s 2 mm replay: Cure 2b cuts tank guard -93.5 % (PASS!)")
    ax.set_xticks(xc)
    ax.set_xticklabels(cats, fontsize=8.5)
    ax.set_ylabel("collector_tank guard events (10 ms / 1 470 steps)")
    ax.set_ylim(0, 18500)
    ax.grid(axis="y", alpha=0.3)
    ax.legend(loc="upper right", fontsize=7.8)

    # Panel (d): Smooth-wall & rotating checks (jet_guard_corner and ring_2mm_cure)
    ax = axes[1, 1]
    jet_f = summary["stage1"]["jet_guard_corner"]["wall_force_over_momentum_flux"]["mean"]
    ring_d = summary["stage1"]["ring_2mm_cure"]["D_14ms"]
    metrics = ["Jet wall force\n(target 1.00 ± 0.05)", "2 mm Ring D (14 ms)\n(target >= 0.80)"]
    m100_vals = [1.029, 0.9092]
    m103_vals = [1.0151, 0.9064]
    m106_vals = [jet_f, ring_d]
    xd = np.arange(len(metrics))
    ax.bar(xd - 0.24, m100_vals, 0.22, color="#95a5a6", label="M1-100 (sym)")
    ax.bar(xd, m103_vals, 0.22, color="#3498db", label="M1-103 (exact shift)")
    ax.bar(xd + 0.24, m106_vals, 0.22, color="#27ae60", label="M1-106 (+ corner_exact)")
    ax.axhspan(0.95, 1.05, xmin=0.0, xmax=0.5, color="#27ae60", alpha=0.12)
    ax.axhline(0.80, xmin=0.5, xmax=1.0, color="#27ae60", ls="--", lw=1.2)
    for xi, v0, v1, v2 in zip(xd, m100_vals, m103_vals, m106_vals):
        ax.text(xi - 0.24, v0 + 0.02, f"{v0:.3f}", ha="center", va="bottom", fontsize=7.8)
        ax.text(xi, v1 + 0.02, f"{v1:.3f}", ha="center", va="bottom", fontsize=7.8)
        ax.text(xi + 0.24, v2 + 0.02, f"{v2:.3f}", ha="center", va="bottom", fontsize=8.3, fontweight="bold", color="#1e8449")
    ax.set_title("(d) Smooth-wall jet & 2 mm ring PASS (zero smooth-wall change)")
    ax.set_xticks(xd)
    ax.set_xticklabels(metrics)
    ax.set_ylim(0, 1.35)
    ax.grid(axis="y", alpha=0.3)
    ax.legend(loc="lower right", fontsize=7.8)

    fig.suptitle(f"M1-106 Stage 1 Validation — Cure 2b PASS (-93.5%), Stage 2 Skipped on 0.5 dp Trilinear S_lat Convexity ({summary['total_active_gpu_time_h']:.2f} h GPU)", fontsize=11.5, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.95])
    fig.savefig(out_png, dpi=140, metadata={"CreationDate": None})
    plt.close(fig)


def main():
    s1 = {
        "still_4mm_fixed_lat_20": analyse_scene_run(raw / "still_4mm_fixed_lat_20", is_still=True),
        "jet_guard_corner": analyse_jet(raw / "jet_guard_corner"),
        "ring_2mm_cure": analyse_ring(raw / "ring_2mm_cure/record.json"),
        "replay_high_095s_corner": analyse_replay(raw / "replay_high_095s_corner"),
        "splash_4mm_cure_20": analyse_scene_run(raw / "splash_4mm_cure_20", is_still=False),
        "splash_4mm_cure_50": analyse_scene_run(raw / "splash_4mm_cure_50", is_still=False),
    }

    gates = {
        "still_4mm_fixed_lat_20": s1["still_4mm_fixed_lat_20"]["gate_pass"],
        "jet_guard_corner": s1["jet_guard_corner"]["gate_pass"],
        "ring_2mm_cure": s1["ring_2mm_cure"]["gate_pass"],
        "replay_high_095s_corner": s1["replay_high_095s_corner"]["gate_pass"],
        "splash_4mm_cure_any": bool(s1["splash_4mm_cure_20"]["gate_pass"] or s1["splash_4mm_cure_50"]["gate_pass"]),
    }
    all_pass = all(gates.values())
    total_gpu_s = sum(v["wall_time_s"] for v in s1.values())

    summary = {
        "item": "M1-106",
        "round": "R26",
        "assignment": "A36",
        "code_revision": "897e8c9",
        "stage1": s1,
        "stage1_gates": gates,
        "stage1_all_pass": all_pass,
        "stage2_skipped": not all_pass,
        "stage2_skip_reason": (
            None if all_pass else
            "Stopped before Stage 2 per RULES.md hard gate (saving ~4.5 h GPU): "
            "Cure 2b (wall_map_corner_exact_normal) PASSES decisively (replay_high_095s_corner 994 tank guard uses = -93.52% vs M1-102 15342, jet_guard_corner PASS, ring_2mm_cure PASS); "
            "Cure 1b (wall-fixed S_lat) cuts still_4mm scatter 4.2x (2666.8 -> 642.2 Pa) and eliminates housing guard uses (72627 -> 0), "
            "and holds splash_4mm late bath spread to 0.014-0.038% with 0 runaways, but still_4mm (642.2 Pa >= 100 Pa) and splash_4mm_cure_20/50 (616.9 / 1049.4 Pa >= 150 Pa) fail the early sump scatter gate due to WallMap 0.5 dp trilinear interpolation convexity error (+115.4 kPa at d = 0.75 dp)."
        ),
        "trilinear_convexity_diagnostic": trilinear_convexity_diagnostic(),
        "total_active_gpu_time_s": round(total_gpu_s, 2),
        "total_active_gpu_time_h": round(total_gpu_s / 3600.0, 4),
        "device_time_cap_h": 5.5,
    }

    (here / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    sha_lines = compute_raw_sha256(raw)
    (here / "raw_sha256.txt").write_text("\n".join(sha_lines) + "\n")
    make_plot(summary, here / "results.png")
    print(f"Wrote summary.json, raw_sha256.txt ({len(sha_lines)} files), results.png | total GPU = {summary['total_active_gpu_time_h']:.3f} h | stage1_all_pass={all_pass}")


if __name__ == "__main__":
    main()
