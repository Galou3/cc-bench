"""Adapter for any OpenAI-compatible /v1/chat/completions API (Ollama by default).

One request per run: the model gets the task prompt and the workspace files and
answers with whole files in a strict tagged format, which are written back into
the workspace. Stdlib only. Nothing here raises into the sweep:

- server unreachable, HTTP error, body that is not a chat completion: reported
  as an infrastructure error (Outcome.ERROR, left out of the pass rate);
- request timeout, reply without file blocks, paths that cannot be written:
  the workspace is graded as it stands, so they count as agent failures.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

from ..models import Usage
from .base import AgentRunInfo, RunContext

DEFAULT_BASE_URL = "http://localhost:11434/v1"
DEFAULT_MODEL = "qwen2.5:3b"
API_KEY_ENV = "CCBENCH_OPENAI_API_KEY"
MAX_FILE_CHARS = 20000
MAX_TOTAL_CHARS = 60000
# Above this many characters sent per prompt token counted by the server, the
# prompt was most likely cut to the server's context length (measured on Ollama
# with qwen2.5:3b: 3.3 to 3.4 on suites/sample, 29 on a truncated prompt).
TRUNCATION_CHARS_PER_TOKEN = 10
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", "node_modules", ".venv"}

SYSTEM_PROMPT = """You are a coding agent working on the files shown below.
Reply with the COMPLETE new content of every file you create or change, each one
in exactly this format:

<file path="relative/path.py">
entire file content
</file>

Paths are relative to the project root. Files you do not output stay unchanged.
Do not output anything outside <file> blocks."""

FILE_RE = re.compile(r'<file path="([^"\r\n]+)">\r?\n?(.*?)</file>', re.DOTALL)
FENCE_RE = re.compile(r"^\s*```[^\n]*\n(.*?)\n?```\s*$", re.DOTALL)


class ReplyError(ValueError):
    pass


def collect_files(workspace: Path) -> tuple[list[tuple[str, str]], list[str]]:
    """Text files of the workspace as ``(posix relative path, content)``, size-capped.

    Also returns the paths of the text files left out by the size caps.
    """
    out, omitted, total = [], [], 0
    for path in sorted(workspace.rglob("*")):
        rel = path.relative_to(workspace)
        if not path.is_file() or any(p in SKIP_DIRS for p in rel.parts):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if len(text) > MAX_FILE_CHARS or total + len(text) > MAX_TOTAL_CHARS:
            omitted.append(rel.as_posix())
            continue
        total += len(text)
        out.append((rel.as_posix(), text))
    return out, omitted


def build_messages(prompt: str, files: list[tuple[str, str]]) -> list[dict]:
    shown = "\n\n".join(f'<file path="{p}">\n{c}</file>' for p, c in files)
    user = f"Task:\n{prompt}\n\nProject files:\n\n{shown}"
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


def _count(value) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError, OverflowError):
        return 0


def parse_reply(body: dict) -> tuple[Usage, str]:
    """Extract ``(usage, assistant text)`` from a chat/completions response body."""
    u = body.get("usage") if isinstance(body, dict) else None
    u = u if isinstance(u, dict) else {}
    usage = Usage(input_tokens=_count(u.get("prompt_tokens")),
                  output_tokens=_count(u.get("completion_tokens")), num_turns=1)
    try:
        text = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise ReplyError("response has no choices[0].message.content") from None
    if not isinstance(text, str):
        raise ReplyError("message content is not a string")
    return usage, text


def parse_files(text: str) -> list[tuple[str, str]]:
    """``<file path="...">content</file>`` blocks; one fenced code block inside is unwrapped."""
    files = []
    for path, content in FILE_RE.findall(text):
        fenced = FENCE_RE.match(content)
        if fenced:
            content = fenced.group(1) + "\n"
        files.append((path.strip(), content))
    if not files:
        raise ReplyError("no <file> block in the reply")
    return files


def safe_target(workspace: Path, rel: str) -> Path | None:
    """Absolute target inside ``workspace``, or None if ``rel`` escapes it."""
    rel = rel.replace("\\", "/")
    if not rel or rel.startswith("/") or ":" in rel or "\x00" in rel:
        return None
    root = workspace.resolve()
    target = (root / rel).resolve()
    if target == root or not target.is_relative_to(root):
        return None
    return target


def _write_one(workspace: Path, rel: str, content: str) -> bool:
    try:
        target = safe_target(workspace, rel)
        if target is None or target.is_dir():
            return False
        data = content.encode("utf-8")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    except (OSError, ValueError):
        return False
    return True


def write_files(workspace: Path, files: list[tuple[str, str]]) -> tuple[int, list[str]]:
    """Write files inside the workspace; return ``(written, refused paths)``.

    A path is refused when it escapes the workspace or cannot be written (name
    the OS rejects, parent that is a file, content that is not valid text).
    """
    written, refused = 0, []
    for rel, content in files:
        if _write_one(workspace, rel, content):
            written += 1
        else:
            refused.append(rel)
    return written, refused


class OpenAICompatAgent:
    name = "openai-compat"

    def __init__(self, base_url: str = DEFAULT_BASE_URL, model: str = DEFAULT_MODEL,
                 api_key: str | None = None, timeout_s: float | None = None,
                 temperature: float | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key if api_key is not None else os.environ.get(API_KEY_ENV)
        self.timeout_s = timeout_s
        self.temperature = temperature

    def _post(self, payload: dict, timeout: float) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(f"{self.base_url}/chat/completions",
                                     data=json.dumps(payload).encode("utf-8"),
                                     headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def run(self, ctx: RunContext) -> AgentRunInfo:
        files, omitted = collect_files(ctx.workspace)
        messages = build_messages(ctx.task.prompt, files)
        payload = {"model": self.model, "stream": False, "messages": messages}
        if self.temperature is not None:
            payload["temperature"] = self.temperature
        timeout = self.timeout_s or ctx.task.timeout_s
        try:
            body = self._post(payload, timeout)
        except urllib.error.HTTPError as exc:
            return AgentRunInfo(Usage(), f"error: HTTP {exc.code} from {self.base_url}", error=True)
        except (urllib.error.URLError, http.client.HTTPException, OSError) as exc:
            if isinstance(exc, TimeoutError) or isinstance(getattr(exc, "reason", None), TimeoutError):
                return AgentRunInfo(Usage(), f"error: request timed out after {timeout}s")
            return AgentRunInfo(Usage(), f"error: request failed: {exc}"[:200], error=True)
        except (ValueError, UnicodeDecodeError) as exc:
            return AgentRunInfo(Usage(), f"error: response is not JSON: {exc}"[:200], error=True)
        try:
            usage, text = parse_reply(body)
        except ReplyError as exc:
            return AgentRunInfo(Usage(), f"error: {exc}", error=True)
        warn = ""
        if omitted:
            warn += (f"; {len(omitted)} file(s) not shown to the model (size cap): "
                     + ", ".join(omitted[:5]) + (", ..." if len(omitted) > 5 else ""))
        sent = sum(len(m["content"]) for m in messages)
        if 0 < usage.input_tokens * TRUNCATION_CHARS_PER_TOKEN < sent:
            warn += (f"; prompt probably truncated by the server ({sent} chars sent, "
                     f"{usage.input_tokens} prompt tokens counted)")
        try:
            replied = parse_files(text)
        except ReplyError as exc:
            return AgentRunInfo(usage, f"error: {exc}{warn}")
        written, refused = write_files(ctx.workspace, replied)
        note = f"{self.model}: wrote {written} file(s)"
        if refused:
            note += f", refused {len(refused)} path(s) (outside the workspace or not writable)"
        return AgentRunInfo(usage, note + warn)


__all__ = [
    "DEFAULT_BASE_URL",
    "DEFAULT_MODEL",
    "OpenAICompatAgent",
    "collect_files",
    "parse_files",
    "parse_reply",
    "safe_target",
    "write_files",
]
