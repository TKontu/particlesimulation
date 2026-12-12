"""M1-024: default (pooled) against stored neighbour lists, tolerance 0. usage: compare.py <out_dir> > comparison.json
Every leaf of the two run records is compared. A leaf may differ only if its path matches MAY_DIFFER; such leaves are
counted per group and every other differing leaf is listed with both values and the relative difference. CSV files and
frames are compared byte for byte; a differing CSV is broken down per column."""
import csv, glob, hashlib, json, os, re, sys
MAY_DIFFER = {
    "timing": r"unix_time_s|elapsed_wall_time_s|performance\.(wall_time_s|elapsed_s|steps_per_s|particle_steps_per_second|all_particle_steps_per_second|gpu_stage_sum_s_estimate|stages\..*_(step|estimate|wall|s))|wall_time_s",
    "memory": r"device_memory\.(peak_used_bytes|after_allocation_bytes|measured_bytes_per_slot_or_wall_particle|model_bytes_per_particle\.(every_particle_fluid_or_wall|neighbour_list_part))|peak_device_memory_mib",
    "layout": r"performance\.neighbour_(lists|pool)(\..*)?|neighbour_pool_entries",
    "path": r"(csv|frames|csv_path|frames_path|frames_dir|capture_curve_csv|probe_csv)(\[\d+\])?|.*\.path",
}
out = sys.argv[1]
sha = lambda f: hashlib.sha256(open(f, "rb").read()).hexdigest()
def leaves(o, pre=""):
    if isinstance(o, dict) and o:
        for k, v in o.items(): yield from leaves(v, f"{pre}.{k}" if pre else k)
    elif isinstance(o, list) and o:
        for i, v in enumerate(o): yield from leaves(v, f"{pre}[{i}]")
    else: yield pre, o
def group(path): return next((g for g, p in MAY_DIFFER.items() if re.search(rf"(^|\.)({p})$", path)), None)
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
            if (r := perf(v)): return r
def csv_diff(a, b):
    if sha(a) == sha(b): return {"identical_bytes": True, "rows": sum(1 for _ in open(a)), "sha256": sha(a)}
    ra, rb = list(csv.reader(open(a))), list(csv.reader(open(b)))
    first, cols = None, {}
    for n, (x, y) in enumerate(zip(ra, rb)):
        for k, (p, q) in enumerate(zip(x, y)):
            if p != q:
                first = first or {"line": n + 1, "column": ra[0][k], "row_start": x[0], "a": p, "b": q}
                c = cols.setdefault(ra[0][k], {"cells": 0, "max_relative": 0.0, "max_absolute": 0.0})
                c["cells"] += 1
                if num(p) is not None and num(q) is not None:
                    c["max_relative"] = max(c["max_relative"], rel(p, q)); c["max_absolute"] = max(c["max_absolute"], abs(num(p) - num(q)))
    return {"identical_bytes": False, "rows": [len(ra), len(rb)], "first_difference": first, "columns": cols, "sha256": [sha(a), sha(b)]}
def pair(a, b, la, lb):
    r = {"runs": [la, lb]}
    fa, fb = f"{a}.json", f"{b}.json"
    if not (os.path.exists(fa) and os.path.exists(fb)):
        tail = lambda f: open(f + ".log").read().strip().splitlines()[-1:] if os.path.exists(f + ".log") else None
        r["record"] = {"missing": [os.path.basename(f) for f in (fa, fb) if not os.path.exists(f)], "last_log_line": [tail(a), tail(b)]}
    else:
        ja, jb = json.load(open(fa)), json.load(open(fb))
        x, y = dict(leaves(ja)), dict(leaves(jb))
        allowed, found = {}, []
        for k in {**x, **y}:
            if k in x and k in y and x[k] == y[k]: continue
            g = group(k)
            if g: allowed.setdefault(g, set()).add(re.sub(r"\[\d+\]", "[]", k).split("performance.")[-1])
            else: found.append({"field": k, "a": x.get(k), "b": y.get(k), "relative": rel(x.get(k), y.get(k))})
        pa, pb = perf(ja), perf(jb)
        wall = lambda p: p.get("wall_time_s", p.get("elapsed_s"))
        r.update(leaves=len({**x, **y}), other_differences=found, allowed_differences={g: sorted(v) for g, v in allowed.items()}, code_revision=[ja["code_revision"], jb["code_revision"]],
                 device=ja["device"]["name"], steps=pa.get("steps"), particles=pb.get("all_particles"), wall_time_s=[wall(pa), wall(pb)],
                 neighbour_lists=[pa.get("neighbour_lists"), pb.get("neighbour_lists")], neighbour_pool=pb.get("neighbour_pool"))
    if os.path.exists(f"{a}.csv") and os.path.exists(f"{b}.csv"): r["csv"] = csv_diff(f"{a}.csv", f"{b}.csv")
    rel_files = lambda d: {os.path.relpath(f, d) for f in glob.glob(d + "/**/*", recursive=True) if os.path.isfile(f)}
    da, db = f"{a}_frames", f"{b}_frames"
    A, B = rel_files(da), rel_files(db)
    if A or B:
        same = [f for f in A & B if sha(f"{da}/{f}") == sha(f"{db}/{f}")]
        r["frames"] = {"files": [len(A), len(B)], "identical_bytes": len(same), "differing": sorted((A | B) - set(same))}
    return r
res = {"may_differ": MAY_DIFFER, "stored_against_default": {}, "base_against_default": {}, "default_runs": {}}
for s in sorted(glob.glob(f"{out}/*_stored.log")):
    n = s[: -len("_stored.log")]
    res["stored_against_default"][os.path.basename(n)] = pair(f"{n}_stored", f"{n}_default", "stored (--neighbour-pool 0)", "default")
for s in sorted(glob.glob(f"{out}/*_base.log")):
    n = s[: -len("_base.log")]
    res["base_against_default"][os.path.basename(n)] = pair(f"{n}_base", f"{n}_default", "base binary 2eeca5e, no layout named", "default")
exits = dict(l.split(" exit ") for l in open(f"{out}/exit_codes.txt").read().splitlines())
for n, rc in exits.items():
    if not (n.endswith("_default") or n.startswith("cover_")): continue
    e = {"exit": int(rc)}
    if os.path.exists(f"{out}/{n}.json"):
        p = perf(json.load(open(f"{out}/{n}.json")))
        e |= {"neighbour_lists": p["neighbour_lists"], "steps": p.get("steps"), "neighbour_pool": p["neighbour_pool"]}
    if int(rc): e["last_log_line"] = open(f"{out}/{n}.log").read().strip().splitlines()[-1][:400]
    res["default_runs"][n] = e
json.dump(res, sys.stdout, indent=1)
