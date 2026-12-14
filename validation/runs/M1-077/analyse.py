#!/usr/bin/env python3
"""Analysis of M1-077 by RULES.md: analyse.py RAW M1_065_RAW M1_064_RAW M1_062_RAW M1_056_RAW M1_072_RAW M1_073_RAW M1_058_RAW WALLS_2MM -> summary.json, history.png, splash.png. LLM-built.
Measures, limits and judgement are the functions of validation/runs/M1-064/analyse.py (commit 8f98e28), the force split that of M1-068/analyse.py (commit 2d893c0); read from git and not copied.
A stopped run also needs RAW/<name>/replay.csv (the tool of make_watch.py)."""
import json, pathlib, subprocess, sys
import numpy as np

new, r65, r64, r62, r56, r72, r73, r58 = (pathlib.Path(a).resolve() for a in sys.argv[1:9])
here = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(here.parent / "M1-068"), str(here.parent / "M1-058")]              # `forecast` of M1-068, the reader of M1-058
from vtkread import read as vtk
code = subprocess.run(["git", "show", "2d893c0:validation/runs/M1-068/analyse.py"], cwd=here, check=True, capture_output=True, text=True).stdout
A = {"__file__": str(here.parent / "M1-068/x.py")}
keep, sys.argv = sys.argv, ["x", str(new), str(r65), str(r64), str(r62), str(r56), sys.argv[9]]
exec(code.split("\nKEYS = dict(")[0], A)                                               # definitions only
exec("TERMS = (" + code.split("\nTERMS = (")[1].split("\n\nstops = {}")[0], A)
sys.argv = keep
A["TERMS"] = TERMS = ("push_oil", "suction_oil", "push_wall", "suction_wall", "viscosity_oil", "viscosity_wall")
read, judge, centre, fast, g, F, num, state, files, formula = (A[k] for k in "read judge centre fast g F num state files formula".split())
tree, head = g["cKDTree"], A["A"]["head"]
LIMITS = A["A"]["LIMITS"]
OURS = dict(profile="this item", shifted="M1-065, suction everywhere, shifting", noshift="M1-072, no shifting at walls", noslip="M1-073, no-slip and cavitation floor")
KEYS = {f"{k}_{s}": v for s in ("4mm", "2mm") for k, v in dict(profile=(new, f"profile_{s}"), shifted=(r65, f"both_off_{s}"), noshift=(r72, f"noshift_{s}"), noslip=(r73, f"both_{s}")).items()}
HOLDS = ("reaches_the_end", "filled", "dipped_rim", "torque")


def clumps(a, dp):
    """Share of oil with other oil nearer than half a spacing: all oil, and oil outside the disk within two spacings of it (the region of M1-072)."""
    x = a[:, :3]
    s, out, _ = g["regions"](x, dp)
    n, d = out & (s < 2 * dp), tree(x).query(x, 2)[0][:, 1] < 0.5 * dp
    return dict(all_oil=float(d.mean()), near_the_disk=float(d[n].mean()) if n.any() else 0.0)


def measures(a, dp):
    """One state, whatever code made it; a: x y z u v w, our axes."""
    deep = g["deepest"](a[:, :3], dp)
    u, c = np.linalg.norm(a[:, 3:6], axis=1), clumps(a, dp)
    over = {k: 0 for k in deep}
    x = a[:, :3]
    over["disk"] = int((np.minimum(F.RAD - np.hypot(x[:, 0] - F.C[0], x[:, 1] - F.C[1]), F.WID / 2 - np.abs(x[:, 2] - F.C[2])) > 0.5 * dp).sum())
    return dict(filled=num(g["filled"](x, dp)["all"], 3), dipped_rim=num(g["dipped"](a, dp)["rim_dipped"], 3), deepest_spacings={k: v[1] for k, v in deep.items()}, oil_deeper_than_half_a_spacing_in_the_disk_mL=num(over["disk"] * dp**3 * 1e6, 3),
                clumps={k: num(v, 3) for k, v in c.items()}, fastest_m_s=num(u.max(), 3), above_9_m_s=int((u > 9).sum()))


def dsph(size):
    """(time, state) of the DualSPHysics run; its axes are x, along the shaft, up. No pressure."""
    d = r58 / f"splash_mdbc_{size}"
    t = {int(r[0]): float(r[1]) for r in (line.split(";") for line in (d / "run/RunPARTs.csv").read_text().splitlines()) if r[0].isdigit()}
    for f in sorted((d / "vtk").glob("fluid_*.vtk")):
        q = vtk(f)
        yield t[int(f.stem.split("_")[1])], np.hstack([q["points"][:, [0, 2, 1]], q["Vel"][:, [0, 2, 1]], np.full((len(q["points"]), 1), np.nan)]).astype(float)


runs, recs, tracks = {}, {}, {}
for name, (where, key) in KEYS.items():
    if not (where / key / "record.json").exists():
        continue
    runs[name], recs[name] = read(where, key)
    dp = float(name[-3]) / 1e3
    centre(name[-3:])
    fs = files(where, key) + ([where / key / "state_999.bin"] if runs[name]["stopped"] else [])
    tracks[name] = [(t, measures(a, dp)) for t, a in map(state, fs)]
for size in ("4mm", "2mm"):
    centre(size)
    tracks[f"dsph_{size}"] = [(t, measures(a, float(size[0]) / 1e3)) for t, a in dsph(size)]

verdict = {}
for name in ("profile_4mm", "profile_2mm"):
    if name not in runs:
        continue
    r, late = runs[name], [m for t, m in tracks[name] if t >= 0.1 - 1e-6] or [tracks[name][-1][1]]
    v = judge(r)["met"]
    for k in ("all_oil", "near_the_disk"):
        mean, last = float(np.mean([m["clumps"][k] for m in late])), tracks[name][-1][1]["clumps"][k]
        r.setdefault("clumps", {})[k] = dict(mean=num(mean, 3), last=last)
        v[f"clumps_{k}"] = bool(mean < LIMITS["clumps"] and last < LIMITS["clumps"])
    v.pop("clumps")                                                                    # the pooled figure of the same region near the disk
    deep = max(max(m["deepest_spacings"].values()) for _, m in tracks[name])           # the state at the stop included
    v["no_oil_in_walls"] = bool(v["no_oil_in_walls"] and deep <= LIMITS["leak_spacings"])
    r["deepest_with_the_state_at_the_stop_spacings"] = deep
    stop = not v["reaches_the_end"]
    verdict[name] = dict(reaches_the_end=not stop, ends_at_s=r["end_time_s"], enough_oil_stays="not shown, the run stopped" if stop else all(v[k] for k in HOLDS), oil_stays_out_of_walls=v["no_oil_in_walls"], met=v, missed=[k for k, x in v.items() if not x],
                         means_from="0.10 s" if r["full_speed"] else "the last state only: the run stopped before 0.10 s")
if "profile_2mm" in verdict:
    v = verdict["profile_2mm"]
    verdict["m1_035"] = ("does not start: the stop comes first" if not v["reaches_the_end"] else "the profile is a candidate; decided with the planner" if not v["missed"] else "does not start: a wall rule against passing through comes first" if not v["oil_stays_out_of_walls"]
                         else "does not start: tensile control comes first" if any(k.startswith("clumps") for k in v["missed"]) else f"does not start: {', '.join(v['missed'])} first")


def at(name, t):
    return min(tracks[name], key=lambda q: abs(q[0] - t))


same_time = {}
for size in ("4mm", "2mm"):
    if f"profile_{size}" in runs:
        t = min(recs[f"profile_{size}"]["end_time_s"], 0.145)                          # 0.145 s: the shortest of the other 2 mm runs
        row = same_time[size] = dict(t_s=num(t, 3))
        for k in (*OURS, "dsph"):
            if f"{k}_{size}" in tracks:
                q = at(f"{k}_{size}", t)
                row[k] = dict(state_at_s=num(q[0], 4), **q[1])
                if k != "dsph":
                    d = np.array([[a[0], -a[2]] for a in recs[f"{k}_{size}"]["disk"]])
                    row[k]["torque_last_10_ms_nm"] = num(d[(d[:, 0] > t - 0.01) & (d[:, 0] <= t), 1].mean(), 3)


def first(name, f):
    return next((num(t, 3) for t, m in tracks[name] if f(m)), None)


onset = {n: dict(oil_deeper_than_half_a_spacing_from_s=first(n, lambda m: max(m["deepest_spacings"].values()) > 0.5), in_the_disk_from_s=first(n, lambda m: m["deepest_spacings"]["disk"] > 0.5), over_9_m_s_from_s=first(n, lambda m: m["above_9_m_s"]), over_10_m_s_in_a_state_from_s=first(n, lambda m: m["fastest_m_s"] > 10),
                 clumps_near_the_disk_over_5_percent_from_s=first(n, lambda m: m["clumps"]["near_the_disk"] > 0.05)) for n in tracks}

stops = {}
for name in ("profile_4mm", "profile_2mm"):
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
    q, dt = np.genfromtxt(p, delimiter=",", names=True), recs[name]["dt_s"]
    vec = lambda r, n: np.stack([r[f"{n}_{k}"] for k in "xyz"], 1)
    ids = np.loadtxt(where / key / "frame_stopped.csv", delimiter=",", skiprows=2, usecols=(0, 4))
    over9 = set(ids[ids[:, 1] > 9, 0].astype(int).tolist())
    for d in got["particles"]:
        for k in ("share_of_steps_below", "suction_work_while_above_the_threshold"):   # of the option of M1-068, not in the profile
            del d[k]
        r = q[(q["id"] == d["id"]) & (q["step"] <= recs[name]["first_exceed_slot_and_step"][1])]
        mid = np.stack([r["u"], r["v"], r["w"]], 1) + 0.5 * dt * vec(r, "dv_dt")
        w = d["work_per_mass_j_kg"]
        d["work_of_the_wall_acceleration_j_kg"], d["work_of_wall_suction_without_it_j_kg"] = (num(float((vec(r, n) * mid).sum() * dt), 3) for n in ("of_the_wall_acceleration", "suction_wall_without_it"))
        d["pressure_pa_lowest_median_highest"] = [num(v, 3) for v in np.percentile(r["p_pa"], (0, 50, 100))]
        d["most_acceleration_m_s2"] = num(np.linalg.norm(vec(r, "dv_dt"), axis=1).max(), 3)
        rad, z = np.hypot(r["x"] - F.C[0], r["y"] - F.C[1]), np.abs(r["z"] - F.C[2])
        inside = np.minimum(F.RAD - rad, F.WID / 2 - z) / (float(size[0]) / 1e3)
        d["depth_in_the_disk_spacings_start_end_deepest"] = [num(v, 3) for v in (inside[0], inside[-1], inside.max())]
        d["share_of_steps_inside_the_disk"] = num((inside > 0).mean(), 3)
        d["group"] = "by the rules" if d["id"] == stops[name]["named_by_solver"]["id"] or d["id"] in over9 else "added after the runs: 7.5 to 9 m/s in the last state"
        d["rim_speed_at_the_end_m_s"] = num(F.RAD * F.OMEGA * min(d["to_s"] / F.RAMP, 1), 3)
        hit = r["p_pa"] > 1e5                                                          # added after the runs: the same sums up to the first pressure above 100 kPa
        if hit.any():
            k = int(hit.argmax())
            d["added_up_to_the_first_pressure_above_100_kpa"] = dict(steps=k, of=len(r), speed_m_s=num(np.linalg.norm([r["u"][k], r["v"][k], r["w"][k]])), work_per_mass_j_kg={n: num(float((vec(r, n) * mid).sum(1)[:k].sum() * dt), 3) for n in TERMS})
        suction = w["suction_oil"] + w["suction_wall"]
        d["under_suction"] = ("from oil" if w["suction_oil"] >= w["suction_wall"] else "from the wall") if suction > max(v for k, v in w.items() if not k.startswith("suction")) else "no"
    ps = got["particles"]
    del got["work_summed_over_the_particles"], got["largest"]                          # sums over particles of two groups would say nothing
    got["sum_of_forces_off_by_at_most"] = max(d["split_off_by"] for d in ps)
    got["wall_density_host_against_device_kg_m3"] = num(q["wall_density_host_minus_device"].max(), 2)

out = dict(note="LLM-built. Rules: RULES.md. One run per spacing. No flow is compared with the measurement. Each spacing is read with its own disk centre. dsph: DualSPHysics of M1-058, frames 2.5 ms apart, no pressure.", limits=LIMITS, names=OURS, verdict=verdict,
           runs=runs, where_it_stopped=stops, at_the_same_time=same_time, onset=onset, oil_above_9_m_s={n: fast(*KEYS[n]) for n in KEYS if n in runs and runs[n]["full_speed"]},
           cost_ms_per_step={n: r["ms_per_step"] for n, r in runs.items()}, device_memory_mib={n: recs[n].get("device_memory_mib") for n in recs}, device_time_h=num(sum(recs[n]["elapsed_s"] for n in recs if n.startswith("profile")) / 3600, 3))
(here / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps({k: out[k] for k in ("verdict", "at_the_same_time", "onset", "where_it_stopped", "cost_ms_per_step", "device_time_h")}, indent=1))
for k, r in runs.items():
    print(k, {a: r[a] for a in ("end_time_s", "stopped", "filled", "filled_last", "parts", "torque_nm", "torque_from", "at_window_mL", "in_walls", "bath", "to_the_stop", "clumps") if a in r})

# ---- pictures
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle

INK, MUTED = "#52514e", "#8b8a84"
KINDS = dict(shifted=("#8b8a84", "shifting, suction everywhere (M1-065)"), noshift=("#c98500", "no shift at walls (M1-072)"), noslip=("#1baf7a", "no-slip and cavitation floor (M1-073)"), dsph=("#8a4fd0", "DualSPHysics (M1-058)"), profile=("#257de0", "profile like DualSPHysics (this item)"))
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#c3c2b7", "text.color": INK, "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK, "figure.facecolor": "#fcfcfb", "axes.facecolor": "#fcfcfb"})
fig, ax = plt.subplots(4, 2, figsize=(11, 11.5), constrained_layout=True, sharex="col", sharey="row")
for j, size in enumerate(("4mm", "2mm")):
    for kind, (col, label) in KINDS.items():
        name = f"{kind}_{size}"
        if name not in tracks:
            continue
        t = np.array([q[0] for q in tracks[name]])
        for a, y, top in ((ax[0][j], [100 * m["dipped_rim"] for _, m in tracks[name]], None), (ax[1][j], [m["fastest_m_s"] for _, m in tracks[name]], 16), (ax[2][j], [max(m["deepest_spacings"].values()) for _, m in tracks[name]], 4), (ax[3][j], [100 * m["clumps"]["near_the_disk"] for _, m in tracks[name]], None)):
            y = np.array(y, float)
            a.plot(1e3 * t, y, color=col, lw=2.4 if kind == "profile" else 1.6, label=label)
            if kind != "dsph" and runs[name]["stopped"]:
                a.plot(1e3 * t[-1], min(y[-1], top or 1e9), "x", color=col, ms=10, mew=3)
    t = np.linspace(0, 0.15 if size == "4mm" else 0.2, 300)
    ax[1][j].plot(1e3 * t, 8.43 * np.minimum(t / 0.1, 1), color=INK, lw=1.2, ls=":", label="rim of the disk")
    for a, lim in zip(ax[:, j], (50, 10, 0.5, 5)):
        a.axhline(lim, color="#c0392b", lw=1, ls="--", label="limit")
    ax[0][j].set_title(f"{size[0]} mm", fontsize=11)
    ax[3][j].set(xlabel="time [ms] (full speed from 100)", xlim=(0, 152 if size == "4mm" else 170))
for a, label, top in zip(ax[:, 0], ("rim below level covered [%]", "fastest oil [m/s], cut at 16", "deepest in a wall [spacings], cut at 4", "clumps near the disk [%]"), (None, 16, 4, None)):
    a.set(ylabel=label, ylim=(0, top))
fig.legend(*ax[1][0].get_legend_handles_labels(), frameon=False, loc="outside lower center", ncols=3, fontsize=10)
fig.savefig(here / "history.png", dpi=100)

if "profile_2mm" in runs:
    c, t0 = centre("2mm"), recs["profile_2mm"]["end_time_s"]
    if not runs["profile_2mm"]["stopped"]:
        t0 = 0.145
    other = lambda n: state(min(files(*KEYS[n]), key=lambda f: abs(head(f) - t0)))
    mine = state(new / "profile_2mm/state_999.bin") if runs["profile_2mm"]["stopped"] else other("profile_2mm")
    views = (("noslip", other("noslip_2mm")), ("profile", mine), ("dsph", min(dsph("2mm"), key=lambda q: abs(q[0] - t0))))
    fig, ax = plt.subplots(1, 3, figsize=(16, 5.9), constrained_layout=True, sharey=True)
    for a, (kind, (t, p)) in zip(ax, views):
        x, u = (p[:, :3] - c) * 1e3, np.linalg.norm(p[:, 3:6], axis=1)
        cut = np.abs(x[:, 2]) < 2
        a.add_patch(Circle((0, 0), 80.5, fc="#d9d8d1", ec=INK, lw=1.2, zorder=0))
        dots = a.scatter(x[cut, 0], x[cut, 1], c=u[cut], s=6, cmap="viridis_r", vmin=0, vmax=10, linewidths=0)
        hot = cut & (u > 9)
        a.scatter(x[hot, 0], x[hot, 1], s=60, facecolors="none", edgecolors="#c0392b", linewidths=1.4, label="above 9 m/s")
        a.axhline(-60.4, color=MUTED, lw=0.8, ls=":")
        a.set(aspect="equal", xlabel="from the axis [mm]", xlim=(-134, 130), ylim=(-140, 128), title=f"{KINDS[kind][1]}, {t * 1e3:.0f} ms")
    ax[0].set_ylabel("above the axis [mm]")
    ax[1].legend(frameon=False, loc="upper left", fontsize=9)
    fig.colorbar(dots, ax=ax, label="speed of the oil [m/s]", shrink=0.8, extend="max")
    fig.savefig(here / "splash.png", dpi=90)
