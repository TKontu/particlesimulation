# M1-110: Raise `exact_wall_map` `MAX_MAP_NODES` to 4 GiB & M1-035 Step 1 `base_1.5mm` (`0.30 s` planner look)

LLM-built (R26/A41 executor), not expert-reviewed. Unblocks `base_1.5mm` (`807 514` fluid particles, `394 x 266 x 104 mm` housing) for [M1-035](../M1-035/RUNPLAN.md) with the smallest clean solver bound raise in `crates/particlesimulation/src/wall_map.rs` (**zero physics, kernel formula, or default scheme changes**; `kernels/wall_map.cu`, `validation/runs/M1-035/SCHEME.json`, and `validation/runs/M1-050/RULES.md` untouched). Executed `base_1.5mm` Step 1 (`0.30 s`, `--save-every 0.05`, `--frames`) on leased RTX A2000 #4 (`CUDA_VISIBLE_DEVICES=4`, GPU 3 paused and never used; 2nd A2000 left free for sibling lane `m1-035-step2-3mm-2mm`). Active GPU time: **`4.4939 h`** (within the `7.0 h` hard cap). Step 2 (`3.0 s` resume) was **NOT** started pending planner look.

> **No flow comparison verdict at `0.30 s`:** `0.30 s` is start-up only (disk ramp ends at `0.10 s`); the steady flow window is `1.0–3.0 s` in Step 2. No comparison against the `177.5 mL/s` measured target is claimed here.

## 1. Solver Fix & 32-bit Overflow Audit (`c759312`)

- **32-bit overflow audit up to `4 GiB` (`76_695_844` nodes):**
  - `crates/particlesimulation/src/wall_map.rs`: `MAX_MAP_NODES: u64 = (4u64 << 30) / (FIELDS as u64 * 4) = 76_695_844`; `map_size` computes `nodes: u128`; `WallMap::build`, `distance`, and `read` use 64-bit `usize` for all linear indexing (`total * FIELDS <= 1.074B` `f32` elements, `4.295 GB`); `points.len() <= 76.7M << u32::MAX`; `bytes()` returns `u64`.
  - `kernels/wall_map.cu`: `map_distance_only` (line 37), `map_distance` (line 56), and `map_read` (line 83) all widen indices to 64-bit `size_t` before multiplying by `PS_MAP_FIELDS` (`14`). Zero 32-bit overflow bugs found; `kernels/wall_map.cu` left untouched.
  - `crates/particlesimulation/src/wcsph.rs`: `DeviceMaps::new` uploads `&[f32]` via `cudarc` (`usize` / `size_t`), and `wall_map` JSON stats use `u64`.
- **TDD & change (`crates/particlesimulation/src/wall_map.rs`):**
  - Added unit test `wall_map::tests::housing_1_5mm_fits_and_0_5mm_is_refused` first and verified it failed under the old `1 GiB` (`19_173_961` nodes) bound.
  - Raised `MAX_MAP_NODES` from `1 GiB` (`19_173_961` nodes) to `4 GiB` (`76_695_844` nodes) and formatted the GB bound dynamically in the `map_size` error message (`MAX_MAP_NODES as f64 * FIELDS as f64 * 4e-9`).
  - Verified host workspace tests (`cargo test --workspace`), licence check (`cargo deny --locked check licenses`), and GPU wall-map tests (`cargo test --workspace --features gpu --test wall_map_ksum_exact --test gpu_wall_map`: 19/19 pass) all passed before committing `c759312` and building `RAW/program`.

## 2. Planner Look Verdict (`base_1.5mm`, `0.30 s`)

**`base_1.5mm` PASSES the `0.30 s` planner look cleanly** — all three M1-035 Step 1 spacings (`3 mm`, `2 mm`, `1.5 mm`) have now cleared Step 1:

- Completed all **`58 667 / 58 667`** steps to `0.30 s` without stopping (`stopped = null`) in **`4.4939 h`** (`16 177.93 s`) on one RTX A2000 (GPU 4).
- Peak GPU memory: **`2 754 MiB`** (`2.69 GiB` / `12 GiB` VRAM), with `wall_map` taking **`2.163 GB`** across all 3 bodies (`housing`: `541 x 371 x 155 = 31 110 205` nodes = `1.742 GB`; `collector_tank`: `124 x 371 x 103 = 4 738 412` nodes = `0.265 GB`; `disk`: `233 x 233 x 51 = 2 768 739` nodes = `0.155 GB`).
- Particle ledger closed on every step (`max_abs_residual = 0`, `steps_not_closing = 0`, `ids_unique = true`, `emit_deficit = 0`, `max_escaped = 0`).
- Peak oil speed: **`10.01 m/s`** vs `10.0 m/s` limit — only **`2`** excluded runaways (`0.000248 %` of `807 514` particles, `5.974e-6 kg`, `removed / collected = 0.000672`).
- **`0` particles inside housing walls** (`max_depth_m = 0.00 mm`), **`0`** inside `collector_tank`, **`25`** inside `disk` (`0` deeper than one spacing; `scene acceptance: pass = true`).
- `wall_map_guard`: **`19.51`** uses/step (`0.002416 %/step`), **`1 261`** particles ever put back (**`0.1562 %`**, lower than both `base_3mm` `0.2127 %` and `base_2mm` `0.1767 %`), total impulse **`0.005186 N s`** (**`0.07305 %`** of bath weight).
- Start-up window oil (`0–0.30 s` only): **`10.047 mL`** (`2 977` particles, `0.008892 kg`).
- Churning torque (`0.15–0.30 s` mean): **`0.1050 N m`** (`0.10–0.30 s` mean: `0.1050 N m`).
- `verdict.py`: returns **`VERDICT: cannot be told`** as expected at `0.30 s` (ends before the `1–3 s` steady window).
- 2D spatial xy mid-plane oil speed slices ([slices_030s.png](slices_030s.png)) at `t = 0.15 s` and `0.30 s` confirm a coherent sump bath, thin continuous oil film on the rotating disk, clean solid boundaries, collector splash jet reaching the teal dashed window, and return oil appearing behind `collector_tank` by `0.30 s`.
- `RAW/program` and checkpoints (`base_1.5mm.state_0000048890.bin`, `base_1.5mm.state_0000058666.bin`) are preserved intact in `/work/particlesimulation/.agent-runs/R26/M1-035-1.5mm-out` for Step 2 (`3.0 s`) resume.

seen: [summary.json](summary.json), [results.png](results.png), [slices_030s.png](slices_030s.png), [raw_sha256.txt](raw_sha256.txt).

![M1-110 0.30 s planner look summary](results.png)

![M1-110 base_1.5mm 2D xy mid-plane oil speed slices at t = 0.15 s and 0.30 s](slices_030s.png)

## 3. Complete 3-Spacing Step 1 (`0.30 s`) Look Table (`@100, beta = 0.02`)

`base_3mm` and `base_2mm` are from [M1-035 Step 1 (R26/A40, `601d43c`, RTX A2000 #2)](../M1-035/step1_summary.json); `base_1.5mm` is from this assignment (R26/A41, `c759312`, RTX A2000 #4).

| Metric | `base_3mm` (R26/A40) | `base_2mm` (R26/A40) | `base_1.5mm` (R26/A41) |
| --- | ---: | ---: | ---: |
| Status | **Completed (`0.30 s`)** | **Completed (`0.30 s`)** | **Completed (`0.30 s`)** |
| Stopped by solver? | No (`null`) | No (`null`) | No (`null`) |
| Steps done / target | `29 334 / 29 334` | `44 000 / 44 000` | `58 667 / 58 667` |
| Wall time / active GPU | `745.8 s` (`0.2072 h`) | `4 211.3 s` (`1.1698 h`) | `16 177.9 s` (`4.4939 h`) |
| Peak device memory | `418 MiB` (`wall_map`: `0.33 GB`) | `1 218 MiB` (`wall_map`: `0.96 GB`) | `2 754 MiB` (`wall_map`: `2.16 GB`) |
| Initial fluid particles | `98 731` | `344 068` | `807 514` |
| Ledger closes every step | **Yes** (`res=0`, `ids_unique`, `deficit=0`, `escaped=0`) | **Yes** (`res=0`, `ids_unique`, `deficit=0`, `escaped=0`) | **Yes** (`res=0`, `ids_unique`, `deficit=0`, `escaped=0`) |
| Peak oil speed vs `10 m/s` | `8.34 m/s` | `9.34 m/s` | `10.01 m/s` |
| Excluded runaways | **`0` (`0.0 %`)** | **`0` (`0.0 %`)** | **`2` (`0.000248 %`)** |
| Inside `collector_tank` / `disk` (`0.30 s`) | `1` / `1` (`0` > 1 dp) | `0` / `10` (`0` > 1 dp) | `0` / `25` (`0` > 1 dp) |
| Inside housing walls (`0.30 s`) | **`0`** (`0.00 mm`) | **`0`** (`0.00 mm`) | **`0`** (`0.00 mm`) |
| `wall_map_guard` uses / step | `0.494` (`0.00050 %/step`) | `7.639` (`0.00222 %/step`) | `19.509` (`0.00242 %/step`) |
| `wall_map_guard` ever put back | `210` (`0.2127 %`) | `608` (`0.1767 %`) | `1 261` (`0.1562 %`) |
| `wall_map_guard` by group (h / d / t) | `2 290` / `12 112` / `78` | `2 152` / `329 967` / `4 008` | `5 283` / `1 118 602` / `20 675` |
| `wall_map_guard` impulse (vs bath weight) | `0.00452 N s` (`0.0650 %`) | `0.00455 N s` (`0.0635 %`) | `0.00519 N s` (`0.0731 %`) |
| Oil at window (`0–0.30 s` start-up only) | `1.485 mL` (`55` pts, `0.001314 kg`) | `20.128 mL` (`2 516` pts, `0.017813 kg`) | `10.047 mL` (`2 977` pts, `0.008892 kg`) |
| Churning torque (`0.15–0.30 s` mean) | `0.1301 N m` (`0.10–0.30 s`: `0.1384`) | `0.1371 N m` (`0.10–0.30 s`: `0.1368`) | `0.1050 N m` (`0.10–0.30 s`: `0.1050`) |
| `verdict.py` | `cannot be told` (ends at `0.3 s`) | `cannot be told` (ends at `0.3 s`) | `cannot be told` (ends at `0.3 s`) |

## 4. Preserved Artifacts & Reproducibility

- **Raw outputs (outside git):** `/work/particlesimulation/.agent-runs/R26/M1-035-1.5mm-out` — contains `program`, `cases/`, `base_1.5mm.json`, `look_base_1.5mm.json`, `look_base_1.5mm/frame_{0..4}.csv`, `base_1.5mm.state_0000048890.bin`, `base_1.5mm.state_0000058666.bin`, and `run_base_1.5mm.log`. All SHA-256 checksums are recorded in [raw_sha256.txt](raw_sha256.txt).
- **Reproducibility:** Running `python3 validation/runs/M1-110/analyse.py /work/particlesimulation/.agent-runs/R26/M1-035-1.5mm-out` twice produces byte-identical `summary.json`, `raw_sha256.txt`, and `results.png`.
