# Humanity's Last Exam (HLE) → Harbor Adapter

## Overview

This adapter turns [Humanity's Last Exam](https://github.com/centerforaisafety/hle) (HLE) into Harbor tasks. HLE has 2,500 expert-written, closed-ended questions in mathematics, the sciences, engineering and the humanities; 342 of them come with an image. Each question has one reference answer and is either multiple choice (591) or exact match (1,909).

- **Tasks:** 2,500, one per row of the `test` split of the Hugging Face dataset [`cais/hle`](https://huggingface.co/datasets/cais/hle) at revision `5a81a4c7271a2a2a312b9a690f0c2fde837e4c29` (counted from the data; the paper also reports 2,500). Nothing is excluded.
- **Categories (tasks / with image):** Math 1,021 / 45, Biology/Medicine 280 / 58, Computer Science/AI 241 / 17, Other 233 / 57, Physics 230 / 28, Humanities/Social Science 219 / 26, Chemistry 165 / 64, Engineering 111 / 47.
- **Instruction:** the prompt of the original runner (`hle_eval/run_model_predictions.py`): its system prompt that asks for `Explanation:`, `Answer:` and `Confidence:`, then the question text. Two lines are added: for an image question, the path of the image file, and for every question, the file to write the reply to (`/app/response.txt`).
- **Answer handling:** the whole reply goes to the original LLM judge (`hle_eval/run_judge_results.py`) with the original judge prompt, schema and call. The reward is the judge's verdict (1 = correct, 0 = not).
- **Changes from the original** (details in [Notes & Caveats](#notes--caveats)): an agent in a sandbox answers instead of a single model call; the image is a file; the reply is a file; the judge model of the experiments here is `gemini-2.5-pro`.

## What is Humanity's Last Exam?

HLE ([paper](https://arxiv.org/abs/2501.14249), Nature 649, 2026; [website](https://lastexam.ai)) by the Center for AI Safety, Scale AI and the HLE Contributors Consortium is a multi-modal benchmark at the frontier of human knowledge. Questions were written by subject experts and kept only if frontier models failed them. The original evaluation sends each question once to a model with a fixed answer-format system prompt, without tools or internet access, and lets an LLM judge (`o3-mini-2025-01-31`) decide whether the reply's final answer matches the reference. The paper reports two numbers per model: **accuracy** (share of questions judged correct) and **RMS calibration error** (from the confidence that the model states in its reply).

## Adapter Features

- Generates all 2,500 questions from the pinned dataset revision; `--split parity` gives the 156-task parity set and `--split text-only` the 2,158 questions without an image.
- Agent sandbox: Python 3.11.16 with the pinned packages that the HLE authors list for evaluations with a code sandbox (`docs/requirements-tools.txt` of the original repository). No internet in the agent phase (`[agent] network_mode = "no-network"`; Harbor keeps only the model endpoint of an installed agent reachable).
- Grading in a separate verifier sandbox: the agent's `/app/response.txt` is the only file it receives. The verifier installs pinned judge dependencies (`openai==1.57.0`, as in the original `requirements.txt`) and runs the original judge call.
- `reward.json` holds `reward` (= `correct`, 0 or 1), `correct` and the judge's extracted `confidence`, so the original's calibration error can be computed.
- `hle-autoadapter-metrics` computes HLE's accuracy and calibration error from job folders with the original's `dump_metrics` and `calib_err` code.
- Files beyond the standard layout:
  - `environment/image.<ext>`: the question's image (decoded from the dataset's data URI), copied to `/app/` in the sandbox.
  - `solution/response.txt`: the reference answer in the reply format; `solve.sh` copies it to `/app/response.txt`.
  - `tests/judge.py`: the original judge call (prompt, schema, client settings copied verbatim); `tests/requirements-judge.txt`: its pinned dependencies; `tests/item.json`: the question, the reference answer and the dataset's canary string.
  - `src/hle_autoadapter/metrics.py`: the metrics script; `src/hle_autoadapter/parity_ids.txt`: the IDs of the parity set; `run_hle-autoadapter_parity.yaml`: the parity run config.

## Generated Task Structure

```
hle-autoadapter/
├── hle-autoadapter-<hle_id>/
│   ├── task.toml                 # name cais/hle-autoadapter-<hle_id>, limits, judge settings
│   ├── instruction.md            # system prompt + question (+ image path) + answer file
│   ├── environment/
│   │   ├── Dockerfile            # python:3.11.16-slim + pinned packages
│   │   └── image.<ext>           # only for image questions
│   ├── solution/
│   │   ├── solve.sh              # copies response.txt to /app/response.txt
│   │   └── response.txt          # reference answer in the reply format
│   └── tests/
│       ├── test.sh               # installs the judge dependencies, runs judge.py
│       ├── judge.py              # original HLE judge call
│       ├── requirements-judge.txt
│       └── item.json             # question, reference answer (hidden from the agent)
```

The adapter package:

```
src/hle-autoadapter/
├── README.md
├── adapter_metadata.json
├── parity_experiment.json
├── pyproject.toml
├── uv.lock
├── run_hle-autoadapter.yaml
├── run_hle-autoadapter_parity.yaml
└── src/hle_autoadapter/
    ├── __init__.py
    ├── adapter.py
    ├── main.py
    ├── metrics.py
    ├── parity_ids.txt
    └── task-template/
        ├── task.toml
        ├── instruction.md
        ├── environment/Dockerfile
        ├── solution/solve.sh
        └── tests/{test.sh, judge.py, requirements-judge.txt}
```

## Run Evaluation / Harness

The verifier calls an LLM judge. Before the first run, set the judge's key and endpoint: `OPENAI_API_KEY`, `OPENAI_BASE_URL` (default `https://api.openai.com/v1`) and `HLE_JUDGE_MODEL` (default `o3-mini-2025-01-31`, the original judge; the oracle and parity experiments used `gemini-2.5-pro`). `-a` and `-m` set only the agent and its model, not the judge. The registry holds all 2,500 tasks.

### Running with Datasets Registry

```bash
export OPENAI_API_KEY=...            # judge
export HLE_JUDGE_MODEL=gemini-2.5-pro   # optional; default o3-mini-2025-01-31

# Oracle (reference answers)
harbor run -d cais/hle-autoadapter -e daytona

# An agent and model, e.g. the parity setting
harbor run -d cais/hle-autoadapter -a claude-code -m deepseek-v4.1-flash --ak version=2.1.334 -e daytona

# The 156-task parity set
harbor run -d cais/hle-autoadapter@parity -a <agent> -m "<model>"
```

### Using Job Configurations

```bash
# Oracle on all tasks (from the repository root, after generating datasets/hle-autoadapter)
harbor run -c src/hle-autoadapter/run_hle-autoadapter.yaml

# Parity setting on the parity set (after generating datasets/hle-autoadapter-parity)
harbor run -c src/hle-autoadapter/run_hle-autoadapter_parity.yaml

# Or a locally generated dataset path
harbor run -p datasets/hle-autoadapter -a <agent> -m "<model>"

# Resume a job (rerun trials that ended with sandbox errors)
harbor job resume -p jobs/<job-name> -f SandboxBuildFailedError
```

HLE reports accuracy and calibration error. Harbor's mean reward equals the accuracy when every trial has a reward; to get both numbers as the original computes them:

```bash
cd src/hle-autoadapter
uv run hle-autoadapter-metrics ../../jobs/<job-name> --n <number of tasks in the set> [--bin-size 100] [--ids-file <IDs in dataset order>]
```

With the original bin size of 100 the calibration error needs at least 200 judged tasks; the parity runs used `--bin-size 10` (see Notes & Caveats).

### Running Individual Trial

```bash
harbor trial start -p datasets/hle-autoadapter/hle-autoadapter-<hle_id> -a oracle
harbor trial start -p datasets/hle-autoadapter/hle-autoadapter-<hle_id> -a <agent> -m "<model>"
```

## Usage: Create Task Directories

`cais/hle` is gated: accept its terms on Hugging Face and set `HF_TOKEN`.

```bash
cd src/hle-autoadapter
uv sync
uv run hle-autoadapter --output-dir ../../datasets/hle-autoadapter                 # all 2,500 tasks
uv run hle-autoadapter --split parity --output-dir ../../datasets/hle-autoadapter-parity   # 156 tasks
uv run hle-autoadapter --split text-only --output-dir ../../datasets/hle-autoadapter-text  # 2,158 tasks
```

Options:

- `--output-dir` — where to write the tasks (default `datasets/hle-autoadapter` at the repository root).
- `--split` — `full` (default, 2,500 tasks), `parity` (156 tasks, the IDs in `src/hle_autoadapter/parity_ids.txt`), `text-only` (2,158 tasks).
- `--task-ids` — only these questions (HLE IDs or task folder names).
- `--limit` — only the first N tasks after the other filters.
- `--overwrite` — replace existing task folders.
- `--data-file` — a local copy of `data/test-00000-of-00001.parquet` instead of the download.

## Comparison with Original Benchmark (Parity)

Parity runs the same agent on both sides: Claude Code 2.1.334 with `deepseek-v4.1-flash` (served as `deepseek-v4-1-flash-261017`), on the 156-task parity set, 5 runs per side; both sides are judged by `gemini-2.5-pro` with the original judge call. The original side is a fork of the original repository ([MrLYG/hle, branch `harbor-parity-v2`](https://github.com/MrLYG/hle/tree/harbor-parity-v2)): `hle_eval/run_model_predictions.py --agent claude-code` answers each question with Claude Code in a Daytona sandbox built from the same Dockerfile, with the same instruction text, install commands, command line, environment, network rule and time limit as Harbor's `claude-code` agent; `hle_eval/run_judge_results.py` scores the replies unchanged except for the question subset and the calibration bin size. The original evaluates models with one API call and has no agent, so a standard Harbor agent was added to it (guide Scenario 2); Claude Code is a Harbor built-in agent that the HLE authors also use as a harness for their tool evaluations, and it served this model through the gateway's Anthropic-format endpoint.

The parity set (`--split parity`, IDs in `src/hle_autoadapter/parity_ids.txt`) is a stratified sample of 156 of the 2,500 tasks (the size for a 10 % margin of error at 99 % confidence): each category × (image or text-only) stratum gets tasks in proportion to its size and at least one, drawn with a fixed seed (`select_parity_ids(seed=20261202)` in `adapter.py`). It has 22 image and 134 text-only tasks, 37 multiple choice and 119 exact match. Metrics: accuracy (the original's headline, = mean reward) and the RMS calibration error, both from the original's `dump_metrics` code; the calibration error uses bins of 10 instead of 100 on both sides because the set has 156 tasks (see Notes & Caveats).

| Agent | Model | Metric | Runs | Dataset Size | Original (mean ± SEM) | Harbor (mean ± SEM) |
|-------|-------|--------|------|--------------|-----------------------|---------------------|
| claude-code@2.1.334 | deepseek-v4.1-flash | Accuracy (%) | 5 | 156 (6.2 % of 2,500) | 43.72 ± 0.59 | 42.57 ± 0.66 |
| claude-code@2.1.334 | deepseek-v4.1-flash | RMS calibration error (%, bins of 10) | 5 | 156 (6.2 % of 2,500) | 42.40 ± 0.51 | 44.40 ± 0.75 |

Per-run scores (runs 1–5): accuracy original 44.87, 42.31, 44.23, 44.87, 42.31, Harbor 42.95, 42.31, 41.67, 41.03, 44.87; calibration error original 42, 43, 41, 42, 44, Harbor 43, 44, 47, 45, 43.

Both metrics match: the run ranges overlap (accuracy: original 42.31–44.87, Harbor 41.03–44.87; calibration error: original 41–44, Harbor 43–47). The oracle gets reward 1 on all 2,500 tasks.

Per run, the agent hit the 3,600 s limit in 3, 9, 7, 6, 7 trials on the original side and 3, 7, 7, 6, 6 on the Harbor side; such a trial is graded with whatever reply file it wrote. Judge calls that failed (gateway rate limit) were repeated: the original judge script was rerun until every reply was judged, and on the Harbor side 9 trials of runs 4–5 were graded again with the verifier only (`harbor job regrade`; for 3 trials without a reply file, the verifier judging an empty reply). Runs 4 and 5 were added because after 3 runs the accuracy of the original side spread twice as much as Harbor's (and the reverse for the calibration error); runs 4 and 5 started sandboxes on both sides from a Daytona snapshot built from the same Dockerfile (Harbor `--ek auto_snapshot=true`, fork `--agent_snapshot`).

No results with one side only were run.

Reproduce the Harbor side (from the repository root; keys as in Installation / Prerequisites):

```bash
cd src/hle-autoadapter && uv run hle-autoadapter --split parity --output-dir ../../datasets/hle-autoadapter-parity && cd ../..
export HLE_JUDGE_MODEL=gemini-2.5-pro
harbor run -c src/hle-autoadapter/run_hle-autoadapter_parity.yaml --job-name harbor-run1    # repeat for run2 … run5
cd src/hle-autoadapter && uv run hle-autoadapter-metrics ../../jobs/harbor-run1 --n 156 --bin-size 10
```

Reproduce the original side (fork, branch `harbor-parity-v2`; its README has the setup and a loop over the five runs). One folder per run; the judge runs inside it, because the original judge script writes `judged_<predictions file>.json` into the current folder:

```bash
cd hle_eval
python run_model_predictions.py --dataset cais/hle --revision 5a81a4c7271a2a2a312b9a690f0c2fde837e4c29 \
  --model deepseek-v4.1-flash --agent claude-code --agent_version 2.1.334 --agent_timeout 3600 \
  --question_ids harbor_parity_ids.txt --num_workers 34 \
  --output run1/hle_claude-code_deepseek-v4.1-flash.json --agent_log_dir run1/logs
cd run1 && python ../run_judge_results.py --dataset cais/hle --revision 5a81a4c7271a2a2a312b9a690f0c2fde837e4c29 \
  --question_ids ../harbor_parity_ids.txt --predictions hle_claude-code_deepseek-v4.1-flash.json \
  --judge gemini-2.5-pro --calibration_bin_size 10 --num_workers 50
```

Rerun each command until no question is missing (a sandbox failure leaves no prediction; a failed judge call leaves no judgment). On the Harbor side, a trial whose judge failed 10 times has no reward; grade it again with the verifier only (`harbor job regrade` on a job folder that holds those trials, or, if the agent wrote no reply file, the task with the `nop` agent) and pass that folder after the main job to the metrics script, which takes the later verdict:

```bash
uv run hle-autoadapter-metrics ../../jobs/harbor-run4 ../../jobs/regrade-run4 --n 156 --bin-size 10
```

Links: [original benchmark](https://github.com/centerforaisafety/hle) · [original-side fork, branch harbor-parity-v2](https://github.com/MrLYG/hle/tree/harbor-parity-v2) · [adapter pull request](https://github.com/harbor-index/adapter-automation/pull/24) · [dataset pull request](https://github.com/harbor-framework/harbor-datasets/pull/336) · [parity results](https://huggingface.co/datasets/kendx/parity-experiments/discussions/3)

## Notes & Caveats

**Differences from the original.** Both parity sides use the same changes.

- **An agent answers instead of one model call.** The original sends the prompt once to a model, with no tools. Here an agent (Claude Code in the parity runs) works in a sandbox with a shell and Python and writes its reply to a file. The sandbox follows the HLE authors' own settings for evaluations with a code sandbox: Python 3.11.16, their pinned packages (`docs/requirements-tools.txt`), no internet. Web tools are not given. Scores of agents are not comparable with the paper's model-call numbers.
- **Two added lines in the instruction.** The path of the image file (image questions) and "Write your response in the format above to the file /app/response.txt." The original passes the image inline with the question; here it is the same image, decoded from the dataset's data URI, as a file in `/app/`. An agent must open it (Claude Code reads images with its Read tool).
- **The system prompt and the question are one text.** The original sends the system prompt as a system message and the question as a user message; an agent takes one instruction, so the instruction is the system prompt, a blank line, then the question.
- **Judge model.** The original judge is `o3-mini-2025-01-31`, which is the default of the tasks (`HLE_JUDGE_MODEL`). The model gateway used for the experiments here does not serve it, so the oracle and both parity sides used `gemini-2.5-pro`, a reasoning model with structured outputs that is at least as strong as o3-mini. The judge prompt, schema, token limit and client settings are the original's. With the same fixed answers (reference, empty, missing, unparseable, wrong, partial) the original judge script and the Harbor verifier gave the same verdicts and confidences.
- **Judge errors are retried.** The original reruns its judge script for replies whose judge call failed; the verifier calls the judge again, up to 10 times within the 900 s verifier limit, and otherwise ends the trial with an error (no reward, or a verifier timeout); grade such a trial again with the verifier only (`harbor job regrade`, see the parity section). The verifier runs in a fresh sandbox, so no earlier reward file exists there.
- **An empty or missing reply is judged as an empty reply.** The original judges every reply that the model returned, also an empty one; a reply file that the agent did not write is judged as "" (the judge answers "no", confidence 100).
- **Network.** In the agent phase only the agent's model endpoint is reachable. The agent's own model key is in its environment, so an agent could call other models of its endpoint through its shell; this cannot be blocked for an installed agent. In the parity runs, the agent called the endpoint from its shell in 24 of 780 Harbor trials and 20 of 780 original-side trials (8 and 7 of them asked other models of the gateway). Those trials that asked other models (7 original-side and 8 Harbor trials) were correct in 7 and 6 cases; without them the pooled accuracy is 43.21 % (original) and 42.23 % (Harbor) instead of 43.72 % and 42.56 %. To rule this out, give the agent a key that reaches only its own model.

**Calibration error.** The original computes the RMS calibration error over bins of 100 replies sorted by confidence, and its loop skips the last bin. With fewer than 200 judged replies the result is 0 (and with fewer than 100 its code raises an error). `hle-autoadapter-metrics` uses that code unchanged with the bin size as an option (default 100), under the original's pinned `numpy==1.26.4`, and passes the judgments in dataset order, which is the order of one pass of the original judge script (with tied confidences the bins depend on the order and on the NumPy version; the fork does the same). The parity set has 156 tasks, so both parity sides computed it with bins of 10 instead of 100 (the same change in the original's `run_judge_results.py` of the fork, `--calibration_bin_size 10`): the 140 replies with the lowest confidence form 14 bins and the last 16 replies are skipped, as the original's loop does. These numbers are not comparable with the paper's calibration errors, which use bins of 100 over 2,500 questions.

**Items changed in HLE-Rolling.** The authors keep a separate, gated, updated version (HLE-Rolling). Its change list (`hle-rolling-changes.txt` in the original repository) removes 33 and updates 8 questions of `cais/hle`. This adapter keeps `cais/hle` as published, so these 41 questions are included unchanged. Removed: `6737382a90a20eb348edbe23`, `66fecbff69d5712b5401553e`, `672caa8a948e810916427a4c`, `67008f2afc2c0a4040f1d353`, `66ff35926045e9e64bbc5720`, `670064edbeb5458b701e58b9`, `670079cb5587080e1cf67dce`, `67008a05ad0fee7d7b4efb3c`, `6700497e7c6e32185d473d3e`, `66ff0a666dc4b2ab76a19db9`, `6728be777ed2554b747b3d65`, `6728cbe9a6734ebc93d3adff`, `6728c038c556bb2fdda61dd7`, `6728d1e3a8053eddd7a7f24a`, `6728ec2d5ab07491268f24fe`, `672a27f5d30d6f5584cde73d`, `672a29a8d30d6f5584cde745`, `672a28afb4642f4105e02122`, `672a30472091cee6de17ebd1`, `672a5c2bea4e7fa0183543ae`, `672a26f8b4642f4105e02119`, `672a5ecf541155da3e036094`, `6734968f832777944c775cc4`, `6734989917a9687889930ac9`, `673497b017a9687889930ac4`, `6734956467d2904eebed3a09`, `67371fc1d4a812e865edf21c`, `671de7c204928e6c45fe1dc9`, `67260355aaf7cd419fd01af6`, `67390df48dfa3346e87f711a`, `671f6889490be3e9a159f485`, `67208aa0563d776c82113daa`, `66e9a39f2dad0e536fb92efa`. Updated: `6724970787a3fb903b6a4663`, `6742fe5ea2e78a79e46bb220`, `67396b6ad7c193febc65bb8e`, `6736cec9cad1584306eee714`, `67330f175d26efacb4819f35`, `6721b2171648dda151c2a7f9`, `66ea3d3fa715c6c835b25764`, `66f5db356e132c6b4fd9408b`.

**Limits and resources.** The original has no agent and states no hardware. Agent time limit 3,600 s (set here; the original model call has a 600 s client timeout with one retry); in the parity runs 29 of 780 Harbor trials and 32 of 780 original-side trials reached it. Verifier 900 s (up to 10 judge attempts). 1 CPU, 2 GB memory, 4 GB disk per sandbox (set here; the image with the packages and Claude Code needs about 1.5 GB). Environment build 1,800 s.

**Oracle.** The reference answer, written in the reply format, gets reward 1 on all 2,500 tasks with the judge `gemini-2.5-pro`.

**Question text.** Six questions contain links in their original text: arXiv (`672189d1c98941f2d2d34400`, `6747da64aa7f6182ef02efae`), DOI (`670ebf7239f1dc9b447a9143`, `6724bcf944c2c3be8ba3cf72`) and other web pages (`671567cd87cd585dc9f613db`, `67255f5f8488feffb0078345`). They are kept as they are, because the prompt is the original's; the agent has no internet access.

**Data.** `cais/hle` is gated and its card asks not to re-share the data; its license is MIT. The generated tasks contain the questions and reference answers (in `tests/` and `solution/`), and `tests/item.json` keeps the dataset's canary string.

## Installation / Prerequisites

- Harbor (the runs here used Harbor 0.27.0): `uv tool install harbor`.
- A sandbox provider; the runs here used Daytona (`DAYTONA_API_KEY`).
- Python 3.11 or 3.12 (the metrics use the original's `numpy==1.26.4`) and `uv`; in `src/hle-autoadapter`, `uv sync`.
- `HF_TOKEN` with access to the gated `cais/hle` dataset (only to generate the tasks).
- Judge: `OPENAI_API_KEY`, optionally `OPENAI_BASE_URL` and `HLE_JUDGE_MODEL`, read by the verifier through `[verifier.env]`.
- The agent's own model key (for Claude Code: `ANTHROPIC_API_KEY`, and `ANTHROPIC_BASE_URL` for another endpoint).

## Troubleshooting

- **A trial ends with an error and no reward:** the judge could not be installed or called 10 times in a row (for example a rate limit or an outage of the judge endpoint). It is not a wrong answer; grade it again with the verifier only: `harbor job regrade <job folder with those trials> -p <task folder>` (it keeps the agent's reply), and pass the new job folder after the old one to `hle-autoadapter-metrics`. `harbor job resume -f <error type>` reruns the whole trial, agent included; use it only for sandbox errors.
- **The verifier asks to confirm passing environment variables:** the judge key goes to the verifier through `[verifier.env]`; confirm, or pass `-y`.
- **`hf_hub_download` fails with 401/403:** accept the terms of `cais/hle` on Hugging Face and set `HF_TOKEN`.
- **Calibration error prints 0 or fails for small sets:** the original's `calib_err` uses bins of 100 tasks and skips the last bin; use at least 200 tasks, or a smaller `--bin-size` (the parity runs used 10).

## Citation

```bibtex
@article{phan2025lastexam,
      title = {A benchmark of expert-level academic questions to assess {AI} capabilities},
      author = {{Center for AI Safety} and {Scale AI} and {HLE Contributors Consortium}},
      journal = {Nature},
      volume = {649},
      pages = {1139--1146},
      year = {2026},
      doi = {10.1038/s41586-025-09962-4},
      eprint = {2501.14249},
      archivePrefix = {arXiv},
      primaryClass = {cs.LG},
      url = {https://arxiv.org/abs/2501.14249}
}
```

## Authors & Contributions

This adapter is developed and maintained by Yuangang Li.

**Issues and Contributions:**
- Submit issues and pull requests to the adapters repository.
- Questions about the benchmark itself go to the HLE authors (agibenchmark@safe.ai).

## Acknowledgement

> API inference compute for running parity tests is generously supported by [2077AI](https://www.2077ai.com/) (https://www.2077ai.com/).
