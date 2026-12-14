#!/usr/bin/env python3
"""Analysis of M1-081 by RULES.md: analyse.py RAW M1_073_RAW M1_065_RAW M1_064_RAW M1_062_RAW M1_056_RAW WALLS_2MM -> summary.json, history.png, splash.png. LLM-built.
Measures, limits and judgement are the functions of validation/runs/M1-064/analyse.py (commit 8f98e28), through M1-068/analyse.py (commit 2d893c0); clumps near the disk as in M1-077. Read from git and not copied."""
import json, pathlib, subprocess, sys
import numpy as np

new, r73, r65, r64, r62, r56 = (pathlib.Path(a).resolve() for a in sys.argv[1:7])
here = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "M1-068"))
code = subprocess.run(["git", "show", "2d893c0:validation/runs/M1-068/analyse.py"], cwd=here, check=True, capture_output=True, text=True).stdout
A = {"__file__": str(here.parent / "M1-068/x.py")}
keep, sys.argv = sys.argv, ["x", str(new), str(r65), str(r64), str(r62), str(r56), sys.argv[7]]
exec(code.split("\nKEYS = dict(")[0], A)                                               # definitions only
sys.argv = keep
read, judge, centre, g, F, num, state, files = (A[k] for k in "read judge centre g F num state files".split())
tree, LIMITS, DP = g["cKDTree"], A["A"]["LIMITS"], 0.002
PERCENT, MASS, OMEGA = 0.01, 885 * DP**3, 104.71975511965977


def same_run(a, b, until=np.inf):
    """Frames, states and series of two runs up to a time, byte for byte (frames: only for whole runs)."""
    names = [p.name for p in sorted(b.glob("*")) if p.name.startswith("state_") and p.name != "state_999.bin" and state(p)[0] <= until or p.name.startswith("frame_") and until == np.inf]
    p, q = (json.loads((x / "record.json").read_text()) for x in (a, b))
    cut = lambda r, k: json.dumps([v for v in r[k] if v[0] <= until])
    return dict(files=len(names), identical=sum((a / n).exists() and (a / n).read_bytes() == (b / n).read_bytes() for n in names),
                series_identical={k: cut(p, k) == cut(q, k) for k in ("umax", "disk", "flow")}, samples=len([v for v in q["umax"] if v[0] <= until]), same_step_size=p["dt_s"] == q["dt_s"])


def clumps(a):
    """M1-077: share of oil with other oil nearer than half a spacing, outside the disk within two spacings of it."""
    s, out, _ = g["regions"](a[:, :3], DP)
    n, d = out & (s < 2 * DP), tree(a[:, :3]).query(a[:, :3], 2)[0][:, 1] < 0.5 * DP
    return float(d[n].mean()) if n.any() else 0.0


def track(where, key):
    centre("2mm")
    return [dict(t=t, rim=g["dipped"](a, DP)["rim_dipped"], clumps=clumps(a), deep={k: v[1] for k, v in g["deepest"](a[:, :3], DP).items()}, above_9=int((np.linalg.norm(a[:, 3:6], axis=1) > 9).sum()))
            for t, a in map(state, files(where, key))]


check = same_run(new / "both_4mm", r73 / "both_4mm")
check["excluded"] = json.loads((new / "both_4mm/record.json").read_text())["ledger"]["excluded"]
out = dict(note="LLM-built. Rules: RULES.md. One run. No flow is compared with the measurement. Excluded oil is missing from the measures of the run.", check_4mm_repeats_m1_073=check)

run, rec = read(new, "both_2mm")
old, oldrec = read(r73, "both_2mm")
c = centre("2mm")
dt, n0, l = rec["dt_s"], rec["initial_particles"], rec["ledger"]
E = np.array(rec["excluded"], float).reshape(-1, 8)
first = E[0, 0] * dt if len(E) else np.inf
out["same_as_m1_073_until_the_first_exclusion"] = same_run(new / "both_2mm", r73 / "both_2mm", min(first, oldrec["end_time_s"] - 51 * dt) - 51 * dt)

# ---- limits
now, before = track(new, "both_2mm"), track(r73, "both_2mm")
late = [m for m in now if m["t"] >= 0.1 - 1e-6] or now[-1:]
met = judge(run)["met"]
met.pop("clumps")
near = dict(mean=num(np.mean([m["clumps"] for m in late]), 3), last=num(now[-1]["clumps"], 3))
met["clumps_near_the_disk"] = bool(near["mean"] < LIMITS["clumps"] and near["last"] < LIMITS["clumps"])
share = l["excluded"] / n0
met["oil_excluded"] = bool(share <= PERCENT)

# ---- the excluded oil
t, x, v = E[:, 0] * dt, E[:, 2:5] - c, E[:, 5:8]
end = rec["end_time_s"]
s, outside, _ = g["regions"](E[:, 2:5], DP)
space = np.floor(g.get("HOUSING", np.array([0.394, 0.266, 0.104])) / DP * (1 + 1e-9)) * DP
lo, hi = np.array([0.264, 0.0, 0.02]), np.array([0.344, 0.266, 0.084])
p = E[:, 2:5]
depth = dict(disk=np.minimum(F.RAD - np.hypot(x[:, 0], x[:, 1]), F.WID / 2 - np.abs(x[:, 2])), tank=np.minimum(p - lo, hi - p).min(1), housing=-np.minimum(p, space - p).min(1)) if len(E) else {}
inside = np.any([d > 0 for d in depth.values()], axis=0) if len(E) else np.zeros(0, bool)
on = ~inside & (s < 2 * DP)
angle = np.degrees(np.arctan2(x[:, 0], -x[:, 1]))                                      # from the lowest point, positive where the rim comes up
last, prior = int((t > end - 0.05).sum()), int(((t > end - 0.1) & (t <= end - 0.05)).sum())
grows = "cannot be told" if last + prior < 20 else "grows" if last >= 1.25 * prior else "falls" if last <= 0.8 * prior else "steady"
rate = last / n0 / 0.05
ahead = {f"{T:g}_s": num(share + rate * (T - end), 3) for T in (3, 5)}
pct = lambda q: [num(z, 3) for z in np.percentile(q, (10, 50, 90))] if len(q) else None


def company(a, b):
    """Share of excluded particles with another one excluded a to b s before, within 6 mm of its place turned with the disk."""
    hit = 0
    for i in range(len(E)):
        back = t[i] - t
        j = np.flatnonzero((back >= a) & (back <= b) & (np.arange(len(E)) != i))
        w = OMEGA * back[j]
        q = np.stack([np.cos(w) * x[j, 0] - np.sin(w) * x[j, 1], np.sin(w) * x[j, 0] + np.cos(w) * x[j, 1], x[j, 2]], 1)
        hit += bool(len(j)) and bool((np.linalg.norm(q - x[i], axis=1) < 0.006).any())
    return num(hit / len(E), 3) if len(E) else None


disk = np.array([[q[0], -q[2]] for q in rec["disk"]])
step = np.rint(disk[:, 0] / dt).astype(int) + 1                                        # the load is that of this step; oil excluded in step k is missing from step k + 1 on
with_one = np.array([((E[:, 0] >= a) & (E[:, 0] < b)).any() for a, b in zip(step[:-1], step[1:])])
jump, phase = np.abs(np.diff(disk[:, 1])), disk[1:, 0] >= min(first, end) - 1e-9
median = lambda q: num(np.median(q), 3) if len(q) else None
spin = float((MASS * (x[:, 0] * v[:, 1] - x[:, 1] * v[:, 0])).sum())
window = lambda a, b: num(disk[(disk[:, 0] >= a) & (disk[:, 0] < b), 1].mean(), 3) if ((disk[:, 0] >= a) & (disk[:, 0] < b)).any() else None
bins = np.arange(0.10, end + 1e-9, 0.01)
out["excluded"] = dict(particles=l["excluded"], listed=len(E), of=n0, share=num(share, 4), volume_mL=num(l["excluded"] * DP**3 * 1e6, 3), limit_share=PERCENT, first_at_s=num(first) if len(E) else None, last_at_s=num(t[-1]) if len(E) else None,
    balance=dict(initial=n0, returned=l["emitted"], in_the_pool=l["active"], captured=l["captured"], drained=l["drained"], excluded=l["excluded"], exact=n0 + l["emitted"] == l["active"] + l["captured"] + l["drained"] + l["excluded"], every_step=rec["ledger_closes_every_step"]),
    per_10_ms=[[num(a, 3), int(((t > a) & (t <= a + 0.01)).sum())] for a in bins[:-1]], last_50_ms=last, the_50_ms_before=prior, rate=grows, share_per_s_at_the_end=num(rate, 3), share_at_this_rate=ahead,
    reaches_1_percent_at_s=num(end + (PERCENT - share) / rate, 3) if rate > 0 else None,
    where=dict(in_a_wall=int(inside.sum()), in_which={k: int((d > 0).sum()) for k, d in depth.items()}, deepest_spacings={k: num(max(d.max(), 0) / DP, 3) for k, d in depth.items()}, on_the_disk=int(on.sum()), elsewhere=int((~inside & ~on).sum())),
    degrees_from_the_lowest_point_p10_50_90=pct(angle), side_going_down=int((angle < 0).sum()), speed_m_s_p10_50_90_max=(pct(np.linalg.norm(v, axis=1)) or []) + ([num(np.linalg.norm(v, axis=1).max(), 4)] if len(E) else []),
    each_columns=["t_s", "step", "id", "x_m", "y_m", "z_m", "speed_m_s", "degrees_from_the_lowest_point", "off_the_rim_spacings"],
    each=[[num(t[i], 5), int(E[i, 0]), int(E[i, 1]), *(num(z) for z in p[i]), num(np.linalg.norm(v[i]), 5), num(angle[i], 3), num((np.hypot(x[i, 0], x[i, 1]) - F.RAD) / DP, 3)] for i in range(min(len(E), 200))],
    neighbours=dict(with_another_within_1_ms_and_6_mm=company(0, 0.001), the_same_5_to_6_ms_before_as_a_control=company(0.005, 0.006), largest_number_in_one_step=int(np.unique(E[:, 0], return_counts=True)[1].max()) if len(E) else 0),
    torque=dict(angular_momentum_taken_along_nms=num(spin, 3), as_a_mean_torque_nm=num(spin / (end - first), 3) if len(E) else None, median_change_between_samples_nm=dict(with_an_exclusion=median(jump[phase & with_one]), without=median(jump[phase & ~with_one]), pairs=[int((phase & with_one).sum()), int((phase & ~with_one).sum())])))
out["torque_by_50_ms"] = [[num(a, 3), window(a, a + 0.05)] for a in np.arange(0.1, end - 1e-9, 0.05)]
out["dipped_rim_by_50_ms"] = [[num(a, 3), num(np.mean([m["rim"] for m in now if a - 1e-6 <= m["t"] < a + 0.05 - 1e-6] or [np.nan]), 3)] for a in np.arange(0.1, end - 1e-9, 0.05)]
out["above_9_m_s_per_state_by_50_ms"] = [[num(a, 3), num(np.mean([m["above_9"] for m in now if a - 1e-6 <= m["t"] < a + 0.05 - 1e-6] or [np.nan]), 3)] for a in np.arange(0.1, end - 1e-9, 0.05)]

missed = [k for k, ok in met.items() if not ok]
stop = rec["stopped"]
too_much = bool(stop and "of the initial oil" in stop)
out["verdict"] = dict(reaches_0_30_s=not stop, stopped=stop, met=met, missed=missed, clumps_near_the_disk=near,
    m1_035="does not start: taking the fast oil out does not carry the run, the cause comes first" if too_much else "does not start: the stop comes first" if stop else f"does not start: {', '.join(missed)}" if missed
    else "does not start: a run of 3 s would pass 1 %" if ahead["3_s"] > PERCENT else "can start, with the excluded share in every report")
out["limits"], out["run_2mm"], out["m1_073_2mm"] = LIMITS, run, {k: old[k] for k in ("end_time_s", "stopped", "filled", "filled_last", "parts", "torque_nm", "in_walls", "bath", "to_the_stop") if k in old}
out["device_time_h"] = num(sum(json.loads((new / k / "record.json").read_text())["elapsed_s"] for k in ("both_4mm", "both_2mm")) / 3600, 3)
out["raw_sha256"] = {}
import hashlib
for q in ("both_4mm/record.json", "both_2mm/record.json", "both_2mm/" + files(new, "both_2mm")[-1].name):
    out["raw_sha256"][q] = hashlib.sha256((new / q).read_bytes()).hexdigest()
(here / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps({k: out[k] for k in ("check_4mm_repeats_m1_073", "same_as_m1_073_until_the_first_exclusion", "excluded", "torque_by_50_ms", "dipped_rim_by_50_ms", "above_9_m_s_per_state_by_50_ms", "verdict", "device_time_h")}, indent=1))
print({a: run[a] for a in ("end_time_s", "filled", "filled_last", "parts", "torque_nm", "at_window_mL", "in_walls", "bath", "ms_per_step")})

# ---- pictures
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle

INK, MUTED, BLUE, RED = "#52514e", "#8b8a84", "#257de0", "#c0392b"
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#c3c2b7", "text.color": INK, "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK, "figure.facecolor": "#fcfcfb", "axes.facecolor": "#fcfcfb"})
fig, ax = plt.subplots(4, 1, figsize=(9, 11), constrained_layout=True, sharex=True)
ax[0].step(np.r_[0, 1e3 * t, 1e3 * end], 100 * np.r_[0, np.arange(1, len(E) + 1), len(E)] / n0, where="post", color=BLUE, lw=2)
ax[0].set(ylabel="oil taken out [% of all]", ylim=(0, None))
smooth = lambda q: np.convolve(q, np.ones(15) / 15, "valid")
o = np.array([[q[0], -q[2]] for q in oldrec["disk"]])
for a, pick, lim in ((ax[1], lambda m: 100 * m["rim"], 50), (ax[3], lambda m: max(m["deep"].values()), 0.5)):
    a.plot([1e3 * m["t"] for m in now], [pick(m) for m in now], color=BLUE, lw=2, label="this run")
    a.plot([1e3 * m["t"] for m in before], [pick(m) for m in before], color=MUTED, lw=2, ls="--", label="M1-073, stopped")
    a.axhline(lim, color=RED, lw=1, ls=":", label="limit")
ax[2].plot(1e3 * smooth(disk[:, 0]), smooth(disk[:, 1]), color=BLUE, lw=2)
ax[2].plot(1e3 * smooth(o[:, 0]), smooth(o[:, 1]), color=MUTED, lw=2, ls="--")
ax[2].axhline(0.1, color=RED, lw=1, ls=":")
ax[1].set(ylabel="rim below the level covered [%]", ylim=(0, None))
ax[2].set(ylabel="torque on the disk [N m]", ylim=(0, None))
ax[3].set(ylabel="deepest oil in a wall [spacings]", ylim=(0, None), xlabel="time [ms] (full speed from 100)")
ax[1].legend(frameon=False, loc="lower right", fontsize=9)
fig.savefig(here / "history.png", dpi=100)

fig, ax = plt.subplots(1, 2, figsize=(12.5, 6), constrained_layout=True, sharey=True)
T, a = state(files(new, "both_2mm")[-1])
q = (a[:, :3] - c) * 1e3
cut = np.abs(q[:, 2]) < 2
for k in ax:
    k.add_patch(Circle((0, 0), 80.5, fc="#d9d8d1", ec=INK, lw=1.2, zorder=0))
    k.axhline(-60.4, color=MUTED, lw=0.8, ls=":")
    k.set(aspect="equal", xlabel="from the axis [mm]", xlim=(-134, 130), ylim=(-140, 128))
dots = ax[0].scatter(q[cut, 0], q[cut, 1], c=np.linalg.norm(a[cut, 3:6], axis=1), s=7, cmap="Blues", vmin=-2, vmax=10, linewidths=0.15, edgecolors=MUTED)
ax[0].set(ylabel="above the axis [mm]", title=f"oil at {1e3 * T:.0f} ms, cut through the disk")
fig.colorbar(dots, ax=ax[0], label="speed [m/s]", shrink=0.8)
if len(E):
    dots = ax[1].scatter(1e3 * x[:, 0], 1e3 * x[:, 1], c=1e3 * t, s=12, cmap="viridis_r", linewidths=0.2, edgecolors=INK)
    fig.colorbar(dots, ax=ax[1], label="taken out at [ms]", shrink=0.8)
ax[1].set(title=f"where oil passed 10 m/s: {l['excluded']} particles, {100 * share:.2g} % of all")
fig.savefig(here / "splash.png", dpi=90)
