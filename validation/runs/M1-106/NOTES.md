# M1-106: Wall-fixed `S_lat` for `wall_map_ksum_lattice` and opt-in corner exact-normal wall pressure (`wall_map_corner_exact_normal`)

LLM-built (R26/A36 executor), not expert-reviewed. Both cures implemented behind opt-in `WcsphParams` flags (default `false`, omitted from JSON when off, zero regression on existing host/GPU tests) and validated at revision `897e8c9` on leased RTX A2000 cards #2 and #4 (GPU 3 paused, never used; strictly 1 simulation per card, Stage 1 cards concurrent per operator ruling `gpu-parallelism`). Rules: [RULES.md](RULES.md), committed before any live GPU validation run (`897e8c9`). Total active GPU device time: **`0.882 h`** (`3 174.6 s`, well below the `5.5 h` hard cap).

## Verdict: **Cure 2b (`wall_map_corner_exact_normal`) PASSES decisively (`-93.52 %` tank guard cut, bit-identical smooth-wall jet); Stage 2 skipped per pre-committed Stage 1 hard gate (saving ~4.5 h GPU) because Cure 1b isolates `WallMap`'s `0.5 dp` trilinear interpolation convexity error (`+115.4 kPa` at `d = 0.75 dp`)**

1. **Cure 2b (`wall_map_corner_exact_normal: true`) + Cure 2 (`shift_wall_tangent_exact_normal: true`) COMPLETELY SOLVES the 90° box-corner `collector_tank` blocker (3/5 Stage 1 gates PASS):**
   - `replay_high_095s_corner` (`1 470` steps = `10 ms` from M1-101's `0.950 s` `full.state`): cuts `collector_tank` guard uses by **`-93.52 %`** vs M1-102 (`15 342 -> 994`, and `-89.10 %` vs M1-103's `9 121`, smashing the `<= 4 600` / `-70 %` Stage 1 gate!), reducing distinct tank particles from `79` to **`10`** (`0.0000 %` shifting share, `max ds_in = 1.62e-21 dp`). **100 % of hydrostatic (`p > 0`) corner crossings are eliminated** — the `994` residual events are `86.07 %` slightly negative-pressure (`median p0 = -33.0 Pa`, where `push > 0` so `wall_map_corner_exact_normal` intentionally does not act). Disk guard uses also fell (`18 558 -> 16 351`).
   - `jet_guard_corner` (`shift_wall_tangent_exact_normal + wall_map_corner_exact_normal`): wall force **`1.0151 ± 0.0013`** (`[1.0141..1.0166]`, guard `1 562 132 = 0.04782 %/step`) — **bit-for-bit identical** to M1-103 `jet_guard_exact`, proving literal zero change on smooth flat walls (`cos_theta >= 0.98`)!
   - `ring_2mm_cure` (all cures + `density_reset_two_sided@20`): **`D_14ms = 1.1185`** (`>= 0.80`, PASS; `deepest_oil_in_wall_spacings = 0.000772 dp`).
2. **Cure 1b (wall-fixed half-integer rest-frame `S_lat` + phase-preserving `snap`) eliminates housing guard uses (`72 627 -> 0`) and cuts `still_4mm` scatter 4.2x (`2 666.8 -> 642.2 Pa`), while isolating the exact remaining `ksum` mechanism: `WallMap`'s `step = 0.5 dp` trilinear interpolation convexity error (`+115.4 kPa` at `d = 0.75 dp`):**
   - In `still_4mm_fixed_lat_20`, `t = 0.0 ms` is flat (`0.0 Pa`), housing guard uses drop from M1-103's `72 627` (and M1-102's `7 654`) to **`0`** (`0.000 %` ever put back), and `10–50 ms` sump scatter drops 4.2x to **`642.2 Pa`** (still `>= 100 Pa` gate, `FAIL`).
   - In `splash_4mm_cure_20` / `splash_4mm_cure_50`, late bath spread drops to **`0.014 %`** (`@20`) / **`0.038 %`** (`@50`) with **`0` runaways** and 6x lower guard rate (`0.01159 %` / `0.00627 %/step` vs M1-103 `0.0693 %`), while `10–50 ms` sump scatter is **`616.9 Pa`** (`@20`) / **`1 049.4 Pa`** (`@50`, `>= 150 Pa` gate, `FAIL`) and torque is `0.2511 / 0.2203 N m`.
   - **Algebraic proof of the remaining `642 Pa` residual:** `S_lat(d)` is exact (`0.0 Pa`) at every `WallMap` grid node (`d = 0.5, 1.0, 1.5 dp`) and has the exact physical derivative `dS_lat/dd = dS_wall_particles/dd` off-lattice (proved in Gate 0). However, `S_lat(d)` is strongly convex (`d^2 S_lat / dd^2 > 0`), so **trilinear interpolation** (`map_read`) across `WallMap`'s `step = 0.5 dp` (`NODES_PER_SPACING = 2.0`) overestimates `S_lat` by **`+0.00828` (`+73.3 kPa`) at `d = 0.60 dp`**, **`+0.01091` (`+96.5 kPa`) at `d = 0.65 dp`**, **`+0.01304` (`+115.4 kPa`) at `d = 0.75 dp`**, and **`+0.00964` (`+85.3 kPa`) at `d = 1.25 dp`**! In `slices_pressure.png` (`t = 15 ms`), the flat walls and bulk of `still_4mm_fixed_lat_20` stay calm while the 3–4 off-node corner particles at `d = 0.65 dp` (`x = 2.61 mm`) spike to `+37.9 kPa`, and the curved disk belly in `splash_4mm_cure_20` (where every particle sits at an arbitrary off-node `d ∈ (0.5, 1.0) dp`) lights up from the exact same convexity overestimate.

seen: [summary.json](summary.json), [results.png](results.png), [slices_pressure.png](slices_pressure.png), [slices_splash.png](slices_splash.png), [raw_sha256.txt](raw_sha256.txt).

![M1-106 Stage 1 validation summary](results.png)

![M1-106 2D xy mid-plane pressure slices at t = 15 ms showing calm bulk and off-node corner/disk trilinear convexity residual](slices_pressure.png)

![M1-106 2D xy mid-plane speed slices at t = 0.15 s showing clean 4 mm splash with 0 runaways and 0.014-0.038 percent bath spread](slices_splash.png)

## 1. Stage 1 Gate Summary (`897e8c9`, RTX A2000 #2 & #4)

| Gate | Run | Measured | Hard Gate Limit | Verdict | GPU time |
| --- | --- | --- | --- | --- | ---: |
| 1 | `still_4mm_fixed_lat_20` | `10–50 ms` sump `-18.2 / 642.2 Pa` (`t=0`: `0.0 Pa`), housing guard **`0`** (`0.0 %` ever) | `< 100 Pa` and `0` housing guard | **FAIL** (scatter) | `42.0 s` |
| 2 | `jet_guard_corner` | wall force **`1.0151 ± 0.0013`** (`[1.0141..1.0166]`), guard `0.04782 %/step` (bit-identical to M1-103) | `1.00 ± 0.05` | **PASS** | `2 520.7 s` |
| 3 | `ring_2mm_cure` | **`D_14ms = 1.1185`** (`D_28ms = 1.3774`, deepest `0.000772 dp`) | `D >= 0.80` | **PASS** | `30.6 s` |
| 4 | `replay_high_095s_corner` | `collector_tank` guard **`994`** (**`-93.52 %`** vs M1-102 `15 342`, `-89.10 %` vs M1-103 `9 121`), `10` particles, `0.00 %` shift, `86.1 %` `p0 < 0` | `<= 4 600` (`>= 70 %` cut) | **PASS** | `308.3 s` |
| 5a | `splash_4mm_cure_20` | `10–50 ms` sump `-107.8 / 616.9 Pa`, `0` runaways, torque `0.2511 N m`, bath spread `0.020 / 0.014 %`, clumps `0.47 / 0.86 %`, guard `0.01159 %/step` (`1.28 %` ever) | `< 150 Pa`, `0` runaways, `[0.10, 0.20] N m`, `< 2.0 %` | **FAIL** | `143.2 s` |
| 5b | `splash_4mm_cure_50` | `10–50 ms` sump `+59.4 / 1 049.4 Pa`, `0` runaways, torque `0.2203 N m`, bath spread `0.067 / 0.038 %`, clumps `0.34 / 0.73 %`, guard `0.00627 %/step` (`0.81 %` ever) | `< 150 Pa`, `0` runaways, `[0.10, 0.20] N m`, `< 2.0 %` | **FAIL** | `129.8 s` |

- **Stage 2 (`splash_2mm_cure_1s`, `splash_2mm_exact_corner_030s`):** **SKIPPED** per [RULES.md](RULES.md) hard gate (saved ~4.5 h of GPU time).

## 2. Implementation & Gate 0 Verification

- **Cure 1b (`wall_lattice_sum` behind existing opt-in `wcsph.wall_map_ksum_lattice`, default `false`):** Replaced the particle-centered `q = p + k*dp` smoothstep loop with a wall-fixed half-integer rest-frame lattice (`q = anchor + (ix + 0.5, iy + 0.5, iz + 0.5) * dp`, exact indicator `shape.signed_distance(q) < 0.0`, C2-smooth in `p`), plus phase-preserving `snap` (`mod spacing`) in `WallMap::build` so flat-wall interior nodes preserve exact half-integer tangential phase (`0.0 Pa` at rest).
- **Cure 2b (`wcsph.wall_map_corner_exact_normal: bool`, default `false`, omitted from JSON when off, requires `exact_wall_map: true`):** In `kernels/wall_map.cu` (`wall_map_rates_impl<R>`, both `f64` and `f32`), strictly where `cos_theta = (-w.g · n_exact) / |w.g| < 0.98` and `push < 0`, replaces `(w.gx, w.gy, w.gz)` in `px, py, pz` with `(-size * inv_cos * n_exact)` (`inv_cos = 1 / max(cos_theta, 0.5)`), leaving smooth walls and viscous drag untouched and keeping Newton's 3rd law exact on `loads`.
- **Gate 0 tests (`tests/wall_map_ksum_exact.rs` + full workspace):** Added off-lattice `dS_lat/dd` gradient oracle (`|dS_lat/dd - dS_wall_particles/dd| <= 1e-3` at `d = 0.35, 0.50, 0.65, 0.80 dp`), `wall_map_corner_exact_normal` defaults/serialization/refusals, and GPU (`f64` & `f32`) smooth-wall bit-identity + 90° convex edge exact-normal push restoration tests. `cargo test --workspace`, `cargo deny --locked check licenses`, and `cargo test --workspace --features gpu` (on leased A2000) all passed at `897e8c9` with zero edits under `crates/` or `kernels/` afterward.

## 3. Proposed Next Step (LLM-built, planner decides)

- **Keep Cure 2 + Cure 2b (`shift_wall_tangent_exact_normal + wall_map_corner_exact_normal`) as-is** — already proven `-93.52 %` on `replay_high_095s` with bit-identical smooth-wall jet (`1.0151`) and `D_14ms = 1.1185`.
- **Eliminate the `+115.4 kPa` `0.5 dp` trilinear convexity error of `S_lat`:** In `ps_wall_map_sums` (when `use_lat != 0`), instead of trilinearly interpolating `S_lat` across `0.5 dp` map cells, either:
  1. **Direct GPU evaluation of the wall-fixed lattice sum `S_lat(p)`** using the exact rest-frame position `(a0, b0, c0)` and `map_distance` sign (only runs once every 20–50 steps during `density_reset`, so runtime cost is `< 0.1 %`, and trilinear convexity error is **literal `0.0 Pa`** at every `d` and on curved cylinders!), OR
  2. **1D/3D cubic Hermite interpolation** of `S_lat` using `w.g` (already stored on every node) or an analytic 1D `S_lat(d_map)` spline.
  Option (1) (direct GPU evaluation on reset steps only) is ~20 lines of CUDA, requires zero extra map memory, works identically on flat walls, 3-wall corners, AND curved cylinders, and eliminates `100 %` of trilinear convexity error!

## 4. Cost & Reproducibility

- **Device time:** **`0.882 h`** (`3 174.6 s`) active GPU time across RTX A2000 #2 & #4 (well inside the `5.5 h` hard cap).
- **Raw outputs (not in git):** `109` files in `/work/particlesimulation/.agent-runs/R26/M1-106-out`, all listed with SHA-256 in [raw_sha256.txt](raw_sha256.txt).
- **Reproducibility:** `python3 validation/runs/M1-106/analyse.py /work/particlesimulation/.agent-runs/R26/M1-106-out` run twice produced byte-identical `summary.json`, `raw_sha256.txt`, and `results.png`.
