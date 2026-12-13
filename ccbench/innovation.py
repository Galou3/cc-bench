"""The innovation ladder: refute / solve / invent rungs built on seeded synthetic worlds.

Each world is a secret set of reusable building blocks (chains of the list DSL in
``innov_core``). A world index yields three tasks, all graded by execution:

- refute: find a counterexample to a false conjecture P == Q (search-friendly).
- solve:  induce one hidden program from examples (a posed problem).
- invent: write definitions that let a FIXED depth-3 searcher solve unseen tasks
  of the world; scored as the lift over memorizing the training solutions
  (the DreamCoder/LILO frozen-library protocol, made judge-free and seeded).

solve and invent are built from the blocks of the world. refute is not: its
conjecture comes from the same seed and world index but never uses the blocks.
The gap between rungs is therefore paired by world index, not by a shared
difficulty, and rung difficulty is not calibrated: compare the gap between
conditions or between agents, do not read its absolute value. Worlds come from
a seed, so a private seed gives tasks no model can have seen.
"""

from __future__ import annotations

import itertools
import json
import random
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

import yaml

from . import innov_core as core
from .analysis import wilson_interval
from .models import Outcome, SuiteRun

RUNGS = ("refute", "solve", "invent")
N_CONCEPTS = 4
CONCEPT_LEN = 3
N_PROBES = 60
TRAIN_PAIRS = 8
TRAIN_TRIPLES = 4
TRAIN_EXAMPLES = 8
MAX_HELDOUT = 16
MIN_HELDOUT = 10
SOLVE_EXAMPLES = 8
SOLVE_CHECKS = 30
MIN_WORLDS_FOR_CI = 3
GRADER = "_innov_grade.py"
HIDDEN = "_innov_hidden.json"

PROMPTS = {
    "refute": "Read README.md in this workspace: two pipelines are conjectured to be equal, "
              "and the conjecture is false. Write counterexample.json as instructed there.",
    "solve": "Read README.md in this workspace: find the hidden program behind the examples "
             "and write program.json as instructed there.",
    "invent": "Read README.md in this workspace: a hidden world is built from secret reusable "
              "building blocks. Write lib.json with definitions that capture them. You are "
              "scored on tasks you will never see.",
}

README = {
    "refute": """\
# Refute a conjecture

`dsl.py` defines the base primitives: each maps a list of ints to a list of ints.
`conjecture.json` gives two pipelines P and Q (base primitives applied left to
right). Conjecture: P(x) == Q(x) for every list of ints x.

The conjecture is false. Write `counterexample.json` as `{"input": [...]}` with
1 to 12 integers, each in -50..50. You pass if P and Q give different outputs.
""",
    "solve": """\
# Find the program

`dsl.py` defines the base primitives: each maps a list of ints to a list of ints.
`examples.json` holds input/output pairs produced by one hidden program, a chain
of base primitives applied left to right.

Write `program.json` as `{"program": ["primitive", ...]}`. It is run on 30
hidden inputs and must reproduce every output exactly.
""",
    "invent": """\
# Invent the building blocks of a hidden world

`dsl.py` defines the base primitives: each maps a list of ints to a list of ints.
A hidden world was built from a few secret reusable building blocks. Each block
is a fixed chain of base primitives, and every task of the world applies some
blocks one after another. `train.json` holds tasks of this world, given only as
input/output examples.

## Output

`lib.json`: at most 8 named definitions. A definition is a list of base
primitives or earlier definitions:

    {"blk": ["keep_pos", "double", "cumsum"], "blk2": ["blk", "reverse"]}

Names use lowercase letters, digits and underscores and cannot reuse a base name.

## Scoring

The `search` function in `dsl.py` composes at most 3 steps, each a base primitive
or one of your definitions. It must reproduce UNSEEN tasks of the same world from
5 examples, then pass 20 more. Unseen tasks need more than 3 base steps, so only
definitions that capture the real blocks help. Your score is the share of unseen
tasks solved, minus the share solved when the searcher is given the exact
solutions of the training tasks instead (memorizing the training set earns
nothing), rescaled so that 1.0 means as good as the true blocks. Pass: 0.5.

`python dsl.py check` shows which TRAINING tasks the searcher reaches with your
current lib.json. It is a sanity check, not the score.
""",
}


def _rand_input(rng: random.Random) -> list[int]:
    return [rng.randint(-9, 9) for _ in range(rng.randint(5, 9))]


def _sig(chain, probes):
    return tuple(None if (o := core.apply_chain(chain, p)) is None else tuple(o) for p in probes)


def _nondegenerate(chain, probes) -> bool:
    outs = [core.apply_chain(chain, p) for p in probes]
    if any(o is None for o in outs):
        return False
    if sum(1 for o in outs if len(o) >= 2) < 0.8 * len(outs):
        return False
    return len({tuple(o) for o in outs}) >= 0.4 * len(outs)


def _examples(rng, chain, n):
    out = []
    while len(out) < n:
        x = _rand_input(rng)
        y = core.apply_chain(chain, x)
        if y is not None:
            out.append([x, y])
    return out


def _concepts(rng, probes):
    names = list(core.BASE)
    short = {_sig([a], probes) for a in names}
    short |= {_sig([a, b], probes) for a in names for b in names}
    concepts, sigs = [], set()
    while len(concepts) < N_CONCEPTS:
        c = [rng.choice(names) for _ in range(CONCEPT_LEN)]
        s = _sig(c, probes)
        if _nondegenerate(c, probes) and s not in short and s not in sigs:
            concepts.append(c)
            sigs.add(s)
    return concepts


def _chain(concepts, combo):
    return [step for i in combo for step in concepts[i]]


def _adjacent(combo):
    return set(itertools.pairwise(combo))


def build_invent(rng, concepts, probes):
    """Return ``(train, hidden, reference_lib)`` or None if this world is unusable."""
    ok = lambda combo: _nondegenerate(_chain(concepts, combo), probes)
    pairs = [c for c in itertools.product(range(N_CONCEPTS), repeat=2) if ok(c)]
    triples = [c for c in itertools.product(range(N_CONCEPTS), repeat=3) if ok(c)]
    rng.shuffle(pairs)
    rng.shuffle(triples)
    train_combos = pairs[:TRAIN_PAIRS] + triples[:TRAIN_TRIPLES]
    counts = [sum(combo.count(i) for combo in train_combos) for i in range(N_CONCEPTS)]
    if len(train_combos) < TRAIN_PAIRS + TRAIN_TRIPLES or min(counts) < 2:
        return None
    train = [{"id": f"t{i + 1}", "examples": _examples(rng, _chain(concepts, c), TRAIN_EXAMPLES)}
             for i, c in enumerate(train_combos)]

    cstar = {f"block{i + 1}": c for i, c in enumerate(concepts)}
    mem = {f"m{i + 1}": _chain(concepts, c) for i, c in enumerate(train_combos)}
    seen_adj = set().union(*(_adjacent(c) for c in train_combos))
    candidates = pairs[TRAIN_PAIRS:] + triples[TRAIN_TRIPLES:]
    rng.shuffle(candidates)
    heldout, h_out = [], []
    for combo in candidates:
        if len(heldout) >= MAX_HELDOUT:
            break
        exs = _examples(rng, _chain(concepts, combo), 25)
        task = {"id": f"h{len(heldout) + 1}", "search": exs[:5], "check": exs[5:]}
        # Kept only if the true blocks reach it while base primitives and the
        # memorized training solutions do not: the score then isolates abstraction.
        if not core.solves(task, cstar) or core.solves(task, {}) or core.solves(task, mem):
            continue
        heldout.append(task)
        if _adjacent(combo) - seen_adj:
            h_out.append(task["id"])
    if len(heldout) < MIN_HELDOUT:
        return None
    hidden = {"rung": "invent", "heldout": heldout, "h_out": h_out, "s_mem": 0.0,
              "s_base": 0.0, "s_concepts": 1.0}
    return train, hidden, cstar


def build_solve(rng, concepts, probes):
    combos = [c for c in itertools.product(range(N_CONCEPTS), repeat=2)
              if _nondegenerate(_chain(concepts, c), probes)]
    chain = _chain(concepts, rng.choice(combos))
    exs = _examples(rng, chain, SOLVE_EXAMPLES + SOLVE_CHECKS)
    return exs[:SOLVE_EXAMPLES], {"rung": "solve", "check": exs[SOLVE_EXAMPLES:]}, chain


def build_refute(rng, probes):
    """A false conjecture P == Q that holds on most random inputs (0.5-5% disagree)."""
    names = list(core.BASE)
    tests = probes + [_rand_input(rng) for _ in range(400 - len(probes))]
    for _ in range(50000):
        a = [rng.choice(names) for _ in range(rng.randint(1, 2))]
        f, g = rng.sample(names, 2)
        p, q = (a + [f, g], a + [g, f]) if rng.random() < 0.5 else (a + [f], a)
        if sum(core.apply_chain(p, x) != core.apply_chain(q, x) for x in tests[:60]) > 3:
            continue
        outs = [core.apply_chain(p, x) for x in tests]
        if any(o is None for o in outs) or len({tuple(o) for o in outs}) < 40:
            continue
        bad = [x for x, o in zip(tests, outs) if o != core.apply_chain(q, x)]
        if 2 <= len(bad) <= 20:
            return p, q, {"rung": "refute", "p": p, "q": q}, bad[0]
    return None


def make_world(seed: int, index: int) -> dict:
    """Deterministic world ``index`` for ``seed``: all three rungs plus their references."""
    for attempt in itertools.count():
        rng = random.Random(f"ccbench-innovation:{seed}:{index}:{attempt}")
        probes = [_rand_input(rng) for _ in range(N_PROBES)]
        concepts = _concepts(rng, probes)
        inv = build_invent(rng, concepts, probes)
        if inv is None:
            continue
        solve = build_solve(rng, concepts, probes)
        refute = build_refute(rng, probes)
        if refute is not None:
            break
    train, inv_hidden, cstar = inv
    solve_ex, solve_hidden, solve_ref = solve
    p, q, ref_hidden, ce = refute
    return {
        "invent": ({"train.json": {"tasks": train}, "lib.json": {}}, inv_hidden, {"lib.json": cstar}),
        "solve": ({"examples.json": {"examples": solve_ex}, "program.json": {"program": []}},
                  solve_hidden, {"program.json": {"program": solve_ref}}),
        "refute": ({"conjecture.json": {"p": p, "q": q}, "counterexample.json": {"input": []}},
                   ref_hidden, {"counterexample.json": {"input": ce}}),
    }


def _dump(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1) + "\n", encoding="utf-8")


def write_suite(out: str | Path, seed: int = 0, worlds: int = 3) -> list[dict]:
    """Write a cc-bench suite with ``worlds`` x 3 rung tasks; return the task entries."""
    out = Path(out)
    core_src = Path(core.__file__)
    entries = []
    for w in range(1, worlds + 1):
        world = make_world(seed, w)
        for rung in RUNGS:
            visible, hidden, reference = world[rung]
            tid = f"w{w}-{rung}"
            base = out / "tasks" / tid
            for sub in ("workspace", "hidden", "reference"):
                if (base / sub).exists():
                    shutil.rmtree(base / sub)
            for name, obj in visible.items():
                _dump(base / "workspace" / name, obj)
            (base / "workspace" / "README.md").write_text(README[rung], encoding="utf-8")
            shutil.copyfile(core_src, base / "workspace" / "dsl.py")
            _dump(base / "hidden" / HIDDEN, {**hidden, "world": f"w{w}"})
            shutil.copyfile(core_src, base / "hidden" / GRADER)
            for name, obj in reference.items():
                _dump(base / "reference" / name, obj)
            entries.append({
                "id": tid,
                "template_dir": f"tasks/{tid}/workspace",
                "reference_dir": f"tasks/{tid}/reference",
                "hidden_tests_dir": f"tasks/{tid}/hidden",
                "verify_cmd": ["python", "-I", GRADER, "grade"],
                "timeout_s": 300,
                "tags": ["innovation", f"rung-{rung}", f"world-{w}"],
                "prompt": PROMPTS[rung],
            })
    manifest = {
        "name": f"innovation-s{seed}",
        "description": f"Innovation ladder (refute / solve / invent), {worlds} world(s), seed {seed}. "
                       "Generate your own suite with a private seed for real measurements.",
        "tasks": entries,
    }
    (out / "tasks.yaml").write_text(yaml.safe_dump(manifest, sort_keys=False, width=100),
                                    encoding="utf-8")
    return entries


TASK_RE = re.compile(r"^w(\d+)-(refute|solve|invent)$")
NLIFT_RE = re.compile(r"nlift=(-?\d+(?:\.\d+)?)")


@dataclass(frozen=True, slots=True)
class RungStat:
    passes: int
    n: int
    ci_low: float
    ci_high: float

    @property
    def rate(self) -> float:
        return self.passes / self.n if self.n else 0.0


@dataclass(frozen=True, slots=True)
class LadderRow:
    condition: str
    rungs: dict
    mean_nlift: float | None
    gap: float | None
    gap_ci: tuple[float, float] | None
    worlds: int


T975 = (12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228, 2.201, 2.179,
        2.160, 2.145, 2.131, 2.120, 2.110, 2.101, 2.093, 2.086, 2.080, 2.074, 2.069, 2.064,
        2.060, 2.056, 2.052, 2.048, 2.045, 2.042)


def _t_mean_ci(values):
    """95% Student-t interval of a mean over worlds.

    A percentile bootstrap over 3-8 worlds gave 10.6% to 14.4% false positives
    under a null gap (experiments/003-ladder-interval-calibration), so the
    small-sample t interval is used instead.

    None below 3 worlds or when every world shows the same gap: the sample
    variance is then zero and the interval would collapse to a single point.
    """
    n = len(values)
    if n < MIN_WORLDS_FOR_CI or max(values) - min(values) < 1e-12:
        return None
    mean = sum(values) / n
    sd = (sum((v - mean) ** 2 for v in values) / (n - 1)) ** 0.5
    t = T975[n - 2] if n - 1 <= len(T975) else 1.96 + 2.4 / (n - 1)
    half = t * sd / n ** 0.5
    return mean - half, mean + half


def ladder(run: SuiteRun, low: str = "refute", high: str = "invent") -> list[LadderRow]:
    """Per condition: pass rate per rung and the gap ``low - high`` paired by world index."""
    rows = []
    for cond in run.conditions:
        by = {}
        nl = []
        for r in run.for_condition(cond):
            m = TASK_RE.match(r.task_id)
            if not m or r.outcome is Outcome.ERROR:
                continue
            world, rung = int(m.group(1)), m.group(2)
            by.setdefault((world, rung), []).append(1 if r.passed else 0)
            if rung == "invent":
                hit = NLIFT_RE.search(r.detail or "")
                if hit:
                    nl.append(float(hit.group(1)))
                elif not r.passed:
                    # Invalid submission or timeout: nothing unlocked, so 0, not
                    # a trial dropped from the mean.
                    nl.append(0.0)
        stats = {}
        for rung in RUNGS:
            vals = [v for (w, g), vs in by.items() if g == rung for v in vs]
            k, n = sum(vals), len(vals)
            lo, hi = wilson_interval(k, n) if n else (0.0, 0.0)
            stats[rung] = RungStat(k, n, lo, hi)
        worlds = sorted({w for (w, g) in by if (w, low) in by and (w, high) in by})
        diffs = [sum(by[(w, low)]) / len(by[(w, low)]) - sum(by[(w, high)]) / len(by[(w, high)])
                 for w in worlds]
        gap = sum(diffs) / len(diffs) if diffs else None
        gap_ci = _t_mean_ci(diffs)
        rows.append(LadderRow(cond, stats, (sum(nl) / len(nl)) if nl else None, gap, gap_ci,
                              len(worlds)))
    return rows


def render_ladder(run: SuiteRun, low: str = "refute", high: str = "invent") -> str:
    lines = []
    if run.agent == "mock":
        lines.append("SIMULATED RUN (agent = mock): rates come from injected probabilities, "
                     "not from a model. They test the pipeline, not innovation.")
    lines.append(f"Innovation ladder: suite={run.suite} agent={run.agent}")
    head = f"  {'condition':18}" + "".join(f"{r:>22}" for r in RUNGS)
    lines.append(head + f"{'mean nlift':>12}   gap {low}-{high} (paired by world index)")
    for row in ladder(run, low, high):
        cells = "".join(f"{s.rate:7.0%} [{s.ci_low:4.0%},{s.ci_high:4.0%}] n={s.n:<3}"
                        for s in (row.rungs[r] for r in RUNGS))
        nl = f"{row.mean_nlift:12.2f}" if row.mean_nlift is not None else f"{'-':>12}"
        if row.gap is None:
            gap = "-"
        elif row.gap_ci is None:
            why = (f"needs {MIN_WORLDS_FOR_CI} worlds or more" if row.worlds < MIN_WORLDS_FOR_CI
                   else "same gap in every world")
            gap = f"{row.gap:+.0%} over {row.worlds} world(s), no CI ({why})"
        else:
            gap = f"{row.gap:+.0%} CI[{row.gap_ci[0]:+.0%}, {row.gap_ci[1]:+.0%}] over {row.worlds} worlds"
        lines.append(f"  {row.condition:18}{cells}{nl}   {gap}")
    lines.append(f"A positive gap with a CI above 0 means the agent passes {low} more often "
                 f"than {high} on this suite. Rung difficulty is not calibrated: compare the "
                 "gap between conditions or agents, not its absolute value.")
    return "\n".join(lines)


__all__ = [
    "MIN_WORLDS_FOR_CI",
    "RUNGS",
    "LadderRow",
    "ladder",
    "make_world",
    "render_ladder",
    "write_suite",
]
