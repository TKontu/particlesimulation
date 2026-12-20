# Rules of the shear torque study, written before the script calculated anything (R26/A72)

LLM-built (R26/A72 executor), not expert-reviewed. Desk study for [M1-118](../../../../backlog/items/M1-118.md), step 3, `couette_050`. No card, no solver change.

## Known before

The recorded figures below, and the limit by hand: the non-central form carries mu du/dr instead of mu (du/dr - u/r). That is 5/8 of the torque at the inner wall, -37.5 % ([M1-002](../../M1-002/NOTES.md)). So the study is not blind. What is not known: whether our pair sums and the sums of the wall map give that too, and what the other forms give.

## What the script calculates

The steady state of the program's own formulas, not a run: the ring particles of `couette.rs`, each ring moved by the exact flow to five times of the averaging window. Unknown is the speed of every particle along its circle. It is solved so that the viscous pair forces on each particle add up to zero. Radial and axial motion are held, as the pressure does in a run. Then the torque on the walls is summed as the program sums it.

## Margin for giving the recorded figures back

| recorded run | wall | dissipation | torque error, inner wall | margin (points) |
| --- | --- | --- | ---: | ---: |
| M1-002, non-central | wall particles, extrapolated | full | -35.5 % | 1.0 |
| M1-061, central, 0.5 mm | wall particles, extrapolated | limiter on, left out here | -4.6 % | 0.5 |
| M1-061, central, 0.25 mm | the same | the same | -4.5 % | 0.5 |
| M1-118 first run, non-central (locked) | wall map, mirror | limiter on, left out here | -37.7 % | 1.0 |

- **All four inside: the script may be used for the other forms. One outside: it proves nothing, and the notes say so.**
- Why these sizes: 1.0 is less than half the distance between the two non-central runs (2.2), so the script has to tell them apart. 0.5 is a sixth of the limit of 3 %.
- The limiter's share was measured as 0.011 % (M1-061), so leaving it out costs nothing.
- Also compared, with the same margins, reported beside it: the outer torque of both non-central runs (+2.3 % and +0.9 %), and the two central runs of M1-002 with full dissipation (-0.52 % extrapolated, -0.10 % mirror, margin 0.5).

## How a form is chosen

A form is fit to be built if all hold, on the ring lattice and on both sets of disturbed places:

1. torque within 3 % at both walls, and the profile within 3 % of the wall speed (the limits of the case);
2. a film that turns with its wall like a solid body, with a free surface, gives no torque: below 3 % of 2 pi mu omega R^2 per length;
3. it needs at most one more pass over the neighbours per step.

Of the fit forms the one that changes the fewest parts of the program is recommended. If none is fit, the notes say so.

**Disturbed places:** (a) every particle moved at random, 0.1 spacings (standard deviation) along each axis; (b) 0.2 spacings, then evened out by 20 steps of a plain shift. Fixed seeds. Never closer to a wall than a quarter of a spacing.
