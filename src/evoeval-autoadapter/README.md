## EvoEval → Harbor Adapter

## Overview

This adapter converts **EvoEval_difficult**, one of the seven benchmarks of EvoEval, into Harbor tasks. Each task asks the agent to complete one Python function from its signature and docstring. The answer is scored by the original EvoEval evaluator (differential testing against the reference solution's outputs on the benchmark's test inputs).

- **Size:** 99 tasks. EvoEval_difficult has 100 items (`EvoEval/0` … `EvoEval/99`, counted from the data file `EvoEval_difficult.jsonl.gz` of data release v0.1.0, the same 100 as in the paper). `EvoEval/73` is excluded because its reference solution and its docstring example are wrong (see Notes & Caveats). The other six EvoEval benchmarks (Creative, Subtle, Combine, Tool_Use, Verbose, Concise) are not part of this adapter.
- **Language / domain:** Python function synthesis; each problem is a harder version of a HumanEval problem.
- **Metric:** pass@1 (one answer per task; the reward of a task is 1 if the answer passes all test inputs, else 0; the mean reward is pass@1).
- **License:** Apache-2.0 (code and data of the original).
- **Instruction:** the message that the original sends to API chat models, word for word, plus one line that says where the answer goes. The answer is a file, `/workspace/solution.py`, instead of a chat reply.
- **Answer handling:** the original's steps, with the step that cuts code out of a chat reply converted for a whole file; the comparison, tolerances, special-case checks and time limits are unchanged.
- **Changes from the original** (each one is explained in Notes & Caveats): the answer is a file written by an agent in a sandbox without internet; the reply-sanitizing step keeps the whole file; the evaluator runs the answer in an isolated process (a hardening of the original's sandbox); `EvoEval/23` and `EvoEval/32` have corrected references; `EvoEval/73` is excluded.

## What is EvoEval?

EvoEval ([paper](https://arxiv.org/abs/2403.19114), [code](https://github.com/evo-eval/evoeval), [leaderboard](https://evo-eval.github.io/leaderboard.html)) is a set of coding benchmarks made by evolving HumanEval problems with GPT-4 and checking them by hand: 828 problems in five semantic-altering benchmarks (Difficult, Creative, Subtle, Combine, Tool_Use) and two semantic-preserving ones (Verbose, Concise). It measures whether code models that rank high on HumanEval keep their rank on new, related problems. **Difficult** makes each problem harder by adding constraints and requirements, replacing common requirements with less common ones, or adding reasoning steps.

The original evaluates each model with greedy decoding (one sample per problem) and reports pass@1 per benchmark. A sample passes when, for every test input, its output equals the reference solution's output (exact match; floats within 1e-6; dedicated checks for problems with several correct outputs), within a time limit of max(1 s, 4 × the reference's time) per input.

## Adapter Features

- **Pinned source data:** the generator downloads `EvoEval_difficult.jsonl.gz` from the original's data release v0.1.0 and checks its SHA-256; task names are stable (`evo-eval/evoeval-autoadapter__difficult-<n>` for item `EvoEval/<n>`).
- **Original prompt:** `instruction.md` is the original's chat prompt for API models (`Please complete the following code snippet.` + the problem in a code block) plus the line `Write the completed code to /workspace/solution.py.`
- **Agent sandbox:** `python:3.9-slim-bookworm` (pinned digest; Python 3.9 as in the original's evaluation image), empty `/workspace`, no internet during the agent run (`[agent] network_mode = "no-network"`; Harbor keeps the model endpoint reachable).
- **Separate verifier container:** the verifier runs in its own container built from the original's evaluation image `evoeval/evoeval` (pinned digest). Only `/workspace/solution.py` is handed over (`artifacts` in `task.toml`). The reference solution and test inputs never enter the agent's sandbox.
- **Original evaluator:** `tests/run_eval.py` runs the original `evoeval/evaluate.py` on the answer, with a data file that holds only the task's item; the reward is 1 if the original reports `pass`, else 0.
- **Oracle:** `solution/solve.sh` writes the original's reference program (prompt + canonical solution).
- Files that the standard layout does not have:
  - `tests/Dockerfile` builds the verifier container from the original's evaluation image.
  - `tests/run_eval.py` reads the answer, sanitizes it, runs the evaluator and writes the reward.
  - `tests/item.json` holds the task's item (prompt, reference solution, test inputs), seen only by the verifier.
  - `tests/evoeval_parity/` holds the original's `evoeval` package from the parity fork, with the hardened `untrusted_check` (see Notes & Caveats).
  - `solution/solution.py` is the reference program that the oracle writes.
  - `src/evoeval_autoadapter/fixes.py` (adapter code) holds the corrected references and the excluded item.
  - `src/evoeval_autoadapter/codex_sandboxed.py` (adapter code) is the agent class of the parity runs: Harbor's codex agent with codex's own sandbox for the agent's shell commands (Notes & Caveats, item 8).

## Generated Task Structure

```
datasets/evoeval-autoadapter/
├── difficult-0/
│   ├── task.toml                 # name evo-eval/evoeval-autoadapter__difficult-0; agent and verifier settings
│   ├── instruction.md            # original chat prompt + answer path
│   ├── environment/
│   │   └── Dockerfile            # agent sandbox (python:3.9-slim-bookworm)
│   ├── solution/
│   │   ├── solve.sh              # oracle: copies solution.py to /workspace
│   │   └── solution.py           # reference program
│   └── tests/
│       ├── Dockerfile            # verifier container (original evaluation image)
│       ├── test.sh               # runs run_eval.py
│       ├── run_eval.py           # sanitize + original evaluator + reward
│       ├── item.json             # the item (verifier only)
│       └── evoeval_parity/       # original evaluator package (parity fork)
├── difficult-1/
└── ...                           # 99 tasks (difficult-73 does not exist)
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
    ├── adapter.py                # download, render, write tasks
    ├── fixes.py                  # corrected references and exclusion
    ├── codex_sandboxed.py        # parity agent class (codex with its own sandbox)
    ├── main.py                   # CLI
    └── task-template/
        ├── task.toml
        ├── instruction.md
        ├── environment/Dockerfile
        ├── solution/solve.sh
        └── tests/{Dockerfile, test.sh, run_eval.py, evoeval_parity/}
```

## Run Evaluation / Harness

Each trial uses two containers (the agent's sandbox, then the verifier container), so use an environment that can build images: Daytona (`-e daytona`) or Docker (`-e docker`).

### Running with Datasets Registry

```bash
# Oracle (reference solutions)
harbor run -d evo-eval/evoeval-autoadapter -a oracle -e daytona

# An agent and a model
harbor run -d evo-eval/evoeval-autoadapter -a <agent> -m "<model>" -e daytona
```

The registry holds all 99 tasks.

### Using Job Configurations

```bash
# From the repository root, after generating the tasks (see Usage)
harbor run -c src/evoeval-autoadapter/run_evoeval-autoadapter.yaml
harbor run -c src/evoeval-autoadapter/run_evoeval-autoadapter.yaml -a <agent> -m "<model>"

# Or with the local dataset path
harbor run -p datasets/evoeval-autoadapter -a <agent> -m "<model>" -e daytona

# Resume a job
harbor job resume -p jobs/<job-name>
```

### Running Individual Trial

```bash
harbor trial start -p datasets/evoeval-autoadapter/difficult-0 -a oracle -e daytona
harbor trial start -p datasets/evoeval-autoadapter/difficult-0 -a <agent> -m "<model>" -e daytona
```

## Usage: Create Task Directories

```bash
cd src/evoeval-autoadapter
uv sync
uv run evoeval-autoadapter --output-dir ../../datasets/evoeval-autoadapter
```

Options:

- `--output-dir` — where the tasks go (default: `datasets/evoeval-autoadapter` at the repository root).
- `--limit N` — only the first N tasks (by item number). Default: all 99.
- `--overwrite` — replace existing task folders.
- `--task-ids` — only these tasks, as folder names (`difficult-12`) or original IDs (`EvoEval/12`).
- `--cache-dir` — where the downloaded data file is kept (default: `~/.cache/evoeval-autoadapter`).

The parity runs used all 99 tasks, so there is no separate parity split.

## Comparison with Original Benchmark (Parity)

Both sides run the same agent, codex 0.172.0, with the model `deepseek-v4.1-flash` (served as the dated model `deepseek-v4-1-flash-261017`), on all 99 tasks, 3 runs per side, at the same time on Daytona with Harbor 0.27.0. The original only sends one chat message per problem, so a standard agent takes the place of that call on both sides. On the original side, a fork of EvoEval ([MrLYG/evoeval, branch `harbor-parity-v2`](https://github.com/MrLYG/evoeval/tree/harbor-parity-v2)) loads the items with the original loader, renders the original chat prompt with the same answer-path line, runs codex in the same image with no internet, and scores the answer files with the original `tool/sanitize.py --whole-file` and `evoeval/evaluate.py` on the host. On the Harbor side, the tasks of this adapter are scored in the separate verifier container. Codex is started through `CodexSandboxed` (`src/evoeval_autoadapter/codex_sandboxed.py`, the same file in the fork) on both sides: Harbor's codex agent, with codex's own sandbox for the agent's shell commands instead of `--dangerously-bypass-approvals-and-sandbox` (see Notes & Caveats, item 8).

| Agent | Model | Metric | Number of Runs | Dataset Size | Original Benchmark Performance | Harbor Adapter Performance |
|-------|-------|--------|----------------|--------------|--------------------------------|----------------------------|
| codex@0.172.0 | deepseek-v4-1-flash-261017 | pass@1 (%) | 3 | 99 (100% of the adapted tasks) | 67.34 ± 0.89 | 67.68 ± 0.58 |

Runs (pass@1 %): original 67.68, 68.69, 65.66; Harbor 66.67, 67.68, 68.69 (mean ± sample SEM above). The run ranges overlap, so the two sides match. The oracle passes all 99 tasks (mean reward 1.000).

Reproduce the original side (Python 3.9, Harbor 0.27.0, `DAYTONA_API_KEY`, `OPENAI_API_KEY`, `OPENAI_BASE_URL`):

```bash
git clone -b harbor-parity-v2 https://github.com/MrLYG/evoeval.git && cd evoeval
uv venv --python 3.9 .venv && source .venv/bin/activate
uv pip install -r harbor_parity/requirements.txt
python harbor_parity/prepare_data.py --out harbor_parity/data
harbor_parity/run_parity.sh run1 25        # and run2, run3
cat harbor_parity/runs/run1/score/result.json
```

Reproduce the Harbor side (from the adapters repository root, after generating the tasks):

```bash
PYTHONPATH=src/evoeval-autoadapter/src harbor run -p datasets/evoeval-autoadapter \
  -a evoeval_autoadapter.codex_sandboxed:CodexSandboxed -m deepseek-v4.1-flash \
  --ak version=0.172.0 \
  --ak 'config={"shell_environment_policy": {"inherit": "all", "ignore_default_excludes": false, "exclude": ["OPENAI_*", "*KEY*", "*TOKEN*", "*SECRET*"]}}' \
  -e daytona --agent-setup-timeout-multiplier 3 -n 25
```

Links: original benchmark [evo-eval/evoeval](https://github.com/evo-eval/evoeval); fork [MrLYG/evoeval@harbor-parity-v2](https://github.com/MrLYG/evoeval/tree/harbor-parity-v2); adapter pull request [harbor-index/adapter-automation#26](https://github.com/harbor-index/adapter-automation/pull/26); dataset pull request [harbor-framework/harbor-datasets#337](https://github.com/harbor-framework/harbor-datasets/pull/337); parity results [kendx/parity-experiments#4](https://huggingface.co/datasets/kendx/parity-experiments/discussions/4) (folder `adapters/evoeval-autoadapter/`).

## Notes & Caveats

**Differences from the original.** Both parity sides use the same changes.

1. **Agent instead of one model call.** The original sends one chat message per problem (system message `You are a helpful assistant.`, temperature 0, at most the prompt length + 512 new tokens) and scores the reply. Here an agent works in a sandbox and writes a file. The user message is kept word for word; one line is added for the answer path. The chat call's default system message, temperature and token limit belong to the model call that the agent replaces, so the agent uses its own settings.
2. **No internet.** The original's model had no tools and no internet; the agent's sandbox has no internet either (only the model endpoint). The sandbox has Python 3.9 so the agent can run its code.
3. **Answer as a whole file.** The original's `tool/sanitize.py` cuts the target function out of the chat reply and puts the prompt's own prefix (imports and given helper functions) in front of it; everything else in the reply is dropped. For a file written by an agent, cutting would drop the answer's own imports and helper functions, so correct answers would fail. The verifier keeps the whole file and still puts the prompt's prefix in front (`from __future__` lines of the answer move to the top). This does not change the score of a correct, self-contained answer; it makes answers that use their own helpers or imports pass, as they would when run as a program.
4. **Missing answer file.** A missing `/workspace/solution.py` is scored as an empty answer (reward 0). The original's runner always writes a sample, and an empty reply fails there too.
5. **Hardened evaluator.** In the original evaluator (`evoeval/eval_test/__init__.py`, `untrusted_check`), the answer runs in a forked child process that holds the expected outputs and the shared pass/fail flags. An answer that does no work can read the expected outputs from the caller's frame, read the reference from the verifier's files, return an object whose `==` is always true, or (for `EvoEval/32`) change its input polynomial in place so that the special-case check accepts any point, and get reward 1 (shown with four such answers). Both parity sides use a hardened `untrusted_check` (parity fork, copied to `tests/evoeval_parity/`): the answer runs in a fresh process that gets only the code, the inputs and the time limits (as the user `nobody` in the verifier container), only its outputs come back (plain data types), and the special-case checks use the evaluator's own copy of the input; the comparison, the special-case checks, the per-input time limits (max(1 s, 4 × reference time)), the 4 GB memory limit and the stop at the first failing input are the original's. On 353 fixed answers (reference, agent-style answers, empty/missing/unparseable/wrong/partial answers, and the published outputs of three models) the hardened and the original evaluator give the same verdicts. This change does not change the score of any honest answer.
6. **Broken items (issue [evo-eval/evoeval#2](https://github.com/evo-eval/evoeval/issues/2)).**
   - `EvoEval/23` (`strlen_custom`): the docstring says `ignore_whitespace` excludes white space, but the reference removed only spaces; the authors agree in the issue. The corrected reference removes every whitespace character. This changes the expected output of 1 of 65 test inputs (`'\t\n', True, False`: 0 instead of 2). Answers that remove only spaces now fail this task (the published GPT-4, GPT-4-Turbo and ChatGPT outputs do).
   - `EvoEval/32` (`find_zeros_interval`): the docstring says to return a zero point when `poly(start)` and `poly(end)` have opposite signs; the reference's bisection returned None when it did not converge to |poly| < 1e-6, which happens on 3 of 23 test inputs (the authors call it a problem of their reference). The corrected reference returns the bisection's point (rounded to two decimals); the original's check for this task (a point in the interval with |poly| ≤ 2e-2) is unchanged.
   - `EvoEval/73` (`smallest_change`): the reference is wrong (for `[1, 2, 3, 5, 4, 7, 9, 6], 14` it returns 5, but 4 changes suffice), and the docstring example states the same wrong value; the authors confirm the error. No source gives a correct reference, so the task is excluded.
   - Kept as in the original: `EvoEval/1` and `EvoEval/3` (the issue calls the wording ambiguous; the reference follows one reading of it), `EvoEval/14` (the authors disagree with the report), `EvoEval/22` (counts `bool` values as integers, the convention of the parent HumanEval problem).
7. **Published numbers.** Because of items 6, pass@1 on this dataset is not the leaderboard number of a model. For the published greedy outputs: GPT-4-Turbo 50/100 on the original → 49/99 here, GPT-4 52/100 → 51/99, ChatGPT 33/100 → 32/99 (in each case `EvoEval/73` was failed and `EvoEval/23` passed with spaces-only removal).

8. **Model endpoint and the agent's shell.** The tasks block the internet during the agent run, but the model endpoint stays reachable, and Harbor's codex installer writes the model key into the sandbox (`/tmp/codex-secrets/auth.json`). In test runs before the parity runs, agents read the key and called other models and web-search tools through the endpoint (one asked a search tool for a published copy of the task's reference); the original's model had no such access. The parity runs therefore start codex through `CodexSandboxed`, which only replaces Harbor's `--dangerously-bypass-approvals-and-sandbox` with codex's own `--sandbox workspace-write` without network for the agent's shell commands (codex itself still reaches the model; Python and file writes in `/workspace` work), and set codex's `shell_environment_policy` to keep key variables out of the shell. No agent reached any host from its shell in the reported runs. If you run these tasks with another agent, use a model key that only serves the evaluated model, or keep the agent's tools off the network.
9. **Output limit of one model response.** The endpoint used for parity limits one response to 8192 output tokens when the request sets no limit, and codex 0.172.0 sets none (it has no setting for it). When one response hit the limit, codex stopped the run (1-3 of 99 trials per run and side, both sides alike); its answer file, if any, was scored as written. The original also limits the model's single reply (prompt length + 512 new tokens).
10. **Docstring examples.** In `EvoEval/58` and `EvoEval/70` one docstring example contradicts the item's own rule (58: `["banana", "date", "elderberry"]` is not sorted by increasing length; 70: the rule gives `[5, 8, 6, 7]`, the example says `[5, 8, 7, 6]`). The reference follows the rule, as in the original; the tasks are kept unchanged.

**Reward.** The reward is the original's verdict of the one answer: 1 if `base_status == "pass"`, else 0. The mean reward over the 99 tasks is pass@1 (the original reports it as a fraction or a percentage).

**Limits and resources.**

| Value | Setting | Source |
|---|---|---|
| Per-input time limit | max(1 s, 4 × reference time) | original (`evaluate.py` defaults; paper App. A) |
| Time limit per task in the evaluator | min(60 s, sum of per-input limits) + 1 s | original |
| Memory limit for the answer | 4 GB (address space) | original (`reliability_guard`) |
| Agent timeout | 1800 s | this adapter (the original has no agent; the limit is generous so that time does not decide verdicts) |
| Verifier timeout | 600 s | this adapter (the evaluator needs well under a minute) |
| CPU / memory / disk | 1 CPU, 4096 MB, 10240 MB | this adapter (one function; 4 GB for the original's memory limit) |

**Keys.** The verifier needs no key and calls no model. Only the agent's model key is needed.

## Installation / Prerequisites

- Harbor (`uv tool install harbor`); the parity runs used Harbor 0.27.0.
- An environment that builds images: Daytona (`DAYTONA_API_KEY`) or Docker.
- The adapter's Python environment:
  ```bash
  cd src/evoeval-autoadapter
  uv sync
  ```
- The generator downloads one data file (76 KB) from GitHub.
- The agent's model key (for example `OPENAI_API_KEY`, and `OPENAI_BASE_URL` for an OpenAI-compatible endpoint).

## Troubleshooting

- **`[agent] network_mode = "no-network"` is not supported** by an environment: the task needs an environment with per-phase network policies (Daytona or Docker work). Do not switch the network on: the problems and their references are public.
- **Verifier image build fails:** the verifier container is built from `evoeval/evoeval@sha256:47479ef7…` on Docker Hub; check that Docker Hub is reachable from the environment.
- **A trial ends with `RewardFileNotFoundError`:** the evaluator itself failed (see `verifier/evaluate_output.txt` of the trial). It is not a wrong answer; run the trial again (`harbor job resume -p <job> -f RewardFileNotFoundError`).
- **Timeouts on a slow machine:** per-input time limits are relative to the reference's run time on the same machine, as in the original.

## Citation

```bibtex
@article{evoeval,
  author    = {Xia, Chunqiu Steven and Deng, Yinlin and Zhang, Lingming},
  title     = {Top Leaderboard Ranking = Top Coding Proficiency, Always? EvoEval: Evolving Coding Benchmarks via LLM},
  year      = {2024},
  journal   = {arXiv preprint},
  url       = {https://arxiv.org/abs/2403.19114}
}
```

## Authors & Contributions

This adapter was developed by Yuangang Li (liyuangang66@gmail.com). EvoEval is by Chunqiu Steven Xia, Yinlin Deng and Lingming Zhang (University of Illinois Urbana-Champaign).

Issues and contributions: open an issue or a pull request in the adapters repository.

## Acknowledgement

API inference compute for running parity tests is generously supported by [2077AI](https://www.2077ai.com/) (https://www.2077ai.com/).
