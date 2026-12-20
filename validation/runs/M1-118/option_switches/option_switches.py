#!/usr/bin/env python3
"""Which single option of the locked scheme moves still water, drops the thin film and raises the pressure at the plate (M1-118, steps 3 and 4).
LLM-built (R26/A69), not expert-reviewed.

  option_switches.py prepare PROGRAM TOOL OUT [--dry-run]   no card: write the 25 case files to OUT and let the programs read each of them
  option_switches.py left OUT                               the runs that are still to be made, one per line
  option_switches.py runs OUT [--dry-run]                   in a gq lease on GPU 2 or 4: those runs, one after the other; whole runs are kept
  option_switches.py judge OUT                              no card: the answers by RULES.md; OUT/result.json and OUT/table.md
  option_switches.py limit                                  seconds after which the whole series is ended: the time limits of all runs and some room
queue_option_switches.sh calls them in turn. PROGRAM: the release program. TOOL: the program of still_water/watch. Both from one revision.

No time is judged, so the runs may share their card. They pass or fail no case of the small set.

Exit: 0 every part has an answer; 1 a part cannot be told; 2 wrong call or OUT exists; 4 wrong program or case; 7 no lease, wrong card, or OUT is in use."""
import argparse, copy, fcntl, hashlib, json, math, os, pathlib, re, shutil, signal, subprocess, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "still_water"), str(HERE.parent / "jet_fall_cases_first_run")]
import plate_force, still_water
from still_water import run
from run import need

FILM, JET, STILL = "film_thin", "jet_032", "tank_h40"
# What each switch sets. The first five are those of the first series (still_water.py); the last three are the differences to the jet of M1-106 that
# jet_fall_cases_first_run/NOTES.md names and the five do not cover.
FIVE = {o: new for o, (_, new) in still_water.OPTIONS.items()}
MORE = {"dissipation along the normal": {"wall_dissipation_normal_only": False}, "negative wall pressure": {"wall_pressure_non_negative": True}, "tension floor": {"tensile_pressure_floor_pa": 0.0}}
ORDERS = (3, 4, 5, 6, 7)                                                                     # 0, 1 and 2 were used in the first series
STILL_OPTION = "corner push"
LIMIT_MM_S = 1000 * still_water.LIMIT_M_S
BAND, WINDOW_S = (0.95, 1.05), [0.15, 0.30]                                                  # RULES.md
TIME_LIMIT_S = {FILM: 300, JET: 1800, STILL: 1800}                                           # seen: 4 s alone, 3.6 min alone, 8 to 14 min on the shared card


def short(option):
    return option.replace(" ", "_")


# Run: (case, option that is switched, order of the particles in memory). Film first, then jet, then still water in pairs, so that a stop loses least.
RUNS = {**{f"film_{short(o) if o else 'locked'}": (FILM, o, 0) for o in (None, *FIVE)},
        **{f"jet_{short(o) if o else 'locked'}": (JET, o, 0) for o in (None, *FIVE, *MORE)},
        **{f"still_{'without' if o else 'with'}_corner_push_{k}": (STILL, o, k) for k in ORDERS for o in (None, STILL_OPTION)}}


def block(case):
    """The part of a case file that the record repeats."""
    return case.get("couette") or case.get("dam_break") or case


def cases():
    """The case file of each run: the case of the small set with every option of the locked scheme, and the one switch."""
    s, switches = run.load_set(), {**FIVE, **MORE}
    with tempfile.TemporaryDirectory() as t:
        base = {n: json.loads(p.read_text()) for n, p in run.write_cases(s, [FILM, JET, STILL], pathlib.Path(t) / "cases").items()}
    out = {}
    for name, (which, option, _) in RUNS.items():
        case = copy.deepcopy(base[which])
        if option:
            w = block(case)["wcsph"]
            need(all(w.get(k, False) != v for k, v in switches[option].items()), 4, f"{which} no longer has another value than {switches[option]}")
            w.update(switches[option])
        out[name] = case
    return out


def command(out, name):
    case, _, order = RUNS[name]
    if case == STILL:
        return [str(out / "tool"), str(out / f"cases/{name}.json"), str(out / name), str(order)]
    return [str(out / "program"), "run", str(out / f"cases/{name}.json"), "--out", str(out / name / "record.json")]


# ---- before the lease

def accepted(program, tool, name, path):
    """Let the program read the case file of a run without a card. The tank also gives its revision."""
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": ""}
    if RUNS[name][0] != STILL:
        r = subprocess.run([str(program), "run", str(path)], env=env, capture_output=True, text=True, timeout=300)
        need(r.returncode != 0 and run.NO_CARD in r.stderr, 4, f"the program refuses {name}: {r.stderr.strip()[-400:]}")
        return None
    r = subprocess.run([str(tool), str(path), "--check"], env=env, capture_output=True, text=True, timeout=300)
    need(r.returncode == 0, 4, f"the tool refuses {name}: {r.stderr.strip()[-400:]}")
    q = json.loads(r.stdout)
    need((q["particles"], q["steps"]) == (16000, 24653), 4, f"{name} has {q['particles']} particles and {q['steps']} steps, not those of {STILL}")
    return q["code_revision"]


def digests(out):
    return {n: run.sha256(out / n) for n in ("program", "tool", *(f"cases/{r}.json" for r in RUNS))}


def prepare(program, tool, out, dry):
    made = cases()
    if dry:
        print("cp", program, out / "program")
        print("cp", tool, out / "tool")
        for name, (which, option, order) in RUNS.items():
            print(f"# {name}: {which}, locked scheme" + (f", {option} switched: {json.dumps({**FIVE, **MORE}[option])}" if option else "") + (f", order of the particles {order}" if order else ""))
            print(*([out / "tool", out / f"cases/{name}.json", "--check"] if which == STILL else ["CUDA_VISIBLE_DEVICES=", out / "program", "run", out / f"cases/{name}.json"]))
        return 0
    need(not os.path.lexists(out), 2, f"{out} exists; nothing is written over")
    need(run.ROOT not in out.resolve().parents, 2, f"{out} lies in the repository; raw output stays outside git")
    for p in (program, tool):
        need(p.is_file() and os.access(p, os.X_OK), 4, f"{p} is no program")
    (out / "cases").mkdir(parents=True)
    shutil.copy(program, out / "program")
    shutil.copy(tool, out / "tool")
    s = run.load_set()
    with tempfile.TemporaryDirectory() as t:                                                 # only a scene tells the revision of the program without a card
        revisions = {run.identify(out / "program", run.write_cases(s, [run.REVISION_CASE], pathlib.Path(t) / "cases"), s)}
    for name, case in made.items():
        p = out / f"cases/{name}.json"
        p.write_text(json.dumps(case, indent=1) + "\n")
        revisions.add(accepted(out / "program", out / "tool", name, p))
    revisions.discard(None)
    need(len(revisions) == 1, 4, f"program and tool were built from different revisions: {sorted(revisions)}")
    (revision,) = revisions
    need(revision != "unknown" and not revision.endswith("-dirty"), 4, f"the programs were built from {revision}: uncommitted changes or no revision")
    (out / "run.json").write_text(json.dumps({"mode": "option switches", "revision": revision, "sha256": digests(out)}, indent=1) + "\n")
    print(f"{len(made)} cases read by the programs of {revision}")
    return 0


# ---- the runs

def record(out, name):
    return out / name / ("result.json" if RUNS[name][0] == STILL else "record.json")


def whole(out, name):
    """Whether a run ended by itself: it went to its end, or the program stopped it. One that was ended from outside or crashed is made again."""
    d = out / name
    if not (d / "end.txt").exists() or not re.fullmatch(r"exit \d+", (d / "end.txt").read_text().strip()):
        return False
    log = (d / "run.log").read_text(errors="replace") if (d / "run.log").exists() else ""
    return record(out, name).exists() or "sound speed assumption broken" in log or "became non-finite" in log


def left(out):
    need((out / "run.json").is_file(), 2, f"{out} holds no case files: call prepare first")
    return [n for n in RUNS if not whole(out, n)]


def one_run(out, name):
    d = out / name
    if d.exists():                                                                           # a run that was cut off is set aside, never written over
        d.rename(next(p for k in range(1, 1000) if not (p := out / f"{name}.cut_off_{k}").exists()))
    d.mkdir()
    limit = TIME_LIMIT_S[RUNS[name][0]]
    with open(d / "run.log", "w") as log:
        p = subprocess.Popen(command(out, name), stdout=log, stderr=subprocess.STDOUT, env={**os.environ, "CUDA_DEVICE_ORDER": "PCI_BUS_ID"})
        try:
            end = f"exit {p.wait(limit)}"
        except subprocess.TimeoutExpired:
            end = f"over the time limit of {limit} s"
        finally:
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(10)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()
    (d / "end.txt").write_text(end + "\n")
    print(f"{name}: {end}", flush=True)


def runs(out, dry):
    if dry:
        for name in RUNS:
            print(*command(out, name), ">", out / name / "run.log", "2>&1")
        return 0
    todo = left(out)
    still_water.check_card()
    with open(out / "in_use", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise run.Refused(7, f"another launcher works in {out}") from None
        need(json.loads((out / "run.json").read_text())["sha256"] == digests(out), 4, "program or case changed since prepare")     # the lease may come hours later
        print(f"{len(RUNS) - len(todo)} whole runs are kept, {len(todo)} to make", flush=True)
        for name in todo:
            one_run(out, name)
    return 0


# ---- reading one run

def opened(out, name, revision):
    """The record of a run of the film or the jet, or why there is none to read."""
    d, bad = out / name, lambda status, why: (None, {"status": status, "why": why})
    if not (d / "end.txt").exists():
        return bad("missing", "cut off from outside" if d.exists() else "not run")
    end = (d / "end.txt").read_text().strip()
    if not record(out, name).exists():
        log = (d / "run.log").read_text(errors="replace").strip()
        return bad("stopped", f"{end}: {log.splitlines()[-1][-300:] if log else 'no output'}")
    r = json.loads(record(out, name).read_text())
    asked = block(json.loads((out / f"cases/{name}.json").read_text()))
    if r["code_revision"] != revision or not still_water.same_case(asked, r["case"]):
        return bad("refused", f"program {r['code_revision']}, or another case: not the run that was asked for")
    if not re.fullmatch(r"exit [01]", end):
        return bad("stopped", f"a record is there, but the run ended with: {end}")
    return r, None


def read_film(out, name, revision):
    """Oil that was thrown off is seen for good, so a run that the program stopped after that is an answer. 'None' needs a whole run that lost no oil."""
    r, bad = opened(out, name, revision)
    if bad:
        return bad
    c = r["couette"]
    f = c["film"]
    off, lost, at = int(f["thrown_off"]["particles_ever"]), int(f["lost"]["particles_ever"]), c["simulated_time_s"]
    q = {"thrown_off": off, "first_thrown_off_s": f["thrown_off"]["first_time_s"], "particles": c["fluid_particles"], "end_s": at, "stopped_by_the_program": f["stopped"], "lost": lost,
         "torque_per_length_n": [c["history"][0][2], c["history"][-1][2]], "guard_uses": c["wall_map_guard"]["uses"]}
    if not off and f["stopped"]:
        return {**q, "status": "stopped", "why": f["stopped"]}
    if not off and lost:
        return {**q, "status": "stopped", "why": f"{lost} particles lost, none of them seen thrown off"}
    if not off and at < r["case"]["wcsph"]["end_time_s"] - 1e-9:
        return {**q, "status": "stopped", "why": f"ends at {at} s"}
    return {**q, "status": "done", "why": ""}


def read_jet(out, name, revision):
    r, bad = opened(out, name, revision)
    if bad:
        return bad
    c = r["dam_break"]
    if c["steps"] != c["derived"]["steps"]:
        return {"status": "stopped", "why": f"{c['steps']} of {c['derived']['steps']} steps"}
    try:
        windows = plate_force.main(out, name)["windows"]
    except (OSError, ValueError, KeyError, IndexError, AssertionError) as e:
        return {"status": "stopped", "why": f"the force cannot be read: {type(e).__name__} {e}"}
    (v,) = [w for w in windows if w["window_s"] == WINDOW_S]
    if not all(math.isfinite(v[k]) for k in ("from_pressure_all", "from_lost_momentum")):
        return {"status": "stopped", "why": "no figure from 0.15 to 0.30 s"}
    return {"status": "done", "why": "", "force": v["from_pressure_all"], "windows": windows, "guard_uses": (c.get("wall_map_guard") or {}).get("uses"), **{k: v[k] for k in ("from_lost_momentum", "from_pressure_positive_only", "negative_readings")}}


def read(out, name, revision):
    which, _, order = RUNS[name]
    q = read_film(out, name, revision) if which == FILM else read_jet(out, name, revision) if which == JET else still_water.read_run(out, name, revision, order)
    raw = [p for p in sorted((out / name).glob("*")) if p.is_file()]
    states = sorted((out / name).glob("record_states/*.bin"))
    q["sha256"] = {p.name: run.sha256(p) for p in raw}
    if states:                                                                               # one number for the 321 files: that of the list sha256sum prints
        q["sha256"]["record_states (sha256sum *.bin | sha256sum)"] = hashlib.sha256("".join(f"{run.sha256(p)}  {p.name}\n" for p in states).encode()).hexdigest()
    return q


# ---- the answers (RULES.md)

def lost_runs(rows):
    return [f"{n}: {q['status']}: {q['why']}" for n, q in rows.items() if q["status"] != "done"]


def by_switch(rows, which, good, wrong_start, none):
    """Film and jet: the options without which the fault is gone. good(figures) says whether it is."""
    names = {o: n for n, (c, o, _) in RUNS.items() if c == which}
    lost, start = lost_runs(rows), rows[names[None]]
    found = [o for o, n in names.items() if o and rows[n]["status"] == "done" and good(rows[n])]
    if start["status"] != "done" or good(start):
        return {"word": "cannot be told", "options": [], "why": lost if start["status"] != "done" else [wrong_start, *lost]}
    if len(found) > 1:
        return {"word": "more than one", "options": found, "why": lost}
    if lost:
        return {"word": "cannot be told", "options": found, "why": lost}
    return {"word": "one option", "options": found, "why": []} if found else {"word": "cannot be told", "options": [], "why": [none]}


def answer_film(rows):
    return by_switch(rows, FILM, lambda q: not q["thrown_off"], "the locked scheme itself throws nothing off here", "oil is thrown off in every run: no option alone does it")


def answer_jet(rows):
    return by_switch(rows, JET, lambda q: BAND[0] <= q["force"] <= BAND[1], "the locked scheme itself reads 0.95 to 1.05 here", "no option alone brings the force to 0.95 to 1.05")


def answer_still(rows):
    figures = {o: [rows[n]["mean_mm_s"] for n, (c, p, _) in RUNS.items() if c == STILL and p == o and rows[n]["status"] == "done"] for o in (None, STILL_OPTION)}
    meet = {("with" if o is None else "without"): sum(rows[n]["at_end_mm_s"] <= LIMIT_MM_S for n, (c, p, _) in RUNS.items() if c == STILL and p == o and rows[n]["status"] == "done") for o in figures}
    a = {"runs_that_meet_the_limit_at_the_end": meet, "runs": {"with": len(figures[None]), "without": len(figures[STILL_OPTION])}}
    if lost := lost_runs(rows):
        return {"word": "cannot be told", "options": [], "why": lost, **a}
    low, high = min(figures[None]), max(figures[STILL_OPTION])
    if high < low:
        return {"word": "one option", "options": [STILL_OPTION], "why": [], **a}
    return {"word": "cannot be told", "options": [], "why": [f"the largest without the corner push, {high:.1f} mm/s, is not below the smallest with it, {low:.1f} mm/s"], **a}


PARTS = {"film": (FILM, answer_film), "jet": (JET, answer_jet), "still water": (STILL, answer_still)}


def judge(out):
    need((out / "run.json").is_file(), 2, f"{out} holds no run of this command")
    meta = json.loads((out / "run.json").read_text())
    need(meta.get("mode") == "option switches", 2, f"{out} holds another series")
    rows = {n: read(out, n, meta["revision"]) for n in RUNS}
    part = lambda which: {n: q for n, q in rows.items() if RUNS[n][0] == which}
    answers = {p: say(part(which)) for p, (which, say) in PARTS.items()}
    (out / "result.json").write_text(json.dumps({"note": run.NOTE, **meta, "answers": answers, "runs": rows}, indent=1) + "\n")
    f, gone = lambda v: f"{v:.1f}" if v < 1000 else f"{v:.0f}", lambda q, n: [f"**{q['status']}**: {q['why']}", *["-"] * n]
    label = lambda n: [f"`{n}`", RUNS[n][1] or "-"]
    said = lambda a: f"**Answer by RULES.md: {a['word']}**" + (f": {', '.join(a['options'])}" if a["options"] else "") + (". " + "; ".join(a["why"]) if a["why"] else "") + "\n"
    still = answers["still water"]
    text = [f"# One option at a time: still water, the thin film, the jet on a plate\n\n{run.NOTE}. Programs of `{meta['revision']}`. No time is judged.\n",
            f"## The film `{FILM}`: which option throws oil off\n\n{said(answers['film'])}",
            run.table(["run", "switched", "thrown off", "first at [s]", "ends at [s]", "lost"], [[*label(n), *([f"{q['thrown_off']} of {q['particles']}", f"{q['first_thrown_off_s']:.3f}" if q["thrown_off"] else "-",
                      f"{q['end_s']:.3f}" + (" (stopped by the program)" if q["stopped_by_the_program"] else ""), q["lost"]] if q["status"] == "done" else gone(q, 3))] for n, q in part(FILM).items()]),
            f"## The jet `{JET}`: which option raises the pressure at the plate\n\n{said(answers['jet'])}\nForce over the momentum flux of the jet, {WINDOW_S[0]} to {WINDOW_S[1]} s; exact 1.\n",
            run.table(["run", "switched", "from the pressure, all readings", "negative ones set to zero", "negative readings", "from the momentum lost"],
                      [[*label(n), *([f"{q['force']:.3f}", f"{q['from_pressure_positive_only']:.3f}", f"{100 * q['negative_readings']:.0f} %", f"{q['from_lost_momentum']:.4f}"] if q["status"] == "done" else gone(q, 3))] for n, q in part(JET).items()]),
            f"## Still water `{STILL}`: does the corner push move it\n\n{said(still)}\nThe limit of {LIMIT_MM_S:.1f} mm/s at the end is met by {still['runs_that_meet_the_limit_at_the_end']['with']} of {still['runs']['with']} runs with the corner push "
            f"and by {still['runs_that_meet_the_limit_at_the_end']['without']} of {still['runs']['without']} without it. Speeds of the fastest particle in mm/s.\n",
            run.table(["run", "switched", "order in memory", "mean after 1.0 s", "largest", "at 1.5 s", "worst pressure error [%]", "the fastest is in"],
                      [[*label(n), RUNS[n][2], *([f(q["mean_mm_s"]), f(q["largest_mm_s"]), f(q["at_end_mm_s"]), f"{q['worst_pressure_error_pct']:.2f}", ", ".join(f"{z} {c}" for z, c in q["fastest_particle_is_in"].items() if c)]
                                                 if q["status"] == "done" else gone(q, 4))] for n, q in part(STILL).items()])]
    (out / "table.md").write_text("\n".join(text))
    print("\n".join(text))
    return 1 if any(a["word"] == "cannot be told" for a in answers.values()) else 0


def limit():
    """The whole series is ended only when every run has had its own time limit, plus 10 s each to end it and 10 minutes."""
    return sum(TIME_LIMIT_S[c] + 10 for c, _, _ in RUNS.values()) + 600


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    for m in ("prepare", "left", "runs", "judge", "limit"):
        q = sub.add_parser(m)
        if m == "prepare":
            q.add_argument("program", type=pathlib.Path)
            q.add_argument("tool", type=pathlib.Path)
        if m != "limit":
            q.add_argument("out", type=pathlib.Path)
        if m in ("prepare", "runs"):
            q.add_argument("--dry-run", action="store_true")
    o = ap.parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))                                  # so that a run ends with this script
    if o.mode == "limit":
        print(limit())
        return 0
    out = o.out.absolute()
    try:
        if o.mode == "left":
            print(*left(out), sep="\n", end="\n" if left(out) else "")
            return 0
        return prepare(o.program, o.tool, out, o.dry_run) if o.mode == "prepare" else runs(out, o.dry_run) if o.mode == "runs" else judge(out)
    except run.Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main())
