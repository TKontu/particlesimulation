# Does lost memory order slow the M1-035 runs? A paired test (M1-115)

LLM-built (R26/A53 executor; result by the R26 planner), not expert-reviewed. The tool, its tests and the rules were written before the run.

## Result (2026-12-19): memory order

**The same oil runs 2.87 times as fast when neighbours lie near each other in memory.** Both pairs meet the rule; no check failed. Figures: [result.json](result.json).

| pair | r, steps per second | c, clock | r/c |
| --- | ---: | ---: | ---: |
| B1/A1 | 2.866 | 1.206 | 2.376 |
| B2/A2 | 2.869 | 1.219 | 2.353 |

- **Speed:** 3.54 steps/s in the saved order, 10.14 in cell order. With 342 839 active particles that is 1.21 and 3.48 million particle-steps per second. The exit target of [decision 0032](../../../../docs/decisions/0032-small-cases-and-speed-first.md) is 2.8 million **with sorting included**; here the sort was done once, on the host, outside the time.
- **Clock:** the card ran at 1 074 MHz (A) and about 1 300 MHz (B) at the same power, about 58 to 60 W. So r/c, 2.35 to 2.38, is the least the order gives.
- **Repeats** agree within 0.1 %, and the two runs of each order end bit for bit alike. A and B end in different states, as expected from rounding.
- **Conditions:** one RTX A2000 (GPU 4), one lease, 2026-12-19 20:22Z to 20:49Z, program `601d43c`. Other projects used the machine's processors meanwhile; nothing else was on the card.
- **Bound:** the [bounds study](../step_bounds/NOTES.md) allowed 2.97 times.

![The same oil at 3.0 s, coloured by place in memory](slices_memory_order.png)

Raw output: data folder, `validation/runs/M1-115/order_test/run`. SHA-256 of the records: A1 `c23f0f7d...`, B1 `62a2cb32...`, A2 `9d004ad7...`, B2 `dd6cd6df...`. The copied start states of the legs were left out: their SHA-256 stand in `result.json`.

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

**Scenes without circulation** (added 2026-12-20, R26/A80, read at `baabfdc`): the solver makes a particle pool only with `circulation` (`scene.rs:633`), and the state holds ids, counters, ledger, free stack, schedules and excluded oil only with a pool (`saved_state.rs:285`). Such a state ends after `last_umax`: no empty slots, and no array names the particles. The tool reads from the case in the state which of the two layouts it is, and moves the other per-slot arrays of the table.

- **A particle is then known by its place alone** (`cell_order.rs:46` refuses to reorder during such a run for this reason). That matters to whoever follows a place through several states, not to the solver: no step reads the place except in `first_over`, which is renumbered. A shuffle before the start is therefore safe, but a place in the shuffled run is another particle than the same place in the first run.
- **Only `--shuffle` and `--identity`.** Cell order is refused, because without parked slots nothing in the state proves the grid.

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
# Needs the 3.0 s state and the first state of rest_edges_4mm_without of M1-118 central_set; about 25 s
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

Sorting during a run. The test covers one case, one spacing, one moment and one card.
