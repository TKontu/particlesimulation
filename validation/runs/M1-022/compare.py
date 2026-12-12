"""M1-022: stored against pooled neighbour lists, tolerance 0. usage: compare.py <out_dir> > comparison.json
Record leaves are compared exactly after removing timing, path, memory and pool fields (VOLATILE); every differing leaf is
listed with its relative difference. CSVs and frames are compared byte for byte; for a differing CSV the first differing
line and the largest relative difference per column are given (atomic f64 sums may round differently: M1-021 step 1)."""
import csv, glob, hashlib, json, os, sys
VOLATILE = {"performance", "elapsed_wall_time_s", "unix_time_s", "wall_time_s", "csv_path", "frames_path", "path", "device_memory", "neighbour_pool_entries"}
out = sys.argv[1]
sha = lambda f: hashlib.sha256(open(f, "rb").read()).hexdigest()
def leaves(o, pre=""):
    if isinstance(o, dict):
        for k, v in o.items():
            if k not in VOLATILE: yield from leaves(v, f"{pre}.{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o): yield from leaves(v, f"{pre}[{i}]")
    else: yield pre, o
def num(v):
    try: return float(v)
    except (TypeError, ValueError): return None
def rel(a, b):
    a, b = num(a), num(b)
    return None if a is None or b is None else abs(a - b) / max(abs(a), abs(b), 1e-300)
def perf(o):
    if isinstance(o, dict):
        if o.get("performance"): return o["performance"]
        for v in o.values():
            r = perf(v)
            if r: return r
def csv_diff(a, b):
    if open(a, "rb").read() == open(b, "rb").read(): return {"identical_bytes": True, "sha256": sha(a)}
    ra, rb = list(csv.reader(open(a))), list(csv.reader(open(b)))
    first, cols = None, {}
    for n, (x, y) in enumerate(zip(ra, rb)):
        for k, (p, q) in enumerate(zip(x, y)):
            if p != q:
                first = first or {"line": n + 1, "column": ra[0][k], "row_start": x[0], "stored": p, "pooled": q}
                c = cols.setdefault(ra[0][k], {"cells": 0, "max_relative": 0.0})
                c["cells"] += 1; c["max_relative"] = max(c["max_relative"], rel(p, q) or 0.0)
    return {"identical_bytes": False, "rows": [len(ra), len(rb)], "first_difference": first, "columns": cols, "sha256": [sha(a), sha(b)]}
res = {"cases": {}, "bench": {}}
for case in ["dam", "tank", "couette", "two_gears"]:
    s, p = f"{out}/{case}_stored", f"{out}/{case}_pooled"
    r = res["cases"][case] = {}
    if not (os.path.exists(s + ".json") and os.path.exists(p + ".json")):
        r["record"] = "missing: a run stopped with an error, see the logs"
    else:
        js, jp = json.load(open(s + ".json")), json.load(open(p + ".json"))
        a, b = dict(leaves(js)), dict(leaves(jp))
        d = [{"field": k, "stored": a.get(k), "pooled": b.get(k), "relative": rel(a.get(k), b.get(k))} for k in {**a, **b} if k not in a or k not in b or a[k] != b[k]]
        ps, pp = perf(js), perf(jp)
        r.update(leaves_compared=len(a), differing_leaves=d, code_revision=[js["code_revision"], jp["code_revision"]], steps=pp.get("steps"), particles=pp.get("all_particles"),
                 wall_time_s={k: q.get("wall_time_s", q.get("elapsed_s")) for k, q in (("stored", ps), ("pooled", pp))}, neighbour_pool=pp.get("neighbour_pool"))
    for c in sorted(glob.glob(s + "_probes.csv")): r["probes_csv"] = csv_diff(c, c.replace("_stored", "_pooled"))
    fr = sorted(glob.glob(s + "_frames/**/*.csv", recursive=True))
    other = sorted(glob.glob(p + "_frames/**/*.csv", recursive=True))
    if fr or other:
        same = [f for f in fr if os.path.exists(f.replace("_stored", "_pooled")) and sha(f) == sha(f.replace("_stored", "_pooled"))]
        r["frames"] = {"stored": len(fr), "pooled": len(other), "identical_bytes": len(same), "differing": [os.path.basename(f) for f in fr if f not in same]}
for c in ["dam", "tank"]:
    for v in ["base", "head"]:
        fs = sorted(glob.glob(f"{out}/bench_{c}_{v}_r*.json"))
        if fs: res["bench"][f"{c}_{v}"] = [{k: perf(json.load(open(f)))[k] for k in ("steps", "wall_time_s")} | {"neighbour_list_ms": perf(json.load(open(f)))["stages"]["neighbour_list"]["mean_ms_per_step"]} for f in fs]
json.dump(res, sys.stdout, indent=1)
