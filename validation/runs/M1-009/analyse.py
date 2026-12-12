#!/usr/bin/env python3
"""M1-009 analysis (LLM-built). Implements PROTOCOL.md.
usage: analyse.py <records_dir> <out.json>   |   analyse.py --self-test
records_dir holds <dp1|dp075>_fill<19|27>_m<1|2|3>.json and .csv; a log without json/csv is a stopped run, no log a run not made."""
import csv, json, math, os, sys
import numpy as np
from scipy import stats
from scipy.optimize import curve_fit

T, T0, NREV = 2 * math.pi / 25, 0.1, 24
SPACINGS, FILLS, MEMBERS, EXCLUDE = ("dp1", "dp075"), ("19", "27"), (1, 2, 3), (2, 4, 6, 8, 10, 12, 14)

def autocorr(x):
    x = np.asarray(x) - np.mean(x); n = len(x); v = float(x @ x)
    if v == 0: return 0.0
    r1 = float(x[1:] @ x[:-1]) / v
    return min(max(r1 + (1 + 3 * r1) / n, 0.0), 0.8)

def mean_ci(c):
    """c: members x revolutions, window only."""
    s = c.mean(0); n = len(s); r = autocorr(s); ne = n * (1 - r) / (1 + r)
    se_rev = s.std(ddof=1) / math.sqrt(ne)
    se_mem = c.mean(1).std(ddof=1) / math.sqrt(len(c)) if len(c) > 1 else 0.0
    se, dof = max(se_rev, se_mem), max(ne - 1, 2.0); q = stats.t.ppf(0.975, dof)
    R = float(s.mean())
    return dict(rate=R, se=float(se), se_rev=float(se_rev), se_members=float(se_mem), dof=float(dof), lag1=r, n_eff=float(ne),
                ci95=[R - q * se, R + q * se], member_rates=c.mean(1).tolist())

def drift(s):
    n = len(s); k = np.arange(n) - (n - 1) / 2; m = s.mean()
    b = float(k @ s) / float(k @ k); res = s - m - b * k; r = autocorr(res)
    se = math.sqrt(float(res @ res) / (n - 2) / float(k @ k)) * math.sqrt((1 + r) / (1 - r))
    q = stats.t.ppf(0.975, max(n * (1 - r) / (1 + r) - 2, 2.0)); f = n / m
    return dict(drift=b * f, ci95=[(b - q * se) * f, (b + q * se) * f])

def classify(c, m_init, mp, E):
    w = c[:, E:]; s = w.mean(0)
    left0 = m_init - c[:, :E].sum(1).mean(); loss = float(s.sum() / left0)
    out = dict(mean_ci(w), particles_per_rev=float(s.mean() / mp), loss_fraction=loss)
    if s.mean() / mp < 1.0: return dict(out, state="ceased")
    d = drift(s); out["drift"] = d
    ok = loss <= 0.05 and d["ci95"][0] >= -0.3 and d["ci95"][1] <= 0.3
    return dict(out, state="steady" if ok else "not steady")

def difference(a, b):
    """b - a"""
    D = b["rate"] - a["rate"]; se = math.hypot(a["se"], b["se"]); q = stats.t.ppf(0.975, min(a["dof"], b["dof"]))
    return dict(D=D, se=se, ci95=[D - q * se, D + q * se])

def outcome(s19, s27, D):
    st = (s19["state"], s27["state"])
    if "not steady" in st or "steady" not in st: return "unresolved"
    if D["ci95"][0] > 0: return "persists"
    lim = 0.1 * max(s19["rate"], s27["rate"])
    if st == ("steady", "steady") and D["ci95"][0] >= -lim and D["ci95"][1] <= lim: return "absent"
    return "unresolved"

def judge(data):
    """data[fill] = (members x 24 array, initial mass, particle mass)"""
    if any(len(v[0]) < 2 for v in data.values()): return dict(outcome="unresolved", reason="fewer than two complete members")
    tried = {}
    for E in EXCLUDE:
        cl = {f: classify(*data[f], E) for f in FILLS}
        tried[E] = cl
        if all(c["state"] != "not steady" for c in cl.values()):
            D = difference(cl["19"], cl["27"])
            return dict(excluded_revolutions=E, fills=cl, difference=D, outcome=outcome(cl["19"], cl["27"], D), windows_tried=tried)
    return dict(outcome="unresolved", reason="no steady window", windows_tried=tried)

def decay_fit(left):
    """left: member-average liquid left after revolution 0..24; fit from revolution 2"""
    k = np.arange(2, NREV + 1); y = left[2:] / left[0]
    try:
        p, cov = curve_fit(lambda k, a, b, tau: a + b * np.exp(-(k - 2) / tau), k, y, p0=(y[-1], max(y[0] - y[-1], 1e-4), 5.0),
                           bounds=([0, 0, 0.1], [1, 1, 1000]), maxfev=20000)
        e = np.sqrt(np.diag(cov))
        return dict(m_inf_fraction=p[0], amplitude_fraction=p[1], tau_rev=p[2], fit_se=e.tolist(), rms=float(np.std(y - (p[0] + p[1] * np.exp(-(k - 2) / p[2])))))
    except Exception as x: return dict(failed=str(x))

def load(d, sp, f, m):
    base = os.path.join(d, f"{sp}_fill{f}_m{m}")
    if not (os.path.exists(base + ".json") and os.path.exists(base + ".csv")): return None
    g = json.load(open(base + ".json")); gs = g["gear_sump"]; co = gs["collector"]; mb = co["mass_balance"]
    rows = np.array([[float(v) for v in r] for r in list(csv.reader(open(base + ".csv")))[1:]])
    cum = np.interp(T0 + T * np.arange(NREV + 1), rows[:, 0], rows[:, 2])
    return dict(c=np.diff(cum), m0=mb["initial_mass_kg"], mp=mb["mass_per_particle_kg"], info=dict(
        count_balance_error=mb["count_balance_error"], mass_balance_pass=mb["pass"], acceptance_pass=gs["acceptance"]["pass"],
        captured_count=mb["captured_count"], initial_count=mb["initial_count"], steps=gs["steps"], dt_s=gs["derived"]["dt_s"],
        c0_m_s=gs["derived"]["c0_m_s"], precision=gs["params"]["precision"], max_speed_m_s=gs["stability"]["max_speed_over_run_m_s"],
        wall_time_s=gs["wall_time_s"], code_revision=g["code_revision"], device=g["device"]["name"], case_fnv1a64=g["case_fnv1a64"]))

def main(d, out):
    res = dict(basis="LLM-built analysis of simulation records; kg per revolution; not compared with measurement", runs={}, stopped=[], not_run=[], spacings={})
    for sp in SPACINGS:
        data, expl = {}, {}
        for f in FILLS:
            got = []
            for m in MEMBERS:
                r = load(d, sp, f, m); key = f"{sp}_fill{f}_m{m}"
                if r is None:
                    res["stopped" if os.path.exists(os.path.join(d, key + ".log")) else "not_run"].append(key); continue
                res["runs"][key] = dict(r["info"], capture_per_revolution_kg=r["c"].tolist()); got.append(r)
            if not got: data[f] = (np.empty((0, NREV)), 0, 0); continue
            c = np.array([g["c"] for g in got]); m0, mp = got[0]["m0"], got[0]["mp"]; data[f] = (c, m0, mp)
            left = m0 - np.concatenate([[0], np.cumsum(c.mean(0))])
            expl[f] = dict(initial_mass_kg=m0, particle_mass_kg=mp, mean_capture_per_revolution_kg=c.mean(0).tolist(), liquid_left_kg=left.tolist(),
                           last_over_first_rate=float(c[:, -6:].mean() / c[:, :6].mean()) if c[:, :6].any() else None, decay_fit=decay_fit(left))
        j = judge(data); j["exploratory"] = expl
        if len(expl) == 2:
            a, b = expl["19"]["liquid_left_kg"], expl["27"]["liquid_left_kg"]
            j["inventory_overlap_kg"] = [max(a[-1], b[-1]), min(a[0], b[0])] if b[-1] < a[0] else None
        res["spacings"][sp] = j
    o = [res["spacings"][s]["outcome"] for s in SPACINGS]
    res["outcome"] = o[0] if o[0] == o[1] else "unresolved"
    if all("fills" in res["spacings"][s] for s in SPACINGS):
        res["spacing_ratio_075_over_1"] = {f: (res["spacings"]["dp075"]["fills"][f]["rate"] / res["spacings"]["dp1"]["fills"][f]["rate"])
            if all(res["spacings"][s]["fills"][f]["state"] == "steady" for s in SPACINGS) else None for f in FILLS}
    json.dump(res, open(out, "w"), indent=1); print("outcome", res["outcome"], o, "stopped", res["stopped"])

def self_test():
    rng = np.random.default_rng(1); k = np.arange(NREV); mp = 1e-6
    def mk(f): return (np.array([f() for _ in MEMBERS]), 0.03, mp)
    st = lambda a: mk(lambda: a * (1 + 0.05 * rng.standard_normal(NREV)) + 10 * a * np.exp(-k / 0.5))
    zero = mk(lambda: 1e-3 * (k == 0)); dec = mk(lambda: 2e-3 * np.exp(-k / 8) * (1 + 0.05 * rng.standard_normal(NREV)))
    cases = dict(persists=(st(1e-5), st(3e-5)), absent=(st(2e-5), st(2e-5)))
    for want, (a, b) in cases.items(): assert judge({"19": a, "27": b})["outcome"] == want, want
    assert judge({"19": zero, "27": st(2e-5)})["outcome"] == "persists"
    assert judge({"19": zero, "27": zero})["outcome"] == "unresolved"
    r = judge({"19": st(1e-5), "27": dec}); assert r["outcome"] == "unresolved" and r["reason"] == "no steady window"
    assert judge({"19": (zero[0][:1], 0.03, mp), "27": zero})["outcome"] == "unresolved"
    # coverage of the 95 % interval for an AR(1) series, rho 0.3, 10 revolutions
    hit = 0
    for _ in range(2000):
        x = np.zeros(30)
        for i in range(1, 30): x[i] = 0.3 * x[i - 1] + rng.standard_normal()
        lo, hi = mean_ci((x[-10:] + 50)[None])["ci95"]; hit += lo <= 50 <= hi
    print("self-test ok; AR(1) interval coverage", hit / 2000); assert hit / 2000 > 0.9

if __name__ == "__main__":
    self_test() if sys.argv[1:] == ["--self-test"] else main(*sys.argv[1:])
