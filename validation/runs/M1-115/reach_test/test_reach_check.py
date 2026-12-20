#!/usr/bin/env python3
"""Host tests of the reach-test check: the whole launcher with stand-ins for gq, cargo, card and program, and the word. MADE-UP records. LLM-built (R26/A63).

usage: python3 test_reach_check.py      The tests that need the rule of PR #287 in the small set are skipped, and say so, while it is absent."""
import contextlib, copy, io, json, os, pathlib, re, shutil, subprocess, sys, unittest

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path[:0] = [str(HERE), str(ROOT / "validation/metrics/small_set")]
import check_reach as c  # noqa: E402
import test_small_set as t  # noqa: E402

LACK = c.missing(c.run.load_set())
# Real records of 2026-12-19 (stage check of M1-115), outside git. real_fields.json holds every field of them that the check compares, lists and texts cut short.
REAL = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-115/stage_marks/run1")
REAL_RECORDS = {"ring_2mm": "ring_2mm/parent", "splash_4mm": "splash_4mm/parent", "mixed_2mm": "base_2mm_late", "fresh_2mm": "base_2mm_start"}
FIELDS = HERE / "real_fields.json"


def short(v):
    if isinstance(v, dict):
        return {k: short(x) for k, x in v.items()}
    return [short(x) for x in (v[:2] if len(v) > 6 else v)] if isinstance(v, list) else v[:60] if isinstance(v, str) else v


def fields_of(record):
    """What the check compares of a record. The made-up records bring their own performance block."""
    return {k: short(v) for k, v in c.run.comparable(record).items()}


def fill(made, real):
    """Every field of a real record that a made-up one lacks."""
    if isinstance(made, dict) and isinstance(real, dict):
        for k, v in real.items():
            if k in made:
                fill(made[k], v)
            else:
                made[k] = copy.deepcopy(v)
    elif isinstance(made, list) and isinstance(real, list) and real:
        for k, v in enumerate(made):
            fill(v, real[min(k, len(real) - 1)])


def like_real(record, name, text):
    """The made-up record with every field of a real one, and with what the program derives from the text of its case file."""
    case = json.loads(text)
    block = next(iter(case))
    fill(record, json.loads(FIELDS.read_text())[name])
    if block == "scene":
        record["case_fnv1a64"] = f"{t.fnv(text.encode()):016x}"                             # main.rs, run_scene; a ring record has no such field
        record["scene"]["cell_order"] = {"intervals": [[0, c.EVERY]], "reorders_since_start_or_resume": 1, "extra_device_bytes": 1000}      # PR #287; read in its code, no record yet
    else:
        record["couette"]["params"] |= case[block]["wcsph"]                                  # couette.rs: the options stand in the record twice
    if case[block]["wcsph"].get(c.OPTION):
        record[block]["wall_map"]["reach_test"] = {"definition": "made up", "cells_per_block_edge": 4, "bytes": 3}
    return record


def paths(v, at=""):
    """Every field of a record, positions of lists left out."""
    if isinstance(v, dict):
        return {f"{at}/{k}" for k in v}.union(*(paths(x, f"{at}/{k}") for k, x in v.items()))
    return set().union(*(paths(x, f"{at}/#") for x in v)) if isinstance(v, list) else set()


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
PROGRAM = f"""
sys.path.insert(0, {str(HERE)!r})
""" + """
import json, pathlib
import test_small_set as t
import test_reach_check
a = sys.argv[1:]
opt = dict(zip(a, a[1:]))
if "--init-only" in a and "--reorder-every" in a: sys.exit(0)
text = pathlib.Path(a[1]).read_text()
case = json.loads(text)
block = next(iter(case))
on = case[block]["wcsph"].get("wall_map_reach_test", False)
cfg = dict(live=True, revision=REV)
if on: cfg |= {"mixed_2mm": dict(psps=1.3e6), "fresh_2mm": dict(psps=4.0e6)}
code = t.program(a, cfg)
if "--out" in opt:
    p = pathlib.Path(opt["--out"])
    p.write_text(json.dumps(test_reach_check.like_real(json.loads(p.read_text()), p.parent.parent.name if p.parent.parent.name != "off" else p.parent.name, text)))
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

    def test_where_a_record_names_the_option(self):
        for p in ("/case/wcsph/wall_map_reach_test", "/scene/wall_map/reach_test", "/couette/wall_map/reach_test", "/couette/params/wall_map_reach_test"):
            self.assertTrue(c.OWN_PLACES.fullmatch(p), p)
        for p in ("/case_fnv1a64", "/scene/wall_map/reach_test_more", "/couette/params/cfl", "/scene/resumes/0/wall_map/reach_test"):
            self.assertFalse(c.OWN_PLACES.fullmatch(p), p)
        self.assertEqual([c.exact(*q) for q in (([], []), (["/x"], []), (["/x"], ["/x"]), (["/x", "/y"], ["/x"]))], ["identical", "different", "cannot be told", "different"])

    @unittest.skipUnless(REAL.is_dir(), f"the real records under {REAL} are absent")
    def test_fields_are_those_of_real_records(self):
        fields = json.loads(FIELDS.read_text())
        self.assertEqual(sorted(fields), sorted(c.run.names(c.run.load_set(), "speed")))
        for name, folder in REAL_RECORDS.items():
            record = json.loads((REAL / folder / "record.json").read_text())
            self.assertEqual(fields[name], fields_of(record), name)
            self.assertEqual("case_fnv1a64" in record, name != "ring_2mm")
            case = pathlib.Path(record["case_path"])                                         # the hash is that of the case file
            if name != "ring_2mm" and case.exists():
                self.assertEqual(c.fnv1a64(case.read_bytes()), record["case_fnv1a64"])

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
        both = {"B1": "identical", "B2": "identical"}
        self.assertEqual({n: (v["with the option"], v.get("without the option")) for n, v in q["parity"].items()},
                         {"ring_2mm": (both, "identical"), "splash_4mm": (both, "identical"), "mixed_2mm": (both, None), "fresh_2mm": (both, None)})
        hash_, option, table = "/case_fnv1a64", "/case/wcsph/wall_map_reach_test", "/scene/wall_map/reach_test"
        for n, v in q["parity"].items():                                                     # nothing is left out without being named
            named = ["/case/wcsph/wall_map_reach_test", "/couette/params/wall_map_reach_test", "/couette/wall_map/reach_test"] if n == "ring_2mm" else [option, hash_, table]
            self.assertEqual(v["follows from the option"], {"B1": named, "B2": named}, n)
        self.assertEqual([x.split(" -n ")[0] for x in self.log if x.startswith("run ")], ["run -c cpu:8 -e 20m", "run -c gpu.a2000 -e 75m"])
        self.assertEqual([x for x in self.log if " cargo " in x], ["parent no card cargo build --release --locked", "head no card cargo build --release --locked",
                         "head no card cargo test --workspace --features gpu --locked --no-run", "head 2 cargo test --workspace --features gpu --locked"])
        self.assertEqual(self.call(self.done).returncode, 2)                                  # never over an earlier result

    def test_records_have_every_field_of_a_real_one(self):
        fields = json.loads(FIELDS.read_text())
        for n in fields:
            for leg in ("A1", "B2"):
                record = json.loads((self.done / "speed" / n / leg / "record.json").read_text())
                self.assertEqual(paths(fields[n]) - paths(c.run.comparable(record)), set(), n)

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

    def word(self, *changes, remove=None, log=None, case=None):
        """Exit code and reasons after changes (run folder, path in its record, new value or function of the old one; None: taken out).
        case: a new case file to change, with the records of its two runs: the program would have read that file."""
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
        if case:
            p = out / "speed/cases_new" / f"{case}.json"
            text = p.read_text()
            p.write_text(text.replace('"exact_wall_map": true', '"exact_wall_map": false'))    # the case inside the records stays, so only the hash can tell
            self.assertNotEqual(p.read_text(), text)
            for leg in ("B1", "B2"):
                q = out / "speed" / case / leg / "record.json"
                q.write_text(json.dumps(json.loads(q.read_text()) | {"case_fnv1a64": f"{t.fnv(p.read_bytes()):016x}"}))
        if remove:
            shutil.rmtree(out / remove)
        if log is not None:
            (out / "gpu_tests.log").write_text(log)
        with contextlib.redirect_stdout(io.StringIO()):
            code = c.judge(out)
        r = json.loads((out / "result.json").read_text())
        return code, " | ".join(r["rules_broken"] + r["cannot_be_told"])

    def is_(self, code, why, *changes, **more):
        with self.subTest(expected=why or "kept", at=[q[:2] for q in changes], **{k: v for k, v in more.items() if k != "log"}):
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
        ring = ("couette", "performance", "wall_time_s")                                     # its speed is reported, not judged; a missing run still leaves it open
        self.is_(0, "", ("speed/ring_2mm/B1", ring, slower(1.08)))
        self.is_(3, "speed of ring_2mm", remove="speed/ring_2mm/B2")

    def test_word_of_the_case_hash(self):
        """It may differ only with the option on, and only because the option alone was added to the case file."""
        for n in ("splash_4mm", "mixed_2mm", "fresh_2mm"):
            for leg in ("B1", "B2"):
                self.is_(1, f"{n} {leg} with the option against the old program: different", (f"speed/{n}/{leg}", ("case_fnv1a64",), "0123456789abcdef"))
        self.is_(1, "splash_4mm B1 with the option against the old program: different", case="splash_4mm")
        self.is_(1, "splash_4mm without the option against the old program: different", ("off/splash_4mm", ("case_fnv1a64",), "0123456789abcdef"))
        self.is_(1, "ring_2mm B2 with the option against the old program: different", ("speed/ring_2mm/B2", ("case_fnv1a64",), "0123456789abcdef"))      # a ring has none

    def test_word_of_the_second_run_alone(self):
        for n, path in (("ring_2mm", ("couette", "final_max_speed_m_s")), *((n, ("scene", "max_speed_m_s")) for n in ("splash_4mm", "mixed_2mm", "fresh_2mm"))):
            self.is_(1, f"{n} B2 with the option against the old program: different", (f"speed/{n}/B2", path, lambda v: v * (1 + 1e-15)))
        self.is_(1, "ring_2mm B2 with the option against the old program: different", ("speed/ring_2mm/B2", ("couette", "params", "cfl"), 0.2))
        guard = ("scene", "wall_map_guard", "totals", 1, "impulse_n_s")
        self.is_(0, "", ("speed/splash_4mm/B2", guard, lambda v: [x * (1 + 9e-13) for x in v]))
        self.is_(1, "splash_4mm B2 with the option against the old program: different", ("speed/splash_4mm/B2", guard, lambda v: [x * (1 + 1.1e-12) for x in v]))
        self.is_(3, "splash_4mm B2 with the option against the old program: cannot be told", ("speed/splash_4mm/B2", ("scene", "extra"), 1), ("speed/splash_4mm/A2", ("scene", "extra"), 2))

    def test_word_of_the_answers(self):
        extra = ("scene", "extra")
        for n in ("splash_4mm", "mixed_2mm", "fresh_2mm"):
            self.is_(1, f"{n} B1 with the option against the old program: different", (f"speed/{n}/B1", extra, 1))
        self.is_(1, "ring_2mm B1 with the option against the old program: different", ("speed/ring_2mm/B1", ("couette", "extra"), 1))
        self.is_(1, "ring_2mm without the option against the old program: different", ("off/ring_2mm", ("couette", "params", "wall_map_reach_test"), False))
        self.is_(1, "splash_4mm without the option against the old program: different", ("off/splash_4mm", extra, 1))
        self.is_(1, "splash_4mm without the option against the old program: different", ("off/splash_4mm", ("case", "wcsph", "wall_map_reach_test"), False))
        self.is_(1, "the run without the option had it", ("off/splash_4mm", ("scene", "wall_map", "reach_test"), {"bytes": 3}))
        self.is_(1, "mixed_2mm B1 ran without the option", ("speed/mixed_2mm/B1", ("scene", "wall_map", "reach_test"), None))
        guard = ("scene", "wall_map_guard", "totals", 1, "impulse_n_s")                      # added in any order on the card: equal within 1e-12
        self.is_(0, "", ("speed/splash_4mm/B1", guard, lambda v: [x * (1 + 9e-13) for x in v]))
        self.is_(1, "splash_4mm B1 with the option against the old program: different", ("speed/splash_4mm/B1", guard, lambda v: [x * (1 + 1.1e-12) for x in v]))
        self.is_(3, "splash_4mm B1 with the option against the old program: cannot be told", ("speed/splash_4mm/B1", extra, 1), ("speed/splash_4mm/A2", extra, 2))
        self.is_(3, "cannot be told", remove="off/splash_4mm")


if __name__ == "__main__":
    unittest.main()
