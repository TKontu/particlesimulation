#!/usr/bin/env python3
"""Host tests of the cell-order check: the made-up state of the Rust test, the whole launcher with stand-ins for gq, cargo, card and program, and the word. LLM-built (R26/A61, A68)."""
import contextlib, io, json, os, pathlib, re, shutil, subprocess, sys, unittest

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path[:0] = [str(HERE), str(ROOT / "validation/metrics/small_set")]
import check_cell_order as c  # noqa: E402
import order_threshold  # noqa: E402
import test_small_set as t  # noqa: E402

TESTS = "".join(f"test {n} ... ok\n" for n in c.OWN_TESTS) + f"test result: ok. {len(c.OWN_TESTS)} passed; 0 failed; 0 ignored; 0 measured\n"
CARGO = f"""
import os, pathlib, shutil, time
open(os.environ["GQ_LOG"], "a").write(f"{{pathlib.Path.cwd().name}} {{os.environ.get('CUDA_VISIBLE_DEVICES', 'no card')}} cargo {{' '.join(sys.argv[1:])}}\\n")
if sys.argv[1] == "build":
    os.makedirs("target/release")
    shutil.copy(os.environ["STAND_IN"], "target/release/particlesimulation")
elif "--no-run" not in sys.argv:
    print({TESTS!r}, flush=True)
    time.sleep(float(os.environ.get("GPU_TESTS_SLEEP", 0)))
    sys.exit(int(os.environ.get("GPU_TESTS_FAIL", 0)))
"""
PROGRAM = f"""
import json, pathlib
import test_small_set as t
a = sys.argv[1:]
opt = dict(zip(a, a[1:]))
every = int(opt.get("--reorder-every", 0))
if every and "--init-only" in a: sys.exit(0)
cfg = dict(live=True, revision=REV)
if opt.get("--end-time") == "{c.LONG_END}": cfg["mixed_2mm"] = dict(steps={c.LONG_STEPS}, psps={{200: 2.5e6, 1000: 3.0e6, 5000: 2.0e6}}[every])
elif every: cfg["mixed_2mm"] = dict(psps=2.4e6)
code = t.program(a, cfg)
if every:
    p = pathlib.Path(opt["--out"])
    r = json.loads(p.read_text())
    moved = "mixed_2mm" in a[1]
    row = dict(step=0, pairs=1000, near=414 if moved else 990, near_share=0.414 if moved else 0.99, moved=moved)
    r["scene"]["cell_order"] = dict(intervals=[dict(from_step=0, every=every)], reorders_since_start_or_resume=int(moved), extra_device_bytes=1000,
                                    looks=dict(count=2, lowest_near_share=row["near_share"], rows=[row, row | dict(step=every, near=990, near_share=0.99, moved=False)]))
    p.write_text(json.dumps(r))
sys.exit(code)
"""


class State(unittest.TestCase):
    def test_the_state_of_the_rust_test_is_that_of_the_order_test(self):
        """cell_order.rs compares with small_state.json; that file is what reorder_state.py makes of the state today."""
        said = subprocess.run([sys.executable, str(HERE / "small_state.py")], check=True, capture_output=True, text=True).stdout
        self.assertEqual(json.loads(said), json.loads((HERE / "small_state.json").read_text()))


    def test_the_threshold_is_the_one_of_the_calibration(self):
        """IN_ORDER_FROM in cell_order.rs, and what the states and frames say about it: good order above it, lost order far below."""
        q = json.loads((HERE / "order_threshold.json").read_text())
        n, d = order_threshold.threshold()
        self.assertEqual(q["moved_below"], n / d)
        share = {x["state"]: x["near_share"] for x in q["states"]}
        self.assertTrue(all(v >= n / d for k, v in share.items() if k.startswith(("fresh_2mm", "splash_4mm", "mixed_2mm"))))
        self.assertTrue(all(v < 0.5 for k, v in share.items() if k.startswith("base_")))
        self.assertTrue(all(x["near_share_in_cell_order"] >= n / d for x in q["states"]))
        self.assertTrue(all(v >= n / d for k, v in q["sorting_begins_to_pay"].items() if k != "basis"))


class Check(unittest.TestCase):
    """The launcher once from its call to its word, in the made-up repository of test_small_set.py; then the word after changes to what it wrote."""

    @classmethod
    def setUpClass(cls):
        cls.c = q = t.Commands
        q.setUpClass()
        cls.addClassCleanup(q.tearDownClass)
        git = lambda *a: subprocess.run(["git", "-C", str(q.repo), "-c", "user.name=t", "-c", "user.email=t", *a], check=True, capture_output=True, text=True).stdout.strip()
        runs = q.repo / "validation/runs"                                                    # this folder itself must be in it, not a link to the real one
        runs.unlink()
        (runs / "M1-115").mkdir(parents=True)
        for p in (ROOT / "validation/runs").iterdir():
            if p.name != "M1-115":
                (runs / p.name).symlink_to(p)
        for p in ("order_test", "stage_marks", "cell_order"):
            shutil.copytree(HERE.parent / p, runs / "M1-115" / p, ignore=shutil.ignore_patterns("__pycache__"))
        cls.script = runs / "M1-115/cell_order/run_cell_order_check.sh"
        text = cls.script.read_text()
        for name, value in (("GQ", q.bin / "gq"), ("PARENT", q.rev)):
            text, n = re.subn(rf"(?m)^{name}=\S+", f"{name}={value}", text)
            assert n == 1, name
        cls.script.write_text(text)
        git("add", "-A")
        git("commit", "-q", "-m", "head")
        q.tool("cargo", CARGO)
        cls.program = q.tool("program_cell_order", f"REV = {git('rev-parse', 'HEAD')!r}" + PROGRAM)
        cls.done = q.tmp / "check/out"
        cls.first = cls.call(cls.done)
        cls.log = (q.tmp / "gq.log").read_text().splitlines()

    @classmethod
    def call(cls, *a, **env):
        return cls.c.call(cls.c, *a, tool=["bash", str(cls.script)], lease=False, STAND_IN=str(cls.program), **env)

    def test_launcher(self):
        r = self.first
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("every 1000 steps: kept", r.stdout)
        self.assertIn("| `mixed_2mm B1` | 2 | 1 | 0.4140 |", r.stdout)
        q = json.loads((self.done / "result.json").read_text())
        self.assertEqual((q["word"], q["parity_exact"], q["rules_broken"] + q["cannot_be_told"]), ("kept", {"ring_2mm": "identical", "splash_4mm": "identical"}, []))
        self.assertEqual({k: (round(v["psps"] / 1e6, 3), round(v["over_target"], 2), v["reorders"], v["extra_device_bytes"]) for k, v in q["long"].items()},
                         {"1000": (3.0, 1.07, 1, 1000), "200": (2.5, 0.89, 1, 1000), "5000": (2.0, 0.71, 1, 1000)})
        self.assertEqual({k: (v["looks"], v["moves"]) for k, v in q["order"].items()}, {f"{n} {b}": (2, int(n == "mixed_2mm")) for n in ("splash_4mm", "mixed_2mm", "fresh_2mm") for b in ("B1", "B2")})
        self.assertEqual([x.split(" -n ")[0] for x in self.log if x.startswith("run ")], ["run -c cpu:4 -e 12m", "run -c gpu.a2000:1GB -c cpu:4 -e 90m", "run -c gpu.a2000 -c cpu:2 -e 50m"])
        self.assertEqual([x for x in self.log if " cargo " in x], ["parent no card cargo build --release --locked", "head no card cargo build --release --locked",
                         "head no card cargo test --workspace --features gpu --locked --no-run", "head 2 cargo test --workspace --features gpu --locked --no-fail-fast"])
        self.assertEqual(self.call(self.done).returncode, 2)                                  # never over an earlier result

    def test_dry_run_writes_nothing(self):
        out = self.c.tmp / "dry"
        before = sorted(self.c.tmp.rglob("*"))
        r = self.call("--dry-run", out)
        self.assertEqual((r.returncode, r.stdout.count("record.json"), r.stdout.count("-c gpu.a2000:1GB "), r.stdout.count("-c gpu.a2000 ")), (0, 16 + 4, 1, 1), r.stdout + r.stderr)
        self.assertEqual(sorted(self.c.tmp.rglob("*")), before)
        self.assertEqual(self.call("--wrong").returncode, 2)

    def test_refusals_and_a_failed_gpu_test(self):
        r = self.call(self.c.tmp / "no_lease", NO_LEASE="1")
        self.assertEqual((r.returncode, "no gq lease" in r.stdout), (7, True), r.stdout + r.stderr)
        r = self.call(self.c.tmp / "failed", GPU_TESTS_FAIL="101")                           # it crashed after the seven tests: never kept, but the speed is measured all the same
        self.assertEqual((r.returncode, (self.c.tmp / "failed/gpu_tests.exit").read_text()), (3, "101\n"), r.stdout + r.stderr)
        self.assertEqual(json.loads((self.c.tmp / "failed/result.json").read_text())["word"], "cannot be told")
        self.assertTrue((self.c.tmp / "failed/speed/result.json").is_file())
        self.assertNotIn("no speed runs", r.stdout)
        keep = (self.script.parent / "RULES.md").read_text()
        (self.script.parent / "RULES.md").write_text("changed")
        try:
            self.assertEqual(self.call(self.c.tmp / "dirty").returncode, 4)
        finally:
            (self.script.parent / "RULES.md").write_text(keep)

    def test_the_time_limit_leaves_its_code(self):
        out, short = self.c.tmp / "limit", self.c.tmp / "short_limit.sh"
        (out / "build/head").mkdir(parents=True)
        text = self.script.read_text()
        self.assertEqual(text.count(" 150m "), 1)
        short.write_text(text.replace(" 150m ", " 2 "))
        r = self.c.call(self.c, "--tests", out, tool=["bash", str(short)], GPU_TESTS_SLEEP="60")
        self.assertEqual((r.returncode, (out / "gpu_tests.exit").read_text()), (124, "124\n"), r.stdout + r.stderr)
        self.assertIn(c.OWN_TESTS[-1], (out / "gpu_tests.log").read_text())

    def word(self, *changes, remove=None, log=None, ended="0\n"):
        """Exit code and reasons after changes (run folder, path in its record, new value or function of the old one)."""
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
        (out / "gpu_tests.exit").unlink(missing_ok=True)
        if ended is not None:
            (out / "gpu_tests.exit").write_text(ended)
        with contextlib.redirect_stdout(io.StringIO()):
            code = c.judge(out)
        r = json.loads((out / "result.json").read_text())
        return code, " | ".join(r["rules_broken"] + r["cannot_be_told"])

    def is_(self, code, why, *changes, **more):
        got, said = self.word(*changes, **more)
        self.assertEqual((got, why in said), (code, True), said)

    def test_word_of_the_gpu_tests(self):
        one = TESTS.replace("0 failed", "1 failed")
        for ended in ("101\n", None, "0\n"):                                                # a failed test rejects, whatever the code says
            self.is_(1, "1 GPU tests failed", log=one, ended=ended)
        self.is_(1, "1 GPU tests failed", log=TESTS + "test gpu_other ... FAILED\n", ended="101\n")    # its program crashed before its last line
        self.is_(3, c.OWN_TESTS[2], log=TESTS.replace(f"test {c.OWN_TESTS[2]} ... ok\n", ""))

    def test_gpu_tests_that_did_not_end_well_are_never_kept(self):
        """The seven passed and no line says failed, but the command was cut off, crashed, or left no code."""
        cut = TESTS + "     Running tests/gpu_other.rs\nrunning 3 tests\n"
        crash = cut + "error: test failed, to rerun pass `--test gpu_other`\n  process didn't exit successfully (signal: 11, SIGSEGV: invalid memory reference)\n"
        for what, log, ended in (("crash", crash, "101\n"), ("time limit", cut, "124\n"), ("cut off, no code", cut, None), ("whole log, no code", TESTS, None), ("empty code", TESTS, "")):
            with self.subTest(what):
                self.is_(3, "the GPU tests did not end with code 0", log=log, ended=ended)

    def test_word_of_the_speed(self):
        slower = lambda f: lambda v: v * f
        time_ = ("scene", "performance", "elapsed_s")
        self.is_(1, "fresh_2mm lost speed", *[(f"speed/fresh_2mm/{q}", time_, slower(1.05)) for q in ("B1", "B2")])
        self.is_(3, "speed of fresh_2mm", ("speed/fresh_2mm/B1", time_, slower(1.05)))         # the two runs of B differ too much
        self.is_(0, "", ("speed/ring_2mm/B1", ("couette", "performance", "wall_time_s"), slower(1.05)))    # its speed is not judged (PR #291)
        self.is_(3, "speed of ring_2mm", remove="speed/ring_2mm/B2")                           # but a missing run is no answer
        self.is_(3, "speed of mixed_2mm", remove="speed/mixed_2mm/B2")

    def test_word_of_the_answers(self):
        more = lambda series: [[*row[:2], row[2] * 1.03, *row[3:]] for row in series]
        self.is_(1, "tolerances of the small set: outside", *[(f"speed/mixed_2mm/{q}", ("scene", "body_loads", "bodies", 0, "series"), more) for q in ("B1", "B2")])
        self.is_(1, "ran with the interval 200, not 1000", ("speed/mixed_2mm/B1", ("scene", "cell_order", "intervals"), [{"from_step": 0, "every": 200}]))
        self.is_(1, "splash_4mm without the option against the old program: different", ("off/splash_4mm", ("scene", "extra"), 1))
        looks = ("scene", "cell_order", "looks")
        self.is_(1, "mixed_2mm B2 did not move its particles at the first look", ("speed/mixed_2mm/B2", (*looks, "rows", 0, "moved"), False))
        self.is_(3, "mixed_2mm B1: the record names no look", ("speed/mixed_2mm/B1", looks, None))
        self.is_(3, "fresh_2mm B1: the record names no look", ("speed/fresh_2mm/B1", looks, None))
        self.is_(0, "", ("speed/splash_4mm/B1", (*looks, "rows", 0, "moved"), True))             # reported, not judged: its speed is
        guard = ("scene", "wall_map_guard", "totals", 1, "impulse_n_s")                      # added in any order on the card: equal within 1e-12
        self.is_(0, "", ("off/splash_4mm", guard, lambda v: [x * (1 + 9e-13) for x in v]))
        self.is_(1, "splash_4mm without the option against the old program: different", ("off/splash_4mm", guard, lambda v: [x * (1 + 1.1e-12) for x in v]))
        self.is_(3, "splash_4mm without the option against the old program: cannot be told", ("off/splash_4mm", ("scene", "extra"), 1), ("speed/splash_4mm/A2", ("scene", "extra"), 2))
        self.is_(3, "2000 steps of mixed oil with 200: missing", remove="long/every_200")
        self.is_(1, "2000 steps of mixed oil with 200: stopped", ("long/every_200", ("scene", "circulation", "stopped"), "a speed is not finite"))
        self.is_(3, "cannot be told", remove="off/splash_4mm")


if __name__ == "__main__":
    unittest.main()
