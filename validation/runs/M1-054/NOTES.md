# M1-054: why the limiter stops the tank, and whether any option set passes with it (R25/A31)

LLM-built (R25/A31 executor, Claude); no expert has reviewed it. Rules (`RULES.md`) were committed before the screening (89c10af). No solver, default, case or limit was changed.
All tables: [tables.md](tables.md). Picture and plot: `failure.png`.

## Answer

- **No set passes.** All 16 sets with the limiter are "not kept". So no dam break was run.
- **Why the tank stops:** the solver takes the density rate from the velocity *before* the step. That amplifies sound waves. Today's full dissipation hides it; the limiter removes that damping, and the first
  layers of the emitted jet shake themselves apart.
- **Why the Couette torque is 4.6 % low:** the real viscosity gives 95.4 % of the torque in every split set. Today's defaults pass only because numerical dissipation adds 4.1 %.
- **The 160 mL/s tank is not a fair test with the limiter:** a jet in undisturbed free fall reaches the speed limit of 1.5 m/s there.

## Where the tank stops first

| run, limiter alone | first too-fast particle | place | pressure just before | neighbours | density |
| --- | --- | --- | --- | --- | --- |
| 55 mL/s | step 931 (0.042 s), first emitted layer | 5.3 mm below the emitter, 11 mm from the nearest wall, 73 mm above the liquid | +11.6 kPa | 54, no wall | 1051 kg/m3 |
| 160 mL/s | step 561 (0.026 s), first emitted layer | 4.4 mm below the emitter, 13 mm from the nearest wall, 56 mm above the liquid | +16.7 kPa | 48, no wall | 1074 kg/m3 |

With density diffusion as well: step 931 and 554, also in the first three layers. These are the stops of M1-032 step 1. Only two or three layers exist then. They swing against each other, with pressures up to
18 kPa where a falling jet should have almost none. Emitter spacing, walls and outlet play no part: the model below has no tank at all.

## The cause

`ps_wcsph_rates` computes acceleration and density rate from the same old state; `ps_wcsph_integrate` then applies both. For a sound wave that is a forward Euler step, which grows at about w^2 dt / 2.

| check | result |
| --- | --- |
| host model of the jet alone, same formulas, same order (`jet_model.py`) | stops at steps 931, 931, 561 and 554, as the solver does in all four runs; speeds agree to 5 digits |
| same model, density rate from the new velocity | no stop in 0.068 s in any of the four; pressure stays below 0.62 kPa |
| solver, time step as in the case / half / a quarter: growth rate, 1/s | 573 / 234 / 54 |
| forward Euler estimate without damping, 1/s | 706 / 353 / 177, so a steady damping of 120-133 is left |
| model with the new order | -142, so it decays |
| solver at 55 mL/s with half / a quarter of the time step | stops later, at 0.115 s / no stop in the 0.18 s that were run |
| solver at 160 mL/s with half / a quarter of the time step | stops later, at 0.033 s / at 0.104 s, then in free fall at 1.50001 m/s with no pressure swing |

- The waves swing in step across a thin sheet, so neighbours have nearly the same pressure and the pressure-jump term cannot damp them.
- Shown for the jet only. The same order is used everywhere, so it may also drive the remaining motion in still water and the dam-break stops. That was not tested.
- M1-001 saw a growing density pattern with the limiter and turned it off for that reason.

## The screening

D density diffusion 0.1, S shifting 2.0, N non-negative wall pressure, F tensile floor 0. One run per case.

| check | limit | today's defaults | 16 sets with the limiter |
| --- | --- | --- | --- |
| still water, pressure error | 2 % | 0.56 % | 0.73-0.82 %, all pass |
| still water, fastest particle | 9.9 mm/s | 0.03 mm/s | 6.2-8.6 mm/s pass; LF just over the limit, fails |
| Couette, profile error | 3 % | 0.23 % | 0.22-0.24 %, all pass |
| Couette, torque error | 3 % | 0.52 % | **4.6 %, all fail** |
| tank, 55 mL/s | bookkeeping | passes | **passes in the 4 sets with both S and F**; 12 stopped |
| tank, 160 mL/s | bookkeeping, floods | passes | **all 16 stopped** |

28 tank runs were stopped in all, 2 of them in M1-032 step 1. D and N change no verdict at 55 or 160 mL/s. No option changes the torque by more than 0.04 % of the exact value.

The four sets with S and F end the 55 mL/s run as "steady" after 6 s, where today's defaults flood. For information only: the discharge coefficient is 0.49-0.52. It is no check of this item.

### Three kinds of stop

Replays of the 26 new stops gave the same step every time, and the same particle in 25. In LNF at 55 mL/s several particles pass the limit in the same step and another one was named.

| sets | run | when and where | what |
| --- | --- | --- | --- |
| 8 without F | both | 0.025-0.042 s, first three layers, 1-6 mm below the emitter | the growing sound wave above |
| F without S | 55 mL/s | 0.27-0.28 s, in the jet a few mm below the emitter | density has fallen to about 300 kg/m3: the floor removes the pull that would bring it back. Particle volumes are then three times too large and the pressure-jump term passes its own stability limit (2.0-2.1, limit 2; 0.6-0.7 at the right density, [late_stop.json](late_stop.json)). Pressures jump to hundreds of kPa |
| F without S | 160 mL/s | 0.093 s, 1.3 mm below the first liquid level, where the jet lands | a particle of the second layer is thrown sideways to just above the limit (1.500-1.509 m/s); free fall would give about 1.2 |
| F and S | 160 mL/s | 0.099 s, falling jet, 39 mm above the floor | **free fall**: straight down at 1.500 m/s, where free fall from the emitter gives 1.496 |

So the floor hides the first fault and, without shifting, brings another. The four F-and-S runs stop without a visible defect in that particle, but their jets still hold tension of up to 22 kPa.
Whether they would pass with a higher limit cannot be told.

**Case check, not changed here:** `TankDrainCase::speed_scale` takes the larger of free fall from the tank top (1.44 m/s) and the emitter speed (1.11 m/s), not both together. Full fall to the outlet from the emitter gives
1.77 m/s, so the case rule "sound speed at least 10 times the speed" would need 17.7 m/s, not 15.

## Couette torque

Torque on the inner cylinder as a share of the exact value ([torque.json](torque.json)):

| set | real viscosity | numerical dissipation | mean pressure | total |
| --- | --- | --- | --- | --- |
| today's defaults | 95.39 % | 4.09 % | 0.00 % | 99.48 % |
| L, LD, LS, LSNF, LDSNF | 95.37-95.40 % | 0.01 % | 0.00 % | 95.39-95.41 % |

By the rule the cause is the dissipation term: it holds all of the change. But the limiter does what it should. **What is wrong is the 4.6 % that the viscous term lacks at the wall**, and that error is there with
today's defaults too. The total agrees with the solver's own load to 1e-13. Whether a finer spacing closes the gap was not tested.

## Proposals for the order of M1-032 (LLM-built, not decisions)

1. Fix the update order in the solver first, as an opt-in with its own item: density rate from the new velocity. The test exists: 55 mL/s with the limiter alone must pass step 931. Every result with the limiter may change.
   By decision 0013 (made while this ran) the order of the update should come from a reference code. M1-057 (merged meanwhile) reports that SPHinXsys updates velocity
   first and density from it, in half steps (docs/research/scheme-term-map.md).
2. Give the 160 mL/s case a sound speed that covers emitter speed plus fall, and correct `speed_scale`. Both sides of a comparison then need a new run. This is a case change and needs the planner.
3. Treat the viscous torque at the wall as its own question: one Couette run at half the spacing. Until then no set with the limiter can pass the 3 % limit, whatever else it has.
4. Then repeat this screening with few sets. Do not adopt limiter, shifting and floor together as they are: the floor hides the first fault and lets the density drift.
5. Density diffusion is no cure for the stops. It changed none of the verdicts here.

## Departures and limits

- Rules: none broken. No run was repeated to get a full one. `replay.py`, `growth.py` and `late_stop.py` are diagnoses added after the rules; the verdicts do not use them.
- LD was not run again: it is set C of M1-032 step 1 (d8e4130). Its two tank stops were found again here at the same step and particle.
- One run per case. The time-step runs change `cfl` in the case and belong to the exploration.
- The three premises of the assignment hold. The solver's own frames hold no density, so a small program on the unmodified library (`probe/`) read the states.
- Main was merged after the runs. It changes the scene case, the pool and one line of the tank case, not the solver kernel or the cases used here. Nothing was rerun on it.

## Run facts

Release binary of f9ea0a3, SHA-256 1d0af303..., one for all. RTX A2000, device 3, shared with another project's service. One run at a time, under leases of 2 GB, about 6.2 h in total; no RTX 3090.
Seen: `sets/` (every run and stop record unchanged), `stops.json`, `torque.json`, `jet_model.json`, `growth.json`, `late_stop.json`, [summary.json](summary.json).

```sh
# under a gq lease; RAW is a folder outside the repository
explore.sh PROBE RAW/explore L_q55 q55 400 48400 riemann_dissipation_limiter=true
python3 screen.py BINARY RAW regressions && ./torque.sh TORQUE_PROBE RAW/torque && python3 replay.py PROBE RAW
# no device
python3 analyse.py --check && python3 analyse.py --collect RAW && python3 analyse.py   # summary.json, tables.md; identical on rerun
python3 jet_model.py --out jet_model.json; python3 picture.py --collect RAW; python3 growth.py; python3 late_stop.py RAW; python3 picture.py
```
