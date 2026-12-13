#!/usr/bin/env python3
"""Compare the two live runs of M1-067 value by value and write summary.json. LLM-built.

usage: python3 -I compare.py RAW_DIR SUMMARY_JSON"""
import json, pathlib, sys

raw, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
NEW = "fluid_inside_housing_walls_end"
# Every place in the record that may differ: times, memory, revision, and the names of the output files.
MAY_DIFFER = (".code_revision", ".unix_time_s", ".scene.performance.elapsed_s", ".scene.performance.steps_per_s", ".scene.performance.peak_device_memory_mib", ".scene.circulation.particle_steps_per_s")
MAY_DIFFER_BELOW = (".scene.saved_states",)               # times per save and file names
# parse_float=str compares the digits written, which name a float exactly.
rec = {n: json.loads((raw / f"{n}.json").read_text(), parse_float=str) for n in ("old", "new")}


def leaves(a, at=""):
    if isinstance(a, (dict, list)) and a:
        for k, x in a.items() if isinstance(a, dict) else enumerate(a):
            yield from leaves(x, f"{at}.{k}" if isinstance(a, dict) else f"{at}[{k}]")
    else:
        yield at, a


old, new = dict(leaves(rec["old"])), dict(leaves(rec["new"]))
added = sorted(new.keys() - old.keys())
gone = sorted(old.keys() - new.keys())
differ = sorted(k for k in old.keys() & new.keys() if type(old[k]) is not type(new[k]) or old[k] != new[k])
allowed = [k for k in differ if k in MAY_DIFFER or k.startswith(MAY_DIFFER_BELOW)]
wrong = [k for k in differ if k not in allowed]
frames = {f.name: f.read_bytes() == (raw / "old" / f.name).read_bytes() for f in sorted((raw / "new").glob("*.csv"))}
s = rec["new"]["scene"]
ok = not wrong and not gone and all(k.startswith(f".scene.{NEW}.") for k in added) and len(added) == 3 and bool(frames) and all(frames.values()) \
    and rec["old"]["device"] == rec["new"]["device"] and s["final_state_fnv1a64"] == rec["old"]["scene"]["final_state_fnv1a64"]
out.write_text(json.dumps({
    "note": "LLM-built. 4 mm splash case and scheme of M1-063, program before and after the change, same card. No flow is derived from it.",
    "pass": ok, "revision_old": rec["old"]["code_revision"], "revision_new": rec["new"]["code_revision"], "device": rec["new"]["device"]["name"],
    "end_time_s": float(s["end_time_s"]), "steps": s["steps"], "liquid_particles": s["circulation"]["initial_particles"], "spacing_m": float(rec["new"]["case"]["spacing_m"]),
    NEW: {k: float(v) if isinstance(v, str) else v for k, v in s[NEW].items()}, "fluid_inside_bodies_end": s["fluid_inside_bodies_end"],
    "values_compared": len(old), "different_as_allowed": allowed, "different_but_should_not": wrong, "only_in_new": added, "only_in_old": gone,
    "frames_equal": frames, "final_state_equal": s["final_state_fnv1a64"] == rec["old"]["scene"]["final_state_fnv1a64"],
    "run_time_s": {n: round(float(r["scene"]["performance"]["elapsed_s"]), 1) for n, r in rec.items()}}, indent=1) + "\n")
print("pass" if ok else "FAIL", len(old), "values;", "wrong:", wrong[:5], "gone:", gone[:5], "added:", added)
sys.exit(not ok)
