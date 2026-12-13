# M1-074 step 2: rules, DRAFT. Not in force until the planner commits them as rules

LLM-built (R26/A3 executor, Claude), not expert-reviewed. No run has been made with these cases. No flow is compared with the measured one.
Question: with the whole profile, does the 2 mm splash case run to 0.30 s with enough oil on the disk and none in the walls?

**Read [the notes of step 1](../NOTES.md) first.** The ring failed with this profile at both spacings, and in DualSPHysics too. By the rules of step 1 the reason must be found before step 2; whether the finding there is enough is the planner's decision.

## Cases

[profile_4mm.json](profile_4mm.json), 0.15 s, and [profile_2mm.json](profile_2mm.json), 0.30 s, made by `make_splash.py`. Geometry, oil, times and sampling are those of M1-064; instead of its scheme options only `scheme_profile` and single precision.
Sound speed 100 m/s and speed limit 10 m/s are unchanged. Start states checked without a step: 41 510 and 344 068 oil particles, none in a solid, level as stated, every wall particle with a normal.
One run per spacing, 4 mm first. 2 mm runs whatever 4 mm shows. A stop is a result; nothing is tuned or repeated with other settings.

## Limits (M1-064, unchanged; clumps near the disk added by the planner in round 52)

| measure | limit |
| --- | --- |
| reaches the end | 0.15 s at 4 mm, 0.30 s at 2 mm |
| filled share of the first layer on the disk, from 0.10 s and in the last frame | at least 50 % |
| dipped rim, on average and in the last state | at least 50 % |
| torque on the disk from 0.10 s | at least 0.10 N m |
| oil at the window | at least 1 mL |
| deepest oil in a wall | at most 0.5 spacings |
| clumps, all oil and near the disk | below 5 % |
| false pressure in the bath, mean / scatter | at most 200 Pa either way / at most 881 Pa |
| spread of the bath | at most 2 % |

Read with the code of M1-064, with the disk centre of each spacing (y = 0.1364 m at 4 mm, 0.1384 m at 2 mm).

## Known before the runs

- **Expect oil in the disk and fast particles.** In step 1 DualSPHysics itself passed 10 m/s in the ring, and in M1-058 its splash run had oil in the walls and oil at 40 to 70 m/s. With our speed limit that is a stop.
- The ring starts at full speed at once; the splash disk takes 0.1 s. The pull of the turning wall grows with the square of the speed, so it is at its full size only from 0.10 s. A stop, if it comes, is most likely then.
- Without shifting clumps are likely (M1-072: 38 % near the disk once shifting was off at walls).

## What the results mean (2 mm decides)

| 2 mm | then |
| --- | --- |
| all limits met | the profile is a candidate; M1-035 is decided with the planner |
| stops | the terms of DualSPHysics do not cure the stop under our speed limit. Say whether the fast particle was in oil under tension |
| reaches the end, oil in walls | a wall rule against passing through comes first |
| reaches the end, clumps over the limit | the missing shifting costs too much; tensile control comes first |

## Cost and memory, forecast

Estimate, not measured: no splash step was made. Base: M1-064 on an RTX A2000, 12 to 24 ms per step at 4 mm and 106 to 139 ms at 2 mm (with the second density pass already in).
Added for the mirror point: 0.6 us per wall particle that oil can feel, from the ring of step 1 (6.5 ms more for 10 908 wall particles; this includes the second pass, so it is on the high side), times 21 906 and 83 160 of them at rest.

| case | steps | ms per step | time | memory |
| --- | --- | --- | --- | --- |
| 4 mm, 0.15 s | 11 000 | 25 to 37 | 5 to 7 min | about 0.1 GB |
| 2 mm, 0.30 s | 44 000 | 155 to 190 | **1.9 to 2.3 h** | 0.4 to 0.6 GB |

Memory is that of the M1-051 records (98 and 363 to 619 MiB); the profile adds none. Spray makes more wall particles feel oil, so plan 3 h for 2 mm. Both fit an RTX A2000.
