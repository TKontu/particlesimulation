#!/usr/bin/env python3
"""Smoke runs, regression comparison and cost estimate of M1-050: analyse.py RAW_DIR -> summary.json, flow.png. LLM-built.

RAW_DIR/head: default_4mm, opt_in_4mm, window_low_4mm (record, log, frames), init_{3,2,1.5}.json. RAW_DIR/base, RAW_DIR/after: two_gears and q55 with the
binary before and after. No comparison with the measured flow (RULES.md)."""
import csv, hashlib, json, pathlib, sys

raw, here = pathlib.Path(sys.argv[1]), pathlib.Path(__file__).parent
LABEL = {"default_4mm": "default scheme", "opt_in_4mm": "opt-in scheme", "window_low_4mm": "window below the level"}


def load(p):
    return json.loads(p.read_text()) if p.exists() else None


def liquid(path):
    rows = [l for l in path.read_text().splitlines() if not l.startswith("#")]
    t = float(path.read_text().split("\n", 1)[0].split("=")[1])
    return t, [{k: float(v) for k, v in r.items()} for r in csv.DictReader(rows)]


def smoke(name):
    r = load(raw / "head" / f"{name}.json")
    s, c = r["scene"], r["scene"]["circulation"]
    l, vp, rows, lev = c["ledger"], c["particle_volume_m3"] * 1e6, c["series"], c["levels"]   # mL
    last = rows[-1]
    d = r["case"]["bodies"][0]["shape"]["cylinder"]
    _, p = liquid(sorted((raw / "head" / name).glob("frame_[4s]*.csv"))[-1])
    box = r["case"]["bodies"][1]["shape"]["box"]
    inside = sum(all(abs(q[a] - box["centre_m"][k]) < box["size_m"][k] / 2 for k, a in enumerate("xyz")) for q in p)
    return dict(
        revision=r["code_revision"], device=r["device"]["name"], steps_planned=s["steps"], steps_done=s["steps_done"], end_time_s=s["end_time_s"], stopped=c["stopped"],
        checks_pass=s["acceptance"]["pass"], max_speed_m_s=s["max_speed_m_s"], speed_limit_m_s=s["guard_speed_m_s"],
        rest_check=s["initial_state"]["rest_check"], liquid_particles=c["initial_particles"], particles=c["particles_total"],
        ledger=l, ledger_closes_every_step=c["ledger_closes_every_step"], ids_unique=c["ids_unique"],
        counted_mL=l["drained"] * vp, returned_mL=l["emitted"] * vp, first_count_before_s=next((q[0] for q in rows if q[1] > 0), None),
        never_more_returned_than_counted=all(q[2] <= q[1] for q in rows),
        level_start_mm=[x * 1e3 for x in lev[0][1]], level_end_mm=[x * 1e3 for x in lev[-1][1]], gauges=["near_wall", "behind_tank"],
        liquid_out_of_bath_at_end_mL=(last[1] - last[2]) * vp, liquid_inside_bodies_end=s["fluid_inside_bodies_end"], liquid_inside_tank_end=inside,
        highest_liquid_above_axis_mm=(max(q["y"] for q in p) - d["centre_m"][1]) * 1e3,
        elapsed_s=s["performance"]["elapsed_s"], particle_steps_per_s=c["particle_steps_per_s"], peak_memory_mib=s["performance"]["peak_device_memory_mib"],
        pool_bytes_per_liquid_slot=c["memory"]["pool_bytes_per_liquid_slot"], dt_s=s["dt_s"], precision=r["case"]["wcsph"]["precision"])


def strip(r, block):
    top = ("code_revision", "unix_time_s", "elapsed_wall_time_s", "device")
    sub = ("wall_time_s", "performance", "device_memory")
    return {k: ({a: b for a, b in w.items() if a not in sub} if k == block else w) for k, w in r.items() if k not in top}


def regression(name, block):
    a, b = (load(raw / v / f"{name}.json") for v in ("base", "after"))
    f = [{q.name: hashlib.sha256(q.read_bytes()).hexdigest() for q in sorted((raw / v / name).glob("*.csv"))} for v in ("base", "after")]
    return dict(revision=[a["code_revision"], b["code_revision"]], steps=[a[block]["steps"], b[block]["steps"]], record_identical=strip(a, block) == strip(b, block),
                frames=len(f[0]), frames_identical=f[0] == f[1], excluded="revision, clock, device, speed, memory")


runs = {k: smoke(k) for k in LABEL if (raw / "head" / f"{k}.json").exists()}
small = {}
for k in ("small_default", "small_opt_in"):
    c = load(raw / "head" / f"{k}.json")["scene"]["circulation"]
    small[k] = dict(end_time_s=c["series"][-1][0], counted_mL=c["ledger"]["drained"] * c["particle_volume_m3"] * 1e6, stopped=c["stopped"])
cost = {}
for dp in ("3", "2", "1.5"):
    r = load(raw / "head" / f"init_{dp}.json")["scene"]
    nf, nw = r["fluid_particles"], r["wall_particles"]
    for k, s in ((k, s) for k, s in runs.items() if k != "window_low_4mm"):
        steps = 3.0 / (s["dt_s"] * float(dp) / 4)
        cost[f"{dp} mm, {LABEL[k]}"] = dict(liquid=nf, wall=nw, steps=round(steps), hours_for_3_s=round((nf + nw) * steps / s["particle_steps_per_s"] / 3600, 1),
                                           memory_gb_at_755_B=round((nf + nw) * 755 / 1e9, 2), rest_check_ok=r["rest_check"]["ok"])
out = dict(note="LLM-built. Smoke runs at 4 mm: no comparison with the measured flow (RULES.md).", smoke_runs=runs, small_window=small,
           regression={"two_gears": regression("two_gears", "scene"), "q55": regression("q55", "tank_drain")},
           cost_estimate=dict(basis="particles from --init-only; time step of the 4 mm runs scaled with the spacing; measured particle-steps/s on a shared A2000, so not a clean speed; "
                                    "755 B per particle from validation/runs/M1-014/step3 (pooled neighbour lists)", cases=cost))
(here / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps(out, indent=1))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Rectangle

mm = lambda v: v * 1e3
fig, ax = plt.subplots(2, len(runs), figsize=(5.4 * len(runs), 6.6), height_ratios=[2, 1], squeeze=False, layout="constrained")
for j, (k, s) in enumerate(runs.items()):
    case = load(raw / "head" / f"{k}.json")["case"]
    disk, tank = case["bodies"][0]["shape"]["cylinder"], case["bodies"][1]["shape"]["box"]
    win, ret = case["circulation"]["window"], case["circulation"]["return"]
    t, p = liquid(sorted((raw / "head" / k).glob("frame_[4s]*.csv"))[-1])
    a = ax[0][j]
    p.sort(key=lambda q: q["speed"])
    m = a.scatter([mm(q["x"]) for q in p], [mm(q["y"]) for q in p], c=[q["speed"] for q in p], s=3, cmap="viridis", vmin=0, vmax=8, linewidths=0)
    a.add_patch(Circle([mm(v) for v in disk["centre_m"][:2]], mm(disk["radius_m"]), fill=False, ec="0.2", lw=1.5))
    lo = [mm(tank["centre_m"][d] - tank["size_m"][d] / 2) for d in (0, 1)]
    a.add_patch(Rectangle(lo, mm(tank["size_m"][0]), mm(tank["size_m"][1]), fill=False, ec="0.2", lw=1.5))
    y = [mm(win["centre_m"][1] + q * win["half_extents_m"][0]) for q in (-1, 1)]
    a.plot([mm(win["centre_m"][0])] * 2, y, color="#d1495b", lw=4, solid_capstyle="butt")
    a.annotate("window", (mm(win["centre_m"][0]), sum(y) / 2), (8, 0) if y[0] > 100 else (-18, 62), textcoords="offset points", color="#d1495b", va="center")
    a.plot([mm(ret["centre_m"][0] + q * ret["half_extents_m"][0]) for q in (-1, 1)], [mm(ret["centre_m"][1])] * 2, color="#d1495b", lw=3)
    a.annotate("return", (mm(ret["centre_m"][0]), mm(ret["centre_m"][1])), (0, 6), textcoords="offset points", color="#d1495b", ha="center")
    a.axhline(mm(case["fill_height_m"]), color="0.5", lw=0.8, ls="--")
    a.set(xlim=(0, mm(case["housing"]["size_m"][0])), ylim=(0, mm(case["housing"]["size_m"][1])), aspect="equal", xlabel="x [mm]", ylabel="height [mm]",
          title=f"{LABEL[k]}, t = {t:.2f} s" + (" (stopped)" if s["stopped"] else ""))
    fig.colorbar(m, ax=a, label="speed [m/s]", shrink=0.7)
    r = load(raw / "head" / f"{k}.json")["scene"]["circulation"]
    vp, b = r["particle_volume_m3"] * 1e6, ax[1][j]
    b.plot([q[0] for q in r["series"]], [q[1] * vp for q in r["series"]], color="#d1495b", label="counted at the window")
    b.plot([q[0] for q in r["series"]], [q[2] * vp for q in r["series"]], color="#30638e", label="returned")
    b.set(xlabel="time [s]", ylabel="volume [mL]", xlim=(0, 0.5), ylim=(0, 80))
    b.legend(frameon=False)
fig.savefig(here / "flow.png", dpi=110)
