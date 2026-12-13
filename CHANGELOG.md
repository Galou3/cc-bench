# Changelog

All notable changes to cc-bench are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/), and the project aims to follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.5.0] - 2026-12-13

### Added
- `ccbench innovation-suite`: the innovation ladder. Each seeded world hides 4
  reusable building blocks and yields three execution-graded tasks: refute a
  false conjecture, solve a posed induction problem, and invent definitions
  that let a fixed depth-3 searcher solve unseen tasks of the world. Held-out
  tasks are kept only if the true blocks reach them while the primitives and
  the memorized training solutions do not, so invent scores abstraction, not
  recall. Design and 43 sources in INNOVATION.md.
- `ccbench ladder <run>`: pass rate per rung and the refute-vs-invent gap,
  paired by world index, with a Student-t interval (a world-level percentile
  bootstrap gave 10.6% to 14.4% false positives and was rejected). No interval
  below 3 worlds or when every world shows the same gap; mean `nlift` counts an
  invent trial without a score as 0.
- `experiments/003-ladder-interval-calibration`: the seeded simulation behind
  the calibration figures of INNOVATION.md, with its output.
- Mock agent: `mock_success_prob_by_tag` plants per-rung effects so the ladder
  can be checked against a known gap.
- `--agent openai-compat`: adapter for any OpenAI-compatible
  `/v1/chat/completions` API, Ollama on localhost by default (`--base-url`,
  `--model`, default `qwen2.5:3b`). Stdlib only. Single shot: whole files in
  `<file path="...">` blocks, paths outside the workspace or not writable
  refused, tokens taken from the API usage block. Unreachable server, HTTP
  error or a body that is not a chat completion: recorded as `error`, left out
  of the pass rate. Timeout or reply without file blocks: agent failure.
- openai-compat reports in its note the files left out of the prompt by the
  size caps, and flags a prompt the server probably truncated (prompt tokens
  counted far below the characters sent). README documents the context limit.
- `results.jsonl` gains `agent_detail`: the agent's own note is kept next to
  the grader's `detail` instead of being dropped whenever the grader prints
  something. Agents can flag an infrastructure failure (`AgentRunInfo.error`),
  which the runner records as `error` without grading.
- `experiments/002-local-qwen2.5-3b`: first real run of that adapter, 30 trials
  on `suites/sample`, raw output committed (80% in both arms, not proven).

### Fixed
- `ccbench run --agent codex` built the claude agent: `_build_agent` fell back
  to claude for any agent other than mock. codex is now built, and an agent
  name the CLI cannot build raises instead of falling back.

### Changed
- ruff findings cleared in the files touched by this release (sorted imports
  and `__all__`, `itertools.pairwise`, unused import). No behaviour change.

## [0.4.0] - 2026-07-02

### Added
- `ccbench prove <claim>`: the audit-to-proof bridge. A/B your ACTUAL CLAUDE.md
  (or AGENTS.md) against not having it, on any suite, and get the stratified
  verdict (config lift, CI, permutation p). Linters assert; prove measures.
- Zero-dependency MCP server (`python -m ccbench.mcp`, stdio JSON-RPC): register
  with `claude mcp add ccbench -- python -m ccbench.mcp` and Claude can audit
  its own setup (tools: doctor, validate_suite, power).
- `ccbench fetch-suite polyglot`: one command downloads the pinned aider
  polyglot snapshot (curated Exercism exercises, MIT-licensed tracks), converts
  it into a cc-bench suite with HIDDEN tests (pure unittest, no extra deps),
  auto-validates every task, and writes an ATTRIBUTION file. Fetch-on-demand
  only; nothing is vendored or redistributed.

## [0.3.0] - 2026-07-01

### Added
- Zero-install onboarding: `uvx --from git+... ccbench doctor` verified and now the
  first command in the README; PyPI names checked free for a proper release.
- `ccbench selftest`: proves in ~1 min, offline, that the harness recovers a
  planted +50pp effect (the anti-"broken instrument" check).
- `ccbench power`: sample-size floor before you spend tokens (normal
  approximation, labeled as a floor).
- Shareable single-file HTML report (`--html` on run/report) with verdict chips
  and CI bars; example in `examples/sample-report.html`.
- `ccbench doctor --badge`: shields.io endpoint badge (setup score /100) with a
  ready-to-paste embed snippet.
- Bundled GitHub Action (`action.yml`): audits PRs touching CLAUDE.md / AGENTS.md
  / .claude/** and fails on blocking issues.
- Named headline metric: **config lift** (defined in the README).

## [0.2.0] - 2026-07-01

### Changed
- **Scope-honest statistics.** Found by our own adversarial review: pooling reps
  across tasks as iid could turn one deterministic task flip into p < 0.001,
  overstating the scope of the claim. The headline verdict is now task-stratified
  (permutation within task + within-task bootstrap CI) and a separate task-level
  sign test answers "does it generalize?". Reports and CLI now say "on this
  suite" and report task flips explicitly.

### Fixed
- **Reward-hacking hole closed.** The runner restores the template's test files
  after the agent finishes and before grading, and bundled suites' verify_cmd
  targets exact test files, so an agent rewriting visible tests cannot grade as
  PASS (encoded as a TamperAgent regression test).

### Added
- `ccbench validate`: checks every task discriminates (workspace fails,
  reference passes); from-repo / from-git auto-validate the task they create.
- `conditions/placebo-claude-md.yaml`: a placebo arm (same-length, content-free
  CLAUDE.md) as a built-in negative control; see METHODOLOGY > Controls.
- `ccbench from-git`: held-out tasks from your repo's git history (SWE-bench-style
  construction on your own code).
- `--sandbox docker`: grading runs in an ephemeral, network-disabled container.
- `ccbench from-repo`: turn your own tested code into held-out tasks (no authoring).
- `ccbench compare`: head-to-head of two runs (e.g. claude vs codex).
- Held-out tests (`hidden_tests_dir`) and a `hard` suite (4 tasks) off the ceiling.
- Multi-seed robustness (`--seeds`), `pass@k`, and a 0-100 `doctor` health score.
- `doctor` covers `AGENTS.md` (Codex) and flags a CLAUDE.md with no test command.
- JavaScript sample suite; live GitHub Actions CI; PRIOR_ART competitor map; LAUNCH.md.

## [0.1.0] - 2026-06-30

First public release.

### Added
- Declarative **suites** (tasks = broken code + a failing test, with a held-out
  reference) and **conditions** (YAML, each with a rationale + citation).
- Isolated per-run **workspaces** and execution-based **grading** (4-way outcome:
  pass / fail / timeout / error).
- **Agents**: a deterministic zero-cost `mock`, a real `claude -p` adapter, and an
  experimental `codex` adapter.
- **Analysis**: Wilson rate intervals, bootstrap difference CI, two-proportion
  z-test, Holm-Bonferroni / BH-FDR multiple-comparison correction, `pass@k`
  (Chen et al. 2021), and multi-seed **robustness** (mean +/- SD).
- **Reports** (Markdown + CSV) with an honest two-gate verdict and a loud
  `SIMULATED` banner for mock runs.
- **CLI**: `run`, `report`, `compare` (head-to-head, e.g. claude vs codex),
  `agents`, `init` (scaffold a starter), and `doctor` (evidence-based audit of
  `CLAUDE.md` / `AGENTS.md` / settings, with `--fix`).
- **`EVIDENCE.md`**: 40 adversarially-verified, cited sources behind every
  recommendation; **`METHODOLOGY.md`** with the stats and threats to validity.
- 64 tests including a seeded **calibration** proof; sample suites in Python and
  JavaScript; MIT licensed.

[Unreleased]: https://github.com/Galou3/cc-bench/compare/v0.5.0...HEAD
[0.5.0]: https://github.com/Galou3/cc-bench/releases/tag/v0.5.0
[0.4.0]: https://github.com/Galou3/cc-bench/releases/tag/v0.4.0
[0.3.0]: https://github.com/Galou3/cc-bench/releases/tag/v0.3.0
[0.2.0]: https://github.com/Galou3/cc-bench/releases/tag/v0.2.0
[0.1.0]: https://github.com/Galou3/cc-bench/releases/tag/v0.1.0
