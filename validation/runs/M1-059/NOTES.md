# M1-059: single scheme terms against the references

LLM-built (R25/A38 executor, Claude); no expert has reviewed it. [Rules](RULES.md) committed before any comparison (62727f4). All numbers: [tables.md](tables.md), [summary.json](summary.json).
**Ours** and **DualSPHysics (D)** 5.4.0 were run. **SPHinXsys (S)** was not built: it is *evaluated* from its formulas on the same particles, so a reading error on our side would not show. Resets and the rules of M1-055 and M1-056 are evaluated too.

## Answer

| test | term | answer | by how much |
| --- | --- | --- | --- |
| 4 | which pairs the limiter damps | **different** | same size, opposite pairs: ours the approaching ones, S the separating ones |
| 3 | damping at a wall that only slides | today's rule **different**, the M1-056 rule **equal** to S (both zero) | today, with limiter: push of 9500 m/s2 and drag of 9800 at half a spacing |
| 3 | damping at a wall that is approached | **different** | S pushes back with nothing. With our sign its form is 2.4, 1.7 and 1.3 times ours at 0.5, 1 and 1.5 spacings |
| 2 | density reset | **different**: we have none | liquid 0.3 spacings inside the floor: S pushes it out, ours leaves it there |
| 5 | density rate at walls | old rule **equal** to S; the wall's-speed rule (M1-047) is exactly half | see test 5 |
| all | pressure force, viscosity, density rate between liquid pairs | **equal** | within 0.5 % in a disturbed box |

![Three panels: the limiters damp opposite pairs; one particle placed inside the floor; a particle of still liquid pushed at the floor](terms.png)

## Test 4: the sign of the limiter

The map read S correctly. Its limiter takes out 0.85 W when two sheets separate and nothing when they approach; ours does the reverse. `InterfaceState` in the same file of S has our sign, and so has the paper as quoted by its authors.
Keep ours. Nothing to correct in the solver.

## Test 3: walls

- Sliding: the push of today's rule is the fault found in M1-051. A rule along the wall normal removes it, on the flat wall and on the disk (below 1 m/s2).
- Approach: force along n (S) or along e (M1-056) differs by up to 2.4 times. No run here says which is better.
- Without the limiter (today's default) sliding gives no push, but a drag of 60 000 m/s2.

## Test 2: the reset

**It pushes liquid out of a wall.** Without it neither our scheme nor D does so within 30 ms.

| 0.3 spacings inside the floor | ours, limiter (run) | the same + reset (evaluated) | S (evaluated) | D (run) |
| --- | --- | --- | --- | --- |
| one particle between four wall particles | stays at -0.29 | out after 1.1 ms, ends at 0.46 | out after 16 ms, ends at 0.15 | -0.19 after 30 ms |
| the whole lowest layer | 80 of 100 still in | out after 0.4 ms, thrown to 1.5 | out after 20 ms, but 40 others are in the walls | 56 still in |

It can be violent: the sum sees the single particle 7 to 12 % too dense, the layer 17 to 25 %, which is 430 000 to 620 000 Pa. The layer leaves at up to 9 m/s in ours and 11 in S. A real leak starts with single particles.
With the full damping of today's defaults one case, the particle over a wall particle, is not quite out after 30 ms (-0.02).

**What it costs in still liquid in its normal place:**

| arrangement | false pressure of the sum at once, lowest layer: S / ours | after 0.05 s: S / ours + reset, limiter |
| --- | --- | --- |
| lattice | none, but the hydrostatic 466 Pa is lost | 6 / 0 Pa |
| disturbed by 5 % of the spacing | 8 000 to 10 000 / 5 000 to 7 000 Pa | under 3 / under 3 Pa |
| disturbed by 10 % | 18 000 to 22 000 / 11 000 to 15 000 Pa | 103 to 169 / 10 to 14 Pa |

- At once it is **large** by the rules: 1.3 to 5.5 times the stagnation pressure of the M1-055 jet.
- After the particles have moved to where the sum is even, it is **small** for ours in every case. For S it is small at 0 and 5 %; at 10 % the floor force is 7 to 13 % too high, so that **cannot be told**.
- The floor force keeps swinging: by 20 to 36 % of the weight in S, up to 15 % in ours with reset and limiter, 0.2 % without reset. The start is not smooth, so part of this is the start-up wave.
- **Which of the two counts in a jet, where the liquid is stirred all the time, this test cannot say.**

## Test 5: a particle moving at a wall

- **Alone it never gets in**, with any rule of any side: it stops 0.9 spacings above the wall or higher. So this setup does not reproduce the leak of M1-055.
- **In still liquid**, lowest height of a particle of the lowest layer, normally at 0.5, pushed at the floor:

| side | 0.2 m/s | 1 m/s | 2 m/s |
| --- | --- | --- | --- |
| ours, old rule, limiter (run) | 0.45 | 0.33 | 0.24 |
| ours, wall's speed (M1-047), limiter (run) | 0.27 | 0.07 | **-0.03** |
| the same + reset (evaluated) | 0.39 | 0.25 | 0.15 |
| M1-055 rule at 1.25 spacings, limiter (evaluated) | 0.38 | 0.21 | 0.14 |
| S, with or without its reset (evaluated) | 0.44 | 0.28 | 0.15 |
| D (run) | 0.17 | **-0.30** | **-0.46** |
| D, no-penetration (run) | 0.25 | 0.26 | 0.27 |

- The wall's-speed rule lets liquid closest to the wall, in our code and most of all in D. A reset or the M1-055 rule gives most of the distance back.
- Without the limiter every rule of ours stops the particle within 0.03 spacings: the damping does it, not the rule.
- D's correction mirrors the speed at 0.25 spacings above the wall. It works, but the particle is then thrown into the liquid (2 to 3 spacings up after 30 ms). It does nothing for liquid that is already inside and at rest.

## Proposals (LLM-built; the planner decides)

| term | proposal |
| --- | --- |
| side of the limiter | **keep ours**: test 4, and the paper |
| damping at a sliding wall | **adopt the reference**: only motion along the normal, as M1-056 does |
| its direction, n or e | **test further**: one jet or splash run with each, after M1-056 is settled |
| density reset | **test further** in our solver: the M1-055 jet with the wall's-speed rule, limiter and a reset every 10 steps; read liquid in the plate, wall gap and pressure layer. Not to be adopted from this test: the cost in stirred liquid is open |
| density rate at walls | **keep ours** (both rules) until that run. Then choose together with the reset, as S and D each pair their rule with a safeguard |
| no-penetration correction of D | **test further**, only if the reset fails |
| pressure force, viscosity, liquid density rate | **keep ours**: equal |

## Corrections to the term map

1. Too dense at 0.3 spacings deep: 5 to 12 %, not 5 to 9 %. 2. The no-penetration correction of D mirrors the speed at 0.25 spacings above the wall; it does not first reduce it. 3. The sign of the limiter in S is settled as far as reading and evaluation can.

## Limits

- One spacing, sound speed and box per test; one run each (three seeds for the disturbed box). S has its own smoothing length, 1.3 spacings; 1.5 is in the tables.
- S takes a fixed reference speed of a tenth of the sound speed, so it resets about every 0.33 ms. In the layer cases liquid moves at up to 0.36 of the sound speed, outside what any of these schemes is made for.
- D has density diffusion and its own time step, so its runs compare whole schemes, not one term. Force on the floor was not read from it.
- Our update order is the old one everywhere (test 1 is M1-060). A reset was never run in the solver itself.

## Log

- The rules were not changed. Faults in these tools, found and repaired: the disk needed 10 layers along its axis instead of 8; case names with a dot broke GenCase; the turning disk first stood still, because a body has no speed at exactly t = 0 and the probe took one step instead of two (those six pairs were run again before any was used); spray above the upper wall edge was first counted as liquid in walls.
- **Seen on the way, not repaired (out of scope):** `crates/particlesimulation/tests/gpu_wall_density.rs` (M1-047) reads its moving walls at t = 0 as well, where their speed is zero. Its "moving" cases therefore test walls at rest. Test 3 here compares the old rule on a turning disk with the formula; the wall's-speed rule on a moving wall is not covered by a run.
- Device time about 51 minutes on a shared RTX A2000, all under leases.

## Repeat

```sh
cargo build --release --manifest-path validation/runs/M1-059/ours/Cargo.toml
# set M1059_OURS (that binary), M1059_RAW (a folder outside the repository), DSPH (DualSPHysics v5.4.0); then in this folder
./gpu.sh 5m check python3 check.py
python3 compare.py host
./gpu.sh 45m runs python3 compare.py gpu
python3 compare.py && python3 report.py
```

The last line was run twice on the same raw files: identical output.

**Input rewritten on 2026-12-13** (M1-071, LLM-built), values unchanged. `case()` in `dsph.py` now builds the file from our own structure; the recorded runs used the old text, which is in the git history.
How equality was shown: GenCase makes byte-identical particles and normals from both, for box and plate, with and without `NoPenetration`.
`dsph.run` on the CPU with one thread gives byte-identical frames: box 0.01 s (330 steps), plate 0.005 s (166 steps), each with and without `NoPenetration`. The recorded runs were not repeated.
