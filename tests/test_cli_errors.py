import pytest

from ccbench.agents import available_agents
from ccbench.cli import _build_agent, build_parser, main


def test_report_on_missing_dir_returns_clean_error(capsys):
    rc = main(["report", "does_not_exist_dir"])
    assert rc == 2
    assert "error:" in capsys.readouterr().err


def test_run_with_bad_conditions_path_returns_error(tmp_path):
    rc = main(["run", "--suite", str(tmp_path), "--conditions", str(tmp_path / "nope")])
    assert rc == 2


def test_validate_missing_suite_returns_clean_error(capsys):
    rc = main(["validate", "--suite", "does_not_exist_dir"])
    assert rc == 2
    assert "error:" in capsys.readouterr().err


@pytest.mark.parametrize("name", available_agents())
def test_agent_flag_builds_the_agent_it_names(name):
    args = build_parser().parse_args(["run", "--suite", "s", "--conditions", "c",
                                      "--agent", name, "--model", "m"])
    agent = _build_agent(args)
    assert agent.name == name
    if name != "mock":
        assert agent.model == "m"
