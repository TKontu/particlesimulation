# M1-035: run plan

LLM-built (R25/A43 executor), not expert-reviewed. The [rules](../M1-050/RULES.md) decide; [NOTES.md](NOTES.md) lists what they leave open.

**Locked scheme (`2026-12-16`, R26/A40):** `validation/runs/M1-035/SCHEME.json` (M1-109 8/8 validated `@100, beta = 0.02` `wcsph` block, the same for every case, zero solver changes).

**Cases**, written by `make_cases.py`. Hours are an **estimate** from M1-050 (opt-in scheme, FP32, shared RTX A2000, 3 s simulated). Another scheme changes them.

| order | case | device hours |
| --- | --- | --- |
| 1 | `base_3mm`, `base_2mm`, `base_1.5mm`, each to 0.3 s, then the look below | a tenth of the hours below |
| 2 | the same three on to 3 s | 4-6, 16-26, 43-72 (63-105 together) |
| 3 | `width60`, `width84`, `length60`, `length90`, `noreturn`, `level` at 3 mm, or at 2 mm if Q(3) and Q(2) differ by more than 30 % | 23-39 at 3 mm |
| 4 | `housing_2mm`, always at 2 mm: the solver refuses it at 3 mm | 16-26 |

**Hours corrected on 2026-12-19** (R26/A51, LLM-built; the table keeps the old figures). The runs get slower as time goes on, so M1-050 was too low. From measured rates, RTX A2000:

| order | old hours | now |
| --- | --- | --- |
| 2, to 3 s | 4-6, 16-26, 43-72 | 3 mm 3.2 and 2 mm 24.6 measured; 1.5 mm about 89 (62.6 measured at 2.30 s) |
| 3, six tests at 2 mm | 23-39, at 3 mm | 148 to 3 s, 300 to 5 s |
| 4, `housing_2mm` | 16-26 | 22 to 3 s, 44 to 5 s |

Steps 3 and 4 together: 170 h (153-187) to 3 s, 345 h (298-400) to 5 s. Basis, cause, order and the launcher for both steps: [STEP34_PREP.md](STEP34_PREP.md). Going on from 3 to 5 s doubles the hours at 2 mm (old text below: two thirds more).

A run that is not steady goes on once to 5 s: two thirds of its hours more. `verdict.py` says so, and gives the spacing and the level drop for step 3.

```bash
# Once. Keep this program file: a resume needs the same code revision
cargo build --release && cp target/release/particlesimulation RAW/program
python3 -I validation/runs/M1-035/make_cases.py . SCHEME.json CASES
# Per case: N = its name, E = its hours. First leg, to 0.3 s
gq run -c gpu.a2000 -e E -n "M1-035 N" -- RAW/program run CASES/N.json --out RAW/N.json --save-every 0.05 --end-time 0.3 --frames RAW/look_N
cp RAW/N.json RAW/look_N.json && python3 -I validation/runs/M1-035/verdict.py RAW/look_N.json
# On to 3 s. The same line after a crash; with --end-time 5 for a run that is not steady
gq run -c gpu.a2000 -e E -n "M1-035 N" -- RAW/program run CASES/N.json --out RAW/N.json --save-every 0.05 --resume "$(ls RAW/N.state_*.bin | tail -1)"
# After step 2. Then the tests, at 3 or 2 mm as verdict.py says, with the near_wall_drop_mm it prints for the base run at that spacing
python3 -I validation/runs/M1-035/verdict.py RAW/base_*mm.json --out RAW/verdict.json
python3 -I validation/runs/M1-035/make_cases.py . SCHEME.json CASES --tests-at 3_OR_2 --level-drop MM
# At the end: every full record at once, no look_ record
python3 -I validation/runs/M1-035/verdict.py RAW/base_*mm.json RAW/{width,length}*.json RAW/{noreturn,level,housing}_*.json --out RAW/verdict.json
```

**The look after 0.3 s.** Did the run stop? Does the ledger close? Is the fastest oil well below the limit? Is oil inside the tank, the disk or the housing walls? Has any oil crossed the window at 2 mm?
Do the pictures show oil on the disk? The **planner** decides whether to go on, and records it. Do not change the scheme because of how much oil crossed.
For `base_2mm`, and for any later 2 mm splash run to 0.30 s: `python3 -I validation/runs/M1-084/check.py RAW/look_base_2mm.json` says whether more oil is removed than in M1-081. It ends with 1 for worse and 2 for a run it cannot compare ([rules](../M1-084/RULES.md)).

**When something breaks**

- **Crash, reboot, kill:** there is no new record, only the states. Resume from the newest; at most 0.05 s is lost (about an hour at 1.5 mm). If it is refused as damaged, use the older one.
- **Lost lease:** the run itself goes on. Check `gq status`, then take a new lease for the rest. If the card is taken, stop our run and resume it later.
- **Full disk:** the run goes on without saving and warns. Free space. If the record could not be written, resume the newest state.
- **Stopped by the solver** (speed limit): a result. It gives no flow. Back to the planner; no new limit, no second try.
- **Pool empty:** the program ends with an error and writes no record, only the states are left. Also a result: keep the log, back to the planner. Resuming would end the same way.

**Disk:** 61 MB per state at 1.5 mm, two kept and a third while writing: 0.2 GB, plus a few MB per record. Pictures come on top: five CSV files per first leg.

**Rehearsal, for later:** `rehearsal_4mm`, 1.5 to 2.5 h to 3 s (estimate). First leg, look, `kill -9` in the second leg, resume, then on to 5 s. `verdict.py` reads it but gives no flow: 4 mm is not a spacing of the rules.
