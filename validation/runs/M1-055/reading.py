"""M1-055 (LLM-built): the M1-047 reading of a jet (wall gap, pressure layer, wall force over 0.15-0.30 s) from a run of the M1-052 watch tool.
The 10 ms states are moved to the old plate and axis and go through the M1-041 and M1-039 code unchanged. M1-047 read the same quantities from f64 states at the same times; here they are f32."""
import sys
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / d) for d in ("M1-041", "M1-039")]
import analyse as A
import compact as C
import state as S
DX, DY, DP, H, LAYERS, NZ = 1.7, 3.6, 0.005, 0.0075, 3, 10     # as M1-052/make_cases.py
BINS = [n for n, _, _ in S.bins(DP)]


def state(f): return np.fromfile(f, "<f4")[2:].reshape(-1, 7).astype(float) - [DX, DY, 0, 0, 0, 0, 0]


def read(d):
    inc, prof, den, push = [], {n: ([], [], []) for n in BINS}, {n: [] for n in BINS}, []
    times = [k / 100 for k in range(33)]
    for t in times:
        f = d / f"state_t{t:.3f}.bin"
        if not f.exists(): break
        s = state(f)
        z = s[:, 2] < DP                                                       # the frame of M1-041: first layer, x y speed p
        a = np.column_stack([s[z, 0], s[z, 1], np.linalg.norm(s[z, 3:6], axis=1), S.C0 ** 2 * (s[z, 6] - S.RHO)])
        jet = np.abs(a[:, 1] - C.AXIS) < 0.06
        q = a[jet & (C.LX - a[:, 0] > C.NEAR) & (C.LX - a[:, 0] < C.FAR)]
        v = [len(q) * DP ** 2 / (C.FAR - C.NEAR), np.median(q[:, 2]), np.mean(q[:, 2] ** 2), q[:, 3].mean()] if len(q) else [0.0] + [np.nan] * 3
        inc.append(dict(zip(("t_s", "thickness_m", "speed_median_m_s", "speed2_mean_m2_s2", "p_mean_pa", "tail_x_m"), (t, *v, a[jet, 0].min()))))
        for n, _, p, u2 in C.profile(a, DP)[0]:
            for l, x in zip(prof[n], (t, p, u2)): l.append(x)
        if 0.15 - 1e-6 < t < 0.30 - 1e-6:
            m, w = S.State(s[:, :3], s[:, 3:6], s[:, 6], DP, H, LAYERS, NZ).measure()
            for n in BINS: den[n].append((t, m[n]["density"]))
            push.append((t, w["wall_push"] + w["wall_dissipation"]))
    text = C.history(d / "p.csv")[1].splitlines()
    h = np.array([[float(v) if v else np.nan for v in l.split(",")] for l in text[1:]])
    col = text[0].split(",")
    r = A.analyse(h[:, 0], h[:, col.index("p_c_pa")], h[:, col.index("force_clamped_N_m")], inc, prof, {}, DP)
    out = {"level": r["level"], "why_not_level": r["why"]}
    if not r["reaches_window_end"]: return out
    b = {n: A.blocks(*zip(*den[n])) for n in BINS}
    near = (b["0"] + b["1"]) / 2
    ps = r["stagnation_mb"] * A.MB
    return out | {"wall_gap": A.stat(np.log(b["far"] / near)), "density_first_two_spacings": A.stat(near), "density_40_60_mm": A.stat(b["far"]),
                  "pressure_layer": r["layer"], "wall_force_over_momentum_flux": r["force_clamped"], "head_by_spacing": r["head_by_spacing"],
                  "wall_push_within_10mm_over_stagnation": A.stat(A.blocks(*zip(*push)) / ps), "stagnation_pa": ps}


if __name__ == "__main__":
    import json
    for d in sys.argv[1:]:
        r = read(Path(d))
        print(d.rsplit("/", 1)[-1], r["level"], r["why_not_level"], {k: (round(v["mean"], 4), round(v["half_range"], 4)) for k, v in r.items() if isinstance(v, dict)}, [round(x, 3) for x in r.get("head_by_spacing", [])])
