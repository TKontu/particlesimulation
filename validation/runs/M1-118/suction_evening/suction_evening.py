#!/usr/bin/env python3
"""Does the film hold, and does anything break, without the evening-out of density under suction (M1-118)? LLM-built (R26/A76), not expert-reviewed.

  suction_evening.py prepare PROGRAM TOOL TESTS OUT [--dry-run]   no card: case files and start state; the program and the tool read each of them
  suction_evening.py left OUT film|harm                           what is still to be made of a part, one per line: runs, and gpu_tests while they have not passed
  suction_evening.py runs OUT film|harm [--dry-run]               in a gq lease on GPU 2 or 4: those runs, one after the other; whole runs are kept
  suction_evening.py judge OUT                                    no card: the word by RULES.md; OUT/result.json and OUT/table.md
  suction_evening.py limit film|harm                              seconds after which a part is ended: the time limits of its runs and some room
queue_suction_evening.sh calls them in turn. PROGRAM: the release program. TOOL: that of still_water/watch. TESTS: the test program tests/suction_evening.rs
with the feature gpu. All three from one commit; each tells its revision.

Exit: 0 kept; 1 rejected; 3 cannot be told; 2 wrong call or OUT exists; 4 wrong program, case or state; 5 an unexpected error, no word; 7 no lease, wrong card, or
OUT is in use."""
import argparse, copy, fcntl, json, os, pathlib, re, shutil, signal, statistics, struct, subprocess, sys, tempfile, traceback


def unexpected(*error):
    """Python ends with 1 after an error nobody caught, and 1 is the word "rejected" here."""
    traceback.print_exception(*error)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(5)


if __name__ == "__main__":
    sys.excepthook = unexpected                                                              # before the imports below, which can fail too

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "film_sound_speed"), str(HERE.parents[1] / "M1-115/order_test")]
import film_sound_speed                                                                      # puts the folders it builds on on the path
from film_sound_speed import film_causes, need, run, series2
from option_switches import still_water
from reorder_state import checksum

MODE, OPTION = "suction evening", "no_evening_under_suction"
PARTS, SIDES = ("film", "harm"), ("without", "with")
LATER, SAME_S = 1.5, 1e-4                                                                    # RULES.md
KINDS = {"thin": 4, "roll_2mm": 2, "roll_1mm": 1}                                            # mm
JUDGED = ("roll_2mm", "roll_1mm")
REPEAT_FLOW, ORDERS = 0.80, (0, 1, 2)
SET_CASES, TANK = ("splash_4mm", "mixed_2mm", "jet_032"), series2.STILL
OWN_TESTS = ("gpu_only_the_density_rate_changes_and_by_the_host_rule", "gpu_the_pass_after_the_kick_has_the_rule", "gpu_scene_with_the_locked_scheme_runs_with_it")
GPU_TESTS = "gpu_tests"                                                                      # in the list of left()
TESTS_LIMIT_S, TELLS_REVISION = 900, "host_tells_its_revision"
BROKE = ("sound speed assumption broken", "became non-finite")                               # what the program says when it stops a run itself
UNREADABLE = (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError)           # what a record that is cut short or is none raises when it is read
WORD_CODE = {"kept": 0, "rejected": 1, "cannot be told": 3}


def film_name(kind, flow, side):
    return f"{kind}_{film_causes.start(flow)}_{side}"


def tank_name(order, side):
    return f"{TANK}_order_{order}_{side}"


# As in film_causes: kind, switched options, (start, end). The three runs without the option first. The tank as in option_switches: case, option, order.
FILM = {**{film_name(k, REPEAT_FLOW, "without"): (k, "", (REPEAT_FLOW, None)) for k in KINDS}, **{film_name(k, f, "with"): (k, "", (f, None)) for k in KINDS for f in film_causes.FLOWS}}
TANKS = {tank_name(k, side): (TANK, None, k) for k in ORDERS for side in SIDES}
LEGS = {f"{c}_{side}": (c, side) for c in SET_CASES for side in SIDES}                        # made and read by run.py of the small set
RUNS = {"film": [*FILM], "harm": [*LEGS, *TANKS]}
film_causes.RUNS, series2.RUNS = FILM, {**FILM, **TANKS}                                     # their functions look a run up here
series2.TIME_LIMIT_S = {**film_causes.TIME_LIMIT_S, TANK: 1800}


def cases():
    """The case file of each run: that of the recorded run or of the small set, and the option on one side."""
    s, out = run.load_set(), film_sound_speed.at_ten_m_s()
    with tempfile.TemporaryDirectory() as t:
        base = {n: json.loads(p.read_text()) for n, p in run.write_cases(s, SET_CASES, pathlib.Path(t) / "cases").items()}
    out |= {n: copy.deepcopy(base[c]) for n, (c, _) in LEGS.items()}
    tank = still_water.cases()["locked"]
    out |= {n: copy.deepcopy(tank) for n in TANKS}
    for n, case in out.items():
        w = options(case)
        need(OPTION not in w, 4, f"the locked scheme already has {OPTION}")
        if n.endswith("_with"):
            w[OPTION] = True
    return out


def options(case):
    """The solver options in a case file of any kind."""
    return next((case[b]["wcsph"] for b in ("scene", "couette", "dam_break") if b in case), case.get("wcsph"))


def state_with_option(old):
    """The start state of mixed_2mm as a run with the option would name it: the same liquid, bit for bit, and the option in the case of its header (as in
    half_map, where the option stands at another place: the program writes the names in the order of the alphabet, and the hash is that of the text)."""
    need(old[:8] == b"PSSTATE\0" and struct.unpack("<I", old[8:12])[0] == 2, 4, "the start state has another format")
    need(struct.unpack("<Q", old[-8:])[0] == checksum(old[:-8]), 4, "the start state is damaged")
    n = struct.unpack("<Q", old[12:20])[0]
    head, rest = old[20:20 + n], old[20 + n:-8]
    was = json.loads(head)["case_fnv1a64"].encode()
    at = head.index(b'"case":') + 7
    _, end = json.JSONDecoder().raw_decode(head[at:].decode())
    case = head[at:].decode()[:end].encode()
    need(f"{checksum(case):016x}".encode() == was and head.count(was) == 1, 4, "the hash in the start state is not that of its case")
    after = b'"no_shift_at_walls":'
    need(case.count(after) == 1 and OPTION.encode() not in case, 4, "the start state already has the option, or its case has another form")
    new = case.replace(after, b'"%s":true,' % OPTION.encode() + after)
    head = (head[:at] + new + head[at + len(case):]).replace(was, f"{checksum(new):016x}".encode())
    out = old[:12] + struct.pack("<Q", len(head)) + head + rest
    return out + struct.pack("<Q", checksum(out))


def start_state(s, out, name):
    c, side = LEGS[name]
    return None if not s["cases"][c].get("resume") else out / "state_with.bin" if side == "with" else pathlib.Path(s["state"]["path"])


def leg_command(s, out, name):
    c, _ = LEGS[name]
    return run.command(s, c, out / "program", out / f"cases/{name}.json", out / name, start_state(s, out, name), s["cases"][c].get("save_every_s"))


def command(s, out, name):
    return leg_command(s, out, name) if name in LEGS else series2.command(out, name)


def tests_command(out):
    return [str(out / "tests"), "gpu_", "--test-threads=1"]


# ---- before the lease

def digests(out):
    return {n: run.sha256(out / n) for n in ("program", "tool", "tests", "state_with.bin", *(f"cases/{n}.json" for p in PARTS for n in RUNS[p]))}


def tests_revision(tests):
    """The revision the test program was built from. The test that says it needs no card."""
    r = subprocess.run([str(tests), TELLS_REVISION, "--exact", "--nocapture"], env={**os.environ, "CUDA_VISIBLE_DEVICES": ""}, capture_output=True, text=True, timeout=300)
    said = re.search(r"(?m)\brevision (unknown|[0-9a-f]{40}(?:-dirty)?)$", r.stdout)
    need(r.returncode == 0 and said, 4, f"{tests} does not tell its revision: {(r.stdout + r.stderr).strip()[-400:]}")
    return said[1]


def prepare(program, tool, tests, out, dry):
    s, made = run.load_set(), cases()
    state = pathlib.Path(s["state"]["path"])
    if dry:
        for p, n in ((program, "program"), (tool, "tool"), (tests, "tests")):
            print("cp", p, out / n)
        print("CUDA_VISIBLE_DEVICES=", out / "tests", TELLS_REVISION, "--exact --nocapture")
        print(f"# {out / 'state_with.bin'}: {state} with wcsph.{OPTION} = true in its case")
        for name in made:
            print(*([out / "tool", out / f"cases/{name}.json", "--check"] if name in TANKS else ["CUDA_VISIBLE_DEVICES=", out / "program", "run", out / f"cases/{name}.json"]))
        return 0
    need(not os.path.lexists(out), 2, f"{out} exists; nothing is written over")
    need(run.ROOT not in out.resolve().parents, 2, f"{out} lies in the repository; raw output stays outside git")
    for p in (program, tool, tests):
        need(p.is_file() and os.access(p, os.X_OK), 4, f"{p} is no program")
    run.check_state(s, state)
    (out / "cases").mkdir(parents=True)
    for p, n in ((program, "program"), (tool, "tool"), (tests, "tests")):
        shutil.copy(p, out / n)
    (out / "state_with.bin").write_bytes(state_with_option(state.read_bytes()))
    for name, case in made.items():
        (out / f"cases/{name}.json").write_text(json.dumps(case, indent=1) + "\n")
    revisions = {series2.accepted(out / "program", out / "tool", n, out / f"cases/{n}.json") for n in (*FILM, *TANKS)} - {None}
    for side in SIDES:                                                                       # reads the cases, counts the particles of the scenes, tells the revision
        revisions.add(run.identify(out / "program", {c: out / f"cases/{c}_{side}.json" for c in SET_CASES}, s))
    revisions.add(tests_revision(out / "tests"))
    need(len(revisions) == 1, 4, f"program, tool and tests were built from different revisions: {sorted(revisions)}")
    (revision,) = revisions
    need(revision != "unknown" and not revision.endswith("-dirty"), 4, f"the programs were built from {revision}: uncommitted changes or no revision")
    for name in (n for n in LEGS if start_state(s, out, n)):                                 # without a card the program gets as far as asking for one
        r = subprocess.run(leg_command(s, out, name), env={**os.environ, "CUDA_VISIBLE_DEVICES": ""}, capture_output=True, text=True, timeout=300)
        need(r.returncode != 0 and run.NO_CARD in r.stderr, 4, f"the program does not go on from the start state of {name}: {r.stderr.strip()[-400:]}")
    (out / "run.json").write_text(json.dumps({"mode": MODE, "revision": revision, "sha256": digests(out)}, indent=1) + "\n")
    print(f"{len(made)} cases read by the programs of {revision}")
    return 0


# ---- the runs

def opened(out):
    need((out / "run.json").is_file(), 2, f"{out} holds no case files: call prepare first")
    meta = json.loads((out / "run.json").read_text())
    need(meta.get("mode") == MODE, 2, f"{out} holds another series")
    return meta


def log_of(d):
    return (d / "run.log").read_text(errors="replace") if (d / "run.log").exists() else ""


def whole(out, name):
    """Whether a run ended by itself: it went to its end, or the program stopped it. Any other is made again."""
    if name not in LEGS:
        return series2.whole(out, name)
    d = out / name
    leg = json.loads((d / "leg.json").read_text()) if (d / "leg.json").exists() else {"timed_out": True}      # left() has read it before
    return not leg["timed_out"] and leg["exit"] >= 0 and ((d / "record.json").exists() or any(b in log_of(d) for b in BROKE))


def left(out, part):
    meta, tested = opened(out), tests_passed(out)[0]
    if part == "harm" and (not tested or answer_film(film_rows(out, meta["revision"]), recorded())["word"] == "does not"):
        return []                                                                            # it could not change the word (RULES.md)
    s = run.load_set()
    unread = lambda n: (read_leg(s, out, n, meta["revision"], False) if n in LEGS else read_tank(out, n, meta["revision"]) if n in TANKS else read_film(out, n, meta["revision"])).get("unreadable")
    return [GPU_TESTS] * (part == "film" and not tested) + [n for n in RUNS[part] if unread(n) or not whole(out, n)]


def make_leg(s, out, name):
    d = out / name
    if d.exists():                                                                           # a run that was cut off is set aside, never written over
        d.rename(next(p for k in range(1, 1000) if not (p := out / f"{name}.cut_off_{k}").exists()))
    c, _ = LEGS[name]
    run.run_leg(s, c, out / "program", out / f"cases/{name}.json", d, os.environ["CUDA_VISIBLE_DEVICES"], start_state(s, out, name), s["cases"][c].get("save_every_s"))


def gpu_tests(out):
    """The GPU tests of the option, until they have passed once. What did not pass is kept under another name. The exit code is written only when they ended by themselves."""
    if tests_passed(out)[0]:
        return
    if (out / "gpu_tests.log").exists():
        (out / "gpu_tests.log").rename(next(p for k in range(1, 1000) if not (p := out / f"gpu_tests.failed_{k}.log").exists()))
    (out / "gpu_tests.exit").unlink(missing_ok=True)
    with open(out / "gpu_tests.log", "w") as log:
        p = subprocess.Popen(tests_command(out), stdout=log, stderr=subprocess.STDOUT, env={**os.environ, "CUDA_DEVICE_ORDER": "PCI_BUS_ID"})
        try:
            code = p.wait(TESTS_LIMIT_S)
        except subprocess.TimeoutExpired:
            code = None
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
    if code is not None and code >= 0:
        (out / "gpu_tests.exit").write_text(f"{code}\n")
    print(f"GPU tests of the option: {'over the time limit' if code is None else f'exit {code}'}", flush=True)


def runs(out, part, dry):
    s = run.load_set()
    if dry:
        if part == "film":
            print(*tests_command(out), ">", out / "gpu_tests.log", "2>&1")
        for n in RUNS[part]:
            print(*command(s, out, n), ">", out / n / "run.log", "2>&1")
        return 0
    meta = opened(out)
    still_water.check_card()
    with open(out / "in_use", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise run.Refused(7, f"another launcher works in {out}") from None
        need(meta["sha256"] == digests(out), 4, "program, case or state changed since prepare")      # the lease may come hours later
        if part == "film":
            gpu_tests(out)
            if not (said := tests_passed(out))[0]:                                           # no run could change the word (RULES.md)
                print(f"no film run is made. {said[1]}", flush=True)
                return 0
        todo = left(out, part)
        print(f"{part}: {len(todo)} of {len(RUNS[part])} runs to make", flush=True)
        for n in todo:
            make_leg(s, out, n) if n in LEGS else series2.one_run(out, n)
    return 0


# ---- part 1: the film (RULES.md)

def recorded():
    """First oil in the runs of film_causes, without the option."""
    rows = json.loads((HERE.parent / "film_causes/summary.json").read_text())["runs"]
    old = {"thin": "thin_none"}
    return {(k, f): rows[f"{old.get(k, k)}_{film_causes.start(f)}"]["first_thrown_off_s"] for k in KINDS for f in film_causes.FLOWS}


def read_record(out, name, read):
    """Status, reason and figures of a film or tank run by `read`. A record that cannot be read is no answer, and left() has the run made again. The option counts both
    ways: the readers of the earlier series do not look at settings of a record that were not asked for."""
    p = series2.record(out, name)
    try:
        if (out / name / "end.txt").exists() and p.exists():
            asked, shown = options(json.loads((out / f"cases/{name}.json").read_text())), json.loads(p.read_text())["case"]["wcsph"]
            if shown.get(OPTION, False) != asked.get(OPTION, False):
                return {"status": "refused", "why": f"{OPTION} is {shown.get(OPTION, False)} in the record: not the run that was asked for"}
        return read()
    except UNREADABLE as e:
        return {"status": "stopped", "why": f"the record cannot be read: {type(e).__name__} {e}", "unreadable": True}


def read_film(out, name, revision):
    return read_record(out, name, lambda: film_sound_speed.read(out, name, revision))


def film_rows(out, revision):
    return {n: read_film(out, n, revision) for n in FILM}


def answer_film(rows, old):
    why = []
    for k, mm in KINDS.items():
        q, was = rows[film_name(k, REPEAT_FLOW, "without")], old[k, REPEAT_FLOW]
        if q["status"] != "done" or q["first_thrown_off_s"] is None or abs(q["first_thrown_off_s"] - was) > SAME_S:
            now = f"{q['status']}: {q['why']}" if q["status"] != "done" else "no oil thrown off" if q["first_thrown_off_s"] is None else f"{q['first_thrown_off_s']:.4f} s"
            why.append(f"{mm} mm without the option: {now}, recorded {was:.4f} s")
    if why:
        return {"word": "cannot be told", "why": why, "ratios": {}}
    ratios, early, lost = {}, [], []
    for k, f in ((k, f) for k in KINDS for f in film_causes.FLOWS):
        n = film_name(k, f, "with")
        q = rows[n]
        if q["status"] == "done":
            ratios[n] = None if q["first_thrown_off_s"] is None else q["first_thrown_off_s"] / old[k, f]      # None: not by the end
        if k not in JUDGED:
            continue
        if q["status"] != "done":
            lost.append(f"{KINDS[k]} mm, start {f}: {q['status']}: {q['why']}")
        elif ratios[n] is not None and ratios[n] < LATER:
            early.append(f"{KINDS[k]} mm, start {f}: {ratios[n]:.2f} times the recorded time, the limit is {LATER}")
    return {"word": "does not" if early else "cannot be told" if lost else "holds much longer", "why": early + lost, "ratios": ratios}


# ---- part 2: harm (RULES.md)

def same_options(asked, shown):
    """Whether a record is of the solver options that were asked for. The end is set on the command line for a run that goes on from a state."""
    missing = object()
    return all(shown.get(k, still_water.LEFT_OUT.get(k, missing)) == v for k, v in asked.items() if k != "end_time_s") and shown.get(OPTION, False) == asked.get(OPTION, False)


def read_leg(s, out, name, revision, judged=True):
    """Status, reason and values of a run of the small set. judged=False: without the values, which take long."""
    c, d = LEGS[name][0], out / name
    q = {"values": {}, "broke": False}
    try:
        leg = run.read_leg(s, c, d)
        same = leg["status"] != "done" or leg["revision"] == revision and same_options(options(json.loads((out / f"cases/{name}.json").read_text())), leg["record"]["case"]["wcsph"])
    except UNREADABLE as e:
        return {**q, "status": "stopped", "why": f"the record cannot be read: {type(e).__name__} {e}", "unreadable": True}
    q |= {"status": leg["status"], "why": leg["why"], "alone": leg.get("alone")}
    if leg["why"].startswith("the record cannot be read"):                                   # as run.read_leg says it
        return {**q, "unreadable": True}
    if not same:
        return {**q, "status": "refused", "why": f"program {leg['revision']}, or another case: not the run that was asked for"}
    if leg["status"] == "done" and judged:
        try:
            q["values"] = run.figures(s, c, d, leg)
        except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
            q["why"] = f"the judge failed: {type(e).__name__} {e}"
    q["broke"] = leg["status"] == "stopped" and not json.loads((d / "leg.json").read_text())["timed_out"] and any(b in leg["why"] + log_of(d) for b in BROKE)
    return q


def read_tank(out, name, revision):
    q = read_record(out, name, lambda: still_water.read_run(out, name, revision, TANKS[name][2]))
    v = {} if q["status"] != "done" else {"worst_pressure_error_pct": q["worst_pressure_error_pct"], "none_lost": q["inside_tank"] == 16000, "fastest_mm_s": q["at_end_mm_s"], "mean_after_1_s_mm_s": q["mean_mm_s"]}
    lost = q.get("unreadable", False)
    return {"status": q["status"], "why": q["why"], "values": v, "unreadable": lost, "broke": not lost and q["status"] == "stopped" and any(b in q["why"] + log_of(out / name) for b in BROKE)}


def says(limit, without, with_, accepted=None):
    a, b = (run.inside(limit, v, accepted) for v in (without, with_))
    return "nothing" if a is False else "cannot be told" if a is None or b is None else "no harm" if b else "harm"


def answer_harm(s, rows, accepted):
    """Every check of every case with what it says, and the runs that the option broke."""
    checks, value = [], lambda n, k: rows[n]["values"].get(k)
    def add(case, check, without, with_, what="", old=None):
        limit = s["cases"][case]["checks"][check]["limit"]
        checks.append({"case": case, "check": check, "what": what, "limit": run.limit_text(limit), "without": without, "with": with_, "says": says(limit, without, with_, old)})
    for c in SET_CASES:
        for k in s["cases"][c]["checks"]:
            add(c, k, value(f"{c}_without", k), value(f"{c}_with", k), old=((accepted or {}).get("cases", {}).get(c, {}).get("values") or {}).get(k))
    def middle(side):
        v = [value(tank_name(k, side), "worst_pressure_error_pct") for k in ORDERS]
        return None if None in v else statistics.median(v)
    add(TANK, "worst_pressure_error_pct", middle("without"), middle("with"), "middle of three orders")
    for k in ORDERS:
        add(TANK, "none_lost", value(tank_name(k, "without"), "none_lost"), value(tank_name(k, "with"), "none_lost"), f"order {k}")
    pairs = [*((f"{c}_without", f"{c}_with") for c in SET_CASES), *((tank_name(k, "without"), tank_name(k, "with")) for k in ORDERS)]
    broken = [f"{b}: the program stopped it: {rows[b]['why']}" for a, b in pairs if rows[a]["status"] == "done" and rows[b].get("broke")]
    return {"checks": checks, "broken": broken}


# ---- the word

def tests_passed(out):
    if not (out / "gpu_tests.exit").exists():
        return False, "the GPU tests of the option did not run to their end"
    text = (out / "gpu_tests.log").read_text(errors="replace")
    absent = [n for n in OWN_TESTS if not re.search(rf"(?m)^test (\S+::)?{n} \.\.\. ok", text)]
    code = (out / "gpu_tests.exit").read_text().strip()
    return code == "0" and not absent, f"GPU tests of the option: exit {code}" + (f", not passed: {', '.join(absent)}" if absent else "")


def word(tests, film, harm):
    if not tests[0]:
        return "cannot be told", [tests[1]]
    against = ([f"film: {w}" for w in film["why"]] if film["word"] == "does not" else []) + harm["broken"] + [f"{c['case']} {c['check']}{' (' + c['what'] + ')' if c['what'] else ''}: {run.show(c['without'])} without, {run.show(c['with'])} with, limit {c['limit']}" for c in harm["checks"] if c["says"] == "harm"]
    if against:
        return "rejected", against
    open_ = ([f"film: {w}" for w in film["why"]] if film["word"] != "holds much longer" else []) + [f"{c['case']} {c['check']}{' (' + c['what'] + ')' if c['what'] else ''} cannot be told" for c in harm["checks"] if c["says"] == "cannot be told"]
    return ("cannot be told", open_) if open_ else ("kept", [])


def pictures(out, film):
    """Slices for the review page. None of them changes a word."""
    made = {}
    for n in (*(n for n, (_, _, (f, _)) in FILM.items() if f == REPEAT_FLOW), *LEGS):
        try:
            if n in FILM and film[n]["status"] == "done" and not (out / n / "watch").exists():
                run.judges.film_pictures(out / n / "record.json", out / n / "watch")
            made[n] = run.slices(out / n)
        except Exception as e:                                                               # whatever it is, the word stands
            made[n] = f"failed: {type(e).__name__} {e}"
    return made


def judge(out):
    meta = opened(out)
    for n in ("result.json", "table.md"):                                                    # a judge that fails leaves no word of an earlier one
        (out / n).unlink(missing_ok=True)
    s, old = run.load_set(), recorded()
    film = film_rows(out, meta["revision"])
    rows = {n: read_leg(s, out, n, meta["revision"]) for n in LEGS} | {n: read_tank(out, n, meta["revision"]) for n in TANKS}
    tests, a, harm = tests_passed(out), answer_film(film, old), answer_harm(s, rows, run.accepted_record())
    said, why = word(tests, a, harm)
    sums = {n: run.sha256(p) for n in (*LEGS, *TANKS) if (p := out / n / ("record.json" if n in LEGS else "result.json")).exists()}
    result = json.dumps({"note": run.NOTE, **meta, "word": said, "why": why, "gpu_tests": tests[1], "film": a, "recorded_s": {f"{k}_{film_causes.start(f)}": t for (k, f), t in old.items()},
                                                 "film_runs": film, "harm": harm, "harm_runs": rows, "record_sha256": sums, "pictures": pictures(out, film)}, indent=1) + "\n"
    seen = lambda q: f"**{q['status']}**: {q['why']}" if q["status"] != "done" else f"not by {q['end_s']:.2f} s" if q["first_thrown_off_s"] is None else f"{q['first_thrown_off_s']:.3f} s"
    ratio = lambda n: "-" if n not in a["ratios"] else "not by the end" if a["ratios"][n] is None else f"{a['ratios'][n]:.2f}"
    lost = [f"- `{n}`: {q['status']}: {q['why']}" for n, q in rows.items() if q["status"] != "done"]
    text = [f"# No evening-out of density under suction\n\n{run.NOTE}. Programs of `{meta['revision']}`. No time is judged.\n",
            f"**Word by RULES.md: {said}**" + "".join(f"\n- {w}" for w in why) + f"\n\n{tests[1]}.\n",
            f"## Part 1, the film: {a['word']}\n\nFirst oil seen 12 mm beyond the film. 4 mm is reported, not judged.\n",
            run.table(["spacing", "start", "recorded without", "again without", "with", "ratio"],
                      [[f"{mm} mm", f, f"{old[k, f]:.3f} s", seen(film[film_name(k, f, "without")]) if f == REPEAT_FLOW else "-", seen(film[film_name(k, f, "with")]), ratio(film_name(k, f, "with"))] for k, mm in KINDS.items() for f in film_causes.FLOWS], 2),
            "## Part 2, harm\n\n\"Nothing\": outside the limit without the option too.\n" + "".join(f"\n- {b}" for b in harm["broken"]) + "\n",
            run.table(["case", "figure", "limit", "without", "with", "says"], [[f"`{c['case']}`", c["check"] + (f", {c['what']}" if c["what"] else ""), c["limit"], run.show(c["without"]), run.show(c["with"]), c["says"]] for c in harm["checks"]], 3),
            *(["Runs without figures:\n\n" + "\n".join(lost) + "\n"] if lost else []),
            f"Reported only, `{TANK}` in mm/s: the order in memory alone moves these numbers several times.\n",
            run.table(["order", "fastest at the end, without", "with", "mean of the fastest after 1 s, without", "with"],
                      [[k, *(run.show(rows[tank_name(k, side)]["values"].get(v)) for v in ("fastest_mm_s", "mean_after_1_s_mm_s") for side in SIDES)] for k in ORDERS])]
    (out / "table.md").write_text("\n".join(text))
    (out / "result.json").write_text(result)
    print("\n".join(text))
    return WORD_CODE[said]


def limit(part):
    """A part is ended only when every run has had its own time limit, plus 10 s each to end it and 10 minutes."""
    s = run.load_set()
    one = lambda n: s["cases"][LEGS[n][0]]["time_limit_s"] + 30 if n in LEGS else series2.TIME_LIMIT_S[series2.RUNS[n][0]] + 10
    return sum(one(n) for n in RUNS[part]) + (TESTS_LIMIT_S if part == "film" else 0) + 600


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    for m in ("prepare", "left", "runs", "judge", "limit"):
        q = sub.add_parser(m)
        for p in ("program", "tool", "tests") if m == "prepare" else ():
            q.add_argument(p, type=pathlib.Path)
        if m != "limit":
            q.add_argument("out", type=pathlib.Path)
        if m in ("left", "runs", "limit"):
            q.add_argument("part", choices=PARTS)
        if m in ("prepare", "runs"):
            q.add_argument("--dry-run", action="store_true")
    o = ap.parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))                                  # so that a run ends with this script
    try:
        if o.mode in ("limit", "left"):
            print(limit(o.part) if o.mode == "limit" else "\n".join(left(o.out.absolute(), o.part)))
            return 0
        out = o.out.absolute()
        return prepare(*(p.absolute() for p in (o.program, o.tool, o.tests)), out, o.dry_run) if o.mode == "prepare" else runs(out, o.part, o.dry_run) if o.mode == "runs" else judge(out)
    except run.Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main())
