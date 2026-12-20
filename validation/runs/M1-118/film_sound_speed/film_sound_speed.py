#!/usr/bin/env python3
"""Does the evening-out of density let the film go? The film at 1 mm with two sound speeds (M1-118, step 4). LLM-built (R26/A75), not expert-reviewed.

  film_sound_speed.py prepare PROGRAM OUT [--dry-run]   no card: write the case files to OUT and let the program read each of them
  film_sound_speed.py left OUT                          the runs that are still to be made, one per line
  film_sound_speed.py runs OUT [--dry-run]              in a gq lease on GPU 2 or 4: those runs, one after the other; whole runs are kept
  film_sound_speed.py judge OUT                         no card: the answer by RULES.md; OUT/result.json and OUT/table.md
  film_sound_speed.py limit                             seconds after which the whole series is ended: the time limits of all runs and some room
queue_film_sound_speed.sh calls them in turn. PROGRAM: the release program of film_causes with the run.json of that series beside it.

Exit: 0 the answer is for or against; 1 cannot be told; 2 wrong call or OUT exists; 4 wrong program or case; 7 no lease, wrong card, or OUT is in use."""
import argparse, json, math, pathlib, signal, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "film_causes"))
import film_causes
from film_causes import need, run, series2

MODE = "film sound speed"
SPEEDS = (5.0, 20.0)                                                                         # m/s
END_S, AVERAGE_FROM_S = 0.6, 0.5999                                                          # the program looks 200 times up to END_S, and once more after AVERAGE_FROM_S
FOR, AGAINST = 1.35, 1.12                                                                    # RULES.md
WORDS = {FOR: "for the evening-out", AGAINST: "against the evening-out"}


def name_of(speed, flow):
    return f"sound_{speed:02.0f}_{film_causes.start(flow)}"


# Both speeds of one start after each other, so that a stop loses least. Kind, options and start as in film_causes: to it each is its run at 1 mm.
RUNS = {name_of(c, f): ("roll_1mm", "", (f, None)) for f in film_causes.FLOWS for c in SPEEDS}
at_ten_m_s = film_causes.cases


def cases():
    """The case of film_causes at 10 m/s with three values changed."""
    made = at_ten_m_s()
    for c in SPEEDS:
        for f in film_causes.FLOWS:
            case = made[name_of(c, f)]["couette"]
            case.update(sound_speed_m_s=c, average_from_s=AVERAGE_FROM_S)
            case["wcsph"]["end_time_s"] = END_S
    return made


film_causes.RUNS = series2.RUNS = RUNS                                                       # their functions look a run up here
film_causes.cases, series2.digests = cases, film_causes.digests


def prepare(program, out, dry):
    film_causes.prepare(program, out, dry)
    if not dry:
        p = out / "run.json"
        p.write_text(json.dumps({**json.loads(p.read_text()), "mode": MODE}, indent=1) + "\n")
    return 0


def opened(out):
    need((out / "run.json").is_file(), 2, f"{out} holds no case files: call prepare first")
    meta = json.loads((out / "run.json").read_text())
    need(meta.get("mode") == MODE, 2, f"{out} holds another series")
    return meta


def left(out):
    opened(out)
    return series2.left(out)


def runs(out, dry):
    if not dry:
        opened(out)
    return series2.runs(out, dry)


# ---- the answer (RULES.md)

def recorded():
    """First oil at 10 m/s, from the runs of film_causes that also end at 0.6 s: the time between two looks is the same as here."""
    rows = json.loads((HERE.parent / "film_causes/summary.json").read_text())["runs"]
    return {f: rows[f"grow_{film_causes.start(f)}_600ms"]["first_thrown_off_s"] for f in film_causes.FLOWS}


def read(out, name, revision):
    q = film_causes.read(out, name, revision)
    if q["status"] == "done" and q["stopped_by_the_program"] and q["first_thrown_off_s"] >= q["end_s"]:
        q |= {"status": "stopped", "why": f"oil was seen thrown off only after the stop: {q['stopped_by_the_program']}"}
    return q


def span(q):
    """Shortest and longest time the first oil can have taken."""
    t = q["first_thrown_off_s"]
    return (END_S, math.inf) if t is None else (t, t)


def answer(rows, ten):
    why, ratios, between, alike = [], {}, True, True
    for f in film_causes.FLOWS:
        pair = {c: rows[name_of(c, f)] for c in SPEEDS}
        if lost := [f"start {f}, {c:.0f} m/s: {q['status']}: {q['why']}" for c, q in pair.items() if q["status"] != "done"]:
            why += lost
            continue
        (slow_from, slow_to), (fast_from, fast_to) = map(span, pair.values())
        ratios[f] = (fast_from / slow_to, fast_to / slow_from)                               # lowest and highest it can be
        between &= min(slow_to, fast_to) <= ten[f] <= max(slow_to, fast_to)
        alike &= max(slow_to, fast_to, ten[f]) <= AGAINST * min(slow_from, fast_from, ten[f])
    if not why:
        if between and all(low >= FOR for low, _ in ratios.values()):
            return {"word": WORDS[FOR], "why": [], "ratios": ratios}
        if alike:
            return {"word": WORDS[AGAINST], "why": [], "ratios": ratios}
        why = [f"neither: all ratios {FOR} or more with the time at 10 m/s between the other two; nor: the three times of every start within the factor {AGAINST}"]
    return {"word": "cannot be told", "why": why, "ratios": ratios}


def judge(out):
    meta, ten = opened(out), recorded()
    rows = {n: read(out, n, meta["revision"]) for n in RUNS}
    a = answer(rows, ten)
    plain = {**a, "ratios": {f: [v if math.isfinite(v) else None for v in r] for f, r in a["ratios"].items()}}      # JSON has no infinity
    (out / "result.json").write_text(json.dumps({"note": run.NOTE, **meta, "answer": plain, "first_oil_at_10_m_s": ten, "runs": rows}, indent=1) + "\n")
    seen = lambda q: f"**{q['status']}**: {q['why']}" if q["status"] != "done" else f"later than {END_S} s" if q["first_thrown_off_s"] is None else f"{q['first_thrown_off_s']:.3f} s"
    ratio = lambda r: "-" if r is None or r[0] == 0 and r[1] == math.inf else f"{r[0]:.2f}" if r[0] == r[1] else f"above {r[0]:.2f}" if r[1] == math.inf else f"below {r[1]:.2f}"
    text = [f"# The film at two sound speeds\n\n{run.NOTE}. Program of `{meta['revision']}`. No time is judged.\n",
            f"**Answer by RULES.md: {a['word']}**" + "".join(f"\n- {w}" for w in a["why"]) + "\n\nFirst oil seen 12 mm beyond the film, 1 mm spacing.\n",
            run.table(["start", "5 m/s", "10 m/s (film_causes)", "20 m/s", "20 over 5 m/s"],
                      [[f, seen(rows[name_of(5, f)]), f"{ten[f]:.3f} s", seen(rows[name_of(20, f)]), ratio(a["ratios"].get(f))] for f in film_causes.FLOWS])]
    (out / "table.md").write_text("\n".join(text))
    print("\n".join(text))
    return 1 if a["word"] == "cannot be told" else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=("prepare", "left", "runs", "judge", "limit"))
    ap.add_argument("paths", nargs="*", type=pathlib.Path, metavar="PROGRAM OUT | OUT")
    ap.add_argument("--dry-run", action="store_true")
    o = ap.parse_args(argv)
    if len(o.paths) != {"prepare": 2, "limit": 0}.get(o.mode, 1) or o.dry_run and o.mode not in ("prepare", "runs"):
        ap.error("wrong paths or option for this mode")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))                                  # so that a run ends with this script
    paths = [p.absolute() for p in o.paths]
    try:
        if o.mode in ("limit", "left"):
            print(series2.limit() if o.mode == "limit" else "\n".join(left(*paths)))
            return 0
        return judge(*paths) if o.mode == "judge" else {"prepare": prepare, "runs": runs}[o.mode](*paths, o.dry_run)
    except run.Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main())
