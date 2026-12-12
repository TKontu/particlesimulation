"""M1-025: compare short fill pairs before and after the fix, exactly, apart from the excluded fields.
usage: compare.py BEFORE_DIR AFTER_DIR > comparison.json   (exit 1 if another field or a CSV differs, or a peak is out of tolerance)
Each directory: pair_19_27/ and pair_27_19/ (--fill-pair output), alone_fill19.json, alone_fill27.json."""
import hashlib, json, sys
EXCLUDED = {"timing": ("unix_time_s", "elapsed_wall_time_s", "wall_time_s", "performance"), "memory": ("device_memory",),
            "revision": ("code_revision",), "paths": ("run_record", "curve_csv", "csv_path")}
SKIP = {k for v in EXCLUDED.values() for k in v}
TOLERANCE = 2 * 1024 * 1024
load = lambda p: json.load(open(p))
sha = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()

def leaves(x, path=""):
    if isinstance(x, (dict, list)) and x:
        for k, v in (x.items() if isinstance(x, dict) else enumerate(x)):
            if k not in SKIP: yield from leaves(v, f"{path}/{k}")
    else: yield path, x

def compare(a, b):
    a, b = dict(leaves(a)), dict(leaves(b))
    return {"values_compared": len(a.keys() | b.keys()), "differing": sorted(k for k in a.keys() | b.keys() if k not in a or k not in b or a[k] != b[k])}

dirs = dict(zip(("before", "after"), sys.argv[1:3]))
peak = lambda d, p: load(f"{d}/{p}")["gear_sump"]["device_memory"]["peak_used_bytes"]
out, ok = {"basis": "gear_sump_collector.json to 0.12 s, f64, exact comparison; LLM-built", "excluded_fields": EXCLUDED, "tolerance_bytes": TOLERANCE}, True
first = load(f"{dirs['after']}/alone_fill19.json")
out["device"] = first["device"]["name"]
out["revision"] = {w: load(f"{d}/alone_fill19.json")["code_revision"] for w, d in dirs.items()}
out["pairs"] = {}
for pair in ("19_27", "27_19"):
    e = out["pairs"][pair.replace("_", " then ") + " mm"] = {"files": {}, "peak_used_bytes": {}}
    for f in ("run_record_fill19.json", "run_record_fill27.json", "comparison.json"):
        c = e["files"][f] = compare(*(load(f"{d}/pair_{pair}/{f}") for d in dirs.values()))
        ok &= not c["differing"]
    for f in ("collected_fill19.csv", "collected_fill27.csv"):
        h = [sha(f"{d}/pair_{pair}/{f}") for d in dirs.values()]
        e["files"][f] = {"identical": h[0] == h[1], "sha256": h[1]}
        ok &= h[0] == h[1]
    for n, mm in enumerate(pair.split("_")):
        p = e["peak_used_bytes"][("first" if n == 0 else "second") + f", {mm} mm"] = {
            w: {"in_pair": peak(d, f"pair_{pair}/run_record_fill{mm}.json"), "alone": peak(d, f"alone_fill{mm}.json")} for w, d in dirs.items()}
        ok &= abs(p["after"]["in_pair"] - p["after"]["alone"]) <= TOLERANCE
out["pass"] = ok
json.dump(out, sys.stdout, indent=1); print()
sys.exit(not ok)
