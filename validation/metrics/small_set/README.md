# The small set: commands

LLM-built (R26/A57, item M1-118), not expert-reviewed. **Nothing here has run on a GPU yet.** Built so far: build step 1 of [PROPOSAL.md](PROPOSAL.md), that is the quick subset, the speed comparison and the rounding drift. What each case is and where its limit comes from: [CASES.md](CASES.md). Cases, limits and known failures as data: [cases.json](cases.json).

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
- Answers are in `OUT/table.md` and `OUT/result.json`, pictures of the oil in `OUT/CASE/slices.png` (not for the ring, which saves no state).
- `run.py full` is refused until the later build steps add its cases.

**For an M1-115 step run both:** `quick` on the new program for the limits, `speed` for the gain and the parity. The speed mode saves no states during a run, so it cannot judge the pressure scatter.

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
| `fresh_2mm` | speed only, in speed mode | accuracy |

- **No second definition.** The figures come from the scripts of M1-108, M1-109 and the order test. [judges.py](judges.py) only puts the output of the release program into the form they read.
- **Own options.** `ring_2mm` differs from the locked scheme in three options; the table names them.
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

The tests that repeat recorded figures (65.34 Pa, 0.0843 %, 0.1447 N m, 0.0049 %, D = 0.9075 of M1-109 and 47.05 Pa of M1-108) read the data folder and are skipped where it is absent.
