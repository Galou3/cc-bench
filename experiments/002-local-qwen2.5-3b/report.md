# cc-bench report - suite `sample`

- Agent: `openai-compat` | Conditions: 2 | Seed: 0 | Total runs: 30
- Generated: 2026-12-11T15:20:28+00:00

## Pass rate by condition (95% Wilson CI)

| Condition | Pass rate | 95% CI | pass/decided | timeouts | errors | mean tok in/out | mean cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| `baseline` | 80.0% | [54.8%, 93.0%] | 12/15 | 0 | 0 | 402/176 | $0.0000 |
| `with-claude-md` | 80.0% | [54.8%, 93.0%] | 12/15 | 0 | 0 | 463/86 | $0.0000 |

## Change vs baseline `baseline` (on this task suite)

| Condition | mean per-task delta | 95% CI | p (perm, holm) | tasks +/=/- | verdict |
|---|---:|---:|---:|:---:|:--|
| `with-claude-md` | +0.0% | [-20.0%, +20.0%] | 1.0000 | 0/3/0 | [~] not proven |

_Suite-level verdict: `improvement`/`regression` only when the CI excludes 0 **and** the holm-adjusted permutation p < 0.05. The permutation shuffles condition labels WITHIN each task, so task difficulty and run-to-run clustering cannot fake an effect. This verdict applies to THESE tasks._

**Does it generalize beyond this suite?** (task-level sign test)

- `with-claude-md`: 0 improved / 0 regressed / 3 tied across 3 task(s) -> not proven (sign p = 1.00) - add tasks (`ccbench from-git`) to test generalization

## pass@k by condition

| Condition | pass@1 | pass@2 | pass@5 |
|---|---:|---:|---:|
| `baseline` | 80.0% | 90.0% | 100.0% |
| `with-claude-md` | 80.0% | 90.0% | 100.0% |

_pass@k = unbiased estimator (Chen et al. 2021): chance that at least one of k samples passes, averaged over tasks. '-' = fewer than k reps for some task._

## Conditions tested

- **`baseline`** - Default invocation, no CLAUDE.md injected. The control everything else is measured against.
  - Rationale: Control condition - all comparisons are relative to this.
- **`with-claude-md`** - A short, focused CLAUDE.md is present in the agent's workspace.
  - Rationale: Anthropic's guidance is to keep CLAUDE.md short (<200 lines) because long files consume context and reduce instruction adherence; a concise, task-relevant CLAUDE.md is hypothesised to raise the pass rate.

  - Evidence: EVIDENCE.md > Claude Code usage: CLAUDE.md under 200 lines, Liu et al. 2023, Lost in the Middle
