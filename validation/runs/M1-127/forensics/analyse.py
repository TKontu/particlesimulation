#!/usr/bin/env python3
"""Offline physics forensics for M1-127 (FZG C-PT M1-036 & smooth-disk M1-035).

LLM-built (R26/A141), not expert-reviewed. Pure offline CPU analysis (stdlib + numpy/scipy/matplotlib).
Zero GPU usage; zero edits outside validation/runs/M1-127/.
Deterministic: consecutive invocations produce byte-identical summary.json with SHA-256 spot-checks
of archived raw inputs and zero absolute worktree paths.

Tracks:
  1. Time-series ramp vs steady evolution (OP-10/11/12 x 2.0/1.5/1.0 mm + variants)
  2. Spatial oil-distribution, cavity evacuation & tooth-trough filling (PSSTATE checkpoints)
  3. Exact CPU per-body (pinion vs wheel) force-term & spatial-zone torque decomposition
     matching kernels/wall_map_fast.cu (including pinch_relief, contact-layer ramp, steric barrier,
     corner_exact_normal) cross-checked against record.json body_loads
  4. M1-035 smooth-disk 2.0/1.5/1.0 mm boundary-layer velocity profile & rising entrainment flux

Usage:
    python3 validation/runs/M1-127/forensics/analyse.py [--no-plot]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import pathlib
import struct
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.spatial import cKDTree

HERE = pathlib.Path(__file__).resolve().parent
DATA_ROOT = pathlib.Path("/work/particlesimulation-data/validation/runs")

SUMMARY_FILENAME = "summary.json"
SLICE_FILENAME = "slices_diagnosis.png"

# Liu et al. (2018) Fig. 7 reference data (from validation/data/fzg_cpt/operating_points.csv)
LIU_REF: dict[str, dict[str, float]] = {
    "OP-10": {
        "v_t_m_s": 10.5,
        "exp_total_w": 23.9,
        "exp_sd_w": 14.0,
        "cfd_total_w": 27.9,
        "cfd_pinion_w": 6.5,
        "cfd_wheel_w": 21.4,
        "cfd_f1_pct": 23.3,
    },
    "OP-11": {
        "v_t_m_s": 15.7,
        "exp_total_w": 98.9,
        "exp_sd_w": 21.5,
        "cfd_total_w": 102.2,
        "cfd_pinion_w": 13.6,
        "cfd_wheel_w": 88.7,
        "cfd_f1_pct": 13.3,
    },
    "OP-12": {
        "v_t_m_s": 20.0,
        "exp_total_w": 201.1,
        "exp_sd_w": 31.4,
        "cfd_total_w": 194.2,
        "cfd_pinion_w": 29.1,
        "cfd_wheel_w": 165.1,
        "cfd_f1_pct": 15.0,
    },
}

# M1-075-clean structured literature comparison (numerical values, mechanisms, citations only; zero verbatim text)
LITERATURE_REF: dict[str, Any] = {
    "liu_2018_2019_fzg_sph": {
        "citation": "Liu, Arfaoui, Stanic, Montigny, Jurkschat, Lohner & Stahl, Proc IMechE Part J (2018/2019), DOI:10.1177/1350650118760626",
        "solver": "FluiDyna nanoFluidX (2-phase oil+air WCSPH, quintic spline, Adami dummy particles, transport velocity)",
        "resolution_mm": 1.0,
        "particles": 2986822,
        "fzg_cpt_torque_nm": {
            "vt_8p3_60C": {"sph": 0.123, "exp": 0.318, "err_pct": -61.0},
            "vt_8p3_90C": {"sph": 0.098, "exp": 0.297, "err_pct": -67.0},
            "vt_8p3_120C": {"sph": 0.085, "exp": 0.277, "err_pct": -69.0},
            "vt_20p0_60C": {"sph": 0.261, "exp": 0.584, "err_pct": -55.0},
            "vt_20p0_90C": {"sph": 0.216, "exp": 0.711, "err_pct": -70.0},
            "vt_20p0_120C": {"sph": 0.199, "exp": 1.130, "err_pct": -82.0},
        },
        "key_findings": [
            "Even 2-phase oil+air SPH at 1.0 mm underpredicts FZG C-PT churning torque by 55-82% (matching our OP-12 -57%).",
            "At 20.0 m/s, SPH predicts the inverted viscosity trend (torque drops 60->120 C) while experiment rises (Mauz 1987 trough-refill effect).",
            "Authors attribute underprediction to missing turbulence modelling (side-wall shear + tooth-detachment vortices) and sharp kernel-support velocity drop near walls.",
        ],
    },
    "ji_2018_multiphase_sph_piv": {
        "citation": "Ji, Stanic, Hartono & Chernoray, Tribology International (2018), DOI:10.1016/j.triboint.2018.05.034",
        "solver": "FluiDyna nanoFluidX (2-phase oil+air WCSPH, CSF surface tension alpha=0.03, 4 dummy wall layers, transport velocity)",
        "resolution_mm": 1.0,
        "particles": 3088805,
        "regime_vt_m_s": [0.55, 1.10, 1.62],
        "key_findings": [
            "Captures 3 aeration bubble scales (6-12 mm trapped between teeth, 2-5 mm near gear, 1 mm dispersed) and 45-deg bath-entry flow separation.",
            "Explicitly reports inability of uniform 1.0 mm SPH to resolve thin oil films on gear surfaces and need for improved wall-bounded turbulence modelling.",
        ],
    },
    "yu_2025_arxiv_2512_09904": {
        "citation": "Yu, Wu, Haidn & Hu (2025), arXiv:2512.09904 (GPU-accelerated fluid-solid-thermal SPH for industrial bevel-helical reducer)",
        "key_findings": [
            "Demonstrates multi-million-particle GPU SPH scaling of splash dynamics and churning power across 150-600 rad/s (nearly 10x rise) and coupled thermal evolution.",
        ],
    },
    "murthy_2025_arxiv_2511_00496": {
        "citation": "Murthy, Lippert & Beck (2025), arXiv:2511.00496 (Evaluating simulation techniques for lubricant distribution in gearboxes)",
        "key_findings": [
            "Benchmarks Eulerian VOF (OpenFOAM/Fluent) vs Lagrangian SPH/meshfree (PreonLab/MESHFREE) on lubricant distribution, wetted area, and churning losses.",
        ],
    },
    "changenet_velex_2007_2008": {
        "citation": "Changenet & Velex, ASME J. Mech. Des. (2007, 2008) (Semi-empirical churning loss correlation & housing clearance effects)",
        "fzg_cpt_scaling_40C": {
            "pinion_h_over_Rp": 0.251,
            "wheel_h_over_Rp": 0.500,
            "wheel_to_pinion_immersion_factor_1p5": 2.81,
            "op11_Re_pinion": 5860,
            "op11_Re_wheel": 8790,
            "op12_Re_pinion": 7460,
            "op12_Re_wheel": 11200,
            "turbulent_threshold_Re": 2250,
        },
        "key_findings": [
            "Both FZG OP-11 and OP-12 lie firmly in the turbulent churning regime (Re = 5,860-11,200 >> Re_c = 2,250).",
            "C_ch ~ 0.5*rho*omega^2*b*R_p^4*C_m with (h/R_p)^1.5 predicts wheel dominance (~80-85% of total power, f_1 ~ 15-20%), matching Liu 2018 CFD.",
            "Axial wall clearances dominate housing-enclosure churning sensitivity more strongly than radial clearances.",
        ],
    },
}
FZG_RUNS: dict[str, dict[str, Any]] = {
    "op03_2mm": {"rel": "M1-036/stage1_op03_v3/op03_2mm", "op": "OP-03", "dp_mm": 2.0, "variant": "baseline"},
    "op03_15mm": {"rel": "M1-036/stage1_op03_v3/op03_15mm", "op": "OP-03", "dp_mm": 1.5, "variant": "baseline"},
    "op03_15mm_no_suction": {"rel": "M1-036/stage1_op03_v3/op03_15mm_no_suction", "op": "OP-03", "dp_mm": 1.5, "variant": "no_suction"},
    "op03_1mm": {"rel": "M1-036/stage1_op03_v3/op03_1mm", "op": "OP-03", "dp_mm": 1.0, "variant": "baseline"},
    "op10_2mm": {"rel": "M1-122/op10_2mm", "op": "OP-10", "dp_mm": 2.0, "variant": "baseline"},
    "op10_2mm_no_suction": {"rel": "M1-036/stage2a_no_suction/op10_2mm_no_suction", "op": "OP-10", "dp_mm": 2.0, "variant": "no_suction"},
    "op10_15mm": {"rel": "M1-036/stage2b_op10_and_visc/op10_15mm", "op": "OP-10", "dp_mm": 1.5, "variant": "baseline"},
    "op10_1mm": {"rel": "M1-036/stage2b_op10_and_visc/op10_1mm", "op": "OP-10", "dp_mm": 1.0, "variant": "baseline"},
    "op11_2mm": {"rel": "M1-122/op11_2mm", "op": "OP-11", "dp_mm": 2.0, "variant": "baseline"},
    "op11_2mm_no_suction": {"rel": "M1-036/stage2a_no_suction/op11_2mm_no_suction", "op": "OP-11", "dp_mm": 2.0, "variant": "no_suction"},
    "op11_15mm": {"rel": "M1-122/op11_15mm", "op": "OP-11", "dp_mm": 1.5, "variant": "baseline"},
    "op11_15mm_no_suction": {"rel": "M1-036/stage2a_no_suction/op11_15mm_no_suction", "op": "OP-11", "dp_mm": 1.5, "variant": "no_suction"},
    "op11_15mm_monaghan_central": {"rel": "M1-036/stage2b_op10_and_visc/op11_15mm_monaghan_central", "op": "OP-11", "dp_mm": 1.5, "variant": "monaghan_central"},
    "op11_1mm": {"rel": "M1-036/stage2b_op11_1mm/op11_1mm", "op": "OP-11", "dp_mm": 1.0, "variant": "baseline"},
    "op11_1mm_monaghan_central": {"rel": "M1-036/stage2b_op11_1mm_monaghan/op11_1mm_monaghan_central", "op": "OP-11", "dp_mm": 1.0, "variant": "monaghan_central"},
    "op12_2mm": {"rel": "M1-036/stage3_op12/op12_2mm", "op": "OP-12", "dp_mm": 2.0, "variant": "baseline"},
    "op12_15mm": {"rel": "M1-036/stage3_op12/op12_15mm", "op": "OP-12", "dp_mm": 1.5, "variant": "baseline"},
    "op12_1mm": {"rel": "M1-036/stage3_op12/op12_1mm", "op": "OP-12", "dp_mm": 1.0, "variant": "baseline"},
}

M1035_RUNS: dict[str, dict[str, Any]] = {
    "base_2mm": {"rel": "M1-035/base_1mm/base_2mm", "dp_mm": 2.0},
    "base_1.5mm": {"rel": "M1-035/base_1mm/base_1.5mm", "dp_mm": 1.5},
    "base_1mm": {"rel": "M1-035/base_1mm/base_1mm", "dp_mm": 1.0},
}


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_psstate_header(path: pathlib.Path) -> dict[str, Any]:
    with path.open("rb") as fh:
        prefix = fh.read(20)
        if len(prefix) < 20 or prefix[:8] != b"PSSTATE\0":
            raise ValueError(f"{path} is not PSSTATE")
        fmt, hdr_len = struct.unpack("<IQ", prefix[8:20])
        if fmt != 2:
            raise ValueError(f"{path} is not PSSTATE format 2 (got {fmt})")
        return json.loads(fh.read(hdr_len))


def read_psstate(path: pathlib.Path) -> tuple[dict[str, Any], np.ndarray]:
    """Read PSSTATE format-2 binary -> (header, fluid_active[N, 7] of x,y,z,vx,vy,vz,rho)."""
    b = path.read_bytes()
    if len(b) < 28:
        raise ValueError(f"{path} is too short ({len(b)} bytes)")
    fmt, hdr_len = struct.unpack("<IQ", b[8:20])
    if b[:8] != b"PSSTATE\0" or fmt != 2:
        raise ValueError(f"{path} is not PSSTATE format 2")
    header = json.loads(b[20 : 20 + hdr_len])
    at = 20 + hdr_len

    def read_arr() -> np.ndarray:
        nonlocal at
        size, count = struct.unpack("<IQ", b[at : at + 12])
        if size not in (4, 8) or at + 12 + size * count > len(b) - 8:
            raise ValueError(f"{path} array truncated at offset {at}")
        arr = np.frombuffer(b, f"<u{size}", count, at + 12)
        at += 12 + size * count
        return arr

    for _ in range(int(header["host_arrays"])):
        read_arr()
    cols = [read_arr().view("<f8") for _ in range(7)]
    removed = read_arr()
    fluid = np.stack(cols, axis=1)
    return header, fluid[removed == 0]


def involute(a: float) -> float:
    return math.tan(a) - a


class InvoluteGearGeom:
    """Exact DIN 3960 / ISO 21771 involute gear matching crates/particlesimulation/src/gear_sump.rs."""

    def __init__(self, spec: dict[str, Any]) -> None:
        self.cx, self.cy, self.cz = [float(v) for v in spec["centre_m"]]
        self.m = float(spec["module_m"])
        self.z = int(spec["teeth"])
        self.alpha_n = math.radians(float(spec["pressure_angle_deg"]))
        self.x = float(spec["profile_shift"])
        self.ra = 0.5 * float(spec["tip_diameter_m"])
        self.rf = 0.5 * float(spec["root_diameter_m"])
        self.hl = 0.5 * float(spec["face_width_m"])
        self.rp = 0.5 * self.m * self.z
        self.rb = self.rp * math.cos(self.alpha_n)
        self.pitch = 2.0 * math.pi / self.z
        self.psi_pitch = (0.5 * math.pi + 2.0 * self.x * math.tan(self.alpha_n)) / self.z
        self.base_half = self.psi_pitch + involute(self.alpha_n)
        self.poly = self._build_poly(2048)

    def tooth_half_angle(self, r: np.ndarray | float) -> np.ndarray:
        r_arr = np.asarray(r, dtype=np.float64)
        out = np.full_like(r_arr, self.base_half)
        m = r_arr > self.rb
        if np.any(m):
            a = np.arccos(np.clip(self.rb / r_arr[m], -1.0, 1.0))
            out[m] = self.base_half - (np.tan(a) - a)
        return out

    def contains_2d(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        r = np.hypot(x, y)
        inside = r <= self.rf
        mid = (r > self.rf) & (r <= self.ra)
        if np.any(mid):
            th = np.arctan2(y[mid], x[mid])
            phi = np.abs(th - np.round(th / self.pitch) * self.pitch)
            inside[mid] = phi <= self.tooth_half_angle(r[mid])
        return inside

    def trough_free_volume_m3(self) -> float:
        """Exact free fluid volume inside the tooth annulus (r_f <= r <= r_a, |z-cz| <= hl)."""
        # Midpoint radial integration of free angular fraction
        n_r = 512
        rs = np.linspace(self.rf, self.ra, n_r)
        dr = rs[1] - rs[0]
        half_ang = self.tooth_half_angle(rs)
        free_frac = 1.0 - (2.0 * half_ang) / self.pitch
        area_free = float(np.sum(2.0 * math.pi * rs * free_frac) * dr)
        return area_free * (2.0 * self.hl)

    def _build_poly(self, n: int) -> np.ndarray:
        per_tooth = max(n // self.z, 16)
        n_flank = max(per_tooth // 3, 6)
        n_tip = max(per_tooth // 6, 2)
        n_root = max(per_tooth // 12, 1)
        psi_root = float(self.tooth_half_angle(self.rf))
        psi_tip = float(self.tooth_half_angle(self.ra))
        r_start = max(self.rf, self.rb)
        a_start = math.acos(min(max(self.rb / r_start, -1.0), 1.0))
        a_tip = math.acos(min(max(self.rb / self.ra, -1.0), 1.0))
        pts = []
        for k in range(self.z):
            c = k * self.pitch
            for i in range(n_root):
                t = c - 0.5 * self.pitch + (0.5 * self.pitch - psi_root) * (i / n_root)
                pts.append((self.rf * math.cos(t), self.rf * math.sin(t)))
            if self.rf < self.rb:
                pts.append((self.rf * math.cos(c - self.base_half), self.rf * math.sin(c - self.base_half)))
            for i in range(n_flank + 1):
                a = a_start + (a_tip - a_start) * (i / n_flank)
                r = self.rb / math.cos(a)
                t = c - (self.base_half - involute(a))
                pts.append((r * math.cos(t), r * math.sin(t)))
            for i in range(1, n_tip):
                t = c - psi_tip + (2.0 * psi_tip) * (i / n_tip)
                pts.append((self.ra * math.cos(t), self.ra * math.sin(t)))
            for i in range(n_flank, -1, -1):
                a = a_start + (a_tip - a_start) * (i / n_flank)
                r = self.rb / math.cos(a)
                t = c + (self.base_half - involute(a))
                pts.append((r * math.cos(t), r * math.sin(t)))
            if self.rf < self.rb:
                pts.append((self.rf * math.cos(c + self.base_half), self.rf * math.sin(c + self.base_half)))
            for i in range(1, n_root):
                t = c + psi_root + (0.5 * self.pitch - psi_root) * (i / n_root)
                pts.append((self.rf * math.cos(t), self.rf * math.sin(t)))
        return np.asarray(pts, dtype=np.float64)


def _make_rays(n_mu: int = 16, n_phi: int = 16) -> tuple[np.ndarray, np.ndarray]:
    mu, w_mu = np.polynomial.legendre.leggauss(n_mu)
    phi = (np.arange(n_phi) + 0.5) * (2.0 * np.pi / n_phi)
    w_phi = 2.0 * np.pi / n_phi
    MU, PHI = np.meshgrid(mu, phi, indexing="ij")
    W = (w_mu[:, None] * w_phi * np.ones_like(PHI)).ravel()
    s = np.sqrt(np.maximum(1.0 - MU * MU, 0.0))
    E = np.stack([(s * np.cos(PHI)).ravel(), (s * np.sin(PHI)).ravel(), MU.ravel()], axis=1)
    return E, W


class GearSectorWallMap:
    """Exact 1-half-tooth-sector 3D wall map table (z-fold rotational + mirror symmetry).

    Stores S, G, L, M, T(6), K(6), d, and grad_d(3) for corner_exact_normal.
    """

    def __init__(self, gear: InvoluteGearGeom, dp: float, h_ratio: float = 1.5) -> None:
        self.gear = gear
        self.dp = dp
        self.h = h_ratio * dp
        self.reach = 2.0 * self.h
        self.alpha = 21.0 / (16.0 * math.pi * self.h**3)
        self.cs = self.alpha * self.h**3
        self.cg = self.alpha * self.h**2
        self.cl = self.alpha * self.h

        self.r_min = gear.rf - self.reach
        self.r_max = gear.ra + self.reach
        nr = int(round((self.r_max - self.r_min) / (0.5 * dp))) + 1
        self.r_grid = np.linspace(self.r_min, self.r_max, nr)
        self.dr = float(self.r_grid[1] - self.r_grid[0])

        nphi = 19
        self.phi_grid = np.linspace(0.0, 0.5 * gear.pitch, nphi)
        self.dphi = float(self.phi_grid[1] - self.phi_grid[0])

        self.z_max = gear.hl + self.reach
        nz = int(round(self.z_max / (0.5 * dp))) + 1
        self.z_grid = np.linspace(0.0, self.z_max, nz)
        self.dz = float(self.z_grid[1] - self.z_grid[0])

        self._build_grid_spherical()
        self.web_1d = self.grid[0, 0, :, :].copy()
        self.web_1d[:, 18] = self.z_grid - self.gear.hl
        self.web_1d[:, 19] = 0.0
        self.web_1d[:, 20] = 0.0
        self.web_1d[:, 21] = 1.0

    def _build_grid_spherical(self) -> None:
        nq = 12
        q_xi, q_wi = np.polynomial.legendre.leggauss(nq)
        q = 0.5 * (q_xi + 1.0) * 2.0
        wq = q_wi
        r_q = q * self.h

        t = 1.0 - 0.5 * q
        w_val = (t**4) * (2.0 * q + 1.0)
        mwp = 5.0 * q * (t**3)

        E, W_om = _make_rays(16, 16)
        rq_all = np.repeat(r_q, len(W_om))
        E_all = np.tile(E, (nq, 1))
        dx_q = rq_all * E_all[:, 0]
        dy_q = rq_all * E_all[:, 1]
        dz_q = rq_all * E_all[:, 2]

        ww = (wq[:, None] * W_om[None, :]).ravel()
        fS = self.cs * (np.repeat(q * q * w_val, len(W_om)) * ww)
        fG = self.cg * (np.repeat(q * q * mwp, len(W_om)) * ww)
        fL = self.cl * (np.repeat(q * mwp, len(W_om)) * ww)
        fT = self.cs * (np.repeat(q * q * q * mwp, len(W_om)) * ww)

        ex, ey, ez = E_all[:, 0], E_all[:, 1], E_all[:, 2]
        Q_mat = np.column_stack([
            fS,
            fG * ex, fG * ey, fG * ez,
            fL,
            fG,
            fT * ex * ex, fT * ex * ey, fT * ex * ez, fT * ey * ey, fT * ey * ez, fT * ez * ez,
            fL * ex * ex, fL * ex * ey, fL * ex * ez, fL * ey * ey, fL * ey * ez, fL * ez * ez,
        ])

        nr, nphi, nz = len(self.r_grid), len(self.phi_grid), len(self.z_grid)
        self.grid = np.zeros((nr, nphi, nz, 22), dtype=np.float64)

        poly = self.gear.poly
        pa = poly
        pb = np.roll(poly, -1, axis=0)
        ab = pb - pa
        ab2 = np.sum(ab * ab, axis=1)

        R2, P2 = np.meshgrid(self.r_grid, self.phi_grid, indexing="ij")
        X2 = (R2 * np.cos(P2)).ravel()
        Y2 = (R2 * np.sin(P2)).ravel()
        inside2 = self.gear.contains_2d(X2, Y2)

        d2 = np.empty(len(X2), dtype=np.float64)
        nx2 = np.empty(len(X2), dtype=np.float64)
        ny2 = np.empty(len(X2), dtype=np.float64)
        for idx in range(len(X2)):
            px, py = X2[idx], Y2[idx]
            vx = px - pa[:, 0]
            vy = py - pa[:, 1]
            u = np.clip((vx * ab[:, 0] + vy * ab[:, 1]) / np.maximum(ab2, 1e-30), 0.0, 1.0)
            cx = pa[:, 0] + u * ab[:, 0] - px
            cy = pa[:, 1] + u * ab[:, 1] - py
            dist2 = cx * cx + cy * cy
            j = int(np.argmin(dist2))
            dist = math.sqrt(float(dist2[j]))
            d2[idx] = dist
            if dist > 1e-12:
                sgn = -1.0 if not inside2[idx] else 1.0
                nx2[idx] = sgn * cx[j] / dist
                ny2[idx] = sgn * cy[j] / dist
            else:
                nx2[idx] = math.cos(P2.ravel()[idx])
                ny2[idx] = math.sin(P2.ravel()[idx])

        qx = X2[:, None] + dx_q[None, :]
        qy = Y2[:, None] + dy_q[None, :]
        in2_q = self.gear.contains_2d(qx.ravel(), qy.ravel()).reshape(len(X2), len(dx_q))

        hl = self.gear.hl
        for iz, zv in enumerate(self.z_grid):
            in_z = np.abs(zv + dz_q) <= hl
            mask = (in2_q & in_z[None, :]).astype(np.float64)
            vals = mask @ Q_mat
            dz_out = zv - hl
            sd = np.where(
                inside2 & (dz_out <= 0.0),
                -np.minimum(d2, -dz_out),
                np.where(inside2, dz_out, np.where(dz_out <= 0.0, d2, np.hypot(d2, dz_out))),
            )
            # Outward unit normal of signed distance field d (pointing fluid-ward)
            gx_d = np.where(
                inside2 & (dz_out <= 0.0),
                np.where(d2 <= -dz_out, nx2, 0.0),
                np.where(inside2, 0.0, np.where(dz_out <= 0.0, nx2, nx2 * d2 / np.maximum(np.hypot(d2, dz_out), 1e-12))),
            )
            gy_d = np.where(
                inside2 & (dz_out <= 0.0),
                np.where(d2 <= -dz_out, ny2, 0.0),
                np.where(inside2, 0.0, np.where(dz_out <= 0.0, ny2, ny2 * d2 / np.maximum(np.hypot(d2, dz_out), 1e-12))),
            )
            gz_d = np.where(
                inside2 & (dz_out <= 0.0),
                np.where(d2 <= -dz_out, 0.0, 1.0),
                np.where(inside2, 1.0, np.where(dz_out <= 0.0, 0.0, dz_out / np.maximum(np.hypot(d2, dz_out), 1e-12))),
            )
            self.grid[:, :, iz, :18] = vals.reshape(nr, nphi, 18)
            self.grid[:, :, iz, 18] = sd.reshape(nr, nphi)
            self.grid[:, :, iz, 19] = gx_d.reshape(nr, nphi)
            self.grid[:, :, iz, 20] = gy_d.reshape(nr, nphi)
            self.grid[:, :, iz, 21] = gz_d.reshape(nr, nphi)

    def query(self, pts_rest: np.ndarray) -> dict[str, np.ndarray]:
        x, y, z = pts_rest[:, 0], pts_rest[:, 1], pts_rest[:, 2]
        N = len(pts_rest)
        r = np.hypot(x, y)
        z_abs = np.abs(z)
        sgn_z = np.where(z >= 0.0, 1.0, -1.0)

        out = np.zeros((N, 22), dtype=np.float64)
        out[:, 18] = 1.0
        in_box = (r <= self.r_max) & (z_abs <= self.z_max)
        if not np.any(in_box):
            return self._unpack(out, np.zeros(N), np.ones(N), sgn_z)

        web = in_box & (r < self.r_min)
        if np.any(web):
            zf = np.clip(z_abs[web] / self.dz, 0.0, len(self.z_grid) - 1.000001)
            iz = zf.astype(np.int64)
            fz = (zf - iz)[:, None]
            out[web] = (1.0 - fz) * self.web_1d[iz] + fz * self.web_1d[iz + 1]

        tz = in_box & (r >= self.r_min)
        rot_angle = np.zeros(N, dtype=np.float64)
        sgn_phi = np.ones(N, dtype=np.float64)
        if np.any(tz):
            th = np.arctan2(y[tz], x[tz])
            k_tooth = np.round(th / self.gear.pitch)
            base_ang = k_tooth * self.gear.pitch
            dth = th - base_ang
            sp = np.where(dth >= 0.0, 1.0, -1.0)
            phi = np.abs(dth)
            rot_angle[tz] = base_ang
            sgn_phi[tz] = sp

            rf = np.clip((r[tz] - self.r_min) / self.dr, 0.0, len(self.r_grid) - 1.000001)
            pf = np.clip(phi / self.dphi, 0.0, len(self.phi_grid) - 1.000001)
            zf = np.clip(z_abs[tz] / self.dz, 0.0, len(self.z_grid) - 1.000001)
            ir, ip, iz = rf.astype(np.int64), pf.astype(np.int64), zf.astype(np.int64)
            fr, fp, fz = (rf - ir)[:, None], (pf - ip)[:, None], (zf - iz)[:, None]

            g = self.grid
            c00 = g[ir, ip, iz] * (1 - fr) + g[ir + 1, ip, iz] * fr
            c10 = g[ir, ip + 1, iz] * (1 - fr) + g[ir + 1, ip + 1, iz] * fr
            c01 = g[ir, ip, iz + 1] * (1 - fr) + g[ir + 1, ip, iz + 1] * fr
            c11 = g[ir, ip + 1, iz + 1] * (1 - fr) + g[ir + 1, ip + 1, iz + 1] * fr
            out[tz] = (c00 * (1 - fp) + c10 * fp) * (1 - fz) + (c01 * (1 - fp) + c11 * fp) * fz

        return self._unpack(out, rot_angle, sgn_phi, sgn_z)

    def _unpack(
        self, raw: np.ndarray, base_ang: np.ndarray, sgn_phi: np.ndarray, sgn_z: np.ndarray
    ) -> dict[str, np.ndarray]:
        S = raw[:, 0]
        gx = raw[:, 1]
        gy = raw[:, 2] * sgn_phi
        gz = raw[:, 3] * sgn_z
        L = raw[:, 4]
        M = raw[:, 5]
        d = raw[:, 18]
        co, si = np.cos(base_ang), np.sin(base_ang)
        G = np.column_stack([co * gx - si * gy, si * gx + co * gy, gz])

        ndx = raw[:, 19]
        ndy = raw[:, 20] * sgn_phi
        ndz = raw[:, 21] * sgn_z
        N_d = np.column_stack([co * ndx - si * ndy, si * ndx + co * ndy, ndz])
        n_norm = np.linalg.norm(N_d, axis=1, keepdims=True)
        N_d = np.where(n_norm > 1e-12, N_d / np.maximum(n_norm, 1e-30), 0.0)

        def rot_sym(t6: np.ndarray) -> np.ndarray:
            txx = t6[:, 0]
            txy = t6[:, 1] * sgn_phi
            txz = t6[:, 2] * sgn_z
            tyy = t6[:, 3]
            tyz = t6[:, 4] * sgn_phi * sgn_z
            tzz = t6[:, 5]
            c2, s2, cs = co * co, si * si, co * si
            return np.column_stack([
                c2 * txx - 2.0 * cs * txy + s2 * tyy,
                cs * (txx - tyy) + (c2 - s2) * txy,
                co * txz - si * tyz,
                s2 * txx + 2.0 * cs * txy + c2 * tyy,
                si * txz + co * tyz,
                tzz,
            ])

        return {
            "S": S,
            "G": G,
            "L": L,
            "M": M,
            "T": rot_sym(raw[:, 6:12]),
            "K": rot_sym(raw[:, 12:18]),
            "d": d,
            "N_d": N_d,
        }


def angle_at(t: float, omega: float, ramp_s: float) -> tuple[float, float, float]:
    """Exact RotatingBody::angle, omega, alpha from crates/particlesimulation/src/kinematics.rs."""
    if t <= 0.0:
        return 0.0, 0.0, 0.0
    if t < ramp_s:
        return 0.5 * omega * t * t / ramp_s, omega * t / ramp_s, omega / ramp_s
    return 0.5 * omega * ramp_s + omega * (t - ramp_s), omega, 0.0


def _t_times(t6: np.ndarray, v: np.ndarray) -> np.ndarray:
    return np.column_stack([
        t6[:, 0] * v[:, 0] + t6[:, 1] * v[:, 1] + t6[:, 2] * v[:, 2],
        t6[:, 1] * v[:, 0] + t6[:, 3] * v[:, 1] + t6[:, 4] * v[:, 2],
        t6[:, 2] * v[:, 0] + t6[:, 4] * v[:, 1] + t6[:, 5] * v[:, 2],
    ])


def _rot_sym(t6: np.ndarray, co: float, si: float) -> np.ndarray:
    c2, s2, cs = co * co, si * si, co * si
    return np.column_stack([
        c2 * t6[:, 0] - 2.0 * cs * t6[:, 1] + s2 * t6[:, 3],
        cs * (t6[:, 0] - t6[:, 3]) + (c2 - s2) * t6[:, 1],
        co * t6[:, 2] - si * t6[:, 4],
        s2 * t6[:, 0] + 2.0 * cs * t6[:, 1] + c2 * t6[:, 3],
        si * t6[:, 2] + co * t6[:, 4],
        t6[:, 5],
    ])


def find_state_near(run_dir: pathlib.Path, target_t: float) -> tuple[pathlib.Path, float]:
    best_p: pathlib.Path | None = None
    best_t = 0.0
    best_err = 1e9
    for sp in sorted(run_dir.glob("*.state_*.bin")):
        hdr = read_psstate_header(sp)
        t_s = float(hdr["time_s"])
        err = abs(t_s - target_t)
        if err < best_err:
            best_err = err
            best_p = sp
            best_t = t_s
    if best_p is None:
        raise FileNotFoundError(f"No PSSTATE files in {run_dir}")
    return best_p, best_t


# ============================================================================
# Track 1: Time-series ramp vs steady evolution
# ============================================================================

def run_track1() -> dict[str, Any]:
    results: dict[str, Any] = {}
    run_keys = [
        "op10_2mm", "op10_15mm", "op10_1mm",
        "op11_2mm", "op11_15mm", "op11_1mm",
        "op12_2mm", "op12_15mm", "op12_1mm",
        "op11_1mm_monaghan_central", "op11_15mm_no_suction",
        "op11_15mm_monaghan_central", "op10_2mm_no_suction", "op11_2mm_no_suction",
        "op03_2mm", "op03_15mm", "op03_1mm",
    ]

    for key in run_keys:
        meta = FZG_RUNS[key]
        rec_path = DATA_ROOT / meta["rel"] / "record.json"
        rec = json.loads(rec_path.read_text())
        case = rec["case"]
        bodies_cfg = {b["label"]: b for b in case["bodies"]}
        om1_max = abs(float(bodies_cfg["pinion"]["omega_rad_s"]))
        om2_max = abs(float(bodies_cfg["wheel"]["omega_rad_s"]))
        ramp_s = float(bodies_cfg["pinion"]["ramp_s"])

        bl = {b["label"]: b["series"] for b in rec["scene"]["body_loads"]["bodies"]}
        t = np.asarray([float(r[0]) for r in bl["pinion"]], dtype=np.float64)
        t1 = np.asarray([abs(float(r[2])) for r in bl["pinion"]], dtype=np.float64)
        t2 = np.asarray([abs(float(r[2])) for r in bl["wheel"]], dtype=np.float64)

        # Exact instantaneous omega(t) for power
        frac = np.minimum(t / max(ramp_s, 1e-12), 1.0)
        p1 = t1 * (om1_max * frac)
        p2 = t2 * (om2_max * frac)
        ptot = p1 + p2

        if meta["op"] == "OP-03":
            windows = {
                "ramp": (0.0, ramp_s),
                "early_post_ramp": (ramp_s, ramp_s + 0.10),
                "transition": (0.20, 0.40),
                "steady_full": (0.40, 1.00),
                "steady_early": (0.40, 0.70),
                "steady_late": (0.70, 1.00),
            }
        else:
            windows = {
                "ramp": (0.00, 0.05),
                "early_post_ramp": (0.05, 0.10),
                "transition": (0.10, 0.20),
                "steady_full": (0.20, 0.50),
                "steady_early": (0.20, 0.35),
                "steady_late": (0.35, 0.50),
            }

        win_stats: dict[str, Any] = {}
        for wname, (w0, w1) in windows.items():
            m = (t >= w0 - 1e-12) & (t <= w1 + 1e-12)
            if not np.any(m):
                continue
            m_p1 = float(np.mean(p1[m]))
            m_p2 = float(np.mean(p2[m]))
            m_pt = m_p1 + m_p2
            win_stats[wname] = {
                "P1_w": round(m_p1, 3),
                "P2_w": round(m_p2, 3),
                "P_total_w": round(m_pt, 3),
                "f1_pct": round(100.0 * m_p1 / m_pt, 2) if m_pt > 0 else 0.0,
            }

        # Peak values (across full run and post-ramp)
        i_p1_pk = int(np.argmax(p1))
        i_p2_pk = int(np.argmax(p2))
        i_t1_pk = int(np.argmax(t1))
        i_t2_pk = int(np.argmax(t2))

        st = win_stats["steady_full"]
        ep = win_stats["early_post_ramp"]
        se = win_stats["steady_early"]
        sl = win_stats["steady_late"]

        entry: dict[str, Any] = {
            "op": meta["op"],
            "dp_mm": meta["dp_mm"],
            "variant": meta["variant"],
            "omega1_rad_s": round(om1_max, 3),
            "omega2_rad_s": round(om2_max, 3),
            "ramp_s": ramp_s,
            "windows": win_stats,
            "peaks": {
                "P1_peak_w": round(float(p1[i_p1_pk]), 3),
                "P1_peak_t_s": round(float(t[i_p1_pk]), 4),
                "P2_peak_w": round(float(p2[i_p2_pk]), 3),
                "P2_peak_t_s": round(float(t[i_p2_pk]), 4),
                "T1_peak_nm": round(float(t1[i_t1_pk]), 5),
                "T1_peak_t_s": round(float(t[i_t1_pk]), 4),
                "T2_peak_nm": round(float(t2[i_t2_pk]), 5),
                "T2_peak_t_s": round(float(t[i_t2_pk]), 4),
            },
            "collapse": {
                "P1_peak_to_steady": round(float(p1[i_p1_pk]) / st["P1_w"], 3) if st["P1_w"] > 0 else None,
                "P2_peak_to_steady": round(float(p2[i_p2_pk]) / st["P2_w"], 3) if st["P2_w"] > 0 else None,
                "P1_early_to_steady": round(ep["P1_w"] / st["P1_w"], 3) if st["P1_w"] > 0 else None,
                "P2_early_to_steady": round(ep["P2_w"] / st["P2_w"], 3) if st["P2_w"] > 0 else None,
                "P1_steady_late_vs_early_pct": round(100.0 * (sl["P1_w"] - se["P1_w"]) / se["P1_w"], 2) if se["P1_w"] > 0 else None,
                "P2_steady_late_vs_early_pct": round(100.0 * (sl["P2_w"] - se["P2_w"]) / se["P2_w"], 2) if se["P2_w"] > 0 else None,
                "Ptot_steady_late_vs_early_pct": round(100.0 * (sl["P_total_w"] - se["P_total_w"]) / se["P_total_w"], 2) if se["P_total_w"] > 0 else None,
            },
        }
        if meta["op"] in LIU_REF:
            ref = LIU_REF[meta["op"]]
            entry["vs_liu_cfd"] = {
                "P1_ratio_steady": round(st["P1_w"] / ref["cfd_pinion_w"], 3),
                "P2_ratio_steady": round(st["P2_w"] / ref["cfd_wheel_w"], 3),
                "P2_ratio_peak": round(float(p2[i_p2_pk]) / ref["cfd_wheel_w"], 3),
                "P2_ratio_early_post_ramp": round(ep["P2_w"] / ref["cfd_wheel_w"], 3),
                "Ptot_ratio_steady": round(st["P_total_w"] / ref["cfd_total_w"], 3),
            }
        results[key] = entry
    return results


# ============================================================================
# Track 2: Spatial oil-distribution, cavity evacuation & tooth-trough filling
# ============================================================================

def partition_fzg_state(
    fluid: np.ndarray,
    pinion: InvoluteGearGeom,
    wheel: InvoluteGearGeom,
    dp: float,
    h_oil: float,
    v_trough_1: float,
    v_trough_2: float,
) -> dict[str, Any]:
    x, y, z = fluid[:, 0], fluid[:, 1], fluid[:, 2]
    N = len(fluid)
    vol_p = dp**3

    z_mid = wheel.cz
    hl = wheel.hl
    r1 = np.hypot(x - pinion.cx, y - pinion.cy)
    r2 = np.hypot(x - wheel.cx, y - wheel.cy)
    dz = np.abs(z - z_mid)

    in_p_ann = (r1 <= pinion.ra + 2.0 * dp) & (dz <= hl + 2.0 * dp)
    in_w_ann = (r2 <= wheel.ra + 2.0 * dp) & (dz <= hl + 2.0 * dp)
    in_mesh = in_p_ann & in_w_ann
    p_only = in_p_ann & (~in_w_ann)
    w_only = in_w_ann & (~in_p_ann)

    sub = y < h_oil
    upp = ~sub
    x_mesh = 0.5 * ((pinion.cx + pinion.rp) + (wheel.cx - wheel.rp))

    # Tooth troughs (strictly within face width |z - z_mid| <= hl and r_f <= r <= r_a)
    in_p_trough = (r1 >= pinion.rf) & (r1 <= pinion.ra) & (dz <= hl)
    in_w_trough = (r2 >= wheel.rf) & (r2 <= wheel.ra) & (dz <= hl)

    outside = (~in_p_ann) & (~in_w_ann)
    sump_w = outside & sub & (x > x_mesh)
    sump_p = outside & sub & (x <= x_mesh)
    airborne = outside & upp

    # Axial distribution
    in_gear_z = dz <= hl
    near_z_walls = (z < 0.010) | (z > 0.046)

    # Submerged fraction of tooth-trough geometric volume (y < h_oil)
    # Exact angle subtended below y = h_oil at mid-tooth radius r_mid:
    def sub_frac_circle(cy: float, r_mid: float) -> float:
        cos_a = (cy - h_oil) / r_mid
        if cos_a >= 1.0:
            return 0.0
        if cos_a <= -1.0:
            return 1.0
        return math.acos(cos_a) / math.pi

    f_sub_1 = sub_frac_circle(pinion.cy, 0.5 * (pinion.rf + pinion.ra))
    f_sub_2 = sub_frac_circle(wheel.cy, 0.5 * (wheel.rf + wheel.ra))

    n_p_tr_sub = int(np.sum(in_p_trough & sub))
    n_p_tr_upp = int(np.sum(in_p_trough & upp))
    n_w_tr_sub = int(np.sum(in_w_trough & sub))
    n_w_tr_upp = int(np.sum(in_w_trough & upp))

    return {
        "n_fluid": N,
        "frac_wheel_only_sub": round(float(np.mean(w_only & sub)), 5),
        "frac_wheel_only_upp": round(float(np.mean(w_only & upp)), 5),
        "frac_pinion_only_sub": round(float(np.mean(p_only & sub)), 5),
        "frac_pinion_only_upp": round(float(np.mean(p_only & upp)), 5),
        "frac_mesh_zone": round(float(np.mean(in_mesh)), 5),
        "frac_sump_wheel_side": round(float(np.mean(sump_w)), 5),
        "frac_sump_pinion_side": round(float(np.mean(sump_p)), 5),
        "frac_airborne_walls": round(float(np.mean(airborne)), 5),
        "frac_total_submerged_y_lt_hoil": round(float(np.mean(sub)), 5),
        "frac_z_gear_face": round(float(np.mean(in_gear_z)), 5),
        "frac_z_near_housing_walls_10mm": round(float(np.mean(near_z_walls)), 5),
        "mean_abs_dz_mm": round(float(np.mean(dz) * 1000.0), 3),
        "wheel_trough": {
            "n_total": n_w_tr_sub + n_w_tr_upp,
            "n_sub": n_w_tr_sub,
            "n_upp": n_w_tr_upp,
            "fill_total": round((n_w_tr_sub + n_w_tr_upp) * vol_p / v_trough_2, 4),
            "fill_sub": round(n_w_tr_sub * vol_p / (v_trough_2 * f_sub_2), 4) if f_sub_2 > 0 else 0.0,
            "fill_upp": round(n_w_tr_upp * vol_p / (v_trough_2 * (1.0 - f_sub_2)), 4),
        },
        "pinion_trough": {
            "n_total": n_p_tr_sub + n_p_tr_upp,
            "n_sub": n_p_tr_sub,
            "n_upp": n_p_tr_upp,
            "fill_total": round((n_p_tr_sub + n_p_tr_upp) * vol_p / v_trough_1, 4),
            "fill_sub": round(n_p_tr_sub * vol_p / (v_trough_1 * f_sub_1), 4) if f_sub_1 > 0 else 0.0,
            "fill_upp": round(n_p_tr_upp * vol_p / (v_trough_1 * (1.0 - f_sub_1)), 4),
        },
    }


def make_initial_fzg_lattice(
    pinion: InvoluteGearGeom,
    wheel: InvoluteGearGeom,
    dp: float,
    h_oil: float,
    housing: list[float],
    start_ang1: float,
    start_ang2: float,
) -> np.ndarray:
    """Reconstruct exact t=0 fluid lattice (matching solver fill_height_m and clearance 0.5 dp)."""
    hx, hy, hz = housing
    xs = np.arange(0.5 * dp, hx - 0.25 * dp, dp)
    ys = np.arange(0.5 * dp, h_oil, dp)
    zs = np.arange(0.5 * dp, hz - 0.25 * dp, dp)
    X, Y, Z = np.meshgrid(xs, ys, zs, indexing="ij")
    pts = np.column_stack([X.ravel(), Y.ravel(), Z.ravel()])

    def outside_gear(g: InvoluteGearGeom, ang: float) -> np.ndarray:
        co, si = math.cos(ang), math.sin(ang)
        dx = pts[:, 0] - g.cx
        dy = pts[:, 1] - g.cy
        dz = np.abs(pts[:, 2] - g.cz)
        in_z = dz <= g.hl + 0.5 * dp
        rx = co * dx + si * dy
        ry = -si * dx + co * dy
        in2 = g.contains_2d(rx, ry)
        return ~(in_z & in2)

    keep = outside_gear(pinion, start_ang1) & outside_gear(wheel, start_ang2)
    return pts[keep]


def run_track2(pinion: InvoluteGearGeom, wheel: InvoluteGearGeom) -> dict[str, Any]:
    v_tr1 = pinion.trough_free_volume_m3()
    v_tr2 = wheel.trough_free_volume_m3()
    results: dict[str, Any] = {
        "geometry_ref": {
            "pinion_trough_free_vol_ml": round(v_tr1 * 1e6, 3),
            "wheel_trough_free_vol_ml": round(v_tr2 * 1e6, 3),
        },
        "t0_reference": {},
        "runs": {},
    }

    # Build t=0 reference for 2.0, 1.5, 1.0 mm from op11_1mm case geometry
    ref_rec = json.loads((DATA_ROOT / FZG_RUNS["op11_1mm"]["rel"] / "record.json").read_text())
    h_oil = float(ref_rec["case"]["fill_height_m"])
    housing = [float(v) for v in ref_rec["case"]["housing"]["size_m"]]
    sa1 = float(ref_rec["case"]["bodies"][0]["start_angle_rad"])
    sa2 = float(ref_rec["case"]["bodies"][1]["start_angle_rad"])
    for dp_mm in (2.0, 1.5, 1.0):
        dp = dp_mm * 1e-3
        pts0 = make_initial_fzg_lattice(pinion, wheel, dp, h_oil, housing, sa1, sa2)
        results["t0_reference"][f"{dp_mm:g}mm"] = partition_fzg_state(pts0, pinion, wheel, dp, h_oil, v_tr1, v_tr2)

    run_keys = [
        "op03_2mm", "op03_15mm", "op03_1mm",
        "op10_2mm", "op10_15mm", "op10_1mm",
        "op11_2mm", "op11_15mm", "op11_1mm",
        "op12_2mm", "op12_15mm", "op12_1mm",
        "op11_1mm_monaghan_central", "op11_15mm_no_suction",
    ]
    for key in run_keys:
        meta = FZG_RUNS[key]
        run_dir = DATA_ROOT / meta["rel"]
        dp = meta["dp_mm"] * 1e-3
        targets = [0.10, 0.50, 1.00] if meta["op"] == "OP-03" else (
            [0.05, 0.10, 0.30, 0.50] if (meta["dp_mm"] == 1.0 or meta["op"] == "OP-11") else [0.10, 0.30, 0.50]
        )
        snaps = []
        for tt in targets:
            sp, t_s = find_state_near(run_dir, tt)
            _, fl = read_psstate(sp)
            part = partition_fzg_state(fl, pinion, wheel, dp, h_oil, v_tr1, v_tr2)
            part["t_s"] = round(t_s, 5)
            part["state_file"] = sp.name
            snaps.append(part)
        results["runs"][key] = snaps
    return results


# ============================================================================
# Track 3: Exact CPU per-body force-term & spatial-zone torque decomposition
# ============================================================================

def eval_fzg_two_body_state(
    wmap_p: GearSectorWallMap,
    wmap_w: GearSectorWallMap,
    fluid: np.ndarray,
    t_s: float,
    case: dict[str, Any],
) -> dict[str, Any]:
    """Exact CPU replay of kernels/wall_map_fast.cu for Pinion + Wheel with pinch_relief."""
    wcsph = case["wcsph"]
    dp = float(case["spacing_m"])
    h = float(wcsph.get("h_ratio", 1.5)) * dp
    reach = 2.0 * h
    rho0 = float(case["density_kg_m3"])
    c0 = float(case["sound_speed_m_s"])
    mu = float(wcsph["viscosity_pa_s"])
    grav = float(wcsph.get("gravity_m_s2", 9.81))
    h_oil = float(case["fill_height_m"])
    mass = rho0 * (dp**3)

    wall_pclamp = bool(wcsph.get("wall_pressure_non_negative", False))
    pfloor = float(wcsph.get("tensile_pressure_floor_pa", -100000.0))
    pfloor_on = pfloor < 0.0
    limiter = bool(wcsph.get("riemann_dissipation_limiter", True))
    central = str(wcsph.get("viscosity_form", "morris")) == "monaghan_central"
    pinch_relief = bool(wcsph.get("wall_map_pinch_relief", False))
    corner_exact = bool(wcsph.get("wall_map_corner_exact_normal", False))
    corner_convex = bool(wcsph.get("wall_map_corner_convex_only", False))

    pos = fluid[:, 0:3]
    vel = fluid[:, 3:6]
    rho = fluid[:, 6]

    bodies_cfg = {b["label"]: b for b in case["bodies"]}
    wmaps = {"pinion": wmap_p, "wheel": wmap_w}

    # Query both gears for all fluid particles within either gear's bounding box
    gear_data: dict[str, dict[str, Any]] = {}
    in_any = np.zeros(len(fluid), dtype=bool)
    for name in ("pinion", "wheel"):
        wm = wmaps[name]
        g = wm.gear
        bx = pos[:, 0] - g.cx
        by = pos[:, 1] - g.cy
        bz = pos[:, 2] - g.cz
        near = (bx * bx + by * by <= (wm.r_max + 1e-6) ** 2) & (np.abs(bz) <= wm.z_max + 1e-6)
        in_any |= near

    idx_cand = np.nonzero(in_any)[0]
    pos_c = pos[idx_cand]
    vel_c = vel[idx_cand]
    rho_c = rho[idx_cand]
    N_c = len(idx_cand)

    # First pass: query both wall maps on idx_cand to get G, L, etc., and compute w_pinch
    gvx = np.zeros(N_c, dtype=np.float64)
    gvy = np.zeros(N_c, dtype=np.float64)
    gvz = np.zeros(N_c, dtype=np.float64)
    gsum = np.zeros(N_c, dtype=np.float64)
    act_cnt = np.zeros(N_c, dtype=np.int32)
    s_wall_sum = np.zeros(N_c, dtype=np.float64)

    for name in ("pinion", "wheel"):
        wm = wmaps[name]
        g = wm.gear
        cfg = bodies_cfg[name]
        om_max = float(cfg["omega_rad_s"])
        ramp_s = float(cfg["ramp_s"])
        sa = float(cfg["start_angle_rad"])
        ang_rot, om, alp = angle_at(t_s, om_max, ramp_s)
        ang = sa + ang_rot
        co, si = math.cos(ang), math.sin(ang)

        bx = pos_c[:, 0] - g.cx
        by = pos_c[:, 1] - g.cy
        bz = pos_c[:, 2] - g.cz
        pts_rest = np.column_stack([co * bx + si * by, -si * bx + co * by, bz])
        ws = wm.query(pts_rest)
        active = ws["L"] > 0.0

        G_r = ws["G"]
        G = np.column_stack([co * G_r[:, 0] - si * G_r[:, 1], si * G_r[:, 0] + co * G_r[:, 1], G_r[:, 2]])
        Nd_r = ws["N_d"]
        N_d = np.column_stack([co * Nd_r[:, 0] - si * Nd_r[:, 1], si * Nd_r[:, 0] + co * Nd_r[:, 1], Nd_r[:, 2]])
        T = _rot_sym(ws["T"], co, si)
        K = _rot_sym(ws["K"], co, si)

        gmag = np.linalg.norm(G, axis=1)
        ok = active & (gmag > 0.0)
        gvx += np.where(ok, G[:, 0], 0.0)
        gvy += np.where(ok, G[:, 1], 0.0)
        gvz += np.where(ok, G[:, 2], 0.0)
        gsum += np.where(ok, gmag, 0.0)
        act_cnt += ok.astype(np.int32)
        s_wall_sum += np.where(active, ws["S"], 0.0)

        gear_data[name] = {
            "active": active,
            "S": ws["S"],
            "G": G,
            "L": ws["L"],
            "T": T,
            "K": K,
            "d": ws["d"],
            "N_d": N_d,
            "bx": bx,
            "by": by,
            "bz": bz,
            "om": om,
            "alp": alp,
            "g": g,
        }

    # Exact w_pinch from kernels/wall_map_fast.cu:397-402
    w_pinch = np.zeros(N_c, dtype=np.float64)
    if pinch_relief:
        gvec_mag = np.sqrt(gvx * gvx + gvy * gvy + gvz * gvz)
        m_two = (act_cnt >= 2) & (gsum > 0.0)
        phi_pinch = np.where(m_two, 1.0 - gvec_mag / np.maximum(gsum, 1e-30), 0.0)
        w_pinch = np.where(m_two, np.clip((phi_pinch - 0.35) / 0.30, 0.0, 1.0), 0.0)

    # Compute ksum (s_fluid + s_wall_sum) only for particles active on at least one gear
    any_active = gear_data["pinion"]["active"] | gear_data["wheel"]["active"]
    idx_act_local = np.nonzero(any_active)[0]
    ksum_c = np.zeros(N_c, dtype=np.float64)

    # Restrict KDTree to particles within reach of the gear bounding box for speed
    xmin, xmax = float(np.min(pos_c[:, 0])) - reach, float(np.max(pos_c[:, 0])) + reach
    ymin, ymax = float(np.min(pos_c[:, 1])) - reach, float(np.max(pos_c[:, 1])) + reach
    zmin, zmax = float(np.min(pos_c[:, 2])) - reach, float(np.max(pos_c[:, 2])) + reach
    in_tree = (
        (pos[:, 0] >= xmin) & (pos[:, 0] <= xmax)
        & (pos[:, 1] >= ymin) & (pos[:, 1] <= ymax)
        & (pos[:, 2] >= zmin) & (pos[:, 2] <= zmax)
    )
    pos_tree = pos[in_tree]
    tree = cKDTree(pos_tree)
    alpha_w = 21.0 / (16.0 * math.pi * h**3)
    vol0 = dp**3
    nbrs = tree.query_ball_point(pos_c[idx_act_local], reach)
    s_fl = np.zeros(len(idx_act_local), dtype=np.float64)
    for k_i, (loc_i, nb) in enumerate(zip(idx_act_local, nbrs)):
        nb_arr = np.asarray(nb, dtype=np.int64)
        dv = pos_tree[nb_arr] - pos_c[loc_i]
        q = np.sqrt(np.sum(dv * dv, axis=1)) / h
        tq = np.maximum(1.0 - 0.5 * q, 0.0)
        w = np.where(q < 2.0, alpha_w * (tq**4) * (2.0 * q + 1.0), 0.0)
        s_fl[k_i] = float(vol0 * np.sum(w))
    ksum_c[idx_act_local] = s_fl + np.minimum(s_wall_sum[idx_act_local], 1.0)

    both_active = gear_data["pinion"]["active"] & gear_data["wheel"]["active"]

    out_bodies: dict[str, Any] = {}
    for name in ("pinion", "wheel"):
        gd = gear_data[name]
        act = gd["active"]
        bx = gd["bx"][act]
        by = gd["by"][act]
        bz = gd["bz"][act]
        S = gd["S"][act]
        G = gd["G"][act]
        L = gd["L"][act]
        T = gd["T"][act]
        K = gd["K"][act]
        d = gd["d"][act]
        N_d = gd["N_d"][act]
        om = gd["om"]
        alp = gd["alp"]
        g = gd["g"]
        wp = w_pinch[act]
        ks = ksum_c[act]
        is_both = both_active[act]
        y_a = pos_c[act, 1]
        z_a = pos_c[act, 2]

        vwx = -om * by
        vwy = om * bx
        rel = np.column_stack([vel_c[act, 0] - vwx, vel_c[act, 1] - vwy, vel_c[act, 2]])
        ri = rho_c[act]
        p = c0 * c0 * (ri - rho0)

        awx = -alp * by - om * vwy
        awy = alp * bx + om * vwx
        bg = np.column_stack([-awx, -grav - awy, np.zeros_like(bx)])
        c_vec = _t_times(T, bg)
        size2 = np.sum(G * G, axis=1)
        size = np.sqrt(size2)
        into = np.sum(rel * G, axis=1)
        u_in = np.where(size > 0.0, into / np.maximum(size, 1e-30), 0.0)
        most = np.sqrt(np.sum(bg * bg, axis=1)) * reach
        g_dot_c = np.sum(G * c_vec, axis=1)
        pm = p + np.where(size > 0.0, ri * np.clip(g_dot_c / np.maximum(size2, 1e-30), -most, most), 0.0)
        pw = np.where(wall_pclamp & (pm < 0.0), 0.0, pm)

        a_p = np.maximum(p, pfloor) if pfloor_on else p.copy()
        b_p = np.maximum(pw, pfloor) if pfloor_on else pw.copy()
        on = np.where(b_p > pm, 0.0, 1.0)
        b_p = np.where(on != 0.0, p, b_p)

        # Save pre-pinch-relief pressure to measure pinch_relief effect
        a_p_nopinch = a_p.copy()
        b_p_nopinch = b_p.copy()

        if pinch_relief:
            b_p = np.where((wp > 0.0) & (b_p > 0.0), b_p * (1.0 - wp), b_p)

        dp_bar = np.zeros_like(p)
        if pinch_relief:
            d_dp = d / dp
            in_cl = (wp < 1.0) & (d_dp < 0.45)
            s_c = np.clip((d_dp - 0.15) / 0.30, 0.0, 1.0)
            s_eff = 1.0 - (1.0 - wp) * (1.0 - s_c)
            a_p = np.where(in_cl & (a_p < 0.0), a_p * s_eff, a_p)
            b_p = np.where(in_cl & (b_p < 0.0), b_p * s_eff, b_p)
            in_bar = (wp < 1.0) & (d_dp < 0.35)
            s_bar = 1.0 - np.maximum(d_dp, 0.0) / 0.35
            dp_bar = np.where(
                in_bar,
                (1.0 - wp) * (0.001 * rho0 * c0 * c0 * s_bar * s_bar + 0.35 * ri * c0 * np.maximum(u_in, 0.0) * s_bar),
                0.0,
            )

        du = 2.0 * u_in
        beta = np.minimum(3.0 * np.maximum(du, 0.0) / c0, 1.0) if limiter else np.ones_like(du)

        push_pres = -(a_p + b_p) / ri
        push_bar = -(2.0 * dp_bar) / ri
        push_riem = -(beta * ri * c0 * du) / ri
        push_tot = push_pres + push_bar + push_riem

        # Corner exact normal (matches wall_map_fast.cu:481-505)
        pG = G.copy()
        if corner_exact:
            cond = (size > 0.0) & (push_tot < 0.0)
            if corner_convex:
                s_rel = np.clip(1.0 - d / reach, 0.0, 1.0)
                s_flat = 0.5 * (s_rel**6) * (7.0 - 9.0 * s_rel + 3.0 * s_rel * s_rel)
                cond &= S < 0.95 * s_flat
            nd_norm2 = np.sum(N_d * N_d, axis=1)
            cond &= nd_norm2 > 1e-10
            cos_th = -np.sum(G * N_d, axis=1) / np.maximum(size, 1e-30)
            cond &= cos_th < 0.98
            scale = -size / np.maximum(cos_th, 0.5)
            pG = np.where(cond[:, None], scale[:, None] * N_d, G)

        # Force on body = -mass * a_fluid; torque about gear axis = bx * Fy - by * Fx
        F_pres = -mass * (push_pres[:, None] * pG - on[:, None] * c_vec)
        F_bar = -mass * (push_bar[:, None] * pG)
        F_riem = -mass * (push_riem[:, None] * pG)

        # Counterfactual without pinch_relief (to quantify its exact torque impact)
        push_pres_np = -(a_p_nopinch + b_p_nopinch) / ri
        F_pres_np = -mass * (push_pres_np[:, None] * pG - on[:, None] * c_vec)

        k_visc = 4.0 * mu / ri
        n_hat = np.where(size[:, None] > 1e-12, -G / np.maximum(size[:, None], 1e-30), 0.0)
        rel_n = np.sum(rel * n_hat, axis=1)[:, None] * n_hat
        rel_t = rel - rel_n
        if central:
            af = -5.0 * k_visc[:, None] * _t_times(K, rel)
            af_n = -5.0 * k_visc[:, None] * _t_times(K, rel_n)
            af_t = -5.0 * k_visc[:, None] * _t_times(K, rel_t)
            sx_a, sy_a = bx, by
        else:
            wg = np.column_stack([-om * G[:, 1], om * G[:, 0], np.zeros_like(bx)])
            af = -k_visc[:, None] * (L[:, None] * rel - wg)
            af_n = -k_visc[:, None] * (L[:, None] * rel_n)
            af_t = af - af_n
            e_arm = np.where(size > 0.0, d / np.maximum(size, 1e-30), 0.0)
            sx_a = bx + e_arm * G[:, 0]
            sy_a = by + e_arm * G[:, 1]

        F_visc = -mass * af
        F_visc_n = -mass * af_n
        F_visc_t = -mass * af_t

        # Drag sign: torque opposing rotation has sign = -sign(omega)
        # In body_loads: pinion omega > 0 -> drag torque T1 < 0; wheel omega < 0 -> drag torque T2 > 0.
        # So resistive (power-consuming) torque is T_drag = -sign(omega) * Tz, and P = T_drag * |omega| = -omega * Tz.
        Tz_pres = bx * F_pres[:, 1] - by * F_pres[:, 0]
        Tz_pres_np = bx * F_pres_np[:, 1] - by * F_pres_np[:, 0]
        Tz_bar = bx * F_bar[:, 1] - by * F_bar[:, 0]
        Tz_riem = bx * F_riem[:, 1] - by * F_riem[:, 0]
        Tz_visc = sx_a * F_visc[:, 1] - sy_a * F_visc[:, 0]
        Tz_visc_n = sx_a * F_visc_n[:, 1] - sy_a * F_visc_n[:, 0]
        Tz_visc_t = sx_a * F_visc_t[:, 1] - sy_a * F_visc_t[:, 0]
        Tz_tot = Tz_pres + Tz_bar + Tz_riem + Tz_visc

        # Convert to resistive power contribution in Watts: P_i = -om * Tz_i (positive = resists rotation)
        sgn_drag = -1.0 if om >= 0.0 else 1.0
        to_p = lambda arr: float(-om * np.sum(arr))
        to_t = lambda arr: float(sgn_drag * np.sum(arr))

        is_suc = (a_p + b_p) < 0.0
        is_dense = ks >= 0.80

        # Spatial zones (mutually exclusive)
        z_pinch = (wp > 0.0) | is_both
        z_axial = (~z_pinch) & (np.abs(z_a - g.cz) > (g.hl - 1.5 * dp))
        z_axial_sub = z_axial & (y_a < h_oil)
        z_axial_upp = z_axial & (y_a >= h_oil)
        z_sub_rad = (~z_pinch) & (~z_axial) & (y_a < h_oil)
        z_upp_rad = (~z_pinch) & (~z_axial) & (y_a >= h_oil)

        def zone_summary(mask: np.ndarray) -> dict[str, Any]:
            n_z = int(np.sum(mask))
            return {
                "n": n_z,
                "P_total_w": round(to_p(Tz_tot[mask]), 3),
                "P_pres_rep_w": round(to_p(Tz_pres[mask & (~is_suc)]), 3),
                "P_pres_suc_w": round(to_p(Tz_pres[mask & is_suc]), 3),
            }

        out_bodies[name] = {
            "n_active": int(np.sum(act)),
            "n_pinch_w_gt_0": int(np.sum(wp > 0.0)),
            "n_both_active": int(np.sum(is_both)),
            "n_d_lt_035dp": int(np.sum(d < 0.35 * dp)),
            "Tz_signed_nm": round(float(np.sum(Tz_tot)), 6),
            "T_drag_nm": round(to_t(Tz_tot), 6),
            "P_total_w": round(to_p(Tz_tot), 3),
            "by_force_term_w": {
                "pres_repulsive": round(to_p(Tz_pres[~is_suc]), 3),
                "pres_suction_dense": round(to_p(Tz_pres[is_suc & is_dense]), 3),
                "pres_suction_sparse": round(to_p(Tz_pres[is_suc & (~is_dense)]), 3),
                "riemann_damping": round(to_p(Tz_riem), 3),
                "viscous_total": round(to_p(Tz_visc), 3),
                "viscous_normal": round(to_p(Tz_visc_n), 3),
                "viscous_tangential": round(to_p(Tz_visc_t), 3),
                "steric_barrier": round(to_p(Tz_bar), 3),
                "pinch_relief_pressure_delta": round(to_p(Tz_pres - Tz_pres_np), 3),
            },
            "by_spatial_zone": {
                "a_meshing_pinch": zone_summary(z_pinch),
                "b_submerged_radial": zone_summary(z_sub_rad),
                "c_upper_radial": zone_summary(z_upp_rad),
                "d_axial_side_sub": zone_summary(z_axial_sub),
                "e_axial_side_upp": zone_summary(z_axial_upp),
            },
        }
    return out_bodies


def run_track3(pinion: InvoluteGearGeom, wheel: InvoluteGearGeom) -> dict[str, Any]:
    # Build cached GearSectorWallMaps for 1.0, 1.5, 2.0 mm
    wmaps_p: dict[float, GearSectorWallMap] = {}
    wmaps_w: dict[float, GearSectorWallMap] = {}
    for dp_mm in (1.0, 1.5, 2.0):
        dp = dp_mm * 1e-3
        wmaps_p[dp_mm] = GearSectorWallMap(pinion, dp=dp)
        wmaps_w[dp_mm] = GearSectorWallMap(wheel, dp=dp)

    targets = [
        ("op10_1mm", 0.50),
        ("op11_1mm", 0.05),
        ("op11_1mm", 0.10),
        ("op11_1mm", 0.30),
        ("op11_1mm", 0.45),
        ("op11_1mm", 0.50),
        ("op11_1mm_monaghan_central", 0.50),
        ("op12_2mm", 0.50),
        ("op12_15mm", 0.50),
        ("op12_1mm", 0.30),
        ("op12_1mm", 0.45),
        ("op12_1mm", 0.50),
        ("op03_1mm", 1.00),
    ]

    results: dict[str, Any] = {}
    for key, tt in targets:
        meta = FZG_RUNS[key]
        run_dir = DATA_ROOT / meta["rel"]
        rec = json.loads((run_dir / "record.json").read_text())
        sp, t_s = find_state_near(run_dir, tt)
        _, fl = read_psstate(sp)

        dp_mm = meta["dp_mm"]
        dec = eval_fzg_two_body_state(wmaps_p[dp_mm], wmaps_w[dp_mm], fl, t_s, rec["case"])

        # Cross-check against record.json body_loads at nearest timestamp
        bl = {b["label"]: np.asarray([[float(r[0]), float(r[2])] for r in b["series"]]) for b in rec["scene"]["body_loads"]["bodies"]}
        xcheck: dict[str, Any] = {}
        for name in ("pinion", "wheel"):
            ser = bl[name]
            j = int(np.argmin(np.abs(ser[:, 0] - t_s)))
            rec_t = float(ser[j, 1])
            cpu_t = dec[name]["Tz_signed_nm"]
            rel_err = 100.0 * (cpu_t - rec_t) / abs(rec_t) if abs(rec_t) > 1e-9 else 0.0
            xcheck[name] = {
                "recorded_t_s": round(float(ser[j, 0]), 6),
                "recorded_Tz_nm": round(rec_t, 6),
                "cpu_Tz_nm": round(cpu_t, 6),
                "rel_err_pct": round(rel_err, 2),
            }

        tag = f"{key}_t{int(round(tt * 1000)):04d}ms"
        results[tag] = {
            "run": key,
            "dp_mm": dp_mm,
            "state_file": sp.name,
            "t_s": round(t_s, 6),
            "crosscheck_vs_record": xcheck,
            "pinion": dec["pinion"],
            "wheel": dec["wheel"],
        }

    # Add 3-snapshot steady averages (t = 0.30, 0.45, 0.50 s) for op11_1mm and op12_1mm
    for base_key in ("op11_1mm", "op12_1mm"):
        tags = [f"{base_key}_t0300ms", f"{base_key}_t0450ms", f"{base_key}_t0500ms"]
        avg_block: dict[str, Any] = {"snapshots": tags}
        for bname in ("pinion", "wheel"):
            ft_keys = list(results[tags[0]][bname]["by_force_term_w"].keys())
            zn_keys = list(results[tags[0]][bname]["by_spatial_zone"].keys())
            avg_block[bname] = {
                "n_active_mean": round(float(np.mean([results[tg][bname]["n_active"] for tg in tags])), 1),
                "P_total_w": round(float(np.mean([results[tg][bname]["P_total_w"] for tg in tags])), 3),
                "by_force_term_w": {
                    fk: round(float(np.mean([results[tg][bname]["by_force_term_w"][fk] for tg in tags])), 3)
                    for fk in ft_keys
                },
                "by_spatial_zone_w": {
                    zk: round(float(np.mean([results[tg][bname]["by_spatial_zone"][zk]["P_total_w"] for tg in tags])), 3)
                    for zk in zn_keys
                },
                "by_spatial_zone_n": {
                    zk: round(float(np.mean([results[tg][bname]["by_spatial_zone"][zk]["n"] for tg in tags])), 1)
                    for zk in zn_keys
                },
            }
        results[f"{base_key}_steady_3snap_mean"] = avg_block
    return results


# ============================================================================
# Track 4: M1-035 smooth-disk 2.0/1.5/1.0 mm boundary-layer & flux cross-check
# ============================================================================

def analyse_m1035_state(fluid: np.ndarray, case: dict[str, Any]) -> dict[str, Any]:
    disk = case["bodies"][0]
    cyl = disk["shape"]["cylinder"]
    cx, cy, cz = [float(v) for v in cyl["centre_m"]]
    R = float(cyl["radius_m"])
    hl = 0.5 * float(cyl["length_m"])
    om = float(disk["omega_rad_s"])
    dp = float(case["spacing_m"])
    h_oil = float(case["fill_height_m"])
    rho0 = float(case["density_kg_m3"])
    vol_p = dp**3
    mass_p = rho0 * vol_p

    x, y, z = fluid[:, 0], fluid[:, 1], fluid[:, 2]
    vx, vy, vz = fluid[:, 3], fluid[:, 4], fluid[:, 5]
    dx = x - cx
    dy = y - cy
    dz = z - cz
    r = np.hypot(dx, dy)
    # Unit tangential vector in direction of rotation (om > 0 -> CCW: (-dy/r, dx/r))
    sgn_om = 1.0 if om >= 0.0 else -1.0
    tx = -sgn_om * dy / np.maximum(r, 1e-12)
    ty = sgn_om * dx / np.maximum(r, 1e-12)
    u_th = vx * tx + vy * ty
    v_disk = abs(om) * r
    v_tip = abs(om) * R

    # 1. Flat disk face boundary layer (0.5 R <= r <= 0.95 R, d_z = |z - cz| - hl >= 0)
    d_face = np.abs(dz) - hl
    in_face_rad = (r >= 0.5 * R) & (r <= 0.95 * R) & (d_face >= 0.0)
    # Submerged arc (y < h_oil) vs rising arc (y >= h_oil & x > cx for CCW rotation)
    sub_mask = in_face_rad & (y < h_oil)
    rise_mask = in_face_rad & (y >= h_oil) & (dx > 0.0) & (y <= cy + 0.5 * R)

    def profile_bins(mask: np.ndarray, d_arr: np.ndarray, u_ratio: np.ndarray, edges: np.ndarray) -> list[dict[str, Any]]:
        rows = []
        for lo, hi in zip(edges[:-1], edges[1:]):
            m = mask & (d_arr >= lo) & (d_arr < hi)
            cnt = int(np.sum(m))
            rows.append({
                "lo": round(float(lo), 3),
                "hi": round(float(hi), 3),
                "n": cnt,
                "u_over_vdisk": round(float(np.mean(u_ratio[m])), 4) if cnt > 0 else None,
            })
        return rows

    u_ratio_face = u_th / np.maximum(v_disk, 1e-9)
    dp_edges = np.arange(0.0, 6.01, 0.5)
    mm_edges = np.arange(0.0, 8.01, 1.0)

    face_sub_dp = profile_bins(sub_mask, d_face / dp, u_ratio_face, dp_edges)
    face_sub_mm = profile_bins(sub_mask, d_face * 1000.0, u_ratio_face, mm_edges)
    face_rise_mm = profile_bins(rise_mask, d_face * 1000.0, u_ratio_face, mm_edges)

    # Boundary-layer displacement & momentum thickness on submerged face (0..8 mm)
    delta1_sub_mm = 0.0
    delta2_sub_mm = 0.0
    for row in face_sub_mm:
        u = row["u_over_vdisk"]
        if u is not None and u > 0.0:
            uc = min(max(u, 0.0), 1.0)
            delta1_sub_mm += uc * (row["hi"] - row["lo"])
            delta2_sub_mm += uc * (1.0 - uc) * (row["hi"] - row["lo"])

    # 2. Rim boundary layer (|dz| <= hl, d_r = r - R >= 0)
    d_rim = r - R
    in_rim = (np.abs(dz) <= hl) & (d_rim >= 0.0)
    rim_sub_mm = profile_bins(in_rim & (y < h_oil), d_rim * 1000.0, u_th / v_tip, mm_edges)
    rim_rise_mm = profile_bins(in_rim & (y >= h_oil) & (dx > 0.0) & (y <= cy + 0.5 * R), d_rim * 1000.0, u_th / v_tip, mm_edges)

    # 3. Entrained oil mass & upward volumetric flux crossing y = cy on rising side (dx > 0)
    # Use a vertical slab |y - cy| <= 5 mm on rising side (x in [cx, 0.264]) to measure steady upward flux Q = sum(vol_p * vy) / slab_height
    slab_h = 0.010
    in_slab = (dx > 0.0) & (x < 0.264) & (np.abs(y - cy) <= 0.5 * slab_h) & (vy > 0.0)
    is_face_film = (r <= R + dp) & (np.abs(dz) > hl)
    is_rim_film = (r > R) & (np.abs(dz) <= hl)
    is_outer = (~is_face_film) & (~is_rim_film)

    q_total_ml_s = float(np.sum(vy[in_slab]) * vol_p / slab_h * 1e6)
    q_face_ml_s = float(np.sum(vy[in_slab & is_face_film]) * vol_p / slab_h * 1e6)
    q_rim_ml_s = float(np.sum(vy[in_slab & is_rim_film]) * vol_p / slab_h * 1e6)
    q_outer_ml_s = float(np.sum(vy[in_slab & is_outer]) * vol_p / slab_h * 1e6)

    # Entrained oil mass above y = cy on rising side (dx > 0, x < 0.264)
    above_axis = (y > cy) & (dx > 0.0) & (x < 0.264)
    mass_above_g = float(np.sum(above_axis) * mass_p * 1e3)
    mass_face_g = float(np.sum(above_axis & is_face_film) * mass_p * 1e3)
    mass_rim_g = float(np.sum(above_axis & is_rim_film) * mass_p * 1e3)

    return {
        "face_sub_by_dp": face_sub_dp,
        "face_sub_by_mm": face_sub_mm,
        "face_rise_by_mm": face_rise_mm,
        "rim_sub_by_mm": rim_sub_mm,
        "rim_rise_by_mm": rim_rise_mm,
        "face_sub_delta1_mm": round(delta1_sub_mm, 3),
        "face_sub_delta2_mm": round(delta2_sub_mm, 3),
        "rising_flux_y_axis_ml_s": {
            "total": round(q_total_ml_s, 2),
            "face_film": round(q_face_ml_s, 2),
            "rim_film": round(q_rim_ml_s, 2),
            "outer_spray": round(q_outer_ml_s, 2),
        },
        "entrained_mass_above_axis_g": {
            "total": round(mass_above_g, 2),
            "face_film": round(mass_face_g, 2),
            "rim_film": round(mass_rim_g, 2),
        },
    }


def run_track4() -> dict[str, Any]:
    results: dict[str, Any] = {}
    for key, meta in M1035_RUNS.items():
        run_dir = DATA_ROOT / meta["rel"]
        rec = json.loads((run_dir / "record.json").read_text())
        case = rec["case"]
        om = abs(float(case["bodies"][0]["omega_rad_s"]))

        # Steady collector flow (1.0..3.0 s) from circulation.series linear fit
        circ = rec["scene"].get("circulation") or {}
        flow_ml_s = None
        if "series" in circ and "particle_volume_m3" in circ:
            vol_p = float(circ["particle_volume_m3"])
            ser = np.asarray(circ["series"], dtype=np.float64)
            m_fl = (ser[:, 0] >= 1.0) & (ser[:, 0] <= 3.0)
            if np.sum(m_fl) >= 2:
                s_win = ser[m_fl]
                flow_ml_s = float(np.polyfit(s_win[:, 0], s_win[:, 1] * vol_p, 1)[0] * 1e6)

        bl = {b["label"]: b["series"] for b in rec["scene"]["body_loads"]["bodies"]}
        t_ser = np.asarray([float(r[0]) for r in bl["disk"]], dtype=np.float64)
        tq_ser = np.asarray([abs(float(r[2])) for r in bl["disk"]], dtype=np.float64)
        m_st = (t_ser >= 1.0) & (t_ser <= 3.0)
        t_disk_steady = float(np.mean(tq_ser[m_st]))

        sp, t_s = find_state_near(run_dir, 3.00)
        _, fl = read_psstate(sp)
        st_res = analyse_m1035_state(fl, case)

        results[key] = {
            "dp_mm": meta["dp_mm"],
            "state_file": sp.name,
            "t_s": round(t_s, 5),
            "n_fluid": int(len(fl)),
            "disk_torque_steady_nm": round(t_disk_steady, 5),
            "disk_power_steady_w": round(t_disk_steady * om, 3),
            "collector_flow_ml_s": round(float(flow_ml_s), 2) if flow_ml_s is not None else None,
            **st_res,
        }
    return results


# ============================================================================
# Diagnostic Figure Rendering (compact <= 400 kB, dpi=150)
# ============================================================================

def render_diagnostic_figure(
    summary: dict[str, Any],
    pinion: InvoluteGearGeom,
    wheel: InvoluteGearGeom,
    out_path: pathlib.Path,
) -> None:
    fig = plt.figure(figsize=(13.0, 7.8), dpi=100)
    gs = fig.add_gridspec(2, 3, hspace=0.38, wspace=0.36)

    # Panel 1 (top-left): OP-11 1mm XY slice at t=0.50s (|z - 28 mm| <= 7 mm)
    ax1 = fig.add_subplot(gs[0, 0])
    sp11, t11 = find_state_near(DATA_ROOT / FZG_RUNS["op11_1mm"]["rel"], 0.50)
    rec11 = json.loads((DATA_ROOT / FZG_RUNS["op11_1mm"]["rel"] / "record.json").read_text())
    _, fl11 = read_psstate(sp11)
    m_xy = np.abs(fl11[:, 2] - 0.028) <= 0.007
    pts11 = fl11[m_xy]
    spd11 = np.linalg.norm(pts11[:, 3:6], axis=1)
    if len(pts11) > 8000:
        step = len(pts11) // 8000
        pts11, spd11 = pts11[::step], spd11[::step]
    sc1 = ax1.scatter(pts11[:, 0] * 1e3, pts11[:, 1] * 1e3, c=np.clip(spd11, 0, 16), s=0.9, cmap="viridis", rasterized=True)
    for g, bcfg in [(pinion, rec11["case"]["bodies"][0]), (wheel, rec11["case"]["bodies"][1])]:
        ang = float(bcfg["start_angle_rad"]) + angle_at(t11, float(bcfg["omega_rad_s"]), float(bcfg["ramp_s"]))[0]
        co, si = math.cos(ang), math.sin(ang)
        px = (g.cx + co * g.poly[:, 0] - si * g.poly[:, 1]) * 1e3
        py = (g.cy + si * g.poly[:, 0] + co * g.poly[:, 1]) * 1e3
        ax1.fill(px, py, color="#d0d4dc", edgecolor="#1a1d24", linewidth=0.5, zorder=3)
    ax1.axhline(53.3, color="#e11d48", linestyle="--", linewidth=0.8, label="h_oil=53.3 mm")
    ax1.set_xlim(0, 260)
    ax1.set_ylim(0, 171)
    ax1.set_aspect("equal")
    ax1.set_title("OP-11 1mm XY slice (t=0.50 s)", fontsize=9.0, fontweight="bold")
    ax1.set_xlabel("x [mm]", fontsize=8)
    ax1.set_ylabel("y [mm]", fontsize=8)
    cb1 = fig.colorbar(sc1, ax=ax1, fraction=0.042, pad=0.02, shrink=0.78)
    cb1.set_label("|u| [m/s]", fontsize=7.5)

    # Panel 2 (top-mid): OP-11 1mm XZ top-down slice (y < 53.3 mm submerged sump) showing axial evacuation
    ax2 = fig.add_subplot(gs[0, 1])
    m_xz = fl11[:, 1] < 0.0533
    pts_xz = fl11[m_xz]
    if len(pts_xz) > 8000:
        pts_xz = pts_xz[:: len(pts_xz) // 8000]
    ax2.scatter(pts_xz[:, 0] * 1e3, pts_xz[:, 2] * 1e3, c=pts_xz[:, 1] * 1e3, s=0.8, cmap="plasma", vmin=0, vmax=53.3, rasterized=True)
    ax2.axhspan(21.0, 35.0, facecolor="none", edgecolor="#111827", linestyle="--", linewidth=0.9)
    ax2.axvline(84.25, color="#2563eb", linestyle=":", linewidth=0.8)
    ax2.axvline(175.75, color="#dc2626", linestyle=":", linewidth=0.8)
    ax2.set_xlim(0, 260)
    ax2.set_ylim(0, 56)
    ax2.set_title("OP-11 1mm XZ sump (y < 53.3 mm)", fontsize=9.0, fontweight="bold")
    ax2.set_xlabel("x [mm] (blue=pinion, red=wheel)", fontsize=8)
    ax2.set_ylabel("z [mm] (gear face dashed)", fontsize=8)

    # Panel 3 (top-right): M1-035 smooth-disk boundary-layer profile u_theta / v_disk vs physical d [mm]
    ax3 = fig.add_subplot(gs[0, 2])
    t4 = summary["track4_m1035_boundary_layer"]
    for k, col, lbl in [("base_2mm", "#2563eb", "2.0 mm (107.7 mL/s)"), ("base_1.5mm", "#d97706", "1.5 mm (70.5 mL/s)"), ("base_1mm", "#dc2626", "1.0 mm (34.4 mL/s)")]:
        rows = t4[k]["face_sub_by_mm"]
        xs = [0.5 * (r["lo"] + r["hi"]) for r in rows if r["u_over_vdisk"] is not None]
        ys = [r["u_over_vdisk"] for r in rows if r["u_over_vdisk"] is not None]
        ax3.plot(xs, ys, marker="o", markersize=4, linewidth=1.6, color=col, label=lbl)
    ax3.set_xlim(0, 8)
    ax3.set_ylim(0, 0.85)
    ax3.grid(True, alpha=0.3)
    ax3.legend(fontsize=7.5, loc="upper right")
    ax3.set_title("M1-035 disk-face u_theta / v_disk", fontsize=9.0, fontweight="bold")
    ax3.set_xlabel("Distance from disk face d [mm]", fontsize=8)
    ax3.set_ylabel("u_theta / (omega * r)", fontsize=8)

    # Panel 4 (bottom-left): P1(t) and P2(t) time series for OP-11 1mm & OP-12 1mm vs Liu CFD
    ax4 = fig.add_subplot(gs[1, 0])
    for rk, col_w, col_p, lbl in [
        ("op11_1mm", "#2563eb", "#93c5fd", "OP-11 1mm"),
        ("op12_1mm", "#dc2626", "#fca5a5", "OP-12 1mm"),
    ]:
        rec = json.loads((DATA_ROOT / FZG_RUNS[rk]["rel"] / "record.json").read_text())
        om1 = abs(float(rec["case"]["bodies"][0]["omega_rad_s"]))
        om2 = abs(float(rec["case"]["bodies"][1]["omega_rad_s"]))
        ramp_s = float(rec["case"]["bodies"][0]["ramp_s"])
        bl = {b["label"]: b["series"] for b in rec["scene"]["body_loads"]["bodies"]}
        ts = np.asarray([float(r[0]) for r in bl["pinion"]])
        frac = np.minimum(ts / ramp_s, 1.0)
        p1 = np.asarray([abs(float(r[2])) for r in bl["pinion"]]) * om1 * frac
        p2 = np.asarray([abs(float(r[2])) for r in bl["wheel"]]) * om2 * frac
        # Smooth with 15-sample moving average for clean visual
        k_sm = np.ones(15) / 15.0
        ax4.plot(ts, np.convolve(p2, k_sm, mode="same"), color=col_w, linewidth=1.5, label=f"{lbl} P2 (wheel)")
        ax4.plot(ts, np.convolve(p1, k_sm, mode="same"), color=col_p, linewidth=1.2, linestyle="--", label=f"{lbl} P1 (pinion)")
    ax4.axhline(88.7, color="#2563eb", linestyle=":", linewidth=1.0, label="Liu CFD OP-11 P2 (88.7 W)")
    ax4.axhline(165.1, color="#dc2626", linestyle=":", linewidth=1.0, label="Liu CFD OP-12 P2 (165.1 W)")
    ax4.axvline(0.05, color="#6b7280", linestyle="-.", linewidth=0.8)
    ax4.set_xlim(0, 0.50)
    ax4.set_ylim(0, 260)
    ax4.grid(True, alpha=0.3)
    ax4.legend(fontsize=6.5, ncol=2, loc="upper right")
    ax4.set_title("Ramp -> steady power collapse P1(t), P2(t)", fontsize=9.5, fontweight="bold")
    ax4.set_xlabel("Time [s] (ramp ends 0.05 s)", fontsize=8)
    ax4.set_ylabel("Power [W]", fontsize=8)

    # Panel 5 (bottom-mid): Track 3 force-term decomposition (3-snapshot steady mean for OP-11 1mm & OP-12 1mm)
    ax5 = fig.add_subplot(gs[1, 1])
    t3 = summary["track3_torque_decomposition"]
    bars = [
        ("OP-11 P1", t3["op11_1mm_steady_3snap_mean"]["pinion"]["by_force_term_w"]),
        ("OP-11 P2", t3["op11_1mm_steady_3snap_mean"]["wheel"]["by_force_term_w"]),
        ("OP-12 P1", t3["op12_1mm_steady_3snap_mean"]["pinion"]["by_force_term_w"]),
        ("OP-12 P2", t3["op12_1mm_steady_3snap_mean"]["wheel"]["by_force_term_w"]),
    ]
    x_pos = np.arange(len(bars))
    terms = [
        ("pres_repulsive", "P>0 rep", "#2563eb"),
        ("pres_suction_dense", "P<0 dense", "#7c3aed"),
        ("pres_suction_sparse", "P<0 sparse", "#db2777"),
        ("riemann_damping", "Riemann", "#f59e0b"),
        ("viscous_total", "Viscous", "#10b981"),
        ("steric_barrier", "Barrier", "#6b7280"),
    ]
    pos_bot = np.zeros(len(bars))
    neg_bot = np.zeros(len(bars))
    for tkey, tlbl, tcol in terms:
        vals = np.asarray([b[1][tkey] for b in bars], dtype=np.float64)
        vp = np.maximum(vals, 0.0)
        vn = np.minimum(vals, 0.0)
        ax5.bar(x_pos, vp, bottom=pos_bot, color=tcol, label=tlbl, width=0.58)
        ax5.bar(x_pos, vn, bottom=neg_bot, color=tcol, width=0.58)
        pos_bot += vp
        neg_bot += vn
    ax5.axhline(0, color="#111827", linewidth=0.7)
    ax5.set_xticks(x_pos)
    ax5.set_xticklabels([b[0] for b in bars], fontsize=8)
    ax5.grid(True, axis="y", alpha=0.3)
    ax5.legend(fontsize=6.8, ncol=2, loc="upper left")
    ax5.set_title("Force-term power (steady 3-snap mean)", fontsize=9.0, fontweight="bold")
    ax5.set_ylabel("Resistive Power [W]", fontsize=8)

    # Panel 6 (bottom-right): Track 3 spatial-zone decomposition (3-snapshot steady mean)
    ax6 = fig.add_subplot(gs[1, 2])
    zbars = [
        ("OP-11 P1", t3["op11_1mm_steady_3snap_mean"]["pinion"]["by_spatial_zone_w"]),
        ("OP-11 P2", t3["op11_1mm_steady_3snap_mean"]["wheel"]["by_spatial_zone_w"]),
        ("OP-12 P1", t3["op12_1mm_steady_3snap_mean"]["pinion"]["by_spatial_zone_w"]),
        ("OP-12 P2", t3["op12_1mm_steady_3snap_mean"]["wheel"]["by_spatial_zone_w"]),
    ]
    zterms = [
        ("a_meshing_pinch", "Mesh/pinch", "#dc2626"),
        ("b_submerged_radial", "Submerged teeth", "#2563eb"),
        ("c_upper_radial", "Upper splash", "#f59e0b"),
        ("d_axial_side_sub", "Side face sub", "#10b981"),
        ("e_axial_side_upp", "Side face upp", "#8b5cf6"),
    ]
    pos_bot = np.zeros(len(zbars))
    neg_bot = np.zeros(len(zbars))
    for zkey, zlbl, zcol in zterms:
        vals = np.asarray([b[1][zkey] for b in zbars], dtype=np.float64)
        vp = np.maximum(vals, 0.0)
        vn = np.minimum(vals, 0.0)
        ax6.bar(x_pos, vp, bottom=pos_bot, color=zcol, label=zlbl, width=0.58)
        ax6.bar(x_pos, vn, bottom=neg_bot, color=zcol, width=0.58)
        pos_bot += vp
        neg_bot += vn
    ax6.axhline(0, color="#111827", linewidth=0.7)
    ax6.set_xticks(x_pos)
    ax6.set_xticklabels([b[0] for b in zbars], fontsize=8)
    ax6.grid(True, axis="y", alpha=0.3)
    ax6.legend(fontsize=6.8, ncol=2, loc="upper left")
    ax6.set_title("Spatial-zone power (steady 3-snap mean)", fontsize=9.0, fontweight="bold")
    ax6.set_ylabel("Resistive Power [W]", fontsize=8)

    fig.suptitle("M1-127 Offline Physics Forensics: FZG C-PT (M1-036) & Smooth Disk (M1-035)", fontsize=11.0, fontweight="bold")
    fig.savefig(out_path, dpi=100, bbox_inches="tight")
    plt.close(fig)


def collect_raw_input_sha256() -> dict[str, str]:
    spot_files = [
        "M1-036/stage2b_op10_and_visc/op10_1mm/record.json",
        "M1-036/stage2b_op11_1mm/op11_1mm/record.json",
        "M1-036/stage2b_op11_1mm_monaghan/op11_1mm_monaghan_central/record.json",
        "M1-036/stage3_op12/op12_1mm/record.json",
        "M1-036/stage1_op03_v3/op03_1mm/record.json",
        "M1-035/base_1mm/base_2mm/record.json",
        "M1-035/base_1mm/base_1.5mm/record.json",
        "M1-035/base_1mm/base_1mm/record.json",
    ]
    return {rel: sha256_file(DATA_ROOT / rel) for rel in spot_files}


def run_all(render_plot: bool = True) -> dict[str, Any]:
    ref_rec = json.loads((DATA_ROOT / FZG_RUNS["op11_1mm"]["rel"] / "record.json").read_text())
    pinion = InvoluteGearGeom(ref_rec["case"]["bodies"][0]["shape"]["involute_gear"])
    wheel = InvoluteGearGeom(ref_rec["case"]["bodies"][1]["shape"]["involute_gear"])

    summary: dict[str, Any] = {
        "schema_version": "m1-127-forensics-v1",
        "provenance": "LLM-built (R26/A141), not expert-reviewed; offline CPU-only analysis of archived raw runs.",
        "raw_input_sha256": collect_raw_input_sha256(),
        "liu_reference": LIU_REF,
        "literature_comparison": LITERATURE_REF,
        "track1_time_series": run_track1(),
        "track2_spatial_evacuation": run_track2(pinion, wheel),
        "track3_torque_decomposition": run_track3(pinion, wheel),
        "track4_m1035_boundary_layer": run_track4(),
    }

    out_json = HERE / SUMMARY_FILENAME
    out_json.write_text(json.dumps(summary, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8")

    if render_plot:
        render_diagnostic_figure(summary, pinion, wheel, HERE / SLICE_FILENAME)
    return summary


def main() -> None:
    ap = argparse.ArgumentParser(description="M1-127 offline physics forensics")
    ap.add_argument("--no-plot", action="store_true", help="Skip rendering slices_diagnosis.png")
    args = ap.parse_args()
    run_all(render_plot=not args.no_plot)


if __name__ == "__main__":
    main()
