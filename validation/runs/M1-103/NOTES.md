# M1-103: Discrete-lattice `exact_wall_map` `ksum` baseline (`wall_map_ksum_lattice`) and exact-normal wall-tangent shifting (`shift_wall_tangent_exact_normal`)

LLM-built (R26/A33 executor), not expert-reviewed. Both opt-in flags implemented (default `false`, omitted from JSON when off, zero regression on existing host/GPU tests) and validated at revision `e65c236` on leased RTX A2000 cards #2 and #4 (GPU 3 paused, never used; strictly 1 simulation per card, Stage 1 cards concurrent per operator ruling `gpu-parallelism`). Rules: [RULES.md](RULES.md), committed before any live GPU validation run (`e65c236`). Total active GPU device time: **`0.884 h`** (`3 182 s`, well below the `5.5 h` hard cap).

## Verdict: **NO-GO for Stage 2 (`splash_2mm_cure_1s` skipped per pre-committed Stage 1 hard gate, saving ~4.5 h GPU); both Stage 1 failure modes are 100 % algebraically isolated for M1-104**

1. **Smooth-wall & turning checks PASS with zero regression:**
   - `jet_guard_exact` (`shift_wall_tangent_exact_normal: true`): wall force **`1.0151 ± 0.0013`** (inside `1.00 ± 0.05`, even closer to `1.000` than M1-100 `jet_guard_sym` `1.029 ± 0.0008`; guard `0.04782 %/step`, `3.227 %` ever).
   - `ring_2mm_cure` (both cures + `density_reset_two_sided@20`): **`D_14ms = 0.9064`** (`>= 0.80`, matching M1-100 `0.9092`; `deepest_oil_in_wall_spacings = 0.000773 dp`).
2. **Cure 1 (`wall_map_ksum_lattice`) eliminates the `t = 0` rest-lattice spike (`0.0 Pa` vs `+240.6 kPa`), but a particle-centered virtual lattice (`q = p + k*dp`) has the wrong off-lattice gradient `dS_lat/dd`, driving a dynamic acoustic pump under two-sided reset (`10–50 ms`):**
   - In `still_4mm_lat_two_sided_20`, `t = 0.0 ms` is completely flat (`sump std = 0.0 Pa`, `all max = 642 Pa`, vs M1-102's `+240.6 kPa` corner detonation!), and `t = 5.0 ms` is still quiet (`41.0 Pa`).
   - However, once particles move `0.15–0.28 dp` off `d = 0.5 dp` under gravity/relaxation (`t = 10–15 ms`), `S_lat` evaluated on a **particle-centered** lattice `q = p + (ix, iy, iz)*dp` keeps the `ix = -1` wall layer at constant distance `r = 1.0 dp` from `p` instead of receding to `r = 1.15..1.28 dp`, so `dS_lat / dd` fails to cancel `-dS_fluid / dd`. Two-sided reset then pumps pressure to `-23 kPa` (`10 ms`) -> `+150 kPa` (`15 ms`), producing `10–50 ms` sump scatter **`2 666.8 Pa`** (`>= 100 Pa` gate) and **`72 627`** housing guard uses (`FAIL`).
   - In `splash_4mm_cure_20` / `splash_4mm_cure_50`, the same dynamic pump produces `10–50 ms` sump scatter **`1 059.1 Pa`** (`@20`) and **`1 113.8 Pa`** (`@50`, both `>= 150 Pa` gate, `FAIL`), though note that `density_reset_two_sided` holds late bath spread to **`0.275 %`** (`@20`) and **`0.026 %`** (`@50`) with `0` runaways and `0.23–0.38 %` clumps — confirming two-sided reset cures bath spread once `S_wall(d)` has a physically consistent wall-fixed gradient!
3. **Cure 2 (`shift_wall_tangent_exact_normal`) eliminates `100.00 %` of shifting-driven `collector_tank` crossings (`0.00 %` shifting share, `max ds_in = 1.5e-21 dp`), cutting `replay_high_095s` guard uses by `-40.55 %` (`15 342 -> 9 121`), but `100.00 %` velocity-driven corner crossings remain (`9 121 > 4 600` gate, `FAIL`):**
   - In `replay_high_095s_exact` (`1 470` steps = `10 ms` from M1-101's `0.950 s` `full.state`), `shift_wall_tangent_exact_normal` reduces `ds_in` from M1-102's `74.44 %` share to literal machine zero (**`0.00 %`**, `max ds_in = 1.5e-21 dp`).
   - Yet `9 121` events across `79` distinct particles (`115.5` uses/particle, `100.0 %` at `edge_corner`, median `p0 = +337.0 Pa`) persist, now **`100.00 %`** driven by velocity integration (`median dv_in = 1.63e-6 dp/step`) because at sharp 90° convex box edges `w.g` in `ps_wall_map_rates` is both smaller and tilted 45° away from the face normal (weakening the normal pressure push against `+337 Pa` hydrostatic bath pressure) while `PS_GUARD_MARGIN = 1e-5 dp` places particles right back on the edge where `1.6e-6 dp/step` re-crosses every ~6 steps.

seen: [summary.json](summary.json), [results.png](results.png), [raw_sha256.txt](raw_sha256.txt).

![M1-103 Stage 1 validation summary: (a) still_4mm_lat_two_sided_20 showing step-0 cured to 0.0 Pa followed by dynamic acoustic pump to 3333-6074 Pa at 15-30 ms; (b) 4 mm splash bath spread cured to 0.03-0.28 percent while 10-50 ms sump scatter remains 1059-1114 Pa; (c) 0.950 s 2 mm replay showing shifting-driven crossings eliminated to 0.00 percent while 9121 velocity-driven corner crossings remain (-40.5 percent vs M1-102 15342); (d) smooth-wall jet wall force (1.015) and 2 mm ring D (0.906) passing with zero regression](results.png)

## 1. Stage 1 Gate Summary (`e65c236`, RTX A2000 #2 & #4)

| Gate | Run | Measured | Hard Gate Limit | Verdict | GPU time |
| --- | --- | --- | --- | --- | ---: |
| 1 | `still_4mm_lat_two_sided_20` | `10–50 ms` sump `+32.0 / 2 666.8 Pa` (`t=0`: `0.0 Pa`), housing guard `72 627` (`2.41 %` ever) | `< 100 Pa` and `0` housing guard | **FAIL** | `43.1 s` |
| 2 | `jet_guard_exact` | wall force **`1.0151 ± 0.0013`** (`[1.0141..1.0166]`), guard `0.04782 %/step` (`3.23 %` ever); clumps not sampled by CLI `dam_break` | `1.00 ± 0.05` (clumps `<= 5 %`) | **PASS** (wall force) | `2 525.7 s` |
| 3 | `ring_2mm_cure` | **`D_14ms = 0.9064`** (`D_28ms = 1.1165`, deepest `0.000773 dp`, `27 719` guard uses) | `D >= 0.80` | **PASS** | `31.9 s` |
| 4 | `replay_high_095s_exact` | `collector_tank` guard **`9 121`** (`-40.55 %` vs M1-102 `15 342`), `79` particles, `0.00 %` shift / `100.00 %` velocity | `<= 4 600` (`>= 70 %` cut) | **FAIL** | `306.0 s` |
| 5a | `splash_4mm_cure_20` | `10–50 ms` sump `-3.6 / 1 059.1 Pa`, `0` runaways, torque `0.2621 N m`, bath spread `0.334 / 0.275 %`, clumps `0.37 / 0.38 %`, guard `0.0693 %/step` (`8.08 %` ever) | `< 150 Pa`, `0` runaways, `[0.10, 0.20] N m`, `< 2.0 %` | **FAIL** | `139.2 s` |
| 5b | `splash_4mm_cure_50` | `10–50 ms` sump `+32.8 / 1 113.8 Pa`, `0` runaways, torque `0.2115 N m`, bath spread `0.057 / 0.026 %`, clumps `0.23 / 0.23 %`, guard `0.0215 %/step` (`2.80 %` ever) | `< 150 Pa`, `0` runaways, `[0.10, 0.20] N m`, `< 2.0 %` | **FAIL** | `136.1 s` |

- **Stage 2 (`splash_2mm_cure_1s`, `splash_2mm_exact_only_030s`):** **SKIPPED** per [RULES.md](RULES.md) hard gate (saved ~4.5 h of GPU time).

## 2. Implementation & Gate 0 Verification

- **`wcsph.wall_map_ksum_lattice: bool`** (default `false`, omitted from JSON when off, requires `exact_wall_map: true`): adds `FIELDS = 14` (`PS_MAP_FIELDS = 14`) with `S_lat` computed in `WallMap::build` (`wall_lattice_sum`) and read via `use_lat` in `ps_wall_map_sums` ONLY from `launch_lattice_sum` (keeping continuous `w.s` untouched in `ps_wall_map_rates` and `ps_particle_shift_map` `Gamma`).
- **`wcsph.shift_wall_tangent_exact_normal: bool`** (default `false`, omitted from JSON when off, requires `exact_wall_map: true` and `particle_shifting > 0`, mutually exclusive with `no_shift_at_walls`, `shift_tangent_at_walls`, `shift_wall_tangent_symmetric`): runs `ps_particle_shift_map` with `wall_mode = 0`, then per-body `ps_wall_map_project_shift` projecting out `n = R * grad d_map / |grad d_map|` wherever `d_map < 2h / dp` and `|grad d_map| > 1e-12`.
- **Gate 0 tests (`tests/wall_map_ksum_exact.rs` + full workspace):** all host unit tests (`cargo test --workspace`), licence gate (`cargo deny --locked check licenses`), and full GPU test suite (`cargo test --workspace --features gpu` on leased RTX A2000, both `f64` and `f32`) pass with zero code edits under `crates/` or `kernels/` afterward.

## 3. Proposed Next Step (M1-104; LLM-built, planner decides)

1. **Cure 1b (wall-fixed `S_lat` / quadrature-offset `w.s`):** Replace the particle-centered virtual lattice `q = p + k*dp` with a **wall-fixed** virtual lattice (or smooth quadrature-offset correction to `w.s(d)` that matches the exact rest-lattice value at `d = 0.5, 1.5, 2.5 dp` while preserving the physical gradient `dS_wall / dd = -|G|` everywhere off-lattice).
2. **Cure 2b (corner velocity crossing cure):** Keep `shift_wall_tangent_exact_normal: true` (already eliminates `100.00 %` of shifting-driven crossings with zero smooth-wall regression) and address the remaining `1.6e-6 dp/step` hydrostatic velocity drift at 90° convex box edges (either by increasing `PS_GUARD_MARGIN` or adding exact-normal wall-pressure push / corner normal-velocity damping where `w.g` tilts away from `grad d_map`).

## 4. Cost & Reproducibility

- **Device time:** **`0.884 h`** (`3 182 s`) active GPU time across RTX A2000 #2 & #4 (well inside the `5.5 h` hard cap).
- **Raw outputs (not in git):** `111` files in `/work/particlesimulation/.agent-runs/R26/M1-103-out`, all listed with SHA-256 in [raw_sha256.txt](raw_sha256.txt).
- **Reproducibility:** `python3 validation/runs/M1-103/analyse.py /work/particlesimulation/.agent-runs/R26/M1-103-out` run twice produced byte-identical `summary.json`, `raw_sha256.txt`, and `results.png`.
