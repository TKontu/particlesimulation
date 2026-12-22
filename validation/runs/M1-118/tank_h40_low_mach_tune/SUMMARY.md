# M1-118 `tank_h40` Tighter Low-Mach Operating-Point Sweep — RTX A2000 Validation Summary (R26/A100)

**Authorship & status:** LLM-built (R26/A100), not expert-reviewed. **Zero edits under `crates/`, `kernels/`, or `validation/metrics/`.** Pre-committed rules: [RULES.md](RULES.md) (committed at `5a9ebe3` before any GPU run). Complete machine-readable results & per-file raw SHA-256 manifest: [result.json](result.json), [table.md](table.md). Raw outputs (`> 100 kB`) live outside git at `/work/particlesimulation-data/validation/runs/M1-118/tank_h40_low_mach_tune/run1`.

**Card & leases:** One NVIDIA RTX A2000 12 GB via `gq` (never paused GPU 3, never RTX 3090):
- Release build (`particlesimulation` + `m1118-still-water`): `c97c8289a7` (`cpu:4`, 3m).
- Stage 1 3-point screen (`P1`, `P2`, `P3`: `splash_4mm`, `tank_h40` order 0, `rest_edges_4mm`): `9fed4cb6a1` (GPU 2, `gpu.a2000 cpu:2`, 18m; peak 0.3 / 12 GB VRAM). Stage 2 skipped cleanly per [RULES.md](RULES.md).

## Overall Pre-Committed Verdict: `stage1_no_operating_point`

None of `P1`, `P2`, or `P3` passed all three Stage-1 checks simultaneously. Per [RULES.md](RULES.md), Stage 2 was skipped cleanly (saving RTX A2000 time) and no limit in `validation/metrics/small_set/cases.json` was loosened.

### 5-Point `(beta_min, Ma_cut)` Response Surface (PR #350 `#1/#2` + Stage 1 `P1..P3`)

All five points keep `wall_map_corner_convex_only = true` and `riemann_dissipation_limiter = true`:

| Point | `beta_min` | `Ma_cut` | `v_cut` splash [mm/s] | `v_cut` tank [mm/s] | `nu_art/nu_oil` (splash) | `tank_h40` ord 0 [mm/s] | `rest_edges` [Pa] | `splash_4mm` T [N m] | `splash` ΔT [%] | `put_back` [%] | Stage 1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `PR350_#1` | `1.00` | `2.0e-4` | `16.0` | `2.80` | `505.3x` | `1.25` (PASS) | `15.37` (PASS) | `0.0973` | `-32.76%` | `0.1686` | FAIL |
| `PR350_#2` | `0.50` | `2.0e-4` | `16.0` | `2.80` | `252.6x` | `1.93` (PASS) | `23.09` (PASS) | `0.1057` | `-26.95%` | `0.1373` | FAIL |
| `P1` | `0.20` | `1.0e-4` | `8.0` | `1.40` | `101.0x` | `21.13` (FAIL) | `53.98` (PASS) | `0.1321` | `-8.71%` | `0.0747` | FAIL |
| `P2` | `0.15` | `7.5e-5` | `6.0` | `1.05` | `75.8x` | `12.00` (FAIL) | `72.22` (PASS) | `0.1355` | `-6.36%` | `0.0867` | FAIL |
| `P3` | `0.10` | `5.0e-5` | `4.0` | `0.70` | `50.5x` | `16.58` (FAIL) | `91.98` (PASS) | `0.1390` | `-3.94%` (PASS 9/9) | `0.0964` | FAIL |

- **`rest_edges_4mm`:** passes at all 5 points (`15.37 -> 91.98 Pa < 100 Pa`, `0/0` housing/box guard uses, `program_checks = true`).
- **`splash_4mm`:** recovers monotonically from `-32.76%` (`#1`, frozen cavity) to `-8.71%` (`P1`), `-6.36%` (`P2`), and finally **9/9 PASS** at `P3` (`0.1390 N m`, `-3.94%`, `put_back = 0.0964%`, `sump_scatter = 73.36 Pa`, `0` runaways).
- **`tank_h40` order 0:** already breaks at `P1` (`end_fastest = 21.13 mm/s`, `late_mean = 18.16 mm/s`, `late_max = 22.65 mm/s`, `end_rms = 0.787 mm/s`, `worst_p = 1.920%`) and remains melted at `P2` (`12.00 mm/s`, `late_mean = 16.75 mm/s`, `late_max = 22.92 mm/s`) and `P3` (`16.58 mm/s`, `end_rms = 1.949 mm/s`), all with `16,000/16,000` inside and `0` guard uses.

![M1-118 tank_h40 tighter low-Mach sweep 2D particle slices and 5-point tradeoff](slices_tank_h40_low_mach_tune.png)

## Physical Diagnosis from the 5-Point Response Surface

The 5-point response surface proves that the `tank_h40` pass region and the `splash_4mm` pass region are **strictly disjoint** under a single Mach-number-scaled gate (`beta_min`, `Ma_cut`):

1. **Disjoint pass windows:**
   - Suppressing bulk lattice melting in `tank_h40` (`c0 = 14 m/s`, `h = 3.75 mm`) requires `v_cut_tank >= ~2.0–2.8 mm/s` (`Ma_cut >= ~1.5e-4..2.0e-4`) and `beta_min >= ~0.3–0.5`. At `P1` (`v_cut_tank = 1.40 mm/s`, `beta_min = 0.20`), bulk lattice melting already breaks out in the tank interior (Panel e, `z ~ 45–60 mm`, `21.13 mm/s > 9.9 mm/s`).
   - Avoiding quiescent-bath start-up freezing in `splash_4mm` (`c0 = 80 m/s`, `h = 6.0 mm`) requires `v_cut_splash <= ~4–5 mm/s` (`Ma_cut <= ~5e-5..6e-5`) and `beta_min <= ~0.10` (`nu_art / nu_oil <= ~50x`, Panel d). At `P1` (`8.0 mm/s`, `101x nu_oil`), the quiescent sump still under-entrains by `-8.71%`.
2. **Root cause (`c0_oil / c0_water = 5.71x` and `(c0 * h)_oil / (c0 * h)_water = 9.14x`):**
   - Scaling `v_cut = c0 * Ma_cut` multiplies the `tank_h40` cutoff by `5.71x` in `splash_4mm` (`2.8 -> 16.0 mm/s`), while a constant `beta_min` injects `9.14x` higher absolute artificial viscosity `nu_art ~ beta * c0 * h / 10` in `splash_4mm` (`0.048 * beta m²/s`) than in `tank_h40` (`0.00525 * beta m²/s`).
   - **Important negative result for naive `nu_phys`-capping:** Because `nu_oil / nu_water = 95x` exceeds `(c0 * h)_oil / (c0 * h)_water = 9.14x`, the ratio `nu_art / nu_phys` is **`10.4x` larger in `tank_h40` water (`5250 * beta`) than in `splash_4mm` oil (`505 * beta`)**. A naive viscosity cap `nu_art <= k * nu_phys` would therefore throttle `tank_h40` `10.4x` harder than `splash_4mm` (the wrong direction) and cannot cure both cases.

## Concrete Next-Round Cure Specification (Solver Lane)

To simultaneously hit the already-proven passing coordinates of BOTH cases (`tank_h40`: `beta ~ 0.50, v_cut ~ 2.8 mm/s` from `PR350_#2`; `splash_4mm` & `rest_edges_4mm`: `beta ~ 0.10, v_cut ~ 3.6–4.0 mm/s` from `P3`), the next solver lane should replace Mach-number scaling with one of two zero-extra-memory, Galilean-invariant mechanisms:

1. **Primary recommendation — Gravity-scaled (`sqrt(g * h)`) velocity cutoff & Froude-to-Mach `beta_low` scaling (zero new kernel arguments, zero PTX register change on `listless.cu`):**
   - Compute on host from `v_g = sqrt(|g| * h)` (dimensionless, Galilean-invariant):
     - `v_cut = c_v * sqrt(|g| * h)` with `c_v = 0.015` gives **`v_cut = 2.88 mm/s`** in `tank_h40` (`sqrt(g*h) = 0.192 m/s`, matching `PR350_#2`'s `2.80 mm/s`) and **`v_cut = 3.64 mm/s`** in `splash_4mm`/`rest_edges_4mm` (`sqrt(g*h) = 0.243 m/s`, tighter than `P3`'s `4.0 mm/s` where `splash_4mm` already passed 9/9).
     - `beta_low_eff = min(beta_min, k_g * sqrt(|g| * h) / c0)` with `k_g = 36` gives **`beta_low_eff = 0.493`** in `tank_h40` (matching `PR350_#2`'s `0.50`, where 5/5 orders passed at `1.53–2.63 mm/s`) and **`beta_low_eff = 0.109`** in `splash_4mm`/`rest_edges_4mm` (matching `P3`'s `0.10`, where `splash_4mm` passed 9/9 at `-3.94%` and `rest_edges_4mm` passed at `91.98 Pa`).
   - Because `beta_low_eff` and `inv_vcut2 = 1 / v_cut^2` are computed once on the host and passed through the existing `beta_min` and `inv_vcut2` kernel parameters, `kernels/wcsph.cu` and `kernels/listless.cu` require zero extra registers or memory.
2. **Secondary / orthogonal mechanism — Approaching-only (`du > 0`) `beta_low`:**
   - Currently `beta_low` applies symmetrically to both approaching (`du > 0`) and receding (`du < 0`) pairs, generating artificial tensile cohesion when the spinning disk pulls oil away from the quiescent sump. Gating `beta_low` to `du > 0` (matching the Zhang–Hu–Adams limiter) eliminates receding cohesion during start-up entrainment and can be tested either alone or alongside option 1.

## Verification Summary

- **Zero solver / `small_set` edits:** `git diff --name-only origin/main...HEAD -- crates/ kernels/ validation/metrics/` is empty.
- **Host tests (`cargo test --workspace --locked`):** 207 passed, 0 failed, 3 ignored across 43 suites (exit 0; `gq` lease `97ffd45464`).
- **Licence check (`cargo deny --locked check licenses`):** `licenses ok` (exit 0).
- **Analysis unit tests (`python3 validation/runs/M1-118/tank_h40_low_mach_tune/test_analyse.py`):** 4/4 passed (exit 0).
- **Determinism:** Re-running `analyse.py judge` reproduces `result.json` and `table.md` byte-for-byte.
