#!/usr/bin/env python3
"""The rest of the small set with the central viscosity form (M1-118): cases, runs and the words by RULES.md. LLM-built (R26/A79), not expert-reviewed.

  central_set.py prepare FIRST OUT [--dry-run]     no card: program, case files and start states to OUT, each case read by the program
  central_set.py left OUT PART                     the runs of a part that are still to be made, one per line
  central_set.py runs OUT PART [--dry-run]         in a gq lease on GPU 2 or 4: those runs, one after the other; whole runs are kept
  central_set.py judge OUT                         no card: the words by RULES.md; OUT/result.json and OUT/table.md
  central_set.py lease PART                        estimate, time limit in seconds and note of the lease of a part
run_central_set.sh calls them in turn. FIRST: the folder of the first check (central_viscosity/run1): its program, its ring and its start states.

Exit: 0 ready for the scheme, 10 not ready, 11 cannot be told. No word: 5 a run is missing, crashed or cannot be read; 6 this script failed;
2 wrong call or OUT exists; 4 wrong program, case or start state; 7 no lease, wrong card, or OUT is in use. 1 is never used: Python and bash end with it
when they crash."""
import argparse, contextlib, copy, fcntl, json, math, os, pathlib, re, shutil, signal, statistics, struct, subprocess, sys, tempfile, traceback
from typing import NamedTuple

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path[:0] = [str(HERE.parent / "central_viscosity"), str(HERE.parent / "still_water"), str(HERE.parent / "full_set_options")]
import check_central, full_set, still_water
import drift_draws, judges, run
from run import need

MODE, FORM = "central set", check_central.FORM
WORDS = {"ready": 0, "not ready": 10, "cannot be told": 11}
NO_WORD, FAILED = 5, 6
NO_ANSWER = "no answer"                                                                      # a film case that stops with and without the form (RULES.md)
FILMS = ("film_thin", "film_roll")
RISE_PCT = check_central.RISE_PCT[1]
ALIKE = 1.12                                                                                 # film_sound_speed/RULES.md; its script sets its own runs when imported
T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228}      # two-sided 95 %, by degrees of freedom


class Run(NamedTuple):
    case: str
    form: bool
    part: int
    seed: int = 0                                                                            # order in memory: 0 as the program fills the case


def _runs():
    out, sides = {}, (("without", False), ("with", True))
    for part, cases in ((1, ("ring_2mm", "two_rollers", "film_thin", "tank_h40", "rest_4mm", "blob_flight", "rest_edges_4mm")), (3, ("film_roll",)), (4, ("fall_4mm",))):
        out |= {f"{c}_{w}": Run(c, on, part) for c in cases for w, on in sides}
    out |= {f"rest_edges_4mm_{w}_{k}": Run("rest_edges_4mm", on, 1, k) for k in (1, 2, 3) for w, on in sides}
    out |= {f"splash_4mm_{w}_{k}": Run("splash_4mm", on, 2, k) for k in range(1, 7) for w, on in sides}
    return dict(sorted(out.items(), key=lambda x: x[1].part))                                # both sides of a pair after each other, so that a stop loses least


RUNS = _runs()
CASES = list(dict.fromkeys(r.case for r in RUNS.values()))
DRAWN = ("rest_edges_4mm", "splash_4mm")
FIRST_PAIR = {False: "splash_locked", True: "splash_central"}                                # runs of the first check: their states at 5 ms start the splashes
# Seconds with the card alone, start-up included: first runs of the set and of the first check. film_roll: to its end; it stopped at 572 s (RULES.md).
SECONDS = {"ring_2mm": 35, "two_rollers": 118, "film_thin": 4, "tank_h40": 124, "rest_4mm": 48, "blob_flight": 41, "rest_edges_4mm": 62, "splash_4mm": 138, "film_roll": 930, "fall_4mm": 1154}
ESTIMATE = {1: "40m", 2: "50m", 3: "45m", 4: "55m"}                                          # the card may be shared: up to 3.5 times as long was seen there


def time_limit(r):
    """On a shared card a splash took 3.5 times as long as alone (drift_draws)."""
    return max(300, math.ceil(5 * SECONDS[r.case] * (1.33 if r.case == "film_roll" and r.form else 1)))


def lease(part):
    names = [n for n, r in RUNS.items() if r.part == part]
    return ESTIMATE[part], sum(time_limit(RUNS[n]) for n in names) + 900, f"M1-118 central viscosity form, rest of the small set, part {part} of {len(ESTIMATE)}: {len(names)} runs; no time judged, may share the card"


# ---- cases

def inner(case):
    """The part of a case file that the record repeats."""
    return case if "wcsph" in case else next(iter(case.values()))


def ring_steps(c):
    """couette.rs, derive: the smallest of three limits. In film_roll the form makes viscosity the smallest."""
    w, h = c["wcsph"], c["wcsph"].get("h_ratio", 1.5) * c["spacing_m"]
    dt = min(w.get("cfl", 0.25) * h / (c["sound_speed_m_s"] + abs(c["omega_rad_s"]) * c["r_inner_m"]), w.get("viscous_cfl", 0.125) * h * h * c["density_kg_m3"] / w["viscosity_pa_s"],
             0.25 * math.sqrt(h / w.get("gravity_m_s2", 9.81)) if c.get("film") else math.inf)
    return math.ceil(w["end_time_s"] / dt)


def make(folder):
    """The case file of each run, and the small set with the runs in place of its cases, for its own functions."""
    s = run.load_set()
    base, cases, entries = run.write_cases(s, CASES, folder), {}, {}
    for name, r in RUNS.items():
        case, entry = json.loads(base[r.case].read_text()), copy.deepcopy(s["cases"][r.case])
        if r.form:
            inner(case)["wcsph"].update(FORM)
        if entry["block"] == "couette":
            entry["steps"] = ring_steps(case["couette"])
        entry.pop("frames", None)                                                            # only run.py repeat reads them
        cases[name], entries[name] = case, entry | {"time_limit_s": time_limit(r)}
    return cases, {**s, "cases": entries}


def path(out, name):
    return out / f"cases/{name}.json"


def load(out):
    return {**run.load_set(), "cases": json.loads((out / "cases/entries.json").read_text())}


def start_state(out, name):
    """Where the start state of a run in another order lies; None for a run from the start."""
    return out / f"start/{name}.bin" if RUNS[name].seed else None


def command(s, out, name):
    return run.command(s, name, out / "program", path(out, name), out / name, start_state(out, name), s["cases"][name].get("save_every_s"))


# ---- before the lease

def first_check(first):
    """What is taken from the first check, with the SHA-256 that its own run.json names."""
    need((first / "run.json").is_file(), 4, f"{first} holds no first check (central_viscosity)")
    meta, program = json.loads((first / "run.json").read_text()), first / "build/head/target/release/particlesimulation"
    need(program.is_file() and run.sha256(program) == meta["program_sha256"], 4, f"{program} is not the program of {first / 'run.json'}")
    states = {}
    for on, name in FIRST_PAIR.items():
        need(run.sha256(check_central.path(first, name)) == meta["case_sha256"][name], 4, f"the case {name} of the first check has changed")
        states[on] = next(iter(sorted((first / name / "states").glob("*.bin"))), None)
        need(states[on] is not None, 4, f"no saved state in {first / name / 'states'}")
    return meta, program, states


def accepts_the_form(program, cases, folder):
    """The program reads ring, film and tank cases only after it has a card. It checks their options before that when they stand in a dam_break case: so there.
    Asked three times: with the form, with a step limit above the one the form needs, and with half-precision wall maps. The last two must be refused."""
    blob = cases["blob_flight_without"]
    for name, r in RUNS.items():
        if not r.form or r.seed > 1:
            continue
        for k, (extra, want) in enumerate((({}, run.NO_CARD), ({"viscous_cfl": 0.0501}, "viscous_cfl"), ({"wall_map_half": True}, "wall_map_half"))):
            case = copy.deepcopy(blob)
            still = inner(case)["wcsph"]
            inner(case)["wcsph"] = {**inner(cases[name])["wcsph"], "end_time_s": still["end_time_s"], "gravity_m_s2": still.get("gravity_m_s2", 9.81), **extra}
            p = folder / f"{name}_{k}.json"
            p.write_text(json.dumps(case) + "\n")
            q = subprocess.run([str(program), "run", str(p)], env={**os.environ, "CUDA_VISIBLE_DEVICES": ""}, capture_output=True, text=True, timeout=300)
            need(q.returncode != 0 and want in q.stderr, 4, f"options of {name} {extra}: the program should say '{want}', it says: {q.stderr.strip()[-300:]}")


def digests(out):
    """Everything that must stay as it was prepared."""
    files = ["program", "cases/entries.json", *(f"cases/{n}.json" for n in RUNS), *(f"start/{n}.bin" for n, r in RUNS.items() if r.case == "splash_4mm")]
    return {f: run.sha256(out / f) if (out / f).is_file() else None for f in files}


def prepare(first, out, dry):
    if dry:
        print("cp", first / "build/head/target/release/particlesimulation", out / "program")
        for name, r in RUNS.items():
            print(f"# {name}: {r.case} of the small set" + (f", with {json.dumps(FORM)}" if r.form else ", unchanged") + (f", order in memory {r.seed}" if r.seed else ""))
            if r.case == "splash_4mm":
                print("python3 -I", ROOT / run.REORDER, first / FIRST_PAIR[r.form] / "states/<first saved state>", start_state(out, name), "--shuffle", r.seed)
        return 0
    need(not os.path.lexists(out), 2, f"{out} exists; nothing is written over")
    need(ROOT not in out.resolve().parents, 2, f"{out} lies in the repository; raw output stays outside git")
    meta, program, states = first_check(first)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=out.name + ".part_") as t:       # OUT appears whole or not at all
        new = pathlib.Path(t) / "out"
        (new / "cases").mkdir(parents=True)
        (new / "start").mkdir()
        shutil.copy(program, new / "program")
        cases, s = make(pathlib.Path(t) / "of_the_set")
        for name, case in cases.items():
            path(new, name).write_text(json.dumps(case, indent=1) + "\n")
        (new / "cases/entries.json").write_text(json.dumps(s["cases"], indent=1) + "\n")
        revision = run.identify(new / "program", {n: path(new, n) for n, r in RUNS.items() if r.seed < 2}, s)
        need(revision == meta["revision"], 4, f"the program says {revision}, the first check {meta['revision']}")
        for on, name in FIRST_PAIR.items():
            need(json.loads(check_central.path(first, name).read_text()) == cases[f"splash_4mm_{'with' if on else 'without'}_1"], 4, f"{name} of the first check is not the splash of today's set")
        (pathlib.Path(t) / "asked").mkdir()
        accepts_the_form(new / "program", cases, pathlib.Path(t) / "asked")
        for name, r in RUNS.items():
            if r.case == "splash_4mm":
                drift_draws.reorder(states[r.form], start_state(new, name), "--shuffle", str(r.seed))
        taken = {f: run.sha256(first / f) for f in (f"{n}/{q}" for n in ("couette_050", *FIRST_PAIR.values()) for q in ("record.json", "leg.json"))}
        note = {"mode": MODE, "revision": revision, "sha256": digests(new), "first_check": {"folder": str(first), "sha256": taken}, "solver_of_this_checkout_is_the_same": run.same_code(revision, "HEAD")}
        need(len({v for f, v in note["sha256"].items() if f.startswith("start/")}) == 12, 4, "two start states are the same")
        (new / "run.json").write_text(json.dumps(note, indent=1) + "\n")
        new.rename(out)
    print(f"{len(RUNS)} runs prepared; program {revision}")
    if not note["solver_of_this_checkout_is_the_same"]:
        print("note: the solver of this checkout is another one by now; the answer holds for the program above")
    return 0


# ---- whether a run is whole

MISSING = object()
UNREADABLE = (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, ArithmeticError, AssertionError, struct.error)      # what a damaged file raises in the judges


def within(asked, got):
    """Whether a record holds everything a case file asks for. What the program leaves out of its record at a default counts as that default."""
    if isinstance(asked, dict):
        return isinstance(got, dict) and all(within(v, got.get(k, still_water.LEFT_OUT.get(k, MISSING))) for k, v in asked.items())
    if isinstance(asked, list):
        return isinstance(got, list) and len(asked) == len(got) and all(map(within, asked, got))
    return asked == got


def wrong_run(s, out, name, meta, rec):
    """Why a record is not that of the run that was asked for."""
    w, form = rec["case"]["wcsph"], RUNS[name].form
    at_wall = bool((rec[s["cases"][name]["block"]].get("wall_map") or {}).get("central_viscosity"))
    return [t for t, bad in ((f"made by {rec['code_revision']}", rec["code_revision"] != meta["revision"]), ("not the case file", not within(inner(json.loads(path(out, name).read_text())), rec["case"])),
                             ("the form is on" if not form else "the form is off", (w.get("viscosity_form", "morris") == FORM["viscosity_form"]) != form),
                             (f"the record {'does not name' if form else 'names'} the form at the wall", at_wall != form), (f"ran on {rec['device'].get('name')}", rec["device"].get("name") != s["device"])) if bad]


def own_stop(text):
    """The guard of the solver that ended a run, by the list of full_set_options/RULES.md, section 4; None for anything else, such as an error of the card."""
    return full_set.stop_of(text or "")[0]


def of_the_run(e, d):
    """Whether what went wrong lies in the files of the run d. An OSError does only if a record or state of the run is missing. Any other, such as a full disk
    or a helper script that is gone, is a fault of the machine: it must not make a whole run look broken, so it ends this script (exit 6)."""
    if not isinstance(e, OSError):
        return True
    return isinstance(e, FileNotFoundError) and re.search(re.escape(f"{d}/") + r"(leg\.json|run\.log|record|states/|watch/)", str(e.filename or e)) is not None


def look(s, out, name, meta):
    """Status of a run: done, or stopped (the program ended it itself: an answer). missing and broken are no answer, and such a run is made again."""
    d, start = out / name, start_state(out, name)
    no = lambda why, status="broken": {"status": status, "why": why}
    if not (d / "leg.json").exists():
        return no("cut off from outside" if d.exists() else "not run", "missing")
    if (d / "unreadable.txt").exists():
        return no((d / "unreadable.txt").read_text().strip())
    try:
        leg, log, record = json.loads((d / "leg.json").read_text()), (d / "run.log").read_text(errors="replace"), d / "record.json"
        last = next((x for x in reversed(log.splitlines()) if x.strip()), "no output")[-300:]
        if leg["timed_out"]:
            return no(f"over the time limit of {s['cases'][name]['time_limit_s']} s")
        if leg["exit"] not in (0, 1):
            return no(f"exit {leg['exit']}: {last}")
        if leg["command"] != [str(x) for x in command(s, out, name)]:
            return no("it ran with another command")
        if start and (not start.is_file() or run.sha256(start) != start_sha256(out, name, meta)):
            return no("its start state is gone or has changed")
        if not record.exists():
            return {"status": "stopped", "why": last, "reason": own_stop(last), "at_s": None, "first_off_s": None} if leg["exit"] == 1 and own_stop(last) and " steps to t = " in log else no(f"exit {leg['exit']}: {last}")
        rec = json.loads(record.read_text())
        if wrong := wrong_run(s, out, name, meta, rec):
            return no("; ".join(wrong))
        body = rec[s["cases"][name]["block"]]
        film, circulation = body.get("film") or {}, body.get("circulation") or {}
        if halted := film.get("stopped") or circulation.get("stopped"):
            if not own_stop(halted):
                return no(halted)                                                            # film.rs and scene.rs put every error there, also one of the card
            at, off = body.get("simulated_time_s"), (film.get("thrown_off") or {}).get("first_time_s")
            return {"status": "stopped", "why": halted, "reason": own_stop(halted), "at_s": at, "first_off_s": off if off is not None and off < at else None}
        if start:
            judges.order_test().state_head(start)                                            # read_leg would take a fault here for one of the record
        whole = run.read_leg(s, name, d)
    except UNREADABLE as e:
        if not of_the_run(e, d):
            raise
        return no(f"cannot be read: {type(e).__name__} {e}")
    if whole["status"] != "done":
        return no(f"{whole['status']}: {whole['why']}")
    steps = rec["scene"].get("steps_done", rec["scene"]["steps"]) if "scene" in rec else s["cases"][name]["steps"]      # read_leg does not check it after a start from a state
    return {"status": "done", "why": "", "leg": whole} if steps == s["cases"][name]["steps"] else no(f"{steps} of {s['cases'][name]['steps']} steps")


def is_whole(s, out, name, meta):
    return look(s, out, name, meta)["status"] in ("done", "stopped")


def opened(out):
    need((out / "run.json").is_file(), 2, f"{out} holds no series: call prepare first")
    meta = json.loads((out / "run.json").read_text())
    need(meta.get("mode") == MODE, 2, f"{out} holds another series")
    return meta


def left(out, part):
    meta, s = opened(out), load(out)
    return [n for n, r in RUNS.items() if r.part == part and not is_whole(s, out, n, meta)]


# ---- the runs

@contextlib.contextmanager
def alone_in(out):
    """One launcher or judge at a time. The result of an earlier judging goes: it must not outlive runs that change or a judge that fails."""
    with open(out / "in_use", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise run.Refused(7, f"another launcher or judge works in {out}") from None
        for f in ("result.json", "table.md"):
            (out / f).unlink(missing_ok=True)
        yield


def unchanged(out, meta):
    now = digests(out)
    need(now == meta["sha256"], 4, f"changed since prepare: {', '.join(f for f, v in now.items() if v != meta['sha256'].get(f))}")


def start_sha256(out, name, meta):
    """The splashes have theirs from prepare, the box at rest from the moment its state was made."""
    f = start_state(out, name).with_suffix(".sha256")
    return meta["sha256"].get(f"start/{name}.bin") or (f.read_text().strip() if f.exists() else None)


def make_start(s, out, name, meta):
    """The start state of a box at rest: the first one its run from the start has saved, shuffled. None while that run is not whole."""
    to, first = start_state(out, name), re.sub(r"_\d+$", "", name)
    note = to.with_suffix(".sha256")
    if to.exists() and run.sha256(to) == start_sha256(out, name, meta):
        return to
    if look(s, out, first, meta)["status"] != "done":
        return None
    for f in (to, note):
        f.unlink(missing_ok=True)                                                            # half written when a run was ended
    state = min((out / first / "states").glob("*.bin"), default=None)
    if state is None:
        return None
    note.write_text(drift_draws.reorder(state, to, "--shuffle", str(RUNS[name].seed)) + "\n")
    return to


def runs(out, part, dry):
    names = [n for n, r in RUNS.items() if r.part == part]
    if dry:
        s = {"cases": {n: run.load_set()["cases"][RUNS[n].case] for n in names}}
        for c in s["cases"].values():
            c.pop("frames", None)
        for n in names:
            print(*command(s, out, n), ">", out / n / "run.log", "2>&1")
        return 0
    meta, s = opened(out), load(out)
    still_water.check_card()
    card = os.environ["CUDA_VISIBLE_DEVICES"]
    with alone_in(out):
        unchanged(out, meta)                                                                 # the lease may come hours later
        todo = [n for n in names if not is_whole(s, out, n, meta)]
        print(f"part {part}: {len(names) - len(todo)} whole runs are kept, {len(todo)} to make", flush=True)
        for n in todo:
            d, start = out / n, start_state(out, n)
            if d.exists():                                                                   # set aside, never written over
                d.rename(next(p for k in range(1, 1000) if not (p := out / f"{n}.not_whole_{k}").exists()))
            if start and RUNS[n].case != "splash_4mm":
                try:
                    start = make_start(s, out, n, meta)
                except run.Refused as e:
                    start = print(f"{n}: {e}", flush=True)
                if start is None:
                    print(f"{n}: not run, there is no state to start from", flush=True)
                    continue
            run.run_leg(s, n, out / "program", path(out, n), d, card, start, s["cases"][n].get("save_every_s"))
    return 0


# ---- one figure (RULES.md)

def orders_of_the_tank():
    """The eight runs of tank_h40 with the locked scheme that differ only in their order in memory."""
    a, b = (json.loads((HERE.parent / f / "result.json").read_text())["runs"] for f in ("still_water", "option_switches"))
    rows = [a[n] for n in still_water.LOCKED] + [q for n, q in b.items() if n.startswith("still_with_corner_push_")]
    return {"worst_pressure_error_pct": [q["worst_pressure_error_pct"] for q in rows], "fastest_mm_s": [q["at_end_mm_s"] for q in rows]}


def badness(limit, v):
    """Larger is worse, in the unit of the figure."""
    (kind, w), = limit.items()
    return max(w[0] - v, v - w[1]) if kind == "range" else float(v != w) if kind == "equals" else float(v)


def one_pair(case, check, limit, a, b, tank):
    """Word and reason for a figure without (a) and with (b) the form."""
    if a is None or b is None:
        return "cannot be told", "no value"
    if run.inside(limit, b):
        return "ready", "" if run.inside(limit, a) else "meets the limit only with the form"
    listed = tank[check] if case == "tank_h40" and check in tank else None
    if listed and check == "fastest_mm_s":
        return ("ready", "no worse than eight orders in memory without the form") if b <= max(listed) else ("cannot be told", f"above the largest of eight orders in memory, {max(listed):.1f}; one run cannot show that the form does it")
    more, scatter = badness(limit, b) - badness(limit, a), max(listed) - min(listed) if listed else None
    if run.inside(limit, a):
        if scatter is not None and more <= scatter:
            return "cannot be told", f"misses the limit only with the form, but moved by no more than the order in memory does ({scatter:.2f})"
        return "not ready", "meets the limit without the form and misses it with it"
    if more <= 0:
        return "ready", "misses the limit as before, no worse"
    if scatter is None:
        return "cannot be told", "misses the limit as before and is worse; its scatter is not known"
    return ("ready", "misses the limit as before, worse by no more than the scatter") if more <= scatter else ("not ready", "a known miss gets worse beyond its scatter")


def several(limit, a, b):
    """The same for several orders in memory. A run that stopped has the value math.inf: it misses every check."""
    if None in a + b:
        return "cannot be told", "a run has no value"
    ok = lambda v: v != math.inf and run.inside(limit, v) is True
    bad = lambda v: math.inf if v == math.inf else badness(limit, v)
    missed_a, missed_b = sum(not ok(v) for v in a), sum(not ok(v) for v in b)
    if not missed_b:
        return "ready", f"{missed_a} of {len(a)} miss the limit without the form, none with it" if missed_a else ""
    apart = min(map(bad, b)) > max(map(bad, a))
    count = f"{missed_a} of {len(a)} miss the limit without the form, {missed_b} of {len(b)} with it"
    if apart or (not missed_a and 2 * missed_b > len(b)):
        return "not ready", count + (", and every run with it is worse than every one without" if apart else "")
    return ("ready", count + ": no worse than the scatter") if missed_a else ("cannot be told", count)


def rise(a, b):
    """Change of the mean torque in %, with its 95 % interval (Welch), and the word of RULES.md."""
    if any(v is None or not math.isfinite(v) for v in a + b):
        return {"word": "cannot be told", "why": "the torque has no interval: a run stopped or has no value"}
    ma, mb = statistics.fmean(a), statistics.fmean(b)
    va, vb = statistics.variance(a) / len(a), statistics.variance(b) / len(b)
    df = (va + vb) ** 2 / (va**2 / (len(a) - 1) + vb**2 / (len(b) - 1)) if va + vb > 0 else math.inf
    half = T95[max(1, min(10, math.floor(min(df, 10) + 1e-9)))] * math.sqrt(va + vb) if va + vb > 0 else 0.0
    low, pct, high = (100 * (mb - ma + x) / ma for x in (-half, 0.0, half))
    word, why = (("cannot be told", "a fall, against the desk study: the cause comes first") if high < 0 else ("ready", "no rise can be told") if low <= 0 else
                 ("ready", f"a rise that the missing moment of the locked form can explain (up to {RISE_PCT} %)") if low <= RISE_PCT else ("cannot be told", f"a rise larger than the missing moment explains ({RISE_PCT} %): the cause comes first"))
    return {"word": word, "why": why, "without_nm": a, "with_nm": b, "change_pct": pct, "low_pct": low, "high_pct": high, "spread_without_pct": 100 * statistics.stdev(a) / ma, "spread_with_pct": 100 * statistics.stdev(b) / mb}


def stops(case, a, b):
    """Word when a run of a pair was stopped by the program; None if both went to the end."""
    if a["status"] == b["status"] == "done":
        return None
    if a["status"] == "done":
        return "not ready", f"the program stops only the run with the form: {b['why']}"
    if b["status"] == "done":
        return None
    if case not in FILMS:
        return "cannot be told", f"the program stops both runs: {b['why']}"
    for what, k in (("the first oil comes off", "first_off_s"), ("the run stops", "at_s")):
        if a[k] is not None and b[k] is not None and b[k] < a[k] / ALIKE:
            return "not ready", f"{what} at {b[k]:.3f} s with the form, at {a[k]:.3f} s without"
    if a["reason"] == b["reason"] and None not in (a["first_off_s"], b["first_off_s"], a["at_s"], b["at_s"]):
        return NO_ANSWER, f"stops without the form at {a['at_s']:.3f} s and with it at {b['at_s']:.3f} s, after oil came off at {a['first_off_s']:.3f} and {b['first_off_s']:.3f} s: no pass, and nothing against the form"
    return "cannot be told", "both runs stop, for different reasons or without oil seen off before"


# ---- judging

ORDER = ["not ready", "cannot be told", NO_ANSWER, "ready"]


def read(s, out, name, meta):
    """A run with its figures. What the judge cannot read is marked, so that the run is made again."""
    q, d = look(s, out, name, meta), out / name
    leg = q.pop("leg", None)
    q["values"] = {}
    if leg is None:
        return q
    try:
        with contextlib.redirect_stderr(None):
            values = run.figures(s, name, d, leg)
        strange = [k for k in s["cases"][name]["checks"] if isinstance(values.get(k), float) and not math.isfinite(values[k])]
        if strange:
            raise ValueError(f"not a number: {', '.join(strange)}")
    except UNREADABLE as e:
        if not of_the_run(e, d):
            raise
        why = f"the judge cannot read it: {type(e).__name__} {e}"
        (d / "unreadable.txt").write_text(why + "\n")
        return {"status": "broken", "why": why, "values": {}}
    return {**q, "values": values, "case_in_the_record": leg["record"]["case"], "peak_memory_mib": leg["speed"]["peak_memory_mib"]}


def only_the_form_differs(rows, names):
    """Why the records of a case differ in more than the form; None if they do not."""
    side = {on: [rows[n]["case_in_the_record"] for n in names if RUNS[n].form == on and "case_in_the_record" in rows[n]] for on in (False, True)}
    for v in side.values():
        if any(c != v[0] for c in v):
            return "the records of one side differ in their options"
    if not all(side.values()):
        return None
    a, b = side[False][0], side[True][0]
    differ = {k for k in {*a["wcsph"], *b["wcsph"]} if a["wcsph"].get(k, MISSING) != b["wcsph"].get(k, MISSING)}
    around = [k for k in {*a, *b} - {"wcsph"} if a.get(k, MISSING) != b.get(k, MISSING)]
    return None if differ == {*FORM} and not around else f"the records with and without the form differ in {', '.join(sorted(differ | {*around}))}"


def judge_case(s, case, rows, tank):
    names = [n for n, r in RUNS.items() if r.case == case]
    out = {"case": case, "runs": names, "checks": {}}
    if lost := [f"{n}: {rows[n]['status']}: {rows[n]['why']}" for n in names if rows[n]["status"] not in ("done", "stopped")]:
        return {**out, "word": None, "why": lost}
    if why := only_the_form_differs(rows, names):
        return {**out, "word": None, "why": [why]}
    a, b = ([rows[n] for n in names if RUNS[n].form == on] for on in (False, True))
    if case not in DRAWN and (stopped := stops(case, a[0], b[0])):
        return {**out, "word": stopped[0], "why": [stopped[1]]}
    value = lambda q, k: math.inf if q["status"] == "stopped" else q["values"].get(k)
    for check, c in s["cases"][names[0]]["checks"].items():
        va, vb = ([value(q, check) for q in side] for side in (a, b))
        if case in DRAWN:
            word, why = several(c["limit"], va, vb)
        elif va[0] == math.inf:                                                              # stopped only without the form
            word, why = ("ready", "goes to the end only with the form") if vb[0] is not None and run.inside(c["limit"], vb[0]) else ("cannot be told", "misses the limit; there is no value without the form to compare with")
        else:
            word, why = one_pair(case, check, c["limit"], va[0], vb[0], tank)
        out["checks"][check] = {"limit": c["limit"], "unit": c["unit"], "without": va, "with": vb, "word": word, "why": why}
    if case == "splash_4mm":
        out["torque_change"] = rise(*([value(q, "torque_nm") for q in side] for side in (a, b)))
    said = [*out["checks"].items(), *([("torque, with over without", out["torque_change"])] if case == "splash_4mm" else [])]
    out["word"] = min((q["word"] for _, q in said), key=ORDER.index)
    return {**out, "why": [f"{k}: {q['why']}" for k, q in said if q["word"] == out["word"] and q["why"]]}


def ring_of_the_first_check(meta):
    """couette_050 with the form, from the first check: both limits. And its pair of splashes, for the report only."""
    first = pathlib.Path(meta["first_check"]["folder"])
    out, pair = {"case": "couette_050", "runs": [str(first / "couette_050")], "checks": {}}, None
    try:
        changed = [f for f, h in meta["first_check"]["sha256"].items() if run.sha256(first / f) != h]
        if changed:
            return {**out, "word": None, "why": [f"changed since prepare: {', '.join(changed)}"]}, None
        was, s = json.loads((first / "run.json").read_text()), check_central.load(first)
        if was["revision"] != meta["revision"] or was["program_sha256"] != meta["sha256"]["program"]:
            return {**out, "word": None, "why": ["the first check was made by another program"]}, None
        q = check_central.read(s, first, "couette_050", was)
        if all((first / n / "watch").is_dir() for n in FIRST_PAIR.values()):                 # else reading them would write there
            pair = [(check_central.read(s, first, n, was)["checks"].get("torque_nm") or {}).get("value") for n in FIRST_PAIR.values()]
    except UNREADABLE as e:
        return {**out, "word": None, "why": [f"the first check cannot be read: {type(e).__name__} {e}"]}, None
    if not q["counts"] or any(c["value"] is None for c in q["checks"].values()):
        return {**out, "word": None, "why": [f"{q['status']}: {q['why']}"]}, pair
    for k, c in q["checks"].items():
        ok = run.inside(c["limit"], c["value"])
        out["checks"][k] = {"limit": c["limit"], "unit": c["unit"], "without": [], "with": [c["value"]], "word": "ready" if ok else "not ready", "why": "" if ok else "misses the limit with the form"}
    word = min((c["word"] for c in out["checks"].values()), key=ORDER.index)
    return {**out, "word": word, "why": [f"{k}: {c['why']}" for k, c in out["checks"].items() if c["why"]]}, pair


def answer(cases):
    """The word for all by RULES.md; None while a run is missing or broken."""
    named = lambda word: [f"{q['case']}: {w}" for q in cases if q["word"] == word for w in q["why"] or [""]]
    for word in (None, "not ready", "cannot be told"):
        if any(q["word"] == word for q in cases):
            return {"word": word, "why": named(word), "without_an_answer": [q["case"] for q in cases if q["word"] == NO_ANSWER]}
    return {"word": "ready", "why": [], "without_an_answer": [q["case"] for q in cases if q["word"] == NO_ANSWER]}


def pictures(s, out, rows):
    """2D slices of the oil at the end, of one run on each side. Ring and tank keep no places of the oil."""
    made = {}
    for n, r in RUNS.items():
        if r.seed > 1 or rows[n]["status"] not in ("done", "stopped") or (r.case == "rest_edges_4mm" and r.seed):
            continue
        d = out / n
        with contextlib.suppress(*UNREADABLE):
            if r.case in FILMS and not (d / "watch").exists():
                judges.film_pictures(d / "record.json", d / "watch")
        made[n] = run.slices(d)
    return {n: p for n, p in made.items() if p}


def show(v):
    return "-" if v is None else "stopped" if v == math.inf else run.show(v)


def table(meta, cases, a, pair, slices):
    head = f"**Word by RULES.md: {a['word']}" + (" for the scheme**" if a["word"] == "ready" else "**") if a["word"] else "**No word:** a run is missing, crashed or cannot be read. Go on with --go-on"
    text = [f"# The rest of the small set with the central viscosity form\n\n{run.NOTE}. Program `{meta['revision']}`. No time is judged.\n\n{head}" + "".join(f"\n- {w}" for w in a["why"])
            + (f"\n- Without an answer, because they stop with and without the form: {', '.join(a['without_an_answer'])}" if a["without_an_answer"] else "") + "\n",
            run.table(["case", "word", "why"], [[f"`{q['case']}`", q["word"] or "**no word**", "; ".join(q["why"]) or "-"] for q in cases], 3)]
    rows = [[f"`{q['case']}`" if k == 0 else "", check, f"{run.limit_text(c['limit'])} {c['unit'] if c['unit'] != '' else ''}".strip(), ", ".join(map(show, c["without"])) or "not run here", ", ".join(map(show, c["with"])), c["word"]]
            for q in cases for k, (check, c) in enumerate(q["checks"].items())]
    text.append(run.table(["case", "figure", "limit", "without the form", "with it", "word"], rows, 3))
    change = next((q["torque_change"] for q in cases if "torque_change" in q), None)
    if change and "change_pct" in change:
        text.append(f"**Torque of `splash_4mm`, six orders in memory each:** {change['change_pct']:+.1f} % with the form, 95 % interval {change['low_pct']:+.1f} to {change['high_pct']:+.1f} %: {change['why']}. "
                    f"Scatter of one run: {change['spread_without_pct']:.1f} % without, {change['spread_with_pct']:.1f} % with it. The reference is our own run, not an experiment.\n")
    if pair and None not in pair:
        text.append(f"The pair of the first check, not counted: {pair[0]} and {pair[1]} N m, {100 * (pair[1] / pair[0] - 1):+.1f} %.\n")
    if slices:
        text.append("Slices: " + ", ".join(f"`{n}`: {p}" for n, p in slices.items()) + "\n")
    return "\n".join(text)


def plain(v):
    """JSON has no infinity."""
    return {k: plain(x) for k, x in v.items()} if isinstance(v, dict) else [plain(x) for x in v] if isinstance(v, (list, tuple)) else "stopped" if v == math.inf else v


def judge(out):
    meta = opened(out)
    with alone_in(out):
        unchanged(out, meta)
        s, tank = load(out), orders_of_the_tank()
        rows = {n: read(s, out, n, meta) for n in RUNS}
        ring, pair = ring_of_the_first_check(meta)
        cases = [ring, *(judge_case(s, c, rows, tank) for c in CASES)]
        a = answer(cases)
        slices = pictures(s, out, rows)
        keep = {n: {k: v for k, v in q.items() if k != "case_in_the_record"} | {"sha256": {p.name: run.sha256(p) for p in (out / n / "record.json", out / n / "run.log") if p.is_file()}} for n, q in rows.items()}
        text = table(meta, cases, a, pair, slices)
        result = json.dumps(plain({"note": run.NOTE, **meta, "answer": a, "cases": cases, "first_pair_torque_nm": pair, "scatter_of_the_tank": tank, "runs": keep, "slices": slices}), indent=1, allow_nan=False)
        for name, body in (("table.md", text), ("result.json", result)):
            (out / (name + ".new")).write_text(body + "\n")
        for name in ("table.md", "result.json"):
            (out / (name + ".new")).rename(out / name)
    print(text)
    return WORDS[a["word"]] if a["word"] else NO_WORD


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    for mode, more in (("prepare", ("first", "out")), ("left", ("out", "part")), ("runs", ("out", "part")), ("judge", ("out",)), ("lease", ("part",))):
        q = sub.add_parser(mode)
        for m in more:
            q.add_argument(m, **({"type": int, "choices": [*ESTIMATE]} if m == "part" else {"type": pathlib.Path}))
        if mode in ("prepare", "runs"):
            q.add_argument("--dry-run", action="store_true")
    o = ap.parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))                                  # so that a run ends with this script
    try:
        if o.mode == "lease":
            print(*lease(o.part))
            return 0
        out = o.out.absolute()
        if o.mode == "left":
            print("\n".join(left(out, o.part)))
            return 0
        return prepare(o.first.absolute(), out, o.dry_run) if o.mode == "prepare" else runs(out, o.part, o.dry_run) if o.mode == "runs" else judge(out)
    except run.Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return e.code
    except Exception:                                                                        # Python would end with 1
        traceback.print_exc()
        return FAILED


if __name__ == "__main__":
    sys.exit(main())
