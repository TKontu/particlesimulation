# M1-035 `base_1.0mm` CPU-Only `--init-only` Preflight

**Authorship & environment:** LLM-built (`R26/A132`), not expert-reviewed. Executed 100% on **CPU only** (`gq run -c cpu:4`, lease `e1a761d591`, zero GPU lease, zero GPU execution) against `particlesimulation` built cleanly at commit `765ae25bc11bdafc30c01cc208f9f75a3700e745`.
**Machine-readable record:** [preflight.json](preflight.json).

---

## 1. Schema & Initial-State Verification (`--no-sparse`, Pre-`A131` `main`)

All three cases (`base_2mm.json`, `base_1.5mm.json`, `base_1mm.json`) were generated via `build_cases.py --spacings 2,1.5,1 --no-sparse` and validated with `particlesimulation run <case> --init-only`.

- **100% schema parity:** Every `cuda-floor-030` field (`cfl`, `shift_interval_steps`, `shift_single_precision`, `reorder_every`, `wall_map_corner_convex_only`, `wall_map_reach_test`, `wall_map_half`, `wall_map_fast_f32`, `listless_float4`, `listless_slim_f32`, `riemann_dissipation_min_beta`, `riemann_dissipation_gravity_cut`, `riemann_dissipation_froude_scale`) parsed cleanly against `#[serde(deny_unknown_fields)]` `WcsphParams` and passed `SceneCase::validate()`.
- **`wall_map_sparse` note:** `--no-sparse` was used for this CPU preflight on `765ae25` because `wall_map_sparse` is being added in parallel by `R26/A131` (`M1-116` Phase 1). Once `A131` lands, GPU runs use `--sparse` (default in `build_cases.py`).

| Case | `dp` (mm) | `pass` | `rest_check.ok` | Fluid particles | Wall particles | Inside solids | Realised mass (kg) | `c0` (m/s) | `dt` (µs, acoustic) | Steps (`3.0 s`) |
| --- | ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `base_2mm` | 2.0 | `True` | `True` | 344,068 | 0 | 0 | 2.436001 | 100.0 | 11.1818 | 268,293 |
| `base_1.5mm` | 1.5 | `True` | `True` | 807,514 | 0 | 0 | 2.411943 | 100.0 | 8.3864 | 357,724 |
| `base_1mm` | 1.0 | `True` | `True` | 2,757,248 | 0 | 0 | 2.440164 | 100.0 | 5.5909 | 536,586 |

---

## 2. Dense vs Sparse `WallMap` Node-Cap Audit (`MAX_MAP_NODES = 76,695,844`)

Using the exact `wall_map::map_size` formula (`NODES_PER_SPACING = 2.0`, `FIELDS = 14`, `56 B/node` f32, `28 B/node` f16):

| Case | Housing dims (`nx × ny × nz`) | Housing nodes (M) | Total 3-body nodes (M) | Total dense `f32` / `f16` (GiB) | Dense cap (`76.70 M`) | Requires `wall_map_sparse` | Est. A2000 `3.0 s` (LLM est., h) |
| --- | --- | ---: | ---: | ---: | --- | --- | --- |
| `base_2mm` | `409 × 281 × 119` | 13.68 | 16.58 | 0.865 / 0.432 | OK | No (enabled for scheme parity) | `0.68 – 0.81` |
| `base_1.5mm` | `543 × 372 × 156` | 31.51 | 38.23 | 1.994 / 0.997 | OK | No (enabled for scheme parity) | `2.12 – 2.55` |
| `base_1mm` | `803 × 547 × 223` | **97.95** | 119.02 | 6.207 / 3.104 | **EXCEEDS** | **YES (`R26/A131` `M1-116` Phase 1)** | `10.87 – 13.04` |

- At `1.0 mm`, `disk` (`337 × 337 × 65 = 7.38 M` nodes) and `collector_tank` (`175 × 547 × 143 = 13.69 M` nodes) are well below `MAX_MAP_NODES`, while `housing` (`803 × 547 × 223 = 97.95 M` nodes, `5.109 GiB` dense f32) exceeds `MAX_MAP_NODES = 76.70 M` (`4.00 GiB`).
- Enabling `wall_map_sparse = true` (from `R26/A131`) removes the dense housing interior and unblocks GPU launch of `base_1mm` on a single RTX A2000 12 GB (`<= 4.5 GiB` projected peak VRAM).
