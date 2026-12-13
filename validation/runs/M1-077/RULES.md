# M1-077: rules, fixed before the runs

LLM-built (R26/A6 executor, Claude), not expert-reviewed. A later change needs a dated note at the end. No flow is compared with the measured one.
This is step 2 of M1-074, from its [draft](../M1-074/splash/RULES-draft.md). Limits, outcome table and forecast are those of the draft.
Question: with the whole profile like DualSPHysics, does the 2 mm splash case reach 0.30 s, does enough oil stay on the disk, and does oil stay out of the walls?

## Planner decision

Step 2 starts although the ring of step 1 failed. DualSPHysics fails that ring the same way, so it is the set of terms and not our code, and the operator has ordered the runs (decision 0016). **A stop is the expected outcome, and a result.**

## Known when this was written: not blind

- All of M1-074 step 1. The ring failed at both spacings; at 2 mm it stopped at the speed limit.
- M1-065 (suction everywhere, shifting): 2 mm stopped at 0.162 s. M1-072 (no shifting at walls): 0.145 s, 38 % clumps near the disk.
- M1-073 (no-slip, cavitation floor): stopped at 0.150 s. Its fast oil got about two thirds of its push from suction between oil, one third from suction of the wall. The suction was a few kPa.
- M1-058: the DualSPHysics splash run had oil in the walls and oil at 40 to 70 m/s.
- No splash step has been made with the profile.

## Runs

[profile_4mm.json](../M1-074/splash/profile_4mm.json) to 0.15 s and [profile_2mm.json](../M1-074/splash/profile_2mm.json) to 0.30 s, unchanged, started side by side on two RTX A2000, one lease each. 2 mm runs whatever 4 mm shows.

- One run per spacing. Nothing is tuned, and nothing is repeated with other settings. Speed limit 10 m/s, sound speed 100 m/s, time step and geometry as before.
- A rerun only for a lost lease or a fault in these tools, logged in NOTES.md. At most 6 h of device time in all.
- Tool: the runner of M1-068, which reads the case through the product's parser here (`make_watch.py`).

## Limits (M1-064; clumps near the disk added by the planner)

| measure | limit |
| --- | --- |
| reaches the end | 0.15 s at 4 mm, 0.30 s at 2 mm |
| filled share of the first layer on the disk, mean from 0.10 s and last state | at least 50 % |
| dipped rim, mean from 0.10 s and last state | at least 50 % |
| torque on the disk, mean from 0.10 s | at least 0.10 N m |
| oil at the window | at least 1 mL |
| deepest oil in a wall | at most 0.5 spacings |
| clumps, all oil | below 5 % |
| clumps near the disk, mean from 0.10 s and last state | below 5 % |
| false pressure in the bath, mean / scatter | at most 200 Pa either way / at most 881 Pa |
| spread of the bath | at most 2 % |

- Read with the code of M1-064, each spacing with its own disk centre (y = 0.1364 m at 4 mm, 0.1384 m at 2 mm).
- Clumps near the disk as in M1-072: oil within two spacings of the disk with other oil nearer than half a spacing.
- A run that stops before 0.10 s has no mean from 0.10 s. Its last state is given instead and marked.
- Beside them, without a verdict: the stored runs of M1-065, M1-072 and M1-073, and the DualSPHysics run of M1-058 where a measure can be read from its frames.

## What the results mean (2 mm decides, 4 mm is a direction)

**Enough oil stays:** filled share, dipped rim and torque meet their limits and the run reaches the end. If it stops: "not shown", with the figures to the stop. **Oil stays out of the walls:** deepest at most 0.5 spacings.

| 2 mm | then |
| --- | --- |
| all limits met | the profile is a candidate; M1-035 is decided with the planner |
| stops | the terms of DualSPHysics do not cure the stop under our speed limit. Say whether the fast particle was in oil under tension |
| reaches the end, oil in walls | a wall rule against passing through comes first |
| reaches the end, clumps over the limit | the missing shifting costs too much; tensile control comes first |
| reaches the end, another limit missed | M1-035 does not start; that limit comes first |

## If a run stops: diagnosis, not a verdict

- The particle named by the solver and the others above 9 m/s in the last state, replayed from a saved state before the stop. If there are more than 40, the 40 fastest, and it is said.
- Work per mass of each term: pressure from oil and from wall, each split into push and suction (mean pressure of the pair above or below that of the air), viscosity from oil and from wall, gravity. Dissipation and shifting are off in the profile. **The sum must be the change of velocity the device made.**
- The wall acceleration in the mirror pressure: its part of the wall force, and what the suction of the wall would be without it at the same places and speeds. This is arithmetic on the same path, not a run without the term.
- "Under suction" means: over the replay, suction does more work than any other term. "From oil" or "from the wall" is the larger of the two.

## Expected

- Both stop, most likely soon after the disk reaches full speed at 0.10 s. The pull of the turning wall grows with the square of its speed.
- Oil deeper than 0.5 spacings in the disk. Clumps near the disk over 5 %, since nothing spreads the oil.

| case | steps | ms per step | time | memory |
| --- | --- | --- | --- | --- |
| 4 mm, 0.15 s | 11 000 | 25 to 37 | 5 to 7 min | about 0.1 GB |
| 2 mm, 0.30 s | 44 000 | 155 to 190 | 1.9 to 2.3 h | 0.4 to 0.6 GB |

Less if a run stops.

## Notes added later

2026-12-13, after both runs had stopped. **No limit above is changed.**

1. In the last state only the named particle is above 9 m/s at 2 mm, and one more at 4 mm. Added to the replay, without a role in the rule: the others above 7.5 m/s (two at 2 mm, three at 4 mm).
2. Added to the force sums: the same sums up to the first pressure above 100 kPa on the particle. At 2 mm a hard hit in the last 0.33 ms gives and takes 70 J/kg and hides what had made the particle fast.
3. Both runs stopped before 0.10 s, so every figure is of the last regular state, as written above. The comparison with other runs is made at the time of the stop.
