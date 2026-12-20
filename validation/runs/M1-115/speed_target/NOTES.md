# Arithmetic behind decision 0033

LLM-built (R26/A70), not expert-reviewed. Nothing was measured here. The proposal is [decision 0033](../../../../docs/decisions/0033-cost-of-a-trusted-second.md).

```sh
python3 validation/runs/M1-115/speed_target/speed_target.py                                            # numpy, no GPU, a few seconds
python3 validation/runs/M1-115/speed_target/speed_target.py /work/particlesimulation/.agent-runs/R26   # also counts the calm oil of base_2mm again
```

Both write [summary.json](summary.json). Without the folder, the block `base_2mm at 3.0 s` is copied from the file that is there.

## Where the inputs come from

| input | basis |
| --- | --- |
| speed and stage times with and without cell order | measured by the coordinator on one RTX A2000, `mixed_2mm`, two runs each. The record is in PR #298, commit `ddfac82`, not on `main` yet. The script carries the figures and compares them with that commit where git has it |
| particles and steps of the FZG runs | calculated by [estimate.py](../../../data/fzg_cpt/estimate.py) (M1-111) |
| size penalty 1.20 at 1.0 mm | measured on fresh oil, [step_bounds](../step_bounds/NOTES.md) |
| 87 % of the wall-map reads do nothing | counted, [step_bounds](../step_bounds/NOTES.md) |
| single against double precision in the rates kernel | measured in [M1-007](../../M1-007/NOTES.md) on an RTX A2000 |
| calm oil | counted here from one saved frame of `base_2mm` (SHA-256 in the script) and from a made-up FZG sump at rest |
| published speeds | read in the sources named below and in the decision |

## What each gain assumes

- **All shares belong to sorted mixed oil.** The share of the shift is 51 % there. On unsorted mixed oil it is 20 %, on fresh oil 51 % again.
- **Shift in single precision:** it then costs as much as the second density rate, which visits the same pairs in single precision. The gains of M1-007 give 4.0 to 5.5 s per 400 steps; 4.1 s is taken. So 1.67 is near the good end.
- **Why arithmetic and not memory limits the shift:** cell order made the rates four times faster, but the shift hardly changed (22.7 to 19.8 s per 400 steps).
- **Shift every 4 steps:** shift, its map sums and its projection cost a quarter. The neighbour list is still built every step.
- **Map reads:** the skipped reads cost nothing. This is an upper bound.
- **Longer sound step:** the cost per step stays the same.
- **Each gain is the one on top of those before it.** The total does not depend on the order.

## Limits

- One case, one state, one card type. How fast FZG oil mixes is unknown.
- The best this route can give is 22 times: every bound reached, Courant 0.6, the list only every 4 steps too. This is no forecast.
- The calm oil is all oil more than 10 mm from what turns and more than 4 or 6 mm from walls and surface, at twice the spacing. In a running FZG box the calm part is probably smaller than at rest.
- The rough 2.7 for implicit pressure takes 11 times the step and the cost per step of a graphics code on a processor ([PMC9810768](https://pmc.ncbi.nlm.nih.gov/articles/PMC9810768/): 75 times the step, 4 times the cost, 18.5 times faster). It only shows the size.
- Double-precision speed of the A2000 (1/64) comes from a third-party table (fpsbench.com), not from the maker.

## Published figures read but not in the table of the decision

- GTX 480, 2011, one million particles: 10.1 steps per second ([arXiv 1110.3711](https://arxiv.org/pdf/1110.3711)). Old card, basic scheme.
- DualSPHysics: with positions in double precision a V100 beats an RTX 2080 Ti more than 5 times, otherwise 1.3 times ([arXiv 2104.00537](https://arxiv.org/pdf/2104.00537)). It counts pair interactions, not steps.
- Gearbox with SPH on an RTX 2080 Super: 31 and 193 hours at 1.1 and 5.7 million particles ([arXiv 2512.09904](https://arxiv.org/abs/2512.09904)). The simulated time is not given, so no speed follows.
- FZG housing on a processor cluster: 6.6 to 72 hours per simulated second ([arXiv 2511.00496](https://arxiv.org/abs/2511.00496)). Other speed of rotation, not a GPU.
