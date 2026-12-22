# Post-`shift_f32` Architecture & Speed Strategy Audit (`M1-115` / `M1-119`)

LLM-built advisory consultation (`Gemini Carbon (High)`, 2026-12-21), not expert-reviewed. Recorded under operator ruling `ambitious-speed-out-of-box` ([M1-115](../../../../backlog/items/M1-115.md), [M1-119](../../../../backlog/items/M1-119.md), amendment PR #323).

**1-line justification for `Gemini Carbon (High)`:** Keystone strategy inflection point — `shift_single_precision` cut `shift` from 53.5 % to 12.2 % (`2.18 GPU-h/s`), invalidating decision 0033's old ladder (`shift every 4 steps` now caps at 1.10x instead of 1.27x) and requiring a hardware-grounded ranking of GPU/MD/DEM and cross-domain options to reach `<= 1.15 GPU-h/s` (and `0.57 GPU-h/s`).

**Basis:** Read-only code audit at `main` (`233ed4a` / binary `196be30`), `ptxas -v --gpu-name=sm_86` on compiled `{wcsph,neighbours,wall_map}.ptx`, and measured RTX A2000 `mixed_2mm` `B1` record + `smi.csv` (`59.5–59.8 W` 60 W cap, `~1237 MHz` core, `5701 MHz` GDDR6, `273.6 GB/s` DRAM, `3.0 MB` L2, `64.3 Gops/s` 1:64 FP64/`D2F` pipe across 26 SMs; `31,935,800` directed pairs/step). All speed projections below are **arithmetic** (unmeasured until built and timed on an RTX A2000).

## 1. Four Hardware Bottlenecks Behind the Remaining `20.154 s` (`50.39 ms/step`, `6.425 M/s`, `2.18 GPU-h/s`)

| Stage (`mixed_2mm` B1) | Time / 400 steps | Share | `sm_86` `ptxas -v` | Hidden bottleneck |
| --- | ---: | ---: | --- | --- |
| `fluid_rates` (`ps_wcsph_rates_f32`) | 5.343 s | 26.5 % | **86 regs, 96 B stack** (`33.3%` occ.) | Dead Pass-1 `drho` + $\delta$-SPH (overwritten in Pass 2 when `density_rate_from_new_velocity=true`); dead `double L[12]` stack when `n_wall==0`; `12` FP64/`D2F` ops/pair (`5.96 ms/step` floor) |
| `neighbour_list` (`ps_neighbours_pooled_f32`) | 4.649 s | 23.1 % | **40 regs, 1,024 B stack** (`100%` occ.) | `buf[256]` spills **40.9 MB** active `lmem` across 39,936 threads (`573 KB/SM` vs `128 KB` L1); `~206M` candidates/step $\times 3$ `D2F` = `9.61 ms/step` FP64-pipe floor; `127.7 MB` `list` flushed 3x/step through 3 MB L2 |
| `second_density_rate` (`ps_wcsph_density_rate_f32`) | 4.067 s | 20.2 % | 64 regs, 0 B stack (`66.7%` occ.) | `12` FP64/`D2F` ops/pair (`5.96 ms/step` floor) + 8-stream `f64` gather (`60 B/pair`) |
| `shift` (`ps_particle_shift_map_f32`) | 2.456 s | 12.2 % | 66 regs, 0 B stack (`50.0%` occ.) | `7` FP64/`D2F` ops/pair (`3.48 ms/step` floor) + 6-stream gather (`40 B/pair`) |
| 4 wall-map stages (`map_rates/sums/proj/guard`) | 2.880 s | 14.3 % | `map_sums`: 96 regs | **15 per-body launches** + `11 MB` `m.sums` memset + `144.5 MB/step` redundant `x,y,z` reads + `1.45 ms/step` FP64 transform in `nothing_to_read` (`24.4%` on `splash_4mm`) |

## 2. Headline Finding: Pure Tier-1 Equal-Accuracy GPU Steps Alone Beat `<= 1.15 GPU-h/s`

Zero physics or scheme changes are required to cross `<= 1.15 GPU-h/s` (no wait on Decision 0033 §8):

| Step | What changes | Parity class | Arithmetic speedup (on top) | Projected `mixed_2mm` |
| --- | --- | --- | ---: | ---: |
| **Step 1 (`R26/A82`)** | Skip dead Pass-1 `drho` + `L[12]` stack (`<=64` regs, `0 B` stack); fuse 15 wall-map + `apply_shift` launches into 3 multi-body launches (`map_rates_multi`, `map_sums` in `shift` prologue, `finish_shift_and_guard_multi`) | **Bit-exact** particle states (`<=1e-12` atomic guard sums) | **1.18x – 1.25x** (`1.25–1.32x` on `splash_4mm`) | `7.6–8.0 M/s`, **`1.74–1.84 GPU-h/s`** |
| **Step 2 (`R26/A84` study -> CUDA)** | Cell-sorted dyadic-`cell` `float4` working arrays (`pos_drho_s`, `vel_vol_s`; `0` FP64/`D2F` ops in pair loops) + warp-per-cell shared-memory listless 27-cell traversal (deletes `neighbour_list` & `168 MiB` `list`) | Tolerance parity (equal accuracy on M1-118 small set) | **2.1x – 3.2x** (`2.55–3.65x` combined with Step 1, incl. +25% stall margin) | `16.4–23.5 M/s`, **`0.60–0.85 GPU-h/s`** |
| **Step 3 (post-foundation, Dec. 0033 §8)** | Symplectic Verlet CFL `0.25 -> 0.40..0.50` + MD dual-criteria sub-stepping (`M=2..4` frozen `sort + shift`) | Scheme tolerance (equal accuracy on M1-118) | **1.85x – 2.50x** on top of Steps 1+2 | **`0.26–0.45 GPU-h/s`** (25x–44x over default) |

## 3. Cross-Domain & Out-of-the-Box Method Comparison (Feeds [M1-119](../../../../backlog/items/M1-119.md))

| Method | Est. `GPU-h/s` (arithmetic) | Oil viscosity, moving-gear torque, thin films & gaps | Avoids both `film_release` terms? | Effort / Licence | Kill criterion |
| --- | --- | --- | --- | --- | --- |
| **MD multi-time-stepping (r-RESPA / dual-criteria) + CFL 0.40–0.50** | `0.28–0.48` (post-Tier-1) | Preserves 100% of current spatial physics, `monaghan_central` torque, 1–3 dp films & gaps | No (keeps WCSPH continuity jump + $\delta$-SPH) | Low (2–4 d), clean-room (SPHinXsys Apache-2.0) | `CFL >= 0.34` breaks M1-118 small-set or 5-order `tank_h40` |
| **DFSPH / IISPH (`M1-116` Phase 2)** | `0.22–0.40` (post-Tier-1 `float4` Jacobi) | Keeps Lagrangian films & torque; removes $c_0$ pressure noise; needs exact-wall-map Poisson BC | Avoids both terms, **but** unilateral $p \ge 0$ drops hanging film instantly without wall adhesion | High (3–4 wk + decision), SPlisHSPlasH MIT | Jacobi iters `>35–40`/step or divergence in closing gear tooth pockets (`OP-11`) |
| **Free-surface VOF-LBM (D3Q19)** | `~0.15–0.25` on FZG; OOM at `0.5 mm` target | Poor: $\tau = 0.50093$ stiffness, staircased moving-tooth torque, `1–2 dx` VOF films fragment | Avoids SPH terms, but $p_{\text{gas}}=0$ at interface fragments `1–2 dx` hanging films | Very high (6–10 wk), GPL/AGPL or restrictive | Fails `couette_050` (3% torque), mass ledger at uncovered cells, or 12 GB VRAM |
| **XPBD / MLS-MPM / Narrow-band APIC-FLIP** | `0.15–0.55` | **XPBD ruled out** (iter/$\Delta t$-dependent viscosity/torque). **MPM/FLIP:** $\Delta x_{\text{grid}} = 2\Delta p$ bridges/sticks narrow tooth gaps unless $8\times$ particles | Yes (grid Poisson, still needs adhesion for hanging films) | High (4–6 wk), clean-room | XPBD fails `couette_050` invariance; MPM/FLIP bridges gear gaps (bulk-only candidate) |
| **Hybrid calm-bath / APR (`M1-116` Phase 3 / `M1-119`)** | `~0.45–0.60` on FZG (`1.3–1.8x` Amdahl); **5x–15x on 7.38 L SRB casing** | Preserves SPH at gears/films; risks pressure steps/reflections at coarse-fine border | Same as fine SPH band | High (3–5 wk + decision), parked (`foundation-first`) | FZG calm bath `<40%` under churning (`OP-11`) or `tank_h40` border drift (**reserve for SRB casing**) |

## 4. Immediate Execution Plan (Supervised Round 2)

1. **`R26/A82` (Step 1, running in lane `m1-115-fused-rates-maps`):** Build & card-check opt-in `wcsph.fused_rates_maps` (bit-exact; target `>= 1.10x` on `mixed_2mm`).
2. **`R26/A84` (Step 2 pre-check, running host-only):** Verify dyadic-`cell` `float4` rounding, `tank_h40` origin/`+1 m` lattice cancellation, and per-cell `<= 32` occupancy histogram on `base_2mm_3s.bin`, and pre-commit `listless_float4/RULES.md`.
3. **`R26/A83` (Foundation, running in lane `m1-118-central-torque-cause`):** Diagnose `central_set`'s `splash_4mm` +13.2 % torque & film end-of-run behavior in parallel on the second A2000.
