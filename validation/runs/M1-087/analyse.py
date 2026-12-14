#!/usr/bin/env python3
"""M1-087 summary by RULES.md (LLM-built). usage: analyse.py <runs dir of run_jobs.sh> <raw M1-047 walldens>
Writes records/ (run records, local paths cut), histories/, summary.json, raw_sha256.txt and checks.png. The readings are those of M1-080: ring by the code of M1-056, jet
by M1-052 (count) and M1-055 (wall). Earlier results (wall particles, map without the weight) come from M1-080/summary.json."""
import gzip, hashlib, importlib.util, json, math, sys
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "M1-080"
raw, m47 = Path(sys.argv[1]), Path(sys.argv[2])
src = (HERE.parent / "M1-056/analyse.py").read_text()
R56, keep = {"__file__": str(HERE.parent / "M1-056/analyse.py"), "__name__": "m56"}, sys.argv
sys.argv = ["", ".", "."]
exec(compile(src[:src.index("VOLATILE")], "M1-056/analyse.py", "exec"), R56)               # its functions only, not its main part
sys.argv = keep
sys.path.insert(0, str(HERE.parent / "M1-055"))
import reading as W
spec = importlib.util.spec_from_file_location("m52", HERE.parent / "M1-052/analyse.py")
M = importlib.util.module_from_spec(spec); spec.loader.exec_module(M)
M.HERE = HERE
for d in ("records", "histories"): (HERE / d).mkdir(exist_ok=True)
n4 = lambda v: float(f"{v:.4g}")
load = lambda p: json.loads(Path(p).read_text())
prev = load(OLD / "summary.json")
cases = lambda name: (HERE if name.endswith("guard") else OLD) / "cases" / f"{name}.json"


def guard_words(g, expected_impulse, wall_component):
    """The three measures of RULES.md. expected_impulse [N s], wall_component(impulse vector) -> impulse of the guard on the wall [N s]."""
    if g is None: return None
    impulse = np.sum([t["impulse_n_s"] for t in g["totals"]], axis=0)
    share, ever = 100 * g["share_of_liquid_per_step"], 100 * g["liquid_particles_ever_put_back"] / g["liquid"]
    push = None if expected_impulse is None else 100 * abs(wall_component(impulse)) / expected_impulse
    ok = share <= 0.1 and ever <= 1 and (push is None or push <= 1)
    return {"uses": g["uses"], "uses_per_step": n4(g["uses_per_step"]), "percent_of_liquid_per_step": n4(share), "particles_ever_put_back": g["liquid_particles_ever_put_back"], "percent_ever_put_back": n4(ever),
            "impulse_n_s": [n4(v) for v in impulse], "percent_of_expected_impulse": None if push is None else n4(push), "energy_given_j": n4(sum(t["energy_j"] for t in g["totals"])),
            "mean_way_spacings": n4(sum(t["moved_m"] for t in g["totals"]) / max(g["uses"], 1) / g["spacing"]), "word": "never used" if g["uses"] == 0 else "backstop" if ok else "the guard acts on much oil, it is not a backstop"}


def record(job):
    r = load(raw / job / "r.json")
    if "case_path" in r: r["case_path"] = Path(r["case_path"]).name
    f = HERE / "records" / f"{job}.json"
    f.write_text(json.dumps(r) + "\n")
    return r


# --- still water
still = {"wall particles (M1-080)": prev["still_water"]["walls"], "map without weight (M1-080)": prev["still_water"]["map"]}
looks = {"map without weight (M1-080)": prev["still_water_look"]}
for k in ("map", "guard"):
    w = record(f"run_tank_{k}")["wcsph"]
    a, err = w["acceptance"], [p["relative_error"] for p in w["pressure_samples"]]
    g = w.get("wall_map_guard")
    if g: g |= {"liquid": w["fluid_particles"], "spacing": 0.0025}
    name = "map" if k == "map" else "map and guard"
    still[name] = {"pressure_error_at_three_depths": [n4(e) for e in err], "worst_pressure_error": n4(max(map(abs, err))), "fastest_at_end_mm_s": n4(1e3 * a["residual_velocity_m_s"]),
                   "liquid_behind_a_wall_at_end": a["initial_count"] - a["final_count_inside_tank"],
                   "words": {"pressure within 2 %": a["pressure_within_tolerance"], "fastest at most 9.9 mm/s": a["residual_velocity_ok"], "mass kept, all in the tank": a["mass_conserved"]},
                   "guard": guard_words(g, 0.05 * 0.05 * 0.1 * 1000 * 9.81 * 1.5, lambda j: j[2]),
                   "ms_per_step": n4(1e3 * w["wall_time_s"] / w["steps"]), "device_bytes": w["device_memory"]["peak_used_bytes"], "liquid": w["fluid_particles"], "map_bytes": w["wall_map"]["bytes"]}
    d = raw / f"still_tank_{k}"
    h = np.loadtxt(d / "count.csv", delimiter=",", skiprows=1)
    s = lambda t: np.fromfile(d / f"state_t{t}.bin", "<f4")[2:].reshape(-1, 7).astype(float)
    q, e, L = s("0.02"), s("1.50"), 0.05
    near = lambda a: np.minimum(a[:, :2], L - a[:, :2]).min(1)
    mid = (q[:, 2] > 0.02) & (q[:, 2] < 0.08)
    out = np.maximum(-e[:, :3], e[:, :3] - [L, L, 9]).max(1) > 0
    looks[name] = {"most_behind_a_wall_at_any_saved_time": int(h[:, 1].max()), "first_time_behind_a_wall_s": n4(h[h[:, 1] > 0][0, 0]) if (h[:, 1] > 0).any() else None, "deepest_spacings": n4(h[:, 2].max() / 0.0025),
                   "behind_at_end": {"floor": int((e[:, 2] < 0).sum()), "side walls": int(((e[:, :2] < 0) | (e[:, :2] > L)).any(1).sum())}, "lowest_particle_mm": n4(1e3 * e[:, 2].min()), "outside_height_mm": [n4(v) for v in np.percentile(1e3 * e[out, 2], [0, 50, 100])] if out.any() else None,
                   "mean_upward_speed_at_20_ms_mm_s, first layer at side walls": n4(1e3 * q[mid & (near(q) < 0.0025), 5].mean()), "mean_upward_speed_at_20_ms_mm_s, rest": n4(1e3 * q[mid & (near(q) >= 0.0025), 5].mean())}
    (HERE / f"histories/still_{k}_count.csv").write_text((d / "count.csv").read_text())
# --- ring
ring = {}
for mm in (4, 2):
    for k, name in (("walls", "wall particles (M1-080)"), ("map", "map without weight (M1-080)")): ring[f"{mm} mm, {name}"] = prev["ring"][f"{mm}mm_{k}"]
    for k, name in (("map", "map"), ("guard", "map and guard")):
        job = f"run_ring_{mm}mm_{k}"
        c = record(job)["couette"]
        v, deep, g = R56["ring"](raw / job / "r.json"), c["wall_map"]["deepest_oil_in_a_wall_spacings"], c.get("wall_map_guard")
        if g: g |= {"liquid": c["fluid_particles"], "spacing": mm / 1e3}
        ring[f"{mm} mm, {name}"] = {"drag_D": v["D"], "drag_D_28ms": v["D_28ms"], "drag_right": v["right"], "fastest_m_s": v["fastest_m_s"], "all_oil_inside_gap_at_end": v["oil_inside_gap"], "deepest_oil_in_a_wall_spacings": n4(deep),
                                    "words": {"drag 0.75 to 1.25 (2 mm decides)": v["right"], "no oil deeper than 0.5 spacings": deep <= 0.5}, "guard": guard_words(g, None, None), "ms_per_step": n4(1e3 * c["wall_time_s"] / c["steps"]),
                                    "device_bytes": c["device_memory"]["peak_used_bytes"], "liquid": c["fluid_particles"], "map_bytes": c["wall_map"]["bytes"]}
# --- jet
GAP, LAYER, FORCE = 0.0265, 0.065, 0.05
word = lambda v, u, limit: "kept" if abs(v) + u <= limit else "not kept" if abs(v) - u > limit else "cannot be told"
pick = lambda w: {"wall_gap": w.get("wall_gap"), "pressure_layer": w.get("pressure_layer"), "wall_force": w.get("wall_force_over_momentum_flux")}
jet = {"wall particles (M1-052, M1-055)": prev["jet"]["jet_on_walls"], "map without weight (M1-080)": prev["jet"]["jet_on_map"]}
for k, name in (("map", "map"), ("guard", "map and guard")):
    d = raw / f"watch_jet_on_{k}"
    if not (d / "r.json").exists():
        jet[name] = {"stopped": [l.strip()[:300] for l in open(d / "log") if "rror" in l]} if d.exists() else {"not run": True}
        continue
    b = np.loadtxt(d / "count.csv", delimiter=",", skiprows=1, usecols=(0, 1, 2, 3), ndmin=2)
    w = W.read(d)
    if b[:, 1].max() > 0:
        M.HERE = cases(f"jet_on_{k}").parents[1]
        gz = M.gz
        M.gz = lambda p, out, data=None: (HERE / "histories" / f"jet_{k}_count.csv.gz").write_bytes(gzip.compress(data, mtime=0))
        r = M.jet(d, f"jet_on_{k}", m47 / "p.csv", "walldens")
        M.gz, M.HERE = gz, HERE
    else:                                                                               # nothing behind a wall in any step: the reader of M1-052 has no rows to read
        j = load(d / "r.json")
        r = {"rc": int((d / "rc").read_text())} | {q: j[q] for q in ("fluid", "wall", "steps", "dt_s", "max_speed_m_s", "wall_time_s", "peak_device_bytes", "fluid_beyond_a_wall_most_any_step")}
        r["count"] = {"word": "kept", "most_at_once": 0, "at_end": 0}
    words = {"liquid behind the plate": r["count"]["word"], "wall gap": "cannot be told", "pressure layer": "cannot be told", "wall force": "cannot be told"}
    if "wall_gap" in w:
        words["wall gap"] = word(w["wall_gap"]["mean"], w["wall_gap"]["half_range"], GAP)
        if w["level"]: words |= {"pressure layer": word(w["pressure_layer"]["mean"], w["pressure_layer"]["half_range"], LAYER), "wall force": word(w["wall_force_over_momentum_flux"]["mean"] - 1, w["wall_force_over_momentum_flux"]["half_range"], FORCE)}
    g = load(d / "guard.json") if (d / "guard.json").exists() else None
    if g:
        g |= {"liquid": r["fluid"], "spacing": 0.005}
        (HERE / "records/jet_guard.json").write_text(json.dumps(g, indent=1) + "\n")
        (HERE / "histories/jet_guard.csv").write_text((d / "guard.csv").read_text())
    jet[name] = r | {"deepest_behind_a_wall_spacings": n4(max(b[:, 3].max(), 0) / M.DP), "wall": pick(w), "words": words, "guard": guard_words(g, 997 * 2.8**2 * 0.1 * 0.05 * 0.96, lambda j: j[0])}
# --- after the runs: what carries the liquid into the plate, its velocity or the particle shifting (which moves places, not velocities)?
carries = {}
f = raw / "watch_jet_on_map/beyond.csv"
if f.exists():
    a = np.loadtxt(f, delimiter=",", skiprows=1)
    a = a[np.lexsort((a[:, 0], a[:, 1]))]
    k = (a[:-1, 1] == a[1:, 1]) & (a[1:, 0] - a[:-1, 0] == 1)                            # the same particle, 1 ms later
    way, flown = (a[1:, 2] - a[:-1, 2])[k].sum(), 5e-4 * (a[1:, 5] + a[:-1, 5])[k].sum()
    carries["map, liquid behind the plate"] = {"pairs of rows 1 ms apart": int(k.sum()), "net way deeper [m], summed": n4(way), "of it by velocity": n4(flown / way)}
f = raw / "watch_jet_on_guard/guard.csv"
if f.exists():
    g, j = np.loadtxt(f, delimiter=",", skiprows=1), load(raw / "watch_jet_on_guard/r.json")
    mass = 997 * 0.005**3
    for name, (u, v) in {"whole run": (np.zeros(7), g[-1]), "up to 0.1 s": (np.zeros(7), g[g[:, 0] <= 0.1][-1]), "last 0.1 s": (g[g[:, 0] <= 0.86][-1], g[-1])}.items():
        n = v[1] - u[1]
        # What the guard takes off the velocity, times dt, is the way that velocity went into the wall; the margin of 1e-5 spacings is the guard's own.
        carries[f"guard, {name}"] = {"uses": int(n), "percent_of_liquid_per_step": n4(100 * n * j["dt_s"] / (v[0] - u[0]) / j["fluid"]), "mean way per use [m], margin off": n4((v[6] - u[6]) / n - 5e-8), "of it by velocity": n4((v[2] - u[2]) / n / mass * j["dt_s"] / ((v[6] - u[6]) / n - 5e-8))}
# --- cost: short runs of the jet, and map sizes by the rule of wall_map.rs `map_size`
cost = {}
for k, name in (("jet_on", "wall particles"), ("jet_on_map", "map"), ("jet_on_guard", "map and guard")):
    f = raw / f"cost_{k}_0.05/r.json"
    if not f.exists(): continue
    r = load(f)["dam_break"]
    cost[name] = {"ms_per_step": n4(1e3 * r["wall_time_s"] / r["steps"]), "device_bytes": r["device_memory"]["peak_used_bytes"], "liquid": r["fluid_particles"], "wall_particles": r["wall_particles"], "map_bytes": r.get("wall_map", {}).get("bytes")}
nodes = lambda size, dp: math.prod(math.ceil(s / (dp / 2) - 1e-9) + 15 for s in size)
splash = {"housing": (0.394, 0.266, 0.104), "disk": (0.161, 0.161, 0.025), "collector tank": (0.08, 0.266, 0.064)}
sizes = {f"{mm} mm": {b: {"nodes": nodes(s, mm / 1e3), "MB": round(52e-6 * nodes(s, mm / 1e3)), "within_bound": nodes(s, mm / 1e3) <= 2**30 // 52} for b, s in splash.items()} for mm in (4, 2, 1.5)}
for v in sizes.values(): v["together_MB"] = sum(q["MB"] for q in v.values())
res = {"made_by": "LLM-built (R26/A16); not expert-reviewed; one run per setting", "revision": load(raw / "run_tank_map/r.json")["code_revision"], "still_water": still, "still_water_look": looks, "ring": ring, "jet": jet, "jet_what_carries_it_into_the_plate": carries, "jet_cost_0.05s": cost, "map_size_splash_case": sizes}
(HERE / "summary.json").write_text(json.dumps(res, indent=1) + "\n")
digest = lambda f: hashlib.sha256(f.read_bytes()).hexdigest()
(HERE / "raw_sha256.txt").write_text("".join(f"{digest(f)}  {f.relative_to(raw)}\n" for f in sorted(raw.glob("*/*")) if f.name not in ("log", "rc")))

# --- plot
INK, SOFT, GRID, BLUE, ORANGE, AQUA, VIOLET = "#0b0b0b", "#52514e", "#e1e0d9", "#2a78d6", "#eb6834", "#1baf7a", "#4a3aa7"
plt.rcParams.update({"font.size": 10, "text.color": INK, "axes.edgecolor": GRID, "axes.labelcolor": SOFT, "xtick.color": SOFT, "ytick.color": SOFT, "figure.facecolor": "#fcfcfb", "axes.facecolor": "#fcfcfb", "axes.spines.top": False, "axes.spines.right": False})
fig, ax = plt.subplots(1, 3, figsize=(12.5, 4), constrained_layout=True)
kinds = (("wall particles", BLUE, OLD, "walls"), ("map without the weight (M1-080)", ORANGE, OLD, "map"), ("map", AQUA, HERE, "map"), ("map and guard", VIOLET, HERE, "guard"))
for name, c, base, k in kinds:
    style = dict(color=c, lw=2, ls="--" if k == "guard" else "-")
    h = np.array(load(base / f"records/run_tank_{k}.json")["wcsph"]["max_speed_history_m_s"], float)
    ax[0].semilogy(h[1:, 0], 1e3 * h[1:, 1], **style)
    t = np.array([[v[0], -v[2]] for v in load(base / f"records/run_ring_2mm_{k}.json")["couette"]["history"]])
    j = np.concatenate([[0], np.cumsum(t[:, 1] * np.diff(np.concatenate([[0], t[:, 0]])))])
    x = np.linspace(0.002, 0.014, 25)
    ax[1].plot(1e3 * x, [np.interp(v, np.concatenate([[0], t[:, 0]]), j) / R56["exact_start_up"](0.0805, 0.0965, v) for v in x], **style)
    f = {"walls": HERE.parent / "M1-052/histories/jet_on_count.csv.gz", "map": base / ("histories/jet_on_map_count.csv.gz" if base == OLD else "histories/jet_map_count.csv.gz"), "guard": HERE / "histories/jet_guard_count.csv.gz"}[k]
    if f.exists():
        h = np.loadtxt(gzip.open(f, "rt"), delimiter=",", skiprows=1); ax[2].plot(h[:, 0] / 1e3, h[:, 1], **style)
    elif jet.get(name, {}).get("count", {}).get("most_at_once") == 0: ax[2].plot([0, 0.96], [0, 0], **style)
ax[0].axhline(9.9, color=SOFT, lw=1, ls=":"); ax[0].text(0.0, 11, "limit 9.9", color=SOFT)
ax[1].axhspan(0.75, 1.25, color=GRID, lw=0, zorder=0); ax[1].text(2.2, 1.2, "right: 0.75 to 1.25", color=SOFT); ax[1].set_ylim(0, 1.35)
ax[2].axhline(4, color=SOFT, lw=1, ls=":"); ax[2].text(0.0, 14, "limit 4", color=SOFT)
for a, t, x, y in zip(ax, ("Still water: fastest particle", "Ring, 2 mm: drag over the exact value", "Jet: particles behind the plate"), ("time [s]", "time [ms]", "time [s]"), ("mm/s", "", "")):
    a.set_title(t, loc="left", color=INK, fontsize=11); a.set_xlabel(x); a.set_ylabel(y); a.grid(axis="y", color=GRID, lw=0.6); a.set_axisbelow(True)
fig.legend([plt.Line2D([], [], color=c, lw=2, ls="--" if k == "guard" else "-") for _, c, _, k in kinds], [n for n, *_ in kinds], loc="outside lower center", ncol=4, frameon=False)
fig.savefig(HERE / "checks.png", dpi=130, metadata={"Software": None})
print(json.dumps({"still": still, "looks": looks, "ring": ring, "jet": {k: {q: v.get(q) for q in ("words", "guard", "stopped", "deepest_behind_a_wall_spacings", "max_speed_m_s")} | {"most": v.get("count", {}).get("most_at_once")} for k, v in jet.items()}, "carries": carries, "cost": cost, "sizes": sizes}, indent=1))
