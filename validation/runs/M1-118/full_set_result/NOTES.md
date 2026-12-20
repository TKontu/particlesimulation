# The full small set with sort, reach test and half-precision wall maps: 15 of 16 cases unchanged, one cannot be told (M1-118, M1-115)

LLM-built (R26/A77, PR #315; run and notes by the planner), not expert-reviewed. Rules, fixed before the run: [RULES.md](../full_set_options/RULES.md).

**Answer by the rules: cannot be told,** because of one figure of one case. No figure says that an answer changed.

| | |
| --- | --- |
| cases unchanged | 15 of 16 |
| cannot be told | `blob_flight`: the farthest particle from its path is 1.68 spacings off, limit 1. It misses that without the options too, by the same amount, and the rules give no scatter for this figure |
| cost of mixed oil | **3.47 GPU-hours per simulated second** (400 steps, sort included, one run). Before: 11.7 without options, 4.1 with the sort. First milestone 5.0, target 1.15 |

**Read afterwards, outside the rules:** in `blob_flight` all 23 state and probe files with the options are bit for bit those of the control run without them. The blob flies free and never comes near a wall, so options that act only at walls do nothing there.

![Oil around the turning disk after 400 steps of mixed oil, speed in colour: without options and with all three, no difference to be seen](slices_mixed.png)

## Planner decision

- The word stays "cannot be told": the rules are not changed after the result.
- For the decision on the options the identical files count: no scatter could turn an identical result into a changed one. So this run gives **no reason against** any of the three.
- **Reach test:** becomes the only way at walls, in a pull request of its own. **Half-precision maps:** stay an option until a GPU test covers them together with the central viscosity form; the program refuses that pair. **Sort:** stays an option until the loss between two sorts is measured.
- `blob_flight`: the miss is new, because the case is judged on all ten layers only since PR #294. Its cause is not known. Until then it stands as "fails, new" and is not entered as a known failure.

## What the run does not show

- All three options are on together in `splash_4mm` and `mixed_2mm` only, and the sort moved particles in `mixed_2mm` alone, once.
- The two films come off as before and stop at the same time (0.772 and 1.106 s). Never a pass.
- The cost comes from 400 steps in one run; decision 0033 asks for 2000 steps twice.
- `rest_edges_4mm` (101.04 Pa, limit 100) and the torque of `couette_050` (37.7 %, limit 3) miss as before. The table of the set calls them "known and worse"; the differences, 0.09 Pa and 0.001 points, are far inside the scatter of the rules.

## The run

- Program `e54c535`, one whole RTX A2000 (GPU 2), 2026-12-20, lane `m1-118-full-set-options`, gq `c1e34db7d6`, 62 minutes, exit 3.
- Not alone on the machine: host tests of this project ran beside the first seven minutes, and a card check on the other A2000 beside the last eighteen. Speed decides nothing here.
- Figures: [summary.json](summary.json) (the judge's result.json), [table.md](table.md). Raw output: data folder, `validation/runs/M1-118/full_set_options`; SHA-256 of `result.json` `b77cb1943fe5bb1f34afab790199c20a614b1d194f433e273a6c4e618db3877f`, of `full/result.json` `6466763ae1e80a6928c39667458ef08abd7002f5f5275108a2f30a97fcf1fb8f`.
- Picture again: `python3 scripts/render_2d_slices.py compare --runs FIRST_RUN/quick1/mixed_2mm/watch RAW/full/mixed_2mm/watch --labels "without options" "all three options" --time 3.1 --plane xy --color speed --vmin 0 --out slices_mixed.png`.
