#!/usr/bin/env python3
"""Test of step_bounds.py on small made-up states with known answers. LLM-built (R26/A56). No private data, no GPU.

usage: python3 validation/runs/M1-115/step_bounds/test_step_bounds.py"""
import hashlib, pathlib, sys, tempfile, unittest

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import step_bounds as b

CASE = {"spacing_m": 0.002, "housing": {"size_m": [0.1, 0.06, 0.04]}, "wcsph": {"h_ratio": 1.5, "wall_layers": 3},
        "bodies": [{"label": "disk", "shape": {"cylinder": {"centre_m": [0.03, 0.03, 0.02], "radius_m": 0.01, "length_m": 0.01}}},
                   {"label": "tank", "shape": {"box": {"centre_m": [0.07, 0.03, 0.02], "size_m": [0.02, 0.06, 0.02]}}}],
        "circulation": {"window": {"body": "tank", "centre_m": [0.06, 0.03, 0.02], "normal": [1.0, 0.0, 0.0], "axis_u": [0.0, 1.0, 0.0], "half_extents_m": [0.01, 0.005]}}}
GRID = dict(origin=[0.0] * 3, cell=3.0, dims=[4, 4, 4])


def lattice(n):
    return np.stack(np.meshgrid(*[np.arange(n) + 0.5] * 3, indexing="ij"), -1).reshape(-1, 3)


class Pairs(unittest.TestCase):
    def test_counts_against_all_pairs(self):
        x = np.random.default_rng(1).uniform(0, 12, (900, 3))
        d = np.sqrt(((x[:, None] - x[None]) ** 2).sum(-1))
        got = b.count_pairs(x, [3.0, 3.2, 3.5])
        for k, r in enumerate((3.0, 3.2, 3.5)):
            self.assertTrue(np.array_equal(got[:, k], (d <= r).sum(1) - 1))

    def test_lattice_has_122_neighbours_at_three_spacings(self):
        x = lattice(9)
        centre = np.flatnonzero((x == 4.5).all(1))[0]
        self.assertEqual(b.count_pairs(x, [3.0, 3.1])[centre].tolist(), [122, 122])        # 92 inside and 30 exactly on the radius

    def test_steps_served(self):
        self.assertEqual(b.serves(0.1, 0.5), 3)       # moves of 0.1 and 0.2 are allowed, 0.3 is not
        self.assertEqual(b.serves(0.1, 0.2), 2)       # exactly half the skin is allowed
        self.assertEqual(b.serves(0.1, 0.1), 1)       # no reuse

    def test_a_pair_that_closes(self):
        x, v = np.array([[0.0, 0, 0], [3.3, 0, 0], [0, 9, 0]]), np.array([[0.05, 0, 0], [-0.05, 0, 0], [0, 0, 0]])
        t, late, seen = b.approach(x, v, 3.0, [0.2, 0.4], [3, 5], 5.0)
        self.assertAlmostEqual(t[0], 3.0)             # 0.3 to close at 0.1 per step
        self.assertEqual(t[1], seen)                  # with a skin of 0.4 the pair is in the list
        self.assertEqual(late.tolist(), [[0, 1], [0, 0]])

    def test_list_reuse_bound(self):
        r = b.reuse(0.10, 4, 1.2, 1.2)
        self.assertAlmostEqual(r["saved_at_most"], 0.075)
        self.assertAlmostEqual(r["gain_at_most"], 1.081)
        self.assertAlmostEqual(r["saved_with_dearer_build"], 0.07)
        self.assertAlmostEqual(r["pair_share_break_even"], 0.35)
        self.assertEqual(b.reuse(0.10, 1, 1.2, 1.2)["saved_at_most"], 0.0)

    def test_shift_is_zero_in_a_lattice_and_capped_beside_a_gap(self):
        x = lattice(9)
        c = b.cells(x, 3.0 * (1 + 1e-6))
        s = b._shift(x, np.ones(len(x)), np.ones(len(x)), *c, 1.5, 1.0, 2.0, 0.03)
        self.assertLess(s[np.flatnonzero((x == 4.5).all(1))[0]], 1e-12)
        x[np.flatnonzero((x == 4.5).all(1))[0]] += [0.3, 0, 0]
        s = b._shift(x, np.ones(len(x)), np.full(len(x), 100.0), *c, 1.5, 1.0, 2.0, 0.03)
        self.assertAlmostEqual(s.max(), 0.05)


class Walls(unittest.TestCase):
    def test_distances(self):
        housing, disk, tank = [f for _, f, _ in b.walls(CASE)]
        at = lambda f, *p: float(f(np.array([p]))[0])
        self.assertAlmostEqual(at(housing, 0.05, 0.03, 0.013), 0.013)
        self.assertAlmostEqual(at(disk, 0.044, 0.03, 0.028), 0.005)                         # 4 mm beside and 3 mm above the edge
        self.assertAlmostEqual(at(tank, 0.055, 0.015, 0.02), 0.005)
        self.assertAlmostEqual(at(tank, 0.058, 0.03, 0.02), np.hypot(0.002, 0.005))         # before the window: its nearer edge, not the opening
        self.assertAlmostEqual(at(tank, 0.067, 0.03, 0.02), 0.001)                          # in the window, 1 mm before its end 8 mm deep

    def test_shares(self):
        x = np.array([[0.045, 0.03, 0.02], [0.044, 0.03, 0.02], [0.02, 0.002, 0.02], [0.0233, 0.0233, 0.0315]])
        r, near = b.reach(x, CASE)
        self.assertEqual(near.tolist(), [1, 1, 1, 0])  # disc (5 mm), disc (4 mm), floor (2 mm), nothing (6.5 mm from the disc, 8.5 mm from the lid)
        self.assertEqual([round(r["bodies"][q]["within_reach"], 2) for q in ("housing", "disk", "tank")], [0.25, 0.5, 0.0])
        self.assertAlmostEqual(r["reads_skipped_by_reach_test_at_most"], 0.75)
        self.assertEqual(r["bodies"]["disk"]["within_reach_plus_one_map_cell"], 0.75)

    def test_work(self):
        w = b.map_work(3, 0.2)
        self.assertEqual(w["today"], dict(launches_per_step=15, map_reads_per_particle_step=15, state_bytes_read_before_any_test=420))
        self.assertEqual(w["one_launch_for_all_bodies_with_reach_test"]["launches_per_step"], 5)
        self.assertEqual(w["also_one_read_per_position"]["map_reads_per_particle_step"], 1.8)
        self.assertEqual(w["map_bytes_per_particle_step_today"], 3 * 8 * 4 * 35)


class Order(unittest.TestCase):
    def test_slots_of_a_frame(self):
        self.assertEqual(b.slots(np.array([0, 1, 12, 4, 10, 11, 8]), 10).tolist(), [0, 1, 2, 4, 5, 6, 8])
        self.assertEqual(b.slots(np.array([12, 3]), 10).tolist(), [0, 3])
        with self.assertRaises(b.Refused):
            b.slots(np.array([0, 5, 4]), 10)

    def test_sort_keeps_empty_slots_and_orders_the_rest(self):
        x = np.random.default_rng(3).permutation(lattice(9))
        x[[5, 77]] = np.nan
        src, live, key = b.slot_order(x, GRID)
        key = dict(zip(live.tolist(), key.tolist()))
        self.assertEqual(sorted(src.tolist()), list(range(len(x))))
        self.assertEqual(src[[5, 77]].tolist(), [5, 77])
        k = [key[s] for s in src.tolist() if s in key]
        self.assertEqual(k, sorted(k))

    def test_steps_to_leave(self):
        t = b.steps_to_leave(np.array([[1.0, 1.5, 1.5], [1.0, 1.5, 1.5], [1.0, 1.5, 1.5]]), np.array([[0.5, 0, 0], [-0.25, 0.1, 0], [0, 0, 0]]), GRID)
        self.assertEqual(t.tolist(), [4.0, 4.0, np.inf])


class Inputs(unittest.TestCase):
    def test_changed_file_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            name = b.LATE
            (pathlib.Path(d) / name).write_bytes(b"not the state")
            with self.assertRaises(b.Refused):
                b.read(d, name)
            self.assertEqual(b.read(d, name, hashlib.sha256(b"not the state").hexdigest()), b"not the state")

    def test_fzg_hours_are_those_of_the_cost_model(self):
        w, (slow, fast) = b.fzg_work(), b.fzg.load_measured_rates()
        for k, lo, hi in (("OP-11 at 1.0 mm", 30.31, 39.58), ("OP-03 at 1.0 mm", 3.99, 5.21), ("OP-10 at 1.5 mm", 3.99, 5.21)):       # README of M1-111
            self.assertAlmostEqual(b.hours(fast, 1, w[k]["particle_steps"]), lo, places=1)
            self.assertAlmostEqual(b.hours(slow, 1, w[k]["particle_steps"]), hi, places=1)


if __name__ == "__main__":
    unittest.main()
