"""Agent adapters and the make_agent factory."""

from __future__ import annotations

from typing import Any

from .base import Agent, AgentRunInfo, RunContext
from .claude_code import ClaudeCodeAgent, parse_claude_json
from .codex import CodexAgent, parse_codex_output
from .mock import MockAgent
from .openai_compat import OpenAICompatAgent

_REGISTRY = {
    "mock": MockAgent,
    "claude": ClaudeCodeAgent,
    "codex": CodexAgent,
    "openai-compat": OpenAICompatAgent,
}


def make_agent(name: str, **opts: Any) -> Agent:
    """Construct an agent by name, passing ``opts`` to its constructor.

    Raises ``ValueError`` (listing the known names) on an unknown agent so a
    typo on the CLI fails fast instead of silently doing nothing.
    """
    try:
        cls = _REGISTRY[name]
    except KeyError:
        known = ", ".join(sorted(_REGISTRY))
        raise ValueError(f"unknown agent '{name}'; known agents: {known}") from None
    return cls(**opts)


def available_agents() -> list[str]:
    return sorted(_REGISTRY)


__all__ = [
    "Agent",
    "AgentRunInfo",
    "RunContext",
    "MockAgent",
    "ClaudeCodeAgent",
    "CodexAgent",
    "OpenAICompatAgent",
    "parse_claude_json",
    "parse_codex_output",
    "make_agent",
    "available_agents",
]
