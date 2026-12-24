# M1-124 — Offline Architecture Blueprint & Precision Boundary Contract

**Authorship & status:** LLM-built (R26/A135), not expert-reviewed. 100% offline preparation blueprint (zero GPU, zero `crates/`/`kernels/` edits in this assignment).
**Codebase basis:** `main` at `738fad975628d33e55205a2a28dbbf35be30adb4`, aligned with the post-`M1-123` `wcsph/` & `wall_map/` module decomposition ([validation/runs/M1-123/ARCHITECTURE_PLAN.md](../M1-123/ARCHITECTURE_PLAN.md)).
**Backlog item & decisions:** [M1-124](../../../backlog/items/M1-124.md), [Decision 0006](../../../docs/decisions/0006-target-system-design-constraints.md), [Decision 0015](../../../docs/decisions/0015-sub-particle-component-models.md), [Decision 0026](../../../docs/decisions/0026-target-casing-srb.md), [Decision 0035](../../../docs/decisions/0035-sub-dp-multibody-pinch-relief.md), proposed Decision 0037 (Engineering Quality Bar).
**Standing defaults disclosure:** Until the operator supplies CAD or dimensions (`target-casing-srb-dims`), `M1-124` uses the parametric defaults in [validation/data/target_casing_srb/baseline_params.csv](../../data/target_casing_srb/baseline_params.csv) (`ISO 15 22220 SRB`, `420 × 440 × 260 mm` interior, `1000 rpm`, `2 + 2 L/min` `IN_L`/`IN_R`, DN25 `OUT`, `h_oil_init = 90 mm`, `h_oil_max = 180 mm`).

---

## 1. Domain-Neutral Core vs Application Layer (`architecture.md` §2.1)

Per `architecture.md` §2.1 and Decision 0006 ("cases are data, not code paths"), every solver extension in `M1-124` keeps the simulation engine strictly domain-neutral:

| Layer | Owns | Must NOT Contain |
| --- | --- | --- |
| **Domain-neutral core (`crates/particlesimulation/src/`, `kernels/`)** | `PlanetaryBody` / `KinematicTransform` (general 2-level rigid-body kinematics), instanced prototype `WallMap` / `SparseWallData`, general revolved/CSG `WallShape` & non-box `Housing`, close-clearance `ContactExemption` validation, multi-emitter/multi-outlet `DevicePool`, `pool_capacity` headroom & `max_holdup_level_m` flooding flag, per-slot `source_id: u8` & `birth_time_s: f32` provenance in `MassLedger`. | Hard-coded SRB designations (`22220`), gearbox casing names (`CASING.png`), `IN_L`/`IN_R` port labels, or bearing-specific physics branches. |
| **Application layer (`validation/data/target_casing_srb/` builder + `scripts/render_2d_slices.py`)** | Parametric ISO 15 SRB + `CASING.png` JSON case generator (Tier A single-SRB rig & Tier B full target casing), W33 groove / drain chute / flanged `OUT` layout construction, and axial `y–z` (`r–z`) + radial `x–y` slice overlays. | Direct CUDA/GPU buffer management or solver physics loops. |

---

## 2. Status of `M1-113` Audited Gaps (Gap #7 Already Resolved)

Of the 8 bounded extensions audited in [M1-113](../../../backlog/items/M1-113.md):

- **ALREADY DONE — `M1-113` Gap #7 (Narrow-band sparse `WallMap`):** Implemented and verified in `M1-116` Phase 1 (`crates/particlesimulation/src/wall_map/sparse.rs`, `4×4×4` brick-sparse `f16` maps via `WALL_MAP_FAST_SPARSE_HALF_PTX`). Measured on RTX A2000 12 GB in [validation/runs/M1-116/phase1/comparison.json](../M1-116/phase1/comparison.json):
  - `scale_casing20mm_sparse_f16`: `676 MiB` peak VRAM (`387.5 MiB` wall maps, `3.91×` vs dense `f16` / `7.83×` vs dense `f32`), `30.64 M ps/s`.
  - `scale_casing15mm_sparse_f16_1000steps`: `1,014` steps at `1,412 MiB` peak VRAM (`768.2 MiB` wall maps, `4.58×` vs dense `f16` / `9.15×` vs dense `f32`), `25.93 M ps/s`, `0` housing leaks, `acceptance.pass = true`.
- **7 Remaining Bounded Extensions:** Detailed at symbol level in §3 below.

---

## 3. Symbol-Level Blueprint for the 7 Remaining Extensions

### Extension 1 — `MAX_BODIES` Lift (`64 -> 256`) & Instanced Prototype `WallMap`s

- **Current constraint (`738fad9`):**
  - `crates/particlesimulation/src/case.rs:23, 223` and `scene.rs:120-121`: `pub const MAX_BODIES: usize = 64;` rejects the `78` moving bodies of the dual-SRB casing (`72` barrel rollers + `2` inner rings + `2` cages + quill shaft + central gear).
  - `crates/particlesimulation/src/wcsph.rs:1868-1920` (post-`M1-123` `wcsph/device_types.rs`) and `kernels/wall_map_fast.cu:42-98`: `WallMapPackSparseF32` packs `PS_MAX_WALL_BODIES = 8` descriptors by value into `cmem[0]` (`192 B/body`; `cmem[0]` kernel-argument limit is `4 KiB`). Packing `78` bodies by value would exceed `cmem[0]` (`15 KiB`), and building `72` separate dense/sparse maps for identical barrel rollers would waste VRAM (`507.7 MiB` dense `f32` vs `2.35 MiB` for 1 instanced sparse `f16` prototype at `1.0 mm`).
- **Bounded design:**
  1. Raise `MAX_BODIES` to `256` in `case.rs:23` (and `BodyLoads` / `WallLoadReduceScratch` sizing in `wcsph/device_types.rs`).
  2. Add optional `prototype_id: Option<String>` on `BodySpec` (`case.rs:109`). In `scene.rs:657` (`build_wall_maps`), build each unique `prototype_id` `SparseWallData` **once** on host/device and bind all instances to the same `(map_ptr, reach_bits_ptr, central_ptr, block_table_ptr)` with distinct `group` IDs and per-instance poses `(R_i(t), x_c,i(t), omega_i(t))`.
  3. In `wcsph/device_types.rs`, `wcsph/launch_wall_map.rs`, and `kernels/wall_map_fast.cu`:
     - Keep the existing by-value `WallMapPackSparseF32` fast path for `count <= PS_MAX_WALL_BODIES` (`<= 8`, zero regression on `mixed_2mm` / FZG C-PT).
     - Add a device-buffer descriptor path (`const WallMapBodySparseF32 *bodies_dev, unsigned int body_count`) for `count > PS_MAX_WALL_BODIES`, augmented with a per-body bounding sphere `(cx_rel, cy_rel, cz_rel, r_bound_plus_2h_sq)` in FP32 so each fluid particle skips distant rollers in `6` FP32 flops before touching `block_table` or `map`.
     - Companion `WallMapGuardBodySparse` array uploaded to device memory for `ps_wall_map_guard_pushback_f64` when `count > PS_MAX_WALL_BODIES`.
- **VRAM impact (`preflight_budget.json`):** `72` identical ISO `22220` barrel rollers share `1` sparse `f16` prototype (`0.64 MiB` at `2.0 mm`, `1.28 MiB` at `1.5 mm`, `2.35 MiB` at `1.0 mm`).

### Extension 2 — Compound Planetary + Tilted-Axis Kinematics (`PlanetaryBody` / `KinematicTransform`)

- **Current constraint (`738fad9`):**
  - `crates/particlesimulation/src/kinematics.rs:12-114`: `RotatingBody` only rotates about a fixed axis through a fixed `origin_m`.
  - `case.rs:186`: `BodySpec::motion()` hard-codes `axis: [0.0, 0.0, 1.0]`.
  - `wcsph.rs:2949` (post-`M1-123` `wcsph/launch_wall_map.rs`): `map_pose_at(&self, map, t)` returns `(R, origin, omega)` assuming stationary `origin` (`v_c = 0`).
- **Bounded design:**
  1. Introduce a domain-neutral `KinematicTransform` in `kinematics.rs` representing any rigid body at time `t` (FP64):
     $$\bigl(\mathbf{R}(t),\ \vec{x}_c(t),\ \vec{v}_c(t),\ \vec{\omega}_{\text{total}}(t),\ \vec{\alpha}_{\text{total}}(t),\ \vec{a}_c(t)\bigr)$$
     with rigid-body point velocity $\vec{v}(\vec{x}, t) = \vec{v}_c(t) + \vec{\omega}_{\text{total}}(t) \times (\vec{x} - \vec{x}_c(t))$.
  2. Add `PlanetaryBody` alongside `RotatingBody` in an enum `BodyMotion { Fixed, Rotating(RotatingBody), Planetary(PlanetaryBody) }`:
     - Carrier (orbital) frame rotating at $\vec{\omega}_c(t) = \omega_c(t)\hat{a}_c$ about carrier origin $\vec{x}_0$ (angle $\theta_c(t)$).
     - Local body centre offset $\vec{r}_{c,0}$ in carrier frame -> world centre $\vec{x}_c(t) = \vec{x}_0 + \mathbf{R}_c(t)\vec{r}_{c,0}$, linear velocity $\vec{v}_c(t) = \vec{\omega}_c(t) \times (\vec{x}_c(t) - \vec{x}_0)$, linear acceleration $\vec{a}_c(t) = \vec{\alpha}_c(t) \times (\vec{x}_c - \vec{x}_0) + \vec{\omega}_c \times \vec{v}_c$.
     - Local spin axis $\hat{a}_{r,0}$ tilted by $\pm\alpha$ in carrier frame -> world spin axis $\hat{a}_r(t) = \mathbf{R}_c(t)\hat{a}_{r,0}$, total orientation $\mathbf{R}(t) = \mathbf{R}_c(t)\mathbf{R}_{\text{tilt}}\mathbf{R}_{\text{spin}}(\theta_{r,\text{rel}}(t))$, total angular velocity $\vec{\omega}_{\text{total}}(t) = \vec{\omega}_c(t) + \omega_{r,\text{rel}}(t)\hat{a}_r(t)$, total angular acceleration $\vec{\alpha}_{\text{total}}(t) = \vec{\alpha}_c(t) + \alpha_{r,\text{rel}}(t)\hat{a}_r(t) + \vec{\omega}_c(t) \times (\omega_{r,\text{rel}}(t)\hat{a}_r(t))$.
  3. Wire `KinematicTransform` into `wcsph/launch_wall_map.rs` (`map_pose_at`, `build_body_sparse_f32`, `build_guard_body_sparse`), adding `vcx, vcy, vcz` (FP32) and `acx, acy, acz` (FP32) to `WallMapBodyF32` in `kernels/wall_map_fast.cu` (and FP64 `vx, vy, vz` in `WallMapGuardBody` and `ps_wall_kinematics`).
  4. **Pure-rolling SRB verification invariant (unit-tested in host + GPU):**
     $$\gamma = \frac{D_w \cos\alpha}{D_p},\quad \omega_c = \frac{\omega_i}{2}(1 - \gamma),\quad \omega_{r,\text{rel}} = -\frac{\omega_i D_p}{2 D_w}(1 - \gamma^2)$$
     requiring $|v_{\text{outer}}| = |\omega_c r_o + \omega_{r,\text{rel}}(D_w/2)| < 10^{-12}\text{ m/s}$ and $|v_{\text{inner}} - \omega_i r_i| < 10^{-12}\text{ m/s}$ across all 72 rollers and a full carrier revolution.

### Extension 3 — Revolved / CSG / Stepped-Casing `WallShape` & Non-Box `Housing`

- **Current constraint (`738fad9`):**
  - `crates/particlesimulation/src/wall_map.rs:46-58` (post-`M1-123` `wall_map/shape.rs`): `WallShape` only supports `Outside`, `Box`, `Cylinder`, `OutsideCylinder`, and `InvoluteGear`.
  - `scene.rs:82`: `SceneCase.housing` is a plain rectangular `Housing { size_m: [f64; 3] }`.
- **Bounded design:**
  1. Extend `WallShape` in `wall_map/shape.rs` with two domain-neutral analytic primitives:
     - `RevolvedProfile { axis_origin: [f64; 3], axis_dir: [f64; 3], profile_rz: Vec<[f64; 2]>, outside: bool }` — exact 3D solid of revolution (covers crowned barrel rollers $r_{\text{roller}}(s)$, spherical outer raceways $R_s$, double-grooved inner rings, stepped hollow quill shaft, and revolved bearing housings).
     - `Csg { op: CsgOp, children: Vec<WallShape> }` (`Union`, `Intersect`, `Subtract`) — composes stepped interior cavities, L-shaped `IN_L`/`IN_R` drilled oilways, bearing drain chutes, and the bottom-left flanged `OUT` pipe without any casing-specific code.
  2. Support ray-interval intersection (`ray_intervals(&self, origin, dir)`) on `RevolvedProfile` and `Csg` so they feed the existing closed-form Wendland C2 ray integrator (`wall_map/integrate.rs::exact_sample`) and `4×4×4` sparse `f16` brick builder (`wall_map/sparse.rs::build_sparse_map`) directly.
  3. Generalize `Housing` in `scene.rs` to an enum or optional `wall_shape: Option<WallShape>` (defaulting to `WallShape::Outside { lo: [0;3], hi: size_m }` for 100% backward compatibility with existing JSON cases).

### Extension 4 — Close-Contact Rolling-Element Validation & `wall_map_pinch_relief` Interaction

- **Current constraint (`738fad9`):**
  - `scene.rs:124-137`: `SceneCase::validate()` rejects any two non-box bodies closer than `2h` unless `validate_meshing_pair` approves them. SRB rollers sit `0.080 mm` (`0.04–0.08 dp`) from the raceways and `1.16–5.31 mm` from cage/neighbours.
- **Bounded design:**
  1. Add a domain-neutral `ContactExemption` (e.g. `RollingAssembly { body_labels: Vec<String>, min_clearance_m: f64, check_steps: u32 }`) to `SceneCase::validate()`. Verification samples `KinematicTransform` over one full carrier revolution (`check_steps >= 64`) and checks zero solid-solid penetration (`signed_distance >= -1e-6 m`) without requiring `2h` fluid separation.
  2. **Explicit Interaction Analysis with Decision 0035 `wall_map_pinch_relief`:**
     - Like FZG C-PT tooth flanks (`0.56 µm` backlash), SRB roller-to-raceway contacts (`80 µm` CN radial clearance) are sub-`dp` (`<< 1.0–2.0 mm`) with opposing wall normals ($\vec{G}_1 \approx -\vec{G}_2 \implies \phi_{\text{pinch}} \to 1$, $w_{\text{pinch}} = 1$).
     - Decision 0035's four mechanisms apply directly without modification:
       1. Floored-wall Riemann cavitation jump prevents `-10 MPa` trailing-side suction behind orbiting rollers.
       2. Opposing-wall pinch gate (`w_pinch = clamp((phi_pinch - 0.35) / 0.30, 0, 1)`) replaces raw `D_crush` with net-gradient flux + acoustic relaxation `-w_pinch * (p / c0) * M_sum` and blends positive pressure mirroring, preventing hydraulic-lock torque spikes at roller-raceway lines.
       3. Multi-body `ksum` solid-overlap cap prevents `density_reset_two_sided` from ratcheting `rho` upward where roller and raceway `2h` halos overlap.
       4. Simultaneous 2-body `wall_map_guard` wedge pushback (`ps_wall_map_guard_wedge_f64`) resolves trapped particles between roller and raceway in one minimum-norm step (`<= 0.5 dp` along the open axial/circumferential escape direction) instead of sequential ping-pong.
     - **Required extension in `wall_map_fast.cu`:** ensure `ps_wall_map_guard_wedge_f64` works over the `count > PS_MAX_WALL_BODIES` device-buffer body list (tracking the two deepest-penetrating active bodies per particle).

### Extension 5 — Multi-Inlet Fixed Supply (`IN_L` + `IN_R`), Head-Driven `OUT`, `pool_capacity` Headroom & Flooding Flag

- **Current constraint (`738fad9`):**
  - `scene.rs:69-90`: `SceneCase` exposes only a single `circulation: Option<Circulation>` (one `Window`, one optional `ReturnFlow`).
  - `scene.rs:664`: `PoolLayout::new(n, n)` allocates **zero spare slots** above initial particle count `n`, so any transient net hold-up (`Q_in > Q_out`) immediately saturates the pool!
  - `pool.rs:470`: `DevicePool::new` already accepts slices `&[Emitter]`, `&[Outlet]`, and `&[LevelGauge]`.
- **Bounded design:**
  1. Add domain-neutral optional fields on `SceneCase` (`#[serde(default, skip_serializing_if = "Vec::is_empty")]`): `emitters: Vec<Emitter>`, `outlets: Vec<Outlet>`, `level_gauges: Vec<LevelGauge>`, `pool_capacity: Option<u32>` (default `n_initial`, or `>= 1.35 * n_initial` for open-flow cases), and `max_holdup_level_m: Option<f64>` (Decision 0006 flooding guard, e.g. `0.180 m`).
  2. Wire `emitters` and `outlets` directly into `DevicePool::new` with `PoolLayout::new(n_initial, capacity)`. For `IN_L` / `IN_R`, each `Emitter` enforces fixed prescribed volumetric flow (`2.0 L/min` each) with a linear spin-up ramp; `OUT` is a head-driven `Outlet` plane (never forced to match `Q_in_L + Q_in_R`; optional Decision 0015 orifice discharge calibration if needed).
  3. On every gauge readback, evaluate `flooding_flagged |= observed_level_m > max_holdup_level_m`, record `h_oil_max_observed_m`, and persist `MassLedger` + `EmissionSchedule` + `flooding_flagged` in `saved_state.rs` checkpoints for bit-identical multi-leg resume.

### Extension 6 — Per-Slot `source_id` (`u8`) & `birth_time_s` (`f32`) Provenance

- **Current constraint (`738fad9`):**
  - `pool.rs:420-430`: `DevicePool` stores `ids: CudaSlice<u64>`, but no `source_id` or `birth_time_s`.
- **Bounded design:**
  1. Add two compact SoA device buffers to `DevicePool`: `source_id: CudaSlice<u8>` (`1 B/slot`: `0 = initial_sump`, `1..=255 = emitter index + 1`) and `birth_time_s: CudaSlice<f32>` (`4 B/slot`; total `5 B/slot` = `< 15 MiB` at `3M` slots).
  2. Initialize active initial-fill slots to `(source_id = 0, birth_time_s = 0.0)`. On emission (`ps_pool_emit` in `kernels/pool.cu`), stamp `(emitter_idx + 1, (float)t_s)`.
  3. On drain (`ps_pool_drain_and_count` in `kernels/pool.cu`), atomically increment `drained_by_source[source_id]` (`u64`) and accumulate residence-time sums `residence_sum_s[source_id]` (`f64`) per outlet.
  4. Include `source_id` and `birth_time_s` (and `drained_by_source`) in `saved_state.rs` checkpoint/resume and state snapshots so Gate 7 provenance conservation (`sum(active_by_source) + sum(drained_by_source) == initial_sump + emitted_IN_L + emitted_IN_R - excluded`) closes to `0` particles across restarts.

### Extension 7 — Axial `y–z` (`r–z`) Slice & SRB Visualization (`scripts/render_2d_slices.py`)

- **Current constraint (`738fad9`):**
  - `scripts/render_2d_slices.py:275-480`: only implements `draw_geometry_xy()` and `draw_geometry_xz()`.
- **Bounded design:**
  1. Add `draw_geometry_yz()` rendering the axial `y–z` (`r–z`) cross-section matching `docs/reference/CASING.png` orientation (horizontal shaft axis `z`, vertical `y` with gravity `-y`): stepped casing outline, `IN_L`/`IN_R`/`OUT` port markers, central gear, quill shaft, bearing rings, and projected barrel rollers.
  2. Support colouring particles by `source_id` (`initial_sump`, `IN_L`, `IN_R`) alongside velocity magnitude, paired with radial `x–y` slices at the gear mid-plane and SRB row planes (`z = z_b ± z_c`) to satisfy operator ruling `review-2d-particle-figures`.

---

## 4. Explicit Precision Boundary Table (Decision 0037 Precision Bar, SI Units)

| Data / Computation Domain | Precision | Location | Invariant / SI Unit Contract |
| --- | --- | --- | --- |
| Canonical particle state (`x, y, z, vx, vy, vz, rho`) | **FP64 (`f64`)** | `DeviceParticles`, `ps_wcsph_integrate*`, `saved_state.rs` | `[m]`, `[m/s]`, `[kg/m^3]`; zero secular drift over `10^5–10^6` steps. |
| Compound SRB kinematics (`R(t), x_c(t), v_c(t), omega_total(t), alpha_total(t)`) | **FP64 (`f64`)** | `kinematics.rs`, `wcsph/launch_wall_map.rs`, `ps_wall_map_guard_pushback_f64` | Pure-rolling slip residual `< 1e-12 m/s` over full revolution; relative offsets `(x_grid - x_c)` subtracted in FP64 before FP32 cast. |
| `MassLedger`, hold-up volume, `Q_in`/`Q_out` & provenance counts | **FP64 / `u64`** | `pool.rs`, `kernels/pool.cu` (`-fmad=false`) | Exact `0`-particle ledger & `source_id` closure every step (`[kg]`, `[m^3]`, `[m^3/s]`). |
| Fluid-fluid & multi-body wall-map rates, sums, shift | **FP32 (`float`)** | `kernels/listless_slim.cu`, `kernels/wall_map_fast.cu` | Relative coordinates in FP32; validated in `M1-115` & `M1-122`. |
| Instanced `4×4×4` narrow-band sparse roller & casing `WallMap`s | **FP16 (`__half` / `u16`)** | `wall_map/sparse.rs`, `wall_map_fast_sparse_half.ptx` | Decoded to FP32 in registers before trilinear interpolation (`max |ΔS| <= 2.5e-4`, `0 ULP` dense-vs-sparse parity). |
| Per-slot provenance metadata (`source_id`, `birth_time_s`) | **`u8` / FP32 (`f32`)** | `DevicePool` (`pool.rs`, `kernels/pool.cu`) | `5 B/slot`; `birth_time_s` `[s]` sufficient to `< 1 µs` over `10 s` runs; drained residence sums accumulated in FP64. |

---

## 5. Recommended 3-Stage Atomic Execution Plan for `M1-124`

1. **Stage 1 — Instanced Bodies, Compound Kinematics, Revolved/CSG `WallShape` & Tier A Proof:**
   - Implement Extensions 1–4 (`MAX_BODIES = 256` + instanced sparse `f16` `WallMap`s + device-buffer descriptor path with bounding-sphere cull, `PlanetaryBody`/`KinematicTransform`, `RevolvedProfile`/`Csg` `WallShape`, `RollingAssembly` validation + `wall_map_pinch_relief` wedge compatibility).
   - Host + GPU unit tests (`>64` instanced bodies, pure-rolling residual `< 1e-12 m/s`, sparse revolved/CSG containment) + `ptxas -v --gpu-name=sm_86` `0 B` spill gate.
   - Run **Tier A** isolated single ISO `22220` SRB at `1.0 mm` (`~1.07 GPU-h/s`, `~877 MiB` VRAM on RTX A2000 12 GB).
2. **Stage 2 — Multi-Inlet/Outlet Pool, Flooding Guard, Provenance & Axial `r–z` Slices:**
   - Implement Extensions 5–7 (`emitters`/`outlets`/`pool_capacity`/`max_holdup_level_m` in `SceneCase`, `source_id`/`birth_time_s` in `DevicePool` + `saved_state.rs` checkpoint/resume, `draw_geometry_yz()` in `scripts/render_2d_slices.py`).
   - Host + GPU unit tests (multi-inlet/outlet `MassLedger` closure, `source_id` conservation, checkpoint/resume bit-identity).
3. **Stage 3 — Tier B Full Target 3D Casing GPU Runs & Steady-State Hold-Up Verdict:**
   - Freeze `validation/runs/M1-124/RULES.md` (confirming `geometry_basis`: `standing_defaults_m1_113` or `operator_supplied`).
   - Run **Tier B** full target 3D casing (`CASING.png`) at `2.0 mm` (and `1.5 mm` refinement) on RTX A2000 12 GB in resumable legs (`--save-every 0.1`) through steady-state hold-up verification (`|Q_out - Q_in| / Q_in <= 10%`, `h_oil <= h_oil_max`, `0` housing leaks).
   - Render axial `r–z` + radial `x–y` 2D particle slices, run `verify_m1_124.py --evaluate`, and publish `SUMMARY.md`, `result.json`, and `review/index.html` entry.
