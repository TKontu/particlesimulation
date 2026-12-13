#!/usr/bin/env python3
"""Cases of M1-044 (RULES.md): the M1-033 cases with only the viscosity changed. `--check`: compare the files with the generator."""
import json, math, pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "M1-033"))
import make_cases as base

MU = {600: 0.0589, 150: 0.2355}                         # Pa s
RUNS = ((20, 600), (10, 150), (20, 150))                # in this order
U = math.sqrt(2 * 9.81 * 8 * base.A)                    # jet speed at mid-band head 8 a


def files():
    out = {}
    for n, re in RUNS:
        c = base.case(n)
        assert abs(997.0 * U * base.A / MU[re] / re - 1) < 2e-3
        c["tank_drain"]["wcsph"]["viscosity_pa_s"] = MU[re]
        out[f"drain_n{n}_re{re}.json"] = json.dumps(c, indent=1) + "\n"
    return out


if __name__ == "__main__":
    for name, text in files().items():
        p = HERE / "cases" / name
        if "--check" in sys.argv:
            assert p.read_text() == text, name
        else:
            p.write_text(text)
    print("ok")
