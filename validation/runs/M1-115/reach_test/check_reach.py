#!/usr/bin/env python3
"""The runs of the reach-test check and the word by RULES.md. LLM-built (R26/A63), not expert-reviewed.

  check_reach.py ready                 whether the small set has the rule for sums in any order and the options of PR #287. Exit 0 or 4
  check_reach.py runs OUT [--dry-run]  inside the lease: old against new in turn (A1 B1 A2 B2) into OUT/speed, then the new program without the option into OUT/off
  check_reach.py judge OUT             no card: writes OUT/result.json and OUT/table.md. Exit 0 kept, 1 rejected, 3 cannot be told

It uses the cases, limits, runs and comparisons of validation/metrics/small_set/run.py. The option reaches the new program through its own copies of the case files."""
import json, os, pathlib, re, shutil, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[2] / "metrics/small_set"), str(HERE.parent / "stage_marks")]
import run
from compare_stage_check import gpu_tests

OPTION, EVERY = "wall_map_reach_test", 1000                                                  # both programs keep the oil sorted: the gain is judged on sorted oil
GAIN_CASES = ("mixed_2mm", "fresh_2mm")                                                      # one of them must gain
OWN_TESTS = ("gpu_reach_test_changes_nothing_in_a_ring", "gpu_reach_test_changes_nothing_with_a_turning_body_and_a_tank", "gpu_reach_test_changes_nothing_in_a_box_tank",
             "gpu_reach_test_changes_nothing_at_tilted_bodies")
OWN_PLACES = re.compile(rf"/case/wcsph/{OPTION}|/couette/params/{OPTION}|/(couette|scene)/wall_map/reach_test")      # where a record names the option itself
CASE_HASH = "/case_fnv1a64"                                                                  # hash of the text of the case file; scenes have it, the ring has not


def missing(s):
    """What PR #287 brings and this check needs."""
    return [w for ok, w in ((hasattr(run, "only_rounding"), "only_rounding in run.py"), ("sums_in_any_order" in s["parity"], "parity.sums_in_any_order in cases.json"),
                            (hasattr(run, "new_options"), "options of a run (new_options) in run.py")) if not ok]


def sorted_(s, name):
    """The ring has no particle ids, so it cannot be sorted."""
    return ["--reorder-every", str(EVERY)] if s["cases"][name]["block"] == "scene" else []


def legs(s, out):
    """(case, folder, program, case file, start state, interval of the saved states, options) in order."""
    for n in run.names(s, "speed"):
        c = s["cases"][n]
        state, save = pathlib.Path(s["state"]["path"]) if c.get("resume") else None, 10 if c["block"] == "scene" else None      # 10 s: only the save before the last step
        for leg in ("A1", "B1", "A2", "B2"):
            new = leg[0] == "B"
            yield n, out / "speed" / n / leg, out / "speed" / ("program_binary" if new else "program_against"), out / "speed" / ("cases_new" if new else "cases") / f"{n}.json", state, save, sorted_(s, n)
    for n in s["parity"]["exact"]:
        yield n, out / "off" / n, out / "speed/program_binary", out / "speed/cases" / f"{n}.json", None, 10 if s["cases"][n]["block"] == "scene" else None, sorted_(s, n)


def with_option(s, name, text):
    case = json.loads(text)
    run.solver_options(case, s["cases"][name]["block"])[OPTION] = True
    return json.dumps(case, indent=1) + "\n"


def runs(out, dry):
    s = run.load_set()
    if dry:
        print(f"# case files of the speed cases in {out / 'speed/cases'}; with wcsph.{OPTION} = true in {out / 'speed/cases_new'}")
        for n, d, program, case, state, save, options in legs(s, out):
            print(*run.command(s, n, program, case, d, state, save), *options, ">", d / "run.log", "2>&1")
        return 0
    lack = missing(s)
    run.need(not lack, 4, f"missing: {', '.join(lack)} (PR #287)")
    speed, wanted = out / "speed", run.names(s, "speed")
    run.need(not speed.exists(), 2, f"{speed} exists; nothing is written over")
    run.check_state(s, pathlib.Path(s["state"]["path"]))
    card = run.check_card(s)
    speed.mkdir(parents=True)
    paths = run.write_cases(s, wanted, speed / "cases")
    (speed / "cases_new").mkdir()
    new = {}
    for n, p in paths.items():
        new[n] = speed / "cases_new" / p.name
        new[n].write_text(with_option(s, n, p.read_text()))
    meta = {"mode": "speed", "card": card, "lease": os.environ["GQ_LEASE"], "sha256": {}, "revision": {}, "new_options": [f"wcsph.{OPTION}"], "both_programs": ["--reorder-every", str(EVERY)],
            "scheme_sha256": s["scheme"]["sha256"], "state_sha256": s["state"]["sha256"]}
    for k, who, files in (("against", "parent", paths), ("binary", "head", new)):
        shutil.copy(out / "build" / who / "target/release/particlesimulation", speed / f"program_{k}")
        meta["sha256"][k], meta["revision"][k] = run.sha256(speed / f"program_{k}"), run.identify(speed / f"program_{k}", files, s)
    (speed / "run.json").write_text(json.dumps(meta, indent=1) + "\n")
    for n, d, program, case, state, save, options in legs(s, out):
        run.run_leg(s, n, program, case, d, card, state, save, options)
    return 0


def exact(diff, own):
    """Identical, different, or only where a program differs from itself."""
    return "identical" if not diff else "cannot be told" if set(diff) <= set(own) else "different"


def fnv1a64(text):
    """As fnv1a64 in saved_state.rs."""
    h = 0xCBF29CE484222325
    for b in text:
        h = (h ^ b) * 0x100000001B3 & 0xFFFFFFFFFFFFFFFF
    return f"{h:016x}"


def hash_follows(s, name, speed, leg):
    """Whether the hashes of A1 and of a run with the option differ because of the option alone: each is that of its case file, and the new file without the
    option is the old one."""
    old, new = (speed / k / f"{name}.json" for k in ("cases", "cases_new"))
    if [json.loads((speed / name / q / "record.json").read_text()).get("case_fnv1a64") for q in ("A1", leg)] != [fnv1a64(p.read_bytes()) for p in (old, new)]:
        return False
    case = json.loads(new.read_text())
    return run.solver_options(case, s["cases"][name]["block"]).pop(OPTION, None) is True and json.dumps(case, indent=1) + "\n" == old.read_text()


def against_old(s, name, speed, leg):
    """Where a run with the option differs from A1: (what is left, what follows from the option itself)."""
    diff = run.same_run(s, speed / name / "A1", speed / name / leg)
    own = [p for p in diff if OWN_PLACES.fullmatch(p) or (p == CASE_HASH and hash_follows(s, name, speed, leg))]
    return [p for p in diff if p not in own], own


def had_option(s, name, leg):
    """Whether a run used the test: the record of its wall maps says so, not only its case."""
    return "reach_test" in leg["record"][s["cases"][name]["block"]]["wall_map"]


def judge(out):
    s, broken, open_ = run.load_set(), [], []
    result = {"note": f"{run.NOTE}; rules: validation/runs/M1-115/reach_test/RULES.md", "option": f"wcsph.{OPTION}", "both_programs": f"--reorder-every {EVERY} in the scenes"}

    def rule(ok, what):
        """ok: True, False, or None when it cannot be told."""
        if ok is not True:
            (open_ if ok is None else broken).append(what)

    log = out / "gpu_tests.log"
    if log.is_file():
        result["gpu_tests"] = t = gpu_tests(log)
        absent = [n for n in OWN_TESTS if not re.search(rf"(?m)^test (\S+::)?{n} \.\.\. ok", log.read_text())]
        rule(t["failed"] == 0, f"{t['failed']} GPU tests failed")
        rule(None if absent and t["failed"] == 0 else True, f"GPU tests that did not run: {', '.join(absent)}")
    else:
        rule(None, "no log of the GPU tests")

    speed = out / "speed/result.json"
    if not speed.is_file() and (out / "speed/run.json").is_file():
        run.judge(out / "speed")
    r = json.loads(speed.read_text()) if speed.is_file() else None
    result["speed"], result["parity"] = {}, {}
    if r is None:
        rule(None, "no speed runs")
    for c in r["cases"] if r else []:
        n, told = c["case"], c["word"] == "told"
        done = {q: leg["status"] == "done" for q, leg in c["legs"].items()}
        for q in ("B1", "B2"):
            if c["legs"][q]["status"] in ("stopped", "refused"):
                rule(False if done["A1"] and done["A2"] else None, f"{n} {q} {c['legs'][q]['status']}: {c['legs'][q]['why']}")
        result["speed"][n] = {k: c.get(k) for k in ("word", "why", "ratio", "psps", "memory_mib")} | {"pairs": [p["ratio"] for p in c.get("pairs", [])]}
        rule(True if c["word"] in ("told", "not judged") else None, f"speed of {n}: {'; '.join(c['why'])}")     # not judged: speed_rule.not_judged of cases.json
        if told:
            rule(c["ratio"] >= s["speed_rule"]["loss_on_any_case"], f"{n} lost speed: {c['ratio']:.3f}")
        for q in done:
            if done[q]:
                has = had_option(s, n, run.read_leg(s, n, out / "speed" / n / q))
                rule(has == (q[0] == "B"), f"{n} {q} ran {'with' if has else 'without'} the option")
        own = c["same"]["A1-A2"] if "same" in c else None
        result["parity"][n] = p = {"with the option": {}, "differences": {}, "follows from the option": {}, "old against itself": own}
        for q in ("B1", "B2"):
            left, p["follows from the option"][q] = against_old(s, n, out / "speed", q) if own is not None else (None, None)
            p["differences"][q], p["with the option"][q] = left, "cannot be told" if left is None else exact(left, own)
            rule({"identical": True, "different": False}.get(p["with the option"][q]), f"{n} {q} with the option against the old program: {p['with the option'][q]}")
        if n in s["parity"]["exact"]:
            leg = run.read_leg(s, n, out / "off" / n)
            if leg["status"] in ("stopped", "refused"):
                rule(False if done["A1"] else None, f"{n} without the option {leg['status']}: {leg['why']}")
            if leg["status"] == "done":
                rule(not had_option(s, n, leg), f"{n}: the run without the option had it")
            diff = run.same_run(s, out / "speed" / n / "A1", out / "off" / n) if own is not None and leg["status"] == "done" else None
            word = "cannot be told" if diff is None else exact(diff, own)                    # here neither the name of the option nor another hash may appear
            result["parity"][n] |= {"without the option": word, "differences without": diff}
            rule({"identical": True, "different": False}.get(word), f"{n} without the option against the old program: {word}")
    gains = {n: min(v["pairs"]) if v["word"] == "told" and v["pairs"] else None for n, v in result["speed"].items() if n in GAIN_CASES}
    least = s["speed_rule"]["gain_on_one_case"]
    ok = any(g is not None and g >= least for g in gains.values())
    rule(ok or (None if len(gains) < len(GAIN_CASES) or None in gains.values() else False), f"neither {' nor '.join(GAIN_CASES)} gained {least}: {gains}")

    word, code = ("rejected", 1) if broken else ("cannot be told", 3) if open_ else ("kept", 0)
    result |= {"word": word, "rules_broken": broken, "cannot_be_told": open_}
    rows = [[f"`{n}`", run.million((c["psps"] or {}).get("A")), run.million((c["psps"] or {}).get("B")), " / ".join(f"{p:.3f}" for p in c["pairs"]) or "-",
             " / ".join(result["parity"][n]["with the option"].values()), result["parity"][n].get("without the option", "-")] for n, c in result["speed"].items()]
    text = "\n".join([f"# Wall-map reads out of reach skipped: {word}\n\n{run.NOTE}. Rules: validation/runs/M1-115/reach_test/RULES.md. Both programs keep the oil of the scenes in cell order.\n",
                      *[f"- broken: {w}" for w in broken], *[f"- cannot be told: {w}" for w in open_], "\n## Old (A) and new (B)\n",
                      run.table(["case", "A, million", "B, million", "B1/A1 / B2/A2", "answers with the option, B1 / B2", "answers without it"], rows),
                      "Million fluid-particle-steps per second. Stages: speed/table.md; its own parity columns count the name of the option and the hash of the case file as differences.\n",
                      run.any_order_text(s)])
    (out / "result.json").write_text(json.dumps(result, indent=1) + "\n")
    (out / "table.md").write_text(text)
    print(text)
    return code


def main(argv):
    if argv == ["ready"]:
        lack = missing(run.load_set())
        print(f"missing: {', '.join(lack)}. They come with PR #287" if lack else "ready")
        return 4 if lack else 0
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
