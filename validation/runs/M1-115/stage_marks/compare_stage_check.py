#!/usr/bin/env python3
"""Reads the output of run_stage_check.sh by RULES.md and writes comparison.json (parity, GPU tests) and profile.json (time per stage) beside it. LLM-built.

usage: python3 -I compare_stage_check.py OUT      exit 0 passed, 1 not passed, 3 parity cannot be told"""
import json
import pathlib
import re
import sys

CASES = {"ring_2mm": 0, "splash_4mm": 5}  # CSV files each run must have written
PROFILE = {"ring_2mm/head": None, "splash_4mm/head": None, "base_2mm_start": 2000, "base_2mm_late": 2000}  # steps the run must have timed
# Fields that may differ between two runs. Every other field of the record must be there in both, with the same digits.
MAY_DIFFER = {
    "revision": r"code_revision",
    "time": r"unix_time_s|couette\.wall_time_s|scene\.circulation\.particle_steps_per_s|(couette|scene)\.performance\.(wall_time_s|elapsed_s|steps_per_s|particle_steps_per_second"
            r"|all_particle_steps_per_second|timed_gpu_steps|gpu_stage_sum_s_estimate|uncovered_fraction_of_wall|method|(stages|former_stages)(\..*)?)|scene\.performance\.steps",
    "memory": r"couette\.device_memory\.(peak_used_bytes|after_allocation_bytes)|scene\.performance\.peak_device_memory_mib",
}


def leaves(o, at=""):
    if isinstance(o, dict) and o:
        for k, v in o.items():
            yield from leaves(v, f"{at}.{k}" if at else k)
    elif isinstance(o, list) and o:
        for i, v in enumerate(o):
            yield from leaves(v, f"{at}[{i}]")
    else:
        yield at, o


def load(path):
    return json.loads(path.read_text(), parse_float=str, parse_constant=str)  # the digits written name a float exactly


def compare(a, b, csv_files):
    """Fields and CSV files in which run folder `b` differs from `a`; list positions are written []."""
    x, y = dict(leaves(load(a / "record.json"))), dict(leaves(load(b / "record.json")))
    skipped, found = {}, set()
    for k in x.keys() | y.keys():
        if k in x and k in y and type(x[k]) is type(y[k]) and x[k] == y[k]:
            continue
        name = re.sub(r"\[\d+\]", "[]", k)
        kind = next((g for g, p in MAY_DIFFER.items() if re.fullmatch(p, name)), None)
        (skipped.setdefault(kind, set()) if kind else found).add(name)
    files = [{p.relative_to(d).as_posix(): p for p in d.rglob("*.csv")} for d in (a, b)]
    if min(map(len, files)) < csv_files:
        raise ValueError(f"{a.parent.name}: {[len(f) for f in files]} CSV files, {csv_files} expected")
    found |= {n for n in files[0].keys() | files[1].keys() if not (n in files[0] and n in files[1] and files[0][n].read_bytes() == files[1][n].read_bytes())}
    return {"fields_compared": len(x.keys() | y.keys()) - sum(map(len, skipped.values())), "csv_files_compared": len(files[0].keys() | files[1].keys()),
            "different": sorted(found), "allowed_to_differ": {k: sorted(v) for k, v in sorted(skipped.items())}}


def parity(out, case):
    d = out / case
    head, again = (compare(d / "parent", d / who, CASES[case]) for who in ("head", "parent_again"))
    word = "identical" if not head["different"] else "cannot be told" if set(head["different"]) <= set(again["different"]) else "different"
    return {"word": word, "head_against_parent": head, "parent_against_itself_differs_in": again["different"]}


def gpu_tests(log):
    text = log.read_text()
    rows = [tuple(map(int, m)) for m in re.findall(r"test result: \w+\. (\d+) passed; (\d+) failed; (\d+) ignored", text)]
    n = {k: sum(r[i] for r in rows) for i, k in enumerate(("passed", "failed", "ignored"))}
    ran = len(re.findall(r"(?m)^test (gpu_|gpu::)\S+ \.\.\. ok", text))
    return {**n, "gpu_named_tests_passed": ran, "pass": n["failed"] == 0 and ran > 0}


def profile(path, steps):
    r = json.loads(path.read_text())
    p = (r.get("scene") or r["couette"])["performance"]
    if steps is not None and p["steps"] != steps:
        raise ValueError(f"{path}: {p['steps']} steps timed, {steps} expected")
    gpu = {k: v for k, v in p["stages"].items() if "runs" in v}
    untimed = [k for k, v in gpu.items() if v["total_s_estimate"] is None]
    if untimed or not gpu:
        raise ValueError(f"{path}: no time for {untimed or 'any stage'}")
    ms = {k: v["mean_ms_per_step"] for k, v in gpu.items()}
    n = r["particle_count"]
    return {"revision": r["code_revision"], "card": r["device"]["pci_bus_id"], "fluid_particles": p.get("fluid_particles", n), "steps": p["steps"], "wall_time_s": p["wall_time_s"],
            "fluid_particle_steps_per_second": p["particle_steps_per_second"], "ms_per_step": 1000 * p["wall_time_s"] / p["steps"],
            "uncovered_fraction_of_wall": p["uncovered_fraction_of_wall"], "timed_gpu_steps": p["timed_gpu_steps"],
            "stages": {k: {"ms_per_step": ms[k], "fraction_of_wall": v["fraction_of_wall"], "runs": v["runs"], "timed_runs": v["timed_runs"], "ms_per_run": v["mean_ms_per_run"]} for k, v in gpu.items() if v["runs"]},
            "former_stages_ms_per_step": {old: sum(ms[k] for k in new) for old, new in p["former_stages"].items()},
            "host_s": {k: p["stages"][k]["total_s"] for k in ("guard_readback", "io")}}


def main(out):
    result = {"note": "LLM-built, not expert-reviewed; rules: validation/runs/M1-115/stage_marks/RULES.md", "errors": []}

    def get(f, *a):
        try:
            return f(*a)
        except (OSError, ValueError, KeyError, TypeError) as e:  # a missing or incomplete part is an error of the check, not a pass
            result["errors"].append(f"{type(e).__name__}: {e}")
    result["gpu_tests"] = get(gpu_tests, out / "gpu_tests.log")
    result["parity"] = {c: get(parity, out, c) for c in CASES}
    runs = {n: get(profile, out / n / "record.json", steps) for n, steps in PROFILE.items()}
    words = [p and p["word"] for p in result["parity"].values()]
    if result["errors"] or not result["gpu_tests"]["pass"] or "different" in words:
        word, code = "not passed", 1
    elif "cannot be told" in words:
        word, code = "parity cannot be told", 3
    else:
        word, code = "passed", 0
    result["word"] = word
    (out / "comparison.json").write_text(json.dumps(result, indent=1) + "\n")
    (out / "profile.json").write_text(json.dumps({"note": "time per stage from the solver's own CUDA events; LLM-built", "runs": runs}, indent=1) + "\n")
    print(json.dumps({"word": word, "errors": result["errors"], "parity": dict(zip(CASES, words))}, indent=1))
    for n, r in runs.items():
        if r:
            print(f"\n{n}: {r['ms_per_step']:.3f} ms per step, {r['fluid_particle_steps_per_second'] / 1e6:.2f} M fluid-particle-steps/s, {100 * r['uncovered_fraction_of_wall']:.1f} % of the wall time outside the GPU stages")
            for k, v in sorted(r["stages"].items(), key=lambda q: -q[1]["ms_per_step"]):
                print(f"  {k:20s} {v['ms_per_step']:9.3f} ms  {100 * v['fraction_of_wall']:5.1f} %  in {v['runs']} steps, timed in {v['timed_runs']}")
    return code


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(pathlib.Path(sys.argv[1])))
