#!/usr/bin/env python3
"""Tests of analyse_order_test.py on MADE-UP records, and of run_order_test.sh with a made-up program, nvidia-smi and gq. No GPU. LLM-built (R26/A53).

usage: python3 test_order_test.py"""
import contextlib, datetime, io, json, math, os, pathlib, re, signal, struct, subprocess, sys, tempfile, time, unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyse_order_test as a

T0 = 1_797_700_000


def made_up(d, rate, clock=1100.0, *, kind="A", start=T0, steps=2000, card=2, rows=None, change=None):
    """One leg at a given rate: the state's head, the record and the clock log, as the real ones are read."""
    d.mkdir(parents=True)
    before, seconds = 88667.4, steps / rate
    head = json.dumps({"step": 439999}).encode()
    (d / "state.bin").write_bytes(b"PSSTATE\0" + struct.pack("<IQ", 2, len(head)) + head + struct.pack("<IQ11d", 8, 11, *[0.0] * 6, before, *[0.0] * 4) + kind.encode())
    done = 439999 + steps
    rec = {"code_revision": a.REVISION, "device": {"pci_bus_id": f"card {card}"}, "scene": {
        "steps_done": done, "performance": {"elapsed_s": before + seconds}, "acceptance": {"pass": True}, "final_state_fnv1a64": f"end {kind}",
        "resumes": [{"step": 43999, "resumed": {"unix_time_s": 1}}, {"step": 439999, "resumed": {"unix_time_s": start}}],
        "circulation": {"stopped": None, "pass": True, "ledger_closes_every_step": True, "ids_unique": True,
                        "ledger": {"max_abs_residual": 0, "steps_checked": done, "active": 342965, "emitted": 39312, "drained": 40414, "excluded": 1}}}}
    if change:
        change(rec)
    (d / "record.json").write_text(json.dumps(rec))
    # Ten seconds of start-up at another clock on either side: they must not count.
    rows = range(-10, math.ceil(seconds) + 10) if rows is None else rows
    stamp = lambda t: datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y/%m/%d %H:%M:%S.500")
    (d / "smi.csv").write_text("".join(f"{stamp(start + i)}, {card}, {clock if 1 <= i + 0.5 <= seconds else 210}, 5701, 59.8, 72, 100\n" for i in rows) + "2026/12/19 06")


class Word(unittest.TestCase):
    def result(self, rates=(3.5, 10.5, 3.5, 10.5), clock=(1100,) * 4, skip=(), **change):
        with tempfile.TemporaryDirectory() as t:
            t = pathlib.Path(t)
            for i, n in enumerate(a.LEGS):
                if n not in skip:
                    made_up(t / n, rates[i], clock[i], **{"kind": n[0], "start": T0 + 1000 * i, **change.get(n, {})})
            with contextlib.redirect_stdout(io.StringIO()) as text:
                self.assertEqual(a.main(t), 0)
            r = json.loads((t / "result.json").read_text())
            self.assertIn(f"RESULT: {r['word']}\n", text.getvalue())
            return r

    def test_memory_order(self):
        r = self.result()
        self.assertEqual((r["word"], r["reasons"]), ("memory order", []))
        for p in r["pairs"]:
            self.assertAlmostEqual(p["r"], 3.0, 6)
            self.assertEqual((p["c"], p["r_over_c"]), (1.0, p["r"]))
        self.assertAlmostEqual(r["legs"]["A1"]["seconds"], 2000 / 3.5, 6)                    # not the 88667.4 s before, not the start-up
        self.assertEqual(r["legs"]["A1"]["clock_mhz"], 1100)
        self.assertEqual(r["repeats_end_bit_for_bit_alike"], {"A": True, "B": True})

    def test_not_memory_order(self):
        r = self.result((3.5, 3.6, 3.5, 3.4))
        self.assertEqual((r["word"], r["reasons"]), ("not memory order", []))
        self.assertAlmostEqual(r["r_mean"], 1.0, 6)
        self.assertAlmostEqual(r["r_spread"], 0.2 / 3.5, 6)

    def test_between_is_cannot_be_told(self):
        self.assertEqual(self.result((3.5, 4.5, 3.5, 4.5))["word"], "cannot be told")

    def test_limits(self):
        for x, y, want in ((1.501, 1.501, "memory order"), (1.501, 1.499, "cannot be told"), (1.499, 1.501, "cannot be told"), (3.0, 1.0, "cannot be told"),
                           (1.099, 1.099, "not memory order"), (1.099, 1.101, "cannot be told"), (0.5, 0.5, "not memory order")):
            self.assertEqual(self.result((4, 4 * x, 4, 4 * y))["word"], want, (x, y))
        leg = dict(failed=[], pci="p", cards=[2], clock_mhz=1.0)
        legs = lambda q: {n: dict(leg, state_sha256=n[0], steps_per_s=q if n[0] == "B" else 1.0) for n in a.LEGS}
        self.assertEqual([a.judge(legs(q))["word"] for q in (1.5, 1.1)], ["memory order", "not memory order"])          # the limits belong to the words

    def test_fast_b_with_a_lower_clock_is_memory_order(self):
        r = self.result((4, 8, 4, 8), (1000, 900, 1000, 900))
        self.assertEqual((r["word"], r["reasons"]), ("memory order", []))
        for p, name in zip(r["pairs"], ("B1/A1", "B2/A2")):
            self.assertEqual(p["pair"], name)
            for q, want in (("r", 2.0), ("c", 0.9), ("r_over_c", 2.0 / 0.9)):
                self.assertAlmostEqual(p[q], want, 6)

    def test_fast_b_with_a_higher_clock_is_memory_order(self):
        r = self.result((4, 8, 4, 8), (1000, 1100, 1000, 1100))
        self.assertEqual((r["word"], r["reasons"]), ("memory order", []))
        self.assertAlmostEqual(r["pairs"][0]["r_over_c"], 2.0 / 1.1, 6)

    def test_speed_up_that_the_clock_explains_is_not_memory_order(self):
        for rates, clock in (((4, 6.4, 4, 6.4), (1000, 1600, 1000, 1600)),                     # r/c = 1.0 in both pairs
                             ((4, 6.4, 4, 6.4), (1000, 1000, 1000, 1100)),                     # r/c = 1.6 and 1.45: one pair is enough
                             ((4, 4.8, 4, 4.8), (1000, 1200, 1000, 1200))):                    # r = 1.2, r/c = 1.0
            r = self.result(rates, clock)
            self.assertEqual(r["word"], "cannot be told", (rates, clock))
            self.assertIn("neither" if rates[1] < 6 else "the clock may explain", r["reasons"][0])

    def test_no_speed_up_at_a_lower_clock_is_cannot_be_told(self):
        for clock in ((1000, 900, 1000, 900), (1000, 1000, 1000, 900)):                        # r = 1.05, r/c = 1.17: at the same clock B might be faster
            self.assertEqual(self.result((4, 4.2, 4, 4.2), clock)["word"], "cannot be told", clock)
        self.assertEqual(self.result((4, 4.2, 4, 4.2), (1000, 960, 1000, 1050))["word"], "not memory order")               # r/c = 1.094 and 1.0

    def test_missing_clock_samples_are_cannot_be_told(self):
        for rates in ((3.5, 10.5, 3.5, 10.5), (4,) * 4):
            for what, text in ((dict(rows=()), "no clock"), (dict(rows=range(0, 60)), "clock logged")):
                r = self.result(rates, A1=what)
                self.assertEqual(r["word"], "cannot be told", text)
                self.assertIn(text, r["reasons"][0])
            for clock in ("[N/A]", 0, "nan"):
                r = self.result(rates, (1000, clock, 1000, 1000))
                self.assertEqual(r["word"], "cannot be told", clock)
                self.assertIn("no clock", r["reasons"][0])

    def test_a_bad_leg_is_cannot_be_told(self):
        def put(path, value):
            def f(rec):
                for k in path[:-1]:
                    rec = rec[k]
                rec[path[-1]] = value
            return dict(change=f)
        c = ("scene", "circulation")
        for what, text in ((put((*c, "stopped"), "run failed"), "not stopped"), (put((*c, "pass"), False), "circulation checks"), (put(("scene", "acceptance", "pass"), False), "scene checks"),
                           (put((*c, "ledger", "max_abs_residual"), 1), "ledger closes"), (put((*c, "ledger_closes_every_step"), False), "ledger closes"), (put((*c, "ids_unique"), False), "ids unique"),
                           (put(("code_revision",), "other"), "program"), (dict(steps=1999), "2000 steps"), (dict(rows=range(0, 60)), "clock logged"), (dict(rows=()), "no clock"),
                           (dict(card=4), "different cards"), (dict(kind="C"), "one state A"), (put(("scene", "performance", "elapsed_s"), float("nan")), "nan"), (put(("scene",), {}), "KeyError")):
            r = self.result(B2=what)
            self.assertEqual(r["word"], "cannot be told", text)
            self.assertIn(text, " ".join(r["reasons"]))
        self.assertIn("A2", self.result(skip=("A2",))["reasons"][0])
        self.assertEqual(self.result(B1=dict(kind="A"), B2=dict(kind="A"))["word"], "cannot be told")                   # B was not reordered


FAKE_GQ = """#!/bin/bash
echo "$*" > "$FAKE/gq_args"
while [ "$1" != -- ]; do shift; done; shift
[ -z "$FAKE_LEASE" ] || export GQ_LEASE=$FAKE_LEASE
[ -z "$FAKE_CARD" ] || export CUDA_VISIBLE_DEVICES=$FAKE_CARD
"$@" & p=$!; trap 'kill $p' TERM; wait $p; rc=$?; wait $p 2>/dev/null; echo released >> "$FAKE/gq_args"; exit $rc
"""
FAKE_PROGRAM = """#!/bin/bash
[ -f "$FAKE/fail" ] && { echo broken; exit 9; }
[ -f "$FAKE/hang" ] && exec sleep 300
while [ $# -gt 0 ]; do case $1 in --out) out=$2 ;; --resume) state=$2 ;; esac; shift; done
echo "$state" >> "$FAKE/order"; sleep 0.3; echo '{}' > "$out"
"""
FAKE_SMI = """#!/bin/bash
echo "$*" >> "$FAKE/smi_args"; echo $$ >> "$FAKE/smi_pids"; while :; do echo row; sleep 0.1; done
"""


class Launcher(unittest.TestCase):
    """The script itself, with only its fixed paths and digests changed."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.t = t = pathlib.Path(t.name)
        (t / "bin").mkdir()
        for n, text in (("bin/gq", FAKE_GQ), ("bin/nvidia-smi", FAKE_SMI), ("program", FAKE_PROGRAM)):
            (t / n).write_text(text)
            (t / n).chmod(0o755)
        (t / "case.json").write_text("{}")
        (t / "state.bin").write_text("saved order")
        (t / "reorder_state.py").write_text("import sys; open(sys.argv[2], 'x').write('cell order'); print('{}')")
        (t / "analyse_order_test.py").write_text("print('analysed')")
        text = (HERE / "run_order_test.sh").read_text()
        for name, value in dict(GQ=t / "bin/gq", PROGRAM=t / "program", CASE=t / "case.json", STATE=t / "state.bin").items():
            text, n = re.subn(rf"(?m)^{name}=\S+", f"{name}={value}", text)
            self.assertEqual(n, 1, name)
            if name != "GQ":
                text, n = re.subn(rf"(?m)^{name}_SHA=\S+", f"{name}_SHA={a.hashlib.sha256(value.read_bytes()).hexdigest()}", text)
                self.assertEqual(n, 1, name)
        (t / "run_order_test.sh").write_text(text)
        self.env = {**os.environ, "PATH": f"{t}/bin:{os.environ['PATH']}", "FAKE": str(t), "FAKE_LEASE": "abc", "FAKE_CARD": "4"}

    def run_(self, *args, **env):
        return subprocess.run(["bash", self.t / "run_order_test.sh", *args], env={**self.env, **env}, capture_output=True, text=True, timeout=60)

    def no_logger_left(self):
        for p in (self.t / "smi_pids").read_text().split():
            self.assertFalse(pathlib.Path(f"/proc/{p}").exists() and "nvidia-smi" in pathlib.Path(f"/proc/{p}/cmdline").read_text(), p)

    def test_four_legs_in_turn_under_one_lease(self):
        p = self.run_(str(self.t / "out"))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual((self.t / "order").read_text().split(), [str(self.t / "out" / n / "state.bin") for n in a.LEGS])
        self.assertEqual([(self.t / "out" / n / "state.bin").read_text() for n in a.LEGS], ["saved order", "cell order"] * 2)
        g = (self.t / "gq_args").read_text()
        self.assertTrue(g.startswith("run -c gpu.a2000 -e 45m ") and g.endswith("released\n"), g)
        self.assertTrue(all((self.t / "out" / n / "smi.csv").read_text().startswith("row") for n in a.LEGS))
        self.assertEqual((self.t / "smi_args").read_text().count("-i 4 --query-gpu=timestamp,index,clocks.sm,"), 4)
        self.assertIn("analysed", p.stdout)
        self.no_logger_left()
        self.assertEqual(self.run_(str(self.t / "out")).returncode, 2)                       # never over an earlier result

    def test_wrong_card_or_no_lease_is_refused(self):
        for i, env in enumerate((dict(FAKE_CARD="3"), dict(FAKE_CARD="0"), dict(FAKE_CARD="2,4"), dict(FAKE_CARD=""), dict(FAKE_LEASE=""),
                                 dict(FAKE_LEASE="", FAKE_CARD="", GQ_LEASE="old", CUDA_VISIBLE_DEVICES="2"))):
            self.assertEqual(self.run_(str(self.t / f"out{i}"), **env).returncode, 7, env)
        self.assertFalse((self.t / "order").exists())

    def test_first_error_stops_it(self):
        (self.t / "fail").touch()
        p = self.run_(str(self.t / "out"))
        self.assertEqual(p.returncode, 9, p.stdout + p.stderr)
        self.assertFalse((self.t / "out/B1").exists())
        self.assertNotIn("analysed", p.stdout)
        self.no_logger_left()

    def test_stopping_the_script_ends_the_run_and_the_lease(self):
        (self.t / "hang").touch()
        p = subprocess.Popen(["bash", self.t / "run_order_test.sh", str(self.t / "out")], env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        end = time.time() + 30
        while not (self.t / "smi_pids").exists() and time.time() < end:
            time.sleep(0.05)
        p.send_signal(signal.SIGTERM)
        self.assertEqual(p.wait(30), 143)
        self.assertIn("released", (self.t / "gq_args").read_text())
        self.no_logger_left()

    def test_changed_input_is_refused(self):
        for f in ("program", "case.json", "state.bin"):
            old = (self.t / f).read_text()
            (self.t / f).write_text(old + " ")
            self.assertEqual(self.run_(str(self.t / "out")).returncode, 4, f)
            (self.t / f).write_text(old)

    def test_dry_run_writes_nothing(self):
        before = sorted(self.t.rglob("*"))
        p = self.run_("--dry-run", str(self.t / "out"))
        self.assertEqual((p.returncode, p.stdout.count("--end-time 3.013626")), (0, 4), p.stderr)
        self.assertEqual(sorted(self.t.rglob("*")), before)
        self.assertEqual(self.run_("--wrong").returncode, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
