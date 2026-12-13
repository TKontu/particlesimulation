#!/usr/bin/env python3
"""Analysis of M1-072 by RULES.md -> summary.json, contact.png, splash.png. LLM-built.
usage: analyse.py RAW M1_065_RAW M1_064_RAW M1_062_RAW M1_056_RAW M1_068_RAW M1_069_RAW WALLS_2MM WALLS_4MM REPLAY [COST]
REPLAY: on_2mm/replay.csv (the M1-068 stop gone on with the option) and off_100.csv; COST: short runs in turn, pairN/<case>/record.json.
Measures, limits and judgement are those of M1-064 (commit 8f98e28) as validation/runs/M1-068/analyse.py loads them; the force split is read from that file too."""
import json, pathlib, sys, tempfile
import numpy as np

new, r65, r64, r62, r56, r68, r69, w2, w4, replay = (pathlib.Path(a).resolve() for a in sys.argv[1:11])
cost_dir = pathlib.Path(sys.argv[11]) if len(sys.argv) > 11 else None
here = pathlib.Path(__file__).resolve().parent
src = here.parent / "M1-068"
sys.path.insert(0, str(src))                                                           # `forecast` is that of M1-068
code = (src / "analyse.py").read_text()
g68 = {"__file__": str(src / "x.py")}
keep, sys.argv = sys.argv, ["x", str(r68), str(r65), str(r64), str(r62), str(r56), str(w2)]
exec(code.split("\nKEYS = dict(")[0], g68)                                             # definitions only
exec("TERMS = " + code.split("\nTERMS = ")[1].split("\n\n\nstops = {}")[0], g68)
sys.argv = keep
A, F, num, read, judge, centre, state, files, driven, fast = (g68[k] for k in "A F num read judge centre state files driven fast".split())
formula, tree = A["formula"], A["g"]["cKDTree"]
WALLS = {"2mm": np.fromfile(w2, "<f8").reshape(-1, 4), "4mm": np.fromfile(w4, "<f8").reshape(-1, 4)}

links = tempfile.TemporaryDirectory()                                                  # the M1-069 run under a name the borrowed code can read
r69x = pathlib.Path(links.name)
(r69x / "nopen_4mm").symlink_to(r69 / "splash_on")
KEYS = dict(noshift_4mm=(new, "noshift_4mm"), noshift_2mm=(new, "noshift_2mm"), noshift_nopen_4mm=(new, "noshift_nopen_4mm"), noshift_nopen_2mm=(new, "noshift_nopen_2mm"),
            off_4mm=(r65, "both_off_4mm"), off_2mm=(r65, "both_off_2mm"), reset_4mm=(r64, "reset_4mm"), reset_2mm=(r64, "reset_2mm"), thin_4mm=(r68, "thin_4mm"), thin_2mm=(r68, "thin_2mm"), nopen_4mm=(r69x, "nopen_4mm"))
HOLDS = ("reaches_the_end", "filled", "dipped_rim", "torque")                          # question A of the rules
REST = ("window", "clumps", "spread", "false_pressure_mean", "false_pressure_scatter")


def at_walls(where, key):
    """States from 0.10 s: oil with a wall particle within 2h, and its share with other oil nearer than half a spacing."""
    size, dp, got = key[-3:], float(key[-3]) / 1e3, []
    centre(size)
    for f in files(where, key):
        t, a = state(f)
        if t >= 0.1 - 1e-6:
            n = tree(F.walls_at(WALLS[size], t)).query(a[:, :3])[0] < 3 * dp
            d = tree(a[:, :3]).query(a[n, :3], 2)[0][:, 1]
            got.append((int(n.sum()), int((d < 0.5 * dp).sum())))
    n, c = np.array(got).sum(0) if got else (0, 0)
    return dict(states=len(got), particles_per_state=num(n / len(got), 3), clump_share=num(c / n, 3)) if n else dict(states=0)


runs, recs, verdict = {}, {}, {}
for name, (where, key) in KEYS.items():
    if (where / key / "record.json").exists():
        runs[name], recs[name] = read(where, key)
        runs[name]["oil_with_a_wall_in_reach"] = at_walls(where, key)
for name in [n for n in KEYS if n.startswith("noshift") and n in runs]:
    v = judge(runs[name])["met"]
    verdict[name] = dict(met=v, a_disk_holds_its_oil=all(v[k] for k in HOLDS) if v["reaches_the_end"] else "not shown, the run stopped", b_oil_stays_out_of_walls=v["no_oil_in_walls"], missed=[k for k, x in v.items() if not x])
if "noshift_2mm" in verdict:
    v, both = verdict["noshift_2mm"], verdict.get("noshift_nopen_2mm")
    a, b, rest = v["a_disk_holds_its_oil"], v["b_oil_stays_out_of_walls"], [k for k in REST if not v["met"][k]]
    verdict["m1_035"] = ("does not start: the stop comes first" if not v["met"]["reaches_the_end"] else "does not start: the oil on the disk comes first" if a is not True else f"does not start: {', '.join(rest)} first" if rest
                         else "can start" if b else "can start as soon as the 2 mm run with the correction is made and meets all limits" if both is None else "can start with both" if not both["missed"] else "does not start: the leak comes first")
if "noshift_nopen_4mm" in runs:
    r = runs["noshift_nopen_4mm"]
    verdict["c_the_correction_lives_with_shifting_off_at_walls"] = dict(reaches_the_end=not r["stopped"], deepest_spacings=max(w["deepest_spacings"] for w in r["in_walls"].values()))


def split(where, key, rec):
    g68["recs"] = {"thin_" + key[-3:]: rec}                                            # the name that code looks up
    return driven(where, key)


stops = {}
for name in [n for n in KEYS if n.startswith("noshift") and n in runs and runs[n]["stopped"]]:
    where, key = KEYS[name]
    centre(key[-3:])
    stops[name] = A["g"]["first_fast"](where, key, float(key[-3]) / 1e3)
    if (where / key / "replay.csv").exists():
        stops[name]["forces"] = split(where, key, recs[name])

rep = None
if (replay / "on_2mm/replay.csv").exists():
    side = dict(without=split(r68, "thin_2mm", recs["thin_2mm"]), with_option=split(replay, "on_2mm", recs["thin_2mm"]))
    first = (r68 / "thin_2mm/replay.csv").read_bytes().split(b"\n"), (replay / "off_100.csv").read_bytes().split(b"\n")
    rep = dict(note="A diagnosis without a verdict: the older saved 2 mm state of M1-068 gone on to the step of its stop.", first_100_steps_without_the_option_equal_the_stored_replay=first[1][:-1] == first[0][:len(first[1]) - 1],
               still_gain_speed={k: sum(p["change_of_kinetic_energy"] > 0 for p in s["particles"]) for k, s in side.items()}, change_of_kinetic_energy_all_eight={k: num(sum(p["change_of_kinetic_energy"] for p in s["particles"])) for k, s in side.items()},
               above_9_m_s_at_the_end={k: sum(p["speed_m_s"][1] > 9 for p in s["particles"]) for k, s in side.items()}, sides=side)

pen = {}
for name in ("noshift_nopen_4mm", "noshift_nopen_2mm", "nopen_4mm"):
    if recs.get(name, {}).get("no_penetration"):
        t, s = recs[name]["no_penetration"][-1]
        pen[name] = dict(to_s=num(t), **{b: dict(faces=int(q[0]), impulse_n_s=num(float(np.linalg.norm(q[1:4])), 3), energy_to_the_oil_j=num(q[7], 3)) for b, q in zip(("housing", "disk", "tank"), np.reshape(s, (3, 8)))})


# ---- Added after the runs; no role in the verdict.
def clumps(where, key):
    """Oil within two spacings of the disk (the region of the limit on clumps): share with other oil nearer than half a spacing, over time."""
    size, dp, out = key[-3:], float(key[-3]) / 1e3, []
    c = centre(size)
    for f in files(where, key)[::5]:
        t, a = state(f)
        x = a[:, :3] - c
        r, z = np.hypot(x[:, 0], x[:, 1]), np.abs(x[:, 2])
        s = np.hypot(np.maximum(r - F.RAD, 0), np.maximum(z - F.WID / 2, 0))
        n = (s > 0) & (s < 2 * dp)
        d = tree(x).query(x[n], 2)[0][:, 1] / dp
        out.append(dict(t_s=num(t, 3), particles=int(n.sum()), share_nearer_than_half=num((d < 0.5).mean(), 3), nearest_oil_spacings_p10_50=[num(v, 3) for v in np.percentile(d, (10, 50))]))
    return out


def around(where, key):
    """The fastest particle in the last state and the oil it can see."""
    dp, a = float(key[-3]) / 1e3, state(files(where, key)[-1])[1]
    v = np.linalg.norm(a[:, 3:6], axis=1)
    i = int(v.argmax())
    near = [j for j in tree(a[:, :3]).query_ball_point(a[i, :3], 3 * dp) if j != i]
    apart = lambda j, k: num(float(np.linalg.norm(a[j, :3] - a[k, :3])) / dp, 3)
    return dict(speed_m_s=num(v[i]), oil_neighbours=[dict(off_spacings=apart(i, j), speed_m_s=num(v[j]), pressure_pa=num(a[j, 6], 3)) for j in near], these_lie_apart_spacings=[apart(j, k) for n, j in enumerate(near) for k in near[n + 1:]])


def corrected(where, key):
    """Replay with the no-penetration correction: the steps in which it acted on the particle, and the pressure there."""
    q = np.genfromtxt(where / key / "replay.csv", delimiter=",", names=True)
    total = np.stack([q[f"dv_dt_{k}"] for k in "xyz"], 1)
    left = np.linalg.norm(total - sum(np.stack([q[f"{n}_{k}"] for k in "xyz"], 1) for n in g68["TERMS"]) - np.stack([0 * q["gravity_y"], q["gravity_y"], 0 * q["gravity_y"]], 1), axis=1)
    on = left > 1e-3 * np.linalg.norm(total, axis=1).max()
    late = q["step"] > q["step"].max() - 120
    k = int(q["p_pa"].argmin())
    return dict(steps=len(q), steps_with_the_correction=int(on.sum()), in_the_last_120_steps=int((on & late).sum()), pressure_at_the_start_pa=num(q["p_pa"][0], 3), lowest_pressure_pa=num(q["p_pa"][k], 3), at_step=int(q["step"][k]))


added = dict(note="Added after the runs; no role in the verdict.", clumps_near_the_disk={n: clumps(*KEYS[n]) for n in ("off_4mm", "noshift_4mm", "off_2mm", "noshift_2mm") if n in runs},
             around_the_fastest_2mm={n: around(*KEYS[n]) for n in ("off_2mm", "noshift_2mm") if n in runs})
if (new / "noshift_nopen_4mm/replay.csv").exists():
    added["the_stop_with_the_correction_4mm"] = corrected(new, "noshift_nopen_4mm")
cost = {}
for p in sorted(cost_dir.glob("*/*/record.json")) if cost_dir else ():
    r = json.loads(p.read_text())
    cost[f"{p.parent.parent.name}/{p.parent.name}"] = num(1e3 * r["elapsed_s"] / r["steps_done"], 4)
out = dict(note="LLM-built. Rules: RULES.md. One run per setting. No flow is compared with the measurement. Each spacing is read with its own disk centre.", limits=A["LIMITS"], runs=runs, verdict=verdict, where_it_stopped=stops, replay_of_the_m1_068_stop=rep,
           no_penetration_correction=pen, added=added, oil_above_9_m_s={n: fast(*KEYS[n]) for n in ("off_2mm", "thin_2mm", "noshift_2mm", "noshift_nopen_2mm") if n in runs}, cost_ms_per_step=cost, device_time_h=num(sum(recs[k]["elapsed_s"] for k in recs if k.startswith("noshift")) / 3600, 3))
(here / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps(verdict, indent=1), cost, out["device_time_h"])
for k, r in runs.items():
    print(k, {a: r[a] for a in ("end_time_s", "stopped", "filled", "filled_last", "parts", "torque_nm", "at_window_mL", "in_walls", "bath", "ms_per_step", "to_the_stop", "oil_with_a_wall_in_reach") if a in r}, r["pressure_pa"] and r["pressure_pa"]["clump_share"])

# ---- pictures
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle

INK, MUTED = "#52514e", "#8b8a84"
KINDS = dict(off=("#8b8a84", "shifted everywhere (M1-065)"), nopen=("#c98500", "no-penetration correction alone (M1-069)"), noshift=("#257de0", "no shift at walls (this item)"), noshift_nopen=("#1baf7a", "no shift at walls and the correction"))
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#c3c2b7", "text.color": INK, "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK, "figure.facecolor": "#fcfcfb", "axes.facecolor": "#fcfcfb"})
fig, ax = plt.subplots(4, 2, figsize=(11, 11.5), constrained_layout=True, sharex="col", sharey="row")
for j, size in enumerate(("4mm", "2mm")):
    for kind, (col, label) in KINDS.items():
        name = f"{kind}_{size}"
        if name not in runs:
            continue
        centre(size)
        where, key = KEYS[name]
        dp = float(size[0]) / 1e3
        got = [state(f) for f in files(where, key)]
        rim = np.array([(t, A["g"]["dipped"](a, dp)["rim_dipped"]) for t, a in got])
        deep = np.array([(t, max(v[1] for v in A["m"]["deepest"](a[:, :3], dp).values())) for t, a in got])
        d, u = np.array([[q[0], -q[2]] for q in recs[name]["disk"]]), np.array([q[:2] for q in recs[name]["umax"]])
        w = 8 if size == "4mm" else 15
        avg = [np.convolve(d[:, k], np.ones(w) / w, "valid") for k in (0, 1)]
        for a, x, y in ((ax[0][j], rim[:, 0], 100 * rim[:, 1]), (ax[1][j], *avg), (ax[2][j], u[:, 0], u[:, 1]), (ax[3][j], deep[:, 0], deep[:, 1])):
            a.plot(1e3 * x, y, color=col, lw=2, label=label)
            if runs[name]["stopped"]:
                a.plot(1e3 * x[-1], y[-1], "x", color=col, ms=10, mew=3)
    t = np.linspace(0, 0.15 if size == "4mm" else 0.3, 300)
    ax[1][j].plot(1e3 * t, formula(t), color=INK, lw=1.2, ls=":", label="formula, wetted disk")
    ax[2][j].plot(1e3 * t, 8.43 * np.minimum(t / 0.1, 1), color=INK, lw=1.2, ls=":", label="rim of the disk")
    for a, lim in zip(ax[:, j], (50, 0.10, 10, 0.5)):
        a.axhline(lim, color="#c0392b", lw=1, ls="--", label="limit")
    ax[0][j].set_title(f"{size[0]} mm", fontsize=11)
    ax[3][j].set_xlabel("time [ms] (full speed from 100)")
for a, label in zip(ax[:, 0], ("rim below the level covered [%]", "torque on the disk [N m]", "fastest oil [m/s]", "deepest oil in a wall [spacings]")):
    a.set(ylabel=label, ylim=(0, None))
fig.legend(*ax[1][0].get_legend_handles_labels(), frameon=False, loc="outside lower center", ncols=3, fontsize=10)
ax[2][0].legend(*[v[-2:] for v in ax[2][0].get_legend_handles_labels()], frameon=False, loc="lower right", fontsize=9)
fig.savefig(here / "contact.png", dpi=100)

if "noshift_2mm" in runs:
    c, last = centre("2mm"), [A["head"](files(*KEYS[n])[-1]) for n in ("off_2mm", "noshift_2mm")]
    fig, ax = plt.subplots(1, 2, figsize=(12, 6), constrained_layout=True, sharey=True)
    for a, name in zip(ax, ("off_2mm", "noshift_2mm")):
        where, key = KEYS[name]
        t, p = state(min(files(where, key), key=lambda f: abs(A["head"](f) - min(0.16, *last))))
        x = (p[:, :3] - c) * 1e3
        cut = np.abs(x[:, 2]) < 2
        a.add_patch(Circle((0, 0), 80.5, fc="#d9d8d1", ec=INK, lw=1.2, zorder=0))
        dots = a.scatter(x[cut, 0], x[cut, 1], c=p[cut, 6], s=7, cmap="RdBu", vmin=-2500, vmax=2500, linewidths=0.15, edgecolors=MUTED)
        a.axhline(-60.4, color=MUTED, lw=0.8, ls=":")
        a.set(aspect="equal", xlabel="from the axis [mm]", xlim=(-134, 130), ylim=(-140, 128), title=f"{KINDS[name[:-4]][1]}, {t * 1e3:.0f} ms\nrim below the level {100 * A['g']['dipped'](p, 0.002)['rim_dipped']:.0f} % covered")
    ax[0].set_ylabel("above the axis [mm]")
    fig.colorbar(dots, ax=ax, label="pressure [Pa], 0 = air", shrink=0.8, extend="both")
    fig.savefig(here / "splash.png", dpi=90)
