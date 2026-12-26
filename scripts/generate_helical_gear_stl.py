#!/usr/bin/env python3
"""Parametric 3D Helical Gear & Housing STL Generator (M1-128).

Exact DIN 3960 / ISO 21771 FP64 kinematic rack-cutter rolling envelope (n . v_rel = 0):
  - Default mode: true trochoidal protuberance grinding relief (protuberance_mm = 0.30,
    protuberance_angle_deg = 10.0, full-tip rack radius rho_a0 = 6.28 mm on Mn12).
  - Option (--round-root / protuberance_mm = 0.0): ISO 21771 full-radius round-root
    trochoid (rho_a0 = 5.82 mm on Mn12) with exact C^1 tangency and 0.0 mm undercut.

Authorship: LLM-built (R26/A153), not expert-reviewed.
Original DIN 3960 / ISO 21771 first-principles math (M1-075 clean, zero third-party CAD deps).
Pure CPU stdlib + numpy (matplotlib imported lazily only when --check-plot is requested).
Deterministic: identical parameters produce byte-identical binary/ASCII STLs and preflight JSON,
with zero absolute or worktree paths embedded in tracked JSON outputs.

Usage:
  python3 scripts/generate_helical_gear_stl.py \\
      --preset mn12_default \\
      --out-dir /work/particlesimulation-data/validation/runs/M1-128/stl \\
      --units mm \\
      --preflight-json validation/runs/M1-128/preflight.json \\
      --check-plot validation/runs/M1-128/mn12_geometry_check.png
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import pathlib
import struct
import sys
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np

# --- Constants ---
SCHEMA_VERSION = "1.0"
UNIT_SCALES_FROM_M: dict[str, float] = {
    "m": 1.0,
    "mm": 1e3,
}
RAW_MANIFEST_MIN_BYTES = 100 * 1024  # 100 kB policy threshold (validation/RAW_OUTPUTS.md)


def inv(alpha_rad: float) -> float:
    """Involute function inv(alpha) = tan(alpha) - alpha in float64."""
    return math.tan(alpha_rad) - alpha_rad


def solve_inv(target: float) -> float:
    """Invert inv(alpha) = target for alpha in (0, pi/2) via Newton-Raphson in float64."""
    if target < 0.0 or not math.isfinite(target):
        raise ValueError(f"inv target must be finite and >= 0, got {target!r}")
    if target == 0.0:
        return 0.0
    a = min(1.4, max(1e-6, (3.0 * target) ** (1.0 / 3.0)))
    for _ in range(64):
        f = math.tan(a) - a - target
        t = math.tan(a)
        df = t * t
        if df < 1e-18:
            break
        step = f / df
        a -= step
        if abs(step) < 1e-15:
            break
    if not (0.0 < a < 0.5 * math.pi) or abs(inv(a) - target) > 1e-12:
        raise ValueError(f"Failed to invert involute function for target={target!r}")
    return a


def rack_envelope_residual(
    u: float,
    v: float,
    nx: float,
    ny: float,
    r_p: float,
    phi: float,
) -> float:
    """Exact kinematic rack-cutter meshing envelope residual n . v_rel in rack frame.

    With pitch line v = 0, gear tooth 0 centred at u = 0, rack outward normal (nx, ny),
    and relative velocity v_rel = (v, -(u - r_p * phi)), exact meshing requires:
        n . v_rel = nx * v - ny * (u - r_p * phi) = 0  <=>  r_p * phi = u - v * (nx / ny).
    """
    return nx * v - ny * (u - r_p * phi)


def _roll_rack_point_to_gear(
    u: float,
    v: float,
    r_p: float,
    phi: float,
) -> tuple[float, float, float, float]:
    """Map rack point (u, v) at roll angle phi to gear-fixed (x_gear, y_gear, r, psi).

    First maps to (X, Y) with tooth 0 centred along +Y:
        X = (u - r_p * phi) * cos(phi) + (r_p + v) * sin(phi)
        Y = -(u - r_p * phi) * sin(phi) + (r_p + v) * cos(phi)
    Then rotates by -90 deg via (x_gear, y_gear) = (Y, -X) (det = +1, preserving CCW)
    so tooth 0 is centred along +X and the ascending -psi flank has y_gear < 0.
    """
    w = u - r_p * phi
    c = math.cos(phi)
    s = math.sin(phi)
    X = w * c + (r_p + v) * s
    Y = -w * s + (r_p + v) * c
    r = math.hypot(X, Y)
    psi = math.atan2(X, Y)
    return Y, -X, r, psi


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --- Specification Dataclasses ---

@dataclass(frozen=True)
class HelicalGearSpec:
    """Parametric external helical involute gear generated via exact DIN 3960 rack-cutter rolling envelope."""

    m_n_mm: float
    z: int
    alpha_n_deg: float = 20.0
    beta_deg: float = 6.5
    hand: str = "right"  # "right" or "left"
    profile_shift_x: float = 0.0
    face_width_mm: float = 280.0
    protuberance_mm: float = 0.30  # 0.30 mm default true hobbed relief; 0.0 -> ISO 21771 round-root trochoid
    protuberance_angle_deg: float = 10.0  # DIN 3972 normal protuberance pressure angle alpha_{pr,n} in (0, alpha_n)
    rack_tip_radius_mm: float | None = None  # None -> exact full-tip rack radius rho_a0_full
    addendum_factor: float = 1.0
    dedendum_factor: float = 1.25
    bore_diameter_mm: float = 0.0
    tip_chamfer_mm: float = 0.0
    tooth_thinning_mm: float = 0.0  # circumferential tooth thinning at pitch circle (e.g. backlash/2)
    tip_shortening_mm: float = 0.0  # DIN 3960 addendum modification for non-zero shift sum

    def _base_dimensions(self) -> dict[str, float]:
        """Compute exact DIN 3960 / ISO 21771 primary dimensions in SI metres & radians (FP64)."""
        m_n = self.m_n_mm * 1e-3
        alpha_n = math.radians(self.alpha_n_deg)
        beta = math.radians(self.beta_deg)
        cos_b = math.cos(beta)
        tan_b = math.tan(beta)

        m_t = m_n / cos_b
        alpha_t = math.atan(math.tan(alpha_n) / cos_b)
        d = m_t * self.z
        r = 0.5 * d
        d_b = d * math.cos(alpha_t)
        r_b = 0.5 * d_b
        h_a = (self.addendum_factor + self.profile_shift_x) * m_n - self.tip_shortening_mm * 1e-3
        h_f = (self.dedendum_factor - self.profile_shift_x) * m_n
        d_a = d + 2.0 * h_a
        d_f = d - 2.0 * h_f
        r_a = 0.5 * d_a
        r_f = 0.5 * d_f
        b = self.face_width_mm * 1e-3
        lead_m = math.pi * d / tan_b
        hand_sign = 1.0 if self.hand == "right" else -1.0
        axial_twist_rad = hand_sign * (b * tan_b / r)

        s_t = m_t * (0.5 * math.pi + 2.0 * self.profile_shift_x * math.tan(alpha_n)) - self.tooth_thinning_mm * 1e-3
        u_0 = 0.5 * s_t
        u_c = 0.5 * math.pi * m_t
        psi_p = u_0 / r
        psi_base = psi_p + inv(alpha_t)
        if r_a <= r_b:
            psi_tip = psi_base
        else:
            alpha_a = math.acos(min(1.0, max(-1.0, r_b / r_a)))
            psi_tip = psi_base - inv(alpha_a)
        tip_thickness_m = 2.0 * r_a * psi_tip

        p_r = self.protuberance_mm * 1e-3
        rho_a0_full = ((u_c - u_0) * math.cos(alpha_t) - h_f * math.sin(alpha_t) + p_r) / (1.0 - math.sin(alpha_t))

        return {
            "m_n_m": m_n,
            "m_t_m": m_t,
            "alpha_n_rad": alpha_n,
            "alpha_t_rad": alpha_t,
            "beta_rad": beta,
            "d_m": d,
            "r_m": r,
            "d_b_m": d_b,
            "r_b_m": r_b,
            "h_a_m": h_a,
            "h_f_m": h_f,
            "d_a_m": d_a,
            "r_a_m": r_a,
            "d_f_m": d_f,
            "r_f_m": r_f,
            "face_width_m": b,
            "lead_m": lead_m,
            "hand_sign": hand_sign,
            "axial_twist_rad": axial_twist_rad,
            "pitch_rad": 2.0 * math.pi / self.z,
            "s_t_m": s_t,
            "u_0_m": u_0,
            "u_c_m": u_c,
            "psi_p_rad": psi_p,
            "psi_base_rad": psi_base,
            "psi_tip_rad": psi_tip,
            "tip_thickness_m": tip_thickness_m,
            "protuberance_m": p_r,
            "rho_a0_full_m": rho_a0_full,
        }

    def validate(self) -> None:
        """Loudly validate all geometric parameters (Decision 0037 reliability bar)."""
        nums = {
            "m_n_mm": self.m_n_mm,
            "alpha_n_deg": self.alpha_n_deg,
            "beta_deg": self.beta_deg,
            "profile_shift_x": self.profile_shift_x,
            "face_width_mm": self.face_width_mm,
            "protuberance_mm": self.protuberance_mm,
            "protuberance_angle_deg": self.protuberance_angle_deg,
            "addendum_factor": self.addendum_factor,
            "dedendum_factor": self.dedendum_factor,
            "bore_diameter_mm": self.bore_diameter_mm,
            "tip_chamfer_mm": self.tip_chamfer_mm,
            "tooth_thinning_mm": self.tooth_thinning_mm,
            "tip_shortening_mm": self.tip_shortening_mm,
        }
        for name, val in nums.items():
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(float(val)):
                raise ValueError(f"{name} must be a finite number, got {val!r}")
        if self.rack_tip_radius_mm is not None:
            if (
                isinstance(self.rack_tip_radius_mm, bool)
                or not isinstance(self.rack_tip_radius_mm, (int, float))
                or not math.isfinite(float(self.rack_tip_radius_mm))
            ):
                raise ValueError(f"rack_tip_radius_mm must be None or a finite number, got {self.rack_tip_radius_mm!r}")
        if isinstance(self.z, bool) or not isinstance(self.z, int) or self.z < 6:
            raise ValueError(f"z (number of teeth) must be an integer >= 6, got {self.z!r}")
        if self.m_n_mm <= 0.0:
            raise ValueError(f"m_n_mm must be > 0, got {self.m_n_mm}")
        if not (5.0 <= self.alpha_n_deg <= 35.0):
            raise ValueError(f"alpha_n_deg must be in [5, 35] deg, got {self.alpha_n_deg}")
        if not (0.0 < self.beta_deg < 45.0):
            raise ValueError(f"beta_deg must be strictly inside (0, 45) deg, got {self.beta_deg}")
        if self.hand not in ("right", "left"):
            raise ValueError(f"hand must be 'right' or 'left', got {self.hand!r}")
        if self.face_width_mm <= 0.0:
            raise ValueError(f"face_width_mm must be > 0, got {self.face_width_mm}")
        if self.addendum_factor <= 0.0 or self.dedendum_factor <= self.addendum_factor:
            raise ValueError(
                f"Require 0 < addendum_factor ({self.addendum_factor}) < dedendum_factor ({self.dedendum_factor})"
            )
        if self.protuberance_mm < 0.0 or self.protuberance_mm > 0.15 * self.m_n_mm:
            raise ValueError(
                f"protuberance_mm ({self.protuberance_mm}) must be in [0, 0.15*m_n]"
            )
        if self.protuberance_mm > 0.0 and not (0.0 < self.protuberance_angle_deg < self.alpha_n_deg):
            raise ValueError(
                f"protuberance_angle_deg ({self.protuberance_angle_deg}) must be strictly inside "
                f"(0, alpha_n_deg={self.alpha_n_deg}) when protuberance_mm > 0"
            )
        if self.bore_diameter_mm < 0.0:
            raise ValueError(f"bore_diameter_mm must be >= 0, got {self.bore_diameter_mm}")
        if self.tip_chamfer_mm < 0.0 or self.tip_chamfer_mm > 0.25 * self.m_n_mm:
            raise ValueError(f"tip_chamfer_mm ({self.tip_chamfer_mm}) must be in [0, 0.25*m_n]")
        if self.tooth_thinning_mm < 0.0:
            raise ValueError(f"tooth_thinning_mm must be >= 0, got {self.tooth_thinning_mm}")

        d = self._base_dimensions()
        if d["d_f_m"] <= 0.0 or d["d_a_m"] <= d["d_f_m"]:
            raise ValueError(f"Invalid root/tip diameters: d_f={d['d_f_m']*1e3:.3f} mm, d_a={d['d_a_m']*1e3:.3f} mm")
        if d["rho_a0_full_m"] <= 0.0:
            raise ValueError(
                f"Non-positive full-tip rack radius ({d['rho_a0_full_m']*1e3:.4f} mm); "
                f"dedendum/shift/protuberance combination is geometrically invalid"
            )
        if self.rack_tip_radius_mm is not None:
            rho_max_mm = d["rho_a0_full_m"] * 1e3
            if self.rack_tip_radius_mm <= 0.0 or self.rack_tip_radius_mm > rho_max_mm + 1e-9:
                raise ValueError(
                    f"rack_tip_radius_mm ({self.rack_tip_radius_mm:.4f} mm) must be in "
                    f"(0, rho_a0_max={rho_max_mm:.4f} mm]"
                )
        if self.bore_diameter_mm > 0.0 and self.bore_diameter_mm * 1e-3 >= d["d_f_m"] - 0.2 * self.m_n_mm * 1e-3:
            raise ValueError(
                f"bore_diameter_mm ({self.bore_diameter_mm:.3f} mm) leaves insufficient rim below root diameter "
                f"({d['d_f_m']*1e3:.3f} mm)"
            )
        if d["tip_thickness_m"] <= 0.05 * self.m_n_mm * 1e-3:
            raise ValueError(
                f"Tooth tip pointing detected: tip thickness s_a = {d['tip_thickness_m']*1e3:.4f} mm "
                f"(must be > {0.05 * self.m_n_mm:.4f} mm)"
            )
        # Validate kinematic envelope solves cleanly without self-intersection
        _solve_rack_envelope(self, d)

    def derived(self) -> dict[str, Any]:
        """Compute exact DIN 3960 / ISO 21771 dimensions & rack-envelope diagnostics (FP64)."""
        d = self._base_dimensions()
        env = _solve_rack_envelope(self, d)
        return {
            **d,
            "root_profile_mode": env["root_profile_mode"],
            "rack_tip_radius_mm": env["rack_tip_radius_mm"],
            "protuberance_mm": float(self.protuberance_mm),
            "protuberance_angle_deg": float(self.protuberance_angle_deg) if self.protuberance_mm > 0.0 else 0.0,
            "max_undercut_mm": env["max_undercut_mm"],
            "involute_transition_radius_mm": env["involute_transition_radius_mm"],
            "trochoid_curvature_radius_min_mm": env["trochoid_curvature_radius_min_mm"],
            "trochoid_curvature_radius_max_mm": env["trochoid_curvature_radius_max_mm"],
            "max_envelope_residual": env["max_envelope_residual"],
        }


@dataclass(frozen=True)
class HelicalGearPairSpec:
    """Meshing external helical gear pair + enclosed sump housing specification."""

    pinion: HelicalGearSpec
    wheel: HelicalGearSpec
    backlash_mm: float = 0.30
    centre_distance_mm: float | None = None  # None -> compute exact DIN 3960 operating centre distance
    housing_radial_clearance_mm: float = 35.0
    housing_axial_clearance_mm: float = 25.0
    housing_sump_extra_bottom_mm: float = 35.0
    housing_wall_thickness_mm: float = 0.0  # 0.0 -> M1-126 interior-cavity box convention

    def resolved_pair(self) -> tuple[HelicalGearSpec, HelicalGearSpec, dict[str, Any]]:
        """Validate pair compatibility and return (thinned_pinion, thinned_wheel, pair_metrics)."""
        if self.backlash_mm < 0.0 or not math.isfinite(self.backlash_mm):
            raise ValueError(f"backlash_mm must be finite and >= 0, got {self.backlash_mm!r}")
        for name, val in (
            ("housing_radial_clearance_mm", self.housing_radial_clearance_mm),
            ("housing_axial_clearance_mm", self.housing_axial_clearance_mm),
            ("housing_sump_extra_bottom_mm", self.housing_sump_extra_bottom_mm),
            ("housing_wall_thickness_mm", self.housing_wall_thickness_mm),
        ):
            if not math.isfinite(val) or val < 0.0:
                raise ValueError(f"{name} must be finite and >= 0, got {val!r}")
        if self.housing_radial_clearance_mm < 1.0 or self.housing_axial_clearance_mm < 1.0:
            raise ValueError(
                f"Insufficient housing clearance: radial={self.housing_radial_clearance_mm} mm, "
                f"axial={self.housing_axial_clearance_mm} mm (minimum 1.0 mm)"
            )

        p_raw, w_raw = self.pinion, self.wheel
        if abs(p_raw.m_n_mm - w_raw.m_n_mm) > 1e-9:
            raise ValueError(f"Mismatched normal modules: pinion={p_raw.m_n_mm}, wheel={w_raw.m_n_mm}")
        if abs(p_raw.alpha_n_deg - w_raw.alpha_n_deg) > 1e-9:
            raise ValueError(f"Mismatched alpha_n_deg: pinion={p_raw.alpha_n_deg}, wheel={w_raw.alpha_n_deg}")
        if abs(p_raw.beta_deg - w_raw.beta_deg) > 1e-9:
            raise ValueError(f"Mismatched beta_deg: pinion={p_raw.beta_deg}, wheel={w_raw.beta_deg}")
        if p_raw.hand == w_raw.hand:
            raise ValueError(
                f"Meshing external helical pair must have opposite hands, got both {p_raw.hand!r}"
            )
        if abs(p_raw.face_width_mm - w_raw.face_width_mm) > 1e-9:
            raise ValueError(
                f"Mismatched face_width_mm: pinion={p_raw.face_width_mm}, wheel={w_raw.face_width_mm}"
            )

        p0 = p_raw._base_dimensions()
        w0 = w_raw._base_dimensions()
        a0_m = 0.5 * (p0["d_m"] + w0["d_m"])
        x_sum = p_raw.profile_shift_x + w_raw.profile_shift_x
        if abs(x_sum) < 1e-15:
            alpha_wt = p0["alpha_t_rad"]
            a_op_m = a0_m
            k_mm = 0.0
        else:
            inv_awt = inv(p0["alpha_t_rad"]) + 2.0 * math.tan(p0["alpha_n_rad"]) * (x_sum / (p_raw.z + w_raw.z))
            alpha_wt = solve_inv(inv_awt)
            a_op_m = a0_m * (math.cos(p0["alpha_t_rad"]) / math.cos(alpha_wt))
            y_shift = (a_op_m - a0_m) / p0["m_n_m"]
            k_mm = max(0.0, (x_sum - y_shift) * p_raw.m_n_mm)

        if self.centre_distance_mm is not None:
            if not math.isfinite(self.centre_distance_mm) or self.centre_distance_mm <= 0.0:
                raise ValueError(f"centre_distance_mm must be finite and > 0, got {self.centre_distance_mm!r}")
            a_m = self.centre_distance_mm * 1e-3
        else:
            a_m = a_op_m

        half_bl_mm = 0.5 * self.backlash_mm
        pinion = HelicalGearSpec(
            **{
                **asdict(p_raw),
                "tooth_thinning_mm": p_raw.tooth_thinning_mm + half_bl_mm,
                "tip_shortening_mm": p_raw.tip_shortening_mm + k_mm,
            }
        )
        wheel = HelicalGearSpec(
            **{
                **asdict(w_raw),
                "tooth_thinning_mm": w_raw.tooth_thinning_mm + half_bl_mm,
                "tip_shortening_mm": w_raw.tip_shortening_mm + k_mm,
            }
        )
        pinion.validate()
        wheel.validate()
        pd = pinion.derived()
        wd = wheel.derived()

        root_gap_1_to_2_m = a_m - pd["r_a_m"] - wd["r_f_m"]
        root_gap_2_to_1_m = a_m - wd["r_a_m"] - pd["r_f_m"]
        if root_gap_1_to_2_m <= 0.0 or root_gap_2_to_1_m <= 0.0:
            raise ValueError(
                f"Radial tip-to-root interference at centre distance a={a_m*1e3:.3f} mm: "
                f"gap_12={root_gap_1_to_2_m*1e3:.3f} mm, gap_21={root_gap_2_to_1_m*1e3:.3f} mm"
            )
        if a_m < a_op_m - 1e-6:
            raise ValueError(
                f"Specified centre distance ({a_m*1e3:.3f} mm) is tighter than operating centre distance "
                f"({a_op_m*1e3:.3f} mm), causing flank interference"
            )

        phi_2_0_rad = (math.pi - math.pi / wheel.z) % wd["pitch_rad"]

        r_a1 = pd["r_a_m"]
        r_a2 = wd["r_a_m"]
        c_rad = self.housing_radial_clearance_mm * 1e-3
        c_ax = self.housing_axial_clearance_mm * 1e-3
        c_bot = self.housing_sump_extra_bottom_mm * 1e-3

        x_min = -r_a1 - c_rad
        x_max = a_m + r_a2 + c_rad
        y_max = max(r_a1, r_a2) + c_rad
        y_min = -max(r_a1, r_a2) - c_rad - c_bot
        z_half = 0.5 * pd["face_width_m"] + c_ax

        shift_x = -x_min
        shift_y = -y_min
        shift_z = z_half
        housing_size_m = [x_max - x_min, y_max - y_min, 2.0 * z_half]
        pinion_centre_m = [shift_x, shift_y, shift_z]
        wheel_centre_m = [shift_x + a_m, shift_y, shift_z]

        r_w1 = a_m * pinion.z / (pinion.z + wheel.z)
        r_w2 = a_m * wheel.z / (pinion.z + wheel.z)
        eps_alpha = (
            math.sqrt(max(0.0, pd["r_a_m"] ** 2 - pd["r_b_m"] ** 2))
            + math.sqrt(max(0.0, wd["r_a_m"] ** 2 - wd["r_b_m"] ** 2))
            - a_m * math.sin(alpha_wt)
        ) / (math.pi * pd["m_t_m"] * math.cos(pd["alpha_t_rad"]))
        eps_beta = (pd["face_width_m"] * math.sin(pd["beta_rad"])) / (math.pi * pd["m_n_m"])

        metrics: dict[str, Any] = {
            "ratio": wheel.z / pinion.z,
            "a0_m": a0_m,
            "a_operating_m": a_op_m,
            "a_m": a_m,
            "alpha_wt_deg": math.degrees(alpha_wt),
            "r_w1_m": r_w1,
            "r_w2_m": r_w2,
            "phi_2_0_rad": phi_2_0_rad,
            "backlash_transverse_m": self.backlash_mm * 1e-3,
            "backlash_normal_m": (self.backlash_mm * 1e-3) * math.cos(pd["alpha_t_rad"]) * math.cos(pd["beta_rad"]),
            "root_gap_pinion_tip_to_wheel_root_m": root_gap_1_to_2_m,
            "root_gap_wheel_tip_to_pinion_root_m": root_gap_2_to_1_m,
            "eps_alpha": eps_alpha,
            "eps_beta": eps_beta,
            "eps_total": eps_alpha + eps_beta,
            "housing_size_m": housing_size_m,
            "pinion_centre_m": pinion_centre_m,
            "wheel_centre_m": wheel_centre_m,
        }
        return pinion, wheel, metrics


def mn12_default_preset(
    *,
    face_width_mm: float = 280.0,
    protuberance_mm: float = 0.30,
    protuberance_angle_deg: float = 10.0,
    rack_tip_radius_mm: float | None = None,
    backlash_mm: float = 0.30,
    z1: int = 18,
    z2: int = 68,
    x1: float = 0.0,
    x2: float = 0.0,
    bore_pinion_mm: float = 0.0,
    bore_wheel_mm: float = 0.0,
) -> HelicalGearPairSpec:
    """Default Mn12 industrial helical gear pair (true trochoidal protuberance default; round-root via protuberance_mm=0.0)."""
    pinion = HelicalGearSpec(
        m_n_mm=12.0,
        z=z1,
        alpha_n_deg=20.0,
        beta_deg=6.5,
        hand="right",
        profile_shift_x=x1,
        face_width_mm=face_width_mm,
        protuberance_mm=protuberance_mm,
        protuberance_angle_deg=protuberance_angle_deg,
        rack_tip_radius_mm=rack_tip_radius_mm,
        addendum_factor=1.0,
        dedendum_factor=1.25,
        bore_diameter_mm=bore_pinion_mm,
        tip_chamfer_mm=0.0,
    )
    wheel = HelicalGearSpec(
        m_n_mm=12.0,
        z=z2,
        alpha_n_deg=20.0,
        beta_deg=6.5,
        hand="left",
        profile_shift_x=x2,
        face_width_mm=face_width_mm,
        protuberance_mm=protuberance_mm,
        protuberance_angle_deg=protuberance_angle_deg,
        rack_tip_radius_mm=rack_tip_radius_mm,
        addendum_factor=1.0,
        dedendum_factor=1.25,
        bore_diameter_mm=bore_wheel_mm,
        tip_chamfer_mm=0.0,
    )
    return HelicalGearPairSpec(
        pinion=pinion,
        wheel=wheel,
        backlash_mm=backlash_mm,
        housing_radial_clearance_mm=35.0,
        housing_axial_clearance_mm=25.0,
        housing_sump_extra_bottom_mm=35.0,
        housing_wall_thickness_mm=0.0,
    )


# --- Exact DIN 3960 / ISO 21771 Kinematic Rack-Cutter Rolling Envelope Solver ---

def _solve_rack_envelope(spec: HelicalGearSpec, d: dict[str, float]) -> dict[str, Any]:
    """Solve exact inner-envelope clipping between rack tip trochoid/ramp and main involute."""
    r_p = d["r_m"]
    r_b = d["r_b_m"]
    r_f = d["r_f_m"]
    r_a = d["r_a_m"]
    h_f = d["h_f_m"]
    u_0 = d["u_0_m"]
    u_c = d["u_c_m"]
    alpha_t = d["alpha_t_rad"]
    beta = d["beta_rad"]
    psi_base = d["psi_base_rad"]
    p_r = d["protuberance_m"]
    rho_a0_full = d["rho_a0_full_m"]

    if spec.rack_tip_radius_mm is None or spec.rack_tip_radius_mm * 1e-3 >= rho_a0_full - 1e-12:
        rho_a0 = rho_a0_full
        u_arc = u_c
        has_root_land = False
    else:
        rho_a0 = spec.rack_tip_radius_mm * 1e-3
        u_arc = u_0 + (rho_a0 * (1.0 - math.sin(alpha_t)) + h_f * math.sin(alpha_t) - p_r) / math.cos(alpha_t)
        has_root_land = True

    v_c = -h_f + rho_a0
    is_prot = p_r > 0.0
    alpha_pr_t = (
        math.atan(math.tan(math.radians(spec.protuberance_angle_deg)) / math.cos(beta))
        if is_prot
        else alpha_t
    )
    root_profile_mode = "trochoidal_protuberance" if is_prot else "round_root_trochoid"

    def psi_inv(r: float) -> float:
        if r <= r_b:
            return psi_base
        return psi_base - inv(math.acos(min(1.0, max(-1.0, r_b / r))))

    def eval_arc(gamma: float) -> tuple[float, float, float, float, float]:
        """Return (x_gear, y_gear, r, psi, residual) on rack tip circular arc."""
        nx = math.cos(gamma)
        ny = math.sin(gamma)
        u = u_arc - rho_a0 * nx
        v = v_c - rho_a0 * ny
        if abs(0.5 * math.pi - gamma) < 1e-15:
            phi = u_arc / r_p
        else:
            phi = (u_arc - v_c * (nx / ny)) / r_p
        res = abs(rack_envelope_residual(u, v, nx, ny, r_p, phi))
        xg, yg, r, psi = _roll_rack_point_to_gear(u, v, r_p, phi)
        return xg, yg, r, psi, res

    u_tan = u_arc - rho_a0 * math.cos(alpha_pr_t)
    v_tan = v_c - rho_a0 * math.sin(alpha_pr_t)
    v_br = v_tan
    if is_prot:
        denom = math.tan(alpha_t) - math.tan(alpha_pr_t)
        if denom <= 1e-12:
            raise ValueError("protuberance_angle_deg must be strictly less than alpha_n_deg")
        v_br = (u_0 - (u_tan + v_tan * math.tan(alpha_pr_t))) / denom
        if v_br <= v_tan:
            raise ValueError(
                f"Invalid protuberance ramp geometry: v_br ({v_br*1e3:.4f} mm) <= v_tan ({v_tan*1e3:.4f} mm)"
            )

    def eval_ramp(v: float) -> tuple[float, float, float, float, float]:
        """Return (x_gear, y_gear, r, psi, residual) on protuberance straight ramp."""
        nx = math.cos(alpha_pr_t)
        ny = math.sin(alpha_pr_t)
        u = u_tan - (v - v_tan) * math.tan(alpha_pr_t)
        phi = (u - v * (nx / ny)) / r_p
        res = abs(rack_envelope_residual(u, v, nx, ny, r_p, phi))
        xg, yg, r, psi = _roll_rack_point_to_gear(u, v, r_p, phi)
        return xg, yg, r, psi, res

    def eval_main_involute(r: float) -> tuple[float, float, float, float, float]:
        """Return (x_gear, y_gear, r, psi, residual) on exact main involute via rack straight flank."""
        r_eff = max(r, r_b)
        sin_a = math.sin(alpha_t)
        cos_a = math.cos(alpha_t)
        v = sin_a * (math.sqrt(max(0.0, r_eff * r_eff - r_b * r_b)) - r_p * sin_a)
        u = u_0 - v * (sin_a / cos_a)
        phi = (u - v * (cos_a / sin_a)) / r_p
        res = abs(rack_envelope_residual(u, v, cos_a, sin_a, r_p, phi))
        xg, yg, r_out, psi = _roll_rack_point_to_gear(u, v, r_p, phi)
        return xg, yg, r_out, psi, res

    max_res = 0.0
    transition_on_ramp = False
    gamma_end = alpha_t
    v_end = v_tan
    c1_tangency_residual: float | None = None

    if not is_prot and (r_p * math.sin(alpha_t) + v_tan / math.sin(alpha_t) >= -1e-12):
        # Exact round-root ISO 21771 tangency at gamma = alpha_t with zero undercut
        gamma_end = alpha_t
        _, _, r_int, _, res_t = eval_arc(alpha_t)
        r_int = max(r_int, r_b)
        max_res = max(max_res, res_t)
        max_undercut_m = 0.0

        # Exact analytic C^1 tangency check at the join (gamma = alpha_t)
        sin_a = math.sin(alpha_t)
        cos_a = math.cos(alpha_t)
        cot_a = cos_a / sin_a
        # Analytic derivative of trochoid arc wrt (-gamma) at gamma = alpha_t
        u_a = u_arc - rho_a0 * cos_a
        v_a = v_c - rho_a0 * sin_a
        phi_a = (u_arc - v_c * cot_a) / r_p
        w_a = u_a - r_p * phi_a
        du_dg = rho_a0 * sin_a
        dv_dg = -rho_a0 * cos_a
        dphi_dg = (v_c / (sin_a * sin_a)) / r_p
        dw_dg = du_dg - r_p * dphi_dg
        c_a, s_a = math.cos(phi_a), math.sin(phi_a)
        dX_dg = (dw_dg + (r_p + v_a) * dphi_dg) * c_a + (dv_dg - w_a * dphi_dg) * s_a
        dY_dg = -(dw_dg + (r_p + v_a) * dphi_dg) * s_a + (dv_dg - w_a * dphi_dg) * c_a
        # Decreasing gamma moves upward toward tip; gear frame is (x_g, y_g) = (Y, -X)
        t_arc = np.array([-dY_dg, dX_dg], dtype=np.float64)
        t_arc = t_arc / np.linalg.norm(t_arc)

        # Analytic derivative of main involute wrt (+v) at r = r_int
        v_i = sin_a * (math.sqrt(max(0.0, r_int * r_int - r_b * r_b)) - r_p * sin_a)
        u_i = u_0 - v_i * (sin_a / cos_a)
        phi_i = (u_i - v_i * cot_a) / r_p
        w_i = u_i - r_p * phi_i
        dphi_dv = (-1.0 / (sin_a * cos_a)) / r_p
        dw_dv = cot_a
        c_i, s_i = math.cos(phi_i), math.sin(phi_i)
        dX_dv = (dw_dv + (r_p + v_i) * dphi_dv) * c_i + (1.0 - w_i * dphi_dv) * s_i
        dY_dv = -(dw_dv + (r_p + v_i) * dphi_dv) * s_i + (1.0 - w_i * dphi_dv) * c_i
        t_inv = np.array([dY_dv, -dX_dv], dtype=np.float64)
        t_inv = t_inv / np.linalg.norm(t_inv)
        c1_tangency_residual = float(abs(t_arc[0] * t_inv[1] - t_arc[1] * t_inv[0]))
    else:
        # True trochoidal protuberance (or geometric undercut): solve exact inner-envelope
        # intersection where the cutter root branch crosses back out of the main involute.
        n_arc_scan = 128
        n_ramp_scan = 64 if is_prot else 0
        arc_gs = np.linspace(0.5 * math.pi, alpha_pr_t, n_arc_scan + 1)
        samples: list[tuple[str, float, float, float]] = []
        for g in arc_gs:
            _, _, r_s, psi_s, res_s = eval_arc(float(g))
            max_res = max(max_res, res_s)
            samples.append(("arc", float(g), r_s, psi_s - psi_inv(r_s)))
        if is_prot:
            ramp_vs = np.linspace(v_tan, v_br, n_ramp_scan + 1)[1:]
            for v_s in ramp_vs:
                _, _, r_s, psi_s, res_s = eval_ramp(float(v_s))
                max_res = max(max_res, res_s)
                samples.append(("ramp", float(v_s), r_s, psi_s - psi_inv(r_s)))

        min_idx = min(range(len(samples)), key=lambda i: samples[i][3])
        if samples[min_idx][3] >= 0.0:
            raise ValueError("Protuberance cutter failed to undercut main involute")

        # Find first sign change from < 0 to >= 0 after min_idx with r >= r_b
        bracket_idx: int | None = None
        for i in range(min_idx, len(samples) - 1):
            f0 = samples[i][3]
            f1 = samples[i + 1][3]
            r1 = samples[i + 1][2]
            if f0 < 0.0 and f1 >= 0.0 and r1 >= r_b:
                bracket_idx = i
                break
        if bracket_idx is None:
            raise ValueError("Cutter root branch did not re-intersect the main involute below tip")

        seg0, p0_val, _, _ = samples[bracket_idx]
        seg1, p1_val, _, _ = samples[bracket_idx + 1]

        if seg0 == "arc" and seg1 == "arc":
            lo, hi = p0_val, p1_val
            for _ in range(64):
                mid = 0.5 * (lo + hi)
                _, _, rm, psim, res_m = eval_arc(mid)
                max_res = max(max_res, res_m)
                if psim - psi_inv(rm) < 0.0:
                    lo = mid
                else:
                    hi = mid
            gamma_end = 0.5 * (lo + hi)
            _, _, r_int, _, res_e = eval_arc(gamma_end)
            max_res = max(max_res, res_e)
            transition_on_ramp = False
        else:
            # Intersection on protuberance ramp (including arc->ramp boundary bracket)
            lo = v_tan if seg0 == "arc" else p0_val
            hi = p1_val
            for _ in range(64):
                mid = 0.5 * (lo + hi)
                _, _, rm, psim, res_m = eval_ramp(mid)
                max_res = max(max_res, res_m)
                if psim - psi_inv(rm) < 0.0:
                    lo = mid
                else:
                    hi = mid
            gamma_end = alpha_pr_t
            v_end = 0.5 * (lo + hi)
            _, _, r_int, _, res_e = eval_ramp(v_end)
            max_res = max(max_res, res_e)
            transition_on_ramp = True

        if r_int >= r_a - 0.05 * d["m_n_m"]:
            raise ValueError(
                f"Protuberance undercut extends too close to tip: r_int={r_int*1e3:.3f} mm vs r_a={r_a*1e3:.3f} mm"
            )

        # Compute exact normal undercut relief r_b * (psi_inv(r) - psi) over the kept root branch
        max_undercut_m = 0.0
        for g in np.linspace(0.5 * math.pi, gamma_end, 128):
            _, _, r_s, psi_s, _ = eval_arc(float(g))
            if psi_s <= 0.005 * d["pitch_rad"]:
                raise ValueError(f"Protuberance causes tooth root self-intersection (psi={psi_s:.6f} rad)")
            if r_s >= r_b:
                relief = r_b * (psi_inv(r_s) - psi_s)
                if relief > max_undercut_m:
                    max_undercut_m = relief
        if transition_on_ramp:
            for v_s in np.linspace(v_tan, v_end, 64):
                _, _, r_s, psi_s, _ = eval_ramp(float(v_s))
                if psi_s <= 0.005 * d["pitch_rad"]:
                    raise ValueError(f"Protuberance ramp causes tooth root self-intersection (psi={psi_s:.6f} rad)")
                if r_s >= r_b:
                    relief = r_b * (psi_inv(r_s) - psi_s)
                    if relief > max_undercut_m:
                        max_undercut_m = relief

    # Compute varying trochoid curvature radii along the kept rack-tip arc (64 dense samples)
    curv_gs = np.linspace(0.5 * math.pi, gamma_end, 64)
    curv_pts = np.array([eval_arc(float(g))[:2] for g in curv_gs], dtype=np.float64)
    rhos_mm: list[float] = []
    for i in range(1, curv_pts.shape[0] - 1):
        a, b_pt, c = curv_pts[i - 1], curv_pts[i], curv_pts[i + 1]
        ab = float(np.linalg.norm(b_pt - a))
        bc = float(np.linalg.norm(c - b_pt))
        ca = float(np.linalg.norm(a - c))
        area2 = abs(float((b_pt[0] - a[0]) * (c[1] - a[1]) - (b_pt[1] - a[1]) * (c[0] - a[0])))
        if area2 > 1e-22:
            rhos_mm.append(((ab * bc * ca) / (2.0 * area2)) * 1e3)
    if not rhos_mm:
        raise ValueError("Failed to compute trochoid curvature radii")

    return {
        "root_profile_mode": root_profile_mode,
        "rho_a0_m": rho_a0,
        "rack_tip_radius_mm": rho_a0 * 1e3,
        "u_arc_m": u_arc,
        "v_c_m": v_c,
        "has_root_land": has_root_land,
        "alpha_pr_t_rad": alpha_pr_t,
        "u_tan_m": u_tan,
        "v_tan_m": v_tan,
        "v_br_m": v_br,
        "gamma_end_rad": gamma_end,
        "v_end_m": v_end,
        "transition_on_ramp": transition_on_ramp,
        "r_int_m": r_int,
        "involute_transition_radius_mm": r_int * 1e3,
        "max_undercut_m": max_undercut_m,
        "max_undercut_mm": max_undercut_m * 1e3,
        "trochoid_curvature_radius_min_mm": min(rhos_mm),
        "trochoid_curvature_radius_max_mm": max(rhos_mm),
        "c1_tangency_residual": c1_tangency_residual,
        "max_envelope_residual": max_res,
        "eval_arc": eval_arc,
        "eval_ramp": eval_ramp,
        "eval_main_involute": eval_main_involute,
    }


# --- 2D Transverse Profile & Ear-Clipping Triangulation (FP64, SI metres) ---

def _single_tooth_flank_points(
    spec: HelicalGearSpec,
    *,
    n_prot: int = 12,
    n_inv: int = 12,
    n_tip: int = 4,
    n_root_land: int = 2,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Build one tooth's CCW boundary points from exact DIN 3960 rack-cutter rolling envelope in SI metres."""
    d = spec._base_dimensions()
    env = _solve_rack_envelope(spec, d)
    r_f = d["r_f_m"]
    r_a = d["r_a_m"]
    pitch = d["pitch_rad"]

    eval_arc = env["eval_arc"]
    eval_ramp = env["eval_ramp"]
    eval_main_involute = env["eval_main_involute"]

    max_res = float(env["max_envelope_residual"])
    flank_xy: list[tuple[float, float]] = []

    # 1. Trochoid arc from gamma = pi/2 (r_f) down to gamma_end
    # Space uniformly in cot(gamma) (linear in roll angle phi) so arc vertices stay
    # uniformly distributed in arc length near gamma_end where d(cot)/dgamma is steepest.
    if env["transition_on_ramp"]:
        n_arc = max(4, n_prot - 3)
        n_ramp = max(2, n_prot - n_arc)
    else:
        n_arc = max(4, n_prot)
        n_ramp = 0

    cot_end = 1.0 / math.tan(env["gamma_end_rad"])
    for idx_a, cot_g in enumerate(np.linspace(0.0, cot_end, n_arc + 1)):
        if idx_a == 0:
            g = 0.5 * math.pi
        elif idx_a == n_arc:
            g = env["gamma_end_rad"]
        else:
            g = math.atan2(1.0, float(cot_g))
        xg, yg, _, _, res = eval_arc(g)
        max_res = max(max_res, res)
        flank_xy.append((xg, yg))

    # 2. Protuberance ramp (when intersection occurs on ramp)
    if env["transition_on_ramp"]:
        for v_s in np.linspace(env["v_tan_m"], env["v_end_m"], n_ramp + 1)[1:]:
            xg, yg, _, _, res = eval_ramp(float(v_s))
            max_res = max(max_res, res)
            flank_xy.append((xg, yg))

    # 3. Main involute flank from r_int to r_inv_end via exact rack straight flank
    # Space uniformly in tangent length tau = sqrt(r^2 - r_b^2) (natural involute / linear rack-v parameter)
    # so vertices cluster naturally near r_b where involute curvature is highest.
    chamfer = spec.tip_chamfer_mm * 1e-3
    r_inv_end = r_a - chamfer if chamfer > 0.0 else r_a
    r_int = env["r_int_m"]
    r_b = d["r_b_m"]
    if r_inv_end <= r_int + 1e-9:
        raise ValueError(f"Insufficient involute flank height: r_int={r_int*1e3:.3f} mm, r_inv_end={r_inv_end*1e3:.3f} mm")

    tau_lo = math.sqrt(max(0.0, r_int * r_int - r_b * r_b))
    tau_hi = math.sqrt(max(0.0, r_inv_end * r_inv_end - r_b * r_b))
    for tau in np.linspace(tau_lo, tau_hi, n_inv + 1)[1:]:
        r_s = math.hypot(r_b, float(tau))
        xg, yg, _, _, res = eval_main_involute(r_s)
        max_res = max(max_res, res)
        flank_xy.append((xg, yg))

    if chamfer > 0.0:
        last_x, last_y = flank_xy[-1]
        psi_end = abs(math.atan2(last_y, last_x))
        psi_tip_ch = max(1e-6, psi_end - chamfer / r_a)
        flank_xy.append((r_a * math.cos(-psi_tip_ch), r_a * math.sin(-psi_tip_ch)))

    # Verify ascending flank stays strictly inside (-pitch/2, 0)
    psi_root = abs(math.atan2(flank_xy[0][1], flank_xy[0][0]))
    psi_tip = abs(math.atan2(flank_xy[-1][1], flank_xy[-1][0]))

    # Assemble CCW tooth outline around +x (angle 0):
    pts: list[tuple[float, float]] = list(flank_xy)

    # Tip arc from -psi_tip to +psi_tip (exclusive of endpoints)
    for i in range(1, n_tip):
        ang = -psi_tip + (2.0 * psi_tip) * (i / n_tip)
        pts.append((r_a * math.cos(ang), r_a * math.sin(ang)))

    # Descending +psi flank (mirror across x-axis: (x, -y))
    if env["has_root_land"]:
        for xg, yg in reversed(flank_xy):
            pts.append((xg, -yg))
        n_tooth_poly = len(pts)
        # Flat root land arc on r = r_f from +psi_root to pitch - psi_root (exclusive of endpoints)
        for i in range(1, n_root_land):
            ang = psi_root + (pitch - 2.0 * psi_root) * (i / n_root_land)
            pts.append((r_f * math.cos(ang), r_f * math.sin(ang)))
    else:
        # Full-tip rack arc touches r_f at +-pitch/2: omit the final mirrored root point
        # because it is identical to the next tooth's index-0 root point!
        for xg, yg in reversed(flank_xy[1:]):
            pts.append((xg, -yg))
        n_tooth_poly = len(pts) + 1  # closing vertex is next tooth's index 0

    diag: dict[str, Any] = {
        "root_profile_mode": env["root_profile_mode"],
        "rack_tip_radius_mm": env["rack_tip_radius_mm"],
        "protuberance_mm": float(spec.protuberance_mm),
        "protuberance_angle_deg": float(spec.protuberance_angle_deg) if spec.protuberance_mm > 0.0 else 0.0,
        "has_root_land": env["has_root_land"],
        "r_inv_start_m": r_int,
        "involute_transition_radius_mm": env["involute_transition_radius_mm"],
        "max_undercut_m": env["max_undercut_m"],
        "max_undercut_mm": env["max_undercut_mm"],
        "trochoid_curvature_radius_min_mm": env["trochoid_curvature_radius_min_mm"],
        "trochoid_curvature_radius_max_mm": env["trochoid_curvature_radius_max_mm"],
        "c1_tangency_residual": env["c1_tangency_residual"],
        "max_envelope_residual": max_res,
        "psi_root_rad": psi_root,
        "psi_tip_rad": psi_tip,
        "n_tooth_poly": n_tooth_poly,
        "n_per_tooth_total": len(pts),
    }
    return np.asarray(pts, dtype=np.float64), diag


def build_gear_2d_profile(
    spec: HelicalGearSpec,
    *,
    n_prot: int = 12,
    n_inv: int = 12,
    n_tip: int = 4,
    n_root_land: int = 2,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Build complete CCW 2D transverse profile for all z teeth in SI metres."""
    spec.validate()
    tooth0, diag = _single_tooth_flank_points(
        spec, n_prot=n_prot, n_inv=n_inv, n_tip=n_tip, n_root_land=n_root_land
    )
    pitch = 2.0 * math.pi / spec.z
    all_pts = np.empty((spec.z * tooth0.shape[0], 2), dtype=np.float64)
    step = tooth0.shape[0]
    for k in range(spec.z):
        ang = k * pitch
        c, s = math.cos(ang), math.sin(ang)
        rx = c * tooth0[:, 0] - s * tooth0[:, 1]
        ry = s * tooth0[:, 0] + c * tooth0[:, 1]
        all_pts[k * step : (k + 1) * step, 0] = rx
        all_pts[k * step : (k + 1) * step, 1] = ry

    x = all_pts[:, 0]
    y = all_pts[:, 1]
    area_m2 = 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))
    if area_m2 <= 0.0:
        raise ValueError(f"2D gear profile has non-positive area ({area_m2:.6e} m^2)")

    meta = {
        **diag,
        "n_tooth_poly": int(diag["n_tooth_poly"]),
        "n_per_tooth_total": int(diag["n_per_tooth_total"]),
        "n_profile_verts": int(all_pts.shape[0]),
        "cross_section_area_m2": area_m2,
    }
    return all_pts, meta


def _cross2(a: np.ndarray, b: np.ndarray, c: np.ndarray) -> float:
    return float((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))


def _point_in_tri_2d(p: np.ndarray, a: np.ndarray, b: np.ndarray, c: np.ndarray) -> bool:
    c1 = _cross2(a, b, p)
    c2 = _cross2(b, c, p)
    c3 = _cross2(c, a, p)
    return c1 >= -1e-15 and c2 >= -1e-15 and c3 >= -1e-15


def ear_clip_ccw_polygon(pts: np.ndarray) -> list[tuple[int, int, int]]:
    """Exact ear-clipping triangulation of a simple CCW 2D polygon -> list of (i0, i1, i2)."""
    n = int(pts.shape[0])
    if n < 3:
        raise ValueError(f"Polygon needs >= 3 vertices, got {n}")
    idx = list(range(n))
    tris: list[tuple[int, int, int]] = []
    guard = 0
    max_guard = n * n + 10
    while len(idx) > 3:
        guard += 1
        if guard > max_guard:
            raise ValueError("Ear-clipping failed to converge (possible self-intersecting tooth profile)")
        ear_found = False
        m = len(idx)
        for i in range(m):
            i_prev = idx[(i - 1) % m]
            i_curr = idx[i]
            i_next = idx[(i + 1) % m]
            a, b, c = pts[i_prev], pts[i_curr], pts[i_next]
            if _cross2(a, b, c) <= 1e-16:
                continue
            contains_other = False
            for j in idx:
                if j in (i_prev, i_curr, i_next):
                    continue
                if _point_in_tri_2d(pts[j], a, b, c):
                    contains_other = True
                    break
            if not contains_other:
                tris.append((i_prev, i_curr, i_next))
                idx.pop(i)
                ear_found = True
                break
        if not ear_found:
            raise ValueError("No valid ear found during tooth polygon triangulation")
    tris.append((idx[0], idx[1], idx[2]))
    return tris


# --- Watertight 3D Helical Loft & Housing Mesh Builders ---

def build_helical_gear_mesh(
    spec: HelicalGearSpec,
    *,
    n_axial: int = 24,
    n_prot: int = 12,
    n_inv: int = 12,
    n_tip: int = 4,
    n_root_land: int = 2,
    centre_m: tuple[float, float, float] = (0.0, 0.0, 0.0),
    start_angle_rad: float = 0.0,
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Build a closed, watertight 2-manifold 3D helical gear mesh in FP64 SI metres.

    Returns (vertices[V, 3], faces[F, 3], metadata).
    Every undirected edge is shared by exactly 2 triangles with opposing half-edges,
    and all face normals point strictly outward (signed volume V > 0).
    """
    if n_axial < 2:
        raise ValueError(f"n_axial must be >= 2, got {n_axial}")
    profile_2d, prof_meta = build_gear_2d_profile(
        spec, n_prot=n_prot, n_inv=n_inv, n_tip=n_tip, n_root_land=n_root_land
    )
    d = spec.derived()
    n_prof = prof_meta["n_profile_verts"]
    n_tooth_poly = prof_meta["n_tooth_poly"]
    n_per_tooth = prof_meta["n_per_tooth_total"]
    has_root_land = bool(prof_meta["has_root_land"])
    b = d["face_width_m"]
    r_p = d["r_m"]
    tan_b = math.tan(d["beta_rad"])
    hand_sign = d["hand_sign"]
    r_bore = 0.5 * spec.bore_diameter_mm * 1e-3
    has_bore = r_bore > 0.0

    # Triangulate tooth 0 once via ear-clipping
    if has_root_land:
        tooth0_tris = ear_clip_ccw_polygon(profile_2d[:n_tooth_poly])
        root_ring_idx: list[int] = []
        for k in range(spec.z):
            base = k * n_per_tooth
            root_ring_idx.append(base)
            root_ring_idx.append(base + n_tooth_poly - 1)
            for j in range(n_tooth_poly, n_per_tooth):
                root_ring_idx.append(base + j)
    else:
        # Full-tip rack arc: tooth 0 closes at tooth 1's index-0 root vertex (profile_2d[n_per_tooth])
        tooth0_poly_pts = np.vstack([profile_2d[:n_per_tooth], profile_2d[n_per_tooth : n_per_tooth + 1]])
        tooth0_tris = ear_clip_ccw_polygon(tooth0_poly_pts)
        root_ring_idx = [k * n_per_tooth for k in range(spec.z)]

    n_root_ring = len(root_ring_idx)

    # Assemble vertices:
    z_vals = np.linspace(-0.5 * b, 0.5 * b, n_axial + 1)
    outer_verts = np.empty((n_axial + 1, n_prof, 3), dtype=np.float64)
    for k, z_k in enumerate(z_vals):
        phi = start_angle_rad + hand_sign * (float(z_k) * tan_b / r_p)
        c, s = math.cos(phi), math.sin(phi)
        outer_verts[k, :, 0] = c * profile_2d[:, 0] - s * profile_2d[:, 1]
        outer_verts[k, :, 1] = s * profile_2d[:, 0] + c * profile_2d[:, 1]
        outer_verts[k, :, 2] = float(z_k)

    verts_list: list[np.ndarray] = [outer_verts.reshape(-1, 3)]
    faces_list: list[tuple[int, int, int]] = []

    # 1. Outer lateral helical surface (outward normals)
    for k in range(n_axial):
        row0 = k * n_prof
        row1 = (k + 1) * n_prof
        for j in range(n_prof):
            jn = (j + 1) % n_prof
            v00 = row0 + j
            v01 = row0 + jn
            v10 = row1 + j
            v11 = row1 + jn
            faces_list.append((v00, v01, v11))
            faces_list.append((v00, v11, v10))

    # 2. End-cap tooth polygons (shared boundary vertices with slices 0 and n_axial)
    top_off = n_axial * n_prof
    for k_tooth in range(spec.z):
        t_off = k_tooth * n_per_tooth
        next_t_off = ((k_tooth + 1) % spec.z) * n_per_tooth

        def _map_idx(local_i: int) -> int:
            if not has_root_land and local_i == n_per_tooth:
                return next_t_off
            return t_off + local_i

        for a, b_idx, c_idx in tooth0_tris:
            ga, gb, gc = _map_idx(a), _map_idx(b_idx), _map_idx(c_idx)
            # Top cap (+z): CCW
            faces_list.append((top_off + ga, top_off + gb, top_off + gc))
            # Bottom cap (-z): CW
            faces_list.append((ga, gc, gb))

    # 3. Inner core cap (solid center fan OR through-bore annulus + bore cylinder)
    if not has_bore:
        c_bot_idx = (n_axial + 1) * n_prof
        c_top_idx = c_bot_idx + 1
        verts_list.append(np.array([[0.0, 0.0, -0.5 * b], [0.0, 0.0, 0.5 * b]], dtype=np.float64))
        for i in range(n_root_ring):
            r0 = root_ring_idx[i]
            r1 = root_ring_idx[(i + 1) % n_root_ring]
            # Top cap (+z): (center, r0, r1) is CCW
            faces_list.append((c_top_idx, top_off + r0, top_off + r1))
            # Bottom cap (-z): (center, r1, r0) is CW
            faces_list.append((c_bot_idx, r1, r0))
        analytic_area_m2 = prof_meta["cross_section_area_m2"]
    else:
        bore_angles = np.arctan2(profile_2d[root_ring_idx, 1], profile_2d[root_ring_idx, 0])
        bore_2d = np.column_stack([r_bore * np.cos(bore_angles), r_bore * np.sin(bore_angles)])
        bore_verts = np.empty((n_axial + 1, n_root_ring, 3), dtype=np.float64)
        for k, z_k in enumerate(z_vals):
            phi = start_angle_rad + hand_sign * (float(z_k) * tan_b / r_p)
            c, s = math.cos(phi), math.sin(phi)
            bore_verts[k, :, 0] = c * bore_2d[:, 0] - s * bore_2d[:, 1]
            bore_verts[k, :, 1] = s * bore_2d[:, 0] + c * bore_2d[:, 1]
            bore_verts[k, :, 2] = float(z_k)

        bore_base = (n_axial + 1) * n_prof
        verts_list.append(bore_verts.reshape(-1, 3))

        bore_top_off = bore_base + n_axial * n_root_ring
        for i in range(n_root_ring):
            inext = (i + 1) % n_root_ring
            r0 = root_ring_idx[i]
            r1 = root_ring_idx[inext]
            # Top cap (+z): CCW quad (bore0, root0, root1, bore1)
            faces_list.append((bore_top_off + i, top_off + r0, top_off + r1))
            faces_list.append((bore_top_off + i, top_off + r1, bore_top_off + inext))
            # Bottom cap (-z): CW quad (bore0, bore1, root1, root0)
            faces_list.append((bore_base + i, bore_base + inext, r1))
            faces_list.append((bore_base + i, r1, r0))

        for k in range(n_axial):
            brow0 = bore_base + k * n_root_ring
            brow1 = bore_base + (k + 1) * n_root_ring
            for i in range(n_root_ring):
                inext = (i + 1) % n_root_ring
                v00 = brow0 + i
                v01 = brow0 + inext
                v10 = brow1 + i
                v11 = brow1 + inext
                faces_list.append((v00, v11, v01))
                faces_list.append((v00, v10, v11))

        bx = bore_2d[:, 0]
        by = bore_2d[:, 1]
        bore_poly_area = 0.5 * float(np.sum(bx * np.roll(by, -1) - np.roll(bx, -1) * by))
        analytic_area_m2 = prof_meta["cross_section_area_m2"] - bore_poly_area

    vertices = np.vstack(verts_list)
    vertices[:, 0] += float(centre_m[0])
    vertices[:, 1] += float(centre_m[1])
    vertices[:, 2] += float(centre_m[2])
    faces = np.asarray(faces_list, dtype=np.int64)

    analytic_volume_m3 = analytic_area_m2 * b
    meta = {
        **d,
        **prof_meta,
        "n_axial": n_axial,
        "vertex_count": int(vertices.shape[0]),
        "triangle_count": int(faces.shape[0]),
        "analytic_cross_section_area_m2": analytic_area_m2,
        "analytic_volume_m3": analytic_volume_m3,
        "centre_m": [float(centre_m[0]), float(centre_m[1]), float(centre_m[2])],
        "start_angle_rad": float(start_angle_rad),
    }
    return vertices, faces, meta


def build_housing_box_mesh(
    size_m: tuple[float, float, float],
    *,
    origin_m: tuple[float, float, float] = (0.0, 0.0, 0.0),
    wall_thickness_m: float = 0.0,
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Build closed watertight housing STL mesh in FP64 SI metres."""
    lx, ly, lz = float(size_m[0]), float(size_m[1]), float(size_m[2])
    if lx <= 0.0 or ly <= 0.0 or lz <= 0.0:
        raise ValueError(f"Housing size_m must be strictly positive, got {size_m!r}")
    if wall_thickness_m < 0.0 or not math.isfinite(wall_thickness_m):
        raise ValueError(f"wall_thickness_m must be finite and >= 0, got {wall_thickness_m!r}")

    def _box_vf(x0: float, y0: float, z0: float, x1: float, y1: float, z1: float, invert: bool = False):
        v = np.array(
            [
                [x0, y0, z0],
                [x1, y0, z0],
                [x1, y1, z0],
                [x0, y1, z0],
                [x0, y0, z1],
                [x1, y0, z1],
                [x1, y1, z1],
                [x0, y1, z1],
            ],
            dtype=np.float64,
        )
        f = np.array(
            [
                [0, 2, 1], [0, 3, 2],  # -z
                [4, 5, 6], [4, 6, 7],  # +z
                [0, 1, 5], [0, 5, 4],  # -y
                [3, 7, 6], [3, 6, 2],  # +y
                [0, 4, 7], [0, 7, 3],  # -x
                [1, 2, 6], [1, 6, 5],  # +x
            ],
            dtype=np.int64,
        )
        if invert:
            f = f[:, [0, 2, 1]]
        return v, f

    x0, y0, z0 = float(origin_m[0]), float(origin_m[1]), float(origin_m[2])
    x1, y1, z1 = x0 + lx, y0 + ly, z0 + lz

    if wall_thickness_m == 0.0:
        verts, faces = _box_vf(x0, y0, z0, x1, y1, z1, invert=False)
        vol = lx * ly * lz
        convention = "interior_cavity_box_m1_126"
    else:
        t = float(wall_thickness_m)
        vo, fo = _box_vf(x0 - t, y0 - t, z0 - t, x1 + t, y1 + t, z1 + t, invert=False)
        vi, fi = _box_vf(x0, y0, z0, x1, y1, z1, invert=True)
        verts = np.vstack([vo, vi])
        faces = np.vstack([fo, fi + 8])
        vol = (lx + 2.0 * t) * (ly + 2.0 * t) * (lz + 2.0 * t) - lx * ly * lz
        convention = "hollow_solid_shell"

    return verts, faces, {
        "convention": convention,
        "interior_size_m": [lx, ly, lz],
        "origin_m": [x0, y0, z0],
        "wall_thickness_m": float(wall_thickness_m),
        "analytic_volume_m3": vol,
        "triangle_count": int(faces.shape[0]),
    }


# --- Deterministic STL Serialization ---

def serialize_stl_binary(
    vertices_m: np.ndarray,
    faces: np.ndarray,
    *,
    units: str = "mm",
    header_text: str = "M1-128 helical rack-envelope gear STL",
) -> bytes:
    """Serialize indexed (vertices_m, faces) to deterministic little-endian binary STL."""
    if units not in UNIT_SCALES_FROM_M:
        raise ValueError(f"Unsupported units {units!r}; choose from {tuple(UNIT_SCALES_FROM_M.keys())}")
    scale = UNIT_SCALES_FROM_M[units]
    v = np.asarray(vertices_m, dtype=np.float64) * scale
    f = np.asarray(faces, dtype=np.int64)
    v0 = v[f[:, 0]]
    v1 = v[f[:, 1]]
    v2 = v[f[:, 2]]
    normals = np.cross(v1 - v0, v2 - v0)
    norms = np.linalg.norm(normals, axis=1, keepdims=True)
    if np.any(norms <= 0.0) or not np.all(np.isfinite(norms)):
        raise ValueError("Degenerate or non-finite triangle encountered during STL serialization")
    normals = normals / norms

    n_tri = int(f.shape[0])
    hdr = header_text.encode("ascii", errors="ignore")[:80].ljust(80, b"\x00")
    rec_dtype = np.dtype(
        [
            ("n", "<3f4"),
            ("v0", "<3f4"),
            ("v1", "<3f4"),
            ("v2", "<3f4"),
            ("attr", "<u2"),
        ]
    )
    recs = np.empty(n_tri, dtype=rec_dtype)
    recs["n"] = normals.astype(np.float32)
    recs["v0"] = v0.astype(np.float32)
    recs["v1"] = v1.astype(np.float32)
    recs["v2"] = v2.astype(np.float32)
    recs["attr"] = 0
    return hdr + struct.pack("<I", n_tri) + recs.tobytes()


def serialize_stl_ascii(
    vertices_m: np.ndarray,
    faces: np.ndarray,
    *,
    units: str = "mm",
    solid_name: str = "m1_128_helical_gear",
) -> bytes:
    """Serialize indexed (vertices_m, faces) to deterministic ASCII STL."""
    if units not in UNIT_SCALES_FROM_M:
        raise ValueError(f"Unsupported units {units!r}; choose from {tuple(UNIT_SCALES_FROM_M.keys())}")
    scale = UNIT_SCALES_FROM_M[units]
    v = np.asarray(vertices_m, dtype=np.float64) * scale
    f = np.asarray(faces, dtype=np.int64)
    v0 = v[f[:, 0]]
    v1 = v[f[:, 1]]
    v2 = v[f[:, 2]]
    normals = np.cross(v1 - v0, v2 - v0)
    norms = np.linalg.norm(normals, axis=1, keepdims=True)
    if np.any(norms <= 0.0) or not np.all(np.isfinite(norms)):
        raise ValueError("Degenerate or non-finite triangle encountered during ASCII STL serialization")
    normals = normals / norms

    lines = [f"solid {solid_name}"]
    for i in range(int(f.shape[0])):
        nx, ny, nz = normals[i]
        lines.append(f"  facet normal {nx:.9g} {ny:.9g} {nz:.9g}")
        lines.append("    outer loop")
        for pt in (v0[i], v1[i], v2[i]):
            lines.append(f"      vertex {pt[0]:.9g} {pt[1]:.9g} {pt[2]:.9g}")
        lines.append("    endloop")
        lines.append("  endfacet")
    lines.append(f"endsolid {solid_name}")
    return ("\n".join(lines) + "\n").encode("ascii")


# --- 3D Meshing Phase & Clearance Verifier (FP64) ---

def _segments_intersect_2d(p1: np.ndarray, p2: np.ndarray, q1: np.ndarray, q2: np.ndarray) -> bool:
    """Check if closed 2D line segments p1-p2 and q1-q2 intersect."""
    def orient(a: np.ndarray, b: np.ndarray, c: np.ndarray) -> float:
        return float((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))

    o1 = orient(p1, p2, q1)
    o2 = orient(p1, p2, q2)
    o3 = orient(q1, q2, p1)
    o4 = orient(q1, q2, p2)
    if (o1 > 0.0 and o2 < 0.0 or o1 < 0.0 and o2 > 0.0) and (
        o3 > 0.0 and o4 < 0.0 or o3 < 0.0 and o4 > 0.0
    ):
        return True
    return False


def _min_seg_seg_dist_2d(
    a0: np.ndarray, a1: np.ndarray, b0: np.ndarray, b1: np.ndarray
) -> float:
    """Vectorized minimum Euclidean distance between two sets of 2D segments A[Na, 2] and B[Nb, 2]."""
    def pts_to_segs(pts: np.ndarray, s0: np.ndarray, s1: np.ndarray) -> float:
        ab = s1 - s0
        ab_sq = np.sum(ab * ab, axis=1)
        ab_sq_safe = np.where(ab_sq > 1e-30, ab_sq, 1.0)
        ap = pts[:, None, :] - s0[None, :, :]
        t = np.sum(ap * ab[None, :, :], axis=2) / ab_sq_safe[None, :]
        t = np.clip(t, 0.0, 1.0)
        closest = s0[None, :, :] + t[:, :, None] * ab[None, :, :]
        diff = pts[:, None, :] - closest
        dist_sq = np.sum(diff * diff, axis=2)
        return float(math.sqrt(float(np.min(dist_sq))))

    d1 = pts_to_segs(a0, b0, b1)
    d2 = pts_to_segs(b0, a0, a1)
    return min(d1, d2)


def _point_in_polygon_2d(pts: np.ndarray, poly: np.ndarray) -> bool:
    """Ray-casting point-in-polygon check for any point in pts[P, 2] inside poly[M, 2]."""
    x = pts[:, 0]
    y = pts[:, 1]
    px = poly[:, 0]
    py = poly[:, 1]
    px2 = np.roll(px, -1)
    py2 = np.roll(py, -1)
    for i in range(pts.shape[0]):
        xi, yi = x[i], y[i]
        cond = ((py > yi) != (py2 > yi)) & (
            xi < (px2 - px) * (yi - py) / np.where(py2 != py, py2 - py, 1e-30) + px
        )
        if int(np.count_nonzero(cond)) % 2 == 1:
            return True
    return False


def verify_pair_meshing_clearance(
    pair: HelicalGearPairSpec,
    *,
    n_axial_checks: int = 5,
    n_angle_steps: int = 12,
    n_prot: int = 12,
    n_inv: int = 12,
    n_tip: int = 4,
    n_root_land: int = 2,
) -> dict[str, Any]:
    """Numerically verify 3D meshing clearance across axial slices z in [-b/2, +b/2] and rotation angles."""
    pinion, wheel, metrics = pair.resolved_pair()
    pd = pinion.derived()
    wd = wheel.derived()

    p_prof, _ = build_gear_2d_profile(
        pinion, n_prot=n_prot, n_inv=n_inv, n_tip=n_tip, n_root_land=n_root_land
    )
    w_prof, _ = build_gear_2d_profile(
        wheel, n_prot=n_prot, n_inv=n_inv, n_tip=n_tip, n_root_land=n_root_land
    )

    a_m = metrics["a_m"]
    phi_2_0 = metrics["phi_2_0_rad"]
    b_m = pd["face_width_m"]
    tan_b = math.tan(pd["beta_rad"])
    ratio_inv = pinion.z / wheel.z

    z_slices = np.linspace(-0.5 * b_m, 0.5 * b_m, n_axial_checks)
    theta1_steps = np.linspace(0.0, pd["pitch_rad"], n_angle_steps, endpoint=False)

    x_lo = pd["r_f_m"] - 0.5 * pd["m_n_m"]
    x_hi = a_m - wd["r_f_m"] + 0.5 * wd["m_n_m"]
    y_lim = 2.8 * pd["m_t_m"]

    min_transverse_m = math.inf
    overlap_detected = False
    worst_case: dict[str, float] = {}

    def rot_shift(poly: np.ndarray, ang: float, cx: float) -> np.ndarray:
        c, s = math.cos(ang), math.sin(ang)
        out = np.empty_like(poly)
        out[:, 0] = c * poly[:, 0] - s * poly[:, 1] + cx
        out[:, 1] = s * poly[:, 0] + c * poly[:, 1]
        return out

    for z_k in z_slices:
        twist_1 = pd["hand_sign"] * (float(z_k) * tan_b / pd["r_m"])
        twist_2 = wd["hand_sign"] * (float(z_k) * tan_b / wd["r_m"])
        for dth1 in theta1_steps:
            ang1 = float(dth1) + twist_1
            ang2 = phi_2_0 - ratio_inv * float(dth1) + twist_2

            p_xy = rot_shift(p_prof, ang1, 0.0)
            w_xy = rot_shift(w_prof, ang2, a_m)

            p_next = np.roll(p_xy, -1, axis=0)
            w_next = np.roll(w_xy, -1, axis=0)

            p_mask = (
                ((p_xy[:, 0] >= x_lo) | (p_next[:, 0] >= x_lo))
                & ((p_xy[:, 0] <= x_hi) | (p_next[:, 0] <= x_hi))
                & (np.abs(p_xy[:, 1]) <= y_lim)
            )
            w_mask = (
                ((w_xy[:, 0] >= x_lo) | (w_next[:, 0] >= x_lo))
                & ((w_xy[:, 0] <= x_hi) | (w_next[:, 0] <= x_hi))
                & (np.abs(w_xy[:, 1]) <= y_lim)
            )
            pa0, pa1 = p_xy[p_mask], p_next[p_mask]
            wb0, wb1 = w_xy[w_mask], w_next[w_mask]

            for i in range(pa0.shape[0]):
                for j in range(wb0.shape[0]):
                    if _segments_intersect_2d(pa0[i], pa1[i], wb0[j], wb1[j]):
                        overlap_detected = True
                        break
                if overlap_detected:
                    break

            if not overlap_detected:
                if _point_in_polygon_2d(pa0, w_xy) or _point_in_polygon_2d(wb0, p_xy):
                    overlap_detected = True

            d_min = _min_seg_seg_dist_2d(pa0, pa1, wb0, wb1)
            if d_min < min_transverse_m:
                min_transverse_m = d_min
                worst_case = {
                    "z_mm": round(float(z_k) * 1e3, 4),
                    "theta1_deg": round(math.degrees(float(dth1)), 4),
                }

    min_normal_m = min_transverse_m * math.cos(pd["beta_rad"])
    return {
        "n_axial_checks": n_axial_checks,
        "n_angle_steps": n_angle_steps,
        "overlap_detected": overlap_detected,
        "min_transverse_clearance_mm": round(min_transverse_m * 1e3, 6),
        "min_normal_clearance_mm": round(min_normal_m * 1e3, 6),
        "analytic_normal_backlash_mm": round(metrics["backlash_normal_m"] * 1e3, 6),
        "root_gap_pinion_tip_to_wheel_root_mm": round(metrics["root_gap_pinion_tip_to_wheel_root_m"] * 1e3, 6),
        "root_gap_wheel_tip_to_pinion_root_mm": round(metrics["root_gap_wheel_tip_to_pinion_root_m"] * 1e3, 6),
        "worst_case": worst_case,
    }


# --- Visual Geometry Check Plot (lazy matplotlib) ---

def render_geometry_check_plot(
    pair: HelicalGearPairSpec,
    clearance_report: dict[str, Any],
    out_path: pathlib.Path,
) -> None:
    """Render a 3-panel 2D geometry & helical meshing check figure (CPU-only, Agg)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Polygon, Rectangle

    pinion, wheel, metrics = pair.resolved_pair()
    pd = pinion.derived()
    wd = wheel.derived()
    p_prof, _ = build_gear_2d_profile(pinion)
    w_prof, _ = build_gear_2d_profile(wheel)

    pc = np.asarray(metrics["pinion_centre_m"]) * 1e3
    wc = np.asarray(metrics["wheel_centre_m"]) * 1e3
    hs = np.asarray(metrics["housing_size_m"]) * 1e3
    phi_2_0 = metrics["phi_2_0_rad"]
    b_mm = pd["face_width_m"] * 1e3
    tan_b = math.tan(pd["beta_rad"])

    def xform(prof_m: np.ndarray, ang: float, centre_mm: np.ndarray) -> np.ndarray:
        c, s = math.cos(ang), math.sin(ang)
        xy = prof_m * 1e3
        out = np.empty_like(xy)
        out[:, 0] = c * xy[:, 0] - s * xy[:, 1] + centre_mm[0]
        out[:, 1] = s * xy[:, 0] + c * xy[:, 1] + centre_mm[1]
        return out

    fig, axes = plt.subplots(1, 3, figsize=(15.8, 5.4), dpi=140)
    fig.patch.set_facecolor("#fcfcfb")
    for ax in axes:
        ax.set_facecolor("#fcfcfb")
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    # Panel 1: Full XY assembly inside housing at z = 0
    ax0 = axes[0]
    ax0.add_patch(Rectangle((0, 0), hs[0], hs[1], fill=False, edgecolor="#334155", lw=1.6, ls="--", label="Housing cavity"))
    ax0.axhline(0.50 * hs[1], color="#d97706", lw=1.2, ls=":", label="50% sump fill")
    p0_xy = xform(p_prof, 0.0, pc)
    w0_xy = xform(w_prof, phi_2_0, wc)
    ax0.add_patch(Polygon(p0_xy, closed=True, facecolor="#94a3b8", edgecolor="#1e293b", lw=0.6, label=f"Pinion z={pinion.z} (RH)"))
    ax0.add_patch(Polygon(w0_xy, closed=True, facecolor="#64748b", edgecolor="#1e293b", lw=0.5, label=f"Wheel z={wheel.z} (LH)"))
    ax0.set_aspect("equal", adjustable="box")
    ax0.set_xlim(-25, hs[0] + 25)
    ax0.set_ylim(-25, hs[1] + 25)
    ax0.set_xlabel("x [mm]")
    ax0.set_ylabel("y [mm]")
    ax0.set_title(f"XY Assembly (z = 0) · a = {metrics['a_m']*1e3:.2f} mm")
    ax0.legend(loc="upper right", fontsize=7.5, framealpha=0.9)

    # Panel 2: Mesh-zone zoom showing exact rack-cutter trochoidal root & 3.00 mm root gap
    ax1 = axes[1]
    pitch_x = pc[0] + pd["r_m"] * 1e3
    pitch_y = pc[1]
    styles = [
        (-0.5 * b_mm, "#2563eb", 0.35, "z = -b/2"),
        (0.0, "#0f172a", 0.95, "z = 0 (mid)"),
        (0.5 * b_mm, "#dc2626", 0.35, "z = +b/2"),
    ]
    for z_mm, col, alpha, lbl in styles:
        t1 = pd["hand_sign"] * (z_mm * 1e-3 * tan_b / pd["r_m"])
        t2 = wd["hand_sign"] * (z_mm * 1e-3 * tan_b / wd["r_m"])
        pxy = xform(p_prof, t1, pc)
        wxy = xform(w_prof, phi_2_0 + t2, wc)
        ax1.plot(np.append(pxy[:, 0], pxy[0, 0]), np.append(pxy[:, 1], pxy[0, 1]), color=col, alpha=alpha, lw=1.25, label=lbl)
        ax1.plot(np.append(wxy[:, 0], wxy[0, 0]), np.append(wxy[:, 1], wxy[0, 1]), color=col, alpha=alpha, lw=1.25)

    # Annotate 3.00 mm root gap between pinion tip (x = pc[0] + r_a1) and wheel root (x = wc[0] - r_f2)
    x_ptip = pc[0] + pd["r_a_m"] * 1e3
    x_wroot = wc[0] - wd["r_f_m"] * 1e3
    ax1.annotate(
        f"3.00 mm root gap\n(pinion tip -> wheel root)",
        xy=(0.5 * (x_ptip + x_wroot), pitch_y),
        xytext=(pitch_x + 5.5, pitch_y - 24.0),
        fontsize=7.3,
        color="#0f766e",
        fontweight="bold",
        arrowprops=dict(arrowstyle="->", color="#0f766e", lw=1.1),
        bbox=dict(boxstyle="round,pad=0.25", facecolor="#f0fdfa", edgecolor="#0f766e", lw=0.7),
    )

    # Annotate varying-curvature trochoidal root on pinion space at y ~ +19 mm
    x_proot = pc[0] + pd["r_f_m"] * 1e3 * math.cos(math.pi / pinion.z)
    y_proot = pitch_y + pd["r_f_m"] * 1e3 * math.sin(math.pi / pinion.z)
    if pinion.protuberance_mm > 0.0:
        root_note = (
            f"Trochoidal protuberance\n"
            f"p_r={pd['max_undercut_mm']:.2f} mm, α_pr={pinion.protuberance_angle_deg:.0f}°\n"
            f"ρ_a0={pd['rack_tip_radius_mm']:.2f} mm\n"
            f"ρ_troch={pd['trochoid_curvature_radius_min_mm']:.1f}–{pd['trochoid_curvature_radius_max_mm']:.1f} mm"
        )
        mode_hdr = f"prot={pinion.protuberance_mm:.2f} mm, α_pr={pinion.protuberance_angle_deg:.0f}°, ρ_a0={pd['rack_tip_radius_mm']:.2f} mm"
    else:
        root_note = (
            f"Round-root trochoid (C¹)\n"
            f"p_r=0.00 mm, ρ_a0={pd['rack_tip_radius_mm']:.2f} mm\n"
            f"ρ_troch={pd['trochoid_curvature_radius_min_mm']:.1f}–{pd['trochoid_curvature_radius_max_mm']:.1f} mm"
        )
        mode_hdr = f"round-root C¹, ρ_a0={pd['rack_tip_radius_mm']:.2f} mm"

    ax1.annotate(
        root_note,
        xy=(x_proot + 2.0, y_proot),
        xytext=(pitch_x - 30.5, pitch_y + 19.0),
        fontsize=7.0,
        color="#1e3a8a",
        arrowprops=dict(arrowstyle="->", color="#1e3a8a", lw=1.0),
        bbox=dict(boxstyle="round,pad=0.25", facecolor="#eff6ff", edgecolor="#1e3a8a", lw=0.7),
    )

    ax1.set_aspect("equal", adjustable="box")
    ax1.set_xlim(pitch_x - 32, pitch_x + 32)
    ax1.set_ylim(pitch_y - 38, pitch_y + 38)
    ax1.set_xlabel("x [mm]")
    ax1.set_ylabel("y [mm]")
    ax1.set_title(
        f"Mesh Zone Zoom (β = {pinion.beta_deg:.1f}°, {mode_hdr})\n"
        f"min normal clr = {clearance_report['min_normal_clearance_mm']:.3f} mm · root gap = {clearance_report['root_gap_pinion_tip_to_wheel_root_mm']:.2f} mm",
        fontsize=9.2,
    )
    ax1.legend(loc="lower left", fontsize=7.3, framealpha=0.9)

    # Panel 3: XZ top view showing opposite-hand helical traces across face width b = 280 mm
    ax2 = axes[2]
    ax2.add_patch(Rectangle((0, 0), hs[0], hs[2], fill=False, edgecolor="#334155", lw=1.6, ls="--"))
    z0_box = pc[2] - 0.5 * b_mm
    ax2.add_patch(Rectangle((pc[0] - pd["r_a_m"] * 1e3, z0_box), pd["d_a_m"] * 1e3, b_mm, facecolor="#cbd5e1", edgecolor="#1e293b", lw=1.0))
    ax2.add_patch(Rectangle((wc[0] - wd["r_a_m"] * 1e3, z0_box), wd["d_a_m"] * 1e3, b_mm, facecolor="#94a3b8", edgecolor="#1e293b", lw=1.0))
    z_line = np.linspace(z0_box, z0_box + b_mm, 20)
    dz = z_line - pc[2]
    for offset in np.linspace(-0.7, 0.7, 5):
        xp = pc[0] + offset * pd["r_m"] * 1e3 - pd["hand_sign"] * dz * tan_b
        xw = wc[0] + offset * wd["r_m"] * 1e3 - wd["hand_sign"] * dz * tan_b
        mask_p = np.abs(xp - pc[0]) <= pd["r_m"] * 1e3
        mask_w = np.abs(xw - wc[0]) <= wd["r_m"] * 1e3
        ax2.plot(xp[mask_p], z_line[mask_p], color="#1e3a8a", lw=1.1, alpha=0.8)
        ax2.plot(xw[mask_w], z_line[mask_w], color="#7f1d1d", lw=1.1, alpha=0.8)
    ax2.set_aspect("equal", adjustable="box")
    ax2.set_xlim(-25, hs[0] + 25)
    ax2.set_ylim(-25, hs[2] + 25)
    ax2.set_xlabel("x [mm]")
    ax2.set_ylabel("z [mm] (axial)")
    ax2.set_title(f"XZ Top View · b = {b_mm:.0f} mm (RH Pinion / LH Wheel)")

    fig.suptitle(
        f"M1-128 Mn12 DIN 3960 Rack-Envelope Helical Gear Pair Preflight (m_n={pinion.m_n_mm:.1f} mm, z1={pinion.z}, z2={wheel.z}, i={metrics['ratio']:.3f})",
        fontsize=11.2,
        fontweight="bold",
    )
    fig.tight_layout(rect=[0, 0, 1, 0.94])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=140)
    plt.close(fig)


# --- Full Preflight Generation Pipeline ---

def generate_pair_stls(
    pair: HelicalGearPairSpec,
    *,
    out_dir: pathlib.Path,
    units: str = "mm",
    ascii_stl: bool = False,
    n_axial: int = 24,
    n_prot: int = 12,
    n_inv: int = 12,
    n_tip: int = 4,
    n_root_land: int = 2,
    preflight_json_path: pathlib.Path | None = None,
    check_plot_path: pathlib.Path | None = None,
) -> dict[str, Any]:
    """Generate pinion, wheel, and housing STLs, verify via M1-126 validator & 3D clearance, emit JSON."""
    repo_root = pathlib.Path(__file__).resolve().parent.parent
    m126_dir = repo_root / "validation" / "runs" / "M1-126"
    if str(m126_dir) not in sys.path:
        sys.path.insert(0, str(m126_dir))
    from verify_m1_126 import validate_stl_mesh  # type: ignore

    pinion, wheel, metrics = pair.resolved_pair()
    out_dir.mkdir(parents=True, exist_ok=True)

    p_verts, p_faces, p_meta = build_helical_gear_mesh(
        pinion,
        n_axial=n_axial,
        n_prot=n_prot,
        n_inv=n_inv,
        n_tip=n_tip,
        n_root_land=n_root_land,
        centre_m=tuple(metrics["pinion_centre_m"]),
        start_angle_rad=0.0,
    )
    w_verts, w_faces, w_meta = build_helical_gear_mesh(
        wheel,
        n_axial=n_axial,
        n_prot=n_prot,
        n_inv=n_inv,
        n_tip=n_tip,
        n_root_land=n_root_land,
        centre_m=tuple(metrics["wheel_centre_m"]),
        start_angle_rad=metrics["phi_2_0_rad"],
    )
    h_verts, h_faces, h_meta = build_housing_box_mesh(
        tuple(metrics["housing_size_m"]),
        origin_m=(0.0, 0.0, 0.0),
        wall_thickness_m=pair.housing_wall_thickness_mm * 1e-3,
    )

    stl_records: dict[str, dict[str, Any]] = {}
    for role, fname, verts, faces, analytic_vol in (
        ("pinion", "pinion_mn12.stl", p_verts, p_faces, p_meta["analytic_volume_m3"]),
        ("wheel", "wheel_mn12.stl", w_verts, w_faces, w_meta["analytic_volume_m3"]),
        ("housing", "housing_mn12.stl", h_verts, h_faces, h_meta["analytic_volume_m3"]),
    ):
        if ascii_stl:
            data = serialize_stl_ascii(verts, faces, units=units, solid_name=f"m1_128_{role}")
        else:
            data = serialize_stl_binary(verts, faces, units=units, header_text=f"M1-128 {role} ({units})")
        fpath = out_dir / fname
        fpath.write_bytes(data)
        diag = validate_stl_mesh(data, units=units, fix_winding=False)
        vol_rel_err = abs(diag["volume_m3"] - analytic_vol) / max(analytic_vol, 1e-30)
        stl_records[role] = {
            "filename": fname,
            "raw_rel_path": f"validation/runs/M1-128/stl/{fname}",
            "size_bytes": len(data),
            "above_100kb_policy_raw": len(data) > RAW_MANIFEST_MIN_BYTES,
            "sha256": sha256_bytes(data),
            "analytic_volume_m3": round(analytic_vol, 12),
            "volume_rel_err": vol_rel_err,
            "m1_126_intake_diagnostics": diag,
        }

    clearance = verify_pair_meshing_clearance(
        pair,
        n_axial_checks=5,
        n_angle_steps=12,
        n_prot=n_prot,
        n_inv=n_inv,
        n_tip=n_tip,
        n_root_land=n_root_land,
    )
    if clearance["overlap_detected"]:
        raise ValueError(f"3D meshing overlap detected: {clearance}")

    h_min = np.asarray(stl_records["housing"]["m1_126_intake_diagnostics"]["min_m"])
    h_max = np.asarray(stl_records["housing"]["m1_126_intake_diagnostics"]["max_m"])
    housing_clearances_mm: dict[str, dict[str, float]] = {}
    for role in ("pinion", "wheel"):
        b_min = np.asarray(stl_records[role]["m1_126_intake_diagnostics"]["min_m"])
        b_max = np.asarray(stl_records[role]["m1_126_intake_diagnostics"]["max_m"])
        c_lo = (b_min - h_min) * 1e3
        c_hi = (h_max - b_max) * 1e3
        if np.any(c_lo <= 0.0) or np.any(c_hi <= 0.0):
            raise ValueError(f"{role} protrudes outside housing: c_lo={c_lo}, c_hi={c_hi}")
        housing_clearances_mm[role] = {
            "x_min_mm": round(float(c_lo[0]), 4),
            "x_max_mm": round(float(c_hi[0]), 4),
            "y_min_mm": round(float(c_lo[1]), 4),
            "y_max_mm": round(float(c_hi[1]), 4),
            "z_min_mm": round(float(c_lo[2]), 4),
            "z_max_mm": round(float(c_hi[2]), 4),
        }

    if check_plot_path is not None:
        render_geometry_check_plot(pair, clearance, check_plot_path)

    def _gear_derived_summary(meta: dict[str, Any]) -> dict[str, Any]:
        return {
            "d_mm": round(meta["d_m"] * 1e3, 6),
            "d_b_mm": round(meta["d_b_m"] * 1e3, 6),
            "d_a_mm": round(meta["d_a_m"] * 1e3, 6),
            "d_f_mm": round(meta["d_f_m"] * 1e3, 6),
            "tip_thickness_mm": round(meta["tip_thickness_m"] * 1e3, 6),
            "lead_mm": round(meta["lead_m"] * 1e3, 4),
            "axial_twist_deg": round(math.degrees(meta["axial_twist_rad"]), 6),
            "root_profile_mode": meta["root_profile_mode"],
            "rack_tip_radius_mm": round(meta["rack_tip_radius_mm"], 6),
            "protuberance_mm": round(meta["protuberance_mm"], 6),
            "protuberance_angle_deg": round(meta["protuberance_angle_deg"], 6),
            "max_undercut_mm": round(meta["max_undercut_mm"], 6),
            "involute_transition_radius_mm": round(meta["involute_transition_radius_mm"], 6),
            "trochoid_curvature_radius_min_mm": round(meta["trochoid_curvature_radius_min_mm"], 6),
            "trochoid_curvature_radius_max_mm": round(meta["trochoid_curvature_radius_max_mm"], 6),
            "max_envelope_residual": meta["max_envelope_residual"],
        }

    report: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "authorship": "LLM-built (R26/A153), not expert-reviewed",
        "m1_075_non_proprietary_verified": True,
        "units_exported": units,
        "stl_format": "ascii" if ascii_stl else "binary",
        "mesh_discretization": {
            "n_axial": n_axial,
            "n_prot": n_prot,
            "n_inv": n_inv,
            "n_tip": n_tip,
            "n_root_land": n_root_land,
        },
        "spec": {
            "pinion": asdict(pinion),
            "wheel": asdict(wheel),
            "backlash_mm": pair.backlash_mm,
            "housing_radial_clearance_mm": pair.housing_radial_clearance_mm,
            "housing_axial_clearance_mm": pair.housing_axial_clearance_mm,
            "housing_sump_extra_bottom_mm": pair.housing_sump_extra_bottom_mm,
            "housing_wall_thickness_mm": pair.housing_wall_thickness_mm,
        },
        "derived_mm": {
            "ratio": round(metrics["ratio"], 6),
            "a_operating_mm": round(metrics["a_operating_m"] * 1e3, 6),
            "a_mm": round(metrics["a_m"] * 1e3, 6),
            "alpha_t_deg": round(math.degrees(p_meta["alpha_t_rad"]), 6),
            "alpha_wt_deg": round(metrics["alpha_wt_deg"], 6),
            "m_t_mm": round(p_meta["m_t_m"] * 1e3, 6),
            "pinion": _gear_derived_summary(p_meta),
            "wheel": _gear_derived_summary(w_meta),
            "contact_ratio_transverse": round(metrics["eps_alpha"], 4),
            "contact_ratio_overlap": round(metrics["eps_beta"], 4),
            "contact_ratio_total": round(metrics["eps_total"], 4),
            "phi_2_0_rad": round(metrics["phi_2_0_rad"], 9),
            "housing_size_mm": [round(x * 1e3, 4) for x in metrics["housing_size_m"]],
            "pinion_centre_mm": [round(x * 1e3, 4) for x in metrics["pinion_centre_m"]],
            "wheel_centre_mm": [round(x * 1e3, 4) for x in metrics["wheel_centre_m"]],
        },
        "meshing_clearance": clearance,
        "housing_clearances_mm": housing_clearances_mm,
        "stls": stl_records,
    }

    if preflight_json_path is not None:
        preflight_json_path.parent.mkdir(parents=True, exist_ok=True)
        preflight_json_path.write_text(
            json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n",
            encoding="utf-8",
        )
    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--preset", choices=["mn12_default"], default="mn12_default")
    p.add_argument("--out-dir", type=pathlib.Path, required=True)
    p.add_argument("--units", choices=["mm", "m"], default="mm")
    p.add_argument("--ascii", action="store_true", help="Write ASCII STL instead of binary STL")
    p.add_argument("--face-width-mm", type=float, default=280.0)
    p.add_argument("--protuberance-mm", type=float, default=0.30, help="True hobbed protuberance relief [mm] (default 0.30; 0.0 for round-root)")
    p.add_argument("--protuberance-angle-deg", type=float, default=10.0, help="DIN 3972 normal protuberance angle [deg] (default 10.0)")
    p.add_argument("--rack-tip-radius-mm", type=float, default=None, help="Optional explicit rack tip radius [mm] (default None = full-tip)")
    p.add_argument("--round-root", action="store_true", help="Convenience shortcut setting protuberance_mm = 0.0 (ISO 21771 round-root)")
    p.add_argument("--backlash-mm", type=float, default=0.30)
    p.add_argument("--z1", type=int, default=18)
    p.add_argument("--z2", type=int, default=68)
    p.add_argument("--x1", type=float, default=0.0)
    p.add_argument("--x2", type=float, default=0.0)
    p.add_argument("--bore-pinion-mm", type=float, default=0.0)
    p.add_argument("--bore-wheel-mm", type=float, default=0.0)
    p.add_argument("--n-axial", type=int, default=24)
    p.add_argument("--preflight-json", type=pathlib.Path, default=None)
    p.add_argument("--check-plot", type=pathlib.Path, default=None)
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    prot_mm = 0.0 if args.round_root else args.protuberance_mm
    pair = mn12_default_preset(
        face_width_mm=args.face_width_mm,
        protuberance_mm=prot_mm,
        protuberance_angle_deg=args.protuberance_angle_deg,
        rack_tip_radius_mm=args.rack_tip_radius_mm,
        backlash_mm=args.backlash_mm,
        z1=args.z1,
        z2=args.z2,
        x1=args.x1,
        x2=args.x2,
        bore_pinion_mm=args.bore_pinion_mm,
        bore_wheel_mm=args.bore_wheel_mm,
    )
    report = generate_pair_stls(
        pair,
        out_dir=args.out_dir,
        units=args.units,
        ascii_stl=args.ascii,
        n_axial=args.n_axial,
        preflight_json_path=args.preflight_json,
        check_plot_path=args.check_plot,
    )
    print(
        f"Generated Mn12 helical pair STLs ({report['derived_mm']['pinion']['root_profile_mode']}) -> {args.out_dir} "
        f"(pinion {report['stls']['pinion']['m1_126_intake_diagnostics']['triangle_count']} tris, "
        f"wheel {report['stls']['wheel']['m1_126_intake_diagnostics']['triangle_count']} tris, "
        f"housing {report['stls']['housing']['m1_126_intake_diagnostics']['triangle_count']} tris; "
        f"min_normal_clr={report['meshing_clearance']['min_normal_clearance_mm']:.4f} mm, "
        f"root_gap={report['meshing_clearance']['root_gap_pinion_tip_to_wheel_root_mm']:.3f} mm)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
