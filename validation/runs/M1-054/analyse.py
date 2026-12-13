#!/usr/bin/env python3
"""Verdicts and tables of M1-054 by RULES.md. LLM-built (R25/A31). Checks, limits and scores come from scheme_change/compare.py.

Usage: analyse.py --collect RAW   raw folders -> sets/, dam_break/, torque.json, stops.json (run and stop records unchanged)
       analyse.py                 these files -> summary.json, tables.md
       analyse.py --check         made-up sets with known answers
"""
import csv, gzip, json, re, shutil, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "M1-032/step1"), str(HERE.parents[1] / "metrics/scheme_change")]
import compare as cmp
from sets import LETTERS, REUSED, SETS, TORQUE, WORDS, dam_break_sets

STEP1 = HERE.parent / "M1-032/step1/sets"  # A: today's defaults, C: our LD
SHORT = ("still water: pressure error", "still water: fastest particle, m/s", "still water: particles lost", "Couette: profile error", "Couette: torque error", "Couette: particles lost",
         "tank 55 mL/s: bookkeeping", "tank 160 mL/s: bookkeeping", "tank 160 mL/s: floods")
COLUMNS = ("t_s", "front_x_m", "p_s1_pa", "pa_s1_pa")


def collect(raw):
    import io
    for what, to in (("regressions", "sets"), ("dam_break", "dam_break")):
        for s in sorted((raw / what).glob("*/setting.json")):
            d = HERE / to / s.parent.name
            d.mkdir(parents=True, exist_ok=True)
            m = json.loads(s.read_text())
            for r in m["runs"]:
                if (s.parent / r["record"]).is_file():
                    shutil.copyfile(s.parent / r["record"], d / r["record"])
                if "history" in r:
                    h = s.parent / r["history"]
                    r["history"] += ".gz"
                    if h.is_file():
                        with open(h) as f:
                            rows = csv.reader(f)
                            head = next(rows)
                            at = [head.index(c) for c in COLUMNS]
                            text = io.StringIO()
                            w = csv.writer(text, lineterminator="\n")
                            w.writerow(COLUMNS)
                            w.writerows([row[i] for i in at] for row in rows if len(row) == len(head))
                        (d / r["history"]).write_bytes(gzip.compress(text.getvalue().encode(), 9, mtime=0))
            (d / "setting.json").write_text(json.dumps(m, indent=1) + "\n")
    t = {n: {k: v for k, v in json.loads((raw / f"torque/{n}.json").read_text()).items() if k not in ("rows", "columns", "params")} for n in TORQUE if (raw / f"torque/{n}.json").is_file()}
    (HERE / "torque.json").write_text(json.dumps(t, indent=1) + "\n")
    # Place of the first too-fast particle: exploration runs, and replays of the stopped tank runs (same case, same stop).
    stops = {}
    for f in sorted([*raw.glob("explore/*/stop.json"), *raw.glob("replay/*/stop.json")]):
        r = json.loads(f.read_text())
        x = {k: r.get(k) for k in ("reason", "steps", "t_s", "dt_s", "first_slot", "first_step", "first_id", "emitted_layer")}
        if r.get("track"):
            k = r["track"][-1]
            x["last_state_before_stop"] = {q: k[q] for q in ("pos_m", "vel_m_s", "p_pa", "rho", "volume_sum", "fluid_neighbours", "wall_neighbours", "nearest_fluid_over_dp", "wall_distance_m", "below_emitter_m")}
            x["last_acceleration_m_s2"] = k["acc_m_s2"]
            x["largest_pressure_of_particle_pa"] = max(abs(q["p_pa"]) for q in r["track"])
        stops[f"{f.parents[1].name}/{f.parent.name}"] = x
    (HERE / "stops.json").write_text(json.dumps(stops, indent=1) + "\n")


def checks(path):
    """The nine checks of one set, its answer by RULES.md, and the stopped runs."""
    if not path.is_file():
        v = [{"value": None, "verdict": "missing", "reason": "no set"} for _ in cmp.CHECKS]
        return {"checks": v, "answer": "cannot be told", "stopped": [], "drain_verdict_55": None}
    _, runs = cmp.load(path)
    v = [cmp.regression(runs, n, limit, f) for n, _, limit, f in cmp.CHECKS]
    words = {x["verdict"] for x in v}
    answer = "not kept" if words & {"fail", "stopped"} else "cannot be told" if words != {"pass"} else "kept"
    stopped = []
    for n, e in runs.items():
        if e["state"] == "stopped" and not n.startswith("dam_break"):
            step, first = re.search(r"at step (\d+)", e["reason"]), re.search(r"first exceeding particle (\d+) at step (\d+)", e["reason"])
            speed = re.search(r"max \|u\| = ([0-9.eE+-]+)", e["reason"])
            stopped.append({"run": n, "reason": e["reason"], "step": int(step[1]) if step else None, "first_particle": int(first[1]) if first else None, "first_step": int(first[2]) if first else None, "speed_m_s": float(speed[1]) if speed else None})
    q = runs.get("tank_q55", {})
    cost = {n: e["cost"]["wall_s"] for n, e in runs.items() if e.get("cost", {}).get("wall_s") and not n.startswith("dam_break")}
    return {"checks": v, "answer": answer, "stopped": stopped, "drain_verdict_55": q["block"].get("verdict") if q.get("state") == "complete" else q.get("state"), "wall_s": cost}


def by_option(sets):
    """Per check and option: how many of the 8 sets with it and of the 8 without it pass."""
    out = {}
    for letter, *_ in LETTERS:
        out[letter] = [{"with": sum(sets[s]["checks"][i]["verdict"] == "pass" for s in sets if letter in s[1:]), "without": sum(sets[s]["checks"][i]["verdict"] == "pass" for s in sets if letter not in s[1:])} for i in range(len(cmp.CHECKS))]
    return out


def torque(t, sets):
    """RULES.md, "Couette torque"."""
    if "A" not in t:
        return {"answer": "missing"}
    out, terms = {}, ("mean_pressure", "dissipation", "viscous")
    for n, r in t.items():
        record = sets[n]["checks"][4]["value"] if n != "A" else checks(STEP1 / "A/setting.json")["checks"][4]["value"]
        m, a = r["mean_over_analytic"], t["A"]["mean_over_analytic"]
        out[n] = {"error": r["inner_relative_error"], "counts": r["largest_difference_to_solver_over_analytic"] <= 1e-6 and record is not None and abs(abs(r["inner_relative_error"]) - record) <= 1e-4,
                  "fails": abs(r["inner_relative_error"]) > cmp.TORQUE, "terms": {k: m[k] for k in terms}, "change_against_A": {k: m[k] - a[k] for k in ("solver", *terms)},
                  **{k: r[k] for k in ("wall_pairs_per_near_particle", "mean_pressure_near_wall_pa", "closest_particle_over_dp")}}
    bad = [x for n, x in out.items() if n != "A" and x["counts"] and x["fails"]]
    if not out["A"]["counts"] or not bad:
        answer = "no failing set was split" if out["A"]["counts"] else "cannot be told from the terms"
    else:
        ok = [k for k in terms if all(x["change_against_A"][k] / x["change_against_A"]["solver"] >= 2 / 3 for x in bad)]
        answer = ok[0] if len(ok) == 1 else "cannot be told from the terms"
    return {"answer": answer, "sets": out}


def evaluate(base):
    sets = {n: checks(STEP1 / "C/setting.json" if n == REUSED else base / "sets" / n / "setting.json") for n in SETS}
    kept = [n for n in SETS if sets[n]["answer"] == "kept"]
    f = base / "torque.json"
    res = {"basis": "LLM-built (M1-054); rules: RULES.md; limits: validation/metrics/scheme_change/README.md", "kept": kept, "dam_break_sets": dam_break_sets(kept),
           "answers": {a: [n for n in SETS if sets[n]["answer"] == a] for a in ("kept", "not kept", "cannot be told")},
           "stopped_runs": {"tank_q55": [n for n in SETS if any(x["run"] == "tank_q55" for x in sets[n]["stopped"])], "tank_flood": [n for n in SETS if any(x["run"] == "tank_flood" for x in sets[n]["stopped"])],
                            "other": [[n, x["run"]] for n in SETS for x in sets[n]["stopped"] if not x["run"].startswith("tank")]},
           "today": checks(STEP1 / "A/setting.json"), "sets": sets, "by_option": by_option(sets), "torque": torque(json.loads(f.read_text()), sets) if f.is_file() else {"answer": "missing"}, "dam_break": {}}
    for n in res["dam_break_sets"]:
        p = base / "dam_break" / n / "setting.json"
        if p.is_file():
            res["dam_break"][n] = cmp.compare(STEP1 / "A/setting.json", p)["dam_break"]
    return cmp.dam.m26.rounded(json.loads(json.dumps(res)))


def tables(res):
    mark = lambda v: cmp.num(v["value"]) if v["verdict"] == "pass" else f"**{v['verdict']}**" if v["value"] is None else f"**{cmp.num(v['value'])}, {v['verdict']}**"
    L = ["# M1-054: tables", "", "LLM-built (analyse.py). Limiter on in every set, one run per case. " + "; ".join(f"{k}: {w}" for k, w in WORDS.items()) + ". A: today's defaults (limiter off), from M1-032 step 1. LD: set C there.", "",
         "## The nine checks", "", "| set | answer | " + " | ".join(SHORT) + " |", "| --- |" + " --- |" * (len(SHORT) + 1), "| limit | | " + " | ".join(cmp.num(c[2]) for c in cmp.CHECKS) + " |"]
    L += [f"| {n} | {s['answer']} | " + " | ".join(mark(v) for v in s["checks"]) + " |" for n, s in {"A": res["today"], **res["sets"]}.items()]
    L += ["", "## Sets that pass, with the option / without it (of 8 each)", "", "| check | " + " | ".join(WORDS[k] for k in res["by_option"]) + " |", "| --- |" + " --- |" * len(WORDS)]
    L += [f"| {c} | " + " | ".join(f"{v[i]['with']} / {v[i]['without']}" for v in res["by_option"].values()) + " |" for i, c in enumerate(SHORT)]
    L += ["", "## Stopped runs", "", "| set | run | speed, m/s | found at step | first too-fast particle, step |", "| --- | --- | --- | --- | --- |"]
    L += [f"| {n} | {x['run']} | {cmp.num(x['speed_m_s'])} | {x['step']} | {x['first_particle']}, {x['first_step']} |" for n, s in res["sets"].items() for x in s["stopped"]]
    t = res["torque"]
    L += ["", f"## Couette torque in its terms: {t['answer']}", "", "Shares of the analytic torque, in percent. Change: against A.", "", "| set | error | counts | mean pressure | dissipation | viscous | change of the total | from pressure | from dissipation | from viscosity | wall pairs per near particle |", "| --- |" + " --- |" * 10]
    p = lambda v: f"{100 * v:+.2f}"
    for n, x in t.get("sets", {}).items():
        c = x["change_against_A"]
        L.append(f"| {n} | {p(x['error'])} | {'yes' if x['counts'] else '**no**'} | " + " | ".join(p(x["terms"][k]) for k in ("mean_pressure", "dissipation", "viscous")) + " | " + " | ".join(p(c[k]) for k in ("solver", "mean_pressure", "dissipation", "viscous")) + f" | {x['wall_pairs_per_near_particle']:.2f} |")
    L += ["", "## Dam break", ""]
    if res["dam_break"]:
        L += ["| score | " + " | ".join(["A", *res["dam_break"]]) + " |", "| --- |" + " --- |" * (1 + len(res["dam_break"]))]
        D = [next(iter(res["dam_break"].values()))["before"], *(d["after"] for d in res["dam_break"].values())]
        L += [f"| {k} | " + " | ".join(cmp.score_cell(d, k) for d in D) + " |" for k in cmp.dam.SCORES]
        L.append("| runs planned / with history / stopped | " + " | ".join(f"{d['runs_planned']} / {d.get('runs', 0)} / {d.get('stopped', 0)}" for d in D) + " |")
    else:
        L.append("Not run." if not res["dam_break_sets"] else "**Missing.**")
    return "\n".join(L) + "\n"


def check():
    global STEP1
    assert len(SETS) == 16 and len(SHORT) == len(cmp.CHECKS) and REUSED in SETS and set(TORQUE) <= {"A", *SETS}
    assert dam_break_sets([]) == [] and dam_break_sets(["LS"]) == ["LS"] and dam_break_sets(["LF", "LS", "LDSN", "LDSNF"]) == ["LS", "LDSN"] and dam_break_sets(["LN", "LF", "LDN"]) == ["LN", "LDN"]
    real = STEP1
    assert checks(real / "A/setting.json")["answer"] == "kept"
    c = checks(real / "C/setting.json")
    assert c["answer"] == "not kept" and [(x["run"], x["first_step"]) for x in c["stopped"]] == [("tank_q55", 931), ("tank_flood", 554)]
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        (t / "sets").mkdir()
        for n, o in SETS.items():
            cmp.fake_records(t / "sets", n, o)
        base = evaluate(t)
        assert base["answers"]["kept"] == [n for n in SETS if n != REUSED] and base["dam_break_sets"] == ["L", "LDS"], base["dam_break_sets"]
        f = t / "sets/LS/tank_flood.json"
        r = json.loads(f.read_text())
        f.write_text(json.dumps({"stage": r["stage"], "stopped": True, "reason": "error: max |u| = 2.5 m/s exceeds at step 10; first exceeding particle 7 at step 9", "case": r["case"]}))
        (t / "sets/LF/couette.json").unlink()
        e = evaluate(t)
        assert e["answers"]["not kept"] == ["LD", "LS"] and e["answers"]["cannot be told"] == ["LF"] and e["sets"]["LS"]["stopped"][0]["first_step"] == 9
        assert e["by_option"]["S"][8] == {"with": 7, "without": 7} and e["stopped_runs"]["tank_flood"] == ["LD", "LS"]
        assert "**stopped**" in tables(e)
    a = checks(real / "A/setting.json")["checks"][4]["value"]
    r = lambda err, p, d, v: {"mean_over_analytic": {"solver": 1 + err, "mean_pressure": p, "dissipation": d, "viscous": v}, "inner_relative_error": err, "largest_difference_to_solver_over_analytic": 1e-12,
                              "wall_pairs_per_near_particle": 1, "mean_pressure_near_wall_pa": 0, "closest_particle_over_dp": 0.5}
    s = {"L": {"checks": [{"value": 0.05}] * 9}}
    for x, want in ((r(0.05, 0, 0.0, 1.05), "viscous"), (r(0.05, 0.02, 0.0, 1.03), "cannot be told from the terms"), ({**r(0.05, 0, 0, 1.05), "largest_difference_to_solver_over_analytic": 1e-3}, "no failing set was split")):
        assert torque({"A": r(a, 0, 0, 1 + a), "L": x}, s)["answer"] == want, want
    print("check passed")


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        check()
    elif sys.argv[1:2] == ["--collect"]:
        collect(Path(sys.argv[2]))
    else:
        res = evaluate(HERE)
        (HERE / "summary.json").write_text(json.dumps(res, indent=1) + "\n")
        (HERE / "tables.md").write_text(tables(res))
        print(json.dumps(res["answers"]), res["torque"]["answer"], res["dam_break_sets"])
