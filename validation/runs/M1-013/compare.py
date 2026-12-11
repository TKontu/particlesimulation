"""M1-013 reproduction check: head records against (a) same-device base reruns (1fa1f1e) and (b) the committed
records. Recursive JSON diff; volatile keys (time, revision, device, performance, paths) are skipped.
Numbers compare with |a-b| <= atol + rtol*|b|. Usage: python3 compare.py <base_dir> > comparison.json"""
import json, math, sys, os

VOLATILE = {"code_revision", "unix_time_s", "elapsed_wall_time_s", "elapsed_s", "device", "performance", "timing",
            "case_path", "peak_device_memory_mib", "mem_free_at_start_bytes", "host_time_s", "wall_time_s", "steps_per_s",
            "memory", "device_memory", "timers"}

def diff(a, b, path, out, rtol, atol):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k in VOLATILE or any(s in k for s in ("time_s_wall", "mib", "elapsed")): continue
            if k not in a or k not in b: out["keys_only_one_side"].append(f"{path}/{k}"); continue
            diff(a[k], b[k], f"{path}/{k}", out, rtol, atol)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b): out["length_mismatch"].append(f"{path}: {len(a)} vs {len(b)}"); return
        for i, (x, y) in enumerate(zip(a, b)): diff(x, y, f"{path}[{i}]", out, rtol, atol)
    elif isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        out["numbers"] += 1
        if a != b:
            out["numbers_differing"] += 1
            d = abs(a - b); r = d / abs(b) if b else math.inf
            out["max_abs_diff"] = max(out["max_abs_diff"], d)
            if d > atol + rtol * abs(b): out["outside_tolerance"].append(f"{path}: {a} vs {b}")
    elif a != b:
        out["other_differing"].append(f"{path}: {str(a)[:80]} vs {str(b)[:80]}")

def compare(head, ref, rtol, atol):
    out = {"head": head, "reference": ref, "rtol": rtol, "atol": atol, "numbers": 0, "numbers_differing": 0, "max_abs_diff": 0.0,
           "outside_tolerance": [], "keys_only_one_side": [], "length_mismatch": [], "other_differing": []}
    diff(json.load(open(head)), json.load(open(ref)), "", out, rtol, atol)
    out["identical"] = out["numbers_differing"] == 0 and not (out["keys_only_one_side"] or out["length_mismatch"] or out["other_differing"])
    out["within_tolerance"] = not (out["outside_tolerance"] or out["length_mismatch"])
    for k in ("outside_tolerance", "keys_only_one_side", "other_differing"): out[k] = out[k][:40]
    return out

here = os.path.dirname(os.path.abspath(__file__)); root = os.path.abspath(os.path.join(here, "../../.."))
base = sys.argv[1] if len(sys.argv) > 1 else f"{here}/base_1fa1f1e"
res = []
for name in ("hydrostatic", "couette", "gear_sump"):
    res.append(compare(f"{here}/{name}_run_record.json", f"{base}/{name}.json", 0.0, 0.0))  # same device, base revision: bitwise
committed = {"hydrostatic": "validation/runs/M1-007/full/hydrostatic_f64_n1.json", "couette": "validation/runs/M1-007/full/couette_f64_n1.json",
             "gear_sump": "validation/runs/M1-004/regression_gear_sump_run_record.json"}
for name, ref in committed.items():
    res.append(compare(f"{here}/{name}_run_record.json", f"{root}/{ref}", 1e-9, 1e-12))
for r in res:
    r["head"] = os.path.relpath(r["head"], root); r["reference"] = os.path.relpath(r["reference"], root) if r["reference"].startswith(root) else r["reference"]
json.dump(res, sys.stdout, indent=1); print()
