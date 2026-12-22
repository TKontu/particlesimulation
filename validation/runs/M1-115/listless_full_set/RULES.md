# Official Decision 0033 §2 2000-Step `mixed_2mm` & Full Small-Set Verification of `listless_float4`

LLM-built (R26/A91), not expert-reviewed. Written and committed **before** any GPU run.
Items: [M1-115](../../../../backlog/items/M1-115.md), [M1-118](../../../../backlog/items/M1-118.md).
Decisions: [decision 0032](../../../../docs/decisions/0032-small-cases-and-speed-first.md), [decision 0033](../../../../docs/decisions/0033-cost-of-a-trusted-second.md) §2–§3.

**Nothing has been measured on a card yet for this run.**

## Question

With zero solver edits under `crates/` or `kernels/`, does the full M1-115 speed stack on top of the locked scheme (`validation/runs/M1-035/SCHEME.json`) — `reorder_every=1000`, `wall_map_reach_test`, `wall_map_half` (if accepted alongside `listless_float4`), `shift_single_precision`, and `listless_float4` — satisfy **Decision 0033 §2–§3** on one dedicated RTX A2000 12 GB?

1. **Official Decision 0033 §2 speed measure (`mixed_2mm`, 2000 steps):**
   - Resumed from `base_2mm_3s.bin` (SHA-256 `d003dc9194e174e4f708683b40df479da46f65c2f9f020ffdba92bf3918b789a`, header rewritten with active `STATE_OPTIONS` only, identical liquid bits) to `--end-time 3.0136` (`~13.6 ms` simulated time, `~2000` steps) with `--save-every 1` and `reorder_every = 1000` (sorting included).
   - **Two repeats (`R1`, `R2`)** on one dedicated RTX A2000 12 GB (`gpu.a2000`, never paused GPU 3, never RTX 3090), nothing else on the card (`alone == true`), clock logged with `>= 80%` coverage (`clock.enough == true`).
   - Repeat consistency: `|psps_R2 / psps_R1 - 1| <= 0.02` (`2%`).
   - Speed target: mean `GPU-h/s = (loop_s / 3600) / sim_s <= 1.15 GPU-h/s` (Decision 0033 §3).
   - Parity & integrity on both repeats:
     - `torque_nm` within `±2%` of locked accepted `0.11936 N m` (`[0.11697, 0.12175] N m`).
     - `runaways <= 1`, `ledger_closes == true`, `program_checks == true`.
     - `performance.neighbour_lists.layout == "listless_float4"` and `entries == 0`.
2. **Full small set (`run.py full`):**
   - Run `validation/metrics/small_set/run.py full --with reorder_every=1000 wall_map_reach_test wall_map_half shift_single_precision listless_float4` (each option enabled where `where_options_go` accepts it; any refusal documented verbatim) plus the host `wall_read` test (`--wall-read`).
   - Judged against `validation/metrics/small_set/cases.json` (with `blob_flight` `worst_place_off_spacings = 1.68456402` recorded as a known failure from PR #330, no limit loosened) and frozen `validation/metrics/small_set/accepted.json`.
   - **Equal accuracy (Decision 0033 §2):**
     - `0` checks with word `fails, new`.
     - `0` checks with word `fails, known and worse`.
     - `0` cases with status `refused` or `missing`.
     - `0` cases with status `stopped` that complete under the locked scheme (note: `film_roll` and `film_thin` stop early under the locked scheme at `t ~ 0.43 s` and `t ~ 0.79 s` per Decision 0033 §1 / `film_cases_first_run`; for those two cases, record stop times and verify they do not stop earlier than the locked baseline).
     - Single-draw `dam_5mm` checks that land inside their band report `cannot be told` (`draws_to_pass = 3`); that is expected and is not counted as an accuracy failure.

## Hardware & Lease Plan

- Host `wall_read` test: `gq run -c cpu:4 -e 10m` (no GPU).
- GPU runs (`mixed_2mm` 2000-step x2 + `run.py full`): one dedicated RTX A2000 12 GB via `gq run -c gpu.a2000 -c cpu:2 -e 75m` (never paused GPU 3, never RTX 3090).
- Raw outputs > 100 kB stay outside git in `/work/particlesimulation-data/validation/runs/M1-115/listless_full_set/run1` with SHA-256 digests recorded in `result.json`.

## Verdicts

- **`pass_decision_0033` (exit 0):** Official 2000-step `mixed_2mm` x2 repeats are valid (alone, clock `>= 80%`, repeats within `2%`), mean `GPU-h/s <= 1.15`, `mixed_2mm` torque/runaways/ledger/listless checks pass, AND `run.py full` satisfies equal accuracy (0 `fails, new`, 0 `fails, known and worse`, 0 new early stops / refusals / missing runs).
- **`fail_speed` (exit 1):** Official 2000-step `mixed_2mm` x2 repeats are valid and accurate, but mean `GPU-h/s > 1.15`.
- **`fail_accuracy` (exit 1):** Any `mixed_2mm` 2000-step parity/integrity check fails, or `run.py full` has any `fails, new`, `fails, known and worse`, or new early stop.
- **`cannot_be_told` (exit 3):** Incomplete run, repeat noise `> 2%`, shared card, clock coverage `< 80%`, or runtime/judge fault.
