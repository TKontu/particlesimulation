#!/usr/bin/env python3
"""Place of each tank stop of the screening: the same case again with probe/, which reads the state every step. A diagnosis, not a second try: the
verdicts come from the first runs only, and the first too-fast particle must be the same. LLM-built (M1-054). Usage, under a gq lease: replay.py PROBE RAW_DIR"""
import json, os, subprocess, sys
from pathlib import Path

device = os.environ.get("CUDA_VISIBLE_DEVICES", "")
if not device.strip() or "," in device or device.strip() == "-1":
    raise SystemExit("refused: CUDA_VISIBLE_DEVICES must name one leased device; start this with gq run")
probe, raw = sys.argv[1], Path(sys.argv[2])
for rec in sorted((raw / "regressions").glob("*/tank_*.json")):
    if rec.name.endswith(".case.json") or not (r := json.loads(rec.read_text())).get("stopped"):
        continue
    d = raw / "replay" / f"{rec.parent.name}_{rec.stem}"
    d.mkdir(parents=True)
    with open(d / "log", "w") as log:
        rc = subprocess.run([probe, str(rec.with_name(rec.stem + ".case.json")), str(d), "400"], stdout=log, stderr=subprocess.STDOUT, env={**os.environ, "CUDA_DEVICE_ORDER": "PCI_BUS_ID"}).returncode
    s = json.loads((d / "stop.json").read_text()) if rc == 0 else {}
    print(d.name, "same" if f"first exceeding particle {s.get('first_slot')} at step {s.get('first_step')}:" in r["reason"] else "DIFFERENT", s.get("reason"), flush=True)
