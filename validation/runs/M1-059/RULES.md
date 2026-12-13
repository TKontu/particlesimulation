# M1-059: rules, fixed before any comparison (R25/A38)

LLM-built (R25/A38 executor, Claude); no expert has reviewed it. Question: for tests 2 to 5 of the [term map](../../../docs/research/scheme-term-map.md), is a term of the reference equal to ours or different, and by how much?
A measurement: no solver, kernel or default changes, and the planner decides what follows. Test 1 (update order) is M1-060; test 6 waits for it.

## Who is run and who is evaluated

| side | how |
| --- | --- |
| ours, **run** | the unmodified solver at 4bc33ca on an RTX A2000 (`ours/main.rs`), double precision |
| ours, **evaluated** | our formulas in `refterms.py`. Used for what the solver does not have: the rules of M1-055 and M1-056 (branches, not merged) and a density reset |
| S, **evaluated** | SPHinXsys is not built. Its formulas (tag v1.5_update_sycl_2000) in `refterms.py`, on the same particles, with its own time stepping where particles move |
| D, **run** | DualSPHysics v5.4.0, mDBC no-slip, symplectic, laminar viscosity, density diffusion 2 at 0.1, with and without its no-penetration correction |

An evaluated S is our reading of its source. An error of reading would not show here; nothing was confirmed by its authors.

## Known when this was written

- `check.json`: the host program gives the known answers on a uniform lattice, and our formulas agree with our solver within 5e-14 (rates) and 2e-14 spacings after 200 steps.
- Premise 1: **true**. The pair list that the liquid uses has e from j to i, as the map reads it. From this the sign of test 4 can be predicted: S damps pairs that separate. Its other function, `InterfaceState`, uses the opposite sign.
- Premise 2: **true** (`check.json`). Premise 3: **true**: a box of 3425 particles ran 0.02 s with and without the correction. No comparison was read from it.
- The numbers of the map: 2.4 times between the forces of test 3 at one place, 5 to 9 % too dense at 0.3 spacings deep.

## Setups

Tests 2, 4 and 5: spacing 5 mm, sound speed 50 m/s, 1000 kg/m3, as the jet of M1-055 (its speed is 2.8 m/s, stagnation pressure 3920 Pa; 1 % of density is 25 000 Pa). Test 3: oil at 4 mm, 100 m/s, 885 kg/m3, as the splash case.
Smoothing length 1.5 spacings in ours and D, 1.3 in S; S at 1.5 is given beside it. Walls are three lattice layers. Limiter: S always has it; ours is given without (today's default) and with it.

- **Test 4.** Two sheets of 8 x 8 particles one spacing apart, at rest density, each moving at 0.5 m/s, towards or away from each other. Read: force of the dissipation term on a sheet, and its work.
- **Test 3.** One particle 0.5, 1 and 1.5 spacings over a flat wall, and over a disk of 80.5 mm radius: sliding at 8.43 m/s, approaching at 0.2 and 2 m/s, receding at 2 m/s. Mean over 16 places above the wall lattice. Read: dissipation force, normal and along the wall.
- **Test 2.** Open box, 10 x 10 x 10 liquid particles at rest, gravity on.
  (a) Liquid 0.3 spacings inside the floor: one particle over a wall particle; one between four; the whole lowest layer, its old place empty; the same with the liquid behind it in place ("followed"). 0.03 s. Read: density the sum gives, height against time, highest speed.
  (b) Normal place: the lattice, and every particle moved at random by up to 5 % and 10 % of the spacing, seeds 1 to 3. Read: the false pressure at once (sum density against hydrostatic, lowest layer), and the force on the floor against the weight during 0.05 to 0.1 s.
  Ours with a reset = our scheme plus max(sum, rest density) every 10 steps, the interval of S.
- **Test 5.** One particle 1.5 spacings over a flat wall, between four wall particles, no gravity, moving at the wall at 0.2, 1 and 2 m/s, alone. And one particle of the lowest layer of the still box given the same speeds. Read: greatest depth under the wall surface, and the speed it leaves with.

## What counts as equal

- A force or density rate: **equal** if the difference is at most 1 % of the larger value, or both are below 1 m/s2 (a tenth of gravity) or 0.1 kg/m3/s. Otherwise **different**, with the factor.
- A depth or height: **equal** within 0.05 spacings.
- "In the wall" means the centre is below the wall surface. "Pushed out": all misplaced particles are above it within 0.03 s and stay there to the end.
- Beside each test one set with everything at once (box disturbed by 10 %, random speeds up to 0.5 m/s and densities up to +-5 kg/m3) is compared term by term: pressure force, dissipation, density rate from velocities and from the pressure jump.

## What each outcome would point to

| test | if | then |
| --- | --- | --- |
| 4 | S damps separating pairs | keep our sign: it is the one of the paper; correct nothing in the solver. The map's reading is confirmed |
| 4 | S damps approaching pairs | the map is wrong and is corrected |
| 3 | sliding on the flat wall: S and the M1-056 rule both zero, today's rule not | today's rule is the fault, a normal rule is right. Approach then decides between force along n or along e; only a run can say which is better |
| 2 | reset pushes out, and false pressure in (b) is small | propose a reset for a solver test against the leak |
| 2 | reset pushes out, but false pressure is large | a reset as in S is no plain fix; say what it costs |
| 2 | reset does not push out | the missing reset does not explain the leak |
| 5 | a rule keeps the particle out alone and in the liquid | candidate against the leak, with what it costs elsewhere |

**Small false pressure**: mean of the lowest layer at most 255 Pa, which is 0.065 of the stagnation pressure, the limit M1-047 and M1-055 use for the jet, and floor force within 5 % of the weight. **Large**: above 10 times either. Between: "cannot be told" from this test.
The mean is judged by its size; the scatter between particles is given beside it.

A run that stops is a result and is not repeated with another setting. Reruns only for a lost lease or a fault in these tools, logged in NOTES.md. These rules are not changed after this commit.
