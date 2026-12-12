"""M1-008: compare a fresh-checkout fill pair with the committed reference records (exact).
usage: compare.py FRESH_DIR REPO_ROOT > comparison.json   (exit 1 if a declared field differs)"""
import hashlib, json, sys
fresh, repo = sys.argv[1:3]
R = repo + "/validation/runs/"
REFS = {f: {"M1-007 (primary)": (f"{R}M1-007/full/collector_fill{f}_f64_n1.json", f"{R}M1-007/full/collected_fill{f}_f64_n1.csv"),
            "M1-004": (f"{R}M1-004/fill_pair/run_record_fill{f}.json", f"{R}M1-004/fill_pair/collected_fill{f}.csv")} for f in (19, 27)}
sha = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()

def declared(d):
    g, c = d["gear_sump"], d["gear_sump"]["collector"]
    b = c["mass_balance"]
    return {"case_fnv1a64": d["case_fnv1a64"], "particle_count": d["particle_count"], "fluid_particles": g["fluid_particles"],
            "steps": g["steps"], "revolutions_in_window": c["revolutions_in_window"], "captured_count": c["captured_count"],
            "captured_mass_kg": c["captured_mass_kg"], "remaining_count": b["remaining_count"],
            "count_balance_error": b["count_balance_error"], "mass_balance_error_kg": b["mass_balance_error_kg"], "run_pass": g["acceptance"]["pass"]}

def reported(d):
    g = d["gear_sump"]
    return {"code_revision": d["code_revision"], "device": d["device"]["name"], "elapsed_wall_time_s": d["elapsed_wall_time_s"],
            "peak_device_memory_bytes": g["device_memory"]["peak_used_bytes"], "revolutions_total": g["revolutions_total"],
            "mass_balance_tolerance_kg": g["collector"]["mass_balance"]["tolerance_kg"]}

out, ok, ends = {"basis": "exact comparison of the fields declared in NOTES.md; LLM-built", "fills": {}}, True, {}
for f, refs in REFS.items():
    d = json.load(open(f"{fresh}/run_record_fill{f}.json"))
    a, csv = declared(d), f"{fresh}/collected_fill{f}.csv"
    e = out["fills"][f"{f} mm"] = {"fresh": {**a, **reported(d), "csv_sha256": sha(csv)}, "references": {}}
    ends.setdefault("fresh", {})[f] = a["captured_count"]
    for name, (rj, rc) in refs.items():
        r = json.load(open(rj)); b = declared(r)
        diff = {k: {"fresh": a[k], "reference": b[k]} for k in a if a[k] != b[k]}
        same = sha(csv) == sha(rc)
        ok &= not diff and same
        ends.setdefault(name, {})[f] = b["captured_count"]
        e["references"][name] = {"record": rj[len(repo) + 1:], **reported(r), "differing_declared_fields": diff, "csv_identical": same}
out["endpoint_difference_27_minus_19_particles"] = {k: v[27] - v[19] for k, v in ends.items()}
out["all_declared_fields_identical"] = ok
json.dump(out, sys.stdout, indent=1); print()
sys.exit(not ok)
