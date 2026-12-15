## EvoEval → Harbor Adapter

## Overview

This adapter converts **EvoEval_difficult**, one of the seven benchmarks of EvoEval, into Harbor tasks. Each task is one Python programming problem: the agent completes a function from its signature and docstring, and EvoEval's own evaluator scores the code by running it on the problem's test inputs.

- **Tasks: 99** (oracle 99/99). EvoEval_difficult has 100 problems (`EvoEval/0` … `EvoEval/99`, data release v0.1.0; the paper's Table 1 also gives 100). One problem is excluded because its reference solution is wrong and cannot be corrected from any source (see [Notes & Caveats](#notes--caveats)): `EvoEval/73`. Task names are `difficult-<n>`, where `<n>` is the EvoEval problem number.
- **Not included:** the other six EvoEval benchmarks (Creative, Subtle, Combine, Tool_Use with 100 problems each; Verbose and Concise with 164 each). They use the same format and evaluator, but this adapter has not validated them.
- **Language / domain:** Python 3.9 function synthesis.
- **License:** Apache-2.0 (EvoEval).
- **Instruction and answer handling.** The instruction is the prompt that EvoEval's code-generation script sends to chat models (GPT-4, Claude, Gemini), word for word, plus one line that says where the answer goes. EvoEval's evaluator scores the answer unchanged. The changes are:
  1. the answer is a file, `solution.py` in the working directory, instead of a chat reply;
  2. the whole file is scored as the solution, so EvoEval's raw-reply sanitizer, which cuts a chat reply down to the target function, is not applied;
  3. the solver is an agent with a shell in EvoEval's own Python 3.9 image, with no internet;
  4. three references are corrected (`EvoEval/22`, `EvoEval/23`, `EvoEval/32`), and one problem is excluded (`EvoEval/73`).

## What is EvoEval?

EvoEval ([paper](https://arxiv.org/abs/2403.19114), [code](https://github.com/evo-eval/evoeval), [leaderboard](https://evo-eval.github.io/leaderboard.html)) is a set of coding benchmarks made by evolving HumanEval problems with an LLM. EvoEval_difficult makes each problem harder: it adds constraints and requirements, replaces common requirements with less common ones, or adds reasoning steps. Each problem has a reference solution and on average about 50 test inputs. EvoEval reports **pass@1** with greedy decoding, i.e. the share of problems whose one generated solution returns the reference's output on every test input, within a time limit. The paper's main table (Table 2) and the leaderboard report pass@1 per benchmark; GPT-4 scores 52.0 on EvoEval_difficult.

## Adapter Features

- **EvoEval's own evaluator and image.** Each task scores the answer with EvoEval's command `evoeval.evaluate --dataset EvoEval_difficult --samples <folder> --parallel 1`, unchanged except for one step: `tests/run_evaluate.py` starts it so that the child process in which EvoEval runs the answer first switches to an unprivileged user. It runs in EvoEval's evaluation image `evoeval/evoeval@sha256:47479ef7…` (Python 3.9.17, evoeval 0.1.0, evalplus 0.2.0), the image that EvoEval's README uses for evaluation. The evaluator computes the expected outputs from the reference solution at scoring time, as EvoEval does, and so also its per-input time limits.
- **Separate verifier container.** The verifier runs in its own container built from that image (`tests/Dockerfile`, `[verifier.environment]`), and it receives only `/workspace/solution.py` (`artifacts` in `task.toml`). The agent's container holds no references, tests or data. In the verifier, EvoEval's evaluator runs as root and the answer's code runs as the unprivileged user `scorer`, which cannot read `/tests` or change the result file. `test.sh` then stops every process of that user, removes any reward file and writes `/logs/verifier/reward.txt` as root.
- **Same interpreter for the agent.** The agent works in a container of the same EvoEval image (plus `curl` and build tools so that Harbor can install agents), with an empty `/workspace`, as the non-root user `agent`, and without internet (`[agent] network_mode = "no-network"`; Harbor keeps the model endpoint of an installed agent reachable). EvoEval's own code (the image's repository copy and the `evoeval` and `evalplus` packages) is removed from the agent's image, so the agent gets the interpreter and the other libraries but not the benchmark, its name or its evaluator.
- **Oracle:** EvoEval's reference, i.e. the code that `evoeval.evaluate` runs as the ground truth (`prompt + "\n" + canonical_solution`).
- **Data pinned by hash.** The generator downloads `EvoEval_difficult.jsonl.gz` from EvoEval's v0.1.0 data release and checks its SHA-256.
- Files beyond the standard layout:
  - `tests/Dockerfile`: the verifier image (EvoEval's image plus this task's `tests/`).
  - `tests/data/EvoEval_difficult.jsonl`: the problem's record as released (or as corrected), read by EvoEval through its `EVOEVAL_OVERRIDE_PATH`.
  - `tests/run_evaluate.py`: starts `evoeval.evaluate` and runs the answer's child process as the user `scorer`.
  - `tests/write_reward.py`: turns EvoEval's `eval_results.json` into `/logs/verifier/reward.txt`.
  - `solution/solution.py`: the reference that `solve.sh` copies.
  - `run_evoeval-autoadapter_parity.yaml`: the parity runs.

## Generated Task Structure

```
evoeval-autoadapter/
├── difficult-<n>/
│   ├── task.toml                 # name evo-eval/evoeval-autoadapter__difficult-<n>; agent and verifier settings
│   ├── instruction.md            # EvoEval's chat-model prompt + the answer line
│   ├── environment/
│   │   └── Dockerfile            # agent container: EvoEval's image, empty /workspace, user agent
│   ├── solution/
│   │   ├── solve.sh              # copies solution.py to /workspace/solution.py
│   │   └── solution.py           # EvoEval reference (prompt + canonical_solution)
│   └── tests/
│       ├── Dockerfile            # separate verifier container: EvoEval's image + these files
│       ├── test.sh               # runs evoeval.evaluate on /workspace/solution.py
│       ├── run_evaluate.py       # starts evoeval.evaluate; the answer runs as user scorer
│       ├── write_reward.py       # eval_results.json -> /logs/verifier/reward.txt
│       └── data/
│           └── EvoEval_difficult.jsonl   # this problem's record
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
├── run_evoeval-autoadapter_parity.yaml
└── src/evoeval_autoadapter/
    ├── __init__.py
    ├── adapter.py                # download, item fixes/exclusions, task rendering
    ├── main.py                   # CLI
    └── task-template/            # files copied into every task
```

## Run Evaluation / Harness

The registry holds all 99 tasks (tag `v1.0`) and the 96-task parity set (tag `parity`). `-a` and `-m` set the agent and its model.

### Running with Datasets Registry

```bash
# Oracle (reference solutions)
harbor run -d evo-eval/evoeval-autoadapter -e daytona

# An agent and model, e.g. the parity setup
harbor run -d evo-eval/evoeval-autoadapter -e daytona \
  -a mini-swe-agent -m openai/deepseek-v4.1-flash --ak version=2.4.6

# The parity set (96 tasks)
harbor run -d evo-eval/evoeval-autoadapter@parity -e daytona -a <agent> -m "<model>"
```

`-e docker` works as well. Each trial starts two containers (agent and verifier) from EvoEval's image.

### Using Job Configurations

```bash
# From the repository root, after generating the tasks (see Usage)
harbor run -c src/evoeval-autoadapter/run_evoeval-autoadapter.yaml            # oracle, all 99 tasks
harbor run -c src/evoeval-autoadapter/run_evoeval-autoadapter_parity.yaml     # parity agent, 96 tasks
harbor run -p datasets/evoeval-autoadapter -a <agent> -m "<model>" -e daytona  # any agent

# Resume a job
harbor job resume -p jobs/<job-name>
```

### Running Individual Trial

```bash
harbor trial start -p datasets/evoeval-autoadapter/difficult-0 -e daytona
harbor trial start -p datasets/evoeval-autoadapter/difficult-0 -e daytona -a <agent> -m "<model>"
```

## Usage: Create Task Directories

```bash
cd src/evoeval-autoadapter
uv sync
uv run evoeval-autoadapter --output-dir ../../datasets/evoeval-autoadapter                        # 99 tasks
uv run evoeval-autoadapter --output-dir ../../datasets/evoeval-autoadapter-parity --split parity  # 96 tasks
```

Write each split to its own folder: `--overwrite` replaces the tasks that it writes, and it does not remove other task folders.

Flags:
- `--output-dir`: where the tasks go (default `datasets/evoeval-autoadapter` at the repository root).
- `--split full|parity`: `full` (default) writes all 99 tasks; `parity` writes the 96 tasks of the parity set (all tasks except `difficult-22`, `difficult-23` and `difficult-32`, whose references the adapter corrects).
- `--task-ids`: only these tasks, by task name (`difficult-7`) or EvoEval ID (`EvoEval/7`); an unknown or excluded ID is an error.
- `--limit`: only the first N tasks (N ≥ 0).
- `--overwrite`: replace existing task folders.
- `--cache-dir`: where the downloaded data file is kept (default `~/.cache/evoeval-autoadapter`).

## Comparison with Original Benchmark (Parity)

Parity runs the same agent, mini-swe-agent 2.4.6 with `deepseek-v4.1-flash` (served ID `deepseek-v4-1-flash-261017`), on EvoEval itself and on the Harbor tasks. EvoEval gets one answer per problem from a model, so the agent is added to EvoEval as one more model: the fork [MrLYG/evoeval, branch `harbor-parity-v2`](https://github.com/MrLYG/evoeval/tree/harbor-parity-v2) is EvoEval at commit `d5ca310` plus `MiniSweAgentDecoder` in `codegen/model.py`. For each problem it gives the agent EvoEval's chat-model prompt plus the answer line, runs it in a new empty folder, and hands `solution.py` to `evoeval.evaluate`. The original side ran on one machine from EvoEval's evaluation image, with 16 parallel workers per run, each problem as its own user, and network access to the model endpoint only. mini-swe-agent is a Harbor agent that runs as a program of its own and works with this model's chat-completions API, so the same program runs on both sides.

| Agent | Model | Metric | Runs | Dataset Size | Original (mean ± SEM) | Harbor (mean ± SEM) |
|-------|-------|--------|------|--------------|-----------------------|---------------------|
| mini-swe-agent@2.4.6 | deepseek-v4-1-flash-261017 | pass@1 | 5 | 96 (97% of 99) | 67.08 ± 1.34 | 65.41 ± 0.51 |

Per run: original 71.88, 64.58, 67.71, 64.58, 66.67; Harbor 63.54, 66.67, 65.62, 65.62, 65.62. The parity set is every task except `difficult-22`, `difficult-23` and `difficult-32`, whose references this adapter corrects; the original side keeps them as published (`--split parity`, or `run_evoeval-autoadapter_parity.yaml`).

The run ranges overlap, so the two sides match. The oracle scores 99/99 (100%) on all 99 tasks.

Additional (one side only): EvoEval's published GPT-4 outputs (release v0.1.0) score 50/99 on these tasks. On the same answers, EvoEval's own evaluator gives the same verdict for 97 of the 99 tasks. It differs only on two corrected problems (`EvoEval/22`, `EvoEval/23`), where GPT-4's answers follow the published references. On all 100 problems, EvoEval's evaluator in the image gives 0.52, GPT-4's published score.

Original side (one machine from EvoEval's image, the fork at `/root/orig`, as root; the fork's README has the details):

```bash
cd /root/orig
bash harbor_parity/setup_machine.sh
PYTHONPATH=/root/orig:/root/pylib python3 harbor_parity/make_parity_data.py /root/parity_data   # 96 problems
# limit the machine's network to the model endpoint's host, then for k = 1..5:
export OPENAI_API_KEY=... OPENAI_BASE_URL=... AGENT_USER=agent \
       MINI_SWE_AGENT_MODEL=openai/deepseek-v4.1-flash AGENT_TIMEOUT_SEC=1800
EVOEVAL_OVERRIDE_PATH=/root/parity_data bash harbor_parity/run_original.sh /root/runs/run$k EvoEval_difficult 16
```

Harbor side (from the repository root):

```bash
cd src/evoeval-autoadapter && uv run evoeval-autoadapter --output-dir ../../datasets/evoeval-autoadapter && cd ../..
export OPENAI_API_KEY=... OPENAI_BASE_URL=...
harbor run -c src/evoeval-autoadapter/run_evoeval-autoadapter_parity.yaml -n 16 --job-name parity-run$k   # k = 1..5
```

Run 1 used 16 agents on the original side and 32 trials on Harbor. Runs 2–5 used 16 per run on each side, with two runs at a time on each side.

Links: [original benchmark](https://github.com/evo-eval/evoeval) · [original-side fork](https://github.com/MrLYG/evoeval/tree/harbor-parity-v2) · [adapter PR](https://github.com/harbor-index/adapter-automation/pull/39) · [dataset PR](https://github.com/harbor-framework/harbor-datasets/pull/355) · [parity results](https://huggingface.co/datasets/kendx/parity-experiments/discussions/10)

## Notes & Caveats

**Reward.** `/logs/verifier/reward.txt` holds EvoEval's verdict for the one answer: 1 if `evoeval.evaluate` reports `base_status == "pass"` (the answer's output equals the reference's output on every test input, within the time limits), else 0. The mean reward over tasks is EvoEval's pass@1 with one sample per problem. Comparison rules are EvoEval's: exact type and value, floats within an absolute tolerance of 1e-6, and EvoEval's special checks for `EvoEval/10` (any valid palindrome of the right length) and `EvoEval/32` (any value in the interval with `|poly| ≤ 0.02`, or `None` when the reference gives `None`).

**Answer file encoding.** The answer file is read as UTF-8 with undecodable bytes replaced (U+FFFD), as on the original parity side, and then scored; such an answer normally fails to parse.

**Answer format.** EvoEval sends a chat model `Please complete the following code snippet.` with the problem in a code block. It sanitizes the reply (`tool/sanitize.py`), keeping only the target function plus the prompt's imports, and scores that. Here the agent writes the completed code to `solution.py`, and the whole file is scored, as EvoEval's evaluator expects ("the solution field to contain the complete code implementation"). The sanitizer is not applied, because on a complete file it would remove the agent's own imports and helper functions. Code at module level runs once when the file is loaded; an `if __name__ == "__main__":` block does not run (EvoEval executes the file with `exec`). Both parity sides do the same.

**No answer.** If `/workspace/solution.py` does not exist, the verifier scores an empty answer: reward 0, and the task stays in the mean. If EvoEval's evaluator fails to produce a result (an infrastructure error), no reward is written and the trial ends with an error; rerun it (`harbor job resume -p <job> -f <error type>`).

**Time limits.** EvoEval's limits are unchanged: each test input may take `max(1 s, 4 × the reference's time)`, measured in the same container right before, and all inputs together at most about 61 s. The evaluator runs with `--parallel 1`, because EvoEval's default (`cpu_count() // 2` workers) oversubscribes a small container. Re-scoring EvoEval's published GPT-4 outputs on 2 CPUs with the default gave 0.51 on EvoEval_difficult and 0.47 on EvoEval_combine; with `--parallel 1` it gave the published 0.52 and 0.53. Each task gives the agent and the verifier 2 CPUs, 4 GB memory and 10 GB disk. EvoEval states no CPU or memory requirement; EvoEval's evaluator limits a solution to 4 GB. The agent time limit is 30 min. EvoEval sets none, and this limit is generous for one function.

**Agent environment.** EvoEval's solver is a model with one request per problem: it has no files, tools or internet. Here the agent has a shell in EvoEval's image with EvoEval's own packages removed (Python 3.9.17 with numpy 1.26.4 and the other libraries of the verifier) and no internet. It can test its code with the interpreter that scores it. A solution that uses syntax newer than Python 3.9 (e.g. `int | None` annotations) fails, in EvoEval and here. The agent's image contains no EvoEval code, problem data, references or tests. Harbor keeps the agent's model endpoint reachable. With network access to that endpoint, an agent could use the key it was given to call other models the endpoint serves, so give the agent a key that serves only the model under test.

**What the answer's code can reach.** EvoEval runs the answer with `exec` in a child process of its evaluator (with EvoEval's `reliability_guard`), and the comparison with the expected output happens in that same process. So the answer's code shares memory with the expected outputs and could change the comparison there. EvoEval's own setup allows the same; this is EvoEval's pass rule, and the adapter keeps it. The adapter adds limits that EvoEval does not have and that change no verdict of an answer that does not attack the evaluator: the child runs as the unprivileged user `scorer`, so the answer cannot read `/tests` (the problem record), change the result file, the reward or the Python installation; leftover processes are stopped before the result is read; and the agent's container does not contain EvoEval's code. To audit a run, look for answers that import `evoeval`, `evalplus`, `gc`, `ctypes` or `multiprocessing`. To audit a run, look for answers that import `evoeval`, `evalplus` or `multiprocessing`, or that open files.

**Problems with a wrong reference** (EvoEval issue [#2](https://github.com/evo-eval/evoeval/issues/2), confirmed by the EvoEval maintainers there):
- `EvoEval/22` (`filter_and_sort_integers`): the reference keeps `True`/`False` as integers; the maintainers agree that booleans should not count. **Corrected** (`isinstance(value, int) and not isinstance(value, bool)`); this changes the expected output of 5 of its 46 test inputs.
- `EvoEval/23` (`strlen_custom`): `ignore_whitespace` removes only spaces; the maintainers agree that all whitespace should be removed. **Corrected** (`''.join(string.split())`); this changes the expected output of 1 of its 65 test inputs.
- `EvoEval/32` (`find_zeros_interval`): on 3 of its 23 test inputs the reference returns `None` although the end points have opposite signs, against its own docstring ("If poly(start) and poly(end) have opposite signs, return a zero point"); its bisection gives up when the midpoint misses `|poly| < 1e-6`. EvoEval's special check for this problem then fails every answer that returns a zero. **Corrected**: after the bisection the reference returns the rounded midpoint (1.26, −1.0 and 1.0 on these inputs). EvoEval's special check accepts any answer in the interval with `|poly(answer)| ≤ 0.02` when the reference is not `None`, so the correction changes only which inputs expect `None`; the corrected reference passes that check on all 23 inputs.
- `EvoEval/73` (`smallest_change`): the reference does not find the minimum (e.g. `[1,2,3,5,4,7,9,6], 14` needs 4 changes, the reference says 5), and the problem text itself states the wrong value in its first example. **Excluded.** A correct reference would contradict the problem text, and changing the text would change what the problem asks.

Because of these changes, scores on this dataset are pass@1 over 99 problems, three of them corrected. They are close to, but not the same as, EvoEval_difficult scores over its 100 problems. Problems whose wording the same issue calls ambiguous (`EvoEval/1`, `/3`, `/14`) are kept as published.

**Weakness of the tests.** EvoEval's tests do not separate some wrong answers. For example, an answer to `EvoEval/0` that skips the required sort passes all its test inputs. This is EvoEval's pass rule and is kept.

## Installation / Prerequisites

- Harbor (tested with 0.28.0): `uv tool install harbor`.
- Daytona (`DAYTONA_API_KEY`) or Docker. Each trial pulls EvoEval's image (about 175 MB compressed) and builds two small images from it.
- The agent's model key (e.g. `OPENAI_API_KEY`, and `OPENAI_BASE_URL` for an OpenAI-compatible endpoint). The verifier needs no key: it calls no model.
- To generate tasks: Python 3.11+ and uv (`cd src/evoeval-autoadapter && uv sync`); network access to GitHub for the data file.

## Troubleshooting

- **The first run is slow.** Every task builds its own verifier image (EvoEval's image plus the task's `tests/`). Later runs reuse the images. The first oracle run on all tasks took about 15 min on Daytona with 32 trials at a time.
- **`apt-get` errors while an agent installs.** The image is Debian 10 (buster); the task Dockerfile points apt to `archive.debian.org`. An agent that installs other system packages uses that archive.
- **A trial errors in the verifier.** EvoEval's evaluator wrote no `eval_results.json` (see `verifier/evaluate.log`). This is an infrastructure error; rerun the trial.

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
- Submit issues and pull requests to https://github.com/harbor-index/adapter-automation.
- EvoEval itself: https://github.com/evo-eval/evoeval.

## Acknowledgement

> API inference compute for running parity tests is generously supported by [2077AI](https://www.2077ai.com/) (https://www.2077ai.com/).
