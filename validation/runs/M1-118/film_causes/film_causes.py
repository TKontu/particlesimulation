#!/usr/bin/env python3
"""Do combined options, the spacing or the growth of small waves make the thin film come off (M1-118, step 4)? LLM-built (R26/A71), not expert-reviewed.

  film_causes.py prepare PROGRAM OUT [--dry-run]   no card: write the case files to OUT and let the program read each of them
  film_causes.py left OUT                          the runs that are still to be made, one per line
  film_causes.py runs OUT [--dry-run]              in a gq lease on GPU 2 or 4: those runs, one after the other; whole runs are kept
  film_causes.py judge OUT                         no card: the answers by RULES.md; OUT/result.json and OUT/table.md
  film_causes.py limit                             seconds after which the whole series is ended: the time limits of all runs and some room
queue_film_causes.sh calls them in turn. PROGRAM: the release program of series 2 with the run.json of that series beside it.

No time is judged, so the runs may share their card. They pass or fail no case of the small set.

Exit: 0 at least one part names a cause; 1 none can be told; 2 wrong call or OUT exists; 4 wrong program or case; 7 no lease, wrong card, or OUT is in use."""
import argparse, copy, fcntl, itertools, json, math, os, pathlib, shutil, signal, sys, tempfile

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "option_switches"))
import option_switches as series2                                                            # how a run is started, kept, set aside and read
from option_switches import FIVE, MORE, need, run, still_water
import film_theory

LETTERS = dict(zip("CSRDI", FIVE))                                                           # corner push, shift at walls, density reset, density diffusion, inward damping
INWARD = "I"
SETS = ["".join(c) for n in range(6) for c in itertools.combinations(LETTERS, n)]            # "" is the locked scheme; smaller sets first
FLOWS = (0.80, 0.79, 0.81)                                                                   # the three starts
TIMES_S = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6)
OFF_M, LAYERS, END_S = 0.012, 10, 1.25                                                       # thrown off: the same distance at every spacing, that of film_thin
TIME_LIMIT_S = {"thin": 300, "roll_2mm": 900, "roll_1mm": 3600, "grow": 2400, "fine": 10800}
# film_roll at 0.5 mm, known before the rules: film_cases_first_run, record.json b78f339f7054. It counts oil as thrown off from 1.5 mm on; free fall from
# rest takes FALL_S longer to 12 mm, and the run gets that time as a benefit.
FALL_S = math.sqrt(2 * OFF_M / film_theory.G) - math.sqrt(2 * 0.0015 / film_theory.G)
KNOWN_HALF_MM = {"status": "done", "thrown_off": 12647, "first_thrown_off_s": 0.4304 + FALL_S, "share": 0.240}
SHARE_AFTER_S, BEFORE_BREAK_S, RATE, HOLE = 0.3, 0.1, (0.5, 2.0), 1 / 3                      # RULES.md
WAVES = np.arange(34, 101)                                                                   # waves per turn: 15 to 5 mm long on the wall


def start(flow):
    return f"{round(100 * flow):03d}"


def thin(s, flow):
    return f"thin_{s or 'none'}_{start(flow)}"


# Run: (kind, options that are switched, (start, end of the run or None for the whole)). A kind has one time limit. Of the runs "fine" at most two are made.
RUNS = {**{thin(s, f): ("thin", s, (f, None)) for f in FLOWS for s in SETS},
        **{f"thin_suction_{start(f)}": ("thin", "suction", (f, None)) for f in FLOWS},
        **{f"roll_{mm}mm_{start(f)}": (f"roll_{mm}mm", "", (f, None)) for mm in (2, 1) for f in FLOWS},
        **{f"grow_{start(f)}_{round(1000 * t)}ms": ("grow", "", (f, t)) for f in FLOWS for t in TIMES_S},
        **{f"fine_{s}": ("fine", s, (0.80, None)) for s in SETS if len(s) > 1}}
PLANNED = [n for n, r in RUNS.items() if r[0] != "fine"]
series2.RUNS, series2.TIME_LIMIT_S = RUNS, TIME_LIMIT_S                                      # its functions look a run up here


def switches(s):
    return MORE["negative wall pressure"] if s == "suction" else {k: v for letter in s for k, v in FIVE[LETTERS[letter]].items()}


def step_s(c):
    """The time step the program takes for the whole run: a whole number of steps, none longer than the sound allows."""
    longest = c["wcsph"].get("cfl", 0.25) * c["wcsph"].get("h_ratio", 1.5) * c["spacing_m"] / (c["sound_speed_m_s"] + c["omega_rad_s"] * c["r_inner_m"])
    return END_S / math.ceil(END_S / longest)


def cases():
    with tempfile.TemporaryDirectory() as t:
        base = {n: json.loads(p.read_text()) for n, p in run.write_cases(run.load_set(), ["film_thin", "film_roll"], pathlib.Path(t) / "cases").items()}
    out = {}
    for name, (kind, s, (flow, end)) in RUNS.items():
        case = copy.deepcopy(base["film_thin" if kind == "thin" else "film_roll"])
        c = case["couette"]
        need(c["wcsph"]["end_time_s"] == END_S, 4, f"the film cases no longer end at {END_S} s")
        need(all(c["wcsph"].get(k, False) != v for k, v in switches(s).items()), 4, f"the locked scheme already has one of {switches(s)}")
        c["wcsph"].update(switches(s))
        c["film"]["flow_over_largest"] = flow
        if kind not in ("thin", "fine"):
            mm = 2 if kind == "roll_2mm" else 1
            c.update(spacing_m=mm / 1000, length_z_m=LAYERS * mm / 1000, sample_every_steps=round(25 / mm))
            c["film"]["off_film_spacings"] = 1000 * OFF_M / mm
        if end:                                                                              # a whole number of steps of the whole run, so that it is the same run, only shorter
            c["wcsph"]["end_time_s"] = round(end / step_s(c)) * step_s(c)
            c["average_from_s"] = 0.9 * c["wcsph"]["end_time_s"]
        out[name] = case
    return out


def digests(out):
    return {n: run.sha256(out / n) for n in ("program", *(f"cases/{r}.json" for r in RUNS))}


def prepare(program, out, dry):
    made = cases()
    if dry:
        print("cp", program, out / "program")
        for name in made:
            print("CUDA_VISIBLE_DEVICES=", *series2.command(out, name)[:3])
        return 0
    need(not os.path.lexists(out), 2, f"{out} exists; nothing is written over")
    need(run.ROOT not in out.resolve().parents, 2, f"{out} lies in the repository; raw output stays outside git")
    need(program.is_file() and program.with_name("run.json").is_file(), 4, f"{program} is no program with a run.json beside it")
    meta = json.loads(program.with_name("run.json").read_text())
    need(meta["sha256"]["program"] == run.sha256(program), 4, f"{program} is not the program its run.json names")
    (out / "cases").mkdir(parents=True)
    shutil.copy(program, out / "program")
    for name, case in made.items():
        p = out / f"cases/{name}.json"
        p.write_text(json.dumps(case, indent=1) + "\n")
        series2.accepted(out / "program", None, name, p)
    (out / "run.json").write_text(json.dumps({"mode": "film causes", "revision": meta["revision"], "sha256": digests(out)}, indent=1) + "\n")
    print(f"{len(made)} cases read by the program of {meta['revision']}")
    return 0


# ---- the runs

def opened(out):
    need((out / "run.json").is_file(), 2, f"{out} holds no case files: call prepare first")
    meta = json.loads((out / "run.json").read_text())
    need(meta.get("mode") == "film causes", 2, f"{out} holds another series")
    return meta


def left(out):
    """Planned runs that are not whole, and the runs at 0.5 mm that the rule chooses, once every run it reads is whole."""
    meta = opened(out)
    todo, read_by_the_rule = [n for n in PLANNED if not series2.whole(out, n)], [n for n in PLANNED if RUNS[n][0] == "thin"]
    if {*todo}.isdisjoint(read_by_the_rule):
        todo += [n for n in chosen({n: read(out, n, meta["revision"]) for n in read_by_the_rule}) if not series2.whole(out, n)]
    return todo


def runs(out, dry):
    if dry:
        for name in PLANNED:
            print(*series2.command(out, name), ">", out / name / "run.log", "2>&1")
        print("# then at most two of the runs fine_*, chosen by RULES.md")
        return 0
    meta = opened(out)
    still_water.check_card()
    with open(out / "in_use", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise run.Refused(7, f"another launcher works in {out}") from None
        need(meta["sha256"] == digests(out), 4, "program or case changed since prepare")      # the lease may come hours later
        done = set()
        while todo := [n for n in left(out) if n not in done]:                                # second pass: the runs at 0.5 mm; a run over its time limit is not repeated here
            print(f"{len(todo)} runs to make", flush=True)
            for name in todo:
                series2.one_run(out, name)
                done.add(name)
    return 0


# ---- reading one run

def unevenness(layer, flow):
    """How uneven the film under the cylinder is: root mean square of the part of its thickness, over the steady film, that lies in waves of 5 to 15 mm."""
    a = np.array([math.atan2(y, x) % film_theory.TURN for x, y, _ in layer])
    a = a[a > math.pi]
    w = np.sin(a)**2 / film_theory.film(a, film_theory.Q * flow / 0.8)                        # a smooth window, so that the two sides make no waves of their own
    s = np.exp(-1j * np.outer(WAVES, a)) @ w / w.sum()
    return math.sqrt(2 / 3 * (np.abs(s)**2).sum())                                            # 2/3: what the window takes from a wave that fills the underside


def growth_in_theory(flow, times, dt=0.005):
    """The same figure for small waves of every length and place that start equal, each carried with the mean speed of the film and growing as in
    film_theory.hanging_film (slow flow, flat wall, no surface tension). In units of its start."""
    q = film_theory.Q * flow / 0.8
    grid = film_theory.angles(720)
    h0, a, total, out = film_theory.film(grid, q), grid.copy(), np.zeros((WAVES.size, 720)), {}
    for k in range(round(max(times) / dt) + 1):
        for t in times:
            if round(t / dt) == k:
                weight = np.where(a % film_theory.TURN > math.pi, np.sin(a)**4, 0)
                out[t] = math.sqrt((np.exp(2 * total) * weight).mean(0).sum() / weight.sum())
        h = np.interp(a % film_theory.TURN, grid, h0, period=film_theory.TURN)
        x = np.outer(WAVES, h) / film_theory.R
        f = (np.sinh(2 * x) - 2 * x) / (x * (np.cosh(2 * x) + 1 + 2 * x * x))
        total += dt * film_theory.G * np.maximum(-np.sin(a), 0) * h / (2 * film_theory.NU) * f
        a = a + dt * q / h / film_theory.R
    return [out[t] for t in times]


def read(out, name, revision):
    kind, _, (flow, _) = RUNS[name]
    q = series2.read_film(out, name, revision)
    if q["status"] == "done":
        c = json.loads((out / name / "record.json").read_text())["couette"]
        until = (q["first_thrown_off_s"] or math.inf) + SHARE_AFTER_S
        q |= {"dt_s": c["derived"]["dt_s"], "share": max([r[4] for r in c["history"] if r[0] <= until + 1e-9], default=0) / q["particles"]}
        if kind == "grow":
            q["unevenness"] = unevenness(c["film"]["last_layer"], flow)
    q["sha256"] = {p.name: run.sha256(p) for p in sorted((out / name).glob("*")) if p.is_file()}
    return q


# ---- the answers (RULES.md)

def cannot(*why, **more):
    return {"word": "cannot be told", "why": list(why), **more}


def state(rows, s):
    """One counted run that threw oil off is enough for "comes off"; "holds" needs all three starts."""
    q = [rows[thin(s, f)] for f in FLOWS]
    counted = [r for r in q if r["status"] == "done"]
    return "comes off" if any(r["thrown_off"] for r in counted) else "holds" if len(counted) == len(q) else "open"


def named(s):
    return " + ".join(LETTERS[letter] for letter in s)


def answer_combination(rows):
    states = {s: state(rows, s) for s in SETS}
    hold, unsure = [s for s in SETS if states[s] == "holds"], [s for s in SETS if states[s] == "open"]
    others = [rows[thin(s, f)] for s in SETS if s not in hold for f in FLOWS if rows[thin(s, f)]["status"] == "done"]
    share = sum(not r["thrown_off"] for r in others) / len(others) if others else None
    more = {"states": states, "holding": hold, "share_of_other_runs_that_held": share, "sets_expected_by_chance": None if share is None else sum(len(s) > 1 for s in SETS) * share**3}
    missing = [f"{n}: {q['status']}: {q['why']}" for n, q in rows.items() if n in {thin(s, f) for s in unsure for f in FLOWS} and q["status"] != "done"]
    if states[""] != "comes off":
        return cannot("the locked scheme itself throws nothing off here, or its runs are missing", *missing, **more)
    if not hold:
        return cannot("no set of the five options holds the film in all three starts", *missing, **more)
    if len(hold[0]) < 2:
        return cannot(f"{named(hold[0])} alone holds the film, against series 2", *missing, **more)
    if any(len(s) <= len(hold[0]) for s in unsure):
        return cannot(f"{named(hold[0])} holds it, but a set of the same size or a smaller one has no answer", *missing, **more)
    return {"word": "a combination", "smallest": [s for s in hold if len(s) == len(hold[0])], "why": missing, **more}


def chosen(rows):
    """The runs at 0.5 mm: the smallest set that holds, without inward damping if there is a choice. If it needs inward damping, also the smallest one that does not."""
    a = answer_combination(rows)
    if a["word"] != "a combination":
        return []
    rank = sorted(a["holding"], key=lambda s: (len(s), INWARD in s, SETS.index(s)))
    return [f"fine_{s}" for s in (rank[:1] + [s for s in rank if INWARD not in s][:1] if INWARD in rank[0] else rank[:1])]


def nearer(coarse, fine):
    """Whether the finer run is nearer to a film that holds: nothing thrown off, or later and less."""
    return not fine["thrown_off"] or bool(coarse["thrown_off"]) and fine["first_thrown_off_s"] > coarse["first_thrown_off_s"] and fine["share"] < coarse["share"]


def spacings(rows, flow):
    return {4: rows[thin("", flow)], 2: rows[f"roll_2mm_{start(flow)}"], 1: rows[f"roll_1mm_{start(flow)}"], **({0.5: KNOWN_HALF_MM} if flow == 0.80 else {})}


def answer_spacing(rows):
    series = {f: spacings(rows, f) for f in FLOWS}
    if lost := [f"{mm} mm, start {f}: {q['status']}: {q['why']}" for f, s in series.items() for mm, q in s.items() if q["status"] != "done"]:
        return cannot(*lost)
    if not all(s[4]["thrown_off"] for s in series.values()):
        return cannot("at 4 mm nothing is thrown off in one of the starts")
    against = [f"start {f}: {b} mm is not nearer to a film that holds than {a} mm" for f, s in series.items() for a, b in itertools.pairwise(s) if not nearer(s[a], s[b])]
    return cannot(*against) if against else {"word": "the spacing", "why": []}


def answer_growth(rows):
    figures, why = {}, []
    for f in FLOWS:
        whole = rows[f"roll_1mm_{start(f)}"]
        if whole["status"] != "done" or not whole["thrown_off"]:
            why.append(f"start {f}: " + (f"the whole run: {whole['status']}: {whole['why']}" if whole["status"] != "done" else "nothing is thrown off at 1 mm"))
            continue
        times = [t for t in TIMES_S if t <= whole["first_thrown_off_s"] - BEFORE_BREAK_S]
        short = [rows[f"grow_{start(f)}_{round(1000 * t)}ms"] for t in times]
        if lost := [f"start {f}, {t} s: " + (f"{q['status']}: {q['why']}" if q["status"] != "done" else "another time step than the whole run, or oil already thrown off") for t, q in zip(times, short)
                    if q["status"] != "done" or q["thrown_off"] or abs(q["dt_s"] / whole["dt_s"] - 1) > 1e-9]:
            why += lost
            continue
        if len(times) < 3:
            why.append(f"start {f}: only {len(times)} states before the break")
            continue
        seen = [q["unevenness"] for q in short]
        *theory, at_break = growth_in_theory(f, [*times, round(whole["first_thrown_off_s"] / 0.005) * 0.005])
        rate, expected = (float(np.polyfit(times, np.log(v), 1)[0]) for v in (seen, theory))
        g = figures[start(f)] = {"times_s": times, "unevenness": seen, "rate_per_s": rate, "rate_in_theory_per_s": expected, "rate_over_theory": rate / expected, "at_the_break_in_theory": seen[-1] * at_break / theory[-1]}
        if not RATE[0] <= g["rate_over_theory"] <= RATE[1]:
            why.append(f"start {f}: the unevenness grows at {g['rate_over_theory']:.2f} times the rate of the theory, outside {RATE[0]} to {RATE[1]}")
        if g["at_the_break_in_theory"] < HOLE:
            why.append(f"start {f}: growing on as in theory it would be {g['at_the_break_in_theory']:.2f} of the thickness at the break, below {HOLE:.2f}: too little for holes")
    return cannot(*why, figures=figures) if why else {"word": "growth as in theory", "why": [], "figures": figures}


ANSWERS = {"combination": answer_combination, "spacing": answer_spacing, "growth": answer_growth}


def judge(out):
    meta = opened(out)
    rows = {n: read(out, n, meta["revision"]) for n in RUNS if RUNS[n][0] != "fine"}
    answers = {p: say(rows) for p, say in ANSWERS.items()}
    fine = {n: read(out, n, meta["revision"]) for n in chosen(rows)}
    (out / "result.json").write_text(json.dumps({"note": run.NOTE, **meta, "answers": answers, "chosen_at_half_mm": list(fine), "runs": rows | fine}, indent=1) + "\n")
    a, s, g = answers.values()
    said = lambda a: f"**Answer by RULES.md: {a['word']}**" + (": " + "; or ".join(named(c) for c in a["smallest"]) if "smallest" in a else "") + "".join(f"\n- {w}" for w in a["why"]) + "\n"
    short = lambda q: f"**{q['status']}**: {q['why']}" if q["status"] != "done" else f"{q['thrown_off']} of {q['particles']}, {q['first_thrown_off_s']:.3f} s" if q["thrown_off"] else "none"
    chance = "" if a["share_of_other_runs_that_held"] is None else (f"Of the runs of all sets that do not hold, {100 * a['share_of_other_runs_that_held']:.0f} % threw nothing off. If that were chance, "
                                                                   f"{a['sets_expected_by_chance']:.2g} of the 26 sets of two or more would hold three times by chance.\n")
    clue = "**Every smallest set needs inward damping. That is a clue and no cure** (RULES.md).\n" if a.get("smallest") and all(INWARD in c for c in a["smallest"]) else ""
    text = [f"# Combined options, the spacing, or growth: why the thin film comes off\n\n{run.NOTE}. Program of `{meta['revision']}`. No time is judged.\n",
            f"## Combinations, `film_thin`\n\n{said(a)}\n{clue}{chance}\nOil thrown off and when it was first seen, for three starts (flow over the largest flow).\n",
            run.table(["switched", *map(str, FLOWS), "film"], [[named(c) or "none (locked)", *(short(rows[thin(c, f)]) for f in FLOWS), a["states"][c]] for c in SETS]
                      + [["control: wall suction off", *(short(rows[f"thin_suction_{start(f)}"]) for f in FLOWS), "-"]]),
            "## The chosen sets on `film_roll` at 0.5 mm\n",
            run.table(["run", "switched", "thrown off"], [[f"`{n}`", named(RUNS[n][1]), short(q)] for n, q in fine.items()]) if fine else "None chosen: no set holds `film_thin`.\n",
            f"## Spacing, locked scheme\n\n{said(s)}\nFirst seen 12 mm off the film; share {SHARE_AFTER_S} s later. The time at 0.5 mm was seen at 1.5 mm and is corrected.\n",
            run.table(["start", "4 mm", "2 mm", "1 mm", "0.5 mm (known)"], [[f, *([("none" if not q["thrown_off"] else f"{q['first_thrown_off_s']:.3f} s, {100 * q['share']:.0f} %") if q["status"] == "done" else short(q)
                                                                                    for q in spacings(rows, f).values()] + ["-"])[:4]] for f in FLOWS]),
            f"## Growth of small waves under the cylinder, 1 mm\n\n{said(g)}",
            run.table(["start", "times [s]", "unevenness", "rate [1/s]", "in theory [1/s]", "ratio", "at the break, in theory"],
                      [[f, ", ".join(map(str, q["times_s"])), ", ".join(f"{v:.3f}" for v in q["unevenness"]), f"{q['rate_per_s']:.2f}", f"{q['rate_in_theory_per_s']:.2f}", f"{q['rate_over_theory']:.2f}", f"{q['at_the_break_in_theory']:.2f}"]
                       for f, q in g.get("figures", {}).items()])]
    (out / "table.md").write_text("\n".join(text))
    print("\n".join(text))
    return 1 if all(v["word"] == "cannot be told" for v in answers.values()) else 0


def limit():
    """The whole series is ended only when every planned run and two at 0.5 mm have had their own time limit, plus 10 s each to end it and 10 minutes."""
    return sum(TIME_LIMIT_S[RUNS[n][0]] + 10 for n in PLANNED) + 2 * (TIME_LIMIT_S["fine"] + 10) + 600


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=("prepare", "left", "runs", "judge", "limit"))
    ap.add_argument("paths", nargs="*", type=pathlib.Path, metavar="PROGRAM OUT | OUT")
    ap.add_argument("--dry-run", action="store_true")
    o = ap.parse_args(argv)
    if len(o.paths) != {"prepare": 2, "limit": 0}.get(o.mode, 1) or o.dry_run and o.mode not in ("prepare", "runs"):
        ap.error("wrong paths or option for this mode")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))                                  # so that a run ends with this script
    paths = [p.absolute() for p in o.paths]
    try:
        if o.mode == "limit":
            print(limit())
        elif o.mode == "left":
            print("\n".join(left(*paths)))
        else:
            return prepare(*paths, o.dry_run) if o.mode == "prepare" else runs(*paths, o.dry_run) if o.mode == "runs" else judge(*paths)
        return 0
    except run.Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main())
