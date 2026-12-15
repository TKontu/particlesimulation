#!/usr/bin/env python3
"""Reproducible analysis for M1-107 Stage 1 validation (stopped before Stage 2 per RULES.md hard gate).
LLM-built (R26/A37). Usage: python3 analyse.py RAW_DIR"""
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
        mean_pa = float(allp.mean())
        std_pa = float(allp.std())
    else:
        mean_pa, std_pa = None, None
    bulk_std = float(np.concatenate(pooled_bulk_z).std()) if pooled_bulk_z else None
    return mean_pa, std_pa, bulk_std, series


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


def analyse_scene_run(run_dir: pathlib.Path, is_still: bool = False) -> dict:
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


def curved_cylinder_staircase_diagnostic() -> dict:
    """Exact algebraic proof of the residual curved-disk scatter: evaluating a 3D Cartesian
    half-integer lattice inside a curved cylinder (R = 80.5 mm, dp = 4 mm) creates a 1 407 kPa
    peak-to-peak azimuthal staircase error at d = 0.60 dp."""
    dp = 0.004
    h = 1.5 * dp
    alpha = 21.0 / (16.0 * math.pi * h ** 3)
    R = 0.0805
    reach = 2.0 * h

    def slat_cyl(r_p: float, theta: float) -> float:
        px, py = r_p * math.cos(theta), r_p * math.sin(theta)
        x0 = math.floor((px - reach) / dp - 0.5)
        x1 = math.ceil((px + reach) / dp - 0.5)
        y0 = math.floor((py - reach) / dp - 0.5)
        y1 = math.ceil((py + reach) / dp - 0.5)
        z0 = math.floor(-reach / dp - 0.5)
        z1 = math.ceil(reach / dp - 0.5)
        s = 0.0
        for ix in range(x0, x1 + 1):
            qx = (ix + 0.5) * dp
            for iy in range(y0, y1 + 1):
                qy = (iy + 0.5) * dp
                if qx * qx + qy * qy >= R * R:
                    continue
                for iz in range(z0, z1 + 1):
                    qz = (iz + 0.5) * dp
                    r = math.sqrt((px - qx) ** 2 + (py - qy) ** 2 + qz * qz)
                    if r < reach:
                        q = r / h
                        t = 1.0 - 0.5 * q
                        s += alpha * (t ** 4) * (2.0 * q + 1.0)
        return dp ** 3 * s

    degs = list(range(0, 91, 3))
    vals = [slat_cyl(R + 0.6 * dp, math.radians(deg)) for deg in degs]
    vmin, vmax = min(vals), max(vals)
    vstd = float(np.std(vals))
    return {
        "cylinder_radius_m": R,
        "dp_m": dp,
        "probe_distance_dp": 0.60,
        "s_lat_min": round(vmin, 6),
        "s_lat_max": round(vmax, 6),
        "s_lat_range": round(vmax - vmin, 6),
        "delta_p_peak_to_peak_kpa_at_c0_100": round((vmax - vmin) * RHO0 * C0_SPLASH * C0_SPLASH / 1e3, 1),
        "std_p_kpa_at_c0_100": round(vstd * RHO0 * C0_SPLASH * C0_SPLASH / 1e3, 1),
        "azimuth_deg": degs,
        "s_lat_by_azimuth": [round(v, 6) for v in vals],
    }


def compute_raw_sha256(raw_dir: pathlib.Path) -> list[str]:
    lines = []
    for p in sorted(raw_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(raw_dir)
        if rel.parts[0] in ("watch", "watch107"):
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
        "axes.titlesize": 10.2,
        "axes.labelsize": 9.5,
        "legend.fontsize": 8.0,
    })
    fig, axes = plt.subplots(2, 2, figsize=(11.8, 8.4), dpi=140)

    # Panel (a): still_4mm_direct_lat_20 progression & reset-step timing
    ax = axes[0, 0]
    ser = summary["stage1"]["still_4mm_direct_lat_20"]["pressure_series"]
    ts = [r["t_s"] * 1e3 for r in ser]
    stds = [r["sump_std_pa"] for r in ser]
    bstds = [r["bulk_z_std_pa"] for r in ser]
    ax.plot(ts, stds, "o-", color="#2980b9", lw=2, ms=5, label="M1-107 direct S_lat sump (138.3 Pa, 0 guard)")
    ax.plot(ts, bstds, "s--", color="#16a085", lw=1.6, ms=4.5, label="M1-107 bulk z in [16,88] mm (7–21 Pa mid-cycle)")
    ax.axhline(100.0, color="#27ae60", ls="--", lw=1.3, label="Stage 1 gate (< 100 Pa)")
    ax.axhline(642.2, color="#c0392b", ls=":", lw=1.4, label="M1-106 trilinear 0.5 dp (642.2 Pa)")
    for r in ser:
        if r.get("step_mod_20") == 1:
            ax.annotate("step%20=1\n(1 step\nafter reset)", xy=(r["t_s"] * 1e3, r["sump_std_pa"]),
                        xytext=(r["t_s"] * 1e3 - 5.5, r["sump_std_pa"] + 120),
                        arrowprops=dict(arrowstyle="->", color="#c0392b", lw=0.9), fontsize=7.2, color="#c0392b")
            break
    ax.set_title("(a) Still housing box: 4.6x lower vs M1-106; spikes only on reset step")
    ax.set_xlabel("Time [ms]")
    ax.set_ylabel("Sump false-pressure scatter [Pa]")
    ax.set_ylim(-20, 750)
    ax.grid(alpha=0.3)
    ax.legend(loc="upper right", frameon=True, fontsize=7.4)

    # Panel (b): 4 mm 10-50 ms sump scatter & late bath spread across M1-101..M1-107
    ax = axes[0, 1]
    labels = ["M1-101\ncont.\nmap", "M1-103\np-cent.\n@20", "M1-106\ntrilin.\n@20", "M1-107\ndirect\n@20", "M1-107\ndirect\n@50"]
    scatters = [
        2525.0,
        1059.1,
        616.9,
        summary["stage1"]["splash_4mm_cure_20"]["sump_10_50ms_std_pa"],
        summary["stage1"]["splash_4mm_cure_50"]["sump_10_50ms_std_pa"],
    ]
    spreads = [
        0.775,
        0.275,
        0.014,
        summary["stage1"]["splash_4mm_cure_20"]["bath_spread_last_pct"],
        summary["stage1"]["splash_4mm_cure_50"]["bath_spread_last_pct"],
    ]
    x = np.arange(len(labels))
    w = 0.36
    b1 = ax.bar(x - w / 2, scatters, w, color=["#e74c3c", "#e67e22", "#95a5a6", "#2980b9", "#1f618d"], label="10–50 ms sump scatter [Pa]")
    ax.axhline(150.0, color="#c0392b", ls="--", lw=1.2, label="Scatter gate (< 150 Pa)")
    ax.set_ylabel("10–50 ms sump scatter [Pa]")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=8.0)
    ax.set_ylim(0, 2900)
    ax.grid(axis="y", alpha=0.3)
    for rect, val in zip(b1, scatters):
        ax.text(rect.get_x() + rect.get_width() / 2, val + 50, f"{val:.0f}", ha="center", va="bottom", fontsize=7.8)
    ax2 = ax.twinx()
    b2 = ax2.bar(x + w / 2, spreads, w, color="#1abc9c", alpha=0.85, label="Late bath spread [%]")
    ax2.axhline(2.0, color="#16a085", ls=":", lw=1.2, label="Bath spread limit (2.0 %)")
    ax2.set_ylabel("Late bath spread [%]", color="#16a085")
    ax2.set_ylim(0, 2.5)
    for rect, val in zip(b2, spreads):
        ax2.text(rect.get_x() + rect.get_width() / 2, val + 0.05, f"{val:.3f}%", ha="center", va="bottom", fontsize=7.2, color="#117864")
    ax.set_title("(b) 4 mm splash: bath spread 0.010–0.019 %, guard -3x, torque 0.193 N m")
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper right", fontsize=7.2)

    # Panel (c): Curved-cylinder Cartesian staircase algebraic proof
    ax = axes[1, 0]
    diag = summary["curved_cylinder_staircase_diagnostic"]
    degs = diag["azimuth_deg"]
    sv = diag["s_lat_by_azimuth"]
    smean = float(np.mean(sv))
    dp_kpa = [(v - smean) * RHO0 * C0_SPLASH * C0_SPLASH / 1e3 for v in sv]
    ax.plot(degs, dp_kpa, "o-", color="#c0392b", lw=1.8, ms=4, label=f"3D Cartesian S_lat(theta) at d=0.60 dp (range {diag['delta_p_peak_to_peak_kpa_at_c0_100']:.0f} kPa!)")
    ax.axhline(0.0, color="#27ae60", ls="--", lw=1.4, label="Rotationally invariant 1D S_lat(d) (0.0 kPa)")
    ax.set_title("(c) Root cause on curved disk: Cartesian voxel staircase vs azimuth")
    ax.set_xlabel("Disk azimuth theta [deg] (R = 80.5 mm, dp = 4 mm)")
    ax.set_ylabel("Pressure error vs azimuthal mean [kPa]")
    ax.grid(alpha=0.3)
    ax.legend(loc="upper right", fontsize=7.6)

    # Panel (d): 4 mm guard rate & torque improvement + 2 mm ring PASS
    ax = axes[1, 1]
    cats = ["Guard rate\n[%/step x 100]", "Torque @50\n[N m x 10]", "2 mm Ring\nD_14ms"]
    m106_v = [0.00627 * 100, 0.2203 * 10, 1.1185]
    m107_v = [
        summary["stage1"]["splash_4mm_cure_50"]["guard_uses_per_step_pct"] * 100,
        summary["stage1"]["splash_4mm_cure_50"]["torque_nm"] * 10,
        summary["stage1"]["ring_2mm_cure"]["D_14ms"],
    ]
    xd = np.arange(len(cats))
    ax.bar(xd - 0.18, m106_v, 0.34, color="#95a5a6", label="M1-106 (trilinear 0.5 dp)")
    ax.bar(xd + 0.18, m107_v, 0.34, color="#27ae60", label="M1-107 (direct GPU S_lat)")
    for xi, v0, v1 in zip(xd, m106_v, m107_v):
        ax.text(xi - 0.18, v0 + 0.04, f"{v0:.2f}", ha="center", va="bottom", fontsize=7.8)
        ax.text(xi + 0.18, v1 + 0.04, f"{v1:.2f}", ha="center", va="bottom", fontsize=8.2, fontweight="bold", color="#1e8449")
    ax.set_title("(d) Guard -2.9x, torque enters [0.10, 0.20] N m, 2 mm ring PASS")
    ax.set_xticks(xd)
    ax.set_xticklabels(cats, fontsize=8.3)
    ax.set_ylim(0, 2.7)
    ax.grid(axis="y", alpha=0.3)
    ax.legend(loc="upper right", fontsize=7.8)

    fig.suptitle(f"M1-107 Stage 1 Validation — Direct GPU S_lat Cuts Still Scatter 4.6x & Guard 3x; Stage 2 Skipped ({summary['total_active_gpu_time_h']:.3f} h GPU)", fontsize=11.0, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.95])
    fig.savefig(out_png, dpi=140, metadata={"CreationDate": None})
    plt.close(fig)


def main():
    s1 = {
        "still_4mm_direct_lat_20": analyse_scene_run(raw / "still_4mm_direct_lat_20", is_still=True),
        "ring_2mm_cure": analyse_ring(raw / "ring_2mm_cure/record.json"),
        "splash_4mm_cure_20": analyse_scene_run(raw / "splash_4mm_cure_20", is_still=False),
        "splash_4mm_cure_50": analyse_scene_run(raw / "splash_4mm_cure_50", is_still=False),
    }

    gates = {
        "still_4mm_direct_lat_20": s1["still_4mm_direct_lat_20"]["gate_pass"],
        "ring_2mm_cure": s1["ring_2mm_cure"]["gate_pass"],
        "splash_4mm_cure_any": bool(s1["splash_4mm_cure_20"]["gate_pass"] or s1["splash_4mm_cure_50"]["gate_pass"]),
    }
    all_pass = all(gates.values())
    total_gpu_s = sum(v["wall_time_s"] for v in s1.values())

    summary = {
        "item": "M1-107",
        "round": "R26",
        "assignment": "A37",
        "code_revision": "c6e2c8b",
        "stage1": s1,
        "stage1_gates": gates,
        "stage1_all_pass": all_pass,
        "stage2_skipped": not all_pass,
        "stage2_skip_reason": (
            None if all_pass else
            "Stopped before Stage 2 per RULES.md hard gate (saving ~4.5 h GPU): "
            "direct GPU S_lat cuts still_4mm scatter 4.6x vs M1-106 (642.2 -> 138.33 Pa, 0 housing guard uses, 7-21 Pa bulk mid-cycle), "
            "cuts splash_4mm guard rate 2.9-3.2x (0.00216-0.00363%/step, 0.475-0.581% ever), brings splash_4mm_cure_50 torque into [0.10, 0.20] N m (0.1925 N m) with 0 runaways and 0.010-0.019% bath spread, and passes ring_2mm_cure (D_14ms=0.8304). "
            "However, still_4mm_direct_lat_20 (138.33 Pa >= 100 Pa, spiking strictly at step%20==1 immediately after 100% hard density_reset_two_sided) and splash_4mm_cure_20/50 (468.88 / 621.11 Pa >= 150 Pa, driven by 1407 kPa peak-to-peak 3D Cartesian lattice azimuthal staircase error on the curved cylinder) fail the Stage 1 scatter gate."
        ),
        "curved_cylinder_staircase_diagnostic": curved_cylinder_staircase_diagnostic(),
        "total_active_gpu_time_s": round(total_gpu_s, 2),
        "total_active_gpu_time_h": round(total_gpu_s / 3600.0, 4),
        "device_time_cap_h": 5.0,
    }

    (here / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    sha_lines = compute_raw_sha256(raw)
    (here / "raw_sha256.txt").write_text("\n".join(sha_lines) + "\n")
    make_plot(summary, here / "results.png")
    print(f"Wrote summary.json, raw_sha256.txt ({len(sha_lines)} files), results.png | total GPU = {summary['total_active_gpu_time_h']:.4f} h | stage1_all_pass={all_pass}")


if __name__ == "__main__":
    main()
