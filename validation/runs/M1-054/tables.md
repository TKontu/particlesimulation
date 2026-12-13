# M1-054: tables

LLM-built (analyse.py). Limiter on in every set, one run per case. D: density diffusion 0.1; S: shifting 2.0; N: non-negative wall pressure; F: tensile floor 0. A: today's defaults (limiter off), from M1-032 step 1. LD: set C there.

## The nine checks

| set | answer | still water: pressure error | still water: fastest particle, m/s | still water: particles lost | Couette: profile error | Couette: torque error | Couette: particles lost | tank 55 mL/s: bookkeeping | tank 160 mL/s: bookkeeping | tank 160 mL/s: floods |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| limit | | 0.02 | 0.0099 | 0 | 0.03 | 0.03 | 0 | 0 | 0 | flooding |
| A | kept | 0.00558 | 3.26e-05 | 0 | 0.0023 | 0.00519 | 0 | 0 | 0 | flooding |
| L | not kept | 0.00756 | 0.00856 | 0 | 0.00228 | **0.0461, fail** | 0 | **stopped** | **stopped** | **stopped** |
| LD | not kept | 0.00731 | 0.00623 | 0 | 0.0023 | **0.0461, fail** | 0 | **stopped** | **stopped** | **stopped** |
| LS | not kept | 0.00789 | 0.00718 | 0 | 0.00224 | **0.0459, fail** | 0 | **stopped** | **stopped** | **stopped** |
| LN | not kept | 0.00803 | 0.00823 | 0 | 0.00231 | **0.0462, fail** | 0 | **stopped** | **stopped** | **stopped** |
| LF | not kept | 0.00783 | **0.01, fail** | 0 | 0.00235 | **0.0462, fail** | 0 | **stopped** | **stopped** | **stopped** |
| LDS | not kept | 0.00767 | 0.00651 | 0 | 0.00225 | **0.0459, fail** | 0 | **stopped** | **stopped** | **stopped** |
| LDN | not kept | 0.00797 | 0.00779 | 0 | 0.00232 | **0.0462, fail** | 0 | **stopped** | **stopped** | **stopped** |
| LDF | not kept | 0.00767 | 0.00688 | 0 | 0.00237 | **0.0462, fail** | 0 | **stopped** | **stopped** | **stopped** |
| LSN | not kept | 0.00817 | 0.00794 | 0 | 0.00225 | **0.046, fail** | 0 | **stopped** | **stopped** | **stopped** |
| LSF | not kept | 0.00796 | 0.00692 | 0 | 0.00228 | **0.0459, fail** | 0 | 0 | **stopped** | **stopped** |
| LNF | not kept | 0.00803 | 0.00823 | 0 | 0.00229 | **0.0462, fail** | 0 | **stopped** | **stopped** | **stopped** |
| LDSN | not kept | 0.00804 | 0.00677 | 0 | 0.00226 | **0.046, fail** | 0 | **stopped** | **stopped** | **stopped** |
| LDSF | not kept | 0.00779 | 0.00709 | 0 | 0.00229 | **0.0459, fail** | 0 | 0 | **stopped** | **stopped** |
| LDNF | not kept | 0.00797 | 0.00779 | 0 | 0.00231 | **0.0462, fail** | 0 | **stopped** | **stopped** | **stopped** |
| LSNF | not kept | 0.00817 | 0.00794 | 0 | 0.00224 | **0.046, fail** | 0 | 0 | **stopped** | **stopped** |
| LDSNF | not kept | 0.00804 | 0.00677 | 0 | 0.00225 | **0.046, fail** | 0 | 0 | **stopped** | **stopped** |

## Sets that pass, with the option / without it (of 8 each)

| check | density diffusion 0.1 | shifting 2.0 | non-negative wall pressure | tensile floor 0 |
| --- | --- | --- | --- | --- |
| still water: pressure error | 8 / 8 | 8 / 8 | 8 / 8 | 8 / 8 |
| still water: fastest particle, m/s | 8 / 7 | 8 / 7 | 8 / 7 | 7 / 8 |
| still water: particles lost | 8 / 8 | 8 / 8 | 8 / 8 | 8 / 8 |
| Couette: profile error | 8 / 8 | 8 / 8 | 8 / 8 | 8 / 8 |
| Couette: torque error | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Couette: particles lost | 8 / 8 | 8 / 8 | 8 / 8 | 8 / 8 |
| tank 55 mL/s: bookkeeping | 2 / 2 | 4 / 0 | 2 / 2 | 4 / 0 |
| tank 160 mL/s: bookkeeping | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| tank 160 mL/s: floods | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |

## Stopped runs

| set | run | speed, m/s | found at step | first too-fast particle, step |
| --- | --- | --- | --- | --- |
| L | tank_q55 | 1.88 | 950 | 2408, 931 |
| L | tank_flood | 3.58 | 600 | 6007, 561 |
| LD | tank_q55 | 2.02 | 950 | 2414, 931 |
| LD | tank_flood | 3.7 | 600 | 6059, 554 |
| LS | tank_q55 | 1.9 | 950 | 2414, 931 |
| LS | tank_flood | 3.47 | 600 | 6065, 553 |
| LN | tank_q55 | 1.88 | 950 | 2408, 931 |
| LN | tank_flood | 3.58 | 600 | 6007, 561 |
| LF | tank_q55 | 2.03e+04 | 6150 | 2950, 6119 |
| LF | tank_flood | 1.53 | 2100 | 6050, 2051 |
| LDS | tank_q55 | 2.08 | 950 | 2407, 932 |
| LDS | tank_flood | 3.59 | 600 | 6057, 553 |
| LDN | tank_q55 | 2.02 | 950 | 2414, 931 |
| LDN | tank_flood | 3.7 | 600 | 6059, 554 |
| LDF | tank_q55 | 753 | 6050 | 2952, 6024 |
| LDF | tank_flood | 1.5 | 2100 | 6050, 2056 |
| LSN | tank_q55 | 1.9 | 950 | 2414, 931 |
| LSN | tank_flood | 3.47 | 600 | 6059, 553 |
| LSF | tank_flood | 1.51 | 2200 | 6315, 2177 |
| LNF | tank_q55 | 1.61e+04 | 6150 | 72, 6119 |
| LNF | tank_flood | 1.53 | 2100 | 6050, 2051 |
| LDSN | tank_q55 | 2.08 | 950 | 2407, 932 |
| LDSN | tank_flood | 3.59 | 600 | 6057, 553 |
| LDSF | tank_flood | 1.51 | 2200 | 6315, 2177 |
| LDNF | tank_q55 | 2.49e+04 | 6050 | 3004, 6024 |
| LDNF | tank_flood | 1.5 | 2100 | 6050, 2056 |
| LSNF | tank_flood | 1.5 | 2200 | 6323, 2178 |
| LDSNF | tank_flood | 1.51 | 2200 | 6321, 2177 |

## Couette torque in its terms: dissipation

Shares of the analytic torque, in percent. Change: against A.

| set | error | counts | mean pressure | dissipation | viscous | change of the total | from pressure | from dissipation | from viscosity | wall pairs per near particle |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | -0.52 | yes | -0.00 | +4.09 | +95.39 | +0.00 | +0.00 | +0.00 | +0.00 | 17.84 |
| L | -4.61 | yes | -0.00 | +0.01 | +95.38 | -4.09 | -0.00 | -4.08 | -0.01 | 17.84 |
| LD | -4.61 | yes | -0.00 | +0.01 | +95.37 | -4.10 | +0.00 | -4.08 | -0.01 | 17.84 |
| LS | -4.59 | yes | -0.00 | +0.01 | +95.40 | -4.07 | -0.00 | -4.08 | +0.01 | 17.83 |
| LSNF | -4.60 | yes | -0.00 | +0.01 | +95.39 | -4.08 | +0.00 | -4.08 | +0.00 | 17.83 |
| LDSNF | -4.60 | yes | -0.00 | +0.01 | +95.39 | -4.08 | +0.00 | -4.08 | +0.00 | 17.83 |

## Dam break

Not run.
