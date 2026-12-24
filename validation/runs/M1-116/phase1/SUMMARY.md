# M1-116 Phase 1 — Block-Sparse / Tiled Exact Wall Maps: Validation Summary

**Assignment:** R26/A131 (`M1-116` Phase 1 ONLY — opt-in `wcsph.wall_map_sparse`, default `false`, lifecycle promoted/folded in `M1-123`).
**Authorship:** LLM-built, not expert-reviewed.
**Pre-registered tolerances:** [TOLERANCES.md](TOLERANCES.md) (committed at `232f59a` prior to first GPU comparison run).
**Machine-readable record:** [comparison.json](comparison.json).
**Hardware:** NVIDIA RTX A2000 12 GB (GPU 4) via `gq` leases `339ecddbae` (`cpu:4`), `7923ab27a5` (GPU test suite), `b2a57683d9` (scale, throughput, `parity_fast`), and `ebf59d635d` (`parity_locked`).

## Verdict: PASS (All 6 Acceptance Criteria Met)

1. **Architecture & Zero-Dense Streaming Builder (`crates/particlesimulation/src/wall_map/sparse.rs`):**
   - Stores `4 × 4 × 4` (`64`-node) bricks addressed via a `u32` brick table (`ceil(dims / 4)`) with two reserved constant sentinel bricks: brick `0` (`SENTINEL_OUTSIDE`, `d = +reach/dp`, all other fields `0`) and brick `1` (`SENTINEL_INSIDE`, `d = -reach/dp`, full-space constants, `G = 0`).
   - Streaming 2-pass narrow-band builder classifies bricks via 1-Lipschitz SDF bounds and deduplicates/integrates active bricks in exact `(z, y, x)` raster order without ever allocating the dense node grid.
   - Companion CUDA variants compiled via `-DPS_MAP_SPARSE` (`wall_map_sparse`, `wall_map_sparse_half`, `wall_map_fast_sparse`, `wall_map_fast_sparse_half`), leaving all dense PTX binaries 100% untouched.
   - `nvcc -cubin -arch=sm_86 --ptxas-options=-v` confirmed **`0 B` register spill** (`0 bytes spill stores, 0 bytes spill loads`) across all **70 / 70** sparse entry functions.
2. **Host Bit-Identity & Guard Recovery (`cargo test --workspace --release`, 174 lib + integration tests PASS):**
   - Sampled `> 120,000` in-reach points plus brick-boundary straddling cells across all 5 `WallShape` variants (`Outside`, `Box` plain and with `hole`, `Cylinder`, `OutsideCylinder`, `InvoluteGear`): **0 ULP (bit-identical)** across all 14 primary fields, all 6 `central` `K_kl` fields (`ViscosityForm::MonaghanCentral`), `distance()` `(d, slope)`, `ReachMap::build()`, and `f16` (`wall_map_half`).
   - Away from the band: `ReachMap` bits clear far outside with `d = +2h > 0`; deep inside (`5 dp` inside each shape), `d = -2h < 0` with `0` slope (matching dense `WallMap` clamping at `-2h` and existing `wall_map.rs:1221` contract). Inside the active band `d in (-2h, 0)`, `wall_map_guard` pushback is 100% bit-identical to dense across all 5 shapes.
   - `cargo deny --locked check licenses` PASS.
3. **GPU Test Suite (`gq` lease `7923ab27a5`, RTX A2000 GPU 4): 25 / 25 PASS (`0` edits to existing tests):**
   - `gpu_wall_map_sparse` (3/3 PASS: bit-identical dense vs sparse across `wall_map.cu` FP64/FP32/Half/Central/Pinch and `wall_map_fast.cu` `cuda-floor-030` + mismatched storage rejection).
   - `gpu_wall_map_fast` (7/7), `gpu_wall_map_half` (8/8), `gpu_wall_map_pinch` (3/3), `gpu_wall_reach` (4/4).
4. **GPU Numerical Parity on `base_2mm` (`0.30 s`, RTX A2000 GPU 4):**
   - **`cuda-floor-030` (`wall_map_fast_f32 + wall_map_half`, `26,830` steps, `580 -> 356 MiB` VRAM):** **100% byte-identical (`0` diffs, 0 ULP)** apart from timing, memory, path, and sparse-metadata fields.
   - **Locked `M1-035` baseline (`wall_map.cu`, `44,000` steps, `1,218 -> 770 MiB` VRAM):** max absolute leaf difference across the entire run record is **`5.55e-17`** (`2^-54`, 1 ULP FP64 from non-deterministic `atomicAdd` thread order in `ps_wall_map_guard`, as documented in `wcsph.rs:3360`); `0` differences in particle counts, ledger, drained volume, inside-wall counts, or `acceptance`.
5. **Throughput Parity (Warm Interleaved `A-B-A-B`, RTX A2000 GPU 4, lease `b2a57683d9`):**

| Stack (`base_2mm`) | Dense mean (M ps/s) | Sparse mean (M ps/s) | Ratio (sparse / dense) | Target (`>= 0.97x`) |
| --- | ---: | ---: | ---: | --- |
| Locked `M1-035` (`wall_map.cu`) | 3.898 | 3.882 | **0.9957x** | PASS |
| `cuda-floor-030` (`wall_map_fast_f32 + wall_map_half`) | 29.624 | 29.236 | **0.9869x** | PASS |

6. **Memory & Scale on RTX A2000 12 GB (`gq` lease `b2a57683d9`):**

| Case | Storage | Steps | Fluid particles | Map bytes (MB) | Compression (vs dense same-prec) | Peak VRAM (MiB) | Peak host RSS (MiB) | Total wall (s) | `acceptance.pass` |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `base_1.5mm` | Dense `f32` | 108 | 807,514 | 2,162.6 | 1.00x | 2,786 | 2,409 | 78.1 | `true` |
| `base_1.5mm` | Sparse `f32` | 108 | 807,514 | 892.7 | **2.42x** | **1,570** | **1,157** | 73.7 | `true` |
| `base_1.5mm` | Sparse `f16` | 108 | 807,514 | 447.6 | **2.42x** (4.83x vs f32) | **1,122** | 1,442 | 76.0 | `true` |
| `M1-035 base_1.0mm` (`97.95 M` housing nodes) | Sparse `f32` | 22 | 2,757,248 | 1,859.8 | **3.58x** | **2,692** | 2,231 | 57.5 | `true` |
| `M1-035 base_1.0mm` (`97.95 M` housing nodes) | Sparse `f16` | 101 | 2,757,248 | 933.7 | **3.57x** (7.13x vs f32) | **1,796** | 2,772 | 91.3 | `true` |
| Target casing `2.0 mm` (`420×440×260 mm`) | Dense `f32` | 112 | 928,200 | 3,180.8 | 1.00x | 3,332 | 3,969 | 37.0 | `true` |
| Target casing `2.0 mm` (`420×440×260 mm`) | Sparse `f32` | 112 | 928,200 | 809.0 | **3.93x** | **1,060** | **1,135** | 20.8 | `true` |
| Target casing `2.0 mm` (`420×440×260 mm`) | Sparse `f16` | 112 | 928,200 | 406.3 | **3.91x** (7.83x vs f32) | **676** | 1,408 | 21.0 | `true` |
| Target casing `1.5 mm` (`136.4 M` virtual nodes) | Sparse `f32` | 54 | 2,172,015 | 1,602.8 | **4.60x** | **2,180** | 2,089 | 22.7 | `true` |
| Target casing `1.5 mm` (`136.4 M` virtual nodes) | Sparse `f16` | **1,014** | 2,172,015 | **805.6** | **4.58x** (9.15x vs f32) | **1,412** | 2,580 | 113.8 | `true` |

Both `M1-035 base_1.0mm` (previously blocked at `5.11 GiB` dense housing > `4.00 GiB` `MAX_MAP_NODES`) and Target Casing `1.5 mm` (previously blocked at `7.10 GB` dense) now allocate and run cleanly on a single RTX A2000 12 GB with `0` particles inside housing walls and exact mass/count conservation.

## 2D Spatial Particle Slices

- **Dense vs Sparse parity (`base_2mm` `cuda-floor-030` at `t = 0.30 s`):** [slices_base2mm.png](slices_base2mm.png)
- **Target casing `1.5 mm` Sparse `f16` (`1,014` steps, `2.17 M` fluid, `1,412 MiB` VRAM):** [slices_casing15mm.png](slices_casing15mm.png)

## Raw Output SHA-256 Manifest (`> 100 kB`, stored under `/work/particlesimulation-data/validation/runs/M1-116/phase1/`)

| Size (bytes) | SHA-256 | Relative path |
| ---: | --- | --- |
| 414,972 | `2638ed462c6d7f563f74db3541a9f61544e05f47fb14e10a8fe4f7ee015f44d9` | `records/parity_base2mm_fast030_dense/parity_base2mm_fast030_dense.json` |
| 27,592,843 | `de9f9cdc8d962e684c0cd6ca4eeff36e59ab656a63cf85f2a29c799a68b1b432` | `records/parity_base2mm_fast030_dense/parity_base2mm_fast030_dense.state_0000026829.bin` |
| 416,584 | `7aa2328b2499d7bd76e4cd2bfd865a41f3f96ce5c4dcab679e2ecb01876527b8` | `records/parity_base2mm_fast030_sparse/parity_base2mm_fast030_sparse.json` |
| 27,592,866 | `d8f02f2820843dd993da30b48491fda5131c03b5f360e2b270b368a4c5ee8f42` | `records/parity_base2mm_fast030_sparse/parity_base2mm_fast030_sparse.state_0000026829.bin` |
| 648,646 | `8e8a1600fa88f8cebe5ed2f4bf34bac9c76b16d16b69a0da55bdc56cdd3a402d` | `records/parity_base2mm_locked_dense/parity_base2mm_locked_dense.json` |
| 27,632,517 | `7ba1ec7635472b8c84f175b25d3cdb2bf9a94b4ceae9acb5d52404ed505b6d06` | `records/parity_base2mm_locked_dense/parity_base2mm_locked_dense.state_0000043999.bin` |
| 650,246 | `0111cc7f8577639b62929924073f21a3c47b0447b3f093bf0cb809ef9b53aeb6` | `records/parity_base2mm_locked_sparse/parity_base2mm_locked_sparse.json` |
| 27,632,540 | `80ac094c7f91d1a9f52261b1c7ef5fdcdeaf2d0563ab8f59acba8c1f6ce9a12d` | `records/parity_base2mm_locked_sparse/parity_base2mm_locked_sparse.state_0000043999.bin` |
| 147,700,515 | `e6ccfd0dba1ae36e3b4eedf83d012132c032368cb3dd96bc29bdd0059f50bac1` | `records/scale_casing15mm_sparse_f16_1000steps/scale_casing15mm_sparse_f16_1000steps.state_0000001013.bin` |
