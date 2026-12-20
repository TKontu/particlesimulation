#!/usr/bin/env python3
"""Tests of the series film_sound_speed (M1-118): the rules with made-up records, and the launcher with stand-ins for gq, nvidia-smi and the program. No
card, no network. The raw records of film_causes are read where they are there. LLM-built (R26/A75), not expert-reviewed."""
import hashlib, json, math, os, pathlib, signal, subprocess, sys, tempfile, time, unittest

import film_sound_speed as s                                                                 # puts the folders it builds on on the path
import test_still_water as first

HERE = pathlib.Path(__file__).resolve().parent
LAUNCHER = HERE / "queue_film_sound_speed.sh"
RAW = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-118/film_causes")
REV = "a" * 40
FLOWS = s.film_causes.FLOWS
ORDER = ["sound_05_080", "sound_20_080", "sound_05_079", "sound_20_079", "sound_05_081", "sound_20_081"]

# Writes what the release program writes, as far as the judge reads it. FIRST: sound speed -> time of the first oil. At 5 m/s the speed guard stops the run
# 0.1 s after it. STOPS: a run that the guard stops at 0.2 s without any oil thrown off.
PROGRAM = f"""#!{sys.executable}
import json, os, pathlib, sys, time
left_out = json.loads({json.dumps(first.LEFT_OUT)!r})
path = pathlib.Path(sys.argv[2])
c, name = json.loads(path.read_text())["couette"], path.stem
if os.environ.get("CUDA_VISIBLE_DEVICES", "") == "":
    sys.exit("couette: not accepted" if name == os.environ.get("REFUSES") else 'Error: DriverError(CUDA_ERROR_NO_DEVICE, "no CUDA-capable device is detected")')
open(os.environ["RUN_LIST"], "a").write(name + "\\n")
if name == os.environ.get("CRASHES"): sys.exit("out of memory")
if name == os.environ.get("HANGS"): time.sleep(100)
at = json.loads(os.environ.get("FIRST", '{{"5": 0.27, "20": 0.43}}'))[f"{{c['sound_speed_m_s']:.0f}}"]
end = c["wcsph"]["end_time_s"]
if name == os.environ.get("STOPS"): at, until, stop = None, 0.2, "max |u| exceeds 0.3 c0: sound speed assumption broken"
elif at and c["sound_speed_m_s"] == 5: until, stop = at + 0.1, "max |u| exceeds 0.3 c0: sound speed assumption broken"
else: until, stop = end, None
film = dict(stopped=stop, thrown_off=dict(particles_ever=9 if at else 0, first_time_s=at), lost=dict(particles_ever=0), last_layer=[[0.0, -0.09, 1.0]])
shown = dict(c, wcsph=dict((k, v) for k, v in c["wcsph"].items() if k not in left_out or left_out[k] != v))
pathlib.Path(sys.argv[4]).write_text(json.dumps(dict(code_revision="{REV}", case=shown, couette=dict(fluid_particles=100, simulated_time_s=until,
    history=[[until, 0.1, 0.04, 0.04, 9 if at else 0, 0]], derived=dict(dt_s=1e-5), wall_map_guard=dict(uses=0), film=film))))
sys.exit(1)
"""
LOST = [{"status": "missing", "why": "not run"}, {"status": "stopped", "why": "over the time limit"}, {"status": "refused", "why": "another case"}]


def row(at):
    return {"status": "done", "why": "", "first_thrown_off_s": at}


class Rules(unittest.TestCase):
    TEN = dict.fromkeys(FLOWS, 0.3)

    def word(self, five, twenty, ten=0.3, **other):
        """other: run -> another row."""
        rows = {s.name_of(c, f): row(t) for f in FLOWS for c, t in ((5, five), (20, twenty))} | other
        self.assertEqual(list(rows), list(s.RUNS))
        a = s.answer(rows, dict.fromkeys(FLOWS, ten))
        self.assertEqual(bool(a["why"]), a["word"] == "cannot be told")
        return a["word"]

    def test_the_limits_from_both_sides(self):
        yes, no, open_ = "for the evening-out", "against the evening-out", "cannot be told"
        for ratio, word in ((1.65, yes), (1.351, yes), (1.349, open_), (1.2, open_), (1.121, open_), (1.119, no), (1.01, no), (0.9, no), (0.89, open_), (0.6, open_)):
            self.assertEqual(self.word(0.28, 0.28 * ratio, ten=0.28 * (1 + ratio) / 2), word, ratio)
        self.assertEqual((self.word(1.0, 1.35, ten=1.0), self.word(1.0, 1.12, ten=1.12)), (yes, no))      # the limits themselves count, and so does an equal time at 10 m/s

    def test_every_start_counts(self):
        for f in FLOWS:
            self.assertEqual(self.word(0.27, 0.43, **{s.name_of(20, f): row(0.35)}), "cannot be told")
            self.assertEqual(self.word(0.29, 0.31, **{s.name_of(20, f): row(0.36)}), "cannot be told")

    def test_ten_lies_between(self):
        for ten, word in ((0.269, "cannot be told"), (0.271, "for the evening-out"), (0.429, "for the evening-out"), (0.431, "cannot be told")):
            self.assertEqual(self.word(0.27, 0.43, ten=ten), word, ten)
        for ten, word in ((0.276, "cannot be told"), (0.278, "against the evening-out"), (0.3, "against the evening-out"), (0.324, "against the evening-out"), (0.326, "cannot be told")):      # alike, in any order
            self.assertEqual((self.word(0.29, 0.31, ten=ten), self.word(0.31, 0.29, ten=ten)), (word, word), ten)
        for f in FLOWS:                                                                       # start by start
            rows = {s.name_of(c, g): row(t) for g in FLOWS for c, t in ((5, 0.27), (20, 0.43))}
            self.assertEqual(s.answer(rows, {**self.TEN, f: 0.5})["word"], "cannot be told")

    def test_no_release_counts_as_later(self):
        self.assertEqual(self.word(0.27, None), "for the evening-out")
        self.assertEqual(self.word(0.44, None, ten=0.5), "for the evening-out")               # 0.6 / 0.44 = 1.36
        self.assertEqual(self.word(0.45, None, ten=0.5), "cannot be told")                    # 1.33 from below: it may be more
        self.assertEqual(self.word(None, 0.3, ten=0.4), "cannot be told")                     # at most 0.5: too low for "against"
        self.assertEqual(self.word(None, None, ten=0.7), "cannot be told")
        self.assertEqual(self.word(0.31, None), "cannot be told")                             # 10 m/s lets go before both

    def test_lost_runs(self):
        for q in LOST:
            for n in s.RUNS:
                self.assertEqual(self.word(0.27, 0.43, **{n: q}), "cannot be told")


class Cases(unittest.TestCase):
    def test_three_values_differ_from_the_case_at_10_m_s(self):
        base = json.loads(subprocess.run([sys.executable, "-c", "import json, film_causes; print(json.dumps(film_causes.cases()))"], cwd=HERE.parent / "film_causes",
                                         env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, text=True, check=True).stdout)      # film_causes as it is, not as changed here
        flat = lambda case: {**case["couette"], **{f"wcsph.{k}": v for k, v in case["couette"]["wcsph"].items()}, "wcsph": None}
        made = s.cases()
        self.assertEqual((list(made), list(s.RUNS)), (ORDER, ORDER))
        for c in s.SPEEDS:
            for x in ("079", "080", "081"):
                a, b = flat(made[f"sound_{c:02.0f}_{x}"]), flat(base[f"roll_1mm_{x}"])
                self.assertEqual({k: v for k, v in a.items() if b.get(k) != v}, {"sound_speed_m_s": c, "average_from_s": 0.5999, "wcsph.end_time_s": 0.6})
                self.assertEqual({*a}, {*b})
                if RAW.is_dir():
                    self.assertEqual(json.loads((RAW / f"cases/roll_1mm_{x}.json").read_text()), base[f"roll_1mm_{x}"])

    def test_the_looks_are_the_same_time_apart(self):
        """Steps and looks as couette.rs (derive) and film.rs (run) count them."""
        for c in (5.0, 10.0, 20.0):
            steps = math.ceil(0.6 / (0.25 * 0.0015 / (c + 0.1)))
            dt = 0.6 / steps
            self.assertAlmostEqual(1000 * (steps // 200) * dt, 2.97, delta=0.04)
            first_sample = math.ceil(s.AVERAGE_FROM_S / dt)
            self.assertTrue(first_sample <= steps < first_sample + 25)                        # one look in the window, at every speed

    @unittest.skipUnless(RAW.is_dir(), "the raw records of film_causes are not here")
    def test_the_times_at_10_m_s_are_those_of_the_raw_records(self):
        for f, t in s.recorded().items():
            x = s.film_causes.start(f)
            short, whole = (json.loads((RAW / n / "record.json").read_text())["couette"] for n in (f"grow_{x}_600ms", f"roll_1mm_{x}"))
            self.assertAlmostEqual(short["film"]["thrown_off"]["first_time_s"], t, places=4)
            self.assertAlmostEqual(whole["film"]["thrown_off"]["first_time_s"], {0.79: 0.306, 0.80: 0.312, 0.81: 0.324}[f], places=3)
            self.assertAlmostEqual(short["derived"]["dt_s"], whole["derived"]["dt_s"], places=12)
            self.assertEqual([round(1000 * q["history"][0][0], 2) for q in (short, whole)], [2.97, 6.24])

    @unittest.skipUnless((RAW / "program").is_file(), "the program of film_causes is not here")
    def test_the_real_program_reads_the_cases(self):
        """Without a card it reads the file and stops at the card. It checks the values only after that."""
        with tempfile.TemporaryDirectory() as t:
            out = pathlib.Path(t) / "out"
            self.assertEqual(s.prepare(RAW / "program", out, False), 0)
            self.assertEqual((s.left(out), s.opened(out)["revision"][:7]), (ORDER, "3dba429"))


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
        self.program = self.stand_in("program", PROGRAM)
        self.say_program(hashlib.sha256(self.program.read_bytes()).hexdigest())
        self.stand_in("nvidia-smi", f"#!{sys.executable}\nprint('NVIDIA RTX A2000 12GB')\n")
        # Like gq run: hands a signal on to its command, gives the lease back when that has ended, and ends with its code.
        self.stand_in("gq", f"""#!{sys.executable}
import os, signal, subprocess, sys
def note(text): open({str(self.log)!r}, "a").write(text + "\\n")
note("lease " + " ".join(sys.argv[1:]))
env = dict(os.environ)
if "gpu.a2000:1GB" in sys.argv and not os.environ.get("NO_LEASE"): env.update(GQ_LEASE="t", CUDA_VISIBLE_DEVICES=os.environ.get("GQ_CARD", "2"))
p = subprocess.Popen(sys.argv[sys.argv.index("--") + 1:], env=env)
for sig in (signal.SIGINT, signal.SIGTERM): signal.signal(sig, lambda n, _: p.send_signal(n))
rc = p.wait()
note("given back")
sys.exit(rc)
""")

    def say_program(self, sha):
        self.program.with_name("run.json").write_text(json.dumps({"revision": REV, "sha256": {"program": sha}}))

    def env(self, **more):
        return {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}", "SMALL_SET_GQ": str(self.bin / "gq"), "RUN_LIST": str(self.ran), **more}

    def start(self, *a, **more):
        return subprocess.run(["bash", str(LAUNCHER), *map(str, a)], env=self.env(**more), capture_output=True, text=True, timeout=300)

    def leases(self):
        """Leases taken, leases given back."""
        text = self.log.read_text()
        return text.count("lease run -c gpu.a2000:1GB"), text.count("given back")

    def word(self):
        return json.loads((self.out / "result.json").read_text())["answer"]["word"]

    def test_dry_run_prints_everything_and_writes_nothing(self):
        before = sorted(self.tmp.rglob("*"))
        r = self.start("--dry-run", self.out)
        self.assertEqual((r.returncode, sorted(self.tmp.rglob("*")), self.log.read_text()), (0, before, ""), r.stderr)
        for text, n in (("cargo", 0), ("gq run -c gpu.a2000:1GB", 1), ("timeout -k 60 22260 bash", 1), ("CUDA_VISIBLE_DEVICES= ", 6), ("run.log 2>&1", 6), ("film_causes/program ", 2), ("film_sound_speed.py judge", 1)):
            self.assertEqual(r.stdout.count(text), n, text)

    def test_the_three_answers(self):
        for k, (first_oil, code, word, shown) in enumerate((({"5": 0.27, "20": 0.43}, 0, "for the evening-out", "1.59"), ({"5": 0.30, "20": 0.33}, 0, "against the evening-out", "1.10"),
                                                            ({"5": 0.29, "20": None}, 0, "for the evening-out", "above 2.07"), ({"5": None, "20": 0.29}, 1, "cannot be told", "below 0.48"))):
            self.out = self.tmp / f"out{k}"
            r = self.start(self.out, self.program, FIRST=json.dumps(first_oil))
            self.assertEqual((r.returncode, self.word(), shown in (self.out / "table.md").read_text()), (code, word, True), r.stdout + r.stderr)
        self.assertEqual((self.leases(), self.ran.read_text().split()), ((4, 4), ORDER * 4))
        layer = json.loads((self.out / "sound_05_080/record.json").read_text())["couette"]["film"]["last_layer"]
        self.assertEqual(layer, [[0.0, -0.09, 1.0]])                                          # kept for the slices
        r = self.start("--go-on", self.out)                                                   # nothing is left: no lease, the same answer
        self.assertEqual((r.returncode, self.leases()), (1, (4, 4)), r.stdout + r.stderr)
        self.assertEqual(self.start(self.out, self.program).returncode, 2)                    # never over an earlier result

    def test_stops_by_the_guard(self):
        r = self.start(self.out, self.program, STOPS="sound_05_079")                          # before the first release: no time
        self.assertEqual((r.returncode, self.word(), "start 0.79, 5 m/s: stopped" in r.stdout), (1, "cannot be told", True), r.stdout + r.stderr)
        p = self.out / "sound_05_080/record.json"
        q = json.loads(p.read_text())
        self.assertEqual(s.read(self.out, "sound_05_080", REV)["status"], "done")             # stopped 0.1 s after the first release
        q["couette"]["simulated_time_s"] = q["couette"]["film"]["thrown_off"]["first_time_s"]
        p.write_text(json.dumps(q))
        self.assertEqual(s.read(self.out, "sound_05_080", REV)["status"], "stopped")          # seen only in the look after the stop

    def test_the_lease_is_given_back_however_it_ends(self):
        for k, sig in enumerate((signal.SIGTERM, signal.SIGHUP, signal.SIGINT)):
            out, self.ran = self.tmp / f"stopped{k}", self.tmp / f"ran{k}"
            self.ran.touch()
            with open(self.tmp / "launcher.log", "w") as log:
                p = subprocess.Popen(["bash", str(LAUNCHER), str(out), str(self.program)], env=self.env(HANGS="sound_05_079"), stdout=log, stderr=log)
                while "sound_05_079" not in self.ran.read_text() and p.poll() is None:
                    time.sleep(0.05)
                if k == 0:
                    r = self.start("--go-on", out)                                            # while the first still works: no second run beside it
                    self.assertEqual((r.returncode, "another launcher works" in (out / "card.log").read_text()), (7, True), r.stdout + r.stderr)
                p.send_signal(sig)
                code = p.wait(60)
            self.assertEqual((code, self.leases()), (130 if sig == signal.SIGINT else 143, (k + 2, k + 2)))
            self.assertFalse((out / "sound_05_079/end.txt").exists())
        r = self.start("--go-on", out, CRASHES="sound_20_081")                                # the cut-off run is set aside, whole ones are kept; a crash is no answer
        self.assertEqual((r.returncode, self.ran.read_text().split()), (1, ORDER[:3] + ORDER[2:]), r.stdout + r.stderr)
        self.assertTrue((out / "sound_05_079.cut_off_1").is_dir())
        r = self.start("--go-on", out)                                                        # the crash is made again
        self.assertEqual((r.returncode, self.ran.read_text().split()[-1], self.leases()), (0, "sound_20_081", (6, 6)), r.stdout + r.stderr)

    def test_refusals(self):
        other = self.tmp / "other"
        other.mkdir()
        (other / "run.json").write_text(json.dumps({"mode": "film causes"}))
        calls = ((), ("--go-on", self.out), ("--go-on", self.out, self.program), ("--go-on", other), (other, self.program), (s.run.ROOT / "out_of_place", self.program), (self.out, self.tmp / "none"))
        self.assertEqual([self.start(*a).returncode for a in calls], [2, 2, 2, 2, 2, 2, 4])
        r = self.start(self.tmp / "refused", self.program, REFUSES="sound_20_081")
        self.assertEqual((r.returncode, "refuses sound_20_081" in r.stderr, self.leases()), (4, True, (0, 0)), r.stdout + r.stderr)
        for k, (more, why) in enumerate((({"NO_LEASE": "1"}, "no gq lease"), ({"GQ_CARD": "0"}, "only GPU 2 or 4"))):
            out = self.tmp / f"card{k}"
            r = self.start(out, self.program, **more)
            self.assertEqual((r.returncode, why in (out / "card.log").read_text(), self.ran.read_text()), (7, True, ""), r.stdout + r.stderr)
        case = self.tmp / "card0/cases/sound_05_080.json"
        case.write_text(case.read_text() + " ")                                               # a case that changed since prepare
        self.assertEqual(self.start("--go-on", self.tmp / "card0").returncode, 4)
        self.say_program("0" * 64)
        self.assertEqual(self.start(self.out, self.program).returncode, 4)


if __name__ == "__main__":
    unittest.main()
