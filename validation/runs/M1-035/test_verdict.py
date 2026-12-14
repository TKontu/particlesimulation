#!/usr/bin/env python3
"""Tests of verdict.py on MADE-UP records; every number below is worked out by hand from validation/runs/M1-050/RULES.md. LLM-built (R25/A43).

usage: python3 validation/runs/M1-035/test_verdict.py"""
import importlib.util, io, contextlib, json, math, os, pathlib, subprocess, sys, tempfile, unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import made_up
from made_up import record, full_set

PROGRAM = pathlib.Path(os.environ.get("VERDICT", HERE / "verdict.py"))      # broken_versions.py points this at broken copies
spec = importlib.util.spec_from_file_location("verdict", PROGRAM)
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)


def run(records):
    return v.combine(list(records.items()))


def one(**kw):
    return v.judge(record("base_2mm", **kw), "r")


def halves(d, mean=177.5):
    return [(2.0, mean - d / 2), (99.0, mean + d / 2)]


class OneRun(unittest.TestCase):
    def test_constant_flow(self):
        r = one()
        self.assertEqual((r["status"], r["role"], r["window_s"]), ("counts", "base", [1.0, 3.0]), r["reasons"])
        self.assertAlmostEqual(r["Q_mL_s"], 177.5, 6)
        self.assertAlmostEqual(r["U_stat_mL_s"], 0, 6)
        self.assertAlmostEqual(r["E_mL_s"], 0, 6)

    def test_flow_is_taken_from_1_to_3_s_only(self):
        r = one(q=[(1.0, 500.0), (99.0, 100.0)])
        self.assertAlmostEqual(r["Q_mL_s"], 100.0, 6)
        self.assertAlmostEqual(r["E_mL_s"], -77.5, 6)

    def test_u_stat_factor(self):
        # Blocks 170, 185, 170, ...: each 7.5 from the mean, standard deviation 7.5 sqrt(8/7), U = 2.36 x 7.5 / sqrt(7) = 6.6900.
        r = one(q=[(1.0, 0.0)] + [(1 + 0.25 * (i + 1), 170.0 if i % 2 == 0 else 185.0) for i in range(8)] + [(99.0, 0.0)])
        self.assertEqual(r["status"], "counts")
        self.assertAlmostEqual(r["Q_mL_s"], 177.5, 6)
        self.assertAlmostEqual(r["U_stat_mL_s"], 6.6900, 3)

    def test_block_edge_between_rows(self):
        self.assertAlmostEqual(v.at([0, 1, 2], [0, 10, 40], 1.25), 17.5)

    def test_flow_drift_limit(self):
        for d, want in ((13.9, "counts"), (14.0, "counts"), (14.1, "not steady"), (-14.1, "not steady")):
            r = one(q=halves(d))
            self.assertEqual(r["status"], want, d)
            self.assertAlmostEqual(r["steadiness"][0]["flow_drift_mL_s"], abs(d), 6)

    def test_level_drift_limit(self):
        for d, want in ((0.49, "counts"), (0.5, "counts"), (0.51, "not steady"), (-0.51, "not steady")):
            r = one(level=((2.0, 75.0), (99, 75.0 + d)))
            self.assertEqual(r["status"], want, d)
            self.assertAlmostEqual(r["steadiness"][0]["level_drift_mm"], abs(d), 6)

    def test_unsteady_run_is_sent_on_once_to_5_s(self):
        r = one(q=halves(20))
        self.assertNotIn("Q_mL_s", r)
        self.assertIn("go on once to 5 s", r["reasons"][0])
        late = [(2.0, 100.0), (3.0, 150.0), (99.0, 180.0)]
        r = one(q=late, end=4.9)
        self.assertEqual(r["status"], "not steady")
        r = one(q=late, end=5.0)
        self.assertEqual((r["status"], r["window_s"]), ("counts", [3.0, 5.0]))
        self.assertAlmostEqual(r["Q_mL_s"], 180.0, 6)
        r = one(q=[(2.0, 100.0), (4.0, 150.0), (99.0, 180.0)], end=5.0)
        self.assertEqual(r["status"], "not steady")
        self.assertNotIn("Q_mL_s", r)
        self.assertIn("either", r["reasons"][0])

    def test_steady_run_that_goes_on_keeps_its_window(self):
        r = one(q=[(3.0, 170.0), (99.0, 180.0)], end=5.0)
        self.assertEqual(r["window_s"], [1.0, 3.0])
        self.assertAlmostEqual(r["Q_mL_s"], 170.0, 6)

    def refused(self, change, text, case="base_2mm", **kw):
        r = record(case, **kw)
        change(r["scene"], r["scene"]["circulation"])
        j = v.judge(r, "r")
        self.assertEqual(j["status"], "does not count", text)
        self.assertTrue(any(text in w for w in j["reasons"]), (text, j["reasons"]))
        self.assertNotIn("Q_mL_s", j)
        self.assertNotIn("E_mL_s", j)

    def test_gates(self):
        self.refused(lambda s, c: c.update(stopped="max |u| exceeds 0.1 c0"), "stopped")
        self.refused(lambda s, c: s.update(steps_done=s["steps"] - 1), "steps")
        self.refused(lambda s, c: c.update(ledger_closes_every_step=False), "ledger does not close")
        self.refused(lambda s, c: c["ledger"].update(max_abs_residual=1), "ledger does not close")
        self.refused(lambda s, c: c["ledger"].update(steps_not_closing=1), "ledger does not close")
        self.refused(lambda s, c: c["ledger"].update(steps_checked=1), "ledger does not close")
        self.refused(lambda s, c: c["ledger"].update(drained=1), "not that of the series")
        self.refused(lambda s, c: c.update(ids_unique=False), "occurs twice")
        self.refused(lambda s, c: c["ledger"].update(max_escaped=1), "left the housing")
        self.refused(lambda s, c: c["ledger"].update(emit_deficit=1), "pool was empty")
        self.refused(lambda s, c: None, "ends at 2.99 s", end=2.99)
        self.refused(lambda s, c: None, "4 mm is not a spacing", case="rehearsal_4mm")

    def test_unreadable_records(self):
        self.refused(lambda s, c: c["ledger"].pop("max_escaped"), "max_escaped is missing")
        self.refused(lambda s, c: s.pop("fluid_inside_bodies_end"), "fluid_inside_bodies_end is missing")
        self.refused(lambda s, c: s["fluid_inside_bodies_end"].pop(1), "inside the tank is missing")
        self.refused(lambda s, c: c["series"][150].__setitem__(1, None), "not a number")
        self.refused(lambda s, c: s.pop("circulation"), "circulation is missing")

    def test_one_percent_inside_the_tank(self):
        # 2 mm: 8e-3 mL each. 2 s x 160 mL/s = 40 000 particles from 1 to 3 s, 1 % = 400. The disk has no limit.
        for n, want in ((400, "counts"), (401, "does not count")):
            r = record("base_2mm", 160.0)
            r["scene"]["fluid_inside_bodies_end"] = [dict(label="disk", inside=5000), dict(label="collector_tank", inside=n)]
            self.assertEqual(v.judge(r, "r")["status"], want, n)

    def test_one_percent_is_of_the_window_used(self):
        # 177.5 mL/s: 44375 particles of 2 mm cross from 1 to 3 s, so 443 may be inside. What crossed before 1 s does not help.
        for inside, status in ((443, "counts"), (444, "does not count")):
            r = record("base_2mm", [(1.0, 3000.0), (99, 177.5)])
            r["scene"]["fluid_inside_bodies_end"][1]["inside"] = inside
            self.assertEqual(v.judge(r, "r")["status"], status)

    def test_one_percent_inside_the_housing_walls(self):
        # As for the tank. 2 mm, 160 mL/s: 40 000 from 1 to 3 s, so 400 may be inside. 177.5 mL/s: 44 375, so 443; what crossed before 1 s does not help.
        for q, n, want in ((160.0, 400, "counts"), (160.0, 401, "does not count"), ([(1.0, 3000.0), (99, 177.5)], 443, "counts"), ([(1.0, 3000.0), (99, 177.5)], 444, "does not count")):
            r = record("base_2mm", q)
            r["scene"]["fluid_inside_housing_walls_end"]["inside"] = n
            j = v.judge(r, "r")
            self.assertEqual(j["status"], want, n)
            self.assertEqual(any(f"{n} particles inside the housing walls" in w for w in j["reasons"]), want != "counts", j["reasons"])
            self.assertEqual("Q_mL_s" in j, want == "counts")

    def test_tank_and_housing_walls_have_a_limit_each(self):
        r = record("base_2mm", 160.0)
        r["scene"]["fluid_inside_bodies_end"][1]["inside"] = r["scene"]["fluid_inside_housing_walls_end"]["inside"] = 400
        self.assertEqual(v.judge(r, "r")["status"], "counts")

    def test_a_run_without_a_flow_is_held_against_all_it_counted(self):
        # 1 s x 160 mL/s = 20 000 particles of 2 mm: 200 may be inside.
        for n, named in ((200, False), (201, True)):
            r = record("base_2mm", 160.0, end=1.0)
            r["scene"]["fluid_inside_housing_walls_end"]["inside"] = n
            self.assertEqual(any("inside the housing walls" in w for w in v.judge(r, "r")["reasons"]), named, n)

    def test_record_without_the_housing_walls_does_not_count(self):
        text = "does not say how much liquid is inside the housing walls"
        self.refused(lambda s, c: s.pop("fluid_inside_housing_walls_end"), text)
        for bad in (None, -1, True, 0.5, "0", math.nan):
            self.refused(lambda s, c: s["fluid_inside_housing_walls_end"].update(inside=bad), text)
        # The other reasons are still given.
        self.refused(lambda s, c: s.pop("fluid_inside_housing_walls_end"), "ends at 2.99 s", end=2.99)
        s = full_set()
        del s["base_2mm"]["scene"]["fluid_inside_housing_walls_end"]
        self.assertEqual(run(s)["verdict"], "cannot be told")
        self.assertIn("inside the housing walls at the end: not in the record", v.show(run(s)))

    def test_housing_walls_are_shown(self):
        s = full_set()
        s["base_2mm"]["scene"]["fluid_inside_housing_walls_end"] = dict(inside=12, deeper_than_spacing=3, max_depth_m=0.0031)
        self.assertIn("inside the housing walls at the end: 12 particles, 3 deeper than one spacing, deepest 3.10 mm", v.show(run(s)))

    def test_level_drop_is_shown(self):
        self.assertIn("near_wall_drop_mm = 3.000", v.show(run(full_set())))

    def test_hole_in_the_series(self):
        def cut(s, c):
            del c["series"][150:170], c["levels"][150:170]
        self.refused(cut, "hole")

        def swap(s, c):
            c["series"][150], c["series"][151] = c["series"][151], c["series"][150]
        self.refused(swap, "backwards")

    def test_other_geometry_is_no_case_of_the_rules(self):
        for path, value, text in ((("bodies", 0, "omega_rad_s"), 100.0, "speed"), (("fill_height_m",), 0.080, "level below axis"), (("density_kg_m3",), 900.0, "density"),
                                  (("circulation", "window", "half_extents_m"), [0.0475, 0.018], "window width")):
            r = record("base_2mm")
            d = r["case"]
            for k in path[:-1]:
                d = d[k]
            d[path[-1]] = value
            j = v.judge(r, "r")
            if path == ("fill_height_m",):
                self.assertEqual(j["role"], "level")
            else:
                self.assertEqual(j["status"], "does not count")
                self.assertTrue(any(text in w for w in j["reasons"]), j["reasons"])

    def test_resumed_run_reads_like_one_that_never_stopped(self):
        a, b = record("base_2mm"), record("base_2mm")
        who = dict(code_revision="made-up", device="card")
        b["scene"]["resumes"] = [dict(step=5000, time_s=1.0, end_time_before_s=3.0, end_time_s=3.0, state="x.bin", stopped=who, resumed=who)]
        # The end of a run that went on: up to one step late, and a short last row.
        x, y = v.judge(a, "r"), v.judge(b, "r")
        self.assertEqual(len(y["seen"].pop("resumes")), 1)
        x["seen"].pop("resumes")
        self.assertEqual(x, y)
        b["scene"]["resumes"][0]["resumed"] = dict(who, code_revision="other")
        y = v.judge(b, "r")
        self.assertEqual(y["status"], "counts")
        self.assertIn("other", y["notes"][0])

    def test_end_one_step_late(self):
        r = record("base_2mm")
        c = r["scene"]["circulation"]
        t, k = 3.0 + made_up.DT, c["series"][-1][1] * (3.0 + made_up.DT) / 3.0
        c["series"].append([t, k, k, 1e5, 0.0, 1.0, 1.0])
        c["levels"].append([t, [0.075, 0.078]])
        c["ledger"]["drained"] = k
        j = v.judge(r, "r")
        self.assertEqual(j["status"], "counts")
        self.assertAlmostEqual(j["Q_mL_s"], 177.5, 6)

    def test_no_return(self):
        # 160 mL/s: 192 mL in 1.2 s from t = 1 s, whatever happens later. The falling level is no reason to refuse it.
        r = v.judge(record("noreturn_3mm", [(2.2, 160.0), (99, 10.0)], level=((2.0, 75.0), (99, 70.0))), "r")
        self.assertEqual((r["status"], r["role"]), ("counts", "no return"), r["reasons"])
        self.assertAlmostEqual(r["window_s"][1], 2.2, 6)
        self.assertAlmostEqual(r["Q_mL_s"], 160.0, 6)
        self.assertAlmostEqual(r["U_stat_mL_s"], 0, 6)
        r = v.judge(record("noreturn_3mm", 90.0), "r")         # 180 mL by 3 s
        self.assertEqual(r["status"], "does not count")
        self.assertIn("192 mL have not crossed", r["reasons"][0])


def with_removed(r, pieces, collected=True):
    """Puts removed oil in a made-up record: pieces = [(from_s, particles per s), ...]."""
    c = r["scene"]["circulation"]
    count = lambda t: sum(rate * max(0.0, t - a) for a, rate in pieces)
    for row in c["series"]:
        row[3] -= count(row[0])
    c["excluded_oil"] = dict(series=[[row[0], count(row[0])] for row in c["series"]])
    c["ledger"]["excluded"] = c["excluded_oil"]["particles"] = count(c["series"][-1][0])
    return r


class RemovedAndCollected(unittest.TestCase):
    """2 mm: 885 x 8e-9 = 7.08e-6 kg each. 160 mL/s = 20 000 particles/s = 0.1416 kg/s."""
    def oil(self, r):
        return v.judge(r, "r")["removed_and_collected"]

    def test_whole_run_and_window(self):
        # 100 per s from 0 s and 100 per s more from 2 s: 400 in 3 s, 300 of them from 1 to 3 s. Collected 60 000 and 40 000.
        r = with_removed(record("base_2mm", 160.0), [(0, 100), (2, 100)])
        self.assertEqual(v.judge(r, "r")["status"], "counts")
        o = self.oil(r)
        for part, t, removed, collected in (("whole_run", (0, 3), 400, 60000), ("steady_window", (1, 3), 300, 40000)):
            w, T = o[part], t[1] - t[0]
            self.assertAlmostEqual(w["from_s"], t[0], 9)
            self.assertAlmostEqual(w["to_s"], t[1], 9)
            for key, want in (("removed_kg", removed * 7.08e-6), ("collected_kg", collected * 7.08e-6), ("removed_kg_s", removed * 7.08e-6 / T), ("collected_kg_s", collected * 7.08e-6 / T), ("removed_over_collected", removed / collected)):
                self.assertAlmostEqual(w[key], want, 9, (part, key))
        text = v.show(run({"r": r}))
        self.assertIn("removed 0.002832 kg", text)
        self.assertIn("steady window 1-3 s", text)

    def test_later_window(self):
        r = with_removed(record("base_2mm", [(2.0, 100.0), (3.0, 150.0), (99.0, 160.0)], end=5.0), [(3.5, 100)])
        w = self.oil(r)["steady_window"]
        self.assertAlmostEqual(w["from_s"], 3.0, 9)
        self.assertAlmostEqual(w["removed_kg"], 150 * 7.08e-6, 9)

    def test_no_steady_window_is_said_and_not_made_up(self):
        for r in (record("base_2mm", end=1.0), record("base_2mm", halves(20)), record("noreturn_3mm", 160.0)):
            o = self.oil(with_removed(r, [(0, 100)]))
            self.assertIsNone(o["steady_window"])
            self.assertIn("no steady window", o["steady_window_note"])
            self.assertGreater(o["whole_run"]["removed_kg"], 0)
            self.assertIn("no steady window", v.show(run({"r": r})))

    def test_a_steady_run_that_does_not_count_keeps_its_window(self):
        r = with_removed(record("base_2mm", [(1.0, 3000.0), (99, 177.5)]), [(0, 100)])
        r["scene"]["fluid_inside_bodies_end"][1]["inside"] = 444
        self.assertEqual(v.judge(r, "r")["status"], "does not count")
        self.assertAlmostEqual(self.oil(r)["steady_window"]["removed_kg"], 200 * 7.08e-6, 9)

    def test_nothing_collected_is_not_defined(self):
        r = with_removed(record("base_2mm", 0), [(0, 100)])
        for part in ("whole_run", "steady_window"):
            w = self.oil(r)[part]
            self.assertIsNone(w["removed_over_collected"])
            self.assertIn("not defined", w["removed_over_collected_note"])
        self.assertIn("ratio not defined", v.show(run({"r": r})))

    def test_older_record_without_removed_oil(self):
        self.assertIsNone(self.oil(record("base_2mm"))["whole_run"])
        self.assertIn("removed oil: not in the record", v.show(run({"r": record("base_2mm")})))
        self.assertEqual(v.judge(record("base_2mm"), "r")["status"], "counts")


class Uncertainty(unittest.TestCase):
    def test_u_num(self):
        self.assertAlmostEqual(v.numerical(170, 176, 178)[0], 6)          # in order, 6 then 4 per mm: 3 x 2
        self.assertIn("not in order", v.numerical(176, 177, 178)[1])      # 1 then 2 per mm: grows
        self.assertNotIn("not in order", v.numerical(176, 177, 177.5)[1]) # 1 and 1 per mm: stays equal
        self.assertAlmostEqual(v.numerical(176, 177, 178)[0], 3)
        self.assertAlmostEqual(v.numerical(160, 178, 177)[0], 18)         # turns back: the range 18 beats 3 x 1
        self.assertAlmostEqual(v.numerical(179, 180, 170)[0], 30)         # turns back: 3 x 10 beats the range 10
        self.assertAlmostEqual(v.numerical(None, 178, 177)[0], 3)

    def test_u_in(self):
        # Q(3) = 100. Tank 4 % (the larger of 2, 3, 1, 4), level 10 %, fall 0, housing 20 %: sqrt(0.04² + 0.1² + 0.2²) = 0.22716.
        r = run(full_set(100, 100, 100, dict(width60=98, width84=103, length60=101, length90=96, level=110, housing=80)))
        u = r["uncertainty"]
        self.assertEqual({k: round(d, 6) for k, d in u["d"].items()}, dict(tank=0.04, level=0.1, fall=0.0, housing=0.2), r["reasons"])
        self.assertAlmostEqual(u["U_in_mL_s"], 22.716, 3)

    def test_u_in_is_taken_from_the_fine_flow(self):
        u = run(full_set(100, 110, 112, dict(level=110)))["uncertainty"]
        self.assertAlmostEqual(u["U_in_mL_s"], 11.2, 6)

    def test_change_is_at_least_the_combined_u_stat(self):
        s = full_set(177.5, 177.5, 177.5)
        blocks = [(1.0, 177.5)] + [(1 + 0.25 * (i + 1), 170.0 if i % 2 == 0 else 185.0) for i in range(8)]
        s["level_3mm"], s["base_3mm"] = record("level_3mm", blocks), record("base_3mm", blocks)
        d = run(s)["uncertainty"]["d"]
        self.assertAlmostEqual(d["level"], 6.6900 * math.sqrt(2) / 177.5, 5)    # both scatter
        self.assertAlmostEqual(d["tank"], 6.6900 / 177.5, 5)                    # only the base run does

    def test_switch_to_2_mm(self):
        # 130 against 100 is 30 %, not more: 3 mm. 131: 2 mm.
        self.assertEqual(run(full_set(130, 100, 100))["uncertainty"]["assumption_tests_at_mm"], 3)
        r = run(full_set(131, 100, 100))
        self.assertEqual(r["uncertainty"]["assumption_tests_at_mm"], 2)
        self.assertEqual(r["verdict"], "cannot be told")
        self.assertIn("at 2 mm is missing", " ".join(r["reasons"]))
        r = run(full_set(69, 100, 100, dict(level=110), tests_at=2))
        self.assertAlmostEqual(r["uncertainty"]["U_in_mL_s"], 10.0, 6)

    def test_housing_is_judged_at_2_mm(self):
        # Tests at 3 mm, Q(3) = 100, Q(2) = 110: the housing run gives 121 at 2 mm, d = 0.1 against Q(2), not 0.21 against Q(3).
        r = run(full_set(100, 110, 112, dict(housing=121)))
        self.assertEqual(r["uncertainty"]["assumption_tests_at_mm"], 3)
        self.assertAlmostEqual(r["uncertainty"]["d"]["housing"], 0.1, 6)
        self.assertAlmostEqual(r["uncertainty"]["U_in_mL_s"], 11.2, 6)

    def test_without_a_3_mm_flow_the_tests_run_at_2_mm(self):
        s = full_set(None, 177.0, 177.5, tests_at=2)
        short = dict(s, base_3mm=record("base_3mm", 177.0, end=2.0))
        for x in (s, short):
            r = run(x)
            self.assertEqual((r["verdict"], r["uncertainty"]["assumption_tests_at_mm"]), ("agrees", 2), r["reasons"])

    def test_level_test_follows_the_drop(self):
        # The base run drops from 78 to 75 mm: 3 mm. A test at 2 mm does not serve; a drop of 1 or 6 mm asks for 2 or 4.
        s = full_set()
        s["level_3mm"] = record("level_3mm", 176.0, drop=2.0)
        self.assertIn("ask for 3.00 mm", " ".join(run(s)["reasons"]))
        for level, drop in ((77.0, 2.0), (72.0, 4.0)):
            s = full_set()
            s["base_3mm"] = record("base_3mm", 176.0, level=((99, level),))
            s["level_3mm"] = record("level_3mm", 176.0, drop=drop)
            self.assertEqual(run(s)["verdict"], "agrees")


class Verdict(unittest.TestCase):
    def test_edges_of_the_three_words(self):
        for e, u, want in ((14.2, 14.2, "agrees"), (-14.2, 0, "agrees"), (14.3, 0.1, "cannot be told"), (0, 14.3, "cannot be told"), (14.4, 0.1, "does not agree"),
                           (34.2, 20, "cannot be told"), (-34.3, 20, "does not agree")):
            self.assertEqual(v.word(e, u), want, (e, u))

    def test_numbers_of_the_rules(self):
        self.assertEqual((v.MEASURED, v.U_EXP, v.U_EXP_BESIDE), (177.5, 14.2, 9.9))

    def test_whole_chain(self):
        # 176, 177, 177.5: U_num = 1.5, nothing else: agrees.
        r = run(full_set())
        self.assertEqual(r["verdict"], "agrees", r["reasons"])
        self.assertAlmostEqual(r["uncertainty"]["U_sim_mL_s"], 1.5, 6)
        # 100 at 1.5 mm, U_num = 3, level 10 % = 10 mL/s: U_sim = 10.44, E = -77.5.
        r = run(full_set(98, 99, 100, dict(level=107.8)))
        self.assertAlmostEqual(r["uncertainty"]["U_sim_mL_s"], math.sqrt(9 + 100), 6)
        self.assertEqual(r["verdict"], "does not agree")
        # The flow is right but the tests move it by 10 %: U_in = 17.75 > 14.2.
        self.assertEqual(run(full_set(177.5, 177.5, 177.5, dict(housing=195.25)))["verdict"], "cannot be told")

    def test_the_sentence_is_always_said(self):
        for s in (full_set(), full_set(98, 99, 100), {}):
            r = run(s)
            self.assertIn("at most one particle thick", v.show(r))
            self.assertIn("do not prove an order", v.show(r))

    def test_a_bad_run_never_agrees(self):
        good = full_set()
        self.assertEqual(run(good)["verdict"], "agrees")
        for name in good:
            with self.subTest(missing=name):
                r = run({k: x for k, x in good.items() if k != name})
                self.assertEqual(r["verdict"], "cannot be told")
                self.assertTrue(r["reasons"])
                self.assertNotIn("U_sim_mL_s", r.get("uncertainty", {}))
            for what, change in (("stopped", lambda s: s["circulation"].update(stopped="stop")), ("leaking", lambda s: s["circulation"]["ledger"].update(max_escaped=1))):
                with self.subTest(what=what, name=name):
                    bad = dict(good, **{name: json.loads(json.dumps(good[name]))})
                    change(bad[name]["scene"])
                    self.assertEqual(run(bad)["verdict"], "cannot be told")
            if not name.startswith("noreturn"):
                with self.subTest(what="unsteady", name=name):
                    q = {"base_2mm": 177.0, "base_1.5mm": 177.5}.get(name, 176.0)
                    self.assertEqual(run(dict(good, **{name: record(name, halves(15, q))}))["verdict"], "cannot be told")

    def test_runs_must_be_alike(self):
        for name in ("base_2mm", "base_3mm", "width60_3mm"):
            for key, value in (("wcsph", {"particle_shifting": 2.0}), ("sound_speed_m_s", 84.0)):
                s = full_set()
                c = s[name]["case"]
                c[key] = {**c[key], **value} if isinstance(value, dict) else value
                r = run(s)
                self.assertEqual(r["verdict"], "cannot be told", (name, key))
                self.assertIn("particle_shifting" if key == "wcsph" else key, " ".join(r["reasons"]))

    def test_a_test_must_not_move_the_axis(self):
        s = full_set()
        for body in (s["width60_3mm"]["case"]["bodies"][0]["shape"]["cylinder"], s["width60_3mm"]["case"]["circulation"]["window"]):
            body["centre_m"][1] += 0.001
        s["width60_3mm"]["case"]["fill_height_m"] += 0.001
        r = run(s)
        self.assertEqual(r["verdict"], "cannot be told")
        self.assertIn("another axis height", " ".join(r["reasons"]))

    def test_two_records_of_one_case(self):
        r = run({**full_set(), "again": record("base_2mm", 150.0)})
        self.assertEqual(r["verdict"], "cannot be told")
        self.assertIn("two records", r["reasons"][0])

    def test_zero_flow(self):
        # Nothing crosses at any spacing: U_in = 0 by the formula, E = -177.5, with or without the tests.
        r = run(full_set(0, 0, 0))
        self.assertEqual((r["verdict"], r["uncertainty"]["U_sim_mL_s"]), ("does not agree", 0.0))
        self.assertEqual([j["status"] for j in r["runs"][:3]], ["counts"] * 3)
        self.assertEqual(run({k: x for k, x in full_set(0, 0, 0).items() if k.startswith("base")})["verdict"], "does not agree")
        self.assertIn("not needed", v.show(r))
        # 60 at 2 mm and none at 1.5 mm: U_num = 180 covers E. A zero at the spacing of the tests only: d is not defined.
        self.assertEqual(run(full_set(0, 60, 0))["verdict"], "cannot be told")
        r = run(full_set(0, 0, 10))
        self.assertEqual(r["verdict"], "cannot be told")
        self.assertIn("is not defined", " ".join(r["reasons"]))

    def test_made_up_records_are_named(self):
        self.assertIn("MADE-UP", v.show(run(full_set())))
        s = full_set()
        del s["base_2mm"]["made_up"]
        self.assertEqual(run(s)["verdict"], "cannot be told")

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as t:
            d = pathlib.Path(t)
            subprocess.run([sys.executable, str(HERE / "made_up.py"), t], check=True)
            files = sorted(map(str, d.glob("MADE_UP_*.json")))
            self.assertEqual(len(files), 10)
            with contextlib.redirect_stdout(io.StringIO()) as text:
                v.main([*files, "--out", str(d / "out.json")])
            self.assertIn("VERDICT: agrees", text.getvalue())
            self.assertIn("Assumptions made", text.getvalue())
            self.assertEqual(json.loads((d / "out.json").read_text())["verdict"], "agrees")
            (d / "half.json").write_text("{")
            with self.assertRaises(SystemExit):
                v.main([str(d / "half.json")])


if __name__ == "__main__":
    unittest.main()
