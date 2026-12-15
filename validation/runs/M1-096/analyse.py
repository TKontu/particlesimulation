#!/usr/bin/env python3
"""M1-096 analysis by RULES.md (LLM-built). Host only.
Usage: analyse.py <M1-096 raw dir> <M1-093 raw dir>
Writes records/, summary.json, series.csv, results.png, and raw_sha256.txt.
Deterministic: running twice produces byte-identical outputs."""
import concurrent.futures
import csv
import gzip
import hashlib
import io
import json
import math
import os
import sys
from pathlib import Path

os.environ.setdefault("NUMBA_NUM_THREADS", "4")
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "validation/runs/M1-093"))
sys.path.insert(0, str(ROOT / "validation/runs/M1-095"))
import groups as g93
import gap as gap95

RAW = Path(sys.argv[1])
RAW93 = Path(sys.argv[2])

# Load M1-056 ring() function without executing its main block.
src56 = (ROOT / "validation/runs/M1-056/analyse.py").read_text()
R56, keep = {"__file__": str(ROOT / "validation/runs/M1-056/analyse.py"), "__name__": "m56"}, sys.argv
sys.argv = ["", ".", "."]
exec(compile(src56[:src56.index("VOLATILE")], "M1-056/analyse.py", "exec"), R56)
sys.argv = keep

(HERE / "records").mkdir(exist_ok=True)
n4 = lambda v: None if v is None else float(f"{v:.4g}")

EARLY = (0.20, 0.50)
LATE = (1.50, 2.00)
CHANCE_TIMES = (0.25, 0.35, 0.45, 1.50, 1.75, 2.00)


def save_record(name, src_path, case_dir="validation/runs/M1-096/cases/"):
    r = json.loads(Path(src_path).read_text())
    if "case_path" in r and r["case_path"]:
        r["case_path"] = case_dir + Path(r["case_path"]).name
    (HERE / "records" / f"{name}.json").write_text(json.dumps(r, indent=1) + "\n")
    return r


def block_err(vals):
    v = np.asarray([x for x in vals if x is not None and np.isfinite(x)], dtype=float)
    if len(v) < 3:
        return float("nan")
    chunks = np.array_split(v, 3)
    means = [float(c.mean()) for c in chunks]
    return max(0.25, 0.5 * (max(means) - min(means)))


def chance_check(r, x, p, mask, seed):
    idx = np.flatnonzero(mask)
    if len(idx) == 0:
        return None
    rng = np.random.default_rng(seed)
    pick = rng.choice(idx, size=2000, replace=True)
    pts = x[pick] + rng.uniform(-0.5 * r.dp, 0.5 * r.dp, size=(2000, 3))
    pts[:, 0] = np.clip(pts[:, 0], 0.5 * r.dp, r.lx - 0.5 * r.dp)
    pts[:, 1] = np.clip(pts[:, 1], 0.5 * r.dp, r.ly - 0.5 * r.dp)
    pts[:, 2] %= r.lz
    S = r.sums(pts, x)
    rho_bar = 1.0 + float(p[mask].mean()) / (r.rho0 * r.c0 ** 2)
    return float(100.0 * (math.log(rho_bar) - math.log(float(S.mean()))))


def read_tank():
    rec = save_record("cli_tank_two_sided", RAW / "cli_tank_two_sided/r.json")
    w = rec["wcsph"]
    acc = w["acceptance"]
    probes = w["pressure_samples"]
    worst_err_pct = max(abs(p["relative_error"]) * 100.0 for p in probes)
    steps = w["derived"]["steps"]
    ms_per_step = 1e3 * w["performance"]["wall_time_s"] / max(steps, 1)
    behind = int(acc["initial_count"] - acc["final_count_inside_tank"])
    mass_delta = int(acc["final_count"] - acc["initial_count"])
    passed = bool(acc["pass"] and worst_err_pct <= 2.0 and behind == 0 and mass_delta == 0)
    return {
        "passed": passed,
        "acceptance_pass": bool(acc["pass"]),
        "worst_pressure_error_pct": n4(worst_err_pct),
        "residual_velocity_m_s": n4(acc["residual_velocity_m_s"]),
        "residual_velocity_threshold_m_s": n4(acc["residual_velocity_threshold_m_s"]),
        "particles_behind_wall": behind,
        "mass_balance_count_delta": mass_delta,
        "steps": int(steps),
        "ms_per_step": n4(ms_per_step),
    }


def read_ring():
    cli_path = RAW / "cli_ring_2mm_map_first_term_two_sided/r.json"
    cli_rec = save_record("cli_ring_2mm_map_first_term_two_sided", cli_path)
    w_dir = RAW / "watch_ring_2mm_map_first_term_two_sided"
    save_record("watch_ring_2mm_map_first_term_two_sided", w_dir / "run.json")
    r_in, r_out, dp = 0.0805, 0.0965, 0.002
    drag = R56["ring"](cli_path)
    w_rec, rows = gap95.read(w_dir, pick=1, ring_bounds=(r_in, r_out, dp))
    r0, r1 = rows[0], rows[-1]
    deepest = 0.0
    for f in sorted(w_dir.glob("state_*.bin")):
        _, a, _ = gap95.state(f)
        rad = np.hypot(a[:, 0], a[:, 1])
        pen = max(float((r_in - rad).max()), float((rad - r_out).max()), 0.0)
        if pen > deepest:
            deepest = pen
    deepest_sp = deepest / dp
    mass_delta = int(r1["all"]["particles"] - r0["all"]["particles"])
    c = cli_rec["couette"]
    cli_ms = 1e3 * c["performance"]["wall_time_s"] / max(c["derived"]["steps"], 1)
    drag_ok = bool(0.75 <= drag["D"] <= 1.25)
    wall_ok = bool(deepest_sp <= 0.5)
    mass_ok = (mass_delta == 0)
    return {
        "passed": bool(drag_ok and wall_ok and mass_ok and w_rec["stopped"] is None),
        "drag_D": n4(drag["D"]),
        "drag_D_28ms": n4(drag.get("D_28ms")),
        "drag_ok": drag_ok,
        "deepest_oil_in_wall_spacings": n4(deepest_sp),
        "wall_containment_ok": wall_ok,
        "mass_balance_count_delta": mass_delta,
        "clumped_end_pct": n4(100.0 * r1["clumped"]),
        "clumped_max_pct": n4(100.0 * max(q["clumped"] for q in rows)),
        "pressure_mean_end_pa": n4(r1["pressure_mean_pa"]),
        "pressure_scatter_end_pa": n4(r1["pressure_scatter_pa"]),
        "inner_gap_end_pct": n4(100.0 * r1["inner"]["gap"]),
        "volume_change_end_pct": n4(100.0 * r1["volume_change"]),
        "cli_ms_per_step": n4(cli_ms),
        "watch_ms_per_step": n4(w_rec["ms_per_step"]),
        "stopped": w_rec["stopped"],
    }


def read_fall(name, d):
    r = g93.Run(d)
    rec = json.loads((Path(d) / "record.json").read_text())
    mino = minh = old = None
    rows = []
    chance = {}
    max_jump = 0.0
    deepest_wall = 0.0
    for k, p in enumerate(r.files):
        t, a = r.state(p)
        x, u, pr = a[:, :3], a[:, 3:6], a[:, 6]
        if old is not None:
            dx = x - old[1][:, :3]
            dx[:, 2] -= r.lz * np.round(dx[:, 2] / r.lz)
            me = float((np.linalg.norm(dx - (t - old[0]) * (u + old[1][:, 3:6]) / 2, axis=1) / r.dp).max())
            max_jump = max(max_jump, me)
        old = (t, a)
        pen = max(0.0, float(-x[:, 0].min()), float((x[:, 0] - r.lx).max()), float(-x[:, 1].min()), float((x[:, 1] - r.ly).max())) / r.dp
        if pen > deepest_wall:
            deepest_wall = pen
        do, dh, v_hole, _, _ = r.air(x)
        S = r.sums(x, x)
        nn = r.nearest(x)
        G = 100.0 * (np.log1p(pr / (r.rho0 * r.c0 ** 2)) - np.log(S))
        mino = do if mino is None else np.minimum(mino, do)
        minh = dh if minh is None else np.minimum(minh, dh)
        deep = (do >= g93.DEEP) & (r.off_walls(x) >= g93.OFF_WALL)
        clean = deep & (dh >= g93.REACH)
        beside = deep & ~clean
        sf = clean & (mino <= g93.AT_SURFACE)
        nv = clean & (mino >= g93.REACH) & (minh >= g93.REACH)
        md = clean & ~sf & ~nv
        clump = nn < 0.5
        spd = np.linalg.norm(u, axis=1)

        def stat(m):
            n = int(m.sum())
            if n == 0:
                return n, None, None, None
            return n, float(G[m].mean()), float(np.median(G[m])), float(100.0 * clump[m].mean())

        sn, sg, sgm, sc = stat(sf)
        nn_, ng, ngm, nc = stat(nv)
        mn, mg, _, _ = stat(md)
        cn, cg, _, cc = stat(clean)
        hn, hg, _, _ = stat(beside)

        rows.append(dict(
            run=name, t=t,
            surf_n=sn, surf_G=sg, surf_G_med=sgm, surf_clump=sc,
            never_n=nn_, never_G=ng, never_G_med=ngm, never_clump=nc,
            mid_n=mn, mid_G=mg,
            clean_n=cn, clean_G=cg, clean_clump=cc,
            hole_n=hn, hole_G=hg, hole_ml=float(v_hole),
            rms_u=float(np.sqrt((spd ** 2).mean())), max_u=float(spd.max()),
            median_nn_clean=float(np.median(nn[clean])) if cn else None,
            p_clean_mean_pa=float(pr[clean].mean()) if cn else None,
            p_clean_std_pa=float(pr[clean].std()) if cn else None,
            p_all_std_pa=float(pr.std()),
            p_all_min_pa=float(pr.min()),
            p_all_max_pa=float(pr.max()),
        ))
        for ct in CHANCE_TIMES:
            if abs(t - ct) < 0.0026:
                sc_g = chance_check(r, x, pr, sf, 9600 + k) if sn else None
                nc_g = chance_check(r, x, pr, nv, 9800 + k) if nn_ else None
                chance[f"{ct:.2f}s"] = dict(
                    t=round(t, 4),
                    surf_particle_G=n4(sg), surf_chance_G=n4(sc_g),
                    never_particle_G=n4(ng), never_chance_G=n4(nc_g),
                    delta_particle=n4(sg - ng) if sg is not None and ng is not None else None,
                    delta_chance=n4(sc_g - nc_g) if sc_g is not None and nc_g is not None else None,
                )

    def summarise_win(wrows):
        mean = lambda k: float(np.mean([q[k] for q in wrows if q[k] is not None])) if any(q[k] is not None for q in wrows) else None
        sg_e = block_err([q["surf_G"] for q in wrows])
        ng_e = block_err([q["never_G"] for q in wrows])
        df = mean("surf_G") - mean("never_G") if mean("surf_G") is not None and mean("never_G") is not None else None
        df_thr = max(0.5, 2.0 * math.hypot(sg_e, ng_e))
        return dict(
            states=len(wrows),
            from_s=n4(wrows[0]["t"]),
            to_s=n4(wrows[-1]["t"]),
            surf_n_min=int(min(q["surf_n"] for q in wrows)),
            surf_n_mean=n4(mean("surf_n")),
            surf_G=n4(mean("surf_G")),
            surf_G_err=n4(sg_e),
            never_n_min=int(min(q["never_n"] for q in wrows)),
            never_n_mean=n4(mean("never_n")),
            never_G=n4(mean("never_G")),
            never_G_err=n4(ng_e),
            mid_G=n4(mean("mid_G")),
            clean_G=n4(mean("clean_G")),
            clean_G_err=n4(block_err([q["clean_G"] for q in wrows])),
            hole_n_mean=n4(mean("hole_n")),
            hole_ml_mean=n4(mean("hole_ml")),
            hole_ml_max=n4(max(q["hole_ml"] for q in wrows)),
            delta_fold=n4(df),
            delta_fold_threshold=n4(df_thr),
            clump_clean_max=n4(max(q["clean_clump"] or 0.0 for q in wrows)),
            clump_surf_max=n4(max(q["surf_clump"] or 0.0 for q in wrows)),
            clump_never_max=n4(max(q["never_clump"] or 0.0 for q in wrows)),
            rms_u_mean=n4(mean("rms_u")),
            max_u_mean=n4(mean("max_u")),
            p_clean_mean_pa=n4(mean("p_clean_mean_pa")),
            p_clean_std_mean_pa=n4(mean("p_clean_std_pa")),
            p_all_std_mean_pa=n4(mean("p_all_std_pa")),
            p_all_min_pa=n4(min(q["p_all_min_pa"] for q in wrows)),
            p_all_max_pa=n4(max(q["p_all_max_pa"] for q in wrows)),
        )

    early_rows = [q for q in rows if EARLY[0] - 1e-6 <= q["t"] <= EARLY[1] + 1e-6]
    late_rows = [q for q in rows if LATE[0] - 1e-6 <= q["t"] <= LATE[1] + 1e-6]
    meta = dict(
        oil=int(rec["oil"]),
        walls=int(rec["walls"]),
        dt_s=n4(rec["dt_s"]),
        steps=int(rec["steps"]),
        steps_done=int(rec["steps_done"]),
        end_time_s=n4(rec["end_time_s"]),
        stopped=rec["stopped"],
        elapsed_s=n4(rec["elapsed_s"]),
        ms_per_step=n4(1e3 * rec["elapsed_s"] / max(rec["steps_done"], 1)),
        device_h=n4(rec["elapsed_s"] / 3600.0),
        code=rec["code"],
        deepest_oil_in_wall_spacings=n4(deepest_wall),
        wall_containment_ok=bool(deepest_wall <= 0.5),
        max_id_residual_spacings=n4(max_jump),
    )
    wins = dict(
        early=summarise_win(early_rows) if early_rows else None,
        late=summarise_win(late_rows) if late_rows else None,
    )
    return meta, wins, rows, chance


def write_raw_sha256():
    lines = []
    for p in sorted(RAW.rglob("*")):
        if p.is_file():
            h = hashlib.sha256(p.read_bytes()).hexdigest()
            lines.append(f"{h}  {p.relative_to(RAW).as_posix()}")
    (HERE / "raw_sha256.txt").write_text("\n".join(lines) + "\n")


def main():
    m93 = json.loads((ROOT / "validation/runs/M1-093/summary.json").read_text())
    m95 = json.loads((ROOT / "validation/runs/M1-095/summary.json").read_text())

    tank = read_tank()
    ring = read_ring()

    fall_jobs = [("fall_noshift_two_sided", RAW / "fall_fall_noshift_two_sided")]
    shift_dir = RAW / "fall_fall_shift_first_term_two_sided"
    if (shift_dir / "record.json").exists():
        fall_jobs.append(("fall_shift_first_term_two_sided", shift_dir))

    falls = {}
    all_rows = []
    with concurrent.futures.ProcessPoolExecutor(max_workers=len(fall_jobs)) as ex:
        futs = {name: ex.submit(read_fall, name, d) for name, d in fall_jobs}
        for name, fut in futs.items():
            meta, wins, rows, chance = fut.result()
            falls[name] = dict(meta=meta, windows=wins, chance_point_check=chance)
            all_rows.extend(rows)

    # Check pass criteria for fall_noshift_two_sided
    ns = falls["fall_noshift_two_sided"]
    ns_late = ns["windows"]["late"]
    base_ns_df = m93["windows"]["noshift"]["late"]["delta_fold"]
    ns_reduction_pct = 100.0 * (1.0 - ns_late["delta_fold"] / base_ns_df) if ns_late else None
    ns_passed = bool(
        ns["meta"]["stopped"] is None
        and ns_late is not None
        and ns_late["delta_fold"] < 3.0
        and ns_reduction_pct is not None and ns_reduction_pct >= 70.0
        and ns_late["clump_clean_max"] < 5.0
        and ns["meta"]["wall_containment_ok"]
    )
    ns["delta_fold_reduction_pct"] = n4(ns_reduction_pct)
    ns["passed"] = ns_passed

    sh_passed = None
    if "fall_shift_first_term_two_sided" in falls:
        sh = falls["fall_shift_first_term_two_sided"]
        sh_late = sh["windows"]["late"]
        sh_passed = bool(
            sh["meta"]["stopped"] is None
            and sh_late is not None
            and sh_late["delta_fold"] < 3.0
            and sh_late["clump_clean_max"] < 5.0
            and sh["meta"]["wall_containment_ok"]
        )
        sh["passed"] = sh_passed

    # Verdict per RULES.md
    if not (tank["passed"] and ring["passed"]):
        verdict = "fail_regression"
    elif not ns_passed:
        verdict = "fail_folded_surface_cure"
    elif sh_passed:
        verdict = "pass_full_cure"
    else:
        verdict = "pass_noshift_fail_combined"

    summary = {
        "note": "LLM-built (R26/A26 executor), not expert-reviewed. M1-096 Marrone-gated two-sided density reset.",
        "verdict": verdict,
        "tank": tank,
        "ring": {
            "m1095_map_first_term": {
                "drag_D": m95["ring"]["map_first_term"]["drag_D"],
                "deepest_oil_in_wall_spacings": m95["ring"]["map_first_term"]["deepest_oil_in_wall_spacings"],
                "pressure_mean_end_pa": m95["ring"]["map_first_term"]["watch"]["pressure_mean_end_pa"],
                "inner_gap_end_pct": m95["ring"]["map_first_term"]["watch"]["inner_gap_end_pct"],
            },
            "m1096_map_first_term_two_sided": ring,
        },
        "fall": {
            "baselines_m1093": {
                "noshift_late": m93["windows"]["noshift"]["late"],
                "shift_late": m93["windows"]["shift"]["late"],
                "noshift_early": m93["windows"]["noshift"]["early"],
                "shift_early": m93["windows"]["shift"]["early"],
                "noshift_ms_per_step": n4(1e3 * m93["runs"]["noshift"]["elapsed_s"] / m93["runs"]["noshift"]["steps_done"]),
                "shift_ms_per_step": n4(1e3 * m93["runs"]["shift"]["elapsed_s"] / m93["runs"]["shift"]["steps_done"]),
            },
            "runs": falls,
        },
    }
    (HERE / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")

    # Write series.csv.gz (gzipped with mtime=0 for byte-identical determinism and < 100 kB in git)
    cols = list(all_rows[0].keys())
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols)
    w.writeheader()
    for row in all_rows:
        w.writerow({k: ("" if v is None else f"{v:.6g}" if isinstance(v, float) else v) for k, v in row.items()})
    with (HERE / "series.csv.gz").open("wb") as raw_f:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw_f, mtime=0) as gz:
            gz.write(buf.getvalue().encode("utf-8"))

    # Plot results.png
    m93_rows = {}
    with (ROOT / "validation/runs/M1-093/series.csv").open() as f:
        for row in csv.DictReader(f):
            m93_rows.setdefault(row["run"], []).append(row)

    def col_xy(rows_list, ykey):
        xs, ys = [], []
        for q in rows_list:
            v = q[ykey]
            if v is not None and v != "":
                xs.append(float(q["t"]))
                ys.append(float(v))
        return np.array(xs), np.array(ys)

    fig, axes = plt.subplots(1, 3, figsize=(14.5, 4.4), dpi=150)

    # Panel 1: noshift baseline vs two-sided reset
    ax = axes[0]
    t0, s0 = col_xy(m93_rows["noshift"], "surf_G")
    t0n, n0 = col_xy(m93_rows["noshift"], "never_G")
    ax.plot(t0, s0, color="#c0392b", ls="--", lw=1.4, label="M1-093 noshift surf")
    ax.plot(t0n, n0, color="#2980b9", ls="--", lw=1.4, label="M1-093 noshift never")
    ns_rows = [q for q in all_rows if q["run"] == "fall_noshift_two_sided"]
    t1, s1 = col_xy(ns_rows, "surf_G")
    t1n, n1 = col_xy(ns_rows, "never_G")
    ax.plot(t1, s1, color="#c0392b", lw=2.0, label="M1-096 two-sided surf")
    ax.plot(t1n, n1, color="#2980b9", lw=2.0, label="M1-096 two-sided never")
    ax.axvspan(1.5, 2.0, color="#ecf0f1", alpha=0.8, zorder=0)
    ax.axhline(0.0, color="#7f8c8d", lw=0.7)
    ax.set_title("Falling cube without shifting")
    ax.set_xlabel("time [s]")
    ax.set_ylabel("density gap G [%]")
    ax.legend(fontsize=7.5, loc="upper right")
    ax.grid(True, alpha=0.25)

    # Panel 2: shift baseline vs shift + first_term + two-sided reset
    ax = axes[1]
    t0s, s0s = col_xy(m93_rows["shift"], "surf_G")
    t0sn, n0s = col_xy(m93_rows["shift"], "never_G")
    ax.plot(t0s, s0s, color="#c0392b", ls="--", lw=1.4, label="M1-093 shift surf")
    ax.plot(t0sn, n0s, color="#2980b9", ls="--", lw=1.4, label="M1-093 shift never")
    if "fall_shift_first_term_two_sided" in falls:
        sh_rows = [q for q in all_rows if q["run"] == "fall_shift_first_term_two_sided"]
        t2, s2 = col_xy(sh_rows, "surf_G")
        t2n, n2 = col_xy(sh_rows, "never_G")
        ax.plot(t2, s2, color="#c0392b", lw=2.0, label="M1-096 shift+1st+2s surf")
        ax.plot(t2n, n2, color="#2980b9", lw=2.0, label="M1-096 shift+1st+2s never")
    ax.axvspan(1.5, 2.0, color="#ecf0f1", alpha=0.8, zorder=0)
    ax.axhline(0.0, color="#7f8c8d", lw=0.7)
    ax.set_title("Falling cube with shifting + first_term")
    ax.set_xlabel("time [s]")
    ax.set_ylabel("density gap G [%]")
    ax.legend(fontsize=7.5, loc="upper right")
    ax.grid(True, alpha=0.25)

    # Panel 3: calm-window bar comparison
    ax = axes[2]
    labels = ["M1-093\nnoshift", "M1-096\nnoshift+2s", "M1-093\nshift"]
    df_vals = [
        m93["windows"]["noshift"]["late"]["delta_fold"],
        ns_late["delta_fold"] if ns_late else 0.0,
        m93["windows"]["shift"]["late"]["delta_fold"],
    ]
    clean_vals = [
        m93["windows"]["noshift"]["late"]["clean_G"],
        ns_late["clean_G"] if ns_late else 0.0,
        m93["windows"]["shift"]["late"]["clean_G"],
    ]
    if "fall_shift_first_term_two_sided" in falls and falls["fall_shift_first_term_two_sided"]["windows"]["late"]:
        sh_l = falls["fall_shift_first_term_two_sided"]["windows"]["late"]
        labels.append("M1-096\nshift+1st+2s")
        df_vals.append(sh_l["delta_fold"])
        clean_vals.append(sh_l["clean_G"])
    x_pos = np.arange(len(labels))
    w_bar = 0.36
    b1 = ax.bar(x_pos - w_bar / 2, df_vals, w_bar, color="#c0392b", label="Delta_fold [pp]")
    b2 = ax.bar(x_pos + w_bar / 2, clean_vals, w_bar, color="#34495e", label="clean gap G [%]")
    ax.axhline(3.0, color="#27ae60", ls=":", lw=1.2, label="3.0 pp limit")
    for bars in (b1, b2):
        for b in bars:
            h = b.get_height()
            ax.text(b.get_x() + b.get_width() / 2, h + 0.25, f"{h:.2f}", ha="center", va="bottom", fontsize=7.5)
    ax.set_xticks(x_pos)
    ax.set_xticklabels(labels, fontsize=8)
    ax.set_ylabel("calm window (1.50-2.00 s) [pp or %]")
    ax.set_title(f"Calm summary (tank {tank['worst_pressure_error_pct']:.2f}%, ring D={ring['drag_D']:.3f})")
    ax.legend(fontsize=7.5, loc="upper right")
    ax.grid(True, axis="y", alpha=0.25)

    fig.tight_layout()
    fig.savefig(HERE / "results.png", dpi=150, metadata={"Software": ""})
    plt.close(fig)

    write_raw_sha256()
    print(json.dumps({"verdict": verdict, "tank": tank, "ring": ring,
                      "noshift_passed": ns_passed, "noshift_delta_fold": ns_late["delta_fold"] if ns_late else None,
                      "shift_passed": sh_passed}, indent=1))


if __name__ == "__main__":
    main()
