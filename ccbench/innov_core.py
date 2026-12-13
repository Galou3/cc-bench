"""Self-contained core of the innovation ladder: list DSL, fixed enumerator, graders.

This one file is copied verbatim into each generated task: as ``dsl.py`` in the
agent workspace (so the agent can run the exact searcher that will score it) and
as ``_innov_grade.py`` in the hidden dir (run with ``python -I`` so a planted
module in the workspace cannot shadow the stdlib). Stdlib only, no ccbench
imports.
"""

from __future__ import annotations

import json
import re
import sys
from itertools import pairwise
from pathlib import Path

MAX_LEN = 40
MAX_ABS = 10**6
DEPTH = 3
BUDGET = 60000
MAX_DEFS = 8
MAX_DEF_LEN = 12
MAX_EXPANDED = 40
NLIFT_PASS = 0.5
NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,30}$")


def _cumsum(xs):
    out, s = [], 0
    for x in xs:
        s += x
        out.append(s)
    return out


def _running_max(xs):
    out = []
    for x in xs:
        out.append(x if not out else max(out[-1], x))
    return out


def _dedup(xs):
    seen, out = set(), []
    for x in xs:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


BASE = {
    "sort_asc": lambda xs: sorted(xs),
    "sort_desc": lambda xs: sorted(xs, reverse=True),
    "reverse": lambda xs: xs[::-1],
    "add1": lambda xs: [x + 1 for x in xs],
    "sub2": lambda xs: [x - 2 for x in xs],
    "double": lambda xs: [2 * x for x in xs],
    "negate": lambda xs: [-x for x in xs],
    "square": lambda xs: [x * x for x in xs],
    "absval": lambda xs: [abs(x) for x in xs],
    "mod3": lambda xs: [x % 3 for x in xs],
    "half": lambda xs: [x // 2 for x in xs],
    "relu": lambda xs: [max(x, 0) for x in xs],
    "keep_pos": lambda xs: [x for x in xs if x > 0],
    "keep_even": lambda xs: [x for x in xs if x % 2 == 0],
    "keep_odd": lambda xs: [x for x in xs if x % 2 != 0],
    "drop_first": lambda xs: xs[1:],
    "drop_last": lambda xs: xs[:-1],
    "take3": lambda xs: xs[:3],
    "rotate": lambda xs: xs[1:] + xs[:1],
    "evens_idx": lambda xs: xs[::2],
    "cumsum": _cumsum,
    "diffs": lambda xs: [b - a for a, b in pairwise(xs)],
    "dedup": _dedup,
    "running_max": _running_max,
    "mirror": lambda xs: xs + xs[::-1],
    "append_len": lambda xs: xs + [len(xs)],
}


def _bounded(ys):
    return len(ys) <= MAX_LEN and (not ys or (max(ys) <= MAX_ABS and min(ys) >= -MAX_ABS))


def apply_chain(chain, xs, fns=BASE):
    """Run a chain of primitive names left to right; None if a guard trips."""
    cur = list(xs)
    for name in chain:
        cur = fns[name](cur)
        if not _bounded(cur):
            return None
    return cur


class LibError(ValueError):
    pass


def load_lib(data):
    """Validate a definitions mapping and return ``{name: expanded base chain}``.

    A definition is a non-empty list of base primitives or EARLIER definitions,
    so the library is acyclic by construction and every definition unfolds to a
    plain base chain (it cannot run arbitrary code).
    """
    if not isinstance(data, dict):
        raise LibError("lib must be a JSON object {name: [primitive, ...]}")
    if len(data) > MAX_DEFS:
        raise LibError(f"at most {MAX_DEFS} definitions allowed, got {len(data)}")
    lib = {}
    for name, body in data.items():
        if not isinstance(name, str) or not NAME_RE.match(name):
            raise LibError(f"bad definition name: {name!r}")
        if name in BASE:
            raise LibError(f"definition shadows a base primitive: {name}")
        if not isinstance(body, list) or not 1 <= len(body) <= MAX_DEF_LEN:
            raise LibError(f"{name}: body must be a list of 1..{MAX_DEF_LEN} names")
        expanded = []
        for step in body:
            if step in BASE:
                expanded.append(step)
            elif step in lib:
                expanded.extend(lib[step])
            else:
                raise LibError(f"{name}: unknown or later-defined step {step!r}")
        if len(expanded) > MAX_EXPANDED:
            raise LibError(f"{name}: expands to more than {MAX_EXPANDED} base steps")
        lib[name] = expanded
    return lib


def _step(fn, state):
    out = []
    for xs in state:
        ys = fn(list(xs))
        if ys is None or not _bounded(ys):
            return None
        out.append(tuple(ys))
    return tuple(out)


def search(inputs, outputs, lib, depth=DEPTH, budget=BUDGET):
    """Breadth-first search over chains of base + lib names, deduplicated by behaviour.

    Returns ``(program or None, evaluations used)``. One evaluation is one
    primitive or definition applied to the example inputs, so the cost is
    deterministic and independent of machine speed.
    """
    fns = BASE.copy()
    for name, chain in lib.items():
        fns[name] = _macro(chain)
    names = list(fns)
    start = tuple(tuple(x) for x in inputs)
    target = tuple(tuple(y) for y in outputs)
    if start == target:
        return [], 0
    seen = {start}
    frontier = [(start, [])]
    evals = 0
    for _ in range(depth):
        nxt = []
        for state, prog in frontier:
            for name in names:
                if evals >= budget:
                    return None, evals
                evals += 1
                new = _step(fns[name], state)
                if new is None or new in seen:
                    continue
                if new == target:
                    return prog + [name], evals
                seen.add(new)
                nxt.append((new, prog + [name]))
        frontier = nxt
    return None, evals


def _macro(chain):
    def run(xs):
        return apply_chain(chain, xs)
    return run


def expand(program, lib):
    out = []
    for name in program:
        out.extend(lib.get(name, [name]))
    return out


def solves(task, lib, depth=DEPTH, budget=BUDGET):
    """True if the searcher finds a chain on the search examples that also passes the check examples."""
    ins = [e[0] for e in task["search"]]
    outs = [e[1] for e in task["search"]]
    prog, _ = search(ins, outs, lib, depth, budget)
    if prog is None:
        return False
    chain = expand(prog, lib)
    return all(apply_chain(chain, x) == y for x, y in task["check"])


def _read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise LibError(f"missing output file: {path}")
    except (ValueError, UnicodeDecodeError) as exc:
        raise LibError(f"{path} is not valid JSON: {exc}")


def grade_invent(hidden, ws):
    lib = load_lib(_read_json(Path(ws) / "lib.json"))
    tasks = hidden["heldout"]
    solved = [t["id"] for t in tasks if solves(t, lib)]
    s_agent = len(solved) / len(tasks)
    s_mem = hidden["s_mem"]
    nlift = (s_agent - s_mem) / (1 - s_mem) if s_mem < 1 else 0.0
    out_ids = set(hidden.get("h_out", []))
    s_out = (sum(1 for i in solved if i in out_ids) / len(out_ids)) if out_ids else 0.0
    metrics = {"s_agent": s_agent, "s_mem": s_mem, "s_base": hidden["s_base"],
               "s_concepts": hidden["s_concepts"], "nlift": nlift, "s_out": s_out,
               "defs": len(lib)}
    return nlift >= NLIFT_PASS, metrics


def grade_solve(hidden, ws):
    data = _read_json(Path(ws) / "program.json")
    prog = data.get("program") if isinstance(data, dict) else None
    if not isinstance(prog, list) or not 1 <= len(prog) <= 3 * MAX_DEF_LEN:
        raise LibError("program.json must be {\"program\": [base primitive, ...]}")
    bad = [p for p in prog if p not in BASE]
    if bad:
        raise LibError(f"unknown primitives: {bad}")
    ok = sum(1 for x, y in hidden["check"] if apply_chain(prog, x) == y)
    return ok == len(hidden["check"]), {"checks_passed": ok, "checks": len(hidden["check"]),
                                        "length": len(prog)}


def grade_refute(hidden, ws):
    data = _read_json(Path(ws) / "counterexample.json")
    xs = data.get("input") if isinstance(data, dict) else None
    if (not isinstance(xs, list) or not 1 <= len(xs) <= 12
            or not all(isinstance(v, int) and not isinstance(v, bool) and abs(v) <= 50 for v in xs)):
        raise LibError("counterexample.json must be {\"input\": [1..12 ints in -50..50]}")
    a = apply_chain(hidden["p"], xs)
    b = apply_chain(hidden["q"], xs)
    differs = a is not None and b is not None and a != b
    return differs, {"p_out": a, "q_out": b}


GRADERS = {"invent": grade_invent, "solve": grade_solve, "refute": grade_refute}


def grade(ws):
    hidden = json.loads((Path(ws) / "_innov_hidden.json").read_text(encoding="utf-8"))
    rung = hidden["rung"]
    try:
        passed, metrics = GRADERS[rung](hidden, ws)
    except LibError as exc:
        passed, metrics = False, {"error": str(exc)}
    fields = " ".join(f"{k}={v:.3f}" if isinstance(v, float) else f"{k}={v}"
                      for k, v in metrics.items() if k in ("s_agent", "s_mem", "s_out", "nlift",
                                                         "defs", "checks_passed", "checks"))
    if "error" in metrics:
        print(f"invalid submission: {metrics['error']}")
    print(f"INNOVATION rung={rung} world={hidden['world']} pass={int(passed)} {fields}".rstrip())
    return 0 if passed else 1


def check_train(ws):
    """Agent-side helper: how many TRAINING tasks the searcher solves with lib.json."""
    lib = load_lib(_read_json(Path(ws) / "lib.json"))
    train = _read_json(Path(ws) / "train.json")["tasks"]
    hit = 0
    for t in train:
        task = {"search": t["examples"][:5], "check": t["examples"]}
        ok = solves(task, lib)
        hit += ok
        print(f"  {t['id']}: {'solved' if ok else '-'}")
    print(f"{hit}/{len(train)} training tasks reachable with {len(lib)} definition(s) "
          f"(depth {DEPTH}, budget {BUDGET}); the score uses UNSEEN tasks.")
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    ws = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parent
    if argv and argv[0] == "grade":
        return grade(ws)
    if argv and argv[0] == "check":
        try:
            return check_train(ws)
        except LibError as exc:
            print(f"invalid lib.json: {exc}")
            return 1
    print("usage: python dsl.py check   (score lib.json on the training tasks)")
    return 2


if __name__ == "__main__":
    sys.exit(main())
