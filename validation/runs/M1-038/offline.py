#!/usr/bin/env python3
"""M1-038 offline look at saved gear frames, one frame at a time. usage: offline.py <runs dir> <out.json> <run> [<run> ...]
Frames hold positions and speed only: no particle id, velocity direction, density or pressure."""
import json, math, sys
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree

SIZE = np.array([0.081, 0.07, 0.02])
C, TIP, ROOT, TEETH, TW, FW = (0.0405, 0.0355, 0.01), 0.025, 0.02, 12, 0.005, 0.01
ORDER = ["frame_0_start", "frame_w0", "frame_w1", "frame_w2", "frame_1_mid", "frame_w3", "frame_2_end"]
WALLS = ["x=0", "y=0", "z=0", "x=81", "y=70", "z=20"]


def in_gear(p, angle):
    x, y = p[:, 0] - C[0], p[:, 1] - C[1]
    r, th = np.hypot(x, y), np.arctan2(y, x) - angle
    pitch = 2 * math.pi / TEETH
    phi = th - np.round(th / pitch) * pitch
    prof = (r <= ROOT) | ((r <= TIP) & (np.abs(r * np.sin(phi)) <= TW / 2) & (np.cos(phi) > 0))
    return prof & (np.abs(p[:, 2] - C[2]) <= FW / 2)


def quant(a):
    return [round(float(v), 4) for v in np.percentile(a, [0, 10, 50, 90, 100])] if len(a) else None


def frame(path, dp):
    with open(path) as f:
        head = dict(kv.split("=") for kv in f.readline()[1:].split())
        f.readline()
        fl = [l[2:].split(",") for l in f if l[0] == "f"]
    a = np.array(fl, float)
    p, sp = a[:, :3], a[:, 3]
    out = np.concatenate([-p, p - SIZE], axis=1)  # depth beyond each wall surface
    depth, wall = out.max(1), out.argmax(1)
    ins = depth > 0
    tree = cKDTree(p)
    q = p[ins]
    nb = np.array([len(v) - 1 for v in tree.query_ball_point(q, 3 * dp)]) if len(q) else np.array([])
    nbf = np.array([sum(1 for j in v if not ins[j]) for v in tree.query_ball_point(q, 3 * dp)]) if len(q) else np.array([])
    near = (depth <= 0) & (depth > -dp)
    # Film: no liquid 1 to 3 spacings further out from the same wall within 1.5 spacings sideways.
    # Above the pool: higher than every mid-plane particle (z 8-12 mm) within 1.5 spacings in x.
    mid = p[np.abs(p[:, 2] - 0.01) < 0.002]
    film = above = beyond = 0
    for i in np.flatnonzero(ins):
        ax = wall[i] % 3
        d = p - p[i]
        side = np.delete(d, ax, axis=1)
        away = d[:, ax] * (1 if wall[i] < 3 else -1)
        film += not np.any((np.hypot(side[:, 0], side[:, 1]) < 1.5 * dp) & (away > dp) & (away < 3 * dp))
        col = mid[np.abs(mid[:, 0] - p[i, 0]) < 1.5 * dp]
        above += len(col) == 0 or p[i, 1] > col[:, 1].max()
        beyond += math.hypot(p[i, 0] - C[0], p[i, 1] - C[1]) > TIP
    return {
        "t_s": float(head["t_s"]), "liquid": len(p), "inside_housing": int(ins.sum()),
        "inside_gear": int(in_gear(p, float(head["angle_rad"])).sum()),
        "by_wall": {w: int((wall[ins] == k).sum()) for k, w in enumerate(WALLS)},
        "depth_over_dp_p0_10_50_90_100": quant(depth[ins] / dp),
        "height_mm": quant(q[:, 1] * 1e3), "speed_mm_s": quant(sp[ins] * 1e3),
        "liquid_neighbours_within_2h": quant(nb), "neighbours_not_inside_wall": quant(nbf),
        "in_film": film, "above_mid_plane_liquid": int(above), "outside_gear_tip_circle": beyond,
        "deeper_than_half_spacing": int((depth > 0.5 * dp).sum()),
        "alone": int((nb == 0).sum()) if len(nb) else 0,
        "height_hist_10mm": np.histogram(q[:, 1], np.arange(0, 0.0701, 0.01))[0].tolist() if len(q) else None,
        "first_spacing_liquid": int(near.sum()),
        "first_spacing_by_wall": {w: int((near & (wall == k)).sum()) for k, w in enumerate(WALLS)},
        "gap_to_wall_over_dp_first_spacing": quant(-depth[near] / dp),
        "share_within_0.1dp_of_surface": round(float((np.abs(depth) < 0.1 * dp).sum() / len(p)), 5),
    }


if __name__ == "__main__":
    runs, res = Path(sys.argv[1]), {}
    for r in sys.argv[3:]:
        dp = 0.00075 if "dp075" in r else 0.001
        res[r] = {n: frame(runs / f"frames_{r}" / f"{n}.csv", dp) for n in ORDER}
    Path(sys.argv[2]).write_text(json.dumps(res, indent=1) + "\n")
