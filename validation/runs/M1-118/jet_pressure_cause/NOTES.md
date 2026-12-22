# M1-118 Foundation Diagnosis: Root Cause of `jet_032` First-Layer Wall-Pressure Excess

**LLM-built (R26/A87), not expert-reviewed.** Zero GPU usage, zero solver edits; 100 % offline analysis of the 10 archived `jet_032` runs (`321` binary states, `record_probes.csv`, `record.json`) from `/work/particlesimulation-data/validation/runs/M1-118/` (`jet_fall_cases_first_run/jet_fall/jet_032` and all 9 `option_switches/jet_*` runs). All structured numbers and input SHA-256 digests: [summary.json](summary.json). Reproducible script and unit tests: [analyse.py](analyse.py), [test_analyse.py](test_analyse.py).

## Executive Verdict

The `+59.97 %` wall-pressure force excess in locked `jet_032` (`1.5997` clamped / `1.3232` signed vs exact `1.0000` and liquid momentum loss `0.9995`, `0.15–0.30 s` window, 80 wall probes `w-40..w39`, `p_stag = 3 908.24 Pa`, momentum flux `781.648 N/m`) is **two distinct, additive defects in the locked wall-map + density-reset equations**, NOT a probe-bug alone:

1. **Defect 1 (`+32.3 %` to `+35.0 %` signed excess — real over-compression & wall gap in `kernels/wall_map.cu:183`):** Because `SCHEME.json` leaves `wall_density_prescribed_velocity: false` (`wall_vdens = 0`), the wall-map continuity equation `drho[i] += 2 * ri * into` uses the mirror ghost velocity (`-u_i`), compressing incoming jet particles at **2.0×** the geometric wall-closing rate. The resulting `+32–35 %` carried-pressure excess (`4 931–5 221 Pa` = `1.26–1.34 × p_stag` in `d < 1 dp`, vs `3 851–3 873 Pa` = `0.99 × p_stag` at `d = 2–4 dp`) pushes particles away from the plate, opening a **`12–14 %` wall gap** (`S_tot = 0.881`, `filled_0_to_1 = 0.785`, effective wall-map coverage `phi_G = 0.7545`). Because the wall-map force satisfies `F_p = p_G * phi_G ≈ 1.000 × flux` while the Shepard probe (`ps_dam_break_probes`) divides out `phi_G`, the probe MUST read `F_probe,signed ≈ F_p / phi_G = 0.997 / 0.7545 = 1.321` (observed: **`1.3232`**; core predicted `0.7922 / 0.7545 = 1.0498` vs observed **`1.0520`**).
2. **Defect 2 (`+27.7 %` clamping jump `1.3232 -> 1.5997` and `29.1 %` negative probe readings — `293.3 Hz` two-sided density-reset sawtooth in `kernels/wcsph.cu:855`):** Every `100` steps (`3.409 ms` = `293.3 Hz`), `ps_density_reset_two_sided` (`relaxation = 0.02`, `tensile_pressure_floor_pa = -100 000 Pa`) sees the `-12 %` geometric deficit (`S_tot = 0.871–0.881`, `p_geom ≈ -300 kPa`) of the wall gap and slams interior near-wall particles toward `p_min = -100 kPa` by `0.02 × (-100 kPa) = -2 000 Pa` in a single step! At step `5900 -> 5901`, `F_tot / flux` plunges by **`-2.019`** (`+1.193 -> -0.826`), with the outer wings (`|y - y_axis| > 0.10 m`, `0.60 m` span) plunging by **`-1.503`** (analytic prediction: `0.02 × (-100 kPa) × 0.60 m / 781.65 N/m = -1.535`), then ringing up to `+2.308` over the next 50 steps (`std_t = 0.8116`). **Zero** negative readings occur in the stagnation core (`|y - y_axis| <= 0.10 m`, `0.00 %`); **100 %** of the `29.1 %` negative readings sit in the oscillating outer wings (`38.8 %` negative), where the judge's `max(p, 0)` clamp rectifies the `-0.84..+2.31` oscillation into **`+0.2765`** of spurious force (`1.3232 -> 1.5997`). Turning off either `density_reset` (`jet_density_reset`: `std_t = 0.0031`, `262×` drop) or negative reset targets (`jet_tension_floor`, `pfloor = 0`: `std_t = 0.0108`) completely eliminates the clamping bias (`1.3499` / `1.3490`).

![M1-118 jet_032 wall-pressure excess root-cause diagnosis: 2D particle slices of carried pressure and S_tot - 1, radial plate pressure profile, and 100-step two-sided density-reset sawtooth](slices_jet_pressure_cause.png)

## 1. Exact Probe Kernel Reproduction from Archived States

Implementing `kernels/probes.cu::ps_dam_break_probes` (Wendland $C^2$ 2D Shepard interpolation, $h = 1.5\,dp = 7.5\text{ mm}$, $V_i = m / (\rho_0 + p_i/c_0^2)$) in [analyse.py](analyse.py) reproduces `record_probes.csv` across all 10 archived runs (16 states per run in `0.15–0.30 s`, matched to nearest CSV timestamp within `< 2 ns`):

- **Max absolute per-probe error across all 10 runs:** `0.0022–0.0043 Pa` (`< 1.1 × 10^-6 × p_stag`, pure `f32` state-dump rounding).
- **Mean RMS error:** `0.0006–0.0010 Pa`.
- **Signed and clamped plate force:** matches `record_probes.csv` and `plate_force.py` to 6 significant digits (`1.3232` signed / `1.5997` clamped on `jet_locked`, `1.3499` / `1.3499` on `jet_density_reset`, `0.9830` / `1.0012` on `jet_inward_damping`).

## 2. All 10 Archived `jet_032` Runs + `M1-106` Comparison (`0.15–0.30 s`)

Basis: 80 wall probes `w-40..w39` (`10 mm` spacing, `|y - y_axis| <= 0.40 m`) over `0.15–0.30 s` (`4 400` CSV steps; `151` states for momentum loss, exact wall-map force balance $F_p, F_{\text{diss}}$, coverage $\phi_G$, and occupancy; `2–6` states for 3D KDTree $S_{\text{tot}}$). Reference: exact `force / momentum_flux = 1.0000`, `p_stag = 3 908.24 Pa`.

| Run | Lost mom. | Probe signed | Probe clamped | `std_t(F)` | Neg. frac. | Wall-map `F_p` | Wall-map `F_diss` | Core `phi_G` | Core `F_p/phi_G` (obs `F_core`) | 1st-layer occ. `[0,1dp]` | 1st-layer `p` [Pa] | 1st-layer `S_tot` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `jet_locked` (locked) | `0.9995` | `1.3232` | `1.5997` | `0.8116` | `29.1 %` | `0.9970` | `0.0095` | `0.7545` | `1.0498` (`1.0520`) | `78.5 %` | `4 920` | `0.8809` |
| `jet_fall_first_run` | `0.9995` | `1.3232` | `1.5997` | `0.8116` | `29.1 %` | `0.9970` | `0.0095` | `0.7545` | `1.0498` (`1.0520`) | `78.5 %` | `4 920` | `0.8809` |
| `jet_corner_push` | `0.9995` | `1.3232` | `1.5997` | `0.8116` | `29.1 %` | `0.9970` | `0.0095` | `0.7545` | `1.0498` (`1.0520`) | `78.5 %` | `4 920` | `0.8812` |
| `jet_dissipation_along_the_normal` | `0.9995` | `1.3232` | `1.5997` | `0.8116` | `29.1 %` | `0.9970` | `0.0095` | `0.7545` | `1.0498` (`1.0520`) | `78.5 %` | `4 920` | `0.8812` |
| `jet_shift_at_walls` | `0.9995` | `1.3229` | `1.6028` | `0.8228` | `29.1 %` | `0.9978` | `0.0095` | `0.7549` | `1.0495` (`1.0518`) | `78.5 %` | `4 912` | `0.8821` |
| `jet_density_diffusion` (off) | `0.9995` | `1.3446` | `1.6242` | `0.8192` | `29.3 %` | `0.9960` | `0.0095` | `0.7416` | `1.0695` (`1.0691`) | `77.5 %` | `5 004` | `0.8751` |
| **`jet_density_reset` (off)** | `1.0010` | **`1.3499`** | **`1.3499`** | **`0.0031`** | **`2.4 %`** | `0.9813` | `0.0091` | `0.7265` | `1.0833` (`1.0805`) | `76.5 %` | `5 048` | `0.8654` |
| **`jet_tension_floor` (`pfloor=0`)** | `1.0016` | **`1.3418`** | **`1.3490`** | **`0.0108`** | `23.5 %` | `0.9824` | `0.0088` | `0.7269` | `1.0834` (`1.0805`) | `76.1 %` | `5 044` | `0.8662` |
| `jet_negative_wall_pressure` (`pclamp=1`) | `1.0027` | `1.2732` | `1.3557` | `0.3641` | `37.3 %` | `0.9877` | `0.0105` | `0.7535` | `1.0487` (`1.0538`) | `78.2 %` | `4 932` | `0.8802` |
| **`jet_inward_damping` (`beta=1`)** | `1.0019` | **`0.9830`** | **`1.0012`** | `0.1027` | `32.4 %` | **`0.5460`** | **`0.4128`** | **`0.5630`** | `0.8189` (`0.8168`) | **`52.3 %`** | `3 863` | **`0.8242`** |
| **Ref: `M1-106` `jet_guard_corner`** | — | — | **`1.0151`** | `±0.0013` | — | — | — | — | — | — | — | — |

## 3. Layer-by-Layer & Probe-Plane Anatomy (`jet_locked`, `0.15–0.30 s`)

Basis: `jet_locked` stagnation core (`|y - y_axis| <= 0.05 m`, 6 states `160..285` for `S_fluid`/`S_wall`/`S_tot`; 151 states `150..300` for Shepard bin contributions). Reference: `p_stag = 3 908.24 Pa`, `S_tot = 1.0000`.

| Distance bin `d/dp` | `S_fluid` | `S_wall` | `S_tot` | `p_carried` mean [Pa] (`p/p_stag`) | `p_geom` [Pa] | `(rho - rho0*S_tot)/rho0` | Core probe weight share | Plate probe `F` contrib. |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `[0.0, 0.5)` | `0.5849` | `0.2950` | `0.8799` | `+4 931` (`1.262`) | `-299 258` | `+0.1220` | `28.1 %` | `+0.3613` |
| `[0.5, 1.0)` | `0.6881` | `0.1933` | `0.8814` | `+5 221` (`1.336`) | `-295 669` | `+0.1207` | `48.2 %` | `+0.6566` |
| `[1.0, 1.5)` | `0.8510` | `0.0576` | `0.9085` | `+4 825` (`1.235`) | `-228 011` | `+0.0934` | `16.6 %` | `+0.2161` |
| `[1.5, 2.0)` | `0.9269` | `0.0113` | `0.9382` | `+4 309` (`1.102`) | `-153 977` | `+0.0635` | `6.1 %` | `+0.0674` |
| `[2.0, 3.0)` | `0.9747` | `0.0005` | `0.9751` | `+3 873` (`0.991`) | `-61 943` | `+0.0264` | `1.1 %` | `+0.0108` |
| `[3.0, 4.0)` | `0.9923` | `0.0000` | `0.9923` | `+3 851` (`0.985`) | `-19 215` | `+0.0093` | `0.0 %` | `0.0000` |

- **76.3 %** of the plate probe's weight (`28.1 % + 48.2 %`) sits in `d < 1.0 dp`, where `p_carried` is **`+26 % to +34 %`** above `p_stag` and `S_tot = 0.880–0.881`.
- **Does excluding `d < 1.0 dp` or shifting the probe plane cure it?** **No.** In `jet_locked` (`151` states), excluding `d < 1.0 dp` at `x = L_x` only drops signed force from `1.3122` to `1.2371` (`1.2741` in `jet_density_reset`) because the overpressure extends through `d in [1.0, 2.0) dp` (`4 825` and `4 309 Pa`) — it only returns to `~1.00 × p_stag` at `d >= 2.0 dp` (`3 873 Pa`). Shifting the probe plane inward (`x = L_x - 0.5, 1.0, 1.5 dp`) gives `1.2874, 1.2399, 1.1698` signed in `jet_locked` (`1.3241, 1.2745, 1.2008` in `jet_density_reset`).
- **Does substituting geometric pressure `p_geom = c0^2 * rho0 * (S_tot - 1)` cure it?** **No** — it gives **`-270.35 × flux`** (`p_geom ≈ -300 kPa`) because the wall gap is a real `12 %` particle-density deficit decoupled from carried density by `+300 kPa`.

## 4. Why `M1-106` Read `1.0151` and Why `jet_inward_damping` Reads `0.9830`

### Why `M1-106` (`jet_guard_corner`, `1.0151 ± 0.0013`) passed while locked `jet_032` reads `1.5997` (`1.3232` signed)
Comparing `validation/runs/M1-087/cases/jet_on_guard.json` + `M1-106/make_cases.py` against `SCHEME.json` reveals the exact two primary causes:
1. **`wall_density_prescribed_velocity`: `true` in M1-106 vs `false` in `jet_locked`** (`kernels/wall_map.cu:183`: factor `1` vs `2` on `ri * into`). Directly corroborated by M1-080: switching `wall_density_prescribed_velocity` from `true` (`jet_on_map`: `1.028`, wall gap `0.029`, pressure layer `0.024`) to `false` (`jet_off_map`: `1.16`, wall gap `0.094`, pressure layer `0.19`) immediately opens the wall gap and pressure layer; in `jet_locked`, `density_rate_from_new_velocity: true` and `wall_pressure_non_negative: false` (`-0.050` shift when on in `jet_negative_wall_pressure`) bring the signed excess from `1.16` to `1.323–1.350`.
2. **`density_reset_interval_steps`: `0` (off) in M1-106 vs `100` (`two_sided: true`, `tensile_pressure_floor_pa: -100 000 Pa`) in `jet_locked`:** removes the `293.3 Hz` `-2 000 Pa` wing reset shock and its `+0.277` clamping bias (`1.3232 -> 1.5997`).

### Why `jet_inward_damping` reads `0.9830` signed / `1.0012` clamped (fake double-error cancellation)
Unconditional `beta = 1` for `du > 0` (`wall_map_inward_damping: true`) shifts **`43.1 %`** of the total plate momentum flux into artificial acoustic dissipation (`F_diss = 0.4128` vs `0.0095` in `jet_locked`), forcing the pressure load `F_p` to collapse by **`-45 %`** (`0.9970 -> 0.5460`) while bouncing particles off the plate (`filled_0_to_1 = 52.3 %`, `phi_G = 0.5630`). In the Shepard probe ratio, the two huge errors accidentally cancel: `F_p / phi_G = 0.5460 / 0.5630 = 0.970` (observed `0.9830`; core predicted `0.4611 / 0.5630 = 0.8189` vs observed `0.8168`). This also explains why M1-099 (`wall_vdens = true` + `wall_map_inward_damping = true`) failed low at **`0.7837`**: without the `+35 %` `wall_vdens = false` error to cancel it, the acoustic-cushion underpressure was fully exposed.

## 5. Does This Mechanism Apply to `dam_5mm`?

**Yes — both defects directly affect `dam_5mm`**, which runs the same locked scheme (`wall_density_prescribed_velocity: false`, `density_reset_two_sided: true`, `pfloor = -100 kPa`) and reads wall pressure via the same Shepard kernels (`ps_dam_break_probes` and `ps_dam_break_area_probes` in `kernels/probes.cu`):
- In M1-047 (wall particles), switching `wall_density_prescribed_velocity: true` on `dam_5mm` cut the `10–87 ms` later-pressure reading by `-0.17` to `-0.27` (`1.69 -> 1.42`, `1.52 -> 1.35`) and cut the `0–10 ms` impact peak `2–3×` (`3.93 -> 1.34`, `4.12 -> 2.21`).
- However, M1-047 also showed that `dam_5mm`'s violent impact corner has an independent sparsity/missing-push deficit (`density = 0.65`, `push = 0.40`), and the locked run also has a fast front (`1.787` vs `[1.40, 1.72]`). Thus fixing `wall_density_prescribed_velocity` and the negative reset shock will remove the `jet_032`-type wall-pressure inflation from `dam_5mm`, but is necessary rather than sufficient for `dam_5mm` to pass all four limits.

## 6. Actionable Minimal Cure Design (for Next RTX A2000 Diagnostic Run)

The fault sits **100 % in the solver's wall-map continuity & two-sided reset equations** (the Shepard probe kernel is faithful to the particle pressures, and the judge's `>= 0` clamp only amplifies the reset oscillation):

1. **Primary fix (cures the `+32–35 %` signed excess and `12–14 %` wall gap):** Enable **`wall_density_prescribed_velocity: true`** (`wall_vdens = 1` in `kernels/wall_map.cu:183`). This is already an implemented, tested, zero-cost opt-in flag (`tests/gpu_wall_density.rs`); M1-106 already proved `1.0151` with it on. With `wall_map_guard: true` + `shift_wall_tangent_exact_normal: true` now in `SCHEME.json`, the M1-047 wall-crossing objection (`11` particles behind unguarded wall particles) is already closed by the wall-map guard.
2. **Secondary fix (cures the `293.3 Hz` reset shock & `+27.7 %` clamping bias):** Once `wall_density_prescribed_velocity: true` closes the wall gap (`S_tot -> ~0.98–1.00`), the `-300 kPa` geometric deficit vanishes automatically; test `jet_032` with `wall_density_prescribed_velocity: true` **alone first** (keeping `SCHEME.json`'s `density_reset_two_sided@100, rel=0.02, pfloor=-100 kPa`) on one RTX A2000 (`~4 min`) to verify whether closing the wall gap eliminates **both** the `+32 %` signed excess and the `293 Hz` wing sawtooth in one stroke. If residual reset ringing persists in thin outer-wing films, gate two-sided negative reset away from sparse wall layers (`S_tot < 0.95` or `p_min = 0` near walls) rather than disabling `density_reset` globally (needed for `fall_4mm`).
3. **Regression check before any `SCHEME.json` update:** Run `run.py quick` (`rest_4mm`, `ring_2mm`, `splash_4mm`, `mixed_2mm`) + `jet_032` + `fall_4mm` + `dam_5mm` with `wall_density_prescribed_velocity: true`.

## 7. Reproduce

```sh
python3 validation/runs/M1-118/jet_pressure_cause/analyse.py --render-slices
python3 validation/runs/M1-118/jet_pressure_cause/test_analyse.py
```
