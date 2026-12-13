#!/usr/bin/env python3
"""Forecast of M1-069 before any run: how deep the oil is in the stored splash states, how fast it goes in, and which share the rule would catch. LLM-built.
usage: premise.py RAW_OF_M1_065 -> premise.json   (states of both_off_4mm and both_off_2mm, case data from their records)"""
import json, pathlib, sys
import numpy as np
from scipy.spatial import cKDTree

raw, here = pathlib.Path(sys.argv[1]), pathlib.Path(__file__).resolve().parent
num = lambda x, n=3: None if x is None or not np.isfinite(x) else float(f"{x:.{n}g}")


def walls(sc, dp):
    """First wall layer (depth below 0.875 spacings): position, unit normal, depth, body (0 housing, 1 disk, 2 tank). The window is cut out."""
    size = np.array(sc["housing"]["size_m"])
    n = np.floor(size / dp * (1 + 1e-9)).astype(int)
    g = np.stack(np.meshgrid(*[np.arange(-1, k + 1) for k in n], indexing="ij"), -1).reshape(-1, 3)
    p = (g + 0.5) * dp
    to = np.clip(p, 0, n * dp) - p
    d = np.linalg.norm(to, axis=1)
    h = d > 0
    out = [(p[h], to[h] / d[h, None], d[h], np.zeros(h.sum(), int))]
    p = p[~h]
    cyl, box = sc["bodies"][0]["shape"]["cylinder"], sc["bodies"][1]["shape"]["box"]
    q = p - cyl["centre_m"]
    r = np.hypot(q[:, 0], q[:, 1])
    f = np.stack([cyl["radius_m"] - r, cyl["length_m"] / 2 - np.abs(q[:, 2])], 1)
    k = f.min(1) >= 0
    side = np.stack([q[:, 0] / np.maximum(r, 1e-12), q[:, 1] / np.maximum(r, 1e-12), 0 * r], 1)
    end = np.stack([0 * r, 0 * r, np.sign(q[:, 2])], 1)
    nn = side * (f[:, :1] - f.min(1)[:, None] < 1e-9) + end * (f[:, 1:] - f.min(1)[:, None] < 1e-9)
    out.append((p[k], (nn / np.maximum(np.linalg.norm(nn, axis=1), 1e-12)[:, None])[k], f.min(1)[k], np.ones(k.sum(), int)))
    q = p - box["centre_m"]
    f = np.stack([box["size_m"][0] / 2 - np.abs(q[:, 0]), box["size_m"][2] / 2 - np.abs(q[:, 2])], 1)
    w = sc["circulation"]["window"]
    hole = (np.abs(p[:, 1] - w["centre_m"][1]) < w["half_extents_m"][0]) & (np.abs(p[:, 2] - w["centre_m"][2]) < w["half_extents_m"][1]) & (p[:, 0] < box["centre_m"][0])
    k = (f.min(1) >= 0) & ~hole
    nn = np.stack([np.sign(q[:, 0]) * (f[:, 0] - f.min(1) < 1e-9), 0 * f[:, 0], np.sign(q[:, 2]) * (f[:, 1] - f.min(1) < 1e-9)], 1)
    out.append((p[k], (nn / np.maximum(np.linalg.norm(nn, axis=1), 1e-12)[:, None])[k], f.min(1)[k], np.full(k.sum(), 2)))
    a = [np.concatenate(v) for v in zip(*out)]
    first = a[2] < 0.875 * dp
    return [v[first] for v in a], size


def look(key):
    rec = json.loads((raw / key / "record.json").read_text())
    sc, dt = rec["case"]["scene"] if "scene" in rec["case"] else rec["case"], rec["dt_s"]
    dp, cyl, box = sc["spacing_m"], sc["bodies"][0]["shape"]["cylinder"], sc["bodies"][1]["shape"]["box"]
    om, ramp, C = sc["bodies"][0]["omega_rad_s"], sc["bodies"][0]["ramp_s"], np.array(cyl["centre_m"])
    (wp, wn, wd, wb), size = walls(sc, dp)
    lo, hi = np.array(box["centre_m"]) - np.array(box["size_m"]) / 2, np.array(box["centre_m"]) + np.array(box["size_m"]) / 2
    rows, deep = [], {k: 0.0 for k in ("disk", "tank", "housing")}
    for f in sorted((raw / key).glob("state_*.bin")):
        b = f.read_bytes()
        n, t = np.frombuffer(b, "<f8", 2)
        a = np.frombuffer(b, "<f4", offset=16).reshape(int(n), 7).astype(float)
        x, u = a[:, :3], a[:, 3:6]
        w = om * min(t / ramp, 1)
        ang = om * (t * t / (2 * ramp) if t < ramp else t - ramp / 2)
        c, s = np.cos(ang), np.sin(ang)
        rot = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
        p, nrm, vw = wp.copy(), wn.copy(), np.zeros_like(wp)
        m = wb == 1
        p[m] = (wp[m] - C) @ rot.T + C
        nrm[m] = wn[m] @ rot.T
        vw[m] = np.stack([-w * (p[m, 1] - C[1]), w * (p[m, 0] - C[0]), 0 * p[m, 0]], 1)
        r = np.hypot(x[:, 0] - C[0], x[:, 1] - C[1])
        D = dict(disk=np.minimum(cyl["radius_m"] - r, cyl["length_m"] / 2 - np.abs(x[:, 2] - C[2])), tank=np.minimum(x - lo, hi - x)[:, [0, 2]].min(1), housing=np.maximum(-x, x - size).max(1))
        for k in deep: deep[k] = max(deep[k], D[k].max() / dp)
        near = cKDTree(p).query_ball_point(x, 1.25 * dp)
        worst = np.max(np.stack(list(D.values())), 0) / dp
        for i in np.flatnonzero(worst > -0.25):
            j = np.array(near[i], int)
            if not len(j): rows.append((worst[i], np.nan, 0, 0)); continue
            rel = x[i] - p[j]
            vn = ((u[i] - vw[j]) * nrm[j]).sum(1)
            zone = (rel * nrm[j]).sum(1) < 1.5 * wd[j]
            o = np.argmin(np.linalg.norm(rel, axis=1))
            rows.append((worst[i], vn[o], zone.any(), (zone & (vn < 0)).any()))
    q = np.array(rows, float)
    out = dict(dt_s=num(dt), deepest_spacings={k: num(v) for k, v in deep.items()}, states=len(list((raw / key).glob("state_*.bin"))))
    for name, sel in (("within_a_quarter_above", q[:, 0] <= 0), ("inside", q[:, 0] > 0), ("deeper_than_half", q[:, 0] > 0.5)):
        z = q[sel]
        if not len(z): continue
        v = z[:, 1][np.isfinite(z[:, 1])]
        out[name] = dict(particles_in_all_states=len(z), closing_share=num((v < 0).mean()), speed_along_the_normal_m_s_5_50_95=[num(a) for a in np.percentile(v, [5, 50, 95])],
                         spacings_per_step_at_the_fastest_5_percent=num(-np.percentile(v, 5) * dt / dp), in_the_zone_of_the_rule=num(z[:, 2].mean()), caught_by_the_rule_now=num(z[:, 3].mean()))
    return out


res = dict(note="LLM-built forecast from the stored M1-065 states (both no-suction settings off, new order). Negative speed: into the wall.", **{k: look(k) for k in ("both_off_4mm", "both_off_2mm")})
(here / "premise.json").write_text(json.dumps(res, indent=1) + "\n")
print(json.dumps(res, indent=1))
