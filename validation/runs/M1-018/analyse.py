"""M1-018 evidence: base (5c24579) against head records, sums of the per-body series, pooled against stored layout,
and the per-step cost of loads. usage: python3 analyse.py > comparison.json   (reads records/ and bench/out/)"""
import glob, json, math, os, statistics as st
H = os.path.dirname(os.path.abspath(__file__))
VOLATILE = {"code_revision", "unix_time_s", "elapsed_wall_time_s", "elapsed_s", "device", "performance", "timing", "timers"}
load = lambda n: json.load(open(f"{H}/{n}.json"))

def diff(a, b, p, o):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k in VOLATILE or "mib" in k: o["skipped"].add(k); continue
            if k not in a: o["only_head"].append(f"{p}/{k}"); continue
            if k not in b: o["only_base"].append(f"{p}/{k}"); continue
            diff(a[k], b[k], f"{p}/{k}", o)
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)): diff(x, y, f"{p}[{i}]", o)
    else:
        o["values"] += 1
        if type(a) != type(b) or a != b: o["differing"].append(f"{p}: {str(a)[:90]} | {str(b)[:90]}")

def compare(a, b):
    o = {"reference": a, "head": b, "tolerance": 0, "values": 0, "differing": [], "only_base": [], "only_head": [], "skipped": set()}
    diff(load(a), load(b), "", o)
    o["skipped"] = sorted(o["skipped"]); return o

def sums(n):
    s = load(n)["scene"]; bl = s["body_loads"]; B = [b["series"] for b in bl["bodies"]]
    out = {"record": n, "samples": len(s["history"]), "components_exactly_equal": 0, "components": 0}
    for what, tot, col in (("force_n", [r[2] for r in s["history"]], 1), ("moment_nm", bl["moving_bodies_moment_about_global_origin_nm"], 3)):
        ma = mr = 0.0
        for k, t in enumerate(tot):
            scale = sum(math.hypot(*b[k][col]) for b in B)
            for q in range(3):
                d = abs(sum(b[k][col][q] for b in B) - t[q]); out["components"] += 1; out["components_exactly_equal"] += d == 0
                ma = max(ma, d); mr = max(mr, d / scale)
        out[what] = {"max_abs_difference": ma, "max_relative_to_sum_of_body_magnitudes": mr}
    out["record_sum_check"] = bl["sum_check"]; out["max_shared_contact_records"] = bl["max_shared_contact_records"]
    out["pass"] = s["acceptance"]["pass"]
    return out

res = {"base_vs_head": [compare(f"records/base_{c}", f"records/head_{c}") for c in ("couette", "gear_sump", "two_gears")],
       "stored_vs_pooled": compare("records/head_two_gears", "records/head_two_gears_pooled"),
       "sum_of_bodies_vs_total": [sums(f"records/head_{c}") for c in ("two_gears", "two_gears_pooled", "two_gears_near")], "load_cost": []}
for c in ("61k", "1p5m", "near_1p5m"):
    row = {"case": c}
    for v in ("base", "head"):
        for s in ("off", "on"):
            P = [load(os.path.relpath(f, H)[:-5]) for f in sorted(glob.glob(f"{H}/bench/out/r*_{v}_{c}_{s}.json"))]
            i = P[0]["scene"]
            row["fluid"], row["wall"], row["steps"] = i["initial_state"]["fluid_particles"], i["initial_state"]["wall_particles"], i["steps"]
            ms = [1e3 * p["scene"]["performance"]["elapsed_s"] / p["scene"]["steps"] for p in P]
            row[f"{v}_{s}_ms_per_step"] = {"median": st.median(ms), "min": min(ms), "max": max(ms), "runs": len(ms)}
            row[f"{v}_{s}_peak_mib"] = max(p["scene"]["performance"]["peak_device_memory_mib"] for p in P)
            if v == "head": row["max_shared_contact_records"] = i["body_loads"]["max_shared_contact_records"]
    row["owner_tag_bytes"] = 4 * row["fluid"]
    res["load_cost"].append(row)
print(json.dumps(res, indent=1))
