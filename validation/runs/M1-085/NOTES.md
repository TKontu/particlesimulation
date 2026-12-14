# M1-085: the 2 mm splash run goes on from 0.30 s to 1.0 s

LLM-built (R26/A13 executor), not expert-reviewed. One run. Rules: [RULES.md](RULES.md), committed before the run (44e523e). It continues [M1-081](../M1-081/NOTES.md).

**Not a cure and not a validation.** What makes single particles too fast is still there, and no flow is compared with the measured one.

## Answer

- **Does it reach 1.0 s? Yes.** 104 of 344 068 particles were taken out since the start (0.030 %, 0.83 mL, 0.74 g). The limit is 1 %.
- **Does the rate grow? No sign of it.** By the rule it is "falling": at 1.0 s it is 0.41 times that at 0.30 s, 90 % range 0.17 to 0.99. **That word is barely earned.** Read it as "not growing"; whether it falls or stays is open.
- **A run of 3 s would reach 0.03 to 0.12 %, one of 5 s 0.03 to 0.21 %** (middle 0.10 and 0.17 %, at the mean rate since 0.30 s). The mean rate would have to be 7 times higher for 1 % at 5 s.
- **For M1-035:** by the table of the rules the excluded oil is no reason against a run of 3 to 5 s. **Three missed limits still speak against it:** oil in walls, the cover of the dipped rim and, new, the spread of the bath. The planner decides.

seen: [summary.json](summary.json), [resume_check.json](resume_check.json).

![Per 0.1 s: particles taken out, oil counted and returned; below them the oil level, the torque and the cover of the dipped rim, from 0 to 1.0 s. The number taken out goes up and down between 5 and 20 without growing. The torque is steady, the cover stays below its limit, the level still moves](history.png)

## Per 0.1 s

| from-to [s] | taken out (90 % range) | in the disk / on it / elsewhere | taken out [kg] | counted at the window [kg] | returned [kg] |
| --- | --- | --- | --- | --- | --- |
| 0.1-0.2 (M1-081) | 9 (5-16) | 2 / 5 / 2 | 0.00006 | 0.0153 | 0.0061 |
| 0.2-0.3 (M1-081) | 9 (5-16) | 6 / 2 / 1 | 0.00006 | 0.0132 | 0.0122 |
| 0.3-0.4 | 17 (11-26) | 12 / 4 / 1 | 0.00012 | 0.0111 | 0.0122 |
| 0.4-0.5 | 20 (13-29) | 11 / 5 / 4 | 0.00014 | 0.0109 | 0.0122 |
| 0.5-0.6 | 10 (5-17) | 7 / 0 / 3 | 0.00007 | 0.0119 | 0.0122 |
| 0.6-0.7 | 5 (2-11) | 3 / 0 / 2 | 0.00004 | 0.0115 | 0.0092 |
| 0.7-0.8 | 16 (10-24) | 7 / 7 / 2 | 0.00011 | 0.0104 | 0.0122 |
| 0.8-0.9 | 11 (6-18) | 9 / 1 / 1 | 0.00008 | 0.0108 | 0.0092 |
| 0.9-1.0 | 7 (3-13) | 4 / 2 / 1 | 0.00005 | 0.0095 | 0.0122 |

- 0.30 s to the end: 86 particles, 123 per second (90 % range 93 to 157), about 0.8 % of the oil counted at the window in that time.
- **Where:** 84 of 86 on the side of the disk going down. 53 just inside the disk surface (at most 0.55 spacings since 0 s), 19 on the disk, 14 elsewhere. None in the tank or the housing wall.
- The balance closes on every step: 344 068 + 13 824 returned = 343 015 in the pool + 14 773 counted + 104 taken out.

## How sure is the trend?

- The exclusions come in bursts: 1 to 12 per 50 ms, twice the scatter of independent events (chi² over freedom 2.0). The rules widen the error by 1.41 for that.
- **The word depends on where the fit starts** ([extra.json](extra.json), added after the run, no role in the verdict). From 0.15, 0.20, 0.25, 0.35, 0.40 and 0.50 s the same rule gives "cannot be told". Every best value is below 1, and each range except the one from 0.30 s contains 1.
- The rate before 0.30 s was lower (90 per second from 0.1 to 0.3 s) than the mean after it. 0.30 s, fixed beforehand, lies just before the busiest stretch, 0.3 to 0.5 s.
- **Growth from 0.30 s on by more than a factor of about 1.4 is unlikely** for any start up to 0.40 s. From 0.50 s on the range goes up to 3.4: too few particles.
- The low end of the forecast (0.03 %) is the straight falling line, which reaches zero just after 1.0 s. That is hardly real; the high end is the one that matters. It assumes that nothing new happens after 1.0 s.

## Does the flow settle?

- **Flow at the window: yes by the rule.** 0.0104, 0.0108 and 0.0095 kg in the last three intervals, each within 20 % of their mean; returned oil within 20 % of it. The return comes in whole layers of 0.0031 kg, so single intervals jump. The last interval is the lowest of all since the window runs; a slow fall is not excluded.
- **Level: no.** Near the wall it fell from 78 to 69 mm, came back to 75 mm and has been nearly still since 0.8 s. Behind the tank it rose to 82 mm and has been falling since 0.6 s, by 1.2 mm from the last-but-one to the last interval. 1.0 s is too short for a steady bath.
- Torque: steady, 0.116 to 0.127 N m per 0.1 s.

## Limits of M1-081 from 0.30 to 1.0 s

| 2 mm | limit | this run | |
| --- | --- | --- | --- |
| reaches the end | 1.0 s | 1.0 s | met |
| oil taken out since 0 s | at most 1 % | 0.030 % | met |
| filled share of the first layer, mean / last | at least 50 % | 57 / 57 % | met |
| **dipped rim covered, mean / last** | at least 50 % | 38 / 34 % | **missed** |
| torque | at least 0.10 N m | 0.120 N m | met |
| oil at the window after 0.30 s | at least 1 mL | 86 mL | met |
| **deepest oil in a wall** | at most 0.5 spacings | 1.0 (tank), 0.93 (disk) | **missed** |
| clumps near the disk, mean / last | below 5 % | 0.2 / 0.1 % | met |
| **spread of the bath, worst state** | at most 2 % | 4.2 % | **missed** |
| false pressure in the bath, mean / scatter | 200 / 881 Pa | -11 / 75 Pa | met |

**The spread is new.** It is the share of particles missing from a fixed region of the bath, against the start. It passed 2 % at 0.535 s and was still growing at 1.0 s. The measure cannot tell oil that spreads from oil that has moved elsewhere. The oil taken out is 0.03 % of all and cannot explain it. The cause was not looked into.

![Left: cut through the disk at 1.0 s, coloured by speed; the bath is low beside the disk where the rim enters and piled up where it leaves, with a thin broken film on the rim. Right: the places where 104 particles passed 10 m/s, nearly all on the side where the rim goes down](splash.png)

## Is it the same run?

Checked before the long run; `run.sh` would not have started it otherwise.

1. The state was accepted: case, revision and checksum right.
2. After the restore the state was read back from the card and had the bytes of the file. It holds everything the library saves for the ordinary program: oil, pool counters, ledger, return flow, excluded list.
3. From step 36670 to 0.30 s the resumed run repeats M1-081 bit for bit: 10 of 10 states, the last frame, all 147 rows of each series, ledger, excluded list and the last full state.

The last step of a run reads the window once more. 0.30 s falls on a step that does so anyway, so the joined run is the one an uninterrupted run would have given. The ordinary program refuses these states, because they have no rows of its run loop; nothing was made up to get around that.

## Cost

4.45 device hours for 0.70 s: **6.4 hours per simulated second**, 156 ms per step, on an RTX A2000 shared with other runs for part of the time (125 ms at best). Check on top: 0.37 h. A run of 3 s would take about 19 h, one of 5 s about 32 h at this rate.

## Limits of this result

- One run, one spacing. The test was not blind: the figures to 0.30 s were known.
- Library at 376c090, the revision of M1-081, not the present main.
- My forecast in the rules: 40 to 90 particles (86), rim and walls missed again (yes). "Steady or cannot be told" was wrong by a hair, and the missed spread was not foreseen.
- The analysis was run twice with identical files.

## Raw data, not in git

Both parts, 1.5 GB: records, series, frames, states every 5 ms, last two full states. Name and SHA-256 of each file: [raw_sha256.txt](raw_sha256.txt). They lie with the raw outputs of this item in the round ([RAW_OUTPUTS.md](../../RAW_OUTPUTS.md)). The two full states it started from are in [the list of M1-081](../M1-081/raw_sha256.txt).

## Reproduce

```sh
# LIB: a clean checkout of 376c090; M1_081_RUN: raw folder both_2mm of M1-081; CASE: both_2mm.json of M1-073
python3 validation/runs/M1-085/make_watch.py LIB WATCH_SRC && (cd WATCH_SRC && cargo build --release)
# under a gq lease on an RTX A2000; WATCH: the program just built; the last number: device hours for the long run
validation/runs/M1-085/run.sh WATCH CASE M1_081_RUN RAW 7.4
python3 validation/runs/M1-085/analyse.py M1_081_RUN RAW/long RAW_OF_M1_065 RAW_OF_M1_064 RAW_OF_M1_062 RAW_OF_M1_056 WALLS_2MM.bin
python3 validation/runs/M1-085/extra.py M1_081_RUN RAW/long RAW_OF_M1_065 RAW_OF_M1_064 RAW_OF_M1_062 RAW_OF_M1_056 WALLS_2MM.bin
```
