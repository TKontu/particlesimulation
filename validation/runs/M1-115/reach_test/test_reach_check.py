#!/usr/bin/env python3
"""Host tests of the reach-test check: the whole launcher with stand-ins for gq, cargo, card and program, and the word. MADE-UP records. LLM-built (R26/A63).

usage: python3 test_reach_check.py      The tests that need the rule of PR #287 in the small set are skipped, and say so, while it is absent."""
import contextlib, io, json, os, pathlib, re, shutil, subprocess, sys, unittest

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path[:0] = [str(HERE), str(ROOT / "validation/metrics/small_set")]
import check_reach as c  # noqa: E402
import test_small_set as t  # noqa: E402

LACK = c.missing(c.run.load_set())
TESTS = "".join(f"test {n} ... ok\n" for n in c.OWN_TESTS) + "test result: ok. 4 passed; 0 failed; 0 ignored; 0 measured\n"
CARGO = f"""
import os, pathlib, shutil
open(os.environ["GQ_LOG"], "a").write(f"{{pathlib.Path.cwd().name}} {{os.environ.get('CUDA_VISIBLE_DEVICES', 'no card')}} cargo {{' '.join(sys.argv[1:])}}\\n")
if sys.argv[1] == "build":
    os.makedirs("target/release")
    shutil.copy(os.environ["STAND_IN"], "target/release/particlesimulation")
elif "--no-run" not in sys.argv:
    print({TESTS!r})
    sys.exit(int(os.environ.get("GPU_TESTS_FAIL", 0)))
"""
PROGRAM = """
import json, pathlib
import test_small_set as t
a = sys.argv[1:]
opt = dict(zip(a, a[1:]))
if "--init-only" in a and "--reorder-every" in a: sys.exit(0)
case = json.loads(pathlib.Path(a[1]).read_text())
block = next(iter(case))
on = case[block]["wcsph"].get("wall_map_reach_test", False)
cfg = dict(live=True, revision=REV)
if on: cfg |= {"mixed_2mm": dict(psps=1.3e6), "fresh_2mm": dict(psps=4.0e6)}
code = t.program(a, cfg)
if on and "--out" in opt:
    p = pathlib.Path(opt["--out"])
    r = json.loads(p.read_text())
    r[block]["wall_map"]["reach_test"] = {"bytes": 3}
    p.write_text(json.dumps(r))
sys.exit(code)
"""


class Alone(unittest.TestCase):
    """What can be told without PR #287."""

    def test_the_option_reaches_only_the_copy(self):
        s = c.run.load_set()
        for name, block in (("ring_2mm", "couette"), ("mixed_2mm", "scene")):
            text = json.dumps({block: {"wcsph": {"exact_wall_map": True}}})
            self.assertEqual(json.loads(c.with_option(s, name, text)), {block: {"wcsph": {"exact_wall_map": True, "wall_map_reach_test": True}}})
        self.assertEqual([c.sorted_(s, n) for n in ("ring_2mm", "mixed_2mm")], [[], ["--reorder-every", "1000"]])

    def test_order_of_the_runs(self):
        s = c.run.load_set()
        legs = list(c.legs(s, pathlib.Path("/o")))
        self.assertEqual([x[1].as_posix() for x in legs[:4]], [f"/o/speed/ring_2mm/{q}" for q in ("A1", "B1", "A2", "B2")])
        self.assertEqual((len(legs), [x[1].as_posix() for x in legs[-2:]]), (18, ["/o/off/ring_2mm", "/o/off/splash_4mm"]))
        for _, d, program, case, *_ in legs:
            new = d.name[0] == "B"
            self.assertEqual((program.name, case.parent.name), ("program_binary" if new or "off" in d.parts else "program_against", "cases_new" if new else "cases"))

    def test_the_name_of_the_option_is_no_difference(self):
        own = ["/case/wcsph/wall_map_reach_test", "/scene/wall_map/reach_test"]
        self.assertEqual([c.exact(own, []), c.exact([*own, "/scene/steps"], []), c.exact([*own, "/scene/x"], ["/scene/x"])], ["identical", "different", "cannot be told"])
        self.assertEqual(c.exact(["/scene/wall_map/reach_test_more"], []), "different")

    def test_the_interval_is_one(self):
        self.assertIn(f"\nEVERY={c.EVERY} ", (HERE / "run_reach_check.sh").read_text())


@unittest.skipIf(LACK, f"missing: {', '.join(LACK)} (PR #287)")
class Check(unittest.TestCase):
    """The launcher once from its call to its word, in the made-up repository of test_small_set.py; then the word after changes to what it wrote."""

    @classmethod
    def setUpClass(cls):
        cls.c = q = t.Commands
        q.setUpClass()
        cls.addClassCleanup(q.tearDownClass)
        git = lambda *a: subprocess.run(["git", "-C", str(q.repo), "-c", "user.name=t", "-c", "user.email=t", *a], check=True, capture_output=True, text=True).stdout.strip()
        cls.git = staticmethod(git)
        runs = q.repo / "validation/runs"                                                    # this folder itself must be in it, not a link to the real one
        runs.unlink()
        (runs / "M1-115").mkdir(parents=True)
        for p in (ROOT / "validation/runs").iterdir():
            if p.name != "M1-115":
                (runs / p.name).symlink_to(p)
        for p in ("order_test", "stage_marks"):
            shutil.copytree(HERE.parent / p, runs / "M1-115" / p, ignore=shutil.ignore_patterns("__pycache__"))
        main = q.repo / "crates/particlesimulation/src/main.rs"                              # the old program must know the sort
        main.parent.mkdir(parents=True)
        main.write_text('"--reorder-every"')
        git("add", "-A")
        git("commit", "-q", "-m", "parent")
        cls.parent = git("rev-parse", "HEAD")
        git("update-ref", "refs/remotes/origin/main", cls.parent)
        shutil.copytree(HERE, runs / "M1-115/reach_test", ignore=shutil.ignore_patterns("__pycache__"))
        cls.script = runs / "M1-115/reach_test/run_reach_check.sh"
        text, n = re.subn(r"(?m)^GQ=\S+", f"GQ={q.bin / 'gq'}", cls.script.read_text())
        assert n == 1
        cls.script.write_text(text)
        git("add", "-A")
        git("commit", "-q", "-m", "head")
        q.tool("cargo", CARGO)
        cls.program = q.tool("program_reach", f"REV = {git('rev-parse', 'HEAD')!r}" + PROGRAM)
        cls.done = q.tmp / "check/out"
        cls.first = cls.call(cls.done)
        cls.log = (q.tmp / "gq.log").read_text().splitlines()

    @classmethod
    def call(cls, *a, **env):
        return cls.c.call(cls.c, *a, tool=["bash", str(cls.script)], lease=False, STAND_IN=str(cls.program), **env)

    def test_launcher(self):
        r = self.first
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("out of reach skipped: kept", r.stdout)
        q = json.loads((self.done / "result.json").read_text())
        self.assertEqual((q["word"], q["rules_broken"] + q["cannot_be_told"]), ("kept", []))
        self.assertEqual({n: (v["with the option"], v.get("without the option")) for n, v in q["parity"].items()},
                         {"ring_2mm": ("identical", "identical"), "splash_4mm": ("identical", "identical"), "mixed_2mm": ("identical", None), "fresh_2mm": ("identical", None)})
        self.assertEqual([x.split(" -n ")[0] for x in self.log if x.startswith("run ")], ["run -c cpu:8 -e 20m", "run -c gpu.a2000 -e 75m"])
        self.assertEqual([x for x in self.log if " cargo " in x], ["parent no card cargo build --release --locked", "head no card cargo build --release --locked",
                         "head no card cargo test --workspace --features gpu --locked --no-run", "head 2 cargo test --workspace --features gpu --locked"])
        self.assertEqual(self.call(self.done).returncode, 2)                                  # never over an earlier result

    def test_dry_run_writes_nothing(self):
        before = sorted(self.c.tmp.rglob("*"))
        r = self.call("--dry-run", self.c.tmp / "dry")
        self.assertEqual((r.returncode, r.stdout.count("record.json"), r.stdout.count("-c gpu.a2000"), "would be refused" in r.stdout), (0, 18, 1, False), r.stdout + r.stderr)
        self.assertEqual(sorted(self.c.tmp.rglob("*")), before)
        self.assertEqual(self.call("--wrong").returncode, 2)

    def test_refusals_and_a_failed_gpu_test(self):
        r = self.call(self.c.tmp / "no_lease", NO_LEASE="1")
        self.assertEqual((r.returncode, "no gq lease" in r.stdout), (7, True), r.stdout + r.stderr)
        r = self.call(self.c.tmp / "failed", GPU_TESTS_FAIL="1")                             # the card is given back at once; without the speed runs nothing is kept
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse((self.c.tmp / "failed/speed").exists())
        self.assertIn("cannot be told: no speed runs", r.stdout)
        self.assertEqual(self.call(self.c.tmp / "own_parent", PARENT="HEAD").returncode, 4)
        cases = self.c.repo / "validation/metrics/small_set/cases.json"                      # without the planner's rule there is no start
        keep = cases.read_text()
        s = json.loads(keep)
        del s["parity"]["sums_in_any_order"]
        cases.write_text(json.dumps(s))
        self.git("commit", "-q", "-am", "no rule")
        try:
            r = self.call(self.c.tmp / "no_rule")
            self.assertEqual((r.returncode, "sums_in_any_order" in r.stdout, (self.c.tmp / "no_rule").exists()), (4, True, False), r.stdout + r.stderr)
        finally:
            self.git("reset", "-q", "--hard", "HEAD~1")
        self.assertEqual(cases.read_text(), keep)

    def word(self, *changes, remove=None, log=None):
        """Exit code and reasons after changes (run folder, path in its record, new value or function of the old one; None: taken out)."""
        out = self.c.tmp / self.id().rsplit(".", 1)[1]
        shutil.rmtree(out, ignore_errors=True)
        shutil.copytree(self.done, out, ignore=shutil.ignore_patterns("build"))
        (out / "speed/result.json").unlink(missing_ok=True)
        for d, path, value in changes:
            p = out / d / "record.json"
            r = o = json.loads(p.read_text())
            for k in path[:-1]:
                o = o[k]
            if value is None:
                del o[path[-1]]
            else:
                o[path[-1]] = value(o[path[-1]]) if callable(value) else value
            p.write_text(json.dumps(r))
        if remove:
            shutil.rmtree(out / remove)
        if log is not None:
            (out / "gpu_tests.log").write_text(log)
        with contextlib.redirect_stdout(io.StringIO()):
            code = c.judge(out)
        r = json.loads((out / "result.json").read_text())
        return code, " | ".join(r["rules_broken"] + r["cannot_be_told"])

    def is_(self, code, why, *changes, **more):
        got, said = self.word(*changes, **more)
        self.assertEqual((got, why in said), (code, True), said)

    def test_word_of_the_gpu_tests(self):
        self.is_(1, "1 GPU tests failed", log=TESTS.replace("0 failed", "1 failed"))
        self.is_(3, c.OWN_TESTS[1], log=TESTS.replace(f"test {c.OWN_TESTS[1]} ... ok\n", ""))

    def test_word_of_the_speed(self):
        slower = lambda f: lambda v: v * f
        time_ = ("scene", "performance", "elapsed_s")
        both = lambda name, f: [(f"speed/{name}/{q}", time_, slower(f)) for q in ("B1", "B2")]
        self.is_(1, "splash_4mm lost speed", *both("splash_4mm", 1.05))
        self.is_(0, "", *both("fresh_2mm", 1.05))                                             # mixed oil still gains
        self.is_(1, "neither mixed_2mm nor fresh_2mm gained 1.05", *both("mixed_2mm", 1.07), *both("fresh_2mm", 1.04))
        self.is_(3, "speed of mixed_2mm", ("speed/mixed_2mm/B1", time_, slower(1.05)))         # the two runs of B differ too much
        self.is_(3, "speed of mixed_2mm", remove="speed/mixed_2mm/B2")

    def test_word_of_the_answers(self):
        extra = ("scene", "extra")
        for n in ("splash_4mm", "mixed_2mm", "fresh_2mm"):
            self.is_(1, f"{n} with the option against the old program: different", (f"speed/{n}/B1", extra, 1))
        self.is_(1, "ring_2mm with the option against the old program: different", ("speed/ring_2mm/B1", ("couette", "extra"), 1))
        self.is_(1, "splash_4mm without the option against the old program: different", ("off/splash_4mm", extra, 1))
        self.is_(1, "splash_4mm without the option against the old program: different", ("off/splash_4mm", ("case", "wcsph", "wall_map_reach_test"), False))
        self.is_(1, "the run without the option had it", ("off/splash_4mm", ("scene", "wall_map", "reach_test"), {"bytes": 3}))
        self.is_(1, "mixed_2mm B1 ran without the option", ("speed/mixed_2mm/B1", ("scene", "wall_map", "reach_test"), None))
        guard = ("scene", "wall_map_guard", "totals", 1, "impulse_n_s")                      # added in any order on the card: equal within 1e-12
        self.is_(0, "", ("speed/splash_4mm/B1", guard, lambda v: [x * (1 + 9e-13) for x in v]))
        self.is_(1, "splash_4mm with the option against the old program: different", ("speed/splash_4mm/B1", guard, lambda v: [x * (1 + 1.1e-12) for x in v]))
        self.is_(3, "splash_4mm with the option against the old program: cannot be told", ("speed/splash_4mm/B1", extra, 1), ("speed/splash_4mm/A2", extra, 2))
        self.is_(3, "cannot be told", remove="off/splash_4mm")


if __name__ == "__main__":
    unittest.main()
