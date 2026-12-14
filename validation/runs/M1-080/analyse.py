#!/usr/bin/env python3
"""M1-080 summary by RULES.md (LLM-built). usage: analyse.py <runs dir of run_jobs.sh> <raw M1-047 walldens>
Writes records/ (run records, local paths cut), histories/, summary.json and checks.png. Ring: code of M1-056. Jet: code of M1-052 (count) and M1-055 (wall), unchanged;
the jets with wall particles are the stored ones of M1-055/summary.json."""
import gzip, importlib.util, json, math, sys
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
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


def record(job):
    r = json.loads((raw / job / "r.json").read_text())
    r["case_path"] = "validation/runs/M1-080/cases/" + Path(r["case_path"]).name if "case_path" in r else None
    (HERE / "records" / f"{job}.json").write_text(json.dumps(r, indent=1) + "\n")
    return r


# --- still water
still = {}
for k in ("walls", "map"):
    w = record(f"run_tank_{k}")["wcsph"]
    a = w["acceptance"]
    err = [p["relative_error"] for p in w["pressure_samples"]]
    still[k] = {"pressure_error_at_three_depths": [n4(e) for e in err], "worst_pressure_error": n4(max(map(abs, err))), "fastest_at_end_mm_s": n4(1e3 * a["residual_velocity_m_s"]),
                "liquid_behind_a_wall_at_end": a["initial_count"] - a["final_count_inside_tank"],
                "words": {"pressure within 2 %": a["pressure_within_tolerance"], "fastest at most 9.9 mm/s": a["residual_velocity_ok"], "mass kept, all in the tank": a["mass_conserved"]},
                "ms_per_step": n4(1e3 * w["wall_time_s"] / w["steps"]), "device_bytes": w["device_memory"]["peak_used_bytes"], "liquid": w["fluid_particles"], "wall_particles": w["wall_particles"], "map_bytes": w.get("wall_map", {}).get("bytes")}
# --- ring
ring = {}
for mm in (4, 2):
    for k in ("walls", "map"):
        job = f"run_ring_{mm}mm_{k}"
        c = record(job)["couette"]
        v = R56["ring"](raw / job / "r.json")
        deep = c.get("wall_map", {}).get("deepest_oil_in_a_wall_spacings")
        ring[f"{mm}mm_{k}"] = {"drag_D": v["D"], "drag_D_28ms": v["D_28ms"], "drag_right": v["right"], "fastest_m_s": v["fastest_m_s"], "all_oil_inside_gap_at_end": v["oil_inside_gap"],
                              "deepest_oil_in_a_wall_spacings": None if deep is None else n4(deep), "ms_per_step": n4(1e3 * c["wall_time_s"] / c["derived"]["steps"] if "derived" in c else 1e3 * c["wall_time_s"] / c["steps"]),
                              "device_bytes": c["device_memory"]["peak_used_bytes"], "liquid": c["fluid_particles"], "wall_particles": c["wall_particles"], "map_bytes": c.get("wall_map", {}).get("bytes")}
# --- jet
GAP, LAYER, FORCE = 0.0265, 0.065, 0.05
word = lambda v, u, limit: "kept" if abs(v) + u <= limit else "not kept" if abs(v) - u > limit else "cannot be told"
pick = lambda w: {"wall_gap": w.get("wall_gap"), "pressure_layer": w.get("pressure_layer"), "wall_force": w.get("wall_force_over_momentum_flux")}
old, jet = json.loads((HERE.parent / "M1-055/summary.json").read_text())["jet"], {}
for c in ("jet_on", "jet_off", "within_1.0"):
    v = old[c]
    jet[f"{c}_walls"] = {"count": v["count"], "wall": pick(v["wall"]), "words": {"liquid behind the plate": v["count"]["word"], **v["wall"]["words"]}, "from": "M1-055/summary.json"}
for c in ("jet_on", "jet_off"):
    d = raw / f"watch_{c}_map"
    if not (d / "rc").exists(): continue
    r, w = M.jet(d, f"{c}_map", m47 / "p.csv", "walldens"), W.read(d)
    words = {"liquid behind the plate": r["count"]["word"], "wall gap": "cannot be told", "pressure layer": "cannot be told", "wall force": "cannot be told"}
    if "wall_gap" in w:
        words["wall gap"] = word(w["wall_gap"]["mean"], w["wall_gap"]["half_range"], GAP)
        if w["level"]: words |= {"pressure layer": word(w["pressure_layer"]["mean"], w["pressure_layer"]["half_range"], LAYER), "wall force": word(w["wall_force_over_momentum_flux"]["mean"] - 1, w["wall_force_over_momentum_flux"]["half_range"], FORCE)}
    far = np.loadtxt(d / "count.csv", delimiter=",", skiprows=1, usecols=(0, 1, 3), ndmin=2)
    jet[f"{c}_map"] = {k: v for k, v in r.items() if k != "count"} | {"count": r["count"], "deepest_behind_a_wall_spacings": n4(far[:, 2].max() / M.DP), "wall": pick(w), "words": words, "decides": c == "jet_on"}
# --- cost: short runs of the jet, and map sizes by the rule of wall_map.rs `map_size`
cost = {}
for d in sorted(raw.glob("cost_*")):
    if not (d / "r.json").exists(): continue
    r = json.loads((d / "r.json").read_text())["dam_break"]
    cost["jet_on_map" if "map" in d.name else "jet_on_walls"] = {"ms_per_step": n4(1e3 * r["wall_time_s"] / r["steps"]), "device_bytes": r["device_memory"]["peak_used_bytes"], "liquid": r["fluid_particles"], "wall_particles": r["wall_particles"], "map_bytes": r.get("wall_map", {}).get("bytes")}


def nodes(size, dp): return math.prod(math.ceil(s / (dp / 2) - 1e-9) + 15 for s in size)


splash = {"housing": (0.394, 0.266, 0.104), "disk": (0.161, 0.161, 0.025), "collector tank": (0.08, 0.266, 0.064)}
sizes = {f"{mm} mm": {b: {"nodes": nodes(s, mm / 1e3), "MB": round(28e-6 * nodes(s, mm / 1e3)), "within_bound": nodes(s, mm / 1e3) <= 2**30 // 28} for b, s in splash.items()} for mm in (4, 2, 1.5, 1)}
extra = {}
f = raw / "still_tank_map"
if (f / "count.csv").exists():
    h = np.loadtxt(f / "count.csv", delimiter=",", skiprows=1)
    s = lambda t: np.fromfile(f / f"state_t{t}.bin", "<f4")[2:].reshape(-1, 7).astype(float)
    e, L = s("1.50"), 0.05
    out = np.maximum(-e[:, :3], e[:, :3] - [L, L, 9]).max(1) > 0
    near = lambda a: np.minimum(a[:, :2], L - a[:, :2]).min(1)
    q = s("0.02")
    mid = (q[:, 2] > 0.02) & (q[:, 2] < 0.08)
    extra = {"first_time_behind_a_wall_s": n4(h[h[:, 1] > 0][0, 0]) if (h[:, 1] > 0).any() else None, "most_behind_a_wall": int(h[:, 1].max()), "deepest_spacings": n4(h[:, 2].max() / 0.0025),
             "behind_at_end": {"floor": int((e[:, 2] < 0).sum()), "side walls": int(((e[:, :2] < 0) | (e[:, :2] > L)).any(1).sum()), "height_m_p0_50_100": [n4(v) for v in np.percentile(e[out, 2], [0, 50, 100])] if out.any() else None},
             "mean_upward_speed_at_20_ms_mm_s, first layer at side walls": n4(1e3 * q[mid & (near(q) < 0.0025), 5].mean()), "mean_upward_speed_at_20_ms_mm_s, rest": n4(1e3 * q[mid & (near(q) >= 0.0025), 5].mean())}
    (HERE / "histories/still_map_count.csv").write_text((f / "count.csv").read_text())
res = {"made_by": "LLM-built (R26/A9); not expert-reviewed; one run per setting", "revision": json.loads((raw / "run_tank_map/r.json").read_text())["code_revision"],
       "still_water": still, "still_water_look": extra, "ring": ring, "jet": jet, "jet_cost_0.05s": cost, "map_size_splash_case": sizes}
(HERE / "summary.json").write_text(json.dumps(res, indent=1) + "\n")

# --- plot
INK, SOFT, GRID, BLUE, ORANGE = "#0b0b0b", "#52514e", "#e1e0d9", "#2a78d6", "#eb6834"
plt.rcParams.update({"font.size": 10, "text.color": INK, "axes.edgecolor": GRID, "axes.labelcolor": SOFT, "xtick.color": SOFT, "ytick.color": SOFT, "figure.facecolor": "#fcfcfb", "axes.facecolor": "#fcfcfb", "axes.spines.top": False, "axes.spines.right": False})
fig, ax = plt.subplots(1, 3, figsize=(12, 3.9), constrained_layout=True)
for k, c in (("walls", BLUE), ("map", ORANGE)):
    h = np.array(json.loads((HERE / f"records/run_tank_{k}.json").read_text())["wcsph"]["max_speed_history_m_s"], float)
    ax[0].semilogy(h[1:, 0], 1e3 * h[1:, 1], color=c, lw=2)
    q = json.loads((HERE / f"records/run_ring_2mm_{k}.json").read_text())
    t = np.array([[v[0], -v[2]] for v in q["couette"]["history"]])
    j = np.concatenate([[0], np.cumsum(t[:, 1] * np.diff(np.concatenate([[0], t[:, 0]])))])
    x = np.linspace(0.002, 0.014, 25)
    ax[1].plot(1e3 * x, [np.interp(v, np.concatenate([[0], t[:, 0]]), j) / R56["exact_start_up"](0.0805, 0.0965, v) for v in x], color=c, lw=2)
    g = HERE / f"histories/jet_on{'_map' if k == 'map' else ''}_count.csv.gz"
    g = g if k == "map" else HERE.parent / "M1-052/histories/jet_on_count.csv.gz"
    if g.exists():
        h = np.loadtxt(gzip.open(g, "rt"), delimiter=",", skiprows=1)
        ax[2].plot(h[:, 0] / 1e3, h[:, 1], color=c, lw=1.5)
ax[0].axhline(9.9, color=SOFT, lw=1, ls="--"); ax[0].text(0.0, 11, "limit 9.9", color=SOFT)
ax[1].axhspan(0.75, 1.25, color=GRID, lw=0, zorder=0); ax[1].text(2.2, 1.2, "right: 0.75 to 1.25", color=SOFT); ax[1].set_ylim(0, 1.35)
ax[2].axhline(4, color=SOFT, lw=1, ls="--"); ax[2].text(0.8, -24, "limit 4", color=SOFT); ax[2].set_ylim(-32, None)
for a, t, x, y in zip(ax, ("Still water: fastest particle", "Ring, 2 mm: drag over the exact value", "Jet: particles behind the plate"), ("time [s]", "time [ms]", "time [s]"), ("mm/s", "", "")):
    a.set_title(t, loc="left", color=INK, fontsize=11); a.set_xlabel(x); a.set_ylabel(y); a.grid(axis="y", color=GRID, lw=0.6); a.set_axisbelow(True)
fig.legend([plt.Line2D([], [], color=BLUE, lw=2), plt.Line2D([], [], color=ORANGE, lw=2)], ["wall particles", "exact-wall map"], loc="outside lower center", ncol=2, frameon=False)
fig.savefig(HERE / "checks.png", dpi=130, metadata={"Software": None})
print(json.dumps({"still": {k: v["words"] for k, v in still.items()}, "still_look": extra, "ring": {k: (v["drag_D"], v["deepest_oil_in_a_wall_spacings"], v["ms_per_step"]) for k, v in ring.items()}, "jet": {k: (v["count"]["most_at_once"], v["words"]) for k, v in jet.items()}, "cost": cost, "sizes": sizes}, indent=1))
