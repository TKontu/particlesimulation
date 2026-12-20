# The small set: commands

LLM-built (R26/A57 to R26/A62, item M1-118), not expert-reviewed. Every case of [PROPOSAL.md](PROPOSAL.md) is built: step 1 (quick subset, speed comparison, rounding drift), the [cases from files](#cases-from-files), the two [film cases](#thin-film-on-a-turning-wall), the three [known failures](#known-failures-first-impact-drain-inflow), and the [steady jet and the falling cubes](#steady-jet-and-falling-cubes). **Nothing here has run on a GPU yet.** What each case is and where its limit comes from: [CASES.md](CASES.md). Cases, limits and known failures as data: [cases.json](cases.json).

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
| `blob_flight` | centre against the parabola, each particle against its place | `frames/frame_t*.csv`: x and y of the **first of ten layers** |
| `two_rollers` | torque of each body over 0.1-0.3 s, sum over the bodies | `scene.body_loads`: `series`, `sum_check` |

**Failures of the first run.** None is entered as known beforehand.

- `couette_050` is **expected to fail** its torque limit, and `tank_h40` may miss its speed limit (CASES.md). Both have no value with the locked scheme yet, so the first run says "fails, new" and ends with 1.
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
- **Both may fail, and neither is entered as known.** `film_thin` is likely to. The planner enters a miss after the first run, as described [above](#cases-from-files).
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
- **Only `drain_n10` `cd` is entered as known** (0.71879, scatter 0.00252 from one run in double precision). The locked scheme has never run in `dam_5mm`: the planner enters its misses after the first run. An error on the other side of the limit of `drain_n10` also reads "fails, known", as long as it is not larger.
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
- **Neither is entered as known.** The locked scheme has run in neither. `fall_4mm` passed with a reset every 35 steps at full strength; the locked scheme resets every 100 steps at 0.02, so a miss is possible.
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

## First run

Once, by the coordinator. First copy the 3.0 s state to its place:

```sh
install -D -m 444 /work/particlesimulation/.agent-runs/R26/M1-035-out/base_2mm.state_0000439999.bin /work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin && echo 'd003dc9194e174e4f708683b40df479da46f65c2f9f020ffdba92bf3918b789a  /work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin' | sha256sum -c
```

Then start the launcher. It takes its own leases, so do not wrap it in `gq`; `--dry-run` in front of the folder prints what it would do.

```sh
bash /work/particlesimulation/validation/metrics/small_set/queue_first_run.sh /work/particlesimulation-data/validation/runs/M1-118/first_run
```

| part | on the card | answers |
| --- | ---: | --- |
| quick subset, twice | 11.8 min | the first values; whether two runs of one program are the same byte for byte |
| rounding drift | 4.3 min | whether the tolerances of the parity check are wider than rounding alone |
| speed, one program against itself | 26.8 min | whether the measurement gives 1 within 2 % |
| **together** | **43 min** | one lease of 60 min, ended by force after 75 min |

Times are estimates: the recorded times of CASES.md plus 10 s start-up per run. Before the lease the launcher builds the program and runs `wall_read` (146 s on 2026-12-19).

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
| `blob_flight` | flight of the first layer | the other nine layers, motion along the slab |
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
- **Accepted record:** `accepted.json` in this folder. **It does not exist yet**, so the torque of `mixed_2mm` "cannot be told" in the first run, and the command says so and ends with 1. After a run without a new failure `OUT/accepted_candidate.json` holds what it would contain. Only the reviewer of a merge puts it in place.
- **A limit or a known failure changes** in `cases.json`, with a written reason. The command refuses a known failure whose limit is not the limit of its case.

## Speed and parity

- **Speed:** fluid-particle-steps per second over the step loop, without the time for saving states. It uses the loop time of the record if it is there (`wall_time_s`, added to scene records by R26/A55), else `elapsed_s` less the time stored in the start state. A comparison uses the same one for both programs.
- **Cannot be told** when the two runs of one program differ by more than 2 %, the clock log covers less than four fifths of the loop, the card was shared, or a run is missing.
- **Kept** when both pairs of one case gain 5 % or more and no case loses more than 2 %. The ratio over the clock ratio stands beside it: both cards run at their power limit.
- **Stages** are those the record has, under their own names. Scene records of today's program have none.
- **Byte for byte:** the records of `ring_2mm` and `splash_4mm` without times, memory, paths and revision, the hash of the last state, and every CSV.
- **Within tolerance:** torque of `splash_4mm` and `mixed_2mm` within 2 %, put-back share within 0.1 points, and the limits of the cases.

**Rounding drift.** The same liquid is stored in another order in memory (cell order, by the tool of the [order test](../../runs/M1-115/order_test/NOTES.md)). The sums then run in another order, and nothing but the rounding differs. The splash goes on from its first saved state (5 ms), the mixed case from 3.0 s. If a drift lies outside its tolerance, that tolerance is set again, with the reason, before the first comparison. It is one draw per case, without a spread, and the ring is left out because its runs save no state.

## Limits of the method

- **The torque of `mixed_2mm` is a mean of three samples.** The case samples every 200 steps and the saved state fixes that. The drift run shows whether 2 % can be judged on three samples.
- **The state was written by `601d43c`.** The program of `e40a077` read it and checked it, and stopped only for want of a card. No step from it has been taken by a newer program.
- **Other work on the machine** is not excluded, only other processes on the card.

## Tests

```sh
# made-up records and stand-ins for program, nvidia-smi, gq and cargo; no card
python3 validation/metrics/small_set/test_small_set.py
```

The tests that repeat recorded figures (65.34 Pa, 0.0843 %, 0.1447 N m, 0.0049 %, D = 0.9075 of M1-109 and 47.05 Pa of M1-108) read the data folder and are skipped where it is absent. Tank (1.247 %, 0.32 mm/s, M1-096) and Couette (-35.5 %, M1-002) are checked on records in git. So are the drain (0.71879) and one draw of the dam break (peak 2490.6 mb, later pressure 1.8098, impulse 6.0847 mb s), on their histories. The emitter history in git holds every fifth sample and gives 0.025 % and 0.015 % at the planes; the recorded 0.029 % comes out of the whole record, which lies only in the run folder. The jets of M1-092 and M1-087 (force 1.022 and 1.029, clumps 17.71 % and 0) are read whole, and again cut to 0.32 s in the form of the new case. The falling cubes of M1-096 (-0.0002 points, 0.3156 spacings) are read without their wall particles; that test takes 3 to 6 min and runs only with `SMALL_SET_SLOW=1`. **Tested on made-up data only:** the limits of `blob_flight`, `two_rollers`, `film_roll` and `film_thin`, the guard at the box, and liquid behind the plate.
