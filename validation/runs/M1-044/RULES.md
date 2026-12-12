# M1-044 rules: does numerical viscosity cause the high Cd of the slot drain?

LLM-built (R25/A25 executor), not expert-reviewed. Committed with the cases and the analysis before any full run.
Nothing here changes afterwards; departures are logged in NOTES.md.

## Question

M1-033 gave Cd 0.754, 0.719 and 0.690 at 5, 10 and 20 particles across, against 0.60-0.63. Is numerical viscosity the main cause? "Cannot be told" is a valid answer.

## Premises, checked before this file

1. Today's binary (revision ac7f342) repeats the M1-033 record of 10 across exactly: all samples and all five frames are identical ([premise.json](premise.json)).
   The M1-033 runs therefore serve as the comparison. 20 across was not repeated.
2. The viscosity acts between fluid pairs and at the walls (`kernels/wcsph.cu`, `fv`; walls are no-slip through a mirrored velocity). The viscous time step is
   at least 1.2 ms in these cases and the acoustic one at most 0.024 ms. Time step and step count are those of M1-033.

## Runs

The M1-033 cases with only `viscosity_pa_s` changed (`make_cases.py`). Re = u a / nu with the jet speed at mid-band head 8 a, u = 1.77 m/s. Over the band 10 a to 6 a
Re goes from 1.12 to 0.87 times the nominal value.

| order | case | Re | viscosity | purpose |
| --- | --- | --- | --- | --- |
| 1 | 20 across | 600 | 0.0589 Pa s | main run: adds as much viscosity as M1-033 estimated to be there already |
| 2 | 10 across | 150 | 0.2355 Pa s | the same at 10 across |
| 3 | 20 across | 150 | 0.2355 Pa s | four times the dose, because the main run alone is too weak (next section); and the same liquid as run 2 at another resolution |

The repeat of 10 across above is a premise check and not one of the three runs.

## What to expect, and why 0.01 is not kept

M1-033 expected "several hundredths" at Re 600 and proposed 0.01 as the limit. Its own Cd values do not support that. Suppose numerical viscosity alone makes Cd depend on resolution.
Its estimated size falls by 4 per halving of the spacing, and Cd falls by 0.029 from 10 to 20 across. So a factor 4 in viscosity is worth 0.029 in Cd, and a factor 2 about half of it.
This uses Cd as a straight line in log(viscosity) between the M1-033 levels, and no theory value.

The estimate of the numerical viscosity is an order of magnitude. If the true value is k times the estimate, the expected rises are:

| k | 20 across, Re 600 | 20 across, Re 150 | 10 across, Re 150 | Cd(10) - Cd(20), both Re 150 (M1-033: 0.029) |
| --- | --- | --- | --- | --- |
| 1 | 0.015 | 0.035 | 0.018 | 0.012 |
| 2 | 0.009 | 0.023 | 0.010 | 0.016 |
| 3 | 0.006 | 0.018 | 0.007 | 0.019 |
| 4 | 0.005 | 0.015 | 0.006 | 0.020 |

(10 across at k below 3 uses the 5-across value as well.) A limit of 0.01 at Re 600 would wrongly rule numerical viscosity out from k = 2 on.

Noise: FP32 and FP64 at 10 across differ by 0.0025 in Cd and by 0.005 in the contraction part below. Nothing smaller than 0.005 is read as a change.

## Two effects that could mislead

**A real orifice does the same.** At Re of a few hundred a real sharp orifice also discharges more than at high Re (general knowledge, no source checked). So a clear rise does not prove
numerical viscosity: it only shows that a viscosity of this size would be enough. Only a rise below the limit is a strong result.

**Wall friction lowers Cd** and could hide a rise. The flow is jet width times mean jet speed, so the change splits in two, at equal head, with the jet of `M1-033/jet.py` (12 to 20 mm below the edge):

- speed part = Cd0 x (speed ratio - 1). Friction shows here, as a slower jet.
- contraction part = Cd / (speed ratio) - Cd0. Less contraction shows here, as a wider jet. The M1-033 excess is of this kind.

The width counted directly in the three frames is reported as a cross-check only. It is noisier: 0.007 between FP32 and FP64 at 10 across, up to 5 % in one frame.

## Verdict (20 across, change against M1-033)

| | Re 600 | Re 150 |
| --- | --- | --- |
| **ruled out as the main cause**: rise in Cd and contraction part both below | 0.005 | 0.015 |
| **stays possible, not proven**: contraction part at least | 0.010 | 0.025 |

Each answer needs both columns. Anything else is **cannot be told**, also when a run gives no Cd.
The lower limits correspond to k = 4, the upper ones to k of about 1.7. "Ruled out" therefore means: not the main cause unless the numerical viscosity is more than four times the estimate.

**Second reading, reported beside the verdict:** the gap Cd(10) - Cd(20) at Re 150. Both runs have the same real liquid, so the real-orifice effect cancels to first order. If numerical viscosity makes Cd
depend on resolution, the added viscosity must swamp part of it and the gap shrinks to 0.020 or less. A gap of 0.025 or more speaks against numerical viscosity. If the verdict is "stays possible" and
the gap speaks against it, the answer to the item is "cannot be told". A smaller gap fits numerical viscosity but is no proof: a blunt edge may also matter less in a viscous flow.

## Cd and integrity

Fit window, head bands, corrections and integrity checks are those of M1-033, through its `analyse.py`. A run that stops early or fails a check gets no Cd and is counted.
The pass range 0.60-0.63 holds for high Re and is not applied to these runs.

## Cost

240 000 liquid and 24 600 wall particles, 49 280 steps and about 1.8 to 2.5 h per run at 20 across; 0.2 h at 10 across. One shared RTX A2000 12 GB, lease 2 GB; speeds are not clean measurements.
