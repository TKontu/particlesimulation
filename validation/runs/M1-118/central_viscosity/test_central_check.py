#!/usr/bin/env python3
"""Host tests of the card check of the central viscosity form: the launcher once from call to word with stand-ins for gq, cargo, card and program, then the word
after changes to what it wrote. MADE-UP records. LLM-built (R26/A73), not expert-reviewed. usage: python3 test_central_check.py"""
import contextlib, copy, io, json, os, pathlib, shutil, subprocess, sys, time, unittest

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path[:0] = [str(HERE), str(ROOT / "validation/metrics/small_set")]
import check_central as c
import test_small_set as t

RINGS = {"couette_050": dict(torque=-0.008, profile=0.0204), "couette_100": dict(torque=0.0227, profile=0.02)}
TESTS = "".join(f"test gpu::{n} ... ok\n" for n in c.OWN_TESTS) + "test result: ok. 5 passed; 0 failed; 0 ignored; 0 measured\n"


def program(argv, revision):
    """The made-up program of the small set, which also knows the four runs of this check and writes what the judge reads of the new form."""
    path = pathlib.Path(argv[1])
    entries, load = json.loads((path.parent / "entries.json").read_text()), t.run.load_set
    t.run.load_set = lambda: (s := load()) | {"cases": s["cases"] | entries}
    t.GOOD |= {n: dict(q, psps=1.5e6) for n, q in RINGS.items()} | {n: t.GOOD["splash_4mm"] for n in ("splash_locked", "splash_central")}
    code = t.program(argv, {"live": True, "revision": revision})
    if "--out" not in argv:
        return code
    out = pathlib.Path(argv[argv.index("--out") + 1])
    rec, (block, case) = json.loads(out.read_text()), next(iter(json.loads(path.read_text()).items()))
    if block == "couette":
        q, exact = RINGS[path.stem], 0.0016755
        rec[block] |= {"params": case["wcsph"], "torque": {"inner_relative_error": q["torque"], "inner_per_length_n": -exact * (1 + q["torque"]), "outer_per_length_n": exact * (1 + q["torque"]) * 1.0002, "outer_over_inner": -1.0002,
                       "analytic_magnitude_n": exact}, "profile": [{"radius_m": r, "error_over_omega_r1": q["profile"] - abs(r - 0.012)} for r in case["sample_radii_m"]]}
    if case["wcsph"]["viscosity_form"] == "monaghan_central":
        rec[block].setdefault("wall_map", {})["central_viscosity"] = {"viscosity_form": "monaghan_central", "bytes": 7}
    out.write_text(json.dumps(rec))
    return code


CARGO = f"""
import os, pathlib, shutil
open(os.environ["GQ_LOG"], "a").write(f"{{os.environ.get('CUDA_VISIBLE_DEVICES', 'no card')}} cargo {{' '.join(sys.argv[1:])}}\\n")
if sys.argv[1] == "build":
    os.makedirs("target/release")
    shutil.copy(os.environ["STAND_IN"], "target/release/particlesimulation")
elif "--no-run" not in sys.argv:
    import time
    mine, seen = pathlib.Path(os.environ["GQ_LOG"]).with_name("test_pid"), pathlib.Path.cwd().parents[1] / "gpu_tests_card/apps.csv"
    mine.write_text(str(os.getpid()))
    end = time.time() + 20
    while not os.environ.get("SMI_BLIND") and str(os.getpid()) not in seen.read_text() and time.time() < end: time.sleep(0.05)
    time.sleep(0.3)
    mine.unlink()
    text = {TESTS!r}
    print(text.replace("0 failed", "1 failed") if os.environ.get("GPU_TESTS_FAIL") else text)
    sys.exit(101 if os.environ.get("GPU_TESTS_FAIL") else 0)
"""
# As that of test_small_set.py, and for the GPU tests it names the process of the test program, and with SMI_FOREIGN another one.
SMI = """
import os, pathlib, sys, time
a = " ".join(sys.argv)
if "--query-gpu=name" in a: print("NVIDIA RTX A2000 12GB")
elif "--query-compute-apps=pid" in a: print("")
elif "gpu_tests_card" in os.readlink("/proc/self/fd/1"):
    if os.environ.get("SMI_BLIND"): sys.exit("no answer")
    mine = pathlib.Path(os.environ["GQ_LOG"]).with_name("test_pid")
    while not (mine.exists() and mine.read_text()): time.sleep(0.02)
    if os.environ.get("SMI_FOREIGN"): print("2026/12/20 07:00:00.1, 1", flush=True)
    print(f"2026/12/20 07:00:00.1, {mine.read_text()}", flush=True)
    time.sleep(600)
else:
    from test_small_set import smi_lines
    print("2026/12/20 07:00:00.1, 77" if "compute-apps" in a else smi_lines(time.time() - 400, time.time() + 60), end="\\n", flush=True)
    time.sleep(600)
"""


class Cases(unittest.TestCase):
    def test_what_each_run_changes(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            cases, s = c.make(pathlib.Path(d) / "x")
            base = {n: json.loads(p.read_text()) for n, p in t.run.write_cases(t.run.load_set(), ["couette_050", "splash_4mm"], pathlib.Path(d) / "y").items()}
        self.assertEqual(cases["splash_locked"], base["splash_4mm"])
        for name, which, block in (("couette_050", "couette_050", "couette"), ("couette_100", "couette_050", "couette"), ("splash_central", "splash_4mm", "scene")):
            a, b = copy.deepcopy(cases[name][block]), base[which][block]
            self.assertEqual({k: a["wcsph"].get(k) for k in c.FORM}, c.FORM)
            for k in c.FORM:
                if k in b["wcsph"]:
                    a["wcsph"][k] = b["wcsph"][k]
                else:
                    del a["wcsph"][k]
            differ = {k: a[k] for k in a if a[k] != b[k]}
            self.assertEqual((differ, a.keys()), (c.COARSE if name == "couette_100" else {}, b.keys()), name)
        fine, coarse = cases["couette_050"]["couette"], cases["couette_100"]["couette"]
        self.assertEqual((c.ring_particles(fine), c.ring_steps(fine)), (37700, 10667))         # as the small set says, from a real run
        h = coarse["wcsph"]["h_ratio"] * coarse["spacing_m"]                                  # what the program asks for: couette.rs validate, neighbours.rs set_periodic_z
        self.assertTrue(all(coarse["r_inner_m"] + 2 * h <= r + 1e-12 and r <= coarse["r_outer_m"] - 2 * h + 1e-12 for r in coarse["sample_radii_m"]))
        self.assertGreaterEqual(coarse["length_z_m"], 3 * 2 * h)
        limits = {k: v["limit"] for k, v in s["cases"]["couette_050"]["checks"].items()}
        self.assertEqual((limits, s["cases"]["couette_100"]["checks"]), ({"profile_error_pct": {"at_most": 3}, "torque_error_pct": {"at_most": 3}}, {}))

    def test_predictions_are_those_of_the_desk_study(self):
        q = json.loads((ROOT / "validation/runs/M1-118/shear_torque/summary.json").read_text())
        text = json.dumps(q)
        for v in ("2.27", "-0.8"):
            self.assertIn(v, text)
        rules = (HERE / "RULES.md").read_text()
        for v in ("-0.8 % | 1.0 points", "+2.0 % | 0.5 points", "+2.3 % | 1.0 points", "equal | 0.1 %", "0 to +7.6 %"):
            self.assertIn(v, rules)

    def test_the_tests_it_asks_for_exist(self):
        text = "".join((ROOT / f"crates/particlesimulation/tests/{n}.rs").read_text() for n in ("gpu_wall_map", "gpu_wall_reach"))
        for n in c.OWN_TESTS:
            self.assertIn(f"fn {n}()", text)

    def test_splash_change(self):
        row = lambda v: {"counts": True, "checks": {"torque_nm": {"value": v}}}
        for v, want in ((0.1447, True), (0.1600, True), (0.1640, False), (0.1370, False)):
            self.assertEqual(c.splash_change({"splash_locked": row(0.1447), "splash_central": row(v)})["as_expected"], want, v)
        self.assertIsNone(c.splash_change({"splash_locked": row(0.1447), "splash_central": {"counts": False}}))


class Check(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.q = q = t.Commands
        q.setUpClass()
        cls.addClassCleanup(q.tearDownClass)
        runs = q.repo / "validation/runs"                                                     # this folder itself must be in it, not a link to the real one
        runs.unlink()
        (runs / "M1-118").mkdir(parents=True)
        for p in (ROOT / "validation/runs").iterdir():
            if p.name != "M1-118":
                (runs / p.name).symlink_to(p)
        for p in (ROOT / "validation/runs/M1-118").iterdir():
            if p.name != HERE.name:
                (runs / "M1-118" / p.name).symlink_to(p)
        shutil.copytree(HERE, runs / "M1-118" / HERE.name, ignore=shutil.ignore_patterns("__pycache__"))
        git = lambda *a: subprocess.run(["git", "-C", str(q.repo), "-c", "user.name=t", "-c", "user.email=t", *a], check=True, capture_output=True, text=True).stdout.strip()
        git("add", "-A")
        git("commit", "-q", "-m", "head")
        cls.script = runs / "M1-118" / HERE.name / "run_central_check.sh"
        q.tool("cargo", CARGO)
        q.tool("nvidia-smi", SMI)
        cls.program = q.tool("program_central", f"sys.path.insert(0, {str(HERE)!r})\nimport test_central_check\nsys.exit(test_central_check.program(sys.argv[1:], {git('rev-parse', 'HEAD')!r}))\n")
        cls.done = q.tmp / "check/out"
        cls.first = cls.call(cls.done)

    @classmethod
    def call(cls, *a, **env):
        return cls.q.call(cls.q, *a, tool=["bash", str(cls.script)], lease=False, STAND_IN=str(cls.program), **env)

    def test_launcher(self):
        r = self.first
        logs = "".join(p.read_text() for p in self.done.glob("*.log")) if self.done.exists() else ""
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr + logs)
        q = json.loads((self.done / "result.json").read_text())
        self.assertEqual((q["answer"]["word"], q["answer"]["why"], q["splash_torque"]["change_pct"]), ("kept", [], 0.0))
        self.assertEqual([len(v) for v in q["answer"]["predictions"].values()], [3, 1])
        self.assertIn("Word by RULES.md: kept", (self.done / "table.md").read_text())
        log = (self.q.tmp / "gq.log").read_text().splitlines()
        self.assertEqual([x.split(" -n ")[0] for x in log if x.startswith("run ")][:2], ["run -c cpu:8 -e 20m", "run -c gpu.a2000 -c cpu:4 -e 80m"])
        self.assertEqual([x for x in log if " cargo " in x][:3], ["no card cargo build --release --locked", "no card cargo test --workspace --features gpu --locked --no-run", "2 cargo test --workspace --features gpu --locked --no-fail-fast"])
        self.assertEqual(self.call(self.done).returncode, 2)                                   # never over an earlier result

    def test_who_is_on_the_card_during_the_gpu_tests(self):
        own = json.loads((self.done / "gpu_tests_card/own.json").read_text())
        self.assertEqual((own["logger_ran"], len(own["pids"]) >= 2, c.alone(self.done / "gpu_tests_card")), (True, True, True), own)     # timeout(1) and the tests below it
        for env, code, why in ((dict(SMI_FOREIGN="1", GPU_TESTS_FAIL="1"), 3, "another process was on the card during the GPU tests"), (dict(SMI_BLIND="1"), 3, "not known whether the card was shared"),
                               (dict(GPU_TESTS_FAIL="1"), 1, "1 GPU tests failed")):
            with self.subTest(env=env):
                out = self.q.tmp / "_".join(env)
                r = self.call(out, **env)
                self.assertEqual((r.returncode, why in r.stdout), (code, True), r.stdout + r.stderr)
                self.assertEqual((out / "gpu_tests.exit").read_text().strip(), "101" if "GPU_TESTS_FAIL" in env else "0")

    def test_the_watch_ends_what_it_started(self):
        d, pid = self.q.tmp / "ended", self.q.tmp / "ended.pid"
        env = {**os.environ, "PATH": f"{self.q.bin}:{os.environ['PATH']}", "GQ_LOG": str(self.q.tmp / "ended.log"), "CUDA_VISIBLE_DEVICES": "2"}
        p = subprocess.Popen([sys.executable, str(HERE / "check_central.py"), "watch", str(d), "timeout", "60", "sh", "-c", f"echo $$ > {pid}; exec sleep 60"], env=env)
        end = time.time() + 20
        while not (pid.exists() and pid.read_text().strip()) and time.time() < end:
            time.sleep(0.05)
        p.terminate()
        self.assertEqual(p.wait(30), 143)
        end = time.time() + 10
        while (gone := not pathlib.Path(f"/proc/{pid.read_text().strip()}").exists()) is False and time.time() < end:
            time.sleep(0.05)
        self.assertTrue(gone)

    def test_dry_run_writes_nothing(self):
        before = sorted(self.q.tmp.rglob("*"))
        r = self.call("--dry-run", self.q.tmp / "dry")
        self.assertEqual((r.returncode, r.stdout.count("record.json"), r.stdout.count("-c gpu.a2000"), "would be refused" in r.stdout), (0, 4, 1, False), r.stdout + r.stderr)
        self.assertEqual(sorted(self.q.tmp.rglob("*")), before)
        self.assertEqual([self.call(*a).returncode for a in ((), ("--wrong",), (self.q.repo / "out",))], [2, 2, 2])

    def test_no_lease_or_wrong_card(self):
        for env, why in ((dict(NO_LEASE="1"), "no gq lease"), (dict(GQ_CARD="1"), "only GPU 2 or 4")):
            r = self.call(self.q.tmp / why.replace(" ", "_"), **env)
            self.assertEqual((r.returncode, why in r.stdout), (7, True), r.stdout + r.stderr)

    def word(self, change):
        out = self.q.tmp / "changed"
        shutil.rmtree(out, ignore_errors=True)
        shutil.copytree(self.done, out, ignore=shutil.ignore_patterns("build"))
        change(out)
        with contextlib.redirect_stdout(io.StringIO()):
            code = c.judge(out)
        a = json.loads((out / "result.json").read_text())["answer"]
        self.assertEqual(code, c.WORDS[a["word"]])
        return a["word"], " | ".join(a["why"])

    def is_(self, word, why, *changes):
        with self.subTest(word=word, why=why):
            got, said = self.word(lambda out: [f(out) for f in changes])
            self.assertEqual((got, why in said), (word, True), said)

    def test_words(self):
        def record(name, f):
            def change(out):
                p = out / name / "record.json"
                r = json.loads(p.read_text())
                f(r)
                p.write_text(json.dumps(r))
            return change

        def ring(name, torque=None, profile=None, at=None, ratio=None):
            def f(r):
                q = r["couette"]
                if torque is not None:
                    q["torque"]["inner_relative_error"] = q["acceptance"]["torque_relative_error"] = torque
                if ratio:
                    q["torque"]["outer_over_inner"] = -ratio
                if profile is not None:
                    q["acceptance"]["profile_max_abs_error_over_omega_r1"] = abs(profile)
                    q["profile"] = [{"radius_m": x, "error_over_omega_r1": profile if x == (at or 0.012) else 0.0} for x in (0.012, 0.013, 0.014)]
            return record(name, f)

        def stop(name, last, written=False):
            def change(out):
                leg = json.loads((out / name / "leg.json").read_text())
                (out / name / "leg.json").write_text(json.dumps(leg | {"record_written": None, "exit": 1}))
                (out / name / "run.log").write_text(f"couette: 5 steps to t = 1 s\n{last}\n")
            return change

        gone = lambda name: lambda out: shutil.rmtree(out / name)
        tests = lambda text, code="0": lambda out: ((out / "gpu_tests.log").write_text(text), (out / "gpu_tests.exit").write_text(code + "\n"))
        blown = "error: max |u| = 10.1 m/s exceeds 0.2 c0 = 10 m/s at step 12: sound speed assumption broken"
        fails = lambda r: r["scene"]["acceptance"].update({"pass": False})

        self.is_("kept", "")
        self.is_("kept", "", ring("couette_050", 0.0019))                                      # margin 1.0 about -0.8
        for torque in (0.0021, -0.0181, 0.0083, 0.0299, -0.0299):                              # inside the limit, off the prediction, from both sides
            self.is_("cannot be told", "couette_050 misses a prediction: torque", ring("couette_050", torque))
        for torque in (0.0301, -0.0301):
            self.is_("rejected", "misses a limit: torque_error_pct", ring("couette_050", torque))
        known = t.run.known_failure(t.run.load_set(), "couette_050", "torque_error_pct")       # the locked form; no excuse here
        self.assertIsNotNone(known)
        for torque in (-known["last"] / 100, -0.20, -0.45):
            self.is_("rejected", "misses a limit: torque_error_pct", ring("couette_050", torque))
        self.is_("kept", "", ring("couette_050", profile=0.0249))
        for profile, at in ((0.0251, None), (0.0149, None), (0.0299, None), (-0.0204, None), (0.0204, 0.013)):      # the last two: the other sign, another place
            self.is_("cannot be told", "couette_050 misses a prediction: largest profile error", ring("couette_050", profile=profile, at=at))
        self.is_("rejected", "misses a limit: profile_error_pct", ring("couette_050", profile=-0.0301))
        self.is_("rejected", "misses a limit: profile_error_pct", ring("couette_050", profile=0.031))
        for ratio in (1.0011, 0.9989):
            self.is_("cannot be told", "inner and outer torque", ring("couette_050", ratio=ratio))
        self.is_("cannot be told", "couette_100 misses its prediction", ring("couette_100", -0.02))
        self.is_("rejected", "misses a limit", ring("couette_050", -0.377), ring("couette_100", -0.02))
        for name in ("couette_050", "couette_100"):
            self.is_("rejected", f"the program stopped {name}", stop(name, blown))
            self.is_("cannot be told", f"{name}: stopped", stop(name, "Killed"))
        for name in c.RUNS:
            self.is_("cannot be told", f"{name}: missing", gone(name))
        self.is_("rejected", "the program stopped the splash with the form only", stop("splash_central", blown))
        self.is_("cannot be told", "splash_locked: stopped", stop("splash_central", blown), stop("splash_locked", blown))
        self.is_("rejected", "program_checks passes without the form and fails with it", record("splash_central", fails))
        self.is_("kept", "", record("splash_central", fails), record("splash_locked", fails))  # it failed before too
        self.is_("rejected", "1 GPU tests failed", tests(TESTS.replace("0 failed", "1 failed"), "101"))
        self.is_("rejected", "1 GPU tests failed", tests(TESTS.replace("0 failed", "1 failed"), "101"), gone("couette_100"))
        card = lambda name, text: lambda out: (out / "gpu_tests_card" / name).write_text(text) if text is not None else (out / "gpu_tests_card" / name).unlink()
        failed, shared = tests(TESTS.replace("0 failed", "1 failed"), "101"), card("apps.csv", "x, 4242\n")
        self.is_("cannot be told", "another process was on the card during the GPU tests", shared)
        self.is_("cannot be told", "another process was on the card during the GPU tests | 1 GPU tests failed", shared, failed)
        self.is_("rejected", "misses a limit", shared, failed, ring("couette_050", -0.377))    # what the rings say still counts
        for unknown in (card("apps.csv", ""), card("apps.csv", None), card("own.json", None), lambda out: shutil.rmtree(out / "gpu_tests_card")):
            self.is_("cannot be told", "not known whether the card was shared during the GPU tests", unknown)
            self.is_("cannot be told", "1 GPU tests failed", unknown, failed)
        self.is_("cannot be told", "the GPU tests did not run to their end", tests(TESTS, "124"))
        self.is_("cannot be told", "the GPU tests did not run to their end", lambda out: (out / "gpu_tests.log").unlink())
        self.is_("cannot be told", c.OWN_TESTS[1], tests(TESTS.replace(f"test gpu::{c.OWN_TESTS[1]} ... ok\n", "")))

    def test_runs_that_do_not_count(self):
        def record(name, f):
            def change(out):
                p = out / name / "record.json"
                r = json.loads(p.read_text())
                f(r)
                p.write_text(json.dumps(r))
            return change
        for name, f, why in (("couette_050", lambda r: r.update(code_revision="b" * 40), "made by"), ("couette_050", lambda r: r["couette"]["params"].update(viscosity_form="morris"), "not the form asked for"),
                             ("couette_100", lambda r: r["couette"]["wall_map"].pop("central_viscosity"), "does not name the form"), ("splash_central", lambda r: r["scene"]["wall_map"].pop("central_viscosity"), "does not name the form"),
                             ("splash_locked", lambda r: r["case"]["wcsph"].update(viscosity_form="monaghan_central"), "not the form asked for"), ("couette_050", lambda r: r["device"].update(name="NVIDIA GeForce RTX 3090"), "ran on")):
            self.is_("cannot be told", why, record(name, f))
        self.is_("cannot be told", "another process", lambda out: (out / "couette_050/apps.csv").write_text("x, 77\nx, 78\n"))


if __name__ == "__main__":
    unittest.main()
