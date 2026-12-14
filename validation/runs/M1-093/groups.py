"""Oil groups, open air, trapped holes and the gap of M1-093. Host only. LLM-built.

Open air: places of a grid of half a spacing that lie more than 1.25 spacings from all oil and are joined to the air under the lid. Empty places that are not joined to it are trapped holes.
Distances to open air and to holes are measured to the middle of the nearest such place, so oil of the outermost layer has about 1.25 to 1.75 spacings.
G = ln(carried density / rest) - ln(kernel sum at the particle / its value on the rest lattice): above 0 the oil is thinner than the solver thinks."""
import json, math, pathlib
import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

EMPTY, AT_SURFACE, REACH, DEEP, OFF_WALL = 1.25, 1.75, 4.5, 5.0, 3.0                      # in spacings
RHO0, C0 = 885.0, 100.0


class Run:
    def __init__(self, d):
        self.dir = pathlib.Path(d)
        self.case = c = json.loads((self.dir / "record.json").read_text())["case"]
        self.dp, (self.lx, self.ly) = c["spacing_m"], c["tank_size_m"]
        self.rho0, self.c0 = float(c.get("density_kg_m3", RHO0)), float(c.get("sound_speed_m_s", C0))
        self.lz, self.h = c["slab_layers"] * self.dp, 1.5 * self.dp
        self.walls = np.fromfile(self.dir / "walls.bin", "<f8").reshape(-1, 3)
        self.files = [p for p in sorted(self.dir.glob("state_*.bin")) if p.stem != "state_9999"]
        k = np.arange(-4, 5)
        self.lattice = self.shape(np.sqrt((np.stack(np.meshgrid(k, k, k)) ** 2).sum(0)) / 1.5).sum()
        e = self.dp / 2
        n = [round(v / e) for v in (self.lx, self.ly, self.lz)]
        self.cells = np.stack(np.meshgrid(*[(np.arange(m) + 0.5) * e for m in n], indexing="ij"), -1)

    @staticmethod
    def shape(q):
        return np.where(q < 2, (1 - 0.5 * np.minimum(q, 2)) ** 4 * (2 * q + 1), 0.0)

    def state(self, p):
        b = pathlib.Path(p).read_bytes()
        n, t = np.frombuffer(b, "<f8", 2)
        a = np.frombuffer(b, "<f4", offset=16).reshape(int(n), 7).astype(float)
        a[:, 2] %= self.lz
        return float(t), a

    def images(self, x, reach):
        """x and its copies across the endless axis, as far as `reach`."""
        z = np.array([0, 0, self.lz])
        return np.vstack([x, x[x[:, 2] < reach] + z, x[x[:, 2] > self.lz - reach] - z])

    def sums(self, at, x):
        """Kernel sum over rest at the places `at` (a particle there counts itself)."""
        tree, out = cKDTree(self.images(np.vstack([x, self.walls]), 2 * self.h)), np.zeros(len(at))
        for k in range(0, len(at), 10000):
            q = cKDTree(at[k:k + 10000]).sparse_distance_matrix(tree, 2 * self.h, output_type="coo_matrix")
            out[k:k + 10000] = np.bincount(q.row, self.shape(q.data / self.h), minlength=len(at[k:k + 10000]))
        return out / self.lattice

    def air(self, x):
        """Distance of every particle to open air and to the nearest trapped hole, in spacings; volume of the trapped holes [mL]; the two sets of places."""
        c = self.cells
        ymax = x[:, 1].max() + (EMPTY + 0.5) * self.dp
        jmax = min(c.shape[1], int(math.ceil(ymax / (self.dp / 2))) + 1)
        empty = np.ones(c.shape[:3], dtype=bool)
        sub = c[:, :jmax, :].reshape(-1, 3)
        far = cKDTree(self.images(x, 3 * self.dp)).query(sub, distance_upper_bound=EMPTY * self.dp, workers=4)[0].reshape(c.shape[0], jmax, c.shape[2])
        empty[:, :jmax, :] = np.isinf(far)
        lab, _ = ndimage.label(empty)
        n_lab = int(lab.max())
        parent = list(range(n_lab + 1))
        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        for a, b in sorted({(int(a), int(b)) for a, b in zip(lab[:, :, 0].ravel(), lab[:, :, -1].ravel()) if a and b and a != b}):      # joined across the endless axis
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[max(ra, rb)] = min(ra, rb)
        lut = np.array([find(i) for i in range(n_lab + 1)], dtype=lab.dtype)
        lab = lut[lab]
        top = np.unique(lab[:, -1, :])
        open_ = np.isin(lab, top[top > 0])
        hole = (lab > 0) & ~open_
        # Only boundary cells of open_ can be the nearest open-air cell to any oil particle (bit-for-bit identical distance).
        open_b = open_ & (~np.roll(open_, 1, 0) | ~np.roll(open_, -1, 0) | ~np.roll(open_, 1, 1) | ~np.roll(open_, -1, 1) | ~np.roll(open_, 1, 2) | ~np.roll(open_, -1, 2))
        open_b[0, :, :] |= open_[0, :, :]
        open_b[-1, :, :] |= open_[-1, :, :]
        open_b[:, 0, :] |= open_[:, 0, :]
        open_b[:, -1, :] |= open_[:, -1, :]
        dist = lambda m: cKDTree(self.images(c[m], 8 * self.dp)).query(x, workers=4)[0] / self.dp if m.any() else np.full(len(x), np.inf)
        return dist(open_b), dist(hole), 1e6 * hole.sum() * (self.dp / 2) ** 3, open_, hole

    def off_walls(self, x):
        return np.minimum(np.minimum(x[:, 0], self.lx - x[:, 0]), np.minimum(x[:, 1], self.ly - x[:, 1])) / self.dp

    def nearest(self, x):
        """Distance of every oil particle to its nearest other oil particle, in spacings."""
        d, _ = cKDTree(self.images(x, 2 * self.dp)).query(x, k=2, workers=4)
        return d[:, 1] / self.dp
