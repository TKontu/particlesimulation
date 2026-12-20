#!/usr/bin/env python3
"""Tests of the still-water series (M1-118): the rule, and the launcher with stand-ins for gq, cargo, git, nvidia-smi and the tool. No card, no network.
LLM-built (R26/A66), not expert-reviewed."""
import json, os, pathlib, subprocess, sys, tempfile, unittest

import still_water as s

HERE = pathlib.Path(__file__).resolve().parent
LAUNCHER = HERE / "queue_still_water.sh"
REV = "a" * 40

TOOL = f"""#!{sys.executable}
import json, os, pathlib, sys
import numpy as np
a, case = sys.argv[1:], json.loads(pathlib.Path(sys.argv[1]).read_text())
w, name = case["wcsph"], pathlib.Path(sys.argv[1]).stem
if a[1] == "--check":
    if name == os.environ.get("REFUSES"): sys.exit("wcsph: not accepted")
    print(json.dumps(dict(code_revision=os.environ.get("REV", "{REV}"), particles=int(os.environ.get("N", 16000)), steps=24653))); sys.exit()
print(name, os.environ["CUDA_VISIBLE_DEVICES"], a[2])
out, stops = pathlib.Path(a[1]), name == os.environ.get("STOPS")
v = (0.3 if w["wall_map_corner_exact_normal"] else 0.02) * (1 + 0.1 * int(a[2]))
if not stops:
    with open(out / "history.csv", "w") as f:
        print("t_s,fastest_m_s,particle,x_m,y_m,z_m,u_m_s,v_m_s,w_m_s,above_limit,rms_m_s", file=f)
        for t, u in ((0.5, 1.0), (1.0, 1.0), (1.2, v - 0.01), (1.5, v + 0.01)): print(t, u, 0, 0.001, 0.001, 0.001, u, 0, 0, 1, 0.001, sep=",", file=f)
    p = np.zeros((16000, 7), "<f4"); p[:, :3] = 0.025; p[0] = [0.001, 0.001, 0.001, v, 0, 0, 900]; p[1, 2], p[1, 3] = 0.099, 0.005
    (out / "state_0009.bin").write_bytes(np.array([16000, 1.5], "<f8").tobytes() + p.tobytes())
shown = dict(case, wcsph=dict((k, v) for k, v in w.items() if v not in (False, None)))
if name == os.environ.get("OTHER_CASE"): shown["wcsph"]["cfl"] = 0.5
(out / "result.json").write_text(json.dumps(dict(code_revision="{REV}", device="x", order_seed=int(a[2]), case=shown, steps=24653, steps_done=100 if stops else 24653, stopped="speed guard" if stops else None,
    fastest_at_end_m_s=v, inside_tank=16000, wall_map_guard=dict(uses=0), pressure_samples=[dict(relative_error=e, measured_pa=1.0) for e in (0.01, -0.02, 0.0)])))
sys.exit(1 if stops else 0)
"""


class Rule(unittest.TestCase):
    def rows(self, moving, **other):
        """Figures of all runs of a made-up liquid: `moving(options)` says whether it moves with that set of options taken from the locked scheme."""
        out = {}
        for name, (start, option, _) in s.RUNS.items():
            on = {o for o in s.OPTIONS if (start == "locked") != (o == option)}
            out[name] = {"status": "done", "mean_mm_s": 300.0 if moving(on) else 20.0}
        return out | other

    def word(self, moving, recorded=None, **other):
        a = s.answer(self.rows(moving, **other), recorded)
        return a["word"], a["options"]

    def test_one_option_is_named_only_with_both_directions(self):
        for o in ("corner push", "shift at walls", "density reset"):
            self.assertEqual(self.word(lambda on: o in on), ("one option", [o]))
        for o in ("density diffusion", "inward damping"):                                     # no run the other way round
            self.assertEqual(self.word(lambda on: o in on), ("cannot be told", [o]))

    def test_more_than_one(self):
        two = {"corner push", "density reset"}
        self.assertEqual(self.word(lambda on: two <= on), ("more than one", ["corner push", "density reset"]))
        self.assertEqual(self.word(lambda on: bool(two & on)), ("more than one", ["corner push", "density reset"]))
        self.assertEqual(self.word(lambda on: len(on) == 5), ("more than one", list(s.OPTIONS)))

    def test_cannot_be_told(self):
        corner, run = lambda on: "corner push" in on, lambda v: {"status": "done", "mean_mm_s": v}
        self.assertEqual(self.word(lambda on: True)[0], "cannot be told")                     # the two sets do not differ
        self.assertEqual(self.word(lambda on: len(on) > 1), ("cannot be told", []))           # no single option does it
        self.assertEqual(self.word(corner, locked_order_1=run(601.0))[0], "cannot be told")
        self.assertEqual(self.word(corner, locked_order_1=run(599.0))[0], "one option")
        self.assertEqual((self.word(corner, recorded=149.0)[0], self.word(corner, recorded=151.0)[0]), ("cannot be told", "one option"))
        for name in s.RUNS:
            self.assertEqual(self.word(corner, **{name: {"status": "stopped", "why": "x"}})[0], "cannot be told", name)

    def test_the_factor_of_four(self):
        corner, run = lambda on: "corner push" in on, lambda v: {"status": "done", "mean_mm_s": v}
        for name, acts, not_ in (("locked_without_corner_push", 74.9, 75.1), ("m1_099_with_corner_push", 80.1, 79.9)):
            self.assertEqual((self.word(corner, **{name: run(acts)})[0], self.word(corner, **{name: run(not_)})[0]), ("one option", "cannot be told"), name)


class Cases(unittest.TestCase):
    def test_each_run_changes_one_option(self):
        c = s.cases()
        self.assertEqual(len(c), 12)
        differ = lambda a, b: {k for k in {*c[a]["wcsph"], *c[b]["wcsph"]} if c[a]["wcsph"].get(k) != c[b]["wcsph"].get(k)}
        for name, (start, option, _) in s.RUNS.items():
            self.assertEqual(differ(name, start), set(s.OPTIONS[option][0]) if option else set(), name)
            self.assertEqual({**c[name], "wcsph": 0}, {**c["locked"], "wcsph": 0})
        self.assertEqual(differ("locked", "m1_099"), {k for v in {**s.OPTIONS, **s.NOT_RUN}.values() for k in v[0]})

    def test_m1_099_has_the_options_of_m1_099(self):
        """As its make_cases.py and the new order of steps give them; only the run controls are those of tank_h40."""
        old = json.loads((s.run.ROOT / "validation/runs/M1-080/cases/tank_map.json").read_text())
        old["wcsph"] |= {"riemann_dissipation_limiter": True, "particle_shifting": 2.0, "exact_wall_map": True, "shift_wall_tangent_symmetric": True, "wall_map_inward_damping": True, "density_rate_from_new_velocity": True}
        new = s.cases()["m1_099"]
        self.assertEqual({k: v for k, v in old.items() if k != "wcsph"}, {k: v for k, v in new.items() if k != "wcsph"})
        apart = {k: (old["wcsph"].get(k), new["wcsph"].get(k)) for k in {*old["wcsph"], *new["wcsph"]} if old["wcsph"].get(k) != new["wcsph"].get(k)}
        default = {k: v for k, v in apart.items() if not (v[0] is None and v[1] in (False, 0, 0.0, 1.0, None, "f64", "pair", "none"))}
        self.assertEqual(default, {}, "options that differ from M1-099 beyond defaults it leaves out")


class Launcher(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.tmp = pathlib.Path(self.t.name).resolve()
        self.bin, self.log, self.n = self.tmp / "bin", self.tmp / "gq.log", 0
        self.bin.mkdir()
        self.log.touch()
        self.tool = self.stand_in("tool", TOOL)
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

    def stand_in(self, name, text):
        p = self.bin / name
        p.write_text(text)
        p.chmod(0o755)
        return p

    def start(self, *a, **env):
        e = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}", "SMALL_SET_GQ": str(self.bin / "gq"), **env}
        return subprocess.run(["bash", str(LAUNCHER), *map(str, a)], env=e, capture_output=True, text=True, timeout=400)

    def out(self):
        self.n += 1
        return self.tmp / f"out{self.n}"

    def test_dry_run_prints_every_command_and_writes_nothing(self):
        out = self.out()
        r = self.start("--dry-run", out)
        self.assertEqual((r.returncode, out.exists(), self.log.read_text()), (0, False, ""), r.stderr)
        for text, n in (("cargo build --release --locked", 1), ("gq run -c gpu.a2000:1GB", 1), ("timeout -k 60 100m", 1), ("--check", 12), ("run.log 2>&1", 12), ("still_water.py judge", 1)):
            self.assertEqual(r.stdout.count(text), n, text)
        for name, (_, _, order) in s.RUNS.items():
            self.assertIn(f"{out}/program {out}/cases/{name}.json {out}/{name} {order} >", r.stdout)

    def test_whole_series(self):
        out = self.out()
        r = self.start(out, self.tool, GQ_CARD="4")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.log.read_text().count("gpu.a2000:1GB"), 1)
        q, table = json.loads((out / "result.json").read_text()), (out / "table.md").read_text()
        self.assertEqual((q["answer"]["word"], q["answer"]["options"], {x["status"] for x in q["runs"].values()}), ("one option", ["corner push"], {"done"}))
        self.assertEqual([round(q["runs"][n]["mean_mm_s"]) for n in (*s.LOCKED, s.OLD)], [300, 330, 360, 20])
        x = q["runs"]["locked"]
        self.assertEqual((round(x["largest_mm_s"]), x["samples"], x["worst_pressure_error_pct"], x["fastest_particle_is_in"]["corner"], x["zones"]["corner"]["above_limit"], round(x["top_three_layers"]["fastest_mm_s"])), (310, 2, 2.0, 2, 1, 5))
        self.assertIn("**Answer by RULES.md: one option**: corner push", table)
        self.assertEqual({pathlib.Path(p).name for p in q["slices"].values()}, {"slices.png"}, q["slices"])
        self.assertEqual((out / "locked_order_2/run.log").read_text().split(), ["locked_order_2", "4", "2"])
        self.assertEqual((self.start(out, self.tool).returncode, json.loads((out / "result.json").read_text())), (2, q))     # never over an earlier result

    def test_a_run_that_stops_or_is_another(self):
        for env, why in (({"STOPS": "m1_099"}, "m1_099: stopped: 100 of 24653 steps, exit 1: speed guard"), ({"OTHER_CASE": "locked"}, "another case")):
            out = self.out()
            r = self.start(out, self.tool, **env)
            self.assertEqual((r.returncode, why in r.stdout), (1, True), r.stdout + r.stderr)
            self.assertIn("Answer by RULES.md: cannot be told", (out / "table.md").read_text())

    def test_refusals(self):
        for env, why in (({"NO_LEASE": "1"}, "no gq lease"), ({"GQ_CARD": "0"}, "only GPU 2 or 4"), ({"GQ_CARD": "2,4"}, "only GPU 2 or 4"), ({"SMI_NAME": "NVIDIA GeForce RTX 3090"}, "not an NVIDIA RTX A2000")):
            out = self.out()
            r = self.start(out, self.tool, **env)
            self.assertEqual((r.returncode, why in (out / "card.log").read_text(), (out / "locked").exists()), (7, True, False), r.stdout + r.stderr)
        for env, why in (({"REFUSES": "locked_with_inward_damping"}, "refuses locked_with_inward_damping"), ({"REV": REV + "-dirty"}, "uncommitted changes"), ({"REV": "unknown"}, "no revision"), ({"N": "5"}, "5 particles")):
            r = self.start(self.out(), self.tool, **env)
            self.assertEqual((r.returncode, why in r.stderr), (4, True), r.stdout + r.stderr)
        leases = self.log.read_text().count("gpu.a2000")
        self.assertEqual(leases, 4)                                                           # none for a tool or case that is refused
        out = self.out()
        self.assertEqual(self.start(s.run.ROOT / "out_of_place", self.tool).returncode, 2)
        self.assertEqual((self.start(out, self.tmp / "none").returncode, self.start().returncode, self.start(out, GIT_SAYS=" M x").returncode), (4, 2, 4))
        self.assertEqual(self.start(out).returncode, 101)                                     # a build that fails
        self.assertEqual((out.exists(), self.log.read_text().count("gpu.a2000"), self.log.read_text().count("cargo build")), (False, leases, 1))


if __name__ == "__main__":
    unittest.main()
