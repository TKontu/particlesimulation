# M1-060: tables

LLM-built (analyse.py). Old: density rate from the velocity before the step (today). New: from the velocity after the kick. One run per case.

## The nine checks

| check | limit | L, old | L, new | LDSNF, old | LDSNF, new |
| --- | --- | --- | --- | --- | --- |
| still water: pressure error | 0.02 | 0.00756 | 0.00756 | 0.00804 | 0.00804 |
| still water: fastest particle, m/s | 0.0099 | 0.00856 | 0.00865 | 0.00677 | 0.00677 |
| still water: particles lost | 0 | 0 | 0 | 0 | 0 |
| Couette: profile error | 0.03 | 0.00228 | 0.00229 | 0.00225 | 0.00225 |
| Couette: torque error | 0.03 | **0.0461, fail** | **0.0461, fail** | **0.046, fail** | **0.046, fail** |
| Couette: particles lost | 0 | 0 | 0 | 0 | 0 |
| tank 55 mL/s: bookkeeping | 0 | **stopped** | 0 | 0 | 0 |
| tank 160 mL/s: bookkeeping | 0 | **stopped** | **stopped** | **stopped** | **stopped** |
| tank 160 mL/s: floods | flooding | **stopped** | **stopped** | **stopped** | **stopped** |
| **answer** | | not kept | not kept | not kept | not kept |
| 55 mL/s verdict, for information | | stopped | not_steady | steady | steady |

## Is the update order the cause of the stop?

| set, tank | old order: first too-fast particle at step | new order | answer | place with the new order |
| --- | --- | --- | --- | --- |
| L/tank_q55 | 931 | no stop | yes | - |
| L/tank_flood | 561 | 2287 | yes for that stop, another one follows | 54.0 mm below the emitter, 36.0 mm above the floor, layer 20, 1.500 m/s (free fall 1.515), sideways 0.018, 1000 kg/m3, +0.03 kPa, 0 wall neighbours |
| LDSNF/tank_q55 | no stop | no stop | the old order does not stop | - |
| LDSNF/tank_flood | 2177 | 2178 | yes for that stop, another one follows | 51.2 mm below the emitter, 38.8 mm above the floor, layer 18, 1.500 m/s (free fall 1.496), sideways 0.000, 983 kg/m3, -3.90 kPa, 0 wall neighbours |

**LDSNF at 160 mL/s: the rule's answer misleads.** It only asks for a later step and a place outside the first layers, and one step later counts. M1-054 found the old-order stop at the same place (51.2 mm below the emitter, straight down at 1.500 m/s).
So it is the same free-fall stop in both orders, and the update order is not its cause.

## Option off

- Against the M1-054 records (8 full runs): 8 of 8 the same in every field but time, memory, revision and the new field; 8233 fields compared.
- Against the binary from before the change (short runs: FP32, and moving walls in both precisions): 12 of 12 the same, 8212 fields; 0 of them stop at the same step.

## Cost, short runs in turns on a shared card

Median (min-max) of 3.

| run | old, ms per step | new, ms per step | new / old | rates stage, old | rates stage, new | peak memory old / new, MB |
| --- | --- | --- | --- | --- | --- | --- |
| hydrostatic | 11.7 (11.7-11.7) | 16.6 (16.6-16.7) | 1.43 | 6.52 (6.52-6.55) | 11.5 (11.5-11.5) | 35.7 / 35.7 |
| tank_flood | 8.32 (8.31-8.34) | 10.8 (10.8-10.8) | 1.30 | 4.11 (4.1-4.12) | 6.58 (6.57-6.59) | 102.8 / 102.8 |

## Dam break, LD, 3 draws, 1.2 s

Not run.
