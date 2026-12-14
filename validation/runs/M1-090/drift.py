"""Places and measures of M1-090. Host only. LLM-built."""
import pathlib, sys
import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "M1-064"))
import forecast as F

DP, RHO0, C0 = 0.002, 885.0, 100.0
F.C = np.array([0.134, 0.1384, 0.052])
TOP = 0.050                                                                      # the deep bath ends 28 mm below the level at rest
BOXES = dict(between=((0.2, 0.256), (0.006, TOP), (0.006, 0.098)), under=((0.10, 0.168), (0.006, 0.034), (0.006, 0.098)),
             entry=((0.006, 0.054), (0.006, TOP), (0.006, 0.098)), behind=((0.35, 0.386), (0.006, TOP), (0.006, 0.098)))
SETS = (*BOXES, "deep", "deep_rim", "deep_floor", "deep_far")


def members(x):
    """Masks: the four boxes; the deep bath (3 spacings off every wall, 10 off the disk, y < TOP), and of it: within 25 spacings of the disk, within 8 of a wall, the rest."""
    out = {n: ((x >= np.array(b)[:, 0]) & (x < np.array(b)[:, 1])).all(1) for n, b in BOXES.items()}
    deep = F.places(np.column_stack([x, np.zeros((len(x), 4))]), DP)["bath"] & (x[:, 1] < TOP)
    r = np.hypot(x[:, 0] - F.C[0], x[:, 1] - F.C[1]) - F.RAD
    z = np.abs(x[:, 2] - F.C[2]) - F.WID / 2
    disk = np.hypot(np.maximum(r, 0), np.maximum(z, 0)) < 25 * DP
    wall = np.minimum(np.minimum(x, F.HOUSING - x).min(1), -np.minimum(x - F.TANK[0], F.TANK[1] - x).min(1)) < 8 * DP
    return out | dict(deep=deep, deep_rim=deep & disk, deep_floor=deep & ~disk & wall, deep_far=deep & ~disk & ~wall)


def volumes(n=8_000_000):
    """Of each set, from a fixed fine grid of points."""
    box = np.array([0.394, TOP, 0.104])
    k = np.round((n / box.prod()) ** (1 / 3) * box).astype(int)
    g = np.stack(np.meshgrid(*[(np.arange(m) + 0.5) / m * b for m, b in zip(k, box)], indexing="ij"), -1).reshape(-1, 3)
    return {n: v.mean() * box.prod() for n, v in members(g).items()}


def measure(a, vol):
    """a: x y z u v w p. Per set: particles per volume over rest (count), carried density over rest (carried), gap = carried - count."""
    out = {}
    for n, m in members(a[:, :3]).items():
        c, r = m.sum() * DP**3 / vol[n], 1 + a[m, 6].mean() / (RHO0 * C0**2)
        out[n] = dict(count=float(c), carried=float(r), gap=float(r - c))
    return out
