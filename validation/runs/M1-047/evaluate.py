#!/usr/bin/env python3
"""M1-047: what the option does, by RULES.md (LLM-built). Reads tracked files only -> jet/summary.json (M1-043 code), summary.json.
Usage: evaluate.py --check (the words on made-up numbers) | evaluate.py"""
import json, math, sys
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
from collect import load
GAP, LAYER, FORCE = 0.0265, 0.065, 0.05
KEPT, NOT, OPEN = "kept", "not kept", "cannot be told"


def word(v, u, limit):
    """|v| against an upper limit, u = uncertainty."""
    if v is None or not math.isfinite(v): return OPEN
    return KEPT if abs(v) + u <= limit else NOT if abs(v) - u > limit else OPEN


def count_word(n, fluid): return KEPT if n <= 1e-4 * fluid else NOT if n >= 1e-3 * fluid else OPEN


def pair_word(before, after):
    """One regression check, both as `pass`, `fail`, `stopped` or `missing`."""
    if after == "pass": return KEPT
    return NOT if before == "pass" and after in ("fail", "stopped") else OPEN


def together(words): return KEPT if all(w == KEPT for w in words) else NOT if NOT in words else OPEN


def check():
    assert [word(*q) for q in ((0.02, 0.005, 0.0265), (0.04, 0.01, 0.0265), (0.025, 0.01, 0.0265), (-0.04, 0.01, 0.0265), (float("nan"), 0, 1))] == [KEPT, NOT, OPEN, NOT, OPEN]
    assert [count_word(n, 48000) for n in (0, 4, 5, 47, 48)] == [KEPT, KEPT, OPEN, OPEN, NOT]
    assert [pair_word(*q) for q in (("pass", "pass"), ("fail", "pass"), ("pass", "fail"), ("pass", "stopped"), ("fail", "fail"), ("pass", "missing"))] == [KEPT, KEPT, NOT, NOT, OPEN, OPEN]
    assert [together(q) for q in ([KEPT, KEPT], [KEPT, OPEN], [OPEN, NOT])] == [KEPT, OPEN, NOT]
    print("check passed")


def jet():
    A, E = load("M1-043", "analyse"), load("M1-041", "evaluate")
    A.HERE, E.HERE = HERE / "jet", HERE / "head"
    A.evaluate()
    gap, recs, out = json.loads((HERE / "jet/summary.json").read_text())["runs"], json.loads((HERE / "head/runs.json").read_text()), {}
    walls = [l.split(",") for l in (HERE / "walls.csv").read_text().splitlines()[1:]]
    for c in ("base", "walldens"):
        case = json.loads((HERE / f"head/cases/{c}.json").read_text())["dam_break"]
        r = out[c] = {"run": recs[c], "stopped": recs[c]["rc"] != 0} | E.run(c, case)
        r["gap"] = gap[c]
        n = [int(w[2]) for w in walls if w[0] == c]
        r["walls"] = {"saved_times": len(n), "fluid_beyond_a_wall_most": max(n), "times_with_any": sum(v > 0 for v in n), "at_end": n[-1], "farthest_mm": max(float(w[3]) for w in walls if w[0] == c)}
        if r["reaches_window_end"]:
            w = case["wcsph"]
            c_lat = E.lattice(0.005, w["h_ratio"] * 0.005, w["wall_layers"], case["slab_layers"]).measure()[0]["far"]["push"]
            pr = E.rows("push.csv", c)
            r["pairs"] = E.causes(pr, r["stagnation_mb"] * E.A.MB, c_lat)
            q = [x for x in pr if x["bin"] == "wall" and float(x["t_s"]) < 0.3 - 1e-6]
            r["wall_push_within_10mm_over_stagnation"] = E.A.stat(E.A.blocks([float(x["t_s"]) for x in q], [float(x["push_pa"]) + float(x["dissipation_pa"]) for x in q]) / (r["stagnation_mb"] * E.A.MB))
    return out, E.A.m30.rounded


def dam():
    """Before and after by the M1-042 code from the tracked tables of both. The window 10-87 is a logged departure: with the option the front arrives later and the last saved state, 0.534 s,
    falls just short of 88 ms. The probes are saved to 0.56 s, so they are also given for the full window."""
    E = load("M1-042", "evaluate")
    C, recs, out = E.K.constants(), json.loads((HERE / "dam/runs.json").read_text()), {}
    windows = {"0-10": (0, 10), "10-87": (10, 87), "10-88": (10, 88)}

    def side(home, c):
        E.HERE = home
        hist = E.history(c)
        hit = hist[1] > 5
        r = {"arrival_s": float(hist[0][np.argmax(hit)]) if hit.any() else None, "windows": {}, "line_probe": {}}
        push, bal = E.table("push.csv", c), E.table("balance.csv", c)
        if r["arrival_s"] is None or not push: return r
        (t, ser), arr = E.series(push, C), r["arrival_s"]
        for w, (a, b) in windows.items():
            M = E.median(a, b)
            if 1e3 * (hist[0][-1] - arr) >= b: r["line_probe"][w] = E.mean(1e3 * (hist[0] - arr), hist[1], a, b) / M
            if 1e3 * (min(t[-1], hist[0][-1]) - arr) < b: continue
            q, x = E.one(t, ser, hist, arr, a, b), 1e3 * (t - arr)
            k = (x >= a) & (x <= b)
            balance = E.balance(bal, arr, a, b, 0.04, 0.01)
            r["windows"][w] = {"over_measured_median": {n: {v: d[v] / M for v in ("reading", "push")} for n, d in q["definitions"].items()}, "share_of_the_excess": q["definitions"][E.MAIN]["share"],
                               "density_10mm_box": float(np.array([p["density"] for p in push if p["height_m"] == 0.01])[k].mean()), "balance_40x10mm_mb": {v: balance[v] for v in ("wall", "needed")}}
        return r

    for c, rec in recs.items():
        n = rec["fluid_beyond_a_wall_most"]
        out[c] = {"run": rec, "stopped": rec["rc"] != 0, "walls": count_word(n, 72000) if n is not None else OPEN, "before": side(HERE.parent / "M1-042", c), "after": side(HERE / "dam", c)}
    return out


def main():
    J, rounded = jet()
    on, res = J["walldens"], {}
    if on["stopped"] or not on["reaches_window_end"]:
        res |= {k: {"word": NOT, "why": "the run stopped"} for k in ("wall gap", "pressure layer", "wall force")}
    else:
        g = {c: J[c]["gap"]["wall_gap"]["box_value"] for c in J}
        res["wall gap"] = {"before": g["base"], "after": g["walldens"], "limit": GAP, "word": word(g["walldens"]["mean"], g["walldens"]["half_range"], GAP)}
        for k, n, at, limit in (("pressure layer", "layer", 0.0, LAYER), ("wall force", "force_clamped", 1.0, FORCE)):
            v = on.get(n)
            ok = v is not None and on["level"]
            res[k] = {"before": J["base"][n], "after": v, "limit": limit, "word": word(v["mean"] - at, v["half_range"], limit) if ok else OPEN} | ({} if ok else {"why": f"no steady level: {on['why']}"})
    res["liquid inside walls, jet"] = {"before": J["base"]["walls"], "after": on["walls"], "word": count_word(on["walls"]["fluid_beyond_a_wall_most"], 48000)}
    cmp = json.loads((HERE / "regressions/comparison.json").read_text())
    for flow, names in (("hydrostatic", ("hydrostatic",)), ("Couette", ("couette",)), ("tank", ("tank_q55", "tank_flood"))):
        rows = [{"run": r["run"], "check": r["check"], "limit": r["limit"], "before": r["before"], "after": r["after"], "word": pair_word(r["before"]["verdict"], r["after"]["verdict"])} for r in cmp["regressions"] if r["run"] in names]
        res[flow] = {"word": together([r["word"] for r in rows]), "checks": rows}
    out = {"made_by": "LLM-built (R25/A27, M1-047); rules in RULES.md; one run per setting; the accepted dam-break peak metric has failed and stays failed",
           "words": {k: v["word"] for k, v in res.items()}, "criteria": res, "dam_break": dam(), "jet": J}
    (HERE / "summary.json").write_text(json.dumps(rounded(json.loads(json.dumps(out))), indent=1) + "\n")
    print(json.dumps(rounded({k: out[k] for k in ("words", "criteria", "dam_break")}), indent=1))


if __name__ == "__main__": check() if "--check" in sys.argv else main()
