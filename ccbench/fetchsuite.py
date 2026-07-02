"""Fetch ready-made exercise sets and convert them into cc-bench suites.

Source: the frozen Aider-AI/polyglot-benchmark snapshot (curated Exercism
practice exercises; the same task set behind aider's polyglot leaderboard).
Content is (c) Exercism under their MIT track licenses; the curation repo has no
license file, so cc-bench NEVER vendors the exercises - it downloads them on the
user's machine at a pinned commit and converts locally, with attribution.
"""

from __future__ import annotations

import io
import json
import tarfile
import urllib.request
from pathlib import Path

import yaml

POLYGLOT_PIN = "7e0611e77b54e2dea774cdc0aa00cf9f7ed6144f"
POLYGLOT_URL = f"https://codeload.github.com/Aider-AI/polyglot-benchmark/tar.gz/{POLYGLOT_PIN}"

ATTRIBUTION = """\
Exercises (c) Exercism (https://exercism.org), MIT-licensed language tracks.
Curated subset: Aider-AI/polyglot-benchmark, fetched at pinned commit {pin}.
Converted locally by `ccbench fetch-suite`; not redistributed by cc-bench.
"""


def default_cache_dir() -> Path:
    return Path.home() / ".ccbench-cache"


def fetch_polyglot(cache_dir: str | Path | None = None) -> Path:
    """Download (once) and extract the pinned snapshot; return its root dir."""
    cache = Path(cache_dir) if cache_dir else default_cache_dir()
    root = cache / f"polyglot-benchmark-{POLYGLOT_PIN}"
    if root.is_dir():
        return root
    cache.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(POLYGLOT_URL, timeout=120) as resp:
        data = resp.read()
    with tarfile.open(fileobj=io.BytesIO(data)) as tf:
        try:
            tf.extractall(cache, filter="data")
        except TypeError:
            tf.extractall(cache)
    if not root.is_dir():
        raise RuntimeError(f"snapshot extracted but {root} not found")
    return root


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="replace")


def convert_exercise(exercise_dir: Path, suite_dir: Path, lang: str) -> dict | None:
    """Convert one Exercism practice exercise; None if its shape is unsupported."""
    cfg_path = exercise_dir / ".meta" / "config.json"
    if not cfg_path.is_file():
        return None
    files = json.loads(_read(cfg_path)).get("files", {})
    solutions = files.get("solution", [])
    tests = files.get("test", [])
    examples = files.get("example", [])
    if not solutions or not tests or len(examples) != 1:
        return None

    task_id = exercise_dir.name.replace("-", "_")
    base = suite_dir / "tasks" / task_id
    for sub in ("workspace", "reference", "hidden"):
        (base / sub).mkdir(parents=True, exist_ok=True)

    for rel in solutions:
        src = exercise_dir / rel
        if not src.is_file():
            return None
        dest = base / "workspace" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(_read(src), encoding="utf-8")
    # The reference solution must be importable under the solution filename.
    (base / "reference" / solutions[0]).write_text(
        _read(exercise_dir / examples[0]), encoding="utf-8")
    for rel in tests:
        src = exercise_dir / rel
        if not src.is_file():
            return None
        (base / "hidden" / Path(rel).name).write_text(_read(src), encoding="utf-8")

    prompt = ""
    docs = exercise_dir / ".docs"
    for name in ("instructions.md", "instructions.append.md"):
        f = docs / name
        if f.is_file():
            prompt += _read(f) + "\n"
    prompt += ("\nImplement the solution in "
               + ", ".join(solutions)
               + ". The grading tests are hidden. Do not rename public functions.")

    if lang == "python":
        test_module = Path(tests[0]).name[:-3]
        verify_cmd = ["python", "-m", "unittest", "-q", test_module]
    else:
        return None

    return {
        "id": task_id,
        "prompt": prompt,
        "template_dir": f"tasks/{task_id}/workspace",
        "reference_dir": f"tasks/{task_id}/reference",
        "hidden_tests_dir": f"tasks/{task_id}/hidden",
        "verify_cmd": verify_cmd,
        "timeout_s": 300,
        "tags": ["polyglot", lang],
    }


def convert_polyglot(snapshot_root: Path, lang: str, suite_dir: str | Path,
                     limit: int | None = None) -> list[dict]:
    """Convert up to ``limit`` exercises of ``lang`` into a suite. Returns entries."""
    suite_dir = Path(suite_dir)
    practice = snapshot_root / lang / "exercises" / "practice"
    if not practice.is_dir():
        raise ValueError(f"language '{lang}' not found in snapshot: {practice}")
    entries = []
    for exercise in sorted(p for p in practice.iterdir() if p.is_dir()):
        entry = convert_exercise(exercise, suite_dir, lang)
        if entry is not None:
            entries.append(entry)
        if limit is not None and len(entries) >= limit:
            break
    if not entries:
        raise RuntimeError("no convertible exercises found")

    manifest = {
        "name": f"polyglot-{lang}",
        "description": ("Exercism practice exercises (aider polyglot subset), "
                        "converted with hidden tests. See ATTRIBUTION.txt."),
        "tasks": entries,
    }
    suite_dir.mkdir(parents=True, exist_ok=True)
    (suite_dir / "tasks.yaml").write_text(
        yaml.safe_dump(manifest, sort_keys=False, allow_unicode=True), encoding="utf-8")
    (suite_dir / "ATTRIBUTION.txt").write_text(
        ATTRIBUTION.format(pin=POLYGLOT_PIN), encoding="utf-8")
    return entries


__all__ = ["fetch_polyglot", "convert_polyglot", "convert_exercise",
           "POLYGLOT_PIN", "POLYGLOT_URL"]
