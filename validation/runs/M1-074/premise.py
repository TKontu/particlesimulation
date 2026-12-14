#!/usr/bin/env python3
"""Premises 1 and 2 of M1-074, host only: where do the mirror points of the splash case's wall particles lie? LLM-built.
usage: python3 premise.py REPO_ROOT   -> premise.json beside this file

Lattice as case.rs lattice_state and scene.rs cut_window, normals and depths as scene.rs wall_surface, written again here as an independent reading.
Mirror point = wall particle + 2 x depth x normal. The liquid is the one at rest."""
import json, pathlib, sys
import numpy as np
from scipy.spatial import cKDTree

here, root = pathlib.Path(__file__).parent, pathlib.Path(sys.argv[1])
BASE = json.loads((root / "cases/splash_collector/splash_collector.json").read_text())["scene"]


def wendland(q):
    return np.where(q < 2, 21 / (16 * np.pi) * (1 - q / 2) ** 4 * (2 * q + 1), 0.0)


def check(dp):
    up = 0.002 if dp == 0.002 else 0.0                                    # the 2 mm case has axis, window and level 2 mm higher (M1-050)
    size = np.array(BASE["housing"]["size_m"])
    cyl, box = BASE["bodies"][0]["shape"]["cylinder"], BASE["bodies"][1]["shape"]["box"]
    dc, R, half = np.array(cyl["centre_m"]) + [0, up, 0], cyl["radius_m"], cyl["length_m"] / 2
    bc, bs = np.array(box["centre_m"]), np.array(box["size_m"])
    win = np.array(BASE["circulation"]["window"]["centre_m"]) + [0, up, 0]
    hu, hv = BASE["circulation"]["window"]["half_extents_m"]
    n = np.floor(size / dp * (1 + 1e-9)).astype(int)
    space, shell, sup = n * dp, 3 * dp, 3 * dp
    g = (np.stack(np.meshgrid(*[np.arange(-3, k + 3) for k in n], indexing="ij"), -1).reshape(-1, 3) + 0.5) * dp
    room = ((g > 0) & (g < space)).all(1)

    def disk_depth(p):                                                    # below the side, below the flat faces; negative outside
        return R - np.hypot(p[:, 0] - dc[0], p[:, 1] - dc[1]), half - np.abs(p[:, 2] - dc[2])

    def box_out(p):
        return np.abs(p - bc) - bs / 2
    side, flat = disk_depth(g)
    in_disk = room & (side >= 0) & (flat >= 0)
    bo = box_out(g)
    in_box = room & (bo <= 0).all(1) & ~in_disk
    disk = g[in_disk & (np.minimum(side, flat) < shell)]
    tank = g[in_box & ((-bo).min(1) < shell)]
    hole = (np.abs(tank[:, 1] - win[1]) <= hu) & (np.abs(tank[:, 2] - win[2]) <= hv) & (tank[:, 0] - win[0] < 4 * dp)
    tank = tank[~hole]
    out = np.hypot(np.maximum(-side, 0), np.maximum(-flat, 0))
    near_box = np.linalg.norm(np.maximum(bo, 0), axis=1)
    level = BASE["fill_height_m"] + up
    oil = g[room & ~in_disk & ~in_box & (g[:, 1] < level) & (out >= 0.49 * dp) & (near_box >= 0.49 * dp)]
    house = g[~room]

    def unit(v):
        return v / np.linalg.norm(v, axis=1)[:, None]
    to = np.clip(house, 0, space) - house
    parts = {"housing": (house, unit(to), np.linalg.norm(to, axis=1), (to != 0).sum(1) > 1)}
    s, f = disk_depth(disk)
    rad = np.column_stack([disk[:, 0] - dc[0], disk[:, 1] - dc[1], 0 * s]); rad = unit(rad)
    ax = np.column_stack([0 * s, 0 * s, np.copysign(1.0, disk[:, 2] - dc[2])])
    near = np.minimum(s, f)
    parts["disk"] = (disk, unit(rad * (s - near < 1e-9)[:, None] + ax * (f - near < 1e-9)[:, None]), near, (s < sup) & (f < sup))
    faces = [(d, sg) for d in range(3) for sg in (-1, 1) if 1e-9 < bc[d] + sg * bs[d] / 2 < size[d] - 1e-9]
    t = np.stack([bs[d] / 2 - sg * (tank[:, d] - bc[d]) for d, sg in faces], 1)
    near, nn = t.min(1), np.zeros_like(tank)
    opposite = np.zeros(len(tank), bool)
    for k, (d, sg) in enumerate(faces):
        tie = t[:, k] - near < 1e-9
        anti = tie & (nn[:, d] * sg < 0)
        opposite |= anti
        nn[tie & ~anti, d] += sg
    parts["tank"] = (tank, unit(nn), near, (t < sup).sum(1) > 1)
    tree = cKDTree(oil)
    res = {"spacing_mm": dp * 1e3, "oil_particles": len(oil), "tank_wall_particles_between_two_opposite_faces_equally_near": int(opposite.sum())}
    for name, (x, nrm, dep, edge) in parts.items():
        m = x + 2 * dep[:, None] * nrm
        sd, fd = disk_depth(m)
        solid = ((sd > 1e-9) & (fd > 1e-9)) | (box_out(m) < -1e-9).all(1) | ((m < -1e-9) | (m > space + 1e-9)).any(1)
        reach = tree.query(x)[0] < sup                                    # liquid sees this wall particle at t = 0
        d0 = tree.query(m)[0]
        ids = np.flatnonzero(d0 < sup)
        wsum = np.zeros(len(x))
        for a in np.array_split(ids, max(1, len(ids) // 20000)):
            sm = cKDTree(m[a]).sparse_distance_matrix(tree, sup, output_type="ndarray")
            wsum[a] = np.bincount(sm["i"], wendland(sm["v"] / (1.5 * dp)) / 1.5**3, len(a))
        # beside the case at rest: every wall particle some liquid could ever touch, i.e. within one support of free space
        deep = dep < sup
        q = lambda c: int(c.sum())
        res[name] = {"wall_particles": len(x), "deepest_spacings": round(float(dep.max() / dp), 3), "at_an_edge_or_corner": q(edge),
                     "mirror_point_in_a_solid": q(solid & deep), "of_these_at_an_edge_or_corner": q(solid & deep & edge),
                     "seen_by_oil_at_rest": q(reach), "seen": {"mirror_point_in_a_solid": q(reach & solid), "no_oil_in_reach_of_the_point_(switched_off)": q(reach & (d0 >= sup)),
                     "thin_(kernel_sum_below_0.1)": q(reach & (d0 < sup) & (wsum < 0.1)), "enough_oil": q(reach & (wsum >= 0.1)), "at_an_edge_or_corner": q(reach & edge)}}
    return res


out = {"basis": "LLM-built, host only, oil at rest", "cases": [check(0.004), check(0.002)]}
(here / "premise.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps(out, indent=1))
