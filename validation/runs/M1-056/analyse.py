#!/usr/bin/env python3
"""Analysis of M1-056 by RULES.md: analyse.py RAW_DIR M1_051_RAW_DIR -> summary.json, splash.png, drag.png. LLM-built. No comparison with the measured flow.
Definitions of drag, thrown oil and torque as in validation/runs/M1-051/analyse.py."""
import csv, json, math, pathlib, sys
import numpy as np
from scipy.linalg import solve_banded

raw, old, here = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), pathlib.Path(__file__).parent
NU, RHO, OMEGA, G = 0.103545 / 885, 885.0, 104.71975511965977, 9.81
CONTACT_S, BAND, WANTED_ML, CLOSED_SPACINGS, CLOSED_SHARE = 0.014, (0.75, 1.25), 1.0, 1.0, 0.25
REST_SPEED = 0.01 * math.sqrt(G * 0.076)


def num(x, n=4):
    return None if x is None else float(f"{x:.{n}g}")


def load(p):
    return json.loads(p.read_text()) if p.exists() else None


def frame(p):
    head, *rows = p.read_text().splitlines()
    a = np.array([[float(v) for v in r] for r in list(csv.reader(rows))[1:]])
    return float(head.split("=")[1]), a[:, 1:4], a[:, 4]


def depth_in_box(x, lo, hi):
    """Depth below the surface of a box, negative outside."""
    return np.minimum(x - lo, hi - x).min(1)


def depth_in_disk(x, d):
    c = d["centre_m"]
    return np.minimum(d["radius_m"] - np.hypot(x[:, 0] - c[0], x[:, 1] - c[1]), d["length_m"] / 2 - np.abs(x[:, 2] - c[2]))


def distance_to_disk(x, d):
    c = d["centre_m"]
    return np.hypot(np.maximum(np.hypot(x[:, 0] - c[0], x[:, 1] - c[1]) - d["radius_m"], 0), np.maximum(np.abs(x[:, 2] - c[2]) - d["length_m"] / 2, 0))


def oil(p, case, vp):
    t, x, u = frame(p)
    disk, tank, dp = case["bodies"][0]["shape"]["cylinder"], case["bodies"][1]["shape"]["box"], case["spacing_m"]
    tc, ts = np.array(tank["centre_m"]), np.array(tank["size_m"])
    space = np.floor(np.array(case["housing"]["size_m"]) / dp * (1 + 1e-9)) * dp           # the oil space between the housing's wall particles
    inside = dict(disk=depth_in_disk(x, disk), tank=depth_in_box(x, tc - ts / 2, tc + ts / 2), housing=-depth_in_box(x, 0 * space, space))
    s = distance_to_disk(x, disk)
    out = inside["disk"] < 0
    up = x[:, 1] > disk["centre_m"][1]
    return dict(t_s=num(t), nearest_oil_spacings=num(s[out].min() / dp, 3), nearest_oil_mm=num(s[out].min() * 1e3), oil_within_1_spacing_mL=num((out & (s < dp)).sum() * vp),
                above_axis_free_mL=num((up & (s > 2 * dp)).sum() * vp), above_axis_at_disk_mL=num((up & (s <= 2 * dp)).sum() * vp),
                highest_above_axis_mm=num((x[:, 1].max() - disk["centre_m"][1]) * 1e3), fastest_m_s=num(u.max()), faster_than_half_rim_mL=num((u > 0.5 * OMEGA * disk["radius_m"]).sum() * vp),
                in_walls={k: dict(particles=int((v > 0).sum()), mL=num((v > 0).sum() * vp), deepest_spacings=num(max(v.max(), 0) / dp, 3)) for k, v in inside.items()})


def splash(p):
    r = load(p)
    if r is None:
        return None
    s, case = r["scene"], r["case"]
    c = s["circulation"]
    vp = c["particle_volume_m3"] * 1e6
    t_end = s["end_time_s"]
    tq = np.array([[q[0], q[2]] for q in s["body_loads"]["bodies"][0]["series"]])
    early = t_end < 0.11
    w = tq[:, 0] >= (t_end - 0.01 if early else 0.1)
    frames = [oil(f, case, vp) for f in sorted(p.with_suffix("").glob("frame_*.csv"))]
    counted = c["ledger"]["drained"] * vp
    closed = [f["nearest_oil_spacings"] <= CLOSED_SPACINGS and f["oil_within_1_spacing_mL"] >= CLOSED_SHARE * frames[0]["oil_within_1_spacing_mL"] for f in frames[-2:]]
    deepest = max(v["deepest_spacings"] for f in frames for v in f["in_walls"].values())
    return dict(revision=r["code_revision"], device=r["device"]["name"], particles=c["particles_total"], steps_done=s["steps_done"], end_time_s=num(t_end),
                planned_end_s=case["wcsph"]["end_time_s"], stopped=c["stopped"], ledger_closes_every_step=c["ledger_closes_every_step"], checks_pass=s["acceptance"]["pass"],
                torque_nm=num(-tq[w, 1].mean()), torque_from="last 10 ms before the stop" if early else "0.10 s to the end", torque_first_and_second_half_nm=[num(-h.mean()) for h in np.array_split(tq[w, 1], 2)],
                fastest_oil_m_s=num(max([q[1] for q in s["history"]] + [f["fastest_m_s"] for f in frames])),
                counted_at_window_mL=num(counted), counted_particles=c["ledger"]["drained"], first_count_before_s=num(next((q[0] for q in c["series"] if q[1] > 0), None)),
                thrown=bool(max(counted, frames[-1]["above_axis_free_mL"]) >= WANTED_ML), reaches_window=bool(counted >= WANTED_ML),
                gap_closed_last_two_frames=closed, gap_closed=all(closed), deepest_in_a_wall_spacings=deepest, leak=deepest > 0.5, frames=frames,
                elapsed_s=num(s["performance"]["elapsed_s"]), peak_memory_mib=num(s["performance"]["peak_device_memory_mib"]))


def rest(p):
    r = load(p)
    if r is None:
        return None
    s, case = r["scene"], r["case"]
    c = s["circulation"]
    weight = c["initial_particles"] * c["particle_volume_m3"] * case["density_kg_m3"] * G
    h = [(q[0], q[1], q[2][1] + q[3][1]) for q in s["history"]]
    late = np.array([q for q in h if q[0] >= 0.5 * s["end_time_s"]])
    frames = [oil(f, case, c["particle_volume_m3"] * 1e6) for f in sorted(p.with_suffix("").glob("frame_*.csv"))]
    deepest = max(v["deepest_spacings"] for f in frames for v in f["in_walls"].values())
    return dict(stopped=c["stopped"], oil_weight_n=num(weight), force_on_walls_over_weight=num(-late[:, 2].mean() / weight, 5), fastest_second_half_m_s=num(late[:, 1].max()),
                deepest_in_a_wall_spacings=deepest, counted_particles=c["ledger"]["drained"], elapsed_s=num(s["performance"]["elapsed_s"]))


def exact_start_up(r1, r2, t_out):
    """Laminar start-up between cylinders, inner one set to OMEGA at t = 0: angular impulse per length [N s] given to the liquid (M1-051/analyse.py)."""
    n = 1500
    q = np.linspace(0, 1, n + 1)
    r = r1 + (r2 - r1) * (np.exp(6 * q) - 1) / (math.exp(6) - 1)
    f = 0.5 * (r[1:] + r[:-1])
    u = np.zeros(n + 1)
    u[0] = OMEGA * r1
    t, dt, lost = 0.0, 1e-9, 0.0
    k = NU * f**3 / np.diff(r)
    vol = (f[1:] ** 4 - f[:-1] ** 4) / 4 / r[1:-1]
    while t < t_out * (1 - 1e-12):
        d = min(dt, t_out - t)
        ab = np.zeros((3, n - 1))
        ab[1] = vol / d + (k[1:] + k[:-1]) / r[1:-1]
        ab[0, 1:] = -k[1:-1] / r[2:-1]
        ab[2, :-1] = -k[1:-1] / r[1:-2]
        b = vol * u[1:-1] / d
        b[0] += k[0] * OMEGA
        u[1:-1] = solve_banded((1, 1), ab, b)
        lost += d * 2 * math.pi * RHO * k[-1] * u[-2] / r[-2]
        t += d
        dt = min(dt * 1.02, 2e-5)
    return 2 * math.pi * RHO * (vol * u[1:-1]).sum() + lost


def ring(p):
    r = load(p)
    if r is None:
        log = p.with_suffix(".log")
        return dict(stopped=log.read_text().splitlines()[-1] if log.exists() else "not run", D=None)
    c, k = r["case"], r["couette"]
    h = np.array([[q[0], -q[2]] for q in k["history"]])
    t = np.concatenate([[0], h[:, 0]])
    j = np.concatenate([[0], np.cumsum(h[:, 1] * np.diff(t))])
    d = [np.interp(x, t, j) / exact_start_up(c["r_inner_m"], c["r_outer_m"], x) for x in (CONTACT_S, 2 * CONTACT_S)]
    return dict(spacing_mm=c["spacing_m"] * 1e3, stopped=None, D=num(d[0]), D_28ms=num(d[1]), right=bool(BAND[0] <= d[0] <= BAND[1]), fastest_m_s=num(max(q[1] for q in k["history"])),
                oil_inside_gap=k["final_fluid_inside_gap"] == k["fluid_particles"], wall_time_s=num(k["wall_time_s"]))


def couette(p):
    k = load(p)
    if k is None:
        return dict(stopped=True)
    k = k["couette"]
    return dict(torque_error=num(k["torque"]["inner_relative_error"]), profile_error=num(k["acceptance"]["profile_max_abs_error_over_omega_r1"]), within_3_percent=k["acceptance"]["pass"], wall_time_s=num(k["wall_time_s"]))


VOLATILE = ("elapsed", "wall_time", "per_s", "unix_time", "revision", "path", "memory", "performance", "device")


def differences(a, b, at=""):
    """Fields that differ, leaving out times, paths, revisions and memory."""
    if isinstance(a, dict) and isinstance(b, dict):
        return [d for k in sorted(a.keys() | b.keys()) if not any(v in k for v in VOLATILE) for d in (differences(a[k], b[k], f"{at}.{k}") if k in a and k in b else [f"{at}.{k} (only in one)"])]
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in differences(x, y, f"{at}[{i}]")]
    return [] if a == b else [at]


def repeats(name):
    a, b = load(raw / f"{name}.json"), load(old / f"{name}.json")
    d = differences(a, b)
    f = sorted((raw / name).glob("frame_*.csv"))
    return dict(m1_051_revision=b["code_revision"], revision=a["code_revision"], fields_that_differ=d, frames_identical=[x.read_bytes() == (old / name / x.name).read_bytes() for x in f])


out = dict(note="LLM-built. Rules: RULES.md. No flow is compared with the measurement.", option_off_repeats_m1_051={n: repeats(n) for n in ("splash/opt_4mm", "ring/opt_4mm")})
out["splash"] = {f"m1_051_opt_{s}": splash(old / f"splash/opt_{s}.json") for s in ("4mm", "2mm")} | {f"new_{s}": v for s in ("4mm", "2mm") if (v := splash(raw / f"splash/new_{s}.json"))}
out["ring"] = {f"{n}_{s}": ring(d / f"ring/{f}_{s}.json") for n, d, f in (("m1_051_opt", old, "opt"), ("new", raw, "new")) for s in ("4mm", "2mm", "1.5mm")}
out["rest"] = {n: rest(raw / f"splash/rest_{n}_4mm.json") for n in ("opt", "new")}
out["couette"] = {n: couette(raw / f"couette/{n}.json") for n in ("opt", "new")}
sp, rg, rs, cq = (out[k] for k in ("splash", "ring", "rest", "couette"))
fine = sp.get("new_2mm")
a, b = rs["new"], rs["opt"]
out["verdict"] = dict(
    gap_closes={s: sp[f"new_{s}"]["gap_closed"] for s in ("4mm", "2mm") if f"new_{s}" in sp}, drag_right={s: rg[f"new_{s}"].get("right", False) for s in ("4mm", "2mm", "1.5mm")},
    oil_thrown={s: sp[f"new_{s}"]["thrown"] for s in ("4mm", "2mm") if f"new_{s}" in sp}, oil_reaches_window={s: sp[f"new_{s}"]["reaches_window"] for s in ("4mm", "2mm") if f"new_{s}" in sp},
    leak={s: sp[f"new_{s}"]["leak"] for s in ("4mm", "2mm") if f"new_{s}" in sp}, run_2mm_allowed=bool(not sp["new_4mm"]["stopped"] and sp["new_4mm"]["gap_closed"]),
    rest_ok=bool(a and b and not a["stopped"] and abs(a["force_on_walls_over_weight"] - 1) <= 0.02 and a["deepest_in_a_wall_spacings"] <= 0.5 and a["fastest_second_half_m_s"] <= max(1.25 * b["fastest_second_half_m_s"], REST_SPEED)),
    couette_ok=bool("torque_error" in cq["new"] and (cq["new"]["within_3_percent"] or all(abs(cq["new"][k]) <= abs(cq["opt"][k]) + 0.01 for k in ("torque_error", "profile_error")))))
# Added after the runs, without a role in the verdict: how complete the contact is, and how fast oil passes the window once the first burst is over.
rad, deep, width = 0.0805, 0.0604, 0.025
wetted = 2 * math.acos(deep / rad) * rad * width + 2 * (rad**2 * math.acos(deep / rad) - deep * math.sqrt(rad**2 - deep**2))      # dipped part of rim and faces [m2]
later = out["added_after_the_runs"] = dict(disk_torque_laminar_estimate_nm=0.28, estimate_from="validation/runs/M1-051/summary.json", pressure_nm2=dict(
    at_the_lowest_point_at_rest=num(RHO * G * (rad - deep), 3), to_turn_a_layer_of_sqrt_nu_t_with_the_rim=num(RHO * OMEGA**2 * rad * math.sqrt(NU * CONTACT_S), 3)))
for s in ("4mm", "2mm"):
    if f"new_{s}" in sp:
        dp = float(s[0]) / 1e3
        series = np.array([q[:2] for q in load(raw / f"splash/new_{s}.json")["scene"]["circulation"]["series"]])
        w = series[series[:, 0] >= 0.15]
        later[s] = dict(first_layer_filled_per_frame=[num(f["oil_within_1_spacing_mL"] / (wetted * dp * 1e6), 2) for f in sp[f"new_{s}"]["frames"]], window_mL_per_s_from_0_15_s=num((w[-1, 1] - w[0, 1]) * dp**3 * 1e6 / (w[-1, 0] - w[0, 0]), 2) if len(w) > 1 else None)
v = out["verdict"]
v["start_m1035"] = bool(fine and v["oil_reaches_window"]["2mm"] and v["drag_right"]["2mm"] and v["drag_right"]["1.5mm"] and not any(v["leak"].values()))
out["device_time_h"] = num(sum((load(p).get("scene") or load(p).get("couette"))[k] if k else (load(p)["scene"]["performance"]["elapsed_s"]) for p in sorted(raw.glob("*/*.json")) for k in ([None] if "scene" in load(p) else ["wall_time_s"])) / 3600, 3)
(here / "summary.json").write_text(json.dumps(out, indent=1) + "\n")

# ---- pictures
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Rectangle

BLUE, ORANGE, INK = "#257de0", "#f47230", "#52514e"
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#c3c2b7", "text.color": INK, "axes.labelcolor": INK,
                     "xtick.color": INK, "ytick.color": INK, "figure.facecolor": "#fcfcfb", "axes.facecolor": "#fcfcfb"})
panels = [(k, d / f"splash/{f}", t) for k, d, f, t in (("m1_051_opt_4mm", old, "opt_4mm", "before, 4 mm"), ("new_4mm", raw, "new_4mm", "new rule, 4 mm"),
                                                       ("m1_051_opt_2mm", old, "opt_2mm", "before, 2 mm"), ("new_2mm", raw, "new_2mm", "new rule, 2 mm")) if k in sp]
fig, ax = plt.subplots(2, len(panels), figsize=(4.2 * len(panels), 6.6), squeeze=False, constrained_layout=True, height_ratios=[1.35, 1])
for j, (k, path, title) in enumerate(panels):
    case = load(path.with_suffix(".json"))["case"]
    disk, tank, win, dp = case["bodies"][0]["shape"]["cylinder"], case["bodies"][1]["shape"]["box"], case["circulation"]["window"], case["spacing_m"] * 1e3
    c, rad = [v * 1e3 for v in disk["centre_m"]], disk["radius_m"] * 1e3
    t, x, u = frame(sorted(path.glob("frame_[4s]*.csv"))[-1])
    x = x * 1e3
    x[:, :2] -= c[:2]
    under = np.abs(x[:, 2] - c[2]) < 12.5                                    # oil under the disk's rim, not beside its faces
    s = sp[k]
    for row in (0, 1):
        a = ax[row][j]
        a.set(xlim=(-c[0], 152) if row == 0 else (-32, 32), ylim=(-c[1], 266 - c[1]) if row == 0 else (-100, -65), aspect="equal")
        a.add_patch(Circle((0, 0), rad, fc="#d9d8d1", ec=INK, lw=1.2, zorder=0))
        if row == 0:
            m = a.scatter(x[under, 0], x[under, 1], c=u[under], s=3.2 * (dp / 4) ** 1.5, cmap="Blues", vmin=-2, vmax=8.43, linewidths=0)
            a.add_patch(Rectangle(((tank["centre_m"][0] - tank["size_m"][0] / 2) * 1e3 - c[0], -c[1]), tank["size_m"][0] * 1e3, 266, fc="#e8e7e1", ec=INK, lw=1, zorder=0))
            wy = (win["centre_m"][1] * 1e3 - c[1], win["half_extents_m"][0] * 1e3)
            a.plot([win["centre_m"][0] * 1e3 - c[0]] * 2, [wy[0] - wy[1], wy[0] + wy[1]], color=ORANGE, lw=4, solid_capstyle="butt")
            a.annotate("window", (win["centre_m"][0] * 1e3 - c[0], wy[0]), (-6, 0), textcoords="offset points", ha="right", va="center")
            a.set_title(f"{title}\n" + (f"stopped at {s['end_time_s']:.3f} s" if s["stopped"] else f"t = {t:.2f} s") + f", {s['counted_at_window_mL']:.2f} mL through the window", fontsize=10.5)
        else:
            for q, v in zip(x[under], u[under]):
                if abs(q[0]) < 36 and -104 < q[1] < -60:
                    a.add_patch(Circle(q[:2], dp / 2, fc=plt.cm.Blues((v + 2) / 10.43), ec="white", lw=0.2, alpha=0.8))
            f = s["frames"][-1]
            a.set_title(f"within 1 spacing of the disk: {f['oil_within_1_spacing_mL']:.1f} mL", fontsize=10)
            a.set_xlabel("from the axis [mm]")
for a in ax[:, 0]:
    a.set_ylabel("above the axis [mm]")
fig.colorbar(m, ax=ax[0], label="oil speed [m/s]", shrink=0.8, boundaries=np.linspace(0, 8.43, 100), ticks=[0, 2, 4, 6, 8])
fig.savefig(here / "splash.png", dpi=100)

push = json.loads((here / "wall_push.json").read_text())
fig, a = plt.subplots(figsize=(6.6, 4.2), constrained_layout=True)
for name, label, key, col, mk in (("m1_051_opt", "before (M1-051)", "today", ORANGE, "s"), ("new", "new rule", "new", BLUE, "o")):
    q = sorted((v["spacing_mm"], v["D"]) for k, v in rg.items() if k.startswith(name + "_") and v["D"])
    a.plot(*zip(*q), color=col, lw=2, marker=mk, ms=8, label=label)
    for d, v in q:
        a.annotate(f"{v:.2f}", (d, v), (0, 9), textcoords="offset points", ha="center", fontsize=9)
    z = sorted((float(k[:-2]), v[key]) for k, v in push["layer_model"].items())
    a.plot(*zip(*z), color=col, lw=1.2, ls="--", label="dashed: predicted from the pair formulas" if name == "new" else None)
a.axhspan(*BAND, color="#d9d8d1", lw=0, zorder=0)
a.annotate("right: 0.75 to 1.25", (4.25, 1.0), ha="right", va="center", fontsize=9)
a.set(yscale="log", xlim=(0.8, 4.4), ylim=(0.3, 8), xlabel="spacing [mm]", ylabel="drag / exact drag", title="Closed ring, first 14 ms")
a.set_yticks([0.5, 1, 2, 5], ["0.5", "1", "2", "5"])
a.minorticks_off()
a.legend(frameon=False, loc="upper left")
fig.savefig(here / "drag.png", dpi=110)
