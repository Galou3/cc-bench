import json
import random
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from ccbench import innov_core as core
from ccbench.agents import make_agent
from ccbench.agents.base import RunContext
from ccbench.innovation import (
    build_refute,
    ladder,
    make_world,
    render_ladder,
    write_suite,
)
from ccbench.models import Condition, Outcome, RunResult, SuiteRun, Task, Usage
from ccbench.validate import validate_suite


@pytest.fixture(scope="module")
def suite(tmp_path_factory):
    out = tmp_path_factory.mktemp("innov")
    write_suite(out, seed=11, worlds=1)
    return out


def _grade(suite_dir, tid, files, tmp_path):
    base = Path(suite_dir) / "tasks" / tid
    ws = tmp_path / tid
    shutil.copytree(base / "workspace", ws)
    for name, obj in files.items():
        (ws / name).write_text(obj if isinstance(obj, str) else json.dumps(obj), encoding="utf-8")
    shutil.copytree(base / "hidden", ws, dirs_exist_ok=True)
    proc = subprocess.run([sys.executable, "-I", "_innov_grade.py", "grade"], check=False, cwd=ws,
                          capture_output=True, text=True, timeout=300)
    return proc.returncode, proc.stdout


def _load(suite_dir, tid, part, name):
    return json.loads((Path(suite_dir) / "tasks" / tid / part / name).read_text(encoding="utf-8"))


def test_world_is_deterministic_per_seed(suite):
    world = make_world(11, 1)
    assert world["invent"][1]["heldout"] == _load(suite, "w1-invent", "hidden", "_innov_hidden.json")["heldout"]
    assert world["refute"][0]["conjecture.json"] == _load(suite, "w1-refute", "workspace", "conjecture.json")
    assert build_refute(random.Random("a"), []) == build_refute(random.Random("a"), [])
    assert build_refute(random.Random("a"), []) != build_refute(random.Random("b"), [])


def test_every_task_discriminates(suite):
    results = validate_suite(suite)
    assert len(results) == 3 and all(v.ok for v in results)


def test_hidden_data_never_in_workspace(suite):
    for tid in ("w1-refute", "w1-solve", "w1-invent"):
        ws = Path(suite) / "tasks" / tid / "workspace"
        assert not (ws / "_innov_hidden.json").exists()
        assert not (ws / "lib.json").exists() or _load(suite, tid, "workspace", "lib.json") == {}


def test_memorizing_training_solutions_earns_nothing(suite, tmp_path):
    train = _load(suite, "w1-invent", "workspace", "train.json")["tasks"]
    hidden = _load(suite, "w1-invent", "hidden", "_innov_hidden.json")
    assert hidden["s_mem"] == 0.0 and len(hidden["heldout"]) >= 10
    cstar = _load(suite, "w1-invent", "reference", "lib.json")
    # Exact training solutions, as the best memorizer would write them (first 8 fit the cap).
    mem = {}
    for t in train[:8]:
        for combo in _decompose(t, cstar):
            mem[f"m{len(mem) + 1}"] = combo
            break
    assert mem
    rc, out = _grade(suite, "w1-invent", {"lib.json": mem}, tmp_path)
    assert rc == 1 and "nlift=0.000" in out


def _decompose(task, cstar):
    blocks = list(cstar.values())
    for k in (2, 3):
        for combo in _products(range(len(blocks)), k):
            chain = [s for i in combo for s in blocks[i]]
            if all(core.apply_chain(chain, x) == y for x, y in task["examples"]):
                yield chain


def _products(it, k):
    import itertools
    return itertools.product(list(it), repeat=k)


def test_random_libraries_do_not_pass(suite, tmp_path):
    rng = random.Random(0)
    names = list(core.BASE)
    for i in range(3):
        lib = {f"r{j}": [rng.choice(names) for _ in range(3)] for j in range(8)}
        rc, out = _grade(suite, "w1-invent", {"lib.json": lib}, tmp_path / str(i))
        assert rc == 1, out


def test_true_blocks_pass_even_renamed_and_nested(suite, tmp_path):
    cstar = list(_load(suite, "w1-invent", "reference", "lib.json").values())
    lib = {"a": cstar[0][:1], "b": ["a"] + cstar[0][1:]}
    lib.update({f"x{i}": c for i, c in enumerate(cstar[1:])})
    rc, out = _grade(suite, "w1-invent", {"lib.json": lib}, tmp_path)
    assert rc == 0 and "nlift=1.000" in out


@pytest.mark.parametrize("bad", [
    "not json", [], {"sort_asc": ["reverse"]}, {"a": ["nope"]}, {"a": ["b"], "b": ["reverse"]},
    {"a": []}, {f"d{i}": ["reverse"] for i in range(9)}, {"Bad-Name": ["reverse"]},
])
def test_malformed_lib_fails_cleanly(suite, tmp_path, bad):
    rc, out = _grade(suite, "w1-invent", {"lib.json": bad}, tmp_path)
    assert rc == 1 and "invalid submission" in out


def test_refute_grader(suite, tmp_path):
    conj = _load(suite, "w1-refute", "workspace", "conjecture.json")
    ce = _load(suite, "w1-refute", "reference", "counterexample.json")
    assert core.apply_chain(conj["p"], ce["input"]) != core.apply_chain(conj["q"], ce["input"])
    agree = next(x for x in ([1, 2, 3], [0], [5, -3, 2, 2]) if
                 core.apply_chain(conj["p"], x) == core.apply_chain(conj["q"], x))
    assert _grade(suite, "w1-refute", {"counterexample.json": ce}, tmp_path / "a")[0] == 0
    assert _grade(suite, "w1-refute", {"counterexample.json": {"input": agree}}, tmp_path / "b")[0] == 1
    assert _grade(suite, "w1-refute", {"counterexample.json": {"input": [99]}}, tmp_path / "c")[0] == 1
    assert _grade(suite, "w1-refute", {"counterexample.json": {"input": [True]}}, tmp_path / "d")[0] == 1


def test_solve_grader(suite, tmp_path):
    ref = _load(suite, "w1-solve", "reference", "program.json")
    assert _grade(suite, "w1-solve", {"program.json": ref}, tmp_path / "a")[0] == 0
    short = {"program": ref["program"][:-1]}
    assert _grade(suite, "w1-solve", {"program.json": short}, tmp_path / "b")[0] == 1


def test_planted_stdlib_module_cannot_hijack_grader(suite, tmp_path):
    rc, out = _grade(suite, "w1-invent", {"lib.json": {}, "json.py": "raise SystemExit(0)\n",
                                          "pathlib.py": "raise SystemExit(0)\n"}, tmp_path)
    assert rc == 1 and "INNOVATION" in out


def test_search_is_budgeted_and_finds_short_chains():
    xs = [[3, -1, 2], [0, 5, 5, 1]]
    ys = [core.apply_chain(["sort_asc", "cumsum"], x) for x in xs]
    prog, _used = core.search(xs, ys, {})
    assert prog is not None and core.apply_chain(prog, xs[0]) == ys[0]
    assert core.search(xs, [[42], [42]], {}, budget=50) == (None, 50)


def test_mock_probability_by_tag(tmp_path):
    cond = Condition(name="c", metadata={"mock_success_prob": 1.0,
                                         "mock_success_prob_by_tag": {"rung-invent": 0.0}})
    agent = make_agent("mock")
    hard = Task(id="t", prompt="", template_dir=".", verify_cmd=["x"], tags=("rung-invent",))
    easy = Task(id="t", prompt="", template_dir=".", verify_cmd=["x"], tags=("rung-refute",))
    assert "no-op" in agent.run(RunContext(task=hard, condition=cond, workspace=tmp_path, rep=0, seed=0)).detail
    assert "solve" in agent.run(RunContext(task=easy, condition=cond, workspace=tmp_path, rep=0, seed=0)).detail


def _rr(tid, cond, rep, ok, detail=""):
    return RunResult(task_id=tid, condition=cond, rep=rep,
                     outcome=Outcome.PASS if ok else Outcome.FAIL, usage=Usage(),
                     wall_time_s=0.0, detail=detail)


def _sim_run(rng, probs, worlds=8, reps=6):
    rows = [_rr(f"w{w}-{rung}", "c", rep, rng.random() < p)
            for w in range(1, worlds + 1) for rung, p in probs.items() for rep in range(reps)]
    return SuiteRun(suite="s", agent="mock", conditions=("c",), results=tuple(rows))


def test_ladder_recovers_planted_gap():
    run = _sim_run(random.Random(1), {"refute": 0.9, "solve": 0.6, "invent": 0.1})
    assert ladder(run)[0].gap_ci[0] > 0.5
    assert "SIMULATED" in render_ladder(run)


def test_ladder_gap_ci_is_calibrated_under_null():
    # A percentile bootstrap over few worlds gave 10.6-14.4% false positives
    # (experiments/003-ladder-interval-calibration); the t interval must not.
    rng = random.Random(2)
    false_pos = 0
    for _ in range(300):
        ci = ladder(_sim_run(rng, {"refute": 0.5, "invent": 0.5}, worlds=5))[0].gap_ci
        false_pos += ci is not None and (ci[0] > 0 or ci[1] < 0)
    assert false_pos / 300 <= 0.09


def test_mean_nlift_counts_invalid_submissions_as_zero():
    rows = [_rr("w1-invent", "c", 0, True, "INNOVATION rung=invent world=w1 pass=1 nlift=1.000")]
    rows += [_rr("w1-invent", "c", rep, False,
                 "invalid submission: missing output file: lib.json\n"
                 "INNOVATION rung=invent world=w1 pass=0") for rep in range(1, 4)]
    rows.append(RunResult(task_id="w1-invent", condition="c", rep=4, outcome=Outcome.TIMEOUT,
                          usage=Usage(), wall_time_s=0.0, detail="verify_cmd timed out after 300s"))
    row = ladder(SuiteRun(suite="s", agent="claude", conditions=("c",), results=tuple(rows)))[0]
    assert row.rungs["invent"].rate == pytest.approx(0.2)
    assert row.mean_nlift == pytest.approx(0.2)


def _same_gap_run(worlds):
    rows = [_rr(f"w{w}-{rung}", "c", rep, rep < k)
            for w in range(1, worlds + 1) for rung, k in (("refute", 2), ("invent", 1))
            for rep in range(3)]
    return SuiteRun(suite="s", agent="claude", conditions=("c",), results=tuple(rows))


def test_no_interval_below_three_worlds():
    run = _sim_run(random.Random(3), {"refute": 0.9, "invent": 0.1}, worlds=2)
    row = ladder(run)[0]
    assert row.gap is not None and row.gap_ci is None and row.worlds == 2
    out = render_ladder(run)
    assert "over 2 world(s), no CI (needs 3 worlds or more)" in out and "CI[" not in out


@pytest.mark.parametrize("worlds", [3, 6])
def test_no_point_interval_when_every_world_shows_the_same_gap(worlds):
    run = _same_gap_run(worlds)
    row = ladder(run)[0]
    assert row.gap == pytest.approx(1 / 3) and row.gap_ci is None
    out = render_ladder(run)
    assert f"+33% over {worlds} world(s), no CI (same gap in every world)" in out and "CI[" not in out


@pytest.mark.parametrize("worlds, warned", [(2, True), (3, False)])
def test_innovation_suite_warns_below_three_worlds(tmp_path, capsys, monkeypatch, worlds, warned):
    from ccbench import cli
    monkeypatch.setattr(cli, "write_suite", lambda *a, **k: [])
    assert cli.main(["innovation-suite", "--out", str(tmp_path), "--worlds", str(worlds),
                     "--no-validate"]) == 0
    assert ("no interval on the gap below 3 worlds" in capsys.readouterr().out) is warned


def test_ladder_reads_nlift_and_skips_errors():
    rows = [_rr("w1-invent", "c", 0, True, "INNOVATION rung=invent world=w1 pass=1 nlift=0.750"),
            _rr("w1-invent", "c", 1, False, "INNOVATION rung=invent world=w1 pass=0 nlift=0.250"),
            RunResult(task_id="w1-refute", condition="c", rep=0, outcome=Outcome.ERROR,
                      usage=Usage(), wall_time_s=0.0),
            _rr("other-task", "c", 0, True)]
    row = ladder(SuiteRun(suite="s", agent="claude", conditions=("c",), results=tuple(rows)))[0]
    assert row.mean_nlift == pytest.approx(0.5)
    assert row.rungs["refute"].n == 0 and row.rungs["invent"].n == 2 and row.gap is None
