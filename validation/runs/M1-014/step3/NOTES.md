# M1-014 step 3: pooled neighbour lists (run notes)

Code, runs and analysis are LLM-built (R25/A2 executor); no expert has reviewed them. Base = 062c64d. Measured code =
2dcfda0. Device for every figure: RTX 3090, PCI 00000000:06:11.0 (`gpu.3090#1`), under gq leases, f64 unless stated.

## Result
- **Above the cap:** 3 616 620 and 10 074 870 particles advance real steps on one 24 GB GPU. The base refuses the first case.
- **Physics unchanged:** the five M1-014 cases give identical records (minus timing, path, memory and the layout option)
  and byte-identical CSVs, in two repeats.
- **Speed:** at or slightly below the stored list, never faster. 0.2-0.4 % slower on three cases, 3 % on the hydrostatic
  case and 7 % on the f32 gear case. It therefore stays **opt-in**: `wcsph.neighbour_pool_entries` or `--neighbour-pool <K>`.

## What changed
Stored layout (default, unchanged): `max_neighbours` slots per particle. Pooled layout: one shared pool of
K x particle-count entries, and particle i owns `counts[i]` ids from `offsets[i]`. Count/offset lists are the layout of
cuNSearch (the upstream evaluated in M0-002; named from its documented design, no code copied). The difference is the fill:
one traversal gathers the ids in a per-thread buffer, then claims a block with an atomic bump allocation, so there is no
separate counting pass or prefix sum. Where a block lands varies between builds; the order within a particle does not, so every sum
is bit-identical.

Nothing is truncated silently. A particle above `max_neighbours` is the existing `Overflow` error. A pool that is too small is
`PoolExhausted`, which names the entries needed. As with `Overflow`, the solver enforces it at the guard readback, so up to
`guard_interval_steps` - 1 steps can run on incomplete lists before the run stops with an error.

Connections: `NeighbourSearch::with_layout` is called by `wcsph::Solver::from_particles`; `offsets` and `pool_entries` are read by the
solver's kernel launches; `pool_used` goes to the `performance.neighbour_pool` block of the run record. The option's removal condition is
in its doc comment (src/wcsph.rs).

## Choice of layout (`prototype/`, 1 repeat)
`count_pass.patch` adds one count-only traversal to the stored layout, i.e. the price of one more pass over the cells.

| case | neighbour list ms/step: stored / + one pass / pooled | all-particle-steps/s of "+ one pass" vs stored |
| --- | --- | --- |
| gear 19 mm f32 N50 | 0.394 / 0.770 / 0.466 | -27 % |
| gear 19 mm f64 N1 | 1.27 / 2.53 / 1.30 | -23 % |
| dam break Adami | 6.27 / 12.5 / 6.30 | -26 % |
| hydrostatic | 0.533 / 1.06 / 0.587 | -20 % |
| target 1.29M | 69.2 / 137 / 69.3 | -24 % |

- Two-pass counted CSR needs that extra pass, plus a prefix sum (not measured). Rejected.
- On-the-fly traversal was not prototyped. The target case has three list consumers (Adami pressure, rates, shifting), so it would need
  three traversals instead of one. Shifting also reads the pre-drift list at post-drift positions, so traversing there would change the
  neighbour set. For cases with a single consumer its speed is unknown. core_runtime_architecture.md names on-the-fly
  iteration as the fallback when list storage exceeds the budget; the compact list fits the budget, so it was not needed.

## Above-cap runs (`above_cap/`, K = 128, `max_neighbours` 192)
Cases: the M1-014 `target` dam break (dp 2 mm, limiter + delta + shift + Adami) with a thicker slab.

| case | particles | steps | time per step (wall / steps) | peak device memory | B/particle | pool use, mean per particle |
| --- | --- | --- | --- | --- | --- | --- |
| target, stored (base) | 1 291 650 | 367 | 0.212 s | 1.28 GB | 989 | - |
| target, pooled | 1 291 650 | 367 | 0.213 s | 0.98 GB | 755 | 90 of 128 |
| dam_target_3p6m, base | 3 616 620 | 0 | refused: 694 391 040 entries, above 536 870 912 | - | - | - |
| dam_target_3p6m, pooled | 3 616 620 | 367 | 0.579 s | 2.69 GB | 743 | 90 of 128 |
| dam_target_10m, pooled | 10 074 870 | 100 | 1.618 s | 7.42 GB | 736 | 86 of 128 |

Memory is cuMemGetInfo free at context start minus free after allocation. Cross-check on the 10M case (separate short run,
`nvidia-smi` every 0.5 s): whole-device peak 7 340 MiB (7.70 GB), including about 0.27 GiB of context overhead.

seen: `above_cap/final_pooled_dam_target_3p6m.json`, `above_cap/final_pooled_dam_target_10m.json`, `above_cap/base_dam_target_3p6m.log`.

Budget at 1e7, replacing the extrapolation in ../NOTES.md for memory and time per step: both are now measured. Simulated-time
figures are still extrapolated (linear in steps): 73 500 steps/s simulated x 1.618 s = about 33 h per simulated second at dp 2 mm.

## Before / after (`final_vs_base/`, 2 interleaved repeats, mean; `comparison.json`)

| case | particles | base all-particle-steps/s | stored, new code | pooled K = 128 | pooled vs base |
| --- | --- | --- | --- | --- | --- |
| gear 19 mm f32 N50 | 99 318 | 1.000e8 | 1.004e8 | 9.29e7 | -7.1 % |
| gear 19 mm f64 N1 | 99 318 | 2.356e7 | 2.369e7 | 2.347e7 | -0.4 % |
| dam break Adami | 98 880 | 5.508e6 | 5.509e6 | 5.496e6 | -0.2 % |
| hydrostatic | 31 276 | 1.490e7 | 1.486e7 | 1.442e7 | -3.2 % |
| target 1.29M | 1 291 650 | 6.091e6 | 6.091e6 | 6.076e6 | -0.2 % |

Repeats agree within about 1 %, so the 0.2-0.4 % differences are at the noise level; the 3 % and 7 % ones are not. Reproduce with
`run_all.sh` (builds and variants are described in its header).

## Residuals
- The above-cap runs cover 1.4-5 ms of simulated time from a near-lattice start, before any splash. They show capacity, memory and
  cost, not validated physics at that size. Pool use later in a long run is not measured.
- K is chosen by hand. K = 128 covers a full lattice at h_ratio 1.5 (122 neighbours). An exhausted pool stops a run; it does not grow.
- The pooled layout takes `max_neighbours` <= 256, so cases/tank_drain/tank_drain_flood.json (512) must stay on the stored list.
- Pool cases (tank_drain) and the Couette and scene cases were not run with the option; periodic z is covered by the oracle test and the dam breaks.
- f32 above the cap was not measured.
