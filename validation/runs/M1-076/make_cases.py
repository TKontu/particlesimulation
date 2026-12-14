#!/usr/bin/env python3
"""Cases of M1-076 (RULES.md): the 2 mm M1-065 case both_off with one value changed at a time. LLM-built.

usage: python3 make_cases.py M1_065_CASES OUT_DIR   (M1_065_CASES: output of validation/runs/M1-065/make_cases.py)"""
import json, pathlib, sys

# In the order of the packet. `sound_speed_m_s` belongs to the scene, the others to its wcsph block.
RUNS = dict(cfl0245=("cfl", 0.245), cfl0255=("cfl", 0.255), shift0=("particle_shifting", 0.0), shift1=("particle_shifting", 1.0), shift4=("particle_shifting", 4.0),
            c168=("sound_speed_m_s", 168.6), cfl0125=("cfl", 0.125), c240=("sound_speed_m_s", 240.0), cfl00625=("cfl", 0.0625))

if __name__ == "__main__":
    src, out = map(pathlib.Path, sys.argv[1:3])
    out.mkdir(parents=True, exist_ok=True)
    for name, (key, value) in RUNS.items():
        c = json.loads((src / "both_off_2mm.json").read_text())
        s, w = c["scene"], c["scene"]["wcsph"]
        assert s["sound_speed_m_s"] == 100.0 and w["particle_shifting"] == 2.0 and "cfl" not in w and w["density_rate_from_new_velocity"]   # cfl: default 0.25
        (s if key == "sound_speed_m_s" else w)[key] = value
        (out / f"{name}_2mm.json").write_text(json.dumps(c, indent=1))
