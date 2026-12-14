# M1-083: rules, fixed before any candidate run

LLM-built (R26/A22 executor), not expert-reviewed. A later change needs a dated note at the end.

**Question.** When the density follows the particle shifting (`wcsph.density_follows_shift`, default `none`), which form (`first_term` or `both_terms`) removes the thinning drift in a closed full box without harming still water or the 2 mm ring?

## Known when this was written

- All of M1-090 (budget, `cure.json` one-step estimates on stored splash oil), M1-080 (still water and ring limits), M1-015, M1-041, and decisions 0012, 0013, 0016, 0018, 0019.
- Premise 1 (equations from two independent publications) and Premise 2 (closed-box runs `premise/noshift` and `premise/none`).
- Host oracle and unit/GPU tests for `density_follows_shift` and `SavedState`.
- **Not seen:** any run of `first_term` or `both_terms` on any case, nor any run of still water or the ring with `density_follows_shift`.

## Premises

1. **Equations at source.** Sun, Colagrossi, Marrone, Antuono, Zhang 2019 ("A consistent approach to particle shifting in the delta-Plus-SPH model", *CMAME* 348, 912-934) could not be read directly (paywalled). Verified from two independent publications that print its density equation:
   - Huang, Sun, Lyu, Colagrossi, Zhang 2025 (arXiv:2505.10215, *JCP* 535, 114031, eqs. 5, 11, 18),
   - Wu, Sun, Huang, Peng, Colagrossi 2025 (arXiv:2511.08700, eqs. 12 and 29).
   - Continuous ALE density terms for particle shift $\mathbf{s} = \delta\mathbf{u}\,\Delta t$:
     - First term: $-\rho\,\nabla\cdot\mathbf{s}$ (discrete difference form $-\rho_i \sum_j V_j (\mathbf{s}_j - \mathbf{s}_i)\cdot\nabla_i W_{ij}$).
     - Second term: $+\nabla\cdot(\rho\,\mathbf{s})$ (discrete symmetric sum form $+\sum_j V_j (\rho_i\mathbf{s}_i + \rho_j\mathbf{s}_j)\cdot\nabla_i W_{ij}$).
   - Kernel gradient form: standard Wendland C2 gradient $\nabla_i W_{ij}$ (our solver's gradient, in FP64 at the pre-shift positions with the step's neighbour lists).
   - Surface and walls: `ps_particle_shift` already zeroes the shift below `SHIFT_SURFACE_LO` and removes the outward-normal component below `SHIFT_SURFACE_HI`; the density update uses those actual shifts $\mathbf{s}_i, \mathbf{s}_j$ directly. Walls have $\mathbf{s}_w = 0$ and enter the first term only (either wall particles with $V_w$, or `exact_wall_map` $\mathbf{G}_i$); the second term sums over liquid only because wall density has no meaning here.
2. **Closed full box without a surface shows the drift with shifting on and not without it: true.**
   - Case: `box` (disk of the splash case turning wholly under oil in a closed, full 240 x 240 x 104 mm box, 4 mm spacing, 0.50 s, all `wcsph` settings of `both_2mm.json`).
   - `premise/noshift` (`particle_shifting = 0.0`, 43.45 ms/step, finished cleanly): `inner` gap (> 3 spacings from every wall) starts at 0.068 %, peaks at 0.680 % at 0.25 s (clumping 5.52 %), ends at **0.320 %** (change **+0.252 percentage points**); `all` gap drops from 1.014 % to 0.373 %. Mean pressure stays at 1070 +- 1005 Pa.
   - `premise/none` (`particle_shifting = 2.0`, `density_follows_shift = none`, 69.40 ms/step, finished cleanly): `inner` gap grows from 0.068 % to **3.307 %** at 0.50 s (change **+3.239 percentage points**, > 10x larger than `noshift`, clumping 0.00 %); `all` gap grows from 1.014 % to 3.274 %. Mean pressure climbs to **32 069 +- 1181 Pa** (+0.362 % carried density while kernel sum drops to -2.945 %).

## Cases and limits

Every form (`none`, `first_term`, `both_terms`) is run on all three cases, one run per setting, nothing tuned:

| check | case | limit | basis |
| --- | --- | --- | --- |
| closed box | `box` (4 mm, 0.50 s, `particle_shifting = 2.0`) | $\|\Delta g_{\text{form}}\| < 0.10 \cdot \Delta g_{\text{none}}$ in `inner` oil ($< 0.324$ percentage points from $t=0$ to $0.50$ s), finishes without stopping, clumping $< 5\%$ | M1-083 packet, M1-090 measure |
| still water | `tank_h40` (2.5 mm, 1.5 s, `particle_shifting = 2.0`) | pressure at three depths within 2 %; fastest liquid at the end at most 9.9 mm/s; mass kept and all liquid in the tank | M1-080 / M1-001 |
| ring at 2 mm | M1-056 "new" / M1-080 `ring_2mm` (0.028 s, `particle_shifting = 2.0`) | drag D in the first 14 ms in 0.75 to 1.25; no oil more than 0.5 spacings behind a wall | M1-080 / M1-056 |

- `box_none` and `box_noshift` from Premise 2 are reused directly (with `density_follows_shift = none` no kernel changes).
- `tank` and `ring` are each run with both `particlesimulation run` (exact M1-080 acceptance records) and `m1083-watch` (state snapshots for `gap.py`).
- **Reported beside the pass/fail limits for every form and case:**
  - gap (`inner` and `all`, carried density over rest minus kernel sum over rest, as in M1-090),
  - false pressure (mean and scatter, plus lowest/highest; for still water relative to hydrostatic),
  - total volume change (mean of $\rho_0/\rho - 1$),
  - mass balance (initial vs final particle count / conservation error),
  - clumps (share of liquid with nearest liquid neighbour $< 0.5$ spacings),
  - cost per step (ms/step, noting any shared-card load).

## What a worse result elsewhere means

- A form that passes the closed box but fails still water or the 2 mm ring, or introduces large false pressure, clumping ($\ge 5\%$), or a stop, **does harm** and is **not** recommended for a splash run without fixing that fault first.
- Note that `first_term` alone departs from Sun et al. 2019: even if it passes all three checks, using it in the splash case requires a recorded planner decision.

## Outcomes

| outcome | what follows |
| --- | --- |
| `both_terms` passes all three checks | recommend `both_terms` for the first splash run (no deviation from Sun et al. 2019) |
| `first_term` passes all three, `both_terms` fails closed box | recommend `first_term` for the first splash run, flagging that it needs a recorded planner decision to depart from Sun et al. 2019 |
| both fail closed box | shifting density correction in this form does not close the thinning; report numbers and do not recommend a splash run with it |
| a form passes closed box but fails still water or ring (or stops / clumps) | report the harm clearly; do not recommend a splash run until the harm is understood |

## Forecast

- **Closed box:** `first_term` reduces the `inner` gap drift to well below 10 % of `none` (likely $< 0.2$ percentage points), while revealing a pressure shift (lower mean pressure because density drops instead of staying high while the oil thins, or different steady pressure once the false thinning stops). `both_terms` removes only a modest fraction (roughly 10-30 %, matching M1-090 `cure.json` where it closed ~1/7 in one step) and therefore fails the 10 % limit.
- **Still water:** both `first_term` and `both_terms` pass all three M1-080 limits (velocities are tiny so shifts are tiny).
- **Ring at 2 mm:** both `first_term` and `both_terms` pass drag D (0.75-1.25) and wall containment, with `first_term` showing smaller density-kernel gap than `none`.
- **Cost:** +5 to +15 % ms/step for the extra neighbour-loop pass when enabled; 0 % when `none`.

## Device time

Premise 2 already used 1.17 device hours (`noshift` 0.45 h, `none` 0.72 h). Remaining: `box_first_term` and `box_both_terms` (~0.75 h each, in parallel on A2000 #2 and #4), plus `tank` (3 forms, ~2 min each) and `ring` (3 forms, ~1 min each). Total ~2.9 device hours, well within the 6 device hour cap.
