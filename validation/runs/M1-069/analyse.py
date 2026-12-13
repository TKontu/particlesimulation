#!/usr/bin/env python3
"""Analysis of M1-069 by RULES.md -> summary.json, effect.png. LLM-built.
usage: analyse.py RAW RAW_OF_M1_065 RAW_JET_OF_M1_055   (RAW: run.sh output; the runs without the option are the stored ones)"""
import json, math, pathlib, sys
import numpy as np

raw, s65, j55 = map(pathlib.Path, sys.argv[1:4])
here = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "M1-055"))
argv, sys.argv = sys.argv, sys.argv[:1]
import reading as W                                                                  # the M1-047 reading of the jet, as in M1-055
sys.argv = argv
num = lambda x, n=4: None if x is None or not np.isfinite(x) else float(f"{x:.{n}g}")
load = lambda p: json.loads(p.read_text())
LIMIT, RATIO, GAP, LAYER, FULL = 0.5, 0.95, 0.0265, 0.065, 0.1
BODIES = ("housing", "disk", "tank")


def state(f):
    b = f.read_bytes()
    n, t = np.frombuffer(b, "<f8", 2)
    return float(t), np.frombuffer(b, "<f4", offset=16).reshape(int(n), 7).astype(float)


def splash(d):
    rec = load(d / "record.json")
    sc = rec["case"]
    dp, cyl, box, size = sc["spacing_m"], sc["bodies"][0]["shape"]["cylinder"], sc["bodies"][1]["shape"]["box"], np.array(sc["housing"]["size_m"])
    C, R, B = np.array(cyl["centre_m"]), cyl["radius_m"], cyl["length_m"]               # the centre comes from the case
    dip = C[1] - sc["fill_height_m"]
    rim, sides = 2 * math.acos(dip / R) * R * B, 2 * (R * R * math.acos(dip / R) - dip * math.sqrt(R * R - dip * dip))
    lo, hi = np.array(box["centre_m"]) - np.array(box["size_m"]) / 2, np.array(box["centre_m"]) + np.array(box["size_m"]) / 2
    space = np.floor(size / dp * (1 + 1e-9)) * dp
    rows, fills = [], []
    for f in sorted(d.glob("state_*.bin")):
        t, a = state(f)
        x = a[:, :3]
        r, z = np.hypot(x[:, 0] - C[0], x[:, 1] - C[1]), np.abs(x[:, 2] - C[2])
        out = np.maximum(-x, x - space)
        depth = dict(housing=np.where((out > 0).any(1), np.linalg.norm(np.maximum(out, 0), axis=1), out.max(1)), disk=np.minimum(R - r, B / 2 - z), tank=np.minimum(x - lo, hi - x).min(1))
        rows.append([t] + [max(v.max(), 0) / dp for v in depth.values()] + [int((v > 0).sum()) for v in depth.values()])
        s, o = np.hypot(np.maximum(r - R, 0), np.maximum(z - B / 2, 0)), (r > R) | (z > B / 2)
        first = o & (s < dp)
        fills.append([t, first.sum() * dp**2 / (rim + sides), (first & (r > R) & (z <= B / 2)).sum() * dp**2 / rim, (first & (r <= R)).sum() * dp**2 / sides])
    rows, fills = np.array(rows), np.array(fills)
    end = rec["end_time_s"]
    at = [int(np.argmin(np.abs(fills[:, 0] - t))) for t in (0.1125, 0.15)]                # a stopped run: its last state for the second
    disk = np.array([[q[0], -q[2]] for q in rec["disk"]])
    w = disk[:, 0] >= FULL
    out = dict(end_time_s=num(end), stopped=rec["stopped"], ledger_closes_every_step=rec["ledger_closes_every_step"], states=len(rows), steps=rec["steps_done"],
               deepest_spacings={b: num(rows[:, 1 + k].max(), 3) for k, b in enumerate(BODIES)}, most_particles_inside={b: int(rows[:, 4 + k].max()) for k, b in enumerate(BODIES)},
               mean_particles_inside_from_0_1_s={b: num(rows[rows[:, 0] >= FULL - 1e-6, 4 + k].mean(), 3) for k, b in enumerate(BODIES)},
               deepest_at_s={b: num(rows[rows[:, 1 + k].argmax(), 0]) for k, b in enumerate(BODIES)}, states_above_the_limit=int((rows[:, 1:4].max(1) > LIMIT).sum()),
               filled=dict(zip(("all", "rim", "sides"), (num(v, 3) for v in fills[at, 1:].mean(0)))), torque_pairs_nm=num(disk[w, 1].mean()), at_window_mL=num(rec["ledger"]["drained"] * dp**3 * 1e6),
               fastest_oil_m_s=num(max(q[1] for q in rec["umax"])), elapsed_s=num(rec["elapsed_s"]))
    series = None
    if rec.get("no_penetration"):
        t = np.array([q[0] for q in rec["no_penetration"]])
        s = np.array([q[1] for q in rec["no_penetration"]]).reshape(len(t), 3, 8)
        k = int(np.searchsorted(t, FULL))
        about = -(s[:, 1, 6] - (C[0] * s[:, 1, 2] - C[1] * s[:, 1, 1]))                    # brake torque, as the sign of torque_pairs
        out["torque_correction_nm"] = num((about[-1] - about[k]) / (t[-1] - t[k]))
        drive = lambda a, b: np.trapezoid(np.interp(np.linspace(a, b, 2000), *disk.T) * np.minimum(np.linspace(a, b, 2000) / 0.1, 1) * sc["bodies"][0]["omega_rad_s"], np.linspace(a, b, 2000))
        out["correction"] = {b: dict(faces=int(s[-1, i, 0]), impulse_n_s=[num(v, 3) for v in s[-1, i, 1:4]], moment_about_origin_nm_s=[num(v, 3) for v in s[-1, i, 4:7]], energy_j=num(s[-1, i, 7], 3)) for i, b in enumerate(BODIES)}
        out["correction"]["work_of_the_disk_on_the_oil_j"] = num(drive(0, end), 3)
        out["correction"]["faces_per_step"] = num(s[-1, :, 0].sum() / rec["steps_done"], 3)
        series = (t, s)
    out["torque_nm"] = num(out["torque_pairs_nm"] + out.get("torque_correction_nm", 0.0))
    return out, rows, fills, disk, series


def jet(d):
    r, c = load(d / "r.json") if (d / "r.json").exists() else {}, np.loadtxt(d / "count.csv", delimiter=",", skiprows=1)
    dp = 0.005
    q = [num(c[(c[:, 0] >= a) & (c[:, 0] < a + 0.16), 1].mean(), 3) for a in (0.32, 0.48, 0.64, 0.80)]
    w = W.read(d)
    out = dict(end_time_s=num(c[-1, 0]), finished=bool(r), steps=len(c), deepest_spacings=num(max(c[:, 3].max(), 0) / dp, 3), most_at_once=int(c[:, 1].max()), mean_by_quarter_from_320_ms=q, at_the_end=int(c[-1, 1]),
               count_word="kept" if c[:, 1].max() <= 4 else "not kept" if c[:, 1].max() >= 48 else "cannot be told", correction=r.get("no_penetration"), wall_time_s=r.get("wall_time_s"))
    if "pressure_layer" in w:
        word = lambda v, lim: "kept" if abs(v["mean"]) + v["half_range"] <= lim else "not kept" if abs(v["mean"]) - v["half_range"] > lim else "cannot be told"
        out |= {k: dict(mean=num(w[k]["mean"]), half_range=num(w[k]["half_range"])) for k in ("wall_gap", "pressure_layer", "wall_force_over_momentum_flux")}
        out["words"] = {"wall gap": word(w["wall_gap"], GAP), "pressure layer": word(w["pressure_layer"], LAYER)}
    return out, c


off, r0, f0, d0, _ = splash(s65 / "both_off_4mm")
on, r1, f1, d1, sums = splash(raw / "splash_on")
jo, c0 = jet(j55)
jn, c1 = jet(raw / "jet_on") if (raw / "jet_on/count.csv").exists() else (None, None)
still = {}
for k in ("off", "on"):
    w = load(raw / f"still_{k}/r.json")["wcsph"]
    still[k] = dict(acceptance=w["acceptance"], pressure_errors=[num(p["relative_error"], 3) for p in w["pressure_samples"]], highest_fluid_z_m=num(w["highest_fluid_z_m"]), correction=w.get("no_penetration"), wall_time_s=num(w["wall_time_s"]))
cost = {k: [num(1e3 * r["elapsed_s"] / r["steps_done"], 3) for r in (load(p / "record.json") for p in sorted(raw.glob(f"splash_{k}@*")) if (p / "record.json").exists())] for k in ("off", "on")}
ratio = dict(torque=num(on["torque_nm"] / off["torque_nm"], 3), torque_without_the_correction=num(on["torque_pairs_nm"] / off["torque_nm"], 3), **{f"filled_{k}": num(on["filled"][k] / off["filled"][k], 3) for k in ("all", "rim", "sides")})
inside = max(on["deepest_spacings"].values())


# ---- Added after the splash run, which stopped early; no role in the answers: both runs up to the last state before the stop, and the fastest oil.
def fastest(d, rec_case, t0=0.1, t1=1.0):
    C, R, dp = np.array(rec_case["bodies"][0]["shape"]["cylinder"]["centre_m"]), rec_case["bodies"][0]["shape"]["cylinder"]["radius_m"], rec_case["spacing_m"]
    rows = []
    for f in sorted(d.glob("state_*.bin")):
        t, a = state(f)
        if t0 - 1e-6 <= t <= t1:
            u = np.linalg.norm(a[:, 3:6], axis=1)
            k = int(u.argmax())
            x = a[k, :3] - C
            rows.append(dict(t_s=num(t), speed_m_s=num(u[k], 3), particles_above_the_rim_speed=int((u > 104.71975511965977 * R).sum()), off_the_rim_spacings=num((math.hypot(x[0], x[1]) - R) / dp, 2), degrees_past_the_lowest_point=num(math.degrees(math.atan2(x[0], -x[1])), 3),
                             pressure_pa=num(a[k, 6], 3), neighbours_within_2h=int((np.linalg.norm(a[:, :3] - a[k, :3], axis=1) < 3 * dp).sum()) - 1))
    return rows


end = min(on["end_time_s"], 0.1300001)
same = dict(note="Added after the splash run; no role in the answers.", from_s=FULL, to_s=num(end))
for key, rows, fills, disk in (("without", r0, f0, d0), ("with_correction", r1, f1, d1)):
    a, b, c = rows[:, 0] <= end, (fills[:, 0] >= FULL - 1e-6) & (fills[:, 0] <= end), (disk[:, 0] >= FULL) & (disk[:, 0] <= end)
    same[key] = dict(deepest_spacings=num(rows[a, 1:4].max(), 3), most_inside=int(rows[a, 4:].sum(1).max()), mean_inside=num(rows[a & (rows[:, 0] >= FULL - 1e-6), 4:].sum(1).mean(), 3), torque_pairs_nm=num(disk[c, 1].mean()), states=int(b.sum()),
                     filled=dict(zip(("all", "rim", "sides"), (num(v, 3) for v in fills[b, 1:].mean(0)))))
same["torque_over_without"] = num((same["with_correction"]["torque_pairs_nm"] + on["torque_correction_nm"]) / same["without"]["torque_pairs_nm"], 3)
same["filled_over_without"] = {k: num(same["with_correction"]["filled"][k] / same["without"]["filled"][k], 3) for k in ("all", "rim", "sides")}
same["fastest_oil"] = dict(without=fastest(s65 / "both_off_4mm", load(s65 / "both_off_4mm/record.json")["case"]), with_correction=fastest(raw / "splash_on", load(raw / "splash_on/record.json")["case"]))
answers = {
    "keeps_oil_out": bool(inside <= LIMIT and not on["stopped"] and jn and jn["finished"] and jn["deepest_spacings"] <= LIMIT and still["on"]["acceptance"]["final_count_inside_tank"] == still["on"]["acceptance"]["initial_count"]),
    "disk_not_harmed": bool(not on["stopped"] and ratio["torque"] >= RATIO and ratio["filled_all"] >= RATIO),
    "still_water_still": still["on"]["acceptance"]["pass"],
    "jet_not_harmed": bool(jn and jn.get("words") and set(jn["words"].values()) == {"kept"}),
}
out = dict(note="LLM-built. Rules: RULES.md. One run per setting. Figures of the stored runs are recomputed here with the disk centre of the case.", answers=answers, yes=all(answers.values()), splash_4mm=dict(without=off, with_correction=on, ratio=ratio),
           jet_5mm=dict(without=jo, with_correction=jn), still_water=still, cost_ms_per_step=cost, added_after_the_runs=same)
if all(cost.values()): out["cost_on_over_off"] = num(np.median(cost["on"]) / np.median(cost["off"]), 3)
(here / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps(out, indent=1))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
INK, GREY, BLUE = "#52514e", "#8b8a84", "#257de0"
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#c3c2b7", "text.color": INK, "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK, "figure.facecolor": "#fcfcfb", "axes.facecolor": "#fcfcfb"})
fig, ax = plt.subplots(1, 3, figsize=(13, 4), constrained_layout=True)
for rows, disk, c, col, name, extra in ((r0, d0, c0, GREY, "without", None), (r1, d1, c1, BLUE, "with the correction", sums)):
    ax[0].plot(1e3 * rows[:, 0], rows[:, 1:4].max(1), color=col, lw=2, label=name)
    avg = np.convolve(disk[:, 1], np.ones(8) / 8, "valid")
    ax[1].plot(1e3 * np.convolve(disk[:, 0], np.ones(8) / 8, "valid"), avg, color=col, lw=2, label=name)
    if c is not None: ax[2].plot(1e3 * c[::50, 0], c[::50, 1], color=col, lw=2, label=name, clip_on=False, zorder=3)
ax[0].axhline(LIMIT, color=INK, lw=1, ls=":")
ax[0].text(2, LIMIT + 0.01, "limit 0.5", va="bottom")
ax[0].set(title="Splash, 4 mm: deepest oil in a wall", xlabel="time [ms]", ylabel="depth [spacings]", ylim=(0, None))
ax[1].set(title="Splash, 4 mm: torque on the disk (pair forces)", xlabel="time [ms]", ylabel="torque [N m]", ylim=(0, None))
ax[2].set(title="Jet, 5 mm: particles beyond the plate", xlabel="time [ms]", ylabel="particles", ylim=(0, None))
if on["stopped"]:
    for a, y in ((ax[0], r1[-1, 1:4].max()), (ax[1], np.convolve(d1[:, 1], np.ones(8) / 8, "valid")[-1])):
        a.plot(1e3 * on["end_time_s"], y, "x", color=BLUE, ms=10, mew=3, label="run stopped")
ax[1].legend(frameon=False, loc="lower right")
fig.savefig(here / "effect.png", dpi=100, metadata={"Software": None})
