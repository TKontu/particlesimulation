#!/usr/bin/env python3
"""Option off against the stored runs, byte for byte: identity.py RAW RAW_OF_M1_065 STORED_M1_055_JET_TO_0.03_S -> identity.json. LLM-built."""
import json, pathlib, sys

raw, s65, s55 = map(pathlib.Path, sys.argv[1:4])
here = pathlib.Path(__file__).resolve().parent
a, b = raw / "splash_off", s65 / "both_off_4mm"
files = sorted(f.name for f in b.iterdir() if f.suffix in (".bin", ".csv"))
diff = [f for f in files if not (a / f).exists() or (a / f).read_bytes() != (b / f).read_bytes()]
ra, rb = (json.loads((d / "record.json").read_text()) for d in (a, b))
keys = sorted(k for k in set(ra) | set(rb) if ra.get(k) != rb.get(k))
splash = dict(files=len(files), different=diff, record_keys_that_differ=keys)
a, b = raw / "jet_off_0.03", s55
states = sorted(f.name for f in a.glob("state_t*.bin"))
rows = {f: len((a / f).read_text().splitlines()) for f in ("p.csv", "count.csv", "beyond.csv")}
bad = [f for f in states if (a / f).read_bytes() != (b / f).read_bytes()] + [f for f, n in rows.items() if (a / f).read_text().splitlines() != (b / f).read_text().splitlines()[:n]]
dts = [json.loads((d / "r.json").read_text())["dt_s"] for d in (a, b)]
jet = dict(states=len(states), rows=rows, dt_s=dts, different=bad)
r = json.loads((raw / "still_off/r.json").read_text())["wcsph"]
o = json.loads((here.parent / "M1-032/step1/sets/A/hydrostatic.json").read_text())["wcsph"]
still = dict(acceptance=r["acceptance"], same_acceptance_as_the_stored_M1_032_record=r["acceptance"] == o["acceptance"], same_pressure_samples_as_the_stored_M1_032_record=r["pressure_samples"] == o["pressure_samples"])
out = dict(note="LLM-built. Option off.", splash_4mm=splash, jet=jet, still_water=still)
(here / "identity.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps(out, indent=1))
