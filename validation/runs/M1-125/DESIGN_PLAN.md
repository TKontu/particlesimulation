# M1-125 — Offline Architecture Blueprint & Precision Boundary Contract

**Authorship & status:** LLM-built (R26/A136), not expert-reviewed. 100% offline preparation blueprint (zero GPU, zero `crates/`/`kernels/` edits in this assignment).
**Codebase basis:** `main` at `b5d076f2ca9016097853e08eb2c1534c157cfdd5`, aligned with the `M1-123` `wcsph/` & `wall_map/` decomposition ([validation/runs/M1-123/ARCHITECTURE_PLAN.md](../M1-123/ARCHITECTURE_PLAN.md)) and the `M1-124` multi-emitter/multi-outlet `DevicePool`, provenance (`source_id`, `birth_time_s`), and `saved_state.rs` checkpoint contract ([validation/runs/M1-124/DESIGN_PLAN.md](../M1-124/DESIGN_PLAN.md)).
**Backlog item & decisions:** [M1-125](../../../backlog/items/M1-125.md) (Phase B item #3 of 4), [architecture.md](../../../architecture.md) (§2.1, §5.4, §6, §8), [modules/materials_architecture.md](../../../modules/materials_architecture.md), [modules/bearings_architecture.md](../../../modules/bearings_architecture.md), [Decision 0006](../../../docs/decisions/0006-target-system-design-constraints.md), [Decision 0014](../../../docs/decisions/0014-polyform-noncommercial-licence.md), [M1-075](../../../backlog/items/M1-075.md) (no copyrighted publication/datasheet tables), proposed Decision 0037 (Engineering Quality Bar), proposed Decision 0036 (burn-down mode).

---

## 1. Domain-Neutral Core vs Application Layer (`architecture.md` §2.1 & §8)

Per `architecture.md` §2.1 ("Generic core, application layers"), §8 (`MassExchange`), and Decision 0006 ("cases are data, not code paths"), `M1-125` enforces a strict boundary between domain-neutral core interfaces and gearbox-specific oil presets and bearing sub-models:

| Layer | Module / Files | Owns | Must NOT Contain |
| --- | --- | --- | --- |
| **Domain-neutral core (Scene & Physics)** | `crates/particlesimulation/src/materials.rs` (core `LiquidModel` trait/enum, `LiquidProperties`, `DensityLinear`), `crates/particlesimulation/src/mass_exchange.rs` (or core trait in `pool.rs`: `MassExchange`, `ExchangeStepSummary`, `MassLedger` hooks), `scene.rs`, `saved_state.rs` | Temperature-dependent liquid property evaluation (`Constant`, `WaltherD341`, `Vft`), linear density `rho(T)`, strict SI domain/bounds validation, `MassExchange::exchange(&mut self, ctx, dt_s, ledger)` contract, `MassLedger` global closure, and bit-exact `saved_state.rs` serialization. | Hard-coded ISO VG / FVA3 oil marketing tables in solver kernels, bearing types (`TRB`/`SRB`/`ACBB`), or gearbox casing port names. |
| **Gearbox application layer** | `crates/particlesimulation/src/materials/presets.rs` (or `oil_presets` submodule), `crates/particlesimulation/src/bearings.rs` (`BearingElement`, `BearingSpec`, `BearingState`, `BearingType`) | Non-proprietary reference oil presets (`ISO_VG_32`, `ISO_VG_46`, `ISO_VG_68`, `ISO_VG_100`, `FVA3` — M1-075 compliant), lumped bearing hold-up reservoir, gravity + speed-dependent directional pumping law, intake/exit mapping onto core `Outlet`/`Emitter`, and bearing provenance tags. | Direct CUDA kernel launches bypassing `DevicePool` or `MassLedger`. |

---

## 2. Symbol-Level Blueprint

### 2.1 Domain-Neutral `materials` Module (`crates/particlesimulation/src/materials.rs`)

#### Core Types & Traits (SI Units Throughout)

```rust
/// Realized liquid properties at a specific operating temperature (all FP64, SI units).
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct LiquidProperties {
    pub temperature_k: f64,   // [K]
    pub temperature_c: f64,   // [°C] = temperature_k - 273.15
    pub rho_kg_m3: f64,       // [kg/m^3]
    pub nu_m2_s: f64,         // [m^2/s]
    pub mu_pa_s: f64,         // [Pa s] = rho_kg_m3 * nu_m2_s
}

/// Domain-neutral liquid viscosity-temperature & density model.
pub trait LiquidModel {
    fn model_name(&self) -> &'static str;
    fn valid_range_k(&self) -> (f64, f64);
    fn evaluate(&self, temperature_k: f64) -> Result<LiquidProperties, MaterialError>;
}
```

Concrete enum `LiquidLaw` (serialized cleanly in case JSON with `#[serde(tag = "model", rename_all = "snake_case", deny_unknown_fields)]`):

1. **`Constant { rho_kg_m3: f64, nu_m2_s: f64 }`**
   - Domain-neutral constant-property liquid for analytic verification cases (Couette, Poiseuille, dam-break).
   - Valid over any finite positive `temperature_k > 0.0`.
2. **`WaltherD341 { rho_ref_kg_m3: f64, t_ref_k: f64, alpha_rho_per_k: f64, a_walther: f64, b_walther: f64, c_offset_cst: f64, t_min_k: f64, t_max_k: f64 }`**
   - ASTM D341 Walther relation in FP64:
     $$\log_{10}\!\bigl(\log_{10}(\nu_{\text{cSt}} + c)\bigr) = A - B \log_{10}(T_{\text{K}}), \quad c = 0.7\text{ cSt}$$
     $$\nu_{\text{cSt}}(T) = 10^{10^{A - B \log_{10}(T_{\text{K}})}} - c, \quad \nu_{\text{m}^2/\text{s}}(T) = \nu_{\text{cSt}}(T) \times 10^{-6}$$
   - Constructor `WaltherD341::from_two_anchors(t1_k, nu1_m2_s, t2_k, nu2_m2_s, rho_ref_kg_m3, t_ref_k, alpha_rho_per_k, t_min_k, t_max_k)` solves $(A, B)$ exactly in FP64 from any two valid `(T_K, nu_m2_s)` anchor points (typically `313.15 K` / `40 °C` and `373.15 K` / `100 °C`), validating `t1_k < t2_k` and `nu1_m2_s > nu2_m2_s > 0.0` (so `B > 0` and $d\nu/dT < 0$ everywhere).
3. **`Vft { rho_ref_kg_m3: f64, t_ref_k: f64, alpha_rho_per_k: f64, a_vft: f64, b_vft_k: f64, t0_k: f64, t_min_k: f64, t_max_k: f64 }`**
   - Vogel–Fulcher–Tammann relation in FP64:
     $$\ln(\nu_{\text{m}^2/\text{s}}) = A_{\text{vft}} + \frac{B_{\text{vft}}}{T_{\text{K}} - T_0}, \quad \nu(T) = \exp\!\left(A_{\text{vft}} + \frac{B_{\text{vft}}}{T_{\text{K}} - T_0}\right)$$
   - Requires `b_vft_k > 0.0`, `t_min_k > t0_k`, and `T_K > t0_k`.

**Linear density & dynamic viscosity (shared by `WaltherD341` and `Vft`):**
$$\rho(T) = \rho_{\text{ref}}\bigl(1 - \alpha_\rho (T_{\text{K}} - T_{\text{ref}})\bigr), \qquad \mu(T) = \rho(T)\,\nu(T)$$

**Loud Domain Validation (`MaterialError`):**
- Rejects `temperature_k` if `!temperature_k.is_finite()`, `temperature_k < t_min_k`, `temperature_k > t_max_k`, or (`Vft`) `temperature_k <= t0_k`.
- Rejects non-finite (`NaN`/`Inf`) or non-positive parameters (`rho_ref_kg_m3 <= 0`, `nu <= 0`, `b_walther <= 0`, `b_vft_k <= 0`, `c_offset_cst <= 0`, `t_min_k >= t_max_k`).
- Rejects any evaluated `rho(T) <= 0` or `nu(T) <= 0` or non-finite `mu(T)` with an actionable error message naming the offending parameter and valid bounds.

#### M1-075 Compliant Built-In Reference Oil Presets (Application Submodule)

Strictly non-proprietary standard ISO 3448 viscosity-grade midpoint references (generic VI ~97–98 mineral reference points) and the public FVA3 standard reference gear oil (zero copyrighted vendor datasheet tables; `M1-075` compliant). All presets use `t_ref_k = 288.15 K` (`15 °C`), `alpha_rho = 6.5e-4 K^-1`, `c_offset_cst = 0.7`, and valid range `273.15–413.15 K` (`0–140 °C`):

| Preset ID | Standard / Provenance (M1-075 Clean) | `nu(40 °C)` (`mm²/s`) | `nu(100 °C)` (`mm²/s`) | `rho(15 °C)` (`kg/m³`) | Valid Range (`K`) |
| --- | --- | ---: | ---: | ---: | --- |
| `ISO_VG_32` | ISO 3448 VG 32 midpoint (generic mineral VI-98) | `32.0` | `5.4` | `870.0` | `273.15–413.15` |
| `ISO_VG_46` | ISO 3448 VG 46 midpoint (generic mineral VI-98) | `46.0` | `6.8` | `875.0` | `273.15–413.15` |
| `ISO_VG_68` | ISO 3448 VG 68 midpoint (generic mineral VI-98) | `68.0` | `8.7` | `880.0` | `273.15–413.15` |
| `ISO_VG_100` | ISO 3448 VG 100 midpoint (generic mineral VI-97) | `100.0` | `11.2` | `885.0` | `273.15–413.15` |
| `FVA3` | FVA3 standard reference mineral gear oil (ISO VG 100 class) | `95.0` | `10.8` | `885.0` | `273.15–413.15` |

#### Case Schema & Run Record Integration (`scene.rs`, `saved_state.rs`)

- Add optional `oil: Option<OilSpec>` to `SceneCase` (`#[serde(default, skip_serializing_if = "Option::is_none")]`, zero change to existing cases when absent):
  - `OilSpec` accepts either `{ preset: "ISO_VG_100", temperature_k: 313.15 }` (or `temperature_c`) OR an explicit inline `law: LiquidLaw` + `temperature_k`.
  - At case validation/startup (`SceneCase::resolve_material`), evaluates `LiquidProperties` in FP64 and populates effective `density_kg_m3` and `wcsph.viscosity_pa_s` (failing loudly if both explicit conflicting values and `oil` disagree without explicit override, or using `oil` as single source of truth when `oil` is present).
  - Records `material_realized` in `run_record.json`:
    ```json
    {
      "model": "walther_d341",
      "preset": "ISO_VG_100",
      "temperature_k": 313.15,
      "temperature_c": 40.0,
      "rho_kg_m3": 870.61875,
      "nu_m2_s": 1.0e-4,
      "mu_pa_s": 0.087061875,
      "valid_range_k": [273.15, 413.15]
    }
    ```
  - Included in `saved_state.rs::case_hash` (`without_end`) so resuming a checkpoint with a different oil grade or temperature fails loudly with a hash mismatch.

---

### 2.2 Domain-Neutral `MassExchange` Core Trait & Gearbox `bearings` Module

#### Core `MassExchange` Trait (`architecture.md` §8, `crates/particlesimulation/src/mass_exchange.rs` or `pool.rs`)

```rust
/// Per-step conserved mass exchange summary returned by any MassExchange element.
#[derive(Debug, Clone, Copy, Default, PartialEq, Serialize, Deserialize)]
pub struct ExchangeStepSummary {
    pub absorbed_particles: u64,
    pub emitted_particles: u64,
    pub bypassed_particles: u64,
    pub delta_hold_up_mass_kg: f64,
    pub hold_up_mass_kg: f64,
    pub saturated: bool,
}

/// Domain-neutral source/sink/hold-up interface (architecture.md §8).
/// All mass-changing operations flow through the global MassLedger.
pub trait MassExchange {
    fn name(&self) -> &str;
    fn exchange(
        &mut self,
        ctx: &mut ExchangeContext<'_>,
        dt_s: f64,
        ledger: &mut MassLedger,
    ) -> Result<ExchangeStepSummary, ExchangeError>;
}
```

#### Gearbox Application `BearingElement` (`crates/particlesimulation/src/bearings.rs`)

Implements `MassExchange` using existing `DevicePool` `Outlet` (intake absorption) and `Emitter` (downstream discharge) primitives from `pool.rs` and `M1-124` multi-outlet/multi-emitter + `source_id` provenance:

1. **Specification (`BearingSpec`, all SI units):**
   - `name: String`, `bearing_type: BearingType` (`CRB`, `TRB`, `SRB`, `ACBB`, `DGBB`, `Journal`), `body_label: Option<String>` (provides shaft speed `omega_rad_s` from `KinematicTransform`, or fixed `omega_rad_s`).
   - `intake: Outlet` (reuses `pool::Outlet` capture geometry on feed face; particles crossing are absorbed into the bearing reservoir instead of leaving the system as external drain).
   - `exits: Vec<BearingExit>` (each has a downstream `pool::Emitter` geometry + directional split fraction `split_exit_frac`, with `sum(split_exit_fracs) == 1.0`, supporting single or dual inboard/outboard chutes and directional TRB/ACBB pumping).
   - `capacity_m3: f64` (`V_max > 0`, internal hold-up reservoir capacity).
   - `k_gravity_per_s: f64` (`k_g >= 0`, gravity drainage rate constant at `nu_ref_m2_s`), `nu_ref_m2_s: f64` (`> 0`), `k_pump_per_rad: f64` (`k_p >= 0`, speed-dependent pumping coefficient; at least one of `k_g, k_p > 0`).
   - `source_id: u8` (unique non-zero provenance tag stamped onto particles emitted from this bearing).
   - `initial_hold_up_m3: f64` (`0.0 <= V_0 <= capacity_m3`).

2. **Lumped State (`BearingState`, FP64 + `u64`):**
   - `hold_up_mass_kg: f64`, `hold_up_particles: u64` (exact integer particle count in reservoir, invariant `hold_up_mass_kg == hold_up_particles as f64 * m_p`).
   - `emit_accum_kg: Vec<f64>` (per-exit discrete emission accumulator; single scalar for 1 exit, split by `split_exit_fracs` for multi-exit).
   - Cumulative counters: `inflow_particles: u64`, `outflow_particles: u64`, `bypassed_particles: u64`, `saturated_steps: u64`, `peak_hold_up_m3: f64`.

3. **Through-Flow, Pumping, Saturation & Discrete Emission Law:**
   - **Intake & Saturation Policy:** Each particle crossing `intake` is absorbed into the reservoir if `hold_up_vol_m3 < capacity_m3` (`hold_up_mass_kg < capacity_m3 * rho`). When `hold_up_vol_m3 >= capacity_m3`, intake absorption gates off for the remainder of the step (excess stays in the fluid domain / bypasses, incrementing `saturated_steps` once per saturated step). This enforces the strict bound:
     $$0 \le V_h \le V_{\max} + \frac{m_p}{\rho}$$
   - **Through-Flow & Speed-Dependent Pumping Rate:**
     $$Q_{\text{out}}(V_h, \omega, \nu) = \left(\frac{k_g}{\nu / \nu_{\text{ref}}} + k_p |\omega|\right) V_h = k_{\text{eff}}(\omega, \nu)\, V_h$$
     Directional split across exits $j$: $Q_{\text{out},j} = f_j\, Q_{\text{out}}$ with $\sum_j f_j = 1$.
   - **Discrete Mass-Conserving Emission Accumulator:**
     - `emit_accum_kg[j] += rho * Q_out_j * dt_s`.
     - Whenever `emit_accum_kg[j] >= m_p` and `hold_up_particles > 0`:
       emit $n_{\text{emit},j} = \min\!\left(\left\lfloor \frac{\text{emit\_accum\_kg}[j]}{m_p} \right\rfloor,\ \text{hold\_up\_particles}\right)$ particles through exit `Emitter` $j$ stamped with `(bearing.source_id, t_s)`, decrementing `hold_up_particles -= n_emit_j`, `hold_up_mass_kg -= n_emit_j * m_p`, and `emit_accum_kg[j] -= n_emit_j * m_p`.

4. **Exact Global & Per-Bearing `MassLedger` Closure:**
   - Global system conservation on every step:
     $$\Delta M_{\text{fluid}} + \Delta M_{\text{hold\_up}} = M_{\text{ext\_emit}} - M_{\text{ext\_drain}} - M_{\text{captured}} - M_{\text{excluded}}$$
   - Per-bearing conservation on every step:
     $$M_{\text{in},b} = \Delta M_{\text{hold\_up},b} + M_{\text{out},b}$$
     verified to both FP64 round-off (`<= 1e-12 kg`) and exact `0`-particle integer discrepancy (`(hold_up_particles - init_hold_up_particles) - (inflow_particles - outflow_particles) == 0`).

5. **Exact `saved_state.rs` Checkpoint/Resume Serialization:**
   - Bump `saved_state::FORMAT` (`2 -> 3` or post-`M1-124` `3 -> 4`).
   - Persist every `BearingState` field bit-for-bit using IEEE-754 `f64::to_bits()` (`u64`) for `hold_up_mass_kg`, `emit_accum_kg[j]`, `peak_hold_up_m3`, and exact `u64` for `hold_up_particles`, `inflow_particles`, `outflow_particles`, `bypassed_particles`, `saturated_steps`.
   - Guarantees bit-identical restart parity (`0` ULP diff on all floats, `0` particle diff on all counters) across any mid-run `--save-every` / `--resume` boundary.

---

### 2.3 Target Casing Integration (`M1-124` + `M1-125`) & `40 °C` vs `80 °C` Sensitivity

1. **Analytic Single-Bearing Hold-Up ODE Verification:**
   - Constant feed $Q_{\text{in}}$ into an initially empty bearing ($V_h(0) = 0$) with constant $(\omega, \nu)$ satisfies:
     $$\frac{dV_h}{dt} = Q_{\text{in}} - k_{\text{eff}} V_h \implies V_h(t) = V_{\text{ss}}\bigl(1 - e^{-t/\tau}\bigr), \quad V_{\text{ss}} = \frac{Q_{\text{in}}}{k_{\text{eff}}}, \quad \tau = \frac{1}{k_{\text{eff}}}$$
   - Verified in both pure-Python preflight (`oil_presets_preflight.json`) and Rust host + GPU unit tests to `< 2.0%` steady-state hold-up match (preflight achieves `< 0.1%` at `t >= 5*tau`), `<= 1e-12 kg` mass closure every step, saturation bound at `V_max`, and bit-identical checkpoint restart.
2. **Wired Target-Casing GPU Pair (`40 °C` vs `80 °C` ISO VG 100 on RTX A2000 12 GB):**
   - Reuses `M1-124`'s `2.0 mm` sparse target casing (`~975.5 MiB` VRAM, `11,312.5 MiB` A2000 headroom, `c0 = 172.79 m/s`, `h = 3.0 mm`), replacing fixed constant fluid properties with `oil: { preset: "ISO_VG_100", temperature_c: 40.0 | 80.0 }` and wiring `BearingElement` intake/discharge onto the bearing feed/chute interfaces.
   - **Acoustic vs Viscous `dt` Limiter Check (computed in `oil_presets_preflight.json`):**
     - `dt_acoustic = 0.41 * h / (1.1 * c0) = 6.471 µs` (`2.0 mm`) / `4.854 µs` (`1.5 mm`).
     - At `40 °C` (`ISO_VG_100`, `nu = 100.0 mm²/s`): `dt_viscous = 0.125 * h^2 / nu = 11,250 µs` (`2.0 mm`) / `6,328 µs` (`1.5 mm`) — **strictly acoustic-limited** (`dt_viscous / dt_acoustic > 1,300×`).
     - At `80 °C` (`ISO_VG_100`, `nu = 19.61 mm²/s`): `dt_viscous = 57,375.3 µs` (`2.0 mm`) — **strictly acoustic-limited** (`> 8,800×` above `dt_acoustic`).
     - Consequently, the `40 °C` vs `80 °C` viscosity sensitivity pair incurs **zero viscous-CFL step-count penalty** on RTX A2000 (`~1.72 GPU-h/s` per run at `2.0 mm`).

---

## 3. Explicit Precision Boundary Table (Decision 0037 Precision Bar, SI Units)

| Data / Computation Domain | Precision | Module / Location | SI Units & Invariant |
| --- | --- | --- | --- |
| Oil curves (`WaltherD341`, `Vft`, `rho(T)`, `mu(T)`) | **FP64 (`f64`)** | `materials.rs` (host init & diagnostics) | `K`, `kg/m^3`, `m^2/s`, `Pa s`; anchor fit reproduction `< 1e-12` relative error, monotonic `d(nu)/dT < 0`. |
| Bearing hold-up reservoir (`hold_up_mass_kg`, `emit_accum_kg`, `Q_out`) | **FP64 (`f64`) + `u64`** | `bearings.rs` (`BearingState`) | `kg`, `m^3`, `m^3/s`, `rad/s`; exact integer particle count invariant + `<= 1e-12 kg` mass closure. |
| Global `MassLedger` & per-bearing counters | **FP64 (`f64`) + `u64`** | `pool.rs`, `mass_exchange.rs`, `kernels/pool.cu` (`-fmad=false`) | `kg`, particle counts; `ledger_closes_every_step == true`, `0`-particle discrepancy. |
| Checkpoint/resume serialization (`saved_state.rs`) | **Bit-exact `u64` (IEEE-754 `f64::to_bits()`)** | `saved_state.rs` | Bit-identical restart (`0 ULP` diff on floats, `0` diff on `u64` counters). |
| Canonical particle state (`x, y, z, vx, vy, vz, rho`) | **FP64 (`f64`)** | `DeviceParticles`, `ps_wcsph_integrate*` | `m`, `m/s`, `kg/m^3`; zero secular drift over `10^5–10^6` steps. |
| Fluid-fluid & wall-map viscous/pressure rates | **FP32 (`float`)** | `kernels/listless_slim.cu`, `kernels/wall_map_fast.cu` | `mu_pa_s` / `nu_m2_s` cast to `f32` once at step/solver init; validated in `M1-115` & `M1-122`. |
| Narrow-band `4×4×4` sparse `WallMap` tables | **FP16 (`__half` / `u16`)** | `wall_map/sparse.rs`, `wall_map_fast_sparse_half.ptx` | Decoded to FP32 in registers before trilinear interpolation (`0 B` spill). |

---

## 4. Recommended 3-Stage Atomic Execution Plan for `M1-125`

1. **Stage 1 — `materials` Library, Case Schema & `run_record.json` Provenance (CPU-Only):**
   - Implement `crates/particlesimulation/src/materials.rs` (`LiquidModel`, `LiquidLaw::{Constant, WaltherD341, Vft}`, linear `rho(T)`, loud validation, M1-075-clean presets `ISO_VG_32/46/68/100` & `FVA3`).
   - Wire optional `oil: Option<OilSpec>` into `SceneCase`, `run_record.json` (`material_realized`), and `saved_state.rs::case_hash`.
   - Host unit tests: anchor reproduction (`<= 1.0%`, exact `< 1e-12`), monotonicity, out-of-range/`T <= T0`/`NaN`/`Inf` loud rejection, `cargo test --workspace`, `cargo deny --locked check licenses`.
2. **Stage 2 — `MassExchange` Core Trait, `bearings` Lumped Sub-Model & Checkpoint Parity (CPU + Targeted GPU Tests):**
   - Implement `MassExchange` core trait (`architecture.md` §8) and `crates/particlesimulation/src/bearings.rs` (`BearingElement`, intake `Outlet` gating, saturation cap `V_max`, pumping law `Q_out(V_h, omega, nu)`, discrete particle accumulator, multi-exit `split_exit_fracs`, `source_id` provenance).
   - Wire into `MassLedger` and `saved_state.rs` checkpoint/resume (`FORMAT` bump, bit-exact `f64::to_bits()`).
   - Host + GPU unit tests (`cargo test --workspace --features gpu`): analytic ODE steady-state match (`<= 2.0%`), `<= 1e-12 kg` & `0`-particle closure, saturation clamping, bit-identical mid-run checkpoint restart, and `ptxas -v --gpu-name=sm_86` `0 B` spill check.
3. **Stage 3 — Wired Target-Casing Bearing Hold-Up & `40 °C` vs `80 °C` GPU Verification Pair (RTX A2000 12 GB):**
   - Freeze `validation/runs/M1-125/RULES.md` (after `M1-124` closes).
   - Run the wired `2.0 mm` target-casing bearing hold-up & `40 °C` vs `80 °C` ISO VG 100 sensitivity pair on RTX A2000 (`gq run -c gpu.a2000`, resumable `--save-every 0.1` legs).
   - Render inline 2D particle slices (`40 °C` vs `80 °C`) via `scripts/render_2d_slices.py`, evaluate all 8 gates with `verify_m1_125.py --evaluate`, and publish `SUMMARY.md`, `result.json`, SHA-256 manifest, and `review/index.html` entry.
