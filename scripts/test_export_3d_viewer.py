#!/usr/bin/env python3
"""Unit tests for scripts/export_3d_viewer.py (synthetic fixtures, CPU-only, stdlib + numpy)."""

from __future__ import annotations

import json
import math
import pathlib
import struct
import sys
import tempfile
import unittest

import numpy as np

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import export_3d_viewer as exp  # noqa: E402
from render_2d_slices import body_angle_rad, gear_polygon_xy_mm  # noqa: E402


def _write_compact_state(path: pathlib.Path, time_s: float, arr: np.ndarray) -> None:
    """Write a synthetic state_*.bin (16-byte <f8 [n, t] + [N, 7] <f4)."""
    n = arr.shape[0]
    hdr = np.array([float(n), float(time_s)], dtype="<f8").tobytes()
    body = np.asarray(arr, dtype="<f4").tobytes()
    path.write_bytes(hdr + body)


def _write_psstate_v2(
    path: pathlib.Path,
    time_s: float,
    step: int,
    cols_f64: list[np.ndarray],
    removed_u32: np.ndarray,
    *,
    host_arrays: int = 1,
) -> None:
    """Write a synthetic PSSTATE format-2 binary checkpoint."""
    header = {
        "time_s": float(time_s),
        "step": int(step),
        "host_arrays": int(host_arrays),
    }
    hdr_bytes = json.dumps(header).encode("utf-8")
    parts = [b"PSSTATE\0", struct.pack("<IQ", 2, len(hdr_bytes)), hdr_bytes]

    def append_arr(arr: np.ndarray) -> None:
        itemsize = arr.dtype.itemsize
        parts.append(struct.pack("<IQ", itemsize, arr.size))
        parts.append(arr.tobytes())

    for _ in range(host_arrays):
        append_arr(np.zeros(4, dtype="<u4"))
    for col in cols_f64:
        append_arr(np.asarray(col, dtype="<f8").view("<u8"))
    append_arr(np.asarray(removed_u32, dtype="<u4"))
    # 8-byte trailer checksum placeholder matching format-2 layout
    parts.append(struct.pack("<Q", 0))
    path.write_bytes(b"".join(parts))


def _sample_fzg_case() -> dict:
    return {
        "spacing_m": 0.001,
        "density_kg_m3": 850.0,
        "sound_speed_m_s": 400.0,
        "fill_height_m": 0.056,
        "housing": {"size_m": [0.26, 0.171, 0.056]},
        "bodies": [
            {
                "label": "pinion",
                "omega_rad_s": 429.4557,
                "ramp_s": 0.05,
                "start_angle_rad": 0.0,
                "shape": {
                    "involute_gear": {
                        "centre_m": [0.08425, 0.0855, 0.028],
                        "face_width_m": 0.014,
                        "module_m": 0.0045,
                        "pressure_angle_deg": 20.0,
                        "profile_shift": 0.182,
                        "root_diameter_m": 0.06239,
                        "teeth": 16,
                        "tip_diameter_m": 0.0825,
                    }
                },
            },
            {
                "label": "wheel",
                "omega_rad_s": -286.3038,
                "ramp_s": 0.05,
                "start_angle_rad": 0.1309,
                "shape": {
                    "involute_gear": {
                        "centre_m": [0.17575, 0.0855, 0.028],
                        "face_width_m": 0.014,
                        "module_m": 0.0045,
                        "pressure_angle_deg": 20.0,
                        "profile_shift": 0.171,
                        "root_diameter_m": 0.09829,
                        "teeth": 24,
                        "tip_diameter_m": 0.1184,
                    }
                },
            },
        ],
    }


def _sample_fzg_kpi_json() -> dict:
    return {
        "case": {
            "dp_mm": 1.0,
            "end_time_s": 0.5,
            "analysis": {
                "op_id": "OP-11",
                "steady_window_s": [0.2, 0.5],
                "verdict": "pass_primary_within_2sd",
                "power_w": {
                    "pinion": 24.85,
                    "wheel": 34.13,
                    "total": 58.98,
                    "pinion_share": 0.4213,
                },
                "torque_nm": {
                    "pinion": {"mean": -0.0578, "sd": 0.0203},
                    "wheel": {"mean": 0.1192, "sd": 0.0320},
                },
                "fig7": {
                    "measured_w": 98.9,
                    "measured_sd_w": 21.5,
                    "cfd_total_w": 102.2,
                    "z_score": -1.856,
                    "band_status": "within_2sd",
                },
                "health": {
                    "health_pass": True,
                    "housing_inside_end": 0,
                    "runaway_count": 0,
                    "checks": {f"c{i}": True for i in range(9)},
                    "guard": {
                        "impulse_ratio_upper": 0.0205,
                        "ever_put_back_share": 0.0155,
                    },
                },
                "performance": {"gpu_h_per_s": 5.551, "peak_vram_mib": 1060.0},
            },
        }
    }


class Export3DViewerTests(unittest.TestCase):
    def test_psstate_pressure_conversion_and_removed_filtering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp) / "leg1.state_0000010000.bin"
            c0 = 400.0
            rho0 = 850.0
            x = np.array([0.05, 0.10, 0.15], dtype=np.float64)
            y = np.array([0.02, 0.04, 0.06], dtype=np.float64)
            z = np.array([0.01, 0.02, 0.03], dtype=np.float64)
            vx = np.array([1.0, 2.0, 3.0], dtype=np.float64)
            vy = np.array([0.0, -1.0, 0.5], dtype=np.float64)
            vz = np.array([0.5, 0.0, -0.5], dtype=np.float64)
            rho = np.array([850.1, 849.9, 851.0], dtype=np.float64)
            removed = np.array([0, 1, 0], dtype=np.uint32)
            _write_psstate_v2(p, 0.05, 10000, [x, y, z, vx, vy, vz, rho], removed)

            t_s, arr = exp.read_psstate_particles(p, c0_m_s=c0, rho0_kg_m3=rho0)
            self.assertAlmostEqual(t_s, 0.05, places=9)
            self.assertEqual(arr.shape, (2, 7))
            # Check gauge pressure p = c0^2 * (rho - rho0)
            np.testing.assert_allclose(arr[0, 6], c0 * c0 * (850.1 - rho0), rtol=1e-12)
            np.testing.assert_allclose(arr[1, 6], c0 * c0 * (851.0 - rho0), rtol=1e-12)

    def test_snapshot_discovery_and_timestamp_deduplication(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = pathlib.Path(tmp)
            dummy = np.zeros((4, 7), dtype=np.float32)
            cols = [np.zeros(4, dtype=np.float64) for _ in range(7)]
            rem = np.zeros(4, dtype=np.uint32)

            _write_psstate_v2(d / "leg1.state_0001.bin", 0.05000, 1, cols, rem)
            _write_psstate_v2(d / "leg1.state_0002.bin", 0.10000, 2, cols, rem)
            _write_compact_state(d / "state_000.bin", 0.10002, dummy)  # duplicate within 1e-4 s
            _write_compact_state(d / "state_001.bin", 0.30000, dummy)  # unique compact state
            _write_compact_state(d / "state_999.bin", 0.99900, dummy)  # skipped by convention

            snaps = exp.discover_snapshots(d)
            self.assertEqual(len(snaps), 3)
            self.assertEqual([s["format"] for s in snaps], ["psstate", "psstate", "state_bin"])
            self.assertAlmostEqual(snaps[0]["time_s"], 0.05, places=5)
            self.assertAlmostEqual(snaps[1]["time_s"], 0.10, places=5)
            self.assertAlmostEqual(snaps[2]["time_s"], 0.30, places=5)

    def test_subsampling_bound_determinism_and_finiteness(self) -> None:
        rng = np.random.default_rng(42)
        pts = rng.uniform(0.0, 0.2, size=(500, 7))
        origin = np.array([130.0, 85.5, 28.0], dtype=np.float64)

        out1, stats1 = exp.pack_frame_f32(pts, origin, max_points=120, seed_key="case:0:f.bin")
        out2, stats2 = exp.pack_frame_f32(pts, origin, max_points=120, seed_key="case:0:f.bin")

        self.assertEqual(out1.shape, (120, 5))
        self.assertEqual(out1.dtype, np.dtype("<f4"))
        self.assertEqual(out1.tobytes(), out2.tobytes())
        self.assertEqual(stats1, stats2)
        self.assertEqual(stats1["total_particles"], 500)
        self.assertEqual(stats1["rendered_particles"], 120)
        self.assertTrue(np.all(np.isfinite(out1)))

        # NaN input must be rejected
        bad = pts.copy()
        bad[0, 3] = np.nan
        with self.assertRaises(ValueError):
            exp.pack_frame_f32(bad, origin, max_points=500, seed_key="case:0:bad.bin")

    def test_gear_polygon_and_angle_parity_with_render_2d_slices(self) -> None:
        case = _sample_fzg_case()
        geom = exp.extract_geometry(case)
        origin = np.array(geom["housing"]["origin_mm"])

        for body_src, body_exp in zip(case["bodies"], geom["bodies"]):
            verts_ref, (cx, cy), r_tip, r_root = gear_polygon_xy_mm(
                body_src["shape"], angle_rad=0.0
            )
            local_ref = verts_ref - np.array([cx, cy])
            poly_exp = np.array(body_exp["polygon_xy_mm"])
            self.assertEqual(poly_exp.shape, local_ref.shape)
            np.testing.assert_allclose(poly_exp, local_ref, atol=1e-4)
            self.assertAlmostEqual(body_exp["tip_radius_mm"], r_tip, places=4)
            self.assertAlmostEqual(body_exp["root_radius_mm"], r_root, places=4)

            # Verify centered position + rotation at t=0.25 s matches render_2d_slices
            t_s = 0.25
            ang = body_angle_rad(body_src, t_s)
            ca, sa = math.cos(ang), math.sin(ang)
            rot_exp = np.column_stack(
                [
                    body_exp["centre_mm"][0] + origin[0] + ca * poly_exp[:, 0] - sa * poly_exp[:, 1],
                    body_exp["centre_mm"][1] + origin[1] + sa * poly_exp[:, 0] + ca * poly_exp[:, 1],
                ]
            )
            verts_t, _, _, _ = gear_polygon_xy_mm(body_src["shape"], angle_rad=ang)
            np.testing.assert_allclose(rot_exp, verts_t, atol=2e-4)

    def test_end_to_end_manifest_and_binary_roundtrip_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            repo_root = root / "repo"
            run_dir = root / "run"
            out_a = root / "out_a"
            out_b = root / "out_b"
            run_dir.mkdir(parents=True)
            (repo_root / "kpi").mkdir(parents=True)

            case = _sample_fzg_case()
            (run_dir / "record.json").write_text(json.dumps({"case": case}), encoding="utf-8")
            (repo_root / "kpi" / "result.json").write_text(
                json.dumps(_sample_fzg_kpi_json()), encoding="utf-8"
            )

            rng = np.random.default_rng(7)
            n = 200
            cols = [
                rng.uniform(0.01, 0.25, size=n),
                rng.uniform(0.01, 0.16, size=n),
                rng.uniform(0.005, 0.05, size=n),
                rng.normal(0.0, 2.0, size=n),
                rng.normal(0.0, 2.0, size=n),
                rng.normal(0.0, 0.5, size=n),
                850.0 + rng.normal(0.0, 0.05, size=n),
            ]
            rem = np.zeros(n, dtype=np.uint32)
            _write_psstate_v2(run_dir / "leg1.state_0001.bin", 0.05, 1, cols, rem)

            compact = np.column_stack(
                [
                    cols[0],
                    cols[1],
                    cols[2],
                    cols[3] * 1.1,
                    cols[4] * 1.1,
                    cols[5],
                    (400.0**2) * (cols[6] - 850.0),
                ]
            ).astype(np.float32)
            _write_compact_state(run_dir / "state_001.bin", 0.25, compact)

            specs = [
                {
                    "id": "synth_op11",
                    "label": "Synth OP-11",
                    "short_label": "Synth OP-11",
                    "kind": "fzg_cpt",
                    "run_dir": str(run_dir),
                    "kpi_repo_rel": "kpi/result.json",
                    "kpi_case_key": None,
                    "description": "Synthetic test case",
                }
            ]

            exp.export_all(
                out_dir=out_a,
                link_dir=None,
                repo_root=repo_root,
                max_points=80,
                specs=specs,
            )
            exp.export_all(
                out_dir=out_b,
                link_dir=None,
                repo_root=repo_root,
                max_points=80,
                specs=specs,
            )

            # Byte-identical manifest and frames across repeated runs
            m_a = (out_a / "manifest.json").read_bytes()
            m_b = (out_b / "manifest.json").read_bytes()
            self.assertEqual(m_a, m_b)
            self.assertNotIn(str(root).encode("utf-8"), m_a)

            manifest = json.loads(m_a.decode("utf-8"))
            self.assertEqual(len(manifest["cases"]), 1)
            c = manifest["cases"][0]
            self.assertEqual(len(c["frames"]), 2)
            for f in c["frames"]:
                f_a = (out_a / f["file"]).read_bytes()
                f_b = (out_b / f["file"]).read_bytes()
                self.assertEqual(f_a, f_b)
                arr = np.frombuffer(f_a, "<f4").reshape(-1, 5)
                self.assertEqual(arr.shape, (80, 5))
                self.assertEqual(len(f_a), f["bytes"])
                self.assertTrue(np.all(np.isfinite(arr)))


if __name__ == "__main__":
    unittest.main()
