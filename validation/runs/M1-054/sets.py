"""The 16 option sets of RULES.md, in the order they run. LLM-built (M1-054). Name: L, then D, S, N, F for each option that is on."""
import itertools

LETTERS = (("D", "density_diffusion_delta", 0.1), ("S", "particle_shifting", 2.0), ("N", "wall_pressure_non_negative", True), ("F", "tensile_pressure_floor_pa", 0.0))
WORDS = {"D": "density diffusion 0.1", "S": "shifting 2.0", "N": "non-negative wall pressure", "F": "tensile floor 0"}
SETS = {"L" + "".join(x[0] for x in c): {"riemann_dissipation_limiter": True, **{k: v for _, k, v in c}} for n in range(5) for c in itertools.combinations(LETTERS, n)}
REUSED = "LD"  # set C of M1-032 step 1
TORQUE = ("A", "L", "LD", "LS", "LSNF", "LDSNF")  # sets whose Couette torque is split into its terms; A: today's defaults


def dam_break_sets(passing):
    """RULES.md: at most two. First the passing set with the fewest options; then the one with most of D and S, then the fewest others."""
    if not passing:
        return []
    order = list(SETS)
    first = min(passing, key=lambda s: (len(s), order.index(s)))
    second = min(passing, key=lambda s: (-("D" in s) - ("S" in s), len(s), order.index(s)))
    return [first] if first == second else [first, second]
