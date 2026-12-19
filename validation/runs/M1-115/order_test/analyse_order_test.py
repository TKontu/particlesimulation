#!/usr/bin/env python3
"""Result of run_order_test.sh in one of three words (R26/A53, LLM-built, not expert-reviewed).

usage: python3 -I analyse_order_test.py OUT       reads OUT/{A1,B1,A2,B2}/{record.json,state.bin,smi.csv}, writes OUT/result.json

The rules were written down before any run (NOTES.md). For each pair, B1/A1 and B2/A2: r = B/A in steps per second, c = mean clock of B / mean
clock of A over the samples between the first and the last step.
  memory order       r at least 1.5 and r/c at least 1.5, in both pairs
  not memory order   r at most 1.1 and r/c at most 1.1, in both pairs
  cannot be told     anything else, also when a leg is missing, fails a check or has no usable clock samples
Why r/c: both cards run at their power limit, so a better order may move the clock itself. A higher clock explains a speed-up of at most c, so
dividing by c takes away the most the clock could explain.
Time of the steps alone: scene.performance.elapsed_s of the record less the run time the state file came with. The program starts that clock
after the maps are built and the state is on the card, and stops it before it checks and writes the record."""
import datetime, hashlib, json, math, pathlib, struct, sys

LEGS, STEPS, FASTER, ALIKE = ("A1", "B1", "A2", "B2"), 2000, 1.5, 1.1
REVISION = "601d43c581636d61d298b5ad02f2703b785f1e0a"


def state_head(p):
    """Step and run time so far (first host array, figure 7) of a saved state; its SHA-256."""
    b = p.read_bytes()
    fmt, n = struct.unpack("<IQ", b[8:20])
    size, count = struct.unpack("<IQ", b[20 + n:32 + n])
    if (b[:8], fmt, size, count) != (b"PSSTATE\0", 2, 8, 11):
        raise ValueError(f"{p} is not a state of format 2")
    return json.loads(b[20:20 + n])["step"], struct.unpack("<11d", b[32 + n:120 + n])[6], hashlib.sha256(b).hexdigest()


def clocks(p, start, end):
    """Means over the samples between two times [s since 1970]. nvidia-smi ran with TZ=UTC."""
    rows = []
    for line in p.read_text().splitlines():
        f = [x.strip() for x in line.split(",")]
        try:
            t = datetime.datetime.strptime(f[0], "%Y/%m/%d %H:%M:%S.%f").replace(tzinfo=datetime.timezone.utc).timestamp()
            row = [float(x) for x in f[1:7]]
            if start <= t <= end and all(map(math.isfinite, row)) and row[1] > 0:
                rows.append(row)
        except (ValueError, IndexError):
            continue                                                                         # a line cut off at the end, or a value not given
    if not rows:
        raise ValueError("no clock was logged during the steps")
    m = [sum(c) / len(rows) for c in zip(*rows)]
    return dict(samples=len(rows), clock_mhz=m[1], clock_min_mhz=min(r[1] for r in rows), clock_max_mhz=max(r[1] for r in rows), memory_clock_mhz=m[2], power_w=m[3],
                temperature_c=m[4], temperature_max_c=max(r[4] for r in rows), load_percent=m[5], cards=sorted({int(r[0]) for r in rows}))


def leg(d):
    """Figures of one leg, and what is wrong with it."""
    rec = json.loads((d / "record.json").read_text())
    s, (step0, before, sha) = rec["scene"], state_head(d / "state.bin")
    c, r = s["circulation"], s["resumes"][-1]
    steps, seconds = s["steps_done"] - step0, s["performance"]["elapsed_s"] - before
    if not (math.isfinite(seconds) and seconds > 0):
        raise ValueError(f"the steps took {seconds} s")
    start = r["resumed"]["unix_time_s"]                                                      # whole seconds, so the true start is up to 1 s later
    k = clocks(d / "smi.csv", start + 1, start + seconds)
    l = c["ledger"]
    checks = {f"{STEPS} steps from the state": steps == STEPS and r["step"] == step0, "not stopped": c["stopped"] is None, "scene checks": s["acceptance"]["pass"] is True,
              "circulation checks": c["pass"] is True, "ledger closes on every step": c["ledger_closes_every_step"] is True and l["max_abs_residual"] == 0 and l["steps_checked"] == s["steps_done"],
              "ids unique": c["ids_unique"] is True, "program 601d43c": rec["code_revision"] == REVISION, "one card": len(k["cards"]) == 1,
              "clock logged every second": k["samples"] >= 0.8 * (seconds - 2)}
    return dict(steps=steps, seconds=seconds, steps_per_s=steps / seconds, **k, pci=rec["device"]["pci_bus_id"], state_sha256=sha, final_state_fnv1a64=s.get("final_state_fnv1a64"),
                ledger={q: l[q] for q in ("active", "emitted", "drained", "excluded")}, failed=[q for q, ok in checks.items() if not ok])


def judge(legs):
    """Word and reasons. legs: figures by name; a leg that cannot be read is a string with the reason."""
    why = [f"{n}: {legs.get(n, 'missing')}" for n in LEGS if not isinstance(legs.get(n), dict)]
    why += [f"{n}: failed {', '.join(legs[n]['failed'])}" for n in LEGS if isinstance(legs.get(n), dict) and legs[n]["failed"]]
    if not why:
        if len({(legs[n]["pci"], *legs[n]["cards"]) for n in LEGS}) != 1:
            why.append("the legs ran on different cards")
        a, b = ([legs[n]["state_sha256"] for n in LEGS if n[0] == q] for q in "AB")
        if a[0] != a[1] or b[0] != b[1] or a[0] == b[0]:
            why.append("the legs did not start from one state A and one other state B")
    if why:
        return dict(word="cannot be told", reasons=why)
    pairs = []
    for a, b in (("A1", "B1"), ("A2", "B2")):
        r, c = legs[b]["steps_per_s"] / legs[a]["steps_per_s"], legs[b]["clock_mhz"] / legs[a]["clock_mhz"]
        pairs.append(dict(pair=f"{b}/{a}", r=r, c=c, r_over_c=r / c))
    speed, corrected = ([p[q] for p in pairs] for q in ("r", "r_over_c"))
    out = dict(pairs=pairs, r_mean=sum(speed) / 2, r_spread=abs(speed[0] - speed[1]))
    if min(speed + corrected) >= FASTER:
        return dict(word="memory order", reasons=[], **out)
    if max(speed + corrected) <= ALIKE:
        return dict(word="not memory order", reasons=[], **out)
    why = "r and r/c are neither all at least 1.5 nor all at most 1.1"
    if min(speed) >= FASTER:
        why = "r is at least 1.5 in both pairs, but r/c is not: the clock may explain part of the speed-up"
    elif max(speed) <= ALIKE:
        why = "r is at most 1.1 in both pairs, but r/c is not: at the same clock B might be faster"
    return dict(word="cannot be told", reasons=[why], **out)


def main(out):
    legs = {}
    for n in LEGS:
        try:
            legs[n] = leg(out / n)
        except (OSError, ValueError, KeyError, IndexError, TypeError, struct.error) as e:
            legs[n] = f"cannot be read: {type(e).__name__} {e}"
    v = judge(legs)
    good = {n: q for n, q in legs.items() if isinstance(q, dict)}
    # Two runs from one state should end in one state; reported, not part of the rules.
    v["repeats_end_bit_for_bit_alike"] = {q: good[q + "1"]["final_state_fnv1a64"] == good[q + "2"]["final_state_fnv1a64"] for q in "AB" if {q + "1", q + "2"} <= set(good)}
    (out / "result.json").write_text(json.dumps(dict(note="LLM-built, not expert-reviewed; rules: NOTES.md", **v, legs=legs), indent=1) + "\n")
    print(f"RESULT: {v['word']}", *v["reasons"], sep="\n  ")
    print("leg  steps    time [s]  steps/s  clock mean (min-max) [MHz]  power [W]  temp [C]  checks")
    for n, q in good.items():
        print(f"{n:3} {q['steps']:6d} {q['seconds']:11.1f} {q['steps_per_s']:8.3f}  {q['clock_mhz']:8.0f} ({q['clock_min_mhz']:.0f}-{q['clock_max_mhz']:.0f})"
              f" {q['power_w']:14.1f} {q['temperature_c']:9.1f}  {'ok' if not q['failed'] else 'FAILED ' + ', '.join(q['failed'])}")
    for p in v.get("pairs", []):
        print(f"{p['pair']}: r {p['r']:.3f}, c {p['c']:.3f}, r/c {p['r_over_c']:.3f}")
    if "pairs" in v:
        print(f"r: mean {v['r_mean']:.3f}, spread of the two pairs {v['r_spread']:.3f}")
    print("repeats end bit for bit alike:", v["repeats_end_bit_for_bit_alike"])
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(pathlib.Path(sys.argv[1])))
