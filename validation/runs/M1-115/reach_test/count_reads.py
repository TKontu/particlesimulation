#!/usr/bin/env python3
"""Share of the wall-map reads that the reach test skips on the saved states of step_bounds.py. LLM-built (R26/A63), not expert-reviewed.

  count_reads.py R26_FOLDER OUT.json      no GPU; about 2 GB of memory. Run it under a gq CPU lease: it builds the maps of base_2mm in a release build.

Positions come from the two saved states of base_2mm (read only, SHA-256 checked by step_bounds.py); maps, tables and the test itself are those of the program
(wall_map/reach/tests.rs, reads_skipped_on_saved_states), which also checks for every particle that no read with an effect is skipped."""
import importlib.util, json, os, pathlib, subprocess, sys, tempfile

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]
BOUNDS = HERE.parent / "step_bounds"
KERNELS = {"rates": "fields", "density rate after the kick": "fields", "sums": "fields", "shift projection": "slope", "guard": "behind"}     # passes of a step and the bit they ask for


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def main(r26, out):
    b = load("step_bounds", BOUNDS / "step_bounds.py")
    root = pathlib.Path(r26) / b.RUN
    case = json.loads(b.read(root, "base_2mm.json"))["case"]
    with tempfile.TemporaryDirectory() as t:
        t, places = pathlib.Path(t), []
        (t / "case.json").write_text(json.dumps({"scene": case}))
        for name in (b.BEFORE, b.LATE):
            s = b.reorder.State(b.read(root, name))
            x = np.column_stack([s.a[q].view("<f8") for q in "xyz"])[s.a["removed"] == 0]
            x.astype("<f8").tofile(t / f"{name}.xyz")
            places.append(f"{s.header['time_s']!r}={t / f'{name}.xyz'}")
        env = {**os.environ, "REACH_CASE": str(t / "case.json"), "REACH_PLACES": ",".join(places), "REACH_OUT": str(t / "out.json"), "CUDA_VISIBLE_DEVICES": ""}
        subprocess.run(["cargo", "test", "--release", "-p", "particlesimulation", "--lib", "--", "--ignored", "--exact", "wall_map::reach::tests::reads_skipped_on_saved_states"], cwd=ROOT, env=env, check=True)
        r = json.loads((t / "out.json").read_text())
    for q in r["blocks"].values():
        for what in ("skipped", "without_effect"):
            by = {k: float(np.mean([v[what][k] for v in q["reads"]])) for k in ("fields", "slope", "behind")}
            q[what] = {**{k: round(v, 4) for k, v in by.items()}, "all_passes_of_a_step": round(float(np.mean([by[k] for k in KERNELS.values()])), 4)}
        q["share_of_the_maps"] = q["bytes"] / r["map_bytes"]
    bounds = json.loads((BOUNDS / "summary.json").read_text())
    r = {"note": "LLM-built (R26/A63), not expert-reviewed. base_2mm, liquid of two saved states; mean over the three bodies and both states", "passes": KERNELS,
         "states": {n: b.INPUTS[n] for n in (b.BEFORE, b.LATE)}, "step_bounds_says": find(bounds, "reads_skipped_by_reach_test"), **r}
    pathlib.Path(out).write_text(json.dumps(r, indent=1) + "\n")
    print(json.dumps({k: {"bytes": q["bytes"], "built_in_s": round(q["built_in_s"], 3), "skipped": q["skipped"], "without_effect": q["without_effect"]} for k, q in r["blocks"].items()}, indent=1))


def find(v, key):
    """Every value of a key, wherever it stands."""
    if isinstance(v, dict):
        return ([v[key]] if key in v else []) + [x for q in v.values() for x in find(q, key)]
    return [x for q in v for x in find(q, key)] if isinstance(v, list) else []


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
