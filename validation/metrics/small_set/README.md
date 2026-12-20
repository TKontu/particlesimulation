# The small set: commands

LLM-built (R26/A57 to R26/A62, item M1-118), not expert-reviewed. Every case of [PROPOSAL.md](PROPOSAL.md) is built: step 1 (quick subset, speed comparison, rounding drift), the [cases from files](#cases-from-files), the two [film cases](#thin-film-on-a-turning-wall), the three [known failures](#known-failures-first-impact-drain-inflow), and the [steady jet and the falling cubes](#steady-jet-and-falling-cubes). **On a GPU so far:** the quick subset twice, the rounding drift, and the speed comparison of one program with itself ([first run](#first-run), 2026-12-20). **Not yet run:** the four groups, the full set, and the eight draws of the [rounding drift](#rounding-drift). What each case is and where its limit comes from: [CASES.md](CASES.md). Cases, limits and known failures as data: [cases.json](cases.json).

## Commands

Both programs are built before the lease, from commits without local changes. `OUT` lies outside the repository and must not exist yet.

```sh
# accuracy and speed of one program: about 6 min on the card
gq run -c gpu.a2000 -e 10m -n "small set quick" -- python3 validation/metrics/small_set/run.py quick --binary BIN --out OUT --judge-later
python3 validation/metrics/small_set/run.py judge OUT
# two programs in turn, A-B-A-B: about 27 min on the card
gq run -c gpu.a2000 -e 35m -n "small set speed" -- python3 validation/metrics/small_set/run.py speed --against OLD_BIN --binary BIN --out OUT2 --judge-later
python3 validation/metrics/small_set/run.py judge OUT2
```

- `speed --reorder-every N` gives only the new program that option, in the three scenes; the table names it. `ring_2mm` runs without, because its particles have no ids. Such a run cannot be byte for byte the same on `splash_4mm`; the rules of that comparison are in [the cell-order check](../../runs/M1-115/cell_order/RULES.md).

- `--judge-later` frees the card before the judging. Without it the same command also judges and prints, but the host test `wall_read` then holds the lease for about 2.5 min more.
- `--dry-run` prints every command and writes nothing. `run.py check --binary BIN` tests program, case files, particle counts and state without a card.
- Answers are in `OUT/table.md` and `OUT/result.json`, pictures of the oil in `OUT/CASE/slices.png` (not for ring, still tank and Couette, which keep no places of the oil).
- `run.py full` runs [everything in one plan](#the-full-set).

**For an M1-115 step run both:** `quick` on the new program for the limits, `speed` for the gain and the parity. The speed mode saves no states during a run, so it cannot judge the pressure scatter.

## Cases from files

Five cases that need no change of the program, about 12 min on the card (estimate). They answer how accurate a program is; run them once for the first values and then for every change that touches walls, viscosity or the free surface.

```sh
# everything: build, host check, one lease of 30 min (ended by force after 45), judging after the card is free
bash validation/metrics/small_set/queue_file_cases.sh OUT3
# the same by hand, or only some of them with --only CASE ...
gq run -c gpu.a2000 -e 30m -n "small set files" -- python3 validation/metrics/small_set/run.py cases --group files --binary BIN --out OUT3 --judge-later
python3 validation/metrics/small_set/run.py judge OUT3
```

`run.py check --group files --binary BIN` tests them without a card. The program counts the particles of `rest_edges_4mm` and `two_rollers` there. The other three it only reads and accepts; their number is compared after the run. [make_file_cases.py](make_file_cases.py) makes the case files and gives the reasons for size and place.

| case | figure | where the program writes it |
| --- | --- | --- |
| `tank_h40` | pressure at three depths, fastest particle, liquid lost | `record.json`: `wcsph.pressure_samples`, `wcsph.acceptance` |
| `rest_edges_4mm` | pressure scatter as in `rest_4mm`; guard at housing and box | saved states; `scene.wall_map_guard.totals` by `wall_groups` |
| `couette_050` | speed profile, torque | `couette.acceptance` |
| `blob_flight` | centre against the parabola, each particle against its place | `record_states/state_*.bin`: all particles at 21 times; shape and pressure of the block beside it, not judged |
| `two_rollers` | torque of each body over 0.1-0.3 s, sum over the bodies | `scene.body_loads`: `series`, `sum_check` |

**Failures of the first run.** None was entered beforehand. The misses of the first runs (2026-12-20) are entered since supervised round 10: `tank_h40`, `rest_edges_4mm`, `couette_050`, `jet_032` and the four of `dam_5mm`. No limit changed.

- `couette_050` was **expected to fail** its torque limit, and `tank_h40` could miss its speed limit (CASES.md). Neither had a value with the locked scheme, so the first run said "fails, new" and ended with 1.
- The planner then adds an entry to `known_failures` in `cases.json`: case, check, the unchanged limit, `last` = the measured value, `scatter` (0 after one run), the item that is to cure it, and the reason. From then on the word is "fails, known", or "fails, known and worse".

## Thin film on a turning wall

Two cases with a published steady solution, about 16 min on the card (estimate). Case files: `film_roll.json` and `film_thin.json` in [cases/couette](../../../cases/couette). Why they look as they do, and every definition: [CASES.md](CASES.md), sections 9 and 10.

```sh
# everything: build, host check, one lease of 20 min (ended by force after 45), judging after the card is free
bash validation/metrics/small_set/queue_film_cases.sh OUT4
# the same by hand, or only one of them with --only CASE
gq run -c gpu.a2000 -e 20m -n "small set film" -- python3 validation/metrics/small_set/run.py cases --group film --binary BIN --out OUT4 --judge-later
python3 validation/metrics/small_set/run.py judge OUT4
```

| case | particles, steps | start: oil volume, weight moment | time |
| --- | --- | --- | ---: |
| `film_roll` | 49 169, 67 334 | 0.9999 and 1.0002 of the steady film | 15.5 min |
| `film_thin` | 768, 8 417 | 0.9996 and 0.990 of the steady film | below 1 min |

- **A correct program should read about +3 % in the torque,** not 0: the oil lies on a round wall, which the reference neglects.
- **Too little viscosity gives too much torque here,** because the oil sinks on the rising side. A viscosity 10 % too low already gives about +9 %.
- **Neither is entered as known:** both first runs stopped early, so no figure has a value to enter.
- **`record.json`, block `couette`:** `torque` (mean, reference, weight moment of the oil), `history` (both over time, particles off the film and lost), `film` (`sectors`, `thickness`, `analytic`, `neglected`, `start`, `thrown_off`, `lost`), `wall_map_guard`. `result.json` holds the same figures under `more`.
- **A run that a guard ends early** still writes its record up to there. The table says "stopped" with step and reason, and no figure is judged.
- `run.py check --group film` reads both case files with the program but counts no particles: the program has no such check for ring cases. The host tests count them (`film.rs` and, written a second time, `test_small_set.py`). The revision is read with `rest_4mm`, which is not run.

## Known failures: first impact, drain, inflow

Three cases, about 39 min on the card (estimate, upper end). Their figures come from the scripts of [M1-031](../dam_break/dam_break_scores.py) and [M1-033](../../runs/M1-033/analyse.py).

```sh
# everything: build, host check, one lease of 45 min (ended by force after 80), judging after the card is free
bash validation/metrics/small_set/queue_known_cases.sh OUT5
# the same by hand, or only some of them with --only CASE ...
gq run -c gpu.a2000 -e 45m -n "small set known" -- python3 validation/metrics/small_set/run.py cases --group known --binary BIN --out OUT5 --judge-later
python3 validation/metrics/small_set/run.py judge OUT5
```

| case | scheme | particles, steps | figure | time |
| --- | --- | --- | --- | ---: |
| `dam_5mm` | locked | 72 000, 26 284 | front speed, sensor-area peak, later pressure, 88 ms impulse | 9 to 24.5 min |
| `drain_n10` | **older, wall particles** | 60 000 at the start, 24 640 | discharge coefficient, and its spread over four parts of the head band | 11.6 min |
| `emitter_n10` | **older, wall particles** | about 2 300 on average, 53 387 | flow through two planes and the sink | 2.8 min |

- **The two tank cases do not test the locked scheme.** The program builds no wall map for that tank, so it refuses the scheme. They run the committed case files of M1-033 unchanged, and the table says so beside their names. In `cases.json` this is `scheme_not_tested`, with file and reason; the command refuses it for any other kind of case, and a tank case without it.
- **One draw of `dam_5mm` never passes a pressure limit.** Inside the limit the word is "cannot be told", and two more draws are needed ([CASES.md](CASES.md), section 13). One draw may fail a limit, and the front speed may pass. So the launcher ends with 1 even if every figure is good.
- **`dam_5mm` is judged only where `validation/runs/M1-027/fig20_curves.csv` exists.** It is not in git (M1-075); [M1-027](../../runs/M1-027/NOTES.md) says how to make it. The host check refuses the group without it, before the lease.
- **Entered as known:** `drain_n10` `cd` (0.71879, scatter 0.00252 from one run in double precision) and all four limits of `dam_5mm`, from its first run with the locked scheme. An error on the other side of the limit of `drain_n10` also reads "fails, known", as long as it is not larger.
- **Integrity first:** a run with an open ledger, a lost particle, a head that does not reach the end of the band, or less than 88 ms after the arrival is "stopped" or "cannot be told". The program ends `dam_5mm` by itself when a particle passes 8 m/s; the older scheme reached 5.4 m/s in the nominal draw.
- **Speed of the tank cases:** counted with the mean number of particles in the tank, from the samples, not with the pool. Empty places still cost time, so compare it only with the same case.

## Steady jet and falling cubes

Two cases, about 34 min on the card (estimate). Force and clumps of the jet come from the scripts of [M1-055](../../runs/M1-055/reading.py) and [M1-092](../../runs/M1-092/analyse.py), the density comparison from that of [M1-096](../../runs/M1-096/analyse.py).

```sh
# everything: build, host check, one lease of 40 min (ended by force after 70), judging after the card is free
bash validation/metrics/small_set/queue_jet_fall_cases.sh OUT6
# the same by hand, or only one of them with --only CASE
gq run -c gpu.a2000 -e 40m -n "small set jet_fall" -- python3 validation/metrics/small_set/run.py cases --group jet_fall --binary BIN --out OUT6 --judge-later
python3 validation/metrics/small_set/run.py judge OUT6
```

| case | particles, steps | figures | states | time |
| --- | --- | --- | --- | ---: |
| `jet_032` | 48 000, 9 387 | force on the plate, clumps, liquid behind the plate **at 321 saved times** | every 1 ms, 0.43 GB | 6 min |
| `fall_4mm` | 18 496, 146 667 | excess of folded oil and clumps over 1.5-2.0 s, oil in a wall | every 5 ms, 0.21 GB | 28 min |

- **Liquid behind the plate is not counted on every step here,** as it was in M1-092. Between two saved times lie about 29 steps. What passes the plate and is back before the next time is missed.
  - In the stored runs of M1-092 and M1-087 that would have hidden nothing: without the guard the liquid stayed behind, and the same most (379 up to 0.32 s) shows every 1 ms as on every step. With the guard it was 0 throughout.
  - The guard itself works on every step. How often it put liquid back is `guard_uses` under `more` in `result.json`. It is reported, not judged.
- **A force near its limit "cannot be told":** mean and half range must lie on one side. A jet that is not level gives no figure at all; the reason names what was seen behind the plate.
- **A missing or short state, a lost particle or an early stop never passes.** `fall_4mm` needs all 401 states, because its script follows which oil was ever at the surface.
- **Judging `fall_4mm` takes 3 to 6 min on the host,** after the card is free.
- **`jet_032` is entered as known** (force 1.599 of the exact one, first run). `fall_4mm` passed its first run with the locked scheme, which resets every 100 steps at 0.02; before that it had passed with a reset every 35 steps at full strength.
- **Time of `fall_4mm`:** the recorded 27.6 min, on a shared card and with wall particles. If the first run takes more than 30 min, shorten nothing; raise the estimate, and `full` then needs two leases.

**New in the case file of `dam_break`,** both absent in every other case:

- `state_times_s`: at the first step at or after each time all liquid goes to `record_states/state_NNNN.bin` beside the record: two f64 (number, time), then seven f32 per particle (x, y, z, velocity, pressure). The record counts them under `saved_states`; their time is taken out of the speed.
- `falling_cubes`: the field of cubes of M1-093, with the same fixed offsets. The column is then the bath.

## The full set

```sh
# the quick subset and all four groups, 16 runs, about 106 min on the card; ended by force after 119
gq run -c gpu.a2000 -e 110m -n "small set full" -- timeout -k 60 119m python3 validation/metrics/small_set/run.py full --binary BIN --out OUT7 --judge-later
python3 validation/metrics/small_set/run.py judge OUT7
```

- **One plan, one table:** by the estimates it fits into one lease of less than 2 hours, with `dam_5mm` at its upper estimate. The margin is 14 min. If a first run shows that it does not fit, run the groups one by one; the figures are the same.
- `run.py check --group full --binary BIN` tests everything without a card first. It also needs the curves for `dam_5mm`.
- **The two tank cases still do not test the locked scheme,** and the table says so beside them.
- **It writes no candidate for the accepted record.** That comes from `quick` alone.
- `fresh_2mm` is not in it: it has no figure, only a speed, and that is for `speed`.

### With speed options

`full`, `cases` and `check` take `--with` and one or more of the opt-ins of [M1-115](../../../backlog/items/M1-115.md): `reorder_every=N` (sort), `wall_map_reach_test`, `wall_map_half`. Without `--with` nothing changes.

```sh
# which case takes which option, with the program's reason where it does not: no card
python3 validation/metrics/small_set/run.py check --group full --binary BIN --with reorder_every=1000 wall_map_reach_test wall_map_half
# the same words after `full` or `cases --group GROUP --only CASE` run it
```

- **Such a run is not one of the plain locked scheme.** `table.md` says so at the top and shows for every case which option was on. Where one was off it gives the program's reason. `run.json` and `result.json` hold the same under `options`.
- **The options are written into the case files in `OUT/cases`.** The locked scheme file and its hash stay as they are.
- **The program decides where an option goes,** not a list in `run.py`. It is asked without a card. Faults of the two wall options it names that early only for a `dam_break` case, so the solver options of each case are also asked inside `blob_flight`.
- **`mixed_2mm` starts from a copy of its state** when half maps are on: `OUT/start_half.bin`, the same liquid with the option in the header. The program refuses the original with that option.
- The flag goes when the options are the only way, or are dropped. Rules and launcher of the first such run: [full_set_options](../../runs/M1-118/full_set_options/RULES.md).

## First run

**Done on 2026-12-20** with program `152f13d` on one RTX A2000 (GPU 4). Raw output: `/work/particlesimulation-data/validation/runs/M1-118/first_run`. The steps were: first copy the 3.0 s state to its place:

```sh
install -D -m 444 /work/particlesimulation/.agent-runs/R26/M1-035-out/base_2mm.state_0000439999.bin /work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin && echo 'd003dc9194e174e4f708683b40df479da46f65c2f9f020ffdba92bf3918b789a  /work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin' | sha256sum -c
```

Then start the launcher. It takes its own leases, so do not wrap it in `gq`; `--dry-run` in front of the folder prints what it would do.

```sh
bash /work/particlesimulation/validation/metrics/small_set/queue_first_run.sh /work/particlesimulation-data/validation/runs/M1-118/first_run
```

| part | estimate | measured | question | answer |
| --- | ---: | ---: | --- | --- |
| quick subset, twice | 11.8 min | 11.5 min | the first values; are two runs of one program the same byte for byte? | every figure with a limit passes but the two known misses of `wall_read`; the torque of `mixed_2mm` had no accepted value yet; the two runs are the same apart from two sums of the wall guard in `mixed_2mm` |
| rounding drift | 4.3 min | 3.2 min | are the tolerances of the parity check wider than rounding alone? | **not for the splash torque** (2.35 %, above the 2 % of that day; [5 % since](#rounding-drift)); yes for the other two |
| speed, one program against itself | 26.8 min | 26.6 min | does the measurement give 1 within 2 %? | yes for `splash_4mm` (0.997), `mixed_2mm` (0.999) and `fresh_2mm` (1.000); `ring_2mm` was too noisy and is [no longer judged](#speed-and-parity) |
| **together** | **43 min** | **41 min** | one lease of 60 min, ended by force after 75 min | |

One run of each case, start-up included. The estimate is the time in [costs.json](costs.json) plus 10 s:

| case | time in `costs.json` | estimate | measured | runs |
| --- | ---: | ---: | ---: | ---: |
| `rest_4mm` | 43.0 s | 53 s | 48 to 50 s | 2 |
| `ring_2mm` | 30.5 s | 41 s | 31 to 37 s | 6 |
| `splash_4mm` | 126.9 s | 137 s | 128 to 137 s | 6 |
| `mixed_2mm` | 113 s | 123 s | 124 to 136 s | 6 |
| `fresh_2mm` | 91 s | 101 s | 104 to 113 s | 4 |

The times of all other cases are still estimates. Before the lease the launcher builds the program and runs `wall_read` (146 s on 2026-12-19).

## What is judged

| case | judged | not judged |
| --- | --- | --- |
| `rest_4mm` | pressure scatter over 10-50 ms, guard at the housing | |
| `ring_2mm` | drag against the exact start-up, oil in the wall | the steady torque: the program's own Couette check fails here by design and is ignored |
| `splash_4mm` | the five limits of M1-109, ledger | how much oil is thrown |
| `mixed_2mm` | ledger, runaways, torque against the accepted program | anything about the true flow: not converged |
| `wall_read` | reading the wall map against the exact integral, host only | any effect on a flow |
| `tank_h40`, `couette_050` | the program's own acceptance | |
| `rest_edges_4mm` | as `rest_4mm`, and guard at the box | which edge a disturbance starts from |
| `blob_flight` | flight of all ten layers, motion along the slab | shape and pressure of the block: reported only |
| `two_rollers` | equal and opposite torques | the size of the torque: no reference |
| `film_roll` | torque, rising over falling thickness, oil thrown off or lost | the film of a fast disk, which is thrown off |
| `film_thin` | torque, oil lost | thickness and oil thrown off: reported only |
| `dam_5mm` | front speed; pressure limits, which one draw can only fail | the impulse by the paper's own definition: reported only |
| `drain_n10`, `emitter_n10` | the rules of M1-033 | **the locked scheme** |
| `jet_032` | force, clumps, liquid behind the plate at 321 times | liquid behind the plate between those times; creep after 0.32 s |
| `fall_4mm` | folded oil against oil never at the surface, clumps, oil in a wall | the flow: no reference |
| `fresh_2mm` | speed only, in speed mode | accuracy |

- **No second definition.** The figures come from the scripts of M1-108, M1-109, M1-031, M1-033, M1-055, M1-092, M1-096 and the order test. [judges.py](judges.py) only puts the output of the release program into the form they read.
- **Own options.** `ring_2mm` differs from the locked scheme in three options. `couette_050` sets two the scheme file does not name, because its committed case asks for values the wall map refuses. The two film cases set the speed guard to 3 m/s, which the scheme file does not name either: a drop that falls off would end the run at the usual 1 m/s. `jet_032` sets that guard too, with the Courant number that goes with it, and `fall_4mm` the form of the wall velocity the map accepts. The table names all of these.
- **Words** are those of the proposal: passes; passes, was failing; fails, known; fails, known and worse; fails, new; cannot be told; stopped; missing; refused. A run beside another process on the card, or on another card type, never passes.
- **Accepted record:** `accepted.json` in this folder: the first quick run of 2026-12-20 (`first_run/quick1`, program `152f13d`), put in place by the planner as reviewer of that run. The torque of `mixed_2mm` is judged against it; without the file that figure "cannot be told" and the command ends with 1. After a run without a new failure `OUT/accepted_candidate.json` holds what the next record would contain. Only the reviewer of a merge puts it in place.
- **A limit or a known failure changes** in `cases.json`, with a written reason. The command refuses a known failure whose limit is not the limit of its case.

## Speed and parity

- **Speed:** fluid-particle-steps per second over the step loop, without the time for saving states. It uses the loop time of the record if it is there (`wall_time_s`, added to scene records by R26/A55), else `elapsed_s` less the time stored in the start state. A comparison uses the same one for both programs.
- **Cannot be told** when the two runs of one program differ by more than 2 %, the clock log covers less than four fifths of the loop, the card was shared, or a run is missing.
- **Kept** when both pairs of one judged case gain 5 % or more and no judged case loses more than 2 %. Judged are `splash_4mm`, `mixed_2mm` and `fresh_2mm`. The ratio over the clock ratio stands beside it: both cards run at their power limit.
- **The speed of `ring_2mm` is reported, not judged** (planner decision, R26/A64; `speed_rule.not_judged` in `cases.json`). It reads the wall guard back on every step, so its wall time measures the host too: one program against itself differed by 4.5 and 7.9 % between repeats, the sums of its GPU stages by 1.9 and 1.5 %. The table shows both ratios. A ring run that stops, is missing or shared the card still prevents an answer. If the two programs mark different stages, the ratio of the sums means little.
- **Stages** are those the record has, under their own names. Scene records of today's program have none.
- **Byte for byte:** the records of `ring_2mm` and `splash_4mm` without times, memory, paths and revision, the hash of the last state, and every CSV.
- **One exception,** listed under `parity.sums_in_any_order` in `cases.json`: figures that contain what the wall guard adds. These are its sums in `wall_map_guard.totals[]`, the loads in `scene.body_loads` (`series`, `moving_bodies_moment_about_global_origin_nm`) and the two forces in `scene.history`. They are equal if they agree within 1e-12 of the largest component of the same vector in the same sample (`energy_j` and `moved_m`: of the number itself).
  - The card adds them in no fixed order, so even one program run twice differs in their last digits, by at most 3.9e-15 relative in the order test. A component that nearly cancels carries the rounding of the large terms; therefore the largest one sets the scale.
  - Counts, times, the hash of the last state and every CSV stay exact. `repeat` uses the same rule.
- **Within tolerance:** torque of `splash_4mm` within 5 % ([why](#rounding-drift)) and of `mixed_2mm` within 2 %, put-back share within 0.1 points, and the limits of the cases.

## Rounding drift

`run.py drift` stores the same liquid in another order in memory (cell order, by the tool of the [order test](../../runs/M1-115/order_test/NOTES.md)). The sums then run in another order, and nothing but the rounding differs. The splash goes on from its first saved state (5 ms), the mixed case from 3.0 s. The ring is left out because its runs save no state. It is one draw per case, without a spread.

- **First run:** the splash read a torque of 0.1413 instead of 0.1447 N m, 2.35 % apart and **outside the 2 %**. Its put-back share (0.0819 and 0.0843 %) and the torque of `mixed_2mm` (0.11936 N m both times) lie inside.
- **Set again on 2026-12-20: torque 5 %, put-back share 0.1 points as before.** Eight more runs, each from the particles in a random order, make ten values with the two above. The torque reads 0.1413 to 0.1447 N m, s = 1.18 %, and 3 x sqrt(2) x s = 5.00 %. The values form two groups, 0.1413-0.1414 (five runs) and 0.1445-0.1447 (five runs), with nothing between; why is not known. seen: [NOTES.md](../../runs/M1-118/drift_draws/NOTES.md).

```sh
# host check, eight start states, one lease of 1 GB (estimate 60 min, ended by force after 100), judging after the lease
bash validation/metrics/small_set/queue_drift_draws.sh /work/particlesimulation-data/validation/runs/M1-118/drift_draws
```

**The rule, fixed by the planner on 2026-12-20 before any of the eight runs:**

- s is the sample standard deviation of the ten values: for the torque relative to their mean, for the put-back share in points.
- Tolerance = 3 x sqrt(2) x s, because a comparison is the difference of two such runs. Rounded up to the next 0.5 % or 0.05 points, and never below the 2 % and 0.1 points in force before.
- Above 10 % the torque cannot serve as a parity figure. The script then says so and proposes no number.
- The script only prints. The planner enters the numbers in `cases.json` (`parity.tolerance`, with `tolerance_source`).

**What a wider tolerance can no longer see:** any change of the splash torque smaller than itself. A new program that shifts the torque by 4 % counts as inside. What then still watches for such a shift: the drag of the ring against the exact solution, the torque of `mixed_2mm` within 2 %, the limits of the cases, and the byte-for-byte comparison where a step should change nothing. Ten values give s itself only to about a quarter.

**Why [drift_draws.py](drift_draws.py) stands apart from `run.py`:** there a run beside another process never passes, because its time is judged. Here no time is judged and no case passes, and sharing a card does not change what a run calculates. So these runs may share GPU 2 or 4. One stopped or missing run makes the answer "cannot be told".

## Limits of the method

- **The torque of `mixed_2mm` is a mean of three samples.** The case samples every 200 steps and the saved state fixes that. In the drift run it was the same to five decimals, so 2 % can be judged on three samples as far as one draw shows.
- **The state was written by `601d43c`.** The program of the first run, `152f13d`, went on from it for 400 steps.
- **Other work on the machine** is not excluded, only other processes on the card.

## Tests

```sh
# made-up records and stand-ins for program, nvidia-smi, gq and cargo; no card
python3 validation/metrics/small_set/test_small_set.py
```

The tests that repeat recorded figures (65.34 Pa, 0.0843 %, 0.1447 N m, 0.0049 %, D = 0.9075 of M1-109 and 47.05 Pa of M1-108) read the data folder and are skipped where it is absent. Tank (1.247 %, 0.32 mm/s, M1-096) and Couette (-35.5 %, M1-002) are checked on records in git. So are the drain (0.71879) and one draw of the dam break (peak 2490.6 mb, later pressure 1.8098, impulse 6.0847 mb s), on their histories. The emitter history in git holds every fifth sample and gives 0.025 % and 0.015 % at the planes; the recorded 0.029 % comes out of the whole record, which lies only in the run folder. The jets of M1-092 and M1-087 (force 1.022 and 1.029, clumps 17.71 % and 0) are read whole, and again cut to 0.32 s in the form of the new case. The falling cubes of M1-096 (-0.0002 points, 0.3156 spacings) are read without their wall particles; that test takes 3 to 6 min and runs only with `SMALL_SET_SLOW=1`. **Tested on made-up data only:** the limits of `blob_flight`, `two_rollers`, `film_roll` and `film_thin`, the guard at the box, and liquid behind the plate.
