#!/usr/bin/env python3
"""Cases of M1-056 (RULES.md): the opt-in cases of M1-051 and the same with the new option, the disk at rest, the committed Couette case. LLM-built.

usage: python3 make_cases.py REPO_ROOT OUT_DIR"""
import json, pathlib, runpy, subprocess, sys, tempfile

root, out = pathlib.Path(sys.argv[1]).resolve(), pathlib.Path(sys.argv[2])
old = root / "validation/runs/M1-051/make_cases.py"
OPT = runpy.run_path(str(old))["SETTINGS"]["opt"]
NEW = {"wall_dissipation_normal_only": True}


def write(case, name):
    p = out / f"{name}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(case, indent=1))


with tempfile.TemporaryDirectory() as t:
    subprocess.run([sys.executable, "-I", str(old), str(root), t], check=True)
    get = lambda n: json.loads((pathlib.Path(t) / f"{n}.json").read_text())
    for kind, block, sizes in (("splash", "scene", ("4mm", "2mm")), ("ring", "couette", ("4mm", "2mm", "1.5mm"))):
        for s in sizes:
            c = get(f"{kind}/opt_{s}")
            if s == "4mm":
                write(c, f"{kind}/opt_{s}")
            c[block]["wcsph"].update(NEW)
            write(c, f"{kind}/new_{s}")
    for name, extra in (("opt", {}), ("new", NEW)):
        c = get("splash/opt_4mm")
        for k in ("omega_rad_s", "ramp_s"):
            del c["scene"]["bodies"][0][k]
        c["scene"]["wcsph"].update(extra)
        write(c, f"splash/rest_{name}_4mm")
        c = json.loads((root / "cases/couette/couette.json").read_text())
        c["couette"]["wcsph"].update({**OPT, **extra})
        write(c, f"couette/{name}")
