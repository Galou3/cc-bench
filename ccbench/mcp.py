"""Zero-dependency MCP server exposing cc-bench to Claude (stdio transport).

Register once and Claude can audit its own setup:

    claude mcp add ccbench -- python -m ccbench.mcp

Implements the minimal MCP surface (initialize, tools/list, tools/call) over
newline-delimited JSON-RPC 2.0 on stdio. Long-running benchmark runs are out of
scope here; the tools exposed are the fast, read-only ones.
"""

from __future__ import annotations

import io
import json
import sys

from . import __version__
from .analysis import sample_size_two_proportions
from .doctor import audit, health_score, render as render_doctor
from .validate import validate_suite

PROTOCOL_VERSION = "2025-06-18"

TOOLS = [
    {
        "name": "doctor",
        "description": ("Audit a Claude Code / Codex setup (CLAUDE.md, AGENTS.md, "
                        ".claude settings) against cited evidence; returns findings "
                        "and a 0-100 health score."),
        "inputSchema": {"type": "object", "properties": {
            "dir": {"type": "string", "description": "project root to audit"}},
            "required": ["dir"]},
    },
    {
        "name": "validate_suite",
        "description": ("Check every task in a cc-bench suite discriminates: the "
                        "shipped workspace fails its tests and the reference passes."),
        "inputSchema": {"type": "object", "properties": {
            "suite": {"type": "string", "description": "suite directory"}},
            "required": ["suite"]},
    },
    {
        "name": "power",
        "description": ("Sample size needed per condition to detect a pass-rate "
                        "effect (normal-approximation floor)."),
        "inputSchema": {"type": "object", "properties": {
            "baseline": {"type": "number"}, "effect": {"type": "number"}},
            "required": ["baseline", "effect"]},
    },
]


def _call_tool(name: str, args: dict) -> str:
    if name == "doctor":
        findings = audit(args["dir"])
        return (render_doctor(findings, args["dir"])
                + f"\n\nscore: {health_score(findings)}/100")
    if name == "validate_suite":
        results = validate_suite(args["suite"])
        lines = [f"{'OK' if v.ok else 'BROKEN'} {v.task_id} ({v.detail})" for v in results]
        bad = sum(1 for v in results if not v.ok)
        lines.append(f"{len(results) - bad}/{len(results)} tasks well-formed")
        return "\n".join(lines)
    if name == "power":
        p1 = float(args["baseline"])
        p2 = min(0.999, max(0.001, p1 + float(args["effect"])))
        n = sample_size_two_proportions(p1, p2)
        return (f"~{n} decided runs per condition to detect {p1:.0%} vs {p2:.0%} "
                "(floor; clustering and heterogeneity need more)")
    raise ValueError(f"unknown tool: {name}")


def _handle(msg: dict) -> dict | None:
    method = msg.get("method", "")
    msg_id = msg.get("id")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {
            "protocolVersion": msg.get("params", {}).get("protocolVersion", PROTOCOL_VERSION),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "cc-bench", "version": __version__}}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = msg.get("params", {})
        try:
            text = _call_tool(params.get("name", ""), params.get("arguments", {}) or {})
            result = {"content": [{"type": "text", "text": text}], "isError": False}
        except Exception as exc:
            result = {"content": [{"type": "text", "text": f"error: {exc}"}], "isError": True}
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}
    if msg_id is not None:
        return {"jsonrpc": "2.0", "id": msg_id,
                "error": {"code": -32601, "message": f"method not found: {method}"}}
    return None  # notifications are ignored


def serve(stdin=None, stdout=None) -> None:
    stdin = stdin or io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8")
    stdout = stdout or io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", newline="\n")
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        reply = _handle(msg)
        if reply is not None:
            stdout.write(json.dumps(reply) + "\n")
            stdout.flush()


if __name__ == "__main__":
    serve()
