import json
import os
import subprocess
import sys

import pytest

from ccbench.agents import make_agent
from ccbench.mcp import _handle
from ccbench.prove import build_conditions, prove
from ccbench.scaffold import scaffold


def test_build_conditions_injects_actual_file(tmp_path):
    (tmp_path / "CLAUDE.md").write_text("# my rules\n", encoding="utf-8")
    base, var = build_conditions("claude-md", tmp_path)
    assert base.inject_files == {}
    assert var.inject_files["CLAUDE.md"] == "# my rules\n"


def test_build_conditions_missing_file_raises(tmp_path):
    with pytest.raises(ValueError):
        build_conditions("claude-md", tmp_path)


def test_prove_runs_end_to_end_with_mock(tmp_path):
    (tmp_path / "CLAUDE.md").write_text("# rules\n", encoding="utf-8")
    scaffold(tmp_path)
    run, comp = prove("claude-md", tmp_path / "ccbench_suite", make_agent("mock"),
                      project_dir=tmp_path, reps=3, seed=0, iters=800)
    assert len(run.results) == 6
    assert comp.verdict == "not proven"  # mock cannot read the config


def test_mcp_handle_initialize_and_tools():
    init = _handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                    "params": {"protocolVersion": "2025-06-18"}})
    assert init["result"]["serverInfo"]["name"] == "cc-bench"
    tools = _handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    names = {t["name"] for t in tools["result"]["tools"]}
    assert {"doctor", "validate_suite", "power"} <= names


def test_mcp_tool_call_doctor(tmp_path):
    (tmp_path / "CLAUDE.md").write_text("# P\nRun tests with `pytest -q`.\n", encoding="utf-8")
    reply = _handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                     "params": {"name": "doctor", "arguments": {"dir": str(tmp_path)}}})
    text = reply["result"]["content"][0]["text"]
    assert not reply["result"]["isError"] and "score:" in text


def test_mcp_unknown_tool_is_soft_error():
    reply = _handle({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                     "params": {"name": "nope", "arguments": {}}})
    assert reply["result"]["isError"]


def test_mcp_stdio_round_trip(tmp_path):
    env = dict(os.environ)
    env["PYTHONPATH"] = os.getcwd()
    proc = subprocess.Popen([sys.executable, "-m", "ccbench.mcp"],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            text=True, env=env)
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ]
    out, _ = proc.communicate("\n".join(json.dumps(m) for m in msgs) + "\n", timeout=60)
    replies = [json.loads(line) for line in out.strip().splitlines()]
    assert replies[0]["id"] == 1 and "serverInfo" in replies[0]["result"]
    assert replies[1]["id"] == 2 and replies[1]["result"]["tools"]
