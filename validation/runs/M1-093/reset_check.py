#!/usr/bin/env python3
"""Stored-state analysis of a two-sided density reset and Marrone et al. (2010) free-surface detection.
No GPU run. Host only. LLM-built.

Usage: reset_check.py SHIFT_DIR NOSHIFT_DIR OUT_JSON
"""
import concurrent.futures, json, pathlib, sys
import numpy as np
from scipy.spatial import cKDTree
import groups as g

LOW, HIGH, SCAN = 0.2, 0.75, 1.33


def slope_over_r(r, h):
    """-(dW/dr)/r of the Wendland C2 kernel."""
    return np.where(r < 2 * h, 21 / (16 * np.pi * h**3) * 5 / h**2 * (1 - 0.5 * r / h) ** 3, 0.0)


def pairs(x, y, reach, part=10000):
    t = cKDTree(y)
    for a in range(0, len(x), part):
        q = cKDTree(x[a:a + part]).sparse_distance_matrix(t, reach, output_type="coo_matrix")
        k = q.data > 1e-9 * reach
        yield q.row[k] + a, q.col[k], y[q.col[k]] - x[q.row[k] + a], q.data[k]


def marrone_classify(r, x, pr):
    """Marrone et al. (2010) surface particle and 2h surface region, periodic in z, walls included."""
    n = len(x)
    rho = r.rho0 + pr / (r.c0 ** 2)
    mass = r.rho0 * r.dp ** 3
    # Build periodic images of oil and walls with matching volumes
    z = np.array([0.0, 0.0, r.lz])
    reach = 2.0 * r.h
    oil_vol = mass / rho
    wall_vol = np.full(len(r.walls), r.dp ** 3)
    all_x = np.vstack([x, r.walls])
    all_v = np.concatenate([oil_vol, wall_vol])
    lo = all_x[:, 2] < reach
    hi = all_x[:, 2] > r.lz - reach
    both = np.vstack([all_x, all_x[lo] + z, all_x[hi] - z])
    vol = np.concatenate([all_v, all_v[lo], all_v[hi]])

    M, grad = np.zeros((n, 3, 3)), np.zeros((n, 3))
    for i, j, d, dist in pairs(x, both, reach):
        w = vol[j] * slope_over_r(dist, r.h)
        for a in range(3):
            grad[:, a] += np.bincount(i, w * d[:, a], minlength=n)
            for b in range(a, 3):
                M[:, a, b] += np.bincount(i, w * d[:, a] * d[:, b], minlength=n)
    for a in range(3):
        for b in range(a):
            M[:, a, b] = M[:, b, a]
    lam = np.linalg.eigvalsh(M)[:, 0]
    middle = (lam >= LOW) & (lam <= HIGH)
    normal = np.zeros((n, 3))
    if middle.any():
        normal[middle] = -np.linalg.solve(M[middle], grad[middle][..., None])[..., 0]
        nrm = np.linalg.norm(normal[middle], axis=1)[:, None]
        normal[middle] = np.where(nrm > 0, normal[middle] / np.maximum(nrm, 1e-30), 0.0)
    blocked = np.zeros(n, dtype=bool)
    H = SCAN * r.dp
    idx = np.flatnonzero(middle)
    if len(idx):
        for i, j, d, dist in pairs(x[idx], both, reach):
            m = normal[idx[i]]
            near = dist <= np.sqrt(2.0) * H
            hit = np.where(near, (d * m).sum(1) >= np.cos(np.pi / 4.0) * dist, np.linalg.norm(d - H * m, axis=1) <= H)
            blocked[idx[i[hit]]] = True
    surface = (lam < LOW) | (middle & ~blocked)
    region = surface.copy()
    if surface.any():
        sx = r.images(x[surface], reach)
        region |= cKDTree(sx).query(x, distance_upper_bound=reach * (1.0 - 1e-12), workers=4)[0] < np.inf
    return lam, surface, region


def eval_run(d):
    r = g.Run(d)
    # Walk all states to get min_open, min_hole, and find the state with largest trapped hole in 0.05-0.25 s plus calm state 1.75 s
    mino = minh = None
    best_hole = (-1.0, None)
    saved = {}
    for p in r.files:
        t, a = r.state(p)
        do, dh, v_hole, _, _ = r.air(a[:, :3])
        mino = do if mino is None else np.minimum(mino, do)
        minh = dh if minh is None else np.minimum(minh, dh)
        if 0.05 <= t <= 0.30 and v_hole > best_hole[0]:
            best_hole = (float(v_hole), (t, a.copy(), do.copy(), dh.copy(), mino.copy(), minh.copy(), float(v_hole)))
        for label, target in (("early_025", 0.25), ("calm_175", 1.75)):
            if abs(t - target) < 0.0026:
                saved[label] = (t, a.copy(), do.copy(), dh.copy(), mino.copy(), minh.copy(), float(v_hole))
    if best_hole[1] is not None:
        saved["peak_hole"] = best_hole[1]

    out = {}
    for label, (t, a, do, dh, mo, mh, v_hole) in saved.items():
        x, pr = a[:, :3], a[:, 6]
        S = r.sums(x, x)
        G = 100.0 * (np.log1p(pr / (r.rho0 * r.c0 ** 2)) - np.log(S))
        p_reset = r.rho0 * (r.c0 ** 2) * (S - 1.0)
        lam, surf_m, reg_m = marrone_classify(r, x, pr)
        offw = r.off_walls(x) >= g.OFF_WALL
        deep = (do >= g.DEEP) & offw
        clean = deep & (dh >= g.REACH)

        classes = dict(
            open_surface=(do <= g.AT_SURFACE),
            near_open_surface=(do > g.AT_SURFACE) & (do < g.OFF_WALL),
            hole_surface=(dh <= g.AT_SURFACE) & (do >= g.OFF_WALL),
            beside_hole=deep & ~clean,
            deep_folded_surf=clean & (mo <= g.AT_SURFACE),
            deep_never_surf=clean & (mo >= g.REACH) & (mh >= g.REACH),
        )
        res = dict(t=round(t, 4), hole_ml=round(v_hole, 3), classes={})
        for cname, m in classes.items():
            n = int(m.sum())
            if n == 0:
                res["classes"][cname] = dict(n=0)
                continue
            unflagged = m & ~reg_m
            res["classes"][cname] = dict(
                n=n,
                S_mean=round(float(S[m].mean()), 4),
                G_mean_pct=round(float(G[m].mean()), 2),
                p_carried_mean_pa=round(float(pr[m].mean()), 1),
                marrone_surface_pct=round(float(100.0 * surf_m[m].mean()), 1),
                marrone_region_pct=round(float(100.0 * reg_m[m].mean()), 1),
                p_reset_mean_pa=round(float(p_reset[m].mean()), 0),
                p_reset_p05_pa=round(float(np.percentile(p_reset[m], 5)), 0),
                p_reset_min_pa=round(float(p_reset[m].min()), 0),
                unflagged_n=int(unflagged.sum()),
                p_reset_if_unflagged_mean_pa=round(float(p_reset[unflagged].mean()), 0) if unflagged.any() else None,
            )
        out[label] = res
    return out


def main():
    d_shift, d_noshift, out_json = map(pathlib.Path, sys.argv[1:4])
    with concurrent.futures.ProcessPoolExecutor(max_workers=2) as ex:
        f_s = ex.submit(eval_run, d_shift)
        f_ns = ex.submit(eval_run, d_noshift)
        s_res, ns_res = f_s.result(), f_ns.result()
    doc = dict(
        note="LLM-built, not expert-reviewed. Stored-state check of Marrone et al. (2010) free-surface detector (arXiv 2611.41376 eqs. 19-22, constants lambda_lo=0.2, lambda_hi=0.75, H=1.33 dp) and a two-sided density reset p_reset = rho0 * c0^2 * (S - 1). No run.",
        shift=s_res,
        noshift=ns_res,
    )
    out_json.write_text(json.dumps(doc, indent=1) + "\n")
    print(json.dumps(doc, indent=1))


if __name__ == "__main__":
    main()
