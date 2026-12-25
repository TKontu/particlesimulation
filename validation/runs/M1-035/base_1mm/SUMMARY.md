# M1-035 `base_1.0mm` Study Summary (`cuda-floor-030` + `wall_map_sparse`)

**Assignments:**
- Stage A paired controls (`2.0 mm`, `1.5 mm`): `R26/A133` (PR #432, merged at `245443e`, code revision `87cfd783cb4c6d8f799f04120be6182b7f7e6c90`).
- Stage B 4-leg `base_1mm` (`1.0 mm`): `R26/A137` (`M1-035-base1mm-stage-b`, code revision `de2ef8efb72b4a07e6c4226f549405b58e4139f9`).

**Authorship:** LLM-built, not expert-reviewed.
**Authoritative rules:** [RULES.md](RULES.md) (frozen with dated 2026-12-24 flow-independent §3 Gate #6 duration-scaling amendment, unmodified).
**Machine-readable summary:** [summary.json](summary.json) (`22 KB < 100 kB`).
**Reference measurement:** Leprince et al. (2012), operating point `F047` (`validation/data/leprince_2012/flow_measured.csv`): **`177.5 ± 14.2 mL/s`** (`U_exp = 14.2 mL/s`, with `9.9 mL/s` reported beside it per `validation/runs/M1-050/RULES.md`).

---

## 1. Pre-Committed Outcome-Ladder Verdict (`RULES.md` §6)

- **Verdict:** **`does_not_agree_base`** (Priority 5).
- **Exact ladder reason:** `|E(1.0)| = 142.82 mL/s > U_exp + U_base = 14.2 + 71.61 = 85.81 mL/s`, and `|E|` **increased** rather than decreased from `1.5 mm` (`107.02 mL/s`) to `1.0 mm` (`142.82 mL/s`).
- **Health & steadiness:** All three spacings (`base_2mm`, `base_1.5mm`, `base_1mm`) **PASSED every amended Section 3 health gate and Section 4 steadiness check** over `1.0–3.0 s` (`status = counts` for all three):
  - `base_1mm` passed the mandatory Leg-1 (`0.30 s`) safety gate (`ever_put_back = 1,959 = 0.071% <= 1.0%`, `uses_per_step = 23.99 = 0.00087% <= 0.02%`, `0` housing leaks, `1` inside tank, `13` runaways, `8,491` crossings, `1,988 MiB` VRAM).
  - At `3.0 s`, `base_1mm` even stayed below the original `1.0%` `ever_put_back` threshold (`22,728 = 0.824% <= 3.0%` amended limit, `uses_per_step = 0.00131% <= 0.02%`, net guard impulse `0.00514% <= 1.0%`), with `0` housing leaks, `3` particles inside the collector tank (`0.0029% <= 1.0%`), `200` runaways (`0.00725% <= 1.0%`), and tight `1–3 s` steadiness (`flow_drift = 2.54 mL/s <= 14.0`, `level_drift = 0.104 mm <= 0.50 mm`).
  - Note: `U_in` (the four `M1-050` assumption tests) is **not** included in `U_base`; adding `U_in` could only widen the uncertainty band toward indeterminate, never toward `agrees_base_band`.
  - Per `RULES.md` §4, `base_1mm` stopped cleanly at `3.0 s` (no `3–5 s` extension needed or launched).

---

## 2. Combined 3-Spacing Comparison (`2.0`, `1.5`, `1.0 mm`)

| Metric | `base_2mm` (`2.0 mm`) | `base_1.5mm` (`1.5 mm`) | `base_1mm` (`1.0 mm`) |
| --- | --- | --- | --- |
| Status (`RULES.md` §3 amended) | **`counts`** | **`counts`** | **`counts`** |
| `gq` lease IDs (RTX A2000 12 GB) | `b7cf6d39d5` (GPU 4) | `02316b4c68` (GPU 2) | Leg 1 `5b2ed5005e` (GPU 2), Leg 2 `7814b39c09` (GPU 2), Leg 3 `5baf80dec4` (GPU 2), Leg 4 `e385d91027` (GPU 4); build `030b6c1d3a` (`cpu:4`) |
| Fluid particles (`N_init`) | `344,068` | `807,514` | `2,757,248` |
| Steps to `3.0 s` (`dt_s`) | `268,293` (`11.182 µs`) | `357,724` (`8.386 µs`) | `536,590` (`5.591 µs`, 4 resumed legs) |
| Steady `Q ± U_stat` (`1–3 s`, mL/s) | **`107.76 ± 5.81`** | **`70.48 ± 3.41`** | **`34.68 ± 1.47`** |
| `E` vs `177.5 ± 14.2 mL/s` (`9.9` beside) | `-69.74` (`60.71%` of meas.) | `-107.02` (`39.71%` of meas.) | **`-142.82` (`19.54%` of meas.)** |
| Flow drift `\|Q(2–3) - Q(1–2)\|` (`<= 14.0 mL/s`) | `8.61 mL/s` (steady) | `5.25 mL/s` (steady) | `2.54 mL/s` (steady) |
| Near-wall level drift (`<= 0.50 mm`) | `0.386 mm` (steady) | `0.186 mm` (steady) | `0.104 mm` (steady) |
| Scheme-stack delta vs legacy `base_1.5mm = 64.3 mL/s` | — *(legacy 2 mm: `113.4` not steady)* | `+6.19 mL/s` (`+9.6%`) | `ΔQ(1.5 -> 1.0) = -35.80 mL/s` (`-50.8%`) |
| `U_num` / `U_base` (`U_in` excluded) | — | — | **`71.60` / `71.61 mL/s`** (`2 × \|Q(1.0) - Q(1.5)\|`, monotonic non-increasing slope) |
| `M1-084` removed / collected (whole `0–3 s`) | `0.000000` (`0.0 / 0.2771 kg`) | `0.000471` (`8.06e-5 / 0.1711 kg`) | `0.001955` (`1.77e-4 / 0.0905 kg`) |
| `M1-084` removed / collected (`1–3 s` steady) | `0.000000` (`0.0 / 0.1907 kg`) | `0.000359` (`4.48e-5 / 0.1247 kg`) | `0.001903` (`1.17e-4 / 0.0614 kg`) |
| Runaways / excluded (`<= 1.0%` of `N_init`) | `0` (`0.000%`) | `27` (`0.00334%`) | `200` (`0.00725%`) |
| Inside housing walls / collector tank / disk | `0` / `0` / `9` | `0` / `2` (`0.0035%`) / `25` | `0` / `3` (`0.0029%`) / `9` |
| `wall_map_guard` `ever_put_back` (`<= 3.0%` at `3 s`) | `8,202` (`2.384%`) PASS | `12,109` (`1.500%`) PASS | `22,728` (`0.824%`) PASS |
| `wall_map_guard` `uses_per_step` (`<= 0.02%`) | `16.22` (`0.00472%`) PASS | `29.18` (`0.00361%`) PASS | `36.20` (`0.00131%`) PASS |
| `wall_map_guard` `most_uses_of_one_particle` | `10,298` | `35,014` | `14,829` |
| `wall_map_guard` net impulse (`<= 1.0%` of `m g T`) | `0.0492 N·s` (`0.0687%`) PASS | `0.0290 N·s` (`0.0408%`) PASS | `0.00369 N·s` (`0.00514%`) PASS |
| Peak device memory (`<= 12,288 MiB`) | `388 MiB` | `772 MiB` | `1,988 MiB` |
| Cumulative solver elapsed / cost (`GPU-h/s`) | `2,686.1 s` / `0.2487 GPU-h/s` | `8,637.1 s` / `0.7997 GPU-h/s` | `46,074.5 s` (`12.80 h`) / `4.2662 GPU-h/s` |

### Stage B (`base_1mm`) Per-Leg Execution Log

| Leg | Window (`s`) | `gq` Lease (RTX A2000) | Steps (`done / target`) | Leg Wall Time | Cumulative Solver `elapsed_s` | Peak VRAM | Gate / Acceptance |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| Leg 1 (`look`, `--frames`) | `0.00 -> 0.30` | `5b2ed5005e` (GPU 2) | `53,659 / 53,659` | `1h 16m 39s` | `4,581.2 s` (`4.242 GPU-h/s`) | `1,988 MiB` | `acceptance.pass=true`; **Leg-1 Safety Gate PASS** |
| Leg 2 (`resume`) | `0.30 -> 1.00` | `7814b39c09` (GPU 2) | `178,864 / 178,864` | `2h 57m 02s` | `15,137.6 s` (`4.205 GPU-h/s`) | `1,988 MiB` | `acceptance.pass=true` |
| Leg 3 (`resume`) | `1.00 -> 2.00` | `5baf80dec4` (GPU 2) | `357,727 / 357,727` | `4h 10m 28s` | `30,140.9 s` (`4.186 GPU-h/s`) | `1,988 MiB` | `acceptance.pass=true` |
| Leg 4 (`final`, `--frames`) | `2.00 -> 3.00` | `e385d91027` (GPU 4) | `536,590 / 536,590` | `4h 25m 58s` | `46,074.5 s` (`4.266 GPU-h/s`) | `1,988 MiB` | `acceptance.pass=true`; `status = counts` |

### `wall_map_guard` Breakdown by Wall Group (`0–3.0 s`)

| Wall group | `base_2mm` uses (`%` of `4.35 M`) | `base_2mm` `\|J\|` (N·s) | `base_1.5mm` uses (`%` of `10.44 M`) | `base_1.5mm` `\|J\|` (N·s) | `base_1mm` uses (`%` of `19.42 M`) | `base_1mm` `\|J\|` (N·s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `disk` (rotating `1000 rpm`) | `3,638,696` (`83.6%`) | `0.04615` | `8,275,497` (`79.3%`) | `0.02899` | `12,196,103` (`62.8%`) | `0.00747` |
| `collector_tank` | `385,679` (`8.9%`) | `0.00710` | `1,410,592` (`13.5%`) | `0.00046` | `3,908,570` (`20.1%`) | `0.00316` |
| `housing` | `328,565` (`7.5%`) | `0.00120` | `753,947` (`7.2%`) | `0.00041` | `3,318,186` (`17.1%`) | `0.00070` |

---

## 3. Physical Interpretation (`2.0 -> 1.5 -> 1.0 mm`)

1. **Resolving the `~1.3 mm` disk oil film at `> 1` particle layer did NOT close the flow gap — it widened it monotonically:**
   - Across the identical `cuda-floor-030` + `wall_map_sparse` scheme, steady collector flow dropped nearly linearly with particle spacing:
     - `2.0 mm`: **`107.76 ± 5.81 mL/s`** (`60.7%` of measured `177.5 mL/s`)
     - `1.5 mm`: **`70.48 ± 3.41 mL/s`** (`39.7%` of measured; `ΔQ = -37.28 mL/s`)
     - `1.0 mm`: **`34.68 ± 1.47 mL/s`** (`19.5%` of measured; `ΔQ = -35.80 mL/s`)
   - The slope `dQ/ddp ≈ +72 mL/(s·mm)` barely changed between `2.0 -> 1.5 mm` (`74.6 mL/(s·mm)`) and `1.5 -> 1.0 mm` (`71.6 mL/(s·mm)`), ruling out coarse-particle film under-resolution as the cause of the `~64%` shortfall at `1.5 mm`.
2. **What the `1.0 mm` 2D particle slices show (`slices_base_1mm.png`):**
   - At both `t = 0.300 s` and `t = 3.000 s`, the sump, rotating disk, collector tank, and return stream are crisp and leak-free (`0` inside housing walls, `3` inside collector tank), and the near-wall level drop shrinks with spacing (`7.03 mm -> 6.30 mm -> 3.00 mm`) consistent with less oil held in the airborne plume and collector loop.
   - However, the viscous boundary layer entrained by the rotating smooth disk narrows visibly with `dp`: at `1.0 mm`, only a thin sheet rides up the disk face and detaches into sparse droplets above the collector window (`y = 158.4..253.4 mm`), while the bulk of the oil driven rightward impinges on the lower collector-tank wall below the window (`y < 158 mm`) and returns to the sump.
3. **Diagnostic implications for the planner:**
   - Because `Q` scales strongly downward with `dp` (`~72 mL/(s·mm)`), the dominant mechanism is **not** coarse-grid under-resolution of the `1.3 mm` film, nor `cuda-floor-030` speed knobs (which shifted `1.5 mm` by only `+6.19 mL/s` vs legacy), nor wall-map guard artifacts (guard `ever_put_back`, `uses_per_step`, and net impulse all shrank dramatically from `2.0` to `1.0 mm`, down to `0.0051%` of `m g T`).
   - Instead, the `Q(dp)` drop points directly to a **wall-drag / viscous entrainment / free-surface transport** dependence on `dp` (e.g. effective no-slip viscous coupling between the rotating smooth disk wall map and fluid particles at `h = 1.5 dp`, Morris viscosity + mirror wall velocity, or missing surface-tension / wetting / air-phase drag that in reality sustains a `~1.3 mm` coherent oil sheet on the disk).

---

## 4. Visual Artifacts (Charts & 2D Spatial Particle Slices)

- Combined 3-spacing convergence & cost chart: [summary_chart.png](summary_chart.png)
- `base_2mm` 2D spatial particle slices (`t = 0.75, 1.50, 3.00 s`, mid-plane `xy`, colored by speed): [slices_base_2mm.png](slices_base_2mm.png)
- `base_1.5mm` 2D spatial particle slices (`t = 0.75, 1.50, 3.00 s`, mid-plane `xy`, colored by speed): [slices_base_1.5mm.png](slices_base_1.5mm.png)
- `base_1mm` 2D spatial particle slices (`t = 0.300, 3.000 s`, mid-plane `xy`, colored by speed): [slices_base_1mm.png](slices_base_1mm.png)

Visual inspection of `summary_chart.png` and `slices_base_1mm.png` confirms clean rendering, intact oil bath/disk/collector-tank geometry, zero visible leakage into the housing walls or collector tank interior, and a noticeably thinner disk-entrained oil plume reaching the collector window at `1.0 mm` compared to `1.5 mm` and `2.0 mm`.

---

## 5. Required Film-Resolution Caveat (`RULES.md` §6)

> *"At `1.0 mm`, the `~1.3 mm` disk oil film estimated by Leprince et al. (2012) is `~1.3` particles thick (barely above one layer); three spacings `(2.0, 1.5, 1.0) mm` do not by themselves prove asymptotic convergence order."*

---

## 6. Raw Output SHA-256 Manifest (`> 100 kB`)

All 35 raw run outputs (`> 100 kB`) are archived outside git under `/work/particlesimulation-data/validation/runs/M1-035/base_1mm/` and match [summary.json](summary.json):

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
| `base_1mm/frames_0.30s/frame_0.csv` | 145,023,057 | `60c6875471206f27e1312fb99fae9adff908b02e3605e3867c1c495fb2baa7cd` |
| `base_1mm/frames_0.30s/frame_1.csv` | 147,760,402 | `00b89c6a01d929dffa9b8cc2115896f1f01887d8f9d97989276ac29cc0f8425a` |
| `base_1mm/frames_0.30s/frame_2.csv` | 147,589,507 | `b5a283a98861aa989afe76a15b5eb87ba0589f5fb8966abfc799038f9ba006bc` |
| `base_1mm/frames_0.30s/frame_3.csv` | 147,620,096 | `2be759f3d8032bfeda21fc258e253c708027921353f12aeafea18a459983f2d5` |
| `base_1mm/frames_0.30s/frame_4.csv` | 147,572,980 | `8fccb28727a83a92ffcb09ad88dda4d86e5d973bf2734064fc5fd9675870b72f` |
| `base_1mm/frames_3.00s/frame_3.csv` | 147,610,705 | `2a33a79b09573dde3ad052335a1f832011b8347db76b9061eaf2f1efb40aac22` |
| `base_1mm/frames_3.00s/frame_4.csv` | 147,663,396 | `9fd3815f07a1df86e1fdc3ec804335e255dd72ea713433935988904149d3114b` |
| `base_1mm/leg1_0.30s.json` | 814,349 | `fcaff6abd6ee2e9f318f7fd1a798e961e050d478818e0145956f1f262ee2e7dc` |
| `base_1mm/leg1_0.30s.state_0000044720.bin` | 220,689,750 | `4d34ad01272bd2fc0885edf0baf0838e6a5dbc17dec95d700b62e44d39217576` |
| `base_1mm/leg1_0.30s.state_0000053658.bin` | 220,711,125 | `fae86a6f8f25ee67583418345eab08dbd951c8ac7fe2384fc68e08bdd9a4dbdd` |
| `base_1mm/leg2_1.00s.json` | 2,654,565 | `df1482501c9734bed473acc77b64c01df5c0622f397eb3e1cc045aa0bf20a01e` |
| `base_1mm/leg2_1.00s.state_0000169936.bin` | 220,989,382 | `360ec9b7088c2078a52461ec504e7d3943685cf10557b05042bf5631227db67b` |
| `base_1mm/leg2_1.00s.state_0000178863.bin` | 221,010,566 | `739a78ed662db397e68adfb592743c04754989a6f5cf0a235ddc64e3edf0dadf` |
| `base_1mm/leg3_2.00s.json` | 5,268,550 | `2bb4021beb8336e34ff01296975dabf68772781b791d1d0ff91d1e013db71246` |
| `base_1mm/leg3_2.00s.state_0000348816.bin` | 221,416,319 | `b2ab1a0003ef385f3c852e496f4549e17639ee3844828999cc6f4bc55c164f7f` |
| `base_1mm/leg3_2.00s.state_0000357726.bin` | 221,437,391 | `73f47c9bc437f03f75825a45e37577e0432cd1686d39a757c14cf9071f72b225` |
| `base_1mm/record.json` | 7,882,238 | `0a2d8482af93e1f6b09b6764f817de92dad77b76190cdb1510eab82dacb2304b` |
| `base_1mm/record.state_0000527696.bin` | 221,842,503 | `f03b3cfa431c35168cf482434c8c70dc751d00a3b61797727f233f97bc232182` |
| `base_1mm/record.state_0000536589.bin` | 221,863,960 | `bea2fb70eb0df4433181c1f14516a85649cd9db517c97a0f4f42e8dbfcd8831a` |
| `base_2mm/frames/frame_0.csv` | 17,780,449 | `c4ddd12f600bb1ff6e8d3f30dd40c1524cdfd1d951d24d5aa37fe68fb93543d5` |
| `base_2mm/frames/frame_1.csv` | 18,059,104 | `ed75fa746db37529ae08b1148c16bbe6ceac657ebb4288ba2afac9db418f45c7` |
| `base_2mm/frames/frame_2.csv` | 18,055,290 | `b14ad88a4143756b589e4ff475aa16aa35374a06deac96d0b1ec51efe8161eb4` |
| `base_2mm/frames/frame_3.csv` | 18,064,625 | `a26a785d93ffc2ae21795f1757b772e7c5a2d10b241e43b0af4849fa457876d3` |
| `base_2mm/frames/frame_4.csv` | 18,069,677 | `50fdae7c159b1649209da2c8e651dec9f9487ad794af41e4da46dc6580700bb0` |
| `base_2mm/record.json` | 3,912,865 | `112405fbbef95dbc677395c11a7b53d79d36a0358562911ce500fdc47e602317` |
| `base_2mm/record.state_0000263848.bin` | 28,151,910 | `4d97537e147eb696e491b2b8230254b7d40719eb385cd0493689a101e41a2c77` |
| `base_2mm/record.state_0000268292.bin` | 28,162,350 | `45dda044ee8aa9af0690588909d1b9eecb92233089af5f08eadb83e641e81472` |
