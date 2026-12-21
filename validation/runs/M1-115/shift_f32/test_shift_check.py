#!/usr/bin/env python3
"""Host tests of the check of the particle shift in single precision: case files, the start state for the option, the whole launcher with stand-ins for gq, cargo,
card, program and tank tool, going on after an interruption, and every word. MADE-UP records. LLM-built (R26/A78).

usage: python3 test_shift_check.py"""
import contextlib, copy, io, json, os, pathlib, re, shutil, struct, subprocess, sys, unittest, unittest.mock

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path[:0] = [str(HERE), *(str(ROOT / "validation" / p) for p in ("metrics/small_set", "runs/M1-115/half_map", "runs/M1-118/still_water"))]
import check_shift as c  # noqa: E402
import test_half_map_check as h  # noqa: E402
import test_small_set as t  # noqa: E402
import test_still_water as w  # noqa: E402

REAL = pathlib.Path(c.run.load_set()["state"]["path"])
TESTS = "".join(f"test {n} ... ok\n" for n in (*c.OWN_TESTS, "gpu_other")) + "test result: ok. 4 passed; 0 failed; 0 ignored; 0 measured\n"
CARGO = f"""
import os, pathlib, shutil
open(os.environ["GQ_LOG"], "a").write(f"{{os.environ.get('CUDA_VISIBLE_DEVICES', 'no card')}} cargo {{' '.join(sys.argv[1:])}}\\n")
if sys.argv[1] == "build":
    tank = "--manifest-path" in sys.argv
    to = pathlib.Path("target/still_water/release/m1118-still-water" if tank else "target/release/particlesimulation")
    to.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(os.environ["TANK_STAND_IN" if tank else "STAND_IN"], to)
elif "--no-run" not in sys.argv:
    bad, text = os.environ.get("FAILS"), {TESTS!r}
    if bad == "crash":
        print(text[:60]); sys.exit(101)
    if bad:
        name, _, why = bad.partition(":")
        text = text.replace(f"test {{name}} ... ok", f"test {{name}} ... FAILED").replace("ok. 4 passed; 0 failed", "FAILED. 3 passed; 1 failed") + f"\\nfailures:\\n\\n---- {{name}} stdout ----\\n{{why or 'assertion failed'}}\\n\\nfailures:\\n    {{name}}\\n"
    print(text)
    sys.exit(101 if bad else 0)
"""
# As the one of test_small_set.py. In a run of the tank tool the only process on the card is that tool.
SMI = """
import os, pathlib, time
a = " ".join(sys.argv)
if "--query-gpu=name" in a: print(os.environ.get("SMI_NAME", "NVIDIA RTX A2000 12GB"))
elif "--query-compute-apps=pid" in a: print(os.environ.get("SMI_BUSY", ""))
else:
    from test_small_set import smi_lines
    to, pid = pathlib.Path(os.readlink("/proc/self/fd/1")), 77
    if to.parent.name == "card":
        me = to.parent.parent / "pid"
        while not (me.exists() and me.read_text().strip()): time.sleep(0.02)
        pid = me.read_text().strip()
    print(f"2026/12/20 07:00:00.1, {pid}" if "compute-apps" in a else smi_lines(time.time() - 400, time.time() + 60), end="\\n", flush=True)
    time.sleep(600)
"""
PROGRAM = f"""
sys.path.insert(0, {str(HERE)!r})
""" + """
import json, os, pathlib
import check_shift as c
import test_shift_check as own
a = sys.argv[1:]
opt = dict(zip(a, a[1:]))
name, case = pathlib.Path(a[1]).stem, json.loads(pathlib.Path(a[1]).read_text())
block = next(iter(case))
on = case[block]["wcsph"].get(c.OPTION, False)
if block == "scene" and "--init-only" not in a and os.environ.get("CUDA_VISIBLE_DEVICES") == "" and "--resume" not in opt and not ("--reorder-every" in opt and name not in c.SPEED): sys.exit("error: no CUDA-capable device is detected")
if "--resume" in opt:
    head, _ = own.h.parts(pathlib.Path(opt["--resume"]).read_bytes())
    if head["case"]["wcsph"].get(c.OPTION, False) != on: sys.exit("error: the state belongs to another case; different: wcsph." + c.OPTION)
    if os.environ.get("CUDA_VISIBLE_DEVICES") == "": sys.exit("error: no CUDA-capable device is detected")
gain = float(os.environ.get("GAIN", 1.5))
if "--reorder-every" in opt and name not in c.SPEED: sys.exit("error: scene: reorder_every needs a case with a particle pool (circulation)")
cfg = {"mixed_2mm": {"psps": 1.2e6 * (gain if on else 1)}}
code = own.t.program(a, dict(live=True, revision=REV, **cfg))
if "--out" in opt and pathlib.Path(opt["--out"]).exists():
    p = pathlib.Path(opt["--out"])
    r = json.loads(p.read_text())
    if block == "couette": r["couette"]["params"] = case["couette"]["wcsph"]
    if "--reorder-every" in opt: r["scene"]["cell_order"] = {"intervals": [{"from_step": 0, "every": int(opt["--reorder-every"])}]}
    if block == "scene": r["scene"]["final_state_fnv1a64"] = "B" if on else "A"
    p.write_text(json.dumps(r))
sys.exit(code)
"""


def real_form(state):
    """A made-up state with its header as the program writes it: no spaces, keys in the order of the alphabet, the hash of the case once. As real_form of the half-map
    tests, but for a state that has its hash already too (test_small_set.py since PR 315)."""
    n = struct.unpack("<Q", state[12:20])[0]
    q = json.loads(state[20:20 + n])
    q["case"]["wcsph"]["wall_map_guard"] = True
    text = lambda v: json.dumps(v, separators=(",", ":"), sort_keys=True).encode()
    q["case_fnv1a64"] = f"{t.fnv(text(q['case'])):016x}"
    head = text(q)
    b = state[:12] + struct.pack("<Q", len(head)) + head + state[20 + n:-8]
    return b + struct.pack("<Q", t.fnv(b))


def tank_tool(revision):
    """The stand-in of test_still_water.py, which stays until the logger has seen it."""
    last = "sys.exit(1 if stops else 0)"
    assert w.TOOL.count(last) == 1 and w.TOOL.count(w.REV) == 2
    return w.TOOL.replace(w.REV, revision).replace(last, """import time
(out / "pid").write_text(f"{os.getpid()}\\n")
seen, end = out / "card/apps.csv", time.time() + 20
while not seen.stat().st_size and time.time() < end: time.sleep(0.02)
time.sleep(0.4)
""" + last).split("\n", 1)[1]


class StartState(unittest.TestCase):
    def check(self, old):
        new = c.state_with_option(old)
        (a, rest_a), (b, rest_b) = h.parts(old), h.parts(new)
        self.assertEqual(rest_a, rest_b)
        self.assertEqual(sorted(c.run.differences(a, b)), ["/case/wcsph/shift_single_precision", "/case_fnv1a64"])
        self.assertIs(b["case"]["wcsph"][c.OPTION], True)
        self.assertEqual(struct.unpack("<Q", new[-8:])[0], c.checksum(new[:-8]))
        self.assertEqual(list(b["case"]["wcsph"]), sorted(b["case"]["wcsph"]))                # where the program would write it
        return new

    def test_made_up(self):
        case = {k: v for k, v in json.loads((ROOT / "validation/runs/M1-035/SCHEME.json").read_text()).items() if v is not False}      # the program leaves these out
        old = real_form(t.saved_state({"wcsph": case, "bodies": []}, 5, 0.1, lambda k, y: 0.0))
        new = self.check(old)
        for bad in (new, old[:-9] + b"x" + old[-8:], b"x" + old[1:]):                         # has the option already, damaged, another format
            with self.assertRaises(c.run.Refused):
                c.state_with_option(bad)

    @unittest.skipUnless(REAL.is_file(), f"{REAL} is absent")
    def test_the_real_one(self):
        self.check(REAL.read_bytes())


class Tests(unittest.TestCase):
    """What a log of the GPU tests says."""

    def says(self, text, ended):
        with t.tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            if text is not None:
                (d / "gpu_tests.log").write_text(text)
                (d / "gpu_tests.exit").write_text(f"{ended}\n")
            return c.tests(d)[0]

    def test_words(self):
        fails = lambda n, why="assertion failed": TESTS.replace(f"test {n} ... ok", f"test {n} ... FAILED").replace("ok. 4 passed; 0", "FAILED. 3 passed; 1") + f"\nfailures:\n\n---- {n} stdout ----\n{why}\n\nfailures:\n    {n}\n"
        own = c.OWN_TESTS[0]
        for text, ended, code in ((TESTS, 0, 0), (fails(own), 101, 1), (fails("gpu_other"), 101, 3), (None, 0, 3), (TESTS.replace(f"test {own} ... ok\n", ""), 0, 3), (TESTS, 124, 3),
                                  (TESTS, 101, 70), (TESTS[:60], 134, 70), (fails(own), 0, 70), (fails(own), 137, 70), (fails(own, "DriverError(CUDA_ERROR_OUT_OF_MEMORY)"), 101, 70),
                                  (fails(own, "CUB SortPairs returned cudaError 2"), 101, 70), (fails("gpu_other", "cell order: CUB DeviceSelect returned cudaError 2"), 101, 70),
                                  (fails(own, "CUDA error in neighbour search: out of memory"), 101, 70), (TESTS, "", 70)):
            self.assertEqual(self.says(text, ended), code, (text, ended))

    def test_the_tests_of_the_option_exist(self):
        text = (ROOT / "crates/particlesimulation/tests/shift_single_precision.rs").read_text()
        self.assertEqual(sorted(re.findall(r"fn (gpu_\w+)\(\)", text)), sorted(c.OWN_TESTS))


class Gain(unittest.TestCase):
    def test_both_pairs_are_asked(self):
        self.assertEqual([c.gain(p) for p in ([1.3, 1.3], [1.5, 1.31], [1.29, 1.29], [1.29, 1.31], [1.31, 1.29], [1.5], [])], [True, True, False, None, None, None, None])


class Check(unittest.TestCase):
    """The launcher once from its call to its word, in the made-up repository of test_small_set.py; then the word after changes to what it wrote."""

    @classmethod
    def setUpClass(cls):
        cls.c = q = t.Commands
        q.setUpClass()
        cls.addClassCleanup(q.tearDownClass)
        git = lambda *a: subprocess.run(["git", "-C", str(q.repo), "-c", "user.name=t", "-c", "user.email=t", *a], check=True, capture_output=True, text=True).stdout.strip()
        cls.git = staticmethod(git)
        q.state.write_bytes(real_form(q.state.read_bytes()))
        cases = q.repo / "validation/metrics/small_set/cases.json"
        s = json.loads(cases.read_text())
        s["state"]["sha256"] = c.run.sha256(q.state)
        cases.write_text(json.dumps(s))
        runs = q.repo / "validation/runs"                                                    # this folder itself must be in it, not a link to the real one
        runs.unlink()
        (runs / "M1-115").mkdir(parents=True)
        for p in (ROOT / "validation/runs").iterdir():
            if p.name != "M1-115":
                (runs / p.name).symlink_to(p)
        for p in ("order_test", "stage_marks", "half_map", "shift_f32"):
            shutil.copytree(HERE.parent / p, runs / "M1-115" / p, ignore=shutil.ignore_patterns("__pycache__"))
        git("add", "-A")
        git("commit", "-q", "-m", "head")
        cls.rev, cls.script = git("rev-parse", "HEAD"), runs / "M1-115/shift_f32/run_shift_check.sh"
        q.tool("cargo", CARGO)
        q.tool("nvidia-smi", SMI)
        cls.program, cls.tank = q.tool("program_shift", f"REV = {cls.rev!r}" + PROGRAM), q.tool("tank_shift", tank_tool(cls.rev))
        cls.done = q.tmp / "check/out"
        cls.first = cls.call(cls.done)
        cls.log = cls.calls()

    @classmethod
    def call(cls, *a, **env):
        (cls.c.tmp / "gq.log").write_text("")
        return cls.c.call(cls.c, *a, tool=["bash", str(cls.script)], lease=False, STAND_IN=str(cls.program), TANK_STAND_IN=str(cls.tank), **env)

    @classmethod
    def calls(cls):
        return [x.split(" -n ")[0] for x in (cls.c.tmp / "gq.log").read_text().splitlines()]

    HOST, TESTS_, TIMED = "run -c cpu:4 -e 25m", "run -c gpu.a2000:1GB -c cpu:4 -e 90m", "run -c gpu.a2000 -c cpu:2 -e 65m"

    def ends(self, r, code, *texts):
        self.assertEqual(r.returncode, code, r.stdout[-6000:] + r.stderr[-3000:])
        for x in texts:
            self.assertIn(x, r.stdout)

    def test_launcher(self):
        self.ends(self.first, 0, "# Particle shift in single precision: kept")
        q = json.loads((self.done / "result.json").read_text())
        self.assertEqual((q["word"], q["exit"], q["faults"] + q["rules_broken"] + q["cannot_be_told"], q["revision"]), ("kept", 0, [], self.rev))
        self.assertTrue(all(abs(p - 1.5) < 1e-3 for p in q["speed"]["mixed_2mm"]["pairs"]))
        self.assertEqual(set(q["tolerance"]), {"splash_4mm B1 against A1", "splash_4mm B2 against A2", "splash_4mm with the saved states of the quick part", "mixed_2mm B1 against A1", "mixed_2mm B2 against A2"})
        self.assertEqual(set(q["limits"]), {"mixed_2mm", "rest_4mm", "ring_2mm", "splash_4mm", "blob_flight"})
        self.assertEqual(set(q[c.TANK]), {f"{s}_order_{k}" for s in "AB" for k in range(3)})
        self.assertEqual([x for x in self.log if x.startswith("run ")], [self.HOST, self.TESTS_, self.TIMED])
        self.assertEqual([x.split(" ", 1)[1] for x in self.log if x.startswith("2 ")], ["cargo test --workspace --features gpu --locked --no-fail-fast"])
        self.assertTrue(list((self.done / "limits/B/splash_4mm/states").glob("*.bin")))
        self.ends(self.call(self.done), 2)                                                    # never over an earlier result

    def test_cases_differ_in_the_option_alone(self):
        for a in sorted(self.done.glob("cases_A/*.json")) + sorted(self.done.glob("tank/cases/A_*.json")):
            b = a.parents[1] / "cases_B" / a.name if a.parent.name == "cases_A" else a.with_name(a.name.replace("A_", "B_"))
            x, y = json.loads(a.read_text()), json.loads(b.read_text())
            (d,) = c.run.differences(x, y)
            self.assertTrue(d.endswith(f"wcsph/{c.OPTION}"), d)
            self.assertIs((x if "wcsph" in x else next(iter(x.values())))["wcsph"][c.REACH], True)

    def test_dry_run_writes_nothing(self):
        before = sorted(self.c.tmp.rglob("*"))
        r = self.call("--dry-run", self.c.tmp / "dry")
        self.ends(r, 0)
        self.assertEqual((r.stdout.count("record.json"), len(re.findall(r"(?m)^\S+tank_tool ", r.stdout)), r.stdout.count("-c gpu.a2000"), "would be refused" in r.stdout), (20, 6, 2, False), r.stdout)
        self.assertEqual(sorted(self.c.tmp.rglob("*")), before)
        for a in (("--wrong",), (), ("--resume", self.c.tmp / "never"), ("a", "b")):
            self.assertEqual(self.call(*a).returncode, 2, a)

    def test_no_second_lease_after_a_failed_test(self):
        for k, (fails, code, text) in enumerate(((c.OWN_TESTS[1], 1, "GPU tests of the option failed"), ("gpu_other", 3, "run them at the parent first"), ("crash", 70, "FAULT"), (f"{c.OWN_TESTS[0]}:DriverError(CUDA_ERROR_UNKNOWN)", 70, "FAULT"))):
            with self.subTest(fails):
                out = self.c.tmp / f"failed_{k}"
                self.ends(self.call(out, FAILS=fails), code, text)
                self.assertEqual([x for x in self.calls() if x.startswith("run ")], [self.HOST, self.TESTS_])
                self.assertFalse((out / "speed").exists())
        self.ends(self.call("--resume", self.c.tmp / "failed_0"), 0, "kept")                  # the tests did not pass, so they are repeated; the build is not
        self.assertEqual([x for x in self.calls() if x.startswith("run ")], [self.TESTS_, self.TIMED])
        self.assertTrue(list((self.c.tmp / "failed_0/attempts").glob("gpu_tests-*/gpu_tests.log")))

    def test_no_lease_and_a_busy_card(self):
        self.ends(self.call(self.c.tmp / "no_lease", NO_LEASE="1"), 7, "no gq lease")
        out = self.c.tmp / "busy"
        self.ends(self.call(out, SMI_BUSY="99"), 7)                                           # the GPU tests may share the card, the runs may not
        self.assertFalse((out / "result.json").exists())

    def test_a_slow_option_gives_the_card_back(self):
        out = self.c.tmp / "slow"
        self.ends(self.call(out, GAIN="1.2"), 1, "mixed_2mm gained 1.200 and 1.200")
        self.assertEqual(sorted(p.name for p in (out / "speed").iterdir()), ["mixed_2mm"])
        self.assertFalse((out / "limits").exists())
        self.assertEqual(json.loads((out / "result.json").read_text())["cannot_be_told"], [])

    def test_resume_repeats_what_has_no_answer_and_nothing_else(self):
        out = self.copy(build=True)
        (out / "limits/A/rest_4mm/apps.csv").write_text("2026/12/20 07:00:00.1, 77\n2026/12/20 07:00:00.1, 99\n")      # shared
        self.leg(out, "speed/fresh_2mm/B2", exit=-9, record_written=None)                     # crashed
        self.record(out, "speed/splash_4mm/A1", ("scene", "performance", "elapsed_s"), lambda v: v * 1.05)            # A differs from itself too much
        (out / "tank/B_order_1/end.txt").unlink()                                             # cut off
        self.record(out, "limits/B/splash_4mm", ("case", "wcsph", c.OPTION), None)            # ran without the option
        self.leg(out, "limits/B/ring_2mm", exit=1, record_written=None)                       # refused by the card
        self.record(out, "limits/B/blob_flight", ("code_revision",), "b" * 40)                # another program
        self.assertEqual(self.judge(out)[0], 70)
        again = {"limits/A/rest_4mm", "limits/B/splash_4mm", "limits/B/ring_2mm", "limits/B/blob_flight", "tank/B_order_1", *(f"speed/{n}/{q}" for n in ("fresh_2mm", "splash_4mm") for q in ("A1", "B1", "A2", "B2"))}
        stamp = lambda: {p.parent.relative_to(out).as_posix(): p.stat().st_mtime_ns for g in ("speed/*/*/record.json", "limits/*/*/record.json", "tank/*/result.json") for p in out.glob(g)}
        before = stamp()
        self.ends(self.call("--resume", out), 0, "kept")
        self.assertEqual([x for x in self.calls() if x.startswith("run ")], [self.TIMED])     # neither build nor tests
        after = stamp()
        self.assertEqual({k for k in after if after[k] != before.get(k)}, again)
        self.assertTrue((out / "attempts/1/speed/fresh_2mm/B2/leg.json").exists())

    def test_resume_keeps_an_unwelcome_answer(self):
        out = self.copy(build=True)
        self.record(out, "limits/B/mixed_2mm" if (out / "limits/B/mixed_2mm").exists() else "speed/mixed_2mm/B1", ("scene", "circulation", "ledger", "excluded"), 2)
        self.ends(self.call("--resume", out), 1, "mixed_2mm runaways with the option: fails, new")
        self.assertFalse((out / "attempts").exists())

    def test_a_changed_program_is_refused(self):
        out = self.copy(build=True)
        (out / "cases_B/rest_4mm.json").write_text("{}")
        self.ends(self.call("--resume", out), 4)

    # ---- the word after changes to the files of the first check

    def copy(self, build=False):
        out = self.c.tmp / self.id().rsplit(".", 1)[1]
        shutil.rmtree(out, ignore_errors=True)
        shutil.copytree(self.done, out, ignore=None if build else shutil.ignore_patterns("build"))
        return out

    def record(self, out, d, path, value, file="record.json"):
        """One place of a record: a new value, a function of the old one, or None: taken out."""
        p = out / d / file
        r = o = json.loads(p.read_text())
        for k in path[:-1]:
            o = o[k]
        if value is None:
            del o[path[-1]]
        else:
            o[path[-1]] = value(o[path[-1]]) if callable(value) else value
        p.write_text(json.dumps(r))

    def leg(self, out, d, **what):
        p = out / d / "leg.json"
        p.write_text(json.dumps(json.loads(p.read_text()) | what))

    def judge(self, out):
        s, text = json.loads((self.c.repo / "validation/metrics/small_set/cases.json").read_text()), io.StringIO()
        with unittest.mock.patch.object(c.run, "load_set", lambda: copy.deepcopy(s)), contextlib.redirect_stdout(text), contextlib.redirect_stderr(text):
            return c.main(["judge", str(out)]), text.getvalue()

    def is_(self, code, why, *changes):
        """Exit code and one reason after changes: functions of the folder, or (run folder, path in its record, value)."""
        out = self.copy()
        for q in changes:
            q(out) if callable(q) else self.record(out, *q)
        got, text = self.judge(out)
        self.assertEqual(got, code, text)
        self.assertIn(why, text)
        if code != 70 or (out / "result.json").exists():
            self.assertEqual(json.loads((out / "result.json").read_text())["exit"], code)
        return text

    def test_word_of_the_speed(self):
        set_, speed = c.run.load_set()["cases"], json.loads((self.done / "result.json").read_text())["speed"]

        def slower(n, f, *q):
            """The step loop of these runs takes f times as long; the time on the clock also holds that of the start state."""
            loop = set_[n]["particles"] * set_[n]["steps"] / speed[n]["psps"][q[0][0]]
            return [(f"speed/{n}/{x}", ("scene", "performance", "elapsed_s"), lambda v: v + (f - 1) * loop) for x in q]
        self.is_(1, "mixed_2mm gained 1.250 and 1.250, 1.3 is asked", *slower("mixed_2mm", 1.2, "B1", "B2"))
        self.is_(3, "mixed_2mm gained 1.292 and 1.307", *slower("mixed_2mm", 1.161, "B1"), *slower("mixed_2mm", 1.148, "B2"))
        self.is_(3, "speed of mixed_2mm: the two runs of B differ", *slower("mixed_2mm", 1.1, "B1"))
        self.is_(1, "fresh_2mm lost speed", *slower("fresh_2mm", 1.04, "B1", "B2"))
        self.is_(0, "kept", *slower("splash_4mm", 1.015, "B1", "B2"))

    def test_word_of_the_answers(self):
        def torque(d, f):
            """In the record, and in the form the judge has made of it (run.figures): that one is read when it is there."""
            def change(out):
                self.record(out, d, ("scene", "body_loads", "bodies"), lambda bodies: [b | {"series": [[r[0], r[1], r[2] * f, *r[3:]] for r in b["series"]]} for b in bodies])
                self.record(out, d, ("disk",), lambda rows: [[r[0], r[1], r[2] * f] for r in rows], "watch/record.json")
            return change
        for n, d in (("mixed_2mm", "speed/mixed_2mm/B2"), ("splash_4mm", "speed/splash_4mm/B1"), ("splash_4mm", "limits/B/splash_4mm")):
            limit = c.run.load_set()["parity"]["tolerance"][n]["torque_nm"]["relative"]
            self.is_(0, "kept", torque(d, 1 + 0.9 * limit))
            self.assertIn("**outside**", self.is_(1, f"- broken: {n} ", torque(d, 1 + 1.2 * limit)))
        ledger = ("scene", "circulation", "ledger", "excluded")
        self.is_(1, "mixed_2mm runaways with the option: fails, new", ("speed/mixed_2mm/B1", ledger, 2))
        self.is_(3, "mixed_2mm runaways with the option: fails, new", ("speed/mixed_2mm/B1", ledger, 2), ("speed/mixed_2mm/A1", ledger, 2))      # then the set itself is out of order

    def test_word_of_a_run_that_does_not_count(self):
        shared = lambda d: lambda out: (out / d / "apps.csv").write_text("2026/12/20 07:00:00.1, 77\n2026/12/20 07:00:00.1, 99\n")
        for d in ("speed/mixed_2mm/A2", "speed/fresh_2mm/B1", "limits/A/rest_4mm", "limits/B/ring_2mm", "limits/B/blob_flight", "tank/A_order_0/card", "tank/B_order_2/card"):
            with self.subTest(d):
                self.is_(3, f"{d.removesuffix('/card')}: another process was on the card", shared(d))
        for d in ("speed/splash_4mm/B2", "limits/A/blob_flight"):
            self.is_(3, f"{d} late: over the time limit", lambda out: self.leg(out, d, exit=-15, timed_out=True))
            self.is_(3, f"{d} missing", lambda out: shutil.rmtree(out / d))
        self.is_(3, "tank/B_order_0 missing", lambda out: shutil.rmtree(out / "tank/B_order_0"))
        self.is_(3, "tank/B_order_0 late", lambda out: (out / "tank/B_order_0/end.txt").write_text("over the time limit of 900 s\n"), lambda out: (out / "tank/B_order_0/result.json").unlink())
        # A number from a run that does not count breaks nothing.
        self.is_(3, "another process", ("limits/B/splash_4mm", ("scene", "circulation", "ledger", "excluded"), 2), shared("limits/B/splash_4mm"))

    def test_option_and_program_are_read_from_the_records(self):
        w_ = ("case", "wcsph")
        self.is_(3, f"speed/mixed_2mm/B1: its record says no {c.OPTION}", ("speed/mixed_2mm/B1", (*w_, c.OPTION), None))
        self.is_(3, f"speed/mixed_2mm/A1: its record says {c.OPTION}", ("speed/mixed_2mm/A1", (*w_, c.OPTION), True))
        self.is_(3, f"limits/B/ring_2mm: its record says no {c.OPTION}", ("limits/B/ring_2mm", ("couette", "params", c.OPTION), None))
        self.is_(3, f"speed/fresh_2mm/A2: its record says no {c.REACH}", ("speed/fresh_2mm/A2", (*w_, c.REACH), None))
        self.is_(3, "does not say that the oil was kept in order", ("speed/splash_4mm/A2", ("scene", "cell_order"), None))
        self.is_(3, f"made by {'b' * 40}", ("limits/A/blob_flight", ("code_revision",), "b" * 40))
        self.is_(3, f"program {'b' * 40}", ("tank/A_order_1", ("code_revision",), "b" * 40, "result.json"))
        self.is_(3, f"tank/A_order_1: its record says {c.OPTION}", ("tank/A_order_1", (*w_, c.OPTION), True, "result.json"))
        self.is_(3, "another case", ("tank/B_order_1", (*w_, c.OPTION), None, "result.json"))
        self.is_(3, "the option did nothing", ("speed/fresh_2mm/B1", ("scene", "final_state_fnv1a64"), "A"))

    def test_a_program_that_stops_itself_and_a_crash(self):
        def stops(d, why, **leg):
            def change(out):
                (out / d / "run.log").write_text(f"scene: 3 steps to t = 1 s\n{why}\n")
                self.leg(out, d, **{"exit": 1, "record_written": None, **leg})
            return change
        guard, gone = "error: max |u| = 11 m/s exceeds 0.1 c0 = 10 m/s at step 7: sound speed assumption broken", "error: DriverError(CUDA_ERROR_LAUNCH_FAILED)"
        self.is_(1, "limits/B/rest_4mm was stopped by the program", stops("limits/B/rest_4mm", guard))
        self.is_(3, "limits/B/rest_4mm was stopped by the program", stops("limits/B/rest_4mm", guard), stops("limits/A/rest_4mm", guard))
        self.is_(70, "fault: limits/B/rest_4mm", stops("limits/B/rest_4mm", gone))
        self.is_(70, "fault: speed/fresh_2mm/A1", stops("speed/fresh_2mm/A1", "", exit=-11))
        self.is_(70, "fault: limits/B/rest_4mm", stops("limits/B/rest_4mm", gone), ("speed/mixed_2mm/B1", ("scene", "circulation", "ledger", "excluded"), 2))    # a broken rule does not hide it
        tank = lambda d, why: lambda out: (self.record(out, d, ("stopped",), why, "result.json"), (out / d / "end.txt").write_text("exit 1\n"))
        self.is_(1, "tank/B_order_2 was stopped by the program", tank("tank/B_order_2", guard))
        self.is_(70, "fault: tank/B_order_2", tank("tank/B_order_2", gone))

    def test_what_cannot_be_read_is_never_a_word(self):
        for d in ("speed/mixed_2mm/B1/record.json", "limits/A/ring_2mm/record.json", "limits/B/rest_4mm/leg.json", "tank/A_order_0/result.json"):
            with self.subTest(d):
                self.is_(70, "fault", lambda out: (out / d).write_text("{"))
        self.is_(70, "Traceback", lambda out: (out / "run.json").write_text("{"))
        out = self.copy()
        (out / "run.json").unlink()
        self.assertEqual(self.judge(out)[0], 70)
        self.assertFalse((out / "result.json").exists() or (out / "table.md").exists(), "the old result must not outlive the judge")

    def test_launcher_does_not_believe_a_judge_that_crashed(self):
        out = self.copy(build=True)
        check = out / "build/head/validation/runs/M1-115/shift_f32/check_shift.py"
        check.write_text(check.read_text().replace('    for p in ("result.json", "table.md"):', '    sys.exit(0)\n    for p in ("result.json", "table.md"):'))
        self.ends(self.call("--resume", out), 70, "FAULT: no word")
        self.assertFalse((out / "result.json").exists())

    def test_word_of_the_still_water(self):
        errors = lambda d, pct: (d, ("pressure_samples",), [{"relative_error": pct / 100, "measured_pa": 1.0}] * 3, "result.json")
        b = [errors(f"tank/B_order_{k}", 2.1) for k in range(3)]
        self.is_(3, "with the option in orders [1]", b[1])                                    # one run alone: the order moves it by 0.3 points
        self.is_(1, "with the option in orders [0, 1], without it in []", *b[:2])
        self.is_(3, "with the option in orders [0, 1], without it in [2]", *b[:2], errors("tank/A_order_2", 2.1))
        self.is_(0, "kept", errors("tank/A_order_0", 2.1))
        lost = lambda d: (d, ("inside_tank",), 15999, "result.json")
        self.is_(1, "lost particles with the option in orders [2]", lost("tank/B_order_2"))
        self.is_(3, "lost particles with the option in orders [2], without it in [0]", lost("tank/B_order_2"), lost("tank/A_order_0"))

        def fast(out):
            p = out / "tank/B_order_0/history.csv"
            rows = p.read_text().splitlines()
            p.write_text("\n".join([rows[0], *(",".join([q.split(",")[0], "9.0", *q.split(",")[2:]]) for q in rows[1:])]) + "\n")
        self.assertIn("9000", self.is_(0, "kept", fast))                                      # reported, and no word

    def test_blob_flight_word_carried_by_centre_only(self):
        import numpy as np

        def move_last(d, shift_fn):
            def change(out):
                rec = json.loads((out / d / "record.json").read_text())
                dp = rec["case"]["spacing_m"]
                p = sorted((out / d / "record_states").glob("state_*.bin"))[-1]
                raw = p.read_bytes()
                n_p, time_s = struct.unpack("<dd", raw[:16])
                a = np.frombuffer(raw[16:], dtype="<f4").reshape(int(n_p), 7).copy()
                shift_fn(a, dp)
                p.write_bytes(struct.pack("<dd", n_p, time_s) + a.tobytes())
            return change

        def spread_two(a, dp):
            a[0, 0] += 1.7 * dp
            a[1, 0] -= 1.7 * dp

        def shift_all(a, dp):
            a[:, 0] += 0.2 * dp

        # Both A and B miss worst_place_off_spacings (1.7 > 1) while centre_off_parabola_spacings passes (<= 0.1): still kept, and both values reported.
        out = self.copy()
        move_last("limits/A/blob_flight", spread_two)(out)
        move_last("limits/B/blob_flight", spread_two)(out)
        got, text = self.judge(out)
        self.assertEqual(got, 0, text)
        self.assertIn("kept", text)
        self.assertIn("worst_place_off_spacings", text)
        lim = json.loads((out / "result.json").read_text())["limits"]["blob_flight"]["worst_place_off_spacings"]
        self.assertGreater(lim["A"], 1.5)
        self.assertGreater(lim["B"], 1.5)
        # centre_off_parabola_spacings carries the word: B misses while A passes -> rejected; both miss -> cannot be told.
        self.is_(1, "blob_flight centre_off_parabola_spacings with the option: fails, new", move_last("limits/B/blob_flight", shift_all))
        self.is_(3, "blob_flight centre_off_parabola_spacings with the option: fails, new", move_last("limits/A/blob_flight", shift_all), move_last("limits/B/blob_flight", shift_all))

    def test_card_error_and_wrong_steps_are_faults_not_own_stop(self):
        # CUB sort cudaError 2 written into circulation.stopped (with record_written and exit 1) must be a fault (70), never rejected (1).
        self.is_(70, "fault: speed/mixed_2mm/B1",
                 ("speed/mixed_2mm/B1", ("scene", "circulation", "stopped"), "CUB SortPairs returned cudaError 2"),
                 lambda out: self.leg(out, "speed/mixed_2mm/B1", exit=1))
        # Wrong step count (100 fewer steps than asked) with record_written and exit 0 must be a fault (70), never rejected (1).
        self.is_(70, "fault: speed/mixed_2mm/B1",
                 ("speed/mixed_2mm/B1", ("scene", "steps_done"), lambda v: v - 100))
        # cudaError 2 in tank_h40 result.json stopped field must be a fault (70), never rejected (1).
        self.is_(70, "fault: tank/B_order_2",
                 ("tank/B_order_2", ("stopped",), "cell order: CUB DeviceSelect returned cudaError 2", "result.json"),
                 lambda out: (out / "tank/B_order_2/end.txt").write_text("exit 1\n"))
        # A faulted speed run is not settled, so --resume repeats it rather than keeping it.
        out = self.copy()
        self.record(out, "speed/mixed_2mm/B1", ("scene", "circulation", "stopped"), "CUB SortPairs returned cudaError 2")
        self.leg(out, "speed/mixed_2mm/B1", exit=1)
        s = json.loads((self.c.repo / "validation/metrics/small_set/cases.json").read_text())
        meta = json.loads((out / "run.json").read_text())
        self.assertFalse(c.settled(s, out, meta, "speed/mixed_2mm"))

    def test_recorded_cases_must_match_apart_from_option(self):
        self.is_(3, "wall_map_half", ("speed/mixed_2mm/B1", ("case", "wcsph", "wall_map_half"), True))
        self.is_(3, "wall_map_half", ("limits/B/rest_4mm", ("case", "wcsph", "wall_map_half"), True))
        self.is_(3, "wall_map_half", ("limits/B/ring_2mm", ("case", "wcsph", "wall_map_half"), True))
        self.is_(3, "wall_map_half", ("limits/B/ring_2mm", ("couette", "params", "wall_map_half"), True))
        self.is_(3, "wall_map_half", ("limits/B/blob_flight", ("case", "wcsph", "wall_map_half"), True))
        self.is_(3, "wall_map_half", ("tank/B_order_0", ("case", "wcsph", "wall_map_half"), True, "result.json"))

    def test_saved_states_errors_are_a_fault(self):
        self.is_(70, "states could not be saved", ("limits/B/rest_4mm", ("scene", "saved_states", "errors"), ["No space left on device (os error 28)"]))
        self.is_(70, "states could not be saved", ("speed/mixed_2mm/B1", ("scene", "saved_states", "errors"), ["No space left on device (os error 28)"]))
        out = self.copy()
        self.record(out, "limits/B/rest_4mm", ("scene", "saved_states", "errors"), ["No space left on device (os error 28)"])
        s = json.loads((self.c.repo / "validation/metrics/small_set/cases.json").read_text())
        meta = json.loads((out / "run.json").read_text())
        self.assertFalse(c.settled(s, out, meta, "limits/B/rest_4mm"))


if __name__ == "__main__":
    unittest.main()
