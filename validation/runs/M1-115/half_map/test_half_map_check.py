#!/usr/bin/env python3
"""Host tests of the half-map check: the start state with the option, the whole launcher with stand-ins for gq, cargo, card and program, and the word. MADE-UP
records. LLM-built (R26/A65).

usage: python3 test_half_map_check.py      The tests that need PR #287 in the small set are skipped, and say so, while it is absent."""
import contextlib, io, json, os, pathlib, re, shutil, struct, subprocess, sys, unittest, unittest.mock

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path[:0] = [str(HERE), str(ROOT / "validation/metrics/small_set")]
import check_half_map as c  # noqa: E402
import test_small_set as t  # noqa: E402

S = c.load_set()
SOURCE = {"tolerance_source": "drift_draws: ten draws of splash_4mm"}                         # MADE UP: what the planner enters with the new tolerances
LACK = c.missing({**S, "parity": {**S["parity"], **SOURCE}})                                 # the key itself is not waited for: the made-up repository has it
REAL = pathlib.Path(S["state"]["path"])


def real_form(state, guard=True):
    """A made-up state with its header as the program writes it: no spaces, keys in the order of the alphabet, and the hash of the case."""
    n = struct.unpack("<Q", state[12:20])[0]
    h = json.loads(state[20:20 + n])
    h["case"]["wcsph"]["wall_map_guard"] = guard
    text = lambda v: json.dumps(v, separators=(",", ":"), sort_keys=True).encode()
    case = text(h["case"])
    head = b'{"case":' + case + b',"case_fnv1a64":"%016x",' % t.fnv(case) + text({k: v for k, v in h.items() if k != "case"})[1:]
    b = state[:12] + struct.pack("<Q", len(head)) + head + state[20 + n:-8]
    return b + struct.pack("<Q", t.fnv(b))


def parts(b):
    n = struct.unpack("<Q", b[12:20])[0]
    return json.loads(b[20:20 + n]), b[20 + n:-8]


TESTS = "".join(f"test {n} ... ok\n" for n in c.OWN_TESTS) + "test result: ok. 5 passed; 0 failed; 0 ignored; 0 measured\n"
CARGO = f"""
import os, pathlib, shutil
open(os.environ["GQ_LOG"], "a").write(f"{{pathlib.Path.cwd().name}} {{os.environ.get('CUDA_VISIBLE_DEVICES', 'no card')}} cargo {{' '.join(sys.argv[1:])}}\\n")
if sys.argv[1] == "build":
    os.makedirs("target/release")
    shutil.copy(os.environ["STAND_IN"], "target/release/particlesimulation")
elif "--no-run" not in sys.argv:
    bad = "GPU_TESTS_FAIL" in os.environ
    print({TESTS!r}.replace("ok. 5 passed; 0 failed", "FAILED. 5 passed; 1 failed") if bad else {TESTS!r})
    sys.exit(101 if bad else 0)
"""
PROGRAM = f"""
sys.path.insert(0, {str(HERE)!r})
""" + """
import json, os, pathlib
import check_half_map as c
import test_half_map_check as own
t = own.t
s = c.load_set()
t.run.load_set = lambda: s
t.GOOD[c.MEMORY] = {"torque": 0.1, "psps": 3.0e6}
a = sys.argv[1:]
opt = dict(zip(a, a[1:]))
case = json.loads(pathlib.Path(a[1]).read_text())
block = next(iter(case))
on = case[block]["wcsph"].get(c.OPTION, False)
if "--resume" in opt:
    head, _ = own.parts(pathlib.Path(opt["--resume"]).read_bytes())
    if head["case"]["wcsph"].get(c.OPTION, False) != on: sys.exit("error: the state belongs to another case; different: wcsph." + c.OPTION)
    if os.environ.get("CUDA_VISIBLE_DEVICES") == "": sys.exit("error: no CUDA-capable device is detected")
code = t.program(a, dict(live=True, revision=REV))
if "--out" in opt:
    p = pathlib.Path(opt["--out"])
    r = json.loads(p.read_text())
    m = r[block]["wall_map"]
    m["bytes"] = 1000 if on else 2000
    if on: m["stored_as"] = "IEEE half floats"
    if on and block == "scene": r[block]["performance"]["peak_device_memory_mib"] -= 1000 / 2**20
    p.write_text(json.dumps(r))
sys.exit(code)
"""


class Alone(unittest.TestCase):
    """What can be told without PR #287."""

    def test_the_option_reaches_only_the_copy(self):
        for name, block in (("ring_2mm", "couette"), ("mixed_2mm", "scene")):
            text = json.dumps({block: {"wcsph": {"exact_wall_map": True}}})
            self.assertEqual(json.loads(c.with_option(S, name, text)), {block: {"wcsph": {"exact_wall_map": True, c.OPTION: True}}})

    def test_no_start_before_the_tolerances_are_set_again(self):
        key = lambda parity: [w for w in c.missing({**S, "parity": parity}) if "tolerance_source" in w]
        without = {k: v for k, v in S["parity"].items() if k != "tolerance_source"}
        self.assertEqual([len(key(p)) for p in (without, without | {"tolerance_source": "PROPOSAL.md"}, without | SOURCE)], [1, 1, 0])
        with unittest.mock.patch.object(c, "load_set", lambda: {**S, "parity": without}), contextlib.redirect_stdout(io.StringIO()) as said:
            self.assertEqual(c.main(["ready"]), 4)
        self.assertIn("parity.tolerance_source", said.getvalue())

    def test_order_of_the_runs(self):
        legs = list(c.legs(S, pathlib.Path("/o")))
        at = [x[1].as_posix() for x in legs]
        self.assertEqual(at[:4], [f"/o/speed/ring_2mm/{q}" for q in ("A1", "B1", "A2", "B2")])
        self.assertEqual((len(at), len(set(at)), at[-2:]), (28, 28, ["/o/memory/A", "/o/memory/B"]))
        for n, d, program, case, state, _ in legs:
            new = "/B" in d.as_posix()
            self.assertEqual((program.name, case.parent.name), ("program_new" if new or "off" in d.parts else "program_old", "cases_half" if new else "cases"))
            self.assertEqual(state and state.name, None if n != "mixed_2mm" else "state_half.bin" if new else REAL.name)

    def test_state_with_the_option(self):
        scene = {"bodies": [{}, {}], "wcsph": {"exact_wall_map": True, "wall_velocity": "mirror"}}
        old = real_form(t.saved_state(scene, 7, 0.5, lambda k, y: 1.0))
        new = c.state_with_option(old)
        (a, rest_a), (b, rest_b) = parts(old), parts(new)
        self.assertEqual((rest_a, struct.unpack("<Q", new[-8:])[0]), (rest_b, t.fnv(new[:-8])))
        self.assertIs(b["case"]["wcsph"].pop(c.OPTION), True)
        self.assertNotEqual(a.pop("case_fnv1a64"), b.pop("case_fnv1a64"))
        self.assertEqual(a, b)
        n = struct.unpack("<Q", new[12:20])[0]
        case = re.search(rb'"case":(\{.*\}),"case_fnv1a64":"(\w+)"', new[20:20 + n])
        self.assertEqual(f"{t.fnv(case[1]):016x}".encode(), case[2])
        self.assertEqual(case[1], json.dumps(json.loads(case[1]), separators=(",", ":"), sort_keys=True).encode(), "the option stands where the program writes it")
        for bad in (new, old[:-9] + b"x" + old[-8:], b"x" + old[1:], real_form(t.saved_state(scene, 7, 0.5, lambda k, y: 1.0), guard=False)):
            with self.assertRaises(c.run.Refused):
                c.state_with_option(bad)

    @unittest.skipUnless(REAL.is_file(), f"the start state {REAL} is absent")
    def test_the_real_state(self):
        old = REAL.read_bytes()
        new = c.state_with_option(old)
        (a, rest_a), (b, rest_b) = parts(old), parts(new)
        self.assertEqual(rest_a, rest_b)
        self.assertEqual(sorted(c.run.differences(a, b)), ["/case/wcsph/wall_map_half", "/case_fnv1a64"])


@unittest.skipIf(LACK, f"missing: {', '.join(LACK)}")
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
        s["parity"] |= SOURCE
        cases.write_text(json.dumps(s))
        runs = q.repo / "validation/runs"                                                    # this folder itself must be in it, not a link to the real one
        runs.unlink()
        (runs / "M1-115").mkdir(parents=True)
        for p in (ROOT / "validation/runs").iterdir():
            if p.name != "M1-115":
                (runs / p.name).symlink_to(p)
        for p in ("order_test", "stage_marks"):
            shutil.copytree(HERE.parent / p, runs / "M1-115" / p, ignore=shutil.ignore_patterns("__pycache__"))
        git("add", "-A")
        git("commit", "-q", "-m", "parent")
        git("update-ref", "refs/remotes/origin/main", git("rev-parse", "HEAD"))
        shutil.copytree(HERE, runs / "M1-115/half_map", ignore=shutil.ignore_patterns("__pycache__"))
        cls.script = runs / "M1-115/half_map/run_half_map_check.sh"
        text, n = re.subn(r"(?m)^GQ=\S+", f"GQ={q.bin / 'gq'}", cls.script.read_text())
        assert n == 1
        cls.script.write_text(text)
        git("add", "-A")
        git("commit", "-q", "-m", "head")
        q.tool("cargo", CARGO)
        cls.program = q.tool("program_half", f"REV = {git('rev-parse', 'HEAD')!r}" + PROGRAM)
        cls.done = q.tmp / "check/out"
        cls.first = cls.call(cls.done)
        cls.log = (q.tmp / "gq.log").read_text().splitlines()

    @classmethod
    def call(cls, *a, **env):
        return cls.c.call(cls.c, *a, tool=["bash", str(cls.script)], lease=False, STAND_IN=str(cls.program), **env)

    def test_launcher(self):
        r = self.first
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("# Half-precision wall map: kept", r.stdout)
        q = json.loads((self.done / "result.json").read_text())
        self.assertEqual((q["word"], q["rules_broken"] + q["cannot_be_told"]), ("kept", []))
        self.assertEqual({n: m["map_bytes"] for n, m in q["memory"].items()}, {n: [2000, 1000] for n in ("ring_2mm", "splash_4mm", "mixed_2mm", "fresh_2mm", "rest_4mm", c.MEMORY)})
        self.assertEqual({n: v["word"] for n, v in q["without the option"].items()}, {n: "identical" for n in S["parity"]["exact"]})
        judged = {f"{n} {w}" for n in S["parity"]["tolerance"] for w in ("B1 against A1", "B2 against A2", "in the quick subset")}
        self.assertEqual(set(q["tolerance"]), judged)
        self.assertEqual([x.split(" -n ")[0] for x in self.log if x.startswith("run ")], ["run -c cpu:8 -e 20m", "run -c gpu.a2000 -c cpu:2 -e 60m", "run -c gpu.a2000:1GB -c cpu:4 -e 90m"])
        self.assertEqual([x for x in self.log if " cargo " in x], ["parent no card cargo build --release --locked", "head no card cargo build --release --locked",
                         "head no card cargo test --workspace --features gpu --locked --no-run", "head 2 cargo test --workspace --features gpu --locked --no-fail-fast"])
        self.assertEqual(self.call(self.done).returncode, 2)                                  # never over an earlier result

    def test_dry_run_writes_nothing(self):
        before = sorted(self.c.tmp.rglob("*"))
        r = self.call("--dry-run", self.c.tmp / "dry")
        self.assertEqual((r.returncode, r.stdout.count("record.json"), r.stdout.count("-c gpu.a2000"), "would be refused" in r.stdout), (0, 28, 2, False), r.stdout + r.stderr)
        self.assertEqual(sorted(self.c.tmp.rglob("*")), before)
        self.assertEqual(self.call("--wrong").returncode, 2)

    def test_refusals_and_a_failed_gpu_test(self):
        r = self.call(self.c.tmp / "no_lease", NO_LEASE="1")
        self.assertEqual((r.returncode, "no gq lease" in r.stdout), (7, True), r.stdout + r.stderr)
        failed = self.c.tmp / "failed"
        r = self.call(failed, GPU_TESTS_FAIL="1")                                            # a failed test stops nothing: every run follows, and the word is still "rejected"
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        q = json.loads((failed / "result.json").read_text())
        self.assertEqual((q["word"], len(q["rules_broken"]), q["cannot_be_told"]), ("rejected", 1, []))
        self.assertIn("1 GPU tests failed", q["rules_broken"][0])
        self.assertTrue((failed / "memory/B/record.json").is_file())
        self.assertEqual(self.call(self.c.tmp / "own_parent", PARENT="HEAD").returncode, 4)
        cases = self.c.repo / "validation/metrics/small_set/cases.json"
        for key in ("sums_in_any_order", "tolerance_source"):                                # without what PR #287 and the ten draws bring there is no start
            s = json.loads(cases.read_text())
            del s["parity"][key]
            cases.write_text(json.dumps(s))
            self.git("commit", "-q", "-am", "no rule")
            try:
                r = self.call(self.c.tmp / "no_rule")
                self.assertEqual((r.returncode, key in r.stdout, (self.c.tmp / "no_rule").exists()), (4, True, False), r.stdout + r.stderr)
            finally:
                self.git("reset", "-q", "--hard", "HEAD~1")

    def is_(self, code, why, *changes, remove=None, stop=None, late=None, shared=None, failed=False, ended=None):
        """Exit code and one reason after changes (run folder, path in its record, new value or function of the old one; None: taken out)."""
        out = self.c.tmp / self.id().rsplit(".", 1)[1]
        shutil.rmtree(out, ignore_errors=True)
        shutil.copytree(self.done, out, ignore=shutil.ignore_patterns("build"))
        (out / "speed/result.json").unlink()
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
        for d, what in ((stop, {"exit": 101, "record_written": None}), (late, {"exit": -15, "timed_out": True})):
            if d:
                p = out / d / "leg.json"
                p.write_text(json.dumps(json.loads(p.read_text()) | what))
        if shared:
            with open(out / shared / "apps.csv", "a") as f:
                f.write("2026/12/20 07:00:00.2, 99\n")
        if ended is not None:
            (out / "gpu_tests.exit").write_text(f"{ended}\n")
        if failed:
            p = out / "gpu_tests.log"
            p.write_text(p.read_text().replace("ok. 5 passed; 0 failed", "FAILED. 5 passed; 1 failed"))
        r = subprocess.run([sys.executable, str(self.script.parent / "check_half_map.py"), "judge", str(out)], capture_output=True, text=True)
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        self.assertIn(why, r.stdout)
        return r.stdout

    def test_word_of_the_bytes(self):
        of = lambda block, k: (block, "wall_map", k)
        self.is_(1, "map bytes 2000 and 1001 do not halve", ("memory/B", of("scene", "bytes"), 1001))
        self.is_(1, "ring_2mm: map bytes 2000 and 2000 do not halve", ("speed/ring_2mm/B1", of("couette", "bytes"), 2000))
        self.is_(1, "speed/fresh_2mm/B2 ran without the option", ("speed/fresh_2mm/B2", of("scene", "stored_as"), None))
        self.is_(1, "off/splash_4mm ran with the option", ("off/splash_4mm", of("scene", "stored_as"), "x"))

    def test_word_of_the_peak(self):
        peak = lambda saved: ("memory/B", ("scene", "performance", "peak_device_memory_mib"), None if saved is None else lambda v: v + (1000 - saved) / 2**20)
        self.is_(0, "kept", peak(910))                                                       # bytes; the maps save 1000
        for saved in (890, 0, -5000):
            self.is_(1, "base_1.5mm: the peak fell by", peak(saved))
        self.is_(3, "base_1.5mm: no peak memory", peak(None))
        self.is_(3, "memory/B: another process was on the card", peak(0), shared="memory/B")  # the peak is that of the card, so it says nothing then

    def test_word_of_a_shared_card(self):
        for d in ("memory/A", "memory/B", "off/ring_2mm", "off/splash_4mm", "quick/A/rest_4mm", "quick/B/rest_4mm", "quick/A/mixed_2mm", "speed/ring_2mm/A2", "speed/fresh_2mm/B1"):
            with self.subTest(d):
                self.is_(3, f"{d}: another process was on the card", shared=d)
        self.is_(3, "memory/B: another process was on the card", shared="memory/B", stop="memory/B")                                             # it may have run out of memory
        self.is_(1, "map bytes 2000 and 1001 do not halve", ("memory/B", ("scene", "wall_map", "bytes"), 1001), shared="memory/A")              # sharing does not excuse this

    def test_word_of_a_time_limit_and_of_a_gpu_test(self):
        for d in ("memory/B", "speed/fresh_2mm/B1", "quick/B/rest_4mm", "off/ring_2mm"):
            with self.subTest(d):
                self.is_(3, f"{d} stopped: over the time limit", late=d)
        self.is_(1, "1 GPU tests failed; first run them at the parent", failed=True)
        self.is_(3, "the GPU tests ended with 124 and name no failed test", ended=124)       # over time, or a test program that crashed

    def test_word_of_the_answers(self):
        more = lambda f: lambda bodies: [b | {"series": [[r[0], r[1], r[2] * f, *r[3:]] for r in b["series"]]} for b in bodies]
        bodies, limit = ("scene", "body_loads", "bodies"), S["parity"]["tolerance"]["mixed_2mm"]["torque_nm"]
        self.assertEqual(list(limit), ["relative"])
        self.is_(0, "kept", ("speed/mixed_2mm/B2", bodies, more(1 + 0.9 * limit["relative"])))
        for d, why in (("speed/mixed_2mm/B1", "mixed_2mm B1 against A1: torque_nm"), ("speed/mixed_2mm/B2", "mixed_2mm B2 against A2: torque_nm"), ("quick/B/mixed_2mm", "mixed_2mm in the quick subset: torque_nm")):
            self.is_(1, why, (d, bodies, more(1 + 1.2 * limit["relative"])))
        ledger = ("scene", "circulation", "ledger", "excluded")
        self.is_(1, "mixed_2mm runaways with the option: fails, new", ("quick/B/mixed_2mm", ledger, 2))
        self.is_(3, "mixed_2mm runaways with the option: fails, new", ("quick/B/mixed_2mm", ledger, 2), ("quick/A/mixed_2mm", ledger, 2))       # then the set itself is out of order
        self.is_(1, "splash_4mm without the option against the old program: different", ("off/splash_4mm", ("scene", "extra"), 1))

    def test_word_of_the_speed_and_of_missing_runs(self):
        slow = lambda q: (f"speed/fresh_2mm/{q}", ("scene", "performance", "elapsed_s"), lambda v: v * 1.04)
        self.is_(1, "fresh_2mm lost speed", slow("B1"), slow("B2"))
        self.is_(3, "speed of fresh_2mm", slow("B1"))                                         # the two runs of B differ too much
        self.is_(3, "quick/B/rest_4mm missing", remove="quick/B/rest_4mm")
        self.is_(1, "memory/B", stop="memory/B")
        self.is_(3, "memory/A", stop="memory/A")


if __name__ == "__main__":
    unittest.main()
