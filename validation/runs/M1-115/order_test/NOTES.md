# Does lost memory order slow the M1-035 runs? A paired test (M1-115)

LLM-built (R26/A53 executor), not expert-reviewed. **Nothing has run on a GPU yet**: this is the tool, its host tests and the rules, written before any run.

## What it tests

A step of `base_2mm` takes about three times longer at 3 s than at the start. The likely cause is that particles that are neighbours in the bath no longer lie near each other in memory, but that rests on a correlation ([STEP34_PREP.md](../../M1-035/STEP34_PREP.md#why-the-runs-slow-down)). The test runs the same program from the same liquid in two memory orders, so that the order is the only difference:

- **A, saved order:** the 3.0 s state of `base_2mm` as the run left it.
- **B, cell order:** the same particles, stored in the order in which the solver's own neighbour search visits them.

Four legs in turn, A1 B1 A2 B2, 2000 steps each (0.0136 s of simulated time), on one RTX A2000 in one `gq` lease.

## Rules, fixed before any run

The pairs are B1/A1 and B2/A2. For each pair:

- **r** = B/A in steps per second, of the steps alone
- **c** = mean clock of B / mean clock of A, over the samples between the first and the last step

| word | rule |
| --- | --- |
| memory order | r at least 1.5 and r/c at least 1.5, in both pairs |
| not memory order | r at most 1.1 and r/c at most 1.1, in both pairs |
| cannot be told | anything else, also when a leg is missing, fails a check or has no usable clock samples |

**2026-12-19: the planner changed the clock rule, before any run.** The old rule asked for mean clocks within 5 % in each pair for "memory order", and nothing about the clock for "not memory order". Reason: both cards run at their power limit, so a better order may move the clock itself, and the old rule would then have hidden a real effect. A higher clock explains a speed-up of at most c, so dividing by c takes away the most the clock could explain.

- **Checks of every leg:** 2000 steps from the state; not stopped by the solver; scene and circulation checks passed; ledger closed on every step; particle ids unique; program `601d43c`; one card; clock logged in at least 80 % of the seconds. All four legs must run on the same card, A1 and A2 from one state and B1 and B2 from one other state.
- **Time of the steps:** `scene.performance.elapsed_s` of the record, less the run time stored in the state the leg started from. The program starts this clock after it has built the wall maps and put the state on the card, and stops it before the final checks and the record (`scene.rs:779`, `845`). Restoring the rows of the record falls inside it and is the same work in every leg.
- **Clock:** `nvidia-smi` once a second. A sample without a positive clock is not used.
- `result.json` gives r, c and r/c of each pair. When r alone meets a limit and r/c does not, the reason says so.

## How to run it

Planner only, once. It takes its own lease, so do not wrap it in `gq`.

```bash
# Print the commands; runs and writes nothing
bash /work/particlesimulation/validation/runs/M1-115/order_test/run_order_test.sh --dry-run
# The test
bash /work/particlesimulation/validation/runs/M1-115/order_test/run_order_test.sh
```

- **Output:** `/work/particlesimulation/.agent-runs/R26/M1-115-order-test/run`, with the word in `result.json`. The folder must not exist yet; after a failed try, move it away or give another folder as the argument.
- **Time on the card:** about 26 min if B is three times as fast, about 39 min if it is no faster. Basis: 0.287 s per step of `base_2mm` between 3.15 and 3.20 s (its two newest saved states on 2026-12-19, one run, GPU 4) and 10 s of start-up per leg (9 s from lease to start for that run).
- **Card:** GPU 2 or 4 only. A run without a lease is refused; `gq` starts the command without one when its broker cannot be reached.
- It stops at the first error, and a leg is ended after 30 min. Stopping the script ends the program, the clock log and the lease.

## What the reordered state changes

`reorder_state.py` moves particles between slots (places in memory). Arrays in the file that are indexed by slot or hold a slot number, read at `a0335d2`; `saved_state.rs`, `pool.rs`, `wcsph.rs` and all kernels are unchanged since `601d43c`:

| array | content | where | what the tool does |
| --- | --- | --- | --- |
| x, y, z, vx, vy, vz, rho | one value per slot | `wcsph.rs:2464`, `saved_state.rs:269` | moved |
| removed | one flag per slot | `wcsph.rs:2464`, `saved_state.rs:270` | moved |
| ids | particle id per slot | `pool.rs:375`, `665`, `saved_state.rs:278` | moved |
| guard uses (`touched`) | one count per slot, stored with the run's rows after 9 sums per wall group | `wcsph.rs:1919-1923`, `scene.rs:716` | moved; the sums stay |
| free_stack | slot numbers of the empty slots, up to the counter `free_top` | `pool.rs:376`, `saved_state.rs:281`, `pool.cu:53`, `161` | renumbered up to `free_top`; the used-up entries above it are never read and stay |
| first_over[0] | slot number of the first particle over the speed limit, or none | `wcsph.rs:2465`, `saved_state.rs:273`, `wcsph.cu:582` | renumbered; none in this state |

**An empty slot stays where it is.** Its parked position is computed from its slot number (`pool.cu:33-39`), so a moved one could later lie exactly on another. There are 1 103 of 344 068: 1 102 on the free stack, and the one particle taken out for its speed. The free stack therefore comes out unchanged in practice.

Nothing else the state carries depends on the slot number:

- **Return (emitter):** takes slots from the free stack, but position and id come from the place in the layer (`pool.cu:53-58`); its flow follows the ledger's count (`pool.rs:494`).
- **Log of excluded oil:** holds the id (`pool.cu:126`).
- **Gauges and active count:** sums over all slots (`pool.cu:169`, `217`).
- **Collector:** a run with one cannot be saved (`wcsph.rs:2462`).

## Why B is the same liquid

Host tests on the real 3.0 s state (SHA-256 `d003dc91...`):

- Every particle keeps its id, position, velocity, density, flag and guard count. Header, ledger, counters, schedules and rows are unchanged.
- The order followed by its inverse gives the input back byte for byte.
- The solver's search visits the same particles in the same order in A and B, so the first neighbour lists, and with them the first sums, are the same.
- The grid is computed from the case in the state, and checked: all 1 103 parked positions must come out of it.
- The program `601d43c` accepts B up to the point where it needs a card, and refuses a copy with one changed bit.

In B, 94 % of the particles are followed in memory by one of the same cell; in A 15 %.

```bash
# Needs the 3.0 s state; about 11 s
python3 validation/runs/M1-115/order_test/test_reorder_state.py
# Made-up records for all three words, and the launcher with a made-up program, nvidia-smi and gq
python3 validation/runs/M1-115/order_test/test_order_test.py
```

## What it cannot show

- **Whether reordering during a run pays.** B is sorted once, on the host, before the clock starts. A reorder in the solver costs time, and the order is lost again as the oil mixes.
- **That a flow stays the same.** Once particles change cells, sums run in another order in B, and the runs drift apart by rounding. Different counts at the end of A and B are expected; parity is a separate check in M1-115 step 3.
- **The speed-up of the seven runs.** It covers one case, one spacing, one moment and one card.
- **How much of the speed-up is clock.** When B has the higher clock, r/c is a lower bound for what the order gives, not a measurement of it. When B has the lower clock, r/c is above r and may overstate the gain; r itself must then reach 1.5 as well.

## Not exercised

The real program has not taken a step from the reordered state, and the launcher has run only with stand-ins for the program, `nvidia-smi` and `gq`. The analysis has read the fields of one real record (`base_3mm`, 3 to 5 s), with a made-up clock log.
