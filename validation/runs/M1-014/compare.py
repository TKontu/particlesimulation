"""M1-014: compare benchmark variants with the base. usage: compare.py <out_dir> <base> <variant>...
Physics outputs (record minus timing/path/memory fields, and the CSV) must be identical to the base's in the
same repeat. Speed: all-particle-steps/s and neighbour-list ms/step per repeat (out_dir/r<k>/<variant>/<run>.json)."""
import json, os, sys, glob
VOLATILE = {"performance", "elapsed_wall_time_s", "unix_time_s", "code_revision", "device", "wall_time_s",
            "csv_path", "path", "device_memory",
            "neighbour_pool_entries"}  # step 3: the layout option itself (absent in the base)
def strip(o):
    if isinstance(o, dict): return {k: strip(v) for k, v in o.items() if k not in VOLATILE}
    if isinstance(o, list): return [strip(v) for v in o]
    return o
def perf(o):
    if isinstance(o, dict):
        if o.get("performance"): return o["performance"]
        for v in o.values():
            r = perf(v)
            if r: return r
    return None
out, base, *vs = sys.argv[1:]
reps = sorted(glob.glob(f"{out}/r*"))
runs = ["gear19_f32", "gear19_f64", "dam_adami", "hydro", "target"]
res = {}
for run in runs:
    for v in [base] + vs:
        rows = []
        for rd in reps:
            f = f"{rd}/{v}/{run}.json"
            if not os.path.exists(f): continue
            j, b = json.load(open(f)), json.load(open(f"{rd}/{base}/{run}.json"))
            c, cb = f"{rd}/{v}/{run}.csv", f"{rd}/{base}/{run}.csv"
            same_csv = open(c, "rb").read() == open(cb, "rb").read() if os.path.exists(c) and os.path.exists(cb) else None
            p = perf(j)
            st = p["stages"]
            rows.append({"repeat": os.path.basename(rd), "identical_record": strip(j) == strip(b), "identical_csv": same_csv,
                         "all_particle_steps_per_second": p["all_particle_steps_per_second"], "all_particles": p["all_particles"],
                         "steps": p["steps"], "wall_time_s": p["wall_time_s"],
                         "neighbour_list_ms": st["neighbour_list"]["mean_ms_per_step"], "rates_ms": st["rates"]["mean_ms_per_step"]})
        res.setdefault(run, {})[v] = rows
json.dump(res, open(f"{out}/comparison.json", "w"), indent=1)
print("run variant repeat identical_record identical_csv particles all_steps/s nb_list_ms rates_ms")
for run, r in res.items():
    for v, rows in r.items():
        for x in rows:
            print(run, v, x["repeat"], x["identical_record"], x["identical_csv"], x["all_particles"],
                  f'{x["all_particle_steps_per_second"]:.3e}', f'{x["neighbour_list_ms"]:.3f}', f'{x["rates_ms"]:.3f}')
