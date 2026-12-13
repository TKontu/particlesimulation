#!/usr/bin/env python3
"""Place of each tank stop with the new order, and the pressure in the young jet: the same cases again with the probe of M1-054, which reads the state
every step. A diagnosis, not a second try: the verdicts come from the first runs. LLM-built (M1-060). Usage, under a gq lease: replay.py PROBE RAW
The pair terms in stop.json are those of the old order and are not used; the state, place and step are."""
import json, os, subprocess, sys
from pathlib import Path

device = os.environ.get("CUDA_VISIBLE_DEVICES", "")
if not device.strip() or "," in device or device.strip() == "-1":
    raise SystemExit("refused: CUDA_VISIBLE_DEVICES must name one leased device; start this with gq run")
probe, raw = sys.argv[1], Path(sys.argv[2])
jobs = [(f"{o}_first_1500_steps", raw / f"sets/{o}/tank_q55.case.json", ["2", "1500"]) for o in ("L_old", "L_new")]
for rec in sorted((raw / "sets").glob("*_new/tank_*.json")):
    if not rec.name.endswith(".case.json") and json.loads(rec.read_text()).get("stopped"):
        jobs.append((f"{rec.parent.name}_{rec.stem}", rec.with_name(rec.stem + ".case.json"), ["400"]))
for name, case, extra in jobs:
    d = raw / "replay" / name
    d.mkdir(parents=True)
    with open(d / "log", "w") as log:
        rc = subprocess.run([probe, str(case), str(d), *extra], stdout=log, stderr=subprocess.STDOUT, env={**os.environ, "CUDA_DEVICE_ORDER": "PCI_BUS_ID"}).returncode
    s = json.loads((d / "stop.json").read_text()) if rc == 0 else {}
    print(name, f"exit {rc}", s.get("first_slot"), s.get("first_step"), s.get("reason"), flush=True)
