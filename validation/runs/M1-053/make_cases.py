#!/usr/bin/env python3
"""Cases of M1-053 (RULES.md): the M1-033 drains with only the dissipation factor changed, and the short checks. `--check`: compare the files with the generator."""
import json, pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / "M1-033"))
import make_cases as base

RUNS = ((20, 6.0), (20, 1.5), (10, 6.0), (10, 1.5))     # in this order
SCHEME = {k: v for k, v in base.SCHEME.items() if k in ("riemann_dissipation_limiter", "density_diffusion_delta", "particle_shifting", "wall_pressure",
                                                        "wall_pressure_non_negative", "tensile_pressure_floor_pa")}


def files():
    out = {}
    for n, k in RUNS:
        c = base.case(n)
        c["tank_drain"]["wcsph"]["riemann_dissipation_factor"] = k
        out[f"cases/drain_n{n}_k{k:g}.json"] = c
    for k in (3.0, 1.5, 6.0):
        for name, path in (("hydrostatic", "cases/hydrostatic/tank_h40.json"), ("couette", "cases/couette/couette.json")):
            c = json.loads((ROOT / path).read_text())
            c.get("couette", c)["wcsph"].update(SCHEME, riemann_dissipation_factor=k)
            out[f"checks/cases/{name}_k{k:g}.json"] = c
    return {k: json.dumps(v, indent=1) + "\n" for k, v in out.items()}


if __name__ == "__main__":
    for name, text in files().items():
        p = HERE / name
        if "--check" in sys.argv:
            assert p.read_text() == text, name
        else:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
    print("ok")
