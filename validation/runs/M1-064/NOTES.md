# M1-064: does a density reset keep oil on the disk and out of walls?

LLM-built (R25/A44 executor), not expert-reviewed. One run per setting. No flow is compared with the measured one. Rules: [RULES.md](RULES.md), committed before the runs.

## Answer

- **Does the 2 mm run reach 0.30 s? No.** With the reset it stops on the speed limit at 0.165 s, without it at 0.162 s. The reset does not cure the stop.
- **Does enough oil stay? Not shown, because the run stopped.** Until then the torque was 0.174 N m (0.170 without). The dipped rim was 43 % covered (39 % without); the limit is 50 %.
- **Is the leak gone? No.** Oil still gets 0.99 spacings into the collector wall (1.00 without) and 0.72 into the disk (0.77). The limit is 0.5.
- **Can M1-035 start? No.** By the rules the stop and the dipped rim call for the **fallback** of M1-065 (floors at 0 only where the kernel sum is small). It was not tried: both spacings miss limits.
- **The feared price did not come.** The bath is calmer with the reset, not noisier.

seen: [summary.json](summary.json).

![Rim coverage, torque and pressure noise in the bath against time, at 4 and 2 mm, with and without the reset. Coverage and torque are nearly the same; the bath is calmer with the reset; both 2 mm runs stop near 160 ms](contact.png)

## The runs

Reset every 13 steps, both no-suction settings off, new update order. Means are from 0.10 s; `*` = to the stop.

| | limit | 4 mm | 4 mm, no reset | 2 mm | 2 mm, no reset |
| --- | --- | --- | --- | --- | --- |
| end [s] | 0.15 / 0.30 | 0.15 | 0.15 | **stopped 0.165** | stopped 0.162 |
| filled share, mean / last [%] | 50 | 78 / 72 | 78 / 74 | 58 * / 58 | 56 * / 53 |
| **dipped rim, mean / last [%]** | 50 | **44 / 42** | 40 / 41 | **43 * / 44** | 39 * / 34 |
| torque [N m] | 0.10 | 0.256 | 0.251 | 0.174 * | 0.170 * |
| at the window [mL] | 1 | **0.26** | 0.58 | 15.2 | 14.2 |
| deepest oil in a wall [spacings] | 0.5 | **0.56** | 0.61 | **0.99** | 1.00 |
| clumps [%] | 5 | 0.2 | 0.2 | 0.1 | 0.1 |
| false pressure in the bath, mean / scatter [Pa] | 200 / 881 | -12 / 112 | -152 / 438 | -15 / 62 | -7 / 159 |
| spread of the bath [%] | 2 | **2.7** | 2.6 | 0.5 | 0.5 |

- Bold: misses its limit. The particle ledger closed on every step.
- The spread at 4 mm is not an effect of the reset: it is the same without. Oil lifted out of the bath counts as spread too.
- At 2 mm the rim holds its coverage to the stop (44 %), without the reset it was falling (34 %). One run each, so this may be chance.

![Cut through the disk at 150 ms, 2 mm, coloured by pressure, without and with the reset. In both the rim is bare where it enters the bath, and oil with strong suction rides up behind](splash.png)

## Why the reset does not help (added after the runs, no role in the verdict)

- **Suction is back at once.** In the states taken 0 to 3 steps after a reset, 48 % of the oil on the dipped rim is in suction, -3350 Pa on average over all of it. Just before the next reset it is 45 % and -4190 Pa. Without resets: 45 to 49 %, -3700 to -4330 Pa.
- The size fits a simple estimate: neighbours that part at 0.1 m/s over one spacing lose about 3000 Pa **per step** (885 kg/m3 x (100 m/s)^2 x 0.1 m/s x 6.8 us / 2 mm). At the rim the oil shears at metres per second. A reset every 13 steps is far too slow for that. A shorter interval would be tuning and was not tried.
- **The stop is of the same kind.** One particle (id 224131) at 10.03 m/s, on the side going down, 24 degrees above the point where the rim enters the oil, 1.15 spacings off the rim, 6 neighbours, at -8260 Pa. From 0.10 s on 33 particles in 13 states were above 9 m/s (28 without), with 4 neighbours in the middle.
- **Oil in walls gets no push.** Its kernel sum is below rest for every such particle, so the reset sets it to zero pressure, not to a positive one. The push seen in M1-059 needs liquid packed behind the particle.

**My forecast was wrong in two places.** It expected the stop to go away, and up to 2000 Pa of false pressure in the bath. The stored states it used had drifted for 0.16 s without a reset; a bath that is reset from the start stays even. It was right about the leak.

## For the fallback

The threshold of the kernel sum decides. In five 2 mm states of each kind:

| share with a sum below | 0.5 | 0.6 | 0.7 | 0.8 | 1.0 |
| --- | --- | --- | --- | --- | --- |
| oil on the dipped rim, reset / none [%] | 0.9 / 1.2 | 3 / 6 | 15 / 23 | 47 / 59 | 100 / 100 |
| oil above 9 m/s, reset / none [%] (15 and 11 particles) | 40 / 64 | 47 / 64 | 53 / 64 | 60 / 82 | 100 / 100 |

- **Rest density as threshold (the form of S) would remove all suction on the dipped rim.** Acting in every step, that is today's floor again, and the rim would run dry.
- A threshold of 0.5 to 0.6 would hit both particles that stopped the runs (0.47 and 0.27) and leave at least 94 % of the dipped rim alone. But about half of the fast oil lies above it, so it may only delay the next stop.

## Proposals (LLM-built; the planner decides)

1. **M1-035 does not start.**
2. **Next the fallback**, acting in every step, with a threshold near 0.5 fixed beforehand from the table above and recorded as a difference from both codes (decision 0013).
3. **The leak needs its own item.** In the splash case the reset does nothing against it, and the fallback is not made for it. The reference form not yet tried here is the no-penetration correction of DualSPHysics.
4. **The reset stays an opt-in.** For it: pressure noise in the bath 2.5 to 4 times smaller, less liquid in the plate of the jet, small cost. Against it: the wall force of the jet is 9 % low. To be judged with the other scheme settings in M1-032.

## A fault in earlier records

**M1-062 and M1-065 read all 4 mm runs with the wrong disk centre.** Their code takes y = 0.1384 m, the centre of the 2 mm case; the 4 mm case has 0.1364 m, half a spacing lower. Found while the 4 mm run was going, before its output was read.

| M1-065, 4 mm, both off, new order | as published | right centre |
| --- | --- | --- |
| filled share, mean / last [%] | 50 / 44 | 78 / 74 |
| dipped rim [%] | 12 | 40 |
| deepest oil in a wall [spacings] | 0.89 | 0.61 |

- "At 4 mm the torque agrees with the formula although only 12 % of the rim is covered" (M1-065) is therefore wrong, and so is "fails enough by the last frame".
- **No decision changes:** 2 mm decided in both items, and its reading is right. With both settings on the 4 mm rim stays bare either way. The 4 mm verdicts of M1-062 were not worked out again.

## The option

- `density_reset_interval_steps`, default 0. `Solver::step` calls it on the new neighbour lists, before forces and loads; emission has run, the collector and drain come at the end of the step as before. Removed particles are skipped. It stands in the case file and in the run record.
- Scaled as in S, so the rest lattice reads rest density. Walls count with their own volume, at their position in that step.
- Device and host agree to 1.4e-15 (f64) and 1.2e-7 (f32, about 1 Pa). Off: the stored 4 mm run is repeated byte for byte, 66 files.
- **No extra device memory** (the density is written in place). **Nothing to save** for M1-063: whether a step resets depends on the step count alone, which a save holds.
- It is removed, or made the default, when M1-032 settles the density treatment; removed too if M1-035 runs on another rule.
- **Differences from S:** fixed interval (S finds it anew from speed and acceleration); our neighbour lists are new in every step; our time step is 0.25 h/(1.1 c), S takes 0.6 h/(c + u).

## Cost

- **4 mm: 0.5 and 3 % more per step** (13.15 against 13.22 ms, and 11.88 against 12.25 ms). These are the two fastest pairs. Two pairs on a loaded card say 4 and 6 %; in a fifth the load changed between the runs.
- **2 mm: not measured.** The two pairs say +29 % and -23 %. Other jobs shared the card and changed the time of the same case by up to a factor of 2. The sum is one walk over the neighbours in 13 steps, beside two walks in every step.
- Device time: about 3.1 h for tests, premise runs, splash runs, cost pairs and jet, plus the GPU test suite.

## The 5 mm jet

M1-047 wall rule, limiter, new order and a reset every 20 steps, 0.96 s. It ran to the end. Two things changed against the stored runs (order and reset), so the effect cannot be given to one of them.

| | this run | same wall rule (M1-052) | old wall rule (M1-052) |
| --- | --- | --- | --- |
| particles in the plate, most at once | 29, **cannot be told** | 93, not kept | 34, cannot be told |
| mean count in the last quarter | 19, rising slowly | 73 | 27 |
| wall gap (limit 0.0265) | 0.0003, **kept** | 0.003, kept | 0.053, not kept |
| pressure layer (limit 0.065) | -0.037, **cannot be told** | 0.004, kept | 0.131, not kept |
| wall force over momentum flux (limit 1 +-0.05) | 0.912, **cannot be told** | 0.966, kept | 1.024, kept |

- **Three times less liquid in the wall** than with the same wall rule alone, but not tight. Here the liquid is packed against the plate, so the sum can push it out; at the disk it is not.
- **The wall force is 9 % too low.** By the rules the word is "cannot be told", because the pressure in the free jet is not near zero, so there is no steady level. It is also not the same jet as before (centre gauge 0.96 of stagnation against 1.03).
- The likely cause is the one-sided maximum: in a jet with free sides it can only add pressure. Not tested.

## Limits

- The solver is the branch of M1-060 (41dc8d2) plus commit 72f4955. That branch was merged (PR 148) while the runs were analysed; main only adds saved states to `wcsph.rs` and leaves the steps alone. SHA-256 as run: `kernels/wcsph.cu` 8ad6051eade8ef54acb16c59c07912f50097a9da40bce4ae392282c7cf66928f,
  `crates/particlesimulation/src/wcsph.rs` 46801240d2b4f7742e1e5da75268ae25a2fe276af48231044b0dbe919fe5f5b1. If the merged solver differs in this path, the 4 mm run is to be repeated.
- The comparison runs without reset are those of M1-065.
- S was read, not run. Whether S itself would keep this case alive is not known.
- States are 2.5 ms (4 mm) and 5 ms (2 mm) apart.

## Reproduce

```sh
python3 validation/runs/M1-062/make_cases.py . CASES_062
python3 M1_065_make_cases.py CASES_062 CASES_065     # validation/runs/M1-065/make_cases.py, commit 8aaed46
python3 validation/runs/M1-064/make_cases.py CASES_065 CASES
for d in M1-062/watch M1-052/watch M1-064/walls; do (cd validation/runs/$d && cargo build --release); done
WALLS_BINARY CASES/reset_2mm.json WALLS_2MM.bin
python3 validation/runs/M1-064/forecast.py RAW_OF_M1_065 WALLS_2MM.bin
# under a gq lease on an RTX A2000
validation/runs/M1-062/run.sh WATCH_062 CASES RAW REVISION reset_4mm reset_2mm
WATCH_052 CASES/jet_reset.json JET full > JET/log 2>&1; echo $? > JET/rc
# needs commits d4d2b07 and 8aaed46 in the repository
python3 validation/runs/M1-064/analyse.py RAW RAW_OF_M1_065 RAW_OF_M1_062 RAW_OF_M1_056 WALLS_2MM.bin JET M1_052_OUT M1_047_WALLDENS
```
