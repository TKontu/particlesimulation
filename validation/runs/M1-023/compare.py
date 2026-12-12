"""M1-023: compare run records and frames at tolerance 0. usage: compare.py <out_dir> > comparison.json
Timing, path, memory and pool fields (VOLATILE, as in M1-022) are excluded; every other differing leaf is listed."""
import glob, hashlib, json, os, sys
VOLATILE = {"performance", "elapsed_wall_time_s", "unix_time_s", "wall_time_s", "csv_path", "frames_path", "path", "device_memory", "neighbour_pool_entries"}
out = sys.argv[1]
sha = lambda f: hashlib.sha256(open(f, "rb").read()).hexdigest()
load = lambda n: json.load(open(f"{out}/{n}.json"))
def leaves(o, pre=""):
    if isinstance(o, dict):
        for k, v in o.items():
            if k not in VOLATILE: yield from leaves(v, f"{pre}.{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o): yield from leaves(v, f"{pre}[{i}]")
    else: yield pre, o
def perf(o):
    if isinstance(o, dict):
        if o.get("performance"): return o["performance"]
        for v in o.values():
            r = perf(v)
            if r: return r
def frames(n): return {os.path.basename(f): sha(f) for f in sorted(glob.glob(f"{out}/{n}_frames/**/*", recursive=True)) if os.path.isfile(f)}
res = {"pairs": {}, "bench_tank_to_1.6s": {}}
for a, b in [("tank_stored_r1", "tank_stored_r2"), ("tank_stored_r1", "tank_pooled"), ("couette_base", "couette_head")]:
    ja, jb = load(a), load(b)
    la, lb = dict(leaves(ja)), dict(leaves(jb))
    d = [{"field": k, a: la.get(k), b: lb.get(k)} for k in {**la, **lb} if k not in la or k not in lb or la[k] != lb[k]]
    fa, fb = frames(a), frames(b)
    res["pairs"][f"{a} vs {b}"] = {"code_revision": [ja["code_revision"], jb["code_revision"]], "leaves_compared": len(la), "differing_leaves": d,
        "frames_compared": len(fa), "frames_identical": sum(fb.get(k) == v for k, v in fa.items()), "frame_sets_match": fa.keys() == fb.keys(), "frame_sha256": fa}
for v in ["base", "head"]:
    res["bench_tank_to_1.6s"][v] = [{"code_revision": load(os.path.basename(f)[:-5])["code_revision"]} | {k: perf(json.load(open(f))).get(k) for k in ("steps", "wall_time_s")} for f in sorted(glob.glob(f"{out}/bench_tank_{v}_r*.json"))]
json.dump(res, sys.stdout, indent=1)
