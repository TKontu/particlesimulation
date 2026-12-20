#!/usr/bin/env python3
"""How far the splash figures scatter when only the rounding differs, and the parity tolerance that follows (M1-118). LLM-built (R26/A64), not expert-reviewed.

  drift_draws.py prepare DRIFT OUT [--dry-run]   no card: check program, case and start state of DRIFT, an earlier run.py drift; write them and eight start states to OUT
  drift_draws.py runs OUT [--dry-run]            in a gq lease on GPU 2 or 4: splash_4mm from each of the eight
  drift_draws.py judge OUT                       no card: the ten values, their spread, the tolerance by the rule; OUT/result.json and OUT/table.md
queue_drift_draws.sh calls the three in turn.

Each start state holds the same particles in another random order in memory, so the sums run in another order and only the rounding differs. The two
runs that exist count as draws too: the saved order (quick subset) and the cell order (drift).

Why this is no mode of run.py: there a run beside another process never passes, because its time is judged. Here no time is judged, and sharing a
card does not change what a run calculates. So these runs may share one, and they pass or fail no case.

Exit: 0 the spread is told, 1 it cannot be told (a run is stopped, missing, refused or has no value), 2 wrong call or OUT exists, 4 wrong program,
case or state, 7 no lease or wrong card."""
import argparse, copy, json, math, os, pathlib, shutil, signal, statistics, subprocess, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run
from run import need

CASE, SEEDS, CARDS = "splash_4mm", range(1, 9), ("2", "4")
TIME_LIMIT_S = 1800                                                                          # 135 s alone; another process may take most of the card
# Fixed by the planner on 2026-12-20, before any draw (README.md, Rounding drift).
FACTOR = 3 * math.sqrt(2)                                                                    # a comparison is the difference of two such runs
RULE = {"torque_nm": {"kind": "relative", "step": 0.005, "floor": 0.02, "most": 0.10},
        "put_back_pct": {"kind": "points", "step": 0.05, "floor": 0.1, "most": None}}


def tolerance_of(rule, values):
    """Spread and tolerance of one figure; relative: to the mean of the values. No tolerance when it would be above the most the rule allows."""
    mean = statistics.fmean(values)
    s = statistics.stdev(values) / (abs(mean) if rule["kind"] == "relative" else 1)
    up = round(math.ceil(FACTOR * s / rule["step"] - 1e-9) * rule["step"], 6)
    wide = max(up, rule["floor"])
    return {"kind": rule["kind"], "mean": mean, "smallest": min(values), "largest": max(values), "s": s, "three_sqrt2_s": FACTOR * s,
            "tolerance": None if rule["most"] is not None and wide > rule["most"] else wide}


def draws(out):
    """(seed, folder, start state)"""
    return [(k, out / f"draws/seed_{k}", out / f"start/seed_{k}.bin") for k in SEEDS]


def own_set():
    s = copy.deepcopy(run.load_set())
    s["cases"][CASE]["time_limit_s"] = TIME_LIMIT_S
    return s


def reorder(start, to, *how):
    r = subprocess.run([sys.executable, "-I", str(run.ROOT / run.REORDER), str(start), str(to), *how], capture_output=True, text=True)
    need(r.returncode == 0, 4, f"no start state from {start}: {r.stderr.strip()[-300:]}")
    return run.sha256(to)


def first_state(quick):
    return next(iter(sorted((quick / CASE / "states").glob("*.bin"))), None)


def check_source(s, drift):
    """Program, case and start state are those of the earlier drift. Its run.json has the SHA-256 of the program and of the scheme; the case file is compared
    with the one the set writes with that scheme, and the start state by making the drift's own cell order from it again."""
    need((drift / "run.json").is_file(), 2, f"{drift} holds no run of run.py drift")
    meta = json.loads((drift / "run.json").read_text())
    need(meta["mode"] == "drift", 2, f"{drift} is a run of run.py {meta['mode']}, not drift")
    quick = pathlib.Path(meta["quick"])
    program, case, start = drift / "program_binary", drift / f"cases/{CASE}.json", first_state(quick)
    for p in (program, quick / "program_binary"):
        need(p.is_file() and run.sha256(p) == meta["sha256"]["binary"], 4, f"{p} is not the program of {drift / 'run.json'}")
    need(meta["scheme_sha256"] == s["scheme"]["sha256"], 4, f"{drift} ran with another scheme")
    with tempfile.TemporaryDirectory() as t:
        made = run.write_cases(s, [CASE], pathlib.Path(t) / "cases")[CASE].read_bytes()
        for p in (case, quick / f"cases/{CASE}.json"):
            need(p.is_file() and p.read_bytes() == made, 4, f"{p} is not the case {CASE} of the set")
        need(start is not None, 4, f"no saved state in {quick / CASE / 'states'}")
        again = reorder(start, pathlib.Path(t) / "cell.bin")
    need(again == run.sha256(drift / f"{CASE}_cell_order.bin"), 4, f"{start} is not the start state of {drift}")
    for d in (quick / CASE, drift / CASE):
        need((d / "watch").is_dir(), 4, f"{d} is not judged yet: run.py judge {d.parent}")       # judging would write into the earlier run
    return meta, quick, program, case, start


def prepare(drift, out, dry):
    s, drift = own_set(), drift.absolute()
    if dry:
        quick = pathlib.Path(json.loads((drift / "run.json").read_text())["quick"]) if (drift / "run.json").is_file() else drift.parent / "<quick>"
        start = first_state(quick) or quick / CASE / "states/<first saved state>"
        print("cp", drift / "program_binary", out / "program_binary")
        print("cp", drift / f"cases/{CASE}.json", out / f"cases/{CASE}.json")
        for k, _, to in draws(out):
            print("python3 -I", run.ROOT / run.REORDER, start, to, "--shuffle", k)
        return 0
    need(not os.path.lexists(out), 2, f"{out} exists; nothing is written over")
    need(run.ROOT not in out.resolve().parents, 2, f"{out} lies in the repository; raw output stays outside git")
    meta, quick, program, case, start = check_source(s, drift)
    (out / "cases").mkdir(parents=True)
    (out / "start").mkdir()
    shutil.copy(program, out / "program_binary")
    shutil.copy(case, out / f"cases/{CASE}.json")
    states = {str(k): reorder(start, to, "--shuffle", str(k)) for k, _, to in draws(out)}
    need(len(set(states.values())) == len(states), 4, "two start states are the same")
    (out / "run.json").write_text(json.dumps({"mode": "drift draws", "drift": str(drift), "quick": str(quick), "revision": meta["revision"]["binary"], "start": str(start), "start_sha256": run.sha256(start),
                                              "sha256": {"binary": run.sha256(out / "program_binary"), "case": run.sha256(out / f"cases/{CASE}.json")}, "start_states_sha256": states}, indent=1) + "\n")
    print(f"{len(states)} start states in {out / 'start'}; program {meta['revision']['binary']}")
    return 0


def check_card(s):
    """A leased card that this work may use. Other processes on it are allowed."""
    need(os.environ.get("GQ_LEASE"), 7, "no gq lease: start this with queue_drift_draws.sh")
    card = os.environ.get("CUDA_VISIBLE_DEVICES", "")
    need(card in CARDS, 7, f"CUDA_VISIBLE_DEVICES is '{card}', only GPU {' or '.join(CARDS)}")
    r = subprocess.run(["nvidia-smi", "-i", card, "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True, timeout=60)
    need(r.returncode == 0 and r.stdout.strip() == s["device"], 7, f"card {card} is '{r.stdout.strip()}', not an {s['device']}")
    return card


def runs(out, dry):
    s = own_set()
    program, case, save = out / "program_binary", out / f"cases/{CASE}.json", s["cases"][CASE]["save_every_s"]
    if dry:
        for _, d, start in draws(out):
            print(*run.command(s, CASE, program, case, d, start, save), ">", d / "run.log", "2>&1")
        return 0
    need((out / "run.json").is_file(), 2, f"{out} holds no start states: call prepare first")
    need(not (out / "draws").exists(), 2, f"{out / 'draws'} exists; nothing is written over")
    meta, card = json.loads((out / "run.json").read_text()), check_card(s)
    need(meta["sha256"] == {"binary": run.sha256(program), "case": run.sha256(case)}, 4, "program or case changed since prepare")   # the lease may come hours later
    for k, _, start in draws(out):
        need(start.is_file() and run.sha256(start) == meta["start_states_sha256"][str(k)], 4, f"{start} changed since prepare")
    for _, d, start in draws(out):
        run.run_leg(s, CASE, program, case, d, card, start, save)
    return 0


def read_draw(s, name, d, revision, start=None):
    """One run with its figures; status done only if it is whole, of this program, from this start state, and gives a value of each figure."""
    leg, steps = run.read_leg(s, CASE, d), s["cases"][CASE]["steps"]
    q = {"run": name, "folder": str(d), "status": leg["status"], "why": leg["why"], "values": {}}
    bad = lambda why: {**q, "status": "refused", "why": why}
    if leg["status"] != "done":
        return q
    at = leg["record"]["scene"].get("steps_done", leg["record"]["scene"]["steps"])
    if at != steps:                                                                          # read_leg does not check this for a run that starts from a state
        return {**q, "status": "stopped", "why": f"{at} of {steps} steps"}
    if leg["revision"] != revision or leg["device"] != s["device"]:
        return bad(f"program {leg['revision']} on {leg['device']}, expected {revision} on {s['device']}")
    if start and json.loads((d / "leg.json").read_text())["state"] != str(start):
        return bad(f"it did not start from {start}")
    try:
        v = run.figures(s, CASE, d, leg)
    except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
        return bad(f"the judge failed: {type(e).__name__} {e}")
    if not all(isinstance(v.get(k), (int, float)) and math.isfinite(v[k]) for k in RULE):
        return bad(f"no value: {', '.join(f'{k} {v.get(k)}' for k in RULE)}")
    missed = [k for k, c in s["cases"][CASE]["checks"].items() if run.inside(c["limit"], v.get(k)) is not True]
    return {**q, "values": v, "outside_the_limits_of_the_case": missed}


def judge(out):
    need((out / "run.json").is_file(), 2, f"{out} holds no run of this command")
    s, meta = own_set(), json.loads((out / "run.json").read_text())
    quick, drift = pathlib.Path(meta["quick"]), pathlib.Path(meta["drift"])
    rows = [read_draw(s, name, d, meta["revision"], start) for name, d, start in
            [("saved order", quick / CASE, None), ("cell order", drift / CASE, None), *((f"shuffled, seed {k}", d, start) for k, d, start in draws(out))]]
    missing = [f"{q['run']}: {q['status']}: {q['why']}" for q in rows if q["status"] != "done"]
    figures = {} if missing else {k: tolerance_of(rule, [float(q["values"][k]) for q in rows]) for k, rule in RULE.items()}
    today = s["parity"]["tolerance"][CASE]
    result = {"note": run.NOTE, **meta, "told": not missing, "why_not": missing, "rule": {k: {**v, "factor": "3 sqrt(2)"} for k, v in RULE.items()}, "in_cases_json_today": today, "figures": figures, "runs": rows}
    percent = lambda k, v: "-" if v is None else f"{100 * v:.2f} %" if RULE[k]["kind"] == "relative" else f"{v:.4f} points"
    text = [f"# Splash, spread of the rounding drift\n\n{run.NOTE}. Program `{meta['revision']}`, case `{CASE}`. Ten runs that differ only in the order of the particles in memory. No time is judged; the card may have been shared.\n",
            run.table(["run", "torque [N m]", "put back [% of liquid]", "limits of the case"],
                      [[q["run"], *(run.show(q["values"][k]) for k in RULE), "missed: " + ", ".join(q["outside_the_limits_of_the_case"]) if q["outside_the_limits_of_the_case"] else "all met"] if q["status"] == "done"
                       else [q["run"], "-", "-", f"**{q['status']}**: {q['why']}"] for q in rows])]
    if missing:
        text += ["**The spread cannot be told,** so there is no tolerance:\n", *(f"- {w}" for w in missing), ""]
    else:
        line = lambda k, q: [k, f"{q['mean']:.5g}", f"{q['smallest']:.5g} to {q['largest']:.5g}", percent(k, q["s"]), percent(k, q["three_sqrt2_s"]), run.limit_text(today[k]) if k in today else "-",
                             "**none**" if q["tolerance"] is None else f"**{run.limit_text({q['kind']: q['tolerance']})}**"]
        text += ["## Tolerance by the rule\n", run.table(["figure", "mean", "range", "s", "3 x sqrt(2) x s", "in cases.json today", "by the rule"], [line(k, q) for k, q in figures.items()]),
                 "s: sample standard deviation over the ten values, of the torque relative to their mean. A comparison is the difference of two such runs, hence sqrt(2). Rounded up to the next 0.5 % or 0.05 points, "
                 "never below 2 % and 0.1 points. From ten values s itself is uncertain by about a quarter.\n"]
        text += [f"**{k} cannot serve as a parity figure:** 3 x sqrt(2) x s is {percent(k, q['three_sqrt2_s'])}, above {percent(k, RULE[k]['most'])}. No number is proposed.\n" for k, q in figures.items() if q["tolerance"] is None]
        text += ["The planner enters the numbers in `cases.json`; this script changes nothing there.\n"]
    (out / "result.json").write_text(json.dumps(result, indent=1) + "\n")
    (out / "table.md").write_text("\n".join(text))
    print("\n".join(text))
    return 1 if missing else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    for m in ("prepare", "runs", "judge"):
        q = sub.add_parser(m)
        if m == "prepare":
            q.add_argument("drift", type=pathlib.Path)
        q.add_argument("out", type=pathlib.Path)
        if m != "judge":
            q.add_argument("--dry-run", action="store_true")
    o = ap.parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))                                  # so that run_leg ends what it started
    out = o.out.absolute()
    try:
        return prepare(o.drift, out, o.dry_run) if o.mode == "prepare" else runs(out, o.dry_run) if o.mode == "runs" else judge(out)
    except run.Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main())
