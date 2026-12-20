#!/usr/bin/env python3
"""Tests of the series film_causes (M1-118): the rules with made-up records, and the launcher with stand-ins for gq, nvidia-smi and the program. No card, no
network. LLM-built (R26/A71), not expert-reviewed."""
import hashlib, json, math, os, pathlib, signal, subprocess, sys, tempfile, time, unittest

import numpy as np

import film_causes as f                                                                      # puts the folders of series 2 and of the small set on the path
import test_still_water as first

HERE = pathlib.Path(__file__).resolve().parent
LAUNCHER = HERE / "queue_film_causes.sh"
REV = "a" * 40

# Writes what the release program writes, as far as the judge reads it. HOLDS: lists of options (as JSON, {option: value}) with which the film holds at 4 and
# 0.5 mm. FIRST: spacing -> time of the first oil. The film at 1 mm carries a wave that grows at the rate GROWS.
PROGRAM = f"""#!{sys.executable}
import json, math, os, pathlib, sys, time
left_out = json.loads({json.dumps(first.LEFT_OUT)!r})
path = pathlib.Path(sys.argv[2])
c, name = json.loads(path.read_text())["couette"], path.stem
if os.environ.get("CUDA_VISIBLE_DEVICES", "") == "":
    sys.exit("wcsph: not accepted" if name == os.environ.get("REFUSES") else 'Error: DriverError(CUDA_ERROR_NO_DEVICE, "no CUDA-capable device is detected")')
open(os.environ["RUN_LIST"], "a").write(name + "\\n")
if name == os.environ.get("CRASHES"): sys.exit("out of memory")
if name == os.environ.get("HANGS"): time.sleep(100)
w, mm = c["wcsph"], round(1000 * c["spacing_m"], 1)
end = w["end_time_s"]
at = json.loads(os.environ.get("FIRST", "{{}}")).get(str(mm), dict([(4.0, 0.79), (2.0, 0.7), (1.0, 0.65), (0.5, 0.43)])[mm])
if any(all(w.get(k, False) == v for k, v in q.items()) for q in json.loads(os.environ.get("HOLDS", "[]"))) or end < at: at = None
stop = "max |u| exceeds 0.3 c0: sound speed assumption broken" if at or name == os.environ.get("STOPS") else None
until = at + 0.32 if at else 1.1 if stop else end
history = [[t, 0.1, 0.045, 0.045, int(500 * (t - at)) if at and t >= at else 0, 0] for t in (0.01 * k for k in range(1, round(100 * until) + 1))]
layer = []
if mm == 1.0 and end < 1:
    size, n = 0.25 * math.exp(float(os.environ.get("GROWS", 1.5)) * end), 1230
    layer = [[0.08 * math.cos(a), 0.08 * math.sin(a), 0.1] for a in (b - size / 70 * math.sin(70 * b) for b in (2 * math.pi * (k + 0.5) / n for k in range(n)))]
film = dict(stopped=stop, thrown_off=dict(particles_ever=history[-1][4], first_time_s=at), lost=dict(particles_ever=3 if name == os.environ.get("LOSES") else 0), last_layer=layer)
shown = dict(c, wcsph=dict((k, v) for k, v in w.items() if k not in left_out or left_out[k] != v))
steps = math.ceil(end / (0.375 * c["spacing_m"] / 10.1))
pathlib.Path(sys.argv[4]).write_text(json.dumps(dict(code_revision="{REV}", case=shown, couette=dict(fluid_particles=768, simulated_time_s=until, steps=steps, history=history,
    derived=dict(dt_s=end / steps), wall_map_guard=dict(uses=0), film=film))))
sys.exit(1)
"""
LOST = [{"status": "missing", "why": "not run"}, {"status": "stopped", "why": "over the time limit"}, {"status": "refused", "why": "another case"}]


def row(at=0.79, share=0.13, **more):
    return {"status": "done", "why": "", "thrown_off": 0 if at is None else 100, "first_thrown_off_s": at, "share": 0 if at is None else share, **more}


class Combination(unittest.TestCase):
    def rows(self, *hold, **other):
        return {n: row(None if s in hold else 0.79) for n, (kind, s, _) in f.RUNS.items() if kind == "thin"} | other

    def check(self, rows, word, smallest=None, runs=()):
        a = f.answer_combination(rows)
        self.assertEqual((a["word"], a.get("smallest"), f.chosen(rows)), (word, smallest, list(runs)), a["why"])
        return a

    def test_the_smallest_set_is_named(self):
        self.check(self.rows("RD", "CRD", "SRD"), "a combination", ["RD"], ["fine_RD"])
        self.check(self.rows("SRD", "CSRD"), "a combination", ["SRD"], ["fine_SRD"])

    def test_the_runs_at_half_a_millimetre(self):
        self.check(self.rows("CI", "RD", "SD"), "a combination", ["CI", "SD", "RD"], ["fine_SD"])    # without inward damping first, then the order of the table
        self.check(self.rows("DI", "SRD", "CSRD"), "a combination", ["DI"], ["fine_DI", "fine_SRD"])  # the smallest needs inward damping: also the smallest without
        self.check(self.rows("DI", "CDI"), "a combination", ["DI"], ["fine_DI"])

    def test_every_start_counts(self):
        for flow in f.FLOWS:
            self.check(self.rows("RD", **{f.thin("RD", flow): row(0.9)}), "cannot be told")

    def test_nothing_to_name(self):
        self.assertIn("no set", self.check(self.rows(), "cannot be told")["why"][0])
        self.assertIn("locked scheme itself", self.check(self.rows("", "RD"), "cannot be told")["why"][0])
        self.assertIn("alone", self.check(self.rows("R", "RD"), "cannot be told")["why"][0])

    def test_lost_runs(self):
        for q in LOST:
            self.check(self.rows("RD", thin_RD_081=q), "cannot be told")                       # of the set itself
            self.check(self.rows("SRD", **{f.thin("CS", x): q for x in f.FLOWS}), "cannot be told")  # of a smaller one
            self.check(self.rows("RD", **{f.thin("", x): q for x in f.FLOWS}), "cannot be told")     # of the locked scheme
            self.check(self.rows("RD", thin_CS_079=q), "a combination", ["RD"], ["fine_RD"])   # its other starts threw oil off: that is its answer
            self.check(self.rows("RD", **{f.thin("CSR", x): q for x in f.FLOWS}), "a combination", ["RD"], ["fine_RD"])  # a larger one

    def test_chance(self):
        a = f.answer_combination(self.rows("RD", thin_CS_079=row(None), thin_C_080=row(None), thin_S_081=row(None)))
        self.assertAlmostEqual(a["share_of_other_runs_that_held"], 3 / 93)
        self.assertAlmostEqual(a["sets_expected_by_chance"], 26 * (3 / 93)**3)


class Spacing(unittest.TestCase):
    def setUp(self):
        self.known = f.KNOWN_HALF_MM

    def tearDown(self):
        f.KNOWN_HALF_MM = self.known

    def rows(self, two=(0.9, 0.10), one=(1.0, 0.05), **other):
        return {f"{p}_{f.start(x)}": row(*v) for p, v in (("thin_none", (0.79, 0.13)), ("roll_2mm", two), ("roll_1mm", one)) for x in f.FLOWS} | other

    def word(self, *a, **more):
        return f.answer_spacing(self.rows(*a, **more))["word"]

    def test_the_word(self):
        self.assertEqual(self.word(), "cannot be told")                                       # the run at 0.5 mm that is known speaks against it
        self.assertEqual(f.answer_spacing(self.rows())["why"], ["start 0.8: 0.5 mm is not nearer to a film that holds than 1 mm"])
        f.KNOWN_HALF_MM = row(None)
        self.assertEqual([self.word(), self.word((None,), (None,)), self.word((0.9, 0.10), (None,))], ["the spacing"] * 3)
        for two, one in (((0.7, 0.10), (1.0, 0.05)), ((0.9, 0.14), (1.0, 0.05)), ((0.9, 0.10), (0.85, 0.05)), ((None,), (1.0, 0.05))):     # earlier, more, earlier again, worse than none
            self.assertEqual(self.word(two, one), "cannot be told")
        self.assertEqual(self.word(roll_1mm_081=row(0.5)), "cannot be told")                  # every start counts
        self.assertEqual(self.word(thin_none_079=row(None)), "cannot be told")                # no fault to remove
        for q in LOST:
            self.assertEqual(self.word(roll_2mm_079=q), "cannot be told")


class Growth(unittest.TestCase):
    THEORY = f.growth_in_theory(0.80, f.TIMES_S)

    def rows(self, factor=1.0, size=0.15, at=0.75, **other):
        out = {f"roll_1mm_{f.start(x)}": row(at, dt_s=1e-5) for x in f.FLOWS}
        return out | {f"grow_{f.start(x)}_{round(1000 * t)}ms": row(None, dt_s=1e-5, unevenness=size * g**factor) for x in f.FLOWS for t, g in zip(f.TIMES_S, self.THEORY)} | other

    def check(self, word, why="", **more):
        a = f.answer_growth(self.rows(**more))
        self.assertEqual((a["word"], why in "; ".join(a["why"])), (word, True), a["why"])
        return a["figures"]

    def test_the_word(self):
        g = self.check("growth as in theory")["080"]
        self.assertEqual((len(g["times_s"]), round(g["rate_over_theory"], 2)), (6, 1.0))
        self.check("cannot be told", "0.40 times the rate", factor=0.4)
        self.check("cannot be told", "2.20 times the rate", factor=2.2)
        self.check("cannot be told", "too little for holes", size=0.02)
        self.check("cannot be told", "only 2 states before the break", at=0.35)
        self.check("cannot be told", "nothing is thrown off at 1 mm", at=None)

    def test_lost_runs(self):
        for q in (*LOST, row(None, dt_s=1.1e-5, unevenness=0.2), row(0.28, dt_s=1e-5, unevenness=0.2)):      # also another time step, and oil that fell in the short run only
            self.check("cannot be told", "start 0.79, 0.3 s", grow_079_300ms=q)
        for q in LOST:
            self.check("cannot be told", q["why"], roll_1mm_081=q)
            self.check("growth as in theory", at=0.65, grow_079_600ms=q)                      # later than the states that count

    def layer(self, size, waves=70):
        """Particles at 1 mm whose number along the wall follows the steady film with one wave on it."""
        grid = f.film_theory.angles(36000)
        h = f.film_theory.film(grid) * (1 + size * np.sin(waves * grid))
        cum = np.cumsum(h) * f.film_theory.R * f.film_theory.TURN / 36000 / 1e-6
        a = np.interp(np.arange(int(cum[-1])) + 0.5, cum, grid)
        return [(0.08 * math.cos(x), 0.08 * math.sin(x), 0.1) for x in a]

    def test_the_figure_is_that_of_a_wave_put_in(self):
        for size in (0.05, 0.1, 0.3):
            self.assertAlmostEqual(f.unevenness(self.layer(size), 0.80), size / math.sqrt(2), delta=0.002)
        self.assertLess(f.unevenness(self.layer(0), 0.80), 0.001)                             # the steady film itself is even
        self.assertLess(f.unevenness(self.layer(0.3, 20), 0.80), 0.002)                       # a 25 mm wave is not in the band

    def test_the_theory_stays_below_the_best_wave(self):
        g = f.growth_in_theory(0.80, (0.1, 0.6, 1.25))
        self.assertTrue(1 < g[0] < g[1] < g[2] < 8.67)
        self.assertAlmostEqual(g[1] / g[0], 2.1, delta=0.05)


class Cases(unittest.TestCase):
    def test_each_run_is_the_locked_case_with_its_changes(self):
        made, small = f.cases(), f.run.load_set()
        with tempfile.TemporaryDirectory() as t:
            thin, roll = (json.loads(p.read_text()) for p in f.run.write_cases(small, ["film_thin", "film_roll"], pathlib.Path(t) / "c").values())
        self.assertEqual((made["thin_none_080"], len(f.SETS), len(f.PLANNED)), (thin, 32, 123))
        for name, (kind, s, (flow, end)) in f.RUNS.items():
            a, b = made[name]["couette"], (thin if kind == "thin" else roll)["couette"]
            differ = {k: v for k, v in a["wcsph"].items() if b["wcsph"].get(k) != v}
            self.assertEqual({k: v for k, v in differ.items() if k != "end_time_s"}, f.switches(s), name)
            self.assertEqual((a["film"]["flow_over_largest"], "end_time_s" in differ), (flow, bool(end)), name)
            self.assertAlmostEqual(a["length_z_m"] / a["spacing_m"], 10)
            if kind != "fine":
                self.assertAlmostEqual(a["film"]["off_film_spacings"] * a["spacing_m"], 0.012)
            if end:
                steps = a["wcsph"]["end_time_s"] / f.step_s(a)
                self.assertAlmostEqual(steps, round(steps), delta=1e-6)
                self.assertEqual(math.ceil(a["wcsph"]["end_time_s"] / (0.375 * a["spacing_m"] / 10.1)), round(steps))      # so the program takes the same step
                self.assertLess(abs(a["wcsph"]["end_time_s"] - end), 1e-4)
        self.assertEqual(f.switches("CSRDI"), {k: v for o in f.FIVE.values() for k, v in o.items()})

    def test_the_time_limit_of_the_whole_never_cuts_a_run(self):
        self.assertGreater(f.limit(), sum(f.TIME_LIMIT_S[f.RUNS[n][0]] for n in f.PLANNED) + 2 * f.TIME_LIMIT_S["fine"])


class Launcher(unittest.TestCase):
    stand_in = first.Launcher.stand_in

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.tmp = pathlib.Path(self.t.name).resolve()
        self.bin, self.log, self.ran, self.out = self.tmp / "bin", self.tmp / "gq.log", self.tmp / "ran", self.tmp / "out"
        self.bin.mkdir()
        self.log.touch()
        self.ran.touch()
        self.program = self.stand_in("program", PROGRAM)
        self.say_program(hashlib.sha256(self.program.read_bytes()).hexdigest())
        self.stand_in("nvidia-smi", f"#!{sys.executable}\nprint('NVIDIA RTX A2000 12GB')\n")
        self.stand_in("gq", f"""#!{sys.executable}
import os, sys
open({str(self.log)!r}, "a").write(" ".join(sys.argv[1:]) + "\\n")
cmd = sys.argv[sys.argv.index("--") + 1:]
if "gpu.a2000:1GB" in sys.argv and not os.environ.get("NO_LEASE"): os.environ.update(GQ_LEASE="t", CUDA_VISIBLE_DEVICES=os.environ.get("GQ_CARD", "2"))
os.execvp(cmd[0], cmd)
""")

    def tearDown(self):
        self.t.cleanup()

    def say_program(self, sha):
        self.program.with_name("run.json").write_text(json.dumps({"revision": REV, "sha256": {"program": sha}}))

    def env(self, **more):
        return {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}", "SMALL_SET_GQ": str(self.bin / "gq"), "RUN_LIST": str(self.ran), **more}

    def start(self, *a, **more):
        return subprocess.run(["bash", str(LAUNCHER), *map(str, a)], env=self.env(**more), capture_output=True, text=True, timeout=600)

    def words(self):
        q = json.loads((self.out / "result.json").read_text())
        return q, [a["word"] for a in q["answers"].values()]

    def test_dry_run_prints_everything_and_writes_nothing(self):
        r = self.start("--dry-run", self.out)
        self.assertEqual((r.returncode, self.out.exists(), self.log.read_text()), (0, False, ""), r.stderr)
        for text, n in (("cargo", 0), ("gq run -c gpu.a2000:1GB", 1), (f"timeout -k 60 {f.limit()} bash", 1), ("CUDA_VISIBLE_DEVICES= ", 149), ("run.log 2>&1", 123), ("option_switches/program ", 2), ("film_causes.py judge", 1)):
            self.assertEqual(r.stdout.count(text), n, text)

    def test_whole_series_then_a_stop_and_going_on(self):
        """The launcher is ended while it works; then one run stops although nothing fell, one crashes; then all is made good."""
        more = dict(HOLDS=json.dumps([f.switches("DI"), f.switches("SRD")]), GQ_CARD="4")
        with open(self.tmp / "launcher.log", "w") as log:
            p = subprocess.Popen(["bash", str(LAUNCHER), str(self.out), str(self.program)], env=self.env(HANGS="thin_S_080", **more), stdout=log, stderr=log)
            while "thin_S_080" not in self.ran.read_text() and p.poll() is None:
                time.sleep(0.1)
            r = self.start("--go-on", self.out, **more)                                        # while the first still works: no second run beside it
            self.assertEqual((r.returncode, "another launcher works" in (self.out / "card.log").read_text()), (7, True), r.stdout + r.stderr)
            p.send_signal(signal.SIGTERM)
            p.wait(60)
        self.assertEqual((self.ran.read_text().split(), (self.out / "thin_S_080/end.txt").exists()), (["thin_none_080", "thin_C_080", "thin_S_080"], False))
        r = self.start("--go-on", self.out, STOPS="thin_DI_079", CRASHES="roll_2mm_081", **more)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)                                 # growth is told, the other two are not
        q, words = self.words()
        self.assertEqual(words, ["cannot be told", "cannot be told", "growth as in theory"])
        self.assertEqual((q["runs"]["thin_DI_079"]["status"], q["runs"]["roll_2mm_081"]["why"], q["chosen_at_half_mm"]), ("stopped", "exit 1: out of memory", []))
        ran = self.ran.read_text().split()
        self.assertEqual((ran.count("thin_C_080"), ran.count("thin_S_080"), len({*ran})), (1, 2, 123))
        self.assertTrue((self.out / "thin_S_080.cut_off_1").is_dir())
        before = len(ran)
        r = self.start("--go-on", self.out, **more)                                            # a stop by the program is its answer and stays; the crash is made again
        self.assertEqual((r.returncode, self.ran.read_text().split()[before:]), (0, ["roll_2mm_081"]), r.stdout + r.stderr)
        self.assertEqual(self.words()[0]["runs"]["roll_2mm_081"]["status"], "done")

    def test_whole_series_with_the_runs_at_half_a_millimetre(self):
        more = dict(HOLDS=json.dumps([f.switches("DI"), f.switches("SRD")]))
        r = self.start(self.out, self.program, **more)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        q, words = self.words()
        self.assertEqual(words, ["a combination", "cannot be told", "growth as in theory"])
        self.assertEqual((q["answers"]["combination"]["holding"], q["chosen_at_half_mm"], self.ran.read_text().split()), ([s for s in f.SETS if {*"DI"} <= {*s} or {*"SRD"} <= {*s}], ["fine_DI", "fine_SRD"], [*f.PLANNED, "fine_DI", "fine_SRD"]))
        self.assertEqual((q["runs"]["thin_none_080"]["share"], {*q["runs"]["thin_none_080"]["sha256"]}), (150 / 768, {"record.json", "run.log", "end.txt"}))
        table = (self.out / "table.md").read_text()
        for text in ("a combination**: density diffusion + inward damping", "That is a clue and no cure", "`fine_SRD`", "growth as in theory**", "control: wall suction off"):
            self.assertIn(text, table)
        r = self.start("--go-on", self.out, **more)                                            # nothing is left: no lease, the same answer
        self.assertEqual((r.returncode, self.log.read_text().count("gpu.a2000:1GB"), self.words()[0]), (0, 1, q), r.stdout + r.stderr)
        self.assertEqual(self.start(self.out, self.program).returncode, 2)                     # never over an earlier result
        for n in ("grow_079_100ms", "fine_SRD"):
            (self.out / n / "end.txt").write_text("over the time limit of 1 s\n")
        self.assertEqual(f.left(self.out), ["grow_079_100ms", "fine_SRD"])                     # a growth run without an end does not hold up those at 0.5 mm
        (self.out / "thin_CS_079/end.txt").unlink()
        self.assertEqual(f.left(self.out), ["thin_CS_079", "grow_079_100ms"])                  # a run the rule reads does

    def test_refusals(self):
        self.assertEqual([self.start(*a).returncode for a in ((), ("--go-on", self.out), ("--go-on", self.out, self.program), (f.run.ROOT / "out_of_place", self.program), (self.out, self.tmp / "none"))], [2, 2, 2, 2, 4])
        r = self.start(self.tmp / "refused", self.program, REFUSES="thin_CSRDI_081")
        self.assertEqual((r.returncode, "refuses thin_CSRDI_081" in r.stderr, self.log.read_text()), (4, True, ""), r.stdout + r.stderr)
        for k, (more, why) in enumerate((({"NO_LEASE": "1"}, "no gq lease"), ({"GQ_CARD": "0"}, "only GPU 2 or 4"))):
            out = self.tmp / f"card{k}"
            r = self.start(out, self.program, **more)
            self.assertEqual((r.returncode, why in (out / "card.log").read_text(), self.ran.read_text()), (7, True, ""), r.stdout + r.stderr)
        case = self.tmp / "card0/cases/thin_none_080.json"
        case.write_text(case.read_text() + " ")                                                # a case that changed since prepare
        self.assertEqual(self.start("--go-on", self.tmp / "card0").returncode, 4)
        self.say_program("0" * 64)
        self.assertEqual(self.start(self.out, self.program).returncode, 4)


if __name__ == "__main__":
    unittest.main()
