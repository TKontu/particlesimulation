#!/usr/bin/env python3
"""Premises 2 and 3 of M1-068, host only: the threshold on the rest lattice, and which oil in stored 2 mm states of M1-065 lies below it. LLM-built.
usage: forecast.py M1_065_RAW M1_064_RAW WALLS_2MM.bin -> forecast.json   (WALLS: m1068-watch walls on the 2 mm case)
The sum, the regions and the state reader are those of validation/runs/M1-064/forecast.py (commit 2659dfe), read from git and not copied."""
import json, pathlib, subprocess, sys, types
import numpy as np
from scipy.spatial import cKDTree

here = pathlib.Path(__file__).resolve().parent
F = types.ModuleType("forecast")
F.__file__ = str(here / "x.py")
exec(subprocess.run(["git", "show", "2659dfe:validation/runs/M1-064/forecast.py"], cwd=here, check=True, capture_output=True, text=True).stdout, F.__dict__)
BELOW, DP = 0.56, 0.002


def lattice():
    k = np.arange(-4, 5)
    x = np.stack(np.meshgrid(k, k, k, indexing="ij"))
    w = F.shape(np.sqrt((x**2).sum(0)) / 1.5) / F.lattice()
    return {n: round(float(w[m].sum()), 4) for n, m in dict(flat_surface=x[0] <= 0, straight_edge=(x[0] <= 0) & (x[1] <= 0), corner=(x <= 0).all(0), free_film_one_layer=x[0] == 0, alone=(x == 0).all(0)).items()}


def row(a, rel, m):
    p, thin = a[m, 6], rel[m] < BELOW
    neg = np.minimum(p, 0)
    return dict(particles=int(m.sum()), below=int(thin.sum()), share_below=F.r3(thin.mean()), share_of_the_suction_lost=F.r3(neg[thin].sum() / neg.sum()) + 0.0 if neg.sum() else None,
                median_sum=F.r3(np.median(rel[m]))) if m.any() else dict(particles=0)


if __name__ == "__main__":
    m65, m64, w = pathlib.Path(sys.argv[1]) / "both_off_2mm", pathlib.Path(sys.argv[2]) / "reset_2mm", np.fromfile(sys.argv[3], "<f8").reshape(-1, 4)
    out = {}
    for run, raw, names, named in (("no_reset_m1_065", m65, ("state_020", "state_024", "state_028", "state_030", "state_031", "state_032", "state_999"), 125077), ("reset_m1_064", m64, ("state_999",), 224131)):
        for name in names:
            t, a = F.state(raw / f"{name}.bin")
            rel = F.summed(a[:, :3], F.walls_at(w, t), DP)[0]
            speed = np.linalg.norm(a[:, 3:6], axis=1)
            at = F.places(a, DP)
            q = out[f"{run}/{name}"] = dict(t_s=F.r3(t), **{n: row(a, rel, m) for n, m in dict(all_oil=speed >= 0, rim_dipped=at["rim_dipped"], rim_above=at["rim_above"], bath=at["bath"], in_walls=at["in_walls"], above_9_m_s=speed > 9, above_8_43_m_s=speed > 8.43).items()})
            if name == "state_999":
                ids = np.loadtxt(raw / "frame_stopped.csv", delimiter=",", skiprows=2, usecols=0).astype(int)
                i = int(np.flatnonzero(ids == named)[0])
                near = [j for j in cKDTree(a[:, :3]).query_ball_point(a[i, :3], 3 * DP) if j != i]
                q["named_particle"] = dict(id=named, kernel_sum=F.r3(rel[i]), pressure_pa=F.r3(a[i, 6]), speed_m_s=F.r3(speed[i]), neighbours=[dict(kernel_sum=F.r3(rel[j]), pressure_pa=F.r3(a[j, 6]), keeps_suction=bool(rel[j] >= BELOW and a[j, 6] < 0)) for j in near])
    doc = dict(note="LLM-built forecast from stored states; not a run. below: kernel sum over rest under 0.56.", threshold=BELOW, rest_lattice=lattice(), states=out)
    (here / "forecast.json").write_text(json.dumps(doc, indent=1) + "\n")
    print(json.dumps(doc, indent=1))
