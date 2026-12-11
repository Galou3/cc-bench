# The innovation ladder

Does a setup make an agent more *inventive*, not just better at solving the
problem it is handed? `ccbench innovation-suite` generates tasks that separate
the two, and grades them by execution only (no LLM judge, no human rater).

## Why a new benchmark

A literature sweep (43 works, claims checked adversarially, list below) found:

- Benchmarks that target conceptual novelty (research-idea studies, LiveIdeaBench,
  RQ-Bench) grade with LLM judges or humans, and that grading is unreliable:
  human reviewers agreed on idea novelty 56.1% of the time against 50% chance
  (Si et al.), and a novelty advantage of LLM ideas at proposal time disappeared
  once the ideas were executed (Ideation-Execution Gap).
- Judge-free benchmarks measure something narrower: diversity among a model's
  own samples, beating a fixed objective (AlphaEvolve problems, FrontierCS,
  ALE-Bench), rediscovering a planted law, or compressing data or code.
- Inventing reusable abstractions is where LLMs measurably fall short: in LILO,
  GPT-4 given the same solved corpus as the symbolic compressor Stitch reached
  about 1.0x compression against 1.5-3.5x, and only 19% of its abstractions were
  valid. An audit of LEGO-Prover found 1 verbatim reuse among more than 20,000
  learned lemmas (Library Learning Doesn't).
- No benchmark scores a *new definition* by what it makes possible on held-out
  problems the agent never saw. "Creating a field" has never been measured at all.

So "good at counterexamples, bad at new fields" is plausible but untested. The
ladder makes the weaker, testable version measurable.

## The three rungs

Every world is a secret set of 4 reusable building blocks, each a chain of 3
primitives from a small list DSL (`ccbench/innov_core.py`, 26 primitives such
as `sort_asc`, `cumsum`, `keep_even`). One world yields three tasks:

| Rung | The agent gets | It must write | Pass |
|---|---|---|---|
| `refute` | two pipelines P and Q conjectured equal (they differ on 0.5-5% of random inputs) | `counterexample.json` | P and Q differ on the input |
| `solve` | 8 input/output examples of one hidden program (two blocks, 6 primitives) | `program.json` | matches 30 hidden inputs |
| `invent` | 12 training tasks of the world, as input/output examples only | `lib.json`, at most 8 definitions | see below |

`refute` is search-friendly, `solve` is a posed problem, `invent` asks for the
vocabulary of the world.

`solve` and `invent` are built from the blocks of the world. `refute` is not:
its conjecture is drawn from the same seed and world index, but the generator
never looks at the blocks. A world therefore pairs the rungs by seed index, not
by a shared difficulty.

### How `invent` is scored

A fixed breadth-first searcher composes at most 3 steps, each a primitive or one
of the agent's definitions, and must reproduce unseen tasks of the same world
from 5 examples, then pass 20 more. The unseen tasks are chosen at generation
time so that:

- the true blocks reach every one of them (`s_concepts = 1`),
- the primitives alone reach none (`s_base = 0`),
- the exact solutions of the training tasks, given as definitions, reach none
  (`s_mem = 0`): memorizing the training set earns nothing.

The score is `nlift = (s_agent - s_mem) / (1 - s_mem)`, the share of unseen
tasks the agent's definitions unlock, and the task passes at `nlift >= 0.5`.
Definitions are data (lists of primitive names), not code, so a definition
cannot run a search, read files or see the target outputs. This is the frozen
library protocol of DreamCoder and LILO, with the memorize control of DreamCoder,
made judge-free and seeded.

## Usage

```bash
ccbench innovation-suite --out suites/innov --seed 48151 --worlds 10
ccbench run --suite suites/innov --conditions conditions --agent mock --reps 3
ccbench ladder runs/latest
```

`innovation-suite` validates every task (the empty submission fails, the
reference passes). `ladder` prints the pass rate of each rung per condition, the
mean `nlift`, and the gap `refute - invent` paired by world index, with a
Student-t 95% interval over worlds. No interval is printed below 3 worlds, or when every
world shows exactly the same gap (zero variance across worlds): the output
says so instead of showing an interval reduced to a point. The mean `nlift`
covers every graded `invent` trial: a trial with no score (invalid or missing
`lib.json`, timeout) counts as 0, since it unlocks nothing. The usual `ccbench report` gives the config lift per
task, so "does setup X raise `invent` without raising `refute`" is a normal A/B.

## Statistics

Every figure below comes from
`experiments/003-ladder-interval-calibration/simulate.py` (seeded; its output is
committed as `output.txt`). Each row is 20000 simulated runs, so a share near
5% carries a standard error of about 0.15 points.

- Under a null gap (both rungs at the same pass rate of 0.2, 0.5 or 0.9, with 3
  or 6 reps and 3 to 40 worlds) the interval excludes 0 in 0.04% to 6.3% of
  runs. It is conservative with 3 or 4 worlds (at most 3.4%). From 5 worlds on
  it ranges from 1.1% to 6.3%, so it is slightly above the nominal 5% in places
  (worst case: 8 worlds with 3 reps).
- A percentile bootstrap over worlds was rejected: 10.6% to 14.4% false
  positives with 3 to 8 worlds (6 reps, pass rate 0.5, 4000 runs per row).
- With 6 reps per task, a gap of 0.9 vs 0.2 gives an interval above 0 in 72.6%
  of runs with 3 worlds (another 6.2% print no interval because every world
  shows the same gap), 95.8% with 4 and 99.3% with 5. Use at least 5 worlds,
  10 for small effects.
- `tests/test_innovation.py` checks the planted gap is recovered and that the
  null rate stays at or under 9% over 300 simulated runs of 5 worlds.

## Contamination

Worlds are generated from the seed, so a private seed gives tasks no model can
have seen. The generator is public: the seed is the secret. Do not publish the
seed of a suite you measure with, and keep in mind that the suite directory
(with `hidden/` and `reference/`) sits on the same disk as the agent unless you
use `--sandbox docker`.

## What it does not measure

- It is a toy DSL. Passing `invent` means recovering the latent vocabulary of a
  small synthetic world, not founding a field of mathematics.
- The blocks are planted, so `invent` is convergent rediscovery of a hidden
  structure, the minimal executable form of concept invention.
- Difficulty is not calibrated. The mock agent passes with an injected
  probability by copying the reference, so it tests the pipeline and says
  nothing about how hard a rung is. No real agent has been run on it yet.
- The absolute `refute - invent` gap is not interpretable. Its sign and size
  depend on arbitrary settings: conjectures that differ on 0.5-5% of random
  inputs, a pass threshold of `nlift >= 0.5`. The interval only tests whether
  the gap differs from 0 on a given suite (calibration under Statistics); only
  a gap compared between conditions or between agents says something about a
  setup.

## Next rungs

Designs from the same research, not implemented:

- **theory**: given an unfamiliar finite algebra, return laws plus new
  definitions; scored by how many hidden true equations a fixed bounded prover
  derives from them, minus a brute-force law enumerator (QuickSpec, MINIMO).
- **latent**: simulated worlds whose law needs an unobserved entity; pass only
  on out-of-regime and interventional queries that every model over the given
  variables fails (NewtonBench, DiscoverPhysics).
- **transfer**: invent a library on one cluster of the user's own repo, score
  how much it shrinks an unseen cluster under hidden tests (MiniCode, from-repo).

## Levers worth an A/B

Effects reported in the literature, mostly measured with embeddings or judges,
so they are hypotheses here, not facts:

- In-context regeneration (show the model its earlier answers, ask for a
  different one) was the strongest prompting lever in NoveltyBench.
- "Be creative" instructions: marginal (NoveltyBench), not significant
  (Creativity Index, p = 0.23).
- More reasoning effort lowered diversity in several small studies (NoveltyBench
  appendix, TasteGap, FrontierCS).
- Iterative refinement with execution feedback beat compute-matched best-of-150
  sampling on ALE-Bench.

## Sources

Read and checked during the sweep:

- DreamCoder, https://arxiv.org/abs/2006.08381
- LILO, https://arxiv.org/abs/2310.19791
- Library Learning Doesn't, https://arxiv.org/abs/2410.20274
- MiniCode / Librarian, https://arxiv.org/abs/2506.11058
- KoLMogorov-Test, https://arxiv.org/abs/2503.13992
- Driven by Compression Progress (Schmidhuber), https://arxiv.org/abs/0812.4360
- MINIMO, https://arxiv.org/abs/2407.00695
- FERMAT, https://arxiv.org/abs/2511.14778
- Interestingness-driven conjecturing, https://arxiv.org/abs/2609.28603
- QuickSpec 2, https://doi.org/10.1017/S0956796817000090
- AlphaEvolve problem repository, https://arxiv.org/abs/2511.02864
- HorizonMath, https://arxiv.org/abs/2603.15617
- Aletheia on Erdos problems, https://arxiv.org/abs/2601.22401
- The Ramanujan Machine, https://www.nature.com/articles/s41586-021-03229-4
- FrontierCS, https://arxiv.org/abs/2512.15699
- ALE-Bench, https://arxiv.org/abs/2506.09050
- Si, Yang, Hashimoto, https://arxiv.org/abs/2409.04109
- The Ideation-Execution Gap, https://arxiv.org/abs/2506.20803
- LiveIdeaBench, https://arxiv.org/abs/2412.17596
- RQ-Bench, https://arxiv.org/abs/2606.12071
- Instability of LLM-based novelty evaluation, https://arxiv.org/abs/2610.02022
- All That Glitters is Not Novel, https://arxiv.org/abs/2502.16487
- AI Scientist-v2, https://arxiv.org/abs/2504.08066
- ResearchBench, https://arxiv.org/abs/2503.21248
- TasteGap, https://arxiv.org/abs/2607.01233
- NoveltyBench, https://arxiv.org/abs/2504.05228
- Creativity Index, https://arxiv.org/abs/2410.04265
- Effective semantic diversity (ESD), https://arxiv.org/abs/2504.12522
- Infinity-Chat, https://arxiv.org/abs/2510.22954
- Creative homogeneity across LLMs, https://arxiv.org/abs/2501.19361
- AidanBench, https://openreview.net/pdf?id=fz969ahcvJ
- DRAT, https://arxiv.org/abs/2605.13450
- NeoCoder, https://arxiv.org/abs/2407.09007
- LLM-SRBench, https://arxiv.org/abs/2504.10415
- NewtonBench, https://arxiv.org/abs/2510.07172
- DiscoveryWorld, https://arxiv.org/abs/2406.06769
- DiscoverPhysics, https://arxiv.org/abs/2605.26087
- ARC-AGI-3, https://arxiv.org/abs/2603.24621
- A2D (unlearn and rederive), https://arxiv.org/abs/2508.17681
- Test of Time, https://arxiv.org/abs/2509.00072
- HindSight, https://arxiv.org/abs/2603.15164
- AI-Newton, https://arxiv.org/abs/2504.01538
- GPT-1900, https://github.com/michaelhla/gpt1900
