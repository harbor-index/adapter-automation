## EvoEval → Harbor Adapter

## Overview

This adapter converts **EvoEval_difficult**, one of the seven benchmarks of [EvoEval](https://github.com/evo-eval/evoeval), into **100 Harbor tasks**. Each task is one Python function-completion problem: the agent completes a function from its signature and docstring, and the task is scored with EvoEval's own test inputs, ground-truth comparison and time limits.

- **Size:** 100 tasks = all 100 problems of `EvoEval_difficult.jsonl` in EvoEval's data release `v0.1.0` (counted from the data; the paper's Table 1 also gives 100). Task `difficult-<n>` is EvoEval problem `EvoEval/<n>`.
- **Not included:** the other six EvoEval benchmarks (Creative, Subtle, Combine, Tool_Use, Verbose, Concise; 728 problems). This adapter covers Difficult only.
- **Language / domain:** Python 3.9, algorithmic functions (each problem is a harder version of a HumanEval problem).
- **Instruction:** the prompt that EvoEval's generator sends to API models (`codegen/model.py`: "Please complete the following code snippet." and the problem's prompt in a code block), unchanged, plus one sentence that says where to save the answer.
- **Answer handling:** unchanged from EvoEval: the answer file goes through EvoEval's `tool/sanitize.py --eof` and `evoeval/evaluate.py`, in EvoEval's own Docker image. Changes, each listed in [Notes & Caveats](#notes--caveats):
  1. the agent writes its answer to `/workspace/solution.py` instead of replying in text;
  2. the tested code runs in a separate process that cannot see the expected outputs (in EvoEval it can reach them and return them);
  3. floats are compared only when both sides hold the same number of values (in EvoEval, `[]` equals any float);
  4. a missing or non-UTF-8 answer file is scored as an empty answer.

## What is EvoEval?

EvoEval ([paper](https://arxiv.org/abs/2403.19114), [code](https://github.com/evo-eval/evoeval), [leaderboard](https://evo-eval.github.io/leaderboard.html)) is a set of coding benchmarks made by *evolving* HumanEval problems with an LLM, to test whether high HumanEval scores carry over to new problems. EvoEval_difficult makes each problem harder: it adds constraints and requirements, replaces common requirements by less common ones, or adds reasoning steps. The tests are differential: EvoEval runs the reference solution on many inputs (6 to 145 per problem, 49.8 on average) and compares the candidate's outputs with exact, type-aware equality (floats within 1e-6) or, for two problems, a special checker. The paper reports **pass@1 with greedy decoding**: the share of problems whose single sample passes every input.

## Adapter Features

- Downloads `EvoEval_difficult.jsonl.gz` from EvoEval's release `v0.1.0` (or reads a local copy with `--data-file`) and checks its SHA-256.
- The instruction is EvoEval's own prompt for API models, filled with the problem's prompt exactly as EvoEval's generator does (`prompt.strip()`).
- The agent works in a plain Python 3.9 sandbox with no network except the model endpoint, as EvoEval's model has no tools and no internet.
- **Separate verifier:** scoring runs in its own container built from EvoEval's evaluation image `evoeval/evoeval` (pinned by digest; Python 3.9.17, evalplus 0.2.0, numpy 1.26.4, the EvoEval code). It receives only `/workspace/solution.py`.
- **EvoEval's own scorer:** `tests/test.sh` runs EvoEval's `tool/sanitize.py --eof` and `evoeval.evaluate` on the answer. The reward is 1 if EvoEval's status for the problem is `pass`, else 0, so the mean reward is EvoEval's pass@1.
- Files that the standard layout does not have:
  - `tests/Dockerfile`: the verifier image (EvoEval's image plus the test files).
  - `tests/isolated_evaluate.py`: runs `evoeval.evaluate` with the tested code isolated from the expected outputs (see Notes & Caveats).
  - `tests/data/EvoEval_difficult.jsonl`: this problem's original data line, which EvoEval's loader reads.
  - `solution/solution.py`: the reference answer (the problem's prompt and `canonical_solution`); `solve.sh` copies it to `/workspace/solution.py`.

## Generated Task Structure

```
datasets/evoeval-autoadapter-v2/
├── difficult-0/                      # EvoEval/0 … difficult-99/ is EvoEval/99
│   ├── task.toml                     # name evo-eval/evoeval-autoadapter-v2__difficult-0, limits, separate verifier
│   ├── instruction.md                # EvoEval's prompt + where to save the answer
│   ├── environment/
│   │   └── Dockerfile                # agent sandbox: python:3.9-slim-bookworm (pinned)
│   ├── solution/
│   │   ├── solve.sh                  # copies solution.py to /workspace/solution.py
│   │   └── solution.py               # prompt + canonical_solution
│   └── tests/
│       ├── Dockerfile                # verifier: FROM evoeval/evoeval@sha256:47479ef7…
│       ├── test.sh                   # sanitize.py --eof + evoeval.evaluate → reward
│       ├── isolated_evaluate.py      # evoeval.evaluate with the tested code isolated
│       └── data/EvoEval_difficult.jsonl
└── …
```

Adapter code:

```
src/evoeval-autoadapter-v2/
├── README.md
├── adapter_metadata.json
├── parity_experiment.json
├── pyproject.toml
├── uv.lock
├── run_evoeval-autoadapter-v2.yaml
└── src/evoeval_autoadapter_v2/
    ├── __init__.py
    ├── adapter.py                    # loads the data, writes the tasks
    ├── main.py                       # CLI
    └── task-template/                # the files above, with placeholders
```

## Run Evaluation / Harness

`-a` and `-m` set the agent and its model. The verifier needs no keys. Each task builds two images (the agent's and the verifier's); the verifier image comes from Docker Hub (`evoeval/evoeval`, about 175 MB compressed).

### Running with Datasets Registry

```bash
# Oracle (reference solutions)
harbor run -d evo-eval/evoeval-autoadapter-v2 -a oracle

# An agent and model
harbor run -d evo-eval/evoeval-autoadapter-v2 -a <agent_name> -m "<model_name>"
```

### Using Job Configurations

```bash
# From the repository root, after generating the tasks (see Usage)
harbor run -c src/evoeval-autoadapter-v2/run_evoeval-autoadapter-v2.yaml               # oracle
harbor run -c src/evoeval-autoadapter-v2/run_evoeval-autoadapter-v2.yaml -a <agent> -m "<model>"

# Or with the local dataset path
harbor run -p datasets/evoeval-autoadapter-v2 -a <agent> -m "<model>"

# Resume a job
harbor job resume -p jobs/<job_name>
```

### Running Individual Trial

```bash
harbor trial start -p datasets/evoeval-autoadapter-v2/difficult-7                      # oracle
harbor trial start -p datasets/evoeval-autoadapter-v2/difficult-7 -a <agent> -m "<model>"
```

## Usage: Create Task Directories

```bash
cd src/evoeval-autoadapter-v2
uv run evoeval-autoadapter-v2 --output-dir ../../datasets/evoeval-autoadapter-v2
```

Flags:
- `--output-dir`: where to write the tasks (default `datasets/evoeval-autoadapter-v2` at the repository root).
- `--task-ids`: only these problems (`EvoEval/7`, `difficult-7` or `7`). Default: all 100.
- `--limit N`: only the first N problems (by number). Default: all 100.
- `--overwrite`: replace existing task folders.
- `--data-file`: a local copy of `EvoEval_difficult.jsonl.gz` (v0.1.0) instead of the download.

## Comparison with Original Benchmark (Parity)

EvoEval gets its answers from one model call per problem and has no agent, so parity runs the same standard agent on both sides: Harbor's codex agent (`codex@0.172.0`) with `deepseek-v4.1-flash` through an OpenAI-compatible endpoint (served as `deepseek-v4-1-flash-261017`). The original side is EvoEval itself with the model call replaced by the agent: the fork [MrLYG/evoeval, branch `harbor-parity-v2`](https://github.com/MrLYG/evoeval/tree/harbor-parity-v2) (commit `5e8d047`) loads the problems with EvoEval's loader, builds EvoEval's API-model prompt (plus the one added line), runs codex in the same sandbox image with the same network rule, and scores all 100 answers with EvoEval's `tool/sanitize.py --eof` and `evoeval.evaluate` in EvoEval's image. The Harbor side runs the generated tasks. Both sides use the scoring changes listed in Notes & Caveats. All 100 tasks, 3 runs per side.

| Agent | Model | Metric | Runs | Dataset Size | Original (mean ± SEM) | Harbor (mean ± SEM) |
|-------|-------|--------|------|--------------|-----------------------|---------------------|
| codex@0.172.0 | deepseek-v4-1-flash-261017 | pass@1 (%) | 3 | 100 (100%) | 55.00 ± 1.00 | 55.33 ± 0.88 |

Runs: original 53.0, 56.0, 56.0; Harbor 55.0, 54.0, 57.0. The run ranges overlap, so the two sides match. The oracle scores 100/100 on all 100 tasks.

Additional (not parity): EvoEval's published GPT-4 and GPT-4-Turbo samples (release v0.1.0) score 52.0 and 50.0 with this adapter's scorer, the numbers of the paper's Table 2.

Original side (in the fork, from its root; see its `harbor/README.md`):

```bash
HARBOR='uvx --python 3.12 --from harbor[daytona,adapter]==0.27.0 harbor'
RUN=codex-deepseek-v4.1-flash-run1
uv run --no-project --python 3.12 --with wget --with tempdir --with appdirs \
  python harbor/agent_generate.py run --dataset EvoEval_difficult --work runs/work \
  --job-name $RUN --harbor "$HARBOR" -- \
  -a codex -m openai/deepseek-v4.1-flash --ak version=0.172.0 -e daytona -n 14
uv run --no-project --python 3.12 --with wget --with tempdir --with appdirs \
  python harbor/agent_generate.py collect --dataset EvoEval_difficult --work runs/work \
  --job-name $RUN --root runs/samples
uv run --no-project --python 3.12 --with "harbor[daytona]==0.27.0" \
  python harbor/score_in_image.py --dataset EvoEval_difficult \
  --samples runs/samples/EvoEval_difficult/$RUN
```

Harbor side (from this repository's root, after generating the tasks):

```bash
harbor run -p datasets/evoeval-autoadapter-v2 -a codex -m openai/deepseek-v4.1-flash \
  --ak version=0.172.0 -e daytona -n 14
```

Links: [EvoEval](https://github.com/evo-eval/evoeval) · [original-side fork](https://github.com/MrLYG/evoeval/tree/harbor-parity-v2) · [adapter PR](https://github.com/harbor-index/adapter-automation/pull/20) · [dataset PR](https://github.com/harbor-framework/harbor-datasets/pull/331) · [parity results](https://huggingface.co/datasets/kendx/parity-experiments/discussions/1)

## Notes & Caveats

- **Answer in a file.** EvoEval scores the text reply of a model. Here the agent saves its code to `/workspace/solution.py`, and that file takes the place of the reply: EvoEval's `sanitize.py --eof` then keeps the prompt's imports and the target function only, as it does for a reply. So imports or helper functions that the answer defines *outside* the target function are dropped, as in EvoEval. The one added sentence in the instruction says where to save the file. Both parity sides use the same instruction and file. This does not change how an answer is scored.
- **Tested code isolated from the expected outputs.** EvoEval runs the tested function in a forked process that also holds the expected outputs. So the tested code can reach the expected outputs in its own process memory and return them without solving the problem; we checked that such an answer gets pass@1 = 1.0 from EvoEval's own scorer. `tests/isolated_evaluate.py` closes this hole and keeps everything else of `evoeval.evaluate`: the same inputs, ground truth, time limits, 4 GB guard, stop at the first failing input, special checkers and equality. The tested function runs in a fresh interpreter as an unprivileged user and only sends its outputs back. The trusted process compares them with EvoEval's own functions. Both parity sides use it. Only answers that return outputs they did not compute change their score.
- **Floats compared with the same number of values.** EvoEval's `is_equal` treats an empty list as a list of floats and compares floats with `np.allclose`, which broadcasts. So `[]` equals any float, a float equals `[]`, and `0.5` equals `[0.5, 0.5, 0.5]`. For EvoEval/4, whose expected outputs are all floats, a function that only returns `[]` gets pass@1 = 1.0 from EvoEval's scorer. `tests/isolated_evaluate.py` compares floats only when both sides hold the same number of values. Everything else in `is_equal` is unchanged. Both parity sides use this rule.
- **Same verdicts for honest answers.** With both changes, EvoEval's unchanged scorer and `tests/isolated_evaluate.py` give the same status and the same failing input on 500 answers: the published GPT-4, GPT-4-Turbo and ChatGPT samples and the references for all 100 problems, and 100 codex answers from a parity run. The comparison is in the parity upload (`oracle/scorer_check/`).
- **Unusable answers.** EvoEval always has a reply to score. A missing `/workspace/solution.py` is scored like an empty reply (0). So is a file that `sanitize.py` cannot read, such as bytes that are not UTF-8: EvoEval's `sanitize.py` would stop the whole evaluation on it.
- **Network.** The agent has no network except its model endpoint (`[agent] network_mode = "no-network"`), like the model in EvoEval. The verifier has no network.
- **Workers.** EvoEval evaluates with `cpu_count() // 2` worker processes by default. In containers `cpu_count()` reports the host's CPUs. The verifier scores one problem with one worker (`--parallel 1`). The original side of parity used `--parallel 2` on 4 CPUs. Running more workers than CPUs makes slow problems fail their time limits.
- **Known issues in the data (kept as they are).** EvoEval issue [#2](https://github.com/evo-eval/evoeval/issues/2) reports problems in Difficult with ambiguous text or questionable tests: EvoEval/1, 3, 14, 22, 23. For EvoEval/32 and EvoEval/73 the authors confirm that the reference solution is wrong. The expected outputs come from the reference solutions, so the oracle passes all 100 tasks, and an answer that follows the text instead of the reference can fail these problems, in EvoEval as here. The tasks and tests are unchanged.
- **Time limits.** The time limits are EvoEval's: each input may take max(1 s, 4 × the reference's time on that input), measured in the same container. EvoEval has no agent time limit (it makes one model call per problem). The agent timeout here is 1800 s (set by this adapter); "Parity run details" below gives how many trials reached it.
- **Scorer errors.** If the scorer itself breaks (not the answer), `tests/test.sh` exits with an error and writes no reward, so Harbor reports the trial as an error and it can be run again. It never turns such a failure into a score of 0.
- **Parity run details.** No trial reached the 1800 s agent limit in the 10-task sanity check; in the final runs one trial per side did (run 1). Codex sometimes stopped after the model hit its output limit (Harbor 2, 2, 3; original 2, 1, 1 trials); such trials are scored with whatever answer file exists, on both sides. The agent cannot reach the web, but it can reach the model endpoint: in run 1, one Harbor trial and three original-side trials asked other models through it (all four scored 0). Per-run details are in `parity_experiment.json`.
- **Resources.** Agent sandbox 1 CPU / 4 GB; verifier 1 CPU / 4 GB (EvoEval limits the tested code to 4 GB of address space). These values are not from the paper (it states none); they are set by this adapter.

## Installation / Prerequisites

- [Harbor](https://github.com/harbor-framework/harbor) (`uv tool install harbor`; parity used 0.27.0).
- Docker, or a cloud sandbox provider supported by Harbor (parity used Daytona: `DAYTONA_API_KEY`).
- The model key of your agent (for example `OPENAI_API_KEY` and `OPENAI_BASE_URL` for codex). The verifier needs no key.
- To generate the tasks: Python 3.11+ and uv:
  ```bash
  cd src/evoeval-autoadapter-v2
  uv sync
  ```

## Troubleshooting

- **Verifier image pull fails:** the verifier is built `FROM evoeval/evoeval@sha256:47479ef7…` on Docker Hub; retry, or log in to Docker Hub if you hit its pull rate limit.
- **Slow problems fail on time limits in your own runs of EvoEval:** pass `--parallel` with at most half of the CPUs that your container really has (see Notes & Caveats).
- **Verifier logs:** `jobs/<job>/<trial>/verifier/` holds the answer before and after `sanitize.py` (`answer.py`, `answer_sanitized.py`), `evaluate.log`, and `evoeval_result.json` with EvoEval's status and the first failing inputs.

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

This adapter is developed and maintained by Yuangang Li (liyuangang66@gmail.com). The EvoEval benchmark, its data, scorer and evaluation image are by Chunqiu Steven Xia, Yinlin Deng and Lingming Zhang.

**Issues and Contributions:**
- Submit issues and pull requests to the [Harbor adapters repository](https://github.com/harbor-framework/adapters).
