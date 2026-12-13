#!/usr/bin/env python3
"""MADE-UP run records with answers worked out by hand: no simulation behind them. LLM-built (R25/A43). Used by test_verdict.py.

usage: python3 made_up.py OUT_DIR     writes one full set, with the answer "agrees", to try the program on"""
import copy, functools, json, pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import make_cases

DT, EVERY = 2e-4, 50                                      # one row every 0.01 s


@functools.lru_cache(maxsize=None)
def _cases(tests_at, drop):
    return make_cases.build(HERE.parents[2], {"precision": "f32"}, tests_at, drop)


def record(case, q=177.5, end=3.0, level=((99, 75.0),), tests_at=3, drop=3.0):
    """q: flow in mL/s, a number or [(until_s, flow), ...]; level: the same for the near wall in mm, from just after t = 0 (start 78)."""
    c = copy.deepcopy(_cases(tests_at, drop)[case]["scene"])
    c["wcsph"]["end_time_s"] = end
    vp = (c["spacing_m"] * 1e3) ** 3 * 1e-3
    pieces = [(99.0, q)] if isinstance(q, (int, float)) else q
    n = round(end / (DT * EVERY))

    def volume(t):
        v, last = 0.0, 0.0
        for until, rate in pieces:
            v += rate * max(0.0, min(t, until) - last)
            last = until
        return v
    times = [i * DT * EVERY for i in range(n + 1)]
    back = "return" in c["circulation"]
    near = [78.0] + [next(v for until, v in level if t < until - 1e-9) for t in times[1:]]
    counted = [volume(t) / vp for t in times]
    steps = n * EVERY
    ledger = dict(active=1e5, emitted=counted[-1] if back else 0, drained=counted[-1], captured=0, emit_deficit=0, max_abs_residual=0, steps_not_closing=0, steps_checked=steps, max_escaped=0)
    return dict(made_up="made-up record, no simulation", case=c, code_revision="made-up", scene=dict(
        steps=steps, steps_done=steps, dt_s=DT, end_time_s=times[-1], max_speed_m_s=9.0, guard_speed_m_s=10.0, acceptance={"pass": True},
        fluid_inside_bodies_end=[dict(label="disk", inside=0), dict(label="collector_tank", inside=0)],
        fluid_inside_housing_walls_end=dict(inside=0, deeper_than_spacing=0, max_depth_m=0.0),
        circulation=dict(ledger=ledger, ledger_closes_every_step=True, ids_unique=True, stopped=None,
                         series=[[t, k, k if back else 0.0, 1e5, 0.0, 1.0, 1.0] for t, k in zip(times, counted)], levels=[[t, [v * 1e-3, 0.078]] for t, v in zip(times, near)])))


def full_set(q3=176.0, q2=177.0, q15=177.5, tests=None, tests_at=3):
    """Three spacings and the tests. The housing test is always at 2 mm. tests: {case name: flow}, default the flow of the base run."""
    out = {} if q3 is None else {"base_3mm": record("base_3mm", q3)}                      # None: no 3 mm run
    out |= {"base_2mm": record("base_2mm", q2), "base_1.5mm": record("base_1.5mm", q15)}
    for t in ("width60", "width84", "length60", "length90", "noreturn", "housing", "level"):
        at = 2 if t == "housing" else tests_at
        out[f"{t}_{at}mm"] = record(f"{t}_{at}mm", (tests or {}).get(t, {3: q3, 2: q2}[at]), tests_at=tests_at)
    return out


if __name__ == "__main__":
    d = pathlib.Path(sys.argv[1])
    d.mkdir(parents=True, exist_ok=True)
    for name, r in full_set().items():
        (d / f"MADE_UP_{name}.json").write_text(json.dumps(r) + "\n")
