# M1-050: rules for comparing the splash case with the measurement (for M1-035)

LLM-built (R25/A28 executor), not expert-reviewed. Committed before any run of the case. A later change needs a dated note here and a reason
that does not come from a simulated flow.

## What is compared

Operating point F047 of `validation/data/leprince_2012/flow_measured.csv`: smooth disk 161 x 25 mm, 1000 rpm, oil at 20 °C (117 mm²/s, 885 kg/m³),
h/R 0.25 (level at rest 60.4 mm below the axis), L 130 mm, H 20 mm. Measured: **177.5 mL/s**.

**Flow metric.** Q = (particles counted at the window between t_a and t_b) x dp³ / (t_b - t_a), in mL/s. The window plane is the outer face of the
tank, 130 mm from the axis; the window is 40 mm wide, 20 to 115 mm above the axis. A particle counts once, when its step crosses the plane
inwards inside the window.

## Start-up and steady window

- The disk reaches full speed in 0.1 s. Runs last 3 s. The window is **t = 1 s to 3 s**, the same for every run.
- The window is cut into 8 blocks of 0.25 s. Q is their mean, U_stat = 2.36 x (standard deviation of the blocks) / sqrt(8) (95 %, 7 degrees of freedom).
- Steady means both: the means over 1-2 s and 2-3 s differ by at most 14 mL/s (the largest deviation between tests), and the level in the gauge
  at the near wall, averaged over the same halves, differs by at most 0.5 mm (about 3 mL/s; see "level" below).
- Not steady: continue once to 5 s and use 3 s to 5 s. Still not steady: the result is "cannot be told".

## When a run counts

The particle ledger closes on every step, no particle leaves the housing, the pool is never empty when the return asks for a particle, and the
liquid found inside the tank walls or the tank at the end is at most 1 % of the liquid counted at the window. A run that stops or fails one of these gives no
flow. It is reported with the reason.

## Two spacings

- Required: 2 mm and 1.5 mm, same geometry, scheme and sound speed in m/s. Added because it is cheap: 3 mm, to see the trend.
- Error of the 1.5 mm result: **U_num = 3 |Q(1.5) - Q(2)|**. This is the first-order extrapolation: 1 / (2/1.5 - 1) = 3.
- If Q(3), Q(2), Q(1.5) do not move in one direction, or the change per mm does not shrink or stay equal, U_num is the larger of that value and the full range of the three.
- Two or three spacings this close do not prove an order. The oil layer on the disk is about 1.3 mm by the paper's own formula, so it is at most
  one particle thick at both spacings. Every verdict repeats this sentence, also "agrees".

## Uncertainties

| Part | Value | Basis |
| --- | --- | --- |
| U_exp | 14.2 mL/s | largest deviation, 8 % of 177.5, and 1 mL/s reading, root sum of squares |
| reported beside it | 9.9 mL/s | twice the average standard deviation 4.9, and 1 mL/s reading, root sum of squares |
| U_stat | from the blocks | above |
| U_num | from the spacings | above |
| U_in | from the four assumptions | below |

U_sim = sqrt(U_stat² + U_num² + U_in²), for the 1.5 mm run. E = Q(1.5) - 177.5.

## The three words

- **agrees**: |E| <= U_exp and U_sim <= U_exp. A simulation less certain than the measurement cannot claim agreement.
- **does not agree**: |E| > U_exp + U_sim.
- **cannot be told**: everything else, also when a required run is missing, stopped or not steady.

Q, E and U_stat are also given for each spacing alone, without a verdict. No other limit is used, and no run is dropped after its flow is known.

## The four assumptions

Change one at a time from the base case. Run them at 3 mm. If Q(3) differs from Q(2) by more than 30 %, run them at 2 mm instead.
For each, d = the largest |Q(changed) - Q(base)| / Q(base), but not less than the combined U_stat of the two runs. U_in = Q(1.5) x sqrt(sum of d²).

| Assumption | Base | Tested | Why this range |
| --- | --- | --- | --- |
| Outer size and place of the tank | 64 mm across the depth, centred; 80 mm long; from floor to ceiling | width 60 and 84 mm; then length 60 and 90 mm | The sources give no size. Side gaps become 22 and 10 mm. Narrower needs walls thinner than the wall model allows at 3 mm |
| How the level was set | at rest, 60.4 mm below the axis | level at rest higher by the drop seen at the near wall in the base run, at least 2 and at most 4 mm | If the rig was filled to the mark while turning, its level at rest was higher by that drop |
| Fall of the level | none: the oil is returned | the same case without return, counted until 192 mL have crossed after t = 1 s | This is what the rig does. 192 mL is 4.7 mm over the whole floor |
| Housing size | 394 x 266 x 104 mm | 400 x 260 x 93 mm (tank 60 mm wide) | The two theses |

The level is the assumption expected to matter most: with disk 2 the measured flow rises from 27 to 101 mL/s over about 14 mm of level, 5 to 6 mL/s per mm.

Fixed and not tested: no shaft or hub (shape unknown), no surface tension, oil at 20 °C throughout. Axis height (138 mm) and distance from the near wall
(135 mm) may move by up to 2 mm, their reading error, so that level and window plane fall on lattice planes. Distances from the axis to level and window stay exact.

## Scheme

M1-035 uses the default scheme of its day and names it. One scheme is chosen before the flows are known; a second scheme is a separate comparison with
its own verdict.

## Changes

- 2026-12-12, before any flow through the window of the splash case was known: a particle that enters the tank at the edge of the opening, just
  outside the rectangle, is counted one spacing behind the window. Reason: in a check with the window moved below the oil level, 20 particles
  got in there uncounted (1171 were counted). The opening in a wall of particles is up to a spacing wider than the rectangle. The flow metric includes these particles.
- 2026-12-13, planner (LLM), before any run of the case long enough to give a flow (item M1-066). None of the reasons is a simulated flow.
  - **The other housing size runs at 2 mm, against Q(2), also when the other tests run at 3 mm.** Reason: at 3 mm the solver refuses the case. The window would be
    6.6 mm below the ceiling; three spacings, 9 mm, are needed.
  - **Q(1.5) = 0 gives U_in = 0, and the assumption tests are not needed.** Reason: the formula multiplies by Q(1.5). A base flow of zero at the spacing of the
    tests, with Q(1.5) above zero, stays "cannot be told": d is not defined.
  - **If the 3 mm run is missing or gives no flow, the assumption tests run at 2 mm.** Reason: the 3 mm run is not required, and its flow is what would allow tests at 3 mm.
- 2026-12-13, planner (LLM), item M1-067. No run of the case long enough to give a flow exists yet, so the reason is not a simulated flow.
  - **The housing walls get the limit the tank has:** the liquid found inside them at the end is at most 1 % of the liquid counted in the window used. The tank and the
    housing walls are held to it separately. A record that does not say how much liquid is inside the housing walls does not count. Reason: the rules say that no particle may
    leave the housing, but the record saw a particle leave only three spacings outside. Oil that sinks into the walls was not seen.
