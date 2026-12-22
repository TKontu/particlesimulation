#!/usr/bin/env python3
"""Tests of the card check suction_evening (M1-118): the rules with made-up records, the case files and the start state, and the launcher with stand-ins for
gq, cargo, git, nvidia-smi, the program, the tool and the GPU tests. No card, no network. LLM-built (R26/A76), not expert-reviewed."""
import copy, json, math, os, pathlib, signal, struct, subprocess, sys, tempfile, time, unittest

import suction_evening as e                                                                  # puts the folders it builds on on the path
import test_small_set as small
import test_still_water as first

HERE = pathlib.Path(__file__).resolve().parent
LAUNCHER = HERE / "queue_suction_evening.sh"
RAW = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-118")
REV = "a" * 40
SET = e.run.load_set()
STATE = pathlib.Path(SET["state"]["path"])
FLOWS, OLD = e.film_causes.FLOWS, e.recorded()
LOST = [{"status": "missing", "why": "not run"}, {"status": "stopped", "why": "over the time limit"}, {"status": "refused", "why": "another case"}]

# Writes what the release program writes, as far as the judge reads it. FACTOR: how much later the film lets go with the option, null: not by the end. The film
# without it lets go at the recorded time. CFG: run -> changed figures of the small set (test_small_set.py, program).
PROGRAM = f"""#!{sys.executable}
import json, os, pathlib, sys, tempfile, time
sys.path.insert(0, {str(HERE)!r})
import test_suction_evening as t
e, env = t.e, os.environ
path = pathlib.Path(sys.argv[2])
case, name = json.loads(path.read_text()), path.stem
w = e.options(case)
on = w.get(e.OPTION, False)
if name not in e.FILM:
    which = e.LEGS[name][0] if name in e.LEGS else name
    if "--resume" in sys.argv:
        head = t.parts(pathlib.Path(sys.argv[sys.argv.index("--resume") + 1]).read_bytes())[0]
        if head["case"]["wcsph"].get(e.OPTION, False) != on: sys.exit("another case; different: wcsph." + e.OPTION)
        if env.get("CUDA_VISIBLE_DEVICES", "") == "": sys.exit("error: no CUDA-capable device is detected")
if env.get("CUDA_VISIBLE_DEVICES", ""):
    open(env["RUN_LIST"], "a").write(name + "\\n")
    if name == env.get("CRASHES"): sys.exit("out of memory")
    if name == env.get("BREAKS"): sys.exit("fluid 9, dt = 1e-5 s, 9 steps to t = 1 s\\nerror: max |u| = 3 m/s exceeds 0.3 c0 = 3 m/s at step 9: sound speed assumption broken")
    if name == env.get("HANGS"): time.sleep(100)
elif name == env.get("REFUSES"): sys.exit("wcsph: not accepted")
if name in e.FILM:
    if env.get("CUDA_VISIBLE_DEVICES", "") == "": sys.exit('Error: DriverError(CUDA_ERROR_NO_DEVICE, "no CUDA-capable device is detected")')
    kind, _, (flow, _) = e.FILM[name]
    factor = json.loads(env.get("FACTOR", "null")) if on else json.loads(env.get("AGAIN", "1.0"))
    at = None if factor is None else factor * t.OLD[kind, flow]
    c, until = case["couette"], w["end_time_s"] if at is None else at + 0.2
    film = dict(stopped=None if at is None else "max |u| exceeds 0.3 c0: sound speed assumption broken", thrown_off=dict(particles_ever=9 if at else 0, first_time_s=at), lost=dict(particles_ever=0),
                last_layer=[[0.0, -0.09, 0.1], [0.085, 0.0, 0.1]])
    shown = dict(c, wcsph=dict((k, v) for k, v in w.items() if k not in t.LEFT_OUT or t.LEFT_OUT[k] != v))
    pathlib.Path(sys.argv[4]).write_text(json.dumps(dict(code_revision=t.REV, case=shown, couette=dict(fluid_particles=100, simulated_time_s=until, history=[[until, 0.1, 0.04, 0.04, 9 if at else 0, 0]],
        derived=dict(dt_s=1e-5), averaging_window_s=[1.0, until], wall_map_guard=dict(uses=0), film=film))))
    sys.exit(1)
with tempfile.TemporaryDirectory() as d:                                                     # the stand-in of the small set goes by the name of the case file
    p = pathlib.Path(d) / (which + ".json")
    p.write_text(path.read_text())
    sys.exit(t.small.program(["run", str(p), *sys.argv[3:]], dict(live=True, revision=env.get("PROGRAM_REV", t.REV)) | {{which: json.loads(env.get("CFG", "{{}}")).get(name, {{}})}}))
"""
LEFT_OUT = first.LEFT_OUT
TESTS = f"""#!{sys.executable}
import os, sys
if sys.argv[1] == "host_tells_its_revision":
    print("\\nrunning 1 test\\nrevision " + os.environ.get("TESTS_REV", "{REV}") + "\\ntest host_tells_its_revision ... ok"); sys.exit()
open(os.environ["RUN_LIST"], "a").write("gpu_tests\\n")
bad = os.environ.get("TEST_FAILS")
for n in {list(e.OWN_TESTS)!r}: print("test gpu::" + n + " ... " + ("FAILED" if n == bad else "ok"))
sys.exit(101 if bad else 0)
"""


def parts(b):
    n = struct.unpack("<Q", b[12:20])[0]
    return json.loads(b[20:20 + n]), b[20 + n:-8]


def row(at, **more):
    return {"status": "done", "why": "", "first_thrown_off_s": at, "end_s": 1.25, **more}


def film(factor=2.0, **other):
    """Film rows: the recorded times without the option, and with it the factor; None: not by the end."""
    return {n: row(OLD[k, f] * (1 if n.endswith("without") else factor) if factor or n.endswith("without") else None) for n, (k, _, (f, _)) in e.FILM.items()} | other


class Film(unittest.TestCase):
    def word(self, rows):
        a = e.answer_film(rows, OLD)
        self.assertEqual(bool(a["why"]), a["word"] != "holds much longer")
        return a["word"]

    def test_the_recorded_times(self):
        for k, t in {("thin", 0.79): 0.730, ("thin", 0.80): 0.792, ("roll_2mm", 0.80): 0.293, ("roll_1mm", 0.81): 0.324}.items():
            self.assertAlmostEqual(OLD[k], t, places=3)
        self.assertEqual(len(OLD), 9)

    def test_the_limit(self):
        for factor, word in ((None, "holds much longer"), (3, "holds much longer"), (1.5001, "holds much longer"), (1.4999, "does not"), (1.0, "does not"), (0.5, "does not")):
            self.assertEqual(self.word(film(factor)), word, factor)

    def test_each_of_the_six_counts_and_4_mm_does_not(self):
        for n, (k, _, (f, _)) in e.FILM.items():
            if n.endswith("_with"):
                judged = k != "thin"
                self.assertEqual(self.word(film(None, **{n: row(1.4 * OLD[k, f])})), "does not" if judged else "holds much longer", n)
                for q in LOST:
                    self.assertEqual(self.word(film(None, **{n: q})), "cannot be told" if judged else "holds much longer", n)
        one, other = "roll_1mm_079_with", "roll_2mm_081_with"
        self.assertEqual(self.word(film(None, **{one: LOST[1], other: row(0.3)})), "does not")                     # one that is too early is enough

    def test_the_repeats_come_first(self):
        for k in e.KINDS:
            n, t = f"{k}_080_without", OLD[k, 0.80]
            for q in (*LOST, row(None), row(t + 0.00624), row(t - 0.00624)):
                for factor in (None, 1.0):                                                    # neither for nor against
                    self.assertEqual(self.word(film(factor, **{n: q})), "cannot be told", (n, q))
            self.assertEqual(self.word(film(None, **{n: row(t + 0.00005)})), "holds much longer")


def rows_of_harm(**changes):
    """Figures inside every limit, except the two that fail without the option too. changes: run -> other figures, or a whole row with a status."""
    good = {"splash_4mm": {"sump_scatter_pa": 90.0, "runaways": 0, "torque_nm": 0.145, "late_bath_spread_pct": 0.005, "put_back_pct": 0.08, "ledger_closes": True, "program_checks": True},
            "mixed_2mm": {"ledger_closes": True, "runaways": 1, "torque_nm": 0.1194, "program_checks": True}, "jet_032": {"force_over_momentum_flux": 1.6, "clumps_pct": 1.0, "most_behind_plate_at_a_saved_time": 0}}
    out = {n: {"status": "done", "why": "", "values": dict(good[c]), "broke": False} for n, (c, _) in e.LEGS.items()}
    out |= {n: {"status": "done", "why": "", "values": {"worst_pressure_error_pct": 1.7, "none_lost": True, "fastest_mm_s": 300.0}, "broke": False} for n in e.TANKS}
    for n, v in changes.items():
        out[n] = {"values": {}, "broke": False, **v} if "status" in v else {**out[n], "values": out[n]["values"] | v}
    return out


ACCEPTED = {"cases": {"mixed_2mm": {"values": {"torque_nm": 0.12}}}}
PASSED, LONGER = (True, "GPU tests of the option: exit 0"), {"word": "holds much longer", "why": [], "ratios": {}}


class Harm(unittest.TestCase):
    def word(self, tests=PASSED, film_=LONGER, **changes):
        h = e.answer_harm(SET, rows_of_harm(**changes), ACCEPTED)
        return e.word(tests, film_, h)[0]

    def says(self, case, check, **changes):
        return [c["says"] for c in e.answer_harm(SET, rows_of_harm(**changes), ACCEPTED)["checks"] if (c["case"], c["check"]) == (case, check)]

    def test_every_check_of_the_four_cases_is_there(self):
        seen = [(c["case"], c["check"]) for c in e.answer_harm(SET, rows_of_harm(), ACCEPTED)["checks"]]
        want = {(n, k) for n in (*e.SET_CASES, e.TANK) for k in SET["cases"][n]["checks"]} - {(e.TANK, "fastest_mm_s")}
        self.assertEqual(({*seen}, len(seen)), (want, 7 + 4 + 3 + 1 + 3))

    def test_a_limit_that_passes_without_and_fails_with(self):
        self.assertEqual(self.word(), "kept")
        for n, v in (("splash_4mm", {"sump_scatter_pa": 124.0}), ("splash_4mm", {"runaways": 1}), ("splash_4mm", {"torque_nm": 0.21}), ("splash_4mm", {"ledger_closes": False}), ("splash_4mm", {"program_checks": False}),
                     ("mixed_2mm", {"runaways": 2}), ("mixed_2mm", {"torque_nm": 0.1177 - 0.0002}), ("jet_032", {"clumps_pct": 5.0}), ("jet_032", {"most_behind_plate_at_a_saved_time": 5})):
            (k,) = v
            self.assertEqual((self.word(**{f"{n}_with": v}), self.says(n, k, **{f"{n}_with": v})), ("rejected", ["harm"]), (n, v))
            self.assertEqual((self.word(**{f"{n}_with": v, f"{n}_without": v}), self.says(n, k, **{f"{n}_with": v, f"{n}_without": v})), ("kept", ["nothing"]), (n, v))      # fails without it too
            self.assertEqual(self.says(n, k, **{f"{n}_without": v}), ["nothing"])             # fails only without it
            self.assertEqual(self.says(n, k, **{f"{n}_with": {k: None}}), ["cannot be told"])
            self.assertEqual((self.says(n, k, **{f"{n}_without": {k: None}}), self.word(**{f"{n}_without": {k: None}})), (["cannot be told"], "cannot be told"))
        self.assertEqual(self.word(jet_032_with={"force_over_momentum_flux": 2.5}), "kept")   # outside the limit without the option too: reported

    def test_without_an_accepted_record_the_torque_of_mixed_cannot_be_told(self):
        h = e.answer_harm(SET, rows_of_harm(), None)
        self.assertEqual([c["check"] for c in h["checks"] if c["says"] == "cannot be told"], ["torque_nm"])

    def test_the_tank(self):
        p = lambda side, *v: {f"tank_h40_order_{k}_{side}": {"worst_pressure_error_pct": x} for k, x in enumerate(v)}
        say = lambda **c: (self.says(e.TANK, "worst_pressure_error_pct", **c), self.word(**c))
        self.assertEqual(say(**p("with", 2.4, 1.6, 1.7)), (["no harm"], "kept"))              # one order alone does not say it
        self.assertEqual(say(**p("with", 2.1, 1.6, 2.1)), (["harm"], "rejected"))
        self.assertEqual(say(**p("with", 2.1, 2.1, 2.1), **p("without", 2.1, 1.6, 2.1)), (["nothing"], "kept"))
        self.assertEqual(self.word(tank_h40_order_1_with={"none_lost": False}), "rejected")
        self.assertEqual(self.word(tank_h40_order_1_with={"none_lost": False}, tank_h40_order_1_without={"none_lost": False}), "kept")
        self.assertEqual(self.word(tank_h40_order_1_with={"none_lost": False}, tank_h40_order_2_without={"none_lost": False}), "rejected")      # the same order counts
        for speed in (1.0, 5000.0):
            self.assertEqual(self.word(tank_h40_order_0_with={"fastest_mm_s": speed}), "kept")      # reported only

    def test_lost_and_broken_runs(self):
        for n in (*e.LEGS, *e.TANKS):
            for q in LOST:
                self.assertEqual(self.word(**{n: q}), "cannot be told", n)
            broke = {"status": "stopped", "why": "sound speed assumption broken", "broke": True}
            self.assertEqual(self.word(**{n: broke}), "rejected" if n.endswith("_with") else "cannot be told", n)
            twin = n.removesuffix("_with") + "_without"
            if twin != n and n.endswith("_with"):
                self.assertEqual(self.word(**{n: broke, twin: broke}), "cannot be told")      # it stops without the option too

    def test_the_word(self):
        no, open_ = {"word": "does not", "why": ["x"], "ratios": {}}, {"word": "cannot be told", "why": ["x"], "ratios": {}}
        bad = {"splash_4mm_with": {"runaways": 1}}
        self.assertEqual((self.word(film_=no), self.word(film_=open_), self.word(film_=open_, **bad), self.word(film_=no, splash_4mm_with=LOST[0])), ("rejected", "cannot be told", "rejected", "rejected"))
        for f, c in ((LONGER, {}), (no, {}), (LONGER, bad)):
            self.assertEqual(self.word(tests=(False, "x"), film_=f, **c), "cannot be told")


class Cases(unittest.TestCase):
    def test_the_option_is_the_only_difference(self):
        made, locked = e.cases(), e.run.scheme_of(SET)
        self.assertEqual((len(e.RUNS["film"]), len(e.RUNS["harm"]), {*made}), (12, 12, {*e.RUNS["film"], *e.RUNS["harm"]}))
        for n, case in made.items():
            a = e.options(case)
            self.assertEqual(a.get(e.OPTION), True if n.endswith("_with") else None, n)
            self.assertEqual([k for k, v in locked.items() if a.get(k) != v], [], n)
            twin = made.get(n.removesuffix("_with") + "_without")
            if n.endswith("_with") and twin:
                b = copy.deepcopy(case)
                del e.options(b)[e.OPTION]
                self.assertEqual(b, twin, n)

    @unittest.skipUnless((RAW / "film_causes").is_dir(), "the raw records of film_causes are not here")
    def test_the_film_cases_are_those_of_the_records(self):
        made = e.cases()
        for n, (k, _, (f, _)) in e.FILM.items():
            old = f"{'thin_none' if k == 'thin' else k}_{e.film_causes.start(f)}"
            was, now = json.loads((RAW / f"film_causes/cases/{old}.json").read_text()), copy.deepcopy(made[n])
            e.options(now).pop(e.OPTION, None)
            self.assertEqual(now, was, n)
            c = json.loads((RAW / f"film_causes/{old}/record.json").read_text())["couette"]
            self.assertAlmostEqual(c["film"]["thrown_off"]["first_time_s"], OLD[k, f], places=4)

    @unittest.skipUnless(STATE.is_file(), f"the start state {STATE} is absent")
    def test_the_start_state_with_the_option(self):
        old = STATE.read_bytes()
        new = e.state_with_option(old)
        (a, liquid), (b, same) = parts(old), parts(new)
        self.assertEqual((liquid, sorted(e.run.differences(a, b))), (same, [f"/case/wcsph/{e.OPTION}", "/case_fnv1a64"]))
        self.assertIs(b["case"]["wcsph"][e.OPTION], True)
        n = struct.unpack("<Q", new[12:20])[0]
        text = new[20:20 + n].decode()
        at = text.index('"case":') + 7
        case = text[at:at + json.JSONDecoder().raw_decode(text[at:])[1]]
        names = [k for k, _ in json.loads(case, object_pairs_hook=lambda p: p)[[k for k, _ in json.loads(case, object_pairs_hook=lambda p: p)].index("wcsph")][1]]
        self.assertEqual(names, sorted(names), "the option stands where the program writes it")
        self.assertEqual((f"{small.fnv(case.encode()):016x}", small.fnv(new[:-8])), (b["case_fnv1a64"], struct.unpack("<Q", new[-8:])[0]))
        for bad in (new, old[:-9] + b"x" + old[-8:], b"x" + old[1:]):
            with self.assertRaises(e.run.Refused):
                e.state_with_option(bad)


@unittest.skipUnless((RAW / "jet_fall_cases_first_run").is_dir() and (RAW / "first_run").is_dir(), "the raw records of the small set are not here")
class RealRecords(unittest.TestCase):
    """Runs of the small set without the option, read as this check reads its own."""

    def test_reading(self):
        with tempfile.TemporaryDirectory() as t:
            out, made = pathlib.Path(t), e.cases()
            (out / "cases").mkdir()
            for c, p in (("splash_4mm", "first_run/quick1/splash_4mm"), ("mixed_2mm", "first_run/quick1/mixed_2mm"), ("jet_032", "jet_fall_cases_first_run/jet_fall/jet_032")):
                revision = json.loads((RAW / p / "record.json").read_text())["code_revision"]
                for side in e.SIDES:
                    n = f"{c}_{side}"
                    (out / n).mkdir()
                    for q in (RAW / p).iterdir():
                        (out / n / q.name).symlink_to(q)
                    (out / f"cases/{n}.json").write_text(json.dumps(made[n]))
                q = e.read_leg(SET, out, f"{c}_without", revision)
                self.assertEqual((q["status"], q["why"], {*SET["cases"][c]["checks"]} - {*q["values"]}), ("done", "", set()))
                self.assertTrue(e.whole(out, f"{c}_without"))
                self.assertEqual([e.read_leg(SET, out, f"{c}_with", revision)["status"], e.read_leg(SET, out, f"{c}_without", REV)["status"]], ["refused", "refused"])      # a record without the option is not the run with it
                if c == "jet_032":
                    self.assertAlmostEqual(q["values"]["force_over_momentum_flux"], 1.599, places=2)


class Folder(unittest.TestCase):
    """The commands left and judge on a folder with single runs in it, made by the stand-ins."""
    stand_in = first.Launcher.stand_in

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.bin = self.tmp = pathlib.Path(t.name).resolve()
        self.out = self.tmp / "out"
        (self.out / "cases").mkdir(parents=True)
        for n, case in e.cases().items():
            (self.out / f"cases/{n}.json").write_text(json.dumps(case))
        self.meta(mode=e.MODE, revision=REV, sha256={})
        self.program, self.tool = self.stand_in("program", PROGRAM), self.stand_in("tool", first.TOOL)
        (self.out / "gpu_tests.exit").write_text("0\n")
        (self.out / "gpu_tests.log").write_text("".join(f"test gpu::{n} ... ok\n" for n in e.OWN_TESTS))

    def meta(self, **q):
        (self.out / "run.json").write_text(json.dumps(q))

    def make(self, name, made_as=None):
        """A run that ended by itself, also one that was made from the case file of another."""
        d, case = self.out / name, self.out / f"cases/{made_as or name}.json"
        d.mkdir()
        cmd = [self.tool, case, d, e.TANKS[name][2]] if name in e.TANKS else [self.program, "run", case, "--out", d / "record.json"]
        r = subprocess.run([*map(str, cmd)], env={**os.environ, "CUDA_VISIBLE_DEVICES": "2", "RUN_LIST": str(self.tmp / "ran"), "PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, text=True)
        (d / "run.log").write_text(r.stdout + r.stderr)
        (d / "end.txt").write_text(f"exit {r.returncode}\n")
        return d / ("result.json" if name in e.TANKS else "record.json")

    def call(self, *a):
        return subprocess.run([sys.executable, str(HERE / "suction_evening.py"), *map(str, a)], env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, text=True, timeout=300)

    def rows(self):
        q = json.loads((self.out / "result.json").read_text())
        return q["film_runs"] | q["harm_runs"]

    def test_a_record_that_is_cut_short_is_no_whole_run_and_no_answer(self):
        names = ("thin_080_with", "roll_1mm_080_with", "tank_h40_order_1_with", "splash_4mm_with")
        records = [self.make(n) for n in names[:3]]
        d = self.out / names[3]
        d.mkdir()
        (d / "run.log").write_text("error: max |u| = 3 m/s: sound speed assumption broken\n")      # as if the option had broken it: an unreadable record says nothing
        (d / "leg.json").write_text(json.dumps({"exit": 1, "timed_out": False, "record_written": 1.0, "state": None, "card": "2", "loggers_ran": True}))
        records.append(d / "record.json")
        records[3].write_text("{}" + " " * 100)
        self.assertEqual([n in self.call("left", self.out, part).stdout.split() for n, part in zip(names, ("film", "film", "harm"))], [False] * 3)
        for p in records:
            p.write_text(p.read_text()[:60])
        records[1].write_text("[]")                                                           # whole JSON, but no record
        for n, part in zip(names, ("film", "film", "harm", "harm")):
            r = self.call("left", self.out, part)
            self.assertEqual((r.returncode, n in r.stdout.split()), (0, True), (n, r.stderr))
        r = self.call("judge", self.out)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        for n in names:
            self.assertEqual((self.rows()[n]["status"], "cannot be read" in self.rows()[n]["why"]), ("stopped", True), n)
        (d / "leg.json").write_text("{")
        self.assertIn(names[3], self.call("left", self.out, "harm").stdout.split())

    def test_an_unexpected_error_is_no_word_and_leaves_no_old_one(self):
        old = [self.out / "result.json", self.out / "table.md"]
        for p in old:
            p.write_text("the word of an earlier judge")
        self.meta(mode=e.MODE)                                                                # no revision in it
        self.assertEqual([self.call("judge", self.out).returncode, *(p.exists() for p in old)], [5, False, False])
        self.assertEqual([self.call("left", self.out, "harm").returncode, self.call("judge", self.tmp / "none").returncode], [5, 2])
        (self.out / "run.json").write_text("{")
        self.assertEqual(self.call("judge", self.out).returncode, 5)
        old[0].write_text("another series")
        self.meta(mode="film causes")
        self.assertEqual((self.call("judge", self.out).returncode, old[0].exists()), (2, True))      # its result is not ours to take away

    def test_a_run_with_the_option_is_not_one_without_it(self):
        pairs = (("thin_080_without", "thin_080_with"), ("thin_079_with", None), ("roll_2mm_080_with", "roll_2mm_080_without"), ("tank_h40_order_0_without", "tank_h40_order_0_with"),
                 ("tank_h40_order_1_with", "tank_h40_order_1_without"), ("tank_h40_order_2_with", None), ("tank_h40_order_2_without", None))
        for n, made_as in pairs:
            self.make(n, made_as)
        self.assertEqual(self.call("judge", self.out).returncode, 3)
        self.assertEqual([self.rows()[n]["status"] for n, _ in pairs], ["refused" if other else "done" for _, other in pairs])
        self.assertFalse(e.same_options({"cfl": 1}, {"cfl": 1, e.OPTION: True}) or e.same_options({"cfl": 1, e.OPTION: True}, {"cfl": 1}))


class Launcher(unittest.TestCase):
    stand_in = first.Launcher.stand_in

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.tmp = pathlib.Path(self.t.name).resolve()
        self.bin, self.log, self.ran, self.out = self.tmp / "bin", self.tmp / "gq.log", self.tmp / "ran", self.tmp / "out"
        self.bin.mkdir()
        self.log.touch()
        self.ran.touch()
        self.made = [self.stand_in("program", PROGRAM), self.stand_in("tool", first.TOOL), self.stand_in("tests", TESTS)]
        # Once for the name of the card; as a logger until it is ended.
        self.stand_in("nvidia-smi", f"""#!{sys.executable}
import sys, time
if "-l" not in sys.argv: print("NVIDIA RTX A2000 12GB"); sys.exit()
print("2026/12/20 12:00:00.000, " + ("4242" if any("compute-apps" in a for a in sys.argv) else "2, 1100, 6000, 60.0, 60, 100"), flush=True)
time.sleep(600)
""")
        self.stand_in("git", "#!/bin/bash\necho -n \"${GIT_SAYS:-}\"\n")
        self.stand_in("cargo", "#!/bin/bash\nexit 101\n")
        # Like gq run: hands a signal on to its command, gives the lease back when that has ended, and ends with its code.
        self.stand_in("gq", f"""#!{sys.executable}
import os, signal, subprocess, sys
def note(text): open({str(self.log)!r}, "a").write(text + "\\n")
note("lease " + " ".join(sys.argv[1:]))
if os.environ.get("GQ_FAILS"): note("given back"); sys.exit(int(os.environ["GQ_FAILS"]))
env = dict(os.environ)
if any(a.startswith("gpu.a2000") for a in sys.argv) and not os.environ.get("NO_LEASE"): env.update(GQ_LEASE="t", CUDA_VISIBLE_DEVICES=os.environ.get("GQ_CARD", "2"))
p = subprocess.Popen(sys.argv[sys.argv.index("--") + 1:], env=env)
for sig in (signal.SIGINT, signal.SIGTERM): signal.signal(sig, lambda n, _: p.send_signal(n))
rc = p.wait()
note("given back")
sys.exit(rc)
""")

    def env(self, **more):
        return {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}", "SMALL_SET_GQ": str(self.bin / "gq"), "RUN_LIST": str(self.ran), "PYTHONDONTWRITEBYTECODE": "1", **more}

    def start(self, *a, **more):
        return subprocess.run(["bash", str(LAUNCHER), *map(str, a)], env=self.env(**more), capture_output=True, text=True, timeout=600)

    def leases(self):
        """Leases of the two parts, and leases given back."""
        text = self.log.read_text()
        return text.count("-c gpu.a2000:1GB "), text.count("-c gpu.a2000 "), text.count("given back")

    def result(self):
        return json.loads((self.out / "result.json").read_text())

    def test_dry_run_prints_everything_and_writes_nothing(self):
        before = sorted(self.tmp.rglob("*"))
        r = self.start("--dry-run", self.out)
        self.assertEqual((r.returncode, sorted(self.tmp.rglob("*")), self.log.read_text()), (0, before, ""), r.stderr)
        for text, n in (("cargo build --release --locked", 2), ("cargo test --features gpu", 1), ("gq run -c gpu.a2000:1GB -e 15m", 1), ("gq run -c gpu.a2000 -e 45m", 1), (f"timeout -k 60 {e.limit('film')} bash", 1), (f"timeout -k 60 {e.limit('harm')} bash", 1),
                        ("CUDA_VISIBLE_DEVICES= ", 19), (f"{e.TELLS_REVISION} --exact --nocapture", 1), ("--check", 6), ("run.log 2>&1", 24), ("gpu_tests.log 2>&1", 1), ("--resume", 2), ("state_with.bin --allow-other-revision", 1), ("suction_evening.py judge", 1)):
            self.assertEqual(r.stdout.count(text), n, text)

    @unittest.skipUnless(STATE.is_file(), f"the start state {STATE} is absent")
    def test_kept_from_the_call_to_the_word(self):
        r = self.start(self.out, *self.made, GQ_CARD="4", CRASHES="splash_4mm_with")          # a crash is no answer
        self.assertEqual((r.returncode, self.result()["word"], self.leases()), (3, "cannot be told", (1, 1, 2)), r.stdout + r.stderr)
        self.assertEqual(self.ran.read_text().split(), ["gpu_tests", *e.RUNS["film"], *e.LEGS])      # the tool writes no list
        r = self.start("--go-on", self.out)                                                   # only that run is made again
        q = self.result()
        self.assertEqual((r.returncode, q["word"], q["why"], self.leases(), self.ran.read_text().split()[-1]), (0, "kept", [], (1, 2, 3), "splash_4mm_with"), r.stdout + r.stderr)
        self.assertTrue((self.out / "splash_4mm_with.cut_off_1").is_dir())
        self.assertEqual({v["status"] for v in (*q["film_runs"].values(), *q["harm_runs"].values())}, {"done"})
        self.assertEqual({v for n, v in q["film"]["ratios"].items()}, {None})
        self.assertEqual({n for n, p in q["pictures"].items() if not str(p).endswith("slices.png")}, set(), q["pictures"])
        self.assertIn("**Word by RULES.md: kept**", (self.out / "table.md").read_text())
        self.assertEqual(json.loads((self.out / "roll_1mm_080_with/record.json").read_text())["couette"]["film"]["last_layer"][0], [0.0, -0.09, 0.1])
        r = self.start("--go-on", self.out)                                                   # nothing is left: no lease, the same word
        self.assertEqual((r.returncode, self.leases()), (0, (1, 2, 3)), r.stdout + r.stderr)
        self.assertEqual(self.start(self.out, *self.made).returncode, 2)                      # never over an earlier result

    @unittest.skipUnless(STATE.is_file(), f"the start state {STATE} is absent")
    def test_harm(self):
        r = self.start(self.out, *self.made, CFG=json.dumps({"splash_4mm_with": {"scatter": 140.0}}), BREAKS="jet_032_with")
        q = self.result()
        self.assertEqual((r.returncode, q["word"], len(q["why"])), (1, "rejected", 2), r.stdout + r.stderr)
        self.assertIn("jet_032_with: the program stopped it", q["why"][0])
        self.assertIn("splash_4mm sump_scatter_pa", q["why"][1])

    @unittest.skipUnless(STATE.is_file(), f"the start state {STATE} is absent")
    def test_a_film_that_comes_off_too_early_ends_it(self):
        r = self.start(self.out, *self.made, FACTOR="1.4")
        self.assertEqual((r.returncode, self.result()["word"], self.leases(), self.ran.read_text().split()), (1, "rejected", (1, 0, 1), ["gpu_tests", *e.RUNS["film"]]), r.stdout + r.stderr)
        self.assertIn("part harm: nothing to run", r.stdout)

    @unittest.skipUnless(STATE.is_file(), f"the start state {STATE} is absent")
    def test_a_failed_gpu_test_spends_no_more_of_the_card(self):
        r = self.start(self.out, *self.made, TEST_FAILS=e.OWN_TESTS[1])
        self.assertEqual((r.returncode, self.result()["word"], self.leases(), self.ran.read_text().split()), (3, "cannot be told", (1, 0, 1), ["gpu_tests"]), r.stdout + r.stderr)
        self.assertIn(e.OWN_TESTS[1], self.result()["why"][0])
        self.assertIn("part harm: nothing to run", r.stdout)
        r = self.start("--go-on", self.out, TEST_FAILS=e.OWN_TESTS[0])                       # again, and still not
        self.assertEqual((r.returncode, self.leases(), self.ran.read_text().split()), (3, (2, 0, 2), ["gpu_tests"] * 2), r.stdout + r.stderr)
        r = self.start("--go-on", self.out, FACTOR="1.4")                                     # they pass now, and the film runs follow in the same lease
        self.assertEqual((r.returncode, self.result()["word"], self.leases(), self.ran.read_text().split()), (1, "rejected", (3, 0, 3), ["gpu_tests"] * 3 + e.RUNS["film"]), r.stdout + r.stderr)
        for k, n in ((1, 1), (2, 0)):                                                         # what failed is kept
            self.assertIn(e.OWN_TESTS[n] + " ... FAILED", (self.out / f"gpu_tests.failed_{k}.log").read_text())

    @unittest.skipUnless(STATE.is_file(), f"the start state {STATE} is absent")
    def test_a_step_that_fails_gives_no_word(self):
        for code, shown in ((1, 5), (3, 5), (124, 124)):                                      # 1 and 3 are words; a lease or a build has none to say
            self.out = self.tmp / f"out{code}"
            r = self.start(self.out, *self.made, GQ_FAILS=str(code))
            self.assertEqual((r.returncode, self.result()["word"]), (shown, "cannot be told"), r.stdout + r.stderr)
            self.assertEqual(self.start(self.tmp / "built", GQ_FAILS=str(code)).returncode, shown)
        meta = json.loads((self.out / "run.json").read_text())
        (self.out / "run.json").write_text(json.dumps({k: v for k, v in meta.items() if k != "revision"}))
        r = self.start("--go-on", self.out)
        self.assertEqual(r.returncode, 5, r.stdout + r.stderr)

    @unittest.skipUnless(STATE.is_file(), f"the start state {STATE} is absent")
    def test_signals(self):
        with open(self.tmp / "launcher.log", "w") as log:
            p = subprocess.Popen(["bash", str(LAUNCHER), str(self.out), *map(str, self.made)], env=self.env(HANGS="roll_2mm_079_with"), stdout=log, stderr=log)
            while "roll_2mm_079_with" not in self.ran.read_text() and p.poll() is None:
                time.sleep(0.05)
            r = self.start("--go-on", self.out)                                               # while the first still works: no second run beside it
            self.assertEqual((r.returncode, "another launcher works" in (self.out / "card_film.log").read_text()), (7, True), r.stdout + r.stderr)
            p.send_signal(signal.SIGTERM)
            self.assertEqual(p.wait(60), 143)
        self.assertEqual(self.leases(), (2, 0, 2))
        self.assertFalse((self.out / "roll_2mm_079_with/end.txt").exists())
        r = self.start("--go-on", self.out, FACTOR="1.2")
        ran = self.ran.read_text().split()
        self.assertEqual((r.returncode, self.result()["word"], ran.count("gpu_tests"), ran.count("thin_080_with"), ran.count("roll_2mm_079_with")), (1, "rejected", 1, 1, 2), r.stdout + r.stderr)

    @unittest.skipUnless(STATE.is_file(), f"the start state {STATE} is absent")
    def test_refusals(self):
        other = self.tmp / "other"
        other.mkdir()
        (other / "run.json").write_text(json.dumps({"mode": "film causes"}))
        calls = ((), ("--go-on", self.out), ("--go-on", self.out, *self.made), ("--go-on", other), (other, *self.made), (self.out, self.made[0]), (e.run.ROOT / "out_of_place", *self.made), (self.out, self.tmp / "none", *self.made[1:]))
        self.assertEqual([self.start(*a).returncode for a in calls], [2, 2, 2, 2, 2, 2, 2, 4])
        self.assertEqual((self.start(self.out, GIT_SAYS=" M x").returncode, self.start(self.out).returncode, self.out.exists()), (4, 101, False))      # local changes; a build that fails
        for k, (more, why) in enumerate((({"REFUSES": "roll_1mm_081_with"}, "refuses roll_1mm_081_with"), ({"PROGRAM_REV": "b" * 40}, "different revisions"), ({"TESTS_REV": "b" * 40}, "different revisions"), ({"TESTS_REV": "?"}, "does not tell its revision"))):
            r = self.start(self.tmp / f"bad{k}", *self.made, **more)
            self.assertEqual((r.returncode, why in r.stderr, self.leases()[:2]), (4, True, (0, 0)), r.stdout + r.stderr)
        for k, (more, why) in enumerate((({"NO_LEASE": "1"}, "no gq lease"), ({"GQ_CARD": "0"}, "only GPU 2 or 4"))):
            r = self.start(self.tmp / f"card{k}", *self.made, **more)
            self.assertEqual((r.returncode, why in (self.tmp / f"card{k}/card_film.log").read_text(), self.ran.read_text()), (7, True, ""), r.stdout + r.stderr)
        case = self.tmp / "card0/cases/mixed_2mm_with.json"
        case.write_text(case.read_text() + " ")                                               # a case that changed since prepare
        self.assertEqual(self.start("--go-on", self.tmp / "card0").returncode, 4)


if __name__ == "__main__":
    unittest.main()
