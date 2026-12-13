#!/usr/bin/env python3
"""Analysis of M1-051 by RULES.md: analyse.py RAW_DIR -> summary.json, splash.png, drag.png. LLM-built.
No comparison with the measured flow."""
import csv, json, math, pathlib, re, sys
import numpy as np
from scipy.linalg import solve_banded

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from make_cases import SETTINGS

raw, here = pathlib.Path(sys.argv[1]), pathlib.Path(__file__).parent
NU, RHO, OMEGA, C0 = 0.103545 / 885, 885.0, 104.71975511965977, 100.0
CONTACT_S, BAND, THROWN_ML = 0.014, (0.75, 1.25), 1.0


def num(x, n=4):
    return None if x is None else float(f"{x:.{n}g}")


def load(p):
    return json.loads(p.read_text()) if p.exists() else None


def frame(p):
    head, *rows = p.read_text().splitlines()
    a = np.array([[float(v) for v in r] for r in list(csv.reader(rows))[1:]])
    return float(head.split("=")[1]), a[:, 1:4], a[:, 4]


def surface_distance(x, disk):
    """Distance from the disk's surface (0 inside)."""
    c = disk["centre_m"]
    dr = np.hypot(x[:, 0] - c[0], x[:, 1] - c[1]) - disk["radius_m"]
    dz = np.abs(x[:, 2] - c[2]) - disk["length_m"] / 2
    return np.hypot(np.maximum(dr, 0), np.maximum(dz, 0))


def oil(p, disk, dp, vp):
    t, x, u = frame(p)
    up = x[:, 1] > disk["centre_m"][1]
    s = surface_distance(x, disk)
    return dict(t_s=num(t), nearest_oil_to_disk_mm=num(s.min() * 1e3), nearest_oil_spacings=num(s.min() / dp, 3), oil_within_1_spacing_mL=num((s < dp).sum() * vp),
                above_axis_free_mL=num((up & (s > 2 * dp)).sum() * vp), above_axis_at_disk_mL=num((up & (s <= 2 * dp)).sum() * vp),
                highest_above_axis_mm=num((x[:, 1].max() - disk["centre_m"][1]) * 1e3), fastest_m_s=num(u.max()),
                faster_than_half_rim_mL=num((u > 0.5 * OMEGA * disk["radius_m"]).sum() * vp))


def splash(p):
    r = load(p)
    if r is None:
        return None
    s, case = r["scene"], r["case"]
    c, disk, dp = s["circulation"], case["bodies"][0]["shape"]["cylinder"], case["spacing_m"]
    vp = c["particle_volume_m3"] * 1e6
    t_end = s["end_time_s"]
    tq = np.array([[q[0], q[2]] for q in s["body_loads"]["bodies"][0]["series"]])
    early = t_end < 0.11
    w = tq[:, 0] >= (t_end - 0.01 if early else 0.1)
    frames = [oil(f, disk, dp, vp) for f in sorted(p.with_suffix("").glob("frame_[1-4s]*.csv"))]
    last = frames[-1]
    counted = c["ledger"]["drained"] * vp
    return dict(revision=r["code_revision"], device=r["device"]["name"], precision=case["wcsph"]["precision"], particles=c["particles_total"], steps_done=s["steps_done"],
                end_time_s=num(t_end), planned_end_s=case["wcsph"]["end_time_s"], stopped=c["stopped"], ledger_closes_every_step=c["ledger_closes_every_step"], checks_pass=s["acceptance"]["pass"],
                torque_nm=num(-tq[w, 1].mean()), torque_from="last 10 ms before the stop" if early else "0.10 s to the end",
                torque_first_and_second_half_nm=[num(-h.mean()) for h in np.array_split(tq[w, 1], 2)],
                fastest_oil_m_s=num(max([q[1] for q in s["history"]] + [f["fastest_m_s"] for f in frames])), counted_at_window_mL=num(counted), first_count_before_s=num(next((q[0] for q in c["series"] if q[1] > 0), None)),
                frames=frames, thrown=bool(max(counted, last["above_axis_free_mL"]) >= THROWN_ML),
                level_near_wall_and_behind_tank_mm=[num(v * 1e3) for v in c["levels"][-1][1]],
                elapsed_s=num(s["performance"]["elapsed_s"]), particle_steps_per_s=num(c["particle_steps_per_s"], 3), peak_memory_mib=num(s["performance"]["peak_device_memory_mib"]))


def exact_start_up(r1, r2, times):
    """Laminar start-up between cylinders, inner one set to OMEGA at t = 0. Returns angular impulse per length [N s] given to the liquid up to each time:
    its angular momentum minus what the outer wall took (negligible here). Implicit steps growing from 1e-9 s, grid clustered at the inner wall."""
    n = 1500
    q = np.linspace(0, 1, n + 1)
    r = r1 + (r2 - r1) * (np.exp(6 * q) - 1) / (math.exp(6) - 1)
    f = 0.5 * (r[1:] + r[:-1])
    u = np.zeros(n + 1)
    u[0] = OMEGA * r1
    t, dt, out, lost = 0.0, 1e-9, [], 0.0
    # r^2 du/dt = d/dr (nu r^3 d(u/r)/dr): conserves angular momentum on the grid
    k = NU * f**3 / np.diff(r)
    vol = (f[1:] ** 4 - f[:-1] ** 4) / 4 / r[1:-1]          # integral of r^3 dr, per r: weight of u
    for t_out in times:
        while t < t_out * (1 - 1e-12):
            d = min(dt, t_out - t)
            ab = np.zeros((3, n - 1))
            ab[1] = vol / d + (k[1:] + k[:-1]) / r[1:-1]
            ab[0, 1:] = -k[1:-1] / r[2:-1]
            ab[2, :-1] = -k[1:-1] / r[1:-2]
            b = vol * u[1:-1] / d
            b[0] += k[0] * OMEGA
            new = solve_banded((1, 1), ab, b)
            u[1:-1] = new
            lost += d * 2 * math.pi * RHO * k[-1] * new[-1] / r[-2]
            t += d
            dt = min(dt * 1.02, 2e-5)
        out.append(2 * math.pi * RHO * (vol * u[1:-1]).sum() + lost)
    return out


def ring(p):
    r = load(p)
    c = json.loads((raw.parent / "cases" / "ring" / p.name).read_text())["couette"]
    base = dict(spacing_mm=c["spacing_m"] * 1e3, layers_across=round((c["r_outer_m"] - c["r_inner_m"]) / c["spacing_m"]))
    if r is None:
        log = p.with_suffix(".log")
        why = re.search(r"max \|u\| = .*", log.read_text()) if log.exists() else None
        return {**base, "stopped": why.group(0) if why else "no record", "D": None}
    k = r["couette"]
    h = np.array([[q[0], -q[2]] for q in k["history"]])
    ex = exact_start_up(c["r_inner_m"], c["r_outer_m"], [CONTACT_S, 2 * CONTACT_S])
    t = np.concatenate([[0], h[:, 0]])
    j = np.concatenate([[0], np.cumsum(h[:, 1] * np.diff(t))])      # each row stands for the steps since the row before
    d1, d2 = (np.interp(x, t, j) / e for x, e in zip((CONTACT_S, 2 * CONTACT_S), ex))
    return {**base, "stopped": None, "D": num(d1), "D_28ms": num(d2), "right": bool(BAND[0] <= d1 <= BAND[1]), "exact_impulse_14ms_N_s": num(ex[0]),
            "fastest_m_s": num(max(q[1] for q in k["history"])), "wall_time_s": num(k["wall_time_s"])}


def steady(p):
    k = load(p)
    if k is None:
        return dict(stopped=True)
    k = k["couette"]
    return dict(layers_across=k["gap_particles"], torque_error=num(k["torque"]["inner_relative_error"]), profile_error=num(k["acceptance"]["profile_max_abs_error_over_omega_r1"]), wall_time_s=num(k["wall_time_s"]))


out = dict(note="LLM-built. Rules: RULES.md. No flow is compared with the measurement.",
           numerical_viscosity=dict(formula="without the limiter the Riemann term equals a viscosity c <r>/10 = c h/9 (pair force c du V dW against 10 nu V dW du / r, Wendland C2)",
                                    over_oil={f"{d:g} mm": num(C0 * 1.5e-3 * d / 9 / NU, 3) for d in (4, 2, 1.5, 1, 0.5)}))


def disk_torque_estimate():
    """Laminar friction on the dipped part of the disk at full speed [N m]: every ring of it drags still oil along its arc under the level, as a
    moving surface does (mean friction 0.8875 rho U^2 / sqrt(U L / nu), Sakiadis 1961). An estimate, no exact value; not in RULES.md."""
    rad, depth, width = 0.0805, 0.0604, 0.025
    arc = lambda r: 2 * np.arccos(depth / r) * r
    stress = lambda r: 0.8875 * RHO * (OMEGA * r) ** 2 / np.sqrt(OMEGA * r * arc(r) / NU)
    r = np.linspace(depth, rad, 4001)[1:]
    return float(stress(rad) * arc(rad) * width * rad + 2 * (stress(r) * arc(r) * r).sum() * (r[1] - r[0]))


out["disk_torque_estimate_nm"] = num(disk_torque_estimate(), 2)
out["splash"] = {p.stem: splash(p) for s in SETTINGS for dp in (4, 2) if (p := raw / "splash" / f"{s}_{dp}mm.json").exists()}
out["ring"] = {f"{s}_{d:g}mm": ring(raw / "ring" / f"{s}_{d:g}mm.json") for s in SETTINGS for d in (4, 2, 1.5, 1, 0.5) if (raw / "ring" / f"{s}_{d:g}mm.log").exists()}
out["steady"] = {p.stem: steady(p) for p in sorted((raw / "steady").glob("*.json"))}

sp, rg = out["splash"], out["ring"]
fix = [s for s in SETTINGS if s.startswith("opt_") and (q := sp.get(f"{s}_4mm")) and q["thrown"] and not q["stopped"] and rg.get(f"{s}_4mm", {}).get("right")]
excess = [s for s in SETTINGS if (q := sp.get(f"{s}_4mm")) and q["thrown"] and (rg.get(f"{s}_4mm", {}).get("D") or 0) > BAND[1]]
fine = [k for k in sp if k.endswith("_2mm")]
x = bool(fine and sp[fine[0]]["thrown"] and not sp[fine[0][:-4] + "_4mm"]["thrown"])
out["verdict"] = dict(settings_that_fix_it=fix, throws_by_excess_drag=excess, fine_run=fine, fine_run_throws_where_4mm_does_not=x,
                      answer=None if not fine else {(1, 0): "setting", (0, 1): "spacing", (1, 1): "both", (0, 0): "cannot be told"}[(int(bool(fix)), int(x))],
                      start_m1035=None if not fine else bool(sp[fine[0]]["counted_at_window_mL"] >= THROWN_ML and rg[fine[0]].get("right") and rg.get(fine[0][:-4] + "_1.5mm", {}).get("right")))
out["device_time_h"] = num((sum(q["elapsed_s"] for q in sp.values()) + sum(q.get("wall_time_s", 0) for q in [*rg.values(), *out["steady"].values()])) / 3600, 3)
(here / "summary.json").write_text(json.dumps(out, indent=1) + "\n")

# ---- pictures
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Rectangle

BLUE, ORANGE, INK = "#257de0", "#f47230", "#52514e"
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#c3c2b7", "text.color": INK, "axes.labelcolor": INK,
                     "xtick.color": INK, "ytick.color": INK, "figure.facecolor": "#fcfcfb", "axes.facecolor": "#fcfcfb"})
panels = [(k, t) for k, t in (("opt_4mm", "opt-in scheme, 4 mm"), ("opt_no_limiter_4mm", "the same without the limiter, 4 mm"), ("opt_2mm", "opt-in scheme, 2 mm")) if k in sp]
fig, ax = plt.subplots(2, len(panels), figsize=(4.6 * len(panels), 6.6), squeeze=False, constrained_layout=True, height_ratios=[1.35, 1])
for j, (k, title) in enumerate(panels):
    case = load(raw / "splash" / f"{k}.json")["case"]
    disk, tank, win, dp = case["bodies"][0]["shape"]["cylinder"], case["bodies"][1]["shape"]["box"], case["circulation"]["window"], case["spacing_m"] * 1e3
    c, rad = [v * 1e3 for v in disk["centre_m"]], disk["radius_m"] * 1e3
    t, x, u = frame(sorted((raw / "splash" / k).glob("frame_[4s]*.csv"))[-1])
    x = x * 1e3
    x[:, :2] -= c[:2]
    cut = np.abs(x[:, 2] - c[2]) < 12.5                                      # only oil under the disk's rim, not beside its faces
    for row, size in ((0, 3.2), (1, None)):
        a = ax[row][j]
        lim = ((-c[0], 152), (-c[1], 266 - c[1])) if row == 0 else ((-32, 32), (-100, -65))
        a.set(xlim=lim[0], ylim=lim[1], aspect="equal")
        if row == 0:
            m = a.scatter(x[cut, 0], x[cut, 1], c=u[cut], s=size * (dp / 4) ** 1.5, cmap="Blues", vmin=-2, vmax=8.43, linewidths=0)
            a.add_patch(Rectangle(((tank["centre_m"][0] - tank["size_m"][0] / 2) * 1e3 - c[0], -c[1]), tank["size_m"][0] * 1e3, 266, fc="#e8e7e1", ec=INK, lw=1, zorder=0))
            wy = (win["centre_m"][1] * 1e3 - c[1], win["half_extents_m"][0] * 1e3)
            a.plot([win["centre_m"][0] * 1e3 - c[0]] * 2, [wy[0] - wy[1], wy[0] + wy[1]], color=ORANGE, lw=4, solid_capstyle="butt")
            a.annotate("window", (win["centre_m"][0] * 1e3 - c[0], wy[0]), (-6, 0), textcoords="offset points", ha="right", va="center")
            s = sp[k]
            a.set_title(f"{title}\n" + (f"stopped at {s['end_time_s']:.3f} s" if s["stopped"] else f"t = {t:.2f} s") + f", counted {s['counted_at_window_mL']:.2f} mL", fontsize=10.5)
        else:
            for q, v in zip(x[cut], u[cut]):
                if abs(q[0]) < 36 and -104 < q[1] < -60:
                    a.add_patch(Circle(q[:2], dp / 2, fc=plt.cm.Blues((v + 2) / 10.43), ec="white", lw=0.2, alpha=0.8))
            a.set_title(f"under the disk: nearest oil {s['frames'][-1]['nearest_oil_to_disk_mm']:.1f} mm = {s['frames'][-1]['nearest_oil_spacings']:.1f} spacings", fontsize=10)
            a.set_xlabel("from the axis [mm]")
        a.add_patch(Circle((0, 0), rad, fc="#d9d8d1", ec=INK, lw=1.2))
    ax[0][0].set_ylabel("above the axis [mm]")
    ax[1][0].set_ylabel("above the axis [mm]")
fig.colorbar(m, ax=ax[0], label="oil speed [m/s]", shrink=0.8, boundaries=np.linspace(0, 8.43, 100), ticks=[0, 2, 4, 6, 8])
fig.savefig(here / "splash.png", dpi=110)

push = json.loads((here / "wall_push.json").read_text())
fig, ax = plt.subplots(1, 2, figsize=(11, 4), constrained_layout=True)
a = ax[0]
for name, label, col, mk in (("default", "default scheme (no limiter)", ORANGE, "s"), ("opt", "opt-in scheme (limiter)", BLUE, "o")):
    q = sorted((v["spacing_mm"], v["D"]) for k, v in rg.items() if k.startswith(name + "_") and k[len(name) + 1].isdigit() and v["D"])
    a.plot(*zip(*q), color=col, lw=2, marker=mk, ms=8, label=label)
    for d, v in q:
        a.annotate(f"{v:.1f}", (d, v), (0, 8), textcoords="offset points", ha="center", fontsize=9)
a.axhspan(*BAND, color="#d9d8d1", lw=0)
a.annotate("right: 0.75 to 1.25", (3.9, 1.0), ha="right", va="center", fontsize=9)
a.set(yscale="log", xlim=(0, 4.4), ylim=(0.6, 80), xlabel="spacing [mm]", ylabel="drag / exact drag", title="Closed ring, first 14 ms")
a.set_yticks([1, 3, 10, 30], ["1", "3", "10", "30"])
a.minorticks_off()
a.legend(frameon=False, loc="upper left", bbox_to_anchor=(0, 0.62))
a = ax[1]
for dp, col, mk in ((4, BLUE, "o"), (2, ORANGE, "s")):
    q = [(r[0], r[1] / 9.81) for r in push[f"limiter_{dp}mm"]]
    a.plot(*zip(*q), color=col, lw=2, marker=mk, ms=8, label=f"limiter, {dp} mm")
a.axhline(1, color=INK, lw=1)
a.annotate("gravity", (0.5, 1), (0, 4), textcoords="offset points", fontsize=9)
a.set(yscale="log", ylim=(0.05, 5000), xlabel="distance from the wall [spacings]", ylabel="push away from the wall / gravity", title="Wall sliding at rim speed (without limiter: no push)")
a.legend(frameon=False)
fig.savefig(here / "drag.png", dpi=110)
