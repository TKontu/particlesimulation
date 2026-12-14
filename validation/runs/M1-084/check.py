#!/usr/bin/env python3
"""Removed beside collected oil of a run, and whether its removal rate is better, same or worse than the stored reference, by RULES.md.
LLM-built (R26/A14), not expert-reviewed. Python standard library only.

usage: python3 -I check.py RECORD.json [--reference REFERENCE.json]
       python3 -I check.py RECORD.json --store REFERENCE.json      writes a new reference instead of comparing

Reads the record of the ordinary program and that of the evidence runner of M1-081.
Ends with 0 for better or same, 1 for worse, 2 for a record that is refused."""
import argparse, hashlib, json, math, pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent
CHANCE = 0.025                                             # RULES "Counting error", for each side
SAME_TIME = 1e-3                                           # s
WORSE, BETTER, SAME = "WORSE", "BETTER", "SAME"


class Refused(Exception):
    """A record that cannot be compared; the text says why."""


def get(d, path):
    for k in path.split("."):
        if not isinstance(d, dict) or d.get(k) is None:
            raise Refused(f"the record has no {path}")
        d = d[k]
    return d


def read(rec):
    """The numbers of the rules from either format."""
    if not isinstance(rec, dict):
        raise Refused("this is not a run record")
    case = get(rec, "case")
    if "scene" in rec:
        s, c = rec["scene"], get(rec, "scene.circulation")
        rows, limit = get(c, "series"), get(c, "excluded_oil.speed_limit_m_s")
    else:
        s = c = rec
        rows, limit = get(c, "flow"), get(case, "sound_speed_m_s") * get(case, "wcsph.speed_guard_fraction")
    l, n0 = get(c, "ledger"), get(c, "initial_particles")
    removed, collected, returned, active, captured = (get(l, k) for k in ("excluded", "drained", "emitted", "active", "captured"))
    if not rows:
        raise Refused("the series is empty")
    closes = get(c, "ledger_closes_every_step") is True and n0 + returned == active + captured + collected + removed
    return dict(case=case, spacing_mm=round(get(case, "spacing_m") * 1e3, 6), speed_limit_m_s=round(limit, 9), from_s=rows[0][0], to_s=get(s, "end_time_s"), initial_particles=n0,
                removed_particles=removed, collected_particles=collected, stopped=c.get("stopped"), closes=closes, complete=get(s, "steps_done") == get(s, "steps"),
                particle_kg=get(case, "density_kg_m3") * get(case, "spacing_m") ** 3)


def figures(r):
    t, m = r["to_s"] - r["from_s"], r["particle_kg"]
    removed, collected = r["removed_particles"] * m, r["collected_particles"] * m
    rate = lambda kg: kg / t if t > 0 else None
    return dict(from_s=r["from_s"], to_s=r["to_s"], removed_kg=removed, collected_kg=collected, removed_kg_s=rate(removed), collected_kg_s=rate(collected), removed_over_collected=removed / collected if collected else None)


def chance(a, b, up):
    """Equal true rates: the chance that of a + b particles at least (up) or at most b fall to the run."""
    n = a + b
    return sum(math.comb(n, k) for k in (range(b, n + 1) if up else range(b + 1))) / 2 ** n


def word(a, b):
    return WORSE if chance(a, b, True) <= CHANCE else BETTER if chance(a, b, False) <= CHANCE else SAME


def comparable(r, ref):
    for what, k, unit in (("spacing", "spacing_mm", "mm"), ("speed limit", "speed_limit_m_s", "m/s")):
        if abs(r[k] - ref[k]) > 1e-6:
            raise Refused(f"another {what}: {r[k]:g} {unit}, the reference has {ref[k]:g} {unit}")
    if not r["closes"]:
        raise Refused("the particle balance does not close")
    if r["stopped"]:
        raise Refused(f"the run stopped: {r['stopped']}")
    if abs(r["from_s"] - ref["from_s"]) > SAME_TIME or abs(r["to_s"] - ref["to_s"]) > SAME_TIME:
        raise Refused(f"another time range: {r['from_s']:g} to {r['to_s']:g} s, the reference has {ref['from_s']:g} to {ref['to_s']:g} s")
    if not r["complete"]:
        raise Refused("the run did not do all its steps")


def flat(d, at=""):
    if not isinstance(d, dict):
        return {at: d}
    return {k: v for q, x in d.items() for k, v in flat(x, f"{at}.{q}" if at else q).items()}


def differences(r, ref):
    """Settings of the case that differ; they are named, not refused. An option that is off is the same as one that is missing."""
    a, b = flat(r["case"]), flat(ref["case"])
    return sorted(k for k in a.keys() | b.keys() if (a.get(k) or None) != (b.get(k) or None))


def show(r):
    f = figures(r)
    ratio = f["removed_over_collected"]
    per_s = lambda v: "no rate" if v is None else f"{v:.4g} kg/s"
    return (f"{f['from_s']:g} to {f['to_s']:g} s: removed {f['removed_kg']:.4g} kg ({r['removed_particles']} particles, {per_s(f['removed_kg_s'])}), collected {f['collected_kg']:.4g} kg "
            f"({r['collected_particles']} particles, {per_s(f['collected_kg_s'])}), " + ("ratio not defined: nothing was collected" if ratio is None else f"removed / collected {ratio:.4g}"))


def main(argv=None):
    p = argparse.ArgumentParser(description="Removal rate of a run against the stored reference.")
    p.add_argument("record")
    p.add_argument("--reference", default=str(HERE / "reference_2mm.json"))
    p.add_argument("--store")
    a = p.parse_args(argv)
    try:
        raw = pathlib.Path(a.record).read_bytes()
        r = read(json.loads(raw))
        print(show(r))
        if a.store:
            comparable(r, r)
            ref = {"note": "LLM-built. Reference of the removal rate, by RULES.md. Written by check.py --store."} | {k: r[k] for k in ("spacing_mm", "speed_limit_m_s", "from_s", "to_s", "initial_particles", "removed_particles", "collected_particles")}
            ref |= dict(figures=figures(r), record_sha256=hashlib.sha256(raw).hexdigest(), case=r["case"])
            pathlib.Path(a.store).write_text(json.dumps(ref, indent=1) + "\n")
            return 0
        ref = json.loads(pathlib.Path(a.reference).read_text())
        comparable(r, ref)
    except (Refused, OSError, ValueError, TypeError, KeyError, IndexError, AttributeError) as e:
        print(f"REFUSED, not compared: {e if isinstance(e, Refused) else f'cannot be read ({type(e).__name__}: {e})'}")
        return 2
    if r["initial_particles"] != ref["initial_particles"]:
        print(f"note: {r['initial_particles']} particles at the start, the reference has {ref['initial_particles']}")
    if d := differences(r, ref):
        print("note: the case differs from the reference in " + ", ".join(d))
    was, now = ref["removed_particles"], r["removed_particles"]
    w = word(was, now)
    print(f"REMOVAL RATE: {w}: {now} removed, the reference has {was} in the same time" + (". No difference shows; a rise to less than about 2.5 times can be missed" if w == SAME else ""))
    return int(w == WORSE)


if __name__ == "__main__":
    sys.exit(main())
