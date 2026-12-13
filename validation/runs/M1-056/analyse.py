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
v = out["verdict"]
v["start_m1035"] = bool(fine and v["oil_reaches_window"]["2mm"] and v["drag_right"]["2mm"] and v["drag_right"]["1.5mm"] and not any(v["leak"].values()))
out["device_time_h"] = num(sum((load(p).get("scene") or load(p).get("couette"))[k] if k else (load(p)["scene"]["performance"]["elapsed_s"]) for p in sorted(raw.glob("*/*.json")) for k in ([None] if "scene" in load(p) else ["wall_time_s"])) / 3600, 3)
(here / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
