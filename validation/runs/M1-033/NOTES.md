# M1-033: sharp-edged slot drain, results

LLM-built (R25/A16 executor), not expert-reviewed. Rules: [RULES.md](RULES.md), committed at ac00ce1 before any full run.

## Answer

**Not yet.** At 5, 10 and 20 particles across the slot the solver discharges too much: Cd is 0.75, 0.72 and 0.69, against 0.60 to 0.63.
It stays constant as the head falls, and it comes down with resolution. No level passes. 40 across was not run (about 13.5 h, limit 12 h).

The creeping drain of M1-011 (Cd about 0.10) is gone with the opt-in scheme.

| across | Cd, head 10 a to 6 a | per head band, high to low head | spread | in 0.60-0.63 | constant | result |
| --- | --- | --- | --- | --- | --- | --- |
| 5 | 0.754 | 0.747, 0.750, 0.756, 0.760 | 1.7 % | no | yes | fail |
| 10 | 0.719 | 0.714, 0.719, 0.720, 0.721 | 1.0 % | no | yes | fail |
| 10, FP64 | 0.716 | 0.711, 0.714, 0.717, 0.721 | 1.4 % | no | yes | fail |
| 20 | 0.690 | 0.686, 0.689, 0.690, 0.693 | 0.9 % | no | yes | fail |
| 40 | not run | | | | | |

![Cd against particles across and against head](cd.png)

Basis: one run per row, quasi-2-D slot in a tank 5 slot widths wide, water, Re = 4.4e4 to 3.4e4 (slot width, real viscosity), theory 0.616.
Each run crossed the whole head band and took every step, with a ledger residual of 0 particles at every step and no lost particle.
seen: [summary.json](summary.json), [histories/](histories/), [cases/](cases/).

## Emitter check: passed

| | 20 mm above the floor | at the floor | sink |
| --- | --- | --- | --- |
| 10 across | +0.03 % | +0.03 % | +0.01 % |
| 20 across | -0.01 % | -0.02 % | -0.02 % |

Error of the mass flow against the prescribed flow over 1 s (limit 1 %). No solver code was needed. The two upper planes use the emitted
count and the particles above the plane; the sink counts particles itself.

## Where the excess comes from

Outside the rules, from `jet.py` (written after the first Cd values), 12 to 20 mm below the edge, three frames per run ([jet.json](jet.json)):

| across | jet width / slot width (theory about 0.62) | speed / free-fall speed |
| --- | --- | --- |
| 5 | 0.75-0.89 (two particle layers, coarse) | 0.87-0.92 |
| 10 | 0.73-0.74 | 0.95-0.96 |
| 20 | 0.68-0.69 | 0.98 |

The jet contracts too little. Its speed is slightly low, which by itself would lower Cd.

Most likely cause (LLM-built, not tested): the edge is not sharp for the liquid. A wall acts over the kernel radius of 3 spacings, which is 0.6, 0.3
and 0.15 slot widths here, and a rounded edge is known to contract the jet less. A second candidate fits too: the numerical viscosity
estimated in RULES.md gives an effective Reynolds number of only 40 to 600, and real orifices at such Reynolds numbers also discharge more than
0.61. These runs cannot separate the two.

The excess over 0.616 is 0.138, 0.103 and 0.074, so it falls by about a quarter per halving of the spacing. If that held, 40 across would give
about 0.67 and still fail. This is an extrapolation, not a result.

**Proposed next test:** 20 across once more with the real viscosity raised so that Re is 600, the size of the estimated numerical viscosity. If
numerical viscosity causes the excess of 0.074, adding as much again should raise Cd by several hundredths. A rise below 0.01 rules it out and
leaves the edge. A clear rise keeps it possible but does not prove it. About 1.8 h. Head-driven drains stay out of housings until a level passes.

## 40 across: what it needs

960 000 liquid and 65 520 wall particles, 98 560 steps. Memory is no obstacle (about 1.3 GB, by the 1.3 kB per particle of the smoke run).
20 across ran at 2.1e6 particle-steps/s on the shared A2000, which predicts 13.5 h. It would fit in 12 h at 2.4e6 or more, which an unshared device
may give; that was not measured. The speeds here are not clean measurements.

## Defect found: the sink missed particles

The first attempt (ac00ce1) gave no Cd: both emitter runs and the drains at 5 and 10 across stopped on the speed guard. A few particles had passed the sink plane unseen
and fell on (one was 0.21 m below it). The drain test takes `x - dt u` as the start of the step, but particle shifting moves particles as well, here by
up to more than one step's fall.

Fixed in `pool.rs` for the slot tank only: its sink looks back 50 steps instead of 1. Two GPU tests failed before (3 and 9 particles lost) and pass now.

**Open:** outlets of the box tank still use the 1-step test and can miss particles when particle shifting is on. No bundled drain case uses shifting. This needs
its own item. The collector stores the real start position and is not affected, by reading the code.

## Code and connections

- `tank_drain.slot` (optional, absent by default), read by the CLI `run` path through `tank_drain::run`. It holds the floor thickness; slot and sink come from the existing outlet.
- Drained slots are parked one per grid cell. The default parking puts all of them in one cell column, which is fine for a few thousand but not for
  half a million.
- `cases/tank_drain` q55 and flood, 1.6 s, before (2eeca5e) and after (dc81207): records and frames identical apart from revision, clock, speed and memory.
  seen: [before_after.json](before_after.json).

## Departures and incidents

1. The sink fix came after the rules were committed. Cases, fit and limits are unchanged; all results are from dc81207.
2. `analyse.py` changed twice after the first values: plain booleans so the JSON can be written, and the dashed line in the plot moved from 0.611 to the 0.616 of RULES.md. Neither touches a number.
3. The order was 10 across emitter, 5, 10, 20 across emitter, 10 in FP64, 20.
4. One offline build ran without a lease because the broker dropped the connection. A queued GPU lease expired unnoticed and cost about an hour. No GPU work ran without a lease.

## Limits

- A slot, not a round or square hole; one run per level; one tank width.
- The theory value and the remarks on rounded edges and low Reynolds numbers are from general knowledge, not checked against a source in this item.
- The tank-width and falling-column corrections (about 1.5 % together) are derived here and tested only on synthetic data.

## Reproduce

```sh
python3 validation/runs/M1-033/make_cases.py --check
python3 validation/runs/M1-033/analyse.py --self-test
# under a gq lease on an RTX A2000:
validation/runs/M1-033/run.sh target/release/particlesimulation RAW_DIR emitter_n10 emitter_n20 drain_n05 drain_n10 drain_n10_f64 drain_n20
python3 validation/runs/M1-033/analyse.py RAW_DIR
```
