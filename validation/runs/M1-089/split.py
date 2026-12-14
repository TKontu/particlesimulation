"""Splits the oil missing from the fixed bath region (RULES.md, part B). LLM-built.
Places are counted on the start lattice, in columns of 4 x 4 spacings and rows one spacing high. A cell is filled when it holds at least half of its starting oil."""
import pathlib, sys
import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "M1-064"))
import forecast as F

BLOCK = 4


class Split:
    def __init__(self, x0, dp, centre):
        """x0: places at the start, on the lattice; centre: that of the disk."""
        self.dp, self.centre = dp, np.array(centre)
        self.shape = (int(np.ceil(0.394 / dp / BLOCK)) + 1, round(0.06 / dp) + 6, int(np.ceil(0.104 / dp / BLOCK)) + 1)
        self.avail = self.count(x0)
        self.sites = self.count(x0[self.region(x0)])
        self.n0 = int(self.sites.sum())
        # The region cuts through the start lattice. Once the lattice is gone the count goes to volume / spacing^3 without any oil leaving: the edge.
        q = np.random.default_rng(0).random((4_000_000, 3)) * [0.394, 0.06, 0.104]
        self.edge = 1 - self.region(q).mean() * 0.394 * 0.06 * 0.104 / dp**3 / self.n0

    def region(self, x):
        F.C = self.centre
        return F.places(np.column_stack([x, np.zeros((len(x), 4))]), self.dp)["bath"]

    def count(self, x):
        k = np.floor(x / self.dp / [BLOCK, 1, BLOCK] + 1e-6).astype(int)
        k = k[((k >= 0) & (k < self.shape)).all(1)]
        return np.bincount(np.ravel_multi_index(k.T, self.shape), minlength=int(np.prod(self.shape))).reshape(self.shape)

    def __call__(self, x):
        """Shares of the oil that was in the region at the start."""
        now, there = self.count(x), self.avail > 0
        wet = there & (now >= 0.5 * self.avail)
        rows = round(0.06 / self.dp)
        # from the top of the region downwards: empty until the first filled cell with a filled (or no) cell below it
        open_, air = np.ones(wet[:, 0].shape, bool), np.zeros_like(wet)
        for j in range(rows - 1, -1, -1):
            below = wet[:, j - 1] | ~there[:, j - 1] if j else True
            open_ &= ~(wet[:, j] & below)
            air[:, j] = open_
        holes = there & ~wet & ~air
        under = wet & ~air
        pad = np.pad(under | ~there, 2, constant_values=True)                             # walls do not count as a surface
        deep = under & (self.avail == BLOCK**2) & (self.sites > 0)
        for ax, steps in ((0, (-1, 1)), (1, (-2, -1, 1, 2)), (2, (-1, 1))):
            for s in steps:
                deep &= np.roll(pad, s, ax)[2:-2, 2:-2, 2:-2]
        density = now[deep].sum() / self.avail[deep].sum()
        n = int(self.region(x).sum())
        part = lambda m: float(self.sites[m].sum() / self.n0)
        left = (np.arange(self.shape[0]) + 0.5) * BLOCK * self.dp < self.centre[0]
        out = dict(loss=1 - n / self.n0, edge=float(self.edge), surface=part(air), surface_entry_side=part(air & left[:, None, None]), holes=part(holes), spread=float(part(under) * (1 - density)), density=float(density), deep_share=part(deep))
        out["rest"] = out["loss"] - out["edge"] - out["surface"] - out["holes"] - out["spread"]
        return out
