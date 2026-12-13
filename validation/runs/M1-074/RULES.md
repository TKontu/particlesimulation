# M1-074 step 1: rules, fixed before the checks

LLM-built (R26/A3 executor, Claude); no expert has reviewed it. A later change needs a dated note at the end.
Question: does the profile `scheme_profile: "dualsphysics_like"` do on small setups what DualSPHysics 5.4 does, so that it can go onto the splash case? No splash run is made here.

## Known when this was written

- The stored results of M1-001, M1-056 and M1-059, so the checks are not blind. No check had been run with the profile.
- Device and host agree on the profile's terms (`tests/gpu_mirror_point.rs`), and the 18 older kernels compile to the same code as before ([same_kernels.json](same_kernels.json)).
- Premises 1 and 2, host only ([premise.json](premise.json), oil at rest, 4 and 2 mm). Normals and depths are good enough: **true**. No mirror point of disk or tank lies in a solid, also not at edges and corners, and the middle layer of the 4 mm tank wall looks at its own side.
  Some housing points lie inside the tank (256 / 544 of those that oil can feel); oil is still within their reach. Some points see little oil and use the fallback (housing 620 / 1267, disk 104 / 112, tank 128 / 272).
- M1-056 and its layer model: without numerical friction the drag of the ring is 0.45 at 4 mm and 0.75 at 2 mm. DualSPHysics, read by the same rule (M1-058): 0.42 and 0.75.

## Checks and limits

One run per setup. Settings are those of the earlier record plus the profile; options the profile refuses are taken out.

| check | setup | limit, and where it is from |
| --- | --- | --- |
| **1 still water** | `cases/hydrostatic/tank_h40.json`, 1.5 s | the acceptance of the case: pressure within 2 % at three depths, fastest water at most 0.01 sqrt(gH) = 9.90 mm/s, none lost |
| **2a liquid in the floor** | M1-059: one particle between four, and a whole layer, 0.3 spacings deep, 0.03 s | same outcome as DualSPHysics: pushed out or not. Height at the end **equal** within 0.05 spacings |
| **2b still box** | M1-059: lattice, and 10 % disturbed (seed 1), 0.1 s | "small false pressure" of M1-059: lowest layer at most 255 Pa, floor force within 5 % of the weight; no more liquid in walls than DualSPHysics (0 and 1) |
| **5 particle against the floor** | M1-059: 0.2, 1 and 2 m/s, alone and in still liquid | same outcome as DualSPHysics: goes below the surface or not, is below it at the end or not. Greatest depth **equal** within 0.05 spacings |
| **ring** | M1-056: start-up in a closed ring at 4 and 2 mm, 28 ms | drag over the first 14 ms between 0.75 and 1.25 of the exact value |

- The DualSPHysics values are those stored in `validation/runs/M1-059/summary.json`; it is not run again. Its speeds are given beside ours, without a limit.
- Each line gets "met" or "not met", per setup. "Equal" and "same outcome" are given separately.
- **A run that stops, or misses a limit, is a result.** Nothing is tuned and nothing is repeated with another setting. Reruns only for a lost lease or a fault in these tools, logged in NOTES.md.

## Expected

- Ring: 0.42 to 0.48 at 4 mm, so **not met**, and 0.72 to 0.80 at 2 mm, on the edge of the band. Results outside these ranges speak against the layer model or the code.
- 2a, 2b and 5: the same outcomes where the walls decide, not always equal numbers: pressure law, time stepping and softening differ.
- Still water: without Riemann dissipation only density diffusion and viscosity damp. The residual speed is the open point.

## What the results mean

| result | then |
| --- | --- |
| checks 1 and 2b met, outcomes of 2a and 5 the same | the profile does what it should; the splash runs of step 2 can start |
| ring at 4 mm too low, as expected | a property of this set of terms, shared with DualSPHysics; the 4 mm splash run is a direction only |
| ring at 2 mm outside 0.65 to 1.25 | something other than the known terms acts: find it before step 2 |
| check 1 or 2b not met | the planner decides before step 2: the profile does not hold liquid at rest well enough |
| an outcome of 2a or 5 differs | named, with the remaining difference most likely behind it; step 2 may still start, with the leak watched |

## Also measured

- **Profile off:** one earlier setup with this code and with the base revision, every field and number compared except times, paths and revision. It must be the same.
- **Cost:** the same case with and without the profile, in alternation, only while no other run is on the card. Otherwise reported as not measured.
