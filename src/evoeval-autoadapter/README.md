# EvoEval (Difficult) → Harbor Adapter

## Overview

This adapter turns the **Difficult** subset of [EvoEval](https://github.com/evo-eval/evoeval) into Harbor tasks. Each task asks the agent to complete one Python function from its signature and docstring. The answer is scored by EvoEval's own evaluator, which runs differential tests against the reference solution.

- **Size: 98 tasks.** The original `EvoEval_difficult` file (data release v0.1.0, the version that `evoeval` 0.1.0 downloads) holds 100 items, `EvoEval/0` to `EvoEval/99`. Two items are excluded because their reference solution is wrong: `EvoEval/32` and `EvoEval/73` (see Notes & Caveats). One item, `EvoEval/23`, has its reference fixed as the authors confirm.
- **Other subsets are not included.** EvoEval has six other subsets: Creative, Subtle, Combine and Tool_Use with 100 items each, and Verbose and Concise with 164 each. They use the same format and evaluator, but this adapter generates only Difficult, the subset whose parity it validated.
- **Instruction.** The instruction is the original prompt of EvoEval's runner for chat models, word for word, plus one line that says where to write the answer.
- **Answer handling.** It follows the original, with one converted step: the answer is a file, not a chat reply (see Notes & Caveats).
- **Reward.** A task's reward is 1 if the original evaluator gives the answer `pass`, and 0 otherwise. The mean reward is EvoEval's pass@1 on these tasks.

## What is EvoEval?

EvoEval ([paper](https://arxiv.org/abs/2403.19114), [website](https://evo-eval.github.io), [code](https://github.com/evo-eval/evoeval)) is a program-synthesis benchmark suite made by evolving HumanEval problems with an LLM into new problems of a given kind. Problems in **Difficult** add constraints and reasoning steps to the original problem. The paper evaluates 51 LLMs with greedy decoding and reports **pass@1** per subset, where a solution passes only if it matches the reference output on every test input. Outputs are compared exactly, floats within an absolute tolerance of 1e-6, and some problems use custom oracles. Each test input has a time limit of max(1 s, 4 × the reference solution's time).

## Adapter Features

- **Pinned data.** The adapter downloads `EvoEval_difficult.jsonl.gz` from the original release (`evo-eval/evoeval_release`, tag `v0.1.0`) and checks its SHA-256. Task names are stable: `evo-eval/evoeval-autoadapter__difficult-<n>`, where `<n>` is the original item number.
- **Original prompt.** `instruction.md` is `OpenAIChatDecoder.generation_template` from `codegen/model.py` with `prompt.strip()`, which is the user message the original sends to API chat models. One line is added: "Write your completed code to `/workspace/solution.py`."
- **Original scorer, unchanged.** `tests/test.sh` installs the original scorer at pinned versions in the verifier container (`tests/scorer-requirements.txt`: `evoeval==0.1.0`, the same code as commit `d5ca310`; `evalplus==0.2.0`; `numpy==1.26.4`; and the other dependencies at their versions of March 2024). It then runs `python -m evoeval.evaluate --dataset EvoEval_difficult --samples <dir>` with its default flags, on a one-item dataset file (`tests/data/EvoEval_difficult.jsonl`) and a one-sample folder. The reward is read from `base_status`. Python is 3.9, as in the original's Dockerfile.
- **Plain agent image, separate verifier container.** The agent works in `python:3.9-slim-bookworm` (pinned digest) with nothing added, because the original solver got only the prompt. As in the original, the answer is scored in a fresh environment that receives only the answer file: `[verifier] environment_mode = "separate"` and `artifacts = ["/workspace/solution.py"]`. The agent never sees `tests/`, the scorer packages, or the reference, which is only in `tests/` and `solution/`.
- **No internet for the agent** (`[agent] network_mode = "no-network"`; Harbor keeps the model endpoint reachable), as the original model had none.
- `tests/score.py`: the converted sanitize step plus the call of the original evaluator.
- `tests/scorer-requirements.txt`: the pinned packages of the original scorer, installed by `test.sh`.
- `tests/data/EvoEval_difficult.jsonl`: the item, read by the original evaluator through `EVOEVAL_OVERRIDE_PATH`.
- `tests/config.json`: dataset name, item ID, entry point and answer path.
- **Oracle.** `solution/solve.sh` writes `prompt + "\n" + canonical_solution`, the same program the original evaluator runs to compute the expected outputs.

## Generated Task Structure

```
datasets/evoeval-autoadapter/
├── evoeval-autoadapter__difficult-0/
│   ├── task.toml                 # name, authors, limits, separate verifier, no-network agent
│   ├── instruction.md            # original prompt + answer path
│   ├── environment/
│   │   └── Dockerfile            # python:3.9-slim-bookworm (pinned digest), nothing added
│   ├── solution/
│   │   └── solve.sh              # writes the reference program to /workspace/solution.py
│   └── tests/
│       ├── test.sh               # installs the scorer, runs score.py, writes /logs/verifier/reward.txt
│       ├── score.py              # converted sanitize step + original evaluator
│       ├── scorer-requirements.txt
│       ├── config.json
│       └── data/EvoEval_difficult.jsonl
└── ...
```

Adapter code layout:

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
    ├── adapter.py                # download, exclusions/fix, task generation
    ├── main.py                   # CLI
    └── task-template/            # task.toml, instruction.md, environment/, solution/, tests/
```

## Run Evaluation / Harness

The registry holds all 98 tasks as dataset `evo-eval/evoeval-autoadapter`:

```bash
# Oracle (reference solutions)
harbor run -d evo-eval/evoeval-autoadapter -a oracle

# An agent and model
harbor run -d evo-eval/evoeval-autoadapter -a codex -m <model> -e daytona
```

From a locally generated dataset (see the next section):

```bash
# Reference config: oracle by default, other agents commented out
harbor run -c src/evoeval-autoadapter/run_evoeval-autoadapter.yaml

# Or with a path
harbor run -p datasets/evoeval-autoadapter -a codex -m <model> -e daytona

# A single task
harbor trial start -p datasets/evoeval-autoadapter/evoeval-autoadapter__difficult-0 -a oracle
```

Each trial uses two containers one after the other: the agent's container, then a fresh verifier container from the same image. Both need 2 CPUs and 4 GB of memory. The verifier container needs internet access to PyPI to install the scorer.

## Usage: Create Task Directories

```bash
cd src/evoeval-autoadapter
uv sync
uv run evoeval-autoadapter --output-dir ../../datasets/evoeval-autoadapter
```

Flags:

- `--output-dir`: where tasks are written. Default: `datasets/evoeval-autoadapter` at the repository root.
- `--limit N`: only the first N tasks, in item order. Default: all 98.
- `--overwrite`: replace existing task directories.
- `--task-ids ...`: only these items. Accepts `EvoEval/5`, `5`, or `evoeval-autoadapter__difficult-5`. Excluded items (32, 73) are never generated.

Parity ran on all 98 tasks, so there is no separate parity split.

## Comparison with Original Benchmark (Parity)

Parity uses the same agent and model on both sides: `codex@0.172.0` with `deepseek-v4.1-flash` (served as `deepseek-v4-1-flash-261017`) through an OpenAI-compatible gateway. Codex runs with its defaults, an 1800 s agent timeout, the plain Python 3.9 agent image, and no internet except the model endpoint. The original's published results come from one chat-model call per item, so it has no agent of its own. The fork therefore puts a standard Harbor agent in place of the model call. The original side is the fork [`MrLYG/evoeval`, branch `harbor-parity-v2`](https://github.com/MrLYG/evoeval/tree/harbor-parity-v2); the parity runs used commit `dcffced`. For each item, the fork renders the original `OpenAIChatDecoder` prompt and adds the same answer-file line. It runs codex in the same image through Harbor with verification disabled, applies the sanitize step converted for answer files, and scores with the unchanged `evoeval/evaluate.py`. On the Harbor side, the generated tasks run, and the separate verifier installs and runs the same evaluator. Both sides ran 3 times on all 98 tasks, at the same time, on Daytona with Harbor 0.28.0.

| Agent | Model | Metric | Runs | Dataset Size | Original (mean ± SEM) | Harbor (mean ± SEM) |
|-------|-------|--------|------|--------------|-----------------------|---------------------|
| codex@0.172.0 | deepseek-v4-1-flash-261017 | pass@1 (%) | 3 | 98 (100%) | 67.69 ± 0.90 | 67.35 ± 0.59 |

Per-run pass@1: original 67.35, 69.39, 66.33; Harbor 67.35, 68.37, 66.33. The run ranges overlap, so the two sides match. The oracle passes all 98 tasks (98/98, reward 1.0), and `nop` gets 0/98.

Additional results:

- The published GPT-4 outputs (release v0.1.0, `gpt-4_temp_0.0`) pass 51 of the 98 tasks with the Harbor verifier and 51 with the original evaluator, with the same verdict on every task. On all 100 items, the original evaluator gives 52/100, as on the leaderboard.

Original side (fork at the parity commit; Python 3.9; `uv`; `OPENAI_API_KEY`/`OPENAI_BASE_URL` for the model; `DAYTONA_API_KEY`):

```bash
git clone https://github.com/MrLYG/evoeval.git && cd evoeval && git checkout dcffced
python3.9 -m venv .venv && . .venv/bin/activate && pip install -r harbor_parity/requirements.txt
for r in run1 run2 run3; do PYTHON=python harbor_parity/run_parity.sh parity-out "$r"; done
# run_parity.sh uses: uvx --python 3.12 --from "harbor[daytona,adapter]==0.28.0" harbor
# each run prints: EvoEval_difficult: <passed>/98 pass@1 = <score>
```

Harbor side (from the repository root, after generating the dataset):

```bash
for r in 1 2 3; do
  uvx --python 3.12 --from "harbor[daytona,adapter]==0.28.0" harbor run \
    -p datasets/evoeval-autoadapter -a codex -m deepseek-v4.1-flash --ak version=0.172.0 \
    -e daytona -n 30 -y --job-name evoeval-parity-run$r
done
# pass@1 of a run = mean reward x 100
```

Links:

- Original benchmark: https://github.com/evo-eval/evoeval (data: https://github.com/evo-eval/evoeval_release/releases/tag/v0.1.0)
- Original-side fork: https://github.com/MrLYG/evoeval/tree/harbor-parity-v2
- Adapter pull request: https://github.com/harbor-index/adapter-automation/pull/31
- Dataset pull request: https://github.com/harbor-framework/harbor-datasets/pull/344
- Parity results: https://huggingface.co/datasets/kendx/parity-experiments/discussions/6

## Notes & Caveats

**Differences from the original.** Both parity sides use the same changes.

1. **The solver is an agent, and the answer is a file.** The original sends one chat request per item: the system message "You are a helpful assistant.", greedy decoding, and at most prompt tokens + 512 output tokens. Then it scores the reply. Here an agent gets the same user message plus one line that names the answer file `/workspace/solution.py`. The agent works in a plain Python 3.9 sandbox with no internet, under its own system prompt, temperature and token settings, with a 1800 s time limit; the original has no time limit. These are format differences and do not change how an answer is judged.
2. **The reply step is converted for files.** The original `tool/sanitize.py` cuts the target function out of the chat reply and puts the prompt's text before `def <entry_point>(` in front of it. That text is the prompt's imports and, for some items, the helper functions the prompt provides. For a file answer, only the second part still applies. The prompt's text goes in front of the whole file, after any leading `from __future__` imports. Nothing is cut, so the agent's own imports, helper functions and constants stay. Without this change a correct agent file that defines a helper would fail, as the verdict check showed. The scorer and its pass rule are unchanged.
3. **Scoring environment.** The answer is scored in a fresh container from the task image (Python 3.9), into which `test.sh` installs the pinned packages of the evoeval 0.1.0 release. The time limit per test input stays relative to the reference's time, which is measured in the same container.

**Parity details.** All non-passing parity trials were wrong answers, no answers, or the agent time limit; neither side had a scoring error. A no answer means codex wrote no file because the model stopped at its output-token limit. Per run (1/2/3), Harbor had 31/31/32 wrong answers, 1/0/1 no answers and no time limits. The original side had 31/28/32 wrong answers, 1/1/1 no answers and 0/1/0 time limits. The no answers and the time limit fell on `EvoEval/56` and `EvoEval/76`. The parity runs cost about 2 USD in model calls.

**Limits and resources.** The original and its paper state no agent time limit, CPU or memory. The 1800 s agent timeout, the 600 s verifier timeout and 2 CPUs / 4 GB per container are this adapter's choice. The original scorer's own limits stay as they are: max(1 s, 4 × reference time) per test input, min(60 s, sum of the per-input limits) + 1 s per answer, and 4 GB of address space.

**Broken items in the original** ([issue #2](https://github.com/evo-eval/evoeval/issues/2), checked against the data):

- `EvoEval/73` is excluded. The reference returns 5 changes for `[1,2,3,5,4,7,9,6], 14`, but 4 changes are enough (`[1,9,7,4,4,7,9,1]`). The authors confirm the reference is wrong, and the docstring example repeats the wrong value.
- `EvoEval/32` is excluded. For 3 of its 23 inputs the polynomial changes sign over the interval, so the docstring asks for a zero point, but the reference returns `None` and the special oracle then requires `None`. The authors confirm the reference is wrong.
- `EvoEval/23` is fixed. The docstring says `ignore_whitespace` excludes white space, but the reference removed only `' '`. The authors agree that all whitespace should count, so the reference now removes every whitespace character. Only 1 of 65 test inputs changes: `'\t\n', True, False` now expects 0 instead of 2.
- `EvoEval/1`, `/3`, `/14` and `/22` are kept. The issue calls their wording ambiguous, but the authors point to text or conventions that support the reference. For example, in `/22` booleans count as integers, following HumanEval's `isinstance(value, int)`.

**Weaknesses of the original scorer, kept as they are.** The adapter does not change the original's pass rule. Each weakness below gives the same verdict on both parity sides; the verdict check scored an answer that shows each one.

- The scorer runs the answer inside its own subprocess, protected only by EvoEval's `reliability_guard`, which is not a sandbox. An answer can replace the scorer's comparison function at import time; a wrong function that does this passed (`EvoEval/0`).
- During scoring the answer can read files on the scoring machine, including the item file with the reference. The original reads the item from its cache file, and the adapter from `EVOEVAL_OVERRIDE_PATH`. An answer that loads and runs the reference this way passed (`EvoEval/0`). The agent itself never sees this file; only the code it leaves behind can read it at scoring time.
- The comparison treats an empty list as a list of floats, and `numpy.allclose(x, [])` is true. So `[]` passes wherever a float is expected (`EvoEval/4`).
- Verdicts depend on time limits measured on the scoring machine, so solutions very close to the limit can flip between runs.

**Keys.** The agent's model key is available inside the agent sandbox (Harbor's installed agents work this way). Give the agent a key that serves only the model under test.

## Installation / Prerequisites

- Harbor (`uv tool install harbor`); the experiments used Harbor 0.28.0.
- To generate tasks: Python ≥ 3.11 with `uv`, and internet access to download the data release from GitHub.
- To run tasks: Docker, or a cloud sandbox such as Daytona (`DAYTONA_API_KEY`). The task image is `python:3.9-slim-bookworm`; the verifier installs the scorer from PyPI, so it needs internet access.
- The model key for your agent (e.g. `OPENAI_API_KEY` and `OPENAI_BASE_URL` for codex). The verifier needs no keys and calls no model.

## Troubleshooting

- **Trial error with no reward.** `tests/test.sh` exits non-zero if the scorer cannot be installed (no access to PyPI) or fails. Re-run the trial; check `verifier/pip-install.log` and `verifier/evaluate.log` in the trial folder.
- **`No answer file at /workspace/solution.py`.** The agent did not write the answer file, so the reward is 0, as for an empty reply in the original.
- **Timeouts.** The verifier spends about 20-40 s installing the scorer and waits up to 20 s after scoring, because of the original evaluator's progress-checker thread; this is normal. The per-input limits are max(1 s, 4 × reference time).
- **Inspecting a result.** `verifier/scored_solution.py` holds the exact program that was scored, and `verifier/eval_results.json` holds the original evaluator's output.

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
EvoEval is by Chunqiu Steven Xia, Yinlin Deng and Lingming Zhang (University of Illinois Urbana-Champaign).

**Issues and Contributions:**
- Submit issues and pull requests to the adapters repository.

## Acknowledgement

> API inference compute for running parity tests is generously supported by [2077AI](https://www.2077ai.com/) (https://www.2077ai.com/).
