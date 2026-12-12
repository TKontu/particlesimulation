#!/usr/bin/env python3
"""M1-029 step 1: level and oscillation of the wall pressure in still water. LLM-built (R25/A12). Rules: RULES.md.

Usage: analyse.py --reduce <raw_dir>   raw run output -> histories/<case>.csv.gz (every 4th sample) and runs/<case>.json
       analyse.py                      histories/, runs/, cases/ -> summary.json
       analyse.py --check              synthetic signals with known answers; reads no run
"""
import csv, gzip, io, json, math, sys
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
RHO, G, H, DP, HS, LX = 997.0, 9.81, 0.3, 0.005, 0.0075, 1.61
SCALE = RHO * G * H
WINDOW, TOL, DRIFT, RING, THIN = 0.25, 0.02, 0.005, 0.02, 4
EXCESS_MB, EXCESS_RATIO = (20.0, 40.0), (1.5, 1.9)


def weight(r):
    q = r / HS
    t = np.clip(1 - 0.5 * q, 0, None)
    return t ** 4 * (2 * q + 1)


def lattice_reading(y0, c0):
    """What both probes read for p = rho g (H - y) exactly, on the initial lattice: line, area [Pa]."""
    x = LX - (np.arange(4) + 0.5) * DP
    y = (np.arange(round(H / DP)) + 0.5) * DP
    z = (np.arange(10) + 0.5) * DP
    X, Y, Z = np.meshgrid(x, y, z, indexing="ij")
    P = RHO * G * (H - Y)
    V = 1 / (RHO + P / c0 ** 2)
    w = weight(np.hypot(X - LX, Y - y0)) * V
    line = (w * P).sum() / w.sum()
    r, per, pts = 0.0021, 10 * DP, []
    for i in range(-2, 3):
        for j in range(-2, 3):
            if i * i + j * j <= 4:
                dz = Z - (per / 2 + j * r / 2)
                dz -= per * np.rint(dz / per)
                w = weight(np.sqrt((X - LX) ** 2 + (Y - y0 - i * r / 2) ** 2 + dz ** 2)) * V
                pts.append((w * P).sum() / w.sum())
    return float(line), float(np.mean(pts))


def mean(t, p, a, b):
    g = np.linspace(a, b, 4001)
    return float(np.trapezoid(np.interp(g, t, p), g) / (b - a))


def level(t, p, ref, expected):
    """Rules of RULES.md for one gauge: level and oscillation over the last WINDOW seconds."""
    b = float(t[-1]); a = b - WINDOW; m = (a + b) / 2
    s = (t >= a) & (t <= b)
    mu, drift = mean(t, p, a, b), mean(t, p, m, b) - mean(t, p, a, m)
    d = p[s] - np.polyval(np.polyfit(t[s] - m, p[s], 1), t[s] - m)
    g = np.linspace(a, b, 4096, endpoint=False)
    q = np.interp(g, t, p); q = q - np.polyval(np.polyfit(g - m, q, 1), g - m)
    f = np.abs(np.fft.rfft(q * np.hanning(len(q)))) ** 2
    k = 1 + int(np.argmax(f[1:]))
    settled = abs(drift) <= DRIFT * SCALE and float(np.abs(d).max()) <= RING * SCALE
    dev = mu - expected
    return {"reference_pa": ref, "expected_reading_pa": expected, "mean_pa": mu, "mean_over_reference": mu / ref,
            "raw_deviation_pa": mu - ref, "reading_error_pa": expected - ref, "deviation_pa": dev, "deviation_of_reference": dev / ref,
            "drift_pa": drift, "oscillation_sd_pa": float(d.std()), "oscillation_max_pa": float(np.abs(d).max()),
            "main_period_ms": 1e3 * WINDOW / k, "settled": bool(settled),
            "word": "not settled" if not settled else "right" if abs(dev) <= TOL * ref else "high" if dev > 0 else "low"}


def rounded(v):
    if isinstance(v, dict): return {k: rounded(x) for k, x in v.items()}
    if isinstance(v, list): return [rounded(x) for x in v]
    return float(f"{v:.6g}") if isinstance(v, float) else v


def read_frame(path):
    a = np.loadtxt(path, delimiter=",", skiprows=2)
    x, y, u, p = a.T
    ix = np.minimum((x / DP).astype(int), round(LX / DP) - 1)
    top = np.array([y[ix == i].max() if (ix == i).any() else np.nan for i in range(round(LX / DP))]) + DP / 2
    bands = []
    for lo in np.arange(0, H, 0.02):
        for name, s in (("all", np.ones(len(x), bool)), ("wall", x > LX - 2 * HS)):
            m = s & (y >= lo) & (y < lo + 0.02)
            if m.any():
                bands.append({"where": name, "y_mean_m": float(y[m].mean()), "p_mean_pa": float(p[m].mean()), "p_minus_rho_g_depth_pa": float((p[m] - RHO * G * (H - y[m])).mean()), "n": int(m.sum())})
    return {"particles_in_layer": len(x), "surface_mean_m": float(np.nanmean(top)), "surface_at_wall_m": float(np.nanmean(top[-3:])),
            "surface_min_m": float(np.nanmin(top)), "surface_max_m": float(np.nanmax(top)), "max_speed_m_s": float(u.max()), "bands": bands}


def reduce(raw):
    (HERE / "histories").mkdir(exist_ok=True); (HERE / "runs").mkdir(exist_ok=True)
    for c in sorted((HERE / "cases").glob("*.json")):
        n = c.stem
        if not (raw / f"{n}.rc").exists():
            print(n, "has no exit code yet, skipped"); continue
        rc = int((raw / f"{n}.rc").read_text())
        rows = list(csv.reader(open(raw / f"{n}.csv")))
        body = rows[1:]
        keep = [r for i, r in enumerate(body) if i % THIN == 0 or i == len(body) - 1]
        buf = io.StringIO(); csv.writer(buf, lineterminator="\n").writerows([rows[0]] + keep)
        (HERE / "histories" / f"{n}.csv.gz").write_bytes(gzip.compress(buf.getvalue().encode(), mtime=0))
        rec = {"exit_code": rc, "samples": len(body), "frames": {f.stem[7:]: read_frame(f) for f in sorted((raw / f"{n}_frames").glob("frame_t*.csv"))}}
        if rc == 0:
            r = json.loads((raw / f"{n}.json").read_text()); b = r["dam_break"]
            rec.update(code_revision=r.get("code_revision"), device=r.get("device"), fluid_particles=b["fluid_particles"], wall_particles=b["wall_particles"], dt_s=b["derived"]["dt_s"],
                       steps=b["steps"], simulated_time_s=b["simulated_time_s"], wall_time_s=b["wall_time_s"], max_speed_over_run_m_s=b["stability"]["max_speed_over_run_m_s"], peak_used_bytes=b["device_memory"]["peak_used_bytes"])
        (HERE / "runs" / f"{n}.json").write_text(json.dumps(rounded(rec), indent=1) + "\n")


def load(n):
    with gzip.open(HERE / "histories" / f"{n}.csv.gz", "rt") as f:
        r = list(csv.reader(f))
    return r[0], np.array([[float(v) if v else np.nan for v in l] for l in r[1:]])


def main():
    out = {"built_by": "LLM-built (R25/A12)", "scale_pa": SCALE, "window_s": WINDOW, "tolerance_of_local_reference": TOL, "runs": {}}
    for c in sorted((HERE / "cases").glob("*.json")):
        n = c.stem
        if not (HERE / "runs" / f"{n}.json").exists(): continue
        case, rec = json.loads(c.read_text())["dam_break"], json.loads((HERE / "runs" / f"{n}.json").read_text())
        head, a = load(n)
        end = case["wcsph"]["end_time_s"]
        e = {"exit_code": rec["exit_code"], "end_s": float(a[-1, 0]), "complete": bool(rec["exit_code"] == 0 and a[-1, 0] >= end - 1e-6), "gauges": {}}
        out["runs"][n] = e
        for p in case["probes"]:
            ref = RHO * G * (H - p["y_m"])
            lat = lattice_reading(p["y_m"], case["sound_speed_m_s"])
            for k, (col, exp) in enumerate((("p_%s_pa", lat[0]), ("pa_%s_pa", lat[1]))):
                v = a[:, head.index(col % p["name"])]
                g = {"y_m": p["y_m"], "reference_pa": ref, "expected_reading_pa": exp, "first_sample_pa": float(v[0])}
                if e["complete"] and not np.isnan(v).any(): g.update(level(a[:, 0], v, ref, exp))
                else: g["word"] = "run stopped early" if not e["complete"] else "empty samples"
                e["gauges"][f"{p['name']}_{('line', 'area')[k]}"] = g
        if e["complete"]:
            names = [p["name"] for p in case["probes"]]
            w = {q: (e["gauges"][q + "_line"]["word"], e["gauges"][q + "_area"]["word"]) for q in names}
            e["settled"] = all(g.get("settled", False) for g in e["gauges"].values())
            e["bias_gauges"] = [q for q in names if w[q][0] == w[q][1] and w[q][0] in ("high", "low")]
            s1 = [e["gauges"]["s1_" + k] for k in ("line", "area")]
            e["sensor_1"] = {"deviation_mb": [g["deviation_pa"] / 100 for g in s1], "share_of_excess_20_mb": [g["deviation_pa"] / 100 / EXCESS_MB[0] for g in s1],
                             "level_over_expected": [g["mean_pa"] / g["expected_reading_pa"] for g in s1]}
            f = rec["frames"]; last = f[max(f, key=float)]; first = f[min(f, key=float)]
            e["surface"] = {"start_mean_m": first["surface_mean_m"], "end_mean_m": last["surface_mean_m"], "end_at_wall_m": last["surface_at_wall_m"],
                            "change_as_pressure_pa": RHO * G * (last["surface_mean_m"] - first["surface_mean_m"])}
    (HERE / "summary.json").write_text(json.dumps(rounded(out), indent=1) + "\n")


def check():
    t = np.arange(0, 1.0001, 1.36e-4)
    ref = 2900.0
    ring = lambda a: a * np.sin(2 * np.pi * t / 0.024)
    for lvl, amp, slope, word in ((1.0, 30, 0, "right"), (1.015, 30, 0, "right"), (1.05, 30, 0, "high"), (0.95, 30, 0, "low"), (1.0, 90, 0, "not settled"), (1.0, 5, 400, "not settled")):
        r = level(t, lvl * ref + ring(amp) + slope * (t - t[-1] + 0.125), ref, ref)
        assert r["word"] == word, (lvl, amp, slope, r)
        assert abs(r["mean_pa"] - lvl * ref) < 0.05 * amp and abs(r["oscillation_sd_pa"] - amp / 2 ** 0.5) < 0.03 * amp and abs(r["drift_pa"] - slope * 0.125) < 0.1 * amp, r
        assert amp < 20 or abs(r["main_period_ms"] - 24) < 1.5, r
    # A gauge far from floor and surface sees a symmetric lattice: reading error 0 for a linear pressure. At the floor the reading is low.
    for y in (0.08, 0.12, 0.16, 0.2):
        assert max(abs(v - RHO * G * (H - y)) for v in lattice_reading(y, 50.0)) < 0.5, y
    e = [v - RHO * G * (H - 0.003) for v in lattice_reading(0.003, 50.0)]
    assert all(-25 < v < 0 for v in e), e
    print("check passed; reading error at y = 3 mm (line, area):", [round(v, 2) for v in e], "Pa")


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]: check()
    elif sys.argv[1:2] == ["--reduce"]: reduce(Path(sys.argv[2]))
    else: main()
