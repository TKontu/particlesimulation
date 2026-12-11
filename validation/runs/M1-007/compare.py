"""M1-007 comparison (LLM-built): FP64 (N = 1) vs FP32 (N = 50) on the same device, against the tolerances declared
in TOLERANCES.md before the runs. Usage: python3 -I compare.py <dir with the records> > comparison.json"""
import json, os, sys

d = sys.argv[1]
def load(n): return json.load(open(os.path.join(d, n)))
def find(x, k):
    if isinstance(x, dict):
        for a, b in x.items():
            if a == k: return b
            y = find(b, k)
            if y is not None: return y
    return None

TOL = {"19": 0.063, "27": 0.137, "diff": 0.14}
out = {"basis": "LLM-built; tolerances declared in TOLERANCES.md (commit 078ccdf) before these runs", "collector": {}, "regressions": {}, "speed": {}}
cap = {}
for f in ("19", "27"):
    a, b = load(f"collector_fill{f}_f64_n1.json")["gear_sump"], load(f"collector_fill{f}_f32_n50.json")["gear_sump"]
    ma, mb = a["collector"]["captured_mass_kg"], b["collector"]["captured_mass_kg"]
    cap[f] = (ma, mb)
    rel = abs(mb - ma) / ma
    out["collector"][f"fill_{f}mm"] = {
        "captured_count_f64": a["collector"]["captured_count"], "captured_count_f32": b["collector"]["captured_count"],
        "captured_mass_kg_f64": ma, "captured_mass_kg_f32": mb, "relative_difference": rel, "tolerance": TOL[f], "pass": rel <= TOL[f],
        "mass_balance_pass": [a["collector"]["mass_balance"]["pass"], b["collector"]["mass_balance"]["pass"]],
        "acceptance_pass": [a["acceptance"]["pass"], b["acceptance"]["pass"]],
        "max_speed_over_run_m_s": [a["stability"]["max_speed_over_run_m_s"], b["stability"]["max_speed_over_run_m_s"]],
        "torque_mean_nm": [a["torque_summary"]["mean_nm"], b["torque_summary"]["mean_nm"]],
    }
da, db = cap["27"][0] - cap["19"][0], cap["27"][1] - cap["19"][1]
out["collector"]["difference_27_minus_19"] = {"f64_kg": da, "f32_kg": db, "relative_difference": abs(db - da) / da, "tolerance": TOL["diff"], "pass": abs(db - da) / da <= TOL["diff"]}
for kind in ("hydrostatic", "couette"):
    a, b = load(f"{kind}_f64_n1.json"), load(f"{kind}_f32_n50.json")
    out["regressions"][kind] = {"acceptance_f64": find(a, "acceptance"), "acceptance_f32": find(b, "acceptance")}
for name in ["collector_fill19", "collector_fill27", "hydrostatic", "couette"]:
    a, b = load(f"{name}_f64_n1.json"), load(f"{name}_f32_n50.json")
    pa, pb = find(a, "performance"), find(b, "performance")
    out["speed"][name] = {
        "wall_s": [pa["wall_time_s"], pb["wall_time_s"]], "speedup_wall": pa["wall_time_s"] / pb["wall_time_s"],
        "particle_steps_per_second": [pa["particle_steps_per_second"], pb["particle_steps_per_second"]],
        "stage_ms_per_step": {k: [v.get("mean_ms_per_step"), pb["stages"][k].get("mean_ms_per_step")] for k, v in pa["stages"].items() if "mean_ms_per_step" in v},
        "host_s": {k: [pa["stages"][k]["total_s"], pb["stages"][k]["total_s"]] for k in ("guard_readback", "io")},
    }
print(json.dumps(out, indent=1))
