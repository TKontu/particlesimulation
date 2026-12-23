# M1-036 FZG C-PT & M1-035 `base_1.0mm` CPU-Only `--init-only` Preflight

**Authorship & environment:** LLM-built (R26/A116), not expert-reviewed. Executed 100% on **CPU only** (`particlesimulation run --init-only`, zero GPU lease, zero GPU execution). Machine-readable record: [preflight.json](preflight.json).

## 1. FZG C-PT Preflight (9 Primary Cases + 2 `OP-11 1.5 mm` Sensitivity Variants, `cuda-floor-030`)

All 11 cases passed `particlesimulation --init-only` with **`0` fluid particles inside pinion, wheel, or housing solids**, `0` wall particles (`exact_wall_map: true`), and all `WallMap` bodies well below `MAX_MAP_NODES = 76,695,844` (`4.00 GiB` f32 / `2.00 GiB` f16) and the RTX A2000 `12 GB` VRAM budget.

| Case | `dp` (mm) | Fluid particles | Mass (kg, nom 0.652) | Inside solids | `c0` (m/s) | `dt` (µs) | Limiter | Steps (`T_sim`) | Housing nodes (M) | Total map f32 / f16+K (GiB) | Cap `4 GiB` | Est. A2000 h (nom.) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- | --- | ---: |
| `op03_2.0mm` | 2.0 | 91,440 | 0.6320 | 0 | 23.33 | 47.93 | acoustic | 20,865 (1.0 s) | 3.61 | 0.231 / 0.115 | OK | 0.01 |
| `op03_1.5mm` | 1.5 | 216,300 | 0.6307 | 0 | 23.33 | 35.95 | acoustic | 27,819 (1.0 s) | 8.09 | 0.512 / 0.256 | OK | 0.04 |
| `op03_1.0mm` | 1.0 | 747,735 | 0.6460 | 0 | 23.33 | 23.96 | acoustic | 41,729 (1.0 s) | 24.26 | 1.482 / 0.741 | OK | 0.23 |
| `op10_2.0mm` | 2.0 | 91,440 | 0.6320 | 0 | 118.11 | 9.47 | acoustic | 52,814 (0.5 s) | 3.61 | 0.231 / 0.115 | OK | 0.04 |
| `op10_1.5mm` | 1.5 | 216,300 | 0.6307 | 0 | 118.11 | 7.10 | acoustic | 70,418 (0.5 s) | 8.09 | 0.512 / 0.256 | OK | 0.11 |
| `op10_1.0mm` | 1.0 | 747,735 | 0.6460 | 0 | 118.11 | 4.73 | acoustic | 105,627 (0.5 s) | 24.26 | 1.482 / 0.741 | OK | 0.58 |
| `op11_2.0mm` | 2.0 | 91,440 | 0.6320 | 0 | 177.16 | 6.31 | acoustic | 79,218 (0.5 s) | 3.61 | 0.231 / 0.115 | OK | 0.05 |
| `op11_1.5mm` | 1.5 | 216,300 | 0.6307 | 0 | 177.16 | 4.73 | acoustic | 105,624 (0.5 s) | 8.09 | 0.512 / 0.256 | OK | 0.17 |
| `op11_1.0mm` | 1.0 | 747,735 | 0.6460 | 0 | 177.16 | 3.16 | acoustic | 158,436 (0.5 s) | 24.26 | 1.482 / 0.741 | OK | 0.87 |
| `op11_1.5mm_no_wall_suction` | 1.5 | 216,300 | 0.6307 | 0 | 177.16 | 4.73 | acoustic | 105,624 (0.5 s) | 8.09 | 0.512 / 0.256 | OK | 0.17 |
| `op11_1.5mm_monaghan_central` | 1.5 | 216,300 | 0.6307 | 0 | 177.16 | 4.73 | acoustic | 105,624 (0.5 s) | 8.09 | 0.512 / 0.476 | OK | 0.17 |

Notes:
- `op11_1.5mm_monaghan_central` sets `viscosity_form: "monaghan_central"` and `viscous_cfl: 0.05`; at `1.5 mm` (`dt_viscous = 266.4 µs` vs `dt_acoustic = 4.73 µs`), the run remains **acoustic-limited** with identical step count and adds `0.219 GiB` for the 6-field central viscosity map table (`K_kl`).
- Realised oil mass ranges from `0.6307 kg` (`1.5 mm`) and `0.6320 kg` (`2.0 mm`) to `0.6460 kg` (`1.0 mm`) vs the analytical pitch-disc estimate `0.652 kg` (`0.9–3.3%` below nominal due to the `0.5 dp` solid clearance shell and discrete involute tooth-space volume).

## 2. `M1-035` `base_1.0mm` CPU `--init-only` & `WallMap` Node-Cap Audit

- **Geometry:** housing `394 × 266 × 104 mm`, `fill_height_m = 0.078 m`, `spacing_m = 0.001 m` (`1.0 mm`), `cuda-floor-030` profile + `reorder_every = 1000`.
- **`--init-only` result:** `init_only_ok = True`, `pass = True`, `rest_check.ok = True`, **`2,757,248` fluid particles** (`2.4402 kg`), `0` wall particles, **`0` fluid inside bodies**.
- **Time step (`cfl = 0.41`, `c0 = 100.0 m/s`):** `dt = 5.591 µs` (`acoustic`), `536,586` steps for `3.0 s`.
- **`WallMap` node-cap verdict (`MAX_MAP_NODES = 76,695,844`, `4.00 GiB` f32):** **EXCEEDS CAP — REQUIRES M1-116**.

| Body | Map dims (`nx × ny × nz`) | Nodes (M) | `f32` (56 B/node, GiB) | `f16` (`wall_map_half`, 28 B/node, GiB) | vs `MAX_MAP_NODES` (`76.70 M`) |
| --- | --- | ---: | ---: | ---: | --- |
| `housing` | `803 × 547 × 223` | 97.95 | 5.109 | 2.554 | **EXCEEDS** |
| `disk` | `337 × 337 × 65` | 7.38 | 0.385 | 0.193 | OK |
| `collector_tank` | `175 × 547 × 143` | 13.69 | 0.714 | 0.357 | OK |
| **Total (3 bodies)** | — | **119.02** | **6.207** | **3.104** | **BLOCKED ON HOUSING** |

- **Why `--init-only` passed while GPU execution will refuse:** `SceneCase::initial_state()` builds only the fluid lattice and checks `wall_shapes()` validity; `wall_map::map_size()` is enforced inside `scene::build_solver()` (`wall_map::build_maps_for`), which rejects the housing map at **`97,950,743` nodes (`5.11 GiB` f32 > `4.00 GiB` cap)** before any GPU allocation.
- **Actionable finding for `M1-035` `base_1.0mm`:** Even though `wall_map_half` (`f16`) brings the total 3-body device map down to **`3.10 GiB`** (which fits inside the RTX A2000 `12 GB` VRAM alongside `2.76 M` fluid particles), the host `f32` dense `WallMap` build exceeds `MAX_MAP_NODES` (`76.70 M` nodes, `4.00 GiB`). Running `M1-035 base_1.0mm` therefore **requires either `M1-116` Phase 1 sparse wall maps or a direct `f16` host-build / cap raise** before scheduling on GPU.
- **Projected RTX A2000 cost (LLM-built estimate at `0.22601 GPU-h/s` / `37.82 M ps/s`, `cfl=0.41`):** **`3.62 .. 4.35 GPU-h/s`** (nominal .. `1.20×` size penalty), i.e. **`~10.9–13.0 h`** for a `3.0 s` run once the housing map cap is lifted.
