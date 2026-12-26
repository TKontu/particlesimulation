#!/usr/bin/env python3
"""Offline unit test suite for scripts/generate_helical_gear_stl.py (M1-128, 0 GPU).

Authorship: LLM-built (R26/A152), not expert-reviewed.
Validates DIN 3960 / ISO 21771 formulas, M1-126 watertight 2-manifold STL intake contract,
helical twist & opposite hands, exact full-radius round root fillet (zero protuberance,
zero undercut), 3D meshing & housing clearances, loud ValueError rejections, and
byte-identical SHA-256 repeatability.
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


class TestHelicalGearSTL(unittest.TestCase):
    """Comprehensive unit tests for parametric Mn12 helical round-root gear STL generator."""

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

    def test_watertight_manifold_and_exact_volume_via_m126_validator(self) -> None:
        """Validate pinion, wheel, housing, bored gear, and ASCII STL through M1-126 validator."""
        pair = gen.mn12_default_preset()
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = pathlib.Path(tmp)
            report = gen.generate_pair_stls(pair, out_dir=out_dir, units="mm", n_axial=12)
            for role in ("pinion", "wheel", "housing"):
                rec = report["stls"][role]
                diag = rec["m1_126_intake_diagnostics"]
                self.assertTrue(diag["watertight"])
                self.assertEqual(diag["open_edges"], 0)
                self.assertEqual(diag["non_manifold_edges"], 0)
                self.assertEqual(diag["orientation_mismatches"], 0)
                self.assertEqual(diag["degenerate_triangles"], 0)
                self.assertGreater(diag["signed_volume_m3"], 0.0)
                # Analytic volume vs signed mesh volume (FP32 STL coords -> < 1e-4 rel err)
                self.assertLess(rec["volume_rel_err"], 5e-4, f"{role} volume error too large")

        # Also test through-bore gear + hollow housing shell + ASCII STL in metres
        bored_pinion = gen.HelicalGearSpec(
            m_n_mm=12.0,
            z=18,
            beta_deg=6.5,
            hand="right",
            face_width_mm=280.0,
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

    def test_full_radius_round_root_geometry(self) -> None:
        """Verify exact FP64 full-radius round root fillet: zero undercut, C^1 tangency, both regimes."""
        pair = gen.mn12_default_preset()
        pinion, wheel, _ = pair.resolved_pair()

        cases = [
            (pinion, "radial_below_base", 7.3471, 100.7784),
            (wheel, "involute_flank", 6.2180, 400.1504),
        ]
        for spec, expected_regime, expected_rho_mm, expected_rt_mm in cases:
            d = spec.derived()
            self.assertEqual(d["root_fillet_regime"], expected_regime)
            self.assertAlmostEqual(d["root_fillet_radius_mm"], expected_rho_mm, delta=0.002)
            self.assertAlmostEqual(d["root_fillet_tangency_radius_mm"], expected_rt_mm, delta=0.002)
            self.assertEqual(d["undercut_mm"], 0.0)

            r_f = d["r_f_m"]
            r_b = d["r_b_m"]
            r_t = d["root_fillet_tangency_radius_mm"] * 1e-3
            rho_f = d["root_fillet_radius_mm"] * 1e-3
            theta_space = math.pi / spec.z
            rc = r_f + rho_f
            cx = rc * math.cos(theta_space)
            cy = rc * math.sin(theta_space)

            if expected_regime == "radial_below_base":
                self.assertLessEqual(r_t, r_b + 1e-12)
            else:
                self.assertGreater(r_t, r_b)

            pts, meta = gen.build_gear_2d_profile(spec, n_root_fillet=12)
            n_tooth_poly = meta["n_tooth_poly"]
            n_per_tooth = meta["n_per_tooth_total"]

            # Tooth 0 +psi tangency point, interior round-root arc points, and Tooth 1 -psi tangency point
            t_plus = pts[n_tooth_poly - 1]
            arc_interior = pts[n_tooth_poly:n_per_tooth]
            t_next_minus = pts[n_per_tooth]
            arc_all = np.vstack([t_plus[None, :], arc_interior, t_next_minus[None, :]])

            # 1. Every point on the round root arc lies on the exact circle (C, rho_f) to < 1e-12 m
            dists = np.hypot(arc_all[:, 0] - cx, arc_all[:, 1] - cy)
            max_circle_err = float(np.max(np.abs(dists - rho_f)))
            self.assertLess(max_circle_err, 1e-12, f"{expected_regime}: circle err={max_circle_err}")

            # 2. Midpoint touches r = r_f at theta_space = pi / z to < 1e-12 m, and min radius >= r_f
            mid_pt = arc_all[len(arc_all) // 2]
            expected_mid = np.array([r_f * math.cos(theta_space), r_f * math.sin(theta_space)])
            self.assertLess(float(np.hypot(*(mid_pt - expected_mid))), 1e-12)
            arc_radii = np.hypot(arc_all[:, 0], arc_all[:, 1])
            self.assertGreaterEqual(float(np.min(arc_radii)), r_f - 1e-12)

            # 3. C^1 tangency at T_plus: |dot(n_circle, t_flank)| < 1e-9
            n_circle = np.array([(t_plus[0] - cx) / rho_f, (t_plus[1] - cy) / rho_f])
            psi_t = math.atan2(t_plus[1], t_plus[0])
            if expected_regime == "radial_below_base":
                t_flank = np.array([math.cos(psi_t), math.sin(psi_t)])
            else:
                alpha_t = math.acos(min(1.0, max(-1.0, r_b / r_t)))
                er = np.array([math.cos(psi_t), math.sin(psi_t)])
                et = np.array([-math.sin(psi_t), math.cos(psi_t)])
                t_flank = math.cos(alpha_t) * er - math.sin(alpha_t) * et
            self.assertLess(abs(float(np.dot(n_circle, t_flank))), 1e-9)

            # 4. Zero undercut: every flank vertex of tooth 0 has |angle| >= theoretical involute/radial psi(r)
            tooth_pts = pts[:n_tooth_poly]
            psi_base = d["psi_base_rad"]
            for p in tooth_pts:
                rp = math.hypot(p[0], p[1])
                if rp >= d["r_a_m"] - 1e-9:
                    continue  # tip arc
                ang = abs(math.atan2(p[1], p[0]))
                psi_theo = psi_base if rp <= r_b else psi_base - gen.inv(math.acos(min(1.0, max(-1.0, r_b / rp))))
                self.assertGreaterEqual(ang, psi_theo - 1e-11)

        # 5. Shifted z1=17 (x1=+0.30, x2=-0.30) round-root pair passes watertightness & 3D meshing clearance
        pair_z17 = gen.mn12_default_preset(z1=17, z2=65, x1=0.30, x2=-0.30)
        with tempfile.TemporaryDirectory() as tmp:
            rep17 = gen.generate_pair_stls(pair_z17, out_dir=pathlib.Path(tmp), units="mm", n_axial=8)
            for role in ("pinion", "wheel", "housing"):
                diag = rep17["stls"][role]["m1_126_intake_diagnostics"]
                self.assertTrue(diag["watertight"])
                self.assertEqual(diag["open_edges"], 0)
                self.assertEqual(diag["non_manifold_edges"], 0)
                self.assertEqual(diag["orientation_mismatches"], 0)
                self.assertEqual(diag["degenerate_triangles"], 0)
                self.assertGreater(diag["signed_volume_m3"], 0.0)
            self.assertFalse(rep17["meshing_clearance"]["overlap_detected"])
            self.assertGreater(rep17["meshing_clearance"]["min_normal_clearance_mm"], 0.10)

    def test_3d_meshing_and_housing_clearances(self) -> None:
        """Verify zero overlap and positive 3D clearance across axial slices & rotation angles."""
        pair = gen.mn12_default_preset()
        clr = gen.verify_pair_meshing_clearance(pair, n_axial_checks=5, n_angle_steps=12)
        self.assertFalse(clr["overlap_detected"])
        # Symmetric meshing places pinion tooth centred in wheel space:
        # each flank has theoretical transverse normal gap = 0.5 * j_t * cos(alpha_t) ~= 0.1409 mm
        # and 3D normal gap = 0.5 * j_t * cos(alpha_t) * cos(beta) ~= 0.1399 mm.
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
        """Verify invalid specs are rejected loudly with ValueError."""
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
        with self.assertRaises(ValueError):
            gen.HelicalGearSpec(m_n_mm=12.0, z=18, root_fillet_type="protuberance").validate()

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
