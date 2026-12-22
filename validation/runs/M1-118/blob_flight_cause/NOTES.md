# Root-Cause Diagnosis of `blob_flight` 1.685 dp Miss (M1-118)

LLM-built (R26/A85), not expert-reviewed. **100 % offline, zero-GPU, zero-solver-edit** diagnosis from the archived 10-layer binary state trajectories (`8 000` particles, `21` states at `t = 0.000..0.300 s`) and exact `kernels/wcsph.cu` / `crates/particlesimulation/src/wcsph.rs` equations.

- **Headline verdict:** `blob_flight`'s `worst_place_off_spacings = 1.684564 dp` (locked `morris`, limit `1.0 dp`) and `1.511920 dp` (`monaghan_central`) misses are **not** velocity-driven deformation or particle ejection. Over **95–100 %** of the particle displacement is **direct non-advective particle shifting (`ps_particle_shift`)** initiated at step 0 on the subsurface ring (`1 dp` inside the free surface) by two coupled solver defects:
  1. **Non-Galilean-invariant lab-frame speed `|v_i|`** (`2.0 m/s` at `t = 0`, rising to `3.56 m/s` at `t = 0.3 s`) in `D = A h |u_i| dt` (`kernels/wcsph.cu:667`) drives shifting even on a rigid translating block (`u_i - u_j = 0`).
  2. **Subsurface free-surface cutoff leakage (`SHIFT_SURFACE_HI = 0.90`):** with `h = 1.5 dp` (`2h = 3.0 dp`), the subsurface ring (`d_edge = 1`) has kernel completeness `Gamma = 0.9868` (faces) and `0.9705` (corners) — strictly above `0.90` — so `particle_shift_impl` does **not** project out its outward normal shift even though its `2h` support extends outside the block. Layer 1 is pushed outward by `2.893e-3 dp/step` on faces (`4.086e-3 dp/step` at corners) directly into Layer 0 (`Gamma = 0.7529 < 0.90`, normal shift projected to `0`), forcing Layer 1 to swap past Layer 0, rounding the corners, and triggering a 3D `z`-dislocation at `t ~ 0.10 s`.
- **Secondary step-0 defect & COM offset (`0.064873 dp`):** both Riemann density dissipation (`dP = (p_i - p_j) + rho_bar g.(r_j - r_i)`) and `delta`-SPH (`psi = (rho_j - rho_i) - rho_0 g.(r_j - r_i)/c_0^2`) assume hydrostatic equilibrium instead of free fall, injecting `+12.05 Pa/step` at the bottom face (`j = 0`) and `-12.05 Pa/step` at the top face (`j = 19`) at step 0. This breaks top–bottom symmetry (`V_bottom < V_top`), creating a persistent net downward non-conservative shift `sum(s_y)/N < 0` that accounts for **`84.3 %` (`-0.05468 dp`)** of the `-0.06486 dp` vertical COM error, while symplectic Euler kick–drift (`-0.5 g dt t / dp`) accounts for the remaining **`15.5 %` (`-0.01003 dp`)** (reconstructed sum `-0.06471 dp`, residual `0.00015 dp`; COM velocity error is `< 1.4e-6 mm/s`).

![2D particle spatial slices in the COM frame comparing locked morris and monaghan_central at t = 0.000, 0.150, 0.300 s, pressure slices at t = 0.015 and 0.300 s, and the advective-vs-shifting displacement budget](slices_blob_flight.png)

---

## 1. Exact Reproduction & Archived Bit-Identity

Basis: all `8 000` fluid particles across `21` saved states (`state_0000.bin`..`state_0020.bin`, `t = 0.000..0.300 s`, `dp = 5 mm`, `h = 7.5 mm`, `dt = 34.0909 us`, `8 800` steps), judged by `validation/metrics/small_set/judges.py:flight()` and reproduced independently by `analyse.py` (max absolute difference `< 1e-12` on every headline metric).

| Archived run (data folder `validation/runs/M1-118/...`) | Scheme | `worst_place_off` `[dp]` | `centre_off_parabola` `[dp]` | `> 1.0 dp` at `0.3 s` | `rms_place_off` `[dp]` | `p` range `[Pa]` | States SHA-256 (first 16 hex) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `full_set_options/control/blob_flight` | locked `morris` | `1.684564` | `0.064873` | `97` (`1.21 %`) | `0.435107` | `[-1292.9, +1431.8]` | `f7de9c1a80d08d93` |
| `full_set_options/full/blob_flight` | locked `morris` + 3 opts | `1.684564` | `0.064873` | `97` (`1.21 %`) | `0.435107` | `[-1292.9, +1431.8]` | `f7de9c1a80d08d93` (bit-identical) |
| `central_set/run1/blob_flight_without` | locked `morris` | `1.684564` | `0.064873` | `97` (`1.21 %`) | `0.435107` | `[-1292.9, +1431.8]` | `f7de9c1a80d08d93` (bit-identical) |
| `central_set/run1/blob_flight_with` | `monaghan_central` | `1.511920` | `0.064203` | `86` (`1.08 %`) | `0.425497` | `[-1312.9, +1433.0]` | `79ba97dc40764631` |

All three locked `morris` runs (`control`, `full`, `central_without`) have bit-identical state trajectories and probe CSVs (`record_probes.csv` SHA-256 verified in `summary.json`).

---

## 2. Spatial, Temporal & Advective-vs-Shifting Anatomy

### 2.1 Time evolution (`morris` vs `monaghan_central`)

Basis: `8 000` particles, COM-frame displacement `total_disp = (x_i(t) - x_i(0) - (x_com(t) - x_com(0))) / dp`, decomposed into trapezoidal velocity integral `vel_disp = integral_0^t (v_i - v_com) dt / dp` and non-advective shift `shift_disp = total_disp - vel_disp`.

| `t [s]` | `morris` worst `[dp]` | `morris` RMS `[dp]` | `morris` `>1 dp` | `morris` RMS vel `[dp]` | `morris` RMS shift `[dp]` | `morris` `z` RMS `[dp]` | `central` worst `[dp]` | `central` `>1 dp` | `morris` `p_min..p_max [Pa]` |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `0.000` | `0.0000` | `0.0000` | `0` | `0.0000` | `0.0000` | `0.0000` | `0.0000` | `0` | `0 .. 0` |
| `0.015` | `0.7969` | `0.0986` | `0` | `0.0152` | `0.1073` | `0.0000` | `0.7968` | `0` | `-41 .. +472` |
| `0.060` | `0.9490` | `0.2004` | `0` | `0.0326` | `0.2129` | `0.0000` | `0.9497` | `0` | `+30 .. +1432` |
| `0.090` | `0.9552` | `0.2477` | `0` | `0.0301` | `0.2570` | `0.0012` | `0.9555` | `0` | `-31 .. +306` |
| `0.120` | `1.0021` | `0.2732` | `1` | `0.0385` | `0.2843` | `0.0534` | `1.0036` | `2` | `-1293 .. +13` |
| `0.150` | `1.0669` | `0.3120` | `16` | `0.0490` | `0.3248` | `0.0967` | `1.0292` | `10` | `-667 .. -8` |
| `0.180` | `1.1095` | `0.3579` | `39` | `0.0655` | `0.3738` | `0.1206` | `1.2755` | `36` | `+3 .. +721` |
| `0.240` | `1.4481` | `0.4032` | `80` | `0.0820` | `0.4215` | `0.1550` | `1.3075` | `77` | `-25 .. +265` |
| `0.300` | `1.6846` | `0.4351` | `97` | `0.0997` | `0.4564` | `0.1821` | `1.5119` | `86` | `-563 .. -6` |

Key observations:
- **Immediate shift-driven jump (`0 -> 15 ms`):** `worst_place_off` reaches `0.7969 dp` in the first `15 ms` (`440` steps), with `rms_vel = 0.0152 dp` vs `rms_shift = 0.1073 dp` (`max_shift = 0.7981 dp`). The motion is strictly 2D (`z_rms = 0.0000 dp`) through `t = 0.060 s`.
- **3D dislocation transition (`75 -> 120 ms`):** `z_rms` jumps by `45x` between `0.090 s` (`0.0012 dp`) and `0.120 s` (`0.0534 dp`), marking the onset of 3D lattice rearrangement along the periodic `z` slab; the first particles cross `1.0 dp` at `t = 0.120 s`.
- **Advective vs shifting budget at `t = 0.300 s`:**
  - Global RMS (`morris`): `total = 0.4351 dp`, `vel = 0.0997 dp`, `shift = 0.4564 dp` (advection slightly opposes the shift).
  - Worst particle in `morris` (`id = 7156`, initial `(i, j, k) = (36, 18, 8)`, `d_edge = 1`): `total = (+1.479, +0.799, -0.114) dp` (`1.6846 dp`), `vel = (-0.064, +0.026, -0.005) dp` (`0.069 dp`, `4.1 %`), `shift = (+1.542, +0.773, -0.109) dp` (`1.729 dp`, `102.6 %`).
  - Worst particle in `monaghan_central` (`id = 723`, `(3, 18, 0)`, `d_edge = 1`): `total = (-1.278, +0.807, +0.036) dp` (`1.5119 dp`), `vel = (+0.085, +0.003, +0.007) dp` (`0.085 dp`, `5.6 %`), `shift = (-1.363, +0.804, +0.029) dp` (`1.583 dp`, `104.7 %`).
- **Cohesive block, zero ejection:** block outer span expands only modestly (`Lx: 39.000 -> 39.579 dp`, `Ly: 19.000 -> 19.454 dp` in `morris`; `39.345 x 19.295 dp` in `central`). COM-frame kinetic energy stays tiny (`max 0.135 mJ`, `rms_vrel <= 17.5 mm/s`).

### 2.2 Geometric region & direction breakdown at `t = 0.300 s`

Basis: `8 000` particles classified by initial Manhattan depth from the nearest free face `d_edge = min(i, 39-i, j, 19-j)`.

| Initial depth `d_edge` | Total particles | `morris` `> 1 dp` | `morris` max `[dp]` | `morris` mean radial `[dp]` | `central` `> 1 dp` | `central` max `[dp]` | `central` mean radial `[dp]` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `0` (outer surface) | `1 160` | `15` (`15.5 %`) | `1.5053` | `-0.2104` (inward) | `13` (`15.1 %`) | `1.3774` | `-0.2060` (inward) |
| `1` (subsurface ring) | `1 080` | **`78` (`80.4 %`)** | **`1.6846`** | **`+0.2692` (outward)** | **`71` (`82.6 %`)** | **`1.5119`** | **`+0.2719` (outward)** |
| `2` | `1 000` | `2` (`2.1 %`) | `1.1449` | `+0.1403` | `1` (`1.2 %`) | `1.0175` | `+0.1342` |
| `3..9` (interior) | `4 760` | `2` (`2.1 %`) | `1.0984` | — | `1` (`1.2 %`) | `1.0138` | — |

- **`d_edge = 1` alone accounts for `80.4 %` (`78/97`) of all `> 1 dp` particles in `morris` and `82.6 %` (`71/86`) in `monaghan_central`**, and `d_edge in {0, 1}` accounts for `95.9 %` / `97.7 %`.
- **Layer swap signature:** `d_edge = 1` moves **outward** (`+0.269 dp` mean radial displacement) while `d_edge = 0` moves **inward** (`-0.210 dp`), directly reflecting Layer 1 overtaking Layer 0.
- **Corner concentration:** the four `4 x 4` corner blocks (`di <= 3` and `dj <= 3`, `640` particles = `8.0 %` of the block) hold `48/97` (`49.5 %`) of `> 1 dp` particles in `morris` and `46/86` (`53.5 %`) in `central` (`6.2x`–`6.7x` enrichment).
- **Symmetry & `z`-layer spread:** counts are balanced top/bottom (`52`/`45` in `morris`, `39`/`47` in `central`) and left/right (`47`/`50` in `morris`, `42`/`44` in `central`), and distributed across all 10 periodic `z`-layers (`4..18` per layer in `morris`, `4..13` in `central`).

---

## 3. First-Principles Step-0 Attribution (`kernels/wcsph.cu`) & Causal Chain

Evaluating every active kernel in `kernels/wcsph.cu` on the exact `t = 0` rigid translating block (`v = (2.0, 0, 0) m/s`, `rho = 885 kg/m^3`, `p = 0`, `g = (0, -9.81, 0) m/s^2`, `dp = 5 mm`, `h = 7.5 mm`, `sigma_0 dp^3 = 1.003141`):

### 3.1 Terms identically zero at step 0
- **Pressure momentum acceleration** (`p_i = p_j = 0`, `u_L - u_R = 0` -> `p* = 0`, `fp = 0`): identically `0` everywhere (only uniform `a_y = -g`).
- **Viscous acceleration** (`u_i - u_j = 0`): identically `0` for both `morris` and `monaghan_central`.
- **Advective continuity** (`u_L = u_R`): identically `0` everywhere.
- **Two-sided density reset** (`ps_density_reset_two_sided`, `density_reset_due` fires at `steps_done = 0`): interior (`d_edge >= 2`) has exact lattice `ksum = 1.000000` (`target = rho_0`); Marrone `2h` surface band has `ksum <= 1.0` with one-sided `max(rho_0, rho_0 ksum) = rho_0` -> `drho = 0` everywhere.
- **Interior (`d_edge >= 2`) shift and density rate:** identically `0` (`< 1e-12`) because `2h = 3.0 dp` strictly excludes `r = 3 dp`.

### 3.2 Terms non-zero at step 0

| Position `(i, j)` | Region | `Gamma` | `ksum` | Step-0 shift `(dx, dy)` `[1e-4 dp]` | Riemann `dp/step` `[Pa]` | `delta`-SPH `dp/step` `[Pa]` | Total `dp/step` `[Pa]` |
| --- | --- | ---: | ---: | --- | ---: | ---: | ---: |
| `(0, 0)` | Layer-0 corner | `0.5643` | `0.5626` | `(0.00, 0.00)` | `+7.283` | `+1.421` | `+8.704` |
| `(1, 0)` | Layer-0 corner-adj | `0.7398` | `0.7375` | `(+0.95, -0.12)` | `+9.869` | `+1.871` | `+11.740` |
| `(20, 0)` | Layer-0 bottom face | `0.7529` | `0.7505` | `(0.00, 0.00)` | `+10.147` | `+1.907` | `+12.054` |
| `(1, 1)` | **Layer-1 corner** | **`0.9705`** | `0.9675` | **`(-28.89, -28.89)`** | `+2.311` | `+0.314` | `+2.625` |
| `(20, 1)` | **Layer-1 bottom face** | **`0.9868`** | `0.9837` | **`(0.00, -28.93)`** | `+2.316` | `+0.314` | `+2.630` |
| `(20, 10)` | Interior | `1.0031` | `1.0000` | `(0.00, 0.00)` | `0.000` | `0.000` | `0.000` |
| `(20, 18)` | **Layer-1 top face** | **`0.9868`** | `0.9837` | **`(0.00, +28.93)`** | `-2.316` | `-0.314` | `-2.630` |
| `(20, 19)` | Layer-0 top face | `0.7529` | `0.7505` | `(0.00, 0.00)` | `-10.147` | `-1.907` | `-12.054` |

### 3.3 Full causal chain
1. **Step-0 Layer-1 outward push:** Because `Gamma(Layer 1) = 0.971..0.987 > SHIFT_SURFACE_HI = 0.90`, `particle_shift_impl` applies full unprojected shifting `dr = -A h |u| dt gC` to all `1 080` Layer-1 particles (driven by lab-frame `|u| = 2.0 m/s`, rising to `3.56 m/s`). At `4.086e-3 dp/step` on corners (`2.893e-3 dp/step` on faces), Layer 1 would move `1.0 dp` in just `245` steps (`8.3 ms`) if unopposed.
2. **Compression wave & acoustic ringing (`[-1293, +1432] Pa`):** Because `density_follows_shift` is off, pushing Layer 1 outward into Layer 0 compresses the outer shell and leaves a rarefaction behind it; the resulting `grad p` excites the block's `~4 ms` (`2 L_y / c_0`) acoustic breathing mode (aliased by `15 ms` state sampling into the apparent `+527 -> -254 -> +1350 -> -213 Pa` envelope), while `ps_density_reset_two_sided` (every `100` steps, `relaxation = 0.02`) pulls the slightly expanded interior (`ksum < 1`) toward negative mean pressure (`-254 Pa` at `0.15 s`, `-213 Pa` at `0.30 s`).
3. **Layer-1/Layer-0 turnover and 3D dislocation:** Layer 1 overtakes Layer 0 (especially at the 4 corners, rounding the block); around `t = 0.09..0.12 s`, the compressed 2D outer ring buckles along periodic `z`, allowing individual subsurface/surface particles to creep tangentially and in `z` by `1.0..1.68 dp` via ongoing non-advective shifting while COM-frame velocities remain `< 33 mm/s`.

---

## 4. Why `monaghan_central` Reduces the Worst Miss by `10.2 %` (`1.685 -> 1.512 dp`)

- **Stronger dilatational damping (`3x` longitudinal viscosity):** in 3D, `monaghan_central` (`2(d+2) mu V_j (dW/dr)/r ((u_i - u_j).e) e / rho_i`, `d = 3`) has continuum operator `mu (nabla^2 u + 2 nabla(nabla.u))` (bulk viscosity `zeta = (5/3) mu`, longitudinal viscosity `3 mu`), vs `morris`'s `mu nabla^2 u` (`zeta = 0`, longitudinal viscosity `1 mu`).
- **Modest global damping, not a cure:** the stronger longitudinal damping slightly suppresses block expansion (`Lx` expansion `+0.345` vs `+0.579 dp`, `Ly` `+0.295` vs `+0.454 dp`), cuts global `rms_place_off` by only **`2.21 %`** (`0.4351 -> 0.4255 dp`), and cuts `> 1.0 dp` particle count by **`11.3 %`** (`97 -> 86`).
- **Extreme-value tail sensitivity:** because shifting (`> 95 %` of displacement) does not depend on `viscosity_form`, the two runs are nearly identical through `t = 0.090 s` (`0.9552` vs `0.9555 dp`), and `monaghan_central` is actually **worse** than `morris` at `t = 0.180 s` (`1.2755` vs `1.1095 dp`). The `-10.25 %` difference at `t = 0.300 s` (`1.6846 -> 1.5119 dp`) reflects modest dilatational damping plus single-particle extreme-value scatter after the `t ~ 0.10 s` 3D dislocation.

---

## 5. Root Cause of `centre_off_parabola_spacings = 0.064873 dp` (`0.324 mm`)

Basis: COM position error `com_err = (x_com(0.3 s) - x_parabola(0.3 s)) / dp` and COM velocity error `vcom_err = v_com(t) - (2.0, -g t, 0)` across all `21` states.

| Component at `t = 0.300 s` | `morris` `[dp]` | Share of `y`-error | `monaghan_central` `[dp]` |
| --- | ---: | ---: | ---: |
| Measured COM error `(dx, dy, dz)` | `(+0.00123, -0.06486, -0.00001)` | `100.0 %` | `(-0.00141, -0.06419, -0.00041)` |
| Max `|v_com - v_exact|` over all 21 states | `1.37e-6 mm/s` (exact momentum conservation) | `0.0 %` | `2.92e-6 mm/s` |
| Symplectic Euler kick–drift (`-0.5 g dt t / dp`) | `-0.01003` | **`15.5 %`** | `-0.01003` (`15.6 %`) |
| Reconstructed net shift `integral mean(s_y)/dt dt` | `-0.05468` | **`84.3 %`** | `-0.05738` (`89.4 %`) |
| Sum (`symplectic + shift`) vs measured `dy` | `-0.06471` (residual `-0.00015 dp`, `0.23 %`) | `99.8 %` | `-0.06741` (residual `+0.00322 dp`, `5.0 %`) |

Because `ps_wcsph_rates` conserves linear momentum pair-by-pair (`|vcom_err| < 3e-6 mm/s`), `f32` velocity drift is negligible. Instead:
1. `15.5 %` (`-0.01003 dp`) is the exact first-order symplectic Euler kick-then-drift phase offset (`-0.5 g dt t`).
2. `84.3 %` (`-0.05468 dp`) is **net downward non-conservative particle shifting (`sum(s_y) < 0`)**: the step-0 hydrostatic-bias density rate (`+12.05 Pa/step` bottom vs `-12.05 Pa/step` top) creates a persistent `p_bottom > p_top` (`+1..+3 Pa` mean) -> `V_bottom < V_top` asymmetry, making `gC_y` slightly positive (upward toward larger `V_j`) and `s_y = -D gC_y` systematically negative (`-3.0` to `-7.9e-6 dp/step`) at every state `t > 0`.

---

## 6. Actionable M1-118 Recommendation

1. **Classification:** `blob_flight`'s `1.685 dp` miss is a **real solver/scheme defect** — specifically (a) non-Galilean-invariant lab-frame `|v_i|` in `particle_shift_impl` coupled with (b) `SHIFT_SURFACE_HI = 0.90` failing to protect the subsurface `d_edge = 1` ring (`Gamma = 0.971..0.987`) when `2h = 3 dp`, plus (c) hydrostatic-bias density dissipation (`g.(r_j - r_i)`) acting on free-falling liquid. It is **not** a bug in the judge, and it is **not** affected by the three speed options of PR #315 (bit-identical).
2. **Unblock `run.py full` now (known failure in `cases.json`):** because this is an inherent property of the **locked scheme** (and no limit should be loosened per M1-118 acceptance), record `blob_flight`'s `worst_place_off_spacings = 1.684564 dp` as a **known failure of the locked scheme** in `validation/metrics/small_set/cases.json` with:
   - **Cause:** non-Galilean-invariant lab-frame shifting (`|u_i|` in `ps_particle_shift`) acting on the unprotected `d_edge = 1` subsurface ring (`Gamma = 0.971..0.987 > 0.90`), driving Layer-1/Layer-0 turnover and 3D dislocation (`> 95 %` non-advective shift).
   - **Scatter note:** `morris` is deterministic across `control`/`full`/`central_without` (bit-identical in the same memory order), but `worst_place_off` is a single-particle extreme value after a `t ~ 0.10 s` 3D dislocation (cf. `-10.2 %` shift under `monaghan_central` while RMS moves only `-2.2 %`). If a scatter band is needed for `run.py full` parity under memory-order changes, run 3–5 memory orders of `blob_flight` (~2.5 min total on an A2000) to measure its exact order scatter before setting the tolerance.
3. **Minimal bounded follow-up (when prioritized, not blocking speed work):**
   - **Primary fix candidate (Galilean-invariant shifting + surface band):** replace lab-frame `|u_i|` in `particle_shift_impl` with a local relative velocity scale (e.g. `max_j |u_i - u_j|` or `rms_j |u_i - u_j|` over neighbours within `2h`) and/or gate shifting with the Marrone `2h` free-surface band (which already flags `d_edge = 1` as within `2h` of `surface[j] = 1`). On a rigid translating block, local relative velocity makes `D = 0` identically, eliminating `100 %` of the `1.685 dp` shift displacement and `84 %` of the `0.0649 dp` COM offset in one stroke; validate on `blob_flight`, `splash_4mm`, `dam_5mm`, and `fall_4mm`.

---

## Reproduction

```bash
python3 validation/runs/M1-118/blob_flight_cause/analyse.py --render-slices
python3 validation/runs/M1-118/blob_flight_cause/test_analyse.py
```

Raw archived inputs live outside git under `/work/particlesimulation-data/validation/runs/M1-118/{full_set_options/{control,full}/blob_flight,central_set/run1/blob_flight_{without,with}}`; all input SHA-256 digests and full tables are recorded in [summary.json](summary.json).
