#!/usr/bin/env python3
"""Analysis of M1-078 by RULES.md: analyse.py RAW OFF_RAW M1_065_RAW M1_064_RAW M1_062_RAW M1_056_RAW M1_073_RAW WALLS_2MM [PAIRS_DIR] -> summary.json, history.png, splash.png. LLM-built.
Measures, limits and judgement are the functions of validation/runs/M1-064/analyse.py (commit 8f98e28), the force split that of M1-068/analyse.py (commit 2d893c0), ring and disk at rest those of M1-056/analyse.py (commit 7030c94); read from git and not copied.
A stopped run also needs RAW/<name>/replay.csv (the tool of make_watch.py)."""
import json, pathlib, subprocess, sys
import numpy as np

new, off, r65, r64, r62, r56, r73 = (pathlib.Path(a).resolve() for a in sys.argv[1:8])
pairs_dir = pathlib.Path(sys.argv[9]) if len(sys.argv) > 9 else None
here = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(here.parent / "M1-068")]                                           # `forecast` of M1-068
git = lambda rev, path: subprocess.run(["git", "show", f"{rev}:{path}"], cwd=here, check=True, capture_output=True, text=True).stdout
code = git("2d893c0", "validation/runs/M1-068/analyse.py")
A = {"__file__": str(here.parent / "M1-068/x.py")}
keep, sys.argv = sys.argv, ["x", str(new), str(r65), str(r64), str(r62), str(r56), sys.argv[8]]
exec(code.split("\nKEYS = dict(")[0], A)                                               # definitions only
exec("TERMS = (" + code.split("\nTERMS = (")[1].split("\n\nstops = {}")[0], A)
R = {"__file__": str(here / "x.py"), "sys": sys}
sys.argv = ["x", str(new), str(r56)]
exec(git("7030c94", "validation/runs/M1-056/analyse.py").split("\nVOLATILE = ")[0], R)
sys.argv = keep
A["TERMS"] = TERMS = (*A["TERMS"], "switch_oil", "switch_wall")
read, judge, centre, fast, g, F, num, state, files = (A[k] for k in "read judge centre fast g F num state files".split())
tree, head, LIMITS = g["cKDTree"], A["A"]["head"], A["A"]["LIMITS"]
KEYS = {f"{k}_{s}": v for s in ("4mm", "2mm") for k, v in dict(tension=(new, f"tension_{s}"), without=(r73, f"both_{s}")).items()}
HOLDS = ("reaches_the_end", "filled", "dipped_rim", "torque")


def clumps(a, dp):
    """Share of oil with other oil nearer than half a spacing: all oil, and oil outside the disk within two spacings of it (the region of M1-072)."""
    x = a[:, :3]
    s, out, _ = g["regions"](x, dp)
    n, d = out & (s < 2 * dp), tree(x).query(x, 2)[0][:, 1] < 0.5 * dp
    return dict(all_oil=float(d.mean()), near_the_disk=float(d[n].mean()) if n.any() else 0.0)


def measures(a, dp):
    u = np.linalg.norm(a[:, 3:6], axis=1)
    return dict(filled=num(g["filled"](a[:, :3], dp)["all"], 3), dipped_rim=num(g["dipped"](a, dp)["rim_dipped"], 3), deepest_spacings={k: v[1] for k, v in g["deepest"](a[:, :3], dp).items()},
                clumps={k: num(v, 3) for k, v in clumps(a, dp).items()}, fastest_m_s=num(u.max(), 3), above_9_m_s=int((u > 9).sum()))


def same(a, b):
    """Frames and states of two runs that are byte for byte the same."""
    names = sorted(p.name for p in b.glob("*") if p.name.startswith(("frame_", "state_")))
    x, y = (json.loads((p / "record.json").read_text()) for p in (a, b))
    return dict(files=len(names), identical=sum((a / n).exists() and (a / n).read_bytes() == (b / n).read_bytes() for n in names), series_identical={k: x[k] == y[k] for k in ("disk", "umax", "flow", "ledger")})


def momentum(rec, size):
    """Net force of the oil pairs on the liquid against the weight of the oil; its moment about the disk axis, and the change of the load on all moving bodies by the switch, against the torque on the disk."""
    c, dp = centre(size), float(size[0]) / 1e3
    weight = rec["flow"][0][3] * dp**3 * F.RHO0 * F.G
    about = lambda l: l["moment_origin_nm"][2] - (c[0] * l["force_n"][1] - c[1] * l["force_n"][0])
    t = np.array([q[0] for q in rec["tension"]])
    f = np.array([q[1]["oil_pairs_net"]["force_n"] for q in rec["tension"]])
    m = np.array([about(q[1]["oil_pairs_net"]) for q in rec["tension"]])
    n, size_n = (np.array([q[1][k] for q in rec["tension"]], float) for k in ("switched", "oil_pairs_size_n"))
    body = np.array([about(q[1]["walls"][1]) for q in rec["tension"]])
    walls = [np.array([q[1]["walls"][k]["force_n"] for q in rec["tension"]]) for k in (0, 1)]
    net = np.linalg.norm(f - walls[0] - walls[1], axis=1)                              # the change of the force on the liquid: its pairs, minus what the walls now feel more
    active = np.interp(t, *np.array([[q[0], q[3]] for q in rec["flow"]]).T)
    d = np.array([[q[0], q[2]] for q in rec["disk"]])
    late = t >= (0.1 if t[-1] >= 0.1 else t[-1] - 0.01)
    torque = -d[d[:, 0] >= t[late][0] - 1e-9, 1].mean()
    size_f, size_m = np.linalg.norm(f, axis=1)[late], np.abs(m[late])
    return dict(samples=int(late.sum()), weight_n=num(weight), force_over_weight=dict(mean_size=num(size_f.mean() / weight, 3), largest=num(size_f.max() / weight, 3), mean_xyz=[num(v / weight, 2) for v in f[late].mean(0)]),
                moment_about_the_disk_axis_over_torque=dict(torque_nm=num(torque, 3), mean_size=num(size_m.mean() / torque, 3), largest=num(size_m.max() / torque, 3), mean=num(m[late].mean() / torque, 2)),
                change_of_the_moment_on_moving_bodies_over_torque=dict(mean=num(body[late].mean() / torque, 2), mean_size=num(np.abs(body[late]).mean() / torque, 3)),
                added_after_the_first_run=dict(change_of_the_load_over_weight_mean_xyz={k: [num(v / weight, 2) for v in w[late].mean(0)] for k, w in zip(("housing", "moving_bodies"), walls)}, change_of_the_total_force_on_the_liquid_over_weight=dict(mean_size=num(net[late].mean() / weight, 3), largest=num(net[late].max() / weight, 3))),
                sum_of_sizes_over_weight=num(size_n[late].mean() / weight, 3), switched_share_of_oil=dict(mean=num((n / active)[late].mean(), 3), largest=num((n / active).max(), 3)),
                within_5_percent=bool(size_f.mean() <= 0.05 * weight and size_m.mean() <= 0.05 * torque))


# ---- small checks
small = dict(option_off_repeats_m1_073=same(off / "both_4mm", r73 / "both_4mm"))
p = new / "still/tension.json"
if p.exists():
    w = json.loads(p.read_text())["wcsph"]
    a = w["acceptance"]
    small["still_water"] = dict(pressure_errors=[num(q["relative_error"], 3) for q in w["pressure_samples"]], fastest_m_s=num(a["residual_velocity_m_s"], 3), limit_m_s=num(a["residual_velocity_threshold_m_s"], 4), option_in_the_record=w["params"].get("tension_control"), met=a["pass"], wall_time_s=num(w["wall_time_s"], 3))
rest = {k: R["rest"](new / f"rest/{v}_4mm.json") for k, v in (("without", "both"), ("with", "tension"))}
if rest["with"]:
    a, b = rest["with"], rest["without"]
    limit = 1.25 * b["fastest_second_half_m_s"]
    rest["met"] = dict(force=abs(a["force_on_walls_over_weight"] - 1) <= 0.02, depth=a["deepest_in_a_wall_spacings"] <= 0.5, fastest=a["fastest_second_half_m_s"] <= limit, ends=not a["stopped"])
    small["disk_at_rest_4mm"] = rest
ring = {f"{k}_{s}": R["ring"](new / f"ring/{v}_{s}.json") for k, v in (("without", "both"), ("with", "tension")) for s in ("4mm", "2mm")}
small["ring_drag"] = ring

# ---- splash
runs, recs, tracks = {}, {}, {}
for name, (where, key) in KEYS.items():
    if not (where / key / "record.json").exists():
        continue
    runs[name], recs[name] = read(where, key)
    centre(name[-3:])
    tracks[name] = [(t, measures(a, float(name[-3]) / 1e3)) for t, a in map(state, files(where, key) + ([where / key / "state_999.bin"] if runs[name]["stopped"] else []))]
verdict, error = {}, {}
for name in ("tension_4mm", "tension_2mm"):
    if name not in runs:
        continue
    r, late = runs[name], [m for t, m in tracks[name] if t >= 0.1 - 1e-6] or [tracks[name][-1][1]]
    v = judge(r)["met"]
    v.pop("clumps")                                                                    # the pooled figure of the same region near the disk
    for k in ("all_oil", "near_the_disk"):
        mean, last = float(np.mean([m["clumps"][k] for m in late])), tracks[name][-1][1]["clumps"][k]
        r.setdefault("clumps", {})[k] = dict(mean=num(mean, 3), last=last)
        v[f"clumps_{k}"] = bool(mean < LIMITS["clumps"] and last < LIMITS["clumps"])
    deep = max(max(m["deepest_spacings"].values()) for _, m in tracks[name])           # the state at the stop included
    v["no_oil_in_walls"] = bool(v["no_oil_in_walls"] and deep <= LIMITS["leak_spacings"])
    r["deepest_with_the_state_at_the_stop_spacings"] = deep
    error[name] = momentum(recs[name], name[-3:])
    stop = not v["reaches_the_end"]
    verdict[name] = dict(reaches_the_end=not stop, ends_at_s=r["end_time_s"], enough_oil_stays="not shown, the run stopped" if stop else all(v[k] for k in HOLDS), oil_stays_out_of_walls=v["no_oil_in_walls"], met=v, missed=[k for k, x in v.items() if not x])
if "tension_2mm" in verdict:
    v, t = verdict["tension_2mm"], runs["tension_2mm"]["end_time_s"]
    verdict["for_or_against_the_term"] = "reaches the end" if v["reaches_the_end"] else "no evidence for or against: the stop is inside 0.139 to 0.168 s" if 0.139 <= t <= 0.168 else "speaks against it: stops earlier than 0.139 s" if t < 0.139 else "a delay, not a cure: stops later than 0.168 s"
    missed = v["missed"] + ([] if (ring["with_2mm"] or {}).get("right") else ["ring_drag_2mm"])
    verdict["m1_035"] = "stays blocked by the stop" if not v["reaches_the_end"] else f"stays blocked: {', '.join(missed)} first" if missed else "can start with this set"

# ---- the same time span for both runs of a spacing
common = {}
for size in ("4mm", "2mm"):
    a, b = f"tension_{size}", f"without_{size}"
    if a in runs and b in runs:
        end = min(recs[a]["end_time_s"], recs[b]["end_time_s"])
        common[size] = dict(from_s=0.1, to_s=num(end, 4))
        for n in (a, b):
            got = [m for t, m in tracks[n] if 0.1 - 1e-6 <= t <= end + 1e-6]
            d = np.array([[q[0], -q[2]] for q in recs[n]["disk"]])
            if got:
                common[size][n.split("_")[0]] = dict(states=len(got), filled=num(np.mean([m["filled"] for m in got]), 3), dipped_rim=num(np.mean([m["dipped_rim"] for m in got]), 3), torque_nm=num(d[(d[:, 0] >= 0.1) & (d[:, 0] <= end), 1].mean(), 3), deepest_spacings=max(max(m["deepest_spacings"].values()) for m in got),
                                                 clumps_near_the_disk=num(np.mean([m["clumps"]["near_the_disk"] for m in got]), 3), above_9_m_s_per_state=num(np.mean([m["above_9_m_s"] for m in got]), 3), fastest_m_s=num(max(q[1] for q in recs[n]["umax"] if 0.1 <= q[0] <= end), 3))

# ---- who stopped a run, and what drove it
stops = {}
for name in ("tension_4mm", "tension_2mm"):
    if name not in runs or not runs[name]["stopped"]:
        continue
    size, (where, key) = name[-3:], KEYS[name]
    centre(size)
    stops[name] = g["first_fast"](where, key, float(size[0]) / 1e3)
    p = where / key / "replay.csv"
    if not p.exists():
        continue
    A["recs"] = {"thin_" + size: recs[name]}                                           # the name that code looks up
    got = stops[name]["forces"] = A["driven"](where, key)
    q = np.genfromtxt(p, delimiter=",", names=True)
    for d in got["particles"]:
        for k in ("share_of_steps_below", "suction_work_while_above_the_threshold"):   # of the option of M1-068, not on here
            del d[k]
        r = q[(q["id"] == d["id"]) & (q["step"] <= recs[name]["first_exceed_slot_and_step"][1])]
        d["steps_at_the_surface"], d["steps_switched"], d["steps_under_suction"] = int(r["surface"].sum()), int(r["switched"].sum()), int((r["p_pa"] < 0).sum())
        d["pressure_pa_lowest_median_highest"] = [num(v, 3) for v in np.percentile(r["p_pa"], (0, 50, 100))]
    got["sum_of_forces_off_by_at_most"] = max(d["split_off_by"] for d in got["particles"])
    got["steps_switched_of_all"] = [sum(d["steps_switched"] for d in got["particles"]), sum(d["steps"] for d in got["particles"])]

cost = {}
for p in sorted(pairs_dir.glob("*/*/record.json")) if pairs_dir else ():
    r = json.loads(p.read_text())
    cost[f"{p.parent.parent.name}/{p.parent.name}"] = dict(ms_per_step=num(1e3 * r["elapsed_s"] / r["steps_done"], 4), device_memory_mib=r["device_memory_mib"])
out = dict(note="LLM-built. Rules: RULES.md. One run per setting. No flow is compared with the measurement. Each spacing is read with its own disk centre. without: both_4mm and both_2mm of M1-073.", limits=LIMITS, verdict=verdict, small_checks=small, momentum_error_from_0_10_s=error, same_time=common,
           where_it_stopped=stops, runs=runs, oil_above_9_m_s={n: fast(*KEYS[n]) for n in runs if runs[n]["full_speed"]}, cost_pairs=cost, cost_ms_per_step={n: r["ms_per_step"] for n, r in runs.items()}, device_memory_mib={n: recs[n].get("device_memory_mib") for n in recs})
(here / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps({k: out[k] for k in ("verdict", "small_checks", "momentum_error_from_0_10_s", "same_time", "where_it_stopped", "cost_pairs", "cost_ms_per_step", "device_memory_mib")}, indent=1))
for k, r in runs.items():
    print(k, {a: r[a] for a in ("end_time_s", "stopped", "filled", "filled_last", "parts", "torque_nm", "torque_from", "at_window_mL", "in_walls", "deepest_with_the_state_at_the_stop_spacings", "bath", "to_the_stop", "clumps") if a in r})

# ---- pictures
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle

INK, MUTED = "#52514e", "#8b8a84"
KINDS = dict(without=("#c98500", "without (M1-073)"), tension=("#257de0", "with tension control"))
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#c3c2b7", "text.color": INK, "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK, "figure.facecolor": "#fcfcfb", "axes.facecolor": "#fcfcfb"})
fig, ax = plt.subplots(4, 2, figsize=(11, 11.5), constrained_layout=True, sharex="col", sharey="row")
for j, size in enumerate(("4mm", "2mm")):
    for kind, (col, label) in KINDS.items():
        name = f"{kind}_{size}"
        if name not in runs:
            continue
        t = np.array([q[0] for q in tracks[name]])
        d, u = np.array([[q[0], -q[2]] for q in recs[name]["disk"]]), np.array([q[:2] for q in recs[name]["umax"]])
        w = 8 if size == "4mm" else 15
        rows = [(ax[0][j], t, np.array([100 * m["dipped_rim"] for _, m in tracks[name]], float)), (ax[1][j], *(np.convolve(d[:, k], np.ones(w) / w, "valid") for k in (0, 1))), (ax[2][j], u[:, 0], u[:, 1])]
        if recs[name].get("tension"):
            n = np.array([[q[0], q[1]["switched"]] for q in recs[name]["tension"]], float)
            rows.append((ax[3][j], n[:, 0], 100 * n[:, 1] / np.interp(n[:, 0], *np.array([[q[0], q[3]] for q in recs[name]["flow"]]).T)))
        for a, x, y in rows:
            a.plot(1e3 * x, y, color=col, lw=2, label=label)
            if runs[name]["stopped"]:
                a.plot(1e3 * x[-1], y[-1], "x", color=col, ms=10, mew=3)
    end = 0.15 if size == "4mm" else max([0.17] + [recs[n]["end_time_s"] for n in recs if n.endswith(size)])
    t = np.linspace(0, end, 300)
    ax[2][j].plot(1e3 * t, 8.43 * np.minimum(t / 0.1, 1), color=INK, lw=1.2, ls=":", label="rim of the disk")
    for a, lim in zip(ax[:3, j], (50, 0.10, 10)):
        a.axhline(lim, color="#c0392b", lw=1, ls="--", label="limit")
    ax[0][j].set_title(f"{size[0]} mm", fontsize=11)
    ax[3][j].set(xlabel="time [ms] (full speed from 100)", xlim=(0, 1e3 * end * 1.01))
for a, label in zip(ax[:, 0], ("rim below level covered [%]", "torque on the disk [N m]", "fastest oil [m/s]", "oil on the form p_j - p_i [%]")):
    a.set(ylabel=label, ylim=(0, None))
ax[2][1].axvspan(139, 168, color="#e9e7df", zorder=0, label="earlier 2 mm stops")
fig.legend(*ax[2][1].get_legend_handles_labels(), frameon=False, loc="outside lower center", ncols=5)
fig.savefig(here / "history.png", dpi=100)

if "tension_2mm" in runs:
    c = centre("2mm")
    t0 = min(head(files(*KEYS[n])[-1]) for n in ("tension_2mm", "without_2mm"))
    fig, ax = plt.subplots(1, 2, figsize=(12.5, 6.9), constrained_layout=True, sharey=True)
    for a, kind in zip(ax, KINDS):
        t, q = state(min(files(*KEYS[f"{kind}_2mm"]), key=lambda f: abs(head(f) - t0)))
        x, u = (q[:, :3] - c) * 1e3, np.linalg.norm(q[:, 3:6], axis=1)
        cut = np.abs(x[:, 2]) < 2
        a.add_patch(Circle((0, 0), 80.5, fc="#d9d8d1", ec=INK, lw=1.2, zorder=0))
        dots = a.scatter(x[cut, 0], x[cut, 1], c=q[cut, 6] / 1e3, s=7, cmap="RdBu", vmin=-2.5, vmax=2.5, linewidths=0.15, edgecolors=MUTED)
        hot = u > 9
        a.scatter(x[hot, 0], x[hot, 1], s=60, facecolors="none", edgecolors="#1a1a19", linewidths=1.2, label="above 9 m/s, any depth")
        a.axhline(-60.4, color=MUTED, lw=0.8, ls=":")
        a.set(aspect="equal", xlabel="from the axis [mm]", xlim=(-134, 130), ylim=(-140, 128), title=f"{KINDS[kind][1]}, {t * 1e3:.0f} ms\nrim below the level {100 * g['dipped'](q, 0.002)['rim_dipped']:.0f} % covered")
    ax[0].set_ylabel("above the axis [mm]")
    ax[1].legend(frameon=False, loc="upper left", fontsize=9)
    fig.colorbar(dots, ax=ax, label="pressure [kPa], 0 = air", shrink=0.8, extend="both")
    fig.savefig(here / "splash.png", dpi=90)
