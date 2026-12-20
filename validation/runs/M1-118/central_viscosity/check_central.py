#!/usr/bin/env python3
"""The central viscosity form with the exact wall map on a card (M1-118): cases, runs and the word by RULES.md. LLM-built (R26/A73), not expert-reviewed.

  check_central.py prepare PROGRAM OUT        no card: the four case files to OUT/cases, each read by the program
  check_central.py runs OUT [--dry-run]       in a gq lease on GPU 2 or 4: the four runs, one after the other
  check_central.py watch DIR COMMAND...       in that lease: the GPU tests, with a log of who is on the card in DIR; the exit code is that of COMMAND
  check_central.py judge OUT                  no card: OUT/result.json and OUT/table.md
run_central_check.sh calls them in turn.

Exit: 0 kept, 1 rejected, 3 cannot be told; 2 wrong call, 4 wrong program or case, 7 no lease or wrong card."""
import contextlib, copy, json, math, os, pathlib, re, signal, subprocess, sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path[:0] = [str(ROOT / "validation/metrics/small_set"), str(ROOT / "validation/runs/M1-115/stage_marks")]
import compare_stage_check, run
from run import need

FORM = {"viscosity_form": "monaghan_central", "viscous_cfl": 0.05}
# Run: (case of the small set, whether the form is on). In the order of the runs.
RUNS = {"couette_050": ("couette_050", True), "couette_100": ("couette_050", True), "splash_locked": ("splash_4mm", False), "splash_central": ("splash_4mm", True)}
# couette_100 beside the case at 0.5 mm: RULES.md says why.
COARSE = {"spacing_m": 0.001, "length_z_m": 0.010, "sample_radii_m": [0.013, 0.014, 0.015, 0.016, 0.017], "sample_every_steps": 12}
# Predictions (value, margin): shear_torque/NOTES.md; RULES.md.
TORQUE_050, TORQUE_100, PROFILE_050, PROFILE_AT_M, EQUAL_PCT = (-0.8, 1.0), (2.3, 1.0), (2.0, 0.5), 0.012, 0.1
RISE_PCT, DRIFT_POINTS = (0.0, 7.6), 5.0
OWN_TESTS = ["gpu_rates_and_loads_are_those_of_the_host", "gpu_reach_test_changes_nothing_in_a_ring", "gpu_reach_test_changes_nothing_with_a_turning_body_and_a_tank",
             "gpu_reach_test_changes_nothing_in_a_box_tank", "gpu_reach_test_changes_nothing_at_tilted_bodies"]
STOPPED_ITSELF = ("sound speed assumption broken", "became non-finite", "is not finite")
WORDS = {"kept": 0, "rejected": 1, "cannot be told": 3}


def ring_particles(c):
    """couette.rs, ring_points: the liquid between the cylinders."""
    dp, n = c["spacing_m"], round((c["r_outer_m"] - c["r_inner_m"]) / c["spacing_m"])
    return round(c["length_z_m"] / dp) * sum(round(2 * math.pi * (c["r_inner_m"] + (k + 0.5) * dp) / dp) for k in range(n))


def ring_steps(c):
    """couette.rs, derive: viscosity sets the step here."""
    w, h = c["wcsph"], c["wcsph"]["h_ratio"] * c["spacing_m"]
    return math.ceil(w["end_time_s"] / (w["viscous_cfl"] * h * h * c["density_kg_m3"] / w["viscosity_pa_s"]))


def make(out):
    """The case files of the runs, and the small set with the runs in place of its cases, for its own functions."""
    s = run.load_set()
    base = run.write_cases(s, ["couette_050", "splash_4mm"], out / "of_the_set")
    cases, entries = {}, {}
    for name, (which, on) in RUNS.items():
        case, entry = json.loads(base[which].read_text()), copy.deepcopy(s["cases"][which])
        if on:
            run.solver_options(case, entry["block"]).update(FORM)
        if name == "couette_100":
            case["couette"].update(COARSE)
            entry |= {"particles": ring_particles(case["couette"]), "steps": ring_steps(case["couette"]), "time_limit_s": 300, "checks": {}}
        cases[name], entries[name] = case, entry
    return cases, {**s, "cases": entries}


def load(out):
    s = run.load_set()
    s["cases"] = json.loads((out / "cases/entries.json").read_text())
    return s


def path(out, name):
    return out / f"cases/{name}.json"


def prepare(program, out):
    need(not (out / "cases").exists(), 2, f"{out}/cases exists; nothing is written over")
    (out / "cases").mkdir(parents=True)
    cases, s = make(out / "cases")
    for name, case in cases.items():
        path(out, name).write_text(json.dumps(case, indent=1) + "\n")
    (out / "cases/entries.json").write_text(json.dumps(s["cases"], indent=1) + "\n")
    revision = run.identify(program, {n: path(out, n) for n in RUNS}, s)
    (out / "run.json").write_text(json.dumps({"revision": revision, "program_sha256": run.sha256(program), "case_sha256": {n: run.sha256(path(out, n)) for n in RUNS}}, indent=1) + "\n")
    print(f"{len(RUNS)} cases read by {revision}")
    return 0


def legs(out, dry):
    program = out / "build/head/target/release/particlesimulation"
    s = {"cases": {n: run.load_set()["cases"][w] for n, (w, _) in RUNS.items()}} if dry else load(out)
    if dry:
        for name in RUNS:
            print(*run.command(s, name, program, path(out, name), out / name, save=s["cases"][name].get("save_every_s")))
        return 0
    meta = json.loads((out / "run.json").read_text())
    need(run.sha256(program) == meta["program_sha256"] and all(run.sha256(path(out, n)) == h for n, h in meta["case_sha256"].items()), 4, "program or cases changed since they were checked")
    card = run.check_card(s)
    need(card in ("2", "4"), 7, f"card {card}, only GPU 2 or 4")
    for name in RUNS:
        run.run_leg(s, name, program, path(out, name), out / name, card, save=s["cases"][name].get("save_every_s"))
    return 0


def children(pid):
    """The processes a process has started and that still run."""
    out = set()
    with contextlib.suppress(OSError):                                                       # it has just ended
        for t in pathlib.Path(f"/proc/{pid}/task").iterdir():
            with contextlib.suppress(OSError):
                out |= {int(p) for p in (t / "children").read_text().split()}
    return out


def watch(d, command):
    """Run the GPU tests and log who is on the card, every five seconds as for the runs. The tests are many programs one after the other, so their own
    processes are noted too, ten times a second: whoever else is in the log shared the card."""
    card = os.environ.get("CUDA_VISIBLE_DEVICES", "")
    need(card.isdigit(), 7, f"CUDA_VISIBLE_DEVICES is '{card}': exactly one card")
    d.mkdir()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))                                  # the finally below ends what was started
    own, started, ran = set(), [], False
    with open(d / "apps.csv", "w") as f:
        try:
            started.append(subprocess.Popen(run.loggers(card, d)[1][0], stdout=f, stderr=subprocess.DEVNULL))
            started.append(main := subprocess.Popen(command))
            while main.poll() is None:
                new = {main.pid}
                while new:
                    own |= new
                    new = set().union(*map(children, new)) - new
                with contextlib.suppress(subprocess.TimeoutExpired):
                    main.wait(0.1)
            ran = started[0].poll() is None
        finally:
            for p in reversed(started):
                if p.poll() is None:
                    p.terminate()
                    try:
                        p.wait(40)                                                           # timeout(1) in the command gives the tests 30 s
                    except subprocess.TimeoutExpired:
                        p.kill()
                        p.wait()
    (d / "own.json").write_text(json.dumps({"logger_ran": ran, "pids": sorted(own)}) + "\n")
    return main.returncode if main.returncode >= 0 else 128 - main.returncode


# ---- reading

def alone(d):
    """Whether the GPU tests had the card for themselves; None if that is not known."""
    try:
        own, text = json.loads((d / "own.json").read_text()), (d / "apps.csv").read_text()
    except (OSError, ValueError):
        return None
    seen = {x.split(",")[-1].strip() for x in text.splitlines() if "," in x}
    if seen - {str(p) for p in own["pids"]}:
        return False
    return True if seen and own["logger_ran"] else None


def near(value, prediction):
    return value is not None and math.isfinite(value) and abs(value - prediction[0]) <= prediction[1]


def read(s, out, name, meta):
    """The checks of a run with the words of the small set, and whether the run counts."""
    d, (which, on) = out / name, RUNS[name]
    q = run.judge_case(s, name, d, None)
    q["counts"], q["stopped_itself"] = q["status"] == "done", q["status"] == "stopped" and any(t in q["why"] for t in STOPPED_ITSELF)
    if not q["counts"]:
        return q
    rec = json.loads((d / "record.json").read_text())
    block = s["cases"][name]["block"]
    w = rec[block]["params"] if block == "couette" else rec["case"]["wcsph"]
    named = (rec[block].get("wall_map") or {}).get("central_viscosity")
    leg = run.read_leg(s, name, d)
    wrong = [t for t, bad in ((f"made by {rec['code_revision']}", rec["code_revision"] != meta["revision"]), ("not the form asked for", (w.get("viscosity_form", "morris") == FORM["viscosity_form"]) != on),
                              ("the record does not name the form at the wall", bool(named) != on), ("another process was on the card, or that is not known", leg["alone"] is not True),
                              (f"ran on {leg['device']}", leg["device"] != s["device"])) if bad]
    if wrong:
        q.update(counts=False, why="; ".join(wrong))
        return q
    if block == "couette":
        t, profile = rec[block]["torque"], rec[block]["profile"]
        most = max(profile, key=lambda r: abs(r["error_over_omega_r1"]))
        q["ring"] = {"inner_pct": 100 * t["inner_relative_error"], "outer_pct": 100 * (abs(t["outer_per_length_n"]) / t["analytic_magnitude_n"] - 1), "inner_outer_differ_pct": 100 * abs(abs(t["outer_over_inner"]) - 1),
                     "profile_pct": 100 * most["error_over_omega_r1"], "profile_at_m": most["radius_m"]}
    return q


def predictions(rows):
    """Which predictions a finished ring meets."""
    out, a, b = {}, rows["couette_050"].get("ring"), rows["couette_100"].get("ring")
    if a:
        out["couette_050"] = {f"torque {TORQUE_050[0]:+} %, margin {TORQUE_050[1]}": near(a["inner_pct"], TORQUE_050), f"inner and outer torque equal within {EQUAL_PCT} %": near(a["inner_outer_differ_pct"], (0.0, EQUAL_PCT)),
                              f"largest profile error {PROFILE_050[0]:+} % at 12 mm, margin {PROFILE_050[1]}": near(a["profile_pct"], PROFILE_050) and abs(a["profile_at_m"] - PROFILE_AT_M) < 1e-9}
    if b:
        out["couette_100"] = {f"torque {TORQUE_100[0]:+} %, margin {TORQUE_100[1]}": near(b["inner_pct"], TORQUE_100)}
    return out


def answer(rows, tests):
    """The word by RULES.md: what rejects goes before what is missing."""
    bad, open_ = [], []
    ring, coarse, locked, central = (rows[n] for n in RUNS)
    said = predictions(rows)
    for name, q in (("couette_050", ring), ("couette_100", coarse)):
        if q["stopped_itself"]:
            bad.append(f"the program stopped {name}: {q['why']}")
        elif not q["counts"]:
            open_.append(f"{name}: {q['status']}: {q['why']}")
    if ring["counts"]:
        bad += [f"couette_050 misses a limit: {k} = {v['value']:.2f}" for k, v in ring["checks"].items() if v["word"].startswith("fails")]
        open_ += [f"couette_050 {k}: {v['why']}" for k, v in ring["checks"].items() if v["word"] == "cannot be told"]
        open_ += [f"couette_050 misses a prediction: {k}" for k, ok in said["couette_050"].items() if not ok]
    if coarse["counts"]:
        open_ += [f"couette_100 misses its prediction: {k}" for k, ok in said["couette_100"].items() if not ok]
    if central["stopped_itself"] and locked["counts"]:
        bad.append(f"the program stopped the splash with the form only: {central['why']}")
    for name, q in (("splash_locked", locked), ("splash_central", central)):
        if not q["counts"]:
            open_.append(f"{name}: {q['status']}: {q['why']}")
    if locked["counts"] and central["counts"]:
        for k, v in central["checks"].items():
            before = locked["checks"][k]["word"]
            if v["word"].startswith("fails") and before.startswith("passes"):
                bad.append(f"splash check {k} passes without the form and fails with it: {v['value']}")
            elif "cannot be told" in (v["word"], before):
                open_.append(f"splash check {k} has no answer")
    if tests is None:
        open_.append("the GPU tests did not run to their end")
    else:
        if tests["alone"] is not True:
            open_.append("another process was on the card during the GPU tests" if tests["alone"] is False else "not known whether the card was shared during the GPU tests")
        if tests["failed"]:
            (bad if tests["alone"] is True else open_).append(f"{tests['failed']} GPU tests failed")
        if not tests["whole"]:
            open_.append("the GPU tests did not run to their end")
        if tests["missing"]:
            open_.append(f"GPU tests that did not pass or run: {', '.join(tests['missing'])}")
    word = "rejected" if bad else "cannot be told" if open_ else "kept"
    return {"word": word, "why": bad + open_ if bad else open_, "predictions": said}


def gpu_tests(out):
    log, end = out / "gpu_tests.log", out / "gpu_tests.exit"
    if not log.exists():
        return None
    t, text = compare_stage_check.gpu_tests(log), log.read_text()
    code = end.read_text().strip() if end.exists() else None
    return {**t, "exit": code, "alone": alone(out / "gpu_tests_card"), "whole": code in ("0", "101") and t["gpu_named_tests_passed"] > 0 and (code == "0" or t["failed"] > 0),
            "missing": [n for n in OWN_TESTS if not re.search(rf"(?m)^test (\S+::)?{n} \.\.\. ok", text)]}


def splash_change(rows):
    a, b = (rows[n]["checks"].get("torque_nm", {}).get("value") if rows[n]["counts"] else None for n in ("splash_locked", "splash_central"))
    if not a or b is None:
        return None
    pct = 100 * (b / a - 1)
    return {"without_nm": a, "with_nm": b, "change_pct": pct, "as_expected": RISE_PCT[0] - DRIFT_POINTS <= pct <= RISE_PCT[1] + DRIFT_POINTS}


def judge(out):
    need((out / "run.json").is_file(), 2, f"{out} holds no run of this check")
    meta, s = json.loads((out / "run.json").read_text()), load(out)
    rows = {n: read(s, out, n, meta) for n in RUNS}
    tests = gpu_tests(out)
    a, change = answer(rows, tests), splash_change(rows)
    (out / "result.json").write_text(json.dumps({"note": run.NOTE, **meta, "answer": a, "splash_torque": change, "gpu_tests": tests, "runs": rows}, indent=1, default=str) + "\n")
    ok = lambda v: "yes" if v else "**no**"
    text = [f"# The central viscosity form with the exact wall map\n\n{run.NOTE}. Program `{meta['revision']}`.\n\n**Word by RULES.md: {a['word']}**" + "".join(f"\n- {w}" for w in a["why"]) + "\n"]
    text.append(run.table(["run", "status", "torque inner [%]", "outer [%]", "largest profile error [%]", "at [mm]"],
                          [[f"`{n}`", rows[n]["status"] if rows[n]["counts"] else f"{rows[n]['status']}: {rows[n]['why']}",
                            *([f"{q['inner_pct']:+.2f}", f"{q['outer_pct']:+.2f}", f"{q['profile_pct']:+.2f}", f"{1000 * q['profile_at_m']:g}"] if (q := rows[n].get("ring")) else ["-"] * 4)] for n in ("couette_050", "couette_100")]))
    text.append(run.table(["run", "prediction", "met"], [[f"`{n}`", k, ok(v)] for n, p in a["predictions"].items() for k, v in p.items()]))
    checks = list(s["cases"]["splash_locked"]["checks"])
    cell = lambda n, k: f"{v['value']} ({v['word']})" if (v := rows[n]["checks"].get(k)) else rows[n]["status"]
    text.append(run.table(["splash", "without the form", "with it"], [[k, cell("splash_locked", k), cell("splash_central", k)] for k in checks]))
    if change:
        text.append(f"Splash torque with the form: {change['change_pct']:+.1f} %. Expected 0 to +{RISE_PCT[1]} %, with {DRIFT_POINTS:g} points of drift each way: {'inside' if change['as_expected'] else '**outside**'}. Reported, decides nothing.\n")
    text.append(f"GPU tests: {tests['passed']} passed, {tests['failed']} failed, {tests['ignored']} ignored. Alone on the card: {({True: 'yes', False: '**no**', None: '**not known**'})[tests['alone']]}.\n" if tests else "GPU tests: not run.\n")
    (out / "table.md").write_text("\n".join(text))
    print("\n".join(text))
    return WORDS[a["word"]]


def main(a):
    try:
        if len(a) == 3 and a[0] == "prepare":
            return prepare(pathlib.Path(a[1]).resolve(), pathlib.Path(a[2]).resolve())
        if a[:1] == ["runs"] and len(a) in (2, 3) and a[2:] in ([], ["--dry-run"]):
            return legs(pathlib.Path(a[1]).resolve(), len(a) == 3)
        if len(a) > 2 and a[0] == "watch":
            return watch(pathlib.Path(a[1]).resolve(), a[2:])
        if len(a) == 2 and a[0] == "judge":
            return judge(pathlib.Path(a[1]).resolve())
        raise run.Refused(2, __doc__)
    except run.Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
