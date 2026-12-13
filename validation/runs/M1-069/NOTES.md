# M1-069: does the no-penetration correction keep oil out of the walls?

LLM-built (R25/A48 executor), not expert-reviewed. One run per setting. No flow is compared with the measured one. Rules: [RULES.md](RULES.md), committed before the runs (7a099d9). seen: [summary.json](summary.json), [identity.json](identity.json).

## Answer

**By the rules: no, because the splash run stopped early. While the runs lived, it worked.**

| question | answer | figures |
| --- | --- | --- |
| Keeps oil out | **not shown**: the splash run stopped at 0.130 of 0.15 s | jet: 0 particles beyond the plate in 0.96 s at any step, 40 without. Splash: at most 0.20 spacings deep up to the stop, 0.44 without in the same time |
| Disk not harmed | **not shown**, same reason | torque and contact up to the stop 1.15 times those without |
| Still water still | **yes** | the correction never acts; the end state check gives the same figures as without |
| Jet not harmed | **yes** | wall gap 0.007 +-0.003 (0.008), pressure layer 0.019 +-0.008 (0.018), force over momentum flux 0.991 (0.989); without the correction in brackets |

The run without the correction passes the limit only after 0.14 s (0.61 spacings at 0.145 s). The corrected run did not get that far.

![Left: deepest oil in a wall in the 4 mm splash case, below 0.2 spacings with the correction until the run stops at 130 ms, up to 0.6 without. Middle: torque on the disk, somewhat higher with the correction. Right: particles beyond the plate of the 5 mm jet, none with the correction, up to 40 without](effect.png)

## The stop

- Speed limit: 10.08 m/s against 10, one particle, first over the limit at step 9506. The run without the correction stayed below 8.3 m/s to its end.
- It sits on the rim of the disk (0.03 spacings below the surface), just past the top, with 8 neighbours. The rim moves at 8.4 m/s. M1-065 stopped in the same kind of place at 2 mm, without the correction.
- Until 0.120 s the fastest oil was at 7.0 m/s. At 0.1225 s two particles were above the rim speed, one at 9.2 m/s and -150 000 Pa, 0.04 spacings off the rim.
- **Whether the correction caused it is not known.** The jump fits a guess: the rule holds a particle right at the surface and drops the forces along the normal, so its density can run away. Not tested; it is one run against one run.

## What the correction does to the books

It is summed over every step and reported beside the wall loads. Load plus correction is the whole force, nothing counts twice. Reason: it acts in few particles at a time, and loads are read every 50 steps.

| to the end of the run | faces mirrored | impulse on the wall [N s] | energy given to the oil [J] |
| --- | --- | --- | --- |
| splash, disk | 21 280 in 9 550 steps | 0.045 | **-0.0032**, against 1.9 J of work by the disk |
| splash, collector tank | 125 478 | 0.00001 | 0 |
| jet, plate | 31 499 in 28 161 steps | 0.094, a mean of 0.10 N | 0 |

- It takes energy from the oil, it does not add any. Its torque on the disk is -0.003 N m of 0.294 (1 %).
- **The collector count is not oil going in.** Wall particles on an outer edge carry the diagonal as normal. For them 152 particles at rest in their normal place beside the tank edges already lie in the zone ([at_rest.json](at_rest.json)). They get mirrored at almost no speed. Harmless here; it could matter where oil flows fast past an edge.
- Oil reaches the window only late, so the stopped run has 0 mL there (0.58 mL at 0.15 s without). The rule also acts on oil passing close to the rim of the window. How much that holds back is not measured.

## The premises

1. **Rule at source: true in distance, closing speed and place in the step, false in one point.** DualSPHysics mirrors x, y and z apart. That is a mirror only on walls along the axes. Ours mirrors along the normal; on walls along the axes both agree. It also takes the mean over several wall particles where we take the nearest one per face. Table in the rules.
2. **Softer range: true on flat walls.** Left out.
3. **Normals: true for the splash case.** Tank and dam break had none and get them when the option is on. Tank drain and gears refuse the option.
4. **Forecast** ([premise.json](premise.json)): nearly all oil in walls at 4 mm was in reach, about half closing at that moment. The feared failure, that particle shifting carries oil in unseen, did not show in the jet; in the splash case it stays within 0.2 spacings.

**A correction to M1-065:** its 4 mm figures used the disk centre of the 2 mm case. With the centre of the case the run `both_off_4mm` has oil 0.61 spacings deep (not 0.89) and 78 % of the first layer filled, rim 98 %, sides 31 % (not 50, 59 and 21). The torque does not change.

## Option off, cost

- **Off changes nothing:** all 66 states and frames of the stored 4 mm run, and the stored jet to 0.03 s, are equal byte for byte. Still water gives the stored figures.
- **Cost: about 4 % per step** (13.5 against 13.0 ms, median of three in turn, 4 mm). The card was shared and single runs scatter by 15 %, so this is rough. No new buffer per particle.

## Proposal (LLM-built)

1. **Keep it as an opt-in.** It is the first rule that holds the 5 mm jet tight (0 particles, limit 4) and keeps its pressure.
2. **Not yet for the main path.** First the stop: run it together with whatever M1-068 finds against the loss of density at a thin film. If the stop goes away there, judge the splash case again by these rules.
3. Tell the two apart before that, cheaply: follow the named particle from 0.118 s to the stop.

## Limits

- The runs used the code of 7a099d9, before main with the density reset of M1-064 was merged. The merged code repeats the first 10 ms of the splash case with the option on and off byte for byte; the full runs were not repeated. Correction and density reset were not run together.
- Reach: 4 mm splash, 5 mm jet with the M1-055 distance of 1 spacing, old order in the jet. The 2 mm case waits for M1-068.
- Splash states are 2.5 ms apart, so a deeper particle in between would not show. The jet is counted at every step.
- Device time 2.9 h against 2.5 h, because up to four jobs shared the card (the jet took 2.2 h instead of 0.8 h).
- Sums on the device are added in any order, so their last digits may differ between equal runs.

## Reproduce

```sh
python3 validation/runs/M1-069/make_cases.py M1_065_CASES CASES
python3 validation/runs/M1-069/make_watch.py WATCH   # then cargo build --release in WATCH/splash and WATCH/jet
# under a gq lease on an RTX A2000; BIN holds both watch tools and particlesimulation
validation/runs/M1-069/run.sh BIN CASES RAW REVISION jet_off:0.03 still_off splash_off still_on splash_on jet_on
validation/runs/M1-069/run.sh BIN CASES RAW REVISION splash_off@1:0.01:1 splash_on@1:0.01:1   # and @2, @3
python3 validation/runs/M1-069/identity.py RAW RAW_OF_M1_065 STORED_M1_055_JET_TO_0.03_S
python3 validation/runs/M1-069/analyse.py RAW RAW_OF_M1_065 RAW_JET_OF_M1_055
```

A rerun of all analysis scripts gives identical files.
