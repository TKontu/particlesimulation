# Fused fluid-rates and multi-body wall-map passes: rules of its check on a card

LLM-built (R26/A82), not expert-reviewed. Written and committed before any run on a card. Item: [M1-115](../../../../backlog/items/M1-115.md) (Tier-1 Step 1 of post-`shift_f32` speed roadmap toward `<= 1.15 GPU-h/s`, decisions [0032](../../../../docs/decisions/0032-small-cases-and-speed-first.md) and [0033](../../../../docs/decisions/0033-cost-of-a-trusted-second.md)).

The question: with `wcsph.fused_rates_maps`, does the solver preserve **bit-exact** particle states (`x, y, z, vx, vy, vz, rho`) and wall-load / guard-sum parity within `1e-12`, meet the `ptxas -v` register/stack target (`0 B` stack frame, `<= 64` registers on `sm_86`), and run at least `1.10x` faster on `mixed_2mm` with no loss above `2 %` on `fresh_2mm` and `splash_4mm`?

## What is compared

One program, built once from the head to check. On both sides:

- the locked scheme (`validation/runs/M1-035/SCHEME.json`);
- `wcsph.wall_map_reach_test: true`;
- `wcsph.shift_single_precision: true`;
- `--reorder-every 1000` on `mixed_2mm`, `fresh_2mm` and `splash_4mm` (omitted on `rest_4mm` and `ring_2mm`, which have no particle pool).

**A:** `wcsph.fused_rates_maps: false`. **B:** `wcsph.fused_rates_maps: true`.

Because `fused_rates_maps` leaves particle states bit-identical, `saved_state.rs` normalizes it to `false` in `case_hash`, so both A and B resume `mixed_2mm` from the same `state_shift.bin` (copied from `base_2mm_3s.bin` with `shift_single_precision: true` in its header).

## Order, leases, and what stops it

| step | lease | estimate |
| --- | --- | --- |
| release build, GPU test build, and `ptxas -v --gpu-name=sm_86` check | `cpu:4` | 25 min |
| case files, start state, every case read by the program | none | 3 min |
| all GPU tests, `--no-fail-fast` | `gpu.a2000:1GB cpu:8` | 90 min |
| timed A-B-A-B and exact-parity runs | one whole `gpu.a2000`, `cpu:2`, nothing else on it | 45 min |
| judge | none | 2 min |

- **The `ptxas` target and GPU tests come first; the timed lease starts only if both pass.**
- **The speed of `mixed_2mm` is the first thing in the timed lease.** If both pairs are told and both are below `1.10`, the option is rejected and the remaining runs are skipped.

## The runs

| case | runs | for |
| --- | --- | --- |
| `mixed_2mm` | A1 B1 A2 B2 | gain (`>= 1.10x` in both pairs); bit-exact state and `<= 1e-12` loads/guard parity |
| `fresh_2mm`, `splash_4mm` | A1 B1 A2 B2 each | no loss (mean `>= 0.98x`); bit-exact state and `<= 1e-12` loads/guard parity |
| `rest_4mm`, `ring_2mm` | A, B each | bit-exact state and `<= 1e-12` loads/guard parity |

## The words

**Kept**, if all of this holds:

1. `ptxas -v --gpu-name=sm_86` confirms `0` bytes stack frame and `<= 64` registers for `ps_wcsph_rates_f32_fast`.
2. Every GPU test passed, and all 4 `gpu_fused_rates_maps_*` tests ran.
3. Every particle state is bit-exact (`final_state_fnv1a64` identical A vs B on every case that records it, and `same_run` finds no differences apart from `fused_rates_maps`, `case_fnv1a64`, and sums-in-any-order within `1e-12`).
4. `mixed_2mm`: `B1/A1` and `B2/A2` are both at least **1.10**.
5. `fresh_2mm` and `splash_4mm`: the mean of the two pairs is at least `speed_rule.loss_on_any_case` (`0.98`).

**Rejected**, if any of (1)–(5) is broken by valid runs (or a solver guard stops B while A completes).

**Cannot be told**, if nothing is broken but an answer is missing, timed out, shared its card, had noise above `noise_limit`, had one pair of `mixed_2mm` on each side of `1.10`, or recorded cases of A and B differed in anything apart from `fused_rates_maps`.

**No word at all** (exit 70): driver/card/CUDA error, crash, unreadable record, `saved_states.errors`, or judge error.

| exit | meaning |
| ---: | --- |
| 0, 1, 3 | kept, rejected, cannot be told |
| 2 | wrong call, or OUT exists |
| 4 | wrong checkout, program, case or state |
| 7 | no lease, or wrong card |
| 70 | fault: no word |

## Repeat

```bash
bash validation/runs/M1-115/fused_rates_maps/run_fusion_check.sh --dry-run /tmp/fused_rates_maps
python3 validation/runs/M1-115/fused_rates_maps/test_fusion_check.py
```
