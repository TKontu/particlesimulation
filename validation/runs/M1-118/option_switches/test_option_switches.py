#!/usr/bin/env python3
"""Tests of the series option_switches (M1-118): the rules, reading made-up records, and the launcher with stand-ins for gq, cargo, git, nvidia-smi and both
programs. No card, no network. LLM-built (R26/A69), not expert-reviewed."""
import json, os, pathlib, signal, subprocess, sys, tempfile, time, unittest

import option_switches as o                                                                  # puts the folder still_water on the path
import test_still_water as first

HERE = pathlib.Path(__file__).resolve().parent
LAUNCHER = HERE / "queue_option_switches.sh"
REV = "a" * 40

# Writes what the release program writes, as far as the judges read it. FILM_HOLDS, JET_RIGHT: the switches (as JSON, {option: value}) without which the fault is gone.
PROGRAM = f"""#!{sys.executable}
import json, os, pathlib, sys
import numpy as np
left_out = json.loads({json.dumps(first.LEFT_OUT)!r})
path = pathlib.Path(sys.argv[2])
case, name = json.loads(path.read_text()), path.stem
if "scene" in case:
    print(json.dumps(dict(code_revision=os.environ.get("REV", "{REV}"), scene=dict(fluid_particles=48412)))); sys.exit()
if os.environ.get("CUDA_VISIBLE_DEVICES", "") == "":
    sys.exit("wcsph: not accepted" if name == os.environ.get("REFUSES") else 'Error: DriverError(CUDA_ERROR_NO_DEVICE, "no CUDA-capable device is detected")')
open(os.environ["RUN_LIST"], "a").write(name + "\\n")
if name == os.environ.get("CRASHES"): sys.exit("out of memory")
if name == os.environ.get("HANGS"): import time; time.sleep(100)
(kind, c), = case.items()
w, out = c["wcsph"], pathlib.Path(sys.argv[4])
gone = lambda var: any(all(w.get(k, False) == v for k, v in q.items()) for q in json.loads(os.environ.get(var, "[]")))
shown = dict(c, wcsph=dict((k, v) for k, v in w.items() if k not in left_out or left_out[k] != v))
rec = dict(code_revision="{REV}", case=shown)
if kind == "couette":
    off = 0 if gone("FILM_HOLDS") else 101
    stop = "step 7449: max |u| exceeds 0.3 c0: sound speed assumption broken" if off or name == os.environ.get("STOPS") else None
    rec[kind] = dict(fluid_particles=768, simulated_time_s=1.1 if stop else w["end_time_s"], steps=7449, history=[[0.0, 0.1, 0.045], [1.0, 0.1, 0.044]], wall_map_guard=dict(uses=0),
        film=dict(stopped=stop, thrown_off=dict(particles_ever=off, first_time_s=0.79 if off else None), lost=dict(particles_ever=88 if off else 3 if name == os.environ.get("LOSES") else 0)))
    out.write_text(json.dumps(rec)); sys.exit(1)
if name == os.environ.get("STOPS"): sys.exit("error: max |u| = 10.1 m/s exceeds 0.2 c0 = 10 m/s at step 12: sound speed assumption broken")
rho, v, high, dp, depth = c["density_kg_m3"], c["initial_velocity_m_s"][0], c["column_m"][1], c["spacing_m"], c["spacing_m"] * c["slab_layers"]
flux, states = rho * v * v * high, out.with_name("record_states")
states.mkdir()
for k, t in enumerate((0.0, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.32)):
    p = np.zeros((1, 7), "<f4"); p[0, 3] = (rho * v * high * c["column_m"][0] - flux * t) * depth / (rho * dp ** 3)
    (states / f"state_{{k:04d}}.bin").write_bytes(np.array([1.0, t], "<f8").tobytes() + p.tobytes())
p = (1.0 if gone("JET_RIGHT") else 1.323) * flux / 0.01
with open(out.with_name("record_probes.csv"), "w") as f:
    print("t_s,p_w0,p_w1", file=f)
    for k in range(321): print(k / 1000, 1.5 * p, -0.5 * p, sep=",", file=f)
rec[kind] = dict(steps=9387, derived=dict(steps=9387), wall_map_guard=dict(uses=0))
out.write_text(json.dumps(rec))
"""


def film(off=101, **more):
    return {"status": "done", "why": "", "thrown_off": off, **more}


def jet(force=1.323):
    return {"status": "done", "why": "", "force": force}


def still(mean, end=None):
    return {"status": "done", "why": "", "mean_mm_s": mean, "at_end_mm_s": mean if end is None else end}


LOST = [{"status": "missing", "why": "not run"}, {"status": "stopped", "why": "over the time limit"}, {"status": "refused", "why": "another case"}]


class Rules(unittest.TestCase):
    def rows(self, which, make, **other):
        return {n: make(option, order) for n, (c, option, order) in o.RUNS.items() if c == which} | other

    def check(self, say, rows, word, options):
        a = say(rows)
        self.assertEqual((a["word"], a["options"]), (word, options), a["why"])
        return a

    def test_film_and_jet(self):
        for say, which, bad, good, prefix in ((o.answer_film, o.FILM, film(), film(0), "film"), (o.answer_jet, o.JET, jet(), jet(1.0), "jet")):
            rows = lambda gone, **other: self.rows(which, lambda option, _: good if option in gone else bad, **other)
            options = [p for c, p, _ in o.RUNS.values() if c == which and p]
            for p in options:
                self.check(say, rows([p]), "one option", [p])
            self.check(say, rows(["density reset", "corner push"]), "more than one", ["corner push", "density reset"])
            self.assertIn("no option alone" if prefix == "jet" else "every run", self.check(say, rows([]), "cannot be told", [])["why"][0])
            self.assertIn("the locked scheme itself", self.check(say, rows([None, "corner push"]), "cannot be told", [])["why"][0])
            for q in LOST:                                                                    # a lost run never counts for an answer
                self.check(say, rows(["corner push"], **{f"{prefix}_density_reset": q}), "cannot be told", ["corner push"])
                self.check(say, rows(["corner push"], **{f"{prefix}_corner_push": q}), "cannot be told", [])
                self.check(say, rows(["corner push"], **{f"{prefix}_locked": q}), "cannot be told", [])
                a = self.check(say, rows(["corner push", "density diffusion"], **{f"{prefix}_density_reset": q}), "more than one", ["corner push", "density diffusion"])
                self.assertEqual(a["why"], [f"{prefix}_density_reset: {q['status']}: {q['why']}"])

    def test_the_band_of_the_jet(self):
        for force, word in ((0.949, "cannot be told"), (0.95, "one option"), (1.05, "one option"), (1.051, "cannot be told")):
            self.assertEqual(o.answer_jet(self.rows(o.JET, lambda option, _: jet(force) if option == "tension floor" else jet()))["word"], word, force)

    def test_one_drop_is_thrown_off(self):
        self.check(o.answer_film, self.rows(o.FILM, lambda option, _: film(1) if option == "corner push" else film()), "cannot be told", [])

    def test_still_water(self):
        rows = lambda with_, without, **other: self.rows(o.STILL, lambda option, order: still((without if option else with_)[order - 3]), **other)
        a = self.check(o.answer_still, rows([60, 70, 300, 400, 80], [18, 9, 20, 59.9, 5]), "one option", ["corner push"])
        self.assertEqual(a["runs_that_meet_the_limit_at_the_end"], {"with": 0, "without": 2})
        for without in ([18, 9, 20, 60, 5], [18, 9, 20, 61, 5], [500, 600, 700, 800, 900]):  # equal, overlap, the other way round
            self.assertIn("is not below", self.check(o.answer_still, rows([60, 70, 300, 400, 80], without), "cannot be told", [])["why"][0])
        for n in (n for n, (c, _, _) in o.RUNS.items() if c == o.STILL):
            for q in LOST:
                self.check(o.answer_still, rows([300] * 5, [10] * 5, **{n: q}), "cannot be told", [])


class Cases(unittest.TestCase):
    def test_each_run_is_the_locked_case_with_one_switch(self):
        c = o.cases()
        self.assertEqual([len([1 for w, _, _ in o.RUNS.values() if w == k]) for k in (o.FILM, o.JET, o.STILL)], [6, 9, 10])
        self.assertEqual([w for w, _, _ in o.RUNS.values()], [o.FILM] * 6 + [o.JET] * 9 + [o.STILL] * 10)
        locked = {o.FILM: c["film_locked"], o.JET: c["jet_locked"], o.STILL: o.still_water.cases()["locked"]}
        scheme = o.run.scheme_of(o.run.load_set())
        for name, (which, option, _) in o.RUNS.items():
            a, b = o.block(c[name]), o.block(locked[which])
            self.assertEqual({**a, "wcsph": 0}, {**b, "wcsph": 0}, name)
            differ = {k: a["wcsph"].get(k) for k in {*a["wcsph"], *b["wcsph"]} if a["wcsph"].get(k) != b["wcsph"].get(k)}
            self.assertEqual(differ, {**o.FIVE, **o.MORE}[option] if option else {}, name)
            self.assertEqual({k for k, v in scheme.items() if a["wcsph"].get(k) != v}, {*differ} & {*scheme}, name)
        self.assertEqual(c["still_without_corner_push_3"], o.still_water.cases()["locked_without_corner_push"])
        self.assertFalse({order for w, _, order in o.RUNS.values() if w == o.STILL} & {order for _, _, order in o.still_water.RUNS.values()})

    def test_the_time_limit_of_the_whole_never_cuts_a_run(self):
        self.assertGreater(o.limit(), sum(o.TIME_LIMIT_S[w] for w, _, _ in o.RUNS.values()))


class Launcher(unittest.TestCase):
    stand_in = first.Launcher.stand_in

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.tmp = pathlib.Path(self.t.name).resolve()
        self.bin, self.log, self.ran, self.out = self.tmp / "bin", self.tmp / "gq.log", self.tmp / "ran", self.tmp / "out"
        self.bin.mkdir()
        self.log.touch()
        self.ran.touch()
        self.tool, self.program = self.stand_in("tool", first.TOOL), self.stand_in("program", PROGRAM)
        self.stand_in("nvidia-smi", f"#!{sys.executable}\nimport os\nprint(os.environ.get('SMI_NAME', 'NVIDIA RTX A2000 12GB'))\n")
        self.stand_in("git", "#!/bin/bash\necho -n \"${GIT_SAYS:-}\"\n")
        self.stand_in("cargo", "#!/bin/bash\nexit 101\n")
        self.stand_in("gq", f"""#!{sys.executable}
import os, sys
open({str(self.log)!r}, "a").write(" ".join(sys.argv[1:]) + "\\n")
cmd = sys.argv[sys.argv.index("--") + 1:]
if "gpu.a2000:1GB" in sys.argv and not os.environ.get("NO_LEASE"): os.environ.update(GQ_LEASE="t", CUDA_VISIBLE_DEVICES=os.environ.get("GQ_CARD", "2"))
os.execvp(cmd[0], cmd)
""")

    def tearDown(self):
        self.t.cleanup()

    def env(self, **more):
        corner = json.dumps([o.FIVE["corner push"]])
        return {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}", "SMALL_SET_GQ": str(self.bin / "gq"), "RUN_LIST": str(self.ran), "FILM_HOLDS": corner, "JET_RIGHT": corner, **more}

    def start(self, *a, **more):
        return subprocess.run(["bash", str(LAUNCHER), *map(str, a)], env=self.env(**more), capture_output=True, text=True, timeout=600)

    def result(self):
        q = json.loads((self.out / "result.json").read_text())
        return q, {p: (a["word"], a["options"]) for p, a in q["answers"].items()}

    def test_dry_run_prints_everything_and_writes_nothing(self):
        r = self.start("--dry-run", self.out)
        self.assertEqual((r.returncode, self.out.exists(), self.log.read_text()), (0, False, ""), r.stderr)
        for text, n in (("cargo build --release --locked -j 4", 2), ("gq run -c gpu.a2000:1GB", 1), (f"timeout -k 60 {o.limit()} bash", 1), ("--check", 10), ("CUDA_VISIBLE_DEVICES= ", 15), ("run.log 2>&1", 25), ("option_switches.py judge", 1)):
            self.assertEqual(r.stdout.count(text), n, text)

    def test_whole_series(self):
        r = self.start(self.out, self.program, self.tool, GQ_CARD="4")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        q, words = self.result()
        self.assertEqual(words, dict.fromkeys(("film", "jet", "still water"), ("one option", ["corner push"])))
        self.assertEqual((self.log.read_text().count("gpu.a2000:1GB"), {x["status"] for x in q["runs"].values()}), (1, {"done"}))
        a, b, c = (q["runs"][n] for n in ("film_locked", "jet_locked", "still_with_corner_push_3"))
        self.assertEqual((a["thrown_off"], a["first_thrown_off_s"], bool(a["stopped_by_the_program"]), q["runs"]["film_corner_push"]["thrown_off"]), (101, 0.79, True, 0))
        self.assertEqual((round(b["force"], 3), round(b["from_lost_momentum"], 3), b["negative_readings"], round(b["from_pressure_positive_only"], 3)), (1.323, 1.0, 0.5, 1.984))
        self.assertEqual((round(c["mean_mm_s"]), {"history.csv", "result.json", "state_0009.bin"} <= {*c["sha256"]}, len(b["sha256"])), (390, True, 5))
        table = (self.out / "table.md").read_text()
        self.assertEqual(table.count("**Answer by RULES.md: one option**: corner push"), 3)
        self.assertIn("is met by 0 of 5 runs with the corner push and by 0 of 5 without it", table)
        r = self.start("--go-on", self.out)                                                    # nothing is left: no lease, the same answer
        self.assertEqual((r.returncode, self.log.read_text().count("gpu.a2000:1GB"), self.result()[0]), (0, 1, q), r.stdout + r.stderr)
        self.assertEqual(self.start(self.out, self.program, self.tool).returncode, 2)         # never over an earlier result

    def test_lost_runs_are_judged_and_made_again(self):
        """One film run that stops although nothing fell, one jet run that the program stops, one that crashes."""
        both = json.dumps([o.FIVE["corner push"], o.FIVE["density diffusion"]])
        r = self.start(self.out, self.program, self.tool, STOPS="film_corner_push", CRASHES="jet_density_reset", JET_RIGHT=both)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        q, words = self.result()
        self.assertEqual(words, {"film": ("cannot be told", []), "jet": ("more than one", ["corner push", "density diffusion"]), "still water": ("one option", ["corner push"])})
        self.assertEqual((q["runs"]["film_corner_push"]["status"], q["runs"]["jet_density_reset"]["why"]), ("stopped", "exit 1: out of memory"))
        before = self.ran.read_text().split()
        r = self.start("--go-on", self.out, JET_RIGHT=both)
        self.assertEqual((r.returncode, self.ran.read_text().split()[len(before):]), (1, ["jet_density_reset"]), r.stdout + r.stderr)    # a stop by the program is its answer and stays
        self.assertTrue((self.out / "jet_density_reset.cut_off_1/run.log").exists())
        self.assertEqual(self.result()[0]["answers"]["jet"]["why"], [])

    def test_going_on_after_the_launcher_was_ended(self):
        with open(self.tmp / "launcher.log", "w") as log:
            p = subprocess.Popen(["bash", str(LAUNCHER), str(self.out), str(self.program), str(self.tool)], env=self.env(HANGS="jet_locked"), stdout=log, stderr=log)
            for _ in range(1200):
                if "jet_locked" in self.ran.read_text():
                    break
                time.sleep(0.1)
            r = self.start("--go-on", self.out)                                                # while the first still works: no second run beside it
            self.assertEqual(r.returncode, 7, r.stdout + r.stderr)
            self.assertIn("another launcher works", (self.out / "card.log").read_text())
            p.send_signal(signal.SIGTERM)
            p.wait(60)
        self.assertFalse((self.out / "jet_locked/end.txt").exists())
        self.assertEqual(subprocess.run([sys.executable, str(HERE / "option_switches.py"), "judge", str(self.out)], env=self.env(), capture_output=True).returncode, 1)
        q, words = self.result()
        self.assertEqual((words["film"], words["jet"][0], q["runs"]["jet_locked"]["why"], q["runs"]["still_with_corner_push_3"]["why"]), (("one option", ["corner push"]), "cannot be told", "cut off from outside", "not run"))
        r = self.start("--go-on", self.out)
        self.assertEqual((r.returncode, {a for _, (a, _) in self.result()[1].items()}), (0, {"one option"}), r.stdout + r.stderr)
        ran = self.ran.read_text().split()
        self.assertEqual((ran.count("jet_locked"), [ran.count(n) for n in o.RUNS if n.startswith("film")]), (2, [1] * 6))

    def test_oil_that_is_lost_without_being_thrown_off_is_no_film_that_holds(self):
        self.assertEqual(self.prepared(), 0)
        self.one("film_corner_push", LOSES="film_corner_push")
        q = o.read(self.out, "film_corner_push", REV)
        self.assertEqual((q["status"], q["why"]), ("stopped", "3 particles lost, none of them seen thrown off"))

    def test_a_time_limit_another_case_and_another_program(self):
        self.assertEqual(self.prepared(), 0)
        was = dict(o.TIME_LIMIT_S)
        o.TIME_LIMIT_S[o.JET] = 1
        try:
            self.one("jet_locked", HANGS="jet_locked")
        finally:
            o.TIME_LIMIT_S.update(was)
        self.assertEqual((o.read(self.out, "jet_locked", REV)["why"], o.whole(self.out, "jet_locked")), ("over the time limit of 1 s: no output", False))
        self.one("film_locked")
        self.assertEqual((o.read(self.out, "film_locked", REV)["status"], o.read(self.out, "film_locked", "b" * 40)["status"], o.whole(self.out, "film_locked")), ("done", "refused", True))
        (self.out / "cases/film_locked.json").write_text((self.out / "cases/film_density_reset.json").read_text())
        self.assertEqual(o.read(self.out, "film_locked", REV)["status"], "refused")
        self.assertEqual(self.start("--go-on", self.out).returncode, 4)                       # a case that changed since prepare

    def prepared(self):
        return subprocess.run([sys.executable, str(HERE / "option_switches.py"), "prepare", str(self.program), str(self.tool), str(self.out)], env=self.env(), capture_output=True).returncode

    def one(self, name, **more):
        was = dict(os.environ)
        os.environ.update(self.env(CUDA_VISIBLE_DEVICES="2", **more))
        try:
            o.one_run(self.out, name)
        finally:
            os.environ.clear()
            os.environ.update(was)

    def test_refusals(self):
        for k, (more, why) in enumerate((({"REFUSES": "jet_tension_floor"}, "refuses jet_tension_floor"), ({"REFUSES": "still_with_corner_push_5"}, "refuses still_with_corner_push_5"), ({"REV": REV + "-dirty"}, "uncommitted changes"),
                                         ({"REV": "unknown"}, "no revision"), ({"N": "5"}, "5 particles"))):
            r = self.start(self.tmp / f"bad{k}", self.program, self.tool, **more)
            self.assertEqual((r.returncode, why in r.stderr), (4, True), r.stdout + r.stderr)
        self.assertEqual(self.log.read_text(), "")                                            # no lease for a program or case that is refused
        for k, (more, why) in enumerate((({"NO_LEASE": "1"}, "no gq lease"), ({"GQ_CARD": "0"}, "only GPU 2 or 4"), ({"SMI_NAME": "NVIDIA GeForce RTX 3090"}, "not an NVIDIA RTX A2000"))):
            out = self.tmp / f"card{k}"
            r = self.start(out, self.program, self.tool, **more)
            self.assertEqual((r.returncode, why in (out / "card.log").read_text(), self.ran.read_text()), (7, True, ""), r.stdout + r.stderr)
        self.assertEqual(self.start(o.run.ROOT / "out_of_place", self.program, self.tool).returncode, 2)
        self.assertEqual([self.start(*a).returncode for a in ((), ("--go-on", self.out), (self.out, self.program), ("--go-on", self.out, self.program, self.tool), (self.out, self.tmp / "none", self.tool))], [2, 2, 2, 2, 4])
        self.assertEqual((self.start(self.out, GIT_SAYS=" M x").returncode, self.start(self.out).returncode, self.out.exists()), (4, 101, False))    # local changes; a build that fails


if __name__ == "__main__":
    unittest.main()
