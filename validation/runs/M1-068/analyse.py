#!/usr/bin/env python3
"""Analysis of M1-068 by RULES.md: analyse.py RAW M1_065_RAW M1_064_RAW M1_062_RAW M1_056_RAW WALLS_2MM [COST_DIR] -> summary.json, contact.png, splash.png. LLM-built.
Measures, limits and judgement: the functions of validation/runs/M1-064/analyse.py (commit 8f98e28), which takes its own from M1-065 and M1-062; read from git and not copied.
A stopped run also needs RAW/<name>/replay.csv (m1068-watch replay)."""
import json, math, pathlib, subprocess, sys
import numpy as np
import forecast as P

new, r65, r64 = (pathlib.Path(a) for a in sys.argv[1:4])
here = pathlib.Path(__file__).resolve().parent
code = subprocess.run(["git", "show", "8f98e28:validation/runs/M1-064/analyse.py"], cwd=here, check=True, capture_output=True, text=True).stdout
A = {"__file__": str(here / "x.py")}
keep, sys.argv = sys.argv, ["x", str(r64), str(r65), *sys.argv[4:7]]
sys.modules["forecast"] = P.F                                                          # what that code imports under this name
exec(code.split("\nKEYS = dict(")[0], A)                                               # definitions only
exec("def fast(" + code.split("\ndef fast(")[1].split("\n\n\ndef sums(")[0], A)
sys.argv = keep
read, judge, centre, bath, fast = (A[k] for k in "read judge centre bath fast".split())
g, F, num, state, files, formula, walls_2mm = A["g"], P.F, A["num"], A["state"], A["files"], A["formula"], A["walls_2mm"]
cost_dir = pathlib.Path(sys.argv[7]) if len(sys.argv) > 7 else None

KEYS = dict(thin_4mm=(new, "thin_4mm"), thin_2mm=(new, "thin_2mm"), off_4mm=(r65, "both_off_4mm"), off_2mm=(r65, "both_off_2mm"), reset_4mm=(r64, "reset_4mm"), reset_2mm=(r64, "reset_2mm"), both_on_4mm=(r65, "base_4mm"))
HOLDS = ("reaches_the_end", "filled", "dipped_rim", "torque")                          # question A of the rules
REST = ("window", "clumps", "spread", "false_pressure_mean", "false_pressure_scatter")
runs, recs, verdict = {}, {}, {}
for name, (where, key) in KEYS.items():
    if (where / key / "record.json").exists():
        runs[name], recs[name] = read(where, key)
for name in ("thin_4mm", "thin_2mm"):
    if name in runs:
        v = judge(runs[name])["met"]
        stopped = not v["reaches_the_end"]
        verdict[name] = dict(met=v, a_disk_holds_its_oil="not shown, the run stopped" if stopped else all(v[k] for k in HOLDS), b_oil_stays_out_of_walls=v["no_oil_in_walls"], missed=[k for k, x in v.items() if not x])
if "thin_2mm" in verdict:
    v = verdict["thin_2mm"]
    a, b, rest = v["a_disk_holds_its_oil"], v["b_oil_stays_out_of_walls"], [k for k in REST if not v["met"][k]]
    verdict["m1_035"] = ("does not start: the stop comes first" if not v["met"]["reaches_the_end"] else "does not start: too little oil" if a is not True else f"does not start: {', '.join(rest)} first" if rest
                         else "can start" if b else "can start as soon as the leak is closed and one 2 mm run with both meets all limits")


def below(where, key):
    """2 mm states from 0.10 s: how much of each region the option floors."""
    centre("2mm")
    out = []
    for f in files(where, key)[20::4]:
        t, a = state(f)
        rel, at = F.summed(a[:, :3], F.walls_at(walls_2mm, t), P.DP)[0], F.places(a, P.DP)
        speed = np.linalg.norm(a[:, 3:6], axis=1)
        out.append(dict(t_s=num(t), **{n: P.row(a, rel, m) for n, m in dict(all_oil=speed >= 0, rim_dipped=at["rim_dipped"], rim_above=at["rim_above"], bath=at["bath"], in_walls=at["in_walls"], above_9_m_s=speed > 9).items()}))
    return out


TERMS = ("push_oil", "suction_oil", "push_wall", "suction_wall", "dissipation_oil", "dissipation_wall", "viscosity_oil", "viscosity_wall")


def driven(where, key):
    """Replay of the last milliseconds: work per mass of each force on the particles that were too fast, up to the step of the limit."""
    size, p = key[-3:], where / key / "replay.csv"
    c, dp = centre(size), float(key[-3]) / 1e3
    q = np.genfromtxt(p, delimiter=",", names=True)
    rec = recs["thin_" + size]
    dt, over, out = rec["dt_s"], rec["first_exceed_slot_and_step"][1], []
    vec = lambda r, n: np.stack([r[f"{n}_{k}"] for k in "xyz"], 1)
    for i in np.unique(q["id"]):
        r = q[(q["id"] == i) & (q["step"] <= over)]
        u, total = np.stack([r["u"], r["v"], r["w"]], 1), vec(r, "dv_dt")
        mid = u + 0.5 * dt * total                                                     # so that the work is exactly the change of u^2 / 2
        a = {n: vec(r, n) for n in TERMS} | dict(gravity=np.stack([0 * r["gravity_y"], r["gravity_y"], 0 * r["gravity_y"]], 1))
        off = np.abs(sum(a.values()) - total).max() / np.abs(total).max()
        work = {n: float((f * mid).sum() * dt) for n, f in a.items()}
        speed, end = np.linalg.norm(u, axis=1), np.linalg.norm(u[-1] + dt * total[-1])
        x, y = r["x"] - c[0], r["y"] - c[1]
        rad = np.hypot(x, y)
        # Added after the runs: along the turning direction, the stored velocity against the way really made; the rest is particle shifting, which moves a particle and leaves its velocity.
        along = np.stack([-y / rad, x / rad, 0 * x], 1)
        after = u + dt * total
        shift = np.diff(np.stack([r["x"], r["y"], r["z"]], 1), axis=0) - dt * after[:-1]
        carried = float((after * along).sum(1)[:-1].mean())
        back = float((shift * along[:-1]).sum() / dt / len(shift))
        turn = dict(stored_velocity_m_s=num(carried, 3), shifting_m_s=num(back, 2), way_made_m_s=num(carried + back, 3), rim_at_that_radius_m_s=num(float(F.OMEGA * rad.mean()), 3), suction_oil_m_s2=num(float((a["suction_oil"] * along).sum(1).mean()), 3), suction_wall_m_s2=num(float((a["suction_wall"] * along).sum(1).mean()), 3),
                    inward_suction_wall_m_s2=num(float(-(a["suction_wall"][:, 0] * x / rad + a["suction_wall"][:, 1] * y / rad).mean()), 3))
        out.append(dict(id=int(i), steps=len(r), from_s=num(r["t_s"][0], 5), to_s=num(r["t_s"][-1] + dt, 5), speed_m_s=[num(speed[0]), num(end)], work_per_mass_j_kg={k: num(v, 3) for k, v in work.items()}, sum_of_work=num(sum(work.values()), 4), change_of_kinetic_energy=num(0.5 * (end**2 - speed[0]**2), 4),
                        largest=max(work, key=work.get), split_off_by=num(off, 2), kernel_sum_p10_50_90=[num(v, 3) for v in np.percentile(r["kernel_sum_over_rest"], (10, 50, 90))], share_of_steps_below=num((r["kernel_sum_over_rest"] < P.BELOW).mean(), 3),
                        suction_work_while_above_the_threshold=num(float(((a["suction_oil"] + a["suction_wall"]) * mid).sum(1)[r["kernel_sum_over_rest"] >= P.BELOW].sum() * dt), 3),
                        oil_neighbours_median=num(np.median(r["oil_neighbours"]), 3), wall_neighbours_median=num(np.median(r["wall_neighbours"]), 3), off_the_rim_spacings=[num((rad[k] - F.RAD) / dp, 3) for k in (0, -1)], degrees_past_the_lowest_point=[num(math.degrees(math.atan2(x[k], -y[k])), 4) for k in (0, -1)],
                        added_along_the_turn=turn, kernel_sum_at_the_end=num(r["kernel_sum_over_rest"][-1], 3), pressure_at_the_end_pa=num(r["p_pa"][-1], 3)))
    total = {n: num(sum(o["work_per_mass_j_kg"][n] for o in out), 3) for n in (*TERMS, "gravity")}
    return dict(particles=out, work_summed_over_the_particles=total, largest=max(total, key=total.get))


stops = {}
for name in ("thin_4mm", "thin_2mm"):
    if name in runs and runs[name]["stopped"]:
        centre(name[-3:])
        stops[name] = g["first_fast"](new, name, float(name[-3]) / 1e3)
        if (new / name / "replay.csv").exists():
            stops[name]["forces"] = driven(new, name)
def runaway(where, key):
    """2 mm states from 0.10 s: oil whose own pressure, floored in the force or not, is far below that of the air."""
    centre("2mm")
    out = []
    for f in files(where, key)[20::4]:
        t, a = state(f)
        far = a[:, 6] < -2e4
        rel = F.summed(a[:, :3], F.walls_at(walls_2mm, t), P.DP)[0]
        out.append(dict(t_s=num(t), lowest_pa=num(a[:, 6].min(), 3), below_minus_20_kpa=int(far.sum()), of_them_above_the_threshold=int((rel[far] >= P.BELOW).sum())))
    return out


added = dict(note="No role in the verdict.", oil_with_very_low_pressure_2mm={n: runaway(*KEYS[n]) for n in ("off_2mm", "thin_2mm") if n in runs}, oil_above_9_m_s={n: fast(*KEYS[n]) for n in ("off_2mm", "reset_2mm", "thin_2mm") if n in runs}, floored_by_the_option_2mm=below(new, "thin_2mm") if "thin_2mm" in runs else None)
cost = {}
for p in cost_dir.glob("*/*/record.json") if cost_dir else ():
    r = json.loads(p.read_text())
    cost[f"{p.parent.parent.name}/{p.parent.name}"] = num(1e3 * r["elapsed_s"] / r["steps_done"], 4)
out = dict(note="LLM-built. Rules: RULES.md. One run per setting. No flow is compared with the measurement. Each spacing is read with its own disk centre.", limits=A["LIMITS"], runs=runs, verdict=verdict, where_it_stopped=stops, added=added,
           cost_ms_per_step=dict(sorted(cost.items())), device_time_h=num(sum(r["elapsed_s"] for k, r in runs.items() if k.startswith("thin")) / 3600, 3))
(here / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps(verdict, indent=1), json.dumps(stops, indent=1), cost, out["device_time_h"])
for k, r in runs.items():
    print(k, {a: r[a] for a in ("end_time_s", "stopped", "filled", "filled_last", "parts", "torque_nm", "at_window_mL", "in_walls", "bath", "ms_per_step", "to_the_stop") if a in r}, r["pressure_pa"] and r["pressure_pa"]["clump_share"])

# ---- pictures
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle

INK, MUTED = "#52514e", "#8b8a84"
KINDS = dict(off=("#8b8a84", "suction everywhere (M1-065)"), reset=("#1baf7a", "density reset (M1-064)"), thin=("#257de0", "no suction below 0.56 (this item)"))
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#c3c2b7", "text.color": INK, "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK, "figure.facecolor": "#fcfcfb", "axes.facecolor": "#fcfcfb"})
fig, ax = plt.subplots(3, 2, figsize=(11, 9), constrained_layout=True, sharex="col", sharey="row")
for j, size in enumerate(("4mm", "2mm")):
    for kind, (col, label) in KINDS.items():
        name = f"{kind}_{size}"
        if name not in runs:
            continue
        centre(size)
        where, key = KEYS[name]
        rim = np.array([(t, g["dipped"](a, float(size[0]) / 1e3)["rim_dipped"]) for t, a in map(state, files(where, key))])
        d, u = np.array([[q[0], -q[2]] for q in recs[name]["disk"]]), np.array([q[:2] for q in recs[name]["umax"]])
        w = 8 if size == "4mm" else 15
        avg = [np.convolve(d[:, k], np.ones(w) / w, "valid") for k in (0, 1)]
        for a, x, y in ((ax[0][j], rim[:, 0], 100 * rim[:, 1]), (ax[1][j], *avg), (ax[2][j], u[:, 0], u[:, 1])):
            a.plot(1e3 * x, y, color=col, lw=2, label=label)
            if runs[name]["stopped"]:
                a.plot(1e3 * x[-1], y[-1], "x", color=col, ms=10, mew=3)
    t = np.linspace(0, 0.15 if size == "4mm" else 0.3, 300)
    ax[1][j].plot(1e3 * t, formula(t), color=INK, lw=1.2, ls=":", label="formula, wetted disk")
    ax[2][j].plot(1e3 * t, 8.43 * np.minimum(t / 0.1, 1), color=INK, lw=1.2, ls=":", label="rim of the disk")
    for a, lim in zip(ax[:, j], (50, 0.10, 10)):
        a.axhline(lim, color="#c0392b", lw=1, ls="--", label="limit")
    ax[0][j].set_title(f"{size[0]} mm", fontsize=11)
    ax[2][j].set_xlabel("time [ms] (full speed from 100)")
ax[0][0].set(ylabel="rim below the level covered [%]", ylim=(0, None))
ax[1][0].set(ylabel="torque on the disk [N m]", ylim=(0, None))
ax[2][0].set(ylabel="fastest oil [m/s]", ylim=(0, None))
ax[1][0].legend(frameon=False, loc="upper left", fontsize=9)
ax[2][0].legend(*[v[-2:] for v in ax[2][0].get_legend_handles_labels()], frameon=False, loc="lower right", fontsize=9)
fig.savefig(here / "contact.png", dpi=100)

if "thin_2mm" in runs:
    c, last = centre("2mm"), A["head"](files(new, "thin_2mm")[-1])
    fig, ax = plt.subplots(1, 2, figsize=(12, 6), constrained_layout=True, sharey=True)
    for a, (kind, t0) in zip(ax, (("off", 0.15), ("thin", 0.15))):
        where, key = KEYS[f"{kind}_2mm"]
        t, p = state(min(files(where, key), key=lambda f: abs(A["head"](f) - min(t0, last))))
        x = (p[:, :3] - c) * 1e3
        cut = np.abs(x[:, 2]) < 2
        a.add_patch(Circle((0, 0), 80.5, fc="#d9d8d1", ec=INK, lw=1.2, zorder=0))
        dots = a.scatter(x[cut, 0], x[cut, 1], c=p[cut, 6], s=7, cmap="RdBu", vmin=-2500, vmax=2500, linewidths=0.15, edgecolors=MUTED)
        a.axhline(-60.4, color=MUTED, lw=0.8, ls=":")
        a.set(aspect="equal", xlabel="from the axis [mm]", xlim=(-134, 130), ylim=(-140, 128), title=f"{KINDS[kind][1]}, {t * 1e3:.0f} ms\nrim below the level {100 * g['dipped'](p, 0.002)['rim_dipped']:.0f} % covered")
    ax[0].set_ylabel("above the axis [mm]")
    fig.colorbar(dots, ax=ax, label="pressure [Pa], 0 = air", shrink=0.8, extend="both")
    fig.savefig(here / "splash.png", dpi=90)
