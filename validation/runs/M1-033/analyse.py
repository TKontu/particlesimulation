#!/usr/bin/env python3
"""Analysis of M1-033 by the rules in RULES.md.

  analyse.py --self-test          synthetic histories with a known answer
  analyse.py RAW_DIR              RAW_DIR/<case>.json records -> summary.json, histories/<case>.csv, cd.png
"""
import json, math, pathlib, sys
import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
A, W, G = 0.020, 0.100, 9.81
HI, MID, LO = 10 * A, 8 * A, 6 * A      # head band of the fit; MID: least coverage that gives a Cd
BANDS = 4                               # equal head sub-bands for the constancy test
REFERENCE = 0.616                       # free-streamline theory at a/W = 0.2 (plot only)
PASS, CONST_TOL, EMIT_TOL = (0.60, 0.63), 0.05, 0.01
EMIT_WINDOW = (0.3, 1.3)


def cd_from_slope(s):
    """Tank speed V = k sqrt(2 g h), so d(sqrt h)/dt = -k sqrt(g/2). Q = Cd a sqrt(2 (g + |dV/dt|) h + V^2), |dV/dt| = k^2 g."""
    k = -s / math.sqrt(G / 2)
    return (W / A) * k / math.sqrt(1 + 2 * k * k)


def fit(t, h):
    """Cd from a straight line through sqrt(h)(t), and the rms residual in mm of head."""
    r = np.sqrt(h)
    s, b = np.polyfit(t, r, 1)
    return cd_from_slope(s), 1e3 * float(np.sqrt(np.mean(((s * t + b) ** 2 - h) ** 2)))


def drain(t, h):
    """Fitted Cd over the head band, Cd per sub-band, verdicts. No Cd when the head does not reach 8 a."""
    if h[-1] > MID:
        return dict(cd=None, reason=f"head at the end {h[-1]:.4f} m, above 8 a")
    first = int(np.argmax(h <= HI))
    below = np.nonzero(h < LO)[0]
    last = int(below[0]) if len(below) else len(h)
    tt, hh = t[first:last], h[first:last]
    cd, rms = fit(tt, hh)
    edges = np.linspace(HI, LO, BANDS + 1)
    sub = []
    for top, bot in zip(edges[:-1], edges[1:]):
        if h[-1] > bot:
            break                       # only bands the head crossed completely
        m = (hh <= top) & (hh >= bot)
        sub.append(dict(head_over_a=[round(top / A, 6), round(bot / A, 6)], cd=fit(tt[m], hh[m])[0]))
    v = [s["cd"] for s in sub]
    spread = (max(v) - min(v)) / cd
    full = len(below) > 0
    const = bool(full and spread <= CONST_TOL)
    return dict(cd=cd, rms_head_mm=rms, samples=len(tt), window_s=[float(tt[0]), float(tt[-1])], full_band=full, sub_bands=sub,
                spread_over_cd=spread, constant=const, in_range=bool(PASS[0] <= cd <= PASS[1]), passed=bool(const and PASS[0] <= cd <= PASS[1]))


def emitter(rows, vp, q):
    """Flow through the plane under each gauge (emitted - change of the count above it) and through the sink."""
    r = rows[(rows[:, 0] >= EMIT_WINDOW[0]) & (rows[:, 0] <= EMIT_WINDOW[1] + 1e-9)]
    d = r[-1] - r[0]
    flows = {"plane_20mm": d[2] - d[4], "plane_floor": d[2] - d[5], "sink": d[3]}
    out = {k: float(v * vp / d[0] / q - 1) for k, v in flows.items()}
    return dict(relative_error=out, window_s=[float(r[0, 0]), float(r[-1, 0])], passed=all(abs(v) <= EMIT_TOL for v in out.values()))


def self_test():
    def hist(cd, t_end=0.6, t0=0.02, noise=0.0):
        t = np.linspace(0, t_end, 400)
        c = cd if callable(cd) else (lambda h: cd)
        h, out = 0.24, []
        for i, ti in enumerate(t):
            out.append(h)
            n = 200
            for _ in range(n):
                k = c(h) * A / W
                q = k / math.sqrt(1 - 2 * k * k) * math.sqrt(2 * G * h) * min(1, ti / t0)
                h -= q * (t[1] - t[0]) / n
        rng = np.random.default_rng(1)
        return t, np.array(out) + noise * rng.standard_normal(len(t))
    for cd, ok in ((0.611, True), (0.58, False), (0.65, False)):
        d = json.loads(json.dumps(drain(*hist(cd, noise=2e-5))))
        assert abs(d["cd"] / cd - 1) < 2e-3 and d["passed"] == ok and d["constant"], d
    d = drain(*hist(lambda h: 0.615 + 1.0 * (h - 0.16)))        # mean in range, 10 % drift
    assert d["in_range"] and not d["constant"] and not d["passed"], d
    d = drain(*hist(0.45))                                      # slow drain: Cd, but the band is not complete
    assert abs(d["cd"] / 0.45 - 1) < 2e-3 and not d["full_band"] and not d["passed"], d
    assert drain(*hist(0.1))["cd"] is None
    t = np.linspace(0, 1.3, 1301)
    vp, q = 8e-9, 2e-4
    e = np.floor(q * t / vp)
    lag = lambda s, loss: np.floor(np.maximum(0, q * (t - s) / vp) * (1 - loss))
    for loss, ok in ((0.0, True), (0.02, False)):
        rows = np.stack([t, e - lag(.09, loss), e, lag(.09, loss), e - lag(.06, loss), e - lag(.07, loss)], 1)
        assert emitter(rows, vp, q)["passed"] == ok
    print("self-test ok")


def load(path):
    rec = json.loads(path.read_text())
    d = rec["tank_drain"]
    return rec, d, np.array(d["samples"], dtype=float)


def main(raw):
    raw = pathlib.Path(raw)
    out = dict(rules="validation/runs/M1-033/RULES.md", drain={}, emitter={})
    (HERE / "histories").mkdir(exist_ok=True)
    curves = {}
    for case in sorted((HERE / "cases").glob("*.json")):
        name, path = case.stem, raw / f"{case.stem}.json"
        group = "emitter" if name.startswith("emitter") else "drain"
        if not path.exists():
            out[group][name] = dict(status="no record")
            continue
        rec, d, s = load(path)
        assert rec["case"] == json.loads(case.read_text())["tank_drain"] | {"wcsph": rec["case"]["wcsph"]}, f"{name}: other case"
        want = json.loads(case.read_text())["tank_drain"]["wcsph"]
        assert all(rec["case"]["wcsph"][k] == v for k, v in want.items()), f"{name}: other scheme"
        vp, lz = d["particle_volume_m3"], rec["case"]["tank_size_m"][2]
        ok = d["ledger"]["closes_every_step"] and d["acceptance"]["pass"] and d["steps"] == d["derived"]["steps"]
        res = dict(status="completed" if ok else "integrity failed", revision=rec["code_revision"], device=rec["device"]["name"],
                   spacing_mm=1e3 * rec["case"]["spacing_m"], precision=rec["case"]["wcsph"]["precision"], steps=d["steps"],
                   ledger_steps_checked=d["ledger"]["steps_checked"], ledger_max_residual_particles=d["ledger"]["max_abs_residual_particles"],
                   slots=d["pool_capacity"], walls=d["wall_particles"], peak_memory_mb=d["device_memory"]["peak_used_bytes"] / 1e6,
                   wall_time_s=d["wall_time_s"], max_speed_m_s=d["stability"]["max_speed_over_run_m_s"])
        if group == "emitter":
            if ok:
                res.update(emitter(s, vp, d["supply_m3_s"]))
            rows, head = s, "t_s,active,emitted,drained,above_20mm,above_floor"
        else:
            h = s[:, 4] * vp / (W * lz)
            res["head_end_over_a"] = float(h[-1] / A)
            if ok:
                res.update(drain(s[:, 0], h))
                curves[name] = (s[:, 0], h, res)
            rows, head = s, "t_s,active,emitted,drained,in_tank"
        np.savetxt(HERE / "histories" / f"{name}.csv", rows[:: max(1, len(rows) // 450)], fmt=["%.6f"] + ["%d"] * (rows.shape[1] - 1),
                   delimiter=",", header=head, comments="")
        out[group][name] = res
    (HERE / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
    plot(out, curves)


def plot(out, curves):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, (p, q) = plt.subplots(1, 2, figsize=(10, 4.2), layout="constrained")
    main_runs = [(int(k[7:9]), v[2]) for k, v in curves.items() if k.count("_") == 1 and v[2].get("cd")]
    for ax in (p, q):
        ax.axhspan(*PASS, color="0.88", zorder=0)
        ax.axhline(REFERENCE, color="0.35", lw=1, ls="--")
        ax.grid(alpha=0.25)
        ax.spines[["top", "right"]].set_visible(False)
        ax.set_ylabel("Cd")
    p.plot([n for n, _ in main_runs], [r["cd"] for _, r in main_runs], "o-", color="#2a6fbb", label="fitted Cd")
    for n, r in main_runs:
        p.annotate(f"{r['cd']:.3f}", (n, r["cd"]), textcoords="offset points", xytext=(6, 7), fontsize=9)
    p.set_xscale("log")
    p.set_xticks([5, 10, 20, 40], ["5", "10", "20", "40"])
    p.minorticks_off()
    p.set_xlim(4, 52)
    p.set_xlabel("particles across the slot")
    p.set_title("Cd against resolution", fontsize=11)
    for (n, r), c in zip(main_runs, ("#9ecae8", "#5a9bd4", "#2a6fbb", "#123f75")):
        x = [sum(s["head_over_a"]) / 2 for s in r["sub_bands"]]
        q.plot(x, [s["cd"] for s in r["sub_bands"]], "o-", color=c, label=f"{n} across")
    q.set_xlabel("head / slot width (falls to the right)")
    q.invert_xaxis()
    q.set_title("Cd as the head falls", fontsize=11)
    for ax in (p, q):
        lo, hi = ax.get_ylim()
        ax.set_ylim(min(lo, 0.55), max(hi, 0.66))
    if main_runs:
        q.legend(frameon=False, fontsize=9)
    p.text(4.1, 0.6305, "pass range 0.60-0.63; dashed: theory 0.616", fontsize=8, color="0.3")
    fig.savefig(HERE / "cd.png", dpi=130, metadata={"Software": None})


if __name__ == "__main__":
    self_test() if sys.argv[1:] == ["--self-test"] else main(sys.argv[1])
