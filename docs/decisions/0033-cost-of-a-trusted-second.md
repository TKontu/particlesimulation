# Decision 0033: What fast enough means, and a bolder speed target

- **Date:** 2026-12-20
- **Status:** **Accepted by the operator on 2026-12-20** ("Decision as proposed.", ruling `decision-0033`; PR #299 merged by the operator). In force, with the recommended answers to both questions of point 9: three repeats per churning point, and the steady-shear torque (`couette_050`) joins the foundation.
- **Written down by:** R26/A70 executor (LLM-built, not expert-reviewed). **Changes:** points 4 and 6 of [decision 0032](0032-small-cases-and-speed-first.md): the exit target and the speed half of the North Star. The rest of 0032 stands.
- **Arithmetic:** [speed_target](../../validation/runs/M1-115/speed_target/NOTES.md). "Calculated" means: by its script, from measured stage times.

## Rulings of the operator, 2026-12-20

- `ambitious-speed`: "I think we should be more ambitious and novel with the speed target setting." `film-before-fzg`: "Yes" (FZG also waits until the thin-film problem is fixed or explained).
- `foundation-first`, on a hybrid solver: "Append todo accordingly ; we should not yet commit to this. let's get fundamental foundation first sufficient". So that idea is parked. The loop manager reads it to mean that the novel experiments wait too.

## Proposal in short

1. **First the foundation** (point 1): three faults of the small set and the basic speed steps.
2. **Then ten times cheaper than today:** at most **1.15 GPU-hours per simulated second** of mixed oil on one RTX A2000, at equal accuracy. Today it is 11.5. An FZG study then takes one weekend on one card.
3. **The target depends on two novel steps that wait.** Without them the known steps end near 6 times, 1.9 hours (estimate).

## 1. What "foundation sufficient" means

All limits exist already; none is loosened. The operator accepts that the foundation is sufficient.

| part | sufficient when | today (measured) |
| --- | --- | --- |
| still water, `tank_h40` | fastest particle at most 9.9 mm/s, in each of five memory orders | 65 to 377 mm/s |
| thin film, `film_roll` and `film_thin` | every check passes, no oil thrown off, no early stop; or explained as in point 7 | oil comes off from 0.43 s and 0.79 s |
| jet pressure, `jet_032` | force over momentum flux 0.95 to 1.05 | 1.60 |
| sort when needed (PR #287, in rework) | 2.8 M/s on `mixed_2mm`; `splash_4mm` and `fresh_2mm` lose at most 2 % | 3.5 M/s; fresh oil loses 5 % |
| PR #288 and PR #292 | each has run and is kept or rejected by its own rules | built, not run |
| full small set | run once as a whole with the result; no check that passes today fails | 35 of 55 pass |

**Film, new evidence (one run each, series still running):** none of five options, switched alone, holds `film_thin`. Each run throws off 99 to 105 of 768 particles, from 0.79 to 0.83 s on. So none of them alone is the cause ([rules of the series](../../validation/runs/M1-118/option_switches/RULES.md)).

## 2. The measure

- **Cost:** GPU-hours per simulated second on `mixed_2mm`, from the 3.0 s state of `base_2mm`, over 13.6 ms of simulated time (2000 steps of today).
- **Beside it:** fluid-particle-steps per second, which cannot see a longer step or fewer particles. **How:** one RTX A2000, nothing else on the card, clock logged, sorting included, two repeats within 2 %. A run takes 9.4 minutes today and about 1 minute at the target (calculated, without loading).
- **Equal accuracy:** the full small set against one frozen accepted record. All of these hold:
  1. No check that passes fails. Limits and parity tolerances stay as they are.
  2. A failing number gets no worse than its recorded scatter. For still water the largest of five memory orders counts.
  3. No run stops earlier. "Stopped" and "no answer" never count as a pass.
  4. Spacing and smoothing length at walls, in films and in the splash are no coarser than today. So a coarser run cannot win.
  5. The record changes only for the better. It covers the quick part today; one full run (about 106 minutes, estimate) must fill it.

## 3. The target, from a budget

The study: three churning-loss points at 2.0, 1.5 and 1.0 mm, 0.5 s each, three times, and the first oil-distribution point (1 s) once per spacing. The budget: **60 hours, one weekend on one card.** Both are my judgement, not a ruling.

| hours on one A2000 (calculated) | today | cell order, 3.5 M/s, measured, not merged | looser, 5x | **proposed, 10x** | stricter, 20x |
| --- | ---: | ---: | ---: | ---: | ---: |
| one simulated second of `mixed_2mm` | 11.5 | 4.0 | 2.3 | **1.15** | 0.57 |
| one run, OP-11, 1.0 mm, 0.5 s | 54 | 18 | 11 | **5.4** | 2.7 |
| **study** | 592 | 204 | 118 | **59** | 30 |
| study without repeats | 209 | 72 | 42 | **21** | 10 |

Basis: [M1-111 cost model](../../validation/data/fzg_cpt/README.md), today's mixed rate (1.22 M/s; 0032 used 1.28), size penalty 1.20 at 1.0 mm. Assumed: FZG gains as much as `mixed_2mm`.

## 4. Which gains multiply

| step | gain on top | total | state |
| --- | ---: | ---: | --- |
| cell order (PR #287) | 2.90 | 2.9 | **measured**, not merged |
| shift in single precision | 1.67 | 4.9 | **estimated**; 2.03 if the shift cost nothing |
| shift only every 4 steps | 1.27 | 6.2 | **unproven, novel, waits** |
| skip useless wall-map reads (PR #288) | 1.21 | 7.4 | **upper bound**, not run |
| sound step 1.35 times longer (Courant 0.25 to 0.34) | 1.35 | **10** | **unproven, novel, waits** |

- **Foundation steps alone:** at most 3.3 times, 3.5 hours. With the shift in single precision: about 6.1 times, 1.9 hours.
- **Why the shift:** it is 51 % of a step on sorted mixed oil (measured) and still calculates in double precision. The A2000 is 64 times slower in double (third-party table). Single precision made the rates kernel 3.6 to 4.9 times faster (measured, M1-007).
- **Why the step:** the sound speed sets it in all FZG points, not viscosity (code and cost model). The flow itself would allow 11 times the step.

| other candidate | bound (calculated) | effort | risk, overlap | use |
| --- | --- | --- | --- | --- |
| half-precision map (PR #292) | 1.08 | built | overlaps with #288 | for memory |
| reuse of the neighbour list; one density rate per step | 1.11; 1.12 | days | longer lists cost more; the second rate cured growing sound waves (M1-054) | no |
| whole state in single precision, relative to the cell | not measured | 1 to 2 weeks | rounding in still water | reserve |
| implicit pressure | 11 in step size, roughly 2.7 after its cost | weeks | new wall terms; own decision | for 20x |
| lower sound speed; local time steps | in proportion; none at one spacing | hours; weeks | breaks the rule of 10 times the flow speed; needs variable spacing | no |
| variable spacing, or a grid for the calm bath | 2.3 to 2.8 on `base_2mm`, 1.7 to 2.1 on FZG at rest | weeks | accuracy where the two meet | for 20x |
| film model on walls | no direct gain | weeks | hides the film fault | not before its cause is known |
| coarse developed start, stop when steady | fewer seconds, not cheaper ones | days | `base_2mm` was not steady after 3 s | later, counted apart |

## 5. Published speeds (read in the source; particle-steps worked out here)

| source | card, precision | scheme, particles | million per second |
| --- | --- | --- | ---: |
| ours, sorted | RTX A2000, mixed | Riemann, shift, exact wall maps, 0.34 M | 3.5 |
| [arXiv 2608.22269](https://arxiv.org/html/2608.22269) | RTX 3090, single | two-stage, 7.6 to 17.5 M | 54 to 66; 65 to 96 with wall particles |
| [DualSPHysics workshop 2026](https://dual.sphysics.org/8thworkshop/user/pages/03.workshop/07.programme/8DSW_multiGPU_Dominguez.pdf) | one GPU, card and precision not found in the text | basic / advanced, 16 M | 457 / 155 |

- **Not directly comparable:** stronger cards, 20 times more particles or more, simpler walls. Per unit of single-precision speed the RTX 3090 code is about 3.4 times faster than ours. That suggests room; it proves nothing for us.
- **Longer sound steps exist:** Courant 0.6 with frozen neighbours, 2.8 times faster, on a processor, not a GPU ([Zhang 2019](https://arxiv.org/abs/1905.12302)).

## 6. Milestones

1. **The foundation,** with 2.8 M/s on mixed oil (5.0 hours per second). **It does not release FZG.**
2. **Five times** (2.3 hours): shift in single precision. An ordinary step: kept at a gain of at least 1.3 and equal accuracy.
3. **Ten times** (1.15 hours): the target. It needs the two candidates of point 8.

## 7. When FZG may start

The target of point 3 is met, **and** the film stays on the wall (`film_roll` and `film_thin` pass) or its fault is explained. The operator lifts the hold. "Explained" means all of this:

1. The cause is named: one option or a named combination removes the fault, in both film cases and in several memory orders. Its effect is then measured where FZG runs. Centrifugal force is 490 to 780 times gravity at the gear tips of OP-11, but 0.013 times in `film_roll`. The film cases alone cannot show it.
2. With and without the fault, in a small fast-wheel case at two spacings, the torque differs by less than 5 % and the oil carried round by less than 10 % (limits proposed here).
3. Oil-distribution points get their own answer: at OP-03 the ratio is only 9 to 13, so sticking matters more.

## 8. Two candidates that wait

**Neither starts before the foundation is sufficient and the operator gives the word.** Opt-in, no tolerance loosened. No result links either to the film.

| | shift every 4 steps, 4 times the step | longer sound step |
| --- | --- | --- |
| question | does a rarer shift keep the oil as even? | how far can the Courant number rise before a check is lost? |
| bound | 1.27 after single precision | 1.35 needed; 2.4 at Courant 0.6 |
| cases | quick part, speed, both films, still water in five orders | quick part, `film_thin`, still water at 0.25, 0.34, 0.41, 0.50 |
| cost (estimate) | 2 days, 1.1 card hours per variant | 1 day, 0.6 card hours |
| **kill** | gain below 1.15, or equal accuracy lost; one more try at every 2 steps | 0.34 loses equal accuracy |

## 9. Alternatives, recommendation, questions

- **Looser, 5x:** needs no novel step; the study takes five days. **Stricter, 20x:** 30 hours; needs implicit pressure or variable spacing, weeks of work and its own decision.
- **Recommended: 10x.** It is the smallest round gain that fits the study into a weekend. If either candidate is killed, the target goes back to the operator, with 5x as the fallback.
- **Question 1:** three repeats per churning point? I recommend yes, because the scatter of FZG results is not known. Without repeats, 60 hours need only 3.5 times.
- **Question 2:** should the torque in steady shear (`couette_050`, 38 % too low, limit 3 %) join the foundation? I recommend yes, because FZG is judged on torque. It is a known failure and not in your ruling.
- **If unanswered:** decision 0032 stays in force. The planner works on the foundation, then milestone 2. No candidate of point 8 and no FZG run starts.

## Amendment, 2026-12-21 (operator ruling `ambitious-speed-out-of-box`)

- **Date:** 2026-12-21T21:11Z
- **Source:** Operator instruction via `loop-manager-particlesimulation` (ref `ambitious-speed-out-of-box`).

1. **No automatic fallback to 2.3 GPU-h/s (5x):** stay ambitious on the speed target. Do not settle early or adopt the 5x fallback in point 9 if a candidate of point 8 misses; keep aiming for at most **1.15 GPU-hours per simulated second** of mixed oil (and beyond if feasible).
2. **Out-of-the-box and cross-domain approaches:** do not limit optimization to incremental WCSPH tweaks. Actively consider ideas from other domains — real-time graphics (XPBD, MPM, FLIP), molecular dynamics (cell-list, Verlet, multi-time-stepping), DEM / GPU warp-level algorithms, hybrid / reduced-order or multi-resolution schemes, and adaptive / asynchronous stepping — when ranking speed options in [M1-115](../../backlog/items/M1-115.md) and the method comparison in [M1-119](../../backlog/items/M1-119.md).
3. **Consultation:** bounded advisory `gemini-4-carbon-high` consultation is authorized when required or when standard ideas run out (1-line justification recorded per policy).

## Amendment, 2026-12-22 (operator ruling `timestep-sprint-055`)

- **Date:** 2026-12-22T19:55Z
- **Source:** Operator approval ("as recommended") via `loop-manager-particlesimulation` (ref `timestep-sprint-055`).

1. **Finish the foundation first (do not interrupt):** complete `R26/A106` (sparse-droplet suction on `listless_float4`, merged in PR #368) and `R26/A108` (`B3_B1` wall-jet barrier + `__fdividef` speed recovery + step-averaged loads) to close the small-case physics foundation.
2. **Bounded post-foundation time-step speed sprint (~1–2 days, stretch target `<= 0.55 GPU-h/s`, ~20× over default):** immediately after `A106` + `A108` land, test low-risk time-stepping levers at equal accuracy on the small-case set before lifting the FZG hold:
   - Longer acoustic Courant number (`0.25 -> 0.34–0.50`) and/or **dual-criteria / multi-time-stepping** (outer-step shifting cadence and low-risk kernel/reach-reject cleanup).
   - Bounded advisory `gemini-4-carbon-high` consultation is authorized for the dual-criteria / time-stepping design (completed in supervised round 20; see [timestep_sprint_design/NOTES.md](../../validation/runs/M1-115/timestep_sprint_design/NOTES.md)).
   - Keep equal-accuracy kill rules (§2 & §8): no tolerance loosened, no regression on the small-case set. If missed or blocked, move on to real cases at the already-beaten `~0.87–0.88 GPU-h/s`.
3. **Hold multi-week rewrites until real 1.0 mm runs report:** keep DFSPH/IISPH implicit pressure and multi-resolution / hybrid-bath rewrites ([M1-119](../../backlog/items/M1-119.md)) parked until the first real 1.0 mm collector ([M1-035](../../backlog/items/M1-035.md)) and FZG ([M1-036](../../backlog/items/M1-036.md)) runs show whether 1.0 mm is sufficient or if 0.5 mm / another 10× is genuinely required.

## Amendment, 2026-12-23 (operator ruling `cuda-floor-sprint-030`)

- **Date:** 2026-12-23T06:03Z
- **Source:** Operator approval ("yes") via `loop-manager-particlesimulation` (ref `cuda-floor-sprint-030`).

1. **Do not interrupt `R26/A112` (`m1-115-sprint-055-closeout`):** let `A112` finish closing out `C_041_M3` (`0.410 GPU-h/s`) and its official full-set gate first.
2. **Bounded ~1–2 day CUDA kernel-floor sprint right after `A112` (stretch target `<= 0.30 GPU-h/s`, ~40× over 11.7 default, zero scheme rewrite):** harvest the remaining measured low-hanging GPU hotspots from `A111`'s `~16.5 ms/step` profile at equal accuracy before lifting the FZG ([M1-036](../../backlog/items/M1-036.md)) hold:
   - **Priority #1 — Kill the `1:64` FP64 wall-map floor (`4.71 ms/step`, 28.5% of step):** replace the per-body FP64 coordinate transform `(x - origin) / step` cleanly with body-relative FP32 multiply-by-`inv_step` (avoiding `2C-2`'s dual-path register bloat) to cut `map_rates`, `map_guard`, `map_sums`, and `shift_projection` (~2.5–3.2 ms/step target).
   - **Priority #2 — Audit & slim `second_density_rate` (`3.87 ms/step`, 23.4% of step):** eliminate unused loads / shared-memory overhead so the scalar density pass is substantially lighter than full `fluid_rates` (~1.0–1.5 ms/step target).
   - **Priority #3 — Fuse elementwise kernels (`reset + kick + integrate`, `~1.39 ms/step`) & evaluate `shift_interval_steps = 4`:** (~0.8–1.2 ms/step target).
   - Bounded advisory `gemini-4-carbon-high` consultation is authorized to design the clean FP32 wall-map / kernel-fusion layout (completed in supervised round 28; see [cuda_floor_sprint_design/NOTES.md](../../validation/runs/M1-115/cuda_floor_sprint_design/NOTES.md)).
3. **Kill rules & stop condition:** keep equal-accuracy parity (§2: no tolerance loosened, no regression on the small-case set). Each step must show measurable warm-card gain (`>= 1.05×`) or be reverted cleanly. Stop once `<= 0.30 GPU-h/s` is met or the ~1–2 day budget / three hotspots are exhausted, then open the operator gate for [M1-035](../../backlog/items/M1-035.md) (`1.0 mm`) & [M1-036](../../backlog/items/M1-036.md) (FZG).

## Amendment, 2026-12-23 (operator ruling `lift-m1-035-m1-036-hold` & standing policy `no-halt-for-operator-rulings`)

- **Date:** 2026-12-23T16:55Z
- **Source:** Operator instruction via `loop-manager-particlesimulation` (refs `lift-m1-035-m1-036-hold`, `no-halt-for-operator-rulings`; `.agent-runs/loop-manager/ruling-lift-hold-and-proceed.md`): *"Proceed, hold lifted. No halt for my rulings. Shall proceed as recommended, and carry the assumed decision forward and report once possible."*

1. **Hold lifted (`M1-036` FZG C-PT & `M1-035` `1.0 mm`):** following `cuda-floor-sprint-030` close-out at **`0.22601 GPU-h/s`** (~51.5× over default, `39` passing official `run.py full` checks, PR #387) and `11/11` CPU `--init-only` preflight readiness (PR #389), the hold on [M1-036](../../backlog/items/M1-036.md) and [M1-035](../../backlog/items/M1-035.md) (`1.0 mm`) is lifted. Freeze [validation/runs/M1-036/RULES.md](../../validation/runs/M1-036/RULES.md) and run FZG C-PT Stages 1–3 on RTX A2000 using `--profile cuda-floor-030` per [validation/runs/M1-036/RUNPLAN.md](../../validation/runs/M1-036/RUNPLAN.md). For `M1-035 base_1.0mm`, proceed with the recommended path: run FZG first, and schedule [M1-116](../../backlog/items/M1-116.md) Phase 1 sparse wall maps (or `f16` host-build / cap lift) to unblock the `97.95 M`-node housing `WallMap` when ready.
2. **Standing policy — never halt or wait for operator rulings:** unattended rounds must **not** halt or enter `outcome=wait --cause operator-hold` waiting for operator approval or rulings. Whenever an open decision arises, proceed immediately with the recommended option, carry the assumed decision forward, record it clearly in `news.jsonl`, `HANDOFF.md`, and `review/index.html`, and report it to the operator once possible (keeping operator-owned paths such as `docs/decisions/*` in their own small, non-blocking PRs).
