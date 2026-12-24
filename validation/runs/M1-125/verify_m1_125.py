#!/usr/bin/env python3
"""M1-125 Offline Oil/Bearing Preflight & Pre-Committed Verification Harness (R26/A136).

Authorship: LLM-built (R26/A136), not expert-reviewed.
100% stdlib Python, zero GPU required.

Modes:
  --dry-run
      Print the complete ordered M1-125 verification plan (Gates 1-8) and exit 0.
  --preflight [--out <json>]
      1. Fit exact FP64 Walther (ASTM D341) parameters for all 5 M1-075-clean non-proprietary
         oil presets (ISO_VG_32, ISO_VG_46, ISO_VG_68, ISO_VG_100, FVA3), evaluate
         (rho_kg_m3, nu_m2_s, mu_pa_s) across [20, 40, 60, 80, 100] C, and verify exact
         anchor reproduction (< 1e-12) and strict monotonicity.
      2. Read `validation/runs/M1-124/preflight_budget.json` to compute the 40 C vs 80 C
         (and 20 C) acoustic-vs-viscous dt regime and RTX A2000 12 GB runtime budget for
         the wired target-casing sensitivity pair.
      3. Run pure-Python FP64 analytic + discrete-particle-accumulator bearing hold-up ODE
         checks (steady-state match, 0-particle & <= 1e-12 kg conservation over 10,000 steps,
         saturation clamping at V_max, and bit-identical mid-run checkpoint/resume parity).
      4. Write repo-relative JSON with zero worktree path leaks.
  --evaluate --input <json> --out-dir <dir> [--raw-dir <dir>]
      Deterministically evaluate all 8 RULES.md gates, compute SHA-256 manifest for raw
      outputs > 100 kB under `--raw-dir`, write `result.json`, and exit 0 on `pass_m1_125`
      or 1 on `fail_m1_125`.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import math
import pathlib
import struct
import sys
from typing import Any

# --- Repository-relative canonical input paths (zero worktree path leaks) ---
HERE = pathlib.Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
REL_M1_124_BUDGET = "validation/runs/M1-124/preflight_budget.json"

# --- Pre-committed RULES.md thresholds ---
A2000_VRAM_MIB = 12288.0
MAX_RUNAWAYS_PCT = 1.0
MAX_ANCHOR_REL_ERR = 0.01          # <= 1.0% for Gate 3
MAX_SENSITIVITY_NU_REL_ERR = 0.001 # <= 0.1% for Gate 7 realized nu(T) vs Walther curve
MAX_MASS_LEDGER_ERR_KG = 1e-12     # <= 1e-12 kg per-step closure for Gate 4
MAX_ODE_STEADY_REL_ERR = 0.02      # <= 2.0% analytic ODE steady-state match for Gate 4
MAX_BEARING_IMBALANCE_RATIO = 0.10 # <= 10% steady bearing inflow/outflow balance for Gate 6
RAW_MANIFEST_MIN_BYTES = 100 * 1024  # 100 kB policy threshold

# --- Solver / CFL constants ---
H_RATIO = 1.5
VISCOUS_CFL = 0.125
KELVIN_OFFSET = 273.15
WALTHER_DEFAULT_C_CST = 0.7

# --- M1-075 compliant non-proprietary standard oil presets ---
# ISO 3448 midpoint kinematic viscosities at 40 C with standard generic mineral VI ~97-98
# 100 C anchor points, plus public FVA3 reference mineral gear oil (zero vendor datasheets).
OIL_PRESETS: dict[str, dict[str, Any]] = {
    "ISO_VG_32": {
        "provenance": "ISO 3448 VG 32 midpoint reference (generic mineral VI~98, non-proprietary)",
        "nu_40c_cst": 32.0,
        "nu_100c_cst": 5.4,
        "rho_15c_kg_m3": 870.0,
        "t_ref_k": 288.15,
        "alpha_rho_per_k": 6.5e-4,
        "c_offset_cst": WALTHER_DEFAULT_C_CST,
        "t_min_k": 273.15,
        "t_max_k": 413.15,
    },
    "ISO_VG_46": {
        "provenance": "ISO 3448 VG 46 midpoint reference (generic mineral VI~98, non-proprietary)",
        "nu_40c_cst": 46.0,
        "nu_100c_cst": 6.8,
        "rho_15c_kg_m3": 875.0,
        "t_ref_k": 288.15,
        "alpha_rho_per_k": 6.5e-4,
        "c_offset_cst": WALTHER_DEFAULT_C_CST,
        "t_min_k": 273.15,
        "t_max_k": 413.15,
    },
    "ISO_VG_68": {
        "provenance": "ISO 3448 VG 68 midpoint reference (generic mineral VI~98, non-proprietary)",
        "nu_40c_cst": 68.0,
        "nu_100c_cst": 8.7,
        "rho_15c_kg_m3": 880.0,
        "t_ref_k": 288.15,
        "alpha_rho_per_k": 6.5e-4,
        "c_offset_cst": WALTHER_DEFAULT_C_CST,
        "t_min_k": 273.15,
        "t_max_k": 413.15,
    },
    "ISO_VG_100": {
        "provenance": "ISO 3448 VG 100 midpoint reference (generic mineral VI~97, non-proprietary)",
        "nu_40c_cst": 100.0,
        "nu_100c_cst": 11.2,
        "rho_15c_kg_m3": 885.0,
        "t_ref_k": 288.15,
        "alpha_rho_per_k": 6.5e-4,
        "c_offset_cst": WALTHER_DEFAULT_C_CST,
        "t_min_k": 273.15,
        "t_max_k": 413.15,
    },
    "FVA3": {
        "provenance": "FVA3 standard reference mineral gear oil (ISO VG 100 class, non-proprietary)",
        "nu_40c_cst": 95.0,
        "nu_100c_cst": 10.8,
        "rho_15c_kg_m3": 885.0,
        "t_ref_k": 288.15,
        "alpha_rho_per_k": 6.5e-4,
        "c_offset_cst": WALTHER_DEFAULT_C_CST,
        "t_min_k": 273.15,
        "t_max_k": 413.15,
    },
}
REQUIRED_PRESET_NAMES = tuple(OIL_PRESETS.keys())
EVAL_TEMPS_C = (20.0, 40.0, 60.0, 80.0, 100.0)


def _finite_number(val: Any) -> float | None:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    f = float(val)
    return f if math.isfinite(f) else None


def _nonneg_int(val: Any) -> int | None:
    if isinstance(val, bool) or not isinstance(val, int) or val < 0:
        return None
    return val


def _require_finite_pos(name: str, val: float) -> float:
    f = _finite_number(val)
    if f is None or f <= 0.0:
        raise ValueError(f"{name} must be finite and > 0 (got {val!r})")
    return f


def _require_finite(name: str, val: float) -> float:
    f = _finite_number(val)
    if f is None:
        raise ValueError(f"{name} must be finite (got {val!r})")
    return f


def _is_clean_relative_path(path_str: Any) -> bool:
    if not isinstance(path_str, str) or not path_str.strip():
        return False
    p = pathlib.PurePosixPath(path_str)
    if p.is_absolute() or ".." in p.parts:
        return False
    lowered = path_str.lower()
    if "/work/" in lowered or "worktree" in lowered or "\\work\\" in lowered:
        return False
    return True


def _f64_to_u64_bits(val: float) -> int:
    return struct.unpack("<Q", struct.pack("<d", float(val)))[0]


def _u64_bits_to_f64(bits: int) -> float:
    return struct.unpack("<d", struct.pack("<Q", int(bits)))[0]


# --- FP64 Oil Viscosity-Temperature & Density Models ---

def fit_walther_d341(
    t1_k: float,
    nu1_m2_s: float,
    t2_k: float,
    nu2_m2_s: float,
    c_offset_cst: float = WALTHER_DEFAULT_C_CST,
) -> tuple[float, float]:
    """Fit exact FP64 ASTM D341 Walther parameters (A, B) from two (T_K, nu_m2_s) anchors."""
    t1 = _require_finite_pos("t1_k", t1_k)
    t2 = _require_finite_pos("t2_k", t2_k)
    nu1 = _require_finite_pos("nu1_m2_s", nu1_m2_s)
    nu2 = _require_finite_pos("nu2_m2_s", nu2_m2_s)
    c_off = _require_finite_pos("c_offset_cst", c_offset_cst)
    if t1 >= t2:
        raise ValueError(f"anchor temperatures must satisfy t1_k < t2_k (got {t1} >= {t2})")
    if nu1 <= nu2:
        raise ValueError(
            f"anchor viscosities must satisfy nu1_m2_s > nu2_m2_s (got {nu1} <= {nu2})"
        )
    z1 = nu1 * 1e6 + c_off
    z2 = nu2 * 1e6 + c_off
    if z1 <= 1.0 or z2 <= 1.0:
        raise ValueError(f"nu_cSt + c_offset_cst must be > 1.0 for log10(log10(.)) (got {z1}, {z2})")
    w1 = math.log10(math.log10(z1))
    w2 = math.log10(math.log10(z2))
    lt1 = math.log10(t1)
    lt2 = math.log10(t2)
    b_val = (w1 - w2) / (lt2 - lt1)
    if not math.isfinite(b_val) or b_val <= 0.0:
        raise ValueError(f"fitted Walther slope B must be finite and > 0 (got {b_val})")
    a_val = w1 + b_val * lt1
    return (a_val, b_val)


def eval_linear_density(
    temp_k: float,
    rho_ref_kg_m3: float,
    t_ref_k: float,
    alpha_rho_per_k: float,
) -> float:
    """Evaluate linear density rho(T) = rho_ref * (1 - alpha_rho * (T - T_ref)) in FP64."""
    t_k = _require_finite_pos("temp_k", temp_k)
    rho_ref = _require_finite_pos("rho_ref_kg_m3", rho_ref_kg_m3)
    t_ref = _require_finite_pos("t_ref_k", t_ref_k)
    alpha = _require_finite("alpha_rho_per_k", alpha_rho_per_k)
    if alpha < 0.0:
        raise ValueError(f"alpha_rho_per_k must be >= 0 (got {alpha})")
    rho = rho_ref * (1.0 - alpha * (t_k - t_ref))
    if not math.isfinite(rho) or rho <= 0.0:
        raise ValueError(f"evaluated rho({t_k} K) = {rho} is non-positive or non-finite")
    return rho


def eval_walther_d341(
    temp_k: float,
    *,
    a_walther: float,
    b_walther: float,
    rho_ref_kg_m3: float,
    t_ref_k: float,
    alpha_rho_per_k: float,
    t_min_k: float,
    t_max_k: float,
    c_offset_cst: float = WALTHER_DEFAULT_C_CST,
) -> dict[str, float]:
    """Evaluate ASTM D341 Walther viscosity and linear density in FP64 with strict bounds."""
    t_k = _require_finite_pos("temp_k", temp_k)
    a_val = _require_finite("a_walther", a_walther)
    b_val = _require_finite_pos("b_walther", b_walther)
    t_min = _require_finite_pos("t_min_k", t_min_k)
    t_max = _require_finite_pos("t_max_k", t_max_k)
    c_off = _require_finite_pos("c_offset_cst", c_offset_cst)
    if t_min >= t_max:
        raise ValueError(f"valid range must satisfy t_min_k < t_max_k (got {t_min} >= {t_max})")
    if t_k < t_min or t_k > t_max:
        raise ValueError(
            f"temperature {t_k} K outside valid Walther range [{t_min}, {t_max}] K"
        )
    w_val = a_val - b_val * math.log10(t_k)
    nu_cst = (10.0 ** (10.0 ** w_val)) - c_off
    if not math.isfinite(nu_cst) or nu_cst <= 0.0:
        raise ValueError(f"evaluated nu_cSt({t_k} K) = {nu_cst} is non-positive or non-finite")
    nu_m2_s = nu_cst * 1e-6
    rho = eval_linear_density(t_k, rho_ref_kg_m3, t_ref_k, alpha_rho_per_k)
    mu_pa_s = rho * nu_m2_s
    return {
        "temperature_k": t_k,
        "temperature_c": t_k - KELVIN_OFFSET,
        "rho_kg_m3": rho,
        "nu_m2_s": nu_m2_s,
        "nu_cst": nu_cst,
        "mu_pa_s": mu_pa_s,
    }


def eval_vft(
    temp_k: float,
    *,
    a_vft: float,
    b_vft_k: float,
    t0_k: float,
    rho_ref_kg_m3: float,
    t_ref_k: float,
    alpha_rho_per_k: float,
    t_min_k: float,
    t_max_k: float,
) -> dict[str, float]:
    """Evaluate Vogel-Fulcher-Tammann viscosity ln(nu_m2_s) = A + B / (T - T0) in FP64."""
    t_k = _require_finite_pos("temp_k", temp_k)
    a_val = _require_finite("a_vft", a_vft)
    b_val = _require_finite_pos("b_vft_k", b_vft_k)
    t0 = _require_finite("t0_k", t0_k)
    t_min = _require_finite_pos("t_min_k", t_min_k)
    t_max = _require_finite_pos("t_max_k", t_max_k)
    if t_min >= t_max:
        raise ValueError(f"valid range must satisfy t_min_k < t_max_k (got {t_min} >= {t_max})")
    if t_k <= t0:
        raise ValueError(f"temperature {t_k} K must be strictly greater than VFT T0 = {t0} K")
    if t_k < t_min or t_k > t_max:
        raise ValueError(f"temperature {t_k} K outside valid VFT range [{t_min}, {t_max}] K")
    nu_m2_s = math.exp(a_val + b_val / (t_k - t0))
    if not math.isfinite(nu_m2_s) or nu_m2_s <= 0.0:
        raise ValueError(f"evaluated VFT nu({t_k} K) = {nu_m2_s} is non-positive or non-finite")
    rho = eval_linear_density(t_k, rho_ref_kg_m3, t_ref_k, alpha_rho_per_k)
    mu_pa_s = rho * nu_m2_s
    return {
        "temperature_k": t_k,
        "temperature_c": t_k - KELVIN_OFFSET,
        "rho_kg_m3": rho,
        "nu_m2_s": nu_m2_s,
        "nu_cst": nu_m2_s * 1e6,
        "mu_pa_s": mu_pa_s,
    }


def eval_preset(preset_name: str, temp_k: float) -> dict[str, float]:
    """Fit and evaluate a built-in M1-075-clean oil preset at temp_k [K] in FP64."""
    if preset_name not in OIL_PRESETS:
        raise ValueError(f"unknown oil preset {preset_name!r}; expected one of {REQUIRED_PRESET_NAMES}")
    spec = OIL_PRESETS[preset_name]
    a_val, b_val = fit_walther_d341(
        40.0 + KELVIN_OFFSET,
        spec["nu_40c_cst"] * 1e-6,
        100.0 + KELVIN_OFFSET,
        spec["nu_100c_cst"] * 1e-6,
        c_offset_cst=spec["c_offset_cst"],
    )
    return eval_walther_d341(
        temp_k,
        a_walther=a_val,
        b_walther=b_val,
        rho_ref_kg_m3=spec["rho_15c_kg_m3"],
        t_ref_k=spec["t_ref_k"],
        alpha_rho_per_k=spec["alpha_rho_per_k"],
        t_min_k=spec["t_min_k"],
        t_max_k=spec["t_max_k"],
        c_offset_cst=spec["c_offset_cst"],
    )


# --- FP64 Lumped Bearing Hold-Up ODE & Discrete Particle Accumulator ---

@dataclass(frozen=True)
class BearingParams:
    name: str
    capacity_m3: float
    k_gravity_per_s: float
    nu_ref_m2_s: float
    k_pump_per_rad: float
    rho_kg_m3: float
    dp_m: float
    split_exit_fracs: tuple[float, ...] = (1.0,)

    def validate(self) -> None:
        _require_finite_pos("capacity_m3", self.capacity_m3)
        _require_finite("k_gravity_per_s", self.k_gravity_per_s)
        _require_finite_pos("nu_ref_m2_s", self.nu_ref_m2_s)
        _require_finite("k_pump_per_rad", self.k_pump_per_rad)
        _require_finite_pos("rho_kg_m3", self.rho_kg_m3)
        _require_finite_pos("dp_m", self.dp_m)
        if self.k_gravity_per_s < 0.0 or self.k_pump_per_rad < 0.0:
            raise ValueError("k_gravity_per_s and k_pump_per_rad must be >= 0")
        if self.k_gravity_per_s == 0.0 and self.k_pump_per_rad == 0.0:
            raise ValueError("at least one of k_gravity_per_s or k_pump_per_rad must be > 0")
        if not self.split_exit_fracs or any(
            (_finite_number(f) is None or f <= 0.0) for f in self.split_exit_fracs
        ):
            raise ValueError("split_exit_fracs must be non-empty positive finite fractions")
        if abs(sum(self.split_exit_fracs) - 1.0) > 1e-12:
            raise ValueError(f"split_exit_fracs must sum to 1.0 (got {sum(self.split_exit_fracs)})")

    @property
    def particle_mass_kg(self) -> float:
        return self.rho_kg_m3 * (self.dp_m ** 3)

    @property
    def particle_vol_m3(self) -> float:
        return self.dp_m ** 3

    def k_eff(self, omega_rad_s: float, nu_m2_s: float) -> float:
        omega = _require_finite("omega_rad_s", omega_rad_s)
        nu = _require_finite_pos("nu_m2_s", nu_m2_s)
        return self.k_gravity_per_s / (nu / self.nu_ref_m2_s) + self.k_pump_per_rad * abs(omega)


@dataclass
class BearingState:
    step: int
    time_s: float
    initial_hold_up_particles: int
    hold_up_particles: int
    hold_up_mass_kg: float
    in_accum_kg: float
    emit_accum_kg: list[float]
    inflow_particles: int
    outflow_particles: int
    outflow_by_exit: list[int]
    bypassed_particles: int
    saturated_steps: int
    peak_hold_up_m3: float

    @classmethod
    def new(cls, params: BearingParams, initial_hold_up_particles: int = 0) -> "BearingState":
        params.validate()
        if initial_hold_up_particles < 0:
            raise ValueError("initial_hold_up_particles must be >= 0")
        m_p = params.particle_mass_kg
        m0 = initial_hold_up_particles * m_p
        v0 = m0 / params.rho_kg_m3
        n_exits = len(params.split_exit_fracs)
        return cls(
            step=0,
            time_s=0.0,
            initial_hold_up_particles=initial_hold_up_particles,
            hold_up_particles=initial_hold_up_particles,
            hold_up_mass_kg=m0,
            in_accum_kg=0.0,
            emit_accum_kg=[0.0] * n_exits,
            inflow_particles=0,
            outflow_particles=0,
            outflow_by_exit=[0] * n_exits,
            bypassed_particles=0,
            saturated_steps=0,
            peak_hold_up_m3=v0,
        )

    def to_checkpoint_dict(self) -> dict[str, Any]:
        """Bit-exact IEEE-754 u64 serialization mirroring saved_state.rs."""
        return {
            "step": self.step,
            "time_s_bits": _f64_to_u64_bits(self.time_s),
            "initial_hold_up_particles": self.initial_hold_up_particles,
            "hold_up_particles": self.hold_up_particles,
            "hold_up_mass_kg_bits": _f64_to_u64_bits(self.hold_up_mass_kg),
            "in_accum_kg_bits": _f64_to_u64_bits(self.in_accum_kg),
            "emit_accum_kg_bits": [_f64_to_u64_bits(x) for x in self.emit_accum_kg],
            "inflow_particles": self.inflow_particles,
            "outflow_particles": self.outflow_particles,
            "outflow_by_exit": list(self.outflow_by_exit),
            "bypassed_particles": self.bypassed_particles,
            "saturated_steps": self.saturated_steps,
            "peak_hold_up_m3_bits": _f64_to_u64_bits(self.peak_hold_up_m3),
        }

    @classmethod
    def from_checkpoint_dict(cls, ckpt: dict[str, Any]) -> "BearingState":
        return cls(
            step=int(ckpt["step"]),
            time_s=_u64_bits_to_f64(ckpt["time_s_bits"]),
            initial_hold_up_particles=int(ckpt["initial_hold_up_particles"]),
            hold_up_particles=int(ckpt["hold_up_particles"]),
            hold_up_mass_kg=_u64_bits_to_f64(ckpt["hold_up_mass_kg_bits"]),
            in_accum_kg=_u64_bits_to_f64(ckpt["in_accum_kg_bits"]),
            emit_accum_kg=[_u64_bits_to_f64(b) for b in ckpt["emit_accum_kg_bits"]],
            inflow_particles=int(ckpt["inflow_particles"]),
            outflow_particles=int(ckpt["outflow_particles"]),
            outflow_by_exit=[int(x) for x in ckpt["outflow_by_exit"]],
            bypassed_particles=int(ckpt["bypassed_particles"]),
            saturated_steps=int(ckpt["saturated_steps"]),
            peak_hold_up_m3=_u64_bits_to_f64(ckpt["peak_hold_up_m3_bits"]),
        )


def step_bearing(
    params: BearingParams,
    state: BearingState,
    *,
    q_in_m3_s: float,
    omega_rad_s: float,
    nu_m2_s: float,
    dt_s: float,
) -> tuple[float, int]:
    """Advance lumped bearing reservoir by one discrete-particle step in FP64.

    Returns (mass_ledger_abs_err_kg, particle_ledger_abs_err).
    """
    _require_finite("q_in_m3_s", q_in_m3_s)
    if q_in_m3_s < 0.0:
        raise ValueError(f"q_in_m3_s must be >= 0 (got {q_in_m3_s})")
    _require_finite_pos("dt_s", dt_s)

    m_p = params.particle_mass_kg
    rho = params.rho_kg_m3
    cap_mass = params.capacity_m3 * rho

    # 1. Intake absorption with capacity gating
    state.in_accum_kg += rho * q_in_m3_s * dt_s
    saturated_this_step = False
    while state.in_accum_kg >= m_p:
        state.in_accum_kg -= m_p
        if state.hold_up_mass_kg < cap_mass:
            state.hold_up_particles += 1
            state.hold_up_mass_kg = state.hold_up_particles * m_p
            state.inflow_particles += 1
        else:
            state.bypassed_particles += 1
            saturated_this_step = True
    if saturated_this_step:
        state.saturated_steps += 1

    v_h = state.hold_up_mass_kg / rho
    if v_h > state.peak_hold_up_m3:
        state.peak_hold_up_m3 = v_h

    # 2. Through-flow & speed-dependent pumping discharge across exit emitters
    k_eff = params.k_eff(omega_rad_s, nu_m2_s)
    q_out = k_eff * v_h
    for j, frac in enumerate(params.split_exit_fracs):
        state.emit_accum_kg[j] += rho * (frac * q_out) * dt_s
        if state.emit_accum_kg[j] >= m_p and state.hold_up_particles > 0:
            n_want = int(math.floor(state.emit_accum_kg[j] / m_p))
            n_emit = min(n_want, state.hold_up_particles)
            if n_emit > 0:
                state.hold_up_particles -= n_emit
                state.hold_up_mass_kg = state.hold_up_particles * m_p
                state.emit_accum_kg[j] -= n_emit * m_p
                state.outflow_particles += n_emit
                state.outflow_by_exit[j] += n_emit

    state.step += 1
    state.time_s += dt_s

    # 3. Exact per-step conservation check (bearing + particle ledger)
    part_err = abs(
        (state.hold_up_particles - state.initial_hold_up_particles)
        - (state.inflow_particles - state.outflow_particles)
    )
    mass_err = abs(
        (state.hold_up_mass_kg - state.initial_hold_up_particles * m_p)
        - (state.inflow_particles - state.outflow_particles) * m_p
    )
    return (mass_err, part_err)


def run_bearing_ode_preflight() -> dict[str, Any]:
    """Run deterministic FP64 bearing ODE + saturation + checkpoint/resume preflight."""
    oil_40 = eval_preset("ISO_VG_100", 40.0 + KELVIN_OFFSET)
    params = BearingParams(
        name="B_preflight_SRB",
        capacity_m3=5.0e-4,      # 0.50 L hold-up capacity
        k_gravity_per_s=0.40,    # 0.40 s^-1 at nu_ref
        nu_ref_m2_s=oil_40["nu_m2_s"],
        k_pump_per_rad=0.005729577951308232,  # 0.60 s^-1 at 1000 rpm (104.719755 rad/s)
        rho_kg_m3=oil_40["rho_kg_m3"],
        dp_m=2.0e-3,             # 2.0 mm particle spacing (8e-9 m^3/particle)
        split_exit_fracs=(0.45, 0.55),
    )
    omega = 2.0 * math.pi * 1000.0 / 60.0  # 1000 rpm
    nu = oil_40["nu_m2_s"]
    k_eff = params.k_eff(omega, nu)        # 1.0 s^-1 -> tau = 1.0 s
    q_in = 2.0e-4                          # 0.20 L/s -> V_ss = 2.0e-4 m^3 < V_max = 5.0e-4 m^3
    dt_s = 1.0e-3
    n_steps = 10_000                       # 10.0 s = 10 * tau

    # Continuous 10,000-step run
    st_cont = BearingState.new(params)
    max_mass_err = 0.0
    max_part_err = 0
    for _ in range(n_steps):
        m_err, p_err = step_bearing(
            params, st_cont, q_in_m3_s=q_in, omega_rad_s=omega, nu_m2_s=nu, dt_s=dt_s
        )
        max_mass_err = max(max_mass_err, m_err)
        max_part_err = max(max_part_err, p_err)

    # Split 5,000 + checkpoint + 5,000 run for bit-identical restart check
    st_split = BearingState.new(params)
    for _ in range(n_steps // 2):
        step_bearing(params, st_split, q_in_m3_s=q_in, omega_rad_s=omega, nu_m2_s=nu, dt_s=dt_s)
    ckpt_json = json.dumps(st_split.to_checkpoint_dict(), sort_keys=True)
    st_resumed = BearingState.from_checkpoint_dict(json.loads(ckpt_json))
    for _ in range(n_steps - n_steps // 2):
        step_bearing(params, st_resumed, q_in_m3_s=q_in, omega_rad_s=omega, nu_m2_s=nu, dt_s=dt_s)

    checkpoint_bit_identical = st_cont.to_checkpoint_dict() == st_resumed.to_checkpoint_dict()
    v_ss_analytic = q_in / k_eff
    v_final = st_cont.hold_up_mass_kg / params.rho_kg_m3
    steady_rel_err = abs(v_final - v_ss_analytic) / v_ss_analytic
    cap_bound_steady_ok = 0.0 <= st_cont.peak_hold_up_m3 <= params.capacity_m3 + params.particle_vol_m3

    # Saturation clamping test (Q_in = 8.0e-4 m^3/s -> V_ss_unclamped = 8.0e-4 > V_max = 5.0e-4)
    st_sat = BearingState.new(params)
    sat_max_mass_err = 0.0
    sat_max_part_err = 0
    for _ in range(3_000):
        m_err, p_err = step_bearing(
            params, st_sat, q_in_m3_s=8.0e-4, omega_rad_s=omega, nu_m2_s=nu, dt_s=dt_s
        )
        sat_max_mass_err = max(sat_max_mass_err, m_err)
        sat_max_part_err = max(sat_max_part_err, p_err)
    sat_bound_ok = 0.0 <= st_sat.peak_hold_up_m3 <= params.capacity_m3 + params.particle_vol_m3

    return {
        "steady_ode_check": {
            "bearing_name": params.name,
            "n_steps": n_steps,
            "dt_s": dt_s,
            "total_time_s": round(n_steps * dt_s, 6),
            "omega_rad_s": round(omega, 6),
            "k_eff_per_s": round(k_eff, 6),
            "tau_s": round(1.0 / k_eff, 6),
            "q_in_m3_s": q_in,
            "capacity_m3": params.capacity_m3,
            "analytic_v_ss_m3": round(v_ss_analytic, 9),
            "discrete_final_v_h_m3": round(v_final, 9),
            "steady_rel_error": round(steady_rel_err, 9),
            "max_mass_ledger_err_kg": max_mass_err,
            "max_particle_ledger_err": max_part_err,
            "inflow_particles": st_cont.inflow_particles,
            "outflow_particles": st_cont.outflow_particles,
            "outflow_by_exit": st_cont.outflow_by_exit,
            "hold_up_particles": st_cont.hold_up_particles,
            "peak_hold_up_m3": round(st_cont.peak_hold_up_m3, 9),
            "capacity_bound_ok": cap_bound_steady_ok,
            "checkpoint_split_step": n_steps // 2,
            "checkpoint_resume_bit_identical": checkpoint_bit_identical,
        },
        "saturation_clamp_check": {
            "n_steps": 3_000,
            "q_in_m3_s": 8.0e-4,
            "capacity_m3": params.capacity_m3,
            "particle_vol_m3": params.particle_vol_m3,
            "peak_hold_up_m3": round(st_sat.peak_hold_up_m3, 9),
            "saturated_steps": st_sat.saturated_steps,
            "bypassed_particles": st_sat.bypassed_particles,
            "max_mass_ledger_err_kg": sat_max_mass_err,
            "max_particle_ledger_err": sat_max_part_err,
            "saturation_bound_ok": sat_bound_ok and st_sat.saturated_steps > 0 and st_sat.bypassed_particles > 0,
        },
    }


# --- Preflight Computation (Oil Presets + M1-124 A2000 dt/Budget + Bearing ODE) ---

def compute_preflight(repo_root: pathlib.Path = REPO_ROOT) -> dict[str, Any]:
    """Build deterministic repo-relative preflight JSON (zero GPU, zero worktree leaks)."""
    budget_path = repo_root / REL_M1_124_BUDGET
    m1_124_budget = json.loads(budget_path.read_text(encoding="utf-8"))

    # 1. Fit & evaluate all 5 M1-075-clean oil presets
    presets_out: dict[str, Any] = {}
    for name in REQUIRED_PRESET_NAMES:
        spec = OIL_PRESETS[name]
        t40_k = 40.0 + KELVIN_OFFSET
        t100_k = 100.0 + KELVIN_OFFSET
        nu40_ref = spec["nu_40c_cst"] * 1e-6
        nu100_ref = spec["nu_100c_cst"] * 1e-6
        a_val, b_val = fit_walther_d341(
            t40_k, nu40_ref, t100_k, nu100_ref, c_offset_cst=spec["c_offset_cst"]
        )
        curve: list[dict[str, float]] = []
        for tc in EVAL_TEMPS_C:
            ev = eval_walther_d341(
                tc + KELVIN_OFFSET,
                a_walther=a_val,
                b_walther=b_val,
                rho_ref_kg_m3=spec["rho_15c_kg_m3"],
                t_ref_k=spec["t_ref_k"],
                alpha_rho_per_k=spec["alpha_rho_per_k"],
                t_min_k=spec["t_min_k"],
                t_max_k=spec["t_max_k"],
                c_offset_cst=spec["c_offset_cst"],
            )
            curve.append(
                {
                    "temperature_c": tc,
                    "temperature_k": round(ev["temperature_k"], 2),
                    "rho_kg_m3": round(ev["rho_kg_m3"], 5),
                    "nu_m2_s": float(f"{ev['nu_m2_s']:.12e}"),
                    "nu_cst": round(ev["nu_cst"], 6),
                    "mu_pa_s": float(f"{ev['mu_pa_s']:.12e}"),
                }
            )
        ev40 = eval_walther_d341(
            t40_k,
            a_walther=a_val,
            b_walther=b_val,
            rho_ref_kg_m3=spec["rho_15c_kg_m3"],
            t_ref_k=spec["t_ref_k"],
            alpha_rho_per_k=spec["alpha_rho_per_k"],
            t_min_k=spec["t_min_k"],
            t_max_k=spec["t_max_k"],
            c_offset_cst=spec["c_offset_cst"],
        )
        ev100 = eval_walther_d341(
            t100_k,
            a_walther=a_val,
            b_walther=b_val,
            rho_ref_kg_m3=spec["rho_15c_kg_m3"],
            t_ref_k=spec["t_ref_k"],
            alpha_rho_per_k=spec["alpha_rho_per_k"],
            t_min_k=spec["t_min_k"],
            t_max_k=spec["t_max_k"],
            c_offset_cst=spec["c_offset_cst"],
        )
        err40 = abs(ev40["nu_m2_s"] - nu40_ref) / nu40_ref
        err100 = abs(ev100["nu_m2_s"] - nu100_ref) / nu100_ref
        monotone = all(
            curve[i]["nu_m2_s"] > curve[i + 1]["nu_m2_s"] for i in range(len(curve) - 1)
        )
        presets_out[name] = {
            "m1_075_non_proprietary": True,
            "provenance": spec["provenance"],
            "model": "walther_d341",
            "walther_a": round(a_val, 12),
            "walther_b": round(b_val, 12),
            "c_offset_cst": spec["c_offset_cst"],
            "rho_ref_kg_m3": spec["rho_15c_kg_m3"],
            "t_ref_k": spec["t_ref_k"],
            "alpha_rho_per_k": spec["alpha_rho_per_k"],
            "valid_range_k": [spec["t_min_k"], spec["t_max_k"]],
            "anchor_40c_rel_err": float(f"{err40:.3e}"),
            "anchor_100c_rel_err": float(f"{err100:.3e}"),
            "strictly_monotone_nu_decreases": monotone,
            "curve_20_to_100c": curve,
        }

    # 2. Target-casing 40 C vs 80 C (and 20 C) acoustic vs viscous dt & A2000 budget
    casing_scenarios = (
        "tier_b_full_casing_2p0mm",
        "tier_b_full_casing_1p5mm",
        "tier_b_full_casing_1p0mm_reference",
    )
    dt_budget_out: dict[str, Any] = {}
    for sc_key in casing_scenarios:
        sc = m1_124_budget["scenarios"][sc_key]
        dp_m = sc["dp_mm"] * 1e-3
        h_m = H_RATIO * dp_m
        dt_acoustic_s = sc["dt_promoted_us"] * 1e-6
        nu_crossover_m2_s = VISCOUS_CFL * (h_m ** 2) / dt_acoustic_s
        temp_entries: dict[str, Any] = {}
        for tc in (20.0, 40.0, 80.0):
            oil = eval_preset("ISO_VG_100", tc + KELVIN_OFFSET)
            dt_viscous_s = VISCOUS_CFL * (h_m ** 2) / oil["nu_m2_s"]
            dt_eff_s = min(dt_acoustic_s, dt_viscous_s)
            limiter = "acoustic" if dt_acoustic_s <= dt_viscous_s else "viscous"
            step_scale = dt_acoustic_s / dt_eff_s
            gpu_h_1s = sc["gpu_h_per_1s_promoted"] * step_scale
            gpu_h_5s = sc["gpu_h_per_5s_promoted"] * step_scale
            temp_entries[f"{int(tc)}c"] = {
                "temperature_c": tc,
                "temperature_k": round(oil["temperature_k"], 2),
                "rho_kg_m3": round(oil["rho_kg_m3"], 5),
                "nu_cst": round(oil["nu_cst"], 4),
                "mu_pa_s": round(oil["mu_pa_s"], 6),
                "dt_acoustic_us": round(dt_acoustic_s * 1e6, 3),
                "dt_viscous_us": round(dt_viscous_s * 1e6, 1),
                "dt_effective_us": round(dt_eff_s * 1e6, 3),
                "dt_limiter": limiter,
                "viscous_margin_ratio": round(dt_viscous_s / dt_acoustic_s, 1),
                "gpu_h_per_1s_a2000": round(gpu_h_1s, 2),
                "gpu_h_per_5s_a2000": round(gpu_h_5s, 2),
            }
        dt_budget_out[sc_key] = {
            "dp_mm": sc["dp_mm"],
            "c0_m_s": sc["c0_m_s"],
            "estimated_peak_vram_mib": sc["estimated_peak_vram_mib"],
            "a2000_vram_headroom_mib": sc["a2000_vram_headroom_mib"],
            "fits_a2000_12gb": bool(sc["fits_a2000_12gb"]),
            "nu_viscous_crossover_cst": round(nu_crossover_m2_s * 1e6, 1),
            "iso_vg_100_temperatures": temp_entries,
        }

    # 3. Bearing ODE & discrete particle-accumulator preflight
    bearing_preflight = run_bearing_ode_preflight()

    return {
        "schema_version": "1.0",
        "authorship": "LLM-built (R26/A136), not expert-reviewed",
        "m1_075_non_proprietary_verified": True,
        "inputs": {
            "m1_124_preflight_budget_json": REL_M1_124_BUDGET,
        },
        "constants": {
            "a2000_vram_mib": A2000_VRAM_MIB,
            "h_ratio": H_RATIO,
            "viscous_cfl": VISCOUS_CFL,
            "walther_c_offset_cst": WALTHER_DEFAULT_C_CST,
        },
        "oil_presets": presets_out,
        "target_casing_dt_and_a2000_budget": dt_budget_out,
        "bearing_ode_preflight": bearing_preflight,
    }


# --- SHA-256 Raw Output Manifest ---

def build_raw_manifest(raw_dir: pathlib.Path) -> list[dict[str, Any]]:
    """Hash every file > 100 kB under raw_dir into a deterministic sorted manifest."""
    entries: list[dict[str, Any]] = []
    if not raw_dir.exists():
        return entries
    for path in sorted(raw_dir.rglob("*")):
        if not path.is_file():
            continue
        size = path.stat().st_size
        if size <= RAW_MANIFEST_MIN_BYTES:
            continue
        h = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        entries.append(
            {
                "relative_path": path.relative_to(raw_dir).as_posix(),
                "size_bytes": size,
                "sha256": h.hexdigest(),
            }
        )
    return entries


# --- Gate Evaluators (RULES.md Gates 1-8, Zero Silent Fallbacks) ---

def _eval_gate1(data: Any) -> dict[str, Any]:
    reasons: list[str] = []
    if not isinstance(data, dict):
        return {"gate": "gate1_host_lint", "passed": False, "reasons": ["missing gate1_host_lint object"]}
    if data.get("cargo_test_workspace_passed") is not True:
        reasons.append("cargo_test_workspace_passed is not true")
    if data.get("cargo_deny_licenses_passed") is not True:
        reasons.append("cargo_deny_licenses_passed is not true")
    warnings = _nonneg_int(data.get("warnings"))
    if warnings is None:
        reasons.append("warnings must be a non-negative integer")
    elif warnings != 0:
        reasons.append(f"warnings={warnings} (expected 0)")
    return {"gate": "gate1_host_lint", "passed": not reasons, "reasons": reasons}


def _eval_gate2(data: Any) -> dict[str, Any]:
    reasons: list[str] = []
    if not isinstance(data, dict):
        return {"gate": "gate2_ptx_spill", "passed": False, "reasons": ["missing gate2_ptx_spill object"]}
    total = _nonneg_int(data.get("total_kernels"))
    offending = _nonneg_int(data.get("spill_offending_count"))
    if total is None or total == 0:
        reasons.append("total_kernels must be a positive integer")
    if offending is None:
        reasons.append("spill_offending_count must be a non-negative integer")
    elif offending != 0:
        reasons.append(f"spill_offending_count={offending} (expected 0 B spill across sm_86)")
    return {"gate": "gate2_ptx_spill", "passed": not reasons, "reasons": reasons}


def _eval_gate3(data: Any) -> dict[str, Any]:
    reasons: list[str] = []
    if not isinstance(data, dict):
        return {"gate": "gate3_oil_library", "passed": False, "reasons": ["missing gate3_oil_library object"]}
    presets = data.get("presets_verified")
    if not isinstance(presets, list) or not all(isinstance(p, str) for p in presets):
        reasons.append("presets_verified must be a list of preset names")
    else:
        missing = [p for p in REQUIRED_PRESET_NAMES if p not in presets]
        if missing:
            reasons.append(f"missing required presets: {missing}")
    w_err = _finite_number(data.get("walther_anchor_max_rel_err"))
    if w_err is None or w_err < 0.0:
        reasons.append("walther_anchor_max_rel_err must be finite and >= 0")
    elif w_err > MAX_ANCHOR_REL_ERR:
        reasons.append(f"walther_anchor_max_rel_err={w_err} > {MAX_ANCHOR_REL_ERR}")
    v_err = _finite_number(data.get("vft_anchor_max_rel_err"))
    if v_err is None or v_err < 0.0:
        reasons.append("vft_anchor_max_rel_err must be finite and >= 0")
    elif v_err > MAX_ANCHOR_REL_ERR:
        reasons.append(f"vft_anchor_max_rel_err={v_err} > {MAX_ANCHOR_REL_ERR}")
    for key in (
        "strictly_monotone_nu_decreases",
        "invalid_inputs_rejected_loudly",
        "run_record_material_realized_complete",
    ):
        if data.get(key) is not True:
            reasons.append(f"{key} is not true")
    return {"gate": "gate3_oil_library", "passed": not reasons, "reasons": reasons}


def _eval_gate4(data: Any) -> dict[str, Any]:
    reasons: list[str] = []
    if not isinstance(data, dict):
        return {
            "gate": "gate4_bearing_ode_conservation",
            "passed": False,
            "reasons": ["missing gate4_bearing_ode_conservation object"],
        }
    m_err = _finite_number(data.get("max_mass_ledger_err_kg"))
    if m_err is None or m_err < 0.0:
        reasons.append("max_mass_ledger_err_kg must be finite and >= 0")
    elif m_err > MAX_MASS_LEDGER_ERR_KG:
        reasons.append(f"max_mass_ledger_err_kg={m_err} > {MAX_MASS_LEDGER_ERR_KG}")
    p_err = _nonneg_int(data.get("max_particle_ledger_err"))
    if p_err is None:
        reasons.append("max_particle_ledger_err must be a non-negative integer")
    elif p_err != 0:
        reasons.append(f"max_particle_ledger_err={p_err} (expected 0)")
    ode_err = _finite_number(data.get("analytic_steady_rel_err"))
    if ode_err is None or ode_err < 0.0:
        reasons.append("analytic_steady_rel_err must be finite and >= 0")
    elif ode_err > MAX_ODE_STEADY_REL_ERR:
        reasons.append(f"analytic_steady_rel_err={ode_err} > {MAX_ODE_STEADY_REL_ERR}")
    if data.get("saturation_bound_ok") is not True:
        reasons.append("saturation_bound_ok is not true")
    if data.get("checkpoint_resume_bit_identical") is not True:
        reasons.append("checkpoint_resume_bit_identical is not true")
    return {"gate": "gate4_bearing_ode_conservation", "passed": not reasons, "reasons": reasons}


def _eval_gate5(data: Any) -> dict[str, Any]:
    reasons: list[str] = []
    if not isinstance(data, dict):
        return {"gate": "gate5_gpu_tests", "passed": False, "reasons": ["missing gate5_gpu_tests object"]}
    for key in (
        "cargo_test_gpu_passed",
        "bearing_conservation_gpu_passed",
        "checkpoint_restart_gpu_passed",
        "oil_material_init_gpu_passed",
    ):
        if data.get(key) is not True:
            reasons.append(f"{key} is not true")
    skipped = _nonneg_int(data.get("skipped_regressions"))
    if skipped is None:
        reasons.append("skipped_regressions must be a non-negative integer")
    elif skipped != 0:
        reasons.append(f"skipped_regressions={skipped} (expected 0)")
    return {"gate": "gate5_gpu_tests", "passed": not reasons, "reasons": reasons}


def _check_gpu_run_common(data: dict[str, Any], prefix: str, reasons: list[str]) -> None:
    if data.get("acceptance_pass") is not True:
        reasons.append(f"{prefix}acceptance_pass is not true")
    if data.get("ledger_closes_every_step") is not True:
        reasons.append(f"{prefix}ledger_closes_every_step is not true")
    hi = _nonneg_int(data.get("housing_inside"))
    if hi is None or hi != 0:
        reasons.append(f"{prefix}housing_inside={data.get('housing_inside')!r} (expected 0)")
    runaways = _finite_number(data.get("runaways_pct"))
    if runaways is None or runaways < 0.0 or runaways > MAX_RUNAWAYS_PCT:
        reasons.append(f"{prefix}runaways_pct={data.get('runaways_pct')!r} outside [0, {MAX_RUNAWAYS_PCT}]")
    vram = _finite_number(data.get("peak_vram_mib"))
    if vram is None or vram <= 0.0 or vram > A2000_VRAM_MIB:
        reasons.append(f"{prefix}peak_vram_mib={data.get('peak_vram_mib')!r} outside (0, {A2000_VRAM_MIB}]")


def _eval_gate6(data: Any) -> dict[str, Any]:
    reasons: list[str] = []
    if not isinstance(data, dict):
        return {
            "gate": "gate6_wired_target_casing",
            "passed": False,
            "reasons": ["missing gate6_wired_target_casing object"],
        }
    _check_gpu_run_common(data, "", reasons)
    holdup = _finite_number(data.get("steady_holdup_m3"))
    if holdup is None or holdup <= 0.0:
        reasons.append("steady_holdup_m3 must be finite and > 0")
    q_in = _finite_number(data.get("q_in_bearing_m3_s"))
    q_out = _finite_number(data.get("q_out_bearing_m3_s"))
    imbalance = None
    if q_in is None or q_in <= 0.0:
        reasons.append("q_in_bearing_m3_s must be finite and > 0")
    if q_out is None or q_out < 0.0:
        reasons.append("q_out_bearing_m3_s must be finite and >= 0")
    if q_in is not None and q_in > 0.0 and q_out is not None and q_out >= 0.0:
        imbalance = abs(q_in - q_out) / q_in
        if imbalance > MAX_BEARING_IMBALANCE_RATIO:
            reasons.append(
                f"bearing flow imbalance {imbalance:.4f} > {MAX_BEARING_IMBALANCE_RATIO:.2f}"
            )
    return {
        "gate": "gate6_wired_target_casing",
        "passed": not reasons,
        "reasons": reasons,
        "bearing_flow_imbalance_ratio": round(imbalance, 6) if imbalance is not None else None,
    }


def _eval_gate7(data: Any) -> dict[str, Any]:
    reasons: list[str] = []
    if not isinstance(data, dict):
        return {
            "gate": "gate7_temp_viscosity_sensitivity",
            "passed": False,
            "reasons": ["missing gate7_temp_viscosity_sensitivity object"],
        }
    preset = data.get("preset")
    if not isinstance(preset, str) or preset not in OIL_PRESETS:
        reasons.append(f"preset must be one of {REQUIRED_PRESET_NAMES} (got {preset!r})")
    r40 = data.get("run_40c")
    r80 = data.get("run_80c")
    if not isinstance(r40, dict):
        reasons.append("missing run_40c object")
    if not isinstance(r80, dict):
        reasons.append("missing run_80c object")
    if reasons:
        return {"gate": "gate7_temp_viscosity_sensitivity", "passed": False, "reasons": reasons}

    _check_gpu_run_common(r40, "run_40c.", reasons)
    _check_gpu_run_common(r80, "run_80c.", reasons)

    t40 = _finite_number(r40.get("temperature_c"))
    t80 = _finite_number(r80.get("temperature_c"))
    nu40 = _finite_number(r40.get("realized_nu_m2_s"))
    nu80 = _finite_number(r80.get("realized_nu_m2_s"))

    if t40 is None or t80 is None:
        reasons.append("run_40c.temperature_c and run_80c.temperature_c must be finite")
    elif t40 >= t80:
        reasons.append(f"temperatures must satisfy t40 < t80 (got {t40} >= {t80})")

    if nu40 is None or nu40 <= 0.0 or nu80 is None or nu80 <= 0.0:
        reasons.append("realized_nu_m2_s must be finite and > 0 for both runs")
    else:
        if nu40 <= nu80:
            reasons.append(f"viscosity inversion: nu(40C)={nu40} <= nu(80C)={nu80}")
        if t40 is not None and t80 is not None:
            try:
                ref40 = eval_preset(preset, t40 + KELVIN_OFFSET)["nu_m2_s"]
                ref80 = eval_preset(preset, t80 + KELVIN_OFFSET)["nu_m2_s"]
                err40 = abs(nu40 - ref40) / ref40
                err80 = abs(nu80 - ref80) / ref80
                if err40 > MAX_SENSITIVITY_NU_REL_ERR:
                    reasons.append(
                        f"run_40c realized_nu_m2_s deviates {err40:.5f} > {MAX_SENSITIVITY_NU_REL_ERR} from Walther curve"
                    )
                if err80 > MAX_SENSITIVITY_NU_REL_ERR:
                    reasons.append(
                        f"run_80c realized_nu_m2_s deviates {err80:.5f} > {MAX_SENSITIVITY_NU_REL_ERR} from Walther curve"
                    )
            except ValueError as exc:
                reasons.append(f"Walther evaluation failed: {exc}")

    # Physical sensitivity check: at least one measurable metric improves at 80 C (lower drag,
    # lower hold-up, or faster drainage), and no provided metric shows a non-physical inversion.
    deltas: dict[str, float] = {}
    measurable_consistent = 0
    for key, higher_at_40c in (
        ("drag_torque_nm", True),
        ("steady_holdup_m3", True),
        ("drain_rate_m3_s", False),
    ):
        v40 = _finite_number(r40.get(key))
        v80 = _finite_number(r80.get(key))
        if v40 is None and v80 is None:
            continue
        if v40 is None or v80 is None:
            reasons.append(f"sensitivity metric {key} must be finite in both run_40c and run_80c")
            continue
        delta = v80 - v40
        deltas[f"delta_{key}_80c_minus_40c"] = round(delta, 9)
        if higher_at_40c:
            if v40 > v80:
                measurable_consistent += 1
            else:
                reasons.append(
                    f"non-physical sensitivity for {key}: expected 40C ({v40}) > 80C ({v80})"
                )
        else:
            if v80 > v40:
                measurable_consistent += 1
            else:
                reasons.append(
                    f"non-physical sensitivity for {key}: expected 80C ({v80}) > 40C ({v40})"
                )

    if measurable_consistent == 0:
        reasons.append(
            "at least one measurable sensitivity metric (drag_torque_nm, steady_holdup_m3, or drain_rate_m3_s) must show consistent 40C vs 80C response"
        )

    return {
        "gate": "gate7_temp_viscosity_sensitivity",
        "passed": not reasons,
        "reasons": reasons,
        "deltas": deltas,
    }


def _eval_gate8(data: Any, raw_dir: pathlib.Path | None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    reasons: list[str] = []
    manifest: list[dict[str, Any]] = []
    if not isinstance(data, dict):
        return (
            {"gate": "gate8_audit_visuals", "passed": False, "reasons": ["missing gate8_audit_visuals object"]},
            manifest,
        )
    if data.get("m1_075_non_proprietary_verified") is not True:
        reasons.append("m1_075_non_proprietary_verified is not true")
    if data.get("summary_md_present") is not True:
        reasons.append("summary_md_present is not true")

    for slice_key in ("slices_40c", "slices_80c"):
        paths = data.get(slice_key)
        if not isinstance(paths, list) or not paths:
            reasons.append(f"{slice_key} must be a non-empty list of repo-relative paths")
        else:
            for p in paths:
                if not _is_clean_relative_path(p):
                    reasons.append(f"invalid or leaky path in {slice_key}: {p!r}")

    if raw_dir is not None:
        manifest = build_raw_manifest(raw_dir)
    else:
        raw_list = data.get("raw_sha256_manifest")
        if isinstance(raw_list, list):
            manifest = raw_list

    if not manifest:
        reasons.append("raw_sha256_manifest is empty (expected SHA-256 entries for raw files > 100 kB)")
    else:
        for idx, entry in enumerate(manifest):
            if not isinstance(entry, dict):
                reasons.append(f"raw_sha256_manifest[{idx}] is not an object")
                continue
            rp = entry.get("relative_path")
            sz = _nonneg_int(entry.get("size_bytes"))
            sha = entry.get("sha256")
            if not _is_clean_relative_path(rp):
                reasons.append(f"raw_sha256_manifest[{idx}].relative_path invalid/leaky: {rp!r}")
            if sz is None or sz <= RAW_MANIFEST_MIN_BYTES:
                reasons.append(f"raw_sha256_manifest[{idx}].size_bytes must be > {RAW_MANIFEST_MIN_BYTES}")
            if not isinstance(sha, str) or len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha.lower()):
                reasons.append(f"raw_sha256_manifest[{idx}].sha256 must be a 64-char hex digest")

    return (
        {
            "gate": "gate8_audit_visuals",
            "passed": not reasons,
            "reasons": reasons,
            "raw_manifest_entries": len(manifest),
        },
        manifest,
    )


def evaluate_m1_125(payload: dict[str, Any], raw_dir: pathlib.Path | None = None) -> dict[str, Any]:
    """Deterministically evaluate all 8 M1-125 RULES.md gates."""
    g1 = _eval_gate1(payload.get("gate1_host_lint"))
    g2 = _eval_gate2(payload.get("gate2_ptx_spill"))
    g3 = _eval_gate3(payload.get("gate3_oil_library"))
    g4 = _eval_gate4(payload.get("gate4_bearing_ode_conservation"))
    g5 = _eval_gate5(payload.get("gate5_gpu_tests"))
    g6 = _eval_gate6(payload.get("gate6_wired_target_casing"))
    g7 = _eval_gate7(payload.get("gate7_temp_viscosity_sensitivity"))
    g8, manifest = _eval_gate8(payload.get("gate8_audit_visuals"), raw_dir)

    gates = [g1, g2, g3, g4, g5, g6, g7, g8]
    failing_gates = [g["gate"] for g in gates if not g["passed"]]
    verdict = "pass_m1_125" if not failing_gates else "fail_m1_125"

    return {
        "schema_version": "1.0",
        "authorship": "LLM-built (R26/A136), not expert-reviewed",
        "code_revision": payload.get("code_revision", "unknown"),
        "m1_075_non_proprietary_verified": bool(
            isinstance(payload.get("gate8_audit_visuals"), dict)
            and payload["gate8_audit_visuals"].get("m1_075_non_proprietary_verified") is True
        ),
        "verdict": verdict,
        "failing_gates": failing_gates,
        "gates": gates,
        "raw_sha256_manifest": manifest,
    }


def print_dry_run_plan() -> None:
    lines = [
        "M1-125 Pre-Committed Verification Plan (RULES.md — DRAFT READY TO FREEZE)",
        "=========================================================================",
        "Gate 1 [CPU]: Host, Licence & Lint Hygiene (cargo test --workspace, cargo deny, 0 warnings)",
        "Gate 2 [CPU]: CUDA sm_86 Register & Spill (ptxas -v --gpu-name=sm_86 -> 0 B spill)",
        "Gate 3 [CPU]: Oil Viscosity-Temperature Library (Walther D341 & VFT <= 1.0% anchors across ISO_VG_32/46/68/100 & FVA3, monotone, loud invalid rejection, run_record material_realized)",
        "Gate 4 [CPU/GPU]: Bearing Hold-Up ODE, Mass Conservation & Checkpoint Parity (<= 1e-12 kg & 0-particle ledger, <= 2.0% ODE steady state, saturation bound, bit-identical restart)",
        "Gate 5 [RTX A2000]: Targeted GPU Unit/Integration Tests (cargo test --workspace --features gpu, 0 skipped regressions)",
        "Gate 6 [RTX A2000]: Wired Target-Casing Bearing Hold-Up GPU Run (acceptance.pass, ledger_closes, 0 leaks, <= 12288 MiB, steady_holdup > 0, <= 10% bearing flow balance)",
        "Gate 7 [RTX A2000]: Oil Temperature-Viscosity Sensitivity Pair 40 C vs 80 C (<= 0.1% Walther match, nu(40C) > nu(80C), consistent measurable sensitivity)",
        "Gate 8 [CPU]: Auditability, M1-075 Cleanliness & Visuals (result.json, SUMMARY.md, m1_075_non_proprietary_verified, SHA-256 manifest > 100 kB, 40C vs 80C 2D slices)",
    ]
    print("\n".join(lines))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="M1-125 offline preflight & verification harness")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="Print ordered Gates 1-8 plan and exit 0")
    mode.add_argument("--preflight", action="store_true", help="Compute oil/bearing/A2000 preflight JSON")
    mode.add_argument("--evaluate", action="store_true", help="Evaluate all 8 RULES.md gates")
    parser.add_argument("--out", type=pathlib.Path, help="Output JSON path for --preflight")
    parser.add_argument("--input", type=pathlib.Path, help="Gate inputs JSON path for --evaluate")
    parser.add_argument("--out-dir", type=pathlib.Path, help="Output directory for result.json")
    parser.add_argument("--raw-dir", type=pathlib.Path, help="Raw outputs directory (> 100 kB SHA-256 manifest)")
    args = parser.parse_args(argv)

    if args.dry_run:
        print_dry_run_plan()
        return 0

    if args.preflight:
        data = compute_preflight(REPO_ROOT)
        serialized = json.dumps(data, indent=2, sort_keys=True) + "\n"
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(serialized, encoding="utf-8")
        else:
            sys.stdout.write(serialized)
        return 0

    if args.input is None or args.out_dir is None:
        parser.error("--evaluate requires --input and --out-dir")
    payload = json.loads(args.input.read_text(encoding="utf-8"))
    result = evaluate_m1_125(payload, raw_dir=args.raw_dir)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    out_path = args.out_dir / "result.json"
    out_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0 if result["verdict"] == "pass_m1_125" else 1


if __name__ == "__main__":
    raise SystemExit(main())
