import json

from ccbench.fetchsuite import convert_polyglot
from ccbench.suite import load_suite
from ccbench.validate import validate_suite


def _make_exercise(root, name="hello-world"):
    ex = root / "python" / "exercises" / "practice" / name
    (ex / ".meta").mkdir(parents=True)
    (ex / ".docs").mkdir()
    (ex / ".meta" / "config.json").write_text(json.dumps({
        "files": {"solution": ["hello.py"], "test": ["hello_test.py"],
                  "example": [".meta/example.py"]}}), encoding="utf-8")
    (ex / ".meta" / "example.py").write_text(
        "def hello():\n    return 'Hello, World!'\n", encoding="utf-8")
    (ex / ".docs" / "instructions.md").write_text(
        "Return the string Hello, World!\n", encoding="utf-8")
    (ex / "hello.py").write_text(
        "def hello():\n    return 'Goodbye, Mars!'\n", encoding="utf-8")
    (ex / "hello_test.py").write_text(
        "import unittest\nfrom hello import hello\n\n\n"
        "class HelloTest(unittest.TestCase):\n"
        "    def test_hello(self):\n"
        "        self.assertEqual(hello(), 'Hello, World!')\n", encoding="utf-8")


def test_convert_and_validate_synthetic_exercise(tmp_path):
    snapshot = tmp_path / "snapshot"
    _make_exercise(snapshot)
    suite = tmp_path / "suite"
    entries = convert_polyglot(snapshot, "python", suite, limit=5)
    assert len(entries) == 1 and entries[0]["id"] == "hello_world"
    assert entries[0]["verify_cmd"] == ["python", "-m", "unittest", "-q", "hello_test"]
    assert (suite / "ATTRIBUTION.txt").is_file()

    name, tasks = load_suite(suite)
    assert name == "polyglot-python" and tasks[0].hidden_tests_dir

    results = validate_suite(suite)
    assert all(v.ok for v in results)  # stub fails, reference passes


def test_convert_skips_unsupported_shapes(tmp_path):
    snapshot = tmp_path / "snapshot"
    _make_exercise(snapshot, "good-one")
    bad = snapshot / "python" / "exercises" / "practice" / "no-meta"
    bad.mkdir(parents=True)
    (bad / "x.py").write_text("pass\n", encoding="utf-8")
    entries = convert_polyglot(snapshot, "python", tmp_path / "suite")
    assert [e["id"] for e in entries] == ["good_one"]
