#!/usr/bin/env python3
"""Tests of the full small set with options: every word of RULES.md from MADE-UP records, each limit from both sides, and the launcher with stand-ins for gq, cargo,
nvidia-smi and the program. No card, no network. LLM-built (R26/A77), not expert-reviewed. usage: python3 test_full_set.py

Skipped, and they say so: without the dam-break curves (M1-075) the launcher tests that judge, without the raw output the check of reference.json, and without a
release program in target/release the questions to the real program."""
import contextlib, copy, io, json, math, os, pathlib, shutil, signal, subprocess, sys, tempfile, time, unittest, unittest.mock

import full_set as f                                                                          # puts the small set on the path
import judges, run
import test_small_set as t

HERE = pathlib.Path(__file__).resolve().parent
PROGRAM = judges.ROOT / "target/release/particlesimulation"
SET, REFERENCE = run.load_set(), json.loads(f.REFERENCE.read_text())
BLOCK = {n: c["block"] for n, c in SET["cases"].items() if "block" in c}
BLOB = {"status": "done", "why": "", "values": {"centre_off_parabola_spacings": 0.01, "worst_place_off_spacings": 0.2}}
OLD = {**REFERENCE["cases"], "blob_flight": BLOB}
GUARD = "step 9, t = {t} s: max |u| = 3.0013 m/s exceeds 0.3 c0 = 3 m/s at step 9; first exceeding particle 4 at step 8: sound speed assumption broken"
# The guards of the solver: file, a piece of its source, and a message made of it.
STOPS = (("wcsph.rs", "m/s exceeds {fr} c0 = {} m/s at step {}", "max |u| = 8.01 m/s exceeds 0.3 c0 = 8 m/s at step 812; first exceeding particle 4 at step 811: sound speed assumption broken"),
         ("wcsph.rs", "{bad} fluid particles became non-finite at step {}", "12 fluid particles became non-finite at step 812"),
         ("wcsph.rs", "run failed at step {}: {gone} of {n0} oil particles passed the speed limit", "run failed at step 812: 900 of 41510 oil particles passed the speed limit 0.3 c0 = 8 m/s and were taken out, 2.168 %, above 1 % of the initial oil"),
         ("neighbours.rs", "a particle has {max_count} neighbours, above max_neighbours = {max_neighbours}", "a particle has 260 neighbours, above max_neighbours = 256; raise it (lists were not truncated silently)"),
         ("neighbours.rs", "neighbour pool exhausted: {demand} entries needed", "neighbour pool exhausted: 900 entries needed, 800 available; raise wcsph.neighbour_pool_entries (--neighbour-pool) to at least 90 per particle, or set it to 0 for the stored list (lists were not truncated silently)"),
         ("scene.rs", "particle pool empty at t = {} s: {} particles could not be returned", "particle pool empty at t = 0.04 s: 3 particles could not be returned"),
         ("tank_drain.rs", "pool exhausted at t = {} s: {} particles could not be emitted", "pool exhausted at t = 0.04 s: 3 particles could not be emitted (raise pool_capacity)"))
MACHINE = ("the record cannot be read: JSONDecodeError Expecting value: line 1 column 12 (char 11)", 'error: DriverError(CUDA_ERROR_OUT_OF_MEMORY, "out of memory")', "error: No space left on device (os error 28)",
           "CUDA error in neighbour search: DriverError(CUDA_ERROR_ILLEGAL_ADDRESS, \"invalid\")", 'step 812, t = 0.7713 s: DriverError(CUDA_ERROR_ECC_UNCORRECTABLE, "uncorrectable ECC error")', "error: a speed is not finite", "812 steps, the set says 900",
           "exit 1: error: tank_drain integrity checks not met (record written)", "no output", "wrote max |u| = 8.01 m/s exceeds 0.3 c0 = 8 m/s at step 812")
REV = "ab" * 20
LEASES = """Leases (4 active):
  3e8673fb33  granted  other-project/dev                gpu.3090:1 cpu:2             until 17:36 (53m left)
              note: not ours
  mine        granted  particlesimulation/dev           gpu.a2000 cpu:2              until 17:36 (53m left)
              note: M1-118 full small set
  06428c7e8d  granted  particlesimulation-m1-118-central-viscosity/dev gpu.a2000 cpu:4              until 16:53 (-0m left) OVERDUE
              note: M1-118 central viscosity: two rings
  597638b214  queued   particlesimulation/dev           cpu:4                        #1 in queue, predicted start 16:03, needs 12m
              note: still waiting
"""


def record(case, on):
    """As much of a record as the judge looks at for the options."""
    body = {"wall_map": {**({"reach_test": {}} if "wall_map_reach_test" in on else {}), **({"stored_as": "half"} if "wall_map_half" in on else {})}}
    if "reorder_every" in on:
        body |= {"cell_order": {"reorders_since_start_or_resume": 1}} if BLOCK[case] == "scene" else {"performance": {"stages": {"cell_order": {}}}}
    return {BLOCK[case]: body}


def ask(case, values=None, status="done", why="", old=None, leg=None, on=None, seen=None):
    """judge_case for a run that gives the reference figures, apart from what is asked for."""
    old = old or OLD[case]
    on = [k for k, v in f.expected(case).items() if v] if on is None else on
    new = {"status": status, "why": why, "checks": {} if status != "done" else {k: {"value": {**old["values"], **(values or {})}.get(k)} for k in SET["cases"][case]["checks"]}}
    return f.judge_case(SET, case, old, new, {"exit": 0, "timed_out": False} if leg is None else leg, record(case, on if seen is None else seen), {k: {"on": k in on} for k in f.WITH})


class Words(unittest.TestCase):
    def both_sides(self, case, check, *pairs):
        for value, want in pairs:
            q = ask(case, {check: value})
            self.assertEqual((q["word"], q["figures"][check]["word"]), (want, want), (case, check, value, q["why"]))

    def test_the_reference_itself_changes_nothing(self):
        for n in run.names(SET, "full"):
            if OLD[n]["status"] == "done":
                self.assertEqual((ask(n)["word"], ask(n)["why"]), ("no", [x for x in ask(n)["why"] if n == "tank_h40"]), n)
        self.assertEqual([n for n, c in OLD.items() if c["status"] != "done"], ["film_roll", "film_thin"])

    def test_a_check_that_passed(self):
        for case, check, inside, outside in (("rest_4mm", "sump_scatter_pa", 99.9, 100.0), ("ring_2mm", "drag_D_14ms", 0.75, 0.749), ("two_rollers", "torque_difference_pct", 2.0, 2.01), ("blob_flight", "worst_place_off_spacings", 1.0, 1.01),
                                             ("fall_4mm", "folded_excess_points", 2.99, 3.0), ("jet_032", "most_behind_plate_at_a_saved_time", 4, 5), ("drain_n10", "cd_spread_pct", 5.0, 5.01), ("emitter_n10", "sink_error_pct", 1.0, 1.01),
                                             ("couette_050", "profile_error_pct", 3.0, 3.01), ("rest_edges_4mm", "box_guard_uses", 0, 1), ("mixed_2mm", "runaways", 1, 2), ("splash_4mm", "ledger_closes", True, False)):
            self.both_sides(case, check, (inside, "no"), (outside, "yes"))

    def test_parity_tolerances_hold_inside_the_limits_too(self):
        self.both_sides("splash_4mm", "torque_nm", (0.1447 * 1.0499, "no"), (0.1447 * 1.0501, "yes"), (0.1447 * 0.9501, "no"), (0.1447 * 0.9499, "yes"))
        self.both_sides("splash_4mm", "put_back_pct", (0.0001, "no"), (0.1609, "no"))          # 0.1 points are wider than what the limit leaves
        with unittest.mock.patch.dict(OLD["splash_4mm"]["values"], put_back_pct=0.15):
            self.both_sides("splash_4mm", "put_back_pct", (0.0501, "no"), (0.0499, "yes"))
        self.both_sides("mixed_2mm", "torque_nm", (0.11936 * 1.0199, "no"), (0.11936 * 1.0201, "yes"), (0.11936 * 0.9801, "no"), (0.11936 * 0.9799, "yes"))

    def test_known_failures_up_to_once_and_twice_their_scatter(self):
        for case, check, scatter in (("drain_n10", "cd", 0.00252), ("rest_edges_4mm", "sump_scatter_pa", 0.05), ("couette_050", "torque_error_pct", 0.05), ("jet_032", "force_over_momentum_flux", 0.05), ("dam_5mm", "front_speed", 0.05),
                                     ("dam_5mm", "area_peak_mb", 0.52), ("dam_5mm", "later_over_measured", 0.12), ("dam_5mm", "impulse_88ms_mb_s", 0.42)):
            old = OLD[case]["values"][check]
            step = scatter if check == "cd" else scatter * old
            for sign in (1, -1):
                self.both_sides(case, check, (old + sign * 0.999 * step, "no"), (old + sign * 1.001 * step, "cannot be told"))
                if 2.001 * step < old:
                    self.both_sides(case, check, (old + sign * 1.999 * step, "cannot be told"), (old + sign * 2.001 * step, "yes"))
        self.assertIn("no cure", " ".join(ask("rest_edges_4mm", {"sump_scatter_pa": 99.0})["why"]))
        known = {(k["case"], k["check"]) for k in SET["known_failures"]}                     # every miss of the reference is a known failure of the set
        missed = {(n, k) for n, c in OLD.items() for k, v in c["values"].items() if run.inside(SET["cases"][n]["checks"][k]["limit"], v, v) is False}
        self.assertEqual(missed, {k for k in known if k[0] != "wall_read"})

    def test_still_water_against_eight_orders_in_memory(self):
        low, high = 30.905705875480862, 315.80945856594985
        self.both_sides("tank_h40", "fastest_mm_s", (low, "no"), (high, "no"), (low - 0.01, "cannot be told"), (high + 0.01, "cannot be told"), (600.7, "cannot be told"), (600.8, "yes"), (5.0, "cannot be told"))
        self.both_sides("tank_h40", "worst_pressure_error_pct", (1.9999, "no"), (2.001, "cannot be told"), (2.01, "cannot be told"), (2.43, "cannot be told"), (2.4310, "yes"))
        self.both_sides("tank_h40", "none_lost", (False, "yes"))
        values = []
        for p in ("still_water/result.json", "option_switches/result.json"):
            for n, q in json.loads((judges.ROOT / "validation/runs/M1-118" / p).read_text())["runs"].items():
                if n in ("locked", "locked_order_1", "locked_order_2") or n.startswith("still_with_corner_push"):
                    values.append((q["at_end_mm_s"], q["worst_pressure_error_pct"]))
        self.assertEqual(len(values), 8)
        self.assertEqual([(min(v), max(v)) for v in zip(*values)], [f.ORDERS["tank_h40", k] for k in ("fastest_mm_s", "worst_pressure_error_pct")])

    def test_a_film_is_compared_by_when_and_why(self):
        for n, t0 in (("film_roll", 0.7713), ("film_thin", 1.1062)):
            for share, want in ((0.0, "no"), (0.0499, "no"), (-0.0499, "no"), (0.0502, "cannot be told"), (-0.0502, "cannot be told"), (0.0998, "cannot be told"), (0.1002, "yes"), (-0.1002, "yes")):
                q = ask(n, status="stopped", why=GUARD.format(t=round(t0 * (1 + share), 6)))
                self.assertEqual(q["word"], want, (n, share, q["why"]))
            self.assertIn("never a pass", ask(n, status="stopped", why=GUARD.format(t=t0))["why"][0])
            self.assertEqual(ask(n, status="stopped", why=f"step 9, t = {t0} s: 12 fluid particles became non-finite at step 9")["word"], "yes")
            for why in MACHINE:
                self.assertEqual(ask(n, status="stopped", why=why)["word"], "cannot be told", (n, why))
            self.assertEqual(ask(n)["word"], "yes")                                          # run to its end: that answer is another one
            self.assertEqual(ask(n, status="stopped", why=GUARD.replace("t = {t} s", "somewhere"))["word"], "cannot be told")

    def test_a_run_that_stops_only_now(self):
        source = judges.ROOT / "crates/particlesimulation/src"
        for file, piece, why in STOPS:
            self.assertIn(piece, (source / file).read_text())                                # the words of the program of today
            for before in ("", "error: ", "step 812, t = 0.04 s: "):
                q = ask("two_rollers", status="stopped", why=before + why, leg={"exit": 1, "timed_out": False})
                self.assertEqual((q["word"], why in q["why"][0]), ("yes", True), before + why)
        for why in MACHINE:                                                                  # a fault of card, disk or file says nothing about the answers
            q = ask("two_rollers", status="stopped", why=why, leg={"exit": 1, "timed_out": False})
            self.assertEqual((q["word"], why in q["why"][0]), ("cannot be told", True), why)
        flooded = record("drain_n10", ["reorder_every"])
        for flag, want in ((True, "yes"), (False, "cannot be told")):
            flooded["tank_drain"]["flooding"] = {"flagged": flag, "flagged_at_s": 0.2 if flag else None}
            q = f.judge_case(SET, "drain_n10", OLD["drain_n10"], {"status": "stopped", "why": "812 steps, the set says 24640", "checks": {}}, {"exit": 0}, flooded, {"reorder_every": {"on": True}})
            self.assertEqual(q["word"], want, q["why"])
        for leg in ({"exit": -15, "timed_out": True}, {"exit": -9, "timed_out": False}, {"exit": None}):
            self.assertEqual(ask("two_rollers", status="stopped", why="x", leg=leg)["word"], "cannot be told", leg)
        for status in ("missing", "refused"):
            self.assertEqual(ask("two_rollers", status=status, why="not run")["word"], "cannot be told")
        self.assertEqual(f.judge_case(SET, "two_rollers", OLD["two_rollers"], None, None, None, {})["word"], "cannot be told")

    def test_a_missing_figure_and_a_missing_reference(self):
        for v in (None, math.nan):
            self.assertEqual(ask("fall_4mm", {"clumps_pct": v})["word"], "cannot be told")
        self.assertEqual(ask("blob_flight", old={"status": "missing", "why": "the control run", "values": {}})["word"], "cannot be told")
        self.assertEqual(ask("blob_flight", {"worst_place_off_spacings": 0.2}, old={**BLOB, "values": {}})["word"], "cannot be told")
        for status in ("done", "stopped"):                                                   # a reference that a fault of the machine ended is none
            self.assertEqual(ask("blob_flight", status=status, why=STOPS[0][2], old={**BLOB, "status": "stopped", "why": MACHINE[1]})["word"], "cannot be told")
        self.assertEqual(ask("blob_flight", status="stopped", why=STOPS[0][2], old={"status": "missing", "why": "x", "values": {}})["word"], "cannot be told")

    def test_only_the_listed_figures_have_a_scatter(self):
        """blob_flight is in no row of the rules: a miss of the control run is no known failure, however near the two values are."""
        old = {**BLOB, "values": {**BLOB["values"], "worst_place_off_spacings": 1.5}}
        for value in (1.5, 1.51, 0.2, 9.0):
            q = ask("blob_flight", {"worst_place_off_spacings": value}, old=old)
            self.assertEqual((q["word"], "no scatter" in q["why"][0]), ("cannot be told", True), value)
        missed = {(n, k) for n, c in REFERENCE["cases"].items() for k, v in c["values"].items() if run.inside(SET["cases"][n]["checks"][k]["limit"], v, v) is False}
        self.assertEqual(missed, {*f.SCATTER, ("tank_h40", "fastest_mm_s")})

    def test_an_option_must_go_where_the_rules_say_and_show_in_the_record(self):
        for n in ("splash_4mm", "drain_n10", "tank_h40", "film_roll"):
            on = [k for k, v in f.expected(n).items() if v]
            for k in on:
                self.assertEqual(ask(n, seen=[x for x in on if x != k])["word"], "cannot be told", (n, k))
                self.assertEqual(ask(n, on=[x for x in on if x != k])["word"], "cannot be told", (n, k))
        self.assertEqual(ask("rest_4mm", seen=list(f.WITH))["word"], "cannot be told")        # on, though it was said to be off

    def test_the_worst_word_counts(self):
        self.assertEqual([f.worst(w) for w in (["no"], ["no", "cannot be told"], ["cannot be told", "yes", "no"])], ["no", "cannot be told", "yes"])
        self.assertEqual(ask("dam_5mm", {"front_speed": 1.9, "area_peak_mb": 5000.0})["word"], "yes")


class Answer(unittest.TestCase):
    """The judge on a made-up output folder that gives the reference figures."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.out = pathlib.Path(d.name)
        taken = {n: {k: {"on": v, "why": ""} for k, v in f.expected(n).items()} for n in run.names(SET, "full")}
        entry = lambda n: {"case": n, "status": OLD[n]["status"], "why": OLD[n]["why"], "speed": {"psps": 5e6, "loop_s": 36.0}, "speed_unusable": None, "checks": {k: {"value": v} for k, v in OLD[n]["values"].items()}}
        for n, q in taken.items():
            r = record(n, [k for k, v in q.items() if v["on"]])
            if BLOCK[n] == "scene":
                r["scene"] |= {"end_time_s": 3.0027, "resumes": [{"time_s": 3.0}]}
            if n.startswith("film"):
                r["case"] = {"r_inner_m": 0.08, "spacing_m": 0.001, "omega_rad_s": 1.0, "film": {"room_m": 0.02}}
                r["couette"] |= {"averaging_window_s": [1.0, 1.25], "simulated_time_s": 0.7713, "film": {"last_layer": [[0.081 * math.cos(k / 20), 0.081 * math.sin(k / 20), 0.1] for k in range(125)]}}
            self.put(f"full/{n}/leg.json", {"exit": 0, "timed_out": False})
            self.put(f"full/{n}/record.json", r)
        self.full = {"options": {"asked": f.WITH, "cases": taken}, "sha256": {"binary": "x"}, "revision": {"binary": REV}, "lease": "mine", "cases": [entry(n) for n in taken]}
        self.put("full/result.json", self.full)
        self.put("control/result.json", {"sha256": {"binary": "x"}, "revision": {"binary": REV}, "cases": [entry("blob_flight")]})
        self.put("checkout.txt", f"built {REV}\n")
        for p in ("start", "end"):
            self.put(f"leases_at_the_{p}.txt", "Leases: none active\n")

    def put(self, name, what):
        p = self.out / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(what if isinstance(what, str) else json.dumps(what))

    def case(self, name, **changes):
        next(c for c in self.full["cases"] if c["case"] == name).update(changes)
        self.put("full/result.json", self.full)

    def judge(self, command="judge"):
        """Exit code, what it printed, and the result it wrote."""
        o, e = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
            code = f.main([command, str(self.out)])
        p = self.out / "result.json"
        return code, o.getvalue() + e.getvalue(), json.loads(p.read_text()) if p.exists() else None

    def test_nothing_changed(self):
        code, text, q = self.judge()
        self.assertEqual((code, q["word"], q["program"]), (0, "no", REV), text)
        for words in (f"Program `{REV}`, built by the launcher from this revision", "are on together in `splash_4mm` and `mixed_2mm` only", "No other lease of this project was seen"):
            self.assertIn(words, text)

    def test_an_unreadable_record_counts_as_absent(self):
        for leg, why in (({"exit": -15, "timed_out": True}, "over the time limit of 900 s"), ({"exit": 1, "timed_out": False}, MACHINE[0])):
            for torn in ('{"scene": {"cell', "", "[]"):
                self.put("full/mixed_2mm/leg.json", leg)
                self.put("full/mixed_2mm/record.json", torn)
                self.case("mixed_2mm", status="stopped", why=why, speed=None, speed_unusable="stopped")
                code, text, q = self.judge()
                self.assertEqual((code, {c["case"]: c["word"] for c in q["cases"]}["mixed_2mm"]), (3, "cannot be told"), text)

    def test_a_crash_has_a_code_of_its_own(self):
        with unittest.mock.patch.object(f, "judge_case", side_effect=KeyError("made up")):
            code, text, q = self.judge()
        self.assertEqual((code, "made up" in text, q), (5, True, None))
        self.put("full/result.json", '{"cases": [')
        self.assertEqual(self.judge()[::2], (4, None))
        self.put("full/splash_4mm/states/state_1.bin", "torn")                               # the rates are worth no stop: the judging comes after them
        self.assertEqual((self.judge("rates")[0], json.loads((self.out / "rates.json").read_text())["splash_4mm"]), (0, None))

    def test_the_program_must_be_that_of_the_checkout(self):
        other = "cd" * 20
        for checkout, want, words in ((f"built {other}", 3, f"the launcher built from `{other}`"), (f"given {other}", 0, f"given by hand; the checkout was at `{other}`"), (f"given {REV}", 0, "given by hand"), ("", 3, "not known"), ("built", 3, "not known")):
            self.put("checkout.txt", checkout)
            code, text, q = self.judge()
            self.assertEqual((code, words in text, q["program"]), (want, True, REV), text[:900])
            self.assertEqual({c["word"] for c in q["cases"]}, {"no"})
        (self.out / "checkout.txt").unlink()
        self.assertEqual(self.judge()[0], 3)

    def test_who_else_was_at_work(self):
        self.put("leases_at_the_start.txt", LEASES)
        (self.out / "leases_at_the_end.txt").unlink()
        code, text, q = self.judge()
        self.assertEqual(code, 0)                                                            # it decides nothing
        self.assertIn("**Another card of this project was at work** at the start: `06428c7e8d`", text)
        self.assertIn("M1-118 central viscosity: two rings", text)
        self.assertIn("at the end: not known", text)
        for words in ("not ours", "still waiting", "full small set\n", "without a card"):
            self.assertNotIn(words, text)
        self.put("leases_at_the_end.txt", LEASES.replace("queued ", "granted").replace("#1 in queue, predicted start 16:03, needs 12m", "until 16:53 (9m left)"))
        self.assertIn("a lease without a card at the end: `597638b214`", self.judge()[1])

    def test_pictures_of_films_that_stopped(self):
        code, text, q = self.judge()
        self.assertEqual((code, (self.out / "full/film_roll/slices.png").is_file(), (self.out / "full/film_thin/slices.png").is_file()), (0, True, True), text)
        self.assertAlmostEqual(judges.m109().read_state(self.out / "full/film_roll/watch/state_000.bin")[0], 0.7713)      # the end of the run, not of the averaging window
        shutil.rmtree(self.out / "full/film_roll/watch")
        (self.out / "full/film_roll/slices.png").unlink()
        r = json.loads((self.out / "full/film_roll/record.json").read_text())
        del r["couette"]["film"]["last_layer"]
        self.put("full/film_roll/record.json", r)
        code, text, q = self.judge()
        self.assertEqual((code, q["word"], "failed" in q["pictures"]["film_roll"], "failed" in text), (0, "no", True, True), text)


class Figures(unittest.TestCase):
    def test_first_and_last_quarter(self):
        q = f.quarters([(0, 0.0), (100, 1.0), (200, 2.0), (300, 3.0), (400, 5.0)])
        self.assertEqual((q["first_quarter"], q["last_quarter"], q["from_step"], q["to_step"]), (100.0, 50.0, 0, 400))
        q = f.quarters([(50, 10.0), (110, 11.0), (350, 15.0), (450, 20.0)])                  # the quarter ends between two times
        self.assertAlmostEqual(q["last_quarter"], 100 / 5)
        self.assertAlmostEqual(q["first_quarter"], 100 / (11 + 4 * 40 / 240 - 10))
        self.assertIsNone(f.quarters([(0, 0.0), (1, 1.0), (2, 2.0)]))
        self.assertIsNone(f.quarters([(0, 0.0), (1, 0.0), (2, 0.0), (3, 1.0), (9, 1.0)]))

    def test_cost_of_mixed_oil(self):
        rec = {"scene": {"end_time_s": 3.0027, "resumes": [{"time_s": 3.0}]}}
        new = {"status": "done", "speed_unusable": None, "speed": {"loop_s": 36.0}}
        self.assertAlmostEqual(f.cost_of_mixed_oil(new, rec, SET)[0], 0.01 / 0.0027)
        self.assertEqual(f.cost_of_mixed_oil({**new, "speed_unusable": "another process was on the card"}, rec, SET), (None, "another process was on the card"))
        self.assertIsNone(f.cost_of_mixed_oil({"status": "stopped"}, None, SET)[0])

    @unittest.skipUnless(f.DATA.is_dir(), "the raw output of the first runs is absent")
    def test_reference_is_that_of_the_raw_output(self):
        self.assertEqual(json.loads(json.dumps(f.make_reference())), REFERENCE)
        rec = json.loads((f.DATA / "first_run/quick1/mixed_2mm/record.json").read_text())
        by = {c["case"]: c for c in json.loads((f.DATA / "first_run/quick1/result.json").read_text())["cases"]}
        self.assertAlmostEqual(f.cost_of_mixed_oil(by["mixed_2mm"], rec, SET)[0], 11.4, delta=0.1)      # 11.5 in decision 0033, from the mean of more runs
        q = f.quarters(f.rate_points(f.DATA / "known_cases_first_run/known/drain_n10", SET["cases"]["drain_n10"]))
        self.assertEqual((q["from_step"], q["to_step"]), (0, 24640))

    @unittest.skipUnless(PROGRAM.is_file(), f"{PROGRAM} is absent: the real program cannot be asked")
    def test_the_real_program_takes_the_options_as_the_rules_say(self):
        with tempfile.TemporaryDirectory() as d:
            paths = run.write_cases(SET, run.names(SET, "full"), pathlib.Path(d) / "cases")
            taken = run.where_options_go(PROGRAM, paths, SET, f.WITH)
        self.assertEqual({n: {k: v["on"] for k, v in q.items()} for n, q in taken.items()}, {n: f.expected(n) for n in paths})
        for n in f.TANKS:
            self.assertIn("needs exact_wall_map", taken[n]["wall_map_half"]["why"])
        self.assertIn("needs a case with a particle pool", taken["ring_2mm"]["reorder_every"]["why"])


class Launcher(unittest.TestCase):
    """The launcher in a copy of the repository whose set names a made-up state, as in the tests of the small set."""

    @classmethod
    def setUpClass(cls):
        cls.base = t.Commands
        cls.base.setUpClass()
        repo = cls.base.repo
        (repo / "validation/runs").unlink()
        for level in ("", "M1-118", "M1-027"):                                               # links to the real folders, and copies of the two that matter here
            real, here = judges.ROOT / "validation/runs" / level, repo / "validation/runs" / level
            here.mkdir()
            for p in real.iterdir():
                if p.name not in ("M1-118", "M1-027", "full_set_options", "fig20_curves.csv"):
                    (here / p.name).symlink_to(p)
        cls.folder = repo / "validation/runs/M1-118/full_set_options"
        shutil.copytree(HERE, cls.folder, ignore=shutil.ignore_patterns("__pycache__"))
        (repo / "Cargo.toml").write_text("")
        (repo / ".gitignore").write_text("target/\nfig20_curves.csv\n__pycache__/\n")
        cls.git("add", "-A")
        cls.git("commit", "-q", "-m", "y")
        cls.base.rev = cls.git("rev-parse", "HEAD")                                           # the program of this checkout
        cls.base.good = cls.base.program("good")
        (repo / "target/release").mkdir(parents=True)
        shutil.copy(cls.base.good, repo / "target/release/particlesimulation")
        cls.script, cls.curves = cls.folder / "queue_full_set.sh", repo / "validation/runs/M1-027/fig20_curves.csv"
        cls.base.tool("gq", """
import os, subprocess, sys
if sys.argv[1] == "status": sys.exit(print(os.environ.get("LEASES", "Leases: none active")))
say = lambda x: open(os.environ["GQ_LOG"], "a").write(x + "\\n")
claims, cmd = sys.argv[1:sys.argv.index("--")], sys.argv[sys.argv.index("--") + 1:]
card = "gpu.a2000" in claims
say("start " + " ".join(claims))
if os.environ.get("WAITS") and not card:
    open(os.environ["WAITS"], "w").write(str(os.getpid()))
    import time; time.sleep(100)
if card and os.environ.get("CARD_LEAVES"):
    os.mkdir(cmd[-1] + "/full")
    open(cmd[-1] + "/full/run.json", "w").write(os.environ["CARD_LEAVES"])
if card and os.environ.get("CARD_ENDS_AT_ONCE"): sys.exit(int(os.environ["CARD_ENDS_AT_ONCE"]))
if "judging" in " ".join(claims) and os.environ.get("JUDGING_ENDS"): sys.exit(int(os.environ["JUDGING_ENDS"]))
if card and not os.environ.get("NO_LEASE"): os.environ.update(GQ_LEASE="t", CUDA_VISIBLE_DEVICES="2")
code = subprocess.run(cmd).returncode
say("end " + ("card" if card else "host"))
sys.exit(int(os.environ.get("CARD_ENDS", code)) if card else code)
""")

    @classmethod
    def tearDownClass(cls):
        cls.base.tearDownClass()

    @classmethod
    def git(cls, *a):
        return subprocess.run(["git", "-C", str(cls.base.repo), "-c", "user.name=t", "-c", "user.email=t", *a], check=True, capture_output=True, text=True).stdout.strip()

    def env(self, **more):
        self.log = self.base.tmp / f"gq_{self.id()}.log"
        e = {**os.environ, "PATH": f"{self.base.bin}:{os.environ['PATH']}", "GQ_LOG": str(self.log), "SMALL_SET_GQ": str(self.base.bin / "gq"), "FULL_SET_CURVES": str(t.CURVES), **more}
        return {k: v for k, v in e.items() if k not in ("GQ_LEASE", "CUDA_VISIBLE_DEVICES") or k in more}

    def call(self, *a, **env):
        return subprocess.run(["bash", str(self.script), *map(str, a)], env=self.env(**env), capture_output=True, text=True, timeout=900)

    def out(self):
        return pathlib.Path(tempfile.mkdtemp(dir=self.base.tmp)) / "out"

    @t.needs_curves
    def test_dry_run_prints_everything_and_writes_nothing(self):
        out = self.out()
        before = self.curves.exists()
        r = self.call("--dry-run", out)
        self.assertEqual((r.returncode, out.exists(), self.curves.exists(), self.log.exists()), (0, False, before, False), r.stderr)
        lines = r.stdout.splitlines()
        at = lambda text: next(i for i, x in enumerate(lines) if text in x)
        self.assertLess(at("cargo build --release --locked"), at("gpu.a2000"))                # build and host check before the card, judging after it
        self.assertLess(at("wall-read --out"), at("gpu.a2000"))
        self.assertLess(at("gpu.a2000"), at("full_set.py rates"))
        self.assertLess(at("full_set.py rates"), at("run.py judge"))
        self.assertEqual((r.stdout.count("gpu.a2000"), r.stdout.count("-c gpu.a2000 -c cpu:2 -e 80m"), r.stdout.count("timeout -k 60 110m")), (1, 1, 1))
        self.assertEqual(r.stdout.count("record.json"), 17)                                   # 16 cases and the control run
        default = self.call("--dry-run")
        self.assertEqual((default.returncode, self.log.exists()), (0, False), default.stderr)
        self.assertIn("/work/particlesimulation-data/validation/runs/M1-118/full_set_options/full", default.stdout)
        there = self.out()
        there.mkdir()
        r = self.call("--dry-run", there)
        self.assertEqual((r.returncode, list(there.iterdir()), self.log.exists()), (0, [], False), r.stderr)

    def test_refusals(self):
        there = self.out()
        there.mkdir()
        for code, why, a, env in ((2, "nothing is written over", (there,), {}), (2, "outside git", (self.base.repo / "out",), {}), (2, "queue_full_set.sh", ("--what",), {}), (2, "queue_full_set.sh", ("a", "b", "c"), {}),
                                  (4, "dam_5mm could not be judged", (self.out(),), {"FULL_SET_CURVES": "/nowhere"})):
            self.curves.unlink(missing_ok=True)
            r = self.call(*a, **env)
            self.assertEqual((r.returncode, why in r.stdout + r.stderr, self.log.exists()), (code, True, False), r.stdout + r.stderr)
        changed = self.base.repo / "Cargo.toml"
        changed.write_text("# changed")
        try:
            r = self.call(self.out())
        finally:
            changed.write_text("")
        self.assertEqual((r.returncode, "uncommitted changes" in r.stdout, self.log.exists()), (4, True, False), r.stdout)
        out = self.out()
        out.mkdir()
        r = self.call("--card", out)                                                         # what gq does when its broker cannot be reached: the command without a lease
        self.assertEqual((r.returncode, "no gq lease" in r.stdout, list(out.iterdir())), (7, True, []))

    def test_a_signal_ends_the_queue_and_the_run(self):
        """While it waits for a lease the waiting gq ends, and on the card the program ends: no lease outlives the launcher."""
        def gone(mark, q):
            until = time.time() + 60
            while not (mark.exists() and mark.read_text()) and time.time() < until:
                time.sleep(0.05)
            pid = int(mark.read_text())
            q.send_signal(signal.SIGTERM)
            self.assertEqual(q.wait(60), 143)
            until = time.time() + 20
            while pathlib.Path(f"/proc/{pid}").exists() and time.time() < until:
                time.sleep(0.05)
            self.assertFalse(pathlib.Path(f"/proc/{pid}").exists())
        if t.CURVES.exists():
            shutil.copy(t.CURVES, self.curves)
        else:
            self.curves.write_text("x")                                                      # it is not read before the lease of the host part
        mark = self.base.tmp / "waiting"
        gone(mark, subprocess.Popen(["bash", str(self.script), str(self.out())], env=self.env(WAITS=str(mark)), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        out, mark = self.out(), self.base.tmp / "running"
        out.mkdir()
        hangs = self.base.tool("program_hangs", f"import os, test_small_set as t\n'--out' in sys.argv and open({str(mark)!r}, 'w').write(str(os.getpid()))\nsys.exit(t.program(sys.argv[1:], {dict(revision=self.base.rev, blob_flight=dict(mode='hang'))!r}))\n")
        shutil.copy(hangs, out / "program")
        gone(mark, subprocess.Popen(["bash", str(self.script), "--card", str(out)], env=self.env(GQ_LEASE="t", CUDA_VISIBLE_DEVICES="2"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))

    @t.needs_curves
    def test_nothing_to_judge(self):
        r = self.call(self.out(), self.base.good, CARD_ENDS_AT_ONCE="124")
        self.assertEqual((r.returncode, "nothing to judge" in r.stdout), (124, True), r.stdout + r.stderr)
        self.assertNotIn("judging", self.log.read_text())

    def test_a_failed_step_before_the_lease(self):
        """mkdir ends with 1, and that is the code of an answer. A program that is absent is refused, not replaced by one built here."""
        self.curves.write_text("x")                                                          # it is not read here
        self.addCleanup(self.curves.unlink)
        file = self.out().parent / "file"
        file.write_text("")
        r = self.call(file / "out", self.base.good)
        self.assertEqual((r.returncode, self.log.exists()), (5, False), r.stdout + r.stderr)
        for p in ("/nowhere/program", file, file.parent):
            out = self.out()
            r = self.call(out, p)
            self.assertEqual((r.returncode, "is no program" in r.stderr, out.exists(), self.log.exists()), (4, True, False, False), r.stdout + r.stderr)

    @t.needs_curves
    def test_no_failure_ends_with_the_code_of_an_answer(self):
        """1 and 3 are answers. A crash of gq, of the card part or of a judge ends with another code."""
        for want, env in ((5, {"CARD_ENDS_AT_ONCE": "1"}), (5, {"CARD_ENDS_AT_ONCE": "3"}), (5, {"CARD_LEAVES": "{", "CARD_ENDS_AT_ONCE": "0", "JUDGING_ENDS": "1"}), (4, {"CARD_LEAVES": "{", "CARD_ENDS_AT_ONCE": "0"})):
            r = self.call(self.out(), self.base.good, **env)
            self.assertEqual(r.returncode, want, (env, r.stdout, r.stderr))

    @t.needs_curves
    def test_a_program_of_another_revision_is_refused_before_the_card(self):
        built = self.base.repo / "target/release/particlesimulation"
        shutil.copy(self.base.program("other", revision="cd" * 20), built)
        try:
            out = self.out()
            r = self.call(out)
        finally:
            shutil.copy(self.base.good, built)
        self.assertEqual((r.returncode, "was built from" in r.stdout, "gpu.a2000" in self.log.read_text()), (4, True, False), r.stdout + r.stderr)
        self.assertEqual((out / "checkout.txt").read_text(), f"built {self.base.rev}\n")

    @t.needs_curves
    def test_the_whole(self):
        """Built, checked, run, judged. The card part ends with 137, as after its time limit: what was run is judged all the same."""
        out = self.out()
        r = self.call(out, CARD_ENDS="137")
        self.assertEqual(r.returncode, 137, r.stdout + r.stderr)
        log = [x[:40] for x in self.log.read_text().splitlines()]
        self.assertEqual([x.split()[0] for x in log], ["start", "end"] * 3)                   # one after the other: the card is free before the judging
        self.assertEqual([("gpu.a2000" in x) for x in log if x.startswith("start")], [False, True, False])
        self.assertEqual((out / "leases_at_the_start.txt").read_text(), "Leases: none active\n")
        self.assertIn(f"Program `{self.base.rev}`, built by the launcher from this revision", (out / "table.md").read_text())
        q = json.loads((out / "result.json").read_text())
        words = {c["case"]: c["word"] for c in q["cases"]}
        self.assertEqual((len(words), q["word"], words["film_roll"], words["blob_flight"], words["couette_050"], words["splash_4mm"]), (16, "yes", "yes", "no", "yes", "no"))      # made-up films run to their end
        self.assertEqual({c["case"]: c["options"] for c in q["cases"]}, {n: [k for k, v in f.expected(n).items() if v] for n in words})
        self.assertEqual(q["sorts"], {"splash_4mm": 1, "mixed_2mm": 1, "drain_n10": None, "emitter_n10": None})
        self.assertIsNone(q["rates"]["drain_n10"])                                            # the stand-in writes one picture
        self.assertEqual((q["rates"]["splash_4mm"], (out / "full/splash_4mm/slices.png").exists(), len(list((out / "full/splash_4mm/watch").glob("state_*.bin")))), (None, True, 30))
        self.assertTrue((out / "full/jet_032/record_states").is_dir())
        self.assertNotIn("options", json.loads((out / "control/run.json").read_text()))
        # The same run against a reference that gives the same figures: nothing changed. Then one figure that did.
        full, keep = json.loads((out / "full/result.json").read_text()), (self.folder / "reference.json").read_text()
        reference = {"cases": {c["case"]: f.entry(c) for c in full["cases"] if c["case"] not in ("wall_read", "blob_flight")}}
        answer = lambda: subprocess.run([sys.executable, str(self.folder / "full_set.py"), "judge", str(out)], capture_output=True, text=True)
        try:
            (self.folder / "reference.json").write_text(json.dumps(reference))
            r = answer()
            self.assertEqual((r.returncode, "does an answer of the small set change? no" in r.stdout), (0, True), r.stdout + r.stderr)
            self.assertIn("**Proposed next:** reach test and half maps become the only way", r.stdout)
            self.assertRegex(r.stdout, r"\*\*[0-9.]+ GPU-hours per simulated second of mixed oil\*\*")
            shutil.move(out / "control", out / "control_gone")
            r = answer()
            self.assertEqual((r.returncode, "no reference: missing the control run" in r.stdout), (3, True), r.stdout + r.stderr)
            shutil.move(out / "control_gone", out / "control")
            reference["cases"]["splash_4mm"]["values"]["torque_nm"] *= 1.06
            (self.folder / "reference.json").write_text(json.dumps(reference))
            self.assertEqual(answer().returncode, 1)
        finally:
            (self.folder / "reference.json").write_text(keep)
        r = self.call(out)
        self.assertEqual((r.returncode, "nothing is written over" in r.stdout), (2, True))


if __name__ == "__main__":
    unittest.main()
