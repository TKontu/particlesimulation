#!/usr/bin/env python3
"""M1-038 summary by RULES.md. usage: analyse.py <runs dir> <M1-009 runs dir> <summary.json> <histories dir>
<runs dir> holds half/ and full/ from run_jobs.sh. Frames are read one at a time."""
import gzip, json, shutil, sys
from pathlib import Path
from offline import ORDER, frame

runs, old, out, hist = map(Path, sys.argv[1:5])
hist.mkdir(exist_ok=True)


def liquid_rows(p):
    with open(p) as f:
        return [l for l in f if l[0] == "f"]


def run(d):
    if not (d / "r.json").exists():
        return {"status": "stopped", "log": [l.strip()[:300] for l in open(d / "log") if l.startswith("error")]}
    r = json.loads((d / "r.json").read_text())
    g = r["gear_sump"]
    e, chk = g["end_state"], g["end_state"]["geometry_check_at_end_angle"]
    with open(d / "p.csv", "rb") as s, open(hist / f"{d.parent.name}_{d.name}.csv.gz", "wb") as t:
        with gzip.GzipFile(fileobj=t, mode="wb", mtime=0, filename="") as z:
            shutil.copyfileobj(s, z)
    return {
        "status": "completed", "end_check_pass": g["acceptance"]["pass"], "t_s": g["simulated_time_s"], "steps": g["steps"],
        "inside_housing": chk["inside_housing_solid"], "inside_gear": chk["inside_gear"],
        "gear_deeper_than_spacing": max(chk["inside_gear_deeper_than_spacing"], e["inside_gear_deeper_than_spacing_at_previous_step_angle"]),
        "max_depth_inside_gear_m": chk["max_depth_inside_gear_m"], "lost": e["lost_particles_non_finite"],
        "captured": g["collector"]["captured_count"], "captured_g": round(g["collector"]["captured_mass_kg"] * 1e3, 4),
        "initial": g["fluid_particles"], "captured_share": round(g["collector"]["captured_count"] / g["fluid_particles"], 4),
        "max_speed_m_s": round(g["stability"]["max_speed_over_run_m_s"], 3),
        "density_excursion": [round(v, 5) for v in g["stability"]["final_density_excursion_over_rho0"]],
        "mean_torque_nm": g["torque_summary"]["mean_nm"], "wall_time_s": round(g["wall_time_s"], 1),
        "options": {k: g["params"][k] for k in ("precision", "wall_pressure", "wall_pressure_non_negative", "tensile_pressure_floor_pa", "particle_shifting", "wall_velocity")},
        "frames": {n: frame(d / "frames" / f"{n}.csv", 0.001) for n in ORDER},
    }


res = {s: {d.name: run(d) for d in sorted((runs / s).iterdir()) if (d / "rc").exists()} for s in ("half", "full") if (runs / s).exists()}
for s, rs in res.items():
    for n, r in rs.items():
        b = rs.get("base_fill" + n[-2:])
        if b is None and s == "full":  # committed M1-009 end counts
            m = json.loads((Path(__file__).parent / f"../M1-009/records/dp1_fill{n[-2:]}_m1.json").read_text())["gear_sump"]
            b = {"inside_housing": m["end_state"]["geometry_check_at_end_angle"]["inside_housing_solid"], "captured": m["collector"]["captured_count"]}
        if r["status"] != "completed" or b is None:
            continue
        i, j = r["inside_housing"], b["inside_housing"]
        r["word"] = "none inside" if i == 0 else "reduces" if i <= j / 2 else "worse" if i >= 2 * j else "no clear effect"
        r["captured_over_base"] = round(r["captured"] / b["captured"], 3)
base = {}
for s, ref in (("half", "frame_1_mid"), ("full", "frame_2_end")):
    for f in ("19", "27"):
        d = runs / s / f"base_fill{f}"
        if not (d / "r.json").exists():
            continue
        a, b = liquid_rows(d / "frames/frame_2_end.csv"), liquid_rows(old / f"frames_dp1_fill{f}_m1/{ref}.csv")
        ca, cb = (d / "p.csv").read_text().splitlines()[1:], (old / f"dp1_fill{f}_m1.csv").read_text().splitlines()[1:]
        n = min(len(ca), len(cb)) - 1
        same = next((k for k in range(n) if ca[k] != cb[k]), n)
        base[f"{s}_{f}"] = {"frame_identical": a == b, "liquid": [len(a), len(b)], "curve_rows_compared": n, "curve_rows_identical_from_start": same}
res["baseline_against_M1-009"] = base
res["gpu_hours"] = round(sum(r.get("wall_time_s", 0) for s in ("half", "full") for r in res.get(s, {}).values()) / 3600, 2)
out.write_text(json.dumps(res, indent=1) + "\n")
for s in ("half", "full"):
    for n, r in res.get(s, {}).items():
        print(s, n, {k: v for k, v in r.items() if k in ("status", "end_check_pass", "inside_housing", "inside_gear", "gear_deeper_than_spacing", "captured", "word", "captured_over_base", "max_speed_m_s", "wall_time_s", "log")})
print(base, res["gpu_hours"])
