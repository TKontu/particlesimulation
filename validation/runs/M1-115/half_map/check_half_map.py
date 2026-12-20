#!/usr/bin/env python3
"""The runs of the half-map check and the word by RULES.md. LLM-built (R26/A65), not expert-reviewed.

  check_half_map.py ready                 whether the small set has what PR #287 brings and tolerances from the drift draws. Exit 0 or 4
  check_half_map.py prepare OUT           no card: case files with and without the option, the start state for the option, and both programs accept them all
  check_half_map.py runs OUT [--dry-run]  inside the lease: old against new in turn, the quick subset with both, the new program without the option, memory at 1.5 mm
  check_half_map.py judge OUT             no card: writes OUT/result.json and OUT/table.md. Exit 0 kept, 1 rejected, 3 cannot be told

Cases, limits, tolerances, runs and comparisons are those of validation/metrics/small_set at the time of the run. The option reaches the new program through its own
copies of the case files. Old program: A. New program with the option: B."""
import json, os, pathlib, re, shutil, struct, subprocess, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[2] / "metrics/small_set"), str(HERE.parent / "stage_marks"), str(HERE.parent / "order_test")]
import run
from compare_stage_check import gpu_tests
from reorder_state import checksum

OPTION = "wall_map_half"
MEMORY, MEMORY_CASE = "base_1.5mm", {                                                        # acceptance 5 of M1-115; not a case of the small set, judged for its bytes alone
    "sets": [], "condition": "device memory", "block": "scene", "make": ["validation/runs/M1-035/make_cases.py", "{root}", "{scheme}", "{out}"], "file": "base_1.5mm",
    "end_time_s": 0.001, "particles": 807514, "steps": 196, "time_limit_s": 900, "checks": {}}
PEAK_SHARE = 0.9                                                                             # of the map bytes saved, seen in the peak of MEMORY (RULES.md)
OWN_TESTS = ("gpu_half_maps_of_box_and_cylinder_read_as_on_the_host", "gpu_half_map_of_a_gear_reads_as_on_the_host", "gpu_maps_without_the_option_are_unchanged",
             "gpu_ring_runs_on_half_maps", "gpu_scene_runs_on_half_maps")


def load_set():
    s = run.load_set()
    s["cases"][MEMORY] = MEMORY_CASE
    return s


def missing(s):
    """What this check needs and the small set does not have yet: what PR #287 brings, and tolerances of splash_4mm that stand above the drift from memory order alone."""
    return [w for ok, w in ((hasattr(run, "only_rounding"), "only_rounding in run.py (PR #287)"), ("sums_in_any_order" in s["parity"], "parity.sums_in_any_order in cases.json (PR #287)"),
                            (hasattr(run, "new_options"), "options of a run (new_options) in run.py (PR #287)"),
                            ("drift_draws" in str(s["parity"].get("tolerance_source")), "parity.tolerance_source in cases.json naming drift_draws (the planner enters it with the new tolerances of splash_4mm)")) if not ok]


def alone(d):
    """Whether a run had the card to itself; None: not known. As run.read_leg tells it, but for a run that stopped too."""
    leg, apps = json.loads((d / "leg.json").read_text()), d / "apps.csv"
    pids = {x.split(",")[-1].strip() for x in apps.read_text().splitlines() if "," in x} if apps.exists() else set()
    return len(pids) == 1 if pids and leg["loggers_ran"] else None


def legs(s, out):
    """(case, folder, program, case file, start state, interval of the saved states) in order."""
    def leg(n, d, who, half, save):
        resume = s["cases"][n].get("resume")
        state = None if not resume else out / "state_half.bin" if half else pathlib.Path(s["state"]["path"])
        return n, d, out / f"program_{who}", out / ("cases_half" if half else "cases") / f"{n}.json", state, save
    last = lambda n: 10 if s["cases"][n]["block"] == "scene" else None                       # 10 s: only the save before the last step
    for n in run.names(s, "speed"):
        for q in ("A1", "B1", "A2", "B2"):
            yield leg(n, out / "speed" / n / q, "new" if q[0] == "B" else "old", q[0] == "B", last(n))
    for n in run.names(s, "quick"):
        for q in "AB":
            yield leg(n, out / "quick" / q / n, "new" if q == "B" else "old", q == "B", s["cases"][n].get("save_every_s"))
    for n in s["parity"]["exact"]:
        yield leg(n, out / "off" / n, "new", False, last(n))
    for q in "AB":
        yield leg(MEMORY, out / "memory" / q, "new" if q == "B" else "old", q == "B", None)


def with_option(s, name, text):
    case = json.loads(text)
    run.solver_options(case, s["cases"][name]["block"])[OPTION] = True
    return json.dumps(case, indent=1) + "\n"


def state_with_option(old):
    """The start state as a run with the option would name it: the same liquid, bit for bit, with the option in the case of its header. The program refuses the state
    as it is, rightly: the option changes the numbers of the walls, so this run does not go on as the old one would have."""
    need = run.need
    need(old[:8] == b"PSSTATE\0" and struct.unpack("<I", old[8:12])[0] == 2, 4, "the start state has another format")
    need(struct.unpack("<Q", old[-8:])[0] == checksum(old[:-8]), 4, "the start state is damaged")
    n = struct.unpack("<Q", old[12:20])[0]
    head, rest = old[20:20 + n], old[20 + n:-8]
    hash_ = json.loads(head)["case_fnv1a64"].encode()
    # The text of the case stands in the header as the program wrote it; its hash proves that it was found whole.
    at = head.index(b'"case":') + 7
    _, end = json.JSONDecoder().raw_decode(head[at:].decode())
    case = head[at:].decode()[:end].encode()
    need(f"{checksum(case):016x}".encode() == hash_, 4, "the hash in the start state is not that of its case")
    before = b'"wall_map_guard":true,'                                                       # keys are written in the order of the alphabet
    need(case.count(before) == 1 and OPTION.encode() not in case, 4, "the start state is not one of a run with the wall guard and without the option")
    new = case.replace(before, before + b'"%s":true,' % OPTION.encode())
    need(head.count(hash_) == 1, 4, "the hash stands more than once in the header of the start state")
    head = (head[:at] + new + head[at + len(case):]).replace(hash_, f"{checksum(new):016x}".encode())
    out = old[:12] + struct.pack("<Q", len(head)) + head + rest
    return out + struct.pack("<Q", checksum(out))


def prepare(out):
    s = load_set()
    lack = missing(s)
    run.need(not lack, 4, f"missing: {', '.join(lack)}")
    state = pathlib.Path(s["state"]["path"])
    run.check_state(s, state)
    wanted = list(dict.fromkeys(n for n, *_ in legs(s, out)))
    paths = run.write_cases(s, wanted, out / "cases")
    (out / "cases_half").mkdir()
    half = {n: out / "cases_half" / p.name for n, p in paths.items()}
    for n, p in paths.items():
        half[n].write_text(with_option(s, n, p.read_text()))
    (out / "state_half.bin").write_bytes(state_with_option(state.read_bytes()))
    meta = {"mode": "speed", "sha256": {}, "revision": {}, "new_options": [f"wcsph.{OPTION}"], "scheme_sha256": s["scheme"]["sha256"], "state_sha256": s["state"]["sha256"],
            "state_half_sha256": run.sha256(out / "state_half.bin")}
    for k, who, tree, files in (("against", "old", "parent", paths), ("binary", "new", "head", half)):
        shutil.copy(out / "build" / tree / "target/release/particlesimulation", out / f"program_{who}")
        meta["sha256"][k], meta["revision"][k] = run.sha256(out / f"program_{who}"), run.identify(out / f"program_{who}", files, s)
    for n, d, program, case, start, _ in legs(s, out):
        if start:                                                                            # without a card the program gets as far as asking for one
            r = subprocess.run(run.command(s, n, program, case, d, start), env={**os.environ, "CUDA_VISIBLE_DEVICES": ""}, capture_output=True, text=True, timeout=300)
            run.need(r.returncode != 0 and run.NO_CARD in r.stderr, 4, f"{program} does not go on from {start}: {r.stderr.strip()[-400:]}")
    (out / "run.json").write_text(json.dumps(meta, indent=1) + "\n")
    print("ready for the card")
    return 0


def runs(out, dry):
    s = load_set()
    if dry:
        print(f"# case files in {out / 'cases'}; with wcsph.{OPTION} = true in {out / 'cases_half'}")
        for n, d, program, case, state, save in legs(s, out):
            print(*run.command(s, n, program, case, d, state, save), ">", d / "run.log", "2>&1")
        return 0
    speed = out / "speed"
    run.need((out / "run.json").is_file(), 2, f"{out} is not prepared")
    run.need(not speed.exists(), 2, f"{speed} exists; nothing is written over")
    card = run.check_card(s)
    speed.mkdir()
    (speed / "run.json").write_text(json.dumps({**json.loads((out / "run.json").read_text()), "card": card, "lease": os.environ["GQ_LEASE"]}, indent=1) + "\n")
    for n, d, program, case, state, save in legs(s, out):
        run.run_leg(s, n, program, case, d, card, state, save)
    return 0


def wall_map(s, name, leg):
    return leg["record"][s["cases"][name]["block"]]["wall_map"]


def peak(s, name, leg):
    return (leg["speed"] or {}).get("peak_memory_mib")


def judge(out):
    s, broken, open_ = load_set(), [], []
    result = {"note": f"{run.NOTE}; rules: validation/runs/M1-115/half_map/RULES.md", "option": f"wcsph.{OPTION}"}

    def rule(ok, what):
        """ok: True, False, or None when it cannot be told."""
        if ok is not True:
            (open_ if ok is None else broken).append(what)

    log = out / "gpu_tests.log"
    if log.is_file():
        result["gpu_tests"] = t = gpu_tests(log)
        absent = [n for n in OWN_TESTS if not re.search(rf"(?m)^test (\S+::)?{n} \.\.\. ok", log.read_text())]
        rule(t["failed"] == 0, f"{t['failed']} GPU tests failed; first run them at the parent: a test that fails there too says nothing about the option")
        ended = int((out / "gpu_tests.exit").read_text()) if (out / "gpu_tests.exit").is_file() else None
        rule(None if ended != 0 and t["failed"] == 0 else True, f"the GPU tests ended with {ended} and name no failed test")
        rule(None if absent and t["failed"] == 0 else True, f"GPU tests that did not run: {', '.join(absent)}")
    else:
        rule(None, "no log of the GPU tests")

    legs_ = {d.relative_to(out).as_posix(): (n, run.read_leg(s, n, d)) for n, d, *_ in legs(s, out)}
    done = lambda at: legs_[at][1]["status"] == "done"

    # Every run ended, and each had the maps it should have.
    for at, (n, leg) in legs_.items():
        new, part = "/B" in at or at.startswith("off/"), at.split("/")
        old = f"speed/{n}/A1" if part[0] in ("speed", "off") else at.replace("/B", "/A", 1)
        mine = None if leg["status"] == "missing" else alone(out / at)
        if leg["status"] == "done":
            rule(("stored_as" in wall_map(s, n, leg)) == ("/B" in at), f"{at} ran {'without' if '/B' in at else 'with'} the option")
        else:
            # Too slow for the time limit, or beside another process (memory): that is no fault of the option.
            fault = new and leg["status"] in ("stopped", "refused") and done(old) and mine is not False and not json.loads((out / at / "leg.json").read_text())["timed_out"]
            rule(False if fault else None, f"{at} {leg['status']}: {leg['why']}")
        if mine is False or mine is None and leg["status"] == "done":
            rule(None, f"{at}: another process was on the card{'' if mine is False else ', or that is not known'}")

    # 1. The bytes of the maps halve, and the peak of the memory case falls by them.
    result["memory"] = {}
    for n in list(dict.fromkeys(n for n, _ in legs_.values())):
        a, b = (f"memory/{q}" if n == MEMORY else f"speed/{n}/{q}1" if f"speed/{n}/{q}1" in legs_ else f"quick/{q}/{n}" for q in "AB")
        if done(a) and done(b):
            m = result["memory"][n] = {"map_bytes": [wall_map(s, n, legs_[q][1])["bytes"] for q in (a, b)], "peak_mib": [peak(s, n, legs_[q][1]) for q in (a, b)]}
            rule(m["map_bytes"][0] == 2 * m["map_bytes"][1], f"{n}: map bytes {m['map_bytes'][0]} and {m['map_bytes'][1]} do not halve")
            if n == MEMORY:
                saved, (old, new) = m["map_bytes"][0] - m["map_bytes"][1], m["peak_mib"]
                if old is None or new is None:
                    rule(None, f"{n}: no peak memory")
                elif alone(out / a) and alone(out / b):                                      # it is the peak of the card; a shared one is named above
                    fell = (old - new) * 2**20
                    rule(0 < PEAK_SHARE * saved <= fell, f"{n}: the peak fell by {fell / 1e6:.1f} MB, the maps by {saved / 1e6:.1f} MB; at least {100 * PEAK_SHARE:g} % of it is asked")

    # 2. The answers lie within the tolerances in force, in both pairs and in the quick subset.
    result["tolerance"], quick = {}, {}
    in_force = s["parity"]["tolerance"]

    def within(n, what, a, b):
        for k, r in in_force.get(n, {}).items():
            q = result["tolerance"].setdefault(f"{n} {what}", {})[k] = run.tolerance(r, a.get(k), b.get(k))
            rule(q["inside"], f"{n} {what}: {k} {run.show(q['old'])} and {run.show(q['new'])}, {run.limit_text(r)}" + (" is broken" if q["inside"] is False else " cannot be told"))

    def figures(n, at):
        try:
            return run.figures(s, n, out / at, legs_[at][1]) if done(at) else {}
        except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
            rule(None, f"{at}: the judge failed: {type(e).__name__} {e}")
            return {}

    for n in run.names(s, "speed"):
        if n in in_force:
            for k in "12":
                within(n, f"B{k} against A{k}", *(figures(n, f"speed/{n}/{q}{k}") for q in "AB"))

    # 3. No figure of the quick subset fails new. The old program in the same lease is the accepted one here.
    for n in run.names(s, "quick"):
        a = run.judge_case(s, n, out / "quick/A" / n, None)
        values = lambda c: {k: v["value"] for k, v in c["checks"].items()} | c.get("more", {})
        b = run.judge_case(s, n, out / "quick/B" / n, {"cases": {n: {"values": values(a)}}})
        quick[n] = {"A": a, "B": b}
        for k, c in b["checks"].items():
            if c["word"] in run.BAD:
                fails = c["word"].startswith("fails")
                rule(False if fails and a["checks"].get(k, {}).get("word") != c["word"] else None, f"{n} {k} with the option: {c['word']} ({run.show(c['value'])}; old program {run.show(values(a).get(k))})")
        within(n, "in the quick subset", values(a), values(b))
    result["quick"] = quick

    # 4. No judged case loses speed.
    speed = out / "speed/result.json"
    if not speed.is_file() and (out / "speed/run.json").is_file():
        run.judge(out / "speed")
    r = json.loads(speed.read_text()) if speed.is_file() else None
    result["speed"] = {}
    rule(None if r is None else True, "no speed runs")
    for c in r["cases"] if r else []:
        n, told = c["case"], c["word"] == "told"
        result["speed"][n] = {k: c.get(k) for k in ("word", "why", "ratio", "psps")} | {"pairs": [p["ratio"] for p in c.get("pairs", [])]}
        rule(None if c["word"] == "cannot be told" else True, f"speed of {n}: {'; '.join(c['why'])}")
        if told:
            rule(c["ratio"] >= s["speed_rule"]["loss_on_any_case"], f"{n} lost speed: {c['ratio']:.3f}")

    # 5. Without the option nothing changes.
    result["without the option"] = {}
    for n in s["parity"]["exact"]:
        a, again, b = f"speed/{n}/A1", f"speed/{n}/A2", f"off/{n}"
        if all(map(done, (a, again, b))):
            diff, own = run.same_run(s, out / a, out / b), run.same_run(s, out / a, out / again)
            word = "identical" if not diff else "cannot be told" if set(diff) <= set(own) else "different"
            result["without the option"][n] = {"word": word, "differences": diff}
            rule({"identical": True, "different": False}.get(word), f"{n} without the option against the old program: {word}")

    word, code = ("rejected", 1) if broken else ("cannot be told", 3) if open_ else ("kept", 0)
    result |= {"word": word, "rules_broken": broken, "cannot_be_told": open_}
    mb = lambda v: f"{v / 1e6:.1f}"
    rows = [[f"`{n}`", run.million((c["psps"] or {}).get("A")), run.million((c["psps"] or {}).get("B")), " / ".join(f"{p:.3f}" for p in c["pairs"]) or "-", c["word"]] for n, c in result["speed"].items()]
    tols = [[f"`{w}`", k, run.show(q["old"]), run.show(q["new"]), run.limit_text(q["rule"]), {True: "inside", False: "**outside**", None: "cannot be told"}[q["inside"]]]
            for w, v in result["tolerance"].items() for k, q in v.items()]
    figs = [[f"`{n}`", k, run.show(q["A"]["checks"].get(k, {}).get("value")), run.show(c["value"]), run.limit_text(c["limit"]), c["word"]] for n, q in quick.items() for k, c in q["B"]["checks"].items()]
    text = "\n".join([f"# Half-precision wall map: {word}\n\n{run.NOTE}. Rules: validation/runs/M1-115/half_map/RULES.md. A: old program. B: new program with `wcsph.{OPTION}`.\n",
                      *[f"- broken: {w}" for w in broken], *[f"- cannot be told: {w}" for w in open_],
                      "\n## Device memory\n", run.table(["case", "maps A, MB", "maps B, MB", "peak A, MiB", "peak B, MiB"], [[f"`{n}`", *map(mb, m["map_bytes"]), *map(run.show, m["peak_mib"])] for n, m in result["memory"].items()]),
                      "## Speed\n", run.table(["case", "A, million", "B, million", "B1/A1 / B2/A2", "word"], rows), "Million fluid-particle-steps per second. Stages: speed/table.md; its own parity words do not apply, the option changes numbers.\n",
                      "## Answers against the tolerances in force\n", run.table(["runs", "figure", "A", "B", "rule", "word"], tols, 2),
                      "## Quick subset\n", run.table(["case", "figure", "A", "B", "limit", "word of B"], figs, 2),
                      "## New program without the option against the old one\n", run.table(["case", "word"], [[f"`{n}`", v["word"]] for n, v in result["without the option"].items()]),
                      run.any_order_text(s) if "sums_in_any_order" in s["parity"] else ""])
    (out / "result.json").write_text(json.dumps(result, indent=1) + "\n")
    (out / "table.md").write_text(text)
    print(text)
    return code


def main(argv):
    if argv == ["ready"]:
        lack = missing(load_set())
        print(f"missing: {', '.join(lack)}" if lack else "ready")
        return 4 if lack else 0
    if not (len(argv) == 2 and argv[0] in ("prepare", "runs", "judge") or len(argv) == 3 and argv[0] == "runs" and argv[2] == "--dry-run"):
        print(__doc__, file=sys.stderr)
        return 2
    out = pathlib.Path(argv[1]).absolute()
    try:
        return {"prepare": prepare, "runs": lambda o: runs(o, len(argv) == 3), "judge": judge}[argv[0]](out)
    except run.Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
