#!/usr/bin/env python3
"""Added after the first variant was seen; no role in the words of RULES.md. Is the oil that is thin at the end made thin on the way, or was it thin before and only carried in?
follow.py WALLS.bin OUT.json NAME=START_FILE,END_FILE ...   (pair_*.bin: its first half; full.state_*.bin of the library) LLM-built.

G = ln(carried density / rest) - ln(kernel sum over rest) of a particle. The growth of the mean G of a place = change of G of the oil that is there at the end (made on the way)
+ G at the start of that oil minus G at the start of the oil that was there then (carried in). The second part is split by where the oil was: near a free surface (kernel sum of its place below 0.9,
which is right there and no fault), by the dipped disk, or elsewhere in the bath."""
import json, pathlib, struct, sys
import numpy as np
import budget as B


def load(p):
    """All slots: x y z u v w rho, taken-out, time."""
    b = pathlib.Path(p).read_bytes()
    if "pair_" in p:
        n, _, t, _ = np.frombuffer(b, "<f8", 4)
        return np.frombuffer(b, "<f8", 7 * int(n), 32).reshape(7, -1).T, np.frombuffer(b, "<u4", int(n), 32 + 56 * int(n)), t
    k = struct.unpack("<Q", b[12:20])[0]
    t, at, a = json.loads(b[20:20 + k])["time_s"], 20 + k, []
    for q in range(8):
        size, n = struct.unpack("<IQ", b[at:at + 12])
        a.append(np.frombuffer(b, "<f8" if size == 8 else "<u4", n, at + 12))
        at += 12 + size * n
    return np.column_stack(a[:7]), a[7], t


def gaps(a, off, t, w):
    on, S = np.flatnonzero(off == 0), np.full(len(a), np.nan)
    X = np.vstack([a[on, :3], B.turned(w, t)[0]])
    S[on] = B.sums(a[on, :3], X, *B.sort(X), B.LO, B.DIM)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.log(a[:, 6] / B.RHO0) - np.log(S), S


def one(files, w):
    (a, ra, ta), (b, rb, tb) = map(load, files.split(","))
    (Ga, Sa), (Gb, _) = gaps(a, ra, ta, w), gaps(b, rb, tb, w)
    A, Z = B.places(a[:, :3]), B.places(b[:, :3])
    on = (ra == 0) & (rb == 0)
    surface = Sa < 0.9
    disk = np.hypot(np.maximum(np.hypot(a[:, 0] - B.D.F.C[0], a[:, 1] - B.D.F.C[1]) - B.D.F.RAD, 0), np.maximum(np.abs(a[:, 2] - B.D.F.C[2]) - B.D.F.WID / 2, 0)) < 10 * B.DP
    out, per = dict(from_s=ta, to_s=tb), 1 / (tb - ta)
    for s in ("between", "deep", "deep_rim", "deep_floor", "deep_far", "under", "behind"):
        was, now = A[s] & (ra == 0), Z[s] & on
        g0, n = 100 * Ga[was].mean(), int(now.sum())
        grown, made = 100 * Gb[now].mean() - g0, 100 * (Gb - Ga)[now].mean()
        stayed = now & A[s]
        new = now & ~A[s]
        part = {}
        for name, m in (("near_a_free_surface", new & surface), ("by_the_disk", new & disk & ~surface), ("elsewhere_in_the_bath", new & ~disk & ~surface)):
            part[name] = dict(share_of_the_oil=float(m.sum() / n), G_start=float(100 * Ga[m].mean()) if m.any() else None, G_end=float(100 * Gb[m].mean()) if m.any() else None)
        out[s] = dict(G_start=g0, G_end=g0 + grown, growth_per_s=grown * per, made_on_the_way_per_s=made * per, carried_in_per_s=(grown - made) * per, stayed_share=float(stayed.sum() / n), stayed_change_per_s=float(100 * (Gb - Ga)[stayed].mean() * per), came_from=part)
    m = on & Z["all_low"] & ~surface
    out["all_oil_below_50_mm_not_from_a_surface"] = dict(change_per_s=float(100 * (Gb - Ga)[m].mean() * per), n=int(m.sum()))
    return out


if __name__ == "__main__":
    w = np.fromfile(sys.argv[1], "<f8").reshape(-1, 8)
    doc = {}
    for q in sys.argv[3:]:
        name, files = q.split("=")
        doc[name] = r = one(files, w)
        print(name, round(r["from_s"], 4), round(r["to_s"], 4), r["all_oil_below_50_mm_not_from_a_surface"])
        for s in ("between", "deep", "deep_rim", "deep_far"):
            v = r[s]
            print("  ", s, {k: round(x, 2) for k, x in v.items() if isinstance(x, float)}, {k: {i: None if j is None else round(j, 3) for i, j in x.items()} for k, x in v["came_from"].items()})
    r4 = lambda v: float(f"{v:.4g}") if isinstance(v, float) else {k: r4(x) for k, x in v.items()} if isinstance(v, dict) else v
    pathlib.Path(sys.argv[2]).write_text(json.dumps(r4(dict(note="LLM-built. Added after the first variant was seen, no role in the words of RULES.md. Percent, percent per second.", runs=doc)), indent=1) + "\n")
