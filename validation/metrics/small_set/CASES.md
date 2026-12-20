# Small test cases: details per case

LLM-built (R26/A54, item M1-118), not expert-reviewed. **What has run:** the quick subset and `fresh_2mm`, on 2026-12-20. No other case of the set has run. The summary is [PROPOSAL.md](PROPOSAL.md); what is built, and the commands: [README.md](README.md).

## How to read it

- **Recorded:** a figure followed by a name in square brackets comes from a committed record. Source and path are in [costs.json](costs.json); [check_costs.py](check_costs.py) reads them again.
- **Estimated:** also named, but calculated. The formula is in `costs.json`.
- **First run:** from the first run of the set (2026-12-20, program `152f13d`, one RTX A2000). The values stand in [accepted.json](accepted.json); the raw output lies outside git ([README](README.md#first-run)). Times there include the start-up.
- **Proposed:** limits, sizes and cases marked so. They are LLM-built choices, made before any run of the set. They change only with a written reason, never after seeing a result.
- **Locked scheme:** the options in [SCHEME.json](../../runs/M1-035/SCHEME.json). "Never run" means never run with exactly these options.
- **Device:** one RTX A2000 12 GB. No recorded run logged the card's clock, so no recorded time is a strict speed baseline (see [times](#which-recorded-times-can-be-used)).
- Line numbers are those of main at `1c380eb`.

## What the locked scheme can run today

| case type | runs? | why (`crates/particlesimulation/src/`) |
| --- | --- | --- |
| plain tank | yes | map built at `wcsph.rs:1416-1419` |
| ring, Couette (`couette`) | yes, with `wall_velocity: mirror` and `viscosity_form: morris` | the committed Couette case asks for `extrapolated` and `monaghan_central`; both are refused in `wall_map.rs:733-739` |
| dam break, jet, thrown block (`dam_break`) | yes | `dam_break.rs:321-323` |
| scene: cylinders, boxes, involute gears | yes | `scene.rs:249-275` |
| scene with the older simple gear | no | refused at `scene.rs:257` |
| `tank_drain` (slot drain, emitter) | **no** | no map is built (`tank_drain.rs:377`), so the solver refuses at `wcsph.rs:1441-1442`. Missing: the shape of tank and slot as wall maps |
| `gear_sump` | **no** | the same, `gear_sump.rs:740` |

The ring case differs from the locked scheme in three options, kept from its earlier runs: no suction (`tensile_pressure_floor_pa` 0, `wall_pressure_non_negative` true) and `density_rate_from_new_velocity` false. The set keeps it that way, and the report names the three.

## Quick subset

### 1. `rest_4mm`: oil at rest

- **Isolates:** false pressure and false motion in a bath that should do nothing.
- **Setup:** closed box of the splash case at 4 mm, nothing turning (one small cylinder at rest above the oil, because a scene needs a body), 0.05 s. Case: `still_4mm` of [M1-108](../../runs/M1-108/make_cases.py), with the locked options.
- **Reference:** analytic. Hydrostatic pressure, speed zero.
- **Limits:** pressure scatter in the sump over 10-50 ms below 100 Pa, and no use of the wall guard at the housing ([M1-108 rules](../../runs/M1-108/RULES.md)).
- **First run:** 69.26 Pa and 0 uses: passes. 48 and 50 s.
- **Before:** the nearest run (reset every 20 steps at 0.10, other shift option) gave 47.05 Pa [still_scatter] and 0 uses [still_guard].
- **Cost:** recorded 43.0 s [still_time], 162 MiB [still_mem], for that nearest run, extra output included.

### 2. `ring_2mm`: drag at a turning wall

- **Isolates:** viscous drag and dissipation at a moving wall, without a free surface.
- **Setup:** closed ring, inner cylinder 80.5 mm turning at 1000 rpm, gap 16 mm, 2 mm spacing, 26 688 [ring_slots] particles, 4 049 [ring_steps] steps, 0.028 s.
- **Reference:** analytic. Exact start-up solution. D is the impulse from the cylinder on the oil in the first 14 ms over the exact one. Finer rings came closer to 1 ([M1-056](../../runs/M1-056/NOTES.md)).
- **Limit:** D from 0.75 to 1.25 ([M1-056 rules](../../runs/M1-056/RULES.md)); deepest oil in a wall at most 0.5 spacings.
- **Today:** D = 0.9075 [ring_drag], guard 0 uses [ring_guard] ([M1-109](../../runs/M1-109/summary.json)): passes. First run: the same D; 31 to 37 s in six runs.
- **Its speed is reported, not judged** (planner decision after the first run). The case reads the wall guard back on every step, so its wall time measures the host too: one program against itself differed by 4.5 and 7.9 % between repeats. It stays a case of accuracy and exact parity.
- **Cost:** recorded 30.5 s [ring_time]. In an older record 69.4 % [ring_integration] of the time sat in one stage, "integration", which also holds shift, map sums and guard.

### 3. `splash_4mm`: turning disk in a bath

- **Isolates:** nothing alone. It is the smallest case with bath, free surface, splash, window and pump return together.
- **Setup:** the `splash_4mm_rel002_100` case of [M1-109](../../runs/M1-109/make_cases.py): 41 510 [splash_slots] particles, 11 000 [splash_steps] steps, 0.15 s.
- **Reference:** our own run. **It shows change, not truth.** Convergence with the spacing was never shown.
- **Limits** ([M1-109 rules](../../runs/M1-109/RULES.md)): sump scatter below 124 Pa, no runaway particle, torque 0.10 to 0.20 N m, late bath spread below 0.5 %, liquid ever put back by the guard below 0.161 %. Also: the particle ledger closes on every step.
- **Today:** 65.34 Pa [splash_scatter], torque 0.1447 N m [splash_torque], spread 0.0049 % [splash_spread], put back 0.0843 % [splash_guard]: passes.
- **First run:** scatter 93.19 Pa; torque, put-back share and (rounded) spread as above: passes. 128 to 137 s in six runs.
- **Rounding alone moves the torque.** With the particles in cell order in memory it read 0.1413 N m, 2.35 % less. Ten runs in ten orders read 0.1413 to 0.1447, in two groups.
- **Parity tolerance: torque 5 %, put-back share 0.1 points** (2026-12-20). Rule, fixed by the planner before the eight further draws: s is the sample standard deviation over ten runs that differ only in the order in memory (two that existed, eight more). Tolerance = 3 x sqrt(2) x s, because a comparison is the difference of two such runs; rounded up to the next 0.5 % (torque, relative) or 0.05 points (put-back share), never below 2 % and 0.1 points. Above 10 % the torque cannot serve as a parity figure.
- **What a wider tolerance can no longer see:** a change of the splash torque smaller than itself, whatever its cause. The ring's drag, the torque of `mixed_2mm` and the limits above still watch for one. Details: [README](README.md#rounding-drift).
- **Cost:** recorded 126.9 s [splash_time], 194 MiB [splash_mem], extra output included.

### 4. `mixed_2mm`: oil that has mixed for long

- **Isolates:** speed once neighbours in the bath no longer lie near each other in memory. At the start a particle's neighbours spread over 2.5 [lines_fresh] memory lines, at 3.0 s over 39.3 [lines_mixed].
- **Setup:** go on from the 3.0 s state of `base_2mm` for 400 steps. 344 068 [base2_slots] particles at the start of that run.
- **Reference:** our own run. The flow at the window was 50.8 mL/s [base3_flow] at 3 mm and 113.4 mL/s [base2_flow] at 2 mm, and neither run was steady, so it is **not converged**. The case checks speed and change only.
- **Limits:** ledger closes on every step, no runaway beyond the one already in the state, torque mean over the 400 steps within 2 % of the accepted program (proposed, taken from M1-115).
- **Before:** this window was run as part of the long run at 3.54 steps/s [mixed_rate].
- **First run:** ledger closes, the one runaway of the start state, torque 0.11936 N m (now the accepted value), the same in cell order. 1.23 million fluid-particle-steps per second; 124 to 136 s in six runs.
- **Cost:** estimated 113 s [mixed_time] for the steps, plus 10 s [startup_s] of start-up. Memory recorded: 1 218 MiB [base2_mem], of which wall maps 956 MB [base2_map].

### 5. `wall_read`: wall map at edges and corners (no GPU)

- **Isolates:** the error of reading the wall map beside edges ([M1-117](../../../backlog/items/M1-117.md)).
- **Setup:** host test with reading places gathered at faces, edges and corners, as in [M1-115 step 4](../../runs/M1-115/f16_read_accuracy/NOTES.md).
- **Reference:** exact integral over the wall.
- **Limits:** 0.02 in S, 0.10 of a full push in G (M1-079), 0.2 spacings in the distance (existing test).
- **Today:** S misses with 0.0236 [read_s] (tank box, 2 mm), the distance with 0.231 [read_d] (FZG pinion, 3 mm). **Known failure.** No effect on a flow is known.
- **Cost:** no card time.

## Added in the full set

### 6. `tank_h40`: still water to rest

- **Setup:** plain tank 50 x 50 mm, 100 mm deep, 2.5 mm spacing, 16 000 [tank_slots] particles, 24 653 [tank_steps] steps, 1.5 s (`cases/hydrostatic/tank_h40.json`).
- **Reference:** analytic, pressure = density x g x depth.
- **Limits:** pressure within 2 % at three depths, fastest particle at most 9.90 mm/s, none lost (`cases/hydrostatic/README.md`).
- **Today:** never run with the locked scheme. Without limiter and shifting, with the two-sided reset: 1.247 % [tank_error] and 0.32 mm/s [tank_speed]. With the map, limiter and shifting but no reset, to 0.5 s: 0.65 % [still99_error], but 22.68 mm/s [still99_speed] and 23.01 mm/s [still99_speed_new] ([M1-099](../../runs/M1-099/summary.json)). **The speed limit may be missed;** that would be a new finding, not a reason to change the limit.
- **Cost:** estimated 182 s [tank_time], from 7.377 ms [tank_ms] per step on a shared card.

### 7. `rest_edges_4mm`: rest around a box

- **Isolates:** false pushes at edges and corners in a flow.
- **Setup (new case file):** `rest_4mm` with a box held under the oil, 80 x 24 x 64 mm: length and width of the collector tank. All corners and edges are wet, and it stands where the scatter is read (x 92-172, y 16-40, z 20-84 mm); at the tank's own place the scatter would not see it. 46 492 particles, 3 667 steps.
- **Reference:** analytic, as for case 1. Any motion that starts at an edge is an error.
- **Limits:** those of case 1, and no guard use at the box (proposed).
- **Today:** never run. A restart of the 2 mm splash showed that guard events gathered at the tank's edges ([M1-106](../../runs/M1-106/NOTES.md)).
- **Cost:** estimated 43 s [edges_time].

### 8. `couette_050`: steady torque

- **Isolates:** the viscosity the liquid carries in steady shear.
- **Setup:** radii 10 and 20 mm, 1 rad/s, 0.5 mm spacing, 37 700 [couette_slots] particles, 10 667 [couette_steps] steps, 0.3 s. In the form the map accepts (mirror, morris).
- **Reference:** analytic.
- **Limits:** profile and torque within 3 % (`cases/couette/README.md`).
- **Today:** never run with the locked scheme. **Expected to fail:** the same viscosity form gave a torque 35.5 % [couette_morris] too low with wall particles ([M1-002](../../runs/M1-002/NOTES.md)). The other form, with the limiter, is 4.6 % [couette_error] low, and 4.5 % [couette_error_fine] at half the spacing, so a finer spacing does not help ([M1-061](../../runs/M1-061/NOTES.md)).
- **Cost:** recorded 257.7 s [couette_time] for the other form.

### 9. `film_roll`: thin film on a turning wall

- **Isolates:** a film carried round by a wall against gravity. No other case covers this.
- **Setup** ([case file](../../../cases/couette/film_roll.json), [program](../../../crates/particlesimulation/src/film.rs)): film on the outside of a horizontal cylinder, radius 80 mm, wall speed 0.1 m/s, density 885 kg/m3, kinematic viscosity 0.002 m2/s, sound speed 10 m/s. Periodic slab of 10 layers, spacing 0.5 mm, start from the exact steady film with its velocity profile, run a quarter turn (1.25 s). 49 169 particles, 67 334 steps. No outer cylinder; 40 mm of open space on all sides.
- **Reference:** published and analytic, inertia and surface tension neglected: U h - g h^3 cos(a) / (3 nu) = q, with a steady film up to q = 2/3 U sqrt(U nu / g). Moffatt, J. Mecanique 16 (1977) 651-673; the equation and the 2/3 were read in [arXiv:2508.21525](https://arxiv.org/abs/2508.21525), not in Moffatt's paper. At 0.8 of the largest q (calculated here): 2.75 mm thick on the rising side, 2.41 mm at the top, 2.23 mm on the falling side, and a torque of 0.0438 N per metre of length. Centrifugal over gravity is 0.013.
- **Limits (proposed):** torque within 10 %, rising over falling thickness 1.23 within 10 % (1.107 to 1.353), no particle thrown off or lost.
- **Not covered:** the real disk turns so fast that the film is thrown off. No steady reference exists there.
- **Cost:** estimated 920 s [film_time], at the rate of the 4 mm splash.

**Fixed before any run** (R26/A59):

- **Averaging window:** 1.00 to 1.25 s, every 50 steps (270 samples). The last fifth, because the start state is the answer: the longer the film runs, the more a wrong scheme shows.
- **Thickness:** oil volume per wall area in sectors of 10 degrees, centred on the rising side (0), the top (90) and the falling side (180); mean over the window, without oil thrown off or lost.
- **Thrown off:** a particle whose centre was, at any look, more than 3 spacings (1.5 mm) beyond the surface of the steady film at its angle. That is the reach of the sums, so it no longer touches a film that stands where it should. The program looks 200 times over the run and at every sample.
- **Lost:** outside the 40 mm of open space, more than half a spacing behind the wall, or not finite, at any look.

**The start state** (changed by R26/A59 before any run; a change of the start, not of a limit):

- **On a round wall, h is oil volume per wall area.** The equation leaves this open, because the difference is of the order h / R (3.0 %) that it neglects. The steady film worked out to the next order in h / R, with the same oil volume, has the same 1.233 in this measure, and a weight moment 2.9 % above 0.0438 N per metre.
- **So the film at the start carries 3.1 % more than 0.0438**, since the oil lies on the wall and not at radius R. The reference and the 10 % stay as they are: of the 10 % above the reference about 3 are used up by this, and a correct program should read near +3 %. With h as the height of the surface instead it would be 6.3 %.
- **Even spreading instead of a whole number of rings.** Rings at 0.25, 0.75, ... mm; the ring that the surface cuts carries the fraction of its places that lies in the film, spread evenly round the wall and over the layers, without random numbers. It reaches 0.9999 of the volume and 1.0002 of the weight moment of the film.

**What the reference leaves out**, at the top of the cylinder:

| left out | size | meaning here |
| --- | ---: | --- |
| inertia | 0.4 % | h^2 U / (nu R) |
| centrifugal force | 1.3 % | U^2 / (g R) |
| curvature | 3.0 % | h / R; +3 % in the torque, see above |
| surface tension | 0.002 % | on the thickness, with 0.03 N/m (assumed); the program has none either |

**What the figures tell:**

- **The torque equals the weight moment of the oil**, so it shows where the oil stands. With too little viscosity the oil sinks and gathers on the rising side: the torque gets **too high**, not too low. By the film equation in time, over the window:

| viscosity in the film | torque over the reference | rising over falling |
| ---: | ---: | ---: |
| 0.65 | 1.41 | 1.335 |
| 0.80 | 1.20 | 1.285 |
| 0.90 | 1.09 | 1.256 |
| 1.00 | 1.00 | 1.233 |
| 1.20 | 0.86 | 1.196 |

- **The torque is the sharp check, the thickness ratio a weak one:** it would still pass with 35 % too little viscosity, the shortfall of the same viscosity form in M1-002.
- **Waves under the cylinder:** there the film hangs. Without surface tension small waves grow up to 8.7 times over the 1.25 s, fastest at a length of 7 mm. For a real oil, waves shorter than 12 mm would be held back. A few drops falling off would therefore not by themselves prove the wall or the viscosity wrong; the record gives the time and the number.

Calculated figures of this section: [film_theory.py](film_theory.py).

### 10. `film_thin`: film thinner than one spacing

- **Isolates:** what the scheme does when a film is less than one particle thick. In the M1-035 rig the film is about 1.3 mm [layer_mm] by the paper's formula, so this is our normal state at 2 mm.
- **Setup** ([case file](../../../cases/couette/film_thin.json)): case 9 at 4 mm spacing, 768 particles, 8 417 steps: the film is 0.6 spacings thick, as about 0.65 in the rig at 2 mm. One ring of places at the wall; each should carry the fraction of its volume that lies in the film, about h / spacing.
- **Even spreading, not a draw** (changed by R26/A59 before any run). An independent draw per place was proposed first. The torque is the small difference between two sides: the integral of h cos(a) is 5.1 % of that of h. Over 20 000 draws the weight moment of that start scattered by 30 % (one standard deviation), so the limit of 10 % would have judged the draw. Spread evenly, the start reaches 0.9996 of the volume and 0.990 of the weight moment of the film (1.020 of 0.0438 N per metre). Of the missing 1 %, half comes from the only ring, which lies 2 mm above the wall whatever the thickness, and half from the whole number of particles.
- **Reference and limits:** those of case 9 for torque, and no oil lost. Thickness against angle is reported without a limit, as is oil thrown off. Window and definitions as in case 9, with these in numbers: a sample every 5 steps (337), sectors of 30 degrees, thrown off beyond 12 mm, behind the wall from 2 mm.
- **Today:** never run. A failure is likely. It gives the first number for this error.
- **Cost:** seconds.

### 11. `blob_flight`: oil after it has come off

- **Isolates:** detached oil in free flight.
- **Setup (new case file, no code):** block 200 x 100 mm, 5 mm spacing, 10 layers, thrown level at 2 m/s in an empty tank of 1.0 x 0.8 m for 0.3 s; it never comes nearer than 100 mm to a wall. 8 000 particles, 8 800 steps. Uses `column_origin_m` and `initial_velocity_m_s` of `dam_break`, with `hydrostatic_init` off.
- **Reference:** analytic, a parabola; the block keeps its shape.
- **Limits (proposed):** centre of mass within 0.1 spacing of the parabola, no particle more than one spacing from its place in the block.
- **Judged on all ten layers** (R26/A66): all 8 000 particles every 15 ms, 21 times, from `state_times_s`. The way along the endless slab counts. A row of these files is the same particle every time; the judge checks that the first state is the block as it was filled, and refuses rows that changed their order.
- **Reported, not judged:** length and height of the block, and lowest, mean and highest pressure, over time. In free flight there is no pressure.
- **Today:** one run, of program 2604e59, read by the frames of the first layer. They hold the particles that are in that layer at the time, so from 0.21 s on there were 798 to 802 rows instead of 800 and neither limit had a figure. Pressure there lay between -1 290 and +1 430 Pa. With the states: never run.
- **Cost:** estimated 54 s [blob_time].

### 12. `jet_032`: steady pressure on a wall

- **Isolates:** the force of a steady impact, without the scatter of a first hit.
- **Setup:** flat jet 100 mm thick at 2.8 m/s on a plate, 5 mm spacing, 48 000 [jet32_slots] particles, 9 387 [jet32_steps] steps, 0.32 s. Shortened from 0.96 s (116 000 [jet_slots] particles, 28 161 [jet_steps] steps, 2 521 s [jet_time]); the force is read over 0.15-0.30 s as in [M1-047](../../runs/M1-047/RULES.md).
- **Reference:** analytic. Force = momentum flux of the jet.
- **Limits:** force 1 within 0.05, clumps below 5 %, at most 4 particles behind the plate ([M1-092 rules](../../runs/M1-092/RULES.md)).
- **Today:** the long jet with map, guard and exact-normal shift, but without density reset, gave 1.0151 [jet_force] with half range 0.0013 [jet_force_hr] ([M1-106](../../runs/M1-106/summary.json)). The short jet with an older scheme gave 1.0254 [jet32_force]. Locked scheme: never run.
- **Lost by shortening:** late creep of liquid through the plate, which grew over the whole 0.96 s in the older run with wall particles (M1-052, compared in M1-087).
- **As built** (R26/A62): the short jet of M1-047 with the locked options, without its older option `wall_pressure_non_negative` (as in `dam_5mm`). Two options of its own: speed guard 10 m/s and the Courant number that goes with it. Deflected liquid reached 5.84 m/s in M1-047, above the usual 5 m/s. The time step is the same as with the usual two.
- **Force:** it has a value only if mean and half range lie on one side of the limit, the rule of M1-047. Otherwise, or when the jet is not level, nothing passes.
- **Behind the plate, counted at 321 times, not on every step.** All liquid is written every 1 ms (0.43 GB [jet32_states]), the times at which M1-047 counted; about 29 steps lie between two of them. A particle that passes the plate and is back before the next time is missed. The M1-092 limit was counted on every step, so a pass here says less. Liquid less than 0.0001 spacings beyond the plate is not counted: single precision cannot tell it from liquid at the plate.
- **Clumps** are read over 0.10-0.32 s. The long jet was read to 0.96 s, and there they grew: the guarded run of M1-092 without shifting at walls has 17.7 % over the whole run and 13.4 % up to 0.32 s.
- **Cost:** estimated 348 s [jet32_est]. Recorded with the older scheme on a shared card: 886 s [jet32_time].

### 13. `dam_5mm`: first impact

- **Isolates:** front speed and impact pressure.
- **Setup:** 300 mm column, 5 mm spacing, sound speed 80 m/s, 72 000 [dam_slots] particles, 26 284 [dam_steps] steps, 0.56 s, **one** draw.
- **Reference:** published. Lobovsky et al. 2014, 100 tests ([DEFINITIONS.md](../dam_break/DEFINITIONS.md)).
- **Limits:** front speed 1.40-1.72, area peak 75.06-130.98 mb; later pressure 0.917-1.135 of the measured one and the 88 ms impulse 2.12-7.67 mb s (both unconfirmed proposals of that file).
- **Today:** older scheme, seven draws: front speed 1.613 [dam_front] passes. Area peak 1472 mb [dam_peak_low] to 2491 mb [dam_peak_high] and later pressure 1.78 [dam_later]: **known failures** ([M1-031](../../runs/M1-031/NOTES.md)). DualSPHysics missed the impulse and later-pressure limits too. Locked scheme: never run.
- **As built** (R26/A60): the nominal draw of M1-021 with the locked options. The older option `wall_pressure_non_negative` is taken out: the locked scheme file does not name it, so it would have stayed on and switched suction at the walls off. The limits in `cases.json` are the exact bands of the [scores script](../dam_break/dam_break_scores.py); the figures above are rounded (later pressure 0.91658 to 1.13478, impulse 2.124 to 7.672 mb s). A test and the judge compare them.
- **One draw:** the rules ask for three. One is enough to say "still fails" when the lowest of seven peaks is eleven times the limit, and for the front speed, which hardly scatters. It never counts as a pass of the pressure limits: then two more draws run.
- **Cost:** estimated 526 s [dam_low] to 1 460 s [dam_high]: single precision at the fresh rate, or the rate of the long jet.

### 14. `drain_n10`: outflow through a slot

- **Setup:** sharp slot in a tank floor, 10 spacings wide, 2 mm, 60 000 [drain_slots] places, all filled at the start, 24 640 [drain_steps] steps, 0.6 s ([M1-033](../../runs/M1-033/RULES.md), which estimated one step more).
- **Reference:** analytic, 0.616 from free-streamline theory (quoted from memory in M1-033).
- **Limit:** discharge coefficient 0.60 to 0.63, and constant within 5 % over the head band (M1-033).
- **Today:** 0.719 [drain_cd] (0.754 [drain_cd5] at 5 across, 0.690 [drain_cd20] at 20): **known failure**, error falls slowly with the spacing. Older scheme with wall particles. The locked scheme is refused.
- **As built** (R26/A60): the committed case, unchanged; the table says that the locked scheme is not tested. Scatter of the known failure: 0.0025 [drain_scatter], the difference to the same case in double precision (0.7163 [drain_cd_f64]), one run each.
- **Cost:** recorded 685 s [drain_time], 103 MB [drain_mem]; M1-033 calls its speeds "not clean measurements".

### 15. `emitter_n10`: inflow

- **Setup:** the same tank, empty at the start, fed at 200 mL/s for 1.3 s: 53 387 [emitter_steps] steps. The pool has 10 000 [emitter_slots] places; on average about 2 300 hold liquid (mean over the samples of the M1-033 record).
- **Reference:** analytic: what goes in comes out.
- **Limit:** 1 % (M1-033), for each of the three flows: 20 mm above the floor, at the floor, at the sink.
- **Today:** 0.029 % [emitter_error] at both planes: passes, older scheme with wall particles. The locked scheme is refused here, but its pump return is exercised in case 3.
- **Cost:** recorded 158 s [emitter_time].

### 16. `fall_4mm`: density drift and folded surface

- **Isolates:** whether the density a particle carries still fits the distance to its neighbours after a splash has folded the surface under ([M1-090](../../../backlog/items/M1-090.md), [M1-093](../../../backlog/items/M1-093.md)).
- **Setup:** 64 cubes of oil, each 16 mm wide, fall at 3 m/s (and 1 m/s sideways) onto a bath 64 mm deep in a closed box 300 x 300 mm, periodic slab of 48 mm. 4 mm spacing, 18 496 [fall_slots] particles (14 400 in the bath), 146 667 [fall_steps] steps, 2.0 s.
- **Reference:** exact property, not a flow: the two densities must agree. The flow itself has no reference.
- **Limits:** excess of folded oil over 1.5-2.0 s below 3.0 percentage points, clumps below 5 %, oil at most 0.5 spacings in a wall ([M1-096](../../runs/M1-096/RULES.md)).
- **Today:** -0.0002 pp [fall_gap] with a two-sided reset every 35 steps at full strength and another shift option; 5.70 pp [fall_gap_before] without ([M1-096](../../runs/M1-096/NOTES.md)). Locked scheme (every 100 steps at 0.02): never run.
- **As built** (R26/A62): the release program starts the same 18 496 particles, byte for byte the first state of the stored run, with the locked options and the wall map. One option of its own: `wall_velocity: mirror`, because the map refuses the recorded `extrapolated`. All oil is written every 5 ms (401 times, 0.21 GB [fall_states]).
- **Judged by the script of M1-096.** It needs every one of the 401 states, since it follows which oil was ever at the surface. It also reads wall particles, which a run with the map does not have. They lie out of reach of all oil that is judged: the stored run gives the same figures without them.
- **Cannot be told** when one of the two groups (folded oil, oil never at the surface) has fewer than 50 particles in a state of the window (M1-093 rules).
- **Cost:** recorded 1 654 s [fall_time] on a shared card: the longest case. That run summed over 11 232 wall particles as well; a run with the map has none, but reads the map instead. So the time is uncertain, and expected to stay below 30 min.

### 17. `two_rollers`: several bodies

- **Isolates:** loads and wall motion of more than one turning body.
- **Setup (new case file):** two equal cylinders, radius 20 mm, length 45 mm, turning against each other at 50 rad/s in a full box 160 x 100 x 60 mm, 2.5 mm spacing, 53 664 particles, 7 040 steps, 0.3 s. Full speed from 0.05 s on.
- **Reference:** exact property: the case is its own mirror image, so the torques are equal and opposite. The size of the torque has no reference.
- **Limits (proposed):** torques equal within 2 % over 0.1-0.3 s; sum over bodies equals the total (existing check in the record).
- **Today:** never run. The older two-body case checked the file format, not physics (49 s [pair_time] on an RTX 3090, [M1-013](../../runs/M1-013/NOTES.md)).
- **Not covered:** meshing gears. No small case with a defensible reference is known; that is what FZG is for.
- **Cost:** estimated 105 s [roller_time].

### 18. `fresh_2mm`: speed at the start

- **Setup:** first 1000 steps of `base_2mm`. Speed only, partner of case 4: same size, memory still in order.
- **First run:** 3.71 million fluid-particle-steps per second; 104 to 113 s in four runs.
- **Before:** recorded 11.0 steps/s [fresh_rate] in the first 0.075 s; 264 us [fresh_us] per step and 1000 particles against 783 us [mixed_us] over 2.25-3.0 s, so a step takes 3.0 [slow_2mm] times as long. At 3 mm: 241 us [fresh3_us] and 481 us [mixed3_us], 2.0 [slow_3mm] times.
- **Cost:** estimated 91 s [fresh_time].

## Which recorded times can be used

| record | use |
| --- | --- |
| M1-109, M1-035 | one simulation per card, clock not logged: good for planning, not as a speed baseline |
| M1-108, M1-109 short runs | include extra output of the watch programs: an upper bound |
| M1-087, M1-095, M1-096, M1-047 | shared card: rough size only |
| M1-033 | the record itself calls the speeds not clean |
| M1-013 | RTX 3090: not comparable |

**Everything in one plan** (`run.py full`): 16 runs, 106 min [full_run], the first impact at its upper estimate. `fresh_2mm` is for speed only and not in it.

Rates used for the estimates, in fluid-particle-steps per second: fresh 3.60 million [rate_fresh], mixed 1.22 million [rate_mixed], long jet 1.30 million [rate_jet].

## Cases left out

| case | why |
| --- | --- |
| `gear_sump` family | never steady, not converged, map refused |
| `tank_drain` at 55 to 160 mL/s, box tank of M1-011 | floods; the slot drain shows the same fault with a better reference |
| `drain_n20`, `emitter_n20` | same answer as at 10 across; the drain takes 6 276 s [drain20_time] |
| ring at 4 and 1.5 mm | repeats the 2 mm ring; only for a convergence question |
| jet to 0.96 s | replaced by the short jet |
| the other dam-break files, 3.33 and 2.5 mm | scheme trials; same failures |
| closed full box with disk (M1-083, M1-095) | density drift, as `fall_4mm`, but a larger case |
| `two_gears` | older gear, refused by the map; no physics reference |
| DualSPHysics runs | another program |
| `base_3mm`, `base_2mm` to 0.30 s or more | not small (4 211 s [base2_short_time] at 2 mm to 0.30 s); see the parity section of the proposal |
| 2 mm splash to 1.0 s | hours; replaced by the new measure of progress |
