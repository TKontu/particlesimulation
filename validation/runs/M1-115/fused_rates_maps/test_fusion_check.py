#!/usr/bin/env python3
"""Unit tests for check_fusion.py and run_fusion_check.sh (M1-115, R26/A82)."""
import json, pathlib, struct, subprocess, sys, tempfile, unittest

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path[:0] = [str(HERE), str(ROOT / "validation/metrics/small_set"), str(ROOT / "validation/runs/M1-115/order_test")]
import check_fusion as cf
import run
import test_small_set as tss
from reorder_state import checksum


def fake_state():
    case = b'{"wcsph":{"exact_wall_map":true,"shift_wall_tangent_exact_normal":true,"wall_map_guard":true}}'
    h = f"{checksum(case):016x}".encode()
    head = b'{"case":' + case + b',"case_fnv1a64":"' + h + b'"}'
    body = b"PAYLOAD_BYTES_1234"
    raw = b"PSSTATE\0" + struct.pack("<IQ", 2, len(head)) + head + body
    return raw + struct.pack("<Q", checksum(raw))


def write_ptxas(out, stack=0, regs=56):
    (out / "build").mkdir(parents=True, exist_ok=True)
    (out / "build/ptxas.json").write_text(json.dumps({
        "kernel": cf.PTXAS_KERNEL, "arch": "sm_86",
        "stack_bytes": stack, "spill_stores": 0, "spill_loads": 0, "registers": regs,
    }))


def write_gpu_log(out, failed=(), omit=(), cuda_err=False, exit_code=None):
    lines = ["running 4 tests"]
    for t in cf.OWN_TESTS:
        if t in omit:
            continue
        status = "FAILED" if t in failed else "ok"
        lines.append(f"test gpu::{t} ... {status}")
    for t in failed:
        if t not in cf.OWN_TESTS:
            lines.append(f"test other::{t} ... FAILED")
    if failed:
        lines.append("")
        for t in failed:
            full = f"gpu::{t}" if t in cf.OWN_TESTS else f"other::{t}"
            lines.append(f"---- {full} stdout ----")
            lines.append("CUDA_ERROR_OUT_OF_MEMORY" if cuda_err else "assertion failed")
    n_fail = len(failed)
    n_pass = len([t for t in cf.OWN_TESTS if t not in omit and t not in failed])
    lines.append(f"test result: {'FAILED' if n_fail else 'ok'}. {n_pass} passed; {n_fail} failed; 0 ignored; 0 measured; 0 filtered out")
    (out / "gpu_tests.log").write_text("\n".join(lines) + "\n")
    if exit_code is None:
        exit_code = 101 if n_fail else 0
    (out / "gpu_tests.exit").write_text(f"{exit_code}\n")


def write_leg(out, s, name, rel, side, psps, state_hash="abc123", extra_wcsph=None, load_val=1.0, alone=True):
    d = out / rel
    d.mkdir(parents=True, exist_ok=True)
    block = s["cases"][name]["block"]
    wcsph = {"exact_wall_map": True, "density_reset_interval_steps": 100, "density_reset_relaxation": 1.0, cf.REACH: True, cf.SHIFT: True}
    if side == "B":
        wcsph[cf.OPTION] = True
    if extra_wcsph:
        wcsph.update(extra_wcsph)
    case_obj = {"wcsph": wcsph}
    case_path = out / f"cases_{side}" / f"{name}.json"
    case_path.parent.mkdir(parents=True, exist_ok=True)
    if block == "couette":
        case_text = json.dumps({"couette": {"wcsph": wcsph}}, indent=1) + "\n"
    else:
        case_text = json.dumps({"scene": {"wcsph": wcsph}}, indent=1) + "\n"
    case_path.write_text(case_text)
    case_hash = cf.fnv1a64(case_text.encode())

    steps = s["cases"][name]["steps"]
    particles = s["cases"][name]["particles"]
    wall_s = (steps * particles) / psps
    perf = {
        "wall_time_s": wall_s,
        "elapsed_s": wall_s,
        "steps": steps,
        "steps_per_s": steps / wall_s,
        "particle_steps_per_second": psps,
        "peak_device_memory_mib": 1000.0,
        "stages": {
            "fluid_rates": {"total_s_estimate": wall_s * 0.2},
            "map_rates": {"total_s_estimate": wall_s * 0.05},
            "map_sums": {"total_s_estimate": 0.0 if side == "B" else wall_s * 0.03},
            "shift_projection": {"total_s_estimate": 0.0 if side == "B" else wall_s * 0.03},
            "map_guard": {"total_s_estimate": wall_s * 0.03},
        },
    }
    block_data = {
        "steps": steps,
        "end_time_s": 1.0,
        "acceptance": {"pass": True},
        "performance": perf,
        "final_state_fnv1a64": state_hash,
        "wall_map_guard": {
            "share_of_liquid_per_step": 0.001,
            "liquid_particles_ever_put_back": 5,
            "totals": [{"uses": 10, "impulse_n_s": [load_val, 0.0, 0.0], "moment_origin_nm_s": [0.0, 0.0, 0.0], "energy_j": 0.0, "moved_m": 0.0}],
        },
        "body_loads": {"bodies": [{"label": "disk", "series": [[3.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]]}]},
        "circulation": {"ledger_closes_every_step": True, "ledger": {"excluded": 0}},
    }
    dev = {"name": s["device"]}
    if block == "scene":
        block_data["initial_state"] = {"fluid_particles": particles}
        block_data["resumes"] = [{"step": 0, "time_s": 3.0}] if s["cases"][name].get("resume") else []
        if name in cf.SPEED:
            block_data["cell_order"] = {"intervals": [{"every": cf.EVERY}]}
        rec = {"case": case_obj, "case_fnv1a64": case_hash, "code_revision": "deadbeef", "device": dev, "scene": block_data}
    else:
        block_data["fluid_particles"] = particles
        block_data["device_memory"] = {"peak_used_bytes": 1000 << 20}
        block_data["params"] = wcsph
        rec = {"case": case_obj, "case_fnv1a64": case_hash, "code_revision": "deadbeef", "device": dev, "couette": block_data}

    (d / "record.json").write_text(json.dumps(rec))
    (d / "run.log").write_text("ok\n")
    started, ended = 1797893400.0, 1797893400.0 + wall_s
    (d / "leg.json").write_text(json.dumps({
        "case": name, "card": "2", "state": None, "exit": 0, "timed_out": False,
        "started": started, "ended": ended, "record_written": ended, "loggers_ran": True,
    }))
    (d / "smi.csv").write_text(tss.smi_lines(started - 5, ended + 5))
    (d / "apps.csv").write_text(("2026/12/22 00:00:05.000, 12345\n" if alone else "2026/12/22 00:00:05.000, 12345\n2026/12/22 00:00:05.000, 99999\n"))


def populate_good_run(out, s, mixed_gain=1.18, fresh_gain=1.05, splash_gain=1.12, b_hash="abc123", b_load=1.0):
    write_ptxas(out, stack=0, regs=56)
    write_gpu_log(out)
    (out / "run.json").write_text(json.dumps({"revision": "deadbeef"}))
    gains = {"mixed_2mm": mixed_gain, "fresh_2mm": fresh_gain, "splash_4mm": splash_gain}
    for n, g in gains.items():
        base = 5e6
        g1, g2 = g if isinstance(g, tuple) else (g, g)
        write_leg(out, s, n, f"speed/{n}/A1", "A", base, state_hash="abc123", load_val=1.0)
        write_leg(out, s, n, f"speed/{n}/B1", "B", base * g1, state_hash=b_hash, load_val=b_load)
        write_leg(out, s, n, f"speed/{n}/A2", "A", base, state_hash="abc123", load_val=1.0)
        write_leg(out, s, n, f"speed/{n}/B2", "B", base * g2, state_hash=b_hash, load_val=b_load)
    for n in cf.PARITY:
        write_leg(out, s, n, f"parity/{n}/A", "A", 4e6, state_hash="abc123", load_val=1.0)
        write_leg(out, s, n, f"parity/{n}/B", "B", 4.2e6, state_hash=b_hash, load_val=b_load)


class TestFusionCheck(unittest.TestCase):
    def setUp(self):
        self.s = cf.load_set()

    def test_for_side_sets_reach_shift_and_option(self):
        base = json.dumps({"scene": {"wcsph": {"exact_wall_map": True}}})
        a = json.loads(cf.for_side(self.s, "mixed_2mm", base, "A"))["scene"]["wcsph"]
        b = json.loads(cf.for_side(self.s, "mixed_2mm", base, "B"))["scene"]["wcsph"]
        self.assertTrue(a[cf.REACH] and a[cf.SHIFT] and cf.OPTION not in a)
        self.assertTrue(b[cf.REACH] and b[cf.SHIFT] and b[cf.OPTION])

    def test_state_with_shift_roundtrips_checksum(self):
        new = cf.state_with_shift(fake_state())
        self.assertEqual(struct.unpack("<Q", new[-8:])[0], checksum(new[:-8]))
        n = struct.unpack("<Q", new[12:20])[0]
        head = json.loads(new[20:20 + n])
        self.assertTrue(head["case"]["wcsph"]["shift_single_precision"])

    def test_parse_ptxas_and_limits(self):
        sample = """
ptxas info    : Compiling entry function 'ps_wcsph_rates_f32_fast' for 'sm_86'
ptxas info    : Function properties for ps_wcsph_rates_f32_fast
    0 bytes stack frame, 0 bytes spill stores, 0 bytes spill loads
ptxas info    : Used 56 registers, used 0 barriers, 592 bytes cmem[0]
"""
        info = cf.parse_ptxas(sample)
        self.assertEqual(info["stack_bytes"], 0)
        self.assertEqual(info["registers"], 56)
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td)
            write_ptxas(out, stack=0, regs=56)
            self.assertEqual(cf.check_ptxas(out)[0], cf.KEPT)
            write_ptxas(out, stack=16, regs=56)
            self.assertEqual(cf.check_ptxas(out)[0], cf.REJECTED)
            write_ptxas(out, stack=0, regs=72)
            self.assertEqual(cf.check_ptxas(out)[0], cf.REJECTED)

    def test_gpu_tests_gate(self):
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td)
            write_ptxas(out)
            write_gpu_log(out)
            self.assertEqual(cf.gate(out), cf.KEPT)
            write_gpu_log(out, failed=(cf.OWN_TESTS[0],))
            self.assertEqual(cf.gate(out), cf.REJECTED)
            write_gpu_log(out, failed=("other_test",))
            self.assertEqual(cf.gate(out), cf.OPEN)
            write_gpu_log(out, failed=(cf.OWN_TESTS[0],), cuda_err=True)
            self.assertEqual(cf.gate(out), cf.FAULT)
            write_gpu_log(out, omit=(cf.OWN_TESTS[0],))
            self.assertEqual(cf.gate(out), cf.OPEN)

    def test_judge_kept(self):
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td)
            populate_good_run(out, self.s, b_load=1.0 + 5e-13)
            self.assertEqual(cf.judge(out), cf.KEPT)
            res = json.loads((out / "result.json").read_text())
            self.assertEqual(res["word"], "kept")

    def test_judge_rejected_on_low_mixed_gain(self):
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td)
            populate_good_run(out, self.s, mixed_gain=1.05)
            self.assertEqual(cf.judge(out), cf.REJECTED)

    def test_judge_open_on_split_mixed_gain(self):
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td)
            populate_good_run(out, self.s, mixed_gain=(1.095, 1.105))
            self.assertEqual(cf.judge(out), cf.OPEN)

    def test_judge_rejected_on_fresh_loss(self):
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td)
            populate_good_run(out, self.s, fresh_gain=0.95)
            self.assertEqual(cf.judge(out), cf.REJECTED)

    def test_judge_rejected_on_state_hash_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td)
            populate_good_run(out, self.s, b_hash="different_hash")
            self.assertEqual(cf.judge(out), cf.REJECTED)

    def test_dry_run_script(self):
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td) / "out"
            r = subprocess.run(["bash", str(HERE / "run_fusion_check.sh"), "--dry-run", str(out)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("ps_wcsph_rates_f32_fast", r.stdout + (HERE / "run_fusion_check.sh").read_text())
            self.assertIn("mixed_2mm", r.stdout)
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
