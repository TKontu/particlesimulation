#!/usr/bin/env python3
"""Before/after table of two scheme settings: regressions against their limits, dam-break scores, run cost. LLM-built (M1-037). See README.md.

Usage: compare.py BEFORE/setting.json AFTER/setting.json --json OUT.json --md OUT.md
       compare.py --check      records with known answers
"""
import argparse, copy, importlib.util, json, math, tempfile
from pathlib import Path
from run_set import OPTIONS, REGRESSIONS, ROOT, inner

_spec = importlib.util.spec_from_file_location("dam_break_scores", ROOT / "validation/metrics/dam_break/dam_break_scores.py")
dam = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dam)

BLOCK = {"tank_fill+neighbours+wcsph": "wcsph", "couette": "couette", "tank_drain": "tank_drain", "dam_break": "dam_break"}
# Fixed from existing sources (README.md), not read from the records.
PRESSURE, DEPTHS = 0.02, [0.25, 0.5, 0.75]
REST_SPEED = 0.01 * math.sqrt(9.81 * 0.1)
PROFILE = TORQUE = 0.03
INTEGRITY = ("ledger_closes_every_step", "ids_unique", "no_non_finite", "no_escaped", "no_emit_deficit")


def largest(values):
    """Largest size; None if any is missing, so that a gap cannot pass."""
    return max(map(abs, values)) if values and all(isinstance(v, (int, float)) and math.isfinite(v) for v in values) else None


def pressure_error(b):
    s = b["pressure_samples"]
    return largest([x["relative_error"] for x in s]) if [x["depth_fraction"] for x in s] == DEPTHS else None


def profile_error(b):
    return largest([x["error_over_omega_r1"] if x["samples"] else None for x in b["profile"]])


def failed_integrity(b):
    return sum(b["acceptance"].get(k) is not True for k in INTEGRITY)


# run, check, limit (a number: |value| <= limit; a word: equal), value from the solver's block of the record
CHECKS = [("hydrostatic", "largest pressure error at 0.25, 0.5, 0.75 H", PRESSURE, pressure_error),
          ("hydrostatic", "fastest particle at rest, m/s", REST_SPEED, lambda b: largest([b["acceptance"]["residual_velocity_m_s"]])),
          ("hydrostatic", "particles lost", 0, lambda b: b["acceptance"]["initial_count"] - b["acceptance"]["final_count_inside_tank"]),
          ("couette", "largest profile error / (omega R1)", PROFILE, profile_error),
          ("couette", "inner torque error", TORQUE, lambda b: largest([b["torque"]["inner_relative_error"]])),
          ("couette", "particles lost", 0, lambda b: b["fluid_particles"] - b["final_fluid_inside_gap"]),
          ("tank_q55", "integrity checks failed, of 5", 0, failed_integrity),
          ("tank_flood", "integrity checks failed, of 5", 0, failed_integrity),
          ("tank_flood", "verdict at 160 mL/s", "flooding", lambda b: b["verdict"])]


def effective(rec):
    """The case as run: CLI overrides of the hydrostatic tank are only in the block's params."""
    c = copy.deepcopy(rec["case"])
    c["wcsph"] = {**(c.get("wcsph") or {}), **rec.get(BLOCK.get(rec["stage"]), {}).get("params", {})}
    return c


def scheme(case):
    return {k: case["wcsph"].get(k, off) for k, off in OPTIONS.items()}  # an option absent from an older record did not exist: off


def flat(x, at=""):
    if isinstance(x, dict):
        return {k: v for n, y in x.items() for k, v in flat(y, f"{at}.{n}" if at else n).items()}
    return {at: x}


def same(x, y):
    """Equal, or numbers apart by rounding only."""
    if isinstance(x, list) and isinstance(y, list):
        return len(x) == len(y) and all(map(same, x, y))
    return x == y or isinstance(x, float) and isinstance(y, float) and math.isclose(x, y, rel_tol=1e-12)


def other_fields(a, b):
    """Case fields, scheme options aside, that both state with different values."""
    a, b = flat(a), flat(b)
    return sorted(k for k in a.keys() & b.keys() if k.rpartition(".")[2] not in OPTIONS and not same(a[k], b[k]))


def load(path):
    """(setting, runs): per run its state ("complete", "stopped", "missing" or "refused"), the reason, the case as run and the cost."""
    path = Path(path)
    m = json.loads(path.read_text())
    runs = {}
    for r in m["runs"]:
        f = path.parent / r["record"] if r.get("record") else None
        e = runs[r["run"]] = {"state": "missing", "reason": r.get("reason", "no run record"), "entry": r}
        if f is None or not f.is_file():
            continue
        try:
            rec = json.loads(f.read_text())
        except ValueError:
            e.update(state="refused", reason="run record is not readable JSON")
            continue
        case = e["case"] = effective(rec)
        b = rec.get(BLOCK.get(rec["stage"]), {})
        mem = b.get("device_memory", {})
        e["cost"] = {"steps": b.get("steps"), "wall_s": b.get("wall_time_s", rec.get("elapsed_wall_time_s")), "peak_mb": mem.get("peak_used_bytes", 0) / 1e6 or None,
                     "device": rec.get("device", {}).get("name"), "code": rec.get("code_revision")}
        flooded = b.get("verdict") == "flooding"  # the tank stops itself then, by design
        if rec.get("stopped"):
            e.update(state="stopped", reason=rec["reason"])
        elif b.get("steps") is None or (b["steps"] < b["derived"]["steps"] and not flooded):
            e.update(state="stopped", reason="record ends before the planned steps")
        else:
            e.update(state="complete", reason=None)
        if m.get("smoke"):
            e.update(state="refused", reason="smoke run")
        elif scheme(case) != {**OPTIONS, **m["options"]}:
            e.update(state="refused", reason="the record has other scheme options than the setting")
        elif r["run"] in REGRESSIONS:
            base = inner(json.loads((ROOT / REGRESSIONS[r["run"]]).read_text()))[1]
            if diff := other_fields(base, case):
                e.update(state="refused", reason=f"not the regression case, differs in {', '.join(diff)}")
            e["block"] = b
    return m, runs


def judge(value, limit):
    if value is None:
        return False
    return value == limit if isinstance(limit, str) else abs(value) <= limit


def regression(runs, name, limit, value_of):
    e = runs.get(name, {"state": "missing", "reason": "not in the set"})
    if e["state"] != "complete":
        return {"value": None, "verdict": e["state"], "reason": e["reason"]}
    try:
        value = value_of(e["block"])
    except (KeyError, TypeError) as x:
        return {"value": None, "verdict": "fail", "reason": f"record lacks {x}"}
    return {"value": value, "verdict": "pass" if judge(value, limit) else "fail", **({"reason": "value missing or not a number"} if value is None else {})}


def dam_scores(path, runs):
    """Scores of the dam-break runs of one setting; histories are read one at a time."""
    done, left, setting = [], {}, None
    for n, e in ((n, e) for n, e in runs.items() if n.startswith("dam_break")):
        h = e["entry"].get("history")
        if e["state"] in ("missing", "refused") or not h or not (Path(path).parent / h).is_file():
            left[n] = e["reason"] or "no history"
            continue
        c = e["case"]
        s = {"spacing_m": c["spacing_m"], "c0_m_s": c["sound_speed_m_s"],
             "probes": {"line": "p_s1_pa", **({"area": "pa_s1_pa"} if any(p["name"] == "s1" and p.get("sensor_diameter_m") for p in c["probes"]) else {})}}
        if setting not in (None, s):
            raise SystemExit(f"{path}: the dam-break runs differ in spacing, c0 or probes")
        setting = s
        try:
            done.append(dam.load_run(e["entry"], s, Path(path).parent))
        except (ValueError, IndexError, KeyError) as x:
            left[n] = f"history not readable: {x}"
    out = {"setting": setting, "runs_planned": len(done) + len(left), "not_scored": left}
    if done:
        s = dam.score_set(done)
        short = s["verdict"] == "pass" and left
        out.update(scores=s["scores"], verdict="not decided" if short else s["verdict"], runs=s["runs"], stopped=s["stopped"], front_speed=s["front_speed"], probes=s["probes"],
                   probe_for_verdicts=s["probe_for_verdicts"], per_run=done)
    else:
        out["verdict"] = "missing"
    return out


def compare(before, after):
    paths = {"before": before, "after": after}
    sets = {k: load(p) for k, p in paths.items()}
    out = {"basis": "LLM-built (M1-037); limits and their sources: validation/metrics/scheme_change/README.md", "settings": {}, "regressions": [], "dam_break": {}, "cost": [], "differences": {}}
    for k, (m, runs) in sets.items():
        out["settings"][k] = {"name": m["name"], "options": {**OPTIONS, **m["options"]}, "smoke": m.get("smoke", False),
                              "code": sorted({e["cost"]["code"] for e in runs.values() if e.get("cost", {}).get("code")}), "binary_sha256": m.get("binary_sha256")}
        out["dam_break"][k] = dam_scores(paths[k], runs)
    for n, label, limit, value_of in CHECKS:
        out["regressions"].append({"run": n, "check": label, "limit": limit, **{k: regression(runs, n, limit, value_of) for k, (_, runs) in sets.items()}})
    out["regressions_pass"] = {k: all(r[k]["verdict"] == "pass" for r in out["regressions"]) for k in sets}
    (b, a) = (sets[k][1] for k in ("before", "after"))
    for n in dict.fromkeys([*REGRESSIONS, *b, *a]):
        out["cost"].append({"run": n, **{k: {"state": r.get(n, {}).get("state", "missing"), **r.get(n, {}).get("cost", {})} for k, r in (("before", b), ("after", a))}})
        if "case" in b.get(n, {}) and "case" in a.get(n, {}) and (d := other_fields(b[n]["case"], a[n]["case"])):
            out["differences"][n] = d
    # The steady drain is not a regression: it has never passed (M1-011). Shown so that a change in it is seen.
    out["drain_verdict_55_ml_s"] = {k: r["tank_q55"]["block"].get("verdict") if r.get("tank_q55", {}).get("state") == "complete" else "missing" for k, (_, r) in sets.items()}
    return dam.m26.rounded(json.loads(json.dumps(out)))


def num(v, digits=3):
    return "-" if v is None else v if isinstance(v, str) else f"{v:.{digits}g}"


def score_cell(d, key):
    if "scores" not in d:
        return "**missing**"
    v = d["scores"][key]
    p = d["probes"].get(d["probe_for_verdicts"], {})
    stat = {"front": [d["front_speed"]], "impulse": [p.get("impulse_a_mb_s"), p.get("impulse_b_mb_s")], "area_peak": [p.get("raw_peak_mb_complete_window")] if d["probe_for_verdicts"] == "area" else [],
            "later": [p.get("later_mean_over_measured_median")]}[key]
    text = " / ".join(f"{q['median']:.4g} ({q['min']:.4g}-{q['max']:.4g}), n {q['n']}" for q in stat if q and q["n"])
    return " ".join(x for x in (text, f"**{v['verdict']}**", "(n < 3)" if v.get("n_below_3") else "", f"({v['reason']})" if "reason" in v else "") if x)


def table(o):
    S, D = o["settings"], o["dam_break"]
    on = lambda k: ", ".join(f"{n} {json.dumps(v)}" for n, v in S[k]["options"].items() if v != OPTIONS[n]) or "all options off"
    L = [f"# Scheme change: {S['before']['name']} against {S['after']['name']}", "", "LLM-built table (validation/metrics/scheme_change/compare.py). A missing, stopped, refused or smoke run is never a pass.", ""]
    for k in S:
        L.append(f"- **{k}**: {on(k)}. Code: {', '.join(c[:12] for c in S[k]['code']) or 'unknown'}.{' SMOKE SET.' if S[k]['smoke'] else ''}")
    L += ["", "## Regressions", "", "| run | check | limit | before | after |", "| --- | --- | --- | --- | --- |"]
    for r in o["regressions"]:
        L.append(f"| {r['run']} | {r['check']} | {num(r['limit'])} | " + " | ".join(" ".join(x for x in (num(r[k]["value"]) if r[k]["value"] is not None else "", f"**{r[k]['verdict']}**") if x) for k in S) + " |")
    L.append("| **all** | | | " + " | ".join("**pass**" if o["regressions_pass"][k] else "**not passed**" for k in S) + " |")
    L += ["", f"Drain at 55 mL/s, not a regression (never steady so far): {o['drain_verdict_55_ml_s']['before']} before, {o['drain_verdict_55_ml_s']['after']} after."]
    L += ["", "## Dam-break scores", "", "Median (min-max) over the scored runs.", "", "| score | limit | before | after |", "| --- | --- | --- | --- |"]
    band = lambda b: f"{b[0]:.3g}-{b[1]:.3g}"
    for key, label, limit in (("front", "front speed / sqrt(gH)", band(dam.FRONT_BAND)), ("impulse", "impulse, paper's definition / 88 ms, mb s", band(dam.IMPULSE_BAND) + ", both"),
                              ("area_peak", "sensor-area peak, mb", band(dam.PEAK_BAND)), ("later", "pressure 10-88 ms / measured", band(dam.LATER_BAND))):
        L.append(f"| {label} | {limit} | {score_cell(D['before'], key)} | {score_cell(D['after'], key)} |")
    L.append("| **all four** | | " + " | ".join(f"**{D[k]['verdict']}**" for k in S) + " |")
    L.append("| runs scored / planned, stopped | | " + " | ".join(f"{D[k].get('runs', 0)} / {D[k]['runs_planned']}, {D[k].get('stopped', 0)}" for k in S) + " |")
    L += ["", "## Cost", "", "Peak memory is the fall in free device memory, so other processes on the device add to it.", "",
          "| run | steps before | steps after | wall s before | wall s after | peak MB before | peak MB after |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for c in o["cost"]:
        cell = lambda k, f: num(c[k].get(f), 6 if f == "steps" else 4) if c[k].get(f) is not None else c[k]["state"]
        L.append(f"| {c['run']} | " + " | ".join(cell(k, f) for f in ("steps", "wall_s", "peak_mb") for k in S) + " |")
    L.append("| **sum, runs with a time** | | | " + " | ".join(f"{sum(c[k].get('wall_s') or 0 for c in o['cost']):.0f} ({sum(c[k].get('wall_s') is not None for c in o['cost'])} runs)" for k in S) + " | | |")
    devices = {k: sorted({c[k]["device"] for c in o["cost"] if c[k].get("device")}) for k in S}
    L += ["", f"Device: {', '.join(devices['before']) or 'unknown'} before, {', '.join(devices['after']) or 'unknown'} after."]
    why = [(k, r["run"], r[k]["reason"]) for r in o["regressions"] for k in S if "reason" in r[k]] + [(k, n, w) for k in S for n, w in D[k]["not_scored"].items()]
    why += [(k, r["run"], "stopped early") for k in S for r in D[k].get("per_run", []) if r["stopped"]]
    if why:
        L += ["", "## Missing, stopped or refused", "", *(f"- {k}, {n}: {w}" for k, n, w in dict.fromkeys(why))]
    if o["differences"]:
        L += ["", "## Other case fields that differ", "", "The change is not the scheme alone:", "", *(f"- {n}: {', '.join(d)}" for n, d in o["differences"].items())]
    return "\n".join(L) + "\n"


def fake_records(d, name, options=None):
    """A full set of records with known values: 1 % pressure error, 1 % torque error, a dam break that meets every score."""
    import numpy as np
    from run_set import make_cases
    o = {**OPTIONS, **(options or {})}
    d = d / name
    d.mkdir()
    runs = []
    for n, c in make_cases(o, "dp5_c80", 3, None, False).items():
        stage, case = inner(c)
        b = {"steps": 10, "derived": {"steps": 10}, "params": case["wcsph"], "wall_time_s": 5.0, "device_memory": {"peak_used_bytes": 70e6}}
        if stage == "hydrostatic":
            b.update(pressure_samples=[{"depth_fraction": f, "relative_error": -0.01} for f in DEPTHS], acceptance={"residual_velocity_m_s": 1e-5, "initial_count": 9, "final_count_inside_tank": 9})
        elif stage == "couette":
            b.update(profile=[{"samples": 4, "error_over_omega_r1": 0.002}], torque={"inner_relative_error": 0.01}, fluid_particles=9, final_fluid_inside_gap=9)
        elif stage == "tank_drain":
            b.update(steps=8, verdict="flooding", acceptance=dict.fromkeys(INTEGRITY, True))
        stage_name, key = ("tank_fill+neighbours+wcsph", "wcsph") if stage == "hydrostatic" else (stage, stage)
        (d / f"{n}.json").write_text(json.dumps({"stage": stage_name, "case": case, key: b, "code_revision": "x", "device": {"name": "none"}}))
        runs.append({"run": n, "record": f"{n}.json", **({"history": f"{n}.csv"} if stage == "dam_break" else {})})
        if stage == "dam_break":
            t = np.arange(0, 0.56, 1e-4)
            ms = 1e3 * (t - 0.43)
            p = np.where(ms < 0, 0, np.maximum(dam.m27.curve(dam.m27.CMED, ms), np.interp(ms, [0, 1.5, 3, 4.5], [5.1, 60, 91.44, 70], right=0))) * 100
            x = np.where(ms >= 0, dam.LX, np.minimum(0.6 + 1.56 * math.sqrt(dam.G * dam.H) * np.maximum(t - 1 / dam.TS, 0), dam.LX - 0.02))
            (d / f"{n}.csv").write_text("t_s,front_x_m,p_s1_pa,pa_s1_pa\n" + "".join(f"{a},{b},{c},{c}\n" for a, b, c in zip(t, x, p)))
    (d / "setting.json").write_text(json.dumps({"name": name, "options": o, "smoke": False, "runs": runs}))
    return d / "setting.json"


def check():
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        before = fake_records(t, "good")
        o = compare(before, before)
        assert o["regressions_pass"] == {"before": True, "after": True} and o["dam_break"]["after"]["verdict"] == "pass" and not o["differences"], o
        cases = 0

        def broken(run, change):
            """One record of a good set changed (None: removed); returns the comparison and that run's verdicts after."""
            nonlocal cases
            cases += 1
            s = fake_records(t, f"bad{cases}", {"density_diffusion_delta": 0.1})
            f = s.parent / f"{run}.json"
            if change is None:
                f.unlink()
            else:
                rec = json.loads(f.read_text())
                new = change(rec)  # in place, or a whole new record
                f.write_text(json.dumps(new if isinstance(new, dict) and "stage" in new else rec))
            o = compare(before, s)
            assert o["regressions_pass"]["before"] and o["dam_break"]["before"]["verdict"] == "pass"
            table(o)
            return o, [r["after"]["verdict"] for r in o["regressions"] if r["run"] == run]

        # A failing regression: one value over its limit, or not a number, or a limit loosened in the case.
        for run, change, want in (
                ("hydrostatic", lambda r: r["wcsph"]["pressure_samples"][1].update(relative_error=-0.021), ["fail", "pass", "pass"]),
                ("hydrostatic", lambda r: r["wcsph"]["pressure_samples"][1].update(relative_error=None), ["fail", "pass", "pass"]),
                ("hydrostatic", lambda r: r["wcsph"]["pressure_samples"].pop(), ["fail", "pass", "pass"]),
                ("hydrostatic", lambda r: r["wcsph"]["acceptance"].update(residual_velocity_m_s=0.0100), ["pass", "fail", "pass"]),
                ("hydrostatic", lambda r: r["wcsph"]["params"].update(pressure_tolerance=0.5), ["refused"] * 3),
                ("couette", lambda r: r["couette"]["torque"].update(inner_relative_error=-0.355), ["pass", "fail", "pass"]),
                ("couette", lambda r: r["couette"].update(final_fluid_inside_gap=8), ["pass", "pass", "fail"]),
                ("couette", lambda r: r["couette"].pop("torque"), ["pass", "fail", "pass"]),
                ("tank_q55", lambda r: r["tank_drain"]["acceptance"].pop("ids_unique"), ["fail"]),
                ("tank_flood", lambda r: r["tank_drain"].update(verdict="steady", steps=10), ["pass", "fail"]),
                # Stopped, missing, another setting.
                ("couette", lambda r: {"stage": "couette", "stopped": True, "reason": "guard", "case": r["case"]}, ["stopped"] * 3),
                ("couette", lambda r: r["couette"].update(steps=9), ["stopped"] * 3),
                ("couette", None, ["missing"] * 3),
                ("couette", lambda r: r["couette"]["params"].update(density_diffusion_delta=0.0), ["refused"] * 3)):
            o, got = broken(run, change)
            assert got == want and not o["regressions_pass"]["after"], (run, got, want)
        # Dam break: a stopped or missing run leaves the set undecided although the other runs pass every score.
        o, _ = broken("dam_break_nom", None)
        assert o["dam_break"]["after"]["verdict"] == "not decided" and o["dam_break"]["after"]["runs"] == 2 and "dam_break_nom" in o["dam_break"]["after"]["not_scored"]
        o, _ = broken("dam_break_nom", lambda r: {"stage": "dam_break", "stopped": True, "reason": "guard", "case": r["case"]})
        assert o["dam_break"]["after"]["verdict"] == "not decided" and o["dam_break"]["after"]["stopped"] == 1 and "stopped early" in table(o)
        # A smoke set passes nothing; another c0 or end time is named.
        s = fake_records(t, "smoke")
        s.write_text(json.dumps({**json.loads(s.read_text()), "smoke": True}))
        o = compare(before, s)
        assert {r["after"]["verdict"] for r in o["regressions"]} == {"refused"} and o["dam_break"]["after"]["verdict"] == "missing"
        o, _ = broken("dam_break_nom", lambda r: r["dam_break"]["params"].update(end_time_s=1.2))
        assert o["differences"] == {"dam_break_nom": ["wcsph.end_time_s"]} and "not the scheme alone" in table(o)
        # The solver writes a number back one rounding step off; a stop record keeps the case's own. That is no difference, but a draw's change of 1e-6 is.
        nudge = lambda f: lambda r: r["dam_break"]["params"].update(end_time_s=f(r["dam_break"]["params"]["end_time_s"]))
        assert not broken("dam_break_nom", nudge(lambda v: math.nextafter(v, 0)))[0]["differences"]
        assert broken("dam_break_nom", nudge(lambda v: v * (1 + 1e-6)))[0]["differences"] == {"dam_break_nom": ["wcsph.end_time_s"]}
    print("check passed")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("before", nargs="?"); p.add_argument("after", nargs="?")
    p.add_argument("--json"); p.add_argument("--md"); p.add_argument("--check", action="store_true")
    a = p.parse_args()
    if a.check:
        check()
    elif a.before and a.after and a.json and a.md:
        o = compare(a.before, a.after)
        Path(a.json).write_text(json.dumps(o, indent=1) + "\n")
        Path(a.md).write_text(table(o))
        print(f"regressions pass: {o['regressions_pass']}; dam break: { {k: d['verdict'] for k, d in o['dam_break'].items()} }")
    else:
        p.error("give BEFORE, AFTER, --json and --md, or --check")
