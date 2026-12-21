#!/usr/bin/env python3
"""Host tests of reorder_state.py on the real 3.0 s state of base_2mm and, for a scene without circulation, on the first state of rest_edges_4mm_without
(M1-118, central_set). LLM-built (R26/A53, A80).

usage: python3 test_reorder_state.py       ORDER_TEST_STATE=<file>, REST_STATE=<file>: another copy of the same state. A missing state is an error, not a skip."""
import contextlib, hashlib, io, json, os, pathlib, struct, subprocess, sys, tempfile, unittest

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import reorder_state as r

RUN = pathlib.Path("/work/particlesimulation/.agent-runs/R26/M1-035-out")
REAL = pathlib.Path(os.environ.get("ORDER_TEST_STATE", RUN / "base_2mm.state_0000439999.bin"))
SHA = "d003dc9194e174e4f708683b40df479da46f65c2f9f020ffdba92bf3918b789a"
REST_RUN = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-118/central_set/run1")
REST = pathlib.Path(os.environ.get("REST_STATE", REST_RUN / "rest_edges_4mm_without/states/record.state_0000000245.bin"))
REST_SHA = "485bd6e3816aab4df6d5fbbdcf724c32b32ed1a92d665fc00f88b97bd867bd5d"
sha = lambda b: hashlib.sha256(b).hexdigest()


def tuples(s):
    """(id, position, velocity, density, flag, uses of the guard) of every slot, sorted by id. Written without the tool's own list of arrays."""
    t = np.column_stack([s.a[q].astype("<u8") for q in ("ids", "x", "y", "z", "vx", "vy", "vz", "rho", "removed")] + [s.uses()])
    return t[np.argsort(t[:, 0])]


class Real(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = REAL.read_bytes()
        assert sha(cls.raw) == SHA, f"{REAL} is not the 3.0 s state"
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = pathlib.Path(cls.tmp.name)
        cls.files = {}
        for how, args in (("identity", ["--identity"]), ("cell", []), ("shuffle", ["--shuffle", "7"])):
            cls.files[how] = cls.dir / f"{how}.bin"
            with contextlib.redirect_stdout(io.StringIO()):
                assert r.main([str(REAL), str(cls.files[how]), *args]) == 0, how

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def old(self):
        return r.State(self.raw)

    def new(self, how):
        return r.State(self.files[how].read_bytes())

    def test_identity_gives_the_input_byte_for_byte(self):
        self.assertTrue(self.files["identity"].read_bytes() == self.raw)

    def test_the_files_are_those_of_the_tool_before_it_knew_scenes_without_circulation(self):
        """SHA-256 made with the tool at baabfdc, from the same state and seed."""
        self.assertEqual([sha(self.files[how].read_bytes())[:16] for how in ("cell", "shuffle")], ["f917953c64ed6eea", "90d1dcea27b049f8"])

    def test_order_then_inverse_gives_the_input_byte_for_byte(self):
        for how in ("cell", "shuffle"):
            src, s = r.order(self.old(), how, 7), self.new(how)
            self.assertFalse(b"".join(s.parts()) == self.raw)
            r.apply(s, np.argsort(src))
            self.assertTrue(b"".join(s.parts()) == self.raw, how)

    def test_every_particle_keeps_its_values(self):
        want = tuples(self.old())
        self.assertEqual(len(want), 344068)
        self.assertGreater(want[:, 9].max(), 0)                                              # the guard column is not empty
        for how in ("cell", "shuffle"):
            self.assertTrue(np.array_equal(tuples(self.new(how)), want), how)

    def test_free_stack_names_the_same_empty_slots(self):
        a = self.old()
        self.assertEqual(a.top, 1102)                                                        # ledger: 40414 drained - 39312 returned
        for how in ("cell", "shuffle"):
            b = self.new(how)
            ids = [s.a["ids"][s.a["free_stack"][:s.top]] for s in (a, b)]
            self.assertTrue(np.array_equal(*ids), how)
            self.assertTrue((b.a["removed"][b.a["free_stack"][:b.top]] == 1).all())
            self.assertTrue(r.parked_in_place(b))

    def test_header_ledger_counters_and_rows_are_unchanged(self):
        a = self.old()
        for how in ("cell", "shuffle"):
            b = self.new(how)
            self.assertTrue(a.head == b.head)
            for q in ("cnt", "led", "schedules", "excluded_rows", "max_u2", "non_finite", "last_umax", "first_over"):
                self.assertTrue(np.array_equal(a.a[q], b.a[q]), q)
            for k, (u, v) in enumerate(zip(a.host, b.host)):
                self.assertTrue(np.array_equal(u[:27], v[:27]) if k == 6 else np.array_equal(u, v), k)

    def test_cell_order_is_sorted_and_is_the_order_the_search_visits(self):
        a, b, c = self.old(), self.new("cell"), self.new("shuffle")
        live = lambda s: r.keys(s)[s.a["removed"] == 0]
        self.assertTrue((np.diff(live(b)) >= 0).all())
        self.assertFalse((np.diff(live(a)) >= 0).all())
        # Same particles in the same order inside every cell: the first neighbour lists, and so the first sums, are the same.
        self.assertTrue(np.array_equal(r.visited(a), r.visited(b)))
        self.assertTrue(np.array_equal(r.visited(b), b.a["ids"][b.a["removed"] == 0]))
        self.assertFalse(np.array_equal(r.visited(a), r.visited(c)))
        self.assertGreater(r.in_a_row(b), 0.9)
        self.assertLess(r.in_a_row(c), 0.01)

    def test_one_wrong_array_is_caught(self):
        s = self.old()
        want = r.fingerprint(s)
        r.apply(s, r.order(s))
        self.assertEqual(r.fingerprint(s), want)
        wrong = lambda: [k for k, v in r.fingerprint(s).items() if v != want[k]]
        for q in [*r.PER_SLOT, "free_stack"]:
            keep = s.a[q]
            s.a[q] = np.roll(keep, 1) if q != "free_stack" else np.concatenate([keep[1:s.top], keep[:1], keep[s.top:]])
            # Wrong ids put every other value on the wrong particle.
            self.assertTrue({*r.FLUID, "removed", "guard_uses"} <= set(wrong()) if q == "ids" else q in wrong(), q)
            s.a[q] = keep
        s.host[-2] = np.concatenate([s.host[-2][:27], np.roll(s.host[-2][27:], 1)])
        self.assertEqual(wrong(), ["guard_uses"])

    def test_the_tool_itself_refuses_a_wrong_array(self):
        right = r.apply

        def wrong(s, src):
            right(s, src)
            s.a["vy"] = np.roll(s.a["vy"], 1)
        r.apply, err = wrong, io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                self.assertEqual(r.main([str(REAL), str(self.dir / "wrong.bin")]), 1)
        finally:
            r.apply = right
        self.assertIn("['vy']", err.getvalue())
        self.assertFalse((self.dir / "wrong.bin").exists())

    def test_a_moved_slot_number_of_the_speed_record_is_renamed(self):
        s = self.old()
        slot = int(np.flatnonzero(s.a["removed"] == 0)[1000])
        s.a["first_over"] = np.array([slot, 439990], "<u4")
        pid, want, src = s.a["ids"][slot], r.fingerprint(s), r.order(s, "shuffle", 3)
        r.apply(s, src)
        self.assertNotEqual(s.a["first_over"][0], slot)
        self.assertEqual(s.a["ids"][s.a["first_over"][0]], pid)
        self.assertEqual(r.fingerprint(s), want)

    def test_damage_is_refused(self):
        for name, b in (("bit", self.raw[:9_000_000] + bytes([self.raw[9_000_000] ^ 1]) + self.raw[9_000_001:]), ("short", self.raw[:-1]), ("empty", b""),
                        ("format", self.raw[:8] + struct.pack("<I", 3) + self.raw[12:])):
            p, err = self.dir / f"{name}.bin", io.StringIO()
            p.write_bytes(b)
            with contextlib.redirect_stderr(err):
                self.assertEqual(r.main([str(p), str(self.dir / "never.bin")]), 1, name)
            self.assertIn("REFUSED", err.getvalue())
            self.assertFalse((self.dir / "never.bin").exists())

    def test_never_writes_over_a_file(self):
        p = self.dir / "copy.bin"
        p.write_bytes(self.raw)
        for out in (p, self.files["cell"]):
            before = sha(out.read_bytes())
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(r.main([str(p), str(out)]), 1)
            self.assertEqual(sha(out.read_bytes()), before)

    @unittest.skipUnless((RUN / "program").exists(), "the program of base_2mm is not here")
    def test_the_program_accepts_the_reordered_state(self):
        """With no card visible the program checks format, checksum, case, revision and end time, then stops for want of a card."""
        def told(state):
            p = subprocess.run([RUN / "program", "run", RUN / "cases/base_2mm.json", "--out", self.dir / "never.json", "--end-time", "3.013626", "--resume", state],
                               env={**os.environ, "CUDA_VISIBLE_DEVICES": "-1"}, capture_output=True, text=True, timeout=120)
            self.assertNotEqual(p.returncode, 0)
            return p.stdout + p.stderr
        for how in ("cell", "shuffle"):
            self.assertIn("CUDA_ERROR_NO_DEVICE", told(self.files[how]))
        b = self.dir / "flipped.bin"
        b.write_bytes(self.raw[:9_000_000] + bytes([self.raw[9_000_000] ^ 1]) + self.raw[9_000_001:])
        self.assertIn("damaged", told(b))


class NoCirculation(unittest.TestCase):
    """20 arrays: no ids, no free stack, no counters (saved_state.rs, visit)."""
    @classmethod
    def setUpClass(cls):
        cls.raw = REST.read_bytes()
        assert sha(cls.raw) == REST_SHA, f"{REST} is not the first state of the box at rest"
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.dir = pathlib.Path(cls.tmp.name)

    def tool(self, *a):
        with contextlib.redirect_stdout(io.StringIO()) as said, contextlib.redirect_stderr(io.StringIO()) as err:
            return r.main([str(REST), *map(str, a)]), said.getvalue(), err.getvalue()

    @staticmethod
    def rows(s):
        """Every particle with all its values, sorted: there is no id to sort by."""
        t = np.column_stack([s.a[q].astype("<u8") for q in ("x", "y", "z", "vx", "vy", "vz", "rho", "removed")] + [s.uses()])
        return t[np.lexsort(t.T)]

    def test_a_shuffle_changes_the_order_and_nothing_else(self):
        files = [self.dir / f"{k}.bin" for k in (1, 2)]
        for k, f in enumerate(files, 1):
            self.assertEqual(self.tool(f, "--shuffle", k)[0], 0)
        a, b, c = (r.State(v) for v in (self.raw, files[0].read_bytes(), files[1].read_bytes()))
        self.assertEqual((a.n, len(a.host) + len(a.a), a.pool), (46492, 20, False))
        self.assertEqual(len(np.unique(self.rows(a)[:, :3], axis=0)), a.n)                   # every particle can be told from the others
        for s in (b, c):
            self.assertEqual((s.head, len(b"".join(s.parts()))), (a.head, len(self.raw)))
            self.assertTrue(np.array_equal(self.rows(s), self.rows(a)))
            self.assertLess((s.a["x"] == a.a["x"]).mean(), 0.2)                              # many lie at the same x
            for q in ("max_u2", "non_finite", "first_over", "last_umax"):
                self.assertTrue(np.array_equal(s.a[q], a.a[q]), q)
            for k, (u, v) in enumerate(zip(a.host, s.host)):
                self.assertTrue(np.array_equal(u[:a.sums], v[:a.sums]) if k == len(a.host) - 2 else np.array_equal(u, v), k)
        self.assertFalse(np.array_equal(b.a["x"], c.a["x"]))
        r.apply(b, np.argsort(r.order(a, "shuffle", 1)))
        self.assertTrue(b"".join(b.parts()) == self.raw)

    def test_uses_of_the_guard_and_the_speed_record_go_with_their_particle(self):
        s = r.State(self.raw)
        s.host[-2] = np.concatenate([s.host[-2][:s.sums], np.arange(s.n, dtype="<u8")])      # made up: each particle its own number
        s.a["first_over"] = np.array([1000, 240], "<u4")
        rows, where, want = self.rows(s), [s.a[q][1000] for q in "xyz"], r.fingerprint(s)
        r.apply(s, r.order(s, "shuffle", 3))
        self.assertTrue(np.array_equal(self.rows(s), rows))
        at = s.a["first_over"][0]
        self.assertNotEqual(at, 1000)
        self.assertEqual([s.a[q][at] for q in "xyz"], where)
        self.assertEqual(r.fingerprint(s), want)
        for q in [*r.FLUID[:3], "rho"]:                                                      # one wrong array is caught
            keep, s.a[q] = s.a[q], np.roll(s.a[q], 1)
            self.assertEqual([k for k, v in r.fingerprint(s).items() if v != want[k]], [q])
            s.a[q] = keep

    def test_identity_gives_the_input_and_cell_order_is_refused(self):
        self.assertEqual(self.tool(self.dir / "same.bin", "--identity")[0], 0)
        self.assertTrue((self.dir / "same.bin").read_bytes() == self.raw)
        code, _, err = self.tool(self.dir / "cell.bin")
        self.assertEqual((code, "no cell order for a scene without circulation" in err, (self.dir / "cell.bin").exists()), (1, True, False), err)

    def test_the_case_decides_the_layout_and_not_the_number_of_arrays(self):
        def forged(change=lambda h: None, removed=0):
            s = r.State(self.raw)
            change(s.header)
            text = json.dumps(s.header).encode()
            s.head = s.head[:12] + struct.pack("<Q", len(text)) + text
            s.a["removed"] = np.concatenate([[removed], s.a["removed"][1:]]).astype("<u4")
            return b"".join(s.parts())
        r.State(forged())
        for b, why in ((forged(lambda h: h["case"].update(circulation={})), "20 arrays: a state of a scene with circulation and 8 host arrays has 26"),
                       (forged(lambda h: h.update(host_arrays=7)), "a scene without circulation and 7 host arrays has 19"), (forged(removed=1), "taken out")):
            with self.assertRaisesRegex(r.Refused, why):
                r.State(b)

    @unittest.skipUnless((REST_RUN / "program").exists(), "the program of central_set is not here")
    def test_the_program_accepts_the_shuffled_state(self):
        f = self.dir / "asked.bin"
        self.assertEqual(self.tool(f, "--shuffle", 1)[0], 0)
        p = subprocess.run([REST_RUN / "program", "run", REST_RUN / "cases/rest_edges_4mm_without.json", "--out", self.dir / "never.json", "--resume", f, "--allow-other-revision"],
                           env={**os.environ, "CUDA_VISIBLE_DEVICES": ""}, capture_output=True, text=True, timeout=120)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("CUDA_ERROR_NO_DEVICE", p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
