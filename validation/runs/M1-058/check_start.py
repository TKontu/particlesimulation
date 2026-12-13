#!/usr/bin/env python3
"""Is the state at rest right? check_start.py RUN_DIR SPACING_MM -> prints JSON, exit 1 if a check fails. LLM-built.
RUN_DIR is the output directory of DualSPHysics (CfgInit_Normals.vtk) next to vtk/fluid_0000.vtk of run.sh."""
import json, pathlib, sys
import numpy as np
from scipy.spatial import cKDTree

here = pathlib.Path(__file__).parent
sys.path.insert(0, str(here))
from analyse import shape
from make_case import R, WALL, WIDTH, geometry
from vtkread import read


def check(run, dp):
    g = geometry(dp)
    (ax, ay, az), ((x0, y0), (x1, y1)), (wy, wz) = g["axis"], g["tank"], g["window"]
    size = np.array(g["size"])
    w = read(run / "CfgInit_Normals.vtk")
    oil = read(run.parent / "vtk/fluid_0000.vtk")["points"].astype(float)
    x, n, mk = w["points"].astype(float), w["Normal"].astype(float), w["Mk"]
    to_disk, in_disk, in_wall, in_house, tank = shape(oil, g)
    # surface points where a wall particle must stand half a spacing behind: faces of the housing, outside of the tank, disk
    rng, N = np.random.default_rng(0), 40000
    u, v, e = rng.random(N), rng.random(N), dp / 2
    a = 2 * np.pi * u
    q = {"disk_rim": np.stack([ax + (R - e) * np.cos(a), ay + (v * 2 - 1) * (WIDTH / 2 - e), az + (R - e) * np.sin(a)], 1)}
    rr = np.sqrt(v) * (R - e)
    q.update({f"disk_face_{s:+d}": np.stack([ax + rr * np.cos(a), 0 * a + ay + s * (WIDTH / 2 - e), az + rr * np.sin(a)], 1) for s in (-1, 1)})
    q.update({f"tank_side_{s:+d}": np.stack([x0 + e + u * (x1 - x0 - 2 * e), 0 * u + (y0 + e if s < 0 else y1 - e), e + v * (size[2] - 2 * e)], 1) for s in (-1, 1)})
    q["tank_back"] = np.stack([0 * u + x1 - e, y0 + e + u * (y1 - y0 - 2 * e), e + v * (size[2] - 2 * e)], 1)
    front = np.stack([0 * u + x0 + e, y0 + e + u * (y1 - y0 - 2 * e), e + v * (size[2] - 2 * e)], 1)
    q["tank_front"] = front[~((front[:, 1] > wy[0] - e) & (front[:, 1] < wy[1] + e) & (front[:, 2] > wz[0] - e) & (front[:, 2] < wz[1] + e))]
    for k in range(3):
        for s, c in (("low", -e), ("high", size[k] + e)):
            p = rng.random((N, 3)) * size
            p[:, k] = c
            q[f"housing_{'xyz'[k]}_{s}"] = p
    tree = cKDTree(x)
    hole = {k: float(tree.query(p)[0].max() / dp) for k, p in q.items()}
    # wall particles within two spacings of oil-side surfaces must look at the oil side
    out = np.minimum.reduce([x[:, 0] - x0, x1 - x[:, 0], x[:, 1] - y0, y1 - x[:, 1]])
    room = np.all((x > 0) & (x < size), 1)
    m = room & (mk == 11) & (out > 0) & (out < 2 * dp) & (x[:, 2] < wz[0] - WALL)
    tip = x + n
    tip_out = np.minimum.reduce([tip[:, 0] - x0, x1 - tip[:, 0], tip[:, 1] - y0, y1 - tip[:, 1]])
    d = mk == 12
    disk_tip = np.minimum(np.abs(np.hypot(tip[d, 0] - ax, tip[d, 2] - az) - R), np.abs(np.abs(tip[d, 1] - ay) - WIDTH / 2))
    house = ~room & (np.maximum(np.maximum(-x, x - size), 0).max(1) < 2 * dp)
    zero = np.linalg.norm(n, axis=1) == 0
    r = dict(spacing_mm=dp * 1e3, oil_particles=len(oil), oil_in_disk=int((in_disk > 0).sum()), oil_in_tank_or_its_wall=int(tank.sum()), oil_in_housing=int((in_house > 0).sum()),
             level_mm=float((oil[:, 2].max() + dp / 2) * 1e3), level_wanted_mm=g["level"] * 1e3, level_below_axis_mm=float((az - oil[:, 2].max() - dp / 2) * 1e3), nearest_oil_to_disk_spacings=float(to_disk.min() / dp),
             largest_distance_to_a_wall_particle_spacings=hole, tank_wall_particles_not_facing_the_bath=int((np.abs(tip_out[m]) > 0.01 * dp).sum()),
             disk_normal_error_spacings=float(disk_tip.max() / dp), disk_or_tank_without_normal=int((zero & (mk != 10)).sum()), housing_without_normal_near_oil=int((zero & house).sum()))
    r["pass"] = bool(r["oil_in_disk"] == r["oil_in_tank_or_its_wall"] == r["oil_in_housing"] == 0 and abs(r["level_mm"] - r["level_wanted_mm"]) < 0.01 and max(hole.values()) < 0.9
                     and r["nearest_oil_to_disk_spacings"] > 0.45 and r["tank_wall_particles_not_facing_the_bath"] == r["disk_or_tank_without_normal"] == r["housing_without_normal_near_oil"] == 0 and r["disk_normal_error_spacings"] < 0.01)
    return json.loads(json.dumps(r), parse_float=lambda s: round(float(s), 4))


if __name__ == "__main__":
    r = check(pathlib.Path(sys.argv[1]) / "run", float(sys.argv[2]) / 1000)
    print(json.dumps(r, indent=1))
    sys.exit(not r["pass"])
