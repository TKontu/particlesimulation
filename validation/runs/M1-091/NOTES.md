# M1-091: the splash case in DualSPHysics to 0.30 s at 2 mm, with NoPenetration

LLM-built (R26/A20 executor), not expert-reviewed. Both spacings ran to 0.30 s on a leased RTX A2000. DualSPHysics is a comparison and not the truth: agreement does not prove real flow, a difference does not prove which is wrong. No flow is compared with the measured one (F047). No limit is changed here. Rules: [RULES.md](RULES.md), committed before the runs; our side at 2 mm from 0.165 to 0.30 s was known beforehand (M1-081, M1-086).

## Answer

**By the rules: cannot be told.** DualSPHysics with `NoPenetration` on is **not clean enough** in any window at 2 or 4 mm, so it is not used for or against the 50 % limit. Even before that check, cover, gap and sinking are all **cannot be told** in the 2 mm late window (0.165 to 0.30 s).

- **Oil in the disk and walls is gone:** `NoPenetration` cut oil deeper than half a spacing in the disk and walls to **0.0 mL** in every window at both spacings (down from 2.7 to 4.5 mL at 2 mm and 14 to 30 mL at 4 mm without the option). Total oil in the disk fell from 4.6 to 0.002 mL at 2 mm (0.10 to 0.145 s) and from 18.5 to 0.003 mL at 4 mm (0.165 to 0.30 s).
- **Clumps near the disk stayed:** **53 to 56 %** at 2 mm and **55 to 62 %** at 4 mm (about the same as the 45 to 51 % without the option; limit 10 %; ours 0.1 to 0.3 %).
- **Fast oil and excluded oil grew sharply after 0.15 s:** in the 2 mm late window, oil faster than twice the rim speed (16.9 m/s) averages **17.0 mL** (limit 0.1 mL, fastest 54 m/s), and **6.2 %** of all oil is excluded by 0.30 s (170 mL; limit 1 %). At 4 mm late, **72 mL** moves faster than twice the rim speed and **17.7 %** is excluded by 0.30 s (470 mL).
- **The bath empties and cover collapses late:** at 2 mm, cover starts near 63 to 67 % (0.10 to 0.20 s) and then drops to **24 %** by 0.30 s as the bath on the entry side sinks by **15 mm** without missing oil (mean 9.3 mm over 0.165 to 0.30 s; ours 4.2 mm). At 4 mm, cover falls to **0.6 %** and the entry side sinks by **38 mm** by 0.30 s.
- **Ours passes all clean-enough checks** in every window at both spacings (at 2 mm late: 0.12 mL deep in disk and walls, 0.12 % clumps, 0.0 mL above twice the rim speed, fastest 9.7 m/s).

seen: [summary.json](summary.json), [cover.png](cover.png), [cut.png](cut.png).

![Cut through the middle of the disk at 2 mm. Top, 155 ms: without the option, fast oil sits inside the disk; with NoPenetration on, the disk is clean and oil hugs the rim. Bottom, 280 ms: in ours the bath has sunk modestly on the left and a film stays on the rim; in DualSPHysics with the option on, the bath is lower and ragged, with fast clumps thrown left](cut.png)

## Clean enough to be used

Rules of [RULES.md](RULES.md). All four must hold over the window. In ours, oil that came through the window is on its way back and is not excluded.

| check (limit) | 2 mm late, ours | 2 mm late, DualSPHysics on | 4 mm late, DualSPHysics on | 4 mm late, DualSPHysics off |
| --- | --- | --- | --- | --- |
| oil excluded by end (at most 1 %) | n/a | **6.2 %** (fail) | **17.7 %** (fail) | **2.6 %** (fail) |
| oil deep in disk and walls, mean (at most 1 mL) | 0.12 mL (pass) | 0.0 mL (pass) | 0.0 mL (pass) | **29.8 mL** (fail) |
| clumps near the disk, mean (at most 10 %) | 0.12 % (pass) | **55.6 %** (fail) | **62.1 %** (fail) | **46.4 %** (fail) |
| oil over twice rim speed, mean (at most 0.1 mL) | 0.0 mL (pass) | **17.0 mL** (fail) | **72.1 mL** (fail) | **8.2 mL** (fail) |
| **clean enough** | **yes** | **no** | **no** | **no** |

DualSPHysics with the option also fails clumps and fast oil in the early windows (2 mm 0.10 to 0.145 s: 52.7 % clumps, 0.36 mL over twice rim speed; 4 mm 0.10 to 0.145 s: 54.8 % clumps, 0.68 mL). Ours passes in all five windows.

## What NoPenetration did (same windows, off -> on)

*Less* when at most half, *more* when at least twice, otherwise *about the same*.

| measure | 2 mm, 0.10-0.145 s | 2 mm, 0.15-0.155 s | 4 mm, 0.10-0.145 s | 4 mm, 0.165-0.30 s |
| --- | --- | --- | --- | --- |
| oil in the disk [mL] | 4.55 -> 0.002 (**less**) | 6.19 -> 0.003 (**less**) | 6.53 -> 0.0 (**less**) | 18.5 -> 0.003 (**less**) |
| deep in disk / tank wall / housing [mL] | 2.7 / 0.03 / 0.01 -> 0 / 0 / 0 (**less**) | 4.2 / 0.14 / 0.19 -> 0 / 0 / 0 (**less**) | 2.5 / 10.6 / 1.1 -> 0 / 0 / 0 (**less**) | 11.1 / 13.9 / 4.8 -> 0 / 0 / 0 (**less**) |
| clumps near the disk [%] | 50 -> 53 (about the same) | 51 -> 53 (about the same) | 45 -> 55 (about the same) | 46 -> 62 (about the same) |
| oil out of the run, mean [mL] | 0.62 -> 0.15 (**less**) | 2.93 -> 2.84 (about the same) | 0.13 -> 0.31 (**more**) | 25.2 -> 157 (**more**) |
| fastest oil [m/s] (rim: 8.4) | 42 -> 26 (about the same) | 46 -> 48 (about the same) | 27 -> 29 (about the same) | 49 -> 53 (about the same) |
| oil over twice rim speed [mL] | 1.26 -> 0.36 (**less**) | 2.79 -> 4.23 (about the same) | 0.40 -> 0.68 (about the same) | 8.23 -> 72.1 (**more**) |

## Side by side (ours / DualSPHysics with NoPenetration)

Same functions, arc and windows as M1-089, plus the new late window at 2 mm. First number ours, second DualSPHysics with the option on.

| | 2 mm, 0.10-0.145 s | 2 mm, 0.15-0.155 s | **2 mm, 0.165-0.30 s** | 4 mm, 0.10-0.145 s | 4 mm, 0.165-0.30 s |
| --- | --- | --- | --- | --- | --- |
| **cover, first layer [%]** | 53 / 63 | 47 / 67 | **41 / 54** | 57 / 64 | 52 / 35 |
| lowest to highest in window [%] | 49-56 / 57-69 | 47-48 / 63-70 | **35-50 / 24-70** | 52-62 / 56-74 | 41-61 / 1-75 |
| with oil up to 1 spacing inside disk [%] | 55 / 63 | 49 / 67 | **45 / 54** | 58 / 64 | 54 / 35 |
| patches covered within 1.5 spacings [%] | 80 / 69 | 68 / 73 | **62 / 57** | 67 / 53 | 56 / 28 |
| **word (cover)** | cannot be told | cannot be told | **cannot be told** | cannot be told | cannot be told |
| **gap: outer minus middle [points]** | 15 / -19 | 30 / -6 | **40 / 2** | 12 / -34 | 20 / -17 |
| **word (gap)** | only in ours | only in ours | **cannot be told** | cannot be told | only in ours |
| **entry side sinks by [mm]** | 0.5 / 1.3 | 1.5 / 2.8 | **4.5 / 13.1** | 0.1 / 1.3 | 3.4 / 24.9 |
| without missing oil [mm] | 0.4 / 1.0 | 1.2 / 2.1 | **4.2 / 9.3** | 0.1 / 1.2 | 3.0 / 20.2 |
| **word (sinking)** | cannot be told | the same in both | **cannot be told** | only in DualSPHysics | cannot be told |
| oil missing, as level [mm] | 0.1 / 0.3 | 0.3 / 0.7 | **0.3 / 3.9** | 0.0 / 0.1 | 0.4 / 4.8 |
| clumps near the disk [%] | 0.1 / 53 | 0.2 / 53 | **0.1 / 56** | 0.3 / 55 | 0.2 / 62 |
| fastest oil [m/s] (rim: 8.4) | 9.5 / 26 | 9.7 / 48 | **9.7 / 54** | 5.7 / 29 | 7.6 / 53 |
| speed in the first layer [m/s] | 3.6 / 5.4 | 3.7 / 5.4 | **3.6 / 5.9** | 2.6 / 5.0 | 2.8 / 7.2 |

Why cover is "cannot be told" at 2 mm late even without the clean-enough check: the first layer falls from 70 % to 24 % over the window, so the first half says *lower in ours* and the second half *the same in both*, while covered patches are already lower in DualSPHysics (57 % against 62 %) because its clumped oil counts twice in the first layer and once in patches.

![Cover of the dipped rim, level of the entry side without missing oil, oil in the disk, and clumps near the disk, at 2 and 4 mm. With NoPenetration on, oil in the disk stays at zero, clumps stay above 50 %, and after 200 ms the bath sinks steeply and cover collapses](cover.png)

## Spread of the bath to 0.30 s (`split.py`)

Mean share of the fixed region [%] over each window (ours / DualSPHysics with `NoPenetration` on):

| window | missing (`loss`) | spread (particles further apart) | surface below 60 mm | holes | edge |
| --- | --- | --- | --- | --- | --- |
| 2 mm, 0.10-0.145 s | 0.40 / 0.32 | 0.19 / -0.04 | 0.00 / 0.00 | 0.11 / 0.16 | -0.04 / -0.04 |
| 2 mm, 0.15-0.155 s | 0.02 / 0.39 | -0.27 / -0.13 | 0.00 / 0.03 | 0.15 / 0.29 | -0.04 / -0.04 |
| **2 mm, 0.165-0.30 s** | **0.62 / 1.93** | **0.06 / -0.03** | **0.00 / 1.46** | **0.16 / 0.46** | **-0.04 / -0.04** |
| 4 mm, 0.10-0.145 s | 1.68 / 2.11 | 0.11 / 0.14 | 0.00 / 0.45 | 0.00 / 0.07 | 1.35 / 1.35 |
| 4 mm, 0.165-0.30 s | 2.55 / 17.7 | 0.08 / 0.76 | 0.09 / 14.8 | 0.18 / 1.05 | 1.35 / 1.35 |

At 2 mm to 0.30 s, deep-bath spread is near zero in both codes (0.06 % in ours, -0.03 % in DualSPHysics). The 1.93 % loss in DualSPHysics at 2 mm late (and 17.7 % at 4 mm late) is almost all the fallen surface (`surface`: 1.46 % and 14.8 %), not particles standing further apart. Consistent with M1-089, the spread fault in our solver starts after 0.30 s.

## Recommendation (LLM-built; the planner decides)

By the outcome table in [RULES.md](RULES.md) (`clean enough = no`, any word):

- **Dipped rim at least 50 % covered: drop as a gate, keep as a report.** DualSPHysics cannot supply a source for this limit, even with `NoPenetration` on, and no further run of it is proposed. The limit has no source outside this project (M1-089) and none in sight. Let checks that have a source decide M1-035.
- **Basis of this recommendation:** the missing source, **not** a finding that our 41 % cover is right.

## Runs and premises

- **Premises:** all three true before the runs (details in [RULES.md](RULES.md)). `analyse91.py` checked again that the start particles of `with` and `without` are equal and that all published M1-089 numbers repeat (`published_numbers_of_m1_089_repeated: true`). Both `start.json` checks passed (`pass: true`). Both `Run.out` logs show `Boundary="mDBC"`, `SlipMode="No-slip"`, `No Penetration=True`, `TimeMax=0.3`, `Finished execution (code=0)`.
- **Runs on a leased RTX A2000:**
  - `splash_mdbc_4mm`: exit 0, reached 0.3000 s (121 frames), 4228 s wall, 154 MiB peak device memory, not ended by us. Mean oil in the disk from 0.10 to 0.30 s was far below the run without the option, so 2 mm went ahead.
  - `splash_mdbc_2mm`: exit 0, reached 0.3000 s (121 frames), 8597 s wall, 314 MiB peak device memory, not ended by us.
- **Forecast check:** right that `NoPenetration` cuts oil in the disk to less than half, clumps stay above 30 %, fast oil stays, the run is not clean enough, and gap is cannot be told; cover mean (54 %) fell in the 30 to 60 % band. Wrong on the side effect: excluded oil and fast oil grew much worse after 0.15 s, and the entry side sank 9.3 mm rather than 2 mm.

## Limits

- One run per code and spacing. Only `NoPenetration` was changed; other DualSPHysics options and the dynamic boundary were not tried.
- DualSPHysics is a comparison, not the truth. No flow is compared with the measured one (F047).
- Our 2 mm numbers from 0.165 to 0.30 s were known when the rules were written.

## Raw data, not in git

File-by-file SHA-256 manifest for the new DualSPHysics runs: [raw_sha256.txt](raw_sha256.txt) (254 files, no local paths).

SHA-256 over the list of frame SHA-256 digests, one per line, in order of name:

| series | files | SHA-256 |
| --- | --- | --- |
| M1-091, DualSPHysics 2 mm (`NoPenetration` on) | 121 | `1813310233bcba81dcb3569b24ed255824f8139a4a395eb02d750b88813ba23c` |
| M1-091, DualSPHysics 4 mm (`NoPenetration` on) | 121 | `3c6b0a7d37839b24f4c02f8a232497dc9c50c262baf3ad46037e311c30bda6a3` |
| M1-058, DualSPHysics 2 mm (`NoPenetration` off) | 64 | `a63c7ba631e9dc878b05b42833cc2210c5749dbbe0a881ea3b76ca5565a85004` |
| M1-058, DualSPHysics 4 mm (`NoPenetration` off) | 121 | `64d132c1c4bd1fdc8e6ac86fdbab2f8209027c31780013ae447c05a0380a3c06` |
| M1-081, ours 2 mm, to 0.30 s | 61 | `3ced1e63a99f49721c6ef9ac9a5facdd1b5e12ef076be32444ebde6bf8329633` |
| M1-086, ours 4 mm | 121 | `fc856e293a8c09392c93b5ae8eeba59012fed14ac90e854e0ecaf142ef643b3c` |

## Reproduce

```sh
# DualSPHysics v5.4.0 (outside program, set DSPH); solve under a gq RTX A2000 lease
validation/runs/M1-091/run91.sh prepare 4 on 0.30 OUT_DIR
validation/runs/M1-091/run91.sh solve   4 OUT_DIR 21600
validation/runs/M1-091/run91.sh finish  4 OUT_DIR
validation/runs/M1-091/run91.sh prepare 2 on 0.30 OUT_DIR
validation/runs/M1-091/run91.sh solve   2 OUT_DIR 21600
validation/runs/M1-091/run91.sh finish  2 OUT_DIR

# Analysis: numpy, scipy, matplotlib, numba; no GPU; about 5 min with 4 processes
python3 validation/runs/M1-091/analyse91.py OUT_DIR RAW_OF_M1_058 RAW_OF_M1_081 RAW_OF_M1_086
```

The analysis was run twice, with identical `summary.json`, `cover.png` and `cut.png`.
