"""Small checks of M1-074 (LLM-built, rules: RULES.md). `checks.py cases ROOT RAW` writes the case files, `checks.py gpu RAW` runs the M1-059 setups through m1074-ours
(M1074_OURS, leased GPU). Setups and readings are the code of M1-059 (setups.py, compare.py), imported and not copied."""
import copy
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "M1-059"))
import compare as c59  # noqa: E402
import setups as st  # noqa: E402

PROFILE = {"scheme_profile": "dualsphysics_like"}
DP = st.DP


def depths(s):
    """distance of each wall particle to the inner surface, along the normal that setups.py gives it"""
    if len(s.x) and (s.xw[:, 2].max() > 0):                      # the box
        q = np.clip(s.xw, 0, [st.NX * s.dp, st.NX * s.dp, 99])
        return np.linalg.norm(q - s.xw, axis=1)
    return -s.xw[:, 2]                                            # the plate


def setups():
    """name -> (set, ids followed, end time, samples every n steps)"""
    out = {}
    for k in ("one_between", "layer"):
        out[f"2a {k}"] = (*st.layer_in(k), 0.03, 8)
    for n, j, seed in (c59.STILL[0], c59.STILL[4]):
        out[f"2b {n}"] = (st.box(j, seed), np.arange(0), 0.1, 20)
    for place, f in (("alone", c59.drift), ("in liquid", c59.nudged)):
        for u in c59.SPEEDS:
            out[f"5 {place} {u}"] = (*f(u), 8)
    return out


def jobs():
    out = []
    for name, (s, _, end, every) in setups().items():
        j = st.job(name, s, steps=int(end / c59.STEP), every=every, track=range(len(s.x)), **PROFILE)
        d = depths(s)
        assert (d > 0).all()
        out.append(j | dict(depths=d.tolist()))
    return out


def cases(root, raw):
    tmp = raw / "m1_051_cases"
    subprocess.run([sys.executable, "-I", str(root / "validation/runs/M1-051/make_cases.py"), str(root), str(tmp)], check=True)
    (raw / "cases").mkdir(parents=True, exist_ok=True)
    drop = {k for k in json.loads((tmp / "ring/opt_4mm.json").read_text())["couette"]["wcsph"]} & {
        "riemann_dissipation_limiter", "density_diffusion_delta", "particle_shifting", "wall_pressure", "wall_pressure_non_negative", "tensile_pressure_floor_pa"}
    for dp in ("4mm", "2mm"):
        for name, base in (("profile", "opt"), ("plain", "opt")):
            c = json.loads((tmp / f"ring/{base}_{dp}.json").read_text())
            w = c["couette"]["wcsph"]
            for k in drop:
                del w[k]
            if name == "profile":
                w.update(PROFILE)
            (raw / f"cases/ring_{name}_{dp}.json").write_text(json.dumps(c, indent=1))
    tank = json.loads((root / "cases/hydrostatic/tank_h40.json").read_text())
    c = copy.deepcopy(tank)
    del c["wcsph"]["riemann_dissipation_limiter"]                  # false in the case, and the profile's own value
    c["wcsph"].update(PROFILE)
    (raw / "cases/still_profile.json").write_text(json.dumps(c, indent=1))


if __name__ == "__main__":
    if sys.argv[1] == "cases":
        cases(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        raw = Path(sys.argv[2])
        raw.mkdir(parents=True, exist_ok=True)
        (raw / "setups.jobs.json").write_text(json.dumps(jobs()))
        subprocess.run([os.environ["M1074_OURS"], str(raw / "setups.jobs.json"), str(raw / "setups.out.json")], check=True)
