#!/usr/bin/env python3
"""Generate all M1-099 validation cases (Stages 1, 2, and 3). LLM-built.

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


# 1. Still water (0.50 s, exact_wall_map + both flags; shifting=2.0 and limiter=true so both flags are active)
still = json.loads((root / "validation/runs/M1-080/cases/tank_map.json").read_text())
still["wcsph"]["end_time_s"] = 0.50
still["wcsph"]["damping_end_s"] = 0.30
still["wcsph"]["riemann_dissipation_limiter"] = True
still["wcsph"]["particle_shifting"] = 2.0
still["wcsph"]["exact_wall_map"] = True
still["wcsph"]["shift_wall_tangent_symmetric"] = True
still["wcsph"]["wall_map_inward_damping"] = True
write_json("still_both", still)

# 2. 2 mm rotating ring (exact_wall_map + both flags)
ring = json.loads((root / "validation/runs/M1-080/cases/ring_2mm_map.json").read_text())
ring["couette"]["wcsph"]["shift_wall_tangent_symmetric"] = True
ring["couette"]["wcsph"]["wall_map_inward_damping"] = True
write_json("ring_2mm_both", ring)

# 3. Flat-plate jets (0.96 s, without guard and with guard + both flags)
for name, src in (
    ("jet_map_both", "validation/runs/M1-080/cases/jet_on_map.json"),
    ("jet_guard_both", "validation/runs/M1-087/cases/jet_on_guard.json"),
):
    c = json.loads((root / src).read_text())
    w = next(iter(c.values()))["wcsph"]
    w["shift_wall_tangent_symmetric"] = True
    w["wall_map_inward_damping"] = True
    write_json(name, c)

# 4. Splash cases (4 mm split + 2 mm bounded check), derived verbatim from M1-097
with tempfile.TemporaryDirectory() as tmp:
    t = pathlib.Path(tmp)
    subprocess.run([sys.executable, root / "validation/runs/M1-097/make_cases.py", t], check=True)
    c4 = json.loads((t / "both_4mm.json").read_text())
    c2 = json.loads((t / "both_2mm.json").read_text())

    for suffix, sym, damp in (
        ("both", True, True),
        ("sym", True, False),
        ("damp", False, True),
    ):
        c = json.loads(json.dumps(c4))
        w = c["scene"]["wcsph"]
        assert w["exact_wall_map"] is True and w["wall_map_guard"] is True
        w["shift_wall_tangent_symmetric"] = sym
        w["wall_map_inward_damping"] = damp
        write_json(f"splash_4mm_{suffix}", c)

    w2 = c2["scene"]["wcsph"]
    assert w2["exact_wall_map"] is True and w2["wall_map_guard"] is True
    assert w2["density_follows_shift"] == "none"
    w2["shift_wall_tangent_symmetric"] = True
    w2["wall_map_inward_damping"] = True
    write_json("splash_2mm_both", c2)
