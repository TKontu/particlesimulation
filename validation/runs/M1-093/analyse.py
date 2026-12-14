#!/usr/bin/env python3
"""Analyse M1-093 shift and noshift runs. Host only. LLM-built.

Usage: analyse.py SHIFT_DIR NOSHIFT_DIR OUT_DIR
Writes OUT_DIR/summary.json and OUT_DIR/series.csv.
"""
import concurrent.futures, csv, json, math, pathlib, sys
import numpy as np
import groups as g

EARLY = (0.20, 0.50)
LATE = (1.50, 2.00)
CHANCE_TIMES = (0.25, 0.35, 0.45, 1.50, 1.75, 2.00)


def block_err(vals):
    """Half-range of 3 equal sub-blocks, floored at 0.25 pp."""
    v = np.asarray([x for x in vals if x is not None and np.isfinite(x)], dtype=float)
    if len(v) < 3:
        return float("nan")
    chunks = np.array_split(v, 3)
    means = [float(c.mean()) for c in chunks]
    return max(0.25, 0.5 * (max(means) - min(means)))


def chance_check(r, x, p, mask, seed):
    """Kernel-sum gap at 2000 random points shifted +-0.5 dp around particles in `mask`."""
    idx = np.flatnonzero(mask)
    if len(idx) == 0:
        return None
    rng = np.random.default_rng(seed)
    pick = rng.choice(idx, size=2000, replace=True)
    pts = x[pick] + rng.uniform(-0.5 * r.dp, 0.5 * r.dp, size=(2000, 3))
    pts[:, 0] = np.clip(pts[:, 0], 0.5 * r.dp, r.lx - 0.5 * r.dp)
    pts[:, 1] = np.clip(pts[:, 1], 0.5 * r.dp, r.ly - 0.5 * r.dp)
    pts[:, 2] %= r.lz
    S = r.sums(pts, x)
    rho_bar = 1.0 + float(p[mask].mean()) / (r.rho0 * r.c0 ** 2)
    return float(100.0 * (math.log(rho_bar) - math.log(float(S.mean()))))


def read_run(name, d):
    r = g.Run(d)
    rec = json.loads((pathlib.Path(d) / "record.json").read_text())
    mino = minh = old = None
    rows = []
    chance = {}
    max_jump = 0.0
    for k, p in enumerate(r.files):
        t, a = r.state(p)
        x, u, pr = a[:, :3], a[:, 3:6], a[:, 6]
        if old is not None:
            dx = x - old[1][:, :3]
            dx[:, 2] -= r.lz * np.round(dx[:, 2] / r.lz)
            me = float((np.linalg.norm(dx - (t - old[0]) * (u + old[1][:, 3:6]) / 2, axis=1) / r.dp).max())
            max_jump = max(max_jump, me)
        old = (t, a)
        do, dh, v_hole, _, _ = r.air(x)
        S = r.sums(x, x)
        nn = r.nearest(x)
        G = 100.0 * (np.log1p(pr / (r.rho0 * r.c0 ** 2)) - np.log(S))
        mino = do if mino is None else np.minimum(mino, do)
        minh = dh if minh is None else np.minimum(minh, dh)
        deep = (do >= g.DEEP) & (r.off_walls(x) >= g.OFF_WALL)
        clean = deep & (dh >= g.REACH)
        beside = deep & ~clean
        sf = clean & (mino <= g.AT_SURFACE)
        nv = clean & (mino >= g.REACH) & (minh >= g.REACH)
        md = clean & ~sf & ~nv
        clump = nn < 0.5
        spd = np.linalg.norm(u, axis=1)

        def stat(m):
            n = int(m.sum())
            if n == 0:
                return n, None, None, None
            return n, float(G[m].mean()), float(np.median(G[m])), float(100.0 * clump[m].mean())

        sn, sg, sgm, sc = stat(sf)
        nn_, ng, ngm, nc = stat(nv)
        mn, mg, _, _ = stat(md)
        cn, cg, _, cc = stat(clean)
        hn, hg, _, _ = stat(beside)

        rows.append(dict(
            run=name, t=t,
            surf_n=sn, surf_G=sg, surf_G_med=sgm, surf_clump=sc,
            never_n=nn_, never_G=ng, never_G_med=ngm, never_clump=nc,
            mid_n=mn, mid_G=mg,
            clean_n=cn, clean_G=cg, clean_clump=cc,
            hole_n=hn, hole_G=hg, hole_ml=float(v_hole),
            rms_u=float(np.sqrt((spd ** 2).mean())), max_u=float(spd.max()),
            median_nn_clean=float(np.median(nn[clean])) if cn else None,
        ))
        for ct in CHANCE_TIMES:
            if abs(t - ct) < 0.0026:
                sc_g = chance_check(r, x, pr, sf, 9300 + k) if sn else None
                nc_g = chance_check(r, x, pr, nv, 9700 + k) if nn_ else None
                chance[f"{ct:.2f}s"] = dict(
                    t=round(t, 4),
                    surf_particle_G=round(sg, 3) if sg is not None else None,
                    surf_chance_G=round(sc_g, 3) if sc_g is not None else None,
                    never_particle_G=round(ng, 3) if ng is not None else None,
                    never_chance_G=round(nc_g, 3) if nc_g is not None else None,
                    delta_particle=round(sg - ng, 3) if (sg is not None and ng is not None) else None,
                    delta_chance=round(sc_g - nc_g, 3) if (sc_g is not None and nc_g is not None) else None,
                )
    meta = dict(
        oil=rec["oil"], walls=rec["walls"], dt_s=rec["dt_s"],
        steps=rec["steps"], steps_done=rec["steps_done"],
        end_time_s=rec["end_time_s"], stopped=rec["stopped"],
        elapsed_s=rec["elapsed_s"], device_h=rec["elapsed_s"] / 3600.0,
        code=rec["code"], particle_shifting=rec["case"]["wcsph"]["particle_shifting"],
        max_id_residual_spacings=max_jump,
    )
    return meta, rows, chance


def window_stats(rows, t0, t1):
    w = [r for r in rows if t0 - 1e-6 <= r["t"] <= t1 + 1e-6]
    if not w:
        return dict(states=0)

    def agg(key):
        vals = [r[key] for r in w if r[key] is not None]
        return (float(np.mean(vals)) if vals else None), block_err(vals)

    sg, se = agg("surf_G")
    ng, ne = agg("never_G")
    mg, me = agg("mid_G")
    cg, ce = agg("clean_G")
    hg, _ = agg("hole_G")
    df = (sg - ng) if (sg is not None and ng is not None) else None
    df_thr = max(0.5, 2.0 * math.hypot(se, ne)) if (np.isfinite(se) and np.isfinite(ne)) else None
    return dict(
        states=len(w), from_s=w[0]["t"], to_s=w[-1]["t"],
        surf_n_min=min(r["surf_n"] for r in w), surf_n_mean=float(np.mean([r["surf_n"] for r in w])),
        surf_G=sg, surf_G_err=se,
        never_n_min=min(r["never_n"] for r in w), never_n_mean=float(np.mean([r["never_n"] for r in w])),
        never_G=ng, never_G_err=ne,
        mid_G=mg, mid_G_err=me,
        clean_G=cg, clean_G_err=ce,
        hole_n_mean=float(np.mean([r["hole_n"] for r in w])),
        hole_ml_mean=float(np.mean([r["hole_ml"] for r in w])),
        hole_ml_max=float(max(r["hole_ml"] for r in w)),
        hole_G=hg,
        delta_fold=df, delta_fold_threshold=df_thr,
        clump_clean_max=float(max(r["clean_clump"] or 0.0 for r in w)),
        clump_surf_max=float(max(r["surf_clump"] or 0.0 for r in w)),
        clump_never_max=float(max(r["never_clump"] or 0.0 for r in w)),
        rms_u_mean=float(np.mean([r["rms_u"] for r in w])),
        max_u_mean=float(np.mean([r["max_u"] for r in w])),
        median_nn_clean_mean=float(np.mean([r["median_nn_clean"] for r in w if r["median_nn_clean"] is not None])),
    )


def decide(meta_ns, win_s, win_ns, chance_ns):
    if meta_ns["stopped"] is not None and meta_ns["end_time_s"] < 1.0:
        return "cannot be told", "noshift stopped before 1.0 s"
    for tag in ("early", "late"):
        if win_ns[tag]["surf_n_min"] < 50 or win_ns[tag]["never_n_min"] < 50:
            return "cannot be told", f"fewer than 50 particles in {tag} window"
    wl, we = win_ns["late"], win_ns["early"]
    clump_bad = wl["clump_clean_max"] > 5.0 and abs(wl["clump_surf_max"] - wl["clump_never_max"]) > 2.0
    if clump_bad:
        # Cross-check with chance points in late window
        late_dc = [v["delta_chance"] for k, v in chance_ns.items() if v["t"] >= LATE[0] and v["delta_chance"] is not None]
        if not late_dc or (np.mean(late_dc) * wl["delta_fold"] <= 0):
            return "cannot be told", "clumping > 5% with > 2 pp group difference and chance-point disagreement"
    ds_late = win_s["late"]["never_G"] - wl["never_G"]
    df_early, thr_early = we["delta_fold"], we["delta_fold_threshold"]
    df_late, thr_late = wl["delta_fold"], wl["delta_fold_threshold"]
    counts_early = df_early >= thr_early
    counts_late = df_late >= thr_late
    if counts_late and (df_late >= 2.0 or (ds_late > 0 and df_late >= 0.5 * ds_late)):
        return "exists, large", f"noshift late Delta_fold = {df_late:.2f} pp (>= {thr_late:.2f} pp, shifting Delta_shift = {ds_late:.2f} pp)"
    if counts_late:
        return "exists, small", f"noshift late Delta_fold = {df_late:.2f} pp (>= {thr_late:.2f} pp, < 2.0 pp and < 50% of shifting {ds_late:.2f} pp)"
    if counts_early and (not counts_late or df_late < 0.25 * df_early):
        return "exists early, fades", f"noshift early Delta_fold = {df_early:.2f} pp, late = {df_late:.2f} pp"
    return "not seen", f"noshift Delta_fold below threshold in early ({df_early:.2f} < {thr_early:.2f}) and late ({df_late:.2f} < {thr_late:.2f})"


def r4(v):
    if isinstance(v, float):
        return None if not np.isfinite(v) else float(f"{v:.4g}")
    if isinstance(v, dict):
        return {k: r4(x) for k, x in v.items()}
    if isinstance(v, list):
        return [r4(x) for x in v]
    return v


def main():
    d_shift, d_noshift, out_dir = map(pathlib.Path, sys.argv[1:4])
    out_dir.mkdir(parents=True, exist_ok=True)
    with concurrent.futures.ProcessPoolExecutor(max_workers=2) as ex:
        f_s = ex.submit(read_run, "shift", d_shift)
        f_ns = ex.submit(read_run, "noshift", d_noshift)
        m_s, rows_s, ch_s = f_s.result()
        m_ns, rows_ns, ch_ns = f_ns.result()

    win_s = dict(early=window_stats(rows_s, *EARLY), late=window_stats(rows_s, *LATE))
    win_ns = dict(early=window_stats(rows_ns, *EARLY), late=window_stats(rows_ns, *LATE))

    comp = {}
    for tag in ("early", "late"):
        if win_s[tag].get("states", 0) == 0 or win_ns[tag].get("states", 0) == 0:
            comp[tag] = dict(states_missing=True)
            continue
        ds_never = win_s[tag]["never_G"] - win_ns[tag]["never_G"]
        ds_never_thr = max(0.5, 2.0 * math.hypot(win_s[tag]["never_G_err"], win_ns[tag]["never_G_err"]))
        ds_clean = win_s[tag]["clean_G"] - win_ns[tag]["clean_G"]
        ds_clean_thr = max(0.5, 2.0 * math.hypot(win_s[tag]["clean_G_err"], win_ns[tag]["clean_G_err"]))
        comp[tag] = dict(
            delta_shift_never=ds_never, delta_shift_never_threshold=ds_never_thr,
            delta_shift_clean=ds_clean, delta_shift_clean_threshold=ds_clean_thr,
            delta_fold_noshift=win_ns[tag]["delta_fold"],
            delta_fold_shift=win_s[tag]["delta_fold"],
            ratio_fold_to_shift_never=(win_ns[tag]["delta_fold"] / ds_never) if abs(ds_never) > 1e-9 else None,
        )
    fade_ns = (win_ns["late"]["delta_fold"] / win_ns["early"]["delta_fold"]
               if win_ns["late"].get("states", 0) and win_ns["early"].get("states", 0) and abs(win_ns["early"]["delta_fold"]) > 1e-9 else None)
    fade_s = (win_s["late"]["delta_fold"] / win_s["early"]["delta_fold"]
              if win_s["late"].get("states", 0) and win_s["early"].get("states", 0) and abs(win_s["early"]["delta_fold"]) > 1e-9 else None)
    verdict, reason = decide(m_ns, win_s, win_ns, ch_ns)

    summary = r4(dict(
        note="LLM-built, not expert-reviewed. Gap G = 100*(ln(rho/rho0) - ln(S)) in percent; positive means oil is thinner than carried density says.",
        verdict=verdict,
        verdict_reason=reason,
        fade_ratio_noshift=fade_ns,
        fade_ratio_shift=fade_s,
        comparison=comp,
        runs=dict(shift=m_s, noshift=m_ns),
        windows=dict(shift=win_s, noshift=win_ns),
        chance_point_check=dict(shift=ch_s, noshift=ch_ns),
    ))
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")

    cols = ["run", "t", "surf_n", "surf_G", "never_n", "never_G", "mid_n", "mid_G",
            "clean_n", "clean_G", "hole_n", "hole_G", "hole_ml",
            "clean_clump", "surf_clump", "never_clump", "rms_u", "max_u"]
    with (out_dir / "series.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for row in rows_s + rows_ns:
            w.writerow(["" if row[c] is None else (f"{row[c]:.4g}" if isinstance(row[c], float) else row[c]) for c in cols])

    print(f"verdict: {verdict} ({reason})")
    print(json.dumps(summary["comparison"], indent=1))


if __name__ == "__main__":
    main()
