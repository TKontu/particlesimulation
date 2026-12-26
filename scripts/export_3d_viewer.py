#!/usr/bin/env python3
"""Export SPH simulation snapshots & exact rigid-body geometry for the interactive 3D browser viewer.

LLM-built (R26/A148), not expert-reviewed. Pure offline CPU tool (stdlib + numpy, zero GPU usage).
Deterministic: identical inputs produce byte-identical binary frames (.f32) and manifest.json,
with zero absolute worktree paths embedded in output JSON.

Binary frame layout (<case_id>/frame_NNN.f32):
  Compact little-endian Float32 array of shape [rendered_particles, 5]:
  [x_mm, y_mm, z_mm, speed_m_s, pressure_kpa]
  where (x_mm, y_mm, z_mm) are centered on the housing center origin_mm = size_mm / 2.

Usage:
  python3 scripts/export_3d_viewer.py \
      --out-dir /work/particlesimulation-data/review/viewer3d \
      --link-dir review/viewer3d_data \
      --max-points 150000
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import pathlib
import struct
import sys
from typing import Any

import numpy as np

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from render_2d_slices import body_angle_rad, gear_polygon_xy_mm  # noqa: E402

DEFAULT_DATA_ROOT = pathlib.Path("/work/particlesimulation-data/validation/runs")
DEFAULT_OUT_DIR = pathlib.Path("/work/particlesimulation-data/review/viewer3d")
DEFAULT_LINK_DIR = pathlib.Path("review/viewer3d_data")
DEFAULT_MAX_POINTS = 150_000
DEDUP_TIME_TOL_S = 1e-4

# Built-in 1.0 mm archived case registry (primary OP-11 first).
CASE_REGISTRY: list[dict[str, Any]] = [
    {
        "id": "op11_1mm",
        "label": "OP-11 1.0 mm (primary)",
        "short_label": "OP-11 1.0 mm",
        "kind": "fzg_cpt",
        "run_rel": "M1-036/stage2b_op11_1mm/op11_1mm",
        "kpi_repo_rel": "validation/runs/M1-036/stage2b_op11_1mm/result.json",
        "kpi_case_key": None,  # top-level "case"
        "description": "FZG C-PT 1.0 mm at v_t = 15.7 m/s (primary validation point, 40 C)",
    },
    {
        "id": "op10_1mm",
        "label": "OP-10 1.0 mm",
        "short_label": "OP-10 1.0 mm",
        "kind": "fzg_cpt",
        "run_rel": "M1-036/stage2b_op10_and_visc/op10_1mm",
        "kpi_repo_rel": "validation/runs/M1-036/stage2b_op10_and_visc/result.json",
        "kpi_case_key": "op10_1mm",
        "description": "FZG C-PT 1.0 mm at v_t = 10.5 m/s (40 C)",
    },
    {
        "id": "op12_1mm",
        "label": "OP-12 1.0 mm",
        "short_label": "OP-12 1.0 mm",
        "kind": "fzg_cpt",
        "run_rel": "M1-036/stage3_op12/op12_1mm",
        "kpi_repo_rel": "validation/runs/M1-036/stage3_op12/result.json",
        "kpi_case_key": "op12_1mm",
        "description": "FZG C-PT 1.0 mm at v_t = 20.0 m/s (40 C)",
    },
    {
        "id": "op03_1mm",
        "label": "OP-03 1.0 mm",
        "short_label": "OP-03 1.0 mm",
        "kind": "fzg_cpt",
        "run_rel": "M1-036/stage1_op03_v3/op03_1mm",
        "kpi_repo_rel": "validation/runs/M1-036/stage1_op03_v3/result.json",
        "kpi_case_key": "op03_1mm",
        "description": "FZG C-PT 1.0 mm at v_t = 2.07 m/s (qualitative oil distribution)",
    },
    {
        "id": "base_1mm",
        "label": "M1-035 base 1.0 mm",
        "short_label": "M1-035 base 1.0 mm",
        "kind": "leprince_disk",
        "run_rel": "M1-035/base_1mm/base_1mm",
        "kpi_repo_rel": "validation/runs/M1-035/base_1mm/summary.json",
        "kpi_case_key": None,
        "description": "Leprince et al. (2012) F047 smooth-disk splash at 1.0 mm (~2.75M particles)",
    },
]


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def is_psstate_file(path: pathlib.Path) -> bool:
    with path.open("rb") as fh:
        return fh.read(8) == b"PSSTATE\0"


def read_psstate_header(path: pathlib.Path) -> dict[str, Any]:
    with path.open("rb") as fh:
        prefix = fh.read(20)
        if len(prefix) < 20 or prefix[:8] != b"PSSTATE\0":
            raise ValueError(f"{path} is not a PSSTATE file")
        fmt, hdr_len = struct.unpack("<IQ", prefix[8:20])
        if fmt != 2:
            raise ValueError(f"{path} is not PSSTATE format 2 (got {fmt})")
        return json.loads(fh.read(hdr_len))


def read_psstate_particles(
    path: pathlib.Path,
    *,
    c0_m_s: float,
    rho0_kg_m3: float,
) -> tuple[float, np.ndarray]:
    """Read PSSTATE format-2 checkpoint -> (time_s, active_fluid[N, 7] of x,y,z,vx,vy,vz,p_pa)."""
    raw = path.read_bytes()
    if len(raw) < 28 or raw[:8] != b"PSSTATE\0":
        raise ValueError(f"{path} is not a valid PSSTATE file")
    fmt, hdr_len = struct.unpack("<IQ", raw[8:20])
    if fmt != 2:
        raise ValueError(f"{path} is not PSSTATE format 2 (got {fmt})")
    header = json.loads(raw[20 : 20 + hdr_len])
    at = 20 + hdr_len

    def read_arr() -> np.ndarray:
        nonlocal at
        if at + 12 > len(raw):
            raise ValueError(f"{path} truncated array header at offset {at}")
        size, count = struct.unpack("<IQ", raw[at : at + 12])
        if size not in (4, 8) or at + 12 + size * count > len(raw) - 8:
            raise ValueError(f"{path} truncated array body at offset {at}")
        arr = np.frombuffer(raw, f"<u{size}", count, at + 12)
        at += 12 + size * count
        return arr

    for _ in range(int(header["host_arrays"])):
        read_arr()
    cols = [read_arr().view("<f8") for _ in range(7)]
    removed = read_arr()
    active = removed == 0
    n_active = int(np.count_nonzero(active))
    out = np.empty((n_active, 7), dtype=np.float64)
    for i in range(6):
        out[:, i] = cols[i][active]
    rho = cols[6][active]
    out[:, 6] = (c0_m_s * c0_m_s) * (rho - rho0_kg_m3)
    return float(header["time_s"]), out


def read_compact_state_header(path: pathlib.Path) -> tuple[int, float]:
    with path.open("rb") as fh:
        buf = fh.read(16)
        if len(buf) < 16:
            raise ValueError(f"{path} is too short for compact state header")
        n, t = np.frombuffer(buf, "<f8", 2)
    return int(n), float(t)


def read_compact_state_particles(path: pathlib.Path) -> tuple[float, np.ndarray]:
    """Read compact state_*.bin -> (time_s, array[N, 7] of x,y,z,vx,vy,vz,p_pa)."""
    raw = path.read_bytes()
    if len(raw) < 16:
        raise ValueError(f"{path} is too short for compact state")
    n, t = np.frombuffer(raw, "<f8", 2)
    n_int = int(n)
    expected_bytes = 16 + n_int * 7 * 4
    if len(raw) < expected_bytes:
        raise ValueError(f"{path} truncated: expected {expected_bytes} B, got {len(raw)} B")
    arr = np.frombuffer(raw, "<f4", count=n_int * 7, offset=16).reshape(n_int, 7)
    return float(t), arr.astype(np.float64, copy=False)


def discover_snapshots(
    run_dir: pathlib.Path,
    *,
    dedup_tol_s: float = DEDUP_TIME_TOL_S,
) -> list[dict[str, Any]]:
    """Discover PSSTATE and state_*.bin files, sort by time_s, and deduplicate within dedup_tol_s.

    When both a PSSTATE checkpoint and a compact state_*.bin exist at the same timestamp
    (within dedup_tol_s), PSSTATE is preferred deterministically.
    """
    candidates: list[dict[str, Any]] = []
    for p in sorted(run_dir.glob("*.bin")):
        if p.stem == "state_999":
            continue
        if is_psstate_file(p):
            hdr = read_psstate_header(p)
            candidates.append(
                {
                    "path": p,
                    "name": p.name,
                    "format": "psstate",
                    "priority": 0,  # prefer PSSTATE over compact state_*.bin on timestamp tie
                    "time_s": float(hdr["time_s"]),
                    "step": int(hdr.get("step", 0)),
                }
            )
        elif p.name.startswith("state_"):
            n, t = read_compact_state_header(p)
            candidates.append(
                {
                    "path": p,
                    "name": p.name,
                    "format": "state_bin",
                    "priority": 1,
                    "time_s": float(t),
                    "step": None,
                    "header_count": int(n),
                }
            )

    if not candidates:
        raise FileNotFoundError(f"No PSSTATE or state_*.bin snapshots found in {run_dir}")

    # Deterministic sort: time_s, then format priority (PSSTATE first), then filename.
    candidates.sort(key=lambda c: (c["time_s"], c["priority"], c["name"]))

    deduped: list[dict[str, Any]] = []
    for cand in candidates:
        if deduped and abs(cand["time_s"] - deduped[-1]["time_s"]) <= dedup_tol_s:
            # Keep the higher-priority (smaller priority number) entry; tie-break by filename.
            prev = deduped[-1]
            if (cand["priority"], cand["name"]) < (prev["priority"], prev["name"]):
                deduped[-1] = cand
        else:
            deduped.append(cand)

    deduped.sort(key=lambda c: (c["time_s"], c["name"]))
    return deduped


def deterministic_subsample_indices(
    total_count: int,
    max_points: int,
    seed_key: str,
) -> np.ndarray:
    """Return deterministic sorted indices of length min(total_count, max_points)."""
    if total_count <= max_points:
        return np.arange(total_count, dtype=np.int64)
    digest = hashlib.sha256(seed_key.encode("utf-8")).digest()
    seed = int.from_bytes(digest[:8], "little")
    rng = np.random.default_rng(seed)
    idx = rng.choice(total_count, size=max_points, replace=False)
    idx.sort()
    return idx


def pack_frame_f32(
    particles: np.ndarray,
    origin_mm: np.ndarray,
    *,
    max_points: int,
    seed_key: str,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Convert raw [N, 7] (m, m/s, Pa) particles to centered Float32 [M, 5] (mm, m/s, kPa) + stats."""
    total_particles = int(particles.shape[0])
    if total_particles == 0:
        raise ValueError(f"Empty particle array for {seed_key}")

    idx = deterministic_subsample_indices(total_particles, max_points, seed_key)
    sub = particles[idx]

    out = np.empty((sub.shape[0], 5), dtype="<f4")
    out[:, 0] = (sub[:, 0] * 1e3 - origin_mm[0]).astype(np.float32)
    out[:, 1] = (sub[:, 1] * 1e3 - origin_mm[1]).astype(np.float32)
    out[:, 2] = (sub[:, 2] * 1e3 - origin_mm[2]).astype(np.float32)
    speed = np.sqrt(sub[:, 3] ** 2 + sub[:, 4] ** 2 + sub[:, 5] ** 2)
    out[:, 3] = speed.astype(np.float32)
    pressure_kpa = sub[:, 6] * 1e-3
    out[:, 4] = pressure_kpa.astype(np.float32)

    if not np.all(np.isfinite(out)):
        raise ValueError(f"Non-finite values detected in packed frame for {seed_key}")

    sp = out[:, 3].astype(np.float64)
    pr = out[:, 4].astype(np.float64)
    stats = {
        "total_particles": total_particles,
        "rendered_particles": int(out.shape[0]),
        "speed_min_m_s": round(float(np.min(sp)), 4),
        "speed_p99_m_s": round(float(np.percentile(sp, 99.0)), 4),
        "speed_max_m_s": round(float(np.max(sp)), 4),
        "pressure_min_kpa": round(float(np.min(pr)), 4),
        "pressure_p02_kpa": round(float(np.percentile(pr, 2.0)), 4),
        "pressure_p98_kpa": round(float(np.percentile(pr, 98.0)), 4),
        "pressure_abs_p98_kpa": round(float(np.percentile(np.abs(pr), 98.0)), 4),
        "pressure_max_kpa": round(float(np.max(pr)), 4),
    }
    return out, stats


def _round_list(vals: list[float] | np.ndarray, ndigits: int = 4) -> list[float]:
    return [round(float(v), ndigits) for v in vals]


def extract_geometry(case: dict[str, Any]) -> dict[str, Any]:
    """Extract centered 3D housing, rigid bodies (including exact gear 2D polygons), and optional window."""
    size_mm = np.asarray(case["housing"]["size_m"], dtype=np.float64) * 1e3
    origin_mm = size_mm * 0.5
    fill_height_mm = float(case.get("fill_height_m", 0.0)) * 1e3

    bodies_out: list[dict[str, Any]] = []
    for body in case.get("bodies", []):
        label = str(body.get("label", "body"))
        shape = body.get("shape", {})
        omega = float(body.get("omega_rad_s") or 0.0)
        ramp_s = float(body.get("ramp_s", 0.0))
        start_angle_rad = float(body.get("start_angle_rad", 0.0))
        rpm = omega * 60.0 / (2.0 * math.pi)

        entry: dict[str, Any] = {
            "label": label,
            "omega_rad_s": round(omega, 6),
            "rpm": round(rpm, 3),
            "ramp_s": round(ramp_s, 6),
            "start_angle_rad": round(start_angle_rad, 6),
        }

        if "involute_gear" in shape or "gear" in shape:
            kind = "involute_gear" if "involute_gear" in shape else "gear"
            g = shape[kind]
            c_mm = np.asarray(g["centre_m"], dtype=np.float64) * 1e3
            verts_abs, (cx_mm, cy_mm), r_tip_mm, r_root_mm = gear_polygon_xy_mm(
                shape, angle_rad=0.0
            )
            local_poly = verts_abs - np.array([cx_mm, cy_mm], dtype=np.float64)
            face_width_mm = float(g["face_width_m"]) * 1e3
            entry.update(
                {
                    "kind": kind,
                    "centre_mm": _round_list(c_mm - origin_mm, 4),
                    "face_width_mm": round(face_width_mm, 4),
                    "teeth": int(g["teeth"]),
                    "tip_radius_mm": round(r_tip_mm, 4),
                    "root_radius_mm": round(r_root_mm, 4),
                    "v_tip_m_s": round(abs(omega) * r_tip_mm * 1e-3, 4),
                    "polygon_xy_mm": [
                        [round(float(px), 4), round(float(py), 4)] for px, py in local_poly
                    ],
                }
            )
            if kind == "involute_gear":
                entry["module_mm"] = round(float(g["module_m"]) * 1e3, 4)
                entry["pressure_angle_deg"] = round(float(g["pressure_angle_deg"]), 4)
                entry["profile_shift"] = round(float(g["profile_shift"]), 4)
        elif "cylinder" in shape:
            cyl = shape["cylinder"]
            c_mm = np.asarray(cyl["centre_m"], dtype=np.float64) * 1e3
            r_mm = float(cyl["radius_m"]) * 1e3
            length_mm = float(cyl["length_m"]) * 1e3
            entry.update(
                {
                    "kind": "cylinder",
                    "centre_mm": _round_list(c_mm - origin_mm, 4),
                    "radius_mm": round(r_mm, 4),
                    "length_mm": round(length_mm, 4),
                    "v_tip_m_s": round(abs(omega) * r_mm * 1e-3, 4),
                }
            )
        elif "box" in shape:
            box = shape["box"]
            c_mm = np.asarray(box["centre_m"], dtype=np.float64) * 1e3
            b_size_mm = np.asarray(box["size_m"], dtype=np.float64) * 1e3
            entry.update(
                {
                    "kind": "box",
                    "centre_mm": _round_list(c_mm - origin_mm, 4),
                    "size_mm": _round_list(b_size_mm, 4),
                }
            )
        else:
            entry["kind"] = "unknown"

        bodies_out.append(entry)

    window_out = None
    circ = case.get("circulation") or {}
    win = circ.get("window")
    if win:
        wc = np.asarray(win["centre_m"], dtype=np.float64) * 1e3
        u = np.asarray(win["axis_u"], dtype=np.float64)
        n = np.asarray(win["normal"], dtype=np.float64)
        v = np.cross(n, u)
        hu, hv = [float(x) * 1e3 for x in win["half_extents_m"]]
        corners = np.array(
            [
                wc + su * hu * u + sv * hv * v - origin_mm
                for su in (-1.0, 1.0)
                for sv in (-1.0, 1.0)
            ]
        )
        window_out = {
            "body": win.get("body"),
            "centre_mm": _round_list(wc - origin_mm, 4),
            "normal": _round_list(n, 4),
            "axis_u": _round_list(u, 4),
            "axis_v": _round_list(v, 4),
            "half_extents_mm": [round(hu, 4), round(hv, 4)],
            "min_mm": _round_list(corners.min(axis=0), 4),
            "max_mm": _round_list(corners.max(axis=0), 4),
        }

    return {
        "housing": {
            "size_mm": _round_list(size_mm, 4),
            "origin_mm": _round_list(origin_mm, 4),
            "fill_height_mm": round(fill_height_mm, 4),
            "fill_height_y_mm": round(fill_height_mm - float(origin_mm[1]), 4),
        },
        "bodies": bodies_out,
        "window": window_out,
    }


def _extract_disk_steady_torque(
    record: dict[str, Any],
    window_s: list[float],
) -> tuple[float | None, float | None]:
    """Compute mean and SD of disk torque [N m] over steady window_s from record.json body_loads."""
    bl = record.get("scene", {}).get("body_loads") or {}
    t0, t1 = float(window_s[0]), float(window_s[1])
    for b in bl.get("bodies", []):
        if b.get("label") == "disk":
            vals = [
                float(row[2])
                for row in b.get("series", [])
                if t0 <= float(row[0]) <= t1
            ]
            if vals:
                arr = np.asarray(vals, dtype=np.float64)
                return round(float(np.mean(arr)), 5), round(float(np.std(arr)), 5)
    return None, None


def extract_kpis(
    spec: dict[str, Any],
    repo_root: pathlib.Path,
    record: dict[str, Any],
) -> dict[str, Any]:
    """Dynamically read exact KPIs, health status, and reference basis from tracked result/summary JSON."""
    kpi_rel = spec["kpi_repo_rel"]
    kpi_path = repo_root / kpi_rel
    if not kpi_path.exists():
        raise FileNotFoundError(f"Missing KPI file {kpi_path}")
    raw = json.loads(kpi_path.read_text(encoding="utf-8"))

    if spec["kind"] == "fzg_cpt":
        case_obj = raw["cases"][spec["kpi_case_key"]] if spec["kpi_case_key"] else raw["case"]
        an = case_obj["analysis"]
        fig7 = an["fig7"]
        health = an["health"]
        checks = health["checks"]
        checks_passed = sum(1 for v in checks.values() if v)
        checks_total = len(checks)
        pw = an["power_w"]
        tq = an["torque_nm"]
        perf = an["performance"]
        guard = health["guard"]

        return {
            "kind": "fzg_cpt",
            "op_id": an["op_id"],
            "dp_mm": float(case_obj["dp_mm"]),
            "end_time_s": float(case_obj["end_time_s"]),
            "steady_window_s": [float(x) for x in an["steady_window_s"]],
            "p_pinion_w": round(float(pw["pinion"]), 3),
            "p_wheel_w": round(float(pw["wheel"]), 3),
            "p_total_w": round(float(pw["total"]), 3),
            "pinion_share_pct": round(float(pw["pinion_share"]) * 100.0, 2),
            "torque_pinion_nm": round(float(tq["pinion"]["mean"]), 5),
            "torque_pinion_sd_nm": round(float(tq["pinion"]["sd"]), 5),
            "torque_wheel_nm": round(float(tq["wheel"]["mean"]), 5),
            "torque_wheel_sd_nm": round(float(tq["wheel"]["sd"]), 5),
            "liu_measured_w": None if fig7["measured_w"] is None else round(float(fig7["measured_w"]), 2),
            "liu_measured_sd_w": None if fig7["measured_sd_w"] is None else round(float(fig7["measured_sd_w"]), 2),
            "liu_cfd_w": None if fig7["cfd_total_w"] is None else round(float(fig7["cfd_total_w"]), 2),
            "liu_z_score": None if fig7["z_score"] is None else round(float(fig7["z_score"]), 3),
            "liu_band_status": str(fig7["band_status"]),
            "health_checks_passed": checks_passed,
            "health_checks_total": checks_total,
            "health_pass": bool(health["health_pass"]),
            "housing_inside_end": int(health["housing_inside_end"]),
            "runaway_count": int(health["runaway_count"]),
            "guard_impulse_ratio_upper": round(float(guard["impulse_ratio_upper"]), 5),
            "guard_ever_put_back_pct": round(float(guard["ever_put_back_share"]) * 100.0, 3),
            "gpu_h_per_s": round(float(perf["gpu_h_per_s"]), 4),
            "peak_vram_mib": round(float(perf["peak_vram_mib"]), 1),
            "verdict": str(an["verdict"]),
            "source_record": kpi_rel,
            "basis": (
                f"LLM-built, not expert-reviewed; {an['op_id']} 1.0 mm steady "
                f"[{an['steady_window_s'][0]:.1f}, {an['steady_window_s'][1]:.1f}] s "
                f"vs Liu et al. (2018) Fig. 7"
            ),
        }

    if spec["kind"] == "leprince_disk":
        run_1mm = None
        for r in raw["runs"]:
            if abs(float(r["spacing_mm"]) - 1.0) < 1e-6:
                run_1mm = r
                break
        if run_1mm is None:
            raise ValueError(f"Could not find 1.0 mm run entry in {kpi_path}")
        ref = raw["reference"]
        window_s = [float(x) for x in run_1mm["window_s"]]
        torque_mean, torque_sd = _extract_disk_steady_torque(record, window_s)
        omega_disk = 0.0
        for b in record["case"].get("bodies", []):
            if b.get("label") == "disk":
                omega_disk = float(b.get("omega_rad_s") or 0.0)
        power_disk_w = (
            None if torque_mean is None else round(abs(torque_mean * omega_disk), 3)
        )
        seen = run_1mm["seen"]
        guard = run_1mm["wall_map_guard"]
        perf = run_1mm["performance"]
        return {
            "kind": "leprince_disk",
            "op_id": "F047",
            "dp_mm": float(run_1mm["spacing_mm"]),
            "end_time_s": float(seen["end_s"]),
            "steady_window_s": window_s,
            "q_ml_s": round(float(run_1mm["Q_mL_s"]), 3),
            "q_measured_ml_s": round(float(ref["measured_mL_s"]), 2),
            "q_u_exp_ml_s": round(float(ref["U_exp_mL_s"]), 2),
            "q_u_stat_ml_s": round(float(run_1mm["U_stat_mL_s"]), 3),
            "q_error_ml_s": round(float(run_1mm["E_mL_s"]), 3),
            "q_over_measured_pct": round(float(run_1mm["Q_over_measured_pct"]), 2),
            "torque_disk_nm": torque_mean,
            "torque_disk_sd_nm": torque_sd,
            "power_disk_w": power_disk_w,
            "housing_inside_end": int(seen["inside_housing_walls_at_end"]["inside"]),
            "excluded_particles": int(seen["excluded_particles"]),
            "guard_ever_put_back_pct": round(float(guard["ever_put_back_pct_of_initial"]), 3),
            "guard_net_impulse_pct_mgt": round(float(guard["net_impulse_pct_of_mgt"]), 5),
            "gpu_h_per_s": round(float(perf["gpu_h_per_s"]), 4),
            "peak_vram_mib": round(float(perf["peak_device_memory_mib"]), 1),
            "verdict": str(raw["verdict"]),
            "source_record": kpi_rel,
            "basis": (
                f"LLM-built, not expert-reviewed; M1-035 base 1.0 mm steady "
                f"[{window_s[0]:.1f}, {window_s[1]:.1f}] s vs Leprince et al. (2012) F047"
            ),
        }

    raise ValueError(f"Unsupported case kind: {spec['kind']!r}")


def export_case(
    spec: dict[str, Any],
    *,
    run_dir: pathlib.Path,
    out_dir: pathlib.Path,
    repo_root: pathlib.Path,
    max_points: int = DEFAULT_MAX_POINTS,
) -> dict[str, Any]:
    """Export one simulation case's geometry, KPIs, and binary frames into out_dir/<case_id>/."""
    rec_path = run_dir / "record.json"
    if not rec_path.exists():
        raise FileNotFoundError(f"Missing record.json in {run_dir}")
    record = json.loads(rec_path.read_text(encoding="utf-8"))
    case = record["case"]

    c0_m_s = float(case["sound_speed_m_s"])
    rho0_kg_m3 = float(case["density_kg_m3"])
    geom = extract_geometry(case)
    origin_mm = np.asarray(geom["housing"]["origin_mm"], dtype=np.float64)
    kpis = extract_kpis(spec, repo_root, record)

    snapshots = discover_snapshots(run_dir)
    case_out = out_dir / spec["id"]
    case_out.mkdir(parents=True, exist_ok=True)

    frames_meta: list[dict[str, Any]] = []
    speed_p99s: list[float] = []
    speed_maxs: list[float] = []
    p_p02s: list[float] = []
    p_p98s: list[float] = []
    p_abs_p98s: list[float] = []

    for idx, snap in enumerate(snapshots):
        snap_path: pathlib.Path = snap["path"]
        if snap["format"] == "psstate":
            t_s, particles = read_psstate_particles(
                snap_path, c0_m_s=c0_m_s, rho0_kg_m3=rho0_kg_m3
            )
        else:
            t_s, particles = read_compact_state_particles(snap_path)

        seed_key = f"{spec['id']}:{idx}:{snap['name']}"
        packed, stats = pack_frame_f32(
            particles, origin_mm, max_points=max_points, seed_key=seed_key
        )

        frame_name = f"frame_{idx:03d}.f32"
        frame_path = case_out / frame_name
        frame_bytes = packed.tobytes()
        frame_path.write_bytes(frame_bytes)

        angles_rad = {
            str(b.get("label", "body")): round(body_angle_rad(b, t_s), 6)
            for b in case.get("bodies", [])
        }

        frames_meta.append(
            {
                "index": idx,
                "time_s": round(t_s, 6),
                "source_file": snap["name"],
                "source_format": snap["format"],
                "file": f"{spec['id']}/{frame_name}",
                "bytes": len(frame_bytes),
                "sha256": hashlib.sha256(frame_bytes).hexdigest(),
                "angles_rad": angles_rad,
                **stats,
            }
        )

        speed_p99s.append(stats["speed_p99_m_s"])
        speed_maxs.append(stats["speed_max_m_s"])
        p_p02s.append(stats["pressure_p02_kpa"])
        p_p98s.append(stats["pressure_p98_kpa"])
        p_abs_p98s.append(stats["pressure_abs_p98_kpa"])

    color_bounds = {
        "speed_min_m_s": 0.0,
        "speed_p99_m_s": round(float(np.median(speed_p99s)), 4),
        "speed_max_p99_m_s": round(float(np.max(speed_p99s)), 4),
        "speed_max_m_s": round(float(np.max(speed_maxs)), 4),
        "pressure_p02_kpa": round(float(np.min(p_p02s)), 4),
        "pressure_p98_kpa": round(float(np.max(p_p98s)), 4),
        "pressure_abs_p98_kpa": round(float(np.max(p_abs_p98s)), 4),
    }

    return {
        "id": spec["id"],
        "label": spec["label"],
        "short_label": spec["short_label"],
        "kind": spec["kind"],
        "description": spec["description"],
        "spacing_mm": round(float(case["spacing_m"]) * 1e3, 4),
        "density_kg_m3": round(rho0_kg_m3, 3),
        "sound_speed_m_s": round(c0_m_s, 3),
        "max_points": int(max_points),
        "geometry": geom,
        "kpis": kpis,
        "color_bounds": color_bounds,
        "frames": frames_meta,
    }


def ensure_symlink(link_path: pathlib.Path, target_dir: pathlib.Path) -> pathlib.Path:
    """Create or refresh link_path pointing to target_dir (relative when under /work/particlesimulation-data)."""
    link_path.parent.mkdir(parents=True, exist_ok=True)
    target_resolved = target_dir.resolve()
    link_parent_resolved = link_path.parent.resolve()

    data_prefix = pathlib.Path("/work/particlesimulation-data")
    try:
        target_resolved.relative_to(data_prefix)
        link_target = pathlib.Path(os.path.relpath(target_resolved, link_parent_resolved))
    except ValueError:
        link_target = target_resolved

    if link_path.is_symlink() or link_path.exists():
        if link_path.is_symlink():
            link_path.unlink()
        else:
            raise FileExistsError(f"Refusing to overwrite non-symlink path: {link_path}")
    link_path.symlink_to(link_target)
    return link_target


def export_all(
    *,
    out_dir: pathlib.Path = DEFAULT_OUT_DIR,
    link_dir: pathlib.Path | None = DEFAULT_LINK_DIR,
    data_root: pathlib.Path = DEFAULT_DATA_ROOT,
    repo_root: pathlib.Path = REPO_ROOT,
    max_points: int = DEFAULT_MAX_POINTS,
    case_ids: list[str] | None = None,
    specs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Export selected cases and write manifest.json to out_dir."""
    out_dir.mkdir(parents=True, exist_ok=True)
    registry = list(CASE_REGISTRY if specs is None else specs)
    if case_ids:
        wanted = set(case_ids)
        registry = [s for s in registry if s["id"] in wanted]
        missing = wanted - {s["id"] for s in registry}
        if missing:
            raise ValueError(f"Unknown case ids: {sorted(missing)}")

    cases_out: list[dict[str, Any]] = []
    for spec in registry:
        run_dir = pathlib.Path(spec["run_dir"]) if "run_dir" in spec else (data_root / spec["run_rel"])
        cases_out.append(
            export_case(
                spec,
                run_dir=run_dir,
                out_dir=out_dir,
                repo_root=repo_root,
                max_points=max_points,
            )
        )

    manifest: dict[str, Any] = {
        "schema_version": 1,
        "authorship": "LLM-built (R26/A148), not expert-reviewed",
        "frame_layout": {
            "dtype": "float32_le",
            "stride": 5,
            "fields": ["x_mm", "y_mm", "z_mm", "speed_m_s", "pressure_kpa"],
            "coordinates": "centered_on_housing_origin_mm",
        },
        "default_case": cases_out[0]["id"] if cases_out else None,
        "cases": cases_out,
    }

    manifest_path = out_dir / "manifest.json"
    manifest_text = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    manifest_path.write_text(manifest_text, encoding="utf-8")

    if link_dir is not None:
        link_abs = link_dir if link_dir.is_absolute() else (repo_root / link_dir)
        ensure_symlink(link_abs, out_dir)

    return manifest


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out-dir", type=pathlib.Path, default=DEFAULT_OUT_DIR)
    p.add_argument(
        "--link-dir",
        type=pathlib.Path,
        default=DEFAULT_LINK_DIR,
        help="Symlink path inside repo pointing to --out-dir (pass '' to skip)",
    )
    p.add_argument("--data-root", type=pathlib.Path, default=DEFAULT_DATA_ROOT)
    p.add_argument("--repo-root", type=pathlib.Path, default=REPO_ROOT)
    p.add_argument("--max-points", type=int, default=DEFAULT_MAX_POINTS)
    p.add_argument(
        "--cases",
        type=str,
        default="",
        help="Optional comma-separated subset of case IDs to export",
    )
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    link_dir = None if str(args.link_dir) == "" else args.link_dir
    case_ids = [c.strip() for c in args.cases.split(",") if c.strip()] or None
    manifest = export_all(
        out_dir=args.out_dir,
        link_dir=link_dir,
        data_root=args.data_root,
        repo_root=args.repo_root,
        max_points=args.max_points,
        case_ids=case_ids,
    )
    total_frames = sum(len(c["frames"]) for c in manifest["cases"])
    print(
        f"Exported {len(manifest['cases'])} cases, {total_frames} frames -> {args.out_dir / 'manifest.json'}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
