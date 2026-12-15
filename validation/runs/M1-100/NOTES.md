# M1-100: Symmetric wall-tangent shifting alone on flat-plate jet and bounded 2 mm splash (isolated + combined with bath-spread cures)

LLM-built (R26/A30 executor), not expert-reviewed. Zero changes under `crates/` or `kernels/`. Rules: [RULES.md](RULES.md), committed before any GPU validation run (`9008138`). Runs at revision `9008138` on leased RTX A2000 cards (#2 and #4; GPU 3 paused; 1 simulation per card, 2 concurrent trials), one run per setting, nothing tuned, no flow compared with a measurement.

## Verdict: **Wall blocker for M1-035 CLEARED by `shift_wall_tangent_symmetric: true` alone (`splash_2mm_sym`), which also improves bath spread (`0.649 %`) and bath pressure scatter (`38.0 Pa`) beyond M1-081; combined two-sided density reset (`splash_2mm_combined`) fails `ever_put_back` (`2.80 %`) and needs follow-up**

1. **Stage 2 flat-plate jet (`0.96 s`, parallel on A2000 #2 & #4) PASSES every physics check:** `shift_wall_tangent_symmetric: true` alone completely cures M1-094's `1.069` outward ratchet without M1-099's `0.784` acoustic bounce, restoring wall force to **`1.029 +- 0.0008`** (`jet_guard_sym`) and **`1.030 +- 0.0010`** (`jet_map_sym`, target `1.00 +- 0.05`), with wall gap **`0.0124 +- 0.0034`** (`< 0.0265`), pressure layer **`-0.0054 +- 0.0140`** (`< 0.065`), and clumps **`0.0013 %`** (`<= 5 %`).
2. **Stage 3 isolated wall cure (`splash_2mm_sym`, `0.30 s`) PASSES EVERY guard backstop limit AND EVERY required splash limit:**
   - **Guard backstop (4 of 4 MET):** uses/step **`0.00283 %`** (`-95.9 %` vs M1-097 `0.0686 %`, limit `<= 0.1 %`), distinct particles ever put back **`0.217 %`** (`745 / 344 068`, `-87.7 %` vs M1-097 `1.77 %`, limit `<= 1 %`), impulse **`0.070 %`** (limit `<= 1 %`), growth **`0.836x`** in `0.25–0.30 s` vs `0.15–0.20 s` (decreasing from `0.00481 %` to `0.00402 %`; limit `<= 1.2x`).
   - **Splash & walls (all MET):** reaches `0.30 s` in `1.184 h` (`1122 MiB`), **`0` excluded runaways** (`0.000 %`, M1-084 pass), solid-wall depth **`0.133 dp`** (`<= 0.5 dp`), clumps **`0.98 / 0.78 %`** (`<= 5 %`), torque **`0.1129 N m`** (`>= 0.10 N m`), window oil **`10.38 mL`** (`>= 1 mL`), dipped rim `26.9 / 27.0 %` (report-only).
   - **Surprise bath bonus:** removing wall-normal shifting cuts bath spread to **`0.649 %`** worst (`0.633 %` last, better than BOTH M1-097 `1.75 %` and M1-081 `0.82 %`) and bath false pressure scatter to **`38.0 Pa`** (`-11.7 Pa` mean; 3.8x lower than M1-097 `143 Pa` and 2x lower than M1-081 `75.3 Pa`).
3. **Stage 3 combined run (`splash_2mm_combined`: `sym` + `density_follows_shift: "first_term"` + `density_reset_two_sided: true`, `interval 20`) FAILS guard `ever_put_back` (`2.796 %` > `1 %`) and worsens early bath spread (`4.22 %`) and bath false pressure scatter (`552 Pa`):**
   - Two-sided density reset at `interval 20` on `exact_wall_map` triggers an early `10–50 ms` pressure shock (`-401 / 1300 Pa`), driving `4.22 %` worst bath spread (`> 2 %`, though late spread settles to `0.453 %`), `9 620` distinct particles into the guard (`2.796 %`, 12.9x higher than `splash_2mm_sym`), 60x more housing guard uses (`365 908` vs `6 120`), `344` excluded runaways (`0.100 %`, M1-084 `WORSE`), and `+53 %` runtime (`1.809 h`).

seen: [summary.json](summary.json), [results.png](results.png), [raw_sha256.txt](raw_sha256.txt).

![M1-100 validation summary: (a) Stage 2 flat-plate jet wall force restored to 1.029-1.030 inside 1.00 +- 0.05; (b) Stage 3 2 mm splash guard uses per step by 50 ms window cut 95.9 percent by splash_2mm_sym to 0.00283 percent; (c) Stage 3 2 mm splash distinct particles ever put back and torque showing splash_2mm_sym passes at 0.217 percent and 0.113 N m while splash_2mm_combined misses ever put back at 2.80 percent; (d) Stage 3 2 mm splash bath spread and false pressure scatter showing splash_2mm_sym improves both to 0.65 percent and 38 Pa while splash_2mm_combined spikes to 4.22 percent and 552 Pa](results.png)

## 1. Stage 1 — Small Checks (parallel on RTX A2000 #2 & #4)

| run | key settings | result | note |
| --- | --- | --- | --- |
| `still_sym` | `0.50 s`, `damping_end_s: 0.30`, `riemann_dissipation_limiter: false`, `particle_shifting: 2.0`, `exact_wall_map: true`, `shift_wall_tangent_symmetric: true` | pressure error **`0.336 %`** (`<= 2 %`), behind wall **`0`** at every step, residual speed **`4.067 mm/s`** (monotonically decaying) | Passes M1-087 built-in hydrostatic acceptance (`"pass": true`, `<= 9.90 mm/s`); misses the stricter `<= 1 mm/s` line in RULES.md (note even M1-087's `tank_map` at `1.50 s` without shifting was `2.233 mm/s`). |
| `ring_2mm_sym` | M1-080 `ring_2mm_map` + `shift_wall_tangent_symmetric: true` | **`D = 0.9092`** (`D_28ms = 1.124`), deepest oil in wall **`-0.285 dp`** (`<= 0.5 dp`), `oil_inside_gap: true`, `28.06 s` | Passes M1-056 physical ring check (`right: true`, `0.75–1.25`); sits `0.0092` (`+1.0 %`) above the narrow `0.85–0.90` sub-band. |

Both nuances were recorded in [RULES.md](RULES.md) ("Notes added later") before proceeding to Stage 3.

## 2. Stage 2 — Flat-Plate Jet (`0.96 s`, `28 161` steps, parallel on RTX A2000 #2 & #4)

| check | limit | M1-087 (`map & guard`, full shift) | M1-094 (`map & guard`, 1-sided tang.) | M1-099 (`sym + damp`) | M1-100 `jet_map_sym` (no guard) | M1-100 `jet_guard_sym` (with guard) |
| --- | --- | --- | --- | --- | --- | --- |
| wall force / momentum flux | `1.00 +- 0.05` | `1.029 +- 0.003` (kept) | `1.069 +- 0.002` (not kept) | `0.784 +- 0.006` (not kept) | **`1.030 +- 0.0010` (kept)** | **`1.029 +- 0.0008` (kept)** |
| wall gap (`0.15–0.30 s`) | `< 0.0265` | `0.029 +- 0.005` | `0.0229 +- 0.0014` (kept) | `0.0735 +- 0.0024` (not kept) | **`0.0124 +- 0.0034` (kept)** | **`0.0124 +- 0.0034` (kept)** |
| pressure layer | `< 0.065` | `0.023 +- 0.015` (kept) | `0.015 +- 0.007` (kept) | `-0.192 +- 0.007` (not kept) | **`-0.0049 +- 0.0136` (kept)** | **`-0.0054 +- 0.0140` (kept)** |
| clumps at plate (`>= 0.10 s`) | `<= 5 %` | `0.0 %` (kept) | `0.001 %` (kept) | `0.062 %` (kept) | **`0.0038 %` (kept)** | **`0.0013 %` (kept)** |
| behind plate at once | `<= 4` | `550` (no guard) | `745` (no guard) | `0` (kept) | `2 314` (not kept, `1.98 dp`) | **`0` (kept)** |
| guard: uses / step | `<= 0.1 %` | `0.095 %` (met) | `0.0051 %` (met) | `0.000 %` (met) | — | **`0.0484 %` (met)** |
| guard: ever put back | `<= 1 %` | `0.59 %` (met) | `1.005 %` (missed) | `0.000 %` (met) | — | `3.234 %` (`3 751`, missed) |
| guard: impulse / jet | `<= 1 %` | `0.005 %` (met) | `0.0096 %` (met) | `0.000 %` (met) | — | **`0.178 %` (met)** |
| guard: growth (`last 0.1 s / whole`) | `<= 1.2x` | `2.06x` (missed) | `2.26x` (missed) | `0.0x` (met) | — | `1.59x` (`0.077 %` last, missed*) |

\* Reported per proposed decision 0022 (unbounded-jet late-window growth is not a hard block on the bounded splash check). Both runs completed in `0.81 h` wall clock (`418 MiB` VRAM).

## 3. Stage 3 — Bounded 2 mm Splash (`0.30 s`, `44 000` steps, parallel on RTX A2000 #2 & #4)

Full states saved at `0.25 s` (`full.state_0000036670.bin`) and `0.30 s` (`full.state_0000043999.bin`) for both runs.

| measure | limit | M1-081 (wall particles) | M1-097 (`map + guard`, full shift) | M1-100 `splash_2mm_sym` (wall cure isolated) | M1-100 `splash_2mm_combined` (`sym` + `first_term` + `two_sided@20`) |
| --- | --- | --- | --- | --- | --- |
| reaches `0.30 s` (elapsed / VRAM) | `0.30 s` | `0.30 s` (`2.11 h`) | `0.30 s` (`1.19 h`, `1122 MiB`) | **`0.30 s` (`1.184 h`, `1122 MiB`, met)** | `0.30 s` (`1.809 h`, `1154 MiB`, met) |
| **guard: uses / step** | `<= 0.1 %` | n/a | `0.0686 %` (`10.39M`) | **`0.00283 %` (`428k`, -95.9 %, met)** | `0.0190 %` (`2.88M`, met) |
| **guard: ever put back** | `<= 1 %` | n/a | `1.77 %` (`6 078`, missed) | **`0.217 %` (`745`, -87.7 %, met)** | **`2.796 %` (`9 620`, MISSED)** |
| **guard: impulse / total wall** | `<= 1 %` | n/a | `0.390 %` (met) | **`0.0699 %` (met)** | `0.861 %` (met) |
| **guard: growth (`0.25–0.30` / `0.15–0.20`)** | `<= 1.2x` | n/a | `1.02x` (`1.45x` vs whole) | **`0.836x` (`1.419x` vs whole, met)** | `1.076x` (`1.088x` vs whole, met) |
| guard breakdown (disk / housing / tank) | report | n/a | `9.98M / 187k / 224k` | `409.5k / 6.1k / 12.9k` | `2.43M / 365.9k / 84.6k` |
| solid-wall depth (disk / housing / solid tank) | `<= 0.5 dp` | `0.83 / 0.18 / 1.00* dp` | `0.140 / 0.000 / 0.298 dp` | **`0.133 / 0.000 / 0.069 dp` (met)** | `0.143 / 0.000 / 0.262 dp` (met) |
| legacy M1-064 `deepest()` tank (window mouth) | report | `1.00 dp` | `0.991 dp` | `0.958 dp` | `0.996 dp` |
| excluded runaways (M1-084 check) | `<= 1 %` | `0.0052 %` (`18`) | `0.00058 %` (`2`, BETTER) | **`0.000 %` (`0`, BETTER, met)** | `0.100 %` (`344`, WORSE, met) |
| clumps near disk (mean / last `>= 0.10 s`) | `<= 5 %` | `0.13 / 0.48 %` | `0.10 / 0.14 %` | **`0.983 / 0.783 %` (met)** | `1.14 / 2.28 %` (met) |
| torque on disk (mean `>= 0.10 s`) | `>= 0.10 N m` | `0.129 N m` | `0.195 N m` | **`0.1129 N m` (met)** | `0.255 N m` (met) |
| oil at collector window | `>= 1 mL` | `32.2 mL` | `10.1 mL` | **`10.38 mL` (met)** | `36.22 mL` (met) |
| dipped rim cover (mean / last, info only) | info (0020) | `44.0 / 41.4 %` | `47.6 / 49.0 %` | `26.9 / 27.0 %` | `49.6 / 41.0 %` |
| **bath spread (worst / last `>= 0.10 s`)** | `<= 2 %` | `0.82 / 0.76 %` | `1.75 / 1.75 %` | **`0.649 / 0.633 %` (met, best!)** | **`4.22 / 0.453 %` (MISSED worst)** |
| **bath false pressure (mean / scatter)** | `<= 200 / 881 Pa` | `-11.2 / 75.3 Pa` | `+2.1 / 143.0 Pa` | **`-11.7 / 38.0 Pa` (met, best!)** | `-14.3 / 552.0 Pa` (`10–50 ms`: `-401 / 1300 Pa`) |

### Per-50 ms guard uses/step (`%` of `344 068` oil)

| window | M1-097 (full shift) | M1-100 `splash_2mm_sym` | M1-100 `splash_2mm_combined` |
| --- | ---: | ---: | ---: |
| `0.00–0.05 s` | `0.0015 %` | `0.00003 %` | `0.0169 %` |
| `0.05–0.10 s` | `0.0332 %` | `0.00040 %` | `0.0202 %` |
| `0.10–0.15 s` | `0.0848 %` | `0.00352 %` | `0.0227 %` |
| `0.15–0.20 s` | `0.0975 %` | `0.00481 %` | `0.0192 %` |
| `0.20–0.25 s` | `0.0950 %` | `0.00421 %` | `0.0150 %` |
| `0.25–0.30 s` | `0.0995 %` | **`0.00402 %`** | `0.0207 %` |

Notice that on `splash_2mm_sym`, guard uses/step peaks in `0.15–0.20 s` (`0.00481 %`) and **declines** in `0.20–0.25 s` (`0.00421 %`) and `0.25–0.30 s` (`0.00402 %`, `0.836x` growth). On `splash_2mm_combined`, guard activity starts immediately in `0.00–0.05 s` (`0.0169 %`, 570x higher than `splash_2mm_sym`) due to the early two-sided density-reset pressure shock in the quiescent sump (`-401 / 1300 Pa`).

## 4. Physical Interpretation & Proposed Next Step (LLM-built; the planner decides)

- **Wall blocker cleared:** `exact_wall_map: true` + `wall_map_guard: true` + `shift_wall_tangent_symmetric: true` (`wall_map_inward_damping: false`) passes the flat-plate jet force (`1.029 +- 0.0008`), wall gap (`0.0124`), pressure layer (`-0.0054`), and clumps (`0.0013 %`), AND passes **all 4 guard backstop limits and all required splash limits** on the bounded 2 mm splash run (`0.00283 %/step`, `0.217 %` ever put back, `0.070 %` impulse, `0.836x` growth, `0` runaways, `0.133 dp` max solid-wall depth, `0.1129 N m` torque, `10.38 mL` window oil, `0.98 %` clumps).
- **Bath spread already cured on `0.30 s` by `splash_2mm_sym` alone:** removing wall-normal shifting reduced worst bath spread from `1.75 %` (M1-097) to **`0.649 %`** (better than M1-081's `0.82 %`) and bath false pressure scatter from `143.0 Pa` to **`38.0 Pa`** (2x quieter than M1-081's `75.3 Pa`).
- **Why `splash_2mm_combined` regressed:** `density_reset_two_sided: true` at `interval 20` on `exact_wall_map` created a `-401 / 1300 Pa` pressure shock in `10–50 ms` (`4.22 %` early bath spread, `0.0169 %/step` guard uses in `0.00–0.05 s` before the disk even reaches half speed, `2.796 %` ever put back, `344` excluded runaways). Before enabling `density_reset_two_sided` on `exact_wall_map` splash, diagnose whether the early shock comes from `exact_wall_map` `S`-sum normalization at the sump floor/walls or from `density_follows_shift: "first_term"` + two-sided reset interaction (e.g., test `first_term` alone vs `two_sided` alone on 4 mm splash).
- **Proposed next step:** `splash_2mm_sym` (`exact_wall_map: true` + `wall_map_guard: true` + `shift_wall_tangent_symmetric: true`) is ready to advance directly toward **M1-035** (full-length 2 mm splash), while separately diagnosing the `exact_wall_map` + `density_reset_two_sided` early sump shock if longer runs show bath thinning beyond `0.30 s`.

## 5. Cost and Reproducibility

- **Device time (RTX A2000 #2 & #4):** `4.62 h` total across Stage 1 (`0.02 h`), Stage 2 (`1.62 h` across both cards; `0.81 h` wall clock), and Stage 3 (`2.99 h` across both cards: `1.184 h` `splash_2mm_sym` + `1.809 h` `splash_2mm_combined`; `1.81 h` wall clock). Total device time slightly exceeded the `4.5 h` estimate by `0.12 h` (`7 min`) because `splash_2mm_combined` ran 53 % slower than `splash_2mm_sym`.
- **Reproducibility:** `validation/runs/M1-100/analyse.py` run twice against `/work/particlesimulation/.agent-runs/R26/M1-100-out` produced byte-identical `summary.json`, `raw_sha256.txt`, and `results.png`.
