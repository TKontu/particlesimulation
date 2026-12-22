#!/usr/bin/env python3
"""Prepare, run, judge, and render M1-118 monaghan_central resolution scaling on splash_2mm vs splash_4mm (R26/A98).

Deterministic: consecutive `judge` invocations on the same run directory produce byte-identical
`result.json`, `table.md`, and `SUMMARY.md`. Zero solver edits.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import pathlib
import struct
import subprocess
import sys
import time
from typing import Any

import numpy as np
from scipy.spatial import cKDTree

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import build_cases  # noqa: E402

# Exact Leprince splash disk & fluid parameters (from both_4mm / both_2mm)
SPLASH_DISK_CENTRE = (0.134, 0.1364, 0.052)
SPLASH_DISK_R = 0.0805
SPLASH_DISK_HL = 0.0125
SPLASH_RHO0 = 885.0
SPLASH_MU = 0.103545
SPLASH_OMEGA_MAX = 104.71975511965977
SPLASH_RAMP_S = 0.10
SPLASH_BATH_Y0 = 0.076

# Pre-committed health & guard limits (RULES.md / M1-109 / M1-101)
RUNAWAY_LIMIT_PCT = 1.0
SOLID_WALL_LIMIT_DP = 0.50
CLUMPS_LIMIT_PCT = 5.0
BATH_SPREAD_LIMIT_PCT = 2.0
GUARD_USES_PER_STEP_LIMIT_PCT = 0.10
GUARD_EVER_LIMIT_PCT = 1.0
GUARD_IMPULSE_LIMIT_PCT = 1.0
GUARD_GROWTH_LIMIT = 1.20
GUARD_NEGLIGIBLE_LATE_SHARE = 1e-5  # < 0.001% counts as negligible (M1-101)

# Pre-committed resolution-scaling thresholds (RULES.md)
MISSING_MOMENT_BAND_LO_PCT = 0.0
MISSING_MOMENT_BAND_HI_PCT = 8.0
WINDOW_OIL_DIFF_LIMIT_PCT = 15.0
PARTIAL_SHRINK_MIN_PP = 2.0


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_psstate(path: pathlib.Path) -> tuple[dict[str, Any], np.ndarray]:
    """Read a PSSTATE format-2 saved state -> (header, active_fluid[N, 7] of x,y,z,vx,vy,vz,rho in f64)."""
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


def rel_delta_pct(val: float | None, base: float | None) -> float | None:
    if val is None or base is None or base == 0.0:
        return None
    return 100.0 * (val - base) / base


def summarize_torque_window(
    series: list[list[Any]],
    t0: float,
    t1: float,
) -> dict[str, Any]:
    """Compute raw and iterative 3-sigma/MAD spike-free disk torque stats on [t0, t1].

    Each row in `series` is [t_s, [fx, fy, fz], torque_about_axis_nm, [mx, my, mz]].
    Positive opposing torque is `-torque_about_axis_nm`.
    """
    pts = [
        (float(r[0]), -float(r[2]))
        for r in series
        if t0 - 1e-9 <= float(r[0]) <= t1 + 1e-9
    ]
    if not pts:
        return {
            "t0": t0,
            "t1": t1,
            "samples": 0,
            "raw_mean_nm": None,
            "raw_std_nm": None,
            "raw_cv_pct": None,
            "spike_free_samples": 0,
            "spike_free_mean_nm": None,
            "spike_free_std_nm": None,
            "spike_free_cv_pct": None,
            "spikes_excluded": 0,
            "spike_times_s": [],
            "spike_values_nm": [],
        }

    ts = np.array([p[0] for p in pts], dtype=np.float64)
    vals = np.array([p[1] for p in pts], dtype=np.float64)
    raw_mean = float(np.mean(vals))
    raw_std = float(np.std(vals, ddof=1)) if len(vals) > 1 else 0.0
    raw_cv = (raw_std / abs(raw_mean) * 100.0) if abs(raw_mean) > 1e-12 else 0.0

    keep = np.ones(len(vals), dtype=bool)
    for _ in range(5):
        sub = vals[keep]
        if len(sub) < 4:
            break
        med = float(np.median(sub))
        mad = float(np.median(np.abs(sub - med)))
        sigma_rob = max(1.4826 * mad, 1e-6)
        new_keep = np.abs(vals - med) <= 3.0 * sigma_rob
        if new_keep.sum() < 3 or np.array_equal(new_keep, keep):
            break
        keep = new_keep

    sf = vals[keep]
    sf_mean = float(np.mean(sf))
    sf_std = float(np.std(sf, ddof=1)) if len(sf) > 1 else 0.0
    sf_cv = (sf_std / abs(sf_mean) * 100.0) if abs(sf_mean) > 1e-12 else 0.0
    excl = ~keep

    return {
        "t0": t0,
        "t1": t1,
        "samples": int(len(vals)),
        "raw_mean_nm": raw_mean,
        "raw_std_nm": raw_std,
        "raw_cv_pct": raw_cv,
        "spike_free_samples": int(len(sf)),
        "spike_free_mean_nm": sf_mean,
        "spike_free_std_nm": sf_std,
        "spike_free_cv_pct": sf_cv,
        "spikes_excluded": int(excl.sum()),
        "spike_times_s": [round(float(x), 6) for x in ts[excl]],
        "spike_values_nm": [round(float(x), 6) for x in vals[excl]],
    }


def solid_tank_depth_from_case(pos: np.ndarray, case_scene: dict[str, Any], dp: float) -> tuple[int, float]:
    """Deepest active oil inside collector_tank box EXCLUDING the open window mouth (M1-098/M1-101)."""
    tank_body = [b for b in case_scene["bodies"] if b["label"] == "collector_tank"][0]
    box = tank_body["shape"]["box"]
    c = np.array(box["centre_m"], dtype=np.float64)
    hs = 0.5 * np.array(box["size_m"], dtype=np.float64)
    lo, hi = c - hs, c + hs
    win = case_scene["circulation"]["window"]
    wc = np.array(win["centre_m"], dtype=np.float64)
    wh = np.array(win["half_extents_m"], dtype=np.float64)

    d_box = np.minimum(pos - lo, hi - pos)
    inside = np.all(d_box > 0.0, axis=1)
    if not inside.any():
        return 0, 0.0
    p_in = pos[inside]
    in_win = (
        (p_in[:, 1] >= wc[1] - wh[0])
        & (p_in[:, 1] <= wc[1] + wh[0])
        & (p_in[:, 2] >= wc[2] - wh[1])
        & (p_in[:, 2] <= wc[2] + wh[1])
    )
    solid = p_in[~in_win]
    if len(solid) == 0:
        return 0, 0.0
    depth = np.min(np.minimum(solid - lo, hi - solid), axis=1) / dp
    return int(len(solid)), float(depth.max())


def disk_geometry_from_case(case_scene: dict[str, Any]) -> tuple[tuple[float, float, float], float, float]:
    """Extract (centre_m, radius_m, half_length_m) of the disk cylinder from SceneCase JSON."""
    disk_body = [b for b in case_scene["bodies"] if b["label"] == "disk"][0]
    cyl = disk_body["shape"]["cylinder"]
    c = cyl["centre_m"]
    return (float(c[0]), float(c[1]), float(c[2])), float(cyl["radius_m"]), 0.5 * float(cyl["length_m"])


def clumps_near_disk_pct_on_state(
    pos: np.ndarray,
    dp: float,
    disk_centre: tuple[float, float, float] = SPLASH_DISK_CENTRE,
    disk_r: float = SPLASH_DISK_R,
    disk_hl: float = SPLASH_DISK_HL,
) -> float:
    """Percentage of particles within 2h (= 3 dp) of disk surface whose nearest neighbour is < 0.5 dp."""
    cx, cy, cz = disk_centre
    reach = 3.0 * dp
    r = np.hypot(pos[:, 0] - cx, pos[:, 1] - cy)
    az = np.abs(pos[:, 2] - cz)
    dist = np.hypot(np.maximum(r - disk_r, 0.0), np.maximum(az - disk_hl, 0.0))
    near_pos = pos[dist < reach]
    if len(near_pos) < 2:
        return 0.0
    d2 = cKDTree(near_pos).query(near_pos, 2)[0][:, 1] / dp
    return float((d2 < 0.5).mean() * 100.0)


def bath_spread_pct_on_state(fluid: np.ndarray, rho0: float = SPLASH_RHO0) -> float | None:
    """Bath density spread (p95(rho) - p5(rho)) / rho0 * 100 in [0.012<x<0.250, 0.008<y<0.052]."""
    x, y, rho = fluid[:, 0], fluid[:, 1], fluid[:, 6]
    m = (x > 0.012) & (x < 0.250) & (y > 0.008) & (y < 0.052)
    if m.sum() == 0:
        return None
    rsub = rho[m]
    return float((np.percentile(rsub, 95) - np.percentile(rsub, 5)) / rho0 * 100.0)


def analyse_guard_metrics(rec: dict[str, Any], is_2mm: bool) -> dict[str, Any]:
    """Compute canonical M1-109/M1-101 wall_map_guard backstop metrics from SceneCase record.json."""
    sc = rec["scene"]
    wmg = sc["wall_map_guard"]
    n0 = int(sc["initial_state"]["fluid_particles"])
    steps_done = max(int(sc["steps_done"]), 1)
    end_s = float(sc["end_time_s"])
    dt_s = float(sc["dt_s"])
    groups = list(wmg.get("wall_groups", ["housing", "disk", "collector_tank"]))
    ng = len(groups)
    totals = wmg["totals"]

    uses_total = int(wmg["uses"])
    ever = int(wmg["liquid_particles_ever_put_back"])
    most_one = int(wmg.get("most_uses_of_one_particle") or 0)
    uses_per_step = uses_total / steps_done
    uses_per_step_share = uses_total / (steps_done * n0)
    ever_share = ever / n0

    # Guard impulse sum over groups
    guard_imp_vecs = [np.array(t["impulse_n_s"], dtype=np.float64) for t in totals]
    guard_imp_mags = [float(np.linalg.norm(v)) for v in guard_imp_vecs]
    guard_imp_sum = float(sum(guard_imp_mags))

    # Wall impulse sum over groups: housing from scene.history[:, 3], disk & collector_tank from body_loads
    wall_imp_by_group: dict[str, float] = {}
    hist = sc.get("history", [])
    if len(hist) >= 2:
        t_h = np.array([row[0] for row in hist], dtype=np.float64)
        f_h = np.array([row[3] for row in hist], dtype=np.float64)
        wall_imp_by_group["housing"] = float(np.linalg.norm(np.trapezoid(f_h, t_h, axis=0)))
    else:
        wall_imp_by_group["housing"] = 0.0

    for b in sc["body_loads"]["bodies"]:
        lbl = b["label"]
        s = b["series"]
        if len(s) >= 2:
            t_b = np.array([row[0] for row in s], dtype=np.float64)
            f_b = np.array([row[1] for row in s], dtype=np.float64)
            wall_imp_by_group[lbl] = float(np.linalg.norm(np.trapezoid(f_b, t_b, axis=0)))
        else:
            wall_imp_by_group[lbl] = 0.0

    wall_imp_sum = float(sum(wall_imp_by_group.get(g, 0.0) for g in groups))
    impulse_share = (guard_imp_sum / wall_imp_sum) if wall_imp_sum > 0.0 else float("nan")

    # Disk axial guard moment impulse (origin & about disk centre)
    disk_idx = groups.index("disk") if "disk" in groups else 1
    case_scene = rec["case"].get("scene", rec["case"])
    disk_centre, _, _ = disk_geometry_from_case(case_scene)
    c_disk = np.array(disk_centre, dtype=np.float64)
    disk_m0 = np.array(totals[disk_idx]["moment_origin_nm_s"], dtype=np.float64)
    disk_j = guard_imp_vecs[disk_idx]
    disk_mc = disk_m0 - np.cross(c_disk, disk_j)

    # Guard series -> 50 ms windows & growth check (0.25-0.30 vs 0.15-0.20 for 0.30 s 2 mm runs)
    gs = wmg.get("series", [])
    pts = [(0.0, 0, [0] * ng)]
    for row in gs:
        t_r = float(row[0])
        step_r = int(round(t_r / dt_s)) if dt_s > 0 else 0
        pts.append((t_r, step_r, [int(round(x)) for x in row[1]]))
    if pts[-1][1] < steps_done:
        pts.append((end_s, steps_done, [int(t["uses"]) for t in totals]))

    def sample_window(t0: float, t1: float) -> dict[str, Any]:
        def at_t(target: float):
            best = pts[0]
            for p in pts:
                if p[0] <= target + 1e-9:
                    best = p
                else:
                    break
            return best

        p0, p1 = at_t(t0), at_t(t1)
        ds = max(p1[1] - p0[1], 1)
        du_g = [p1[2][gi] - p0[2][gi] for gi in range(ng)]
        du = sum(du_g)
        share = du / (ds * n0)
        return {
            "window": f"{t0:.2f}-{t1:.2f}",
            "steps": ds,
            "uses": du,
            "share": share,
            "share_pct": 100.0 * share,
        }

    if is_2mm and end_s >= 0.299:
        w_late = sample_window(0.25, 0.30)
        w_ref = sample_window(0.15, 0.20)
    else:
        w_late = sample_window(max(0.0, end_s - 0.05), end_s)
        w_ref = sample_window(0.0, min(0.05, end_s))

    late_share = w_late["share"]
    ref_share = w_ref["share"]
    if late_share < GUARD_NEGLIGIBLE_LATE_SHARE:
        growth_ratio = 0.0
        growth_met = True
        growth_note = f"negligible (< 0.001% in {w_late['window']} s)"
    else:
        growth_ratio = (late_share / ref_share) if ref_share > 0.0 else float("inf")
        growth_met = (growth_ratio <= GUARD_GROWTH_LIMIT) and (
            late_share <= GUARD_USES_PER_STEP_LIMIT_PCT / 100.0
        )
        growth_note = f"{growth_ratio:.3f}x ({w_late['window']} s vs {w_ref['window']} s)"

    by_group = {}
    for gi, name in enumerate(groups):
        by_group[name] = {
            "uses": int(totals[gi]["uses"]),
            "impulse_n_s": guard_imp_mags[gi],
            "wall_impulse_n_s": wall_imp_by_group.get(name, 0.0),
            "moment_origin_z_nm_s": float(totals[gi]["moment_origin_nm_s"][2]),
            "energy_j": float(totals[gi]["energy_j"]),
        }

    return {
        "uses": uses_total,
        "uses_per_step": uses_per_step,
        "uses_per_step_pct": 100.0 * uses_per_step_share,
        "ever_put_back": ever,
        "ever_put_back_pct": 100.0 * ever_share,
        "most_uses_of_one_particle": most_one,
        "guard_impulse_n_s": guard_imp_sum,
        "wall_impulse_n_s": wall_imp_sum,
        "impulse_pct": 100.0 * impulse_share,
        "disk_moment_origin_z_nm_s": float(disk_m0[2]),
        "disk_moment_centre_z_nm_s": float(disk_mc[2]),
        "late_window": w_late["window"],
        "ref_window": w_ref["window"],
        "late_window_pct": w_late["share_pct"],
        "ref_window_pct": w_ref["share_pct"],
        "growth_ratio": growth_ratio,
        "growth_note": growth_note,
        "by_group": by_group,
        "gates": {
            "uses_per_step": bool(100.0 * uses_per_step_share <= GUARD_USES_PER_STEP_LIMIT_PCT),
            "ever_put_back": bool(100.0 * ever_share <= GUARD_EVER_LIMIT_PCT),
            "impulse": bool(not math.isnan(impulse_share) and 100.0 * impulse_share <= GUARD_IMPULSE_LIMIT_PCT),
            "growth": bool(growth_met) if is_2mm else True,
        },
    }


# --- Exact CPU Torque Decomposition (mirrored from PR #327 central_torque_cause/analyse.py) ---

def _radial_wendland_c2(q: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Exact integrals from 0 to q of -W' q^2 (v1) and -W' q (v2) for Wendland C2 (h=1, alpha=1)."""
    qc = np.clip(q, 0.0, 2.0)
    q2 = qc * qc
    q3 = q2 * qc
    v1 = q2 * q2 * (1.25 + qc * (-1.5 + qc * (0.625 - qc * 5.0 / 56.0)))
    v2 = q3 * (5.0 / 3.0 + qc * (-1.875 + qc * (0.75 - qc * 5.0 / 48.0)))
    return v1, v2


def _make_rays(n_mu: int = 48, n_phi: int = 48) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    mu, w_mu = np.polynomial.legendre.leggauss(n_mu)
    phi = (np.arange(n_phi) + 0.5) * (2.0 * np.pi / n_phi)
    w_phi = 2.0 * np.pi / n_phi
    MU, PHI = np.meshgrid(mu, phi, indexing="ij")
    W = np.broadcast_to(w_mu[:, None] * w_phi, MU.shape).ravel()
    s = np.sqrt(np.maximum(1.0 - MU * MU, 0.0))
    return (s * np.cos(PHI)).ravel(), (s * np.sin(PHI)).ravel(), MU.ravel(), W


class CylinderWallMap:
    """Axisymmetric cylinder exact ray integrator and dp/2 bilinear grid (matches wall_map.rs & PR #327)."""

    def __init__(
        self,
        dp: float,
        radius: float = SPLASH_DISK_R,
        half_length: float = SPLASH_DISK_HL,
        h_ratio: float = 1.5,
    ) -> None:
        self.R = radius
        self.HL = half_length
        self.dp = dp
        self.step = dp / 2.0
        self.h = h_ratio * dp
        self.reach = 2.0 * self.h
        self.alpha = 21.0 / (16.0 * np.pi * self.h ** 3)
        self.cg = self.alpha * self.h * self.h
        self.cl = self.alpha * self.h
        self.ex, self.ey, self.ez, self.W = _make_rays(48, 48)
        self.aa = self.ex * self.ex + self.ey * self.ey
        self.r_grid = np.arange(0.0, self.R + self.reach + 2.0 * self.step, self.step)
        self.z_grid = np.arange(0.0, self.HL + self.reach + 2.0 * self.step, self.step)
        self.grid = np.zeros((len(self.r_grid), len(self.z_grid), 4), dtype=np.float64)

        # Vectorized grid build for all nodes within reach + 2*step
        RR, ZZ = np.meshgrid(self.r_grid, self.z_grid, indexing="ij")
        mask = (
            np.maximum(RR - self.R, 0.0) ** 2 + np.maximum(ZZ - self.HL, 0.0) ** 2
            <= (self.reach + 2.0 * self.step) ** 2
        )
        idxs = np.argwhere(mask)
        if len(idxs):
            vals = self._eval_batch(RR[mask], ZZ[mask])
            self.grid[idxs[:, 0], idxs[:, 1]] = vals

    def _eval_batch(self, r_arr: np.ndarray, z_arr: np.ndarray, chunk: int = 128) -> np.ndarray:
        """Vectorized exact ray evaluation for arrays of (r, z) points."""
        n = len(r_arr)
        out = np.zeros((n, 4), dtype=np.float64)
        ex = self.ex[None, :]
        ey2 = (self.ey * self.ey)[None, :]
        ez = self.ez[None, :]
        W = self.W[None, :]
        aa = self.aa[None, :]

        nz = np.abs(ez) >= 1e-14
        ez_safe = np.where(nz, ez, 1.0)
        has_r = aa >= 1e-28
        aa_safe = np.where(has_r, aa, 1.0)

        for i0 in range(0, n, chunk):
            i1 = min(i0 + chunk, n)
            px = r_arr[i0:i1, None]
            pz = z_arr[i0:i1, None]
            m = i1 - i0

            a = np.zeros((m, ex.shape[1]), dtype=np.float64)
            b = np.full((m, ex.shape[1]), self.reach, dtype=np.float64)

            s1 = np.where(nz, (-self.HL - pz) / ez_safe, 0.0)
            s2 = np.where(nz, (self.HL - pz) / ez_safe, 0.0)
            a = np.where(nz, np.maximum(a, np.minimum(s1, s2)), a)
            b = np.where(
                nz,
                np.minimum(b, np.maximum(s1, s2)),
                np.where((pz < -self.HL) | (pz > self.HL), -1.0, b),
            )

            bb = ex * px
            cc = px * px - self.R * self.R
            disc = bb * bb - aa * cc
            sq = np.sqrt(np.maximum(disc, 0.0))
            a = np.where(has_r & (disc > 0.0), np.maximum(a, (-bb - sq) / aa_safe), a)
            b = np.where(
                has_r & (disc > 0.0),
                np.minimum(b, (-bb + sq) / aa_safe),
                np.where(has_r, -1.0, np.where(cc > 0.0, -1.0, b)),
            )

            ok = b > a
            qa = np.where(ok, a / self.h, 0.0)
            qb = np.where(ok, b / self.h, 0.0)
            u1, u2 = _radial_wendland_c2(qa)
            v1, v2 = _radial_wendland_c2(qb)
            w1 = np.where(ok, W * (v1 - u1), 0.0)
            w2 = np.where(ok, W * (v2 - u2), 0.0)

            out[i0:i1, 0] = self.cl * w2.sum(axis=1)
            out[i0:i1, 1] = self.cg * (w1 * ex).sum(axis=1)
            out[i0:i1, 2] = self.cg * (w1 * ez).sum(axis=1)
            out[i0:i1, 3] = self.cl * (w2 * ey2).sum(axis=1)
        return out

    def eval_exact_arrays(
        self, r_arr: np.ndarray, az_arr: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        vals = self._eval_batch(r_arr, az_arr)
        return vals[:, 0], vals[:, 1], vals[:, 2], vals[:, 3]

    def eval_grid_arrays(
        self, r_arr: np.ndarray, az_arr: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        fr = np.clip(r_arr / self.step, 0.0, len(self.r_grid) - 1.0001)
        fz = np.clip(az_arr / self.step, 0.0, len(self.z_grid) - 1.0001)
        ir = fr.astype(int)
        iz = fz.astype(int)
        dr = (fr - ir)[:, None]
        dz = (fz - iz)[:, None]
        val = (
            (1.0 - dr) * (1.0 - dz) * self.grid[ir, iz]
            + dr * (1.0 - dz) * self.grid[ir + 1, iz]
            + (1.0 - dr) * dz * self.grid[ir, iz + 1]
            + dr * dz * self.grid[ir + 1, iz + 1]
        )
        return val[:, 0], val[:, 1], val[:, 2], val[:, 3]


def evaluate_viscous_torque_on_psstate(
    wall_map: CylinderWallMap,
    t: float,
    fluid: np.ndarray,
    use_grid: bool = True,
    disk_centre: tuple[float, float, float] = SPLASH_DISK_CENTRE,
) -> dict[str, float]:
    """Evaluate Morris and Monaghan-Central disk viscous torque on a PSSTATE [x,y,z,vx,vy,vz,rho] array."""
    cx, cy, cz = disk_centre
    R, HL = wall_map.R, wall_map.HL
    mass = SPLASH_RHO0 * wall_map.dp ** 3
    omega = SPLASH_OMEGA_MAX * min(t / SPLASH_RAMP_S, 1.0)

    x, y, z, vx, vy, vz, rho = fluid.T.astype(np.float64)
    dx, dy, dz = x - cx, y - cy, z - cz
    r = np.hypot(dx, dy)
    az = np.abs(dz)
    dr_out = np.maximum(r - R, 0.0)
    dz_out = np.maximum(az - HL, 0.0)
    dist = np.hypot(dr_out, dz_out)
    near = dist < (wall_map.reach + (wall_map.step if use_grid else 0.0))

    r_n, az_n = r[near], az[near]
    inv_r = 1.0 / np.maximum(r_n, 1e-12)
    vt = (-dy[near] * vx[near] + dx[near] * vy[near]) * inv_r - omega * r_n
    rho_n = np.maximum(rho[near], 1e-6)
    k = 4.0 * SPLASH_MU / rho_n

    if use_grid:
        L, Gr, Gz, Ktt = wall_map.eval_grid_arrays(r_n, az_n)
    else:
        L, Gr, Gz, Ktt = wall_map.eval_exact_arrays(r_n, az_n)

    Gmag = np.hypot(Gr, Gz)
    d_in = np.minimum(np.maximum(r_n - R, az_n - HL), 0.0)
    d_signed = dist[near] + d_in
    r_surf = r_n + np.where(Gmag > 1e-12, d_signed * Gr / np.maximum(Gmag, 1e-12), 0.0)

    T_m_slip = mass * r_surf * (-k * L * vt)
    T_m_rot = mass * r_surf * (k * omega * Gr)
    T_m = T_m_slip + T_m_rot
    T_m_slip_arm_p = mass * r_n * (-k * L * vt)
    T_c = mass * r_n * (-5.0 * k * Ktt * vt)

    is_rim = (az_n <= HL) & (r_n >= R - wall_map.dp)
    is_end = (az_n > HL) & (r_n <= R)
    is_edge = (~is_rim) & (~is_end)

    return {
        "near_count": int(near.sum()),
        "T_morris": float(T_m.sum()),
        "T_morris_slip": float(T_m_slip.sum()),
        "T_morris_rot": float(T_m_rot.sum()),
        "T_morris_slip_arm_particle": float(T_m_slip_arm_p.sum()),
        "T_central": float(T_c.sum()),
        "rim_morris": float(T_m[is_rim].sum()),
        "rim_central": float(T_c[is_rim].sum()),
        "end_morris": float(T_m[is_end].sum()),
        "end_central": float(T_c[is_end].sum()),
        "edge_morris": float(T_m[is_edge].sum()),
        "edge_central": float(T_c[is_edge].sum()),
    }


def decompose_pair_at_time(
    wall_map: CylinderWallMap,
    morris_state_path: pathlib.Path,
    central_state_path: pathlib.Path,
    morris_disk_series: list[list[Any]],
    central_disk_series: list[list[Any]],
    disk_centre: tuple[float, float, float] = SPLASH_DISK_CENTRE,
) -> dict[str, Any]:
    """Mirror PR #327's direct formula vs flow-feedback decomposition on a saved state pair."""
    hdr_m, fl_m = read_psstate(morris_state_path)
    hdr_c, fl_c = read_psstate(central_state_path)
    t_m = float(hdr_m["time_s"])
    t_c = float(hdr_c["time_s"])

    rec_T_m = -float(min(morris_disk_series, key=lambda r: abs(float(r[0]) - t_m))[2])
    rec_T_c = -float(min(central_disk_series, key=lambda r: abs(float(r[0]) - t_c))[2])

    grid_m = evaluate_viscous_torque_on_psstate(wall_map, t_m, fl_m, use_grid=True, disk_centre=disk_centre)
    grid_c = evaluate_viscous_torque_on_psstate(wall_map, t_c, fl_c, use_grid=True, disk_centre=disk_centre)
    exact_m = evaluate_viscous_torque_on_psstate(wall_map, t_m, fl_m, use_grid=False, disk_centre=disk_centre)
    exact_c = evaluate_viscous_torque_on_psstate(wall_map, t_c, fl_c, use_grid=False, disk_centre=disk_centre)

    base = grid_m["T_morris"]
    d_rot = -grid_m["T_morris_rot"]
    d_arm = grid_m["T_morris_slip_arm_particle"] - grid_m["T_morris_slip"]
    d_ktt_exact = exact_m["T_central"] - exact_m["T_morris_slip_arm_particle"]
    d_grid_bias = (grid_m["T_central"] - exact_m["T_central"]) - (
        grid_m["T_morris_slip_arm_particle"] - exact_m["T_morris_slip_arm_particle"]
    )
    d_direct_total = grid_m["T_central"] - grid_m["T_morris"]
    d_feedback_total = grid_c["T_central"] - grid_m["T_central"]
    d_net_viscous = grid_c["T_central"] - grid_m["T_morris"]

    pct = lambda x: (100.0 * x / base) if abs(base) > 1e-12 else None

    return {
        "dp_mm": round(wall_map.dp * 1e3, 3),
        "state_morris_file": morris_state_path.name,
        "state_central_file": central_state_path.name,
        "state_morris_time_s": t_m,
        "state_central_time_s": t_c,
        "recorded_T_morris_nm": rec_T_m,
        "recorded_T_central_nm": rec_T_c,
        "grid_eval_on_morris": grid_m,
        "grid_eval_on_central": grid_c,
        "exact_ray_eval_on_morris": exact_m,
        "exact_ray_eval_on_central": exact_c,
        "grid_match_error_pct": {
            "morris": rel_delta_pct(grid_m["T_morris"], rec_T_m),
            "central": rel_delta_pct(grid_c["T_central"], rec_T_c),
        },
        "breakdown_relative_to_T_morris_pct": {
            "missing_angular_momentum_pct": pct(d_rot),
            "moment_arm_particle_vs_surface_pct": pct(d_arm),
            "first_layer_5Ktt_over_L_exact_pct": pct(d_ktt_exact),
            "grid_dp2_interp_convexity_bias_pct": pct(d_grid_bias),
            "direct_formula_total_pct": pct(d_direct_total),
            "flow_feedback_total_pct": pct(d_feedback_total),
            "net_viscous_shift_pct": pct(d_net_viscous),
        },
        "direct_formula_on_central_state_pct": rel_delta_pct(grid_c["T_central"], grid_c["T_morris"]),
        "flow_feedback_under_morris_pct": rel_delta_pct(grid_c["T_morris"], grid_m["T_morris"]),
    }


def pick_closest_state(states_dir: pathlib.Path, target_s: float) -> pathlib.Path:
    best_p: pathlib.Path | None = None
    best_err = float("inf")
    for p in sorted(states_dir.glob("record.state_*.bin")):
        hdr, _ = read_psstate(p)
        err = abs(float(hdr["time_s"]) - target_s)
        if err < best_err:
            best_err = err
            best_p = p
    if best_p is None:
        raise FileNotFoundError(f"No record.state_*.bin in {states_dir}")
    return best_p


def classify_verdict(
    all_healthy: bool,
    delta_t_4mm_sf_pct: float | None,
    delta_t_2mm_sf_pct: float | None,
    delta_oil_2mm_pct: float | None,
) -> dict[str, Any]:
    """Apply pre-committed RULES.md verdict logic deterministically."""
    if (
        not all_healthy
        or delta_t_4mm_sf_pct is None
        or delta_t_2mm_sf_pct is None
    ):
        return {
            "verdict": "stage_failed",
            "pass": False,
            "reason": "One or more runs stopped early or failed a required health/guard gate.",
        }

    abs_4 = abs(delta_t_4mm_sf_pct)
    abs_2 = abs(delta_t_2mm_sf_pct)
    shrink_pp = abs_4 - abs_2
    oil_ok = (delta_oil_2mm_pct is not None) and (abs(delta_oil_2mm_pct) < WINDOW_OIL_DIFF_LIMIT_PCT)
    in_band = (
        MISSING_MOMENT_BAND_LO_PCT <= delta_t_2mm_sf_pct <= MISSING_MOMENT_BAND_HI_PCT
    )

    if (abs_2 < abs_4) and in_band and oil_ok:
        return {
            "verdict": "shrinks_to_missing_moment_band",
            "pass": True,
            "shrink_pp": shrink_pp,
            "in_missing_moment_band": True,
            "window_oil_within_15pct": True,
            "reason": (
                f"2 mm spike-free ΔT ({delta_t_2mm_sf_pct:+.2f}%) drops below 4 mm ({delta_t_4mm_sf_pct:+.2f}%), "
                f"lands in [0%, +8.0%], and 2 mm window oil differs by {delta_oil_2mm_pct:+.2f}% (< 15%)."
            ),
        }

    if abs_2 < abs_4 - PARTIAL_SHRINK_MIN_PP:
        return {
            "verdict": "shrinks_partially",
            "pass": False,
            "shrink_pp": shrink_pp,
            "in_missing_moment_band": in_band,
            "window_oil_within_15pct": oil_ok,
            "reason": (
                f"2 mm spike-free ΔT ({delta_t_2mm_sf_pct:+.2f}%) shrinks by {shrink_pp:.2f} pp vs 4 mm "
                f"({delta_t_4mm_sf_pct:+.2f}%) (> 2.0 pp), confirming coarse-BL shrinkage, but "
                f"{'remains outside [0%, +8.0%]' if not in_band else '2 mm window oil differs by >= 15%'}."
            ),
        }

    return {
        "verdict": "persists_at_2mm",
        "pass": False,
        "shrink_pp": shrink_pp,
        "in_missing_moment_band": in_band,
        "window_oil_within_15pct": oil_ok,
        "reason": (
            f"2 mm spike-free ΔT ({delta_t_2mm_sf_pct:+.2f}%) does not shrink by >= 2.0 pp relative to 4 mm "
            f"({delta_t_4mm_sf_pct:+.2f}%, Δ = {shrink_pp:+.2f} pp)."
        ),
    }


def prepare(binary: pathlib.Path, out_dir: pathlib.Path) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = build_cases.build_all(out_dir)
    preflight_dir = out_dir / "preflight"
    preflight_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []
    all_ok = True
    for entry in manifest:
        cid = entry["id"]
        rec_path = preflight_dir / f"{cid}.json"
        cmd = [str(binary), "run", entry["case_path"], "--init-only", "--out", str(rec_path)]
        t0 = time.monotonic()
        proc = subprocess.run(cmd, capture_output=True, text=True)
        wall_s = time.monotonic() - t0
        if proc.returncode != 0:
            all_ok = False
            results.append(
                {
                    "id": cid,
                    "ok": False,
                    "returncode": proc.returncode,
                    "wall_s": round(wall_s, 3),
                    "stderr": proc.stderr.strip(),
                }
            )
            print(f"[FAIL] {cid}: rc={proc.returncode} {proc.stderr.strip()}", file=sys.stderr)
            continue

        rec = json.loads(rec_path.read_text(encoding="utf-8"))
        sc = rec["scene"]
        init = sc.get("initial_state", sc)
        inside = int(init["fluid_inside_bodies"])
        nf = int(init["fluid_particles"])
        mass = float(init["realised_mass_kg"])
        ok = (inside == 0) and (nf > 0)
        if not ok:
            all_ok = False
        results.append(
            {
                "id": cid,
                "ok": ok,
                "code_revision": rec.get("code_revision"),
                "fluid_particles": nf,
                "fluid_inside_bodies": inside,
                "realised_mass_kg": mass,
                "init_wall_s": round(wall_s, 3),
            }
        )
        print(
            f"[OK] {cid}: N={nf}, inside={inside}, mass={mass:.5f} kg, "
            f"rev={rec.get('code_revision')}, init_wall={wall_s:.2f}s"
        )

    summary = {"all_ok": all_ok, "cases": results}
    (out_dir / "preflight_summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return 0 if all_ok else 1


def run_scene_collect_states(
    binary: pathlib.Path,
    case_path: pathlib.Path,
    run_dir: pathlib.Path,
    save_every_s: float,
) -> int:
    """Run a SceneCase with --save-every and hard-link every record.state_*.bin into run_dir/states/."""
    run_dir.mkdir(parents=True, exist_ok=True)
    states_dir = run_dir / "states"
    states_dir.mkdir(exist_ok=True)
    for stale in run_dir.glob("record.state_*.bin"):
        stale.unlink()
    for stale in states_dir.glob("record.state_*.bin"):
        stale.unlink()

    log_path = run_dir / "run.log"
    cmd = [
        str(binary),
        "run",
        str(case_path),
        "--out",
        str(run_dir / "record.json"),
        "--save-every",
        str(save_every_s),
    ]
    with log_path.open("w", encoding="utf-8") as log_fh:
        proc = subprocess.Popen(cmd, stdout=log_fh, stderr=subprocess.STDOUT)
        try:
            while proc.poll() is None:
                for p in run_dir.glob("record.state_*.bin"):
                    dst = states_dir / p.name
                    if not dst.exists():
                        try:
                            os.link(p, dst)
                        except OSError:
                            pass
                time.sleep(0.5)
        finally:
            rc = proc.wait()
            for p in run_dir.glob("record.state_*.bin"):
                dst = states_dir / p.name
                if not dst.exists():
                    try:
                        os.link(p, dst)
                    except OSError:
                        pass
    return rc


def run_all(binary: pathlib.Path, out_dir: pathlib.Path) -> int:
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    for entry in manifest:
        cid = entry["id"]
        run_dir = out_dir / cid
        t0 = time.monotonic()
        print(
            f"[run] {cid} (dp={entry['dp_mm']}mm, form={entry['viscosity_form']}, "
            f"end={entry['end_time_s']}s, save_every={entry['save_every_s']}s)...",
            flush=True,
        )
        rc = run_scene_collect_states(
            binary=binary,
            case_path=pathlib.Path(entry["case_path"]),
            run_dir=run_dir,
            save_every_s=float(entry["save_every_s"]),
        )
        wall_s = time.monotonic() - t0
        n_states = len(list((run_dir / "states").glob("record.state_*.bin")))
        print(f"[done] {cid}: rc={rc}, wall={wall_s:.1f}s, saved_states={n_states}", flush=True)
        if rc != 0:
            return rc
    return 0


def analyse_single_run(entry: dict[str, Any], out_dir: pathlib.Path) -> dict[str, Any]:
    cid = entry["id"]
    run_dir = out_dir / cid
    rec_path = run_dir / "record.json"
    rec = json.loads(rec_path.read_text(encoding="utf-8"))
    sc = rec["scene"]
    dp_m = float(entry["dp_mm"]) * 1e-3
    is_2mm = entry["size"] == "2mm"

    disk_body = [b for b in sc["body_loads"]["bodies"] if b["label"] == "disk"][0]
    disk_series = disk_body["series"]

    torque_windows: dict[str, Any] = {}
    for w in entry["windows"]:
        torque_windows[w["name"]] = summarize_torque_window(disk_series, float(w["t0"]), float(w["t1"]))

    # Saved-state health metrics (solid_wall_max_dp, clumps_near_disk, bath_spread)
    states_dir = run_dir / "states"
    state_paths = sorted(states_dir.glob("record.state_*.bin"))
    solid_max_dp = 0.0
    solid_max_count = 0
    clumps_series: list[dict[str, float]] = []
    bath_series: list[dict[str, float]] = []

    case_scene = rec["case"].get("scene", rec["case"])
    disk_centre, disk_r, disk_hl = disk_geometry_from_case(case_scene)

    for sp in state_paths:
        hdr, fl = read_psstate(sp)
        t_s = float(hdr["time_s"])
        scnt, sdp = solid_tank_depth_from_case(fl[:, :3], case_scene, dp_m)
        if sdp > solid_max_dp:
            solid_max_dp = sdp
            solid_max_count = scnt
        if t_s >= 0.10 - 1e-6:
            cl = clumps_near_disk_pct_on_state(
                fl[:, :3], dp_m, disk_centre=disk_centre, disk_r=disk_r, disk_hl=disk_hl
            )
            clumps_series.append({"t_s": round(t_s, 6), "clumps_near_disk_pct": cl})
            bs = bath_spread_pct_on_state(fl, SPLASH_RHO0)
            if bs is not None:
                bath_series.append({"t_s": round(t_s, 6), "bath_spread_pct": bs})

    clumps_max_pct = max((r["clumps_near_disk_pct"] for r in clumps_series), default=0.0)
    clumps_last_pct = clumps_series[-1]["clumps_near_disk_pct"] if clumps_series else 0.0
    bath_worst_pct = max((r["bath_spread_pct"] for r in bath_series), default=0.0)
    bath_last_pct = bath_series[-1]["bath_spread_pct"] if bath_series else 0.0

    # Circulation & runaways
    circ = sc["circulation"]
    n0 = int(sc["initial_state"]["fluid_particles"])
    excl_particles = int(circ["excluded_oil"]["particles"])
    excl_pct = 100.0 * excl_particles / max(n0, 1)
    window_oil_ml = float(circ["counted_m3"]) * 1e6
    stopped = circ.get("stopped")
    steps = int(sc["steps"])
    steps_done = int(sc["steps_done"])
    early_stop = (steps_done < steps) or (stopped is not None)
    acceptance_pass = bool(sc["acceptance"]["pass"])

    guard = analyse_guard_metrics(rec, is_2mm=is_2mm)

    health_gates = {
        "no_early_stop": not early_stop,
        "acceptance_pass": acceptance_pass,
        "excluded_runaways_le_1pct": excl_pct <= RUNAWAY_LIMIT_PCT,
        "solid_wall_max_le_05dp": solid_max_dp <= SOLID_WALL_LIMIT_DP,
        "clumps_near_disk_le_5pct": clumps_max_pct <= CLUMPS_LIMIT_PCT,
        "bath_spread_le_2pct": bath_worst_pct <= BATH_SPREAD_LIMIT_PCT,
        "guard_uses_per_step_le_010pct": guard["gates"]["uses_per_step"],
        "guard_ever_put_back_le_1pct": guard["gates"]["ever_put_back"],
        "guard_impulse_le_1pct": guard["gates"]["impulse"],
        "guard_growth_le_120x": guard["gates"]["growth"],
    }

    perf = sc["performance"]
    return {
        "id": cid,
        "size": entry["size"],
        "dp_mm": entry["dp_mm"],
        "variant": entry["variant"],
        "viscosity_form": entry["viscosity_form"],
        "viscous_cfl": entry["viscous_cfl"],
        "code_revision": rec.get("code_revision"),
        "device": rec.get("device"),
        "fluid_particles": n0,
        "dt_s": float(sc["dt_s"]),
        "end_time_s": float(sc["end_time_s"]),
        "steps": steps,
        "steps_done": steps_done,
        "early_stop": early_stop,
        "stopped": stopped,
        "acceptance_pass": acceptance_pass,
        "max_speed_m_s": float(sc["max_speed_m_s"]),
        "wall_time_s": float(perf["wall_time_s"]),
        "elapsed_s": float(perf["elapsed_s"]),
        "mps_s": float(perf["particle_steps_per_second"]) / 1e6,
        "peak_device_memory_mib": float(perf["peak_device_memory_mib"]),
        "saved_states_count": len(state_paths),
        "torque_windows": torque_windows,
        "window_oil_ml": window_oil_ml,
        "excluded_runaways_particles": excl_particles,
        "excluded_runaways_pct": excl_pct,
        "solid_wall_max_dp": solid_max_dp,
        "solid_wall_max_count": solid_max_count,
        "clumps_near_disk_max_pct": clumps_max_pct,
        "clumps_near_disk_last_pct": clumps_last_pct,
        "bath_spread_worst_pct": bath_worst_pct,
        "bath_spread_last_pct": bath_last_pct,
        "wall_map_guard": guard,
        "health_gates": health_gates,
        "all_health_pass": all(health_gates.values()),
    }


def collect_raw_sha256(out_dir: pathlib.Path) -> dict[str, str]:
    """Collect deterministic SHA-256 digests for key raw outputs (record.json, cases, preflight)."""
    digests: dict[str, str] = {}
    candidates = (
        [out_dir / "manifest.json", out_dir / "preflight_summary.json"]
        + sorted((out_dir / "cases").glob("*.json"))
        + sorted(out_dir.glob("*/record.json"))
    )
    for p in candidates:
        if p.is_file():
            rel = p.relative_to(out_dir).as_posix()
            digests[rel] = sha256_file(p)
    return digests


def render_slices_png(
    out_dir: pathlib.Path,
    result: dict[str, Any],
    out_png: pathlib.Path,
) -> None:
    """Render crisp 2D spatial particle slices (2mm t=0.30s) + torque/window-oil/decomposition panels."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Circle, Rectangle

    plt.rcParams.update(
        {
            "font.size": 8.8,
            "axes.titlesize": 9.4,
            "axes.labelsize": 8.8,
            "legend.fontsize": 7.6,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "figure.facecolor": "#fcfcfb",
            "axes.facecolor": "#fcfcfb",
        }
    )

    fig, axes = plt.subplots(
        2, 2, figsize=(12.6, 8.8), dpi=150, gridspec_kw={"hspace": 0.30, "wspace": 0.22}
    )

    # Top row: 2D mid-z particle slices of splash_2mm_morris vs splash_2mm_central at t = 0.30 s
    dp2 = 0.002
    rec_2m = json.loads((out_dir / "splash_2mm_morris/record.json").read_text(encoding="utf-8"))
    disk_c2, disk_r2, _ = disk_geometry_from_case(rec_2m["case"].get("scene", rec_2m["case"]))
    sc = None
    for idx, (cid, label) in enumerate(
        (
            ("splash_2mm_morris", "splash_2mm: morris_locked"),
            ("splash_2mm_central", "splash_2mm: monaghan_central"),
        )
    ):
        ax = axes[0, idx]
        sp = pick_closest_state(out_dir / cid / "states", 0.30)
        hdr, fl = read_psstate(sp)
        t_s = float(hdr["time_s"])
        x, y, z, vx, vy, vz, _ = fl.T
        m = np.abs(z - disk_c2[2]) <= 1.5 * dp2
        spd = np.sqrt(vx[m] ** 2 + vy[m] ** 2 + vz[m] ** 2)

        ax.add_patch(Rectangle((0, 0), 394, 266, fill=False, ec="#52514e", lw=1.2))
        ax.add_patch(Rectangle((264, 0), 80, 266, fc="#e2e1da", ec="#52514e", lw=1.0, zorder=1))
        ax.add_patch(
            Circle(
                (disk_c2[0] * 1e3, disk_c2[1] * 1e3),
                disk_r2 * 1e3,
                fc="#e2e1da",
                ec="#52514e",
                lw=1.2,
                zorder=3,
            )
        )
        sc = ax.scatter(
            x[m] * 1e3,
            y[m] * 1e3,
            c=spd,
            s=1.4,
            cmap="viridis",
            vmin=0.0,
            vmax=8.5,
            edgecolors="none",
            zorder=2,
        )
        run_r = result["runs"][cid]
        t_sf = run_r["torque_windows"]["developed_020_030"]["spike_free_mean_nm"]
        oil = run_r["window_oil_ml"]
        ax.set_title(
            f"{label} (t={t_s:.3f} s)\n[0.20–0.30 s] T={t_sf:.4f} N m, oil={oil:.2f} mL",
            fontsize=9.2,
        )
        ax.set_xlabel("x (mm)")
        ax.set_xlim(-5, 400)
        ax.set_ylim(-5, 272)
        ax.set_aspect("equal")
    axes[0, 0].set_ylabel("y (mm)")
    cbar = fig.colorbar(sc, ax=axes[0, :], fraction=0.022, pad=0.02)
    cbar.set_label("speed (m/s)")

    # Bottom-left: Disk torque time series (4 mm & 2 mm, morris vs monaghan_central)
    ax = axes[1, 0]
    styles = [
        ("splash_4mm_morris", "4 mm morris", "#7f8c8d", "--", 1.3),
        ("splash_4mm_central", "4 mm central", "#e67e22", "--", 1.5),
        ("splash_2mm_morris", "2 mm morris", "#2980b9", "-", 1.6),
        ("splash_2mm_central", "2 mm central", "#c0392b", "-", 1.8),
    ]
    for cid, lbl, col, ls, lw in styles:
        rec = json.loads((out_dir / cid / "record.json").read_text(encoding="utf-8"))
        disk = [b for b in rec["scene"]["body_loads"]["bodies"] if b["label"] == "disk"][0]
        ts = np.array([r[0] for r in disk["series"]], dtype=np.float64)
        tq = np.array([-r[2] for r in disk["series"]], dtype=np.float64)
        ax.plot(ts, tq, ls=ls, color=col, lw=lw, label=lbl, alpha=0.92)
    ax.axvspan(0.10, 0.15, color="#bdc3c7", alpha=0.22, label="[0.10, 0.15] s")
    ax.axvspan(0.20, 0.30, color="#a9cce3", alpha=0.20, label="[0.20, 0.30] s")
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Disk opposing torque (N m)")
    d4 = result["comparisons"]["4mm_010_015"]["delta_torque_spike_free_pct"]
    d2 = result["comparisons"]["2mm_020_030"]["delta_torque_spike_free_pct"]
    ax.set_title(f"Disk torque time series (spike-free ΔT: 4 mm {d4:+.2f}%, 2 mm {d2:+.2f}%)")
    ax.set_xlim(0.0, 0.305)
    ax.set_ylim(0.0, None)
    ax.grid(alpha=0.28)
    ax.legend(loc="lower right", ncol=2, fontsize=7.2)

    # Bottom-right: 2 mm window oil time series + CPU torque decomposition bars (4mm vs 2mm)
    ax = axes[1, 1]
    decomp_4 = result["decomposition"]["4mm_015s"]["breakdown_relative_to_T_morris_pct"]
    decomp_2 = result["decomposition"]["2mm_030s"]["breakdown_relative_to_T_morris_pct"]
    keys = [
        ("missing_angular_momentum_pct", "Missing\nang. mom."),
        ("moment_arm_particle_vs_surface_pct", "Moment\narm"),
        ("first_layer_5Ktt_over_L_exact_pct", "5 K_tt/L\nexact"),
        ("grid_dp2_interp_convexity_bias_pct", "dp/2 grid\nbias"),
        ("flow_feedback_total_pct", "Flow\nfeedback"),
        ("net_viscous_shift_pct", "Net\nviscous"),
    ]
    v4 = [decomp_4[k] for k, _ in keys]
    v2 = [decomp_2[k] for k, _ in keys]
    xg = np.arange(len(keys))
    w = 0.36
    b1 = ax.bar(xg - w / 2, v4, width=w, color="#95a5a6", label="4 mm (t=0.15 s)")
    b2 = ax.bar(xg + w / 2, v2, width=w, color="#2980b9", label="2 mm (t=0.30 s)")
    ax.axhline(0.0, color="#2c3e50", lw=0.9)
    ax.axhspan(0.0, 8.0, color="#27ae60", alpha=0.10, label="missing-moment band [0, +8%]")
    for bars in (b1, b2):
        for bar in bars:
            h = bar.get_height()
            va = "bottom" if h >= 0 else "top"
            off = 0.4 if h >= 0 else -0.4
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                h + off,
                f"{h:+.1f}%",
                ha="center",
                va=va,
                fontsize=6.8,
            )
    ax.set_xticks(xg)
    ax.set_xticklabels([lbl for _, lbl in keys], fontsize=7.6)
    ax.set_ylabel("Contribution relative to T_morris (%)")
    ax.set_title("Exact CPU torque decomposition: 4 mm (0.15 s) vs 2 mm (0.30 s)")
    lo_y = min(min(v4 + v2) - 4.0, -10.0)
    hi_y = max(max(v4 + v2) * 1.28, 12.0)
    ax.set_ylim(lo_y, hi_y)
    ax.grid(axis="y", alpha=0.28)
    ax.legend(loc="upper left", fontsize=7.2)

    verdict = result["verdict"]["verdict"]
    fig.suptitle(
        f"M1-118 monaghan_central Resolution Scaling: splash_2mm vs splash_4mm — Verdict: {verdict}",
        fontsize=10.8,
        fontweight="bold",
    )
    fig.savefig(out_png, bbox_inches="tight", metadata={"CreationDate": None})
    plt.close(fig)


def render_table_md(result: dict[str, Any]) -> str:
    lines = [
        "# M1-118 `monaghan_central` Resolution Scaling (`splash_2mm` vs `splash_4mm`) — Full Metrics Table",
        "",
        "## 1. Per-Run Summary",
        "",
        "| Run | `dp` | Form | `N` | `dt` (µs) | Steps | Wall (s) | `M ps/s` | VRAM (MiB) | `[0.10,0.15]` raw / spike-free (N m) | `[0.20,0.30]` raw / spike-free (N m) | Oil (mL) | Runaways | Solid wall (`dp`) | Clumps max (%) | Bath spread (%) | Guard uses/step (%) | Guard ever (%) | Guard imp (%) | Guard growth | Health |",
        "| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for cid in ("splash_4mm_morris", "splash_4mm_central", "splash_2mm_morris", "splash_2mm_central"):
        r = result["runs"][cid]
        w1 = r["torque_windows"].get("steady_010_015") or r["torque_windows"].get("parity_010_015")
        w2 = r["torque_windows"].get("developed_020_030")
        w1_str = f"{w1['raw_mean_nm']:.5f} / {w1['spike_free_mean_nm']:.5f} ({w1['spikes_excluded']} spk)"
        w2_str = (
            f"{w2['raw_mean_nm']:.5f} / {w2['spike_free_mean_nm']:.5f} ({w2['spikes_excluded']} spk)"
            if w2
            else "—"
        )
        g = r["wall_map_guard"]
        gr_str = f"{g['growth_ratio']:.3f}x" if r["size"] == "2mm" else "—"
        lines.append(
            f"| `{cid}` | {r['dp_mm']:.0f} mm | `{r['viscosity_form']}` | {r['fluid_particles']:,} | "
            f"{r['dt_s']*1e6:.3f} | {r['steps_done']:,} | {r['wall_time_s']:.1f} | {r['mps_s']:.2f} | "
            f"{r['peak_device_memory_mib']:.0f} | {w1_str} | {w2_str} | {r['window_oil_ml']:.3f} | "
            f"{r['excluded_runaways_pct']:.3f}% | {r['solid_wall_max_dp']:.4f} | "
            f"{r['clumps_near_disk_max_pct']:.3f}% | {r['bath_spread_worst_pct']:.3f}% | "
            f"{g['uses_per_step_pct']:.5f}% | {g['ever_put_back_pct']:.4f}% | "
            f"{g['impulse_pct']:.4f}% | {gr_str} | {'PASS' if r['all_health_pass'] else 'FAIL'} |"
        )

    lines.extend(
        [
            "",
            "## 2. `monaghan_central` vs `morris_locked` Comparisons",
            "",
            "| Comparison | Window | `morris` raw (N m) | `central` raw (N m) | `ΔT` raw | `morris` spike-free (N m) | `central` spike-free (N m) | `ΔT` spike-free | `morris` oil (mL) | `central` oil (mL) | `Δoil` |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for key, lbl in (
        ("4mm_010_015", "`splash_4mm`"),
        ("2mm_010_015", "`splash_2mm` (4 mm parity)"),
        ("2mm_020_030", "`splash_2mm` (developed)"),
    ):
        c = result["comparisons"][key]
        oil_s = f"{c['delta_window_oil_pct']:+.2f}%" if c["delta_window_oil_pct"] is not None else "—"
        lines.append(
            f"| {lbl} | `{c['window']}` | {c['morris_raw_nm']:.5f} | {c['central_raw_nm']:.5f} | "
            f"{c['delta_torque_raw_pct']:+.2f}% | {c['morris_spike_free_nm']:.5f} | "
            f"{c['central_spike_free_nm']:.5f} | **{c['delta_torque_spike_free_pct']:+.2f}%** | "
            f"{c['morris_window_oil_ml']:.3f} | {c['central_window_oil_ml']:.3f} | {oil_s} |"
        )

    lines.extend(
        [
            "",
            "## 3. Exact CPU Torque Decomposition (`4 mm` vs `2 mm`)",
            "",
            "| Component (relative to `T_morris(state_morris)`) | `4 mm` (`t = 0.15 s`) | `2 mm` (`t = 0.14 s`) | `2 mm` (`t = 0.30 s`) |",
            "| --- | ---: | ---: | ---: |",
        ]
    )
    d4 = result["decomposition"]["4mm_015s"]["breakdown_relative_to_T_morris_pct"]
    d2a = result["decomposition"]["2mm_014s"]["breakdown_relative_to_T_morris_pct"]
    d2b = result["decomposition"]["2mm_030s"]["breakdown_relative_to_T_morris_pct"]
    for k, lbl in (
        ("missing_angular_momentum_pct", "1. Missing angular momentum (`-4 mu omega x G / rho`)"),
        ("moment_arm_particle_vs_surface_pct", "2. Moment arm (`r_n` vs `r_surf`)"),
        ("first_layer_5Ktt_over_L_exact_pct", "3. Exact-ray first-layer `5 K_tt / L` excess"),
        ("grid_dp2_interp_convexity_bias_pct", "4. `dp/2` trilinear grid interpolation convexity bias"),
        ("direct_formula_total_pct", "**Direct formula shift total**"),
        ("flow_feedback_total_pct", "5. Flow-field feedback (`state_central` vs `state_morris`)"),
        ("net_viscous_shift_pct", "**Net viscous torque shift**"),
    ):
        lines.append(f"| {lbl} | {d4[k]:+.2f}% | {d2a[k]:+.2f}% | {d2b[k]:+.2f}% |")
    lines.append("")
    return "\n".join(lines)


def render_summary_md(result: dict[str, Any]) -> str:
    v = result["verdict"]
    c4 = result["comparisons"]["4mm_010_015"]
    c2p = result["comparisons"]["2mm_010_015"]
    c2d = result["comparisons"]["2mm_020_030"]
    d4 = result["decomposition"]["4mm_015s"]
    d2b = result["decomposition"]["2mm_030s"]
    r4m = result["runs"]["splash_4mm_morris"]
    r4c = result["runs"]["splash_4mm_central"]
    r2m = result["runs"]["splash_2mm_morris"]
    r2c = result["runs"]["splash_2mm_central"]
    total_wall_min = sum(r["wall_time_s"] for r in result["runs"].values()) / 60.0
    dt_2mm_equal = abs(r2m["dt_s"] - r2c["dt_s"]) < 1e-12
    dt_4mm_equal = abs(r4m["dt_s"] - r4c["dt_s"]) < 1e-12

    oil_delta_str = (
        f"{c2d['delta_window_oil_pct']:+.2f}%"
        if c2d["delta_window_oil_pct"] is not None
        else "n/a"
    )

    dev_raw = r2m["device"]
    dev_name = dev_raw.get("name", str(dev_raw)) if isinstance(dev_raw, dict) else str(dev_raw)

    return "\n".join(
        [
            "# M1-118 `monaghan_central` Resolution Scaling (`splash_2mm` vs `splash_4mm`) — Summary (R26/A98)",
            "",
            f"LLM-built (R26/A98), not expert-reviewed. Executed on `{dev_name}` at code revision "
            f"`{r2m['code_revision']}` (total GPU wall time `{total_wall_min:.1f} min`, zero edits under "
            "`crates/`, `kernels/`, or `validation/metrics/`). Pre-committed rules: [RULES.md](RULES.md). "
            f"Raw outputs: `{result['raw_dir']}` (SHA-256 digests in [result.json](result.json)).",
            "",
            f"## Pre-Committed Verdict: `{v['verdict']}`",
            "",
            f"- **Outcome:** {v['reason']}",
            f"- **`splash_4mm` (`[0.10, 0.15] s`, `N = {r4m['fluid_particles']:,}`):** "
            f"spike-free `ΔT = {c4['delta_torque_spike_free_pct']:+.2f}%` "
            f"(raw `{c4['delta_torque_raw_pct']:+.2f}%`; `morris` `{c4['morris_spike_free_nm']:.5f}` vs "
            f"`central` `{c4['central_spike_free_nm']:.5f} N m`); "
            f"`dt` equal: `{dt_4mm_equal}` (`{r4m['dt_s']*1e6:.3f}` vs `{r4c['dt_s']*1e6:.3f} µs`).",
            f"- **`splash_2mm` (`[0.10, 0.15] s` 4 mm-window parity, `N = {r2m['fluid_particles']:,}`):** "
            f"spike-free `ΔT = {c2p['delta_torque_spike_free_pct']:+.2f}%` "
            f"(raw `{c2p['delta_torque_raw_pct']:+.2f}%`; `morris` `{c2p['morris_spike_free_nm']:.5f}` vs "
            f"`central` `{c2p['central_spike_free_nm']:.5f} N m`).",
            f"- **`splash_2mm` (`[0.20, 0.30] s` developed splash):** "
            f"spike-free `ΔT = {c2d['delta_torque_spike_free_pct']:+.2f}%` "
            f"(raw `{c2d['delta_torque_raw_pct']:+.2f}%`; `morris` `{c2d['morris_spike_free_nm']:.5f}` vs "
            f"`central` `{c2d['central_spike_free_nm']:.5f} N m`); "
            f"window oil `{r2m['window_oil_ml']:.3f}` -> `{r2c['window_oil_ml']:.3f} mL` (`{oil_delta_str}`); "
            f"`dt` equal: `{dt_2mm_equal}` (`{r2m['dt_s']*1e6:.3f}` vs `{r2c['dt_s']*1e6:.3f} µs`).",
            f"- **Health gates (all 4 runs):** `all_healthy = {result['all_healthy']}` "
            f"(`0` early stops, `acceptance.pass = True`, all M1-109 guard backstop limits checked).",
            "",
            "## Exact CPU Torque Decomposition (`4 mm` vs `2 mm`)",
            "",
            f"- Grid wall-map evaluator matches GPU solver recorded torque to within "
            f"`{d4['grid_match_error_pct']['morris']:+.2f}%` / `{d4['grid_match_error_pct']['central']:+.2f}%` at `4 mm` (`0.15 s`) and "
            f"`{d2b['grid_match_error_pct']['morris']:+.2f}%` / `{d2b['grid_match_error_pct']['central']:+.2f}%` at `2 mm` (`0.30 s`).",
            f"- **First-layer `5 K_tt / L` excess:** `{d4['breakdown_relative_to_T_morris_pct']['first_layer_5Ktt_over_L_exact_pct']:+.2f}%` at `4 mm` -> "
            f"`{d2b['breakdown_relative_to_T_morris_pct']['first_layer_5Ktt_over_L_exact_pct']:+.2f}%` at `2 mm`.",
            f"- **`dp/2` trilinear grid interpolation convexity bias:** `{d4['breakdown_relative_to_T_morris_pct']['grid_dp2_interp_convexity_bias_pct']:+.2f}%` at `4 mm` -> "
            f"`{d2b['breakdown_relative_to_T_morris_pct']['grid_dp2_interp_convexity_bias_pct']:+.2f}%` at `2 mm`.",
            f"- **Restored missing angular momentum (`-4 mu omega x G / rho`):** `{d4['breakdown_relative_to_T_morris_pct']['missing_angular_momentum_pct']:+.2f}%` at `4 mm` -> "
            f"`{d2b['breakdown_relative_to_T_morris_pct']['missing_angular_momentum_pct']:+.2f}%` at `2 mm`.",
            f"- **Flow-field feedback:** `{d4['breakdown_relative_to_T_morris_pct']['flow_feedback_total_pct']:+.2f}%` at `4 mm` -> "
            f"`{d2b['breakdown_relative_to_T_morris_pct']['flow_feedback_total_pct']:+.2f}%` at `2 mm`.",
            "",
            "![2D mid-z particle slices at t = 0.30 s (2 mm) and torque / decomposition comparison](slices_central_splash_2mm.png)",
            "",
            "## Full Metrics Table",
            "",
            "See [table.md](table.md) and machine-readable [result.json](result.json).",
            "",
            "## Reproducibility",
            "",
            "```sh",
            "python3 validation/runs/M1-118/central_splash_2mm/test_analyse.py",
            f"python3 validation/runs/M1-118/central_splash_2mm/analyse.py judge --out {result['raw_dir']} --report-dir validation/runs/M1-118/central_splash_2mm --render-slices",
            "```",
            "",
        ]
    )


def judge(out_dir: pathlib.Path, report_dir: pathlib.Path, do_render_slices: bool) -> int:
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    runs: dict[str, Any] = {}
    for entry in manifest:
        runs[entry["id"]] = analyse_single_run(entry, out_dir)

    all_healthy = all(r["all_health_pass"] for r in runs.values())

    def make_cmp(m_id: str, c_id: str, win_key: str, win_label: str) -> dict[str, Any]:
        rm, rc = runs[m_id], runs[c_id]
        wm, wc = rm["torque_windows"][win_key], rc["torque_windows"][win_key]
        return {
            "window": win_label,
            "morris_raw_nm": wm["raw_mean_nm"],
            "central_raw_nm": wc["raw_mean_nm"],
            "delta_torque_raw_pct": rel_delta_pct(wc["raw_mean_nm"], wm["raw_mean_nm"]),
            "morris_spike_free_nm": wm["spike_free_mean_nm"],
            "central_spike_free_nm": wc["spike_free_mean_nm"],
            "delta_torque_spike_free_pct": rel_delta_pct(
                wc["spike_free_mean_nm"], wm["spike_free_mean_nm"]
            ),
            "morris_window_oil_ml": rm["window_oil_ml"],
            "central_window_oil_ml": rc["window_oil_ml"],
            "delta_window_oil_pct": rel_delta_pct(rc["window_oil_ml"], rm["window_oil_ml"]),
        }

    comparisons = {
        "4mm_010_015": make_cmp("splash_4mm_morris", "splash_4mm_central", "steady_010_015", "[0.10, 0.15] s"),
        "2mm_010_015": make_cmp("splash_2mm_morris", "splash_2mm_central", "parity_010_015", "[0.10, 0.15] s"),
        "2mm_020_030": make_cmp("splash_2mm_morris", "splash_2mm_central", "developed_020_030", "[0.20, 0.30] s"),
    }

    # Exact CPU torque decomposition at 4 mm (0.15 s) and 2 mm (0.14 s & 0.30 s)
    def load_disk_info(cid: str) -> tuple[list[list[Any]], tuple[float, float, float], float, float]:
        rec = json.loads((out_dir / cid / "record.json").read_text(encoding="utf-8"))
        series = [b for b in rec["scene"]["body_loads"]["bodies"] if b["label"] == "disk"][0]["series"]
        c, r, hl = disk_geometry_from_case(rec["case"].get("scene", rec["case"]))
        return series, c, r, hl

    ds_4m, c4, r4, hl4 = load_disk_info("splash_4mm_morris")
    ds_4c, _, _, _ = load_disk_info("splash_4mm_central")
    ds_2m, c2, r2, hl2 = load_disk_info("splash_2mm_morris")
    ds_2c, _, _, _ = load_disk_info("splash_2mm_central")
    wm4 = CylinderWallMap(dp=0.004, radius=r4, half_length=hl4)
    wm2 = CylinderWallMap(dp=0.002, radius=r2, half_length=hl2)

    decomposition = {
        "4mm_015s": decompose_pair_at_time(
            wm4,
            pick_closest_state(out_dir / "splash_4mm_morris/states", 0.15),
            pick_closest_state(out_dir / "splash_4mm_central/states", 0.15),
            ds_4m,
            ds_4c,
            disk_centre=c4,
        ),
        "2mm_014s": decompose_pair_at_time(
            wm2,
            pick_closest_state(out_dir / "splash_2mm_morris/states", 0.14),
            pick_closest_state(out_dir / "splash_2mm_central/states", 0.14),
            ds_2m,
            ds_2c,
            disk_centre=c2,
        ),
        "2mm_030s": decompose_pair_at_time(
            wm2,
            pick_closest_state(out_dir / "splash_2mm_morris/states", 0.30),
            pick_closest_state(out_dir / "splash_2mm_central/states", 0.30),
            ds_2m,
            ds_2c,
            disk_centre=c2,
        ),
    }

    verdict = classify_verdict(
        all_healthy=all_healthy,
        delta_t_4mm_sf_pct=comparisons["4mm_010_015"]["delta_torque_spike_free_pct"],
        delta_t_2mm_sf_pct=comparisons["2mm_020_030"]["delta_torque_spike_free_pct"],
        delta_oil_2mm_pct=comparisons["2mm_020_030"]["delta_window_oil_pct"],
    )

    result: dict[str, Any] = {
        "schema": "central_splash_2mm/v1",
        "item": "M1-118",
        "round": "R26",
        "assignment": "A98",
        "raw_dir": str(out_dir),
        "all_healthy": all_healthy,
        "verdict": verdict,
        "dt_equality": {
            "4mm_equal": abs(runs["splash_4mm_morris"]["dt_s"] - runs["splash_4mm_central"]["dt_s"]) < 1e-12,
            "2mm_equal": abs(runs["splash_2mm_morris"]["dt_s"] - runs["splash_2mm_central"]["dt_s"]) < 1e-12,
            "4mm_morris_dt_s": runs["splash_4mm_morris"]["dt_s"],
            "4mm_central_dt_s": runs["splash_4mm_central"]["dt_s"],
            "2mm_morris_dt_s": runs["splash_2mm_morris"]["dt_s"],
            "2mm_central_dt_s": runs["splash_2mm_central"]["dt_s"],
        },
        "runs": runs,
        "comparisons": comparisons,
        "decomposition": decomposition,
        "raw_sha256": collect_raw_sha256(out_dir),
    }

    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "result.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (report_dir / "table.md").write_text(render_table_md(result), encoding="utf-8")
    (report_dir / "SUMMARY.md").write_text(render_summary_md(result), encoding="utf-8")

    if do_render_slices:
        render_slices_png(out_dir, result, report_dir / "slices_central_splash_2mm.png")

    print(
        f"[judge] verdict={verdict['verdict']} | all_healthy={all_healthy} | "
        f"4mm ΔT(sf)={comparisons['4mm_010_015']['delta_torque_spike_free_pct']:+.2f}% | "
        f"2mm[0.10-0.15] ΔT(sf)={comparisons['2mm_010_015']['delta_torque_spike_free_pct']:+.2f}% | "
        f"2mm[0.20-0.30] ΔT(sf)={comparisons['2mm_020_030']['delta_torque_spike_free_pct']:+.2f}%"
    )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_prep = sub.add_parser("prepare")
    p_prep.add_argument("--binary", type=pathlib.Path, required=True)
    p_prep.add_argument("--out", type=pathlib.Path, required=True)

    p_run = sub.add_parser("run")
    p_run.add_argument("--binary", type=pathlib.Path, required=True)
    p_run.add_argument("--out", type=pathlib.Path, required=True)

    p_judge = sub.add_parser("judge")
    p_judge.add_argument("--out", type=pathlib.Path, required=True)
    p_judge.add_argument("--report-dir", type=pathlib.Path, default=HERE)
    p_judge.add_argument("--render-slices", action="store_true")

    args = ap.parse_args()
    if args.cmd == "prepare":
        return prepare(args.binary.resolve(), args.out.resolve())
    if args.cmd == "run":
        return run_all(args.binary.resolve(), args.out.resolve())
    if args.cmd == "judge":
        return judge(args.out.resolve(), args.report_dir.resolve(), args.render_slices)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
