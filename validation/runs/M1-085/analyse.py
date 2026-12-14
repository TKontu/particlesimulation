#!/usr/bin/env python3
"""Analysis of M1-085 by RULES.md: analyse.py M1_081_RUN LONG_RUN M1_065_RAW M1_064_RAW M1_062_RAW M1_056_RAW WALLS_2MM -> summary.json, history.png, splash.png. LLM-built.
The record of LONG_RUN (from step 43999) is joined to that of M1_081_RUN. Limits: the functions of validation/runs/M1-064/analyse.py (commit 8f98e28) through M1-068/analyse.py (commit 2d893c0), as in M1-081; read from git and not copied."""
import hashlib, json, math, pathlib, subprocess, sys, tempfile
import numpy as np
from scipy.optimize import brentq
from scipy.stats import chi2

first, long, r65, r64, r62, r56 = (pathlib.Path(a).resolve() for a in sys.argv[1:7])
here = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "M1-068"))
code = subprocess.run(["git", "show", "2d893c0:validation/runs/M1-068/analyse.py"], cwd=here, check=True, capture_output=True, text=True).stdout
A = {"__file__": str(here.parent / "M1-068/x.py")}
keep, sys.argv = sys.argv, ["x", str(long), str(r65), str(r64), str(r62), str(r56), sys.argv[7]]
exec(code.split("\nKEYS = dict(")[0], A)                                               # definitions only
sys.argv = keep
read, judge, centre, g, F, num, state, files = (A[k] for k in "read judge centre g F num state files".split())
tree, LIMITS = g["cKDTree"], A["A"]["LIMITS"]
DP, RHO, PERCENT, Z = 0.002, 885.0, 0.01, 1.645
KG, ML = RHO * DP**3, DP**3 * 1e6
T0 = 0.30

# ---- the joined record
a, b = (json.loads((d / "record.json").read_text()) for d in (first, long))
at = b["resumed_from"]["step"]
assert at == 43999 and a["dt_s"] == b["dt_s"] and a["code_revision"] == b["code_revision"]
dt, n0, end = b["dt_s"], b["initial_particles"], b["end_time_s"]
assert [q for q in a["excluded"] if q[0] <= at] == [q for q in b["excluded"] if q[0] <= at]
join = lambda k, shift: [q for q in a[k] if round(q[0] / dt) + shift <= at] + b[k]     # load and speed rows carry the time at the start of their step
rec = dict(b, **{k: join(k, s) for k, s in (("umax", 1), ("disk", 1), ("flow", 0))}, elapsed_s=b["elapsed_s"], steps_done=b["steps_done"] - at)
E, l = np.array(b["excluded"], float).reshape(-1, 8), b["ledger"]
t = E[:, 0] * dt

# ---- limits over the later part: the start, then 0.30 s on
c = centre("2mm")
with tempfile.TemporaryDirectory() as tmp:
    view = pathlib.Path(tmp) / "later_2mm"
    view.mkdir()
    (view / "state_000.bin").symlink_to(first / "state_000.bin")
    for k, f in enumerate([first / "state_060.bin", *[q for q in files(long.parent, long.name) if q.stem != "state_060"]]):  # the one at 0.30 s once
        (view / f"state_{k + 1:03d}.bin").symlink_to(f)
    frames = [f for f in sorted(long.glob("frame_*.csv")) if f.stem != "frame_stopped" or b["stopped"]]
    for f in frames:
        (view / f.name).symlink_to(f)
    later = dict(rec, **{k: [q for q in rec[k] if q[0] >= T0 - 1e-9] for k in ("umax", "disk")})
    (view / "record.json").write_text(json.dumps(later))
    run, _ = read(view.parent, "later_2mm")
    names = files(view.parent, "later_2mm")[1:]
    del run["bath"]["first_10_to_50_ms"], run["fastest_by_state_from_0.1_s"], run["source"], run["torque_from"]
    run["deepest_by_state"] = run["deepest_by_state"][1:]

    def clumps(p):
        """M1-077, as in M1-081: share of oil with other oil nearer than half a spacing, outside the disk within two spacings of it."""
        s, out, _ = g["regions"](p[:, :3], DP)
        n, d = out & (s < 2 * DP), tree(p[:, :3]).query(p[:, :3], 2)[0][:, 1] < 0.5 * DP
        return float(d[n].mean()) if n.any() else 0.0

    def look(T, p):
        return dict(t=T, rim=g["dipped"](p, DP)["rim_dipped"], clumps=clumps(p), deep=max(v[1] for v in g["deepest"](p[:, :3], DP).values()), above_9=int((np.linalg.norm(p[:, 3:6], axis=1) > 9).sum()))
    centre("2mm")
    now = [look(*state(f)) for f in names]
    last_state = state(names[-1])
before = [look(*state(f)) for f in files(first.parent, first.name)[:-1]]

flow = np.array([[q[0], q[1], q[2], *q[5:7]] for q in rec["flow"]], float)              # time, counted, returned, gauges
value = lambda T, k: float(flow[np.abs(flow[:, 0] - T).argmin(), k])
counted_later = value(end, 1) - value(T0, 1)
run["at_window_mL"] = num(counted_later * ML)
met = judge(run)["met"]
met.pop("clumps")
near = dict(mean=num(np.mean([m["clumps"] for m in now]), 3), last=num(now[-1]["clumps"], 3))
met["clumps_near_the_disk"] = bool(near["mean"] < LIMITS["clumps"] and near["last"] < LIMITS["clumps"])
share = l["excluded"] / n0
met["oil_excluded"] = bool(share <= PERCENT)

# ---- where
x = E[:, 2:5] - c
s, _, _ = g["regions"](E[:, 2:5], DP)
p = E[:, 2:5]
space = np.floor(g.get("HOUSING", np.array([0.394, 0.266, 0.104])) / DP * (1 + 1e-9)) * DP
lo, hi = np.array([0.264, 0.0, 0.02]), np.array([0.344, 0.266, 0.084])
depth = dict(disk=np.minimum(F.RAD - np.hypot(x[:, 0], x[:, 1]), F.WID / 2 - np.abs(x[:, 2])), tank=np.minimum(p - lo, hi - p).min(1), housing=-np.minimum(p, space - p).min(1))
inside = np.any([d > 0 for d in depth.values()], axis=0)
on = ~inside & (s < 2 * DP)
angle = np.degrees(np.arctan2(x[:, 0], -x[:, 1]))                                      # from the lowest point, positive where the rim comes up
exact = lambda n: [0.0 if n == 0 else float(chi2.ppf(0.05, 2 * n) / 2), float(chi2.ppf(0.95, 2 * n + 2) / 2)]


def places(w):
    return dict(in_a_wall=int((w & inside).sum()), in_which={k: int((w & (d > 0)).sum()) for k, d in depth.items()}, on_the_disk=int((w & on).sum()), elsewhere=int((w & ~inside & ~on).sum()), side_going_down=int((w & (angle < 0)).sum()))


# ---- per 0.1 s
edges = [float(v) for v in np.round(np.arange(0.0, end + 1e-6, 0.1), 10)]
if end - edges[-1] > 1e-3:
    edges.append(end)
area = dict(near_wall=0.04 * 0.104, behind_tank=0.048 * 0.104)
table = []
for lo_, hi_ in zip(edges[:-1], edges[1:]):
    w, f = (t > lo_) & (t <= hi_), (flow[:, 0] > lo_ + 1e-9) & (flow[:, 0] <= hi_ + 1e-9)
    d = np.array([-q[2] for q in rec["disk"] if lo_ <= q[0] < hi_])
    rim = [m["rim"] for m in [*before, *now] if lo_ + 1e-4 < m["t"] <= hi_ + 1e-4]
    nine = [m["above_9"] for m in [*before, *now] if lo_ + 1e-4 < m["t"] <= hi_ + 1e-4]
    k = int(w.sum())
    table.append(dict(from_s=num(lo_), to_s=num(hi_), excluded=k, range_90=[num(v, 3) for v in exact(k)], excluded_kg=num(k * KG, 3), **places(w), counted_kg=num((value(hi_, 1) - value(lo_, 1)) * KG, 4), returned_kg=num((value(hi_, 2) - value(lo_, 2)) * KG, 4),
                      level_mm={n: num(1e3 * flow[f, 3 + j].mean() * DP**3 / area[n], 4) for j, n in enumerate(area)}, torque_nm=num(d.mean(), 3), dipped_rim=num(np.mean(rim), 3), above_9_m_s_per_state=num(np.mean(nine), 3)))

# ---- the rate and its trend, from 0.30 s
u, span = t[t > T0] - T0, end - T0
N = len(u)
rate = dict(excluded_after_0_30_s=N, seconds=num(span))
mean_of = lambda k: 1 / (1 - math.exp(-k)) - 1 / k if abs(k) > 1e-4 else 0.5 + k / 12   # mean place in 0..1 for a rate exp(k s)
if N >= 2:
    k = brentq(lambda k: mean_of(k) - u.mean() / span, -200, 200)
    var = (1 / k**2 - math.exp(-k) / (1 - math.exp(-k))**2) if abs(k) > 1e-2 else 1 / 12
    B = k / span
    n_bins = max(int(round(span / 0.05)), 3)
    cut = np.linspace(0, span, n_bins + 1)
    seen = np.histogram(u, cut)[0]
    want = N * np.diff(np.expm1(B * cut) if abs(B) > 1e-9 else cut) / (math.expm1(B * span) if abs(B) > 1e-9 else span)
    groups = float(((seen - want)**2 / want).sum() / (n_bins - 2))
    wide = math.sqrt(max(groups, 1))
    err = wide / (math.sqrt(N * var) * span)
    bs = [B - Z * err, B, B + Z * err]
    ratio = [math.exp(v * span) for v in bs]
    word = "cannot be told" if N < 20 or span < 0.2 else "growing" if ratio[0] > 1 else "falling" if ratio[2] < 1 else "steady" if ratio[0] >= 1 / 3 and ratio[2] <= 3 else "cannot be told"
    r = N / span
    low, high = exact(N)
    rs = [max(r - wide * (r - low / span), 0), r, r + wide * (high / span - r)]
    mid = T0 + span / 2

    def ahead(T, r, b):
        """Particles from the end to T at the rate r (1 + b (time - mid)), never below zero."""
        g_ = np.linspace(end, T, 20001)
        y = np.maximum(r * (1 + b * (g_ - mid)), 0)
        return float(((y[1:] + y[:-1]) / 2 * np.diff(g_)).sum())
    pct = lambda n: num(min(100 * (l["excluded"] + n) / n0, 100), 3)
    rate |= dict(called=word, per_s=[num(v, 3) for v in rs], share_per_s_percent=[num(100 * v / n0, 3) for v in rs], counts_per_50_ms=seen.tolist(), chi2_over_freedom=num(groups, 3), error_multiplied_by=num(wide, 3),
                 b_per_s=[num(v, 3) for v in bs], rate_at_the_end_over_that_at_0_30_s=[num(v, 3) for v in ratio],
                 earlier=dict(from_0_1_to_0_3_s_per_s=num(((t > 0.1) & (t <= T0)).sum() / 0.2, 3)))
    forecast = {f"{T}_s": dict(middle_percent=pct(ahead(T, r, 0)), if_the_rate_stays_percent=[pct(ahead(T, v, 0)) for v in (rs[0], rs[2])], range_percent=[pct(ahead(T, rs[0], min(bs[0], 0))), pct(ahead(T, rs[2], max(bs[2], 0)))],
                              rate_for_1_percent_over_the_present=num((PERCENT * n0 - l["excluded"]) / ahead(T, r, 0), 3)) for T in (3, 5)}
else:
    rate["called"], forecast = "cannot be told", None

# ---- settled?
full = [q for q in table if abs(q["to_s"] - q["from_s"] - 0.1) < 1e-6]
three = full[-3:]
c3, r3 = np.array([q["counted_kg"] for q in three]), np.array([q["returned_kg"] for q in three])
steady = bool((np.abs(c3 - c3.mean()) <= 0.2 * c3.mean()).all())
balanced = bool(abs(c3.sum() - r3.sum()) <= 0.2 * max(c3.sum(), r3.sum()))
change = {n: [num(three[2]["level_mm"][n] - three[j]["level_mm"][n], 3) for j in (1, 0)] for n in area}
settled = dict(counted_kg_last_three=c3.tolist(), returned_kg_last_three=r3.tolist(), counted_within_20_percent=steady, counted_and_returned_within_20_percent=balanced, flow_settled=steady and balanced,
               level_change_mm_to_the_last_from_the_one_before_and_the_one_before_that=change, level_settled=bool(all(abs(v[0]) < 0.5 and abs(v[1]) < 1 for v in change.values())))

stop = b["stopped"]
if stop or not met["oil_excluded"]:
    outcome = "taking the fast oil out does not carry the run even to 1.0 s; the cause comes first"
elif forecast is None:
    outcome = "open: too few exclusions for a range"
else:
    (a3, b3), (a5, b5) = (forecast[k]["range_percent"] for k in ("3_s", "5_s"))
    outcome = ("the excluded oil is no reason against a run of 3 to 5 s; missed limits stay reasons of their own" if b5 <= 1 else "no reason against 3 s; 5 s is open" if b3 <= 1 else "a long run would fail the rule; the cause comes first" if a3 > 1
               else "open; a longer look is needed before a run of 3 s")
sha = lambda q: hashlib.sha256(q.read_bytes()).hexdigest()
out = dict(note="LLM-built, not expert-reviewed. Rules: RULES.md. One run. Not a cure and not a validation: no flow is compared with the measured one. Excluded oil is missing from the measures of the run.",
           joined_at_step=at, end_time_s=num(end), stopped=stop, code_revision=b["code_revision"],
           excluded=dict(particles=l["excluded"], of=n0, share_percent=num(100 * share, 3), mL=num(l["excluded"] * ML, 3), kg=num(l["excluded"] * KG, 3), since_0_30_s=places(t > T0), all=places(t > 0), deepest_in_the_disk_spacings=num(max(depth["disk"].max(), 0) / DP, 3), fastest_m_s=num(np.linalg.norm(E[:, 5:8], axis=1).max())),
           balance=dict(initial=n0, returned=l["emitted"], in_the_pool=l["active"], counted=l["drained"], captured=l["captured"], excluded=l["excluded"], exact=n0 + l["emitted"] == l["active"] + l["captured"] + l["drained"] + l["excluded"], every_step=b["ledger_closes_every_step"]),
           per_100_ms=table, rate=rate, forecast=forecast, settled=settled, limits=LIMITS, limits_from_0_30_s=dict(met=met, missed=[k for k, ok in met.items() if not ok], clumps_near_the_disk=near), outcome=outcome, run_from_0_30_s=run,
           cost=dict(device_hours=num(b["elapsed_s"] / 3600, 3), device_hours_per_simulated_s=num(b["elapsed_s"] / 3600 / (end - at * dt), 3), ms_per_step=num(1e3 * b["elapsed_s"] / (b["steps_done"] - at), 4)),
           raw_sha256={f"{n}/{q.name}": sha(q) for n, d in (("m1_081", first), ("long", long)) for q in [d / "record.json", *sorted(d.glob("full.state_*.bin")), *(sorted(d.glob("frame_*.csv")) + [files(d.parent, d.name)[-1]] if n == "long" else [])]})
(here / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps({k: v for k, v in out.items() if k not in ("limits", "raw_sha256")}, indent=1))

# ---- pictures
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle

INK, MUTED, BLUE, RED = "#52514e", "#8b8a84", "#257de0", "#c0392b"
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#c3c2b7", "text.color": INK, "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK, "figure.facecolor": "#fcfcfb", "axes.facecolor": "#fcfcfb"})
fig, ax = plt.subplots(5, 1, figsize=(9, 13), constrained_layout=True, sharex=True)
middle = [(q["from_s"] + q["to_s"]) / 2 for q in table]
wide_ = [0.92 * (q["to_s"] - q["from_s"]) for q in table]
ax[0].bar(middle, [q["excluded"] for q in table], wide_, color=BLUE)
ax[0].errorbar(middle, [q["excluded"] for q in table], np.abs(np.array([[q["range_90"][j] - q["excluded"] for q in table] for j in (0, 1)])), fmt="none", ecolor=INK, capsize=3, lw=1)
ax[0].set(ylabel="particles taken out\nper 0.1 s (90 % range)")
ax[1].plot(middle, [q["counted_kg"] for q in table], "o-", color=BLUE, lw=2, label="counted at the window")
ax[1].plot(middle, [q["returned_kg"] for q in table], "s--", color=MUTED, lw=2, label="returned")
ax[1].set(ylabel="oil per 0.1 s [kg]", ylim=(0, None))
ax[1].legend(frameon=False, fontsize=9)
for j, (n, col, ls) in enumerate((("near_wall", BLUE, "-"), ("behind_tank", MUTED, "--"))):
    ax[2].plot(flow[:, 0], 1e3 * flow[:, 3 + j] * DP**3 / area[n], color=col, ls=ls, lw=2, label=n.replace("_", " ").replace("near", "near the"))
ax[2].set(ylabel="oil level [mm]")
ax[2].legend(frameon=False, fontsize=9)
d = np.array([[q[0], -q[2]] for q in rec["disk"]])
smooth = lambda q: np.convolve(q, np.ones(15) / 15, "valid")
ax[3].plot(smooth(d[:, 0]), smooth(d[:, 1]), color=BLUE, lw=1.5)
ax[3].axhline(0.1, color=RED, lw=1, ls=":")
ax[3].set(ylabel="torque on the disk [N m]", ylim=(0, None))
ax[4].plot([m["t"] for m in [*before, *now]], [100 * m["rim"] for m in [*before, *now]], color=BLUE, lw=2)
ax[4].axhline(50, color=RED, lw=1, ls=":", label="limit")
ax[4].set(ylabel="rim below the level covered [%]", ylim=(0, None), xlabel="time [s] (full speed from 0.1)")
ax[4].legend(frameon=False, fontsize=9)
for k in ax:
    k.axvline(T0, color=MUTED, lw=0.8, ls=":")
fig.savefig(here / "history.png", dpi=90)

fig, ax = plt.subplots(1, 2, figsize=(12.5, 6), constrained_layout=True, sharey=True)
T, q = last_state
y = (q[:, :3] - c) * 1e3
cut = np.abs(y[:, 2]) < 2
for k in ax:
    k.add_patch(Circle((0, 0), 80.5, fc="#d9d8d1", ec=INK, lw=1.2, zorder=0))
    k.axhline(-60.4, color=MUTED, lw=0.8, ls=":")
    k.set(aspect="equal", xlabel="from the axis [mm]", xlim=(-134, 262), ylim=(-140, 128))
dots = ax[0].scatter(y[cut, 0], y[cut, 1], c=np.linalg.norm(q[cut, 3:6], axis=1), s=5, cmap="Blues", vmin=-2, vmax=10, linewidths=0.1, edgecolors=MUTED)
ax[0].set(ylabel="above the axis [mm]", title=f"oil at {T:.2f} s, cut through the disk")
fig.colorbar(dots, ax=ax[0], label="speed [m/s]", shrink=0.7)
dots = ax[1].scatter(1e3 * x[:, 0], 1e3 * x[:, 1], c=t, s=14, cmap="viridis_r", linewidths=0.2, edgecolors=INK)
fig.colorbar(dots, ax=ax[1], label="taken out at [s]", shrink=0.7)
ax[1].set(title=f"where oil passed 10 m/s: {l['excluded']} particles, {100 * share:.2g} % of all")
fig.savefig(here / "splash.png", dpi=90)
