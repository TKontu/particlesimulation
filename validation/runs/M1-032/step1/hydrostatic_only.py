#!/usr/bin/env python3
"""Still-water run of one scheme setting, in the folder format of scheme_change/run_set.py. LLM-built (M1-032). Usage: hydrostatic_only.py DIR BINARY [--smoke] OPTION=VALUE ..."""
import hashlib, json, os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "validation/metrics/scheme_change"))
from run_set import OPTIONS, make_cases, option, run_one

smoke = "--smoke" in sys.argv
folder, binary, *options = [x for x in sys.argv[1:] if x != "--smoke"]
device = os.environ.get("CUDA_VISIBLE_DEVICES", "")
if not device.strip() or "," in device or device.strip() == "-1":
    raise SystemExit("refused: CUDA_VISIBLE_DEVICES must name one leased device; start this with gq run")
d, binary = Path(folder), Path(binary).resolve()
options = {**OPTIONS, **dict(option(x) for x in options)}
case = make_cases(options, "dp5_c80", 1, None, smoke)["hydrostatic"]
d.mkdir(parents=True)
(d / "hydrostatic.case.json").write_text(json.dumps(case, indent=1) + "\n")
(d / "setting.json").write_text(json.dumps({"name": d.name, "options": options, "smoke": smoke, "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
                                            "runs": [{"run": "hydrostatic", "record": "hydrostatic.json"}]}, indent=1) + "\n")
print("hydrostatic", run_one(binary, d, "hydrostatic", case), flush=True)
