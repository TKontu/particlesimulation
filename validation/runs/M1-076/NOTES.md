# M1-076: does the stop depend on sound speed, time step or shifting?

LLM-built (R26/A5 executor, Claude), not expert-reviewed. 2 mm, one run per setting. No flow is compared with the measured one. Rules: [RULES.md](RULES.md), committed before the runs (706ad59).

## Answer

- **How much is chance? A lot.** A change of 2 % in the time step, which should mean nothing, moves the stop from 0.162 to 0.144 or 0.167 s. That is nearly the whole range of the five earlier stops (0.139 to 0.164 s). **So those five runs cannot be ranked by when they stopped.**
- **Sound speed: no more than chance.** Oil passes 10 m/s at 0.142 and 0.140 s.
- **Time step: not shown.** Half the step gives 0.190 s (undecided), a quarter of it 0.151 s (chance). A smaller step does not cure the stop.
- **Shifting: yes at 4, the stop comes earlier** (0.107 s). At 0 and 1 no more than chance.
- **Does any setting reach 0.30 s? Two, both only because their speed limit is higher:** sound speed 168.6 and 240 m/s. Their oil passes 10 m/s like all others. By the rules that is not a cure, and both miss limits. No candidate.
- **M1-035 does not start on any of these.** None of the three settings cures the stop.

seen: [summary.json](summary.json).

![Time at which oil first passes 10 m/s for the ten settings, with the range of chance and of the five earlier stops behind, and the fastest oil against time for each factor. Only shifting 4 lies far outside, on the early side. With a higher sound speed the runs go on to 0.30 s while the fastest oil stays between 9 and 11 m/s](stops.png)

## Against chance

t10: when any oil first passes 10 m/s. Chance range 0.144 to 0.167 s, width 23 ms. "Moves the stop" needs t10 before 0.121 or after 0.191 s.

| run | changed | step [us] | t10 [s] | against the base [ms] | ends [s] | word |
| --- | --- | --- | --- | --- | --- | --- |
| base (M1-065) | - | 6.82 | 0.162 | - | stopped 0.162 | chance range |
| `cfl0245` | cfl 0.245 | 6.68 | 0.144 | -18 | stopped 0.144 | chance range |
| `cfl0255` | cfl 0.255 | 6.95 | 0.167 | +6 | stopped 0.168 | chance range |
| `shift0` | shifting 0 | 6.82 | 0.154 | -8 | stopped 0.154 | not more than chance |
| `shift1` | shifting 1 | 6.82 | 0.140 | -21 | stopped 0.140 | not more than chance |
| `shift4` | shifting 4 | 6.82 | **0.107** | -54 | stopped 0.107 | **moves the stop, earlier** |
| `cfl0125` | cfl 0.125 | 3.41 | 0.190 | +29 | stopped 0.190 | undecided |
| `cfl00625` | cfl 0.0625 | 1.70 | 0.151 | -11 | stopped 0.151 | not more than chance |
| `c168` | c0 168.6 m/s | 4.04 | 0.142 | -19 | **0.30**, limit 16.9 m/s | not more than chance |
| `c240` | c0 240 m/s | 2.84 | 0.140 | -22 | **0.30**, limit 24 m/s | not more than chance |

- **`cfl0125` missed "moves the stop, later" by 0.3 ms.** We do not read it as an effect, because the still smaller step falls back into chance.
- **`shift4` is one run.** Three runs give a thin picture of chance, and one lone particle decides each stop. `c168` had a similar lone climb, to 9.4 m/s at about 0.105 s, with normal shifting. So "earlier" is what the rule says, not a law.
- A higher sound speed also shortens the step. Neither moves the stop, so nothing has to be told apart.

## Against the limits

Means from 0.10 s; for a stopped run up to the stop. Bold: misses its limit.

| | limit | base | `cfl0245` | `cfl0255` | `shift0` | `shift1` | `shift4` | `cfl0125` | `cfl00625` | `c168` | `c240` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| filled share, mean / last [%] | 50 | 56 / 53 | 58 / 56 | 57 / 57 | **44 / 48** | 53 / 52 | 66 / 66 | 56 / 50 | 56 / 54 | 52 / 51 | 52 / **47** |
| dipped rim, mean / last [%] | 50 | **39 / 34** | **41 / 41** | **41 / 41** | **32 / 31** | **34 / 36** | **48 / 46** | **39 / 36** | **40 / 38** | **37 / 34** | **38 / 30** |
| torque [N m] | 0.10 | 0.170 | 0.175 | 0.170 | 0.152 | 0.166 | 0.218 | 0.166 | 0.169 | 0.159 | 0.161 |
| at the window [mL] | 1 | 14.2 | 10.0 | 13.6 | 10.4 | 7.3 | **0** | 17.9 | 11.5 | 39.1 | 41.5 |
| deepest oil in a wall [spacings] | 0.5 | **1.00** | **0.99** | **0.99** | **0.92** | **0.99** | **1.04** | **1.00** | **1.00** | **1.00** | **1.00** |
| clumps near the disk [%] | 5 | 0.1 | 0.2 | 0.2 | **44** | 1.2 | 0.1 | 0.1 | 0.1 | 0.1 | 0.2 |
| clumps, all oil [%] | 5 | 0.02 | 0.02 | 0.02 | 1.6 | 0.04 | 0.01 | 0.02 | 0.02 | 0.05 | 0.05 |
| spread of the bath [%] | 2 | 0.5 | 0.5 | 0.5 | 0.6 | 0.5 | 0.5 | 0.6 | 0.5 | 0.9 | 1.0 |
| false pressure, mean / scatter [Pa] | 200 / 881 | -7 / 159 | -23 / 146 | -26 / 115 | -17 / 121 | -11 / 132 | -32 / 153 | -21 / 124 | -22 / 162 | -18 / 138 | 8 / 165 |

- **Two faults stand in every run: the dipped rim is less than half covered, and oil gets 0.9 to 1.0 spacings into a wall.** None of the three settings touches them.
- Without shifting the oil clumps, as in M1-072. Shifting 1 is already enough to prevent that.

## What the two long runs show (added after the runs, no role in the verdict)

They reach 0.30 s with suction everywhere and with no oil taken out, so they show what comes after the usual stop.

| fastest oil [m/s], median / largest | 0.10 to 0.15 s | 0.15 to 0.20 s | 0.20 to 0.25 s | 0.25 to 0.30 s |
| --- | --- | --- | --- | --- |
| `c168` | 9.3 / 10.0 | 9.7 / 10.9 | 9.8 / 10.4 | 9.9 / 10.7 |
| `c240` | 9.2 / 10.0 | 9.6 / 10.4 | 9.9 / 10.5 | 9.7 / 10.6 |

- **The speed does not run away.** The fastest oil stays between 9 and 11 m/s to the end, typically 9 to 18 % above the rim speed (8.43 m/s) and 30 % at the peak. In the stored states 0.2 particles on average are above 10 m/s.
- **That explains the scatter:** the fastest oil hovers just below 10 m/s, and the run stops when one particle happens to cross it. The time of the stop is therefore a poor measure of a change. How much oil is above 9 m/s is a better one to try; it needs its own rule.
- The oil is still too fast. Our guess from M1-068 and M1-073, suction on lone particles, was not tested again here.
- The disk goes on losing oil and torque: 0.18 N m after 0.10 s, 0.15 N m at the end. Both stay above the limit of 0.10.

## For M1-035 (LLM-built; the planner decides)

1. **It does not start.** Filled rim and oil in walls miss their limits whatever the stop does. The stop is a fault of neither the step nor the sound speed, at the values tried.
2. **Earlier verdicts stand, but their order by stop time does not.** M1-064, M1-068, M1-072 and M1-073 all stopped; that one lasted longer than another says nothing. The stop of M1-077 (0.080 s) lies well outside the chance measured here.
3. **Judge the next change by more than one run, or by a measure other than the stop.** One run against one run can be 23 ms apart by chance.
4. **Not proposed: a higher sound speed as the cure.** It lets the run live with the fault. But the two runs suggest that a fixed limit 19 % above the rim speed is tight for this case. By [decision 0018](../../../docs/decisions/0018-runaway-oil-and-raw-outputs.md), made while this sweep ran, oil above the limit is now taken out and counted. [M1-081](../M1-081/NOTES.md) reached 0.30 s that way with 18 particles taken out. That agrees with what is seen here: few particles, no runaway of the whole flow, and the same two limits missed.

## The premises

All three true, see [RULES.md](RULES.md) and [premises.json](premises.json). The acoustic limit sets the step in every run; shifting 0 switches the shift off; the cap cuts next to nothing, at coefficient 4 at most 0.6 % of the first layer on the rim; the repository's pressure-wave test passes at every cfl used. The host copy of that test gives the same two pressures as the Rust test at cfl 0.25.

## Limits

- One run per setting. Chance is measured with three runs, and by changing the step, not by repeating one case.
- The sound speed also changes the numerical dissipation and the density diffusion. These are not told apart.
- For `c168` and `c240` t10 is at most 0.2 ms late (largest speed of every 50 steps).
- The runs used the solver of e73cce7, which holds M1-072 and M1-073. Each of these two repeated the stored 4 mm run byte for byte on its own; the two together were not checked that way, and the base was run on an older revision. Main has since gained the options of M1-074 and later; the runs were not repeated on it.
- SHA-256 as run: `kernels/wcsph.cu` 98596a1e5e53ae6df68083f4d3a231bd63c538ae9bf4a885765af8b0ab0408d6, `crates/particlesimulation/src/wcsph.rs` 6ce93dd9d95cf38c198177357050f39a05234c7cf06343e16aa1f91928059289, `scene.rs` beside it ed2b565ce931d967e24774f523293306ab25c88cc2483504ea4b924252f48c6d.
- Device time 12.0 h of 16 h on two RTX A2000, shared with other jobs; 46 to 153 ms a step, so the cost of the settings cannot be compared. All nine planned runs were made. The particle ledger closed on every step.
- Raw outputs: per run `record.json`, frames (csv), states and the last two full states. Name and SHA-256 of each: [raw_sha256.txt](raw_sha256.txt). They lie with the round's raw outputs of this item; [RAW_OUTPUTS.md](../../RAW_OUTPUTS.md) describes the data folder.

## Reproduce

```sh
python3 validation/runs/M1-062/make_cases.py . CASES_062
python3 validation/runs/M1-065/make_cases.py CASES_062 CASES_065
python3 validation/runs/M1-076/make_cases.py CASES_065 CASES
python3 validation/runs/M1-073/make_watch.py WATCH_SRC && (cd WATCH_SRC && cargo build --release)   # WATCH: the program, built at e73cce7
WATCH walls CASES_065/both_off_2mm.json WALLS_2MM.bin
python3 validation/runs/M1-076/premises.py CASES RAW_OF_M1_065 WALLS_2MM.bin
# under a gq lease on an RTX A2000, one lease per run
validation/runs/M1-068/run.sh WATCH CASES RAW REVISION cfl0245_2mm   # then cfl0255, shift0, shift1, shift4, c168, cfl0125, c240, cfl00625
# needs commits 2659dfe, 8f98e28, 8aaed46 and d4d2b07 in the repository
python3 validation/runs/M1-076/analyse.py RAW RAW_OF_M1_065 RAW_OF_M1_064 RAW_OF_M1_062 RAW_OF_M1_056 RAW_OF_M1_068 RAW_OF_M1_072 RAW_OF_M1_073 WALLS_2MM.bin
```
