> LLM-built (R25/A35, item M1-057), not expert-reviewed. Reading only: nothing from the reference codes was built or run, and our solver was not changed.

# What proven SPH codes do, term by term

How to read it:

- **S** = SPHinXsys, tag `v1.5_update_sycl_2000`. **D** = DualSPHysics, tag `v5.4.0`. Commits, licences and the folders that the short file names stand for are under [Sources](#sources).
- "Ours" is this repository at f98f403.
- Formulas are in our notation: e points from the liquid particle i to its neighbour j, n is the wall normal into the liquid, v_w the wall velocity, c the sound speed, V a particle volume, dW < 0 the kernel slope.
- Results of M1-054, M1-055 and M1-056 come from their branches, which were not merged when this was written.

## The three questions

### 1. A wall that only slides: does it push the liquid?

**No, in neither code's main formulation. The rule of [M1-056](../../backlog/items/M1-056.md) has the right idea and agrees with SPHinXsys for sliding.**

| | wall velocity | direction used | a flat wall that only slides |
| --- | --- | --- | --- |
| S, Riemann dissipation | 2 (u_i - v_w), v_w of the wall particle | the wall normal n, for the speed and for the force | no push, no drag |
| S, viscosity | 2 (u_i - v_w) | all components | drag only |
| D, pressure | none | - | no push |
| D, laminar viscosity, mDBC no-slip | tangential part of 2 v_w - u_ghost | all components | drag only |
| D, artificial viscosity, mDBC no-slip | the same | the pair line e, approaching pairs only | **a push remains**, see below |
| ours, limiter on | 2 v_w - u_i | the pair line e, approaching pairs only | **strong push** |
| ours, M1-056 rule | 2 v_w - u_i | n for the speed, e for the force | no push, no drag |

- S: `fluid_integration.hpp:221-226`, the same in the newer `acoustic_step_2nd_half.hpp:128-132`. The paper says it too: a one-sided Riemann problem along the wall normal [P1, section 2.3]. The sibling multiphase paper drops the dissipation at walls altogether [P3, eq. 13].
- D: `JSphCpu_mdbc.cpp:400-411` (velocity), `JSphCpu.cpp:988-1012` (viscosity); GPU `JSphGpu_ker.cu:723-748`.
- Ours: `kernels/wcsph.cu:223-236`.
- **How M1-056 still differs from S.** (a) S pushes along n, M1-056 along e with a factor n.e. For oil that hits a wall at 2 m/s, 4 mm spacing, half a spacing away, the S form with our sign is 2.4 times stronger (7300 against 3100 m/s2, pair formulas). (b) S damps the other side: see question 3. Neither matters for sliding.
- **On a curved wall both leave a small push**, because n changes from one wall particle to the next. M1-056 accepted that error in its rules.
- D's artificial viscosity has our fault in a small size: with its usual factor 0.01 the push at rim speed is 255 m/s2 at half a spacing, ours 9300 (pair formulas, 4 mm, c = 100 m/s). For a disk in D, use the laminar viscosity ([M1-058](../../backlog/items/M1-058.md)).
- Our own runs agree so far: with the M1-056 rule the gap at the 4 mm disk closes, and the ring drag is 0.42, 0.75 and 0.90 of the exact value at 4, 2 and 1.5 mm (branch commit 523c02d).

### 2. What keeps liquid out of walls?

**Each code has a safeguard that we do not have.** Neither uses a rule like that of [M1-055](../../backlog/items/M1-055.md).

- **S computes the density again from the particle positions**, walls included, once per advection step (`density_summation.cpp:8-22`, `density_summation.hpp:29-32`). At a free surface it keeps the larger of that value and the rest density. A particle that has crept into a wall then has too many neighbours, so it gets pressure whatever its speed was. Between two resets S uses the same ghost velocity as our old rule (`fluid_integration.hpp:223-224`); the drift it causes is wiped out each time.
- **D uses the real wall velocity in the density rate**, which is exactly our [M1-047](../../backlog/items/M1-047.md) rule (`JSphCpu.cpp:877-886`). For this it offers a separate **no-penetration correction**: a particle nearer than 1.25 spacings to the first wall layer and still closing gets its normal velocity reduced, and reversed when very close (`JSphCpu.cpp:716-727`, `952-973`). It is off by default.
- **We only integrate a rate.** Liquid that creeps in slowly never builds up density. In the M1-055 jet the particles beyond the plate have a density within 0.1 % of rest, with every rule tried (branch commit 19bd46e). That is what a missing reset would look like, but it has not been tested.
- The M1-055 rule switches between the rules of S and D by distance. At 1.25 spacings it left 6 particles inside instead of 34, but it works on the rate, not on the cause.

### 3. The limiter in the runs that stop

**Our limiter is the one of SPHinXsys. What we left out is what surrounds it, above all the time integration.** The constant 3 and the form come from the same paper in both codes (Zhang, Hu and Adams 2017).

- **Time integration: the best candidate.** S updates the velocity first and computes the density rate from the new velocity (`fluid_integration.hpp:50-61`, `167-196`; same order in [P2, eqs. 13-15]). We compute both rates from the old state and then update both (`kernels/wcsph.cu:361-366`). For pressure waves that is the forward Euler method, which makes them grow unless something damps them. The full dissipation did; the limiter takes it away.
- [M1-054](../../backlog/items/M1-054.md) has the evidence: the tank runs stop on growing pressure waves between the first layers of the jet. A host model of the jet stops at the same steps as the solver, and with the density rate taken from the new velocity it does not stop (growth rate +573 per second becomes -142; branch commit 6b19cc4). This has not been tried in the solver.
- **Density reset:** S has it, we do not. [M1-001](../../validation/runs/M1-001/NOTES.md) already saw a lattice instability with the limiter and no reset.
- **Which pairs are damped.** The paper damps approaching pairs, and so do we. In the code of S the sign works out the other way: its speed jump is positive when a pair separates, so the limiter leaves approaching pairs undamped (`fluid_integration.hpp:190-192` with `riemann_solver.h:93-96` and `neighborhood.cpp:265`). This is our reading, not confirmed by a run or by its authors. Do not copy it before [M1-059](../../backlog/items/M1-059.md) has checked it.
- D has no such limiter. It uses artificial or laminar viscosity with density diffusion, and a Verlet or symplectic step.
- The 4.6 % Couette torque error and the 160 mL/s tank are separate matters: free fall alone brings that jet to the speed limit (M1-054 rules).
