from pathlib import Path

from ccbench.agents import make_agent
from ccbench.agents.base import AgentRunInfo
from ccbench.analysis import summarize_condition
from ccbench.models import Condition, Outcome, RunResult, Usage
from ccbench.runner import load_run, run_suite, save_run

SAMPLE = Path(__file__).resolve().parents[1] / "suites" / "sample"


def test_runner_recovers_planted_effect_and_persists(tmp_path):
    conds = [
        Condition(name="baseline", metadata={"mock_success_prob": 0.20}),
        Condition(name="variant", metadata={"mock_success_prob": 0.90}),
    ]
    run = run_suite(SAMPLE, conds, make_agent("mock"), reps=4, seed=0)
    assert len(run.results) == 2 * 3 * 4  # conditions x tasks x reps

    base = summarize_condition(run.for_condition("baseline"), "baseline").rate
    var = summarize_condition(run.for_condition("variant"), "variant").rate
    assert var > base  # deterministic given seed=0; the planted effect shows up

    out = save_run(run, tmp_path / "runs")
    assert load_run(out).to_dict() == run.to_dict()
    assert load_run(tmp_path / "runs" / "latest").to_dict() == run.to_dict()


def test_runner_no_errors_on_sample(tmp_path):
    conds = [Condition(name="baseline", metadata={"mock_success_prob": 0.5})]
    run = run_suite(SAMPLE, conds, make_agent("mock"), reps=3, seed=1)
    # every run is decided (pass/fail), no harness ERROR
    assert all(r.outcome.value in {"pass", "fail"} for r in run.results)


class _DownAgent:
    name = "down"

    def run(self, ctx):
        return AgentRunInfo(Usage(), "error: request failed: connection refused", error=True)


def test_infrastructure_error_is_recorded_as_error_and_left_out_of_the_rate(tmp_path):
    run = run_suite(SAMPLE, [Condition(name="baseline")], _DownAgent(), reps=2)
    assert all(r.outcome is Outcome.ERROR for r in run.results)
    assert all(r.detail == r.agent_detail == "error: request failed: connection refused"
               for r in run.results)
    counts = summarize_condition(run.for_condition("baseline"), "baseline").counts
    assert counts.errors == 6 and counts.decided == 0
    assert load_run(save_run(run, tmp_path / "runs")).to_dict() == run.to_dict()


def test_agent_detail_is_kept_next_to_the_grader_detail():
    conds = [Condition(name="baseline", metadata={"mock_success_prob": 0.0})]
    run = run_suite(SAMPLE, conds, make_agent("mock"), reps=1)
    for r in run.results:
        assert r.outcome is Outcome.FAIL
        assert "failed" in r.detail and r.agent_detail.startswith("mock draw=")


def test_results_written_before_agent_detail_existed_still_load():
    old = {"task_id": "t", "condition": "c", "rep": 0, "outcome": "fail", "wall_time_s": 1.0,
           "detail": "1 failed"}
    assert RunResult.from_dict(old).agent_detail == ""
