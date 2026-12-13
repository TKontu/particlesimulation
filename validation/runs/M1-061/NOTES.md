# M1-061: does the missing torque close with the spacing, and the 160 mL/s tank at 18 m/s (R25/A40)

LLM-built (R25/A40 executor, Claude); no expert has reviewed it. Rules ([RULES.md](RULES.md)) were committed before the runs (02a62d8). No kernel, default or limit was changed. All figures: [summary.json](summary.json).
One run per case.

## Answer

- **The gap does not close.** With the limiter on, the viscous torque is 95.38 % of the exact value at 0.5 mm and 95.54 % at 0.25 mm. The error falls by 4 % of itself, not by half.
- **It is not the wall pair.** The liquid itself carries only 95.6 % of its viscosity. The reason is the kernel sum of the central viscosity form at h = 1.5 spacings. It depends on h over the spacing, so a
  finer spacing with the same ratio cannot help.
- **The speed rule is corrected.** The 160 mL/s case now has a sound speed of 18 m/s. The free-fall stop of M1-054 is gone: the limiter set LSF runs until the tank floods and passes its five integrity checks.
- **But today's defaults now fail this case.** They stop at 0.439 s, just before the tank would flood, at the emitter and not in free fall. The "before" side of the regression set has no passing 160 mL/s run any more.

## Part A: Couette

| | 0.5 mm, 6 mm long | 0.5 mm, 5 mm long | 0.25 mm, 5 mm long |
| --- | --- | --- | --- |
| viscous share of the torque | 95.376 % | 95.376 % | 95.540 % |
| numerical dissipation | 0.011 % | 0.011 % | 0.003 % |
| total, error (limit 3 %) | -4.6 % | -4.6 % | **-4.5 %, fails too** |
| shear in the liquid, over the exact one | 99.70 % | 99.70 % | 99.89 % |
| so viscosity carried by the liquid | 95.67 % | 95.67 % | 95.64 % |
| kernel sum on the positions in the run | 95.65-95.66 % | 95.65-95.66 % | 95.64 % |

- The first column repeats set L of M1-054 in every digit. All three runs count by the rules; the length changes nothing.
- Error ratio 0.25 mm over 0.5 mm: 0.964. Rule: at least 0.8 is "does not close". The place is "in the liquid" by the two-thirds rule.
- The small part that does fall with the spacing is the shear: 0.30 % too low at 0.5 mm, 0.11 % at 0.25 mm.

![Couette](torque.png)

### Why, by formula

In steady shear the central form carries 5 sum V |dW| r (e.e_x)^2 (e.e_z)^2 of the viscosity. That is 1 for an integral, but not for a sum over about 110 neighbours ([formula.json](formula.json), regular cubic lattice, shear along an axis):

| h / spacing | central form (Couette, gears) | non-central form (solver default) |
| --- | --- | --- |
| 1.3 | 0.869 | 0.979 |
| **1.5 (ours)** | **0.933** | **1.001** |
| 2.0 | 0.981 | 0.999 |

- The value also depends on the direction: 1.10 for shear along a lattice diagonal at 1.5. In the Couette rings it is 0.956, and the run agrees with that to 0.0002.
- M1-002 had noted the 0.93 as a residual that "does not show on the ring lattice". It does show. The dissipation of today's defaults hid it.
- **Today's defaults at a finer spacing:** numerical dissipation is proportional to the spacing. By formula it adds 4.1 % at 0.5 mm and 2.0 % at 0.25 mm. The total would then be about 2.4 % low. Not run.

### Compared with the references (formulas only)

| | SPHinXsys | ours | matters here? |
| --- | --- | --- | --- |
| central pair force in the liquid | (d + 2) 2 mu V dW (u_ij.e) e / r (`viscous_dynamics.hpp:62-84`) | the same, d + 2 = 5 | same gap |
| ghost velocity at the wall | 2 v_w - u_i (`:139`) | v_w - (d_j / d_i)(u_i - v_w) in this case | no: a flat wall gets the same force, 0.933 at h = 1.5 |
| smoothing length | 1.3 spacings by default (`adaptation.h:71`) | 1.5 | at 1.3 the same sum gives 0.869 on a lattice |
| kernel gradient correction | optional, off by default (`viscous_dynamics.h:161-162`) | none | no: it divides by a sum that is already 1.0006 |
| form used by default | non-central (`viscous_dynamics.h:98`) | non-central; central in the Couette and gear cases | yes, see below |

- The wall version of SPHinXsys' central form also multiplies by the viscosity twice (`:139-143`), as the [term map](../../../docs/research/scheme-term-map.md) says. It is not a model to copy.
- DualSPHysics: its laminar form is the non-central pair form (term map, row "Viscosity"). Its code was not opened here.
- So no term of our wall pair is wrong against the references. The gap belongs to the central form with few neighbours.
- **The splash disk is not low for this reason.** The splash cases use the non-central form, whose sum is 1.001. That form has another weakness at a rotating wall: in M1-002 the inner torque was 35 % low, because it leaves out the
  u/r part of the shear. How much that matters for a disk with a thin layer was not looked at.

### Proposal (not a decision, no kernel change made)

1. Run the Couette case once with h = 2.0 spacings (4 wall layers), limiter on. The lattice value suggests a gap near 2 % or less, inside the limit. It costs about 2.4 times the neighbours.
2. If that is too costly, look for a published correction that makes this sum exact per particle, and name its source first (decision 0013). A fixed factor of 1 / 0.956 would be tuning: the value changes with the arrangement.
3. Until then, a set with the limiter cannot pass the 3 % torque limit at any spacing with h = 1.5 and the central form.

## Part B: speed rule and the 160 mL/s tank

**Rule.** `TankDrainCase::speed_scale` is now the larger of free fall from the tank top and, for each emitter, sqrt(v_e^2 + 2 g h), h from its highest emitting point down to the lowest point. At 160 mL/s: 1.111 m/s and 96 mm give
1.766 m/s (before: 1.442). The emitters of all committed tank cases point down. For one that points up or sideways the rule is the same: the speed at the lowest point follows from energy and has no direction.
It assumes undisturbed fall. Pressure can push a particle beyond it, as the stop below shows.

**Cases below the corrected rule** ([affected.json](affected.json)): 19 of 76 tank blocks in the repository, all of them records of the 160 mL/s case at 15 m/s (needs 17.66): M1-011, the three sets of M1-032 step 1 and
15 sets of M1-054. They are not edited. The other tank cases meet the rule. The tightest is 85 mL/s: 15 m/s, needs 14.94.

**No longer comparable.** `scheme_change/compare.py` now refuses every older 160 mL/s record ("not the regression case, differs in sound_speed_m_s"). Tried on set A of M1-032 and set LSF of M1-054. This touches:

- the two 160 mL/s checks of the nine regression checks in M1-032, M1-047, M1-054 and M1-055; their committed tables stay true for 15 m/s;
- the flood runs of M1-011, M1-024 and M1-045, whose notes quote steps and times;
- any set still being run from a checkout with the old case, such as M1-060: its 160 mL/s result holds for 15 m/s only.

**Runs at 18 m/s:**

| | result | by the rules |
| --- | --- | --- |
| today's defaults | stopped at step 11595, 0.439 s: 1.902 m/s, limit 1.8 | **fails** |
| limiter, shifting 2.0, tensile floor 0 (LSF) | flooding at 0.758 s, all five integrity checks hold; in M1-054 it stopped at 0.099 s | passes; **free-fall stop gone** |

**Where the defaults stop** ([stop.json](stop.json), the same case again in the M1-054 probe, same step and particle): 0.06 mm below the emitter plane, in a layer that was just emitted. Before step 11000 nothing was faster than 1.29 m/s, so
this jet never reaches free-fall speed. The liquid backs up below the emitter instead: in the top 10 mm of the jet there is three times as much liquid as fits (2.97 at 400 steps before the stop, 3.22 just before). The particle has 168
neighbours, the nearest at 0.33 spacings, and its pressure swings from +21.5 to -17.0 kPa within three steps. With 15 m/s the same case flooded at 0.473 s before anything passed the limit.
A likely reason is the numerical viscosity of the full dissipation, which grows with the sound speed; that was not tested. A higher sound speed was not tried: that would be tuning.

**For the planner:** either the baseline of the 160 mL/s check is today's defaults at 15 m/s, which breaks the rule, or the check has no passing baseline at 18 m/s. This needs a decision before the next comparison.

## Departures and limits

- Limiter run: set LSF, not the limiter alone. The reason is in the rules. The limiter alone was not run at 18 m/s.
- The replay of the stopped default run is a diagnosis added after the rules, which planned one for the limiter run only. No verdict uses it. The two formula rows for the non-central form and the gradient correction were also added after the
  rules; the values committed with the rules did not change.
- `run.sh` logged "exit 0" for every run during the runs, also for the stopped one (a mistake in the script, fixed since). The verdicts come from the records and logs. `M1-054/torque.sh` has the same mistake; it was not edited.
- One direction of shear, one kernel and one Reynolds number (0.1).

## Run facts

RTX A2000, device 2, shared with an idle service of another project; one run at a time under 1 GB leases, about 2.6 h. Step time at 0.25 mm 0.196 s, so the first choice of the time rule was taken (0.30 s). 271 MB at 0.25 mm, 103 MB for
the tank. Binaries of e70588c (solver, SHA-256 b1629d21...) and 02a62d8 (torque tool, 4d1e86c7...). seen: `records/`, `summary.json`, `stop.json`, `torque.png`. A rerun of the analysis gives identical files.

```sh
# under a gq lease; RAW is a folder outside the repository
python3 cases.py RAW && ./run.sh RAW TORQUE_TOOL SOLVER tank_default tank_LSF couette_050_6mm couette_050 couette_025
M1-054-PROBE RAW/tank_default.case.json RAW/replay_default 400
# no device
python3 formula.py; python3 affected.py; python3 analyse.py --collect RAW && python3 analyse.py
```
