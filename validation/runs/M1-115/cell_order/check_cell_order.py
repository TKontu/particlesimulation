#!/usr/bin/env python3
"""The runs of the cell-order check that run.py speed does not make, and the word by RULES.md. LLM-built (R26/A61, A68), not expert-reviewed.

  check_cell_order.py runs OUT [--dry-run]     inside the lease, after run.py speed wrote OUT/speed: the splash without the option, mixed oil over 2000 steps
  check_cell_order.py judge OUT                no card: writes OUT/result.json and OUT/table.md. Exit 0 kept, 1 rejected, 3 cannot be told

It uses the functions, cases, limits and tolerances of validation/metrics/small_set."""
import copy, json, pathlib, re, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[2] / "metrics/small_set"), str(HERE.parent / "stage_marks")]
import run
from compare_stage_check import gpu_tests

EVERY, LONG = 1000, (1000, 200, 5000)                                                        # the interval the word is about; those run over 2000 steps
LONG_STEPS, LONG_END = 2000, 3.013626                                                        # from step 439999, as in stage_marks/run_stage_check.sh
TARGET = 2.8e6                                                                               # decision 0032, mixed oil
GAIN_CASE = "mixed_2mm"
OWN_TESTS = ("gpu_one_reorder_moves_every_particle_whole", "gpu_the_step_with_the_reorder_is_the_step_without_it", "gpu_a_run_with_reorders_keeps_its_books",
             "gpu_a_run_goes_on_with_and_without_the_cell_order", "gpu_it_is_refused_beside_a_collector_and_without_a_pool",
             "gpu_good_order_is_left_alone_and_lost_order_is_moved", "gpu_a_run_that_never_moves_is_the_run_without_the_option")


def long_set(s):
    """The mixed case of the small set over 2000 steps instead of 400."""
    s = copy.deepcopy(s)
    s["cases"][GAIN_CASE] |= {"steps": LONG_STEPS, "end_time_s": LONG_END, "time_limit_s": 1200}
    return s


def legs(s, out):
    """(set, case, folder, start state, interval of the saved states, options)"""
    yield s, "splash_4mm", out / "off/splash_4mm", None, 10, []                               # 10 s: only the save before the last step, as in speed mode
    for every in LONG:
        yield long_set(s), GAIN_CASE, out / f"long/every_{every}", pathlib.Path(s["state"]["path"]), None, ["--reorder-every", str(every)]


def runs(out, dry):
    s, program = run.load_set(), out / "speed/program_binary"
    card = None if dry else run.check_card(s)
    for q, name, d, state, save, options in legs(s, out):
        case = out / f"speed/cases/{name}.json"
        if dry:
            print(*run.command(q, name, program, case, d, state, save, options), ">", d / "run.log", "2>&1")
        else:
            run.run_leg(q, name, program, case, d, card, state, save, options)
    return 0


def intervals(leg):
    """The interval in force at the end of a run; 0 if it was off all the time."""
    c = leg["record"]["scene"].get("cell_order")
    return c["intervals"][-1]["every"] if c else 0


def order(leg):
    """What a run saw of its order in memory and did about it; None if its record does not say."""
    c = leg["record"]["scene"].get("cell_order") or {}
    q = c.get("looks")
    return q and {"looks": q["count"], "moves": c["reorders_since_start_or_resume"], "lowest_near_share": q["lowest_near_share"], "first": q["rows"][0] if q["rows"] else None}


def exact(diff, own):
    """Identical, different, or only where a program differs from itself."""
    return "identical" if not diff else "cannot be told" if set(diff) <= set(own) else "different"


def judge(out):
    s, broken, open_ = run.load_set(), [], []
    result = {"note": f"{run.NOTE}; rules: validation/runs/M1-115/cell_order/RULES.md", "interval": EVERY}

    def rule(ok, what):
        """ok: True, False, or None when it cannot be told."""
        if ok is not True:
            (open_ if ok is None else broken).append(what)

    # GPU tests.
    log = out / "gpu_tests.log"
    if log.is_file():
        text, code = log.read_text(), out / "gpu_tests.exit"                                 # the code of the whole command, from the launcher
        result["gpu_tests"] = t = gpu_tests(log)
        t["failed"] = max(t["failed"], len(re.findall(r"(?m)^test .+ \.\.\. FAILED", text)))     # a program that crashed later adds no sum
        t["exit_code"] = code.read_text().strip() or None if code.is_file() else None
        t["pass"] = t["pass"] and t["failed"] == 0 and t["exit_code"] == "0"
        missing = [n for n in OWN_TESTS if not re.search(rf"(?m)^test (\S+::)?{n} \.\.\. ok", text)]
        rule(t["failed"] == 0, f"{t['failed']} GPU tests failed")
        rule(True if t["exit_code"] == "0" or t["failed"] else None, f"the GPU tests did not end with code 0: {t['exit_code'] or 'no code'}")
        rule(None if missing and t["failed"] == 0 else True, f"GPU tests that did not run: {', '.join(missing)}")
    else:
        rule(None, "no log of the GPU tests")

    # Old against new, with the option.
    speed = out / "speed/result.json"
    if not speed.is_file() and (out / "speed/run.json").is_file():
        run.judge(out / "speed")
    r = json.loads(speed.read_text()) if speed.is_file() else None
    if r is None:
        rule(None, "no speed runs")
    else:
        rule(True if r.get("new_options") == ["--reorder-every", str(EVERY)] else None, f"the speed runs were made with {r.get('new_options')}")
        rule({"inside": True, "outside": False}.get(r["parity_within_tolerance"]), f"answers against the tolerances of the small set: {r['parity_within_tolerance']}")
        result["speed"], result["order"], result["parity_exact"], result["parity_differences"] = {}, {}, {}, {}
        for c in r["cases"]:
            n = c["case"]
            bad = {q: c["legs"][q] for q in ("B1", "B2") if c["legs"][q]["status"] in ("stopped", "refused")}
            old_ran = all(c["legs"][q]["status"] == "done" for q in ("A1", "A2"))
            for q, leg in bad.items():
                rule(False if old_ran else None, f"{n} {q} {leg['status']}: {leg['why']}")
            told = c["word"] == "told"
            result["speed"][n] = {k: c.get(k) for k in ("word", "why", "ratio", "psps", "memory_mib")} | {"pairs": [p["ratio"] for p in c.get("pairs", [])]}
            rule(True if c["word"] in ("told", "not judged") else None, f"speed of {n}: {'; '.join(c['why'])}")     # not judged: speed_rule.not_judged of cases.json
            if told:
                rule(c["ratio"] >= s["speed_rule"]["loss_on_any_case"], f"{n} lost speed: {c['ratio']:.3f}")
                if n == GAIN_CASE:
                    rule(min(p["ratio"] for p in c["pairs"]) >= s["speed_rule"]["gain_on_one_case"], f"{n} gained too little: {', '.join(f'''{p['ratio']:.3f}''' for p in c['pairs'])}")
            for q, leg in c["legs"].items():
                if leg["status"] == "done" and s["cases"][n]["block"] == "scene":
                    ran = run.read_leg(s, n, out / "speed" / n / q)
                    got, want = intervals(ran), EVERY if q[0] == "B" else 0
                    rule(got == want, f"{n} {q} ran with the interval {got}, not {want}")
                    if q[0] == "B":
                        result["order"][f"{n} {q}"] = o = order(ran)
                        rule(True if o and o["first"] else None, f"{n} {q}: the record names no look at the order in memory")
                        if n == GAIN_CASE and o and o["first"]:
                            rule(o["first"]["moved"] is True, f"{n} {q} did not move its particles at the first look")
        for n in s["parity"]["exact"]:
            c = next(c for c in r["cases"] if c["case"] == n)
            same = c.get("same")
            if s["cases"][n]["block"] == "scene":                                            # B had the option here, so a run without it is compared
                d = out / "off" / n
                leg, first = run.read_leg(s, n, d), out / "speed" / n / "A1"
                if leg["status"] in ("stopped", "refused"):
                    rule(False if c["legs"]["A1"]["status"] == "done" else None, f"{n} without the option {leg['status']}: {leg['why']}")
                diff = run.same_run(s, first, d) if same and leg["status"] == "done" else None
                if leg["status"] == "done":
                    rule(intervals(leg) == 0, f"{n}: the run without the option had it")
            else:
                diff = same["A1-B1"] if same else None
            word = "cannot be told" if diff is None else exact(diff, same["A1-A2"])
            result["parity_exact"][n], result["parity_differences"][n] = word, {"new_against_old": diff, "old_against_itself": same and same["A1-A2"]}
            rule({"identical": True, "different": False}.get(word), f"{n} without the option against the old program: {word}")

    # Mixed oil over 2000 steps: no rule but that it runs to its end.
    q, rows, result["long"] = long_set(s), [], {}
    for every in LONG:
        leg = run.read_leg(q, GAIN_CASE, out / f"long/every_{every}")
        rule({"done": True, "missing": None}.get(leg["status"], False), f"2000 steps of mixed oil with {every}: {leg['status']}: {leg['why']}")
        why, v = run.speed_problem(q, leg), leg.get("speed")
        stage = (v or {}).get("stages", {}).get("cell_order")
        block = leg["record"]["scene"].get("cell_order", {}) if v else {}
        n, looks = block.get("reorders_since_start_or_resume"), (block.get("looks") or {}).get("count")
        result["long"][str(every)] = p = {"psps": None if why else v["psps"], "over_target": None if why else v["psps"] / TARGET, "why_not": why, "looks": looks, "reorders": n,
                                          "seconds_per_look": stage["seconds"] / looks if stage and stage["seconds"] is not None and looks else None, "extra_device_bytes": block.get("extra_device_bytes"),
                                          "peak_memory_mib": (v or {}).get("peak_memory_mib"), "clock_mhz": (leg.get("clock") or {}).get("mhz")}
        rows.append([every, run.million(p["psps"]), "-" if why else f"{p['over_target']:.2f}", run.show(looks), run.show(n), run.show(p["seconds_per_look"]), run.show(p["extra_device_bytes"]), run.show(p["clock_mhz"]), why or "yes"])

    word, code = ("rejected", 1) if broken else ("cannot be told", 3) if open_ else ("kept", 0)
    result |= {"word": word, "rules_broken": broken, "cannot_be_told": open_, "target_psps": TARGET}
    ratios = [[f"`{n}`", run.million((c["psps"] or {}).get("A")), run.million((c["psps"] or {}).get("B")), " / ".join(f"{p:.3f}" for p in c["pairs"]) or "-"] for n, c in result.get("speed", {}).items()]
    looks = [[f"`{n}`", o["looks"], o["moves"], f"{o['lowest_near_share']:.4f}"] for n, o in result.get("order", {}).items() if o and o["first"]]
    text = "\n".join([f"# Particles in cell order where their order is lost, looked at every {EVERY} steps: {word}\n\n{run.NOTE}. Rules: validation/runs/M1-115/cell_order/RULES.md.\n",
                      *[f"- broken: {w}" for w in broken], *[f"- cannot be told: {w}" for w in open_], "\n## Old (A) and new (B)\n",
                      run.table(["case", "A, million", "B, million", "B1/A1 / B2/A2"], ratios), "Million fluid-particle-steps per second. Every figure and tolerance: speed/table.md.\n",
                      f"Without the option against the old program: {', '.join(f'`{k}` {v}' for k, v in result.get('parity_exact', {}).items()) or 'not known'}.\n", run.any_order_text(s),
                      "## Looks at the order in memory\n", run.table(["run", "looks", "moves", "lowest share in order"], looks),
                      f"## Mixed oil over {LONG_STEPS} steps, looks and moves included\n",
                      run.table(["every", "million", "of the target 2.8", "looks", "moves", "seconds per look, with its move", "extra device memory [bytes]", "mean clock [MHz]", "time usable"], rows),
                      "One run each: a difference below 2 % means nothing.\n"])
    (out / "result.json").write_text(json.dumps(result, indent=1) + "\n")
    (out / "table.md").write_text(text)
    print(text)
    return code


def main(argv):
    if len(argv) not in (2, 3) or argv[0] not in ("runs", "judge") or argv[2:] not in ([], ["--dry-run"]) or (argv[0] == "judge" and argv[2:]):
        print(__doc__, file=sys.stderr)
        return 2
    out = pathlib.Path(argv[1]).absolute()
    try:
        return runs(out, argv[2:] == ["--dry-run"]) if argv[0] == "runs" else judge(out)
    except run.Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
