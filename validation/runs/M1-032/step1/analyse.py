#!/usr/bin/env python3
"""Tables and answers of M1-032 step 1 by RULES.md. LLM-built (R25/A24). All limits and scores come from scheme_change/compare.py.

Usage: analyse.py --collect RAW   raw folders of run.sh -> sets/ (records unchanged; dam-break histories: every sample, four columns, gzipped)
       analyse.py                 sets/ -> comparison_{AB,AC,BC}.json/.md, summary.json, tables.md
       analyse.py --check         sets with known answers
"""
import csv, gzip, io, itertools, json, re, shutil, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "metrics/scheme_change"))
import compare as cmp

SETS, STILL = ("A", "B", "C"), ("limiter", "shifting", "m1029_options")
NAMES = {"A": "A, today's defaults", "B": "B, density diffusion", "C": "C, density diffusion and limiter", "limiter": "limiter alone", "shifting": "shifting alone", "m1029_options": "M1-029 option set"}
COLUMNS = ("t_s", "front_x_m", "p_s1_pa", "pa_s1_pa")


def collect(raw, out):
    for n in SETS + STILL:
        s, d = raw / n, out / n
        d.mkdir(parents=True, exist_ok=True)
        m = json.loads((s / "setting.json").read_text())
        for r in m["runs"]:
            if (s / r["record"]).is_file():
                shutil.copyfile(s / r["record"], d / r["record"])
            if "history" in r:
                h = s / r["history"]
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


def answer(o):
    """RULES.md: only the nine regression checks decide."""
    at = lambda side, words: [f"{r['run']}: {r['check']}" for r in o["regressions"] if r[side]["verdict"] in words]
    out = {"failed_or_stopped_before": at("before", ("fail", "stopped")), "failed_or_stopped_after": at("after", ("fail", "stopped")),
           "missing": sorted({*at("before", ("missing", "refused")), *at("after", ("missing", "refused"))})}
    bad = out["failed_or_stopped_before"] or out["failed_or_stopped_after"]
    out["answer"] = "not kept" if bad else "cannot be told" if out["missing"] else "kept"
    return out


def values(d):
    """label -> per-run values behind each dam-break score, on the probe that gives the verdict"""
    v = {}
    for r in d.get("per_run", []):
        if "speed" in r["front"]:
            v.setdefault("front speed", []).append(r["front"]["speed"])
        for k, f in (("impulse", "a_mb_s"), ("impulse", "b_mb_s"), ("later", "mean_over_measured_median")):
            if r[k]["verdict"] in ("pass", "fail"):
                v.setdefault(f"{k} {f}", []).append(r[k][f])
        if r["area_peak"].get("mb") is not None and not r["area_peak"].get("lower_bound"):
            v.setdefault("area peak", []).append(r["area_peak"]["mb"])
    return v


def depends(o, ab, ac):
    """Does the result depend on the limiter? o: the B-C comparison; ab, ac: the two answers."""
    diff = [f"{r['run']}: {r['check']}" for r in o["regressions"] if r["before"]["verdict"] != r["after"]["verdict"]]
    d = o["dam_break"]
    word = lambda k, s: d[k].get("scores", {}).get(s, {}).get("verdict", "missing")
    dam = [f"{s}: {word('before', s)} / {word('after', s)}" for s in cmp.dam.SCORES if word("before", s) != word("after", s)]
    if d["before"].get("stopped") != d["after"].get("stopped"):
        dam.append(f"stopped runs: {d['before'].get('stopped')} / {d['after'].get('stopped')}")
    x, y = values(d["before"]), values(d["after"])
    dam += [f"{k}: ranges do not overlap" for k in x if k in y and (max(x[k]) < min(y[k]) or max(y[k]) < min(x[k]))]
    return {"acceptance": ab["answer"] != ac["answer"] or bool(diff), "regression_verdicts_that_differ": diff, "dam_break": bool(dam), "dam_break_differences": dam}


def still(path):
    """The three hydrostatic checks of one setting, and the largest speed of the last 0.25 s (no verdict)."""
    _, runs = cmp.load(path)
    out = {label: cmp.regression(runs, n, limit, f) for n, label, limit, f in cmp.CHECKS if n == "hydrostatic"}
    e = runs["hydrostatic"]
    if e["state"] == "complete":
        h, end = e["block"]["max_speed_history_m_s"], e["block"]["params"]["end_time_s"]
        out["largest_speed_last_0.25_s"] = max(v for t, v in h if t >= end - 0.25)
    return {"state": e["state"], "reason": e["reason"], **out}


def stops(sets):
    """Stopped runs; the step comes from the solver's message, the last sample of a dam break from its history."""
    out = []
    for n, d in sets.items():
        _, runs = cmp.load(d / "setting.json")
        for r, e in runs.items():
            if e["state"] == "stopped":
                x = {"set": n, "run": r, "reason": e["reason"], "wall_s": e.get("cost", {}).get("wall_s")}
                if at := re.search(r"at step (\d+)", e["reason"]):
                    x["steps"] = int(at[1])
                h = d / e["entry"].get("history", "none")
                if h.is_file():
                    with gzip.open(h, "rt") as f:
                        t = [float(row[0]) for row in itertools.islice(csv.reader(f), 1, None)]
                    x["last_sample_s"] = t[-1]
                out.append(x)
    return out


def evaluate(base, out):
    s = {n: base / n for n in SETS + STILL}
    pairs = {p: cmp.compare(s[p[0]] / "setting.json", s[p[1]] / "setting.json") for p in ("AB", "AC", "BC")}
    for p, o in pairs.items():
        (out / f"comparison_{p}.json").write_text(json.dumps(o, indent=1) + "\n")
        (out / f"comparison_{p}.md").write_text(cmp.table(o))
    res = {"basis": "LLM-built (M1-032 step 1); rules: RULES.md; limits: validation/metrics/scheme_change/README.md", "answers": {"B": answer(pairs["AB"]), "C": answer(pairs["AC"])}}
    res["depends_on_limiter"] = depends(pairs["BC"], res["answers"]["B"], res["answers"]["C"])
    res["still_water"] = {n: still(s[n] / "setting.json") for n in s}
    res["stopped_runs"] = stops(s)
    res = cmp.dam.m26.rounded(json.loads(json.dumps(res)))
    (out / "summary.json").write_text(json.dumps(res, indent=1) + "\n")
    (out / "tables.md").write_text(tables(res, pairs))
    return res


def tables(res, pairs):
    cell = lambda v: " ".join(x for x in (cmp.num(v["value"]) if v["value"] is not None else "", v["verdict"]) if x)
    L = ["# M1-032 step 1: tables", "", "LLM-built (analyse.py). One run per regression and setting, three draws of the dam break. n: runs behind a value.", "", "## Regressions", "",
         "| run | check | limit | A | B | C |", "| --- | --- | --- | --- | --- | --- |"]
    for b, c in zip(pairs["AB"]["regressions"], pairs["AC"]["regressions"]):
        L.append(f"| {b['run']} | {b['check']} | {cmp.num(b['limit'])} | {cell(b['before'])} | {cell(b['after'])} | {cell(c['after'])} |")
    D = {"A": pairs["AB"]["dam_break"]["before"], "B": pairs["AB"]["dam_break"]["after"], "C": pairs["AC"]["dam_break"]["after"]}
    L += ["", "## Dam break, median (range)", "", "| score | A | B | C |", "| --- | --- | --- | --- |"]
    for k in cmp.dam.SCORES:
        L.append(f"| {k} | " + " | ".join(cmp.score_cell(D[n], k) for n in D) + " |")
    L.append("| runs planned / with history / stopped | " + " | ".join(f"{d['runs_planned']} / {d.get('runs', 0)} / {d.get('stopped', 0)}" for d in D.values()) + " |")
    L += ["", "## Still water", "", "| setting | pressure error (limit 2 %) | fastest particle at the end, mm/s (limit 9.90) | speed limit | largest in the last 0.25 s, mm/s | particles lost |", "| --- | --- | --- | --- | --- | --- |"]
    p, v, n = (c[1] for c in cmp.CHECKS if c[0] == "hydrostatic")
    mm = lambda x: "-" if x is None else f"{1e3 * x:.3g}"
    for k, r in res["still_water"].items():
        word = {"pass": "passes", "fail": "does not pass"}.get(r[v]["verdict"], r[v]["verdict"])
        e = r[p]["value"]
        L.append(f"| {NAMES[k]} | {'-' if e is None else f'{100 * e:.2f} %'} | {mm(r[v]['value'])} | **{word}** | {mm(r.get('largest_speed_last_0.25_s'))} | {cmp.num(r[n]['value'])} |")
    L += ["", "## Cost", "", "| run | A steps | B steps | C steps | A wall s | B wall s | C wall s | A ms/step | B ms/step | C ms/step |", "| --- |" + " --- |" * 9]
    rows = {"A": {c["run"]: c["before"] for c in pairs["AB"]["cost"]}, "B": {c["run"]: c["after"] for c in pairs["AB"]["cost"]}, "C": {c["run"]: c["after"] for c in pairs["AC"]["cost"]}}
    count = {(x["set"], x["run"]): x.get("steps") for x in res["stopped_runs"]}
    for run in rows["A"]:
        steps = {k: rows[k][run].get("steps") or count.get((k, run)) for k in rows}
        wall = {k: rows[k][run].get("wall_s") for k in rows}
        mark = lambda k: " (stopped)" if rows[k][run]["state"] == "stopped" else ""
        L.append(f"| {run} | " + " | ".join([f"{steps[k] or '-'}{mark(k)}" for k in rows] + [f"{wall[k]:.0f}" if wall[k] else "-" for k in rows] +
                                          [f"{1e3 * wall[k] / steps[k]:.1f}" if wall[k] and steps[k] else "-" for k in rows]) + " |")
    L.append("| **sum** | | | | " + " | ".join(f"{sum(r.get('wall_s') or 0 for r in rows[k].values()):.0f}" for k in rows) + " | | | |")
    L += ["", "## Stopped runs", "", *([f"- {x['set']}, {x['run']}: {x['reason']}" + (f" (last sample {x['last_sample_s']:.3f} s)" if "last_sample_s" in x else "") for x in res["stopped_runs"]] or ["None."])]
    return "\n".join(L) + "\n"


def check():
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        paths = {n: cmp.fake_records(t, n, o) for n, o in (("A", {}), ("B", {"density_diffusion_delta": 0.1}), ("C", {"density_diffusion_delta": 0.1, "riemann_dissipation_limiter": True}))}

        def edit(n, run, change):
            f = t / n / f"{run}.json"
            old = f.read_text()
            rec = json.loads(old)
            f.write_text(json.dumps(change(rec) or rec))
            return lambda: f.write_text(old)

        def ask():
            o = {p: cmp.compare(paths[p[0]], paths[p[1]]) for p in ("AB", "AC", "BC")}
            b, c = answer(o["AB"]), answer(o["AC"])
            return b["answer"], c["answer"], depends(o["BC"], b, c)

        b, c, d = ask()
        assert (b, c, d["acceptance"], d["dam_break"]) == ("kept", "kept", False, False)
        stop = lambda r: {"stage": r["stage"], "stopped": True, "reason": "guard", "case": r["case"]}
        fast = lambda r: r["wcsph"]["acceptance"].update(residual_velocity_m_s=0.02)
        for n, run, change, want in (("B", "hydrostatic", fast, ("not kept", "kept", True, False)), ("A", "hydrostatic", fast, ("not kept", "not kept", False, False)),
                                     ("C", "couette", stop, ("kept", "not kept", True, False)), ("C", "dam_break_nom", stop, ("kept", "kept", False, True))):
            undo = edit(n, run, change)
            b, c, d = ask()
            assert (b, c, d["acceptance"], d["dam_break"]) == want, (n, run, b, c, d)
            undo()
        f = t / "B/couette.json"
        f.unlink()
        assert ask()[0] == "cannot be told"
    print("check passed")


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        check()
    elif sys.argv[1:2] == ["--collect"]:
        collect(Path(sys.argv[2]), HERE / "sets")
    else:
        r = evaluate(HERE / "sets", HERE)
        print({k: v["answer"] for k, v in r["answers"].items()}, r["depends_on_limiter"])
