#!/usr/bin/env python3
"""Compare the live runs of M1-063 by RULES.md: bit for bit. Writes summary.json. LLM-built.

usage: python3 -I compare.py RAW_DIR REVISION SUMMARY_JSON [RECORD_2MM]   (a short 2 mm run with --save-every, for size and time per save)"""
import json, pathlib, sys

raw, revision, out = pathlib.Path(sys.argv[1]), sys.argv[2], pathlib.Path(sys.argv[3])
ADDED = ("saved_states", "resumes", "final_state_fnv1a64")
TIMES = {"performance": ("elapsed_s", "steps_per_s", "peak_device_memory_mib"), "circulation": ("particle_steps_per_s",)}
# parse_float=str: compares the digits written, which name a float exactly.
load = lambda n: json.loads((raw / f"{n}.json").read_text(), parse_float=str)
RUNS = ("off_before", "off_after", "plain", "whole", "killed", "ended", "later")
rec = {n: load(n) for n in RUNS}


def physics(n):
    s = dict(rec[n]["scene"])
    for k in ADDED:
        s.pop(k, None)
    for b, keys in TIMES.items():
        s[b] = {k: v for k, v in s[b].items() if k not in keys}
    return s


def diff(a, b, at=""):
    if isinstance(a, dict) and isinstance(b, dict):
        return [x for k in sorted(a.keys() | b.keys()) for x in (diff(a[k], b[k], f"{at}.{k}") if k in a and k in b else [f"{at}.{k} missing"])]
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [x for k, (p, q) in enumerate(zip(a, b)) for x in diff(p, q, f"{at}[{k}]")]
    return [] if type(a) is type(b) and a == b else [at]


def count(a):
    return sum(map(count, a.values() if isinstance(a, dict) else a)) if isinstance(a, (dict, list)) else 1


def compare(a, b):
    pa, pb = physics(a), physics(b)
    d = diff(pa, pb)
    frames = {f.name: f.read_bytes() == (raw / a / f.name).read_bytes() for f in sorted((raw / b).glob("*.csv"))}
    ha, hb = (rec[n]["scene"].get("final_state_fnv1a64") for n in (a, b))
    r = {"values_compared": count(pa), "values_different": len(d), "first_different": d[:5], "frames_equal": frames,
         "final_state": [ha, hb], "final_state_equal": None if None in (ha, hb) else ha == hb}
    r["same"] = not d and bool(frames) and all(frames.values()) and r["final_state_equal"] is not False
    return r


def run(n):
    s = rec[n]["scene"]
    c = s["circulation"]
    return {"code_revision": rec[n]["code_revision"], "device": rec[n]["device"]["name"], "end_time_s": float(s["end_time_s"]), "steps": s["steps"], "dt_s": s["dt_s"],
            "run_time_s": round(float(s["performance"]["elapsed_s"]), 1), "ledger_closes_every_step": c["ledger_closes_every_step"],
            "ledger_steps_checked": c["ledger"]["steps_checked"], "pass": s["acceptance"]["pass"], "saved_states": s.get("saved_states"), "resumes": s.get("resumes")}


# "later" wrote no frame that lies before its start; the frames it has are compared.
cmp = {"option_off__before_and_after_the_change": compare("off_before", "off_after"), "saving_changes_nothing": compare("plain", "whole"),
       "killed_and_resumed": compare("whole", "killed"), "ended_and_continued": compare("whole", "later")}
runs = {n: run(n) for n in RUNS}
size = runs["whole"]["saved_states"]
ok = all(c["same"] for c in cmp.values()) and all(r["ledger_closes_every_step"] and r["ledger_steps_checked"] == r["steps"] and r["pass"] for r in runs.values()) \
    and all(len(runs[n]["resumes"]) == 1 for n in ("killed", "later")) and cmp["killed_and_resumed"]["final_state_equal"] and cmp["ended_and_continued"]["final_state_equal"] \
    and all(r["code_revision"] == revision for n, r in runs.items() if n != "off_before")
# The wall time and card of each stop and resume are in the raw records; addresses on the bus are left out here.
for r in runs.values():
    for s in r["resumes"] or []:
        for who in ("stopped", "resumed"):
            s[who].pop("pci_bus_id")
out.write_text(json.dumps({"note": "LLM-built; rules in RULES.md", "pass": ok, "comparisons": cmp, "runs": runs,
    "bytes_per_million_liquid_particles": round(size["bytes_per_file"] / size["liquid_slots"] * 1e6),
    "save_2mm": json.loads(pathlib.Path(sys.argv[4]).read_text())["scene"]["saved_states"] if len(sys.argv) > 4 else None,
    "refused": [l for l in (raw / "refused.log").read_text().replace(str(raw) + "/", "").replace(str(raw), "RAW_DIR").splitlines() if l.startswith("error")]}, indent=1) + "\n")
print("pass" if ok else "FAIL", {k: v["same"] for k, v in cmp.items()})
sys.exit(not ok)
