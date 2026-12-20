#!/usr/bin/env python3
"""A small made-up state before and after reorder_state.py, for the host test of cell_order.rs (R26/A61, LLM-built, not expert-reviewed).

usage: python3 small_state.py > small_state.json      test_cell_order.py checks that the file is what this prints.
40 slots in a grid of 3 x 2 x 2 cells: 30 particles, 8 slots on the free stack, and 2 whose particle was taken out for its speed."""
import json, pathlib, sys, types

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "order_test"))
import reorder_state as r
from order_threshold import seen

N, DIMS = 40, [3, 2, 2]


def state():
    q = np.random.default_rng(61)
    removed = np.zeros(N, "<u4")
    empty = q.permutation(N)[:10]
    removed[empty] = 1
    pos = np.round(q.random((3, N)) * np.array(DIMS)[:, None], 3)
    pos[:, 5] = [-0.2, 2.5, 0.5]                                                             # outside the grid: the border cell takes it
    pos[0, empty] = 100.0 + empty
    s = types.SimpleNamespace(n=N, top=8, sums=2, grid=dict(origin=[0.0] * 3, cell=1.0, dims=DIMS))
    s.a = {k: v.astype("<f8").view("<u8") for k, v in zip("xyz", pos)}
    s.a |= {k: (np.arange(N) + 0.25 + 100 * m).astype("<f8").view("<u8") for m, k in enumerate(["vx", "vy", "vz", "rho"], 1)}
    live = np.flatnonzero(removed == 0)
    s.a |= dict(removed=removed, ids=(1000 + q.permutation(N)).astype("<u8"), free_stack=np.concatenate([empty[:8], np.zeros(N - 8)]).astype("<u4"),
                first_over=np.array([live[-3], 12], "<u4"))
    s.host = [np.concatenate([[0.5, 0.5], q.integers(0, 4, N)]).astype("<f8").view("<u8"), None]
    return s


def as_lists(s):
    out = {k: (v.view("<f8") if k in r.FLUID else v).tolist() for k, v in s.a.items()}
    return out | {"guard_uses": s.uses().tolist()}


def fixture():
    s = state()
    s.uses = lambda: s.host[0][2:].view("<f8").astype(int)
    before, near = as_lists(s), seen(s)
    src = r.order(s)
    r.apply(s, src)
    return {"grid_dims": DIMS, "free_slots": s.top, "taken_from": src.tolist(), "order_seen": {"before": near, "after": seen(s)}, "before": before, "after": as_lists(s)}


def text():
    f = fixture()
    row = lambda d: ",\n  ".join(f"{json.dumps(k)}: {json.dumps(v)}" for k, v in d.items())
    return "{" + f'"grid_dims": {f["grid_dims"]}, "free_slots": {f["free_slots"]},\n "taken_from": {f["taken_from"]},\n "order_seen": {json.dumps(f["order_seen"])},\n "before": {{\n  {row(f["before"])}}},\n "after": {{\n  {row(f["after"])}}}' + "}\n"


if __name__ == "__main__":
    print(text(), end="")
