#!/usr/bin/env python3
"""Tests of check.py on MADE-UP records and on the stored reference. LLM-built (R26/A14).

usage: python3 validation/runs/M1-084/test_check.py"""
import contextlib, copy, io, json, pathlib, sys, tempfile, unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check

REF = json.loads((HERE / "reference_2mm.json").read_text())


def runner(removed=18, collected=4022, end=0.3, n0=344068, returned=2592):
    """A record as the evidence runner of M1-081 writes it."""
    active = n0 + returned - collected - removed
    return dict(made_up=True, case=copy.deepcopy(REF["case"]), initial_particles=n0, steps=1000, steps_done=1000, stopped=None, end_time_s=end, ledger_closes_every_step=True,
                ledger=dict(active=active, drained=collected, emitted=returned, captured=0, excluded=removed, max_abs_residual=0, steps_not_closing=0),
                flow=[[0.0, 0, 0, n0, 0.0], [end, collected, returned, active, 0.0]])


def ordinary(**kw):
    """The same as the ordinary program writes it."""
    r = runner(**kw)
    limit = r["case"]["sound_speed_m_s"] * r["case"]["wcsph"]["speed_guard_fraction"]
    return dict(made_up=True, case=r["case"], scene=dict(steps=1000, steps_done=1000, end_time_s=r["end_time_s"], circulation=dict(
        ledger=r["ledger"], ledger_closes_every_step=True, initial_particles=r["initial_particles"], stopped=None, series=r["flow"], excluded_oil=dict(particles=r["ledger"]["excluded"], speed_limit_m_s=limit))))


def ask(rec, *more):
    with tempfile.TemporaryDirectory() as t, contextlib.redirect_stdout(io.StringIO()) as out:
        p = pathlib.Path(t) / "r.json"
        p.write_text(json.dumps(rec))
        code = check.main([str(p), *more])
    return code, out.getvalue()


class Check(unittest.TestCase):
    def test_the_reference_is_the_run_of_m1_081(self):
        self.assertEqual((REF["removed_particles"], REF["collected_particles"], REF["initial_particles"]), (18, 4022, 344068))
        self.assertEqual((REF["spacing_mm"], REF["speed_limit_m_s"], REF["from_s"], REF["to_s"]), (2, 10, 0, 0.3))

    def test_limits_of_the_rules(self):
        for make in (runner, ordinary):
            for removed, word, code in ((18, "SAME", 0), (32, "SAME", 0), (33, "WORSE", 1), (300, "WORSE", 1), (8, "SAME", 0), (7, "BETTER", 0), (0, "BETTER", 0)):
                got, text = ask(make(removed=removed))
                self.assertEqual(got, code, (removed, text))
                self.assertIn(f"REMOVAL RATE: {word}", text)

    def test_figures(self):
        # 18 x 7.08e-6 kg = 1.2744e-4 kg, 4022 x 7.08e-6 = 0.02847576 kg, over 0.3 s.
        for make in (runner, ordinary):
            f = check.figures(check.read(make()))
            for key, want in (("removed_kg", 1.2744e-4), ("collected_kg", 0.02847576), ("removed_kg_s", 4.248e-4), ("collected_kg_s", 0.0949192), ("removed_over_collected", 18 / 4022)):
                self.assertAlmostEqual(f[key], want, 12, key)

    def test_nothing_collected(self):
        code, text = ask(runner(collected=0, returned=0))
        self.assertEqual(code, 0)
        self.assertIn("ratio not defined", text)
        self.assertIsNone(check.figures(check.read(runner(collected=0, returned=0)))["removed_over_collected"])

    def refused(self, rec, text):
        code, out = ask(rec)
        self.assertEqual(code, 2, out)
        self.assertIn("REFUSED", out)
        self.assertIn(text, out)
        self.assertNotIn("REMOVAL RATE: SAME", out)

    def test_only_like_runs_are_compared(self):
        for make in (runner, ordinary):
            r = make()
            r["case"]["spacing_m"] = 0.003
            self.refused(r, "spacing")
            self.refused(make(end=0.2), "time")
            self.refused(make(end=1.0), "time")
        r = runner()
        r["case"]["sound_speed_m_s"] = 120.0
        self.refused(r, "speed limit")
        r = runner()
        r["flow"][0][0] = 0.1
        self.refused(r, "time")

    def test_broken_records(self):
        for make in (runner, ordinary):
            r = make()
            part = r if make is runner else r["scene"]["circulation"]
            part["ledger_closes_every_step"] = False
            self.refused(r, "balance")
            r = make()
            part = r if make is runner else r["scene"]["circulation"]
            part["ledger"]["excluded"] = 5                       # fewer than the balance asks for
            self.refused(r, "balance")
            r = make()
            part = r if make is runner else r["scene"]["circulation"]
            del part["ledger"]["excluded"]
            self.refused(r, "excluded")
        self.refused({}, "case")
        self.refused([], "record")

    def test_a_stopped_run_is_refused_even_at_the_same_end(self):
        r = runner(removed=3441)
        r["stopped"] = "more than 1 % of the initial oil"
        self.refused(r, "stopped")

    def test_other_differences_are_named(self):
        r = runner()
        r["case"]["wcsph"]["wall_pressure"] = "map"
        code, text = ask(r)
        self.assertEqual(code, 0)
        self.assertIn("wcsph.wall_pressure", text)
        self.assertNotIn("differs", ask(runner())[1])
        # An option added later and left off is no difference.
        r = runner()
        r["case"]["wcsph"]["new_option"] = False
        self.assertNotIn("differs", ask(r)[1])
        r["case"]["wcsph"]["new_option"] = True
        self.assertIn("wcsph.new_option", ask(r)[1])


if __name__ == "__main__":
    unittest.main()
