#!/usr/bin/env python3
"""Run the screening or the dam breaks of RULES.md, one run at a time, in the folder format of scheme_change/run_set.py. LLM-built (M1-054).
Usage, under a gq lease: screen.py BINARY RAW_DIR regressions|dam_break SET ... [--smoke]   (regressions without sets: all but the reused one)"""
import datetime, hashlib, json, os, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "metrics/scheme_change")]
import run_set as R
from sets import REUSED, SETS

smoke = "--smoke" in sys.argv
binary, out, what, *names = [x for x in sys.argv[1:] if x != "--smoke"]
binary, out = Path(binary).resolve(), Path(out)
device = os.environ.get("CUDA_VISIBLE_DEVICES", "")
if not device.strip() or "," in device or device.strip() == "-1":
    raise SystemExit("refused: CUDA_VISIBLE_DEVICES must name one leased device; start this with gq run")
assert what in ("regressions", "dam_break") and (names or what == "regressions")
digest = hashlib.sha256(binary.read_bytes()).hexdigest()
for name in names or [s for s in SETS if s != REUSED]:
    options, d = {**R.OPTIONS, **SETS[name]}, out / what / name
    if d.exists():
        raise SystemExit(f"refused: {d} exists; old and new records must not mix")
    cases = {n: c for n, c in R.make_cases(options, "dp5_c80", 3, 1.2 if what == "dam_break" else None, smoke).items() if n.startswith("dam_break") == (what == "dam_break")}
    d.mkdir(parents=True)
    for n, c in cases.items():
        (d / f"{n}.case.json").write_text(json.dumps(c, indent=1) + "\n")
    runs = [{"run": n, "record": f"{n}.json", **({"history": f"{n}.csv"} if what == "dam_break" else {})} for n in cases]
    (d / "setting.json").write_text(json.dumps({"name": name, "options": options, "smoke": smoke, "binary_sha256": digest, "runs": runs}, indent=1) + "\n")
    for n, c in cases.items():
        print(datetime.datetime.now(datetime.timezone.utc).strftime("%FT%TZ"), name, n, R.run_one(binary, d, n, c), flush=True)
