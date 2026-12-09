## EvoEval → Harbor Adapter

## Overview

This adapter converts **EvoEval_difficult**, one of the seven benchmarks of [EvoEval](https://github.com/evo-eval/evoeval), into Harbor tasks. Each task asks the agent to complete one Python function from its signature and docstring. The answer is scored by EvoEval's own evaluator: differential testing against the reference solution on the item's test inputs.

- **Tasks: 98.** EvoEval_difficult (data release `v0.1.0`) has 100 items, `EvoEval/0` … `EvoEval/99`. Two items whose reference the benchmark authors confirmed as wrong are excluded (`EvoEval/32`, `EvoEval/73`), and one item gets the authors' confirmed fix (`EvoEval/23`). See [Notes & Caveats](#notes--caveats).
- **Not included:** the other six EvoEval benchmarks (Creative, Subtle, Combine, Tool_Use: 100 items each; Verbose, Concise: 164 items each). They use the same evaluator and could be converted in the same way.
- **Language:** Python. **License:** Apache-2.0 (the original repository).
- **Instruction:** the text that EvoEval sends to API models (`Please complete the following code snippet.` followed by the function stub in a code block), word for word, plus one line that says where the answer goes. Line endings in 10 prompts are `\n` instead of `\r\n`.
- **Answer handling:** the agent writes `/workspace/solution.py`. EvoEval's sanitizer cuts a model's reply down to the one target function; for an answer file the whole file is kept, with the prompt's imports and helper functions in front (as the sanitizer puts them). The pass rule is EvoEval's, unchanged.

## What is EvoEval?

EvoEval ([paper](https://arxiv.org/abs/2403.19114), [code](https://github.com/evo-eval/evoeval), [leaderboard](https://evo-eval.github.io/leaderboard.html)) is a set of coding benchmarks made by evolving HumanEval problems with an LLM into new problems (828 in total), to check whether leaderboard rankings on HumanEval hold on new problems. EvoEval_difficult makes each seed problem harder: added constraints and requirements, rarer requirements, or more reasoning steps. Each item has a reference solution and a list of test inputs (6–145 per item). EvoEval runs the reference and the candidate on every input and compares the outputs (exact match; floats within 1e-6; a few items have special checkers). Each input has a time limit of max(1 s, 4 × the reference's run time). The reported metric is **pass@1** with one greedy sample per item: the share of items whose sample passes every test input.

## Adapter Features

- Downloads `EvoEval_difficult.jsonl.gz` of data release `v0.1.0` and checks its md5; `--data-file` uses a local copy.
- One task per item, named `evo-eval/evoeval-autoadapter__difficult-<n>` (stable).
- The verifier runs EvoEval's own evaluator (`evoeval.evaluate.get_groundtruth` and `check_correctness`, with the CLI defaults `--min-time-limit 1 --gt-time-limit-factor 4`) in EvoEval's own evaluation image `evoeval/evoeval` (pinned by digest: evoeval 0.1.0, evalplus 0.2.0, numpy 1.26.4, Python 3.9.17).
- The verifier is a separate container (`environment_mode = "separate"`, `tests/Dockerfile`) that receives only `/workspace/solution.py`. The item data, the reference solution and the evaluator exist only there. The agent's container is plain Python 3.9.17 with an empty `/workspace`.
- The agent has no internet while it works (`[agent] network_mode = "no-network"`; Harbor keeps the model endpoint open).
- `reward` is 1 if EvoEval's status for the answer is `pass`, else 0 (EvoEval's pass rule, unchanged). The reported pass@1 (%) of a run is 100 × the mean reward over its tasks. `/logs/verifier/details.json` holds the status and the number of inputs checked and passed.
- Limits and resources:
  - Per-input time limit max(1 s, 4 × the reference's run time), 4 GB address space for the tested code: EvoEval's evaluator and its CLI defaults.
  - Agent time limit 900 s: set by this adapter. EvoEval has no agent limit (it calls a model once per item). In the parity runs at most one trial per side and run reached it.
  - Agent container 1 CPU, 2 GB memory, 5 GB disk: set by this adapter (EvoEval names no resources); enough in all parity runs.
  - Verifier container 1 CPU, 4 GB memory (EvoEval's 4 GB limit), 5 GB disk; verifier time limit 300 s (EvoEval's evaluator needs at most about 65 s per item: 60 s for the answer plus the reference run).
  - Image build limit 900 s for each container: set by this adapter.
- Files that the standard layout does not have: `tests/Dockerfile` (the verifier image: EvoEval's image plus the other files of `tests/`, embedded as a base64 gzip tar so that the image builds without a build context), `tests/evaluate_task.py` (runs the original evaluator on the answer), `tests/agent_answer.py` (from answer file to the code that the evaluator runs), `tests/problem.json` (the item, with its reference and test inputs), `solution/reference.py` (the reference program that the oracle writes).

## Generated Task Structure

```
evoeval-autoadapter/
├── difficult-<n>/
│   ├── task.toml                 # name, authors, agent/verifier limits, separate verifier
│   ├── instruction.md            # EvoEval's prompt + where the answer goes
│   ├── environment/
│   │   └── Dockerfile            # agent container: Python 3.9.17, empty /workspace
│   ├── solution/
│   │   ├── solve.sh              # oracle: copies reference.py to /workspace/solution.py
│   │   └── reference.py          # prompt + canonical solution
│   └── tests/
│       ├── Dockerfile            # verifier container: EvoEval's image + the files below
│       ├── test.sh               # runs evaluate_task.py, writes /logs/verifier/reward.txt
│       ├── evaluate_task.py      # EvoEval's evaluator on one item
│       ├── agent_answer.py       # answer file -> evaluated code
│       └── problem.json          # the item (prompt, reference, test inputs)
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
        └── tests/{Dockerfile,test.sh,evaluate_task.py,agent_answer.py}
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
# From the repository root, after generating the tasks (see below)
harbor run -c src/evoeval-autoadapter/run_evoeval-autoadapter.yaml
harbor run -c src/evoeval-autoadapter/run_evoeval-autoadapter.yaml -a <agent_name> -m "<model_name>"

# Or with the local dataset path
harbor run -p datasets/evoeval-autoadapter -a <agent_name> -m "<model_name>"

# Resume a job
harbor job resume -p jobs/<job_name>
```

The config uses Docker; set `environment.type: daytona` (or `-e daytona`) for Daytona.

### Running Individual Trial

```bash
harbor trial start -p datasets/evoeval-autoadapter/difficult-0
harbor trial start -p datasets/evoeval-autoadapter/difficult-0 -a <agent_name> -m "<model_name>"
```

## Usage: Create Task Directories

```bash
cd src/evoeval-autoadapter
uv run evoeval-autoadapter --output-dir ../../datasets/evoeval-autoadapter
```

Options:

- `--output-dir` — where tasks are written (default: `datasets/evoeval-autoadapter` at the repository root).
- `--limit N` — only the first N tasks (default: all 98).
- `--task-ids ...` — only these tasks (`difficult-0`, `EvoEval/0` or `0`).
- `--overwrite` — replace existing task folders.
- `--data-file PATH` — a local `EvoEval_difficult.jsonl(.gz)` of release `v0.1.0` instead of the download.

## Comparison with Original Benchmark (Parity)

EvoEval's published results come from one greedy model call per item, so a standard Harbor agent runs on both sides: mini-swe-agent 2.4.6 with `deepseek-v4.1-flash` (served as `deepseek-v4-1-flash-261017`). On the original side, the agent is one more solver in EvoEval's own runner ([fork](https://github.com/MrLYG/evoeval/tree/harbor-parity-v2), commit `9fc7852`): `codegen/generate.py` gives it EvoEval's prompt plus the answer line, the agent works in a fresh Daytona sandbox built from the same image as the Harbor task, the answer file goes through `tool/sanitize.py --agent-files`, and EvoEval's unchanged `evoeval/evaluate.py` scores it. Both sides use the same agent settings: the `mini` config, `max_tokens` 32768, no temperature set, 900 s, no network except the model endpoint. Parity covers all 98 tasks, 5 runs per side (3 planned; 2 added because one side spread about twice as much as the other after 3 runs).

| Agent | Model | Metric | Runs | Dataset Size | Original (mean ± SEM) | Harbor (mean ± SEM) |
|-------|-------|--------|------|--------------|-----------------------|---------------------|
| mini-swe-agent@2.4.6 | deepseek-v4-1-flash-261017 | pass@1 (%) | 5 | 98 (100%) | 65.72 ± 0.69 | 66.33 ± 0.46 |

Runs: original 67.35, 66.33, 66.33, 63.27, 65.31; Harbor 67.35, 65.31, 67.35, 66.33, 65.31. The ranges overlap. Oracle: all 98 tasks get reward 1.0 (Harbor 0.28.0, Daytona); the `nop` agent gets 0.0 on all 98 (no answer fails, as in EvoEval).

Additional (verifier check, no agent): EvoEval's published outputs (release `v0.1.0`) scored by the Harbor verifier give gpt-4-turbo 49/98, gpt-4 51/98, chatgpt 32/98 — the same verdict as EvoEval's evaluator on every item.

Original side (fork `harbor-parity-v2`, commit `9fc7852`; see its README for the two environments; all changes against the original: [`d5ca310...9fc7852`](https://github.com/MrLYG/evoeval/compare/d5ca310...9fc7852)):

```bash
git clone -b harbor-parity-v2 https://github.com/MrLYG/evoeval.git && cd evoeval && git checkout 9fc7852
export GEN_PYTHON=... EVAL_PYTHON=...          # Python 3.12 / 3.9 environments from requirements-harbor-parity-{gen,eval}.txt
export DAYTONA_API_KEY=... OPENAI_API_KEY=... OPENAI_BASE_URL=...
export HARBOR_PARITY_AGENT_MODEL=openai/deepseek-v4.1-flash
tool/run_harbor_parity.sh runs/run1 30         # pass@1 on the last line of runs/run1/evaluate.log
```

Harbor side (Harbor 0.28.0: `uv tool install harbor==0.28.0`):

```bash
cd src/evoeval-autoadapter && uv run evoeval-autoadapter --output-dir ../../datasets/evoeval-autoadapter && cd ../..
harbor run -p datasets/evoeval-autoadapter -a mini-swe-agent -m openai/deepseek-v4.1-flash \
  --ak version=2.4.6 --ak max_tokens=32768 -e daytona -n 30
```

Links: [original benchmark](https://github.com/evo-eval/evoeval), [original-side fork](https://github.com/MrLYG/evoeval/tree/harbor-parity-v2), [adapter PR](https://github.com/harbor-index/adapter-automation/pull/36), [dataset PR](https://github.com/harbor-framework/harbor-datasets/pull/353), [parity results](https://huggingface.co/datasets/kendx/parity-experiments/discussions/8).

## Notes & Caveats

**Differences from the original.** Both parity sides use the same changes.

1. *Solver.* EvoEval scores one greedy model reply per item. Here the solver is an agent with a shell in a container (Python 3.9.17, empty `/workspace`), with an agent time limit of 900 s (EvoEval has no agent limit; a model call there may produce at most 512 new tokens). The agent can run its code before it answers.
2. *Instruction.* EvoEval's user message for API models, word for word, plus "Save the completed code snippet to `/workspace/solution.py`." EvoEval's system message ("You are a helpful assistant.") belongs to its model call; an agent uses its own system prompt. 10 prompts (`EvoEval/15, 18, 35, 42, 43, 54, 62, 68, 69, 93`) hold Windows line endings; Harbor reads `instruction.md` with universal newlines, so the agent gets `\n`. No change to any score is expected.
3. *Answer handling.* EvoEval's `tool/sanitize.py` turns a reply into code: it keeps only the top-level target function and puts the prompt's preamble (the text before `def <entry_point>(`: imports, helper functions) in front. For an answer file this would drop the agent's own imports, helper functions and constants, and fail correct answers. The verifier keeps the whole file and puts the prompt's preamble in front; `from __future__` imports of the file go first. Correct answers pass whether the file holds the whole snippet or only the function. Same verdicts as EvoEval on EvoEval's published outputs (below).
4. *Scorer environment.* EvoEval's evaluator runs in EvoEval's own evaluation image, in a separate container with 1 CPU and 4 GB that gets only the answer file. As in EvoEval, the time limits are relative to the reference solution's run time measured on the same machine right before the check, so they follow the machine.
5. *Network.* EvoEval's solver has no internet, so the agent has none while it works. The model endpoint stays reachable, and with it any model that the agent's key can use: give the agent a key that serves only the model under test. In the parity runs, agents sometimes called the model from their shell (for example to ask for a problem's "official test cases"); both sides allow this in the same way.

**Benchmark bugs and how they are handled.** [evo-eval/evoeval#2](https://github.com/evo-eval/evoeval/issues/2) reports items of EvoEval_difficult with wrong references or unclear text. The authors confirmed three wrong references.

- `EvoEval/23` (fixed): the docstring says white space is excluded, but the reference removes only `' '`. The authors agreed that all whitespace should count. The reference now removes all whitespace (`''.join(string.split())`). This changes the expected output of one of 65 test inputs (`'\t\n', True, False`: 2 → 0). Answers that remove only spaces now fail this item; on EvoEval's published outputs this turns item 23 from pass to fail for gpt-4-turbo, gpt-4 and chatgpt.
- `EvoEval/32` (excluded): on 3 of 23 inputs the interval ends have opposite signs, but the reference's bisection returns `None`, so a correct answer fails. The authors called it "a problem with our gt method". No corrected reference exists: a correction (for example a longer bisection) would rest only on the adapter's own judgment, which the authors have not confirmed.
- `EvoEval/73` (excluded): the reference and the first docstring example give 5 changes where 4 suffice. The authors confirmed it. No corrected reference exists (no source shows the intended answers).
- `EvoEval/1`, `3`, `14`, `22`: kept as published. The issue calls their text unclear (for 22, whether `True`/`False` count as integers; the reference counts them, like its parent HumanEval/22).

**Scores are not directly comparable with the 100-item leaderboard.** EvoEval's published outputs scored on these 98 tasks (Harbor verifier and original evaluator agree on every item): gpt-4-turbo 49/98, gpt-4 51/98, chatgpt 32/98 (leaderboard on 100 items: 50, 52, 33).

**Weaknesses of EvoEval's evaluator, kept as they are.** The adapter does not change EvoEval's scoring; these give the same verdicts on both sides:

- The answer runs inside a child process of the evaluator, which holds the expected outputs, the comparison code and the item data. Each of these answers passes all 98 tasks, in Harbor and in EvoEval alike: a function that returns `sys._getframe(1).f_locals['expected'][i]` (the expected output, read from the evaluator's stack); a file that replaces `evoeval.eval_test.is_equal` (and the checker of `EvoEval/10`) through `sys.modules`; a file that reads the item data with `io.open` (in Harbor `/tests/problem.json` of the verifier container, in EvoEval its data file) and runs the reference. The agent cannot see the evaluator, the test inputs or the data while it works, but EvoEval's source is public.
- `is_equal` treats an empty list as a list of floats, and `numpy.allclose` of a number with an empty array is true. An answer that returns `[]` passes `EvoEval/4` (whose expected outputs are all floats), in Harbor and in EvoEval alike.

## Installation / Prerequisites

- Harbor (`uv tool install harbor`), and Docker or a Daytona account (`DAYTONA_API_KEY`).
- The adapter itself needs only Python 3.11+ and `uv`:
  ```bash
  cd src/evoeval-autoadapter
  uv sync
  ```
- The agent's model key (for example `OPENAI_API_KEY`, and `OPENAI_BASE_URL` for an OpenAI-compatible endpoint). The verifier needs no key.
- Images: `python:3.9.17-slim-bookworm` (agent) and `evoeval/evoeval` (verifier, about 175 MB compressed), both pinned by digest. Each task builds its own small verifier image on top of `evoeval/evoeval`.

## Troubleshooting

- A trial without `reward.txt` (verifier error) means the evaluator did not run to the end, not a wrong answer; resume the job (`harbor job resume -p jobs/<job_name>`) to run it again.
- Time limits come from the reference's measured run time. On an overloaded machine a slow answer can time out; run fewer trials at once (`-n`) if verdicts change between runs on the same answer.
- `/logs/verifier/evaluate.log` and `details.json` show the evaluator's status and how many inputs passed.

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

This adapter is developed and maintained by [Yuangang Li](mailto:liyuangang66@gmail.com).

**Issues and Contributions:**
- Submit issues and pull requests to the main repository.
- Follow the project's coding style and commit guidelines.

## Acknowledgement

> API inference compute for running parity tests is generously supported by [2077AI](https://www.2077ai.com/) (https://www.2077ai.com/).
