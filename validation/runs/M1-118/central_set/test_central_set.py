#!/usr/bin/env python3
"""Host tests of the series central_set (M1-118): case files, the words of RULES.md, and the launcher from call to word with stand-ins for gq, card and
program. MADE-UP records. The test named FinishedProgram asks the real program, without a card, and is skipped where the data folder is absent.
LLM-built (R26/A79), not expert-reviewed. usage: python3 test_central_set.py"""
import contextlib, copy, errno, io, json, math, os, pathlib, shutil, signal, struct, subprocess, sys, tempfile, time, unittest, unittest.mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2] / "metrics/small_set")]
import central_set as c
import test_small_set as t

LAUNCHER = HERE / "run_central_set.sh"
FIRST = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-118/central_viscosity/run1")
REV = "2ca19a5dcc728768ce3f832c75f10c928419ae7c"                                             # that of the first check: the note on the solver asks git about it
BASE = {n: r.case for n, r in c.RUNS.items()} | {n: q[0] for n, q in c.check_central.RUNS.items()}
BLOWN = "step 5, t = 0.1 s: max |u| = 3.1 m/s exceeds 0.3 c0 = 3 m/s at step 5: sound speed assumption broken"
FILM_STOP = {"film_thin": (1.106, 0.792), "film_roll": (0.771, 0.430)}                       # as recorded: end and first oil off, s


# ---- a made-up program

def asked(case):
    """What the real one says about options before it wants a card."""
    w = c.inner(case)["wcsph"]
    if w.get("viscosity_form") == "monaghan_central":
        if w.get("wall_map_half"):
            return "wall_map_half is not for viscosity_form monaghan_central"
        if w["viscous_cfl"] > 0.05:
            return "viscous_cfl must be at most 0.05"
    return 'DriverError(CUDA_ERROR_NO_DEVICE, "no CUDA-capable device is detected")'


def program(argv, q=None, live=True):
    """That of the small set under the names of these runs. q, or CHANGES from outside: what goes differently, per run."""
    path = pathlib.Path(argv[1])
    if path.parent.name == "asked":
        print("error: " + (asked(json.loads(path.read_text())) if path.stem[:-2] != os.environ.get("REFUSES") else "unknown option"), file=sys.stderr)
        return 1
    name, entries = path.stem, json.loads((path.parent / "entries.json").read_text())
    base, q = BASE[name], dict(json.loads(os.environ.get("CHANGES", "{}")).get(name, {}) if q is None else q)
    on_card = "--out" in argv
    if on_card and "RUN_LIST" in os.environ:
        with open(os.environ["RUN_LIST"], "a") as f:
            f.write(name + "\n")
    if on_card and "crash" in q:
        print("CUDA_ERROR_OUT_OF_MEMORY")
        return q["crash"]
    if base in FILM_STOP and "film_stop" not in q and "to_the_end" not in q:
        q["film_stop"] = FILM_STOP[base]
    s = t.run.load_set()
    s["cases"][base] = entries[name]
    with tempfile.TemporaryDirectory() as d, unittest.mock.patch.object(t.run, "load_set", lambda: s):
        as_base = pathlib.Path(d) / f"{base}.json"
        shutil.copy(path, as_base)
        code = t.program([argv[0], str(as_base), *argv[2:]], {"live": live, "revision": os.environ.get("REV", REV), base: q})
    out = pathlib.Path(argv[argv.index("--out") + 1]) if on_card else None
    if not on_card or not out.exists():
        return code
    rec, block = json.loads(out.read_text()), entries[name]["block"]
    case = c.inner(json.loads(path.read_text()))
    if base == "couette_050":
        exact = 0.0016755
        rec[block] |= {"params": case["wcsph"], "torque": {"inner_relative_error": -0.009, "outer_per_length_n": exact, "outer_over_inner": -1.0, "analytic_magnitude_n": exact}, "profile": [{"radius_m": 0.012, "error_over_omega_r1": 0.0197}]}
    if base == "fall_4mm":                                                                   # that of the small set saves at fewer times than the case asks for; see quick_fall
        rec["case"]["state_times_s"] = case["state_times_s"]
        rec["made_up_fall"] = {"folded_excess_points": q.get("excess", 1.0), "clumps_pct": 1.0, "deepest_oil_in_wall_spacings": -0.5}
    if "film_stop" in q:
        at, off = q["film_stop"]
        rec[block]["simulated_time_s"] = at
        rec[block]["film"] |= {"stopped": q.get("why", BLOWN), "thrown_off": {"particles_ever": 101, "first_time_s": off}}
        code = 1
    if case["wcsph"].get("viscosity_form") == "monaghan_central":
        rec[block].setdefault("wall_map", {})["central_viscosity"] = {"viscosity_form": "monaghan_central", "bytes": 7}
    out.write_text(json.dumps(rec))
    return code


def quick_fall(record_path, spec):
    """In place of judges.fall, which compiles its tool anew at every call. test_small_set.py tests that one."""
    return json.loads(record_path.read_text())["made_up_fall"]


# The launcher calls python3: central_set.py itself, with quick_fall. JUDGE_ENDS: the judge ends at once with this code and writes nothing.
PYTHON = """
import os
if sys.argv[1:2] and sys.argv[1].endswith("/central_set.py"):
    if "JUDGE_ENDS" in os.environ and sys.argv[2] == "judge": sys.exit(int(os.environ["JUDGE_ENDS"]))
    import test_central_set as q
    q.c.judges.fall = q.quick_fall
    sys.exit(q.c.main(sys.argv[2:]))
os.execv(sys.executable, [sys.executable, *sys.argv[1:]])
"""
SMI = """
import os, sys, time
a = " ".join(sys.argv)
if "--query-gpu=name" in a: print(os.environ.get("SMI_NAME", "NVIDIA RTX A2000 12GB"))
else:
    print("2026/12/20 07:00:00.1, 77", flush=True)
    time.sleep(600)
"""
GQ = """
import os, pathlib, subprocess, sys
log = pathlib.Path(os.environ["GQ_LOG"])
say = lambda text: open(log, "a").write(text + "\\n")
say(" ".join(sys.argv[1:]))
cmd = sys.argv[sys.argv.index("--") + 1:]
part = cmd[-1]
if part == os.environ.get("GQ_FAILS"): sys.exit(int(os.environ.get("GQ_CODE", "1")))
if not os.environ.get("NO_LEASE"): os.environ.update(GQ_LEASE="t", CUDA_VISIBLE_DEVICES=os.environ.get("GQ_CARD", "2"))
import signal
p = subprocess.Popen(cmd)
signal.signal(signal.SIGTERM, lambda *_: p.terminate())
code = p.wait()
say(f"lease {part} back")
sys.exit(code if code >= 0 else 128 - code)
"""


class Stage(unittest.TestCase):
    """A made-up first check, stand-ins, and one whole series by the launcher. The other classes change copies of it."""
    stage = None

    @classmethod
    def setUpClass(cls):
        if Stage.stage is None:
            Stage.stage = True
            Stage.holder = tempfile.TemporaryDirectory()
            unittest.addModuleCleanup(Stage.holder.cleanup)
            Stage.tmp = pathlib.Path(Stage.holder.name).resolve()
            Stage.bin = Stage.tmp / "bin"
            Stage.bin.mkdir()
            cls.tool("nvidia-smi", SMI)
            cls.tool("gq", GQ)
            cls.tool("python3", PYTHON)
            Stage.first = cls.first_check()
            Stage.done = Stage.tmp / "done"
            Stage.whole = cls.launch(Stage.done, Stage.first)

    @classmethod
    def tool(cls, name, text):
        p = cls.bin / name
        p.write_text(f"#!{sys.executable}\nimport sys\nsys.path.insert(0, {str(HERE)!r})\n{text}")
        p.chmod(0o755)
        return p

    @classmethod
    def env(cls, **more):
        return {**os.environ, "PATH": f"{cls.bin}:{os.environ['PATH']}", "SMALL_SET_GQ": str(cls.bin / "gq"), "GQ_LOG": str(cls.tmp / "gq.log"), "RUN_LIST": str(cls.tmp / "ran"), "PYTHONDONTWRITEBYTECODE": "1", **more}

    @classmethod
    def launch(cls, *a, **more):
        return subprocess.run(["bash", str(LAUNCHER), *map(str, a)], env=cls.env(**more), capture_output=True, text=True, timeout=600)

    @classmethod
    def first_check(cls):
        out, k = cls.tmp / "first", c.check_central
        p = out / "build/head/target/release/particlesimulation"
        p.parent.mkdir(parents=True)
        shutil.copy(cls.tool("program", "import test_central_set\nsys.exit(test_central_set.program(sys.argv[1:]))\n"), p)
        (out / "cases").mkdir()
        cases, s = k.make(out / "cases")
        for n, v in cases.items():
            k.path(out, n).write_text(json.dumps(v))
        (out / "cases/entries.json").write_text(json.dumps(s["cases"]))
        (out / "run.json").write_text(json.dumps({"revision": REV, "program_sha256": c.run.sha256(p), "case_sha256": {n: c.run.sha256(k.path(out, n)) for n in cases}}))
        with unittest.mock.patch.dict(os.environ, cls.env(RUN_LIST="/dev/null")), contextlib.redirect_stdout(io.StringIO()):
            for n in ("couette_050", "splash_locked", "splash_central"):
                c.run.run_leg(s, n, p, k.path(out, n), out / n, "2", save=s["cases"][n].get("save_every_s"))
                k.read(s, out, n, json.loads((out / "run.json").read_text()))                # as judged once
        return out

    @classmethod
    def copy(cls, name):
        """A copy of the whole series under another path, as if it had been made there."""
        to = cls.tmp / name
        shutil.copytree(cls.done, to)
        for p in to.glob("*/leg.json"):
            p.write_text(p.read_text().replace(str(cls.done) + "/", str(to) + "/"))
        return to

    @staticmethod
    def remake(out, name, **q):
        """One run again, with other figures."""
        d, leg = out / name, json.loads((out / name / "leg.json").read_text())
        shutil.rmtree(d)
        (d / "states").mkdir(parents=True)
        with contextlib.redirect_stdout(io.StringIO()) as said, unittest.mock.patch.dict(os.environ, {"CUDA_VISIBLE_DEVICES": "2"}):
            os.environ.pop("RUN_LIST", None)
            code = program(leg["command"][1:], q, live=False)
        for p in d.glob("record.state_*.bin"):
            os.link(p, d / "states" / p.name)
        rec = d / "record.json"
        (d / "run.log").write_text(said.getvalue())
        (d / "apps.csv").write_text("x, 77\nx, 78\n")                                         # another process on the card is allowed
        (d / "smi.csv").write_text("")
        (d / "leg.json").write_text(json.dumps(leg | {"exit": code, "record_written": rec.stat().st_mtime if rec.exists() else None}))


def edit(path, f):
    q = json.loads(path.read_text())
    f(q)
    path.write_text(json.dumps(q))


class Cases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as d:
            cls.cases, cls.s = c.make(pathlib.Path(d) / "x")
            cls.base = {n: json.loads(p.read_text()) for n, p in c.run.write_cases(c.run.load_set(), c.CASES, pathlib.Path(d) / "y").items()}

    def test_only_the_named_values_differ(self):
        self.assertEqual(len(self.cases), 36)
        for name, r in c.RUNS.items():
            a, b = copy.deepcopy(self.cases[name]), self.base[r.case]
            if r.form:
                w, was = c.inner(a)["wcsph"], c.inner(b)["wcsph"]
                self.assertEqual({k: w[k] for k in c.FORM}, {"viscosity_form": "monaghan_central", "viscous_cfl": 0.05})
                for k in c.FORM:
                    w.pop(k) if k not in was else w.update({k: was[k]})
            self.assertEqual(a, b, name)
            self.assertIs(c.inner(b)["wcsph"]["exact_wall_map"], True, name)
            self.assertFalse(c.inner(b)["wcsph"].get("wall_map_half"), name)

    def test_limits_and_counts_are_those_of_the_set(self):
        s = c.run.load_set()
        for name, r in c.RUNS.items():
            a, b = self.s["cases"][name], s["cases"][r.case]
            self.assertEqual(({k: v for k, v in a.items() if k not in ("steps", "time_limit_s")}), {k: v for k, v in b.items() if k not in ("steps", "time_limit_s", "frames")}, name)
            self.assertEqual(a["steps"], 88889 if name == "film_roll_with" else b["steps"], name)

    def test_every_case_is_planned_or_named_as_left_out(self):
        rules, every = (HERE / "RULES.md").read_text(), c.run.load_set()["cases"]
        left_out = rules.split("### Left out")[1].split("## Orders")[0]
        self.assertEqual({n for n in every if f"`{n}`" in left_out}, {*every} - {*c.CASES} - {"couette_050"})

    def test_plan(self):
        count = lambda case, form: sum(r.case == case and r.form == form for r in c.RUNS.values())
        self.assertEqual({n: (count(n, False), count(n, True)) for n in c.CASES}, {n: (1, 1) for n in c.CASES} | {"splash_4mm": (6, 6), "rest_edges_4mm": (4, 4)})
        for part in c.ESTIMATE:
            names = [n for n, r in c.RUNS.items() if r.part == part]
            alone = sum(c.SECONDS[c.RUNS[n].case] for n in names)
            self.assertLess(alone, 60 * int(c.ESTIMATE[part][:-1]))
            self.assertLessEqual(int(c.ESTIMATE[part][:-1]), 60)
            self.assertGreater(c.lease(part)[1], sum(c.time_limit(c.RUNS[n]) for n in names))


def value_at(limit, side):
    """A value that just meets (+1) or just misses (-1) a limit; for a range at both ends."""
    (kind, v), = limit.items()
    if kind == "equals":
        return [v] if side > 0 else [not v]
    if kind == "range":
        return [v[0], v[1]] if side > 0 else [v[0] * 0.999, v[1] * 1.001]
    return [v * 0.999 if kind == "below" else v] if side > 0 else [v if kind == "below" else v + max(abs(v), 1) * 0.001]


def rows(case, change=lambda name, r: {}, **more):
    """Made-up runs of a case in which every check is met, apart from what change gives."""
    out = {}
    checks = SET["cases"][case]["checks"]
    for n, r in c.RUNS.items():
        if r.case == case:
            w = {"viscosity_form": "monaghan_central", "viscous_cfl": 0.05} if r.form else {"viscosity_form": "morris", "viscous_cfl": 0.125}
            values = {k: value_at(v["limit"], 1)[0] for k, v in checks.items()}
            if case == "splash_4mm":
                values["torque_nm"] = 0.145 + 0.001 * (r.seed % 2)
            out[n] = {"status": "done", "why": "", "values": values | change(n, r), "case_in_the_record": {"spacing_m": 1, "wcsph": {"cfl": 0.25, **w}}}
    return out | more


SET, TANK = c.run.load_set(), c.orders_of_the_tank()
ENTRIES = {"cases": {n: SET["cases"][r.case] for n, r in c.RUNS.items()}}


class Words(unittest.TestCase):
    def word(self, case, rows):
        return c.judge_case(ENTRIES, case, rows, TANK)

    def test_each_limit_from_both_sides(self):
        for case in c.CASES:
            self.assertEqual(self.word(case, rows(case))["word"], "ready", case)
            for check, q in SET["cases"][case]["checks"].items():
                special = case == "tank_h40" and check in TANK
                for good in value_at(q["limit"], 1):
                    a = self.word(case, rows(case, lambda n, r: {check: good} if r.form else {}))
                    self.assertEqual(a["checks"][check]["word"], "ready", (case, check, good))
                for bad in value_at(q["limit"], -1):
                    both, only_with, only_without = (self.word(case, rows(case, lambda n, r: {check: bad} if on(r.form) else {}))["checks"][check]["word"] for on in (lambda f: True, lambda f: f, lambda f: not f))
                    self.assertEqual((both, only_with, only_without), ("ready", ("ready" if check == "fastest_mm_s" else "cannot be told") if special else "not ready", "ready"), (case, check, bad))
                a = self.word(case, rows(case, lambda n, r: {check: None} if r.form else {}))
                self.assertEqual(a["word"], "cannot be told", (case, check))

    def test_a_known_miss(self):
        w = lambda check, a, b, case="film_roll": c.one_pair(case, check, SET["cases"][case]["checks"][check]["limit"], a, b, TANK)[0]
        self.assertEqual([w("torque_error_pct", 20, b) for b in (19, 20, 20.1)], ["ready", "ready", "cannot be told"])
        self.assertEqual([w("rising_over_falling", a, b) for a, b in ((1.0, 1.0), (1.0, 1.46), (1.0, 1.47))], ["ready", "ready", "cannot be told"])      # below by 0.107, above by as much and more

    def test_the_tank(self):
        pressure = lambda a, b: c.one_pair("tank_h40", "worst_pressure_error_pct", {"at_most": 2}, a, b, TANK)[0]
        wide = max(TANK["worst_pressure_error_pct"]) - min(TANK["worst_pressure_error_pct"])
        self.assertAlmostEqual(wide, 0.43, 2)
        self.assertEqual([pressure(1.9, b) for b in (2.0, 2.001, 1.9 + wide - 1e-6, 1.9 + wide + 1e-6)], ["ready", "cannot be told", "cannot be told", "not ready"])
        self.assertEqual([pressure(2.1, b) for b in (2.05, 2.1 + wide - 1e-6, 2.1 + wide + 1e-6)], ["ready", "ready", "not ready"])
        speed = lambda b: c.one_pair("tank_h40", "fastest_mm_s", {"at_most": 9.9}, 40.0, b, TANK)[0]
        self.assertEqual([speed(b) for b in (5, 9.9, 10, 315.8, 315.9, 9999)], ["ready", "ready", "ready", "ready", "cannot be told", "cannot be told"])
        self.assertEqual({k: len(v) for k, v in TANK.items()}, {"worst_pressure_error_pct": 8, "fastest_mm_s": 8})
        self.assertEqual([round(f(TANK["fastest_mm_s"]), 1) for f in (min, max)], [30.9, 315.8])       # as RULES.md says

    def test_several_orders(self):
        w = lambda a, b, limit={"below": 100}: c.several(limit, a, b)[0]
        inf = math.inf
        for a, b, want in (([90] * 4, [99] * 4, "ready"), ([101] * 4, [99] * 4, "ready"), ([90] * 4, [89, 99, 101, 101], "cannot be told"), ([90] * 4, [89, 101, 101, 101], "not ready"), ([90] * 4, [91, 91, 91, 101], "not ready"), ([90] * 6, [89] * 3 + [101] * 3, "cannot be told"),
                           ([90] * 6, [89] * 2 + [101] * 4, "not ready"), ([101, 90, 90, 90], [102] * 4, "not ready"), ([103, 90, 90, 90], [102] * 4, "ready"), ([102, 90, 90, 90], [102] * 4, "ready"), ([90] * 4, [inf, 90, 90, 90], "cannot be told"),
                           ([90] * 4, [inf] * 4, "not ready"), ([inf] * 4, [inf] * 4, "ready"), ([inf] * 4, [90] * 4, "ready"), ([90, 90, 90, None], [90] * 4, "cannot be told")):
            self.assertEqual(w(a, b), want, (a, b))
        self.assertEqual(w([0.15] * 4, [0.21] * 4, {"range": [0.1, 0.2]}), "not ready")

    def test_the_torque_of_the_splash(self):
        low = [0.1413, 0.1447, 0.1414, 0.1445, 0.1413, 0.1446]
        at = lambda pct, spread=1.0: c.rise(low, [c.statistics.fmean(low) * (1 + pct / 100) + spread * (v - c.statistics.fmean(low)) for v in low])
        half = at(0)["high_pct"]
        self.assertAlmostEqual(half, 1.6, 0)
        for pct, word, why in ((0, "ready", "no rise"), (half - 0.01, "ready", "no rise"), (half + 0.01, "ready", "missing moment"), (7.6 + half - 0.01, "ready", "missing moment"), (7.6 + half + 0.01, "cannot be told", "larger"),
                               (11.8, "cannot be told", "larger"), (-half + 0.01, "ready", "no rise"), (-half - 0.01, "cannot be told", "a fall")):
            q = at(pct)
            self.assertEqual((q["word"], why in q["why"], round(q["change_pct"], 6)), (word, True, round(pct, 6)), (pct, q["why"]))
        self.assertEqual(c.rise([1.0] * 6, [1.0] * 6)["word"], "ready")
        self.assertEqual(c.rise([1.0] * 6, [1.1] * 6)["word"], "cannot be told")
        self.assertEqual([c.rise(low, [*low[:5], v])["word"] for v in (None, math.inf)], ["cannot be told"] * 2)
        with contextlib.suppress(ImportError):
            from scipy import stats
            for df, v in c.T95.items():
                self.assertAlmostEqual(v, stats.t.ppf(0.975, df), 3)
            b = [0.1618, 0.158, 0.160, 0.159, 0.161, 0.162]
            q, r = c.rise(low, b), stats.ttest_ind(b, low, equal_var=False).confidence_interval()
            self.assertLess(abs(q["low_pct"] - 100 * r.low / c.statistics.fmean(low)), 0.1)   # the table rounds the degrees of freedom down

    def test_the_torque_decides_the_splash(self):
        up = lambda by: self.word("splash_4mm", rows("splash_4mm", lambda n, r: {"torque_nm": (0.145 + 0.001 * (r.seed % 2)) * (by if r.form else 1)}))
        self.assertEqual([up(by)["word"] for by in (1.0, 1.05, 1.118, 0.9, 1.6)], ["ready", "ready", "cannot be told", "cannot be told", "not ready"])      # the last breaks the limit of the case

    def test_runs_that_stop(self):
        stop = lambda at=1.0, off=0.7, reason="sound speed assumption broken": {"status": "stopped", "why": "x", "reason": reason, "at_s": at, "first_off_s": off, "values": {}}
        def word(case, a=None, b=None, change=lambda n, r: {}):
            return self.word(case, rows(case, change) | ({f"{case}_without": a} if a else {}) | ({f"{case}_with": b} if b else {}))["word"]
        bad = lambda n, r: {"lost": 1} if r.form else {}
        for case in ("film_thin", "rest_4mm", "fall_4mm"):
            self.assertEqual(word(case, b=stop()), "not ready", case)
            self.assertEqual(word(case, a=stop()), "ready", case)
        self.assertEqual(word("film_thin", a=stop(), change=bad), "cannot be told")
        self.assertEqual(word("rest_4mm", stop(), stop()), "cannot be told")
        for case in c.FILMS:
            for b, want in ((stop(), c.NO_ANSWER), (stop(1 / 1.12 + 1e-6, 0.7 / 1.12 + 1e-6), c.NO_ANSWER), (stop(1 / 1.12 - 1e-6), "not ready"), (stop(1.0, 0.7 / 1.12 - 1e-6), "not ready"), (stop(1.3, 1.2), c.NO_ANSWER),
                            (stop(reason="became non-finite"), "cannot be told"), (stop(off=None), "cannot be told"), (stop(0.5, reason="became non-finite"), "not ready")):
                self.assertEqual(word(case, stop(), b), want, (case, b))
        one = rows("splash_4mm", splash_4mm_with_3=stop())
        a = self.word("splash_4mm", one)
        self.assertEqual((a["word"], a["torque_change"]["word"]), ("cannot be told", "cannot be told"))
        self.assertEqual(self.word("rest_edges_4mm", rows("rest_edges_4mm", **{n: stop() for n, r in c.RUNS.items() if r.case == "rest_edges_4mm" and r.form}))["word"], "not ready")

    def test_a_lost_run_gives_no_word(self):
        for case in c.CASES:
            for n in rows(case):
                for status in ("missing", "broken"):
                    self.assertIsNone(self.word(case, rows(case, **{n: {"status": status, "why": "x", "values": {}}}))["word"], n)

    def test_the_records_of_a_pair_differ_in_the_form_only(self):
        for change in (lambda q: q["wcsph"].update(cfl=0.2), lambda q: q.update(spacing_m=2), lambda q: q["wcsph"].update(viscosity_form="morris"), lambda q: q["wcsph"].update(more=1)):
            for case in ("rest_4mm", "splash_4mm"):
                r = rows(case)
                change(r[[n for n in r if c.RUNS[n].form][-1]]["case_in_the_record"])
                self.assertIsNone(self.word(case, r)["word"])

    def test_the_word_for_all(self):
        q = lambda *words: c.answer([{"case": str(k), "word": w, "why": ["x"]} for k, w in enumerate(words)])
        for words, want in ((("ready", "ready"), "ready"), (("ready", c.NO_ANSWER), "ready"), ((c.NO_ANSWER, "cannot be told"), "cannot be told"), (("cannot be told", "not ready"), "not ready"), (("not ready", None), None)):
            self.assertEqual(q(*words)["word"], want)
        self.assertEqual(q("ready", c.NO_ANSWER)["without_an_answer"], ["1"])
        self.assertEqual((len({*c.WORDS.values(), c.NO_WORD, c.FAILED, 1, 2, 4, 7}), c.WORDS), (9, {"ready": 0, "not ready": 10, "cannot be told": 11}))


class Records(Stage):
    """From the files of the runs to the word."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        quick = unittest.mock.patch.object(c.judges, "fall", quick_fall)
        quick.start()
        cls.addClassCleanup(quick.stop)
        cls.out = cls.copy("records")
        cls.meta, cls.s = c.opened(cls.out), c.load(cls.out)

    def case(self, case, **changes):
        """Word of a case after the runs named in changes went another way; then all is as before."""
        for n, q in changes.items():
            q(self.out / n) if callable(q) else self.remake(self.out, n, **q)
        try:
            return c.judge_case(self.s, case, {n: c.read(self.s, self.out, n, self.meta) for n, r in c.RUNS.items() if r.case == case}, TANK)
        finally:
            for n in changes:
                shutil.rmtree(self.out / n, ignore_errors=True)
                shutil.copytree(self.done / n, self.out / n)
                leg = self.out / n / "leg.json"
                leg.write_text(leg.read_text().replace(str(self.done) + "/", str(self.out) + "/"))

    def test_figures_reach_their_check(self):
        for case, check, good, bad in (("rest_4mm", "sump_scatter_pa", {"scatter": 99.0}, {"scatter": 101.0}), ("rest_4mm", "program_checks", {}, {"accept": False}), ("ring_2mm", "drag_D_14ms", {"D": 0.76}, {"D": 0.74}),
                                       ("ring_2mm", "drag_D_14ms", {"D": 1.24}, {"D": 1.26}), ("two_rollers", "torque_difference_pct", {"second": 1.019}, {"second": 1.021}), ("blob_flight", "worst_place_off_spacings", {"stray": 0.99}, {"stray": 1.01}),
                                       ("fall_4mm", "folded_excess_points", {"excess": 2.95}, {"excess": 3.05}), ("film_roll", "torque_error_pct", {"torque": 0.0999, "to_the_end": 1}, {"torque": 0.1001, "to_the_end": 1, "exit": 1})):
            without = {f"{case}_without": {"to_the_end": 1}} if case in c.FILMS else {}
            for q, want in ((good, "ready"), (bad, "not ready")):
                a = self.case(case, **{f"{case}_with": q}, **without)
                self.assertEqual((a["word"], a["checks"].get(check, {}).get("word")), (want, want), (case, q, a["why"]))
        a = self.case("tank_h40", tank_h40_with={"fastest": 0.4})
        self.assertEqual((a["word"], a["checks"]["fastest_mm_s"]["with"]), ("cannot be told", [400.0]))
        a = self.case("rest_edges_4mm", **{n: {"scatter": 101.0} for n in ("rest_edges_4mm_with", "rest_edges_4mm_with_1", "rest_edges_4mm_with_2")})
        self.assertEqual((a["word"], a["checks"]["sump_scatter_pa"]["with"][3] < 100), ("not ready", True))

    def test_the_torque_of_the_splash(self):
        a = self.case("splash_4mm", **{f"splash_4mm_{w}_{k}": {"torque": (0.1413 + 0.0033 * (k % 2)) * (1.118 if w == "with" else 1)} for w in ("with", "without") for k in range(1, 7)})
        self.assertEqual((a["word"], round(a["torque_change"]["change_pct"], 1)), ("cannot be told", 11.8))

    def test_a_film_that_stops(self):
        for q, want in (({"film_stop": (1.106, 0.792)}, c.NO_ANSWER), ({"film_stop": (0.98, 0.792)}, "not ready"), ({"film_stop": (1.106, 0.70)}, "not ready"), ({"film_stop": (1.0, 0.72)}, c.NO_ANSWER), ({"film_stop": (1.106, 1.2)}, "cannot be told"),
                        ({"film_stop": (1.106, 0.792), "why": "step 5, t = 0.1 s: 3 fluid particles became non-finite at step 5"}, "cannot be told"), ({"to_the_end": 1}, "ready"), ({"to_the_end": 1, "torque": 0.2, "exit": 1}, "cannot be told"),
                        ({"film_stop": (1.106, 0.792), "why": "CUDA_ERROR_ECC_UNCORRECTABLE"}, None)):
            self.assertEqual(self.case("film_thin", film_thin_with=q)["word"], want, q)

    def test_runs_that_do_not_count(self):
        record = lambda f: lambda d: edit(d / "record.json", f)
        leg = lambda **q: lambda d: edit(d / "leg.json", lambda r: r.update(q))
        for what, change, why in (("another program", record(lambda r: r.update(code_revision="b" * 40)), "made by"), ("another case", record(lambda r: r["case"]["wcsph"].update(particle_shifting=9)), "not the case file"),
                                  ("options left out", record(lambda r: r["case"]["wcsph"].pop("particle_shifting")), "not the case file"), ("another card", record(lambda r: r["device"].update(name="NVIDIA GeForce RTX 3090")), "ran on"),
                                  ("fewer particles", {"particles": 5}, "particles"), ("fewer steps", {"steps": 5}, "steps"), ("a cut record", lambda d: (d / "record.json").write_text("{"), "cannot be read"), ("no figures", record(lambda r: r["scene"].pop("body_loads")), None),
                                  ("a lost state", lambda d: [p.write_bytes(b"") for p in (d / "watch").glob("state_*.bin")], "the judge cannot read it"), ("time limit", leg(timed_out=True, exit=-15), "time limit"), ("a signal", leg(exit=-9), "exit -9"),
                                  ("a crash", {"crash": 1}, "CUDA_ERROR_OUT_OF_MEMORY"), ("a panic", {"crash": 101}, "exit 101"), ("another command", leg(command=["x"]), "another command"), ("cut off", lambda d: (d / "leg.json").unlink(), "cut off"), ("not run", shutil.rmtree, "not run")):
            for name in ("rest_4mm_without", "rest_4mm_with"):
                a = self.case("rest_4mm", **{name: change})
                if why is None:                                                              # this case does not read the loads
                    self.assertEqual(a["word"], "ready")
                    continue
                self.assertEqual((a["word"], why in a["why"][0], name + ": " in a["why"][0]), (None, True, True), (what, a["why"]))

    def test_an_error_in_the_record_of_a_scene_is_no_stop(self):
        """scene.rs writes the error of any step into circulation.stopped, also one of the card. Only a guard of the solver is an answer."""
        four = lambda text: {f"splash_4mm_with_{k}": {"stopped": text} for k in range(1, 5)}
        for text in ("DriverError(CUDA_ERROR_OUT_OF_MEMORY, \"out of memory\")", "CUDA_ERROR_LAUNCH_FAILED", "No space left on device (os error 28)", "a rule nobody listed", "CUDA_ERROR_UNKNOWN after max |u| = 3.1 m/s exceeds 0.3 c0 = 3 m/s at step 5"):
            a = self.case("splash_4mm", **four(text))
            self.assertEqual((a["word"], len(a["why"]), text in a["why"][0]), (None, 4, True), (text, a["why"]))
        for text in ("max |u| = 10.1 m/s exceeds 0.1 c0 = 10 m/s at step 1200; first exceeding particle 7 at step 1199: sound speed assumption broken", "3 fluid particles became non-finite at step 12",
                     "run failed at step 900: 416 of 41510 oil particles passed the speed limit 0.1 c0 = 10 m/s and were taken out, 1.002 %, above 1 % of the initial oil", "particle pool empty at t = 0.03 s: 4 particles could not be returned",
                     "a particle has 200 neighbours, above max_neighbours = 192; raise it (lists were not truncated silently)", "neighbour pool exhausted: 90 entries needed, 80 available; raise wcsph.neighbour_pool_entries"):
            a = self.case("splash_4mm", **four(text))
            self.assertEqual((a["word"], a["checks"]["torque_nm"]["with"][:4]), ("not ready", [math.inf] * 4), (text, a["why"]))

    def test_a_fault_of_the_machine_does_not_mark_a_run(self):
        name = "rest_4mm_with"
        d, marked = self.out / name, self.out / name / "unreadable.txt"
        faults = (OSError(errno.ENOSPC, "No space left on device", str(d / "watch.part/state_000.bin")), FileNotFoundError(errno.ENOENT, "No such file", str(HERE / "gone.py")), FileNotFoundError(errno.ENOENT, "No such file", str(d / "tmpabc/numba")),
                  PermissionError(errno.EACCES, "Permission denied", str(d / "record.json")), FileNotFoundError("gone.csv not found."))
        for e in faults:
            with unittest.mock.patch.object(c.run, "figures", side_effect=e), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(c.main(["judge", str(self.out)]), c.FAILED, e)
            self.assertEqual((marked.exists(), (self.out / "result.json").exists(), [n for p in c.ESTIMATE for n in c.left(self.out, p)]), (False, False, []), e)
        with unittest.mock.patch.object(c.judges, "order_test", side_effect=FileNotFoundError(errno.ENOENT, "No such file", str(HERE / "gone.py"))), self.assertRaises(FileNotFoundError):
            c.left(self.out, 2)                                                               # a helper that is gone does not make a splash run broken
        for e in (FileNotFoundError(errno.ENOENT, "No such file", str(d / "record_states/state_0001.bin")), FileNotFoundError(f"{d}/record_probes.csv not found."), FileNotFoundError(errno.ENOENT, "No such file", str(d / "watch/state_000.bin"))):
            with unittest.mock.patch.object(c.run, "figures", side_effect=e):
                self.assertEqual((c.read(self.s, self.out, name, self.meta)["status"], marked.exists(), c.left(self.out, 1)), ("broken", True, [name]), e)
            marked.unlink()
        self.assertIsNone(self.case("rest_4mm", rest_4mm_with=lambda d: (d / "run.log").unlink())["word"])

    def test_the_form_both_ways(self):
        for case, block in (("rest_4mm", "scene"), ("ring_2mm", "couette"), ("tank_h40", "wcsph"), ("blob_flight", "dam_break")):
            off = lambda d: edit(d / "record.json", lambda r: r[block]["wall_map"].pop("central_viscosity"))
            on = lambda d: edit(d / "record.json", lambda r: r[block].setdefault("wall_map", {}).update(central_viscosity={"bytes": 1}))
            self.assertIn("does not name the form", self.case(case, **{f"{case}_with": off})["why"][0])
            self.assertIn("names the form", self.case(case, **{f"{case}_without": on})["why"][0])
            self.assertIn("the form is off", self.case(case, **{f"{case}_with": lambda d: edit(d / "record.json", lambda r: r["case"]["wcsph"].update(viscosity_form="morris"))})["why"][0])
            self.assertIn("the form is on", self.case(case, **{f"{case}_without": lambda d: edit(d / "record.json", lambda r: r["case"]["wcsph"].update(viscosity_form="monaghan_central"))})["why"][0])

    def test_a_stop_by_the_program_without_a_record(self):
        def stop(last, code=1):
            def f(d):
                (d / "record.json").unlink()
                (d / "run.log").write_text(f"scene: 5 steps to t = 1 s\nerror: {last}\n")
                edit(d / "leg.json", lambda r: r.update(exit=code, record_written=None))
            return f
        self.assertEqual(self.case("rest_4mm", rest_4mm_with=stop(BLOWN))["word"], "not ready")
        self.assertEqual(self.case("rest_4mm", rest_4mm_without=stop(BLOWN))["word"], "ready")
        self.assertEqual(self.case("rest_4mm", rest_4mm_without=stop(BLOWN), rest_4mm_with=stop(BLOWN))["word"], "cannot be told")
        for q in (stop("CUDA_ERROR_LAUNCH_FAILED"), stop(BLOWN, 134)):
            self.assertIsNone(self.case("rest_4mm", rest_4mm_with=q)["word"])


class Launcher(Stage):
    def judge(self, out, **more):
        return subprocess.run(["python3", str(HERE / "central_set.py"), "judge", str(out)], env=self.env(**more), capture_output=True, text=True, timeout=600)

    def test_whole_series(self):
        logs = (self.done / "card.log").read_text() if (self.done / "card.log").exists() else ""
        self.assertEqual(self.whole.returncode, 0, self.whole.stdout + self.whole.stderr + logs)
        q = json.loads((self.done / "result.json").read_text())
        self.assertEqual((q["answer"], {r["status"] for n, r in q["runs"].items() if not n.startswith("film")}), ({"word": "ready", "why": [], "without_an_answer": ["film_thin", "film_roll"]}, {"done"}))
        self.assertEqual((len(q["runs"]), len({h for f, h in q["sha256"].items() if f.startswith("start/")})), (36, 12))
        self.assertEqual(len(list((self.done / "start").glob("rest_edges_4mm_*.bin"))), 6)
        self.assertEqual({n for n, p in q["slices"].items() if p.endswith(".png")} & {"splash_4mm_with_1", "two_rollers_with", "fall_4mm_with"}, {"splash_4mm_with_1", "two_rollers_with", "fall_4mm_with"}, q["slices"])
        self.assertIn("Word by RULES.md: ready for the scheme", (self.done / "table.md").read_text())
        log = (self.tmp / "gq.log").read_text().splitlines()[:8]
        self.assertEqual([x.split(" -n ")[0] if x.startswith("run") else x for x in log], [y for p, e in c.ESTIMATE.items() for y in (f"run -c gpu.a2000:1GB -e {e}", f"lease {p} back")])
        self.assertEqual((self.tmp / "ran").read_text().split()[:36], [*c.RUNS])
        self.assertEqual(self.launch(self.done, self.first).returncode, 2)                    # never over an earlier result
        self.assertTrue((self.done / "result.json").exists())

    def test_dry_run_writes_nothing(self):
        before = sorted((p, p.stat().st_mtime_ns) for p in [*self.tmp.rglob("*"), *HERE.rglob("*")] if p.is_file())
        r = self.launch("--dry-run", self.tmp / "dry", self.first)
        self.assertEqual((r.returncode, r.stdout.count("gpu.a2000:1GB"), r.stdout.count("--out"), r.stdout.count("--shuffle")), (0, 4, 36, 12), r.stdout + r.stderr)
        r = self.launch("--dry-run", "--go-on", self.tmp / "dry")
        self.assertEqual((r.returncode, " prepare " in r.stdout), (0, False), r.stderr)
        self.assertEqual(sorted((p, p.stat().st_mtime_ns) for p in [*self.tmp.rglob("*"), *HERE.rglob("*")] if p.is_file()), before)

    def test_wrong_calls(self):
        for a in ((), ("",), ("--wrong",), ("--go-on",), ("--go-on", self.tmp / "none"), ("--go-on", self.done, self.first), (HERE / "out", self.first), ("a", "b", "c")):
            self.assertEqual(self.launch(*a).returncode, 2, a)
        self.assertFalse((HERE / "out").exists())

    def test_wrong_program_case_or_state(self):
        for k, (f, why) in enumerate(((lambda d: (d / "build/head/target/release/particlesimulation").write_text("x"), "is not the program"), (lambda d: (d / "cases/splash_central.json").write_text("{}"), "has changed"),
                                      (lambda d: shutil.rmtree(d / "splash_locked/states"), "no saved state"), (lambda d: (d / "run.json").unlink(), "no first check"), (None, "options of film_thin_with"), ("rev", "the first check"))):
            first, out = self.tmp / f"first_{k}", self.tmp / f"refused_{k}"
            shutil.copytree(self.first, first)
            f(first) if callable(f) else None
            r = self.launch(out, first, **({"REFUSES": "film_thin_with"} if f is None else {"REV": "b" * 40} if f == "rev" else {}))
            self.assertEqual((r.returncode, why in r.stderr, out.exists(), [*self.tmp.glob(out.name + "*")]), (4, True, False, []), r.stdout + r.stderr)

    def test_leases(self):
        out = self.copy("leases")
        shutil.rmtree(out / "ring_2mm_with")
        for env, why in (({"NO_LEASE": "1"}, "no gq lease"), ({"GQ_CARD": "1"}, "only GPU 2 or 4"), ({"SMI_NAME": "NVIDIA GeForce RTX 3090"}, "not an NVIDIA RTX A2000")):
            r = self.launch("--go-on", out, **env)
            self.assertEqual((r.returncode, why in (out / "card.log").read_text(), (out / "ring_2mm_with").exists()), (7, True, False), r.stdout)
        for code in ("1", "10", "0"):                                                        # a lease that fails never ends as a word, whatever its code
            r = self.launch("--go-on", out, GQ_FAILS="1", GQ_CODE=code)
            self.assertEqual((r.returncode, json.loads((out / "result.json").read_text())["answer"]["word"]), (5, None), r.stdout)
        self.assertIn("ring_2mm_with: missing: not run", (out / "table.md").read_text())

    def test_a_judge_that_crashes_is_no_word(self):
        out = self.copy("judge_ends")
        for ends, want in ((1, 6), (0, 6), (10, 6), (11, 6), (137, 6), (6, 6), (5, 5), (4, 4)):      # a word needs a result.json
            (out / "result.json").unlink(missing_ok=True)
            r = self.launch("--go-on", out, JUDGE_ENDS=str(ends))
            self.assertEqual(r.returncode, want, (ends, r.stdout + r.stderr))

    def test_crashed_runs_are_made_again(self):
        out = self.copy("crashed")
        for n in ("two_rollers_with", "splash_4mm_with_2", "rest_edges_4mm_without"):
            shutil.rmtree(out / n)
        for p in (out / "start").glob("rest_edges_4mm_without_*"):
            p.unlink()
        for k in (1, 2, 3):
            shutil.rmtree(out / f"rest_edges_4mm_without_{k}")
        ran = lambda: (self.tmp / "ran_again").read_text().split()
        r = self.launch("--go-on", out, RUN_LIST=str(self.tmp / "ran_again"), CHANGES=json.dumps({"two_rollers_with": {"crash": 1}, "rest_edges_4mm_without": {"crash": 139}, "splash_4mm_with_2": {"stopped": "CUDA_ERROR_LAUNCH_FAILED"}}))
        self.assertEqual(r.returncode, 5, r.stdout + r.stderr)
        self.assertEqual(ran(), ["two_rollers_with", "rest_edges_4mm_without", "splash_4mm_with_2"])                   # no state, no other orders
        a = json.loads((out / "result.json").read_text())
        self.assertEqual((a["answer"]["word"], len(a["answer"]["why"]), {q["case"]: q["word"] for q in a["cases"]}["fall_4mm"]), (None, 6, "ready"))
        (out / "blob_flight_with/unreadable.txt").write_text("the judge cannot read it\n")   # marked by a judge: made again too
        r = self.launch("--go-on", out, RUN_LIST=str(self.tmp / "ran_again"))
        self.assertEqual((r.returncode, ran()[3:]), (0, ["two_rollers_with", "blob_flight_with", "rest_edges_4mm_without", "rest_edges_4mm_without_1", "rest_edges_4mm_without_2", "rest_edges_4mm_without_3", "splash_4mm_with_2"]), r.stdout + r.stderr)
        self.assertTrue((out / "two_rollers_with.not_whole_1/run.log").exists())

    def test_orders_that_could_not_start_are_made_later(self):
        """As in run1: the other 30 runs are whole, the six orders of the box at rest were never made. Going on makes these six and touches no other."""
        out, orders = self.copy("no_orders"), [f"rest_edges_4mm_{w}_{k}" for k in (1, 2, 3) for w in ("without", "with")]
        for n in orders:
            shutil.rmtree(out / n)
            for p in (out / "start").glob(f"{n}.*"):
                p.unlink()
        legs = lambda: {p: (p.stat().st_mtime_ns, c.run.sha256(p)) for p in [*out.glob("*/leg.json"), *out.glob("*/record.json")]}
        before, ran = legs(), self.tmp / "ran_orders"
        r = self.launch("--go-on", out, RUN_LIST=str(ran))
        self.assertEqual((r.returncode, ran.read_text().split()), (0, orders), r.stdout + r.stderr)
        self.assertEqual(({p: v for p, v in legs().items() if p in before}, len(before)), (before, 60))
        self.assertEqual([*out.glob("*.not_whole_*")], [])

    def test_ended_from_outside(self):
        out, log = self.copy("ended"), self.tmp / "gq_ended.log"
        shutil.rmtree(out / "rest_4mm_with")
        ran = self.tmp / "ran_ended"
        with open(self.tmp / "ended.log", "w") as f:
            p = subprocess.Popen(["bash", str(LAUNCHER), "--go-on", str(out)], env=self.env(GQ_LOG=str(log), RUN_LIST=str(ran), CHANGES=json.dumps({"rest_4mm_with": {"mode": "hang"}})), stdout=f, stderr=f)
            end = time.time() + 60
            while not ran.exists() and time.time() < end:
                time.sleep(0.05)
            self.assertEqual(self.judge(out).returncode, 7)                                   # not while a launcher works there
            self.assertEqual(self.launch("--go-on", out).returncode, 7)
            p.send_signal(signal.SIGTERM)
            self.assertEqual(p.wait(60), 143)
        self.assertIn("lease 1 back", log.read_text())
        self.assertFalse((out / "result.json").exists() or (out / "rest_4mm_with/leg.json").exists())
        left = [x for x in pathlib.Path("/proc").glob("[0-9]*/cmdline") if str(out / "rest_4mm_with").encode() in self.bytes(x)]
        self.assertEqual(left, [])
        r = self.launch("--go-on", out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    @staticmethod
    def bytes(p):
        with contextlib.suppress(OSError):
            return p.read_bytes()
        return b""

    def test_the_judge(self):
        out = self.copy("judged")
        quick = lambda: self.judge(out).returncode
        self.remake(out, "rest_4mm_with", scatter=101.0)
        self.assertEqual((quick(), json.loads((out / "result.json").read_text())["answer"]["why"]), (10, ["rest_4mm: sump_scatter_pa: meets the limit without the form and misses it with it"]))
        self.remake(out, "rest_4mm_with")
        self.remake(out, "tank_h40_with", fastest=0.4)
        self.assertEqual(quick(), 11)
        entries = (out / "cases/entries.json").read_text()
        (out / "cases/entries.json").write_text(entries + " ")                               # limits are kept there
        self.assertEqual((quick(), (out / "result.json").exists(), (out / "table.md").exists()), (4, False, False))
        (out / "cases/entries.json").write_text(entries)
        self.assertEqual(quick(), 11)
        self.assertEqual(self.judge(self.tmp / "none").returncode, 2)
        with unittest.mock.patch.object(c, "table", side_effect=RuntimeError("made up")), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(c.main(["judge", str(out)]), c.FAILED)
        self.assertFalse((out / "result.json").exists())                                     # the old one does not outlive it

    def test_the_first_check_is_read_again(self):
        meta = c.opened(self.done)
        ring, pair = c.ring_of_the_first_check(meta)
        self.assertEqual((ring["word"], pair), ("ready", [0.145, 0.145]))
        first = self.tmp / "first_changed"
        for torque, want in ((0.0299, "ready"), (0.0301, "not ready"), (-0.0301, "not ready")):
            shutil.rmtree(first, ignore_errors=True)
            shutil.copytree(self.first, first)
            edit(first / "couette_050/record.json", lambda r: r["couette"]["acceptance"].update(torque_relative_error=torque))
            m = copy.deepcopy(meta)
            m["first_check"]["folder"] = str(first)
            self.assertIsNone(c.ring_of_the_first_check(m)[0]["word"])                        # its SHA-256 is another one
            m["first_check"]["sha256"]["couette_050/record.json"] = c.run.sha256(first / "couette_050/record.json")
            self.assertEqual(c.ring_of_the_first_check(m)[0]["word"], want, torque)
        self.assertIsNone(c.ring_of_the_first_check(meta | {"revision": "b" * 40})[0]["word"])
        shutil.rmtree(first)
        self.assertIsNone(c.ring_of_the_first_check(m)[0]["word"])


class StandIn(unittest.TestCase):
    """The made-up states have the arrays of real ones after the rows of the run loop: the same number, size and, per particle, length."""
    @staticmethod
    def arrays(b):
        head = json.loads(b[20:20 + struct.unpack("<Q", b[12:20])[0]])
        at, out = 20 + struct.unpack("<Q", b[12:20])[0], []
        while at < len(b) - 8:
            size, count = struct.unpack("<IQ", b[at:at + 12])
            out.append((size, count))
            at += 12 + size * count
        out = out[head["host_arrays"]:]
        return head["case"], [(size, "per particle" if count == out[0][1] else count) for size, count in out]

    def same_as(self, f, arrays, loose=()):
        if not f.exists():
            self.skipTest(f"{f} is absent")
        case, real = self.arrays(f.read_bytes())
        _, made = self.arrays(t.saved_state(case, 1, 0.1, lambda k, y: 0.0))
        self.assertEqual(len(real), arrays)
        self.assertEqual([q for k, q in enumerate(made) if k not in loose], [q for k, q in enumerate(real) if k not in loose])

    def test_without_circulation(self):
        self.same_as(FIRST.parents[1] / "central_set/run1/rest_edges_4mm_without/states/record.state_0000000245.bin", 12)

    def test_with_circulation(self):
        self.same_as(FIRST / "splash_locked/states/record.state_0000000367.bin", 18, loose=(16, 17))      # schedules and excluded oil: as long as the case makes them


@unittest.skipUnless((FIRST / "run.json").exists(), f"{FIRST} is absent: the finished program cannot be asked")
class FinishedProgram(unittest.TestCase):
    def test_it_takes_every_case_without_a_card(self):
        """prepare itself asks: each case with CUDA_VISIBLE_DEVICES empty, and the options of ring, film and tank in a case that is checked before the card."""
        with tempfile.TemporaryDirectory() as d:
            out = pathlib.Path(d) / "out"
            r = subprocess.run([sys.executable, str(HERE / "central_set.py"), "prepare", str(FIRST), str(out)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            meta = json.loads((out / "run.json").read_text())
            self.assertEqual((meta["revision"], meta["sha256"]["program"][:8], len(list((out / "start").iterdir()))), (REV, "4daaf953", 12))
            ring, pair = c.ring_of_the_first_check(meta)
            self.assertEqual((ring["word"], pair), ("ready", [0.1447, 0.1618]))


if __name__ == "__main__":
    unittest.main()
