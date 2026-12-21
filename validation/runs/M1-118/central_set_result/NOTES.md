# The rest of the small set with the central viscosity form: cannot be told (M1-118 step 3)

LLM-built (R26/A79 PR #317, R26/A80 PR #320; runs and notes by the planner), not expert-reviewed. Rules, fixed before any run: [RULES.md](../central_set/RULES.md). First check (kept): [central_viscosity_result](../central_viscosity_result/NOTES.md).

**Answer by the rules: cannot be told (exit 11).** All 36 runs are whole. Zero cases are `not ready`; 8 of 11 cases are `ready` (including `rest_edges_4mm`, where all 4 memory orders now pass below 100 Pa), and 3 cases are `cannot be told`.

| case | word | key finding (locked `morris` vs central `monaghan_central`) |
| --- | --- | --- |
| `couette_050` | ready | torque error `-0.91 %`, profile error `1.97 %` (both limit `3 %`; from first check) |
| `ring_2mm` | ready | `drag_D_14ms` `0.9075 -> 1.0996` (limit `0.75..1.25`), depth `-0.321 -> -0.055 dp` |
| `two_rollers` | ready | torque difference `0.007 % -> 0.022 %` (limit `2 %`) |
| `tank_h40` | ready | worst pressure error `1.74 % -> 1.92 %` (limit `2 %`), fastest `295 -> 72.8 mm/s` |
| `rest_4mm` | ready | sump scatter `69.26 -> 69.24 Pa` (limit `< 100 Pa`), `0` guard uses |
| `blob_flight` | ready | centre off `0.0649 -> 0.0642 dp` (limit `0.1`), worst `1.685 -> 1.512 dp` (no worse) |
| `rest_edges_4mm` | ready | sump scatter `100.95..101.00 Pa` (4/4 miss `< 100 Pa`) `-> 99.59..99.60 Pa` (4/4 pass) |
| `fall_4mm` | ready | folded excess `1.631 -> 1.204 pp` (limit `< 3 pp`), `0 %` clumps |
| `splash_4mm` | **cannot be told** | 6 memory orders each: torque **+13.2 %** (95 % CI **+11.9 to +14.5 %**), scatter `1.23 %` without vs `0.05 %` with; wholly above the `+7.6 %` missing-moment bound |
| `film_thin` | **cannot be told** | stopped early without the form; ran to the end with it (`0` lost, torque error `130.84 %`, limit `10 %`) |
| `film_roll` | **cannot be told** | stopped early without the form; ran to the end with it (`rising_over_falling` `1.2026` passes, torque error `11.85 %`, `795` thrown off, `678` lost) |

![4 mm splash at 0.15 s, speed in colour: locked form (left) vs central viscosity form (right)](slices_splash.png)

![4 mm rest box with edges at 0.05 s, pressure in colour: locked form 101.0 Pa (left) vs central viscosity form 99.6 Pa (right)](slices_rest_edges.png)

## Planner decision

- **The central viscosity form stays an opt-in (off by default).** Nothing in the set regressed to `not ready`, and `rest_edges_4mm` improved across all four memory orders, but three cases have no final word.
- **Next:** explain why `splash_4mm` torque rises by +13.2 % (above the +7.6 % bound from the desk study of the missing moment, with memory-order scatter collapsing from 1.23 % to 0.05 %) and why `film_thin` and `film_roll` reach their end with the form while still losing oil and missing the torque limit.

## What this does not show

- `mixed_2mm`, `fresh_2mm`, `jet_032`, `dam_5mm`, `drain_n10`, `emitter_n10`, and `wall_read` were excluded by the rules (water or wall-particle cases, or saved-state form mismatch).
- `film_roll` runs with a smaller viscous time step (`88 889` vs `67 334` steps) under `viscous_cfl = 0.05`, so step size and viscosity form changed together there.
- No timing is judged (shared-card 1 GB leases).

## The run

- Program `2ca19a5dcc728768ce3f832c75f10c928419ae7c` (`4daaf953...`), RTX A2000 (1 GB shared leases, GPU 2 and GPU 4):
  - First 30 runs: lane `m1-118-central-set` (2026-12-20, exit 5 because `reorder_state.py` refused the 6 `rest_edges_4mm` shuffled states): gq `0a354f6f85` (14 m), `448d515b13` (46 m), `09dfdea5d1` (30 m), `c237670b5b` (37 m).
  - Remaining 6 `rest_edges_4mm` runs + full judge: lane `m1-118-central-set-2` via `--go-on` from PR #320 (`1964c0e`, merged as `c035668`, 2026-12-21, exit 11): gq `88b71d3cc4` (8 m).
- Figures: [summary.json](summary.json) (copy of `run1/result.json`, SHA-256 `b07f0760d6357cb93b6c6c17968ff7acd230b9640501571bd99f43b76d0a9f52`), [table.md](table.md). Raw output: data folder, `validation/runs/M1-118/central_set/run1` (`card.log` SHA-256 `d3ee859fd2069eb7359866aae2c28fc9dda0f4113d8653770f5c191643d81e5f`).
- Slice figures again:
  - `python3 scripts/render_2d_slices.py compare --runs RAW/splash_4mm_without_1/watch RAW/splash_4mm_with_1/watch --labels "locked form (morris)" "central form (monaghan_central)" --time 0.15 --plane xy --color speed --vmin 0 --out slices_splash.png`
  - `python3 scripts/render_2d_slices.py compare --runs RAW/rest_edges_4mm_without/watch RAW/rest_edges_4mm_with/watch --labels "locked form (101.0 Pa)" "central form (99.6 Pa)" --time 0.05 --plane xy --color pressure --out slices_rest_edges.png`
