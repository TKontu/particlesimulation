# M1-053: does the solver's own damping cause the high Cd of the slot drain? Results

LLM-built (R25/A30 executor), not expert-reviewed. Rules: [RULES.md](RULES.md), committed at 0256f15 before any full run with another factor.

## Answer

**By the rules: cannot be told, by the narrowest margin.** Cd(6) - Cd(1.5) is 0.00802 at 20 across; "ruled out as the main cause" needed 0.008 or less. The limit is not moved.
"Main cause" is clearly not met: it needed 0.018.

**Outside the rules, my reading:** damping is a small part of the excess, not the main one. Four times the damping moves Cd by 0.008. The excess over 0.616 is 0.074.

| across | factor 1.5 | factor 3 (default, M1-033) | factor 6 | Cd(6) - Cd(1.5) | expected if damping were the whole cause |
| --- | --- | --- | --- | --- | --- |
| 20 | 0.686 | 0.690 | 0.694 | 0.0080 | 0.026 |
| 10 | 0.715 | 0.719 | 0.723 | 0.0078 | 0.032 |

![Cd against the dissipation factor, and the change split into jet width and jet speed](factor.png)

Basis: one run per value, quasi-2-D slot, water, opt-in scheme, FP32, revision 648087a, RTX A2000. All four runs took every step, with a ledger residual of 0 particles at every step and no lost particle.
None stopped early. Cd is constant as the head falls (spread 0.9 to 1.1 %). No run is in the pass range 0.60-0.63.
seen: [summary.json](summary.json), [histories/](histories/), [cases/](cases/), [premise.json](premise.json).

## Against the rules

| check | value | limit | met |
| --- | --- | --- | --- |
| main cause: span at 20 across | 0.0080 | at least 0.018 | no |
| main cause: steps 1.5 to 3 and 3 to 6 | 0.0038, 0.0042 | each at least 0.005 | no |
| ruled out: span at 20 across | 0.00802 | at most 0.008 | no, by 0.00002 |
| ruled out: each step | 0.0038, 0.0042 | at most 0.008 | yes |
| second reading: Cd(10 across, 1.5) - Cd(20 across, 6) | 0.0208 | 0.020 or more contradicts "main cause" | contradicts it |

The noise in a difference is 0.005, so a miss by 0.00002 has no physical meaning. With the same noise, the span could also have come out on the other side of the limit.

## What the runs do show

Outside the rules, read after the results:

1. **The effect of resolution does not depend on the damping.** From 10 to 20 across Cd falls by 0.0288, 0.0291 and 0.0286 at factor 1.5, 3 and 6. If damping made Cd depend on resolution, it would not stay the same.
2. **There is probably a small real effect.** Both levels rise with the factor in both steps, by about 0.004 each time. A single step is within the noise; four in the same direction are less likely to be.
3. **More damping makes the jet wider and slower.** At 20 across, factor 6 gives +0.010 from the width and -0.005 from the speed; 1.5 gives -0.008 and +0.004. The two partly cancel, as with real viscosity in M1-044.

## Proposed next step (not followed: the ruling stops this work)

**Test the edge of the slot.** It is now the main candidate, not a proven cause. A wall acts over three spacings, so the edge is blunt by an amount that shrinks with the spacing.
Proposal: round the edge on purpose, by one and two spacings, at 10 and at 20 across. If the edge is the cause, 20 across with a rounding of about one spacing should move towards the value of 10 across (0.719).

| option | cost | what it can tell |
| --- | --- | --- |
| **edge rounding at 10 and 20 across (recommended)** | change to the slot geometry, its own item; about 0.25 h per run at 10 across and 1.6 to 2 h at 20 | how much of the excess an edge of this bluntness explains |
| density diffusion and shifting off or halved at 10 across | no code; about 0.25 h per run, and a run may stop early | whether the damping not covered here matters |
| 40 across | 13 to 16 h (M1-044) | probably still a fail, and not the cause |

Head-driven drains stay out of housings, as before. The default factor stays 3: a lower one gains 0.004 and is tested in this drain only.

## Not covered

- **Density diffusion and particle shifting also damp. Their size was the same in all runs, so these runs say nothing about them.** The same holds for the pressure-jump term in the density equation.
- The factor also acts between liquid and wall, so the small effect found may come from the edge of the slot itself.
- The expected sizes assume that the excess and its fall with resolution have the same cause. A damping effect that is already saturated at factor 1.5 would not show here.

## Premises

1. `beta` in `kernels/wcsph.cu` is the only place where the factor acts. The density rate does not change with it (GPU test).
2. The M1-033 cases run with the limiter on. A case that sets the factor without the limiter is refused.
3. No pair reaches the cap: beta is at most 0.98 at factor 6 and 0.25 at 1.5, from twice the highest speed of each run. So 1.5 and 6 halve and double the term for every approaching pair at given speeds.
4. The new binary at the default factor repeats M1-033 at 10 across exactly, in FP32 and in FP64: all 248 samples and all five frames ([premise.json](premise.json)). 20 across at the default was not repeated.

## The option

`riemann_dissipation_factor` in the `wcsph` block, absent by default (then 3), finite and above 0. It is read by `Solver::step` through the rates kernel: both precisions, plain and per-body kernel. No extra buffer or pass.
Remove it, or change the default, when a recorded scheme decision (M1-032, decision 0012) settles the dissipation.
`gpu_dissipation_factor` compares the device with the host rule `riemann_dissipation_beta`, below and at the cap. It failed before the kernel change.

## Short checks

Incomplete. The lane was stopped on 2026-12-13 at 04:32 UTC by the operator ruling on M1-044 (accept Cd within 10 % as a known bias, stop tuning the drain).

- Hydrostatic at factor 3 and 1.5 ended and wrote records; they are not evaluated here.
- Hydrostatic at factor 6 was stopped part-way. Couette at 3, 1.5 and 6 was not run.
- So nothing is said about whether another factor is safe in other flows.

## Departures and incidents

- No rule, limit or case changed after 0256f15. `analyse.py` changed twice: the premise comparison skips a frame left in the M1-033 folder by that item's first, aborted attempt, and the number labels in the plot moved. Neither touches a result.
- The result at factor 6 was looked at while the run at 1.5 was going, and the 20-across pair before the 10-across pair was done. Nothing was changed.
- Up to four jobs shared the card. Run times were 1.9 and 1.6 h at 20 across and 0.2 h at 10 across. Speeds and the peak memory in summary.json are not clean measurements.

## Limits

One run per value, one slot, one scheme, one sound speed. The noise figure comes from one FP32/FP64 pair at 10 across (M1-033). The theory value 0.616 is recalled, not re-read from a source.

## Reproduce

```sh
python3 validation/runs/M1-053/make_cases.py --check
python3 validation/runs/M1-053/analyse.py --self-test
# under a gq lease on an RTX A2000:
validation/runs/M1-053/run.sh target/release/particlesimulation RAW_DIR drain_n20_k6 drain_n20_k1.5 drain_n10_k6 drain_n10_k1.5
validation/runs/M1-053/run.sh target/release/particlesimulation RAW_DIR hydrostatic_k3 hydrostatic_k1.5 hydrostatic_k6 couette_k3 couette_k1.5 couette_k6
python3 validation/runs/M1-053/analyse.py RAW_DIR
```
