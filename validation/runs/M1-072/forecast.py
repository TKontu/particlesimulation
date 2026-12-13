#!/usr/bin/env python3
"""Premise 3 of M1-072, host only: which oil in stored 2 mm states near the stop has a wall particle within 2h, so that the option would not shift it. LLM-built.
usage: forecast.py M1_065_RAW M1_068_RAW WALLS_2MM.bin -> forecast.json   (WALLS: m1068-watch walls on the 2 mm case)
Regions, walls and the state reader are those of validation/runs/M1-064/forecast.py (commit 2659dfe) as validation/runs/M1-068/forecast.py reads them."""
import importlib.util, json, pathlib, sys
import numpy as np
from scipy.spatial import cKDTree

here = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("forecast_068", here.parent / "M1-068/forecast.py")
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)
F, DP = P.F, P.DP


def row(dist, m):
    d = dist[m] / DP
    return dict(particles=int(m.sum()), in_reach=int((d < 3).sum()), share_in_reach=F.r3((d < 3).mean()), nearest_wall_particle_spacings_p10_50_90=[F.r3(v) for v in np.percentile(d, (10, 50, 90))]) if m.any() else dict(particles=0)


raw65, raw68, w = pathlib.Path(sys.argv[1]) / "both_off_2mm", pathlib.Path(sys.argv[2]) / "thin_2mm", np.fromfile(sys.argv[3], "<f8").reshape(-1, 4)
out = {}
for run, raw, names in (("suction_everywhere_m1_065", raw65, ("state_028", "state_030", "state_032", "state_999")), ("no_suction_below_0.56_m1_068", raw68, ("state_024", "state_026", "state_027", "state_999"))):
    for name in names:
        t, a = F.state(raw / f"{name}.bin")
        walls = F.walls_at(w, t)
        dist = cKDTree(walls).query(a[:, :3])[0]
        disk = cKDTree(walls[w[:, 3] == 1]).query(a[:, :3])[0]
        speed, at = np.linalg.norm(a[:, 3:6], axis=1), F.places(a, DP)
        q = out[f"{run}/{name}"] = dict(t_s=F.r3(t), **{n: row(dist, m) for n, m in dict(all_oil=speed >= 0, rim_dipped=at["rim_dipped"], rim_above=at["rim_above"], bath=at["bath"], in_walls=at["in_walls"], above_8_43_m_s=speed > 8.43, above_9_m_s=speed > 9).items()})
        q["above_9_m_s_in_reach_of_the_disk"] = int(((speed > 9) & (disk < 3 * DP)).sum())
doc = dict(note="LLM-built forecast from stored states; not a run. in_reach: a wall particle within 2h = 3 spacings.", states=out)
(here / "forecast.json").write_text(json.dumps(doc, indent=1) + "\n")
print(json.dumps(doc, indent=1))
