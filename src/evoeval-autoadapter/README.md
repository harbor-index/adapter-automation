# EvoEval (Difficult) → Harbor Adapter

## Overview

This adapter converts **EvoEval_difficult**, one of the seven benchmarks of
[EvoEval](https://github.com/evo-eval/evoeval), into Harbor tasks. Each task asks the
agent to complete one Python function from its signature and docstring. The original
EvoEval evaluator scores the function on the item's test inputs.

- **Tasks: 99.** EvoEval_difficult has 100 items (`EvoEval/0` … `EvoEval/99`, data
  release `v0.1.0`). `EvoEval/73` is excluded because its reference is wrong in the
  original (see Notes & Caveats).
- **Not converted:** the other six EvoEval benchmarks (Creative, Subtle, Combine,
  Tool_Use: 100 items each; Verbose, Concise: 164 each). They use the same evaluator
  and could be added with the same code; this adapter generates only Difficult.
- **Instruction:** the prompt that the original sends to API chat models (GPT-4,
  Claude-3, Gemini), word for word, plus one line that says where the answer goes.
- **Answer handling:** the original cuts the target function out of a chat reply; here
  the answer is the file `solution.py`, scored as a whole (see Notes & Caveats).
- **Scoring:** the original evaluator, unchanged; two references are fixed
  (`EvoEval/23`, `EvoEval/32`).

Task names are `evo-eval/evoeval-autoadapter-difficult-<n>`, where `<n>` is the number
of the original item `EvoEval/<n>`.

## What is EvoEval?

EvoEval ([paper](https://arxiv.org/abs/2403.19114),
[leaderboard](https://evo-eval.github.io/leaderboard.html)) is a set of coding
benchmarks made by evolving HumanEval problems with an LLM. It has 828 problems in 7
benchmarks. **Difficult** makes the original HumanEval problem harder: more
constraints, less common requirements, or more reasoning steps. Each item is a Python
function signature with a docstring, a reference solution, and test inputs. The
original evaluator (adapted from EvalPlus) runs a solution on every test input and
compares its output with the reference's output. The paper and the leaderboard report
**pass@1** with greedy decoding: the percentage of items whose solution passes all
test inputs.

## Adapter Features

- Downloads the original data release (`EvoEval_difficult.jsonl.gz`, v0.1.0) and
  checks its md5.
- Environment: the original's own published evaluation image
  (`evoeval/evoeval@sha256:47479ef7…`: Python 3.9.17, numpy 1.26.4) without the
  benchmark's source tree (`/evoeval`) and without the evaluator packages (`evoeval`,
  `evalplus`), which the original's solver never sees. apt sources point to
  `archive.debian.org` and `curl` is added, so that agents can be installed. The agent
  works in an empty `/workspace` without network access.
- Verifier: runs in a separate, fresh copy of the environment that receives only
  `/workspace/solution.py`. `tests/score.py` puts the prompt's preamble (its imports)
  in front of the answer and runs the original command line `python -m
  evoeval.evaluate` on the one item, with the same time limits and checks as the
  original. Reward is 1 if the item passes, else 0.
- `tests/vendor/`: the original `evoeval` package at commit `d5ca310` (only
  `data.py` changed, for the broken items in Notes & Caveats) and evalplus 0.2.0, both
  Apache-2.0; `tests/vendor/NOTICE.md` describes them.
- `solution/reference.py`: the original's reference (`prompt + "\n" +
  canonical_solution`), which the oracle copies to `/workspace/solution.py`.
- `tests/data/EvoEval_difficult.jsonl`: the item's record from the release, unchanged;
  `tests/config.json`: the benchmark and item id.

## Generated Task Structure

```
evoeval-autoadapter/
├── evoeval-autoadapter-difficult-<n>/
│   ├── task.toml                 # name, authors, limits, separate verifier, no agent network
│   ├── instruction.md            # the original prompt + where the answer goes
│   ├── environment/
│   │   └── Dockerfile            # the original's evaluation image
│   ├── solution/
│   │   ├── solve.sh              # copies the reference to /workspace/solution.py
│   │   └── reference.py          # prompt + canonical_solution
│   └── tests/
│       ├── test.sh               # runs score.py
│       ├── score.py              # scores /workspace/solution.py with the original evaluator
│       ├── config.json           # benchmark and item id
│       ├── data/EvoEval_difficult.jsonl   # the item's release record
│       └── vendor/               # the original evoeval and evalplus packages (see NOTICE.md)
```

Adapter code:

```
src/evoeval-autoadapter/
├── README.md
├── adapter_metadata.json
├── parity_experiment.json
├── pyproject.toml
├── uv.lock
├── run_evoeval-autoadapter.yaml
└── src/evoeval_autoadapter/
    ├── __init__.py
    ├── adapter.py
    ├── main.py
    └── task-template/
        ├── task.toml
        ├── instruction.md
        ├── environment/Dockerfile
        ├── solution/solve.sh
        └── tests/{test.sh, score.py, vendor/}
```

## Run Evaluation / Harness

### Running with Datasets Registry

```bash
# Oracle (reference solutions)
harbor run -d evo-eval/evoeval-autoadapter

# An agent and model
harbor run -d evo-eval/evoeval-autoadapter -a <agent_name> -m "<model_name>"
```

### Using Job Configurations

```bash
# From the repository root, after generating the tasks (see Usage)
harbor run -c src/evoeval-autoadapter/run_evoeval-autoadapter.yaml

# Or with the local dataset path
harbor run -p datasets/evoeval-autoadapter -a <agent_name> -m "<model_name>"

# Resume a job
harbor job resume -p jobs/<job-name>
```

The tasks build the original's image from Docker Hub; they run on Docker or on cloud
sandboxes (the parity runs used Daytona: `-e daytona`).

### Running Individual Trial

```bash
harbor trial start -p datasets/evoeval-autoadapter/evoeval-autoadapter-difficult-0
harbor trial start -p datasets/evoeval-autoadapter/evoeval-autoadapter-difficult-0 -a <agent_name> -m "<model_name>"
```

## Usage: Create Task Directories

```bash
cd src/evoeval-autoadapter
uv run evoeval-autoadapter --output-dir ../../datasets/evoeval-autoadapter
```

Flags:

- `--output-dir`: where tasks are written (default `datasets/evoeval-autoadapter` at
  the repository root).
- `--limit N`: only the first N tasks (by item number).
- `--overwrite`: replace existing task folders.
- `--task-ids`: only these tasks, e.g. `difficult-0` or
  `evoeval-autoadapter-difficult-0`.
- `--benchmark`: the EvoEval benchmark to convert; only `difficult` (default, 99 tasks).
- `--data-dir`: a folder with `EvoEval_difficult.jsonl.gz` instead of downloading the
  release; the file must have the release's md5.

## Comparison with Original Benchmark (Parity)

Both sides ran Claude Code 2.1.340 with the model `deepseek-v4.1-flash` (served as
`deepseek-v4-1-flash-261017`) on all 99 tasks, 3 runs per side. The original side is
the original runner in a fork of the benchmark
([MrLYG/evoeval, branch `harbor-parity-v2`](https://github.com/MrLYG/evoeval/tree/harbor-parity-v2),
based on commit `d5ca310`): Claude Code is one more decoder in `codegen/model.py` and
runs in a new empty folder for each item, confined to that folder with Linux Landlock
and with network only to the model endpoint; its answers go through
`tool/sanitize.py --whole-file` and the unchanged `evoeval.evaluate`, which runs in a
1-CPU Daytona sandbox with the original's image, the hardware of the Harbor verifier
(the evaluator's time limits depend on CPU speed). The original only calls a model
once per item, so a standard agent was added to it; Claude Code runs as its own
command line on both sides with the same version, options and prompt.

| Agent | Model | Metric | Number of Runs | Dataset Size | Original Benchmark Performance | Harbor Adapter Performance |
|-------|-------|--------|----------------|--------------|--------------------------------|----------------------------|
| claude-code@2.1.340 | deepseek-v4-1-flash-261017 | pass@1 | 3 | 99 (100%) | 68.69 ± 0.58 | 68.35 ± 0.67 |

The run ranges overlap (original 67.68–69.70, Harbor 67.68–69.70); scores are
mean ± sample SEM over the runs. The oracle passes all 99 tasks.

Reproduce the original side (fork README, "Harbor parity"):

```bash
git clone -b harbor-parity-v2 https://github.com/MrLYG/evoeval && cd evoeval
uv venv --python 3.9.17 .venv-parity
uv pip install --python .venv-parity/bin/python -r tool/harbor_parity_requirements.txt
curl -fsSL https://downloads.claude.ai/claude-code-releases/bootstrap.sh | bash -s -- 2.1.340
export OPENAI_API_KEY=<gateway key> OPENAI_BASE_URL=<gateway>/v1
export HARBOR_PARITY_CLAUDE_BIN=$HOME/.local/bin/claude
export HARBOR_PARITY_AGENT_PATH=<python3.9.17>/bin:/usr/local/bin:/usr/bin:/bin
export HARBOR_PARITY_AGENT_READ=<folders of that python>
export HARBOR_PARITY_DAYTONA_PYTHON=<python with daytona[v0-sdk]==2.10.0>   # and DAYTONA_API_KEY
for i in 1 2 3; do
  .venv-parity/bin/python tool/harbor_parity.py --dataset EvoEval_difficult \
    --model deepseek-v4.1-flash --run-dir runs/run$i --workers 25 --evaluate-on daytona
done   # pass@1 of a run: runs/run$i/summary.json
```

Reproduce the Harbor side:

```bash
cd src/evoeval-autoadapter && uv run evoeval-autoadapter --output-dir ../../datasets/evoeval-autoadapter && cd ../..
export ANTHROPIC_BASE_URL=<gateway root (Anthropic messages API)> OPENAI_API_KEY=<gateway key>
for i in 1 2 3; do
  harbor run -p datasets/evoeval-autoadapter -a claude-code -m deepseek-v4.1-flash \
    --api-key-name OPENAI_API_KEY --ak version=2.1.340 -e daytona -n 25
done   # pass@1 of a run: mean reward x 100
```

Links: [original benchmark](https://github.com/evo-eval/evoeval) ·
[original-side fork](https://github.com/MrLYG/evoeval/tree/harbor-parity-v2) ·
[adapter pull request](https://github.com/harbor-index/adapter-automation/pull/38) ·
[dataset pull request](https://github.com/harbor-framework/harbor-datasets/pull/354) ·
[parity results](https://huggingface.co/datasets/kendx/parity-experiments/discussions/9)

## Notes & Caveats

**Reward.** The reward of a task is the original's verdict for the item: 1 if the
solution passes every test input, else 0. The reported number, pass@1, is the mean
reward × 100 (the original's `estimate_pass_at_k` with one sample per item is the
same pass rate).

**Differences from the original.** Both parity sides use the same changes.

1. *Answer format.* The original asks a chat model to complete the code and then
   (`tool/sanitize.py`) keeps only the target function from the reply, with the
   prompt's preamble (its imports) in front. Here the agent writes `solution.py`; the
   verifier scores the prompt's preamble followed by the whole file. Leaving out the
   cutting step keeps the agent's own imports, helper functions and constants, which
   the original's step would drop (a correct answer that uses them would fail). It
   changes the verdict only for such answers. Code at module level in `solution.py`
   (for example a failing `assert`) now runs when the evaluator loads the file.
2. *Instruction.* The original prompt for API chat models, plus the line ``Save the
   completed code in the file `solution.py` in the current directory.`` The original's
   system message ("You are a helpful assistant.") belongs to the chat-model call that
   the agent replaces.
3. *Solver.* The original makes one greedy model call per item (512 new tokens). Here
   an agent works in a sandbox with Python 3.9 and the image's packages, without
   internet, for at most 900 s (`[agent] timeout_sec`; the original has no such
   limit). `[agent] network_mode = "no-network"` keeps only the model endpoint
   reachable; give the agent a key that serves only the model under test.
4. *Broken items* (original issue
   [#2](https://github.com/evo-eval/evoeval/issues/2), confirmed by the authors):
   - `EvoEval/32` (fixed): the docstring says "If poly(start) and poly(end) have
     opposite signs, return a zero point (round to two decimal places)", but for 3
     test inputs the reference returned `None`, because its bisection ended with a
     residual above 1e-6. The reference now returns the zero that its bisection found
     (1.26, -1.0, 1.0 for these inputs); the item's own check accepts any zero in the
     interval within 2e-2. The other 20 test inputs do not change.
   - `EvoEval/73` (excluded): the reference is not minimal; the docstring's own first
     example (`== 5`) is wrong (4 changes suffice).
   - `EvoEval/23` (fixed): the reference ignores only spaces when
     `ignore_whitespace=True`; the docstring says white space and the authors agreed
     that all whitespace counts. The reference now ignores all whitespace; one test
     changes (`'\t\n', True, False`: 2 → 0).
   - `EvoEval/1`, `3`, `14`, `22`: the issue reports unclear wording or a disputed
     convention (for example `isinstance(True, int)`), not a wrong reference. They are
     kept unchanged.
5. *Agent environment.* The original's evaluation image without `/evoeval` and the
   `evoeval`/`evalplus` packages; the verifier uses its own copy of them
   (`tests/vendor`) with the same Python and numpy. Scoring is unchanged.

**Oracle.** The reference passes all 99 tasks. `nop` (no answer) gets 0 on all 99, as
in the original.

**Scorer weaknesses of the original (kept).** The adapter keeps the original's pass
rule, including these weaknesses; both parity sides give the same verdicts:

- The answer runs in the evaluator's own child process (with a 4 GB address-space
  limit and `open`, `os.system` and `subprocess` disabled), next to the expected
  outputs. An answer that reads them from the caller's frame
  (`sys._getframe(1).f_locals["expected"]`) passes every task; it could also read the
  item's record in `/tests/data` or change the evaluator's result file. (Reward files
  that the answer's code writes are removed: `tests/score.py` writes the reward
  only after the evaluator and everything it started have ended.)
- Outputs are compared exactly (floats with tolerance 1e-6), but an empty list counts
  as a float list and `np.allclose(x, [])` is true: returning `[]` passes every test
  of a task whose expected outputs are floats (for example `EvoEval/4`).
- `EvoEval/10` has a special check: any case-insensitive palindrome of the expected
  length that starts with the input passes.
- The time limit of a test input is max(1 s, 4 × the reference's time on the same
  machine), so verdicts near 1 s depend on the CPU. `EvoEval/23` has a
  10-million-character input that the reference handles in milliseconds: a plain
  Python loop over the string passes in a 1-CPU Daytona sandbox and can fail on a
  slower machine.

**Parity setup.** On the original side the agent runs on a machine, not in a
container: Landlock keeps it in its own folder, its network reaches only the model
endpoint, and its working directory has a longer path. Agents there ran more
look-around commands (`ls`, `find`) than in the sandbox; the scores agree.

**What the agent can read.** An empty `/workspace`, Python 3.9.17 with the image's
packages, and no network. The benchmark's source tree, the evaluator, the tests and
the reference reach only the verifier environment.

**Resources.** 1 CPU, 8 GB memory (the evaluator's own 4 GB limit for the answer
applies first), 10 GB disk; verifier timeout 300 s (one item takes a few seconds).
These values are not stated by the original; they were chosen for this adapter. Time
limits of each test input are the original's: max(1 s, 4 × the reference's time on
the same machine).

## Installation / Prerequisites

- Harbor (`uv tool install harbor`), tested with harbor 0.28.0.
- Docker, or a cloud sandbox provider supported by Harbor (the parity runs used
  Daytona).
- Python ≥ 3.11 and uv for the adapter:
  ```bash
  cd src/evoeval-autoadapter
  uv sync
  ```
- The model key of the agent. No other key is needed: the verifier calls no model.

## Troubleshooting

- *`EnvironmentStartTimeoutError`* on a cloud sandbox: a sandbox did not start; resume
  the job with `harbor job resume -p jobs/<job-name> -f EnvironmentStartTimeoutError`.
- *apt errors while installing an agent*: the image is Debian buster, whose packages
  moved to `archive.debian.org`; the Dockerfile already points apt there.
- *A trial ends with an error instead of reward 0*: the evaluator itself failed (see
  `verifier/test-stdout.txt`); an answer that is missing, empty or wrong gives reward
  0, not an error. An answer whose code kills the evaluator's processes makes the
  original evaluator hang until the verifier timeout (`VerifierTimeoutError`).

## Citation

```bibtex
@article{evoeval,
  author    = {Xia, Chunqiu Steven and Deng, Yinlin and Zhang, Lingming},
  title     = {Top Leaderboard Ranking = Top Coding Proficiency, Always? EvoEval: Evolving Coding Benchmarks via LLM},
  year      = {2024},
  journal   = {arXiv preprint},
}
```

## Authors & Contributions

This adapter is developed and maintained by Yuangang Li (liyuangang66@gmail.com).
The benchmark is by Chunqiu Steven Xia, Yinlin Deng and Lingming Zhang.

**Issues and Contributions:** open issues and pull requests in the adapters repository.

## Acknowledgement

> API inference compute for running parity tests is generously supported by [2077AI](https://www.2077ai.com/) (https://www.2077ai.com/).
