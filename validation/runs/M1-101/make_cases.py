#!/usr/bin/env python3
"""Generate all M1-101 validation cases (Track A, Track B, and M1-035 SCHEME.json). LLM-built (R26/A31).

Usage: python3 make_cases.py OUT_DIR"""
import json
import pathlib
import subprocess
import sys
import tempfile

here = pathlib.Path(__file__).resolve().parent
root = here.parents[2]
out = pathlib.Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)


def write_json(name: str, obj: dict) -> None:
    (out / f"{name}.json").write_text(json.dumps(obj, indent=1) + "\n")


with tempfile.TemporaryDirectory() as tmp:
    t = pathlib.Path(tmp)
    subprocess.run([sys.executable, root / "validation/runs/M1-097/make_cases.py", t], check=True)
    c4 = json.loads((t / "both_4mm.json").read_text())
    c2 = json.loads((t / "both_2mm.json").read_text())

    # Base 2 mm splash_2mm_sym settings (exact M1-100 splash_2mm_sym)
    w2 = c2["scene"]["wcsph"]
    assert w2["exact_wall_map"] is True and w2["wall_map_guard"] is True
    assert w2["density_follows_shift"] == "none"
    w2["shift_wall_tangent_symmetric"] = True
    w2["wall_map_inward_damping"] = False

    # M1-035 SCHEME.json (exact splash_2mm_sym wcsph block without end_time_s)
    scheme = dict(w2)
    scheme.pop("end_time_s", None)
    write_json("SCHEME", scheme)

    # Track A: splash_2mm_sym_1s (0.0 -> 1.0 s)
    c_sym_1s = json.loads(json.dumps(c2))
    c_sym_1s["scene"]["wcsph"]["end_time_s"] = 1.0
    write_json("splash_2mm_sym_1s", c_sym_1s)

    # Track B.1: 4 mm sump-shock split (0.15 s each, from M1-099 splash_4mm_sym)
    w4 = c4["scene"]["wcsph"]
    assert w4["exact_wall_map"] is True and w4["wall_map_guard"] is True
    assert w4["density_follows_shift"] == "none"
    w4["shift_wall_tangent_symmetric"] = True
    w4["wall_map_inward_damping"] = False

    c4_ft = json.loads(json.dumps(c4))
    c4_ft["scene"]["wcsph"]["density_follows_shift"] = "first_term"
    c4_ft["scene"]["wcsph"]["density_reset_two_sided"] = False
    write_json("split_4mm_first_term", c4_ft)

    c4_ts = json.loads(json.dumps(c4))
    c4_ts["scene"]["wcsph"]["density_follows_shift"] = "none"
    c4_ts["scene"]["wcsph"]["density_reset_two_sided"] = True
    c4_ts["scene"]["wcsph"]["density_reset_interval_steps"] = 20
    write_json("split_4mm_two_sided", c4_ts)

    # Track B.2: 2 mm first_term isolated check (0.30 s, gated on split_4mm_first_term)
    c2_ft = json.loads(json.dumps(c2))
    c2_ft["scene"]["wcsph"]["density_follows_shift"] = "first_term"
    c2_ft["scene"]["wcsph"]["density_reset_two_sided"] = False
    write_json("splash_2mm_first_term", c2_ft)
