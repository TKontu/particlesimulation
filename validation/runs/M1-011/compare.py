#!/usr/bin/env python3
"""M1-011 comparison against TOLERANCES.md (declared before the runs). Reads the run records in this directory and
writes comparison.json. LLM-built (R14/A1 executor).

usage: python3 compare.py [dir]
"""
import json
import math
import sys
from pathlib import Path

D = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent
G = 9.81
A = 1.44e-4
CD_LIT = 0.61
TOL_H = 0.10
M1_007_COUNT_19 = 242


def load(name):
    p = D / name
    return json.loads(p.read_text()) if p.exists() else None


def main():
    out = {"tolerances": "TOLERANCES.md", "area_m2": A, "g_m_s2": G}
    runs = {}
    for q in (55, 70, 85):
        r = load(f"tank_q{q}.json")
        if r is None:
            runs[q] = None
            continue
        t = r["tank_drain"]
        w = t["steady_window"] or {}
        runs[q] = {
            "record": f"tank_q{q}.json", "code_revision": r["code_revision"],
            "Q_case_m3_s": r["case"]["emitters"][0]["flow_m3_s"], "Q_in_window_m3_s": w.get("supply_m3_s"),
            "Q_out_window_m3_s": w.get("outflow_m3_s"), "outflow_over_supply": w.get("outflow_over_supply"),
            "inventory_drift_over_mean": w.get("inventory_drift_over_mean"),
            "head_m": w.get("head_m"), "gauge_mean_level_m": w.get("gauge_mean_level_m"), "gauge_level_std_m": w.get("gauge_level_std_m"),
            "verdict": t["verdict"], "steady": t["verdict"] == "steady",
            "ledger_closes_every_step": t["ledger"]["closes_every_step"], "ledger_steps_checked": t["ledger"]["steps_checked"],
            "ids_unique": t["acceptance"]["ids_unique"], "integrity_pass": t["acceptance"]["pass"],
            "activations_exceed_capacity": t["ids"]["activations_exceed_capacity"], "next_id": t["ids"]["next_id"],
            "wall_time_s": t["wall_time_s"], "steps": t["steps"],
        }
    out["runs"] = {str(k): v for k, v in runs.items()}
    cal = runs.get(70)
    checks = []
    if cal and cal["head_m"]:
        q70 = cal["Q_case_m3_s"]
        cd = q70 / (A * math.sqrt(2 * G * cal["head_m"]))
        out["cd_calibrated_on_q70"] = cd
        out["cd_literature_sharp_edged"] = CD_LIT
        checks.append({"check": "Cd plausibility 0.5..1.0", "value": cd, "pass": 0.5 <= cd <= 1.0})
        for q in (55, 85):
            r = runs.get(q)
            if not r or r["head_m"] is None:
                checks.append({"check": f"Torricelli {q} mL/s", "pass": False, "reason": "record or steady window missing"})
                continue
            Q = r["Q_case_m3_s"]
            h_t = (Q / (cd * A)) ** 2 / (2 * G)
            h_lit = (Q / (CD_LIT * A)) ** 2 / (2 * G)
            err = (r["head_m"] - h_t) / h_t
            checks.append({"check": f"Torricelli {q} mL/s (calibrated Cd)", "h_sim_m": r["head_m"], "h_torricelli_m": h_t,
                           "relative_error": err, "tolerance": TOL_H, "pass": abs(err) <= TOL_H,
                           "information_h_with_cd_0_61_m": h_lit, "information_relative_error_cd_0_61": (r["head_m"] - h_lit) / h_lit,
                           "implied_cd": Q / (A * math.sqrt(2 * G * r["head_m"]))})
        # Information: log-log slope of h against Q over the three runs (Torricelli: 2).
        pts = [(math.log(runs[q]["Q_case_m3_s"]), math.log(runs[q]["head_m"])) for q in (55, 70, 85) if runs.get(q) and runs[q]["head_m"]]
        if len(pts) >= 2:
            mx = sum(p[0] for p in pts) / len(pts)
            my = sum(p[1] for p in pts) / len(pts)
            out["information_loglog_slope_h_vs_Q"] = sum((p[0] - mx) * (p[1] - my) for p in pts) / sum((p[0] - mx) ** 2 for p in pts)
    for q in (55, 70, 85):
        r = runs.get(q)
        checks.append({"check": f"steady {q} mL/s", "pass": bool(r and r["steady"])})
        checks.append({"check": f"ledger/ids/integrity {q} mL/s", "pass": bool(r and r["ledger_closes_every_step"] and r["ids_unique"] and r["integrity_pass"])})
    fl = load("tank_flood.json")
    if fl:
        t = fl["tank_drain"]
        out["flood"] = {"record": "tank_flood.json", "verdict": t["verdict"], "flooding": t["flooding"],
                        "ledger_closes_every_step": t["ledger"]["closes_every_step"], "ids_unique": t["acceptance"]["ids_unique"]}
        checks.append({"check": "flooding flagged at 160 mL/s", "pass": t["verdict"] == "flooding"})
        checks.append({"check": "ledger/ids flood run", "pass": t["ledger"]["closes_every_step"] and t["acceptance"]["ids_unique"]})
    else:
        checks.append({"check": "flooding flagged at 160 mL/s", "pass": False, "reason": "record missing"})
    co = load("collector_fill19_f64_n1.json")
    if co:
        c = co["gear_sump"]["collector"]
        checks.append({"check": "collector 1 mm 19 mm reproduces M1-007", "captured_count": c["captured_count"], "m1_007": M1_007_COUNT_19,
                       "mass_balance_pass": c["mass_balance"]["pass"], "pass": c["captured_count"] == M1_007_COUNT_19 and c["mass_balance"]["pass"]})
    else:
        checks.append({"check": "collector 1 mm 19 mm reproduces M1-007", "pass": False, "reason": "record missing"})
    out["checks"] = checks
    out["all_pass"] = all(c["pass"] for c in checks)
    (D / "comparison.json").write_text(json.dumps(out, indent=2) + "\n")
    for c in checks:
        print(("PASS " if c["pass"] else "FAIL ") + c["check"], {k: v for k, v in c.items() if k not in ("check", "pass")})
    print("all_pass", out["all_pass"])


if __name__ == "__main__":
    main()
