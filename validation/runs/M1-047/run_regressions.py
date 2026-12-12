#!/usr/bin/env python3
"""M1-047 (LLM-built): hydrostatic, Couette and tank of ../../metrics/scheme_change with today's defaults, without and with the option.
run_set.py always adds at least one dam-break draw; this calls its functions with none. Usage: gq run ... -- run_regressions.py <binary> <out_dir> [--smoke]"""
import hashlib, json, os, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1] / "metrics/scheme_change")]
import run_set as R

binary, out, smoke = Path(sys.argv[1]).resolve(), Path(sys.argv[2]), "--smoke" in sys.argv
dev = os.environ.get("CUDA_VISIBLE_DEVICES", "")
if not dev.strip() or "," in dev: raise SystemExit("refused: CUDA_VISIBLE_DEVICES must name one leased device; start this with gq run")
for name, on in (("before", False), ("after", True)):
    d, options = out / name, {**R.OPTIONS, "wall_density_prescribed_velocity": on}
    if (d / "setting.json").exists(): raise SystemExit(f"refused: {d} already holds a set")
    d.mkdir(parents=True, exist_ok=True)
    cases = {k: c for k, c in R.make_cases(options, "dp5_c80", 1, None, smoke).items() if not k.startswith("dam_break")}
    for n, c in cases.items(): (d / f"{n}.case.json").write_text(json.dumps(c, indent=1) + "\n")
    (d / "setting.json").write_text(json.dumps({"name": name, "options": options, "smoke": smoke, "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
                                                "runs": [{"run": n, "record": f"{n}.json"} for n in cases]}, indent=1) + "\n")
    for n, c in cases.items(): print(name, n, R.run_one(binary, d, n, c), flush=True)
