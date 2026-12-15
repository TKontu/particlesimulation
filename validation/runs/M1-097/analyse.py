#!/usr/bin/env python3
"""Analysis of M1-097 by RULES.md:
  python3 analyse.py RAW_DIR M1_081_RAW_DIR -> summary.json, history.png, splash.png, raw_sha256.txt

LLM-built (R26/A27 executor), not expert-reviewed.
Splash metrics reuse the exact functions of validation/runs/M1-064/analyse.py (commit 8f98e28) via
validation/runs/M1-068/analyse.py (commit 2d893c0), and clumps near the disk as in M1-077 / M1-081.
Guard backstop metrics follow RULES.md (decision 0016 item 5 adapted to 0.30 s)."""
import hashlib, json, math, os, pathlib, subprocess, sys, tempfile
import numpy as np

if len(sys.argv) != 3:
    sys.exit("usage: analyse.py RAW_DIR M1_081_RAW_DIR")

raw = pathlib.Path(sys.argv[1]).resolve()
r81 = pathlib.Path(sys.argv[2]).resolve()
here = pathlib.Path(__file__).resolve().parent
root = here.parents[2]

# Load exact M1-068 / M1-064 splash metric definitions from git (read-only).
sys.path.insert(0, str(here.parent / "M1-068"))
code68 = subprocess.run(
    ["git", "show", "2d893c0:validation/runs/M1-068/analyse.py"],
    cwd=here, check=True, capture_output=True, text=True,
).stdout
A = {"__file__": str(here.parent / "M1-068/x.py")}
with tempfile.NamedTemporaryFile(suffix=".bin") as dummy_walls:
    keep, sys.argv = sys.argv, ["x", str(raw), str(r81), str(r81), str(r81), str(r81), dummy_walls.name]
    exec(code68.split("\nKEYS = dict(")[0], A)
    sys.argv = keep

read, judge, centre, g, F, num, state, files = (
    A[k] for k in "read judge centre g F num state files".split()
)
tree, LIMITS, DP2 = g["cKDTree"], A["A"]["LIMITS"], 0.002
RUNAWAY_LIMIT = 0.01
GUARD_LIMITS = dict(
    uses_per_step_share=0.001,        # <= 0.1 %
    ever_put_back_share=0.01,         # <= 1 %
    impulse_share=0.01,               # <= 1 %
    growth_ratio=1.2,                 # <= 1.2x
    last_50ms_share=0.001,            # <= 0.1 %
    negligible_last_50ms=1e-5,        # < 0.001 % -> growth counts as none
)


def clumps_near_disk(a, dp):
    """M1-077 / M1-081: share of oil with another oil particle < 0.5 dp, outside the disk within 2 dp of it."""
    s, out, _ = g["regions"](a[:, :3], dp)
    near = out & (s < 2 * dp)
    if not near.any():
        return 0.0
    d = tree(a[:, :3]).query(a[:, :3], 2)[0][:, 1] < 0.5 * dp
    return float(d[near].mean())


def track_states(where, key):
    size = key[-3:]
    dp = float(size[:-2]) / 1e3
    centre(size)
    rows = []
    for p in files(where, key):
        t, a = state(p)
        rows.append(dict(
            t=t,
            rim=g["dipped"](a, dp)["rim_dipped"],
            clumps=clumps_near_disk(a, dp),
            deep={k: v[1] for k, v in g["deepest"](a[:, :3], dp).items()},
            above_9=int((np.linalg.norm(a[:, 3:6], axis=1) > 9.0).sum()),
        ))
    return rows


def guard_analysis(rec, window_s=0.05):
    """Guard backstop metrics from record.json (guard_series, wall_map_guard, loads_by_group, disk)."""
    wmg = rec.get("wall_map_guard")
    if not wmg:
        return None
    n0 = rec["initial_particles"]
    steps_done = max(int(rec["steps_done"]), 1)
    end_s = float(rec["end_time_s"])
    groups = rec.get("wall_groups", ["housing", "disk", "collector_tank"])
    ng = len(groups)

    uses_total = int(wmg["uses"])
    ever = int(wmg["liquid_particles_ever_put_back"])
    most_one = int(wmg.get("most_uses_of_one_particle") or 0)
    uses_per_step = uses_total / steps_done
    uses_per_step_share = uses_total / (steps_done * n0)
    ever_share = ever / n0

    # Per-group guard totals.
    totals = wmg["totals"]
    guard_imp_vecs = [np.array(t["impulse_n_s"], float) for t in totals]
    guard_imp_mags = [float(np.linalg.norm(v)) for v in guard_imp_vecs]
    guard_imp_sum_mag = float(sum(guard_imp_mags))
    guard_moved_total = float(sum(t["moved_m"] for t in totals))
    guard_energy_total = float(sum(t["energy_j"] for t in totals))

    # Total wall impulse per group from sampled loads_by_group (trapezoidal integration).
    lbg = rec.get("loads_by_group", [])
    t_l = np.array([row[0] for row in lbg], float)
    f_l = np.array([row[1] for row in lbg], float)  # shape (N, ng, 3)
    wall_imp_vecs = []
    wall_imp_mags = []
    wall_imp_l1 = []
    for gi in range(ng):
        if len(t_l) >= 2:
            vec = np.trapezoid(f_l[:, gi, :], t_l, axis=0)
            l1 = float(np.trapezoid(np.linalg.norm(f_l[:, gi, :], axis=1), t_l))
        else:
            vec = np.zeros(3)
            l1 = 0.0
        wall_imp_vecs.append(vec)
        wall_imp_mags.append(float(np.linalg.norm(vec)))
        wall_imp_l1.append(l1)
    wall_imp_sum_mag = float(sum(wall_imp_mags))
    impulse_share = guard_imp_sum_mag / wall_imp_sum_mag if wall_imp_sum_mag > 0 else float("nan")

    # Disk-only impulse and angular impulse ratios (reported for transparency).
    disk_imp_share = guard_imp_mags[1] / wall_imp_mags[1] if ng > 1 and wall_imp_mags[1] > 0 else None
    disk_rows = np.array([[q[0], -q[2]] for q in rec["disk"]], float)
    disk_ang_imp = float(np.trapezoid(np.abs(disk_rows[:, 1]), disk_rows[:, 0])) if len(disk_rows) >= 2 else 0.0
    # Guard torque impulse about disk axis (z-axis through disk centre).
    dp = rec["case"]["spacing_m"]
    c_disk = np.array(rec["case"]["bodies"][0]["shape"]["cylinder"]["centre_m"], float)
    guard_disk_m0 = np.array(totals[1]["moment_origin_nm_s"], float) if ng > 1 else np.zeros(3)
    guard_disk_j = guard_imp_vecs[1] if ng > 1 else np.zeros(3)
    # Moment about c_disk: M_c = M_0 - c_disk x J
    guard_disk_mc = guard_disk_m0 - np.cross(c_disk, guard_disk_j)
    guard_disk_torque_imp = abs(float(guard_disk_mc[2]))
    guard_disk_torque_share = guard_disk_torque_imp / disk_ang_imp if disk_ang_imp > 0 else None

    # Hydrostatic weight impulse reference: M_oil * g * T.
    rho0 = float(rec["case"]["density_kg_m3"])
    grav = float(rec["case"]["wcsph"]["gravity_m_s2"])
    weight_imp = n0 * (dp ** 3) * rho0 * grav * end_s
    impulse_over_weight = guard_imp_sum_mag / weight_imp if weight_imp > 0 else None

    # Per-window (50 ms) guard uses from guard_series.
    gs = rec.get("guard_series", [])
    pts = [(0.0, 0, [0] * ng)] + [(float(r[0]), int(r[1]), [int(x) for x in r[2]]) for r in gs]
    if pts[-1][1] < steps_done:
        pts.append((end_s, steps_done, [int(t["uses"]) for t in totals]))

    def sample_at(target_t):
        # Closest sample with t <= target_t (exact at 0 and end_s).
        best = pts[0]
        for p in pts:
            if p[0] <= target_t + 1e-9:
                best = p
            else:
                break
        return best

    n_win = max(1, int(round(end_s / window_s)))
    windows = []
    for wi in range(n_win):
        t0, t1 = wi * window_s, min((wi + 1) * window_s, end_s)
        p0, p1 = sample_at(t0), sample_at(t1)
        ds = max(p1[1] - p0[1], 1)
        du_g = [p1[2][gi] - p0[2][gi] for gi in range(ng)]
        du = sum(du_g)
        windows.append(dict(
            from_s=num(t0, 3),
            to_s=num(t1, 3),
            actual_from_s=num(p0[0], 5),
            actual_to_s=num(p1[0], 5),
            steps=ds,
            uses=du,
            uses_by_group={groups[gi]: du_g[gi] for gi in range(ng)},
            uses_per_step=num(du / ds, 4),
            share_of_liquid_per_step=num(du / (ds * n0), 5),
            share_by_group={groups[gi]: num(du_g[gi] / (ds * n0), 5) for gi in range(ng)},
        ))

    last_win = windows[-1]
    last_share = float(last_win["uses"]) / (last_win["steps"] * n0)
    if last_share < GUARD_LIMITS["negligible_last_50ms"]:
        growth_ratio = 0.0
        growth_note = "negligible (< 0.001 % in last 0.05 s)"
        growth_met = True
    else:
        growth_ratio = last_share / uses_per_step_share if uses_per_step_share > 0 else float("inf")
        growth_note = f"{growth_ratio:.3f}x whole-run share"
        growth_met = (growth_ratio <= GUARD_LIMITS["growth_ratio"]) and (last_share <= GUARD_LIMITS["last_50ms_share"])

    met = dict(
        uses_per_step=bool(uses_per_step_share <= GUARD_LIMITS["uses_per_step_share"]),
        ever_put_back=bool(ever_share <= GUARD_LIMITS["ever_put_back_share"]),
        impulse=bool(impulse_share <= GUARD_LIMITS["impulse_share"]),
        growth=bool(growth_met),
    )

    by_group = {}
    for gi, name in enumerate(groups):
        u_g = int(totals[gi]["uses"])
        by_group[name] = dict(
            uses=u_g,
            uses_per_step=num(u_g / steps_done, 4),
            share_of_liquid_per_step=num(u_g / (steps_done * n0), 5),
            guard_impulse_n_s=num(guard_imp_mags[gi], 4),
            wall_impulse_n_s=num(wall_imp_mags[gi], 4),
            impulse_share=num(guard_imp_mags[gi] / wall_imp_mags[gi], 4) if wall_imp_mags[gi] > 0 else None,
            moved_m=num(totals[gi]["moved_m"], 4),
            mean_moved_spacings=num((totals[gi]["moved_m"] / u_g) / dp, 4) if u_g > 0 else 0.0,
            energy_j=num(totals[gi]["energy_j"], 4),
        )

    return dict(
        uses=uses_total,
        uses_per_step=num(uses_per_step, 4),
        uses_per_step_share=num(uses_per_step_share, 5),
        uses_per_step_percent=num(100.0 * uses_per_step_share, 4),
        ever_put_back=ever,
        ever_put_back_share=num(ever_share, 5),
        ever_put_back_percent=num(100.0 * ever_share, 4),
        most_uses_of_one_particle=most_one,
        guard_impulse_sum_mag_n_s=num(guard_imp_sum_mag, 4),
        wall_impulse_sum_mag_n_s=num(wall_imp_sum_mag, 4),
        impulse_share=num(impulse_share, 5),
        impulse_percent=num(100.0 * impulse_share, 4),
        impulse_denominator="sum_g ||integral F_wall,g(t) dt|| over housing, disk, collector_tank",
        disk_only_impulse_percent=num(100.0 * disk_imp_share, 4) if disk_imp_share is not None else None,
        disk_torque_impulse_percent=num(100.0 * guard_disk_torque_share, 4) if guard_disk_torque_share is not None else None,
        impulse_over_bath_weight_percent=num(100.0 * impulse_over_weight, 4) if impulse_over_weight is not None else None,
        energy_j=num(guard_energy_total, 4),
        mean_moved_spacings=num((guard_moved_total / uses_total) / dp, 4) if uses_total > 0 else 0.0,
        last_50ms_share=num(last_share, 5),
        last_50ms_percent=num(100.0 * last_share, 4),
        growth_ratio=num(growth_ratio, 4),
        growth_note=growth_note,
        by_50ms=windows,
        by_group=by_group,
        met=met,
        is_backstop=all(met.values()),
    )


def removed_and_collected(rec):
    """M1-084 removed / collected oil summary."""
    l = rec["ledger"]
    n0 = rec["initial_particles"]
    dp = rec["case"]["spacing_m"]
    rho0 = rec["case"]["density_kg_m3"]
    mp = rho0 * dp ** 3
    end_s = float(rec["end_time_s"])
    rem, col = int(l["excluded"]), int(l["drained"])
    return dict(
        removed_particles=rem,
        collected_particles=col,
        initial_particles=n0,
        removed_share=num(rem / n0, 5),
        removed_percent=num(100.0 * rem / n0, 4),
        removed_mL=num(rem * dp ** 3 * 1e6, 3),
        removed_kg=num(rem * mp, 4),
        collected_kg=num(col * mp, 4),
        removed_over_collected=num(rem / col, 4) if col > 0 else None,
        balance_exact=bool(n0 + l["emitted"] == l["active"] + l["captured"] + l["drained"] + l["excluded"]),
        ledger_closes_every_step=bool(rec["ledger_closes_every_step"]),
        end_time_s=num(end_s, 4),
    )


def summarise_case(where, key):
    run, rec = read(where, key)
    tr = track_states(where, key)
    late = [m for m in tr if m["t"] >= 0.1 - 1e-6] or tr[-1:]
    clumps = dict(mean=num(np.mean([m["clumps"] for m in late]), 4), last=num(tr[-1]["clumps"], 4))
    met_splash = judge(run)["met"]
    met_splash.pop("clumps", None)
    met_splash["clumps_near_the_disk"] = bool(clumps["mean"] < LIMITS["clumps"] and clumps["last"] < LIMITS["clumps"])
    rc = removed_and_collected(rec)
    met_splash["oil_excluded"] = bool(rc["removed_share"] <= RUNAWAY_LIMIT)
    grd = guard_analysis(rec)
    return dict(
        run=run,
        rec=rec,
        track=tr,
        clumps_near_the_disk=clumps,
        removed_and_collected=rc,
        guard=grd,
        splash_met=met_splash,
    )


# ---- Analyse 4 mm sanity check, 2 mm main run, and stored M1-081 2 mm baseline.
res4 = summarise_case(raw, "both_4mm")
res2 = summarise_case(raw, "both_2mm")
base2 = summarise_case(r81, "both_2mm")

# Run M1-084 check.py on the 2 mm record for the official removal-rate comparison.
m84_proc = subprocess.run(
    [sys.executable, "-I", str(root / "validation/runs/M1-084/check.py"), str(raw / "both_2mm/record.json")],
    capture_output=True, text=True,
)
m84_text = (m84_proc.stdout + m84_proc.stderr).strip()

# Required splash limits (dipped_rim reported for information per proposed decision 0020).
REQUIRED_SPLASH = (
    "reaches_the_end", "oil_excluded", "no_oil_in_walls",
    "clumps_near_the_disk", "torque", "window",
)
splash_missed_required = [k for k in REQUIRED_SPLASH if not res2["splash_met"][k]]
guard_missed = [k for k, ok in res2["guard"]["met"].items() if not ok]

if not res2["splash_met"]["reaches_the_end"]:
    outcome = "stopped before 0.30 s"
elif not res2["splash_met"]["no_oil_in_walls"]:
    outcome = "oil-in-walls limit missed"
elif guard_missed:
    outcome = f"guard not a backstop ({', '.join(guard_missed)})"
elif splash_missed_required:
    outcome = f"guard backstop met, but splash limit missed ({', '.join(splash_missed_required)})"
else:
    outcome = "clears wall blocker: oil in walls <= 0.5 dp, guard is a non-growing backstop, and all required splash limits met"

# Raw file SHA-256 manifest (sorted, relative paths only, no local paths).
raw_hashes = []
for sub in ("both_4mm", "both_2mm"):
    d = raw / sub
    for p in sorted(d.iterdir()):
        if p.is_file() and p.name != "log":
            h = hashlib.sha256(p.read_bytes()).hexdigest()
            raw_hashes.append((f"{sub}/{p.name}", h, p.stat().st_size))
(here / "raw_sha256.txt").write_text(
    "".join(f"{h}  {name}\n" for name, h, _ in raw_hashes)
)

# Compact summary JSON.
def strip_rec(entry):
    r = entry["run"]
    rec = entry["rec"]
    return dict(
        end_time_s=r["end_time_s"],
        stopped=r["stopped"],
        steps_done=rec["steps_done"],
        dt_s=rec["dt_s"],
        ms_per_step=r["ms_per_step"],
        elapsed_s=num(rec["elapsed_s"], 4),
        device_memory_mib=num(rec.get("device_memory_mib", 0.0), 4),
        wall_map=rec.get("wall_map"),
        filled=r["filled"],
        filled_last=r["filled_last"],
        parts=r["parts"],
        torque_nm=r["torque_nm"],
        at_window_mL=r["at_window_mL"],
        above_axis_free_mL=r["above_axis_free_mL"],
        fastest_oil_m_s=r["fastest_oil_m_s"],
        in_walls=r["in_walls"],
        bath=r["bath"],
        clumps_near_the_disk=entry["clumps_near_the_disk"],
        removed_and_collected=entry["removed_and_collected"],
        guard=entry["guard"],
        splash_met=entry["splash_met"],
        deepest_by_state=r["deepest_by_state"],
    )

summary = dict(
    note="LLM-built (R26/A27 executor), not expert-reviewed. Rules: RULES.md. One run per spacing. No flow is compared with the measurement.",
    revision=res2["rec"].get("code_revision"),
    device_time_h=num((res4["rec"]["elapsed_s"] + res2["rec"]["elapsed_s"]) / 3600.0, 3),
    verdict=dict(
        outcome=outcome,
        wall_blocker_cleared=bool(not splash_missed_required and not guard_missed),
        guard_is_backstop=res2["guard"]["is_backstop"],
        guard_missed=guard_missed,
        splash_required_missed=splash_missed_required,
        dipped_rim_met_provisional=res2["splash_met"]["dipped_rim"],
        m1_084_check_rc=m84_proc.returncode,
        m1_084_check_output=m84_text,
    ),
    limits=dict(splash=LIMITS, runaway_share=RUNAWAY_LIMIT, guard=GUARD_LIMITS),
    run_4mm=strip_rec(res4),
    run_2mm=strip_rec(res2),
    baseline_m1_081_2mm=strip_rec(base2),
    raw_file_count=len(raw_hashes),
    raw_total_bytes=sum(sz for _, _, sz in raw_hashes),
)
(here / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")

# ---- Deterministic plots (matplotlib Agg, fixed metadata).
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle

INK, MUTED, BLUE, RED, GREEN, ORANGE = "#3a3936", "#8b8a84", "#257de0", "#c0392b", "#2e7d32", "#d97706"
plt.rcParams.update({
    "font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
    "axes.edgecolor": "#c3c2b7", "text.color": INK, "axes.labelcolor": INK,
    "xtick.color": INK, "ytick.color": INK, "figure.facecolor": "#fcfcfb",
    "axes.facecolor": "#fcfcfb",
})
META = {"Software": "M1-097 analyse.py"}

# Figure 1: 4-panel time history (guard uses/step by 50 ms, deepest oil in wall, torque, dipped rim cover).
fig, ax = plt.subplots(4, 1, figsize=(9.2, 11.2), constrained_layout=True, sharex=True)

wins = res2["guard"]["by_50ms"]
w_mid = [0.5e3 * (w["from_s"] + w["to_s"]) for w in wins]
w_pct = [100.0 * w["share_of_liquid_per_step"] for w in wins]
w_disk = [100.0 * w["share_by_group"].get("disk", 0.0) for w in wins]
w_hous = [100.0 * w["share_by_group"].get("housing", 0.0) for w in wins]
w_tank = [100.0 * w["share_by_group"].get("collector_tank", 0.0) for w in wins]
ax[0].bar(w_mid, w_disk, width=42, color=BLUE, alpha=0.85, label="disk")
ax[0].bar(w_mid, w_hous, width=42, bottom=w_disk, color=ORANGE, alpha=0.85, label="housing")
ax[0].bar(w_mid, w_tank, width=42, bottom=np.array(w_disk) + np.array(w_hous), color=GREEN, alpha=0.85, label="collector tank")
ax[0].axhline(0.1, color=RED, lw=1.1, ls=":", label="limit 0.1 %")
ax[0].axhline(res2["guard"]["uses_per_step_percent"], color=INK, lw=1.0, ls="--", label=f"whole-run mean ({res2['guard']['uses_per_step_percent']:.4g} %)")
ax[0].set(ylabel="guard uses / step [% of oil]", ylim=(0, max(0.115, max(w_pct) * 1.25)))
ax[0].legend(frameon=False, loc="upper left", ncol=3, fontsize=8.5)

tr2, tr81 = res2["track"], base2["track"]
ax[1].plot([1e3 * m["t"] for m in tr2], [max(m["deep"].values()) for m in tr2], color=BLUE, lw=2, label="M1-097 exact-wall map + guard")
ax[1].plot([1e3 * m["t"] for m in tr81], [max(m["deep"].values()) for m in tr81], color=MUTED, lw=1.8, ls="--", label="M1-081 wall particles")
ax[1].axhline(0.5, color=RED, lw=1.1, ls=":", label="limit 0.5 dp")
ax[1].set(ylabel="deepest oil in wall [spacings]", ylim=(0, None))
ax[1].legend(frameon=False, loc="upper left", fontsize=9)

smooth = lambda q: np.convolve(q, np.ones(15) / 15, "valid") if len(q) >= 15 else q
d2 = np.array([[q[0], -q[2]] for q in res2["rec"]["disk"]], float)
d81 = np.array([[q[0], -q[2]] for q in base2["rec"]["disk"]], float)
ax[2].plot(1e3 * smooth(d2[:, 0]), smooth(d2[:, 1]), color=BLUE, lw=2)
ax[2].plot(1e3 * smooth(d81[:, 0]), smooth(d81[:, 1]), color=MUTED, lw=1.8, ls="--")
ax[2].axhline(0.10, color=RED, lw=1.1, ls=":")
ax[2].set(ylabel="torque on disk [N m]", ylim=(0, None))

ax[3].plot([1e3 * m["t"] for m in tr2], [100.0 * m["rim"] for m in tr2], color=BLUE, lw=2)
ax[3].plot([1e3 * m["t"] for m in tr81], [100.0 * m["rim"] for m in tr81], color=MUTED, lw=1.8, ls="--")
ax[3].axhline(50.0, color=RED, lw=1.1, ls=":")
ax[3].set(ylabel="dipped rim cover [%]", ylim=(0, 100), xlabel="time [ms] (full speed from 100 ms)")
fig.savefig(here / "history.png", dpi=100, metadata=META)
plt.close(fig)

# Figure 2: End-state slice comparison (M1-097 vs M1-081 at 300 ms).
fig, ax = plt.subplots(1, 2, figsize=(12.2, 5.8), constrained_layout=True, sharey=True)
c2 = centre("2mm")
for k, (title, where) in enumerate([
    ("M1-097 exact-wall map + guard (300 ms)", raw),
    ("M1-081 wall particles baseline (300 ms)", r81),
]):
    T, a = state(files(where, "both_2mm")[-1])
    q = (a[:, :3] - c2) * 1e3
    cut = np.abs(q[:, 2]) < 2.0
    ax[k].add_patch(Circle((0, 0), 80.5, fc="#d9d8d1", ec=INK, lw=1.2, zorder=0))
    ax[k].axhline(-60.4, color=MUTED, lw=0.8, ls=":")
    ax[k].set(aspect="equal", xlabel="from axis [mm]", xlim=(-134, 130), ylim=(-140, 128), title=title)
    dots = ax[k].scatter(
        q[cut, 0], q[cut, 1], c=np.linalg.norm(a[cut, 3:6], axis=1),
        s=6, cmap="Blues", vmin=-2, vmax=10, linewidths=0.15, edgecolors=MUTED,
    )
ax[0].set(ylabel="above axis [mm]")
fig.colorbar(dots, ax=ax[1], label="speed [m/s]", shrink=0.8)
fig.savefig(here / "splash.png", dpi=90, metadata=META)
plt.close(fig)

print(json.dumps(summary["verdict"], indent=2))
