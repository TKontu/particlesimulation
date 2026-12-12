# M1-044: does numerical viscosity cause the high Cd of the slot drain? Results

LLM-built (R25/A25 executor), not expert-reviewed. Rules: [RULES.md](RULES.md), committed at 48b40ec before any full run.

## Answer

**By the rules: numerical viscosity stays possible as the main cause. It is not proven, and the evidence is thin.**
Added viscosity makes the jet wider, as numerical viscosity would. It also slows the jet, so Cd itself hardly changes: +0.005 at Re 600 and +0.010 at Re 150, where M1-033 expected several hundredths.

| across | Re | Cd | change against M1-033 | from less contraction | from lower speed | width counted (cross-check) |
| --- | --- | --- | --- | --- | --- | --- |
| 20 | 600 | 0.695 | +0.005 | +0.013 | -0.007 | +0.007 |
| 20 | 150 | 0.700 | +0.010 | +0.038 | -0.027 | +0.033 |
| 10 | 150 | 0.720 | +0.001 | +0.026 | -0.024 | +0.011 |

M1-033 (water, Re about 4e4): 0.690 at 20 across and 0.719 at 10 across. The two parts do not add up exactly to the change, because they multiply.

![Cd with added viscosity, and the change split into jet width and jet speed](rise.png)

Basis: one run per row, quasi-2-D slot, opt-in scheme, FP32, revision ac7f342, RTX A2000. All three runs took every step, with a ledger residual of 0 particles at every step and no lost particle.
None stopped early. Cd is constant as the head falls (spread 1.1 to 1.6 %).
seen: [summary.json](summary.json), [histories/](histories/), [cases/](cases/), [premise.json](premise.json).

## Against the rules

| check (20 across) | Re 600 | Re 150 | met |
| --- | --- | --- | --- |
| ruled out: rise and contraction part below 0.005 / 0.015 | 0.0053, 0.0125 | 0.0100, 0.0380 | no |
| stays possible: contraction part at least 0.010 / 0.025 | 0.0125 | 0.0380 | yes |

Second reading: the gap between 10 and 20 across shrinks from 0.029 to 0.0201 in the same liquid. Below 0.025 it fits numerical viscosity; it is no proof.
The table in RULES.md expected 0.012 at the estimated size of the numerical viscosity (k = 1) and 0.020 at four times that (k = 4).

## How far to trust it

- **The verdict hangs on one step of the method.** The contraction part is Cd divided by the jet speed. With Cd alone, or with the width counted in the frames, the same limits give "cannot be told".
- The contraction part at Re 600 is 0.0025 above its limit, which is less than the noise of 0.005 stated in RULES.md. The result at Re 150 is clear.
- The split is not clean (noticed after the runs): slow liquid from the wall also makes the jet wider, so part of the contraction part is friction and not a blunter flow around the edge.
- A real orifice at such Re also discharges more. The runs cannot tell that apart, as the rules said beforehand.

## What the runs do show

Outside the rules, read after the results:

1. **Real viscosity does not reproduce the excess.** The excess in water at 20 across is 0.074 in Cd, with a jet only 2 % slower than free fall. Adding viscosity for Re 150 gives 0.010 in Cd and slows the jet to
   6 % below free fall. Numerical viscosity can be the main cause only if it widens the jet without slowing it as real viscosity does. That is conceivable: the numerical term acts along the line between two particles,
   and only when they approach, so it gives hardly any friction along a wall.
2. So more runs with added real viscosity will not settle the question. The numerical term itself has to be changed.

## Proposed next step

**Change the numerical dissipation itself, at a fixed edge.** The limiter in `kernels/wcsph.cu` has a fixed factor 3 (`beta`). Make it an opt-in case value with default 3 and run 20 across with 1.5 and 6.
The edge and the real liquid stay the same, so neither the real-orifice effect nor wall friction gets in the way. If Cd does not follow the factor, the edge is left as the main candidate.
Density diffusion and particle shifting also add numerical diffusion and are not covered by this.

| option | cost | what it can tell |
| --- | --- | --- |
| **dissipation factor 1.5 and 6 at 20 across (recommended)** | small opt-in solver change, its own item; two runs, 2.1 h each here | separates numerical viscosity from the edge |
| edge test: same spacing, other edge shape | change to the slot geometry; about 2.1 h per run | size of the edge effect; useful second |
| 40 across | 13.5 h by the M1-033 speed, about 16 h at the speed seen here | probably 0.67 (extrapolated in M1-033), so still a fail, and not the cause |

Head-driven drains stay out of housings, as before.

## Premises

Today's binary repeats the M1-033 run at 10 across exactly (248 samples, five frames). Viscosity acts on fluid pairs and at the walls, and the acoustic time step stays the smallest, so steps and step size are those of M1-033.
20 across was not repeated; its comparison values are those on record.

## Departures and incidents

- No rule, limit, case or analysis file changed after 48b40ec. Rerunning the analysis gives identical files.
- Before that commit the contraction part was redefined from the counted width to Cd divided by speed, because the M1-033 frames at 10 across showed the counted width to be noisy. No run with added viscosity existed then.
- The result of the main run was looked at while run 2 was going. Nothing was changed.
- Four jobs shared the card. Run times were 2.1, 0.3 and 2.2 h. Speeds and the peak memory in summary.json include other jobs and are not clean measurements.

## Limits

One run per case, one slot, one scheme. The noise figure comes from one FP32/FP64 pair at 10 across. The size of the numerical viscosity is an order-of-magnitude estimate. The remarks on real orifices are general knowledge, not checked against a source.

## Reproduce

```sh
python3 validation/runs/M1-044/make_cases.py --check
python3 validation/runs/M1-044/analyse.py --self-test
# under a gq lease on an RTX A2000:
validation/runs/M1-044/run.sh target/release/particlesimulation RAW_DIR drain_n20_re600 drain_n10_re150 drain_n20_re150
python3 validation/runs/M1-044/analyse.py RAW_DIR
```
