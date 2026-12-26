#!/usr/bin/env python3
"""Offline unit test suite for scripts/generate_helical_gear_stl.py (M1-128, 0 GPU).

Authorship: LLM-built (R26/A153), not expert-reviewed.
Validates exact DIN 3960 / ISO 21771 kinematic rack-cutter rolling envelope (n . v_rel = 0),
default true trochoidal protuberance (0.30 mm relief, alpha_pr = 10 deg) AND full-radius
round-root option (protuberance_mm = 0.0, C^1 tangency, 0.0 mm undercut), M1-126 watertight
2-manifold STL intake contract, helical twist & opposite hands, 3D meshing & housing clearances,
loud ValueError rejections, and byte-identical SHA-256 repeatability.
"""
from __future__ import annotations

import math
import pathlib
import sys
import tempfile
import unittest

import numpy as np

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
M126_DIR = REPO_ROOT / "validation" / "runs" / "M1-126"
for p in (str(SCRIPTS_DIR), str(M126_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import generate_helical_gear_stl as gen  # noqa: E402
from verify_m1_126 import validate_stl_mesh  # noqa: E402


def _polygon_is_simple(pts: np.ndarray) -> bool:
    """Verify a closed 2D polygon has zero non-adjacent edge self-intersections."""
    n = int(pts.shape[0])
    for i in range(n):
        a0 = pts[i]
        a1 = pts[(i + 1) % n]
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            b0 = pts[j]
            b1 = pts[(j + 1) % n]
            if gen._segments_intersect_2d(a0, a1, b0, b1):
                return False
    return True


class TestHelicalGearSTL(unittest.TestCase):
    """Comprehensive unit tests for parametric Mn12 helical rack-envelope gear STL generator."""

    def test_din3960_iso21771_mn12_formulas(self) -> None:
        """Verify exact DIN 3960 / ISO 21771 transverse dimensions, lead, and centre distance."""
        pair = gen.mn12_default_preset()
        pinion, wheel, metrics = pair.resolved_pair()
        pd = pinion.derived()
        wd = wheel.derived()

        beta = math.radians(6.5)
        alpha_n = math.radians(20.0)
        expected_mt = 0.012 / math.cos(beta)
        expected_at = math.atan(math.tan(alpha_n) / math.cos(beta))

        self.assertAlmostEqual(pd["m_t_m"], expected_mt, places=12)
        self.assertAlmostEqual(pd["alpha_t_rad"], expected_at, places=12)
        self.assertAlmostEqual(pd["d_m"], 18.0 * expected_mt, places=12)
        self.assertAlmostEqual(wd["d_m"], 68.0 * expected_mt, places=12)
        self.assertAlmostEqual(pd["d_b_m"], pd["d_m"] * math.cos(expected_at), places=12)
        self.assertAlmostEqual(wd["d_b_m"], wd["d_m"] * math.cos(expected_at), places=12)
        self.assertAlmostEqual(pd["d_a_m"], pd["d_m"] + 0.024, places=12)
        self.assertAlmostEqual(pd["d_f_m"], pd["d_m"] - 0.030, places=12)
        self.assertAlmostEqual(wd["d_a_m"], wd["d_m"] + 0.024, places=12)
        self.assertAlmostEqual(wd["d_f_m"], wd["d_m"] - 0.030, places=12)

        expected_a = 0.5 * (pd["d_m"] + wd["d_m"])
        self.assertAlmostEqual(metrics["a_m"], expected_a, places=12)
        self.assertAlmostEqual(metrics["ratio"], 68.0 / 18.0, places=12)

        # Helix lead p_z = pi * d / tan(beta)
        self.assertAlmostEqual(pd["lead_m"], math.pi * pd["d_m"] / math.tan(beta), places=9)
        self.assertAlmostEqual(wd["lead_m"], math.pi * wd["d_m"] / math.tan(beta), places=9)

        # Root clearance = 0.25 * m_n = 3.0 mm
        self.assertAlmostEqual(metrics["root_gap_pinion_tip_to_wheel_root_m"], 0.003, places=12)
        self.assertAlmostEqual(metrics["root_gap_wheel_tip_to_pinion_root_m"], 0.003, places=12)

    def test_rack_envelope_meshing_condition_and_true_protuberance(self) -> None:
        """Verify n . v_rel = 0 (< 1e-12), varying-curvature trochoid, and 0.30 mm true protuberance."""
        # Direct helper sanity check
        self.assertAlmostEqual(
            gen.rack_envelope_residual(0.01, -0.005, math.cos(0.35), math.sin(0.35), 0.1, (0.01 + 0.005 / math.tan(0.35)) / 0.1),
            0.0,
            places=15,
        )

        pair = gen.mn12_default_preset()
        pinion, wheel, _ = pair.resolved_pair()

        for spec in (pinion, wheel):
            d = spec.derived()
            pts, meta = gen.build_gear_2d_profile(spec)

            self.assertEqual(d["root_profile_mode"], "trochoidal_protuberance")
            self.assertEqual(meta["root_profile_mode"], "trochoidal_protuberance")
            self.assertAlmostEqual(d["protuberance_mm"], 0.30, places=9)
            self.assertAlmostEqual(d["protuberance_angle_deg"], 10.0, places=9)
            self.assertAlmostEqual(d["rack_tip_radius_mm"], 6.2768, places=3)

            # Exact kinematic meshing condition |n . v_rel| < 1e-12 on every flank & trochoid vertex
            self.assertLess(d["max_envelope_residual"], 1e-12)
            self.assertLess(meta["max_envelope_residual"], 1e-12)

            # True trochoidal protuberance relief in [0.25, 0.35] mm
            self.assertGreaterEqual(d["max_undercut_mm"], 0.25)
            self.assertLessEqual(d["max_undercut_mm"], 0.35)
            self.assertAlmostEqual(d["max_undercut_mm"], meta["max_undercut_mm"], places=6)

            # Varying-curvature trochoid: rho_max / rho_min > 1.05
            self.assertGreater(d["trochoid_curvature_radius_min_mm"], 0.0)
            self.assertGreater(
                d["trochoid_curvature_radius_max_mm"] / d["trochoid_curvature_radius_min_mm"],
                1.05,
            )

            # Exact touch at root circle r_f
            radii = np.hypot(pts[:, 0], pts[:, 1])
            self.assertAlmostEqual(float(np.min(radii)), d["r_f_m"], places=12)
            self.assertAlmostEqual(float(np.max(radii)), d["r_a_m"], places=12)

            # Involute transition strictly above base circle and below tip circle
            self.assertGreaterEqual(d["involute_transition_radius_mm"], d["r_b_m"] * 1e3 - 1e-6)
            self.assertLess(d["involute_transition_radius_mm"], d["r_a_m"] * 1e3)

            # Zero self-intersection on single tooth polygon
            n_per_tooth = meta["n_per_tooth_total"]
            tooth_poly = np.vstack([pts[:n_per_tooth], pts[n_per_tooth : n_per_tooth + 1]])
            self.assertTrue(_polygon_is_simple(tooth_poly))

    def test_round_root_option_c1_tangency_and_zero_undercut(self) -> None:
        """Verify protuberance_mm = 0.0 produces ISO 21771 full-radius round-root trochoid with C^1 tangency."""
        pair_rr = gen.mn12_default_preset(protuberance_mm=0.0)
        pinion_rr, wheel_rr, _ = pair_rr.resolved_pair()

        pair_pr = gen.mn12_default_preset(protuberance_mm=0.30)
        pinion_pr, _, _ = pair_pr.resolved_pair()
        _, meta_pr = gen.build_gear_2d_profile(pinion_pr)

        for spec in (pinion_rr, wheel_rr):
            d = spec.derived()
            pts, meta = gen.build_gear_2d_profile(spec)

            self.assertEqual(d["root_profile_mode"], "round_root_trochoid")
            self.assertEqual(meta["root_profile_mode"], "round_root_trochoid")
            self.assertAlmostEqual(d["rack_tip_radius_mm"], 5.8195, places=3)
            self.assertAlmostEqual(d["max_undercut_mm"], 0.0, places=12)
            self.assertLess(d["max_envelope_residual"], 1e-12)
            self.assertLess(meta["max_envelope_residual"], 1e-12)

            # Exact C^1 tangency to main involute (< 1e-9)
            self.assertLess(meta["c1_tangency_residual"], 1e-9)

            # Non-constant trochoid curvature
            self.assertGreater(
                d["trochoid_curvature_radius_max_mm"] / d["trochoid_curvature_radius_min_mm"],
                1.05,
            )

            # Exact touch at root circle r_f
            radii = np.hypot(pts[:, 0], pts[:, 1])
            self.assertAlmostEqual(float(np.min(radii)), d["r_f_m"], places=12)

        # Protuberance relief removes material from root -> smaller cross-section area than round-root
        _, meta_rr = gen.build_gear_2d_profile(pinion_rr)
        self.assertLess(meta_pr["cross_section_area_m2"], meta_rr["cross_section_area_m2"])

    def test_explicit_smaller_rack_tip_radius_with_flat_root_land(self) -> None:
        """Verify explicit rack_tip_radius_mm < rho_a0_full generates flat root land & watertight STL."""
        spec = gen.HelicalGearSpec(
            m_n_mm=12.0,
            z=18,
            beta_deg=6.5,
            hand="right",
            protuberance_mm=0.0,
            rack_tip_radius_mm=3.6,
        )
        d = spec.derived()
        self.assertAlmostEqual(d["rack_tip_radius_mm"], 3.6, places=9)
        self.assertLess(d["max_envelope_residual"], 1e-12)
        verts, faces, meta = gen.build_helical_gear_mesh(spec, n_axial=12)
        stl_bin = gen.serialize_stl_binary(verts, faces, units="mm")
        diag = validate_stl_mesh(stl_bin, units="mm", fix_winding=False)
        self.assertTrue(diag["watertight"])
        self.assertEqual(diag["open_edges"], 0)
        self.assertEqual(diag["non_manifold_edges"], 0)
        self.assertEqual(diag["orientation_mismatches"], 0)
        self.assertEqual(diag["degenerate_triangles"], 0)
        rel_err = abs(diag["volume_m3"] - meta["analytic_volume_m3"]) / meta["analytic_volume_m3"]
        self.assertLess(rel_err, 5e-4)

    def test_watertight_manifold_and_exact_volume_via_m126_validator(self) -> None:
        """Validate default protuberance pair, round-root pair, bored gear, ASCII STL, and hollow housing."""
        for prot_mm in (0.30, 0.0):
            pair = gen.mn12_default_preset(protuberance_mm=prot_mm)
            with tempfile.TemporaryDirectory() as tmp:
                out_dir = pathlib.Path(tmp)
                report = gen.generate_pair_stls(pair, out_dir=out_dir, units="mm", n_axial=12)
                for role in ("pinion", "wheel", "housing"):
                    rec = report["stls"][role]
                    diag = rec["m1_126_intake_diagnostics"]
                    self.assertTrue(diag["watertight"], f"prot={prot_mm} {role} not watertight")
                    self.assertEqual(diag["open_edges"], 0)
                    self.assertEqual(diag["non_manifold_edges"], 0)
                    self.assertEqual(diag["orientation_mismatches"], 0)
                    self.assertEqual(diag["degenerate_triangles"], 0)
                    self.assertGreater(diag["signed_volume_m3"], 0.0)
                    self.assertLess(rec["volume_rel_err"], 5e-4, f"prot={prot_mm} {role} volume error too large")

        # Also test through-bore gear (both modes) + ASCII STL in metres
        for prot_mm in (0.30, 0.0):
            bored_pinion = gen.HelicalGearSpec(
                m_n_mm=12.0,
                z=18,
                beta_deg=6.5,
                hand="right",
                face_width_mm=280.0,
                protuberance_mm=prot_mm,
                bore_diameter_mm=80.0,
                tip_chamfer_mm=0.5,
            )
            v_b, f_b, meta_b = gen.build_helical_gear_mesh(bored_pinion, n_axial=8)
            stl_ascii = gen.serialize_stl_ascii(v_b, f_b, units="m", solid_name="bored_pinion")
            diag_b = validate_stl_mesh(stl_ascii, units="m", fix_winding=False)
            self.assertTrue(diag_b["watertight"])
            self.assertEqual(diag_b["format"], "ascii")
            self.assertGreater(diag_b["signed_volume_m3"], 0.0)
            rel_err_b = abs(diag_b["volume_m3"] - meta_b["analytic_volume_m3"]) / meta_b["analytic_volume_m3"]
            self.assertLess(rel_err_b, 5e-4)

        # Hollow box shell housing
        vh, fh, mh = gen.build_housing_box_mesh((1.1, 0.9, 0.33), wall_thickness_m=0.02)
        stl_h = gen.serialize_stl_binary(vh, fh, units="mm")
        diag_h = validate_stl_mesh(stl_h, units="mm", fix_winding=False)
        self.assertTrue(diag_h["watertight"])
        self.assertEqual(diag_h["triangle_count"], 24)
        self.assertAlmostEqual(diag_h["volume_m3"], mh["analytic_volume_m3"], places=5)

    def test_opposite_hands_and_exact_axial_twist(self) -> None:
        """Verify opposite helix hands and exact axial twist Delta_theta = +- b * tan(beta) / r."""
        pair = gen.mn12_default_preset()
        pinion, wheel, _ = pair.resolved_pair()
        for spec, expected_sign in ((pinion, +1.0), (wheel, -1.0)):
            verts, _, meta = gen.build_helical_gear_mesh(spec, n_axial=10)
            n_prof = meta["n_profile_verts"]
            bot = verts[0]  # slice 0, profile vertex 0 (z = -b/2)
            top = verts[10 * n_prof]  # slice 10, profile vertex 0 (z = +b/2)
            self.assertAlmostEqual(bot[2], -0.5 * meta["face_width_m"], places=12)
            self.assertAlmostEqual(top[2], +0.5 * meta["face_width_m"], places=12)

            ang_bot = math.atan2(bot[1], bot[0])
            ang_top = math.atan2(top[1], top[0])
            dtheta = math.atan2(math.sin(ang_top - ang_bot), math.cos(ang_top - ang_bot))
            expected_dtheta = expected_sign * (meta["face_width_m"] * math.tan(meta["beta_rad"]) / meta["r_m"])
            self.assertAlmostEqual(dtheta, expected_dtheta, places=10)

    def test_3d_meshing_and_housing_clearances(self) -> None:
        """Verify zero overlap and positive 3D clearance for default protuberance, round-root, and z1=17 shifted."""
        for prot_mm in (0.30, 0.0):
            pair = gen.mn12_default_preset(protuberance_mm=prot_mm)
            clr = gen.verify_pair_meshing_clearance(pair, n_axial_checks=5, n_angle_steps=12)
            self.assertFalse(clr["overlap_detected"], f"Overlap detected for prot={prot_mm}")
            expected_half_normal_mm = 0.5 * clr["analytic_normal_backlash_mm"]
            self.assertGreater(clr["min_transverse_clearance_mm"], 0.13)
            self.assertGreater(clr["min_normal_clearance_mm"], 0.13)
            self.assertAlmostEqual(clr["min_normal_clearance_mm"], expected_half_normal_mm, delta=0.015)
            self.assertAlmostEqual(clr["root_gap_pinion_tip_to_wheel_root_mm"], 3.0, places=4)

        # Also verify z1 = 17 positive-shift alternative (x1 = +0.30, x2 = -0.30 -> standard centre distance)
        pair_z17 = gen.mn12_default_preset(z1=17, z2=65, x1=0.30, x2=-0.30)
        clr17 = gen.verify_pair_meshing_clearance(pair_z17, n_axial_checks=3, n_angle_steps=8)
        self.assertFalse(clr17["overlap_detected"])
        self.assertGreater(clr17["min_normal_clearance_mm"], 0.10)

    def test_loud_value_error_rejections(self) -> None:
        """Verify invalid specs (including bad protuberance/angle/rack_tip_radius) are rejected loudly."""
        # Non-positive module, teeth, face width, helix angle outside (0, 45)
        with self.assertRaises(ValueError):
            gen.HelicalGearSpec(m_n_mm=0.0, z=18).validate()
        with self.assertRaises(ValueError):
            gen.HelicalGearSpec(m_n_mm=12.0, z=4).validate()
        with self.assertRaises(ValueError):
            gen.HelicalGearSpec(m_n_mm=12.0, z=18, face_width_mm=-10.0).validate()
        with self.assertRaises(ValueError):
            gen.HelicalGearSpec(m_n_mm=12.0, z=18, beta_deg=0.0).validate()
        with self.assertRaises(ValueError):
            gen.HelicalGearSpec(m_n_mm=12.0, z=18, beta_deg=45.0).validate()
        with self.assertRaises(ValueError):
            gen.HelicalGearSpec(m_n_mm=12.0, z=18, hand="neutral").validate()

        # Bad protuberance_mm, protuberance_angle_deg >= alpha_n_deg, invalid rack_tip_radius_mm
        with self.assertRaises(ValueError):
            gen.HelicalGearSpec(m_n_mm=12.0, z=18, protuberance_mm=-0.1).validate()
        with self.assertRaises(ValueError):
            gen.HelicalGearSpec(m_n_mm=12.0, z=18, protuberance_mm=5.0).validate()
        with self.assertRaises(ValueError):
            gen.HelicalGearSpec(m_n_mm=12.0, z=18, protuberance_mm=0.30, protuberance_angle_deg=20.0).validate()
        with self.assertRaises(ValueError):
            gen.HelicalGearSpec(m_n_mm=12.0, z=18, protuberance_mm=0.30, protuberance_angle_deg=0.0).validate()
        with self.assertRaises(ValueError):
            gen.HelicalGearSpec(m_n_mm=12.0, z=18, rack_tip_radius_mm=0.0).validate()
        with self.assertRaises(ValueError):
            gen.HelicalGearSpec(m_n_mm=12.0, z=18, rack_tip_radius_mm=9.0).validate()

        # Tooth tip pointing (extreme positive profile shift)
        with self.assertRaises(ValueError):
            gen.HelicalGearSpec(m_n_mm=12.0, z=12, profile_shift_x=1.8).validate()

        # Bore too large
        with self.assertRaises(ValueError):
            gen.HelicalGearSpec(m_n_mm=12.0, z=18, bore_diameter_mm=187.0).validate()

        # Same hand pair
        p = gen.HelicalGearSpec(m_n_mm=12.0, z=18, hand="right")
        w_same = gen.HelicalGearSpec(m_n_mm=12.0, z=68, hand="right")
        with self.assertRaises(ValueError):
            gen.HelicalGearPairSpec(pinion=p, wheel=w_same).resolved_pair()

        # Mismatched helix angle
        w_bad_beta = gen.HelicalGearSpec(m_n_mm=12.0, z=68, hand="left", beta_deg=8.0)
        with self.assertRaises(ValueError):
            gen.HelicalGearPairSpec(pinion=p, wheel=w_bad_beta).resolved_pair()

        # Tight centre distance causing radial/flank interference
        w_ok = gen.HelicalGearSpec(m_n_mm=12.0, z=68, hand="left")
        with self.assertRaises(ValueError):
            gen.HelicalGearPairSpec(pinion=p, wheel=w_ok, centre_distance_mm=510.0).resolved_pair()

        # Insufficient housing clearance
        with self.assertRaises(ValueError):
            gen.HelicalGearPairSpec(pinion=p, wheel=w_ok, housing_radial_clearance_mm=0.2).resolved_pair()

    def test_byte_identical_sha256_repeatability(self) -> None:
        """Two independent runs must produce byte-identical STLs and preflight JSON."""
        pair = gen.mn12_default_preset()
        with tempfile.TemporaryDirectory() as t1, tempfile.TemporaryDirectory() as t2:
            d1, d2 = pathlib.Path(t1), pathlib.Path(t2)
            r1 = gen.generate_pair_stls(pair, out_dir=d1, units="mm", n_axial=8, preflight_json_path=d1 / "p.json")
            r2 = gen.generate_pair_stls(pair, out_dir=d2, units="mm", n_axial=8, preflight_json_path=d2 / "p.json")
            for role in ("pinion", "wheel", "housing"):
                self.assertEqual(r1["stls"][role]["sha256"], r2["stls"][role]["sha256"])
                self.assertEqual(
                    (d1 / r1["stls"][role]["filename"]).read_bytes(),
                    (d2 / r2["stls"][role]["filename"]).read_bytes(),
                )
            self.assertEqual((d1 / "p.json").read_bytes(), (d2 / "p.json").read_bytes())


if __name__ == "__main__":
    unittest.main()
