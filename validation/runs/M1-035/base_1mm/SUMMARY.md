# M1-035 `base_1.0mm` Study Summary (`cuda-floor-030` + `wall_map_sparse`)

**Assignment:** `R26/A133` (`M1-035-base1mm-study`, code revision `87cfd783cb4c6d8f799f04120be6182b7f7e6c90`).
**Authorship:** LLM-built, not expert-reviewed.
**Frozen rules:** [RULES.md](RULES.md) (unmodified from `87cfd78`).
**Machine-readable summary:** [summary.json](summary.json).
**Reference measurement:** Leprince et al. (2012), operating point `F047` (`validation/data/leprince_2012/flow_measured.csv`): **`177.5 ± 14.2 mL/s`** (`U_exp = 14.2 mL/s`, with `9.9 mL/s` reported beside it per `validation/runs/M1-050/RULES.md`).

---

## 1. Frozen Outcome-Ladder Verdict (`RULES.md` §6)

- **Verdict:** **`fail_health`** (Priority 1) — **STOPPED before Stage B (`base_1mm`)**.
- **Exact failing health gate (`RULES.md` §3 Gate #6, `M1-109` `wall_map_guard`):**
  - `base_2mm`: `wall_map_guard.ever_put_back = 8,202` (**`2.384%`** of `344,068` initial fluid > `1.0%` limit).
  - `base_1.5mm`: `wall_map_guard.ever_put_back = 12,109` (**`1.500%`** of `807,514` initial fluid > `1.0%` limit).
- **Stage B (`base_1mm`) status:** **Not launched** (saved `~11–13 GPU-h` on RTX A2000 per the frozen Stage A health gate).
- **Every other Section 3 health gate and Section 4 steadiness check PASSED on both Stage A controls:**
  - `scene.acceptance.pass = true`, `circulation.stopped = null`, particle ledger closes on every step (`max_abs_residual = 0`, `steps_not_closing = 0`), unique IDs, `0` escaped, `0` emit deficit, `0` fluid inside housing walls, `0` / `2` fluid inside collector tank (`0.000%` / `0.0035%` of counted `<= 1.0%`), `0` / `27` runaways (`0.000%` / `0.0033% <= 1.0%`), `wall_map_guard.uses_per_step = 0.00472%` / `0.00361%` (`<= 0.02%`), and both runs are steady over `1–3 s`.

---

## 2. Per-Spacing Results (`2.0`, `1.5`, `1.0 mm`)

> **Note:** `Q ± U_stat`, `E`, and steadiness values below for `base_2mm` and `base_1.5mm` are **diagnostic only** (uncounted because both runs have status `fail_health` under `RULES.md` §3 Gate #6). `U_num` and `U_base` are `null` because Stage B (`base_1mm`) was not launched.

| Metric | `base_2mm` (`2.0 mm`) | `base_1.5mm` (`1.5 mm`) | `base_1mm` (`1.0 mm`) |
| --- | --- | --- | --- |
| Status (`RULES.md` §3) | `fail_health` (Gate #6 only) | `fail_health` (Gate #6 only) | Not launched (Stage A gate stop) |
| `gq` lease ID (RTX A2000 12 GB) | `b7cf6d39d5` (GPU 4) | `02316b4c68` (GPU 2) | — (build lease: `5c201f46e5`, `cpu:4`) |
| Fluid particles (`N_init`) | `344,068` | `807,514` | `2,757,248` (`--init-only` verified) |
| Steps to `3.0 s` (`dt_s`) | `268,293` (`11.182 µs`) | `357,724` (`8.386 µs`) | `536,586` (`5.591 µs`, not run) |
| Diagnostic `Q ± U_stat` (`1–3 s`, mL/s) | `107.76 ± 5.81` *(uncounted)* | `70.48 ± 3.41` *(uncounted)* | — |
| Diagnostic `E` vs `177.5 ± 14.2 mL/s` (`9.9` beside) | `-69.74` (`60.71%` of meas.) | `-107.02` (`39.71%` of meas.) | — |
| Flow drift `\|Q(2–3) - Q(1–2)\|` (`<= 14.0 mL/s`) | `8.61 mL/s` (steady) | `5.25 mL/s` (steady) | — |
| Near-wall level drift (`<= 0.50 mm`) | `0.386 mm` (steady) | `0.186 mm` (steady) | — |
| Scheme-stack delta vs legacy `base_1.5mm = 64.3 mL/s` | — *(legacy 2 mm: `113.4` not steady)* | `+6.18 mL/s` (`+9.6%`, diagnostic) | — |
| `U_num` / `U_base` | — | — | `null` / `null` (`1.0 mm` not run) |
| `M1-084` removed / collected (whole `0–3 s`) | `0.000000` (`0.0 / 0.2771 kg`) | `0.000471` (`8.06e-5 / 0.1711 kg`) | — |
| `M1-084` removed / collected (`1–3 s` diag.) | `0.000000` (`0.0 / 0.1907 kg`) | `0.000359` (`4.48e-5 / 0.1247 kg`) | — |
| Runaways / excluded (`<= 1.0%` of `N_init`) | `0` (`0.000%`) | `27` (`0.0033%`) | — |
| Inside housing walls / collector tank / disk | `0` / `0` / `9` | `0` / `2` (`0.0035%`) / `25` | — |
| `wall_map_guard` `ever_put_back` (`<= 1.0%`) | **`8,202` (`2.384%`) FAIL** | **`12,109` (`1.500%`) FAIL** | — |
| `wall_map_guard` `uses_per_step` (`<= 0.02%`) | `16.22` (`0.00472%`) PASS | `29.18` (`0.00361%`) PASS | — |
| `wall_map_guard` `most_uses_of_one_particle` | `10,298` | `35,014` | — |
| `wall_map_guard` net impulse (`%` of `m g T`) | `0.0492 N·s` (`0.069%`) | `0.0290 N·s` (`0.041%`) | — |
| Peak device memory (`<= 12,288 MiB`) | `388 MiB` | `772 MiB` | — |
| Solver elapsed / cost (`GPU-h/s`) | `2,686.1 s` / `0.2487 GPU-h/s` | `8,637.1 s` / `0.7997 GPU-h/s` | — |

### `wall_map_guard` Breakdown by Wall Group

| Wall group | `base_2mm` uses (`%` of `4.35 M`) | `base_2mm` `\|J\|` (N·s) | `base_1.5mm` uses (`%` of `10.44 M`) | `base_1.5mm` `\|J\|` (N·s) |
| --- | ---: | ---: | ---: | ---: |
| `disk` (rotating `1000 rpm`) | `3,638,696` (`83.6%`) | `0.04615` | `8,275,497` (`79.3%`) | `0.02899` |
| `collector_tank` | `385,679` (`8.9%`) | `0.00710` | `1,410,592` (`13.5%`) | `0.00046` |
| `housing` | `328,565` (`7.5%`) | `0.00120` | `753,947` (`7.2%`) | `0.00041` |

---

## 3. Diagnostic Notes for Planner Decision

1. **Why Gate #6 tripped while physical behavior remained clean:**
   - `ever_put_back` is a *cumulative lifetime counter* of distinct particles that ever touched the wall-map guard over `268k–358k` steps (`3.0 s`), with `79–84%` of guard uses occurring on the rotating `1000 rpm` disk surface.
   - Instantaneous guard activity is tiny (`uses_per_step = 0.0047%` at `2.0 mm`, `0.0036%` at `1.5 mm`, both `~4–5×` below the `0.02%` limit), and total guard impulse is `< 0.07%` of bath weight × `T_sim` (`0.069%` at `2.0 mm`, `0.041%` at `1.5 mm`).
   - Both `ever_put_back` (`2.384% -> 1.500%`) and `uses_per_step` (`0.00472% -> 0.00361%`) **decrease with spacing refinement** (roughly scaling with disk surface-to-volume ratio `~dp`). Extrapolating to `1.0 mm` suggests `~1.0%` over `3.0 s` — right on the frozen `1.0%` boundary.
2. **Scheme-stack delta (`cuda-floor-030` + `wall_map_sparse` vs legacy `SCHEME.json`):**
   - On `base_1.5mm`, the new stack produced `70.48 ± 3.41 mL/s` (steady) vs legacy `64.29 ± 1.5 mL/s` (steady): **`+6.18 mL/s`** (`+9.6%`).
   - On `base_2mm`, the new stack produced `107.76 ± 5.81 mL/s` (steady) vs legacy `113.4 ± 4.7 mL/s` (not steady, level drift `0.735 mm`).
   - Throughput on RTX A2000 12 GB (`0.249` and `0.800 GPU-h/s`) closely matched the `RUNPLAN.md` estimates (`~0.23–0.27` and `~0.71–0.85 GPU-h/s`).
3. **Options for planner before launching `base_1mm` (`~11–13 GPU-h`):**
   - **Option A (diagnose disk guard at `cfl = 0.41` + `wall_map_half`):** Run a short `0.3–1.0 s` `base_2mm` ablation comparing legacy `cfl = 0.25` / `f32` wall map vs `cfl = 0.41` / `wall_map_half` to determine whether `ever_put_back > 1.0%` over `3.0 s` is inherent to `3.0 s` rotating-disk splash or caused by a specific `cuda-floor-030` knob.
   - **Option B (amend `RULES.md` §3 Gate #6 with a dated, flow-independent note):** If `ever_put_back` over a `3.0 s` churning run is expected to scale with cumulative disk-contact turnover while `uses_per_step <= 0.02%` and impulse share `< 0.1%`, record a dated rule update before authorizing Stage B (`base_1mm`).

---

## 4. Visual Artifacts (Charts & 2D Spatial Particle Slices)

- Summary chart: [summary_chart.png](summary_chart.png)
- `base_2mm` 2D spatial particle slices (`t = 0.75, 1.50, 3.00 s`, mid-plane `xy`, colored by speed): [slices_base_2mm.png](slices_base_2mm.png)
- `base_1.5mm` 2D spatial particle slices (`t = 0.75, 1.50, 3.00 s`, mid-plane `xy`, colored by speed): [slices_base_1.5mm.png](slices_base_1.5mm.png)

Visual inspection of both 2D slice sets confirms clean bath geometry, intact oil sheet ejection from the rotating disk into the collector window, stable sump levels behind the collector tank, and zero visible leakage into the housing walls or collector tank interior.

---

## 5. Required Film-Resolution Caveat (`RULES.md` §6)

> *"At `1.0 mm`, the `~1.3 mm` disk oil film estimated by Leprince et al. (2012) is `~1.3` particles thick (barely above one layer); three spacings `(2.0, 1.5, 1.0) mm` do not by themselves prove asymptotic convergence order."*

---

## 6. Raw Output SHA-256 Manifest (`> 100 kB`)

All raw run outputs are archived outside git under `/work/particlesimulation-data/validation/runs/M1-035/base_1mm/`:

| Relative path | Size (bytes) | SHA-256 |
| --- | ---: | --- |
| `base_1.5mm/frames/frame_0.csv` | 41,879,641 | `0486195fb35fe52c8956d7fe1de81e5fd4d2cb7b53960e7f5f51816825141f9d` |
| `base_1.5mm/frames/frame_1.csv` | 42,607,490 | `75f5be97171d8319dcbe60322722cdac70db042cc04d3ef48cb9a3c0044cff7c` |
| `base_1.5mm/frames/frame_2.csv` | 42,603,878 | `0106333afa6c98bff4fc3eacb38d05dd18a447b2d38f774bf597636c9f7acc65` |
| `base_1.5mm/frames/frame_3.csv` | 42,593,502 | `444f5e357ef08d159dfe5c4e9ae6f60c91a71823043110ddecfd80c44cfc90cd` |
| `base_1.5mm/frames/frame_4.csv` | 42,574,142 | `f049c748858230349c4bd7ad2b7f717514ae7fbd6001a67251702b3f28e0b1a6` |
| `base_1.5mm/record.json` | 5,212,927 | `a3c72ceb03497b4d4b39a5ccd31e939d78c3fcb826c9fd468c7d0b20f57fd809` |
| `base_1.5mm/record.state_0000351817.bin` | 65,436,936 | `289bdb3607f45ed5c9c85c9aae1d017c302a0e3cbec8e729f1e9d6652dfb5380` |
| `base_1.5mm/record.state_0000357723.bin` | 65,450,800 | `801b08e074510c981f8230c74ec2c848c415de9a6d90a163c806cc0e7aeb9cab` |
| `base_2mm/frames/frame_0.csv` | 17,780,449 | `c4ddd12f600bb1ff6e8d3f30dd40c1524cdfd1d951d24d5aa37fe68fb93543d5` |
| `base_2mm/frames/frame_1.csv` | 18,059,104 | `ed75fa746db37529ae08b1148c16bbe6ceac657ebb4288ba2afac9db418f45c7` |
| `base_2mm/frames/frame_2.csv` | 18,055,290 | `b14ad88a4143756b589e4ff475aa16aa35374a06deac96d0b1ec51efe8161eb4` |
| `base_2mm/frames/frame_3.csv` | 18,064,625 | `a26a785d93ffc2ae21795f1757b772e7c5a2d10b241e43b0af4849fa457876d3` |
| `base_2mm/frames/frame_4.csv` | 18,069,677 | `50fdae7c159b1649209da2c8e651dec9f9487ad794af41e4da46dc6580700bb0` |
| `base_2mm/record.json` | 3,912,865 | `112405fbbef95dbc677395c11a7b53d79d36a0358562911ce500fdc47e602317` |
| `base_2mm/record.state_0000263848.bin` | 28,151,910 | `4d97537e147eb696e491b2b8230254b7d40719eb385cd0493689a101e41a2c77` |
| `base_2mm/record.state_0000268292.bin` | 28,162,350 | `45dda044ee8aa9af0690588909d1b9eecb92233089af5f08eadb83e641e81472` |
