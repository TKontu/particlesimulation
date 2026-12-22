#!/usr/bin/env python3
"""Card check of cell-sorted float4 listless traversal (M1-115 Tier-1 Step 2): cases, runs and verdict by RULES.md.

LLM-built (R26/A86), not expert-reviewed.

  check_listless.py prepare OUT           no card: program, case files of both sides, start states for A and B; verified by program
  check_listless.py gate OUT              no card: may the runs start? 0 yes, every GPU test passed; else exit code of the word
  check_listless.py runs OUT [--dry-run]  in a gq lease of a whole A2000: every run without a valid answer yet, mixed_2mm first
  check_listless.py judge OUT             no card: OUT/result.json and OUT/table.md

run_listless_check.sh calls them in turn.
A: locked scheme + wall_map_reach_test + shift_single_precision.
B: A + listless_float4.
Both sides use --reorder-every 1000 on mixed_2mm, fresh_2mm, splash_4mm.

Exit: 0 kept, 1 rejected, 3 cannot be told; 2 wrong call, 4 wrong program/case/state, 7 no lease or wrong card; 70 fault: no word."""
import copy
import json
import os
import pathlib
import re
import shutil
import signal
import struct
import subprocess
import sys
import traceback

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path[:0] = [
    str(ROOT / "validation" / p)
    for p in (
        "metrics/small_set",
        "runs/M1-115/order_test",
        "runs/M1-115/stage_marks",
        "runs/M1-118/central_viscosity",
        "runs/M1-118/full_set_options",
        "runs/M1-118/still_water",
    )
]
import run  # noqa: E402
from run import need  # noqa: E402
import check_central, full_set, still_water  # noqa: E402
from compare_stage_check import gpu_tests  # noqa: E402
from reorder_state import checksum  # noqa: E402

OPTION = "listless_float4"
REACH = "wall_map_reach_test"
SHIFT_F32 = "shift_single_precision"
EVERY = 1000
GAIN = 1.50  # pre-committed in RULES.md
VRAM_DROP_MIN_MIB = 135.0  # pre-committed in RULES.md
SPEED = ("mixed_2mm", "fresh_2mm", "splash_4mm")
LIMITS = ("rest_4mm", "ring_2mm", "splash_4mm", "blob_flight")
ORDERS = (0, 1, 2, 3, 4)  # 5 orders per RULES.md & decision 0033
TANK = "tank_h40"
TANK_LIMIT_PCT = 2.0
TANK_PRESSURE_MARGIN_PP = 0.15  # RULES.md
TANK_FASTEST_LIMIT_MM_S = 9.9
TANK_FASTEST_SCATTER_MM_S = 20.4  # decision 0033 point 2 & RULES.md
REPORTED_ONLY = {("blob_flight", "worst_place_off_spacings")}
OWN_TESTS = (
    "gpu_listless_neighbour_search_zero_pool_entries",
    "gpu_listless_ring_periodic_z_morris_and_central",
    "gpu_listless_tank_origin_and_plus1m_and_large_cells",
    "gpu_listless_splash_locked_scheme_reorder_and_resume",
)
KEPT, REJECTED, OPEN, FAULT = 0, 1, 3, 70
WORDS = {KEPT: "kept", REJECTED: "rejected", OPEN: "cannot be told", FAULT: "no word: fault"}


# ---- the runs

def load_set():
    s = run.load_set()
    need(
        s["cases"][TANK]["checks"]["worst_pressure_error_pct"]["limit"] == {"at_most": TANK_LIMIT_PCT},
        4,
        f"the pressure limit of {TANK} is no longer {TANK_LIMIT_PCT} %: RULES.md was written for that one",
    )
    return s


def in_order(name):
    """Cell order only on cases with a particle pool (speed cases)."""
    return ["--reorder-every", str(EVERY)] if name in SPEED else []


def legs(s, out):
    """Runs in order: (group, case, folder, side, case file, start state, save_every_s)."""
    def leg(group, n, d, side, save):
        resume = s["cases"][n].get("resume")
        state = None if not resume else out / f"state_{side}.bin"
        return group, n, out / d, side, out / f"cases_{side}" / f"{n}.json", state, save

    for n in SPEED:
        for q in ("A1", "B1", "A2", "B2"):
            yield leg(f"speed/{n}", n, f"speed/{n}/{q}", q[0], 10)
    for n in LIMITS:
        for q in "AB":
            yield leg(f"limits/{q}/{n}", n, f"limits/{q}/{n}", q, s["cases"][n].get("save_every_s"))


def tank_runs():
    return [(f"{q}_order_{k}", q, k) for k in ORDERS for q in "AB"]


def limit_dirs(out):
    return {
        "mixed_2mm": [out / f"speed/mixed_2mm/{q}1" for q in "AB"],
        **{n: [out / f"limits/{q}/{n}" for q in "AB"] for n in LIMITS},
    }


def tank_command(out, name, order):
    d = out / "tank" / name
    return [
        "timeout", "-k", "30", str(still_water.TIME_LIMIT_S),
        "bash", "-c", 'log=$1; shift; exec "$@" > "$log" 2>&1',
        "run", str(d / "run.log"),
        str(out / "tank_tool"), str(out / f"tank/cases/{name}.json"), str(d), str(order),
    ]


# ---- before the card

def for_side(s, name, text, side):
    case = json.loads(text)
    w = run.solver_options(case, s["cases"][name]["block"])
    need(
        OPTION not in w and REACH not in w and SHIFT_F32 not in w,
        4,
        f"{name} already has {OPTION}, {REACH}, or {SHIFT_F32}: scheme differs from RULES.md",
    )
    w[REACH] = True
    w[SHIFT_F32] = True
    if side == "B":
        w[OPTION] = True
    return json.dumps(case, indent=1) + "\n"


def state_with_options(old, include_listless):
    """Copy start state with exact liquid bits and updated header case options (shift_single_precision,
    and listless_float4 when include_listless=True), recomputing case_fnv1a64 and file checksum."""
    need(old[:8] == b"PSSTATE\0" and struct.unpack("<I", old[8:12])[0] == 2, 4, "the start state has another format")
    need(struct.unpack("<Q", old[-8:])[0] == checksum(old[:-8]), 4, "the start state is damaged")
    n = struct.unpack("<Q", old[12:20])[0]
    head, rest = old[20:20 + n], old[20 + n:-8]
    hash_ = json.loads(head)["case_fnv1a64"].encode()
    at = head.index(b'"case":') + 7
    case = head[at:at + len(head[at:].decode()[:json.JSONDecoder().raw_decode(head[at:].decode())[1]].encode())]
    need(f"{checksum(case):016x}".encode() == hash_, 4, "the hash in the start state is not that of its case")

    before_shift = b'"shift_wall_tangent_exact_normal":true,'
    need(case.count(before_shift) == 1 and SHIFT_F32.encode() not in case, 4, "start state unexpected for shift_single_precision")
    new = case.replace(before_shift, b'"%s":true,' % SHIFT_F32.encode() + before_shift)

    if include_listless:
        before_ll = b'"max_neighbours":'
        need(new.count(before_ll) == 1 and OPTION.encode() not in new, 4, "start state unexpected for listless_float4")
        new = new.replace(before_ll, b'"%s":true,' % OPTION.encode() + before_ll)

    need(head.count(hash_) == 1, 4, "the hash stands more than once in the header of the start state")
    head = (head[:at] + new + head[at + len(case):]).replace(hash_, f"{checksum(new):016x}".encode())
    out = old[:12] + struct.pack("<Q", len(head)) + head + rest
    return out + struct.pack("<Q", checksum(out))


def without_card(cmd):
    return subprocess.run(
        [str(a) for a in cmd],
        env={**os.environ, "CUDA_VISIBLE_DEVICES": ""},
        capture_output=True,
        text=True,
        timeout=300,
    )


def files_of(out):
    return (
        sorted(p for p in out.glob("*") if p.is_file() and p.name in ("program", "tank_tool", "state_A.bin", "state_B.bin"))
        + sorted(out.glob("cases_[AB]/*.json"))
        + sorted(out.glob("tank/cases/*.json"))
    )


def prepare(out):
    s = load_set()
    need(not (out / "run.json").exists(), 2, f"{out} is prepared already")
    state = pathlib.Path(s["state"]["path"])
    run.check_state(s, state)
    tree = out / "build/head"
    shutil.copy(tree / "target/release/particlesimulation", out / "program")
    shutil.copy(tree / "target/still_water/release/m1118-still-water", out / "tank_tool")
    wanted = list(dict.fromkeys([n for _, n, *_ in legs(s, out)] + [TANK]))
    paths, revisions = run.write_cases(s, wanted, out / "cases_of_the_set"), set()
    (out / "tank/cases").mkdir(parents=True)
    for side in "AB":
        (out / f"cases_{side}").mkdir()
        mine = {}
        for n, p in paths.items():
            text = for_side(s, n, p.read_text(), side)
            if n == TANK:
                for name, q, _ in tank_runs():
                    if q == side:
                        (out / f"tank/cases/{name}.json").write_text(text)
            else:
                mine[n] = out / f"cases_{side}" / p.name
                mine[n].write_text(text)
        revisions.add(run.identify(out / "program", mine, s))
    raw_state = state.read_bytes()
    (out / "state_A.bin").write_bytes(state_with_options(raw_state, include_listless=False))
    (out / "state_B.bin").write_bytes(state_with_options(raw_state, include_listless=True))
    for _, n, d, side, case, start, save in legs(s, out):
        r = without_card(run.command(s, n, out / "program", case, d, start, save, in_order(n)))
        need(
            r.returncode != 0 and run.NO_CARD in r.stderr,
            4,
            f"the program does not start {case} {start or ''}: {r.stderr.strip()[-400:]}",
        )
    for name, *_ in tank_runs():
        r = without_card([out / "tank_tool", out / f"tank/cases/{name}.json", "--check"])
        need(r.returncode == 0, 4, f"the tool refuses {name}: {r.stderr.strip()[-400:]}")
        q = json.loads(r.stdout)
        need(
            (q["particles"], q["steps"]) == (s["cases"][TANK]["particles"], s["cases"][TANK]["steps"]),
            4,
            f"{name} has {q['particles']} particles and {q['steps']} steps, not those of {TANK}",
        )
        revisions.add(q["code_revision"])
    head = subprocess.run(["git", "-C", str(tree), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    need(revisions == {head}, 4, f"the programs were built from {sorted(revisions)}, the head is {head}")
    meta = {
        "revision": head,
        "sha256": {p.relative_to(out).as_posix(): run.sha256(p) for p in files_of(out)},
        "both_sides": [f"wcsph.{REACH}", f"wcsph.{SHIFT_F32}", f"--reorder-every {EVERY} ({', '.join(SPEED)})"],
        "option": f"wcsph.{OPTION}",
        "scheme_sha256": s["scheme"]["sha256"],
        "state_sha256": s["state"]["sha256"],
    }
    part = out / "run.json.part"
    part.write_text(json.dumps(meta, indent=1) + "\n")
    part.replace(out / "run.json")
    print(f"ready for the card: {head}")
    return 0


# ---- the GPU tests

def tests(out):
    """What the GPU tests say alone: (exit code, reason, counts)."""
    log, ended = out / "gpu_tests.log", out / "gpu_tests.exit"
    if not log.is_file() or not ended.is_file():
        return OPEN, "the GPU tests did not run", None
    text, code = log.read_text(errors="replace"), ended.read_text().strip()
    n = gpu_tests(log) | {"exit": code}
    failed = re.findall(r"(?m)^test (\S+) \.\.\. FAILED", text)
    own = [t for t in failed if t.rsplit("::", 1)[-1] in OWN_TESTS]
    absent = [t for t in OWN_TESTS if not re.search(rf"(?m)^test (\S+::)?{t} \.\.\. ok", text)]
    said = [re.search(rf"(?ms)^---- {re.escape(t)} stdout ----$(.*?)(?=^---- |^failures:|\Z)", text) for t in failed]
    if code == "124":
        return OPEN, "the GPU tests ran into their time limit", n
    if any(q and re.search(r"CUDA_ERROR|DriverError|NVML|cudaError|CUDA error|no CUDA-capable device", q[1]) for q in said):
        return FAULT, f"GPU tests ended with an error of the driver or the card: {', '.join(failed)}", n
    if (code == "0") != (n["failed"] == 0) or n["failed"] != len(failed) or (failed and code != "101"):
        return FAULT, f"the GPU tests ended with {code}, count {n['failed']} failures and name {len(failed)}: crash or cut log", n
    if own:
        return REJECTED, f"GPU tests of the option failed: {', '.join(own)}", n
    if failed:
        return OPEN, f"other GPU tests failed, run them at the parent first: {', '.join(failed)}", n
    if absent:
        return OPEN, f"GPU tests of the option did not run: {', '.join(absent)}", n
    return KEPT, "", n


def gate(out):
    code, why, n = tests(out)
    print(f"every GPU test passed: {n}" if code == KEPT else f"no run is started: {why}")
    return code


# ---- reading the runs

def had(rec, block):
    return rec[block]["params"] if block == "couette" else rec["case"]["wcsph"]


def case_without_option(case):
    q = copy.deepcopy(case)
    if isinstance(q, dict):
        w = q.get("wcsph")
        if isinstance(w, dict):
            w.pop(OPTION, None)
        for k in list(q):
            if k.endswith("_path") or k in ("output_dir", "out"):
                q.pop(k, None)
    return q


def params_without_option(params):
    q = copy.deepcopy(params)
    if isinstance(q, dict):
        q.pop(OPTION, None)
    return q


def read(s, out, meta, leg):
    _, n, d, side, *_ = leg
    q = {"at": d.relative_to(out).as_posix(), "case": n, "side": side, "is": "missing", "why": "not run", "unfit": [], "leg": None}
    if not (d / "leg.json").exists():
        return q
    try:
        raw, v = json.loads((d / "leg.json").read_text()), run.read_leg(s, n, d)
        q |= {"why": v["why"], "leg": v}
        if v["status"] == "stopped":
            own = full_set.stop_of(v["why"])[0] is not None
            return q | {"is": "late" if raw["timed_out"] else "own stop" if own else "fault"}
        if v["status"] != "done":
            return q | {"is": "fault"}
        rec, block = v["record"], s["cases"][n]["block"]
        save_errors = (rec[block].get("saved_states") or {}).get("errors")
        if save_errors:
            detail = f"({len(save_errors)}): {save_errors[0]}" if isinstance(save_errors, list) else f": {save_errors}"
            return q | {"is": "fault", "why": f"states could not be saved {detail}"}
        w, every = had(rec, block), ((rec.get("scene") or {}).get("cell_order") or {}).get("intervals") or []
        q["recorded_case"] = rec.get("case")
        if block == "couette":
            q["recorded_params"] = (rec.get("couette") or {}).get("params")
        q["unfit"] = [
            t
            for t, bad in (
                ("another process was on the card, or that is not known", v["alone"] is not True),
                (f"ran on {v['device']}", v["device"] != s["device"]),
                (f"made by {v['revision']}, not {meta['revision']}", v["revision"] != meta["revision"]),
                (f"its record says {'no ' if side == 'B' else ''}{OPTION}", w.get(OPTION, False) is not (side == "B")),
                (f"its record says no {REACH}", w.get(REACH, False) is not True),
                (f"its record says no {SHIFT_F32}", w.get(SHIFT_F32, False) is not True),
                (
                    f"its record does not say that the oil was kept in order every {EVERY} steps: {every}",
                    bool(in_order(n)) and (not every or every[-1].get("every") != EVERY),
                ),
            )
            if bad
        ]
        return q | {"is": "whole"}
    except Exception as e:  # noqa: BLE001
        return q | {"is": "fault", "why": f"cannot be read: {type(e).__name__} {e}"}


def read_tank(out, meta, name, side, order):
    d = out / "tank" / name
    q = {"at": f"tank/{name}", "case": TANK, "side": side, "is": "missing", "why": "not run", "unfit": [], "leg": None}
    if not (d / "end.txt").exists():
        return q
    try:
        v = still_water.read_run(out / "tank", name, meta["revision"], order)
        q |= {"why": v["why"], "leg": v}
        if v["status"] == "stopped":
            if (d / "result.json").exists():
                stopped = json.loads((d / "result.json").read_text()).get("stopped") or ""
                own = full_set.stop_of(stopped)[0] is not None
            else:
                own = full_set.stop_of(v["why"].split(": ", 1)[-1])[0] is not None
            return q | {"is": "late" if "over the time limit" in v["why"] else "own stop" if own else "fault"}
        if v["status"] == "done":
            rec = json.loads((d / "result.json").read_text())
            on = rec["case"]["wcsph"].get(OPTION, False)
            q["recorded_case"] = rec["case"]
            q["unfit"] = [
                t
                for t, bad in (
                    ("another process was on the card, or that is not known", check_central.alone(d / "card") is not True),
                    (f"its record says {OPTION} = {on}", on is not (side == "B")),
                )
                if bad
            ]
        else:
            q["unfit"] = [v["why"]]
        return q | {"is": "whole"}
    except Exception as e:  # noqa: BLE001
        return q | {"is": "fault", "why": f"cannot be read: {type(e).__name__} {e}"}


def counts(q):
    return q["is"] == "whole" and not q["unfit"]


def pairs(s, out, name, rows):
    mine = [rows[f"speed/{name}/{q}"] for q in ("A1", "B1", "A2", "B2")]
    if not all(map(counts, mine)):
        return None, []
    c = run.judge_speed_case(s, name, out / "speed" / name)
    return c, [p["ratio"] for p in c["pairs"]] if c["word"] == "told" else []


def gain(ratios):
    """Word of the two mixed_2mm ratios against GAIN (1.50); None if straddling or incomplete."""
    return None if len(ratios) != 2 or min(ratios) < GAIN <= max(ratios) else min(ratios) >= GAIN


# ---- on the card

def speed_rows(s, out, meta, name):
    return {q["at"]: q for leg in legs(s, out) if leg[0] == f"speed/{name}" for q in [read(s, out, meta, leg)]}


def settled(s, out, meta, group):
    if not group.startswith("speed/"):
        (leg,) = [g for g in legs(s, out) if g[0] == group]
        q = read(s, out, meta, leg)
        return counts(q) or q["is"] == "own stop"
    name = group.split("/")[1]
    rows = speed_rows(s, out, meta, name)
    if any(q["is"] == "own stop" for q in rows.values()):
        return all(counts(q) or q["is"] == "own stop" for q in rows.values())
    return len(pairs(s, out, name, rows)[1]) == 2


def put_aside(out, at):
    if (out / at).exists():
        k = 1
        while (out / "attempts" / str(k) / at).exists():
            k += 1
        to = out / "attempts" / str(k) / at
        to.parent.mkdir(parents=True, exist_ok=True)
        (out / at).rename(to)
        print(f"repeated: {at}; the earlier attempt is in {to}", flush=True)


def tank_leg(out, name, order):
    d = out / "tank" / name
    d.mkdir()
    code = check_central.watch(d / "card", tank_command(out, name, order))
    (d / "end.txt").write_text(f"over the time limit of {still_water.TIME_LIMIT_S} s\n" if code == 124 else f"exit {code}\n")
    print(f"tank/{name}: exit {code}", flush=True)


def runs(out, dry):
    s = load_set()
    if dry:
        print(f"# case files: {out}/cases_A ({REACH} + {SHIFT_F32}) and {out}/cases_B (+ {OPTION})")
        for _, n, d, _, case, state, save in legs(s, out):
            print(*run.command(s, n, out / "program", case, d, state, save, in_order(n)), ">", d / "run.log", "2>&1")
        for name, _, order in tank_runs():
            print(out / "tank_tool", out / f"tank/cases/{name}.json", out / "tank" / name, order, ">", out / "tank" / name / "run.log", "2>&1")
        return 0
    meta = json.loads((out / "run.json").read_text())
    need(tests(out)[0] == KEPT, 4, "the GPU tests have not all passed")
    need(meta["sha256"] == {p.relative_to(out).as_posix(): run.sha256(p) for p in files_of(out)}, 4, "program, case or state changed since prepare")
    run.check_state(s, pathlib.Path(s["state"]["path"]))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    card = run.check_card(s)
    groups = {}
    for leg in legs(s, out):
        groups.setdefault(leg[0], []).append(leg)
    for group, mine in groups.items():
        if settled(s, out, meta, group):
            print(f"has its answer: {group}", flush=True)
        else:
            put_aside(out, group)
            for _, n, d, _, case, state, save in mine:
                run.run_leg(s, n, out / "program", case, d, card, state, save, in_order(n))
        if group == "speed/mixed_2mm" and gain(pairs(s, out, "mixed_2mm", speed_rows(s, out, meta, "mixed_2mm"))[1]) is False:
            print(f"both pairs of mixed_2mm are below {GAIN}: the rest is not run", flush=True)
            return 0
    for name, side, order in tank_runs():
        q = read_tank(out, meta, name, side, order)
        if counts(q) or q["is"] == "own stop":
            print(f"has its answer: tank/{name}", flush=True)
        else:
            put_aside(out, f"tank/{name}")
            tank_leg(out, name, order)
    return 0


# ---- the word

def gpu_h_per_s(q):
    if not counts(q):
        return None
    rec = q["leg"]["record"]
    sc = rec.get("scene") or {}
    dt = sc.get("dt_s")
    sp = q["leg"]["speed"]
    steps = sp.get("steps")
    loop_s = sp.get("loop_s")
    if dt and steps and loop_s:
        sim_s = steps * dt
        if sim_s > 0:
            return (loop_s / 3600.0) / sim_s
    return None


def judge(out):
    for p in ("result.json", "table.md"):
        (out / p).unlink(missing_ok=True)
    s, faults, broken, open_ = load_set(), [], [], []

    def rule(ok, what):
        if ok is not True:
            (open_ if ok is None else broken).append(what)

    code, why, n = tests(out)
    result = {
        "note": f"{run.NOTE}; rules: validation/runs/M1-115/listless_float4/RULES.md",
        "option": f"wcsph.{OPTION}",
        "both_sides": [f"wcsph.{REACH}", f"wcsph.{SHIFT_F32}", f"--reorder-every {EVERY} in {', '.join(SPEED)}"],
        "gpu_tests": n,
    }
    tables = []
    if code != KEPT:
        {REJECTED: broken, OPEN: open_, FAULT: faults}[code].append(why)
    else:
        tables = judge_runs(s, out, json.loads((out / "run.json").read_text()), result, rule, faults)
    code = FAULT if faults else REJECTED if broken else OPEN if open_ else KEPT
    result |= {"word": WORDS[code], "exit": code, "faults": faults, "rules_broken": broken, "cannot_be_told": open_}
    text = "\n".join([
        f"# Cell-sorted float4 listless traversal: {WORDS[code]}\n\n{run.NOTE}. Rules: validation/runs/M1-115/listless_float4/RULES.md. One program. A: locked scheme + {REACH} + {SHIFT_F32}. B: A + {OPTION}. {', '.join(SPEED)} in cell order.\n",
        *[f"- fault: {w}" for w in faults],
        *[f"- broken: {w}" for w in broken],
        *[f"- cannot be told: {w}" for w in open_],
        f"\nGPU tests: {n}\n",
        *tables,
    ])
    (out / "table.md").write_text(text)
    part = out / "result.json.part"
    part.write_text(json.dumps(result, indent=1, allow_nan=False, default=str) + "\n")
    part.replace(out / "result.json")
    print(text)
    return code


def judge_runs(s, out, meta, result, rule, faults):
    result["revision"] = meta["revision"]
    every = list(legs(s, out))
    rows = {q["at"]: q for leg in every for q in [read(s, out, meta, leg)]}
    tank = {name: read_tank(out, meta, name, side, order) for name, side, order in tank_runs()}

    # 1. Speed gate.
    speed = {}
    for n in SPEED:
        speed[n] = pairs(s, out, n, rows)
        c = speed[n][0]
        if c:
            faults += [w for w in c["why"] if "the judge failed" in w]
            rule(True if c["word"] == "told" else None, f"speed of {n}: {'; '.join(c['why'])}")
    won = gain(speed["mixed_2mm"][1])
    if len(speed["mixed_2mm"][1]) == 2:
        rule(won, f"mixed_2mm gained {speed['mixed_2mm'][1][0]:.3f} and {speed['mixed_2mm'][1][1]:.3f}, {GAIN} is asked in both pairs")
    for n in SPEED[1:]:
        if len(speed[n][1]) == 2:
            ratio = sum(speed[n][1]) / 2
            rule(ratio >= s["speed_rule"]["loss_on_any_case"], f"{n} lost speed: {ratio:.3f}")

    # 2. Every run is present and valid.
    partner = lambda at: at.replace("/B", "/A", 1) if not at.startswith("tank/") else at.replace("B_", "A_", 1)
    all_ = rows | {q["at"]: q for q in tank.values()}
    for at, q in all_.items():
        if q["is"] == "fault":
            faults.append(f"{at}: {q['why']}")
        elif q["is"] == "own stop":
            rule(False if q["side"] == "B" and counts(all_[partner(at)]) else None, f"{at} was stopped by the program: {q['why']}")
        elif q["is"] == "late" or q["is"] == "missing" and won is not False:
            rule(None, f"{at} {q['is']}: {q['why']}")
        for w in q["unfit"]:
            rule(None, f"{at}: {w}")

    # 2b. Recorded cases match apart from OPTION.
    for at, q in all_.items():
        if q["side"] == "B":
            a = all_[partner(at)]
            if counts(a) and counts(q):
                diff = run.differences(case_without_option(a.get("recorded_case")), case_without_option(q.get("recorded_case")))
                if "recorded_params" in a or "recorded_params" in q:
                    diff += [f"/params{p}" for p in run.differences(params_without_option(a.get("recorded_params")), params_without_option(q.get("recorded_params")))]
                if diff:
                    rule(None, f"{at} and {partner(at)}: recorded cases differ apart from {OPTION}: {', '.join(diff)}")
    for n in SPEED:
        a1, a2 = rows[f"speed/{n}/A1"], rows[f"speed/{n}/A2"]
        if counts(a1) and counts(a2):
            diff = run.differences(case_without_option(a1.get("recorded_case")), case_without_option(a2.get("recorded_case")))
            if diff:
                rule(None, f"{a1['at']} and {a2['at']}: recorded cases differ: {', '.join(diff)}")

    # 3. Memory & listless layout requirement on mixed_2mm (RULES.md).
    mem_info = {}
    for k in ("1", "2"):
        a, b = rows[f"speed/mixed_2mm/A{k}"], rows[f"speed/mixed_2mm/B{k}"]
        if counts(a) and counts(b):
            pa = (a["leg"]["record"].get("scene") or {}).get("performance") or a["leg"]["record"].get("performance") or {}
            pb = (b["leg"]["record"].get("scene") or {}).get("performance") or b["leg"]["record"].get("performance") or {}
            nl_b = pb.get("neighbour_lists") or {}
            is_ll = nl_b.get("layout") == "listless_float4" and nl_b.get("entries") == 0
            rule(is_ll, f"mixed_2mm B{k} performance.neighbour_lists is not listless with 0 entries: {nl_b}")
            va, vb = pa.get("peak_device_memory_mib"), pb.get("peak_device_memory_mib")
            if va is not None and vb is not None:
                drop = float(va) - float(vb)
                mem_info[f"pair{k}"] = {"A_mib": va, "B_mib": vb, "drop_mib": drop, "neighbour_lists_B": nl_b}
                rule(drop >= VRAM_DROP_MIN_MIB, f"mixed_2mm pair {k} peak VRAM drop {drop:.1f} MiB (A={va}, B={vb}) < {VRAM_DROP_MIN_MIB:.0f} MiB")
            else:
                rule(None, f"mixed_2mm pair {k} missing peak_device_memory_mib (A={va}, B={vb})")
    result["memory_mixed_2mm"] = mem_info

    # 4. Option did something: final states differ.
    result["last_state"] = {}
    for n in SPEED:
        a, b = (rows[f"speed/{n}/{q}1"] for q in "AB")
        if counts(a) and counts(b):
            h = result["last_state"][n] = [q["leg"]["record"]["scene"].get("final_state_fnv1a64") for q in (a, b)]
            rule(None if None in h or h[0] == h[1] else True, f"{n}: the last states of A and B are {'not known' if None in h else 'the same: the option did nothing'}")

    # 5. Tolerances and limits.
    result["tolerance"], result["limits"], known = {}, {}, {}

    def figures(n, q):
        if not counts(q):
            return {}
        if q["at"] not in known:
            try:
                known[q["at"]] = run.figures(s, n, out / q["at"], q["leg"])
            except Exception as e:  # noqa: BLE001
                known[q["at"]] = {}
                faults.append(f"{q['at']}: the judge failed: {type(e).__name__} {e}")
        return known[q["at"]]

    def within(n, what, a, b):
        if counts(a) and counts(b):
            for k, r in s["parity"]["tolerance"].get(n, {}).items():
                t = result["tolerance"].setdefault(f"{n} {what}", {})[k] = run.tolerance(r, figures(n, a).get(k), figures(n, b).get(k))
                rule(t["inside"], f"{n} {what}: {k} {run.show(t['old'])} and {run.show(t['new'])}, {run.limit_text(r)}")

    for n in SPEED:
        for k in "12":
            within(n, f"B{k} against A{k}", *(rows[f"speed/{n}/{q}{k}"] for q in "AB"))
    for n, dirs in limit_dirs(out).items():
        a, b = (rows[d.relative_to(out).as_posix()] for d in dirs)
        if n != "mixed_2mm":
            within(n, "with the saved states of the quick part", a, b)
        if not (counts(a) and counts(b)):
            continue
        of = lambda d, accepted: run.judge_case(s, n, d, accepted)
        old = of(dirs[0], None)
        values = {k: v["value"] for k, v in old["checks"].items()}
        new = of(dirs[1], {"cases": {n: {"values": values}}})
        faults += [f"{d.relative_to(out)}: {q['why']}" for d, q in zip(dirs, (old, new)) if q["why"]]
        result["limits"][n] = {k: {"A": values.get(k), "B": v["value"], "limit": v["limit"], "word_A": old["checks"][k]["word"], "word": v["word"]} for k, v in new["checks"].items()}
        for k, v in new["checks"].items():
            if (n, k) in REPORTED_ONLY:
                continue
            if v["word"] in run.BAD:
                fails = v["word"].startswith("fails")
                rule(False if fails and not old["checks"][k]["word"].startswith("fails") else None, f"{n} {k} with the option: {v['word']} ({run.show(v['value'])}; without it {run.show(values.get(k))})")

    # 6. Still water (tank_h40) across 5 orders per RULES.md.
    good = {name: q["leg"] for name, q in tank.items() if counts(q)}
    result[TANK] = {name: {k: v[k] for k in ("mean_mm_s", "largest_mm_s", "at_end_mm_s", "worst_pressure_error_pct", "inside_tank")} for name, v in good.items()}
    if len(good) == len(tank):
        lost = {q: [k for k in ORDERS if good[f"{q}_order_{k}"]["inside_tank"] != s["cases"][TANK]["particles"]] for q in "AB"}
        rule(not lost["B"] or (None if lost["A"] else False), f"{TANK} lost particles with B in orders {lost['B']}, with A in {lost['A']}")

        p_a = [good[f"A_order_{k}"]["worst_pressure_error_pct"] for k in ORDERS]
        p_b = [good[f"B_order_{k}"]["worst_pressure_error_pct"] for k in ORDERS]
        miss_a = [k for k, v in zip(ORDERS, p_a) if not v <= TANK_LIMIT_PCT]
        miss_b = [k for k, v in zip(ORDERS, p_b) if not v <= TANK_LIMIT_PCT]
        max_a, max_b = max(p_a), max(p_b)
        if miss_b:
            if len(miss_b) >= len(miss_a) + 2 or max_b > max_a + TANK_PRESSURE_MARGIN_PP:
                rule(False, f"{TANK} pressure > {TANK_LIMIT_PCT:g}% with B in orders {miss_b} (max {max_b:.3f}% vs A max {max_a:.3f}%, A misses {miss_a})")
            elif len(miss_b) == len(miss_a) + 1:
                rule(None, f"{TANK} pressure > {TANK_LIMIT_PCT:g}% with B in one more order than A ({miss_b} vs {miss_a}, max {max_b:.3f}% vs {max_a:.3f}%)")

        f_a = [good[f"A_order_{k}"]["largest_mm_s"] for k in ORDERS]
        f_b = [good[f"B_order_{k}"]["largest_mm_s"] for k in ORDERS]
        worst_fa, worst_fb = max(f_a), max(f_b)
        if worst_fa <= TANK_FASTEST_LIMIT_MM_S:
            rule(worst_fb <= TANK_FASTEST_LIMIT_MM_S, f"{TANK} fastest_mm_s with B ({worst_fb:.2f} mm/s) exceeds {TANK_FASTEST_LIMIT_MM_S} while all 5 A orders passed (max {worst_fa:.2f})")
        else:
            cap = worst_fa + TANK_FASTEST_SCATTER_MM_S
            rule(worst_fb <= cap, f"{TANK} fastest_mm_s worst of 5 orders with B ({worst_fb:.2f} mm/s) exceeds A worst ({worst_fa:.2f}) + {TANK_FASTEST_SCATTER_MM_S} scatter = {cap:.2f}")

    # Summary speed + GPU-h/s + stages
    def stage_s(q, st):
        return (q["leg"]["speed"]["stages"].get(st) or {}).get("seconds") if counts(q) else None

    result["speed"] = {
        n: {
            "pairs": p,
            "psps": (c or {}).get("psps"),
            "why": (c or {}).get("why"),
            "repeats_differ_by": (c or {}).get("repeats_differ_by"),
            "gpu_h_per_s": {q: gpu_h_per_s(rows[f"speed/{n}/{q}"]) for q in ("A1", "B1", "A2", "B2")},
            "stages_A1_s": {st: stage_s(rows[f"speed/{n}/A1"], st) for st in ("neighbour_list", "fluid_rates", "second_density_rate", "shift")} if counts(rows[f"speed/{n}/A1"]) else {},
            "stages_B1_s": {st: stage_s(rows[f"speed/{n}/B1"], st) for st in ("neighbour_list", "fluid_rates", "second_density_rate", "shift")} if counts(rows[f"speed/{n}/B1"]) else {},
        }
        for n, (c, p) in speed.items()
    }
    return [
        "## Speed\n",
        run.table(
            ["case", "A, million", "B, million", "B1/A1", "B2/A2", "GPU-h/s A1", "GPU-h/s B1"],
            [
                [
                    f"`{n}`",
                    run.million((v["psps"] or {}).get("A")),
                    run.million((v["psps"] or {}).get("B")),
                    *([f"{p:.3f}" for p in v["pairs"]] or ["-", "-"]),
                    run.show(v["gpu_h_per_s"]["A1"]),
                    run.show(v["gpu_h_per_s"]["B1"]),
                ]
                for n, v in result["speed"].items()
            ],
        ),
        "Million fluid-particle-steps per second.\n",
        "## Memory (`mixed_2mm`)\n",
        run.table(
            ["pair", "A peak MiB", "B peak MiB", "drop MiB", "B layout", "B entries"],
            [
                [k, run.show(v["A_mib"]), run.show(v["B_mib"]), run.show(v["drop_mib"]), str(v["neighbour_lists_B"].get("layout")), str(v["neighbour_lists_B"].get("entries"))]
                for k, v in mem_info.items()
            ],
        ),
        "## Tolerances\n",
        run.table(
            ["runs", "figure", "A", "B", "rule", "word"],
            [
                [w, k, run.show(t["old"]), run.show(t["new"]), run.limit_text(t["rule"]), {True: "inside", False: "**outside**", None: "cannot be told"}[t["inside"]]]
                for w, v in result["tolerance"].items()
                for k, t in v.items()
            ],
            2,
        ),
        "## Limits\n",
        run.table(
            ["case", "figure", "A", "B", "limit", "word of B"],
            [
                [f"`{n}`", k, run.show(v["A"]), run.show(v["B"]), run.limit_text(v["limit"]), v["word"]]
                for n, q in result["limits"].items()
                for k, v in q.items()
            ],
            2,
        ),
        f"## Still water, {TANK} (5 orders)\n",
        run.table(
            ["run", "mean fastest >1s, mm/s", "largest, mm/s", "worst pressure error, %", "inside"],
            [[name, *(run.show(v[k]) for k in ("mean_mm_s", "largest_mm_s", "worst_pressure_error_pct", "inside_tank"))] for name, v in result[TANK].items()],
        ),
    ]


def main(argv):
    if not (len(argv) == 2 and argv[0] in ("prepare", "gate", "runs", "judge") or len(argv) == 3 and argv[0] == "runs" and argv[2] == "--dry-run"):
        print(__doc__, file=sys.stderr)
        return 2
    out = pathlib.Path(argv[1]).absolute()
    try:
        return {"prepare": prepare, "gate": gate, "runs": lambda o: runs(o, len(argv) == 3), "judge": judge}[argv[0]](out)
    except run.Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return e.code
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return FAULT


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
