# Experiment 002: a local 3B model on the sample suite

Status: **run once, 30 trials.** A first real (non-mock) run of the
`openai-compat` adapter. It checks the pipeline end to end on a real model; it
is too small to say anything about CLAUDE.md in general.

## Setup

- Date: 2026-12-11, 15:16:34 to 15:20:29 UTC.
- Model: `qwen2.5:3b` (Ollama 0.32.4, Q4_K_M, context length 4096 as reported
  by `/api/ps`), served on `http://localhost:11434/v1`. Temperature not set, so
  the server default applies; no sampling seed is sent, so reps differ and the
  run is not bit-for-bit reproducible.
- Agent: `openai-compat`, single shot (one request per trial, no tool loop, the
  model cannot run the tests).
- Suite: `suites/sample` (3 tasks tagged easy: fizzbuzz, parse_version,
  dedup_stable). Its tests are visible to the agent; there are no hidden tests.
  Test files the model rewrites are restored before grading.
- Conditions: `baseline` and `with-claude-md`, copied verbatim from the
  repo's `conditions/` folder into this folder's `conditions/`.
- 2 conditions x 3 tasks x 5 reps = 30 trials. Cost: 0 (local model).

Command, as run from the repo root (output directories were a scratch folder,
replaced here by placeholders):

```bash
python -m ccbench.cli run --suite suites/sample \
  --conditions experiments/002-local-qwen2.5-3b/conditions \
  --agent openai-compat --model qwen2.5:3b --reps 5 --seed 0 \
  --out <scratch>/runs --keep-workspaces <scratch>/ws
```

`raw/` holds the run as written by cc-bench (`meta.json`, `results.jsonl`) and
the console output (`stdout.txt`). `report.md` is
`ccbench report raw --conditions conditions`. `raw/failures/` holds the
`version.py` left by the model in each of the 6 failed trials, copied from the
kept workspaces and named `<condition>-rep<N>-version.py`.

## Result

| Condition | pass | 95% Wilson CI |
|---|---:|---:|
| `baseline` | 12/15 (80.0%) | [54.8%, 93.0%] |
| `with-claude-md` | 12/15 (80.0%) | [54.8%, 93.0%] |

Per task, identical in both arms: fizzbuzz 5/5, dedup_stable 5/5,
parse_version 2/5. Config lift of `with-claude-md`: +0.0% per task, CI
[-20.0%, +20.0%], permutation p = 1.0000. Verdict: **not proven.**

All 30 requests got a reply with file blocks (no network or format failure).
`results.jsonl` alone does not show it: this run predates the `agent_detail`
field, and two failures (`baseline` rep 0, `with-claude-md` rep 2) fail with the
same pytest summary as the untouched stub. The evidence is indirect: the 24
passing trials changed the stub, which fails, and the 6 files in
`raw/failures/` all differ from the stub.
Tokens reported by Ollama over the 30 trials: 12975 in, 3932 out.

## Reading

- The model solves the two simplest tasks every time and fails
  `parse_version` 3 times out of 5 in each arm. The 6 failures were read one by
  one in `raw/failures/`: all are wrong code (missing or misplaced zero padding,
  unpacking a 1-part version into 3 names, returning 5-tuples), none is an
  adapter or grader problem. Graded again against the suite's `test_version.py`,
  each file fails with the test counts recorded in `results.jsonl`.
- No difference between the arms, and with 3 tasks and 5 reps the CI on the
  difference spans 40 points: this run cannot detect anything but a very large
  effect. It does not show that CLAUDE.md is useless for this model.
- The sample suite is a smoke suite. 80% here says the adapter works, not that
  a 3B model is a good coding agent on realistic tasks.
