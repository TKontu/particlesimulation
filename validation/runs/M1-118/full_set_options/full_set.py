#!/usr/bin/env python3
"""Do the sort, the reach test and half-precision wall maps together change any answer of the small set? The answer by RULES.md, on top of run.py judge.
LLM-built (R26/A77), not expert-reviewed.

  full_set.py reference     no card: writes reference.json from the recorded first runs in the data folder
  full_set.py rates OUT     no card, before run.py judge, which deletes saved states: steps per second early and late, into OUT/rates.json
  full_set.py judge OUT     no card: reads OUT/full, OUT/control and OUT/rates.json, writes OUT/result.json and OUT/table.md

Exit of judge: 0 no answer changed, 1 an answer changed, 3 cannot be told; 2 wrong call, 4 a file is missing or is not what it should be,
5 this script itself failed: that is no answer."""
import json, math, pathlib, re, shutil, sys, tempfile, traceback

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "metrics/small_set"))
import judges, run

DATA = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-118")
REFERENCE = HERE / "reference.json"
RECORDED = {"first_run/quick1": ("rest_4mm", "ring_2mm", "splash_4mm", "mixed_2mm"), "file_cases_first_run/files": ("tank_h40", "rest_edges_4mm", "couette_050", "two_rollers"),
            "film_cases_first_run/film": ("film_roll", "film_thin"), "known_cases_first_run/known": ("dam_5mm", "drain_n10", "emitter_n10"), "jet_fall_cases_first_run/jet_fall": ("jet_032", "fall_4mm")}
CONTROL = "blob_flight"                                                                      # no recorded answer: it runs once without the options, in the same lease
EVERY = 1000
WITH = {"reorder_every": EVERY, "wall_map_reach_test": True, "wall_map_half": True}
SORTED, TANKS = ("splash_4mm", "mixed_2mm", "drain_n10", "emitter_n10"), ("drain_n10", "emitter_n10")
NO, OPEN, YES = "no", "cannot be told", "yes"

# RULES.md, "How a case is compared", 2: the scatter of the known failures, as a share of the value or absolute.
BORROWED = {"share": 0.05}
SCATTER = {("rest_edges_4mm", "sump_scatter_pa"): BORROWED, ("couette_050", "torque_error_pct"): BORROWED, ("jet_032", "force_over_momentum_flux"): BORROWED, ("dam_5mm", "front_speed"): BORROWED, ("drain_n10", "cd"): {"absolute": 0.00252}, ("dam_5mm", "area_peak_mb"): {"share": 0.52}, ("dam_5mm", "later_over_measured"): {"share": 0.12}, ("dam_5mm", "impulse_88ms_mb_s"): {"share": 0.42}}
# "Cases that scatter by memory order alone": smallest and largest of eight orders of tank_h40 (still_water/result.json, option_switches/result.json).
ORDERS = {("tank_h40", "fastest_mm_s"): (30.905705875480862, 315.80945856594985), ("tank_h40", "worst_pressure_error_pct"): (1.5755306189465412, 2.0032037733856005)}
STOP_SHARE = 0.05                                                                            # of the time at which a film stopped
# RULES.md, "How a case is compared", 4: the guards of the solver, by the messages of wcsph.rs (step), neighbours.rs, scene.rs (circulate) and tank_drain.rs (run).
BEFORE = r"(error: )?(step \d+, t = [0-9.]+ s: )?"                                            # main.rs and film.rs put this before the message
GUARDS = {"the speed guard": r"max \|u\| = \S+ m/s exceeds \S+ c0 = \S+ m/s at step \d+", "a value that is not finite": r"\d+ fluid particles became non-finite at step \d+",
          "too much oil taken out for its speed": r"run failed at step \d+: \d+ of \d+ oil particles passed the speed limit", "too many neighbours": r"a particle has \d+ neighbours, above max_neighbours = \d+",
          "the neighbour pool is exhausted": r"neighbour pool exhausted: \d+ entries needed", "the particle pool is empty": r"(particle pool empty|pool exhausted) at t = \S+ s: \d+ particles could not be (returned|emitted)"}
COST = {"without options": 11.7, "with the sort": 4.1, "first milestone": 5.0, "target": 1.15}    # GPU-hours per simulated second of mixed oil, decision 0033


def worst(words):
    return next((w for w in (YES, OPEN) if w in words), NO)


def graded(distance, scatter):
    return NO if distance <= scatter else OPEN if distance <= 2 * scatter else YES


def compare(s, case, check, old, new):
    """(word, reason) for one figure: old is the reference, new the run with the options."""
    limit = s["cases"][case]["checks"][check]["limit"]
    usable = lambda v: v is not None and not (isinstance(v, float) and not math.isfinite(v))
    if not usable(new) or not usable(old):
        return OPEN, "no value in the " + ("run" if not usable(new) else "reference")
    passed, passes = (run.inside(limit, v, old) for v in (old, new))
    if (case, check) in ORDERS:
        low, high = ORDERS[case, check]
        top = high + (high - low)
        if passed and passes:
            return NO, ""
        if not passed and low <= new <= high:
            return NO, f"inside the {low:.4g} to {high:.4g} of eight orders in memory; one run cannot show less"
        return (YES, f"above {top:.4g}: the largest of eight orders in memory plus their whole range") if new > top else (OPEN, f"one run outside its limit or outside the {low:.4g} to {high:.4g} of eight orders in memory")
    if passed:
        if not passes:
            return YES, f"passed, now outside its limit ({run.limit_text(limit)})"
        rule = s["parity"]["tolerance"].get(case, {}).get(check)
        if rule and run.tolerance(rule, old, new)["inside"] is not True:
            return YES, f"outside the tolerance in force, {run.limit_text(rule)}"
        return NO, ""
    q = SCATTER.get((case, check))
    if q is None:
        return OPEN, "outside its limit in the reference, and the rules give no scatter for it"
    scatter = q.get("absolute", q.get("share", 0) * abs(old))
    word = graded(abs(new - old), scatter)
    why = {NO: "", OPEN: f"more than its scatter ({scatter:.3g}) from the reference, less than twice", YES: f"more than twice its scatter ({scatter:.3g}) from the reference"}[word]
    if passes:
        why = "; ".join(filter(None, (why, "now inside its limit: one run, no cure")))
    return word, why


def stop_of(why, record=None):
    """(guard, time) of a run that a guard of the solver ended; (None, time) if it was anything else: a card, a disk, a file, or a message nobody listed."""
    flood = ((record or {}).get("tank_drain") or {}).get("flooding") or {}
    if flood.get("flagged") is True:                                                         # tank_drain.rs ends the run there and writes its record
        return "more liquid in the tank than the case allows", flood.get("flagged_at_s")
    t = re.search(r"t = ([0-9.]+) s", why)
    return next((k for k, m in GUARDS.items() if re.match(BEFORE + m, why)), None), float(t.group(1)) if t else None


def ended_from_outside(leg):
    """A run over its time limit or killed: that is no answer of the program."""
    return leg is None or leg.get("timed_out") or leg.get("exit") is None or leg["exit"] < 0


def options_seen(case, block, record):
    """Which options left their trace in the record."""
    body = record.get(block) or {}
    maps, stages = body.get("wall_map") or {}, (body.get("performance") or {}).get("stages") or {}
    return {"reorder_every": "cell_order" in body or "cell_order" in stages, "wall_map_reach_test": "reach_test" in maps, "wall_map_half": "stored_as" in maps}


def expected(case):
    return {"reorder_every": case in SORTED, "wall_map_reach_test": case not in TANKS, "wall_map_half": case not in TANKS}


def judge_case(s, case, old, new, leg, record, taken):
    """One case. old: its entry of reference.json; new: its entry in the result.json of run.py; leg, record: files of the run, None if absent; taken: where run.json says the options went."""
    out = {"case": case, "figures": {}, "why": []}
    on = {k: bool((taken.get(k) or {}).get("on")) for k in WITH}
    out["options"] = [k for k, v in on.items() if v]

    def end(word, *why):
        return {**out, "word": word, "why": [*out["why"], *why]}

    if new is None or new["status"] in ("missing", "refused") or ended_from_outside(leg):
        return end(OPEN, f"{(new or {}).get('status', 'missing')}: {(new or {}).get('why') or 'not run, or ended from outside'}")
    if on != expected(case):
        return end(OPEN, f"the program took other options than RULES.md says: {', '.join(out['options']) or 'none'}")
    if record is not None:
        seen = options_seen(case, s["cases"][case]["block"], record)
        if seen != on:
            return end(OPEN, f"the record does not show the options as asked: {', '.join(k for k in WITH if seen[k] != on[k])}")
    was, t0 = stop_of(old["why"]) if old["status"] == "stopped" else (None, None)
    if old["status"] not in ("done", "stopped") or old["status"] == "stopped" and was is None:
        return end(OPEN, f"no reference: {old['status']} {old['why']}")
    if new["status"] == "stopped":
        kind, t = stop_of(new["why"], record)
        out["stopped"] = {"why": new["why"], "guard": kind, "time_s": t}
        if kind is None:
            return end(OPEN, f"stopped, but not by a guard of the solver: {new['why']}")
        if old["status"] != "stopped":
            return end(YES, f"stopped early by {kind}, the reference ran to its end: {new['why']}")
        if kind != was:
            return end(YES, f"stopped by another guard, {kind}: {new['why']}")
        if t is None or t0 is None:
            return end(OPEN, "stopped for the same reason, no time given")
        return end(graded(abs(t - t0), STOP_SHARE * t0), f"never a pass; stopped by the same guard at {t:.4f} s, reference {t0:.4f} s ({100 * (t / t0 - 1):+.1f} %)")
    if record is None:
        return end(OPEN, "no record to see the options in")
    if old["status"] == "stopped":
        return end(YES, "ran to its end, the reference stopped early")
    words = []
    for check in s["cases"][case]["checks"]:
        a, b = old["values"].get(check), (new["checks"].get(check) or {}).get("value")
        word, why = compare(s, case, check, a, b)
        out["figures"][check] = {"reference": a, "value": b, "word": word, "why": why}
        words.append(word)
    return end(worst(words), *[f"{k}: {v['why']}" for k, v in out["figures"].items() if v["why"]])


def entry(c):
    """What is kept of a case of a result.json as reference."""
    speed = c.get("speed") or {}
    return {"status": c["status"], "why": c["why"], "values": {k: q["value"] for k, q in c["checks"].items()}, "loop_s": speed.get("loop_s"), "psps": None if c.get("speed_unusable") else speed.get("psps")}


def make_reference():
    out = {"note": f"{run.NOTE}. Made by full_set.py reference from the recorded first runs of 2026-12-20: locked scheme, none of the options, one run per case", "from": {}, "cases": {}}
    for folder, cases in RECORDED.items():
        r = json.loads((DATA / folder / "result.json").read_text())
        out["from"][folder] = {"program": r["revision"]["binary"], "sha256": run.sha256(DATA / folder / "result.json")}
        by = {c["case"]: c for c in r["cases"]}
        for n in cases:
            leg = json.loads((DATA / folder / n / "leg.json").read_text())
            out["cases"][n] = {"run": folder, **entry(by[n]), "seconds": round(leg["ended"] - leg["started"], 1), "record_sha256": run.sha256(DATA / folder / n / "record.json")}
    return out


# ---- speed

def quarters(points):
    """Steps per second in the first and the last quarter of the steps covered, from (step, seconds); None with fewer than four points."""
    points = sorted(set(points))
    if len(points) < 4:
        return None
    steps, seconds = zip(*points)

    def at(step):
        k = next(k for k in range(1, len(steps)) if steps[k] >= step)
        return seconds[k - 1] + (seconds[k] - seconds[k - 1]) * (step - steps[k - 1]) / (steps[k] - steps[k - 1])

    a, b = steps[0], steps[-1]
    quarter, first, last = (b - a) / 4, at(a + (b - a) / 4) - seconds[0], seconds[-1] - at(b - (b - a) / 4)
    return None if min(first, last) <= 0 else {"from_step": a, "to_step": b, "first_quarter": quarter / first, "last_quarter": quarter / last}


def rate_points(d, c):
    """(step, seconds of the run) from the saved states of a scene, or from the times at which a tank case wrote its pictures."""
    if c["block"] == "scene":
        return [(step, seconds) for step, seconds, _ in map(judges.order_test().state_head, sorted((d / "states").glob("*.bin")))]
    if c["block"] == "tank_drain":
        frames = sorted((d / "frames").glob("frame_*.csv"))
        return [(round(k * c["steps"] / (len(frames) - 1)), p.stat().st_mtime) for k, p in enumerate(frames)] if len(frames) > 1 else []
    return []


def make_rates(out):
    s, rates = run.load_set(), {}
    for n in SORTED:
        try:
            rates[n] = quarters(rate_points(out / "full" / n, s["cases"][n]))
        except Exception as e:                                                               # a torn state: the judging must still come
            rates[n] = None
            print(f"no rates of {n}: {type(e).__name__} {e}", file=sys.stderr)
    return rates


def cost_of_mixed_oil(new, record, s):
    """GPU-hours per simulated second over the 400 steps of mixed_2mm, sort included; None with the reason if the time cannot be used."""
    if not new or new["status"] != "done" or record is None:
        return None, "mixed_2mm did not run to its end"
    if new["speed_unusable"]:
        return None, new["speed_unusable"]
    simulated = record["scene"]["end_time_s"] - record["scene"]["resumes"][-1]["time_s"]
    return new["speed"]["loop_s"] / 3600 / simulated, ""


# ---- the answer

def load(path):
    """A JSON object; None if it is absent or cannot be read, such as a record that was cut off."""
    try:
        r = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return r if isinstance(r, dict) else None


def program_of(out, revision):
    """(whether the answer may stand, what the table says) about the program: the launcher writes "built" or "given" and the revision of its checkout."""
    try:
        how, checkout = (out / "checkout.txt").read_text().split()
    except (OSError, ValueError):
        how, checkout = None, None
    if how == "given":
        return True, f"Program `{revision}`, given by hand; the checkout was at `{checkout}`"
    if how == "built" and checkout == revision:
        return True, f"Program `{revision}`, built by the launcher from this revision"
    return False, f"Program `{revision}`. **It is " + (f"not the revision the launcher built from `{checkout}`" if how == "built" else "not known which revision the launcher built from") + ", so no word is given**"


def at_work(path, own):
    """Granted leases of this project in an output of gq status, without our own: [(lease, claims, note)]; None if that is not known."""
    try:
        lines = path.read_text().splitlines()
    except (OSError, ValueError):
        return None
    if not any(x.startswith("Leases") for x in lines):
        return None
    found = [(re.match(r"\s+(\S+)\s+granted\s+particlesimulation\S*\s+(.+?)\s+until ", x), after.strip()) for x, after in zip(lines, [*lines[1:], ""])]
    return [(m.group(1), m.group(2), after.removeprefix("note: ") if after.startswith("note: ") else "") for m, after in found if m and m.group(1) != own]


def at_work_text(seen):
    """One line for the table: cards of this project beside ours, then its other leases. It decides nothing."""
    cards, rest = [], []
    for when, leases in seen.items():
        if leases is None:
            rest.append(f"at the {when}: not known")
        for lease, claims, note in leases or ():
            (cards if "gpu" in claims else rest).append(f"{'' if 'gpu' in claims else 'a lease without a card '}at the {when}: `{lease}` ({claims}; {note})")
    return " ".join(filter(None, ["**Another card of this project was at work** " + ", ".join(cards) + "." if cards else "", "Also " + ", ".join(rest) + "." if rest else "", "" if cards or rest else "No other lease of this project was seen at the start or the end."]))


def film_slices(d, record):
    """slices.png of a film that stopped early, from the last layer in its record; run.py draws only finished runs. A picture that fails changes no word."""
    png = d / "slices.png"
    try:
        if png.is_file():
            return str(png)
        with tempfile.TemporaryDirectory() as t:
            p, c = pathlib.Path(t) / "record.json", record["couette"]
            p.write_text(json.dumps({**record, "couette": {**c, "averaging_window_s": [0.0, c["simulated_time_s"]]}}))      # film_pictures takes its time from there: here the time of the stop
            shutil.rmtree(d / "watch", ignore_errors=True)
            judges.film_pictures(p, d / "watch")
        return run.slices(d)
    except Exception as e:
        return f"failed: {type(e).__name__} {e}"


def judge(out):
    s, full, control = run.load_set(), load(out / "full/result.json"), load(out / "control/result.json")
    run.need(full is not None and "options" in full, 4, f"{out / 'full/result.json'} is missing, cannot be read or is no run with options: run.py judge comes first")
    run.need(full["options"]["asked"] == WITH, 4, f"the run asked for {full['options']['asked']}, RULES.md for {WITH}")
    reference = load(REFERENCE)
    old = dict(reference["cases"])
    same = control is not None and control["sha256"]["binary"] == full["sha256"]["binary"] and "options" not in control
    told = {c["case"]: c for c in control["cases"]} if same else {}
    old[CONTROL] = entry(told[CONTROL]) if CONTROL in told else {"status": "missing", "why": "the control run without options", "values": {}}
    by, cases, pictures = {c["case"]: c for c in full["cases"]}, [], {}
    for n in run.names(s, "full"):
        d = out / "full" / n
        record = load(d / "record.json")
        cases.append(judge_case(s, n, old[n], by.get(n), load(d / "leg.json"), record, full["options"]["cases"].get(n, {})))
        if n.startswith("film") and record is not None and by.get(n, {}).get("status") == "stopped":
            pictures[n] = film_slices(d, record)
    stands, program = program_of(out, full["revision"]["binary"])
    word = worst([c["word"] for c in cases]) if stands else OPEN
    mixed = load(out / "full/mixed_2mm/record.json")
    cost, why = cost_of_mixed_oil(by.get("mixed_2mm"), mixed, s)
    rates = load(out / "rates.json") or {}
    sorts = {n: ((load(out / "full" / n / "record.json") or {}).get("scene") or {}).get("cell_order", {}).get("reorders_since_start_or_resume") for n in SORTED}
    result = {"note": f"{run.NOTE}; rules: validation/runs/M1-118/full_set_options/RULES.md", "program": full["revision"]["binary"], "program_text": program, "options": WITH, "word": word, "cases": cases,
              "cost_of_mixed_oil": {"gpu_hours_per_simulated_second": cost, "why": why, "to_compare": COST}, "rates": rates, "sorts": sorts, "pictures": pictures,
              "at_work": {when: at_work(out / f"leases_at_the_{when}.txt", full.get("lease")) for when in ("start", "end")}, "result_of_the_set_sha256": run.sha256(out / "full/result.json")}
    table = text(s, result, by, old)                                                         # before anything is written: a crash leaves no answer behind
    (out / "table.md").write_text(table)
    (out / "result.json").write_text(json.dumps(result, indent=1) + "\n")
    print(table)
    return {NO: 0, YES: 1, OPEN: 3}[word]


FOLLOWS = {NO: "reach test and half maps become the only way. The sort still needs the loss between two sorts measured", YES: "none of the three becomes the only way because of this run. The changed case runs again: new program without options, then one option at a time",
           OPEN: "the open cases run again by name. Nothing becomes the only way until they are told"}


def text(s, result, by, old):
    letter = {"reorder_every": "sort", "wall_map_reach_test": "reach", "wall_map_half": "half"}
    rows = [[f"`{c['case']}`", ", ".join(letter[k] for k in c["options"]) or "-", c["word"] if c["word"] == NO else f"**{c['word']}**", "; ".join(c["why"]) or "-"] for c in result["cases"]]
    figures = [[f"`{c['case']}`", k, run.show(v["reference"]), run.show(v["value"]), run.limit_text(s["cases"][c["case"]]["checks"][k]["limit"]), v["word"]] for c in result["cases"] for k, v in c["figures"].items()]
    speed = []
    for c in result["cases"]:
        new, was = by.get(c["case"]) or {}, old[c["case"]].get("psps")
        now = new["speed"]["psps"] if new.get("speed") and not new.get("speed_unusable") else None
        speed.append([f"`{c['case']}`", run.million(was), run.million(now), f"{now / was:.2f}" if now and was else "-"])
    cost, loss = result["cost_of_mixed_oil"], []
    for n, q in result["rates"].items():
        count = result["sorts"].get(n)
        loss.append([f"`{n}`", "not recorded" if count is None else count, *([f"{q['first_quarter']:.1f}", f"{q['last_quarter']:.1f}", f"{q['from_step']} to {q['to_step']}"] if q else ["-", "-", "too few times"])])
    return "\n".join([f"# Sort, reach test and half maps together: does an answer of the small set change? {result['word']}\n",
        f"{run.NOTE}. Rules: validation/runs/M1-118/full_set_options/RULES.md. {result['program_text']}.\n",
        f"All three options are on together in `splash_4mm` and `mixed_2mm` only. Times the sort moved the particles there: {', '.join(f'`{n}` ' + ('not recorded' if result['sorts'][n] is None else str(result['sorts'][n])) for n in ('splash_4mm', 'mixed_2mm'))}.\n",
        at_work_text(result["at_work"]) + " Speed decides nothing in this check.\n",
        f"**Proposed next:** {FOLLOWS[result['word']]}. The planner decides.\n",
        run.table(["case", "options on", "changed?", "why"], rows, 4),
        "## Figures\n", run.table(["case", "figure", "reference", "with options", "limit", "changed?"], figures, 2),
        "## Cost\n", (f"**{cost['gpu_hours_per_simulated_second']:.2f} GPU-hours per simulated second of mixed oil**, over 400 steps of `mixed_2mm`, sort included, one run" if cost["gpu_hours_per_simulated_second"] else f"Cannot be told: {cost['why']}")
        + f". To compare: {', '.join(f'{k} {v:g}' for k, v in COST.items())}. Decision 0033 asks for 2000 steps twice, so this is an indication.\n",
        "Million fluid-particle-steps per second. The reference comes from another lease and an older program: an indication too.\n", run.table(["case", "reference", "with options", "ratio"], speed),
        "## Early and late\n", run.table(["case", "sorts", "steps/s, first quarter", "steps/s, last quarter", "steps covered"], loss),
        "What is lost between two sorts cannot be read from this: the tanks do not record their sorts and their liquid changes, the splash is short, and the mixed case has 400 steps.\n",
        *(["## Pictures of the films that stopped\n", "\n".join(f"- `{n}`: {p}" for n, p in result["pictures"].items()) + "\n"] if result["pictures"] else [])])


def main(argv):
    try:
        if argv == ["reference"]:
            REFERENCE.write_text(json.dumps(make_reference(), indent=1) + "\n")
            return 0
        if len(argv) == 2 and argv[0] in ("rates", "judge"):
            out = pathlib.Path(argv[1]).absolute()
            if argv[0] == "judge":
                return judge(out)
            if not (out / "rates.json").exists():                                            # the states are gone after the first judging
                (out / "rates.json").write_text(json.dumps(make_rates(out), indent=1) + "\n")
            return 0
    except run.Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return e.code
    except Exception:                                                                        # Python would end with 1, and that is an answer
        traceback.print_exc()
        return 5
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
