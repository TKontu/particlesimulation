#!/usr/bin/env python3
"""Host tests of compare_stage_check.py on made-up records and of run_stage_check.sh with stand-ins for gq, cargo and the program. LLM-built."""
import contextlib
import copy
import io
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import compare_stage_check as c  # noqa: E402

NEW = ["density_reset", "fluid_rates", "map_rates", "integrate", "shift"]


def record(kind, head=True, steps=2000, seconds=10.0):
    stage = lambda ms, runs: {"kind": "gpu", "runs": runs, "timed_runs": runs // 50, "mean_ms_per_run": ms, "mean_ms_per_step": ms * runs / steps, "total_s_estimate": ms * runs / 1000, "fraction_of_wall": ms * runs / 1000 / seconds}
    p = {"neighbour_lists": {"entries": 5}, "neighbour_pool": {"entries": 5, "longest_list": 9}}
    if head or kind == "couette":
        p |= {"steps": steps, "wall_time_s": seconds, "particle_steps_per_second": 7.5e6, "timed_gpu_steps": 60, "gpu_stage_sum_s_estimate": 9.0, "method": "new" if head else "old"}
        p["stages"] = {"guard_readback": {"total_s": 8.0}, "io": {"total_s": 0.1}} | ({n: stage(1.0, 20 if n == "density_reset" else steps) for n in NEW} if head else {"rates": {"mean_ms_per_step": 3.0}})
    if head:
        p |= {"uncovered_fraction_of_wall": 0.1, "former_stages": {"rates": NEW[:3], "integration": NEW[3:]}}
    block = {"performance": p, "history": [[0.1, 1.25], [0.2, 2.5]], "torque": 0.1371}
    if kind == "couette":
        block |= {"wall_time_s": seconds, "device_memory": {"peak_used_bytes": 100, "method": "free"}}
    else:
        p |= {"elapsed_s": seconds, "steps_per_s": steps / seconds, "peak_device_memory_mib": 194.0}
        block |= {"circulation": {"particle_steps_per_s": 1e6, "ledger": {"drained": 3}}, "wall_map_guard": {"totals": [{"energy_j": 0.5}]}}
    return {"code_revision": "head" if head else "parent", "unix_time_s": 2 if head else 1, "particle_count": 1000, "device": {"pci_bus_id": "09"}, kind: block}


def put(r, path, value):
    r = copy.deepcopy(r)
    o = r
    for k in path[:-1]:
        o = o[k]
    o[path[-1]] = value
    return r


ENERGY = ("scene", "wall_map_guard", "totals", 0, "energy_j")


class Compare(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.out = pathlib.Path(t.name)
        (self.out / "gpu_tests.log").write_text("test gpu_one ... ok\ntest gpu::gpu_two ... ok\ntest result: ok. 5 passed; 0 failed; 0 ignored; 0 measured\n")
        for who in ("parent", "head", "parent_again"):
            self.write(f"ring_2mm/{who}", record("couette", who == "head", 4049))
            self.write(f"splash_4mm/{who}", record("scene", who == "head", 11000))
            for k in range(5):
                self.frame(who, k, f"x,y\n{k},1\n")
        for n in ("base_2mm_start", "base_2mm_late"):
            self.write(n, record("scene"))

    def write(self, run, r):
        (self.out / run).mkdir(parents=True, exist_ok=True)
        (self.out / run / "record.json").write_text(json.dumps(r))

    def frame(self, who, k, text):
        d = self.out / "splash_4mm" / who / "frames"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"frame_{k}.csv").write_text(text)

    def run_(self):
        with contextlib.redirect_stdout(io.StringIO()):
            code = c.main(self.out)
        return code, json.loads((self.out / "comparison.json").read_text()), json.loads((self.out / "profile.json").read_text())

    def test_equal_runs_pass_and_give_the_profile(self):
        code, r, p = self.run_()
        self.assertEqual((code, r["word"], r["errors"]), (0, "passed", []), r)
        self.assertEqual({k: v["word"] for k, v in r["parity"].items()}, {"ring_2mm": "identical", "splash_4mm": "identical"})
        s = r["parity"]["splash_4mm"]["head_against_parent"]
        self.assertEqual((s["csv_files_compared"], s["allowed_to_differ"]["revision"]), (5, ["code_revision"]))
        self.assertIn("scene.performance.steps", s["allowed_to_differ"]["time"])
        q = p["runs"]["base_2mm_late"]
        self.assertAlmostEqual(q["stages"]["density_reset"]["ms_per_step"], 0.01)
        self.assertAlmostEqual(q["former_stages_ms_per_step"]["rates"], 2.01)
        self.assertEqual((q["uncovered_fraction_of_wall"], q["steps"]), (0.1, 2000))

    def test_any_other_field_is_different(self):
        good = record("scene", True, 11000)
        for path, value in ((("scene", "torque"), 0.13710000000000003), (("scene", "history", 1, 1), 2.5000000000000004), (("scene", "performance", "neighbour_pool", "longest_list"), 10),
                            (("scene", "performance", "extra"), 1), (("device", "pci_bus_id"), "06"), (("scene", "circulation", "ledger", "drained"), 4), (ENERGY, 0.5000000000000001)):
            self.write("splash_4mm/head", put(good, path, value))
            code, r, _ = self.run_()
            self.assertEqual((code, r["parity"]["splash_4mm"]["word"]), (1, "different"), path)
            self.assertEqual(len(r["parity"]["splash_4mm"]["head_against_parent"]["different"]), 1, path)

    def test_a_frame_that_differs_or_is_missing(self):
        self.frame("head", 3, "x,y\n3,1.0\n")
        code, r, _ = self.run_()
        self.assertEqual((code, r["parity"]["splash_4mm"]["head_against_parent"]["different"]), (1, ["frames/frame_3.csv"]))
        (self.out / "splash_4mm/head/frames/frame_3.csv").unlink()
        code, r, _ = self.run_()
        self.assertEqual((code, r["word"]), (1, "not passed"))
        self.assertIn("5 expected", r["errors"][0])

    def test_only_what_the_parent_does_not_repeat_cannot_be_told(self):
        self.write("splash_4mm/head", put(record("scene", True, 11000), ENERGY, 0.5000000000000001))
        self.write("splash_4mm/parent_again", put(record("scene", False, 11000), ENERGY, 0.5000000000000002))
        code, r, _ = self.run_()
        self.assertEqual((code, r["parity"]["splash_4mm"]["word"]), (3, "cannot be told"))
        self.write("splash_4mm/head", put(put(record("scene", True, 11000), ENERGY, 0.5000000000000001), ("scene", "torque"), 0.2))
        self.assertEqual(self.run_()[0], 1)

    def test_failed_or_missing_parts_do_not_pass(self):
        log = (self.out / "gpu_tests.log").read_text()
        for text in (log.replace("0 failed", "1 failed"), "test result: ok. 5 passed; 0 failed; 0 ignored;\n", ""):
            (self.out / "gpu_tests.log").write_text(text)
            self.assertEqual(self.run_()[0], 1, text)
        (self.out / "gpu_tests.log").write_text(log)
        good = record("scene")
        for path, value in ((("scene", "performance", "steps"), 1999), (("scene", "performance", "stages", "shift", "total_s_estimate"), None), (("scene",), {})):
            self.write("base_2mm_late", put(good, path, value))
            code, r, _ = self.run_()
            self.assertEqual((code, len(r["errors"])), (1, 1), path)
        (self.out / "base_2mm_late/record.json").unlink()
        self.assertEqual(self.run_()[0], 1)


FAKE_GQ = """#!/bin/bash
echo "$*" >> "$FAKE/gq_args"
claim=$3; while [ "$1" != -- ]; do shift; done; shift
[ "$claim" != gpu.a2000 ] || { [ -z "$FAKE_LEASE" ] || export GQ_LEASE=$FAKE_LEASE; [ -z "$FAKE_CARD" ] || export CUDA_VISIBLE_DEVICES=$FAKE_CARD; }
exec "$@"
"""
FAKE_CARGO = """#!/bin/bash
echo "$(basename "$PWD") ${CUDA_VISIBLE_DEVICES:-no card} cargo $*" >> "$FAKE/order"
[ "$1" != build ] || { mkdir -p target/release; cp "$FAKE/program" target/release/particlesimulation; }
"""
FAKE_PROGRAM = """#!/bin/bash
echo "$(basename "${0%/target*}") $CUDA_VISIBLE_DEVICES $*" >> "$FAKE/order"
[ -f "$FAKE/fail" ] && { echo broken; exit 9; }
[ -f "$FAKE/hang" ] && { sleep 300 & echo $! > "$FAKE/hanging"; wait; }
ring=$2; while [ $# -gt 0 ]; do case $1 in --out) out=$2 ;; esac; shift; done
echo '{}' > "$out"
case $ring in *ring*) echo "error: Couette acceptance not met (record written): {}"; exit 1 ;; esac
"""


class Launcher(unittest.TestCase):
    """The script itself in a small repository, with only its fixed paths, digests and parent changed."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.t = t = pathlib.Path(t.name).resolve()
        (t / "bin").mkdir()
        for n, text in (("bin/gq", FAKE_GQ), ("bin/cargo", FAKE_CARGO), ("program", FAKE_PROGRAM)):
            (t / n).write_text(text)
            (t / n).chmod(0o755)
        self.repo = t / "repo"
        self.repo.mkdir()
        git = lambda *a: subprocess.run(["git", "-C", self.repo, "-c", "user.name=t", "-c", "user.email=t@localhost", *a], check=True, capture_output=True, text=True).stdout.strip()
        self.git = git
        git("init", "-q")
        git("commit", "-q", "--allow-empty", "-m", "parent")
        text = (HERE / "run_stage_check.sh").read_text()
        values = dict(GQ=t / "bin/gq", RING=t / "ring.json", SPLASH=t / "splash.json", BASE=t / "base.json", STATE=t / "state.bin", PARENT=git("rev-parse", "HEAD"))
        for name, value in values.items():
            text, n = re.subn(rf"(?m)^{name}=\S+", f"{name}={value}", text)
            self.assertEqual(n, 1, name)
            if name not in ("GQ", "PARENT"):
                value.write_text(name)
                text, n = re.subn(rf"(?m)^{name}_SHA=\S+", f"{name}_SHA={c_sha(value)}", text)
                self.assertEqual(n, 1, name)
        text, n = re.subn(r'(PATH=")/usr/local/cuda/bin:', r"\1", text)
        self.assertEqual(n, 1)
        self.script = self.repo / "run_stage_check.sh"
        self.script.write_text(text)
        (self.repo / "compare_stage_check.py").write_text("print('analysed')")
        git("add", ".")
        git("commit", "-q", "-m", "head")
        self.env = {**os.environ, "PATH": f"{t}/bin:{os.environ['PATH']}", "FAKE": str(t), "FAKE_LEASE": "abc", "FAKE_CARD": "4"}

    def run_(self, *args, **env):
        return subprocess.run(["bash", self.script, *args], env={**self.env, **env}, capture_output=True, text=True, timeout=120)

    def test_builds_first_then_everything_under_one_lease(self):
        out = self.t / "out"
        p = self.run_(str(out))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        order = (self.t / "order").read_text().splitlines()
        self.assertEqual(order[:4], ["parent no card cargo build --release --locked", "head no card cargo build --release --locked",
                                     "head no card cargo test --workspace --features gpu --locked --no-run", "head 4 cargo test --workspace --features gpu --locked"])
        runs = [(line.split()[0], re.search(r"--out \S*/out/(\S+)/record.json", line)[1]) for line in order[4:]]
        self.assertEqual(runs, [(w.split("_")[0], f"{n}/{w}") for n in ("ring_2mm", "splash_4mm") for w in ("parent", "head", "parent_again")] + [("head", "base_2mm_start"), ("head", "base_2mm_late")])
        self.assertTrue(all(line.split()[1] == "4" for line in order[4:]))
        self.assertIn(f"--resume {self.t}/state.bin --allow-other-revision", order[-1])
        gq = (self.t / "gq_args").read_text().splitlines()
        self.assertEqual([g.split()[2] for g in gq], ["cpu:8", "gpu.a2000"])
        self.assertIn("analysed", p.stdout)
        self.assertEqual(self.run_(str(out)).returncode, 2)  # never over an earlier result

    def test_wrong_card_or_no_lease_is_refused(self):
        for i, env in enumerate((dict(FAKE_CARD="3"), dict(FAKE_CARD="0"), dict(FAKE_CARD="2,4"), dict(FAKE_CARD=""), dict(FAKE_LEASE=""),
                                 dict(FAKE_LEASE="", FAKE_CARD="", GQ_LEASE="old", CUDA_VISIBLE_DEVICES="2"))):
            self.assertEqual(self.run_(str(self.t / f"out{i}"), **env).returncode, 7, env)
        self.assertNotIn("record.json", (self.t / "order").read_text())

    def test_first_error_stops_it(self):
        (self.t / "fail").touch()
        p = self.run_(str(self.t / "out"))
        self.assertEqual(p.returncode, 9, p.stdout + p.stderr)
        self.assertFalse((self.t / "out/ring_2mm/head").exists())
        self.assertNotIn("analysed", p.stdout)

    def test_stopping_the_script_ends_the_run(self):
        (self.t / "hang").touch()
        p = subprocess.Popen(["bash", self.script, str(self.t / "out")], env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        pid, end = self.t / "hanging", time.time() + 60
        while not (pid.exists() and pid.read_text().strip()) and time.time() < end:
            time.sleep(0.05)
        p.terminate()
        self.assertEqual(p.wait(30), 143)
        stat = pathlib.Path(f"/proc/{pid.read_text().strip()}/stat")
        while stat.exists() and stat.read_text().split()[2] != "Z" and time.time() < end:
            time.sleep(0.05)
        self.assertFalse(stat.exists() and stat.read_text().split()[2] != "Z", "the program outlives the script")
        self.assertFalse((self.t / "out/ring_2mm/head").exists())

    def test_changed_input_or_checkout_is_refused(self):
        for f in ("ring.json", "splash.json", "base.json", "state.bin"):
            old = (self.t / f).read_text()
            (self.t / f).write_text(old + " ")
            self.assertEqual(self.run_(str(self.t / "out")).returncode, 4, f)
            (self.t / f).write_text(old)
        (self.repo / "compare_stage_check.py").write_text("changed")
        self.assertEqual(self.run_(str(self.t / "out")).returncode, 4)
        self.assertFalse((self.t / "gq_args").exists())

    def test_dry_run_writes_nothing(self):
        before = sorted(self.t.rglob("*"))
        p = self.run_("--dry-run", str(self.t / "out"))
        self.assertEqual((p.returncode, p.stdout.count("/record.json"), p.stdout.count("-c gpu.a2000")), (0, 8, 1), p.stdout + p.stderr)
        self.assertEqual(sorted(self.t.rglob("*")), before)
        self.assertEqual(self.run_("--wrong").returncode, 2)


def c_sha(path):
    return subprocess.run(["sha256sum", path], check=True, capture_output=True, text=True).stdout.split()[0]


if __name__ == "__main__":
    unittest.main(verbosity=2)
