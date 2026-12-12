# M1-053 rules: does the solver's own damping cause the high Cd of the slot drain?

LLM-built (R25/A30 executor), not expert-reviewed. Committed with the cases and the analysis before any full run with another factor.
Nothing here changes afterwards; departures are logged in NOTES.md.

## Question

M1-033 gave Cd 0.754, 0.719 and 0.690 at 5, 10 and 20 particles across, against 0.60-0.63. Is the damping between approaching particles the main cause?
"Cannot be told" is a valid answer.

## What is changed

The damping pressure of a pair that approaches at speed du is 0.5 beta rho c0 du, with beta = min(k du / c0, 1). `riemann_dissipation_factor` sets k; the default is 3.
The M1-033 cases run with k = 6 and k = 1.5, everything else the same (`make_cases.py`).

- k acts only here, between fluid particles **and between fluid and wall**. A wall particle mirrors the velocity, so du is twice the speed towards it. A change in Cd therefore names the damping as a
  whole, not the part in the bulk of the liquid.
- Below the cap the damping is proportional to k. No pair can reach the cap: du is at most twice the highest speed of the run (2.32 m/s at 10 across, 2.31 at 20), which gives beta at most 0.99 at k = 6.
  This is checked again with the highest speed of each new run.

## Runs

| order | case | factor | purpose |
| --- | --- | --- | --- |
| 1 | 20 across | 6 | main run |
| 2 | 20 across | 1.5 | main run |
| 3, 4 | 10 across | 6, 1.5 | second reading |
| short checks | hydrostatic tank, Couette | 3, 1.5, 6 | does anything break; no pass is claimed |

The values at k = 3 are those of M1-033. They serve as the comparison only if today's binary repeats 10 across exactly in FP32 and FP64 (`premise.json`).
A run that stops early is a result. It is not repeated with other settings.

## Expected size if damping is the whole cause

The numerical viscosity of the damping is about 0.1 k (h/a)^2 u a (M1-033 estimate, with k = 3 there): proportional to k, and four times smaller per halving of the spacing. If it alone makes Cd depend
on resolution, Cd is a function of k (h/a)^2 only. The three M1-033 values then give that function (parabola in the logarithm). The unknown size of the numerical viscosity drops out.

| | k = 1.5 | k = 3 | k = 6 | Cd(6) - Cd(1.5) |
| --- | --- | --- | --- | --- |
| 20 across | 0.677 (-0.012, extrapolated) | 0.690 | 0.704 (+0.014) | 0.026 |
| 10 across | 0.704 (-0.015) | 0.719 | 0.736 (+0.017) | 0.032 |

Damping that plays no part gives no change at all. This assumes that the excess over 0.616 and the fall of Cd with resolution have the same cause.

Noise: 0.005 in a difference of two Cd values (M1-044).

## Verdict (20 across)

With span = Cd(6) - Cd(1.5). "Main" means more than half of 0.026, so 0.013, and the limits are that value minus and plus the noise.

- **main cause:** span at least 0.018, and each of the two steps (1.5 to 3, 3 to 6) at least 0.005.
- **ruled out as the main cause:** span at most 0.008, and neither step above 0.008. A Cd that falls when k rises also counts here.
- **cannot be told:** anything else, also when one of the two runs gives no Cd.

**Second reading.** 10 across with 1.5 and 20 across with 6 have the same k (h/a)^2. If damping is the whole cause, the two Cd values are equal; if it plays no part, they differ by 0.029 as in M1-033. Half of that minus and
plus the noise gives the limits: a gap of 0.020 or more contradicts "main cause", a gap of 0.010 or less contradicts "ruled out". A contradiction makes the answer "cannot be told". If a run at 10 across gives no Cd, the verdict stands alone.

Jet width and jet speed (the split of M1-044) are reported beside the verdict and do not enter it.

## What these runs cannot tell

- Density diffusion, particle shifting and the pressure-jump term in the density equation also damp. None of them changes with k.
- "Ruled out" leaves the edge as the main candidate. It does not prove it.
- "Main cause" does not separate damping in the liquid from damping at the edge of the slot.

## Cd and integrity

Fit window, head bands, corrections and integrity checks are those of M1-033, through its `analyse.py`. A run that stops early or fails a check gets no Cd and is counted.
The pass range 0.60-0.63 is shown, but a pass with another factor is not a pass of M1-033: no default changes here.

## Cost

240 000 liquid and 24 600 wall particles, 49 280 steps, about 2.1 h per run at 20 across; 0.2 to 0.3 h at 10 across. One shared RTX A2000 12 GB, lease 2 GB; speeds are not clean measurements.
