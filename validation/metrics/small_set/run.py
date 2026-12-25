#!/usr/bin/env python3
"""The small set of test cases (M1-118): accuracy and speed of one program, or two programs compared. LLM-built (R26/A57 to R26/A62), not expert-reviewed.

  run.py quick --binary BIN --out OUT [--state FILE] [--wall-read LOG] [--judge-later]      the quick subset, judged against cases.json
  run.py speed --against OLD_BIN --binary BIN --out OUT [--state FILE] [--judge-later]      old and new in turn, A-B-A-B, per case; speed and parity
  run.py speed ... --reorder-every N          the same, and only the new program gets --reorder-every N, in the scenes (M1-115: particles in cell order)
  run.py drift --quick QUICK_OUT --binary BIN --out OUT [--state FILE] [--judge-later]      how far two runs drift apart that differ only in rounding
  run.py cases --group files --binary BIN --out OUT [--only CASE ...] [--judge-later]       cases outside the quick subset, judged the same way
  run.py cases --group film  ...                                                            the same for the thin film on a turning wall
  run.py cases --group known ...                                                            the same for the known failures: first impact, drain, inflow
  run.py cases --group jet_fall ...                                                         the same for a steady jet on a plate and oil falling into oil
  run.py full --binary BIN --out OUT [--state FILE] [--wall-read LOG] [--judge-later]       the quick subset and all four groups, in one plan and one table
  run.py full|cases|check ... --with reorder_every=1000 wall_map_reach_test wall_map_half   the same with speed options of M1-115, each where the program takes it
  run.py judge OUT [--wall-read LOG]          judge a folder that was run with --judge-later (needs no card)
  run.py repeat OUT1 OUT2                     are two quick folders of one program the same, apart from times? (needs no card)
  run.py check --binary BIN [--state FILE]    everything that can be checked before a lease: program, cases, particle counts, state
  run.py check --group files --binary BIN     the same for the cases of a group, or of --group full
  run.py wall-read --out LOG                  the host test of case wall_read (no card, about 6 GB of memory)
--dry-run with quick, speed, drift, cases or full prints every command and writes nothing.

quick, speed, drift, cases and full run inside one gq lease of one RTX A2000; README.md has the commands. Cases, limits and known failures: cases.json.
Exit: 0 done and nothing new is wrong; 1 done, but a figure fails new or worse, or a run is stopped, missing, refused or cannot be told;
2 wrong call or OUT exists; 4 wrong program, scheme, case or state; 7 no lease, wrong card or another process on it."""
import argparse, concurrent.futures, contextlib, datetime, hashlib, io, json, math, os, pathlib, re, shutil, signal, struct, subprocess, sys, tempfile, threading, time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import judges

ROOT = judges.ROOT
SET_FILE, ACCEPTED = HERE / "cases.json", HERE / "accepted.json"
SMI = "timestamp,index,clocks.sm,clocks.mem,power.draw,temperature.gpu,utilization.gpu"       # as in the order test, whose reader is used
NOTE = "LLM-built, not expert-reviewed"
WORDS = ["refused", "missing", "stopped", "fails, new", "fails, known and worse", "cannot be told", "fails, known", "passes, was failing", "passes"]
BAD = WORDS[:6]
GROUPS = ("files", "film", "known", "jet_fall")                                               # what `cases` can run: a word in "sets" of cases.json
NO_CARD = "no CUDA-capable device"                                                           # what the program says when a case is fine and no card is there
REVISION_CASE = "rest_4mm"                                                                   # read, never run, when no case of a group is a scene: only scenes tell the revision without a card
OPTIONS = ("reorder_every", "wall_map_reach_test", "wall_map_half", "shift_single_precision", "listless_float4", "wall_map_fast_f32", "listless_slim_f32", "shift_interval_steps", "cfl", "wall_map_corner_convex_only", "riemann_dissipation_gravity_gate") # what --with takes: opt-ins of M1-115 and M1-118 foundation cures
STATE_OPTIONS = ("wall_map_half", "shift_single_precision", "listless_float4", "wall_map_fast_f32", "listless_slim_f32", "shift_interval_steps", "wall_map_corner_convex_only", "riemann_dissipation_gravity_gate") # options of --with that are part of case_fnv1a64 in a saved state header
OPTION_EXPANSIONS = {
    "riemann_dissipation_gravity_gate": {
        "riemann_dissipation_min_beta": 0.5,
        "riemann_dissipation_gravity_cut": 0.018,
        "riemann_dissipation_froude_scale": 40.0,
    },
}
CONTROLS_CASE = "blob_flight"                                                                # dam_break checks the solver's controls before it asks for a card; tanks and scenes do not
HALF_MAP_CHECK = "validation/runs/M1-115/half_map/check_half_map.py"
POLL_S = 0.1                                                                                 # the program keeps only its last two saved states


class Refused(Exception):
    def __init__(self, code, why):
        super().__init__(why)
        self.code = code


def need(ok, code, why):
    if not ok:
        raise Refused(code, why)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


# ---- limits and words

def inside(limit, value, accepted=None):
    """True, False, or None when it cannot be told."""
    (kind, v), = limit.items()
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return None
    if kind == "of_accepted":
        return None if accepted is None else abs(value - accepted) <= v * abs(accepted)
    return {"below": lambda: value < v, "at_most": lambda: value <= v, "equals": lambda: value == v, "range": lambda: v[0] <= value <= v[1]}[kind]()


def beyond(limit, value):
    """How far a value lies outside its limit."""
    (kind, v), = limit.items()
    if kind == "range":
        return max(v[0] - value, value - v[1], 0.0)
    return max(value - v, 0.0)


def word(limit, value, accepted=None, known=None):
    ok = inside(limit, value, accepted)
    if ok is None:
        return "cannot be told"
    if ok:
        failed_before = known is not None or (accepted is not None and "of_accepted" not in limit and inside(limit, accepted) is False)
        return "passes, was failing" if failed_before else "passes"
    if known is None:
        return "fails, new"
    return "fails, known and worse" if beyond(limit, value) > beyond(limit, known["last"]) + known["scatter"] else "fails, known"


def worst(words):
    return min(words, key=WORDS.index)


def limit_text(limit):
    (kind, v), = limit.items()
    return {"below": lambda: f"below {v:g}", "at_most": lambda: f"at most {v:g}", "equals": lambda: "yes" if v is True else str(v),
            "range": lambda: f"{v[0]:g} to {v[1]:g}", "of_accepted": lambda: f"within {100 * v:g} % of accepted",
            "relative": lambda: f"within {100 * v:g} %", "points": lambda: f"within {v:g} points"}[kind]()


# ---- the set

def load_set():
    s = json.loads(SET_FILE.read_text())
    for k in s["known_failures"]:
        c = s["cases"].get(k["case"], {}).get("checks", {}).get(k["check"])
        need(c is not None, 4, f"known failure {k['case']} {k['check']}: no such check")
        need(c["limit"] == k["limit"], 4, f"known failure {k['case']} {k['check']}: its limit {k['limit']} is not the limit of the case {c['limit']}")
        need(inside(k["limit"], k["last"]) is False, 4, f"known failure {k['case']} {k['check']}: its last value {k['last']} does not fail")
    for n, c in s["cases"].items():                                                          # the tank is the only kind of case without a wall map (tank_drain.rs)
        kept = c.get("scheme_not_tested")
        need((c.get("block") == "tank_drain") == (kept is not None), 4, f"case {n}: scheme_not_tested is for tank_drain cases, and each of them needs it")
        need(kept is None or (kept.get("why") and kept.get("case_file") and "own_options" not in c), 4, f"case {n}: scheme_not_tested needs why and case_file, and no own_options")
    return s


def known_failure(s, case, check):
    return next((k for k in s["known_failures"] if (k["case"], k["check"]) == (case, check)), None)


def names(s, mode):
    """The cases of a mode or group that use the card. The full set: the quick subset and every group; fresh_2mm, for speed only, is in neither."""
    sets = {"quick", *GROUPS} if mode == "full" else {mode}
    return [n for n, c in s["cases"].items() if sets & {*c["sets"]} and "host_test" not in c]


def with_revision_case(s, wanted):
    """The cases whose files are written: those wanted, and one scene if there is none, to read the program's revision from."""
    return wanted if any(s["cases"][n]["block"] == "scene" for n in wanted) else [*wanted, REVISION_CASE]


def solver_options(case, block):
    """The solver options inside a case file. A plain tank has no block around it."""
    return (case if block == "wcsph" else case[block])["wcsph"]


def accepted_record():
    return json.loads(ACCEPTED.read_text()) if ACCEPTED.exists() else None


def scheme_of(s):
    p = ROOT / s["scheme"]["path"]
    need(p.exists() and sha256(p) == s["scheme"]["sha256"], 4, f"{p} is not the locked scheme {s['scheme']['sha256'][:8]}")
    return json.loads(p.read_text())


RETIRED_WCSPH_OPTIONS = frozenset({
    "riemann_dissipation_low_mach_cut",
    "no_shift_at_walls", "shift_tangent_at_walls", "shift_wall_tangent_symmetric",
    "wall_density_prescribed_velocity", "wall_density_ghost_within_spacings",
    "wall_density_ghost_ramp_spacings", "wall_density_ghost_impact_mach",
    "density_reset_two_sided_below_ksum", "no_suction_below_kernel_sum",
    "wall_barrier_spacings", "wall_barrier_stiffness", "wall_barrier_exponent", "wall_barrier_damping",
    "wall_no_penetration", "wall_map_inward_damping",
    "scheme_profile", "tension_control", "density_follows_shift",
    # Decision 0038 Stage 2 collapsed MERGE_DUPLICATE switches:
    "shift_single_precision", "listless_float4", "listless_slim_f32",
    "wall_map_fast_f32", "wall_map_half", "wall_map_corner_convex_only", "wall_map_reach_test",
})

# Decision 0038 promoted defaults absent from the archived 601d43c base_2mm_3s.bin header.
PROMOTED_DEFAULT_STATE_OPTIONS = {
    "riemann_dissipation_min_beta": 0.5,
    "riemann_dissipation_gravity_cut": 0.018,
    "riemann_dissipation_froude_scale": 40.0,
    "shift_interval_steps": 3,
    "wall_map_sparse": True,
    "wall_map_pinch_relief": True,
}


def write_cases(s, wanted, out):
    """Case files from the committed scripts, with every option of the locked scheme written in. A case says which options are its own.
    A case marked scheme_not_tested is written as its committed file stands: the program refuses the locked scheme there."""
    scheme, paths, made = scheme_of(s), {}, {}
    out.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as t:
        for name in wanted:
            c = s["cases"][name]
            script, *args = c["make"]
            if (script, *args) not in made:
                d = made[(script, *args)] = pathlib.Path(t) / str(len(made))
                full = [a.format(root=ROOT, scheme=ROOT / s["scheme"]["path"], out=d) for a in args]
                subprocess.run([sys.executable, str(ROOT / script), *full], check=True, stdout=subprocess.DEVNULL)
            case = json.loads((made[(script, *args)] / f"{c['file']}.json").read_text())
            if "scheme_not_tested" in c:
                need(case == json.loads((ROOT / c["scheme_not_tested"]["case_file"]).read_text()), 4, f"case {name} is not {c['scheme_not_tested']['case_file']}")
            else:
                opts = solver_options(case, c["block"])
                for k in RETIRED_WCSPH_OPTIONS:
                    opts.pop(k, None)
                opts.update({**scheme, **c.get("own_options", {})})
            paths[name] = out / f"{name}.json"
            paths[name].write_text(json.dumps(case, indent=1) + "\n")
    return paths


def check_state(s, state):
    need(state.is_file(), 4, f"no state at {state}. Copy it once:\n  {copy_command(s)}")
    got = sha256(state)
    need(got == s["state"]["sha256"], 4, f"{state} has SHA-256 {got}, the set takes only {s['state']['sha256']}")


def copy_command(s):
    q = s["state"]
    return f"install -D -m 444 {q['origin']} {q['path']} && echo '{q['sha256']}  {q['path']}' | sha256sum -c"


def identify(program, paths, s):
    """Revision of a program and its own count of the liquid, without a card. Only scene cases have that check. The other cases of a group are
    started without a card: the program reads and checks the case before it asks for one. Their particles are counted in the record, after the run."""
    env, revision = {**os.environ, "CUDA_VISIBLE_DEVICES": ""}, None
    for name, case in paths.items():
        c = s["cases"][name]
        if c["block"] != "scene":
            if not {*GROUPS}.isdisjoint(c["sets"]):
                r = subprocess.run([str(program), "run", str(case)], env=env, capture_output=True, text=True, timeout=300)
                need(r.returncode != 0 and NO_CARD in r.stderr, 4, f"{program} refuses case {name}: {r.stderr.strip()[-400:]}")
            continue
        r = subprocess.run([str(program), "run", str(case), "--init-only"], env=env, capture_output=True, text=True, timeout=300)
        need(r.returncode == 0, 4, f"{program} refuses case {name}: {r.stderr.strip()[-400:]}")
        rec = json.loads(r.stdout)
        n = rec["scene"]["fluid_particles"]
        need(n == c["particles"], 4, f"{program} fills case {name} with {n} particles, the set says {c['particles']}")
        revision = rec["code_revision"]
        need(revision != "unknown" and not revision.endswith("-dirty"), 4, f"{program} was built from {revision}: uncommitted changes or no revision")
    need(revision is not None, 4, "no scene case to read the program's revision from")
    return revision


# ---- speed options of M1-115 on top of the locked scheme

def option(text):
    """One word of --with: NAME, reorder_every=N, shift_interval_steps=N, or cfl=X."""
    name, sep, value = text.partition("=")
    if name not in OPTIONS:
        bool_opts = [k for k in OPTIONS if k not in ("reorder_every", "shift_interval_steps", "cfl")]
        raise argparse.ArgumentTypeError(f"'{text}': it takes reorder_every=N, shift_interval_steps=N, cfl=X, {', '.join(bool_opts)}")
    if name in ("reorder_every", "shift_interval_steps"):
        if not sep or not (value.isdigit() and int(value) > 0):
            raise argparse.ArgumentTypeError(f"'{text}': {name} requires a positive integer (=N, N >= 1)")
        return name, int(value)
    if name == "cfl":
        if not sep:
            raise argparse.ArgumentTypeError(f"'{text}': cfl requires a positive finite float (=X)")
        try:
            val = float(value)
        except ValueError:
            raise argparse.ArgumentTypeError(f"'{text}': cfl requires a positive finite float (=X)") from None
        if not (math.isfinite(val) and val > 0.0):
            raise argparse.ArgumentTypeError(f"'{text}': cfl requires a positive finite float (=X)")
        return name, val
    if sep:
        raise argparse.ArgumentTypeError(f"'{text}': {name} takes no value")
    return name, True


def cfl_overridden(asked, taken=None, name=None):
    """True when cfl was explicitly overridden to a value other than the locked 0.25."""
    if not asked or "cfl" not in asked:
        return False
    if taken is not None and name is not None and not taken.get(name, {}).get("cfl", {}).get("on"):
        return False
    return abs(float(asked["cfl"]) - 0.25) > 1e-12


def options_text(options):
    return ", ".join(k if v is True else f"{k}={v}" for k, v in options.items())


def refusal(program, path, scene):
    """What the program says against a case file, without a card; None if it would take it."""
    r = subprocess.run([str(program), "run", str(path), *(["--init-only"] if scene else [])], env={**os.environ, "CUDA_VISIBLE_DEVICES": ""}, capture_output=True, text=True, timeout=300)
    if r.returncode == 0 if scene else r.returncode != 0 and NO_CARD in r.stderr:
        return None
    return r.stderr.strip().removeprefix("error: ").removeprefix(f"{path}: ")[-400:] or f"exit {r.returncode}"


def expand_solver_options(opts, own=None):
    """Expand high-level --with flags (e.g. riemann_dissipation_gravity_gate) and scale own_options.cfl."""
    out = {}
    own = own or {}
    for k, v in opts.items():
        if k in OPTION_EXPANSIONS:
            if v:
                out.update(OPTION_EXPANSIONS[k])
        elif k == "cfl" and "cfl" in own:
            out[k] = (own["cfl"] / 0.25) * v
        else:
            out[k] = v
    return out


def where_options_go(program, paths, s, asked):
    """For each case and option: whether the program takes it there, and its words if not. The case itself is asked, and then its solver options inside a dam_break
    case: for a tank or a scene the program would name a fault of the wall options only once it has a card."""
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t)
        host = json.loads(next(iter(write_cases(s, [CONTROLS_CASE], t / "host").values())).read_text())

        def ask(name, extra):
            c, d = s["cases"][name], pathlib.Path(tempfile.mkdtemp(dir=t))
            case = json.loads(paths[name].read_text())
            solver_options(case, c["block"]).update(expand_solver_options(extra, c.get("own_options")))
            own = d / f"{name}.json"
            own.write_text(json.dumps(case))
            if why := refusal(program, own, c["block"] == "scene"):
                return why
            controls = {**solver_options(case, c["block"]), "gravity_m_s2": solver_options(host, "dam_break")["gravity_m_s2"]}
            controls.pop("reorder_every", None)                                              # answered above; dam_break refuses it for reasons of its own
            asks = d / f"{CONTROLS_CASE}.json"
            asks.write_text(json.dumps({"dam_break": {**host["dam_break"], "wcsph": controls}}))
            return refusal(program, asks, False)

        def one(name):
            on, off = dict(asked), {}
            if "scheme_not_tested" in s["cases"][name]:
                if "cfl" in on:
                    off["cfl"] = "scheme_not_tested case keeps its committed cfl"
                    del on["cfl"]
                if "shift_interval_steps" in on:
                    off["shift_interval_steps"] = "scheme_not_tested case keeps its committed shift_interval_steps"
                    del on["shift_interval_steps"]
                if "riemann_dissipation_gravity_gate" in on:
                    off["riemann_dissipation_gravity_gate"] = "scheme_not_tested case keeps its committed dissipation options"
                    del on["riemann_dissipation_gravity_gate"]
            while why := ask(name, on):                                                      # the program names what it refuses: that one goes, and the rest is asked again
                hits = []
                for k in on:
                    for token in (k, *OPTION_EXPANSIONS.get(k, ())):
                        if m := re.search(rf"\b{token}\b", why):
                            hits.append((m.start(), k))
                k = min(hits)[1] if hits else None
                need(k is not None, 4, f"{program} refuses case {name} with {options_text(on) or 'no option'} and names none of them: {why}")
                need("unknown field" not in why, 4, f"{program} does not know {k}: {why}")
                off[k] = why
                del on[k]
            return {k: {"on": k in on, "why": off.get(k, "")} for k in asked}

        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            return dict(zip(paths, pool.map(one, paths)))


def write_options(paths, s, asked, taken):
    """The options that are on, written into the case files. Cases with own_options.cfl scale proportionally to (own_cfl / 0.25) * asked['cfl']."""
    for n, q in taken.items():
        case = json.loads(paths[n].read_text())
        selected = {k: asked[k] for k, v in q.items() if v["on"]}
        solver_options(case, s["cases"][n]["block"]).update(expand_solver_options(selected, s["cases"][n].get("own_options")))
        paths[n].write_text(json.dumps(case, indent=1) + "\n")


def _insert_wcsph_values(case_text, opts):
    """Insert key/value pairs into the sorted compact JSON `wcsph` object of `case_text` without altering any other bytes."""
    dec = json.JSONDecoder()
    wpos = case_text.index('"wcsph":{') + len('"wcsph":{')
    pos, keys = wpos, []
    while case_text[pos] != "}":
        k, next_pos = dec.raw_decode(case_text, pos)
        need(case_text[next_pos] == ":", 4, "unexpected wcsph JSON in start state")
        _, val_end = dec.raw_decode(case_text, next_pos + 1)
        keys.append((k, pos))
        pos = val_end + (1 if case_text[val_end] == "," else 0)
    end_brace = pos
    items = opts.items() if isinstance(opts, dict) else [(k, True) for k in opts]
    out = case_text
    for opt, val in sorted(items, key=lambda kv: kv[0], reverse=True):
        need(not any(k == opt for k, _ in keys), 4, f"the start state already has {opt}")
        val_json = json.dumps(val, separators=(",", ":"))
        spot = next((p for k, p in keys if k > opt), None)
        if spot is not None:
            out = out[:spot] + f'"{opt}":{val_json},' + out[spot:]
        else:
            prefix = "," if keys or out[end_brace - 1] != "{" else ""
            out = out[:end_brace] + f'{prefix}"{opt}":{val_json}' + out[end_brace:]
    return out


def _insert_wcsph_bools(case_text, opts):
    """Backwards-compatible wrapper around `_insert_wcsph_values` for boolean wcsph keys."""
    return _insert_wcsph_values(case_text, {k: True for k in opts})


def state_with_options(old, opts):
    """Copy a saved state with exact liquid bits and extra wcsph options (sequence of bool keys or dict of key->value) in its header, updating case_fnv1a64 and checksum."""
    checksum = judges.tool(REORDER).checksum
    need(old[:8] == b"PSSTATE\0" and struct.unpack("<I", old[8:12])[0] == 2, 4, "the start state has another format")
    need(struct.unpack("<Q", old[-8:])[0] == checksum(old[:-8]), 4, "the start state is damaged")
    n = struct.unpack("<Q", old[12:20])[0]
    head, rest = old[20:20 + n], old[20 + n:-8]
    hash_ = json.loads(head)["case_fnv1a64"].encode()
    at = head.index(b'"case":') + 7
    tail = head[at:].decode()
    _, end = json.JSONDecoder().raw_decode(tail)
    case_text = tail[:end]
    case = case_text.encode()
    need(f"{checksum(case):016x}".encode() == hash_, 4, "the hash in the start state is not that of its case")
    new = _insert_wcsph_values(case_text, opts).encode()
    need(head.count(hash_) == 1, 4, "the hash stands more than once in the header of the start state")
    head = (head[:at] + new + head[at + len(case):]).replace(hash_, f"{checksum(new):016x}".encode())
    out = old[:12] + struct.pack("<Q", len(head)) + head + rest
    return out + struct.pack("<Q", checksum(out))


def half_state(state, out):
    """The start state for a run with half maps: the same liquid, the option in its header. The program refuses the state as it is."""
    out.write_bytes(state_with_options(state.read_bytes(), ("wall_map_half",)))


def resume_state_options(taken, s, asked=None):
    """The STATE_OPTIONS active on any resumed case, in canonical order (omitting shift_interval_steps when <= 1)."""
    out = []
    for k in STATE_OPTIONS:
        if not any(q.get(k, {}).get("on") and s["cases"][n].get("resume") for n, q in taken.items()):
            continue
        if k == "shift_interval_steps" and asked is not None and asked.get(k, 1) <= 1:
            continue
        out.append(k)
    return out


def start_state(state, taken, s, folder, asked=None):
    """The start state of the resumed case: as it is, or a rewritten copy with active STATE_OPTIONS in its header."""
    active = resume_state_options(taken, s, asked)
    if not active:
        return state
    dest = folder / ("start_half.bin" if active == ["wall_map_half"] else "start_options.bin")
    raw_opts = {k: (asked[k] if asked is not None and k in asked else True) for k in active}
    dest.write_bytes(state_with_options(state.read_bytes(), expand_solver_options(raw_opts)))
    return dest


def goes_on(program, paths, s, state, allow_other_cfl=False):
    """Whether the program goes on from that state: without a card it gets as far as asking for one."""
    for n, p in paths.items():
        if s["cases"][n].get("resume"):
            r = subprocess.run(command(s, n, program, p, p.parent, state, allow_other_cfl=allow_other_cfl), env={**os.environ, "CUDA_VISIBLE_DEVICES": ""}, capture_output=True, text=True, timeout=300)
            need(r.returncode != 0 and NO_CARD in r.stderr, 4, f"{program} does not go on from {state}: {r.stderr.strip()[-400:]}")


def prepare_promoted_resume_state(program, paths, s, state, folder, asked=None, taken=None):
    """Ensure a resumed case (e.g. mixed_2mm from base_2mm_3s.bin) goes on under Decision 0038 promoted defaults.
    Returns (state_path, allow_other_cfl). Leaves state untouched if the binary already accepts it as-is."""
    allow_cfl = cfl_overridden(asked)
    try:
        goes_on(program, paths, s, state, allow_other_cfl=allow_cfl)
        return state, allow_cfl
    except Refused:
        pass
    extra = dict(PROMOTED_DEFAULT_STATE_OPTIONS)
    if taken:
        active = resume_state_options(taken, s, asked)
        raw_opts = {k: (asked[k] if asked is not None and k in asked else True) for k in active}
        extra.update(expand_solver_options(raw_opts))
    dest = folder / "start_options.bin"
    dest.write_bytes(state_with_options(state.read_bytes(), extra))
    goes_on(program, paths, s, dest, allow_other_cfl=True)
    return dest, True


def options_lines(asked, taken):
    """One line for each case: what is on, and what is off with the words of the program."""
    off = lambda q: ", ".join(f"{k} ({v['why']})" for k, v in q.items() if not v["on"])
    return [f"{n}: {options_text({k: asked[k] for k, v in q.items() if v['on']}) or 'none'}" + (f"; off: {off(q)}" if off(q) else "") for n, q in taken.items()]


def options_section(options):
    """The options in table.md: nobody may take the run for one of the plain locked scheme."""
    asked, taken = options["asked"], options["cases"]
    state = lambda k, v: "off" if not v["on"] else "on" if asked[k] is True else f"on, {asked[k]}"
    by_reason = {}
    for n, q in taken.items():
        for k, v in q.items():
            if not v["on"]:
                by_reason.setdefault((k, v["why"]), []).append(n)
    return ("**This is not a run of the plain locked scheme.** Speed options of M1-115 were asked for on top of it: " + options_text(asked) + ".\n\n"
            + table(["case", *asked], [[f"`{n}`", *(state(k, v) for k, v in q.items())] for n, q in taken.items()], 1 + len(asked))
            + "".join(f"\n- `{k}` is off in {', '.join(f'`{n}`' for n in ns)}. The program: {why}" for (k, why), ns in by_reason.items()) + "\n")


def check_card(s):
    """One leased RTX A2000 with nothing else on it."""
    need(os.environ.get("GQ_LEASE"), 7, "no gq lease: start this with gq run (README.md)")
    card = os.environ.get("CUDA_VISIBLE_DEVICES", "")
    need(card.isdigit(), 7, f"CUDA_VISIBLE_DEVICES is '{card}': the set needs exactly one card")
    ask = lambda *q: subprocess.run(["nvidia-smi", "-i", card, *q], capture_output=True, text=True, timeout=60)
    name = ask("--query-gpu=name", "--format=csv,noheader")
    need(name.returncode == 0 and name.stdout.strip() == s["device"], 7, f"card {card} is '{name.stdout.strip()}', not an {s['device']}")
    apps = ask("--query-compute-apps=pid", "--format=csv,noheader")
    need(apps.returncode == 0 and not apps.stdout.strip(), 7, f"another process is on card {card}: {apps.stdout.split()}")
    return card


# ---- running

def command(s, name, program, case, d, state=None, save=None, options=(), allow_other_cfl=False):
    c = s["cases"][name]
    cmd = [str(program), "run", str(case), "--out", str(d / "record.json")]
    if save:
        cmd += ["--save-every", str(save)]
    if c.get("frames"):
        cmd += ["--frames", str(d / "frames")]
    if state:
        cmd += ["--resume", str(state), "--allow-other-revision"]
        if allow_other_cfl:
            cmd += ["--allow-other-cfl"]
    if c.get("end_time_s"):
        cmd += ["--end-time", str(c["end_time_s"])]
    return [*cmd, *options]


def loggers(card, d):
    """Clock once a second, and who is on the card once a second."""
    ask = ["nvidia-smi", "-i", card]
    return [([*ask, f"--query-gpu={SMI}", "--format=csv,noheader,nounits", "-l", "1"], d / "smi.csv"),
            ([*ask, "--query-compute-apps=timestamp,pid", "--format=csv,noheader", "-l", "1"], d / "apps.csv")]


class Keeper(threading.Thread):
    """Hard links of the saved states, since the program deletes all but the last two."""

    def __init__(self, d):
        super().__init__(daemon=True)
        self.d, self.done = d, threading.Event()
        (d / "states").mkdir()

    def sweep(self):
        for p in self.d.glob("record.state_*.bin"):
            with contextlib.suppress(FileExistsError, FileNotFoundError):
                os.link(p, self.d / "states" / p.name)

    def run(self):
        while not self.done.wait(POLL_S):
            self.sweep()

    def finish(self):
        self.done.set()
        self.join()
        self.sweep()


def run_leg(s, name, program, case, d, card, state=None, save=None, options=(), allow_other_cfl=False):
    """One run of the program with its logs. What went wrong stands in leg.json; nothing is raised for a bad run."""
    d.mkdir(parents=True)
    cmd = command(s, name, program, case, d, state, save, options, allow_other_cfl=allow_other_cfl)
    env = {**os.environ, "CUDA_DEVICE_ORDER": "PCI_BUS_ID"}
    keeper, children, files = Keeper(d), [], []
    leg = {"case": name, "command": cmd, "card": card, "state": str(state) if state else None, "timed_out": False}
    try:
        for q, p in loggers(card, d):
            files.append(open(p, "w"))
            children.append(subprocess.Popen(q, stdout=files[-1], stderr=subprocess.DEVNULL, env={**env, "TZ": "UTC"}))
        files.append(open(d / "run.log", "w"))
        leg["started"] = time.time()
        main = subprocess.Popen(cmd, stdout=files[-1], stderr=subprocess.STDOUT, env=env)
        children.append(main)
        keeper.start()
        try:
            leg["exit"] = main.wait(s["cases"][name]["time_limit_s"])
        except subprocess.TimeoutExpired:
            leg["timed_out"] = True
            main.terminate()
            try:
                leg["exit"] = main.wait(30)
            except subprocess.TimeoutExpired:
                main.kill()
                leg["exit"] = main.wait()
        leg["ended"] = time.time()
        rec = d / "record.json"
        leg["record_written"] = rec.stat().st_mtime if rec.exists() else None
        leg["loggers_ran"] = all(q.poll() is None for q in children[:2])
    finally:
        for q in children:
            if q.poll() is None:
                q.terminate()
                with contextlib.suppress(subprocess.TimeoutExpired):
                    q.wait(10)
                if q.poll() is None:
                    q.kill()
        if keeper.ident:
            keeper.finish()
        for f in files:
            f.close()
    (d / "leg.json").write_text(json.dumps(leg, indent=1) + "\n")
    print(f"{datetime.datetime.now(datetime.timezone.utc):%FT%TZ} {d.relative_to(d.parents[1])}: "
          f"{'time limit' if leg['timed_out'] else 'exit ' + str(leg['exit'])}, {leg['ended'] - leg['started']:.0f} s", flush=True)


# ---- reading one run

def read_leg(s, name, d, cfl_override=None):
    """Status (done, missing, refused, stopped) with its reason, the record, speed and clock."""
    c, leg_file = s["cases"][name], d / "leg.json"
    if not leg_file.exists():
        return {"status": "missing", "why": "not run"}
    if cfl_override is None:
        run_meta = d.parent / "run.json"
        if run_meta.is_file():
            with contextlib.suppress(OSError, ValueError):
                opts = json.loads(run_meta.read_text()).get("options") or {}
                cfl_override = cfl_overridden(opts.get("asked"), opts.get("cases"), name)
        else:
            cfl_override = False
    leg = json.loads(leg_file.read_text())
    log = (d / "run.log").read_text(errors="replace")
    last = next((x for x in reversed(log.splitlines()) if x.strip()), "no output")[-300:]
    out = {"exit": leg["exit"], "card": leg["card"]}
    if leg["timed_out"]:
        return {**out, "status": "stopped", "why": f"over the time limit of {c['time_limit_s']} s"}
    if leg["record_written"] is None:
        begun = " steps to t = " in log
        return {**out, "status": "stopped" if begun else "refused", "why": last}
    try:
        rec = json.loads((d / "record.json").read_text())
        body = rec[c["block"]]
        stopped = (body.get("circulation") or body.get("film") or {}).get("stopped")
        if stopped:
            return {**out, "status": "stopped", "why": stopped}
        before = judges.order_test().state_head(pathlib.Path(leg["state"]))[1] if leg["state"] else 0.0
        v = judges.speed(rec, before)
    except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
        return {**out, "status": "stopped", "why": f"the record cannot be read: {type(e).__name__} {e}"}
    actual_cfl = ((rec.get("case") or {}).get("wcsph") or {}).get("cfl")
    locked_cfl = float((c.get("own_options") or {}).get("cfl", 0.25))
    if not cfl_override and actual_cfl is not None and abs(float(actual_cfl) - locked_cfl) > 1e-12:
        cfl_override = True
    if cfl_override:
        if leg["state"] and c.get("resume"):
            resumes = body.get("resumes") or []
            before_time_s = float(resumes[-1]["time_s"]) if resumes else 0.0
            end_time_s = float(body.get("end_time_s", c.get("end_time_s", 0.0)))
            dt_s = float(body.get("dt_s") or (body.get("derived") or {}).get("dt_s") or 0.0)
            if not (dt_s > 0.0 and end_time_s > before_time_s):
                return {**out, "status": "stopped", "why": "missing dt_s or end_time_s for resumed cfl-override run"}
            steps_expected = round((end_time_s - before_time_s) / dt_s)
            if abs(v["steps"] - steps_expected) > 1:
                return {**out, "status": "stopped", "why": f"{v['steps']} steps, expected {steps_expected} for resumed cfl-override run"}
        elif not (leg["state"] and not c.get("resume")):
            derived_steps = (body.get("derived") or {}).get("steps")
            expected = derived_steps if derived_steps is not None else body.get("steps")
            if expected is None or v["steps"] != expected:
                return {**out, "status": "stopped", "why": f"{v['steps']} steps, the record derived {expected}"}
    elif v["steps"] != c["steps"] and not (leg["state"] and not c.get("resume")):            # a drift leg starts later than its case
        return {**out, "status": "stopped", "why": f"{v['steps']} steps, the set says {c['steps']}"}
    if v["particles"] != c["particles"]:
        return {**out, "status": "refused", "why": f"another case: {v['particles']} particles, the set says {c['particles']}"}
    if leg["exit"] != 0 and not (leg["exit"] == 1 and ("exit_1_is_normal" in c or c["block"] == "scene")):
        return {**out, "status": "stopped", "why": f"exit {leg['exit']}: {last}"}
    pids = {x.split(",")[-1].strip() for x in (d / "apps.csv").read_text().splitlines() if "," in x} if (d / "apps.csv").exists() else set()
    out["alone"] = None if not pids or not leg["loggers_ran"] else len(pids) == 1
    out["clock"] = None
    end, seconds = leg["record_written"], v["loop_s"] + v["saving_s"]
    with contextlib.suppress(ValueError, OSError):
        k = judges.order_test().clocks(d / "smi.csv", end - seconds, end)
        out["clock"] = {"mhz": k["clock_mhz"], "samples": k["samples"], "power_w": k["power_w"], "temperature_c": k["temperature_c"],
                        "enough": k["samples"] >= s["clock_coverage"] * (seconds - 2)}
    return {**out, "status": "done", "why": "", "record": rec, "speed": v, "revision": rec["code_revision"],
            "device": rec["device"].get("name"), "pci": rec["device"].get("pci_bus_id")}


def speed_problem(s, leg):
    """Why the time of a run cannot be used; None if it can."""
    if leg["status"] != "done":
        return f"{leg['status']}: {leg['why']}"
    if leg["device"] != s["device"]:
        return f"ran on {leg['device']}"
    if leg["alone"] is False:
        return "another process was on the card"
    if leg["alone"] is None:
        return "not known whether the card was shared"
    if not leg["clock"] or not leg["clock"]["enough"]:
        return "the clock log is missing for more than a fifth of the time"
    return None


def figures(s, name, d, leg):
    """Values of the checks of a finished run. The saved states are put into the form of the judges once; then only the first is kept."""
    c, watch = s["cases"][name], d / "watch"
    if c["block"] != "scene":
        pictures = {"flight": judges.state_pictures, "film": judges.film_pictures, "dam": judges.flight_pictures, "drain": judges.tank_pictures, "emitter": judges.tank_pictures,
                    "jet": judges.state_pictures, "fall": judges.state_pictures}.get(c["judge"])
        if pictures and not watch.exists():
            pictures(d / "record.json", watch)
        return {"ring": judges.ring, "tank": judges.tank, "couette": judges.couette, "flight": judges.flight, "film": judges.film,
                "dam": judges.dam, "drain": judges.drain, "emitter": judges.emitter, "jet": judges.jet, "fall": judges.fall}[c["judge"]](d / "record.json", c)
    states = sorted((d / "states").glob("*.bin"))
    if not watch.exists():
        part = d / "watch.part"
        shutil.rmtree(part, ignore_errors=True)
        judges.bridge(leg["record"], states, part)
        part.rename(watch)
        for p in {*states[1:], *d.glob("record.state_*.bin")}:
            p.unlink()
    judge = {"rest": judges.rest, "splash": judges.splash, "edges": judges.edges, "rollers": judges.rollers}.get(c.get("judge"))
    v = judge(leg["record"], watch, c) if judge else judges.mixed(leg["record"], c)
    return {**v, "program_checks": leg["record"]["scene"]["acceptance"]["pass"] is True}


def judge_case(s, name, d, accepted):
    """Every check of one case with its word."""
    c, leg = s["cases"][name], read_leg(s, name, d)
    old = ((accepted or {}).get("cases") or {}).get(name, {})
    out = {"case": name, "condition": c["condition"], "reference": c["reference"], "status": leg["status"], "why": leg["why"], "checks": {}}
    if leg["status"] != "done":
        return {**out, "word": leg["status"], "speed": None, "speed_unusable": speed_problem(s, leg)}
    try:
        values = figures(s, name, d, leg)
    except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
        values, out["why"] = {}, f"the judge failed: {type(e).__name__} {e}"
    # A run beside another process, or on another card, never passes.
    unfit = "another process was on the card, or that is not known" if leg["alone"] is not True else f"ran on {leg['device']}" if leg["device"] != s["device"] else None
    for check, q in c["checks"].items():
        before, value = (old.get("values") or {}).get(check), values.get(check)
        w = word(q["limit"], value, before, known_failure(s, name, check))
        why = "no accepted record yet" if w == "cannot be told" and value is not None and before is None else "no value" if value is None else ""
        if q.get("draws_to_pass", 1) > 1 and w.startswith("passes"):                          # one run is one draw
            w, why = "cannot be told", f"inside the limit, but one draw never passes it: run {q['draws_to_pass'] - 1} more"
        if unfit and w.startswith("passes"):
            w, why = "cannot be told", unfit
        out["checks"][check] = {"value": value, "unit": q["unit"], "limit": q["limit"], "source": q["source"], "accepted": before, "word": w, "why": why}
    out["more"] = {k: v for k, v in values.items() if k not in c["checks"]}
    if c.get("own_options"):
        out["own_options"] = {"options": c["own_options"], "why": c["own_options_why"]}
    if "scheme_not_tested" in c:
        out["scheme_not_tested"] = c["scheme_not_tested"]["why"]
    out["word"] = worst([q["word"] for q in out["checks"].values()]) if out["checks"] else "passes"
    out["speed"], out["clock"], out["speed_unusable"] = leg["speed"], leg["clock"], speed_problem(s, leg)
    out["speed_against_accepted"] = leg["speed"]["psps"] / old["psps"] if old.get("psps") and not out["speed_unusable"] else None
    return out


# ---- wall_read

def git(*a):
    return subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True)


def wall_read(log):
    """The host test, with the revision of this checkout in the first line."""
    need(not log.exists(), 2, f"{log} exists")
    test = load_set()["cases"]["wall_read"]["host_test"]
    cmd = ["cargo", "test", "--release", "-p", "particlesimulation", "--lib", test, "--", "--ignored", "--nocapture"]
    dirty = git("status", "--porcelain", "--untracked-files=no", "--", "crates", "kernels", "Cargo.lock").stdout.strip()
    with open(log, "w") as f:
        f.write(f"# revision {git('rev-parse', 'HEAD').stdout.strip()}{'-dirty' if dirty else ''}\n")
        f.flush()
        code = subprocess.run(cmd, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT, env={**os.environ, "CUDA_VISIBLE_DEVICES": ""}).returncode
        f.write(f"# exit {code}\n")
    return code


def same_code(a, b):
    """Whether two revisions have the same solver sources."""
    return a == b or git("diff", "--quiet", a, b, "--", "crates", "kernels", "Cargo.lock").returncode == 0


def judge_wall_read(s, log, revision, accepted):
    c = s["cases"]["wall_read"]
    old = ((accepted or {}).get("cases") or {}).get("wall_read", {}).get("values") or {}
    out = {"case": "wall_read", "condition": c["condition"], "reference": c["reference"], "why": "", "checks": {}, "speed": None, "speed_unusable": "host test"}
    if not log or not log.exists():
        return {**out, "status": "missing", "word": "missing", "why": "not run: run.py wall-read --out LOG"}
    text = log.read_text()
    tested = text.split("\n", 1)[0].removeprefix("# revision ")
    if not text.rstrip().endswith("# exit 0"):
        return {**out, "status": "stopped", "word": "stopped", "why": "the host test failed: " + str(log)}
    if tested.endswith("-dirty") or not same_code(tested, revision):
        return {**out, "status": "refused", "word": "refused", "why": f"the host test ran at {tested}, the program is {revision}"}
    values = judges.wall_read(log)
    for check, q in c["checks"].items():
        out["checks"][check] = {"value": values[check], "unit": q["unit"], "limit": q["limit"], "source": q["source"], "accepted": old.get(check),
                                "word": word(q["limit"], values[check], old.get(check), known_failure(s, "wall_read", check)), "why": ""}
    return {**out, "status": "done", "more": {"walls": values["walls"]}, "word": worst([q["word"] for q in out["checks"].values()])}


# ---- comparing two records

TIME_OR_PLACE = {"case_path", "code_revision", "unix_time_s", "device", "pci_bus_id", "elapsed_s", "wall_time_s", "particle_steps_per_s",
                 "device_memory", "seconds_per_save_mean", "seconds_per_save_max", "bytes_per_file", "bytes", "bytes_per_liquid_particle_for_sums", "memory"}


def comparable(v, key=""):
    """A record without times, memory, paths and revision. Of the performance block only what the neighbour search counted stays."""
    if key == "performance":
        pool = (v.get("neighbour_pool") or {}) if isinstance(v, dict) else {}
        return {k: pool.get(k) for k in ("max_demand_all_builds", "longest_list")}
    if isinstance(v, dict):
        return {k: comparable(x, k) for k, x in v.items() if k not in TIME_OR_PLACE}
    return [comparable(x) for x in v] if isinstance(v, list) else v


def differences(a, b, at="", out=None):
    """Paths at which two records differ. Numbers must be the same number, not close."""
    out = [] if out is None else out
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted({*a, *b}):
            if k in a and k in b:
                differences(a[k], b[k], f"{at}/{k}", out)
            else:
                out.append(f"{at}/{k}")
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for k, (x, y) in enumerate(zip(a, b)):
            differences(x, y, f"{at}/{k}", out)
    elif type(a) is not type(b) or a != b:
        out.append(at)
    return out


def only_rounding(s, a, b, at):
    """Whether the path `at`, where two records differ, is a figure that the card adds in any order and the two values agree within the tolerance for it."""
    q = s["parity"]["sums_in_any_order"]
    scale = next((v for p, v in q["figures"].items() if re.fullmatch("/" + re.escape(p).replace(r"\*", r"\w+").replace(r"\#", r"\d+"), at)), None)
    if scale is None:
        return False
    for k in at.split("/")[1:]:
        (row_a, a), (row_b, b) = ((v, v[int(k)] if isinstance(v, list) else v.get(k)) for v in (a, b))
    sizes = [a, b] if scale == "itself" else [*row_a, *row_b] if scale == "vector" else [*row_a[scale], *row_b[scale]]
    if not all(type(v) is float and math.isfinite(v) for v in (a, b)) or not all(type(v) in (int, float) and math.isfinite(v) for v in sizes):
        return False
    return abs(a - b) <= q["relative"] * max(map(abs, sizes))


def same_run(s, da, db):
    """Where two runs differ: records apart from times, memory, paths and revision, and every CSV byte for byte. Only the sums named in cases.json have a tolerance."""
    a, b = (comparable(json.loads((d / "record.json").read_text())) for d in (da, db))
    out = [at for at in differences(a, b) if not only_rounding(s, a, b, at)]
    fa, fb = ({p.name: sha256(p) for p in (d / "frames").glob("*.csv")} for d in (da, db))
    return out + [f"frames/{n}" for n in sorted({*fa, *fb}) if fa.get(n) != fb.get(n)]


def any_order_text(s):
    q = s["parity"]["sums_in_any_order"]
    return (f"Not byte for byte, but equal within {q['relative']:g} of the largest component of the vector in that sample (energy_j and moved_m: of the number itself):\n\n"
            + "".join(f"- `{n}`\n" for n in q["names"]) + f"\nReason: {q['why']}. Decided by: {q['decided']}.\n")


def same_text(diff):
    return "identical" if not diff else f"differs in {len(diff)} places, first {diff[0]}"


def tolerance(rule, a, b):
    """Change of a figure, and whether it lies inside the tolerance."""
    (kind, v), = rule.items()
    if a is None or b is None or (kind == "relative" and a == 0):
        return {"old": a, "new": b, "rule": rule, "inside": None}
    change = abs(b - a) / abs(a) if kind == "relative" else abs(b - a)
    return {"old": a, "new": b, "change": change, "rule": rule, "inside": change <= v}


def gpu_seconds(v):
    """Sum of the GPU stages of a run; None if the record has none or one without a time."""
    t = [q["seconds"] for q in v["stages"].values() if q["gpu"]]
    return sum(t) if t and None not in t else None


def judge_speed_case(s, name, d):
    """Two pairs B/A of one case. The speed of a case under speed_rule.not_judged is reported: noise alone does not make it "cannot be told"."""
    unjudged, noise = name in s["speed_rule"]["not_judged"], []
    legs = {n: read_leg(s, name, d / n) for n in ("A1", "B1", "A2", "B2")}
    why = [f"{n}: {p}" for n, q in legs.items() if (p := speed_problem(s, q))]
    out = {"case": name, "legs": {n: {k: q.get(k) for k in ("status", "why", "speed", "clock", "revision", "pci")} for n, q in legs.items()}}
    done = all(q["status"] == "done" for q in legs.values())
    if done:
        # Both programs on one basis: an older one may lack the time of the step loop alone.
        basis = "wall_time_s" if all("wall_time_s" in q["speed"]["psps_by_basis"] for q in legs.values()) else "elapsed_s"
        v = {n: q["speed"]["psps_by_basis"][basis] for n, q in legs.items()}
        out["basis"] = basis
        if len({q["pci"] for q in legs.values()}) != 1:
            why.append("the runs used different cards")
        repeat = {q: abs(v[q + "2"] / v[q + "1"] - 1) for q in "AB"}
        out["repeats_differ_by"] = repeat
        for q, r in repeat.items():
            if r > s["noise_limit"]:
                (noise if unjudged else why).append(f"the two runs of {q} differ by {100 * r:.1f} %, the limit is {100 * s['noise_limit']:g} %")
        pairs = []
        for k in "12":
            a, b = legs["A" + k], legs["B" + k]
            r = v["B" + k] / v["A" + k]
            c = b["clock"]["mhz"] / a["clock"]["mhz"] if a["clock"] and b["clock"] else None
            old, new = gpu_seconds(a["speed"]), gpu_seconds(b["speed"])                      # old over new: above 1 is faster, as for the ratio
            pairs.append({"pair": f"B{k}/A{k}", "ratio": r, "clock_ratio": c, "ratio_over_clock": r / c if c else None, "gpu_stages_ratio": old / new if old and new else None})
        out["pairs"] = pairs
        out["ratio"] = sum(p["ratio"] for p in pairs) / 2
        out["psps"] = {q: (v[q + "1"] + v[q + "2"]) / 2 for q in "AB"}
        out["memory_mib"] = {q: legs[q + "1"]["speed"]["peak_memory_mib"] for q in "AB"}
        out["same"] = {p: same_run(s, d / p[:2], d / p[3:]) for p in ("A1-A2", "B1-B2", "A1-B1")}
    out["word"], out["why"] = ("cannot be told", why) if why else ("told", [])
    if done and s["cases"][name]["checks"]:
        c, accepted = s["cases"][name], None
        values = {}
        for q in ("A1", "B1"):
            try:
                values[q] = figures(s, name, d / q, legs[q])
            except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
                values[q] = {}
                out["why"] = [*out["why"], f"{q}: the judge failed: {type(e).__name__} {e}"]
        out["checks"] = {k: {"old": values["A1"].get(k), "new": values["B1"].get(k), "limit": q["limit"], "word": word(q["limit"], values["B1"].get(k), values["A1"].get(k), known_failure(s, name, k))}
                         for k, q in c["checks"].items()}
        out["tolerance"] = {k: tolerance(rule, values["A1"].get(k), values["B1"].get(k)) for k, rule in s["parity"]["tolerance"].get(name, {}).items()}
    if unjudged and out["word"] == "told":
        out["word"], out["why"] = "not judged", [*noise, *out["why"]]
    return out


def speed_verdict(s, cases, same_program):
    """The speed rule of M1-115, or for one program against itself the test of the measurement. Cases that are not judged need whole runs, and no more."""
    told, open_ = [c for c in cases if c["word"] == "told"], [c for c in cases if c["word"] not in ("told", "not judged")]
    if open_ or not told:
        return "cannot be told", [f"{c['case']}: {'; '.join(c['why'])}" for c in open_]
    if same_program:
        off = [f"{c['case']}: ratio {c['ratio']:.3f}" for c in told if abs(c["ratio"] - 1) > s["noise_limit"]]
        return ("the measurement fails its own test" if off else "the measurement passes its own test"), off
    slow = [f"{c['case']}: ratio {c['ratio']:.3f}" for c in told if c["ratio"] < s["speed_rule"]["loss_on_any_case"]]
    fast = [f"{c['case']}: ratio {c['ratio']:.3f}" for c in told if min(p["ratio"] for p in c["pairs"]) >= s["speed_rule"]["gain_on_one_case"]]
    if slow:
        return "not kept: a case lost more than 2 %", slow
    return ("kept: a case gained 5 % or more and none lost more than 2 %", fast) if fast else ("not kept: no case gained 5 %", [])


# ---- tables

def show(v):
    if v is None:
        return "-"
    return ("yes" if v else "no") if isinstance(v, bool) else f"{v:.5g}" if isinstance(v, float) else str(v)


def million(v):
    return "-" if v is None else f"{v / 1e6:.3f}"


def table(head, rows, left=1):
    return "\n".join(["| " + " | ".join(head) + " |", "| " + " | ".join(["---"] * left + ["---:"] * (len(head) - left)) + " |",
                      *("| " + " | ".join(str(x) for x in r) + " |" for r in rows)]) + "\n"


def stage_table(named):
    rows = []
    for name, v in named:
        if not v:
            continue
        if not v["stages"]:
            rows.append([name, "no stages in the record of this program", "-", "-"])
        for k, q in sorted(v["stages"].items(), key=lambda x: -(x[1]["seconds"] or 0.0)):
            if q["seconds"] is None or q["seconds"] > 0:
                rows.append([name, k + ("" if q["gpu"] else " (host)"), show(q["seconds"]), "-" if q["seconds"] is None else f"{100 * q['seconds'] / (v['loop_s'] + v['saving_s']):.1f} %"])
        if v["not_covered_s"] is not None:
            rows.append([name, "not covered by a GPU stage or io", show(v["not_covered_s"]), f"{100 * v['not_covered_s'] / (v['loop_s'] + v['saving_s']):.1f} %"])
    return table(["case", "stage", "seconds", "of the step loop"], rows, 2)


def judge_quick(s, out, meta, log):
    """The quick subset, the cases of a group that were run, or the full set."""
    accepted, quick, whole = accepted_record(), meta["mode"] == "quick", meta["mode"] in ("quick", "full")
    cases = [judge_case(s, n, out / n, accepted) for n in (names(s, meta["mode"]) if whole else meta["cases"])]
    if whole:
        cases.append(judge_wall_read(s, log, meta["revision"]["binary"], accepted))
    for c in cases:
        c["slices"] = slices(out / c["case"])
    counts = {w: sum(q["word"] == w for c in cases for q in c["checks"].values()) for w in WORDS}
    counts |= {c["case"]: c["word"] for c in cases if c["status"] != "done"}
    good = all(c["word"] not in BAD for c in cases)
    result = {"note": NOTE, "set": meta["mode"] if whole else meta["group"], **meta, "accepted": accepted["revision"] if accepted else None, "nothing_new_is_wrong": good,
              "words": {k: v for k, v in counts.items() if v}, "cases": cases}
    if quick and all(c["word"] not in BAD or all(q["why"] == "no accepted record yet" for q in c["checks"].values() if q["word"] in BAD) and c["checks"] for c in cases):
        # For the reviewer of a merge, who alone moves the accepted record.
        (out / "accepted_candidate.json").write_text(json.dumps({"note": NOTE, "set": "quick", "revision": meta["revision"]["binary"], "program_sha256": meta["sha256"]["binary"],
            "scheme_sha256": s["scheme"]["sha256"], "card": s["device"], "cases": {c["case"]: {"values": {k: q["value"] for k, q in c["checks"].items()},
            "psps": c["speed"]["psps"] if c["speed"] and not c["speed_unusable"] else None, "clock_mhz": (c.get("clock") or {}).get("mhz")} for c in cases}}, indent=1) + "\n")
    rows = []
    old_scheme = [c["case"] for c in cases if "scheme_not_tested" in s["cases"][c["case"]]]
    for c in cases:
        label = f"`{c['case']}`" + (" (locked scheme not tested)" if c["case"] in old_scheme else "")
        speed = million(c["speed"]["psps"]) if c["speed"] and not c["speed_unusable"] else "-" if c["case"] == "wall_read" else "cannot be told"
        ratio = show(c.get("speed_against_accepted"))
        if not c["checks"]:
            rows.append([label, "-", "-", "-", "-", f"**{c['word']}**: {c['why']}", speed, ratio])
        for k, (check, q) in enumerate(c["checks"].items()):
            w = f"**{q['word']}**" if q["word"] in BAD else q["word"]
            rows.append([label if k == 0 else "", check, f"{show(q['value'])} {q['unit']}".strip(), limit_text(q["limit"]), show(q["accepted"]),
                         w + (f": {q['why']}" if q["why"] else ""), speed if k == 0 else "", ratio if k == 0 else ""])
    count = lambda v: f"{v['particles']} at the start, {v['mean_particles']:.0f} on average" if "mean_particles" in v else v["particles"]
    run = [[f"`{c['case']}`", c["speed"]["steps"], count(c["speed"]), show(c["speed"]["loop_s"]), show(c["speed"]["saving_s"]), show(c["speed"]["peak_memory_mib"]),
            show((c["clock"] or {}).get("mhz")), c["speed_unusable"] or "yes"] for c in cases if c["speed"]]
    text = [f"# Small set, {'quick subset' if quick else 'full set' if whole else 'group ' + meta['group']}\n\n{NOTE}. Program `{meta['revision']['binary']}`, SHA-256 `{meta['sha256']['binary'][:16]}`.\n",
            *([options_section(meta["options"])] if "options" in meta else []),
            (f"Last accepted: `{accepted['revision']}`.\n" if accepted else "**There is no accepted record yet**, so nothing is compared with an accepted revision.\n"),
            table(["case", "figure", "value", "limit", "last accepted", "word", "speed, million", "against accepted"], rows, 2),
            *[f"**`{n}`: wall particles, older scheme, locked scheme not tested.** {s['cases'][n]['scheme_not_tested']['why']}.\n" for n in old_scheme],
            "Speed: fluid-particle-steps per second over the step loop, time for saving states taken out. A ratio against the accepted record is an indication only: "
            "it comes from another lease. `run.py speed` measures it.\n",
            "## Runs\n", table(["case", "steps", "particles", "step loop [s]", "saving states [s]", "peak memory [MiB]", "mean clock [MHz]", "time usable"], run),
            "## Stages\n", stage_table([(f"`{c['case']}`", c["speed"]) for c in cases])]
    known = [k for k in s["known_failures"] if whole or k["case"] in meta["cases"]]
    text += ["## Known failures\n", table(["case", "figure", "limit", "last value", "item", "why"], [[f"`{k['case']}`", k["check"], limit_text(k["limit"]), k["last"], k["item"], k["why"]] for k in known], 6)]
    text += [f"- `{c['case']}` runs with options of its own: {json.dumps(c['own_options']['options'])} ({c['own_options']['why']}).\n" for c in cases if c.get("own_options")]
    return result, "\n".join(text), good


def slices(d):
    """2D pictures of the oil from the last state, by scripts/render_2d_slices.py. Ring, tank and Couette keep no places of the oil."""
    states = sorted((d / "watch").glob("state_*.bin"))
    if not states:
        return None
    t, _ = judges.m109().read_state(states[-1])
    png = d / "slices.png"
    r = subprocess.run([sys.executable, str(ROOT / "scripts/render_2d_slices.py"), "slice", "--run", str(d / "watch"), "--times", f"{t:.6f}", "--out", str(png)],
                       capture_output=True, text=True)
    return str(png) if r.returncode == 0 and png.exists() else f"failed: {r.stderr.strip()[-300:]}"


def ratio_text(c):
    if c["word"] == "cannot be told":
        return "**cannot be told**: " + "; ".join(c["why"])
    if c["word"] == "told":
        return f"{c['ratio']:.3f}"
    return f"{c['ratio']:.3f}, GPU stages alone {' / '.join('-' if p['gpu_stages_ratio'] is None else format(p['gpu_stages_ratio'], '.3f') for p in c['pairs'])}, **not judged**" + (f" ({'; '.join(c['why'])})" if c["why"] else "")


def judge_speed(s, out, meta, log):
    cases = [judge_speed_case(s, n, out / n) for n in names(s, "speed")]
    options = " ".join(meta.get("new_options", []))
    same_program = meta["sha256"]["binary"] == meta["sha256"]["against"] and not options
    verdict, why = speed_verdict(s, cases, same_program)
    by = {c["case"]: c for c in cases}
    exact = {n: same_text(by[n]["same"]["A1-B1"]) if "same" in by[n] else "cannot be told" for n in s["parity"]["exact"]}
    inside_all = [q["inside"] for c in cases for q in c.get("tolerance", {}).values()]
    limits = [q["word"] for c in cases for q in c.get("checks", {}).values() if not (q["word"] == "cannot be told" and q["new"] is None)]
    have_all = all("tolerance" in by[n] for n in s["parity"]["tolerance"])
    tol = "cannot be told" if not have_all or None in inside_all else "inside" if all(inside_all) and not any(w in BAD for w in limits) else "outside"
    result = {"note": NOTE, "set": "speed", **meta, "same_program": same_program, "speed": verdict, "why": why, "parity_exact": exact, "parity_within_tolerance": tol, "cases": cases}
    good = verdict.startswith("the measurement passes" if same_program else "kept") and (not same_program or all(v == "identical" for v in exact.values()))
    rows = [[f"`{c['case']}`", million((c.get("psps") or {}).get("A")), million((c.get("psps") or {}).get("B")), *([f"{p['ratio']:.3f}" for p in c["pairs"]] if "pairs" in c else ["-", "-"]),
             *(["-"] if "pairs" not in c else [" / ".join("-" if p["ratio_over_clock"] is None else f"{p['ratio_over_clock']:.3f}" for p in c["pairs"])]),
             *([f"{show(c['memory_mib']['A'])} / {show(c['memory_mib']['B'])}"] if "memory_mib" in c else ["-"]), ratio_text(c)] for c in cases]
    parity = [[f"`{c['case']}`", *([same_text(c["same"][p]) for p in ("A1-A2", "B1-B2", "A1-B1")] if "same" in c else ["-"] * 3)] for c in cases]
    tols = [[f"`{c['case']}`", k, show(q["old"]), show(q["new"]), show(q.get("change")), limit_text(q["rule"]), {True: "inside", False: "**outside**", None: "cannot be told"}[q["inside"]]] for c in cases for k, q in c.get("tolerance", {}).items()]
    tols += [[f"`{c['case']}`", k, show(q["old"]), show(q["new"]), "-", limit_text(q["limit"]), "only in the quick subset" if q["new"] is None else q["word"]] for c in cases for k, q in c.get("checks", {}).items()]
    text = [f"# Small set, speed\n\n{NOTE}. Old (A) `{meta['revision']['against']}`, new (B) `{meta['revision']['binary']}`" + (f" **with `{options}` in the scenes**, which A does not get" if options else "") + (", **the same program**: this tests the measurement" if same_program else "") + ".\n",
            f"**Speed: {verdict}.** {'; '.join(why)}\n", table(["case", "A, million", "B, million", "B1/A1", "B2/A2", "over clock ratio", "peak memory A / B [MiB]", "ratio"], rows),
            f"Million fluid-particle-steps per second. Told only if the two runs of each program agree within {100 * s['noise_limit']:g} %.\n",
            "## Parity\n", f"Byte for byte (records without times, memory, paths and revision; CSVs whole): {', '.join(f'`{k}` {v}' for k, v in exact.items())}. Within tolerance: **{tol}**.\n", any_order_text(s),
            table(["case", "A1 and A2", "B1 and B2", "A1 and B1"], parity, 4), table(["case", "figure", "old", "new", "change", "rule", "word"], tols, 2),
            "## Stages of B1\n", stage_table([(f"`{c['case']}`", c["legs"]["B1"]["speed"]) for c in cases])]
    text += [f"- The speed of `{n}` is not judged: {why}. GPU stages alone: their sum in A over that in B, for B1/A1 and B2/A2.\n" for n, why in s["speed_rule"]["not_judged"].items() if n in by]
    return result, "\n".join(text), good


def judge_drift(s, out, meta, log):
    """Same program, same liquid, particles in another order in memory: the sums run in another order, so only the rounding differs."""
    rows, cases, good, quick = [], [], True, pathlib.Path(meta["quick"])
    for n in s["parity"]["tolerance"]:
        a, b = read_leg(s, n, quick / n), read_leg(s, n, out / n)
        c = {"case": n, "status": {"quick": a["status"], "reordered": b["status"]}, "why": [q["why"] for q in (a, b) if q["why"]], "tolerance": {}, "figures": {}}
        cases.append(c)
        if a["status"] == b["status"] == "done":
            va, vb = figures(s, n, quick / n, a), figures(s, n, out / n, b)
            c["figures"] = {k: {"saved_order": va[k], "cell_order": vb.get(k)} for k in va}
            c["tolerance"] = {k: tolerance(r, va.get(k), vb.get(k)) for k, r in s["parity"]["tolerance"][n].items()}
        else:
            rows.append([f"`{n}`", "-", "-", "-", "-", "-", "**cannot be told**: " + "; ".join(c["why"])])
        ok = bool(c["tolerance"]) and all(q["inside"] for q in c["tolerance"].values())
        good &= ok
        for k, q in c["figures"].items():
            t = c["tolerance"].get(k)
            rows.append([f"`{n}`", k, show(q["saved_order"]), show(q["cell_order"]), show(t.get("change")) if t else "-", limit_text(t["rule"]) if t else "-",
                         "-" if not t else {True: "inside", False: "**outside**", None: "cannot be told"}[t["inside"]]])
    verdict = "every drift lies inside its tolerance" if good else "a tolerance must be set again, with the reason, before the first comparison" if all(c["tolerance"] for c in cases) else "cannot be told"
    text = [f"# Small set, rounding drift\n\n{NOTE}. Program `{meta['revision']['binary']}`. One run per case, so this is one draw and no spread.\n", f"**{verdict}.**\n",
            table(["case", "figure", "saved order", "cell order", "change", "tolerance", "word"], rows, 2)]
    return {"note": NOTE, "set": "drift", **meta, "verdict": verdict, "cases": cases}, "\n".join(text), good


def judge(out, log=None):
    need((out / "run.json").is_file(), 2, f"{out} holds no run of this command")
    s, meta = load_set(), json.loads((out / "run.json").read_text())
    if meta["mode"] in ("quick", "full") and log is None:
        log = out / "wall_read.log"
        if not log.exists():
            print("wall_read: host test, no card", flush=True)
            wall_read(log)
    with contextlib.redirect_stderr(io.StringIO()):
        result, text, good = {"quick": judge_quick, "cases": judge_quick, "full": judge_quick, "speed": judge_speed, "drift": judge_drift}[meta["mode"]](s, out, meta, log)
    (out / "result.json").write_text(json.dumps(result, indent=1) + "\n")
    (out / "table.md").write_text(text + "\n")
    print(text)
    return 0 if good else 1


def repeat(a, b):
    """Two quick folders of one program."""
    s, bad, rows = load_set(), 0, []
    meta = [json.loads((d / "run.json").read_text()) for d in (a, b)]
    need(meta[0]["sha256"]["binary"] == meta[1]["sha256"]["binary"], 4, "the two folders come from different programs")
    for n in names(s, "quick"):
        legs = [read_leg(s, n, d / n) for d in (a, b)]
        if any(q["status"] != "done" for q in legs):
            rows.append([f"`{n}`", "cannot be told: " + "; ".join(f"{q['status']} {q['why']}" for q in legs), "-"])
            bad += 1
            continue
        diff = same_run(s, a / n, b / n)
        bad += bool(diff)
        rows.append([f"`{n}`", same_text(diff), f"{legs[1]['speed']['psps'] / legs[0]['speed']['psps']:.3f}"])
    print(table(["case", "apart from times", "speed, second over first"], rows, 2))
    return 1 if bad else 0


# ---- modes that use the card

def wanted_cases(s, o):
    """The cases of a mode in their order in cases.json."""
    if o.mode == "drift":
        return list(s["parity"]["tolerance"])
    if o.mode != "cases":
        return names(s, o.mode)
    group = names(s, o.group)
    strange = [n for n in o.only or [] if n not in group]
    need(not strange, 2, f"not in group {o.group}: {', '.join(strange)}; it has {', '.join(group)}")
    return [n for n in group if not o.only or n in o.only]


def plan(s, mode, programs, out, state, wanted=None):
    """Every run of a mode in order: case, folder, program, start state, interval of the saved states."""
    for n in wanted or names(s, mode):
        c = s["cases"][n]
        start = state if c.get("resume") else None
        if mode != "speed":
            yield n, out / n, programs["binary"], start, c.get("save_every_s")
        else:                                                                                # speed: only the save before the last step, for the hash of the end
            for leg in ("A1", "B1", "A2", "B2"):
                yield n, out / n / leg, programs["against" if leg[0] == "A" else "binary"], start, 10 if c["block"] == "scene" else None


def new_options(s, o, name, d):
    """What only the new program of speed mode gets: the cell order, in a scene. The ring has no particle ids, and the program refuses it there."""
    every = getattr(o, "reorder_every", None)
    return ["--reorder-every", str(every)] if every is not None and d.name[0] == "B" and s["cases"][name]["block"] == "scene" else []


def print_options(s, o, wanted):
    """What a dry run can say: the program is asked if it is there."""
    asked = dict(o.options)
    print(f"# on top of the locked scheme: {options_text(asked)}, each where the program takes it")
    if not (o.binary.is_file() and os.access(o.binary, os.X_OK)):
        print(f"#   not asked: {o.binary} is no program")
        return
    with tempfile.TemporaryDirectory() as t:
        print(*[f"#   {x}" for x in options_lines(asked, where_options_go(o.binary, write_cases(s, wanted, pathlib.Path(t) / "cases"), s, asked))], sep="\n")


def print_plan(s, o, out, state):
    wanted = wanted_cases(s, o)
    print(f"# case files in {out / 'cases'}, every option of {s['scheme']['path']} written in")
    for n in wanted:
        print(f"#   {n}: {s['cases'][n]['file']}.json of {' '.join(s['cases'][n]['make'])}" + ("; unchanged, wall particles and older scheme, locked scheme not tested" if "scheme_not_tested" in s["cases"][n] else ""))
    if getattr(o, "options", None):
        print_options(s, o, wanted)
        asked = dict(o.options)
        state_opts = [k for k in STATE_OPTIONS if k in asked and not (k == "shift_interval_steps" and asked[k] <= 1)]
        if state_opts and any(s["cases"][n].get("resume") for n in wanted):
            fname = "start_half.bin" if state_opts == ["wall_map_half"] else "start_options.bin"
            print(f"# {fname}: the liquid of {state}, with {', '.join(state_opts)} in its header")
            state = out / fname
    else:
        asked = {}
    programs = {k: out / f"program_{k}" for k in (("against", "binary") if o.mode == "speed" else ("binary",))}
    for k, p in programs.items():
        print("cp", getattr(o, k), p)
    legs = drift_legs(s, o.quick, programs["binary"], out, state) if o.mode == "drift" else plan(s, o.mode, programs, out, state, wanted)
    total = 0
    for n, d, program, start, save in legs:
        if o.mode == "drift":
            print(f"# cell order of {start['from']}")
            print(*["python3", ROOT / REORDER, start["from"], start["to"]])
            start = start["to"]
        print(*[f"{' '.join(q)} > {p} &" for q, p in loggers("<card>", d)], sep="\n")
        print(*command(s, n, program, out / "cases" / f"{n}.json", d, start, save, new_options(s, o, n, d), allow_other_cfl=cfl_overridden(asked)), ">", d / "run.log", "2>&1")
        total += s["cases"][n]["estimate_s"]
    if o.mode in ("quick", "full"):
        print("# wall_read, no card\n" + f"python3 {HERE / 'run.py'} wall-read --out {out / 'wall_read.log'}")
    print(f"# about {total / 60:.1f} min on the card (estimate: cases.json)")
    return 0


REORDER = "validation/runs/M1-115/order_test/reorder_state.py"


def drift_legs(s, quick, program, out, state):
    """The cases with a tolerance, from the same liquid in cell order: the 4 mm splash from its first saved state (5 ms), the mixed case from its start."""
    for n in s["parity"]["tolerance"]:
        c = s["cases"][n]
        first = state if c.get("resume") else next(iter(sorted((quick / n / "states").glob("*.bin"))), quick / n / "states" / "<first saved state>")
        yield n, out / n, program, {"from": first, "to": out / f"{n}_cell_order.bin"}, c.get("save_every_s")


def run_mode(o):
    s, out = load_set(), o.out.absolute()
    state, wanted = (getattr(o, "state", None) or pathlib.Path(s["state"]["path"])).absolute(), wanted_cases(s, o)
    if o.dry_run:
        return print_plan(s, o, out, state)
    need(not os.path.lexists(out), 2, f"{out} exists; nothing is written over")
    need(ROOT not in out.resolve().parents, 2, f"{out} lies in the repository; raw output stays outside git")
    if o.mode == "drift":
        need((o.quick / "run.json").is_file(), 2, f"{o.quick} is no folder of the quick subset")
    resumed = any(s["cases"][n].get("resume") for n in wanted)
    if resumed:
        check_state(s, state)
    programs = {"binary": o.binary, **({"against": o.against} if o.mode == "speed" else {})}
    for p in programs.values():
        need(p.is_file() and os.access(p, os.X_OK), 4, f"{p} is no program")
    card = check_card(s)
    out.mkdir(parents=True)
    # A group is written whole: the revision of the program is read with one of its scene cases, or with one added for that.
    paths, meta = write_cases(s, with_revision_case(s, names(s, o.group)) if o.mode == "cases" else wanted, out / "cases"), {"mode": o.mode, "card": card, "lease": os.environ["GQ_LEASE"], "sha256": {}, "revision": {}}
    for k, p in programs.items():                                                            # a build during the runs must not change the program
        shutil.copy(p, out / f"program_{k}")
        programs[k] = out / f"program_{k}"
        meta["sha256"][k], meta["revision"][k] = sha256(programs[k]), identify(programs[k], paths, s)
    if o.mode == "drift":
        meta["quick"] = str(o.quick.absolute())
        was = json.loads((o.quick / "run.json").read_text())
        need(was["sha256"]["binary"] == meta["sha256"]["binary"], 4, "the quick folder comes from another program")
    meta["scheme_sha256"], meta["state_sha256"] = s["scheme"]["sha256"], s["state"]["sha256"] if resumed else None
    if o.mode == "cases":
        meta["group"], meta["cases"] = o.group, wanted
    if getattr(o, "reorder_every", None) is not None:
        meta["new_options"] = ["--reorder-every", str(o.reorder_every)]
    asked, taken, default_allow_cfl = {}, {}, False
    if getattr(o, "options", None):
        asked, chosen = dict(o.options), {n: paths[n] for n in wanted}
        taken = where_options_go(programs["binary"], chosen, s, asked)
        write_options(chosen, s, asked, taken)
        meta["options"] = {"asked": asked, "cases": taken}
        before, state = state, start_state(state, taken, s, out, asked)
        state, default_allow_cfl = prepare_promoted_resume_state(programs["binary"], chosen, s, state, out, asked, taken)
        if state != before:
            key = "state_half_sha256" if state.name == "start_half.bin" else "state_options_sha256"
            meta[key] = sha256(state)
    elif resumed:
        chosen = {n: paths[n] for n in wanted}
        before = state
        state, default_allow_cfl = prepare_promoted_resume_state(programs["binary"], chosen, s, state, out)
        if state != before:
            meta["state_options_sha256"] = sha256(state)
    (out / "run.json").write_text(json.dumps(meta, indent=1) + "\n")
    if o.mode == "drift":
        for n, d, program, start, save in drift_legs(s, o.quick.absolute(), programs["binary"], out, state):
            if not start["from"].is_file():
                print(f"{n}: not run, the quick subset left no state to start from", flush=True)
                continue
            subprocess.run([sys.executable, "-I", str(ROOT / REORDER), str(start["from"]), str(start["to"])], check=True)
            run_leg(s, n, program, paths[n], d, card, start["to"], save)
    else:
        for n, d, program, start, save in plan(s, o.mode, programs, out, state, wanted):
            run_leg(s, n, program, paths[n], d, card, start, save, new_options(s, o, n, d), allow_other_cfl=default_allow_cfl or cfl_overridden(asked, taken, n))
    return 0 if o.judge_later else judge(out, getattr(o, "wall_read", None))


def check(o):
    """Before a lease: the state, the program, its case files and particle counts. Without a group: the cases of quick and speed."""
    s = load_set()
    if o.group in (None, "full"):
        check_state(s, o.state or pathlib.Path(s["state"]["path"]))
    wanted = names(s, o.group) if o.group else [n for n in s["cases"] if n in names(s, "quick") + names(s, "speed")]
    for n in wanted:
        if s["cases"][n].get("judge") == "dam":                                              # it needs curves that are not in git: say so before the card is used
            try:
                judges.dam_rules(s["cases"][n])
            except (OSError, ValueError) as e:
                raise Refused(4, f"case {n} cannot be judged here: {e}") from None
    with tempfile.TemporaryDirectory() as t:
        paths = write_cases(s, with_revision_case(s, wanted), pathlib.Path(t) / "cases")
        revision, lines = identify(o.binary, paths, s), []
        if o.options:
            asked, chosen = dict(o.options), {n: paths[n] for n in wanted}
            taken = where_options_go(o.binary, chosen, s, asked)
            write_options(chosen, s, asked, taken)
            lines = [f"on top of the locked scheme: {options_text(asked)}", *(f"  {x}" for x in options_lines(asked, taken))]
            if any(s["cases"][n].get("resume") for n in wanted):
                state = (o.state or pathlib.Path(s["state"]["path"])).absolute()
                start = start_state(state, taken, s, pathlib.Path(t), asked)
                start, _ = prepare_promoted_resume_state(o.binary, chosen, s, start, pathlib.Path(t), asked, taken)
                lines.append("the mixed case goes on from its state" + ("" if start == state else " with half maps" if start.name == "start_half.bin" else f" with {', '.join(resume_state_options(taken, s, asked)) or 'promoted defaults'}"))
        elif any(s["cases"][n].get("resume") for n in wanted):
            chosen = {n: paths[n] for n in wanted}
            state = (o.state or pathlib.Path(s["state"]["path"])).absolute()
            prepare_promoted_resume_state(o.binary, chosen, s, state, pathlib.Path(t))
    scenes = ", ".join(f"{n} {s['cases'][n]['particles']}" for n in wanted if s["cases"][n]["block"] == "scene")
    if o.group:
        others = ", ".join(n for n in wanted if s["cases"][n]["block"] != "scene")
        counted = f"particles as in the set: {scenes}" if scenes else f"revision read with {REVISION_CASE}, which is not run"
        print(f"program {revision}; {counted}; case file accepted, particles counted only after the run: {others}")
    else:
        print(f"program {revision}; particles as in the set: {scenes}; ring_2mm has no host check; state {s['state']['sha256'][:8]} is the right one")
    for x in lines:
        print(x)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    path = lambda p: pathlib.Path(p)
    for m in ("quick", "speed", "drift", "cases", "full"):
        q = sub.add_parser(m)
        q.add_argument("--binary", type=path, required=True)
        q.add_argument("--out", type=path, required=True)
        if m == "cases":
            q.add_argument("--group", choices=GROUPS, required=True)
            q.add_argument("--only", nargs="+", metavar="CASE")
        else:
            q.add_argument("--state", type=path)
        q.add_argument("--judge-later", action="store_true")
        q.add_argument("--dry-run", action="store_true")
        if m == "speed":
            q.add_argument("--against", type=path, required=True)
            q.add_argument("--reorder-every", type=int, metavar="N")
        if m == "drift":
            q.add_argument("--quick", type=path, required=True)
        if m in ("quick", "full"):
            q.add_argument("--wall-read", type=path)
        if m in ("cases", "full"):
            q.add_argument("--with", dest="options", type=option, nargs="+", metavar="OPTION")
    q = sub.add_parser("judge")
    q.add_argument("folder", type=path)
    q.add_argument("--wall-read", type=path)
    q = sub.add_parser("repeat")
    q.add_argument("first", type=path)
    q.add_argument("second", type=path)
    q = sub.add_parser("check")
    q.add_argument("--group", choices=(*GROUPS, "full"))
    q.add_argument("--binary", type=path, required=True)
    q.add_argument("--state", type=path)
    q.add_argument("--with", dest="options", type=option, nargs="+", metavar="OPTION")
    q = sub.add_parser("wall-read")
    q.add_argument("--out", type=path, required=True)
    o = ap.parse_args(argv)
    if getattr(o, "options", None) and len(dict(o.options)) != len(o.options):
        ap.error("--with: an option is named twice")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))                                  # so that run_leg ends what it started
    try:
        if o.mode == "full":
            s = load_set()
            waits = "".join(f". {k}: {v}" for k, v in s["waits_for"].items())
            need(not s["later"], 2, f"the full set is not built yet; missing cases: {', '.join(s['later'])} (PROPOSAL.md, build plan){waits}")
        if o.mode == "judge":
            return judge(o.folder.absolute(), o.wall_read)
        if o.mode == "repeat":
            return repeat(o.first, o.second)
        if o.mode == "check":
            return check(o)
        if o.mode == "wall-read":
            return wall_read(o.out)
        return run_mode(o)
    except Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main())
