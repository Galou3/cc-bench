"""ccbench prove: turn a doctor-style question into a falsifiable experiment.

The bridge no linter offers: instead of asserting "your CLAUDE.md is good/bad",
run the suite WITH your actual CLAUDE.md injected vs WITHOUT it, and return the
task-stratified verdict. Works with any agent adapter; with the mock it only
exercises the plumbing (the mock cannot read your config, so expect not proven).
"""

from __future__ import annotations

from pathlib import Path

from .analysis import compare_stratified
from .models import Condition
from .runner import run_suite

CLAIMS = {
    "claude-md": "your CLAUDE.md vs no CLAUDE.md",
    "agents-md": "your AGENTS.md vs no AGENTS.md",
}


def build_conditions(claim: str, project_dir: str | Path) -> tuple[Condition, Condition]:
    project_dir = Path(project_dir)
    filename = {"claude-md": "CLAUDE.md", "agents-md": "AGENTS.md"}[claim]
    path = project_dir / filename
    if not path.is_file():
        raise ValueError(f"{filename} not found in {project_dir}; nothing to prove")
    content = path.read_text(encoding="utf-8", errors="replace")
    baseline = Condition(name=f"without-{filename}",
                         description=f"No {filename} in the workspace (control).")
    variant = Condition(name=f"with-your-{filename}",
                        description=f"Your actual {filename} injected into each workspace.",
                        inject_files={filename: content})
    return baseline, variant


def prove(claim: str, suite_dir: str | Path, agent, project_dir: str | Path = ".",
          reps: int = 5, seed: int = 0, iters: int = 5000,
          progress=None, sandbox: str = "none"):
    """Run the experiment and return (SuiteRun, StratifiedComparison)."""
    baseline, variant = build_conditions(claim, project_dir)
    run = run_suite(suite_dir, [baseline, variant], agent, reps=reps, seed=seed,
                    progress=progress, sandbox=sandbox)
    comp = compare_stratified(run.for_condition(baseline.name),
                              run.for_condition(variant.name),
                              baseline.name, variant.name, iters=iters, seed=seed)
    return run, comp


__all__ = ["CLAIMS", "build_conditions", "prove"]
