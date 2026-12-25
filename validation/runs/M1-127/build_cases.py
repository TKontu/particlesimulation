#!/usr/bin/env python3
"""M1-127 Step 2 offline diagnostic case builder (stdlib only, deterministic).

LLM-built (R26/A143), not expert-reviewed. Builds the 4 compact fast-running
diagnostic small cases from `validation/runs/M1-127/RUNPLAN.md` on the promoted
Decision 0038 default stack (`WcsphParams::default()` plus minimal run-control
fields and optional `--with key=value` candidate opt-in overrides).

Cases:
  1. diag_shear_bl        Compact M1-035 smooth-disk box (2.0/1.5/1.0 mm, R=75 mm, t=10 mm)
  2. diag_wheel_only      Single FZG C-PT wheel in compact 150x171x56 mm box (or 150x171x24 mm narrow 0.5 mm probe)
  3. diag_fzg_2mm_pair    Full FZG C-PT gear pair (baseline 260x171x56 mm or compact 210x175x56 mm)
  4. diag_disk_film_short M1-035 smooth disk + collector (1.0/1.5/2.0 mm, t_end=0.80 s)

Note on `wall_map_pinch_relief` for `diag_disk_film_short`:
  Decision 0038 defaults `wall_map_pinch_relief = true`. Because the M1-035 disk
  is > 20 mm from the collector tank, the multi-body pinch weight `w_pinch` is
  identically 0 on the disk. Keeping the default avoids flag soup; pass
  `--with wall_map_pinch_relief=false` for an explicit A/B against legacy M1-035.

Examples:
  python3 -I validation/runs/M1-127/build_cases.py --case diag_shear_bl --dp-mm 1.0 --out /tmp/shear.json
  python3 -I validation/runs/M1-127/build_cases.py --all-wave1 --out-dir /tmp/wave1 --manifest
  python3 -I validation/runs/M1-127/build_cases.py --case diag_fzg_2mm_pair --op OP-11 --dp-mm 2.0 --housing compact --dry-run --manifest
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import math
import pathlib
import sys
from typing import Any

HERE = pathlib.Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
FZG_BUILD_PATH = REPO_ROOT / "validation/data/fzg_cpt/build_case.py"
M1035_BASE_CASE = REPO_ROOT / "cases/splash_collector/splash_collector.json"
M1035_VERDICT_PATH = REPO_ROOT / "validation/runs/M1-035/verdict.py"

GRAVITY_M_S2 = 9.81
CASE_IDS = (
    "diag_shear_bl",
    "diag_wheel_only",
    "diag_fzg_2mm_pair",
    "diag_disk_film_short",
)
SHEAR_BL_SPACINGS_MM = (2.0, 1.5, 1.0)
WHEEL_ONLY_SPACINGS_MM = (2.0, 1.5, 1.0, 0.5)
FZG_PAIR_SPACINGS_MM = (2.0, 1.5)
DISK_FILM_SPACINGS_MM = (2.0, 1.5, 1.0)
FZG_PAIR_OPS = ("OP-10", "OP-11", "OP-12")
WHEEL_ONLY_OPS = ("OP-11", "OP-12")
HOUSING_VARIANTS = ("baseline", "compact")

# M1-035 fluid & disk parameters
M1035_RHO_KG_M3 = 885.0
M1035_NU_MM2_S = 117.0
M1035_MU_PA_S = round(M1035_RHO_KG_M3 * M1035_NU_MM2_S * 1e-6, 9)  # 0.103545
M1035_OMEGA_RAD_S = 1000.0 * math.pi / 30.0  # 104.71975511965977
M1035_C0_M_S = 100.0
M1035_UP_M = 0.002
M1035_FILL_HEIGHT_M = 0.078
M1035_MAX_PARTICLES = 10_000_000

# Compact Murthy et al. (2025) Sec. 3.1 FZG housing [m]
COMPACT_HOUSING_M = (0.210, 0.175, 0.056)


def _load_module(name: str, path: pathlib.Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load module {name} from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_FZG_MOD: Any = None
_M1035_VERDICT: Any = None


def _fzg_mod() -> Any:
    global _FZG_MOD
    if _FZG_MOD is None:
        _FZG_MOD = _load_module("fzg_cpt_build_case", FZG_BUILD_PATH)
    return _FZG_MOD


def _m1035_verdict() -> Any:
    global _M1035_VERDICT
    if _M1035_VERDICT is None:
        _M1035_VERDICT = _load_module("m1_035_verdict", M1035_VERDICT_PATH)
    return _M1035_VERDICT


def _check_positive_finite(name: str, value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0.0:
        raise ValueError(f"{name} must be finite and > 0 (got {value!r})")
    return float(value)


def _check_nonneg_finite(name: str, value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0.0:
        raise ValueError(f"{name} must be finite and >= 0 (got {value!r})")
    return float(value)


def _check_allowed_spacing(dp_mm: float, allowed: tuple[float, ...], case_id: str) -> float:
    val = _check_positive_finite("dp_mm", dp_mm)
    for a in allowed:
        if abs(val - a) <= 1e-9:
            return float(a)
    raise ValueError(f"{case_id}: unsupported dp_mm={dp_mm!r}; allowed: {allowed}")


def parse_scalar_value(raw: str) -> Any:
    """Parse a `--with key=value` RHS into bool, int, float, None, or str."""
    s = raw.strip()
    low = s.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if low in ("null", "none"):
        return None
    try:
        if not any(ch in s for ch in (".", "e", "E")):
            return int(s)
    except ValueError:
        pass
    try:
        f = float(s)
        if math.isfinite(f):
            return f
    except ValueError:
        pass
    return s


def parse_with_overrides(items: list[str] | None) -> dict[str, Any]:
    """Parse repeatable `--with key=value` CLI arguments."""
    out: dict[str, Any] = {}
    for item in items or []:
        if "=" not in item:
            raise ValueError(f"--with override must be 'key=value' (got {item!r})")
        k, v = item.split("=", 1)
        k = k.strip()
        if not k:
            raise ValueError(f"--with override has empty key (got {item!r})")
        out[k] = parse_scalar_value(v)
    return out


def apply_wcsph_overrides(case_obj: dict[str, Any], overrides: dict[str, Any] | None) -> dict[str, Any]:
    if overrides:
        wcsph = case_obj["scene"]["wcsph"]
        for k, v in overrides.items():
            wcsph[k] = v
    return case_obj


def canonical_json_bytes(obj: dict[str, Any]) -> bytes:
    return (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_diag_shear_bl(
    *,
    dp_mm: float = 1.0,
    end_time_s: float = 0.40,
    ramp_s: float = 0.05,
    sample_every_steps: int = 200,
    wcsph_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build `diag_shear_bl`: compact M1-035 smooth-disk box (R=75 mm, thickness=10 mm).

    Housing is 166 x 166 x 26 mm (8.0 mm clearance on all 6 faces >= 3.0 * 2.0 mm support),
    disk centre [83, 83, 13] mm, fill_height = 36 mm (28 mm immersion = 0.373 R).
    """
    dp = _check_allowed_spacing(dp_mm, SHEAR_BL_SPACINGS_MM, "diag_shear_bl")
    end_t = _check_positive_finite("end_time_s", end_time_s)
    ramp = _check_nonneg_finite("ramp_s", ramp_s)
    if not (isinstance(sample_every_steps, int) and sample_every_steps >= 1):
        raise ValueError(f"sample_every_steps must be int >= 1 (got {sample_every_steps!r})")

    dp_m = round(dp * 1e-3, 9)
    lx, ly, lz = 0.166, 0.166, 0.026
    radius_m = 0.075
    length_m = 0.010
    cx, cy, cz = 0.083, 0.083, 0.013
    fill_height_m = 0.036

    est_cells = int(math.ceil(2.5 * (lx * ly * lz) / (dp_m**3)))
    max_particles = max(500_000, est_cells)

    case_obj: dict[str, Any] = {
        "scene": {
            "housing": {"size_m": [lx, ly, lz]},
            "bodies": [
                {
                    "label": "disk",
                    "shape": {
                        "cylinder": {
                            "centre_m": [cx, cy, cz],
                            "radius_m": radius_m,
                            "length_m": length_m,
                        }
                    },
                    "omega_rad_s": M1035_OMEGA_RAD_S,
                    "ramp_s": ramp,
                }
            ],
            "fill_height_m": fill_height_m,
            "spacing_m": dp_m,
            "density_kg_m3": M1035_RHO_KG_M3,
            "sound_speed_m_s": M1035_C0_M_S,
            "clearance_spacings": 0.5,
            "max_particles": max_particles,
            "sample_every_steps": sample_every_steps,
            "wcsph": {
                "viscosity_pa_s": M1035_MU_PA_S,
                "gravity_m_s2": GRAVITY_M_S2,
                "damping_time_s": 0.0,
                "end_time_s": end_t,
                "max_neighbours": 256,
            },
        }
    }
    return apply_wcsph_overrides(case_obj, wcsph_overrides)


def build_diag_wheel_only(
    *,
    op_id: str = "OP-11",
    dp_mm: float = 1.5,
    narrow_0p5mm: bool = False,
    end_time_s: float = 0.25,
    ramp_s: float = 0.03,
    c0_mult: float = 2.5,
    sample_every_steps: int = 200,
    wcsph_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build `diag_wheel_only`: single FZG C-PT wheel in compact 150x171x56 (or 24) mm box."""
    if op_id not in WHEEL_ONLY_OPS:
        raise ValueError(f"diag_wheel_only: unsupported op_id={op_id!r}; allowed: {WHEEL_ONLY_OPS}")
    dp = _check_allowed_spacing(dp_mm, WHEEL_ONLY_SPACINGS_MM, "diag_wheel_only")
    end_t = _check_positive_finite("end_time_s", end_time_s)
    ramp = _check_nonneg_finite("ramp_s", ramp_s)
    c0m = _check_positive_finite("c0_mult", c0_mult)
    if c0m < 1.0:
        raise ValueError(f"c0_mult must be >= 1.0 (got {c0_mult!r})")
    if not (isinstance(sample_every_steps, int) and sample_every_steps >= 1):
        raise ValueError(f"sample_every_steps must be int >= 1 (got {sample_every_steps!r})")

    fzg = _fzg_mod()
    rig = fzg.load_rig()
    ops = fzg.load_operating_points()
    op = ops[op_id]

    mm = lambda sym: float(rig[sym]["value"]) * 1e-3
    z1 = int(float(rig["z_1"]["value"]))
    z2 = int(float(rig["z_2"]["value"]))
    m_n = mm("m_n")
    alpha_n_deg = float(rig["alpha_n"]["value"])
    x2 = float(rig["x_2"]["value"])
    b2 = mm("b_2")
    da2 = mm("d_a2")
    df2 = mm("d_f2")
    y_axis = mm("y_axis")
    z_oil_rel = mm("z_oil_rel")
    h_oil = round(y_axis - z_oil_rel, 9)

    lx = 0.150
    ly = mm("H_h")  # 0.171
    lz = 0.024 if narrow_0p5mm else mm("W_h")  # 0.024 or 0.056

    dp_m = round(dp * 1e-3, 9)
    support_m = 3.0 * dp_m  # 2 * h_ratio(=1.5) * dp
    z_clear = 0.5 * (lz - b2)
    if z_clear < support_m - 1e-12:
        raise ValueError(
            f"diag_wheel_only: z clearance {z_clear*1e3:.2f} mm < 1 kernel support ({support_m*1e3:.2f} mm) "
            f"for lz={lz*1e3:.1f} mm, dp={dp} mm"
        )

    oil_key = op["oil"].strip().lower()
    rho = float(rig[f"rho_{oil_key}_15"]["value"])
    nu_m2_s = float(rig[f"nu_{oil_key}_40"]["value"]) * 1e-6
    viscosity_pa_s = rho * nu_m2_s

    n1_rpm = float(op["n1_rpm"])
    omega1 = 2.0 * math.pi * n1_rpm / 60.0
    omega2 = -omega1 * (float(z1) / float(z2))

    ra2 = 0.5 * da2
    u_scale = max(abs(omega2) * ra2, math.sqrt(2.0 * GRAVITY_M_S2 * h_oil))
    sound_speed_m_s = math.ceil(10.0 * c0m * u_scale * 100.0) / 100.0

    est_cells = int(math.ceil(2.5 * (lx * ly * lz) / (dp_m**3)))
    max_particles = max(1_000_000, est_cells)

    case_obj: dict[str, Any] = {
        "scene": {
            "housing": {"size_m": [lx, ly, lz]},
            "bodies": [
                {
                    "label": "wheel",
                    "shape": {
                        "involute_gear": {
                            "centre_m": [round(0.5 * lx, 9), y_axis, round(0.5 * lz, 9)],
                            "module_m": m_n,
                            "teeth": z2,
                            "pressure_angle_deg": alpha_n_deg,
                            "profile_shift": x2,
                            "tip_diameter_m": da2,
                            "root_diameter_m": df2,
                            "face_width_m": b2,
                        }
                    },
                    "start_angle_rad": fzg.meshing_wheel_start_angle_rad(z2),
                    "omega_rad_s": omega2,
                    "ramp_s": ramp,
                }
            ],
            "fill_height_m": h_oil,
            "spacing_m": dp_m,
            "density_kg_m3": rho,
            "sound_speed_m_s": sound_speed_m_s,
            "clearance_spacings": 0.5,
            "max_particles": max_particles,
            "sample_every_steps": sample_every_steps,
            "wcsph": {
                "viscosity_pa_s": viscosity_pa_s,
                "gravity_m_s2": GRAVITY_M_S2,
                "damping_time_s": 0.0,
                "end_time_s": end_t,
                "max_neighbours": 256,
            },
        }
    }
    return apply_wcsph_overrides(case_obj, wcsph_overrides)


def build_diag_fzg_2mm_pair(
    *,
    op_id: str = "OP-11",
    dp_mm: float = 2.0,
    housing: str = "baseline",
    end_time_s: float = 0.35,
    ramp_s: float = 0.05,
    c0_mult: float = 2.5,
    sample_every_steps: int = 200,
    wcsph_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build `diag_fzg_2mm_pair` reusing `validation/data/fzg_cpt/build_case.py`.

    Supports `--housing baseline|compact`:
      - baseline: 260 x 171 x 56 mm (Hildebrand 2022, rig.csv)
      - compact:  210 x 175 x 56 mm (Murthy et al. 2025 Sec. 3.1), centering the
        gear-pair outer bounding box horizontally (9.025 mm equal left/right clearance
        > 6.0 mm support at 2.0 mm) while preserving exact a = 91.5 mm and z_oil_rel = 32.2 mm.
    """
    if op_id not in FZG_PAIR_OPS:
        raise ValueError(f"diag_fzg_2mm_pair: unsupported op_id={op_id!r}; allowed: {FZG_PAIR_OPS}")
    dp = _check_allowed_spacing(dp_mm, FZG_PAIR_SPACINGS_MM, "diag_fzg_2mm_pair")
    if housing not in HOUSING_VARIANTS:
        raise ValueError(f"diag_fzg_2mm_pair: unsupported housing={housing!r}; allowed: {HOUSING_VARIANTS}")
    end_t = _check_positive_finite("end_time_s", end_time_s)
    ramp = _check_nonneg_finite("ramp_s", ramp_s)
    c0m = _check_positive_finite("c0_mult", c0_mult)
    if c0m < 1.0:
        raise ValueError(f"c0_mult must be >= 1.0 (got {c0_mult!r})")

    fzg = _fzg_mod()
    case_obj = fzg.build_case(
        op_id,
        dp_mm=dp,
        end_time_s=end_t,
        ramp_s=ramp,
        profile="default",
        c0_mult=c0m,
        sample_every_steps=sample_every_steps,
    )

    if housing == "compact":
        rig = fzg.load_rig()
        mm = lambda sym: float(rig[sym]["value"]) * 1e-3
        a_m = mm("a")
        ra1 = 0.5 * mm("d_a1")
        ra2 = 0.5 * mm("d_a2")
        z_oil_rel = mm("z_oil_rel")

        lx, ly, lz = COMPACT_HOUSING_M
        margin_x = 0.5 * (lx - (ra1 + a_m + ra2))
        x1_c = round(margin_x + ra1, 9)
        x2_c = round(x1_c + a_m, 9)
        y_axis = round(0.5 * ly, 9)
        z_c = round(0.5 * lz, 9)
        h_oil = round(y_axis - z_oil_rel, 9)

        scene = case_obj["scene"]
        scene["housing"]["size_m"] = [lx, ly, lz]
        scene["fill_height_m"] = h_oil
        scene["bodies"][0]["shape"]["involute_gear"]["centre_m"] = [x1_c, y_axis, z_c]
        scene["bodies"][1]["shape"]["involute_gear"]["centre_m"] = [x2_c, y_axis, z_c]
        dp_m = float(scene["spacing_m"])
        scene["max_particles"] = max(1_000_000, int(math.ceil(2.5 * (lx * ly * lz) / (dp_m**3))))

    return apply_wcsph_overrides(case_obj, wcsph_overrides)


def build_diag_disk_film_short(
    *,
    dp_mm: float = 1.0,
    end_time_s: float = 0.80,
    ramp_s: float = 0.10,
    reorder_every: int = 1000,
    sample_every_steps: int = 200,
    wcsph_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build `diag_disk_film_short`: M1-035 base geometry on Decision 0038 default stack.

    Reuses `cases/splash_collector/splash_collector.json` and verifies M1-050/RULES.md
    invariants via `validation/runs/M1-035/verdict.py`. Uses minimal Decision 0038
    `"wcsph"` keys (`end_time_s`, `reorder_every`, `viscosity_pa_s`, `damping_time_s`,
    `max_neighbours`). `wall_map_pinch_relief` remains at its Decision 0038 default (`true`;
    `w_pinch == 0` on the isolated disk) unless overridden via `--with`.
    """
    dp = _check_allowed_spacing(dp_mm, DISK_FILM_SPACINGS_MM, "diag_disk_film_short")
    end_t = _check_positive_finite("end_time_s", end_time_s)
    ramp = _check_nonneg_finite("ramp_s", ramp_s)
    if not (isinstance(reorder_every, int) and reorder_every >= 0):
        raise ValueError(f"reorder_every must be int >= 0 (got {reorder_every!r})")
    if not (isinstance(sample_every_steps, int) and sample_every_steps >= 1):
        raise ValueError(f"sample_every_steps must be int >= 1 (got {sample_every_steps!r})")

    src = copy.deepcopy(json.loads(M1035_BASE_CASE.read_text(encoding="utf-8")))
    scene = src["scene"]
    scene["spacing_m"] = round(dp * 1e-3, 9)
    scene["fill_height_m"] = M1035_FILL_HEIGHT_M
    scene["max_particles"] = M1035_MAX_PARTICLES
    scene["sample_every_steps"] = sample_every_steps

    # Exact M1-035 +2 mm vertical shift (fill_height=78 mm, axis=138.4 mm)
    scene["bodies"][0]["shape"]["cylinder"]["centre_m"][1] = round(
        scene["bodies"][0]["shape"]["cylinder"]["centre_m"][1] + M1035_UP_M, 7
    )
    scene["bodies"][0]["ramp_s"] = ramp
    scene["circulation"]["window"]["centre_m"][1] = round(
        scene["circulation"]["window"]["centre_m"][1] + M1035_UP_M, 7
    )
    scene["circulation"]["return"]["centre_m"][1] = round(
        scene["circulation"]["return"]["centre_m"][1] + M1035_UP_M, 7
    )

    wcsph: dict[str, Any] = {
        "viscosity_pa_s": M1035_MU_PA_S,
        "damping_time_s": 0.0,
        "end_time_s": end_t,
        "max_neighbours": 256,
    }
    if reorder_every > 0:
        wcsph["reorder_every"] = reorder_every
    scene["wcsph"] = wcsph

    # Verify M1-050/RULES.md base geometry invariants when default ramp is used
    verdict = _m1035_verdict()
    if abs(ramp - 0.10) <= 1e-9:
        role_name, _ = verdict.role(scene)
        if role_name != "base":
            raise RuntimeError(f"diag_disk_film_short failed M1-035 base role check: {role_name!r}")

    return apply_wcsph_overrides(src, wcsph_overrides)


def wave1_specs() -> list[dict[str, Any]]:
    """Canonical Wave 1–3 buildable diagnostic matrix (baseline stack)."""
    return [
        {"name": "diag_shear_bl_2mm", "case_id": "diag_shear_bl", "kwargs": {"dp_mm": 2.0}},
        {"name": "diag_shear_bl_1p5mm", "case_id": "diag_shear_bl", "kwargs": {"dp_mm": 1.5}},
        {"name": "diag_shear_bl_1mm", "case_id": "diag_shear_bl", "kwargs": {"dp_mm": 1.0}},
        {"name": "diag_wheel_only_op11_1p5mm", "case_id": "diag_wheel_only", "kwargs": {"op_id": "OP-11", "dp_mm": 1.5}},
        {"name": "diag_wheel_only_op12_1p5mm", "case_id": "diag_wheel_only", "kwargs": {"op_id": "OP-12", "dp_mm": 1.5}},
        {
            "name": "diag_wheel_only_op11_narrow_0p5mm",
            "case_id": "diag_wheel_only",
            "kwargs": {"op_id": "OP-11", "dp_mm": 0.5, "narrow_0p5mm": True},
        },
        {
            "name": "diag_fzg_2mm_pair_op11_2mm_baseline",
            "case_id": "diag_fzg_2mm_pair",
            "kwargs": {"op_id": "OP-11", "dp_mm": 2.0, "housing": "baseline"},
        },
        {
            "name": "diag_fzg_2mm_pair_op11_2mm_compact",
            "case_id": "diag_fzg_2mm_pair",
            "kwargs": {"op_id": "OP-11", "dp_mm": 2.0, "housing": "compact"},
        },
        {
            "name": "diag_fzg_2mm_pair_op11_1p5mm_baseline",
            "case_id": "diag_fzg_2mm_pair",
            "kwargs": {"op_id": "OP-11", "dp_mm": 1.5, "housing": "baseline"},
        },
        {
            "name": "diag_fzg_2mm_pair_op11_1p5mm_compact",
            "case_id": "diag_fzg_2mm_pair",
            "kwargs": {"op_id": "OP-11", "dp_mm": 1.5, "housing": "compact"},
        },
        {"name": "diag_disk_film_short_1mm", "case_id": "diag_disk_film_short", "kwargs": {"dp_mm": 1.0}},
    ]


def build_by_id(case_id: str, **kwargs: Any) -> dict[str, Any]:
    if case_id == "diag_shear_bl":
        return build_diag_shear_bl(**kwargs)
    if case_id == "diag_wheel_only":
        return build_diag_wheel_only(**kwargs)
    if case_id == "diag_fzg_2mm_pair":
        return build_diag_fzg_2mm_pair(**kwargs)
    if case_id == "diag_disk_film_short":
        return build_diag_disk_film_short(**kwargs)
    raise ValueError(f"Unknown case_id {case_id!r}; expected one of {CASE_IDS}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build M1-127 Step 2 diagnostic SceneCase JSON files.")
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--case", choices=CASE_IDS, help="Single diagnostic case ID to build")
    grp.add_argument("--all-wave1", action="store_true", help="Build all canonical Wave 1-3 diagnostic cases")
    ap.add_argument("--dp-mm", type=float, default=None, help="Particle spacing in mm")
    ap.add_argument("--op", default="OP-11", help="Operating point for FZG cases (default: OP-11)")
    ap.add_argument("--housing", choices=HOUSING_VARIANTS, default="baseline", help="Housing variant for diag_fzg_2mm_pair")
    ap.add_argument("--narrow-0p5mm", action="store_true", help="Use narrow 24 mm z-housing for diag_wheel_only")
    ap.add_argument("--end-time-s", type=float, default=None, help="Override simulation end_time_s [s]")
    ap.add_argument("--ramp-s", type=float, default=None, help="Override spin-up ramp_s [s]")
    ap.add_argument("--c0-mult", type=float, default=2.5, help="Sound-speed headroom multiplier for FZG cases (default: 2.5)")
    ap.add_argument("--reorder-every", type=int, default=1000, help="reorder_every for diag_disk_film_short (default: 1000)")
    ap.add_argument(
        "--with",
        dest="with_overrides",
        action="append",
        default=[],
        metavar="KEY=VAL",
        help="Repeatable wcsph override parsed as bool/int/float/null/str",
    )
    ap.add_argument("--out", type=pathlib.Path, default=None, help="Output JSON path (single-case mode)")
    ap.add_argument("--out-dir", type=pathlib.Path, default=None, help="Output directory for generated JSON files")
    ap.add_argument("--dry-run", action="store_true", help="Validate and hash without writing files")
    ap.add_argument("--manifest", action="store_true", help="Emit deterministic JSON manifest with SHA-256 to stdout")
    args = ap.parse_args(argv)

    overrides = parse_with_overrides(args.with_overrides)
    entries: list[dict[str, Any]] = []

    if args.all_wave1:
        if not args.dry_run and args.out_dir is None:
            ap.error("--all-wave1 requires --out-dir unless --dry-run is set")
        if args.out_dir is not None and not args.dry_run:
            args.out_dir.mkdir(parents=True, exist_ok=True)
        for spec in wave1_specs():
            kw = dict(spec["kwargs"])
            kw["wcsph_overrides"] = overrides
            obj = build_by_id(spec["case_id"], **kw)
            raw = canonical_json_bytes(obj)
            fname = f"{spec['name']}.json"
            if not args.dry_run and args.out_dir is not None:
                (args.out_dir / fname).write_bytes(raw)
            entries.append(
                {
                    "name": spec["name"],
                    "case_id": spec["case_id"],
                    "filename": fname,
                    "spacing_mm": round(obj["scene"]["spacing_m"] * 1e3, 6),
                    "housing_mm": [round(v * 1e3, 3) for v in obj["scene"]["housing"]["size_m"]],
                    "end_time_s": obj["scene"]["wcsph"]["end_time_s"],
                    "bytes": len(raw),
                    "sha256": sha256_bytes(raw),
                }
            )
    else:
        kw: dict[str, Any] = {"wcsph_overrides": overrides}
        if args.dp_mm is not None:
            kw["dp_mm"] = args.dp_mm
        if args.end_time_s is not None:
            kw["end_time_s"] = args.end_time_s
        if args.ramp_s is not None:
            kw["ramp_s"] = args.ramp_s
        if args.case == "diag_wheel_only":
            kw["op_id"] = args.op
            kw["narrow_0p5mm"] = args.narrow_0p5mm
            kw["c0_mult"] = args.c0_mult
        elif args.case == "diag_fzg_2mm_pair":
            kw["op_id"] = args.op
            kw["housing"] = args.housing
            kw["c0_mult"] = args.c0_mult
        elif args.case == "diag_disk_film_short":
            kw["reorder_every"] = args.reorder_every

        obj = build_by_id(args.case, **kw)
        raw = canonical_json_bytes(obj)
        fname = f"{args.case}.json"
        if args.out is not None:
            fname = args.out.name
            if not args.dry_run:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_bytes(raw)
        elif args.out_dir is not None:
            if not args.dry_run:
                args.out_dir.mkdir(parents=True, exist_ok=True)
                (args.out_dir / fname).write_bytes(raw)
        elif not args.manifest and not args.dry_run:
            sys.stdout.write(raw.decode("utf-8"))
            return 0

        entries.append(
            {
                "name": args.case,
                "case_id": args.case,
                "filename": fname,
                "spacing_mm": round(obj["scene"]["spacing_m"] * 1e3, 6),
                "housing_mm": [round(v * 1e3, 3) for v in obj["scene"]["housing"]["size_m"]],
                "end_time_s": obj["scene"]["wcsph"]["end_time_s"],
                "bytes": len(raw),
                "sha256": sha256_bytes(raw),
            }
        )

    if args.manifest:
        manifest = {
            "schema_version": "m1-127-step2-cases-v1",
            "dry_run": bool(args.dry_run),
            "wcsph_overrides": overrides,
            "cases": entries,
        }
        sys.stdout.write(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
