#!/usr/bin/env python3
"""M1-055 (LLM-built): hydrostatic, Couette and tank of ../../metrics/scheme_change with both wall density options on, the others off. As ../M1-047/run_regressions.py.
Usage: gq run ... -- run_regressions.py <binary> <out_dir> <distance in spacings>"""
import hashlib, json, os, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1] / "metrics/scheme_change")]
import run_set as R

binary, d, near = Path(sys.argv[1]).resolve(), Path(sys.argv[2]), float(sys.argv[3])
dev = os.environ.get("CUDA_VISIBLE_DEVICES", "")
if not dev.strip() or "," in dev: raise SystemExit("refused: CUDA_VISIBLE_DEVICES must name one leased device; start this with gq run")
if (d / "setting.json").exists(): raise SystemExit(f"refused: {d} already holds a set")
d.mkdir(parents=True, exist_ok=True)
options = {**R.OPTIONS, "wall_density_prescribed_velocity": True, "wall_density_ghost_within_spacings": near}
cases = {k: c for k, c in R.make_cases(options, "dp5_c80", 1, None, False).items() if not k.startswith("dam_break")}
for n, c in cases.items(): (d / f"{n}.case.json").write_text(json.dumps(c, indent=1) + "\n")
(d / "setting.json").write_text(json.dumps({"name": d.name, "options": options, "smoke": False, "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
                                            "runs": [{"run": n, "record": f"{n}.json"} for n in cases]}, indent=1) + "\n")
for n, c in cases.items(): print(n, R.run_one(binary, d, n, c), flush=True)
