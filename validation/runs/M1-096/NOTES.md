# M1-096: Marrone-gated two-sided density reset for folded surface oil

LLM-built (R26/A26 executor), not expert-reviewed. Rules: [RULES.md](RULES.md), committed at `f0edc2d` before any GPU validation run. One run per setting, nothing tuned, nothing compared with a measurement.

## Answer

**By the rules: pass (full cure).** Running the opt-in Marrone-gated two-sided density reset (`wcsph.density_reset_two_sided = true`) from `t = 0` at the SPHinXsys advection-step interval passes still water and the 2 mm ring, eliminates folded-surface thinning in `noshift` (cutting calm-window `Delta_fold` by 100.0 %, from `10.21 pp` to `0.0001 pp`), and when paired with `density_follows_shift = first_term` eliminates both shifting thinning and folded-surface thinning together in `shift` (`clean` gap from `13.65 %` to `-0.0002 %`, `Delta_fold` from `5.70 pp` to `-0.0002 pp`).

1. **Still water (`tank_two_sided`, interval `11` steps): PASS.** Meets all M1-080 limits: worst pressure error **`1.247 %`** (limit `<= 2 %`), residual speed **`0.324 mm/s`** (limit `<= 9.90 mm/s`), `0` particles behind walls, mass delta `0`.
2. **2 mm ring (`ring_2mm_map_first_term_two_sided`, `exact_wall_map = true`, `first_term`, interval `13` steps): PASS.** Drag `D` (first 14 ms) is **`0.8649`** (vs M1-095 `0.8676`, `-0.3 %`, inside `0.75–1.25`), deepest oil in wall **`0.0312` spacings** (limit `<= 0.5`), mass delta `0`, clumps `0.00 %`, `inner` gap **`+0.004 %`** (vs M1-095 `-0.149 %`). Because `tensile_pressure_floor_pa = 0.0` in this case, the carried-density clamp keeps `rho >= rho0` and periodic resets raise mean wall-adjacent pressure from `+12.14 +- 0.77 kPa` to `+30.27 +- 3.02 kPa`.
3. **M1-093 falling-cube `noshift` (`fall_noshift_two_sided`, interval `35` steps): PASS.** Finishes cleanly to `2.00 s` (`146 667` steps, no stop). Calm-window (`1.50–2.00 s`) `Delta_fold` drops from **`10.21 pp`** (M1-093) to **`0.0001 pp`** (**100.0 % reduction**, limit `< 3.0 pp` / `>= 70 %` cut); `clean` gap drops from `6.63 %` to **`-0.0001 %`** (chance-point cross-check at `2.00 s`: `0.330 %` `surf` vs `0.333 %` `never`, `delta_chance = -0.003 pp` vs M1-093 `+9.61 pp`). Clumps `0.00 %` max in late (`1.58 %` max in early, limit `< 5 %`), deepest oil in wall **`0.440` spacings** (limit `<= 0.5`), trapped holes nearly vanish (`0.312 mL` early mean vs `6.02 mL`, `0.0002 mL` late mean vs `0.046 mL`).
4. **M1-093 falling-cube `shift + first_term` (`fall_shift_first_term_two_sided`, interval `35` steps): PASS.** Finishes cleanly to `2.00 s` (`146 667` steps, no stop). Calm-window `clean` gap drops from **`13.65 %`** (M1-093 `shift`) to **`-0.0002 %`**, and `Delta_fold` drops from **`5.70 pp`** to **`-0.0002 pp`** (chance-point cross-check at `2.00 s`: `0.331 %` `surf` vs `0.331 %` `never`, `delta_chance = +0.0003 pp`). Clumps **`0.00 %`** in both windows, deepest oil in wall **`0.316` spacings** (limit `<= 0.5`), early trapped holes drop from `15.12 mL` (max `184.9 mL`) to **`0.060 mL`** (max `0.248 mL`).

seen: [summary.json](summary.json), [series.csv.gz](series.csv.gz), [results.png](results.png), [records/](records), [raw_sha256.txt](raw_sha256.txt).

![Left: falling cube without shifting; two-sided reset holds both folded-surface and never-surface gaps at 0.00% vs M1-093's 12.11% and 1.90%. Middle: falling cube with shifting + first_term + two-sided reset; holds both groups at 0.00% vs M1-093 shift's 16.77% and 11.07%. Right: calm-window Delta_fold and clean gap summary across M1-093 baselines and M1-096 runs, with still-water and 2 mm ring pass annotations](results.png)

## 1. Implementation and premises

- **Option:** `wcsph.density_reset_two_sided` (bool, default `false`), requiring `density_reset_interval_steps > 0` (validated in `validate_run_controls`). Default `false` takes the unchanged one-sided reset path and leaves all earlier runs bit-identical. Lifecycle: remove or promote when M1-035 settles the scheme in M1-032.
- **Rule:** on reset steps (`steps_done % density_reset_interval_steps == 0`), compute the kernel sum over rest `S` (fluid + wall particles or `exact_wall_map`), compute Marrone et al. (2010) free-surface flags (`ps_surface_flags` for wall particles, `ps_surface_flags_map` using wall-map `G` and `R T R^T` for `exact_wall_map`), and apply:
  - inside the Marrone `2h` free-surface band (`surface[i] != 0` or any fluid neighbour `j` with `surface[j] != 0` within `< 2h`): one-sided `rho_i = max(rho0, rho0 * S_i)`;
  - outside the `2h` band (interior): two-sided `rho_i = max(rho_min, rho0 * S_i)`, where `rho_min = eos_density(tensile_pressure_floor_pa, rho0, c0)` when `tensile_pressure_floor_pa` is set, else `0.0`.
- **Premises:** both true on host before coding. Premise 2 showed all `29` unflagged `open_surface` and `35` unflagged `near_open_surface` particles at `t = 0.22 s` in M1-093 `noshift` were corner-splash oil with `0.2 <= lambda <= 0.75` blocked by corner wall particles, and `74.5 %` of first-fold transitions in `0.00–0.30 s` had `S < 0.9887` (`p_reset < -100 kPa`), motivating the `tensile_pressure_floor_pa` carried-density clamp.
- **Verification:** host oracle (`reset_density_two_sided`) and GPU parity tests (`tests/density_reset.rs`) pass in both `f64` (within `1.6e-15`) and `f32` (within `1.2e-7`), for both wall particles and `exact_wall_map`.

## 2. Results by case

### Still water (`tank_h40`, 1.5 s, `f64`, interval 11) and 2 mm ring (0.028 s, `f32`, `exact_wall_map`, interval 13)

| case | metric | M1-095 / M1-083 baseline | M1-096 (`density_reset_two_sided = true`) | limit | pass |
| --- | --- | --- | --- | --- | --- |
| Still water (`tank_h40`) | worst pressure error [%] | `0.558` (M1-083) | **`1.247`** | `<= 2.0` | **yes** |
| Still water (`tank_h40`) | residual speed [mm/s] | `0.029` | **`0.324`** | `<= 9.90` | **yes** |
| Still water (`tank_h40`) | behind wall / mass delta | `0 / 0` | **`0 / 0`** | `0 / 0` | **yes** |
| 2 mm ring (`map + first_term`) | drag `D` (first 14 ms) | `0.8676` (M1-095) | **`0.8649`** | `0.75–1.25` | **yes** |
| 2 mm ring (`map + first_term`) | deepest oil in wall [spacings] | `0.0064` | **`0.0312`** | `<= 0.5` | **yes** |
| 2 mm ring (`map + first_term`) | mass delta / max clumps [%] | `0 / 0.00` | **`0 / 0.00`** | `0 / < 5` | **yes** |
| 2 mm ring (`map + first_term`) | mean pressure +- scatter [kPa] | `+12.14 +- 0.77` | **`+30.27 +- 3.02`** | — | — |
| 2 mm ring (`map + first_term`) | `inner` gap end [%] | `-0.149` | **`+0.004`** | — | — |

### M1-093 falling-cube (4 mm, 2.0 s, `f32`, interval 35)

| window | run | `surf` [%] | `never` [%] | `clean` [%] | `Delta_fold` [pp] | holes mean / max [mL] | max clump [%] | deepest in wall [dp] | `p_clean` mean +- std [Pa] | cost [ms/step] |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **early** (`0.20–0.50 s`) | M1-093 `noshift` | `25.53` | `0.57` | `4.01` | `24.96` | `6.02 / 79.2` | `0.26` | — | — | `7.23` |
| **early** (`0.20–0.50 s`) | **M1-096 `noshift + 2s`** | **`0.006`** | **`-0.001`** | **`0.000`** | **`0.007`** | `0.31 / 0.74` | `1.58` | `0.440` | `419 +- 422` | `6.28` |
| **early** (`0.20–0.50 s`) | M1-093 `shift` | `11.24` | `7.74` | `8.48` | `3.51` | `15.12 / 184.9` | `0.00` | — | — | `10.67` |
| **early** (`0.20–0.50 s`) | **M1-096 `shift + 1st + 2s`** | **`-0.005`** | **`-0.001`** | **`-0.002`** | **`-0.004`** | `0.06 / 0.25` | `0.00` | `0.316` | `413 +- 403` | `11.28` |
| **late** (`1.50–2.00 s`) | M1-093 `noshift` | `12.11` | `1.90` | `6.63` | `10.21` | `0.05 / 0.20` | `0.02` | — | — | `7.23` |
| **late** (`1.50–2.00 s`) | **M1-096 `noshift + 2s`** | **`-0.000`** | **`-0.000`** | **`-0.000`** | **`0.000`** | `0.0002 / 0.008` | `0.00` | `0.440` | `389 +- 161` | `6.28` |
| **late** (`1.50–2.00 s`) | M1-093 `shift` | `16.77` | `11.07` | `13.65` | `5.70` | `0.07 / 0.24` | `0.00` | — | — | `10.67` |
| **late** (`1.50–2.00 s`) | **M1-096 `shift + 1st + 2s`** | **`-0.000`** | **`-0.000`** | **`-0.000`** | **`-0.000`** | `0.0006 / 0.008` | `0.00` | `0.316` | `389 +- 187` | `11.28` |

## 3. Cost, pressure noise, and splash stability

- **Cost:** running the Marrone surface test and two-sided reset once every 35 steps adds **`+5.7 %`** step time in `shift` (`11.28` vs `10.67 ms/step`) and was slightly faster in `noshift` (`6.28` vs `7.23 ms/step`, aided by fewer trapped-hole/disorder transients on the shared card). Total device time for all four cases: **`0.795` device hours** on leased RTX A2000 cards `#2` and `#4` (`0.08 h` tank + ring, `0.256 h` `fall_noshift_two_sided`, `0.459 h` `fall_shift_first_term_two_sided`; cap `2.5 h`).
- **Pressure noise and splash stability:** neither falling-cube run stopped or hit the `10 m/s` speed guard. In clean deep oil, pressure scatter stays quiet (`422` / `403 Pa` early, `161` / `187 Pa` late, around `+389 Pa` hydrostatic mean), and saved-state minimum pressures stay above `-74 kPa` (`-68 kPa` in `shift`), well inside the `-100 kPa` floor. In `noshift`, early clumping rose modestly from `0.26 %` to `1.58 %` (still well below `5 %`) and dropped to `0.00 %` in the calm window. In the 2 mm ring (`tensile_pressure_floor_pa = 0.0`), the 13-step reset raises end mean pressure from `+12.1 kPa` to `+30.3 kPa` with `3.0 kPa` scatter without affecting drag `D` (`0.8649` vs `0.8676`) or containment (`0.031 dp`).

## 4. Recommendation for the next step toward M1-035

**Carry `density_reset_two_sided = true` (at the SPHinXsys advection-step interval) together with `density_follows_shift = first_term` into the next 2 mm splash check once the planner records the departure from Sun et al. 2019 (decision 0021) and settles wall-particle / exact-wall-map shifting.** Both independent sources of bath thinning (shifting and folded surface oil) are now eliminated on the 4 mm benchmark with ~6 % overhead and clean regressions.

## Forecast, limits, raw outputs, and reproducibility

- **Forecast vs actual:** all four cases passed as forecast; the calm-window `Delta_fold` reduction exceeded forecast (`0.0001 pp` vs `0.5–2.5 pp` forecast), and `fall_shift_first_term_two_sided` held `clean` gap at `-0.0002 %` (vs `< 3 %` forecast).
- **Limits:** one run per setting, 4 mm spacing on the falling-cube case, no 2 mm splash run here, and `exact_wall_map` was tested on the closed 2 mm ring (where `tensile_pressure_floor_pa = 0.0`) rather than on a free-surface splash.
- **Raw outputs:** kept outside git; all files and SHA-256 digests are in [raw_sha256.txt](raw_sha256.txt) ([RAW_OUTPUTS.md](../../RAW_OUTPUTS.md)). Reused read-only M1-093 baselines: `noshift` and `shift` (`validation/runs/M1-093/raw_sha256.txt`).
- **Reproducibility:** `analyse.py` was run twice from raw outputs with byte-for-byte identical `summary.json`, `series.csv.gz`, `results.png`, `raw_sha256.txt`, and `records/*.json`.
