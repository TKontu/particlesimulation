#!/usr/bin/env python3
"""M1-055 summary by RULES.md (LLM-built). usage: analyse.py <out_dir> <raw M1-052-out> <raw M1-041 base> <raw M1-047 walldens>
<out_dir> holds runs/ (run_jobs.sh) and reg_<distance>/ (run_regressions.py). Writes summary.json and histories/; reads identity.json. Counts come from the M1-052 code, the wall reading from reading.py."""
import gzip, importlib.util, json, sys
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
import reading as W
spec = importlib.util.spec_from_file_location("m52", HERE.parent / "M1-052/analyse.py")
M = importlib.util.module_from_spec(spec); spec.loader.exec_module(M)
M.HERE = HERE                                                                # its cases/ and histories/ are ours from here on
GAP, LAYER, FORCE = 0.0265, 0.065, 0.05
KEPT, NOT, OPEN = "kept", "not kept", "cannot be told"


def word(v, u, limit): return KEPT if abs(v) + u <= limit else NOT if abs(v) - u > limit else OPEN


def wall(d):
    r = W.read(d)
    r["words"] = {"wall gap": OPEN, "pressure layer": OPEN, "wall force": OPEN}
    if "wall_gap" in r:
        r["words"]["wall gap"] = word(r["wall_gap"]["mean"], r["wall_gap"]["half_range"], GAP)
        if r["level"]: r["words"] |= {"pressure layer": word(r["pressure_layer"]["mean"], r["pressure_layer"]["half_range"], LAYER),
                                      "wall force": word(r["wall_force_over_momentum_flux"]["mean"] - 1, r["wall_force_over_momentum_flux"]["half_range"], FORCE)}
    r["gains_kept"] = r["words"]["wall gap"] == r["words"]["pressure layer"] == KEPT
    return r


def entry(d):
    """Each particle at its first saved time beyond the plate, as M1-052 posthoc.py."""
    a = np.loadtxt(d / "beyond.csv", delimiter=",", skiprows=1, ndmin=2)
    if not len(a): return None
    f = a[np.unique(a[:, 1], return_index=True)[1]]
    return {"particles": len(f), "speed_into_the_plate_m_s": M.q(f[:, 5]), "density_over_rest_minus_1": [round(float(v), 5) for v in np.percentile(f[:, 8] / 997.0 - 1, [0, 10, 50, 90, 100])],
            "share_at_or_below_rest_density": M.r3((f[:, 8] <= 997.0).mean())}


def main(out, old, m41, m47):
    R, Q = out / "runs", old / "runs"
    res = {"made_by": "LLM-built (R25/A33); not expert-reviewed; one run per setting", "option_off_identical": json.loads((HERE / "identity.json").read_text())["identical"], "jet": {}}
    s52 = json.loads((HERE.parent / "M1-052/summary.json").read_text())
    for c in ("jet_off", "jet_on"): res["jet"][c] = {"count": s52["jet"][c]["count"], "last_state": s52["jet"][c]["last_state"], "wall": wall(Q / f"jet_{c}_full"), "entry": entry(Q / f"jet_{c}_full")}
    off = res["jet"]["jet_off"]["count"]
    for k in ("1.0", "1.25"):
        d = R / f"jet_jet_{k}_full"
        if not (d / "rc").exists(): continue
        r = M.jet(d, f"jet_{k}", m47 / "p.csv", "walldens") | {"wall": wall(d), "entry": entry(d)}
        n, o = r["count"]["mean_by_quarter_from_320_ms"], off["mean_by_quarter_from_320_ms"]
        r["against_the_old_rule"] = {"quarter_means_old_new": [o, n], "most_at_once_old_new": [off["most_at_once"], r["count"]["most_at_once"]],
                                     "word": "lower" if all(a < b for a, b in zip(n, o)) else "higher" if all(a > b for a, b in zip(n, o)) else "not clear"}
        res["jet"][f"within_{k}"] = r
    ref = M.gear(Q / "gear_gear_on+wallnn_19_6.131858", None)
    res["gear_24rev_19mm"] = {"on+wallnn (M1-052)": ref}
    for k in ("1.0", "1.25"):
        d = R / f"gear_gear+wallnn_{k}_19_6.131858"
        if (d / "rc").exists(): res["gear_24rev_19mm"][f"within_{k}+wallnn"] = M.gear(d, f"gear+wallnn_{k}_19_24rev.csv.gz", ref)
    res["regressions"] = {}
    for k in ("1.0", "1.25"):
        f = HERE / f"regressions/comparison_{k}.json"
        if f.exists(): res["regressions"][f"within_{k}"] = [{"run": r["run"], "check": r["check"], "limit": r["limit"], "before": r["before"], "after": r["after"]} for r in json.loads(f.read_text())["regressions"]]
    res["words"] = {k: {"liquid inside walls, jet": v["count"]["word"], **v["wall"]["words"], "against the old rule": v["against_the_old_rule"]["word"],
                        "gear": (lambda g: None if g is None else OPEN if g["status"] == "stopped" else KEPT if g["end_check_pass"] else NOT)(res["gear_24rev_19mm"].get(f"{k}+wallnn"))}
                    for k, v in res["jet"].items() if k.startswith("within")}
    res["run_seconds"] = {d.name: M.span(d) for p in ("identity", "smoke", "runs") if (out / p).exists() for d in sorted((out / p).iterdir()) if (d / "rc").exists()}
    (HERE / "summary.json").write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps({"words": res["words"], "off_identical": res["option_off_identical"], "s": res["run_seconds"]}, indent=1))
    for k, v in res["jet"].items(): print(k, json.dumps({a: b for a, b in v.items() if a not in ("log",)}))
    for k, v in res["gear_24rev_19mm"].items(): print(k, {a: b for a, b in v.items() if a not in ("frames", "options")}, [(x["t_s"], x["inside_housing"], x["inside_gear"], x["closest_liquid_to_a_housing_wall_over_dp"]) for x in v.get("frames", {}).values()])


if __name__ == "__main__": main(*map(Path, sys.argv[1:5]))
