#!/usr/bin/env python3
"""The card check of the particle shift in single precision (M1-115): cases, runs and the word by RULES.md. LLM-built (R26/A78), not expert-reviewed.

  check_shift.py prepare OUT           no card: program, case files of both sides, the start state for the option; everything is read by the program once
  check_shift.py gate OUT              no card: may the runs start? 0 yes, every GPU test passed; otherwise the exit code of the word the tests give alone
  check_shift.py runs OUT [--dry-run]  in a gq lease of a whole card: every run that has no valid answer yet, mixed_2mm first
  check_shift.py judge OUT             no card: OUT/result.json and OUT/table.md
run_shift_check.sh calls them in turn. A: the locked scheme. B: the same with the option. Both with the reach test, and with the oil in cell order.

Exit: 0 kept, 1 rejected, 3 cannot be told; 2 wrong call, 4 wrong program, case or state, 7 no lease or wrong card; 70 fault: no word."""
import copy, json, os, pathlib, re, shutil, signal, struct, subprocess, sys, traceback

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path[:0] = [str(ROOT / "validation" / p) for p in ("metrics/small_set", "runs/M1-115/order_test", "runs/M1-115/stage_marks", "runs/M1-118/central_viscosity", "runs/M1-118/full_set_options", "runs/M1-118/still_water")]
import run                                                                                   # before the two below, which would look for it in their own checkout
from run import need
import check_central, full_set, still_water
from compare_stage_check import gpu_tests
from reorder_state import checksum

OPTION, REACH, EVERY = "shift_single_precision", "wall_map_reach_test", 1000
GAIN = 1.3                                                                                   # decision 0033; every other limit is that of cases.json
SPEED, LIMITS, ORDERS = ("mixed_2mm", "fresh_2mm", "splash_4mm"), ("rest_4mm", "ring_2mm", "splash_4mm", "blob_flight"), (0, 1, 2)
TANK, TANK_LIMIT_PCT = "tank_h40", 2.0
REPORTED_ONLY = {("blob_flight", "worst_place_off_spacings")}                                # RULES.md Changes 2026-12-21: misses limit 1 without the option too; reported, carries no word
OWN_TESTS = ("gpu_single_precision_shift_is_close_to_the_rule_for_every_rule_at_walls", "gpu_shift_of_the_locked_scheme_stays_along_the_wall_with_the_option",
             "gpu_scene_with_the_locked_scheme_runs_with_the_shift_in_single_precision")
KEPT, REJECTED, OPEN, FAULT = 0, 1, 3, 70
WORDS = {KEPT: "kept", REJECTED: "rejected", OPEN: "cannot be told", FAULT: "no word: fault"}


# ---- the runs

def load_set():
    s = run.load_set()
    need(s["cases"][TANK]["checks"]["worst_pressure_error_pct"]["limit"] == {"at_most": TANK_LIMIT_PCT}, 4, f"the pressure limit of {TANK} is no longer {TANK_LIMIT_PCT} %: RULES.md was written for that one")
    return s


def in_order(name):
    """The program keeps the oil in cell order only where it has a particle pool: the cases whose speed is judged. It refuses the option for rest_4mm."""
    return ["--reorder-every", str(EVERY)] if name in SPEED else []


def legs(s, out):
    """The runs of the program in order: (group, case, folder, side, case file, start state, interval of the saved states). A group is repeated as a whole."""
    def leg(group, n, d, side, save):
        resume = s["cases"][n].get("resume")
        state = None if not resume else out / "state_shift.bin" if side == "B" else pathlib.Path(s["state"]["path"])
        return group, n, out / d, side, out / f"cases_{side}" / f"{n}.json", state, save
    for n in SPEED:
        for q in ("A1", "B1", "A2", "B2"):
            yield leg(f"speed/{n}", n, f"speed/{n}/{q}", q[0], 10)                           # 10 s: only the save before the last step
    for n in LIMITS:
        for q in "AB":
            yield leg(f"limits/{q}/{n}", n, f"limits/{q}/{n}", q, s["cases"][n].get("save_every_s"))


def tank_runs():
    return [(f"{q}_order_{k}", q, k) for k in ORDERS for q in "AB"]


def limit_dirs(out):
    """Where the runs of a case with limits are. mixed_2mm saves the same states in both parts, so it is read from its first pair."""
    return {"mixed_2mm": [out / f"speed/mixed_2mm/{q}1" for q in "AB"], **{n: [out / f"limits/{q}/{n}" for q in "AB"] for n in LIMITS}}


def tank_command(out, name, order):
    d = out / "tank" / name
    return ["timeout", "-k", "30", str(still_water.TIME_LIMIT_S), "bash", "-c", 'log=$1; shift; exec "$@" > "$log" 2>&1', "run", str(d / "run.log"), str(out / "tank_tool"), str(out / f"tank/cases/{name}.json"), str(d), str(order)]


# ---- before the card

def for_side(s, name, text, side):
    case = json.loads(text)
    w = run.solver_options(case, s["cases"][name]["block"])
    need(OPTION not in w and REACH not in w, 4, f"{name} has {OPTION} or {REACH} already: the scheme of the set is not the one RULES.md compares with")
    w[REACH] = True
    if side == "B":
        w[OPTION] = True
    return json.dumps(case, indent=1) + "\n"


def state_with_option(old):
    """The start state as a run with the option would name it: the same liquid, bit for bit, the option in the case of its header, hash and checksum made new.
    As state_with_option of half_map, whose option stands at another place in the header."""
    need(old[:8] == b"PSSTATE\0" and struct.unpack("<I", old[8:12])[0] == 2, 4, "the start state has another format")
    need(struct.unpack("<Q", old[-8:])[0] == checksum(old[:-8]), 4, "the start state is damaged")
    n = struct.unpack("<Q", old[12:20])[0]
    head, rest = old[20:20 + n], old[20 + n:-8]
    hash_ = json.loads(head)["case_fnv1a64"].encode()
    at = head.index(b'"case":') + 7
    case = head[at:at + len(head[at:].decode()[:json.JSONDecoder().raw_decode(head[at:].decode())[1]].encode())]
    need(f"{checksum(case):016x}".encode() == hash_, 4, "the hash in the start state is not that of its case")
    before = b'"shift_wall_tangent_exact_normal":true,'                                      # keys are written in the order of the alphabet
    need(case.count(before) == 1 and OPTION.encode() not in case, 4, "the start state is not one of a run with the locked rule at walls and without the option")
    new = case.replace(before, b'"%s":true,' % OPTION.encode() + before)
    need(head.count(hash_) == 1, 4, "the hash stands more than once in the header of the start state")
    head = (head[:at] + new + head[at + len(case):]).replace(hash_, f"{checksum(new):016x}".encode())
    out = old[:12] + struct.pack("<Q", len(head)) + head + rest
    return out + struct.pack("<Q", checksum(out))


def without_card(cmd):
    return subprocess.run([str(a) for a in cmd], env={**os.environ, "CUDA_VISIBLE_DEVICES": ""}, capture_output=True, text=True, timeout=300)


def files_of(out):
    return sorted(p for p in out.glob("*") if p.is_file() and p.name in ("program", "tank_tool", "state_shift.bin")) + sorted(out.glob("cases_[AB]/*.json")) + sorted(out.glob("tank/cases/*.json"))


def prepare(out):
    s, state = load_set(), None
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
    (out / "state_shift.bin").write_bytes(state_with_option(state.read_bytes()))
    for _, n, d, side, case, start, save in legs(s, out):                                    # without a card the program gets as far as asking for one
        r = without_card(run.command(s, n, out / "program", case, d, start, save, in_order(n)))
        need(r.returncode != 0 and run.NO_CARD in r.stderr, 4, f"the program does not start {case} {start or ''}: {r.stderr.strip()[-400:]}")
    for name, *_ in tank_runs():
        r = without_card([out / "tank_tool", out / f"tank/cases/{name}.json", "--check"])
        need(r.returncode == 0, 4, f"the tool refuses {name}: {r.stderr.strip()[-400:]}")
        q = json.loads(r.stdout)
        need((q["particles"], q["steps"]) == (s["cases"][TANK]["particles"], s["cases"][TANK]["steps"]), 4, f"{name} has {q['particles']} particles and {q['steps']} steps, not those of {TANK}")
        revisions.add(q["code_revision"])
    head = subprocess.run(["git", "-C", str(tree), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    need(revisions == {head}, 4, f"the programs were built from {sorted(revisions)}, the head is {head}")
    meta = {"revision": head, "sha256": {p.relative_to(out).as_posix(): run.sha256(p) for p in files_of(out)}, "both_sides": [f"wcsph.{REACH}", f"--reorder-every {EVERY} ({', '.join(SPEED)})"], "option": f"wcsph.{OPTION}",
            "scheme_sha256": s["scheme"]["sha256"], "state_sha256": s["state"]["sha256"]}
    part = out / "run.json.part"                                                             # the file says that everything above is there
    part.write_text(json.dumps(meta, indent=1) + "\n")
    part.replace(out / "run.json")
    print(f"ready for the card: {head}")
    return 0


# ---- the GPU tests

def tests(out):
    """What the GPU tests say alone: (exit code, reason, counts). 0: every one passed and those of the option ran."""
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
        return FAULT, f"the GPU tests ended with {code}, count {n['failed']} failures and name {len(failed)}: a test program crashed, or the log is cut", n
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
    """The solver options a record names."""
    return rec[block]["params"] if block == "couette" else rec["case"]["wcsph"]


def case_without_option(case):
    """A recorded case dict without the option under test (or output paths), so A and B can be compared."""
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
    """A recorded couette params dict without the option under test."""
    q = copy.deepcopy(params)
    if isinstance(q, dict):
        q.pop(OPTION, None)
    return q


def read(s, out, meta, leg):
    """One run: what it is (whole, own stop, late, missing, fault), why, and for a whole one why it does not count."""
    _, n, d, side, *_ = leg
    q = {"at": d.relative_to(out).as_posix(), "case": n, "side": side, "is": "missing", "why": "not run", "unfit": [], "leg": None}
    if not (d / "leg.json").exists():
        return q
    try:
        raw, v = json.loads((d / "leg.json").read_text()), run.read_leg(s, n, d)
        q |= {"why": v["why"], "leg": v}
        if v["status"] == "stopped":
            # Only the solver guards listed in full_set.py count as a stop by the program; everything else (card errors, wrong step count, crashes) is a fault.
            own = full_set.stop_of(v["why"])[0] is not None
            return q | {"is": "late" if raw["timed_out"] else "own stop" if own else "fault"}
        if v["status"] != "done":
            return q | {"is": "fault"}                                                       # prepare had every case read by this program
        rec, block = v["record"], s["cases"][n]["block"]
        save_errors = (rec[block].get("saved_states") or {}).get("errors")
        if save_errors:
            detail = f"({len(save_errors)}): {save_errors[0]}" if isinstance(save_errors, list) else f": {save_errors}"
            return q | {"is": "fault", "why": f"states could not be saved {detail}"}
        w, every = had(rec, block), ((rec.get("scene") or {}).get("cell_order") or {}).get("intervals") or []
        q["recorded_case"] = rec.get("case")
        if block == "couette":
            q["recorded_params"] = (rec.get("couette") or {}).get("params")
        q["unfit"] = [t for t, bad in (
            ("another process was on the card, or that is not known", v["alone"] is not True), (f"ran on {v['device']}", v["device"] != s["device"]), (f"made by {v['revision']}, not {meta['revision']}", v["revision"] != meta["revision"]),
            (f"its record says {'no ' if side == 'B' else ''}{OPTION}", w.get(OPTION, False) is not (side == "B")), (f"its record says no {REACH}", w.get(REACH, False) is not True),
            (f"its record does not say that the oil was kept in order every {EVERY} steps: {every}", bool(in_order(n)) and (not every or every[-1].get("every") != EVERY))) if bad]
        return q | {"is": "whole"}
    except Exception as e:  # noqa: BLE001  whatever is wrong with the files of a run is a fault, never an answer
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
            q["unfit"] = [t for t, bad in (("another process was on the card, or that is not known", check_central.alone(d / "card") is not True), (f"its record says {OPTION} = {on}", on is not (side == "B"))) if bad]
        else:
            q["unfit"] = [v["why"]]                                                          # of another program, case or order
        return q | {"is": "whole"}
    except Exception as e:  # noqa: BLE001
        return q | {"is": "fault", "why": f"cannot be read: {type(e).__name__} {e}"}


def counts(q):
    return q["is"] == "whole" and not q["unfit"]


def pairs(s, out, name, rows):
    """The two ratios of a speed case, if its four runs count and the set can tell them."""
    mine = [rows[f"speed/{name}/{q}"] for q in ("A1", "B1", "A2", "B2")]
    if not all(map(counts, mine)):
        return None, []
    c = run.judge_speed_case(s, name, out / "speed" / name)
    return c, [p["ratio"] for p in c["pairs"]] if c["word"] == "told" else []


def gain(ratios):
    """The word of the two ratios of mixed_2mm; None: no answer."""
    return None if len(ratios) != 2 or min(ratios) < GAIN <= max(ratios) else min(ratios) >= GAIN


# ---- on the card

def speed_rows(s, out, meta, name):
    return {q["at"]: q for leg in legs(s, out) if leg[0] == f"speed/{name}" for q in [read(s, out, meta, leg)]}


def settled(s, out, meta, group):
    """Whether a group of runs has a valid answer, welcome or not. Only what has none is repeated."""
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
    """An earlier attempt is moved, not deleted."""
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
        print(f"# case files: {out}/cases_A (both with {REACH}) and {out}/cases_B (also with {OPTION})")
        for _, n, d, _, case, state, save in legs(s, out):
            print(*run.command(s, n, out / "program", case, d, state, save, in_order(n)), ">", d / "run.log", "2>&1")
        for name, _, order in tank_runs():
            print(out / "tank_tool", out / f"tank/cases/{name}.json", out / "tank" / name, order, ">", out / "tank" / name / "run.log", "2>&1")
        return 0
    meta = json.loads((out / "run.json").read_text())
    need(tests(out)[0] == KEPT, 4, "the GPU tests have not all passed")
    need(meta["sha256"] == {p.relative_to(out).as_posix(): run.sha256(p) for p in files_of(out)}, 4, "program, case or state changed since prepare")
    run.check_state(s, pathlib.Path(s["state"]["path"]))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))                                  # so that run_leg ends what it started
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

def judge(out):
    for p in ("result.json", "table.md"):                                                    # an old result must not outlive a judge that fails
        (out / p).unlink(missing_ok=True)
    s, faults, broken, open_ = load_set(), [], [], []

    def rule(ok, what):
        """ok: True, False, or None when it cannot be told."""
        if ok is not True:
            (open_ if ok is None else broken).append(what)

    code, why, n = tests(out)
    result = {"note": f"{run.NOTE}; rules: validation/runs/M1-115/shift_f32/RULES.md", "option": f"wcsph.{OPTION}", "both_sides": [f"wcsph.{REACH}", f"--reorder-every {EVERY} in {', '.join(SPEED)}"], "gpu_tests": n}
    tables = []
    if code != KEPT:
        {REJECTED: broken, OPEN: open_, FAULT: faults}[code].append(why)
    else:
        tables = judge_runs(s, out, json.loads((out / "run.json").read_text()), result, rule, faults)
    code = FAULT if faults else REJECTED if broken else OPEN if open_ else KEPT
    result |= {"word": WORDS[code], "exit": code, "faults": faults, "rules_broken": broken, "cannot_be_told": open_}
    text = "\n".join([f"# Particle shift in single precision: {WORDS[code]}\n\n{run.NOTE}. Rules: validation/runs/M1-115/shift_f32/RULES.md. One program. A: locked scheme. B: with {OPTION}. Both with {REACH}; {', '.join(SPEED)} in cell order.\n",
                      *[f"- fault: {w}" for w in faults], *[f"- broken: {w}" for w in broken], *[f"- cannot be told: {w}" for w in open_], f"\nGPU tests: {n}\n", *tables])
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

    # 1. The gain. If it is missed in both pairs, the runs behind it were not started.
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

    # 2. Every run is there and counts.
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

    # 2b. The recorded cases of A and B must match apart from the option under test.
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

    # 3. The option did something: the last states of A and B differ.
    result["last_state"] = {}
    for n in SPEED:
        a, b = (rows[f"speed/{n}/{q}1"] for q in "AB")
        if counts(a) and counts(b):
            h = result["last_state"][n] = [q["leg"]["record"]["scene"].get("final_state_fnv1a64") for q in (a, b)]
            rule(None if None in h or h[0] == h[1] else True, f"{n}: the last states of A and B are {'not known' if None in h else 'the same: the option did nothing'}")

    # 4. Tolerances in both pairs and in the limit runs; 5. limits.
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
        if n != "mixed_2mm":                                                                 # its first pair stands above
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

    # 6. Still water: the order in memory alone moves the fastest particle 5.8 times, so it is reported and carries no word.
    good = {name: q["leg"] for name, q in tank.items() if counts(q)}
    result[TANK] = {name: {k: v[k] for k in ("mean_mm_s", "largest_mm_s", "at_end_mm_s", "worst_pressure_error_pct", "inside_tank")} for name, v in good.items()}
    if len(good) == len(tank):
        lost = {q: [k for k in ORDERS if good[f"{q}_order_{k}"]["inside_tank"] != s["cases"][TANK]["particles"]] for q in "AB"}
        rule(not lost["B"] or (None if lost["A"] else False), f"{TANK} lost particles with the option in orders {lost['B']}, without it in {lost['A']}")
        miss = {q: [k for k in ORDERS if not good[f"{q}_order_{k}"]["worst_pressure_error_pct"] <= TANK_LIMIT_PCT] for q in "AB"}
        rule(not miss["B"] or (False if len(miss["B"]) >= len(miss["A"]) + 2 else None), f"{TANK} misses the pressure limit of {TANK_LIMIT_PCT:g} % with the option in orders {miss['B']}, without it in {miss['A']}")

    shift = lambda q: ((q["leg"]["speed"]["stages"].get("shift") or {}).get("seconds") if counts(q) else None)
    result["speed"] = {n: {"pairs": p, "psps": (c or {}).get("psps"), "why": (c or {}).get("why"), "repeats_differ_by": (c or {}).get("repeats_differ_by"), "shift_s": {q: shift(rows[f"speed/{n}/{q}"]) for q in ("A1", "B1", "A2", "B2")}} for n, (c, p) in speed.items()}
    return ["## Speed\n", run.table(["case", "A, million", "B, million", "B1/A1", "B2/A2", "shift A1, s", "shift B1, s"], [[f"`{n}`", run.million((v["psps"] or {}).get("A")), run.million((v["psps"] or {}).get("B")), *([f"{p:.3f}" for p in v["pairs"]] or ["-", "-"]),
                                                                                                              run.show(v["shift_s"]["A1"]), run.show(v["shift_s"]["B1"])] for n, v in result["speed"].items()]),
            "Million fluid-particle-steps per second.\n", "## Tolerances\n",
            run.table(["runs", "figure", "A", "B", "rule", "word"], [[w, k, run.show(t["old"]), run.show(t["new"]), run.limit_text(t["rule"]), {True: "inside", False: "**outside**", None: "cannot be told"}[t["inside"]]] for w, v in result["tolerance"].items() for k, t in v.items()], 2),
            "## Limits\n", run.table(["case", "figure", "A", "B", "limit", "word of B"], [[f"`{n}`", k, run.show(v["A"]), run.show(v["B"]), run.limit_text(v["limit"]), v["word"]] for n, q in result["limits"].items() for k, v in q.items()], 2),
            f"## Still water, {TANK}\n\nThe fastest particle carries no word: the order in memory alone moves it 5.8 times with the locked scheme.\n",
            run.table(["run", "mean of the fastest after 1.0 s, mm/s", "largest", "worst pressure error, %", "inside"], [[name, *(run.show(v[k]) for k in ("mean_mm_s", "largest_mm_s", "worst_pressure_error_pct", "inside_tank"))] for name, v in result[TANK].items()])]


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
    except Exception:  # noqa: BLE001  Python would end with 1, which is a word here
        traceback.print_exc()
        return FAULT


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
