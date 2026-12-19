#!/usr/bin/env python3
"""Tests of the small set without a card: MADE-UP records and saved states, and stand-ins for the program, nvidia-smi, gq and cargo.
LLM-built (R26/A57). usage: python3 test_small_set.py

The tests named Recorded read raw files of M1-108 and M1-109 in the data folder and are skipped, and say so, where it is absent."""
import contextlib, copy, datetime, io, json, math, os, pathlib, shutil, signal, struct, subprocess, sys, tempfile, time, unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import judges, run

DATA = pathlib.Path("/work/particlesimulation-data/validation/runs")
G, RHO, C0, LEVEL = 9.81, 885.0, 100.0, 0.080
REV = "a" * 40


# ---- a made-up program

def fnv(b):
    h = 0xCBF29CE484222325
    for x in b:
        h = (h ^ x) * 0x100000001B3 & 0xFFFFFFFFFFFFFFFF
    return h


def saved_state(case, step, t, pressure, elapsed=100.0):
    """A state of format 2 with 360 particles in the bath, complete enough for reorder_state.py."""
    at = [(x * 0.004 + 0.02, y * 0.004 + 0.012, z * 0.004 + 0.02) for x in range(12) for y in range(6) for z in range(5)]
    n = len(at)
    p = [pressure(k, at[k][1]) for k in range(n)]
    f8, u8, u4 = (lambda v: struct.pack(f"<IQ{len(v)}d", 8, len(v), *v)), (lambda v: struct.pack(f"<IQ{len(v)}Q", 8, len(v), *v)), (lambda v: struct.pack(f"<IQ{len(v)}I", 4, len(v), *v))
    no_end = copy.deepcopy(case)
    no_end["wcsph"].pop("end_time_s", None)
    for k, v in (("h_ratio", 1.5), ("wall_layers", 3)):
        no_end["wcsph"].setdefault(k, v)
    head = json.dumps({"case": no_end, "step": step, "time_s": t, "host_arrays": 3}).encode()
    b = b"PSSTATE\0" + struct.pack("<IQ", 2, len(head)) + head
    b += f8([0.0] * 6 + [elapsed] + [0.0] * 4) + f8([0.0] * (9 * (len(case["bodies"]) + 1) + n)) + f8([0.0])
    b += b"".join(f8([q[i] for q in at]) for i in range(3)) + f8([0.0] * n) * 3 + f8([RHO + q / C0**2 for q in p])
    b += u4([0] * n) + f8([0.0]) + u4([0]) + u4([0xFFFFFFFF, 0]) + f8([0.0]) + u8(range(n)) + u8([0] * 8) + u8([0] * 16) + u4([0] * n) + u8([0]) + f8([])
    return b + struct.pack("<Q", fnv(b))


GOOD = {"rest_4mm": {"scatter": 47.0, "psps": 4.0e6}, "ring_2mm": {"D": 0.91, "psps": 3.6e6}, "splash_4mm": {"scatter": 65.0, "torque": 0.145, "spread": 0.005, "put_back": 35, "psps": 3.6e6},
        "mixed_2mm": {"torque": 0.12, "runaways": 1, "psps": 1.2e6}, "fresh_2mm": {"torque": 0.1, "psps": 3.8e6}}


def program(argv, cfg):
    """What the release program does with these cases, as far as run.py can see it."""
    case_path = pathlib.Path(argv[1])
    opt = {a: argv[k + 1] for k, a in enumerate(argv) if a.startswith("--") and a not in ("--init-only", "--allow-other-revision") and k + 1 < len(argv)}
    name, (block, case) = case_path.stem, next(iter(json.loads(case_path.read_text()).items()))
    q = {**GOOD[name], **cfg.get(name, {})}
    c = run.load_set()["cases"][name]
    n, steps, revision = q.get("particles", c["particles"]), q.get("steps", c["steps"]), cfg.get("revision", REV)
    if "--init-only" in argv:
        print(json.dumps({"code_revision": revision, "scene": {"fluid_particles": n}}))
        return 0
    if q.get("mode") == "refuse":
        print("error: scene: this option is refused")
        return 1
    print(f"{block}: {n} fluid + 0 wall particles, dt = 1e-5 s, {steps} steps to t = 1 s", flush=True)
    if q.get("mode") == "stop":
        print("error: a speed is not finite")
        return 1
    if q.get("mode") == "hang":
        time.sleep(60)
    out = pathlib.Path(opt["--out"])

    def until(ready):
        """A real run lasts 30 s or more and saves seconds apart; this one waits for the logs and the hard links instead, at most 20 s."""
        end = time.time() + 20
        while cfg.get("live") and not ready() and time.time() < end:
            time.sleep(0.01)

    until(lambda: all(p.exists() and p.stat().st_size for p in (out.with_name("smi.csv"), out.with_name("apps.csv"))))
    perf = {"neighbour_pool": {"max_demand_all_builds": 9, "longest_list": 5, "entries": 10}}
    device = {"name": q.get("device", "NVIDIA RTX A2000 12GB"), "pci_bus_id": "card 2", "ordinal": 0}
    rec = {"case_path": str(case_path), "case": case, "code_revision": revision, "unix_time_s": int(time.time()), "device": device}
    loop = n * steps / q["psps"]
    if block == "couette":
        exact = judges.m109().exact_ring_startup(case["r_inner_m"], case["r_outer_m"], 0.014)
        push = -q["D"] * exact / 0.014
        perf |= {"wall_time_s": loop, "particle_steps_per_second": q["psps"], "stages": {"rates": {"kind": "gpu (made up)", "total_s_estimate": 0.5 * loop}, "guard_readback": {"kind": "host", "total_s": loop},
                                                                                              "io": {"kind": "host", "total_s": 0.1 * loop}}}
        rec["couette"] = {"steps": steps, "fluid_particles": n, "final_fluid_inside_gap": n - q.get("lost", 0), "history": [[k * 1e-3, 1.0, push, 0.0] for k in range(1, 29)], "wall_time_s": loop,
                          "wall_map": {"deepest_oil_in_a_wall_spacings": q.get("deepest", -0.3), "bytes": 5}, "wall_map_guard": {"uses": 0}, "performance": perf, "device_memory": {"peak_used_bytes": 34 << 20}}
        out.write_text(json.dumps(rec))
        print("error: Couette acceptance not met (record written)")
        return 1
    first, before, resumes = 0, 0.0, []
    if "--resume" in opt:
        head, _ = judges.read_saved(pathlib.Path(opt["--resume"]))
        _, before, _ = judges.order_test().state_head(pathlib.Path(opt["--resume"]))
        first = head["step"]
        resumes = [{"step": first, "time_s": head["time_s"], "stopped": {"unix_time_s": 1}}]
    if c.get("resume"):
        steps += first
    end = float(opt.get("--end-time", case["wcsph"]["end_time_s"]))
    dt = end / steps
    every = max(math.ceil(float(opt["--save-every"]) / dt - 1e-6), 1) if "--save-every" in opt else None
    s, spread = q.get("scatter", 1.0), q.get("spread", 0.01)

    def pressure(t):
        if t < 0.06:
            return lambda k, y: RHO * G * max(0.0, LEVEL - y) + (s if k % 2 else -s)
        return lambda k, y: spread / 100 * RHO * C0**2 * (k % 2)

    written = [k for k in range(first + 1, steps) if every and (k + 1 == steps or k % every == 0)]
    for i, k in enumerate(written):
        path = out.with_name(f"record.state_{k:010d}.bin")
        path.with_suffix(".tmp").write_bytes(saved_state(case, k, k * dt, pressure(k * dt), elapsed=30.0))
        path.with_suffix(".tmp").rename(path)
        if cfg.get("live") and i >= 2:                                                       # as the real one: only the last two stay
            old = out.with_name(f"record.state_{written[i - 2]:010d}.bin")
            until(lambda: (out.parent / "states" / old.name).exists())
            old.unlink()
    if "--frames" in opt:
        pathlib.Path(opt["--frames"]).mkdir()
        (pathlib.Path(opt["--frames"]) / "frame_4.csv").write_text(q.get("frame", "# t_s=1\nid,x\n1,0.5\n"))
    saving = q.get("saving", 0.1)
    perf |= {"elapsed_s": before + loop + saving * len(written), "peak_device_memory_mib": q.get("memory", 194.0)}
    if "wall_time" in q:                                                                     # the newer field of assignment A55
        perf |= {"wall_time_s": q["wall_time"], "particle_steps_per_second": 1.0}
    ledger = {"excluded": q.get("runaways", 0), "steps_not_closing": 0}
    rec["scene"] = {"steps": steps, "end_time_s": end, "initial_state": {"fluid_particles": n}, "performance": perf, "acceptance": {"pass": q.get("accept", True)}, "resumes": resumes,
                    "saved_states": {"written": len(written), "seconds_per_save_mean": saving, "kept": []}, "final_state_fnv1a64": q.get("hash", "same"), "wall_map": {"bytes": 956000000},
                    "wall_map_guard": {"uses": 7, "share_of_liquid_per_step": 1e-6, "liquid_particles_ever_put_back": q.get("put_back", 0), "totals": [{"uses": q.get("housing_uses", 0)}, {"uses": 7}]},
                    "body_loads": {"bodies": [{"label": case["bodies"][0]["label"], "series": [[k * dt, [0, 0, 0], -q.get("torque", 0.0), [0, 0, 0]] for k in range(first, steps, max((steps - first) // 60, 1))]}]}}
    if "circulation" in case:
        rec["scene"] |= {"steps_done": steps, "circulation": {"stopped": q.get("stopped"), "ledger": ledger, "ledger_closes_every_step": q.get("ledger_ok", True), "excluded_oil": {"each": []}}}
    out.write_text(json.dumps(rec))
    return 0 if q.get("accept", True) and not q.get("stopped") else 1


def smi_lines(t0, t1, clock=1100, card=2):
    stamp = lambda t: datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y/%m/%d %H:%M:%S.500")
    return "".join(f"{stamp(t)}, {card}, {clock}, 5701, 60.0, 72, 100\n" for t in range(int(t0), int(t1)))


class Set(unittest.TestCase):
    """In-process: folders as run_leg leaves them, then the judges."""

    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.TemporaryDirectory()
        cls.tmp = pathlib.Path(cls.t.name)
        cls.s = run.load_set()
        cls.paths = run.write_cases(cls.s, [n for n, c in cls.s["cases"].items() if "make" in c], cls.tmp / "cases")
        cls.state = cls.tmp / "state.bin"
        cls.state.write_bytes(saved_state(json.loads(cls.paths["mixed_2mm"].read_text())["scene"], 439999, 2.9999931818, lambda k, y: 0.0))
        cls.count = 0

    @classmethod
    def tearDownClass(cls):
        cls.t.cleanup()

    def leg(self, name, d=None, cfg=None, pids=("77",), clock=1100, log_share=1.0, save="set", **q):
        """One leg with the made-up program, as run_leg would leave it."""
        type(self).count += 1
        d = d or self.tmp / f"{name}_{self.count}"
        d.mkdir(parents=True)
        (d / "states").mkdir()
        c = self.s["cases"][name]
        cmd = run.command(self.s, name, "P", self.paths[name], d, self.state if c.get("resume") else None, c.get("save_every_s") if save == "set" else save)
        with contextlib.redirect_stdout(io.StringIO()) as text:
            code = program(cmd[1:], {**(cfg or {}), name: q})
        for p in d.glob("record.state_*.bin"):
            os.link(p, d / "states" / p.name)
        now, rec = time.time(), d / "record.json"
        (d / "run.log").write_text(text.getvalue())
        (d / "apps.csv").write_text("".join(f"2026/12/20 07:00:00.1, {p}\n" for p in pids))
        (d / "smi.csv").write_text(smi_lines(now - 400 * log_share, now + 5, clock))
        (d / "leg.json").write_text(json.dumps({"case": name, "exit": code, "timed_out": q.get("mode") == "late", "card": "2", "state": str(self.state) if c.get("resume") else None,
                                                "started": now - 400, "ended": now, "record_written": rec.stat().st_mtime if rec.exists() else None, "loggers_ran": True}))
        return d

    def case(self, name, accepted=None, **q):
        return run.judge_case(self.s, name, self.leg(name, **q), accepted)

    def test_every_word(self):
        below, last = {"below": 1.0}, {"last": 1.2, "scatter": 0.1}
        for args, want in (((below, 0.9), "passes"), ((below, 1.0), "fails, new"), ((below, 1.1, 0.9), "fails, new"), ((below, 1.1, 1.2), "fails, new"),
                           ((below, 1.2, None, last), "fails, known"), ((below, 1.29, None, last), "fails, known"), ((below, 1.31, None, last), "fails, known and worse"),
                           ((below, 0.9, None, last), "passes, was failing"), ((below, 0.9, 1.1), "passes, was failing"), ((below, None), "cannot be told"), ((below, math.nan), "cannot be told"),
                           (({"range": [0.6, 0.63]}, 0.5, None, {"last": 0.72, "scatter": 0.0}), "fails, known and worse"), (({"range": [0.6, 0.63]}, 0.7, None, {"last": 0.72, "scatter": 0.0}), "fails, known"),
                           (({"of_accepted": 0.02}, 1.0), "cannot be told"), (({"of_accepted": 0.02}, 1.019, 1.0), "passes"), (({"of_accepted": 0.02}, 1.021, 1.0), "fails, new"),
                           (({"equals": True}, False), "fails, new"), (({"at_most": 0}, 0), "passes")):
            self.assertEqual(run.word(*args), want, args)
        self.assertEqual(run.worst(["passes", "fails, known", "cannot be told"]), "cannot be told")

    def test_each_figure_inside_and_outside_its_limit(self):
        for name, check, good, bad in (("rest_4mm", "sump_scatter_pa", {"scatter": 99.0}, {"scatter": 101.0}), ("rest_4mm", "housing_guard_uses", {}, {"housing_uses": 1}), ("rest_4mm", "program_checks", {}, {"accept": False}),
                                       ("ring_2mm", "drag_D_14ms", {"D": 0.76}, {"D": 0.74}), ("ring_2mm", "drag_D_14ms", {"D": 1.24}, {"D": 1.26}), ("ring_2mm", "deepest_oil_in_wall_spacings", {"deepest": 0.5}, {"deepest": 0.51}),
                                       ("ring_2mm", "oil_inside_gap", {}, {"lost": 1}), ("splash_4mm", "sump_scatter_pa", {"scatter": 123.0}, {"scatter": 125.0}), ("splash_4mm", "runaways", {}, {"runaways": 1}),
                                       ("splash_4mm", "torque_nm", {"torque": 0.101}, {"torque": 0.099}), ("splash_4mm", "torque_nm", {"torque": 0.199}, {"torque": 0.201}), ("splash_4mm", "late_bath_spread_pct", {"spread": 0.49}, {"spread": 0.51}),
                                       ("splash_4mm", "put_back_pct", {"put_back": 66}, {"put_back": 67}), ("splash_4mm", "ledger_closes", {}, {"ledger_ok": False}), ("splash_4mm", "program_checks", {}, {"accept": False}),
                                       ("mixed_2mm", "runaways", {"runaways": 1}, {"runaways": 2}), ("mixed_2mm", "ledger_closes", {}, {"ledger_ok": False}), ("mixed_2mm", "program_checks", {}, {"accept": False})):
            for q, want in ((good, "passes"), (bad, "fails, new")):
                r = self.case(name, **q)
                self.assertEqual({k: v["word"] for k, v in r["checks"].items() if k == check}, {check: want}, (name, q, r["why"]))
                others = {v["word"] for k, v in r["checks"].items() if k != check and not (name == "mixed_2mm" and k == "torque_nm")}
                self.assertLessEqual(others, {"passes"}, (name, check, q))

    def test_figures_are_the_ones_put_in(self):
        v = {k: q["value"] for k, q in self.case("splash_4mm")["checks"].items()}
        self.assertEqual((v["sump_scatter_pa"], v["torque_nm"], v["late_bath_spread_pct"], v["put_back_pct"], v["runaways"]), (65.0, 0.145, 0.005, round(3500 / 41510, 4), 0))
        self.assertAlmostEqual(self.case("ring_2mm")["checks"]["drag_D_14ms"]["value"], 0.91, 4)

    def test_mixed_torque_needs_the_accepted_record(self):
        q = self.case("mixed_2mm")["checks"]["torque_nm"]
        self.assertEqual((q["value"], q["word"], q["why"]), (0.12, "cannot be told", "no accepted record yet"))
        accepted = lambda v: {"cases": {"mixed_2mm": {"values": {"torque_nm": v}, "psps": 1.0e6}}}
        r = self.case("mixed_2mm", accepted(0.1185))
        self.assertEqual((r["checks"]["torque_nm"]["word"], r["word"], round(r["speed_against_accepted"], 6)), ("passes", "passes", 1.2))
        self.assertEqual(self.case("mixed_2mm", accepted(0.117))["checks"]["torque_nm"]["word"], "fails, new")

    def test_missing_stopped_refused(self):
        self.assertEqual(run.judge_case(self.s, "rest_4mm", self.tmp / "nothing", None)["word"], "missing")
        for q, want, why in (({"mode": "stop"}, "stopped", "not finite"), ({"mode": "late"}, "stopped", "time limit"), ({"stopped": "too much oil taken out"}, "stopped", "too much oil"), ({"steps": 10999}, "stopped", "10999 steps"),
                             ({"mode": "refuse"}, "refused", "option is refused"), ({"particles": 41511}, "refused", "41511 particles")):
            r = self.case("splash_4mm", **q)
            self.assertEqual(r["word"], want, q)
            self.assertIn(why, r["why"])
            self.assertEqual(r["checks"], {})

    def test_shared_card_never_passes(self):
        for q in ({"pids": ("77", "78")}, {"pids": ()}, {"device": "NVIDIA GeForce RTX 3090"}):
            r = self.case("ring_2mm", **q)
            self.assertEqual({v["word"] for v in r["checks"].values()}, {"cannot be told"}, q)
            self.assertIsNotNone(r["speed_unusable"])
        self.assertEqual(self.case("ring_2mm", pids=("77", "78"), D=0.5)["checks"]["drag_D_14ms"]["word"], "fails, new")

    def test_speed(self):
        v = run.read_leg(self.s, "splash_4mm", self.leg("splash_4mm", saving=2.0))["speed"]
        self.assertAlmostEqual(v["psps"] / 3.6e6, 1.0, 6)                                     # 30 saves of 2 s are not steps
        self.assertEqual((v["steps"], v["loop_basis"], v["stages"], v["not_covered_s"]), (11000, "elapsed_s", {}, None))
        v = run.read_leg(self.s, "mixed_2mm", self.leg("mixed_2mm"))["speed"]
        self.assertEqual(v["steps"], 400)                                                     # not the steps and the 100 s before the state
        self.assertAlmostEqual(v["psps"] / 1.2e6, 1.0, 6)
        v = run.read_leg(self.s, "splash_4mm", self.leg("splash_4mm", saving=0.0, wall_time=100.0))["speed"]
        self.assertEqual((v["loop_basis"], round(v["psps"])), ("wall_time_s", round(41510 * 11000 / 100)))
        v = run.read_leg(self.s, "ring_2mm", self.leg("ring_2mm"))["speed"]
        self.assertAlmostEqual(v["not_covered_s"], 0.4 * v["loop_s"], 6)                      # the wait for the card is not counted twice
        self.assertEqual(v["peak_memory_mib"], 34)

    def test_clock_log_missing(self):
        self.assertIn("clock log", run.speed_problem(self.s, run.read_leg(self.s, "ring_2mm", self.leg("ring_2mm", log_share=0.04))))
        self.assertIsNone(run.speed_problem(self.s, run.read_leg(self.s, "ring_2mm", self.leg("ring_2mm"))))

    def speed_case(self, name="ring_2mm", rates=(1.0, 1.0, 1.0, 1.0), clocks=(1100,) * 4, change=None):
        type(self).count += 1
        d = self.tmp / f"speed_{self.count}"
        for leg, r, c in zip(("A1", "B1", "A2", "B2"), rates, clocks):
            q = {"psps": GOOD[name]["psps"] * r, **((change or {}).get(leg[0], {}))}
            self.leg(name, d / leg, clock=c, save=1 if name != "ring_2mm" else None, **q)
        return run.judge_speed_case(self.s, name, d)

    def test_speed_ratio_and_noise(self):
        c = self.speed_case(rates=(1.0, 1.2, 1.01, 1.212), clocks=(1000, 1050, 1000, 1050))
        self.assertEqual((c["word"], c["why"]), ("told", []))
        self.assertAlmostEqual(c["ratio"], 1.2, 6)
        self.assertAlmostEqual(c["pairs"][0]["ratio_over_clock"], 1.2 / 1.05, 6)
        c = self.speed_case(rates=(1.0, 1.2, 1.03, 1.2))
        self.assertEqual(c["word"], "cannot be told")
        self.assertIn("two runs of A differ by 3.0 %", c["why"][0])
        self.assertEqual(self.speed_case(change={"B": {"mode": "stop"}})["word"], "cannot be told")

    def test_speed_mode_saves_only_before_the_last_step(self):
        """The rule of saved_state.rs: step k is saved if it is the last but one, or a multiple of the interval counted from t = 0."""
        for n, d, _, start, save in run.plan(self.s, "speed", {"binary": "B", "against": "A"}, pathlib.Path("out"), self.state):
            if save is None:
                continue
            c = self.s["cases"][n]
            first = judges.read_saved(self.state)[0]["step"] if start else 0
            steps, end = first + c["steps"], c.get("end_time_s") or json.loads(self.paths[n].read_text())["scene"]["wcsph"]["end_time_s"]
            every = math.ceil(save / (end / steps) - 1e-6)
            self.assertEqual([k for k in range(first + 1, steps) if k + 1 == steps or k % every == 0], [steps - 1], d)

    def test_speed_rule(self):
        case = lambda r, word="told", n="x": {"case": n, "word": word, "why": ["noise"], "ratio": r, "pairs": [{"ratio": r}, {"ratio": r}]}
        for rates, same, want in (((1.05, 0.98), False, "kept"), ((1.049, 1.0), False, "not kept: no case"), ((1.5, 0.97), False, "not kept: a case lost"), ((1.01, 0.99), True, "the measurement passes"), ((1.03, 1.0), True, "the measurement fails")):
            self.assertTrue(run.speed_verdict(self.s, [case(r) for r in rates], same)[0].startswith(want), rates)
        self.assertEqual(run.speed_verdict(self.s, [case(1.5), case(1.0, "cannot be told")], False)[0], "cannot be told")

    def test_exact_parity(self):
        alike = {"B": {"memory": 99.0, "saving": 0.2}}
        c = self.speed_case("splash_4mm", rates=(1.0, 1.1, 1.0, 1.1), change=alike)
        self.assertEqual(c["same"], {"A1-A2": [], "B1-B2": [], "A1-B1": []})                  # time, memory, path: not a difference
        for change, want in (({"frame": "# t_s=1\nid,x\n1,0.6\n"}, "frames/frame_4.csv"), ({"hash": "other"}, "/scene/final_state_fnv1a64"), ({"torque": math.nextafter(0.145, 1)}, "/scene/body_loads/bodies/0/series/0/2")):
            self.assertIn(want, self.speed_case("splash_4mm", change={"B": change})["same"]["A1-B1"])
        a = {"code_revision": "x", "scene": {"v": [1.0, 2], "performance": {"elapsed_s": 1}}}
        self.assertEqual(run.differences(run.comparable(a), run.comparable({"code_revision": "y", "scene": {"v": [1.0, 2], "performance": {"elapsed_s": 2}}})), [])
        self.assertEqual(run.differences(run.comparable(a), run.comparable({"scene": {"v": [1.0, 3], "performance": {}, "new": 1}})), ["/scene/new", "/scene/v/1"])

    def test_parity_within_tolerance(self):
        for q, name, figure, want in (({"torque": 0.1478}, "splash_4mm", "torque_nm", True), ({"torque": 0.1482}, "splash_4mm", "torque_nm", False), ({"put_back": 76}, "splash_4mm", "put_back_pct", True),
                                      ({"put_back": 77}, "splash_4mm", "put_back_pct", False), ({"torque": 0.1223}, "mixed_2mm", "torque_nm", True), ({"torque": 0.1225}, "mixed_2mm", "torque_nm", False)):
            self.assertIs(self.speed_case(name, change={"B": q})["tolerance"][figure]["inside"], want, q)
        self.assertIsNone(run.tolerance({"relative": 0.02}, None, 1.0)["inside"])
        c = self.speed_case("splash_4mm")["checks"]["sump_scatter_pa"]
        self.assertEqual((c["new"], c["word"]), (None, "cannot be told"))                     # no saved states in speed mode

    def test_known_failures_are_checked(self):
        for change, why in ((lambda k: k.update(limit={"below": 0.03}), "is not the limit"), (lambda k: k.update(last=0.01), "does not fail"), (lambda k: k.update(check="x"), "no such check")):
            s = json.loads(run.SET_FILE.read_text())
            change(s["known_failures"][0])
            keep, run.SET_FILE = run.SET_FILE, self.tmp / "other.json"
            run.SET_FILE.write_text(json.dumps(s))
            try:
                with self.assertRaisesRegex(run.Refused, why):
                    run.load_set()
            finally:
                run.SET_FILE = keep

    def test_wall_read(self):
        log = self.tmp / "wall.log"
        rows = lambda s, d, rev=REV, end="# exit 0": f"# revision {rev}\nrunning\n" + "".join(json.dumps({"worst_f32": v}) + "\n" for v in ([0.01, 0.02, 0, 0, 0.1, 0], [s, 0.04, 0, 0, d, 0])) + end + "\n"
        for text, want in ((rows(0.02364, 0.2311), "fails, known"), (rows(0.0237, 0.2311), "fails, known and worse"), (rows(0.019, 0.19), "passes, was failing"), (rows(0.02, 0.2, "b" * 40), "refused"),
                           (rows(0.02, 0.2, REV + "-dirty"), "refused"), (rows(0.02, 0.2, end="# exit 101"), "stopped")):
            log.write_text(text)
            self.assertEqual(run.judge_wall_read(self.s, log, REV, None)["word"], want, text[-40:])
        self.assertEqual(run.judge_wall_read(self.s, None, REV, None)["word"], "missing")

    def test_cases_carry_the_locked_scheme(self):
        scheme = run.scheme_of(self.s)
        for n, p in self.paths.items():
            c = self.s["cases"][n]
            w = json.loads(p.read_text())[c["block"]]["wcsph"]
            self.assertEqual({k: w[k] for k in scheme if w[k] != scheme[k]}, {k: v for k, v in c.get("own_options", {}).items() if k in scheme}, n)
            for k, v in c.get("own_options", {}).items():
                self.assertEqual(w[k], v)
        self.assertEqual([n for n, c in self.s["cases"].items() if c.get("own_options")], ["ring_2mm"])
        self.assertEqual(len(self.s["cases"]["ring_2mm"]["own_options"]), 3)


class Commands(unittest.TestCase):
    """The commands as a caller starts them, in a copy of this folder whose cases.json names a made-up state."""

    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.TemporaryDirectory()
        cls.tmp = t = pathlib.Path(cls.t.name).resolve()
        cls.repo, cls.bin = t / "repo", t / "bin"
        here = cls.repo / "validation/metrics/small_set"
        here.mkdir(parents=True)
        for p in HERE.glob("*.*"):
            if p.is_file():
                shutil.copy(p, here)
        for q in ("validation/runs", "cases", "scripts"):
            (cls.repo / q).symlink_to(judges.ROOT / q)
        s = json.loads((here / "cases.json").read_text())
        cls.state = t / "state.bin"
        paths = run.write_cases(s, ["mixed_2mm"], t / "cases")
        cls.state.write_bytes(saved_state(json.loads(paths["mixed_2mm"].read_text())["scene"], 439999, 2.9999931818, lambda k, y: 0.0))
        s["state"] |= {"sha256": run.sha256(cls.state), "path": str(cls.state)}
        for c in s["cases"].values():
            c["time_limit_s"] = 25
        (here / "cases.json").write_text(json.dumps(s))
        git = lambda *a: subprocess.run(["git", "-C", str(cls.repo), "-c", "user.name=t", "-c", "user.email=t", *a], check=True, capture_output=True, text=True).stdout.strip()
        git("init", "-q")
        git("add", "-A")
        git("commit", "-q", "-m", "x")
        cls.rev, cls.script, cls.queue = git("rev-parse", "HEAD"), here / "run.py", here / "queue_first_run.sh"
        cls.bin.mkdir()
        cls.tool("nvidia-smi", f"""
import os, sys, time
a = " ".join(sys.argv)
if "--query-gpu=name" in a: print(os.environ.get("SMI_NAME", "NVIDIA RTX A2000 12GB"))
elif "--query-compute-apps=pid" in a: print(os.environ.get("SMI_BUSY", ""))
else:
    from test_small_set import smi_lines
    time.sleep(float(os.environ.get("SMI_DELAY", 0)))
    print("2026/12/20 07:00:00.1, 77" if "compute-apps" in a else smi_lines(time.time() - 400, time.time() + 60), end="\\n", flush=True)
    time.sleep(600)
""")
        cls.tool("gq", """
import os, sys
open(os.environ["GQ_LOG"], "a").write(" ".join(sys.argv[1:]) + "\\n")
cmd = sys.argv[sys.argv.index("--") + 1:]
if "gpu.a2000" in sys.argv and not os.environ.get("NO_LEASE"): os.environ.update(GQ_LEASE="t", CUDA_VISIBLE_DEVICES="2")
os.execvp(cmd[0], cmd)
""")
        cls.tool("cargo", """
import json
for v in ([0.02364, 0.04, 0, 0, 0.1, 0], [0.02, 0.04, 0, 0, 0.2311, 0]): print(json.dumps({"worst_f32": v}))
""")
        cls.good = cls.program("good")

    @classmethod
    def tearDownClass(cls):
        cls.t.cleanup()

    @classmethod
    def tool(cls, name, text):
        p = cls.bin / name
        p.write_text(f"#!{sys.executable}\nimport sys\nsys.path.insert(0, {str(cls.script.parent)!r})\n{text}")
        p.chmod(0o755)
        return p

    @classmethod
    def program(cls, name, **cfg):
        return cls.tool(f"program_{name}", f"import test_small_set as t\nsys.exit(t.program(sys.argv[1:], {dict(live=True, revision=cls.rev) | cfg!r}))\n")

    def call(self, *a, tool=None, lease=True, **env):
        e = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}", "GQ_LOG": str(self.tmp / "gq.log"), "SMALL_SET_GQ": str(self.bin / "gq"), **env}
        for k in ("GQ_LEASE", "CUDA_VISIBLE_DEVICES"):
            e.pop(k, None)
        if lease:
            e |= {"GQ_LEASE": "t", "CUDA_VISIBLE_DEVICES": "2", **env}
        return subprocess.run([*(tool or [sys.executable, str(self.script)]), *map(str, a)], env=e, capture_output=True, text=True, timeout=400)

    def out(self):
        return pathlib.Path(tempfile.mkdtemp(dir=self.tmp)) / "out"

    def test_refusals(self):
        quick = lambda out, **q: self.call("quick", "--binary", q.pop("binary", self.good), "--out", out, *q.pop("more", ()), **q)
        other = self.tmp / "other_state.bin"
        other.write_bytes(self.state.read_bytes() + b"x")
        there = self.out()
        there.mkdir()
        for code, why, q in ((7, "no gq lease", {"lease": False}), (7, "exactly one card", {"CUDA_VISIBLE_DEVICES": "2,4"}), (7, "exactly one card", {"CUDA_VISIBLE_DEVICES": ""}), (7, "not an NVIDIA RTX A2000", {"SMI_NAME": "NVIDIA GeForce RTX 3090"}),
                             (7, "another process", {"SMI_BUSY": "4711"}), (4, "uncommitted changes", {"binary": self.program("dirty", revision=self.rev + "-dirty")}), (4, "the set takes only", {"more": ("--state", other)}),
                             (4, "no state at", {"more": ("--state", self.tmp / "none.bin")}), (4, "is no program", {"binary": self.tmp / "none"}), (4, "the set says 41510", {"binary": self.program("other", splash_4mm={"particles": 5})})):
            r = quick(self.out(), **q)
            self.assertEqual(r.returncode, code, (why, r.stderr))
            self.assertIn(why, r.stderr)
        r = quick(there)
        self.assertEqual((r.returncode, "exists" in r.stderr), (2, True))
        r = quick(self.repo / "out")
        self.assertEqual((r.returncode, "outside git" in r.stderr), (2, True))
        r = self.call("full")
        self.assertEqual((r.returncode, "not built yet" in r.stderr and "couette_050" in r.stderr), (2, True))

    def test_another_scheme_is_refused(self):
        p = self.script.parent / "cases.json"
        keep = p.read_text()
        s = json.loads(keep)
        s["scheme"]["sha256"] = "0" * 64
        p.write_text(json.dumps(s))
        try:
            r = self.call("check", "--binary", self.good)
        finally:
            p.write_text(keep)
        self.assertEqual((r.returncode, "not the locked scheme" in r.stderr), (4, True))

    def test_dry_run_prints_and_writes_nothing(self):
        out = self.out()
        for a, runs in ((("quick",), 4), (("speed", "--against", "OLD"), 16), (("drift", "--quick", out.parent / "q"), 2)):
            r = self.call(*a, "--binary", "BIN", "--out", out, "--dry-run", lease=False)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.count("record.json"), runs)
        self.assertFalse(out.exists())
        r = self.call("--dry-run", out, self.good, tool=["bash", str(self.queue)], lease=False)
        self.assertEqual((r.returncode, out.exists()), (0, False), r.stderr)
        self.assertEqual(r.stdout.count("gpu.a2000"), 1)
        self.assertEqual(r.stdout.count("record.json"), 4 + 4 + 2 + 16)

    def test_stopped_run_does_not_stop_the_others(self):
        out = self.out()
        r = self.call("quick", "--binary", self.program("broken", rest_4mm={"mode": "stop"}, splash_4mm={"torque": 0.3}), "--out", out)
        self.assertEqual(r.returncode, 1, r.stderr)
        q = {c["case"]: c["word"] for c in json.loads((out / "result.json").read_text())["cases"]}
        self.assertEqual(q, {"rest_4mm": "stopped", "ring_2mm": "passes", "splash_4mm": "fails, new", "mixed_2mm": "cannot be told", "wall_read": "fails, known"})
        self.assertFalse((out / "accepted_candidate.json").exists())
        self.assertIn("There is no accepted record yet", r.stdout)

    def test_ending_the_command_ends_the_program(self):
        out, mark = self.out(), self.tmp / "pid"
        p = self.tool("program_hang", f"import os, test_small_set as t\n'--init-only' in sys.argv or open({str(mark)!r}, 'w').write(str(os.getpid()))\nsys.exit(t.program(sys.argv[1:], {dict(revision=self.rev, rest_4mm=dict(mode='hang'))!r}))\n")
        e = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}", "GQ_LEASE": "t", "CUDA_VISIBLE_DEVICES": "2"}
        q = subprocess.Popen([sys.executable, str(self.script), "quick", "--binary", str(p), "--out", str(out)], env=e, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        until = time.time() + 60
        while not (mark.exists() and mark.read_text()) and time.time() < until:
            time.sleep(0.05)
        q.send_signal(signal.SIGTERM)
        self.assertEqual(q.wait(30), 143)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(mark.read_text()), 0)

    def test_launcher(self):
        """Everything the coordinator starts, with stand-ins: one lease on a card, all tables, the program against itself."""
        out = self.out()
        r = self.call(out, self.good, tool=["bash", str(self.queue)], lease=False)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)                               # 1: the mixed torque has no accepted record yet
        self.assertEqual((self.tmp / "gq.log").read_text().count("gpu.a2000"), 1)
        result = lambda n: json.loads((out / n / "result.json").read_text())
        for n in ("quick1", "quick2"):
            self.assertEqual({c["case"]: c["word"] for c in result(n)["cases"]}, {"rest_4mm": "passes", "ring_2mm": "passes", "splash_4mm": "passes", "mixed_2mm": "cannot be told", "wall_read": "fails, known"})
            self.assertTrue((out / n / "splash_4mm/slices.png").exists())
            self.assertEqual(len(list((out / n / "splash_4mm/watch").glob("state_*.bin"))), 30)          # every saved state was kept in time
            self.assertEqual(len(list((out / n / "splash_4mm/states").glob("*.bin"))), 1)
            self.assertEqual(json.loads((out / n / "accepted_candidate.json").read_text())["revision"], self.rev)
        self.assertEqual(result("drift")["verdict"], "every drift lies inside its tolerance")
        v = result("speed_self")
        self.assertEqual((v["speed"], v["parity_within_tolerance"], set(v["parity_exact"].values())), ("the measurement passes its own test", "inside", {"identical"}), v["why"])
        self.assertIn("apart from times", r.stdout)
        r = self.call(out, self.good, tool=["bash", str(self.queue)], lease=False)
        self.assertEqual((r.returncode, "nothing is written over" in r.stdout), (2, True))
        r = self.call(self.out(), self.good, tool=["bash", str(self.queue)], lease=False, NO_LEASE="1")
        self.assertEqual(r.returncode, 7, r.stdout)


@unittest.skipUnless(DATA.is_dir(), f"the data folder {DATA} is absent: the judges are not compared with the recorded figures")
class Recorded(unittest.TestCase):
    def test_splash_of_m1_109(self):
        d = DATA / "M1-109/splash_4mm_rel002_100"
        r = judges.m109().analyse_stage1_4mm(d, "t", 100, 0.02)
        self.assertEqual([r[k] for k in ("sump_10_50ms_std_pa", "guard_ever_put_back_pct", "torque_nm", "bath_spread_last_pct", "excluded_runaways")], [65.34, 0.0843, 0.1447, 0.0049, 0])

    def test_ring_of_m1_109(self):
        self.assertEqual(judges.ring(DATA / "M1-109/ring_2mm_win/record.json", {})["drag_D_14ms"], 0.9075)

    def test_rest_of_m1_108(self):
        _, scatter, _, _ = judges.m109().sump_false_pressure_stats(DATA / "M1-108/still_4mm_rel010_20", t_lo=0.01, t_hi=0.05)
        self.assertEqual(round(scatter, 2), 47.05)

    def test_saved_state_becomes_the_watch_state(self):
        """Saved at step 10 999 by the program, against the watch file of step 11 000: one step of motion apart."""
        d = DATA / "M1-109/splash_4mm_rel002_100"
        with tempfile.TemporaryDirectory() as t:
            p = pathlib.Path(t) / "state_000.bin"
            judges.write_watch_state(d / "full.state_0000010999.bin", p)
            (ta, a), (tb, b) = judges.m109().read_state(p), judges.m109().read_state(d / "state_030.bin")
        self.assertEqual(a.shape, b.shape)
        self.assertAlmostEqual(tb - ta, 0.15 / 11000, 9)
        self.assertLess(abs(a[:, :3] - b[:, :3]).max(), abs(a[:, 3:6]).max() * 0.15 / 11000 * 1.1)
        m = (a[:, 1] > 0.008) & (a[:, 1] < 0.052) & (a[:, 0] > 0.012) & (a[:, 0] < 0.250)
        self.assertLess(abs(a[m, 6].mean() - b[m, 6].mean()), 5.0)


if __name__ == "__main__":
    unittest.main()
