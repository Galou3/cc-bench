import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from ccbench.agents import available_agents, make_agent
from ccbench.agents.base import RunContext
from ccbench.agents.openai_compat import parse_files, safe_target
from ccbench.cli import build_parser
from ccbench.models import Condition, Task


class FakeAPI:
    """Local chat/completions stand-in: replies with ``self.reply`` and records requests."""

    def __init__(self):
        self.reply = (200, {})
        self.delay = 0.0
        self.requests = []
        api = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                api.requests.append((self.path, dict(self.headers), json.loads(body)))
                status, payload = api.reply
                time.sleep(api.delay)
                data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def api():
    fake = FakeAPI()
    yield fake
    fake.close()


def _chat(content, prompt_tokens=120, completion_tokens=45):
    return {"choices": [{"message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens}}


def _ctx(tmp_path, prompt="fix add.py"):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "add.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    (ws / "CLAUDE.md").write_text("be careful\n", encoding="utf-8")
    task = Task(id="t", prompt=prompt, template_dir=str(ws), verify_cmd=["x"], timeout_s=10)
    return RunContext(task=task, condition=Condition(name="c"), workspace=ws)


def _agent(api, **kw):
    return make_agent("openai-compat", base_url=api.url, model="tiny", **kw)


def test_registered_in_registry_and_cli():
    assert "openai-compat" in available_agents()
    args = build_parser().parse_args(["run", "--suite", "s", "--conditions", "c",
                                      "--agent", "openai-compat", "--model", "m",
                                      "--base-url", "http://h:1/v1"])
    assert args.agent == "openai-compat" and args.base_url == "http://h:1/v1"


def test_request_carries_task_and_workspace_files(api, tmp_path):
    api.reply = (200, _chat('<file path="add.py">\ndef add(a, b):\n    return a + b\n</file>'))
    _agent(api, api_key="k").run(_ctx(tmp_path, prompt="make add correct"))
    path, headers, body = api.requests[0]
    assert path == "/v1/chat/completions" and body["model"] == "tiny"
    assert headers["Authorization"] == "Bearer k"
    user = body["messages"][-1]["content"]
    assert "make add correct" in user and "return a - b" in user and "be careful" in user


def test_writes_files_and_counts_tokens(api, tmp_path):
    reply = ('Here you go.\n<file path="add.py">\n```python\ndef add(a, b):\n    return a + b\n```\n'
             '</file>\n<file path="pkg/new.py">\nX = 1\n</file>')
    api.reply = (200, _chat(reply, 321, 54))
    ctx = _ctx(tmp_path)
    info = _agent(api).run(ctx)
    assert (ctx.workspace / "add.py").read_text(encoding="utf-8") == "def add(a, b):\n    return a + b\n"
    assert (ctx.workspace / "pkg" / "new.py").read_text(encoding="utf-8") == "X = 1\n"
    assert info.usage.input_tokens == 321 and info.usage.output_tokens == 54
    assert info.usage.num_turns == 1 and info.usage.cost_usd == 0.0
    assert "wrote 2 file(s)" in info.detail


def test_missing_usage_counts_zero_tokens(api, tmp_path):
    api.reply = (200, {"choices": [{"message": {"content": '<file path="a.py">\nA = 1\n</file>'}}]})
    info = _agent(api).run(_ctx(tmp_path))
    assert info.usage.input_tokens == 0 and info.usage.output_tokens == 0
    assert "wrote 1 file(s)" in info.detail


@pytest.mark.parametrize("bad", ["../escape.py", "..\\escape.py", "/etc/x.py", "C:/x.py",
                                 "sub/../../escape.py", "\\\\server\\share\\x.py", "."])
def test_refuses_paths_outside_workspace(api, tmp_path, bad):
    api.reply = (200, _chat(f'<file path="{bad}">\nEVIL = 1\n</file>\n<file path="ok.py">\nOK = 1\n</file>'))
    ctx = _ctx(tmp_path)
    info = _agent(api).run(ctx)
    assert "refused 1 path(s)" in info.detail
    assert (ctx.workspace / "ok.py").exists()
    assert not (tmp_path / "escape.py").exists()
    assert safe_target(ctx.workspace, bad) is None


@pytest.mark.parametrize("bad", ["add.py/fixed.py", "what?.py", "a*b.py", "a|b.py"])
def test_unwritable_path_does_not_crash_the_run(api, tmp_path, bad):
    api.reply = (200, _chat(f'<file path="{bad}">\nX = 1\n</file>\n<file path="ok.py">\nOK = 1\n</file>'))
    ctx = _ctx(tmp_path)
    info = _agent(api).run(ctx)
    assert "wrote" in info.detail and (ctx.workspace / "ok.py").exists()
    assert (ctx.workspace / "add.py").read_text(encoding="utf-8").endswith("return a - b\n")


def test_file_then_directory_of_the_same_name_is_refused(api, tmp_path):
    api.reply = (200, _chat('<file path="pkg">\nA = 1\n</file>\n<file path="pkg/a.py">\nB = 1\n</file>'))
    ctx = _ctx(tmp_path)
    info = _agent(api).run(ctx)
    assert "wrote 1 file(s)" in info.detail and "refused 1 path(s)" in info.detail
    assert (ctx.workspace / "pkg").read_text(encoding="utf-8") == "A = 1\n"


def test_content_that_is_not_valid_text_leaves_the_file_untouched(api, tmp_path):
    api.reply = (200, _chat('<file path="add.py">\nX = "\ud800"\n</file>'))
    ctx = _ctx(tmp_path)
    info = _agent(api).run(ctx)
    assert "wrote 0 file(s)" in info.detail and "refused 1 path(s)" in info.detail
    assert (ctx.workspace / "add.py").read_text(encoding="utf-8").endswith("return a - b\n")


@pytest.mark.parametrize("tokens", ["n/a", "12.5", [1], {"a": 1}, 1e400, -3])
def test_unusable_token_counts_are_zero_not_a_crash(api, tmp_path, tokens):
    api.reply = (200, _chat('<file path="a.py">\nA = 1\n</file>', tokens, tokens))
    info = _agent(api).run(_ctx(tmp_path))
    assert info.usage.input_tokens == 0 and info.usage.output_tokens == 0
    assert "wrote 1 file(s)" in info.detail


def test_safe_target_accepts_nested_relative_path(tmp_path):
    assert safe_target(tmp_path, "a/b/c.py") == (tmp_path / "a" / "b" / "c.py").resolve()


@pytest.mark.parametrize("reply", [
    (500, {"error": "boom"}),
    (200, b"not json at all"),
    (200, {"choices": []}),
    (200, {"choices": [{"message": {"content": None}}]}),
    (200, {"unexpected": True}),
])
def test_bad_responses_are_infrastructure_errors_not_crashes(api, tmp_path, reply):
    api.reply = reply
    ctx = _ctx(tmp_path)
    info = _agent(api).run(ctx)
    assert info.detail.startswith("error:") and info.error
    assert (ctx.workspace / "add.py").read_text(encoding="utf-8").endswith("return a - b\n")


def test_reply_without_file_blocks_is_a_failure_with_tokens_kept(api, tmp_path):
    api.reply = (200, _chat("I think you should change the minus to a plus.", 10, 5))
    info = _agent(api).run(_ctx(tmp_path))
    assert info.detail.startswith("error: no <file> block") and not info.error
    assert info.usage.input_tokens == 10 and info.usage.output_tokens == 5


def test_unreachable_server_is_an_infrastructure_error(tmp_path):
    fake = FakeAPI()
    url = fake.url
    fake.close()
    agent = make_agent("openai-compat", base_url=url, timeout_s=5)
    info = agent.run(_ctx(tmp_path))
    assert info.detail.startswith("error: request failed") and info.error
    assert info.usage.num_turns == 0


def test_request_timeout_is_an_agent_failure(api, tmp_path):
    api.reply = (200, _chat('<file path="a.py">\nA = 1\n</file>'))
    api.delay = 1.0
    info = _agent(api, timeout_s=0.2).run(_ctx(tmp_path))
    assert info.detail.startswith("error: request timed out") and not info.error


def test_files_over_the_size_cap_are_reported_not_silently_dropped(api, tmp_path):
    api.reply = (200, _chat('<file path="add.py">\nA = 1\n</file>', 5000, 5))
    ctx = _ctx(tmp_path)
    (ctx.workspace / "big.py").write_text("x = 1\n" * 5000, encoding="utf-8")
    info = _agent(api).run(ctx)
    assert "x = 1\nx = 1" not in api.requests[0][2]["messages"][-1]["content"]
    assert "1 file(s) not shown to the model (size cap): big.py" in info.detail
    assert "truncated" not in info.detail


def test_prompt_token_count_far_below_the_prompt_size_is_flagged(api, tmp_path):
    reply = '<file path="add.py">\nA = 1\n</file>'
    ctx = _ctx(tmp_path)
    (ctx.workspace / "long.py").write_text("x = 1\n" * 3000, encoding="utf-8")
    api.reply = (200, _chat(reply, 1000, 5))
    info = _agent(api).run(ctx)
    assert "wrote 1 file(s)" in info.detail and "prompt probably truncated by the server" in info.detail
    api.reply = (200, _chat(reply, 6000, 5))
    assert "truncated" not in _agent(api).run(ctx).detail


def test_parse_files_strict_format():
    assert parse_files('<file path="a.py">\nx = 1\n</file>') == [("a.py", "x = 1\n")]
    with pytest.raises(ValueError):
        parse_files("```python\nx = 1\n```")
