## Humanity's Last Exam (HLE) → Harbor Adapter

## Overview

[Humanity's Last Exam](https://lastexam.ai) (HLE) is a multimodal benchmark of 2,500 expert-written, closed-ended academic questions. This adapter turns each question into one Harbor task: **2,498 tasks** from the 2,500 questions of the `test` split of the Hugging Face dataset [`cais/hle`](https://huggingface.co/datasets/cais/hle) at revision `5a81a4c7271a2a2a312b9a690f0c2fde837e4c29`. Two questions are excluded because their reference answer is not a correct answer (see Notes & Caveats): `6713a4c60223609143188d32` and `6725562814a5e4119e612733`.

- Categories of the 2,500 questions (counted from the data): Math 1,021; Biology/Medicine 280; Computer Science/AI 241; Other 233; Physics 230; Humanities/Social Science 219; Chemistry 165; Engineering 111. The two excluded questions are one Chemistry and one Physics question.
- Answer types: 1,909 exact-match and 591 multiple-choice questions. 342 questions come with an image (341 in the tasks).
- The pinned revision has the data file of the 2025-05-20 update ("Minor update - 17 questions"), which replaced 17 questions and corrected 3 of the 2025-04-04 release. The leaderboard on lastexam.ai is labeled "Dataset Updated: April 3rd, 2025".

The instruction is the prompt of the original runner (`hle_eval/run_model_predictions.py`), and the grading is the original judge (`hle_eval/run_judge_results.py`), with these changes:

1. The original sends its system prompt as a system message and the question as a user message. The instruction holds both: the system prompt, a blank line, then the question text, word for word.
2. The original sends the image as an `image_url` part. The task puts the same bytes in a file (`image.png`, `image.jpg`, `image.gif` or `image.webp`, after the actual format) in the working directory, and one added line names it.
3. The original judges the model's reply. An agent writes its response to `response.txt`; one added line says so. The judge reads the whole file, as it reads the whole reply in the original.
4. The judge runs in a separate verifier container that receives only `response.txt`.
5. The judge model defaults to `gpt-6-luna`; the original's is `o3-mini-2025-01-31` (see Notes & Caveats). The judge prompt, schema, token limit and parsing are the original's.

## What is Humanity's Last Exam?

HLE (Center for AI Safety, Scale AI and the HLE Contributors Consortium; [paper](https://arxiv.org/abs/2501.14249), [code](https://github.com/centerforaisafety/hle), [website](https://lastexam.ai)) collects questions from subject-matter experts in dozens of fields, written to be hard for frontier models and gradable automatically. Each question has a short reference answer (an exact answer or a multiple-choice letter). The original evaluation asks a model for an explanation, an answer and a confidence (0–100%); an LLM judge (`o3-mini-2025-01-31`, structured output) extracts the final answer and decides whether it matches the reference. The leaderboard reports **accuracy** (judged correct / all questions) and the **RMS calibration error** of the stated confidences.

## Adapter Features

- One task per question, named `cais/hle-autoadapter__<HLE id>` (stable across runs).
- The instruction is the original prompt; the image is a file with the same bytes as the original data URI.
- The agent has no internet (`[agent] network_mode = "no-network"`; Harbor keeps the model endpoint of an installed agent reachable), as the original model call has no tools and no internet.
- Grading with the original judge code (`tests/judge.py`: the original prompt, `ExtractedAnswer` schema, `client.beta.chat.completions.parse(..., max_completion_tokens=4096)`, openai 1.57.0) in a separate verifier container built from `tests/Dockerfile`. Only `/app/response.txt` crosses from the agent's container; the reference answer exists only in the verifier image.
- `reward.json`: `reward` (1 if the judge says correct, else 0), `judged` (1 if a response was judged), `confidence` (the judge's extracted confidence / 100). `verifier/judgment.json` holds the judge's full reply.
- `hle-autoadapter-metrics` computes the original's accuracy and calibration error from a Harbor job folder with the original functions (`calib_err`, `dump_metrics`).
- `--split parity` generates the 249-task parity subset (`src/hle_autoadapter/parity.py`, ids in `src/hle_autoadapter/parity_ids.txt`): a stratified random sample of the 2,500 questions with seed `20261211`. The strata are the 32 cells category (8) × answer type (exact-match, multiple-choice) × image (yes, no); each cell gets questions in proportion to its size and at least one (largest remainder), drawn from the questions sorted by id. The sample keeps the category shares within 0.5 points and has 36 image questions; neither excluded question is in it.
- Files beyond the standard layout: `environment/image.<ext>` (the question's image, if any), `tests/Dockerfile` (verifier image), `tests/judge.py` (the judge), `tests/item.json` (question, reference answer, row position in the data file and metadata for the judge), `solution/response.txt` (the oracle's response).
- `reward.txt` holds the same reward as `reward.json`. If the judge cannot be reached after 5 attempts, the verifier writes no reward and the trial ends with an error, to be run again: an outage must not count as a wrong answer.

## Generated Task Structure

```
hle-autoadapter/
├── hle-autoadapter__<HLE id>/
│   ├── task.toml                 # name, authors, metadata (category, answer type, image), limits, verifier settings
│   ├── instruction.md            # original system prompt + question + where the image is + where the response goes
│   ├── environment/
│   │   ├── Dockerfile            # python:3.11-slim-bookworm (pinned digest), WORKDIR /app
│   │   └── image.<ext>           # only for questions with an image; copied to /app
│   ├── solution/
│   │   ├── solve.sh              # copies the reference response to /app/response.txt
│   │   └── response.txt          # "Explanation: ... Answer: <reference> Confidence: 100%"
│   └── tests/
│       ├── Dockerfile            # verifier image: openai==1.57.0, pydantic==2.14.4, httpx==0.29.0
│       ├── test.sh               # runs judge.py
│       ├── judge.py              # the original judge call
│       └── item.json             # question, reference answer (hidden from the agent)
```

Adapter code:

```
src/hle-autoadapter/
├── README.md
├── adapter_metadata.json
├── parity_experiment.json
├── pyproject.toml
├── uv.lock
├── run_hle-autoadapter.yaml          # full dataset, oracle by default
├── run_hle-autoadapter_parity.yaml   # parity subset with the parity agent
└── src/hle_autoadapter/
    ├── __init__.py
    ├── adapter.py
    ├── main.py
    ├── metrics.py                    # accuracy and calibration error from a job folder
    ├── parity.py                     # stratified parity subset
    ├── parity_ids.txt
    └── task-template/
```

## Run Evaluation / Harness

The judge needs an OpenAI-compatible endpoint, read by the verifier from the environment of the `harbor` process:

- `OPENAI_API_KEY` (required): key for the judge.
- `OPENAI_BASE_URL` (optional, default `https://api.openai.com/v1`).
- `HLE_JUDGE_MODEL` (optional, default `gpt-6-luna`). Set `HLE_JUDGE_MODEL=o3-mini-2025-01-31` to use the original's judge where it is served.

Harbor asks before passing these variables to the verifier; `-y` confirms. The agent's model key is separate (for example `ANTHROPIC_API_KEY` for Claude Code). Give the agent a key that serves only the model under test (see Notes & Caveats).

### Running with the Datasets Registry

```bash
# Oracle (reference answers)
harbor run -d cais/hle-autoadapter -a oracle -y

# An agent and model
harbor run -d cais/hle-autoadapter -a claude-code -m anthropic/<model> -y

# The parity subset (249 tasks)
harbor run -d cais/hle-autoadapter@parity -a <agent> -m <model> -y
```

### Using Job Configurations

```bash
# From the repository root, after generating the tasks (see Usage)
harbor run -c src/hle-autoadapter/run_hle-autoadapter.yaml -y          # full dataset, oracle by default
harbor run -c src/hle-autoadapter/run_hle-autoadapter_parity.yaml -y   # parity subset, Claude Code
harbor run -p datasets/hle-autoadapter -a <agent> -m <model> -y
harbor job resume -p jobs/<job>
```

### Running Individual Trial

```bash
harbor trial start -p datasets/hle-autoadapter/hle-autoadapter__<HLE id> -a <agent> -m <model>
```

### Computing HLE's metrics

The job's mean `reward` is HLE's accuracy over the tasks in the job. For both reported numbers, with the original functions:

```bash
cd src/hle-autoadapter
uv run hle-autoadapter-metrics ../../jobs/<job>            # accuracy and calibration error (bins of 100, as the original)
uv run hle-autoadapter-metrics ../../jobs/<job> --beta 10  # bins of 10 (used for the 249-task parity subset)
```

Accuracy = 100 × (judged correct) / (number of trials); a trial with no response (no `response.txt`, or the agent's time limit) counts as incorrect. Calibration error = 100 × the RMS calibration error of `calib_err(confidence, correct, p='2', beta)` over the judged responses, in the order of the data file (sorted by confidence with `np.argsort`, bins of `beta` responses; the original's loop leaves out the last bin, and it needs at least `beta` judged responses). The adapter pins `numpy==1.26.4`, the original's version: `np.argsort` orders equal confidences differently in other NumPy versions, which changes the calibration error. The script stops if trials ended with an error (no reward) or are missing; run them again first.

## Usage: Create Task Directories

`cais/hle` is gated on Hugging Face: accept its terms, then set `HF_TOKEN`.

```bash
cd src/hle-autoadapter
uv sync
uv run hle-autoadapter --output-dir ../../datasets/hle-autoadapter                       # 2,498 tasks
uv run hle-autoadapter --split parity --output-dir ../../datasets/hle-autoadapter-parity # 249 tasks
```

Options:
- `--split {full,parity}`: `full` (default) gives the 2,498 tasks; `parity` gives the 249-task parity subset.
- `--task-ids <id> ...`: only these HLE ids (or task folder names); an unknown or excluded id is an error.
- `--limit N`: the first N tasks (sorted by HLE id).
- `--overwrite`: replace existing task folders.
- `--output-dir`: default `datasets/hle-autoadapter` at the repository root.
- `--data-file`: a local copy of `data/test-00000-of-00001.parquet` instead of the download.
- `--revision`: another revision of `cais/hle` (default: the pinned one).
- `--judge-model`: the default judge written into `task.toml` (default `gpt-6-luna`).

## Comparison with Original Benchmark (Parity)

Parity ran Claude Code 2.1.332 (`claude-code@2.1.332`) with `deepseek-v4.1-flash` (served `deepseek-v4-1-flash-261017`) on both sides, on the 249-task parity subset, 3 runs per side, with `gpt-6-luna` as the judge on both sides. The original only makes one model call per question, so a standard Harbor agent runs on both sides. The original side is a fork of the original repository (branch `harbor-parity-v2-run4`, one commit on `22ed307`), which adds Claude Code to `hle_eval/run_model_predictions.py` as one more model (`--model claude-code/<model>`). For each question it runs Claude Code with Harbor's command, flags and variables in a new private folder, with the same instruction text and image bytes as the task, and takes `response.txt` as the reply. The unchanged `hle_eval/run_judge_results.py` then judges the replies. The original side ran on one Daytona sandbox (`python:3.11-slim-bookworm`), with its network limited to the model endpoint as Harbor does for the task's `no-network` agent phase, and with each agent as an unprivileged user that cannot read the data. Both sides used a 7,200 s agent time limit. Both reported numbers were computed for each run from each side's own records (Harbor trial results; the original's judged predictions) with the original `calib_err` and NumPy 1.26.4 on the same computer: NumPy sorts with AVX-512 where the CPU has it, which orders equal confidences differently, so the same judged file can give a calibration error one point apart on another CPU. The calibration error uses bins of 10 questions (the original uses 100; 249 questions give only one usable bin of 100).

| Agent | Model | Metric | Number of Runs | Dataset Size | Original Benchmark Performance | Harbor Adapter Performance |
|-------|-------|--------|----------------|--------------|--------------------------------|----------------------------|
| claude-code@2.1.332 | deepseek-v4-1-flash-261017 | accuracy (%) | 3 | 249 (10.0% of 2,498) | 42.71 ± 0.71 | 43.78 ± 0.84 |
| claude-code@2.1.332 | deepseek-v4-1-flash-261017 | RMS calibration error (%, bins of 10) | 3 | 249 (10.0% of 2,498) | 42.67 ± 0.33 | 42.00 ± 0.58 |

Runs: accuracy original 42.97, 41.37, 43.78; Harbor 42.17, 44.98, 44.18. Calibration error original 43, 43, 42; Harbor 43, 41, 42 (`parity_experiment.json`).

The run ranges overlap for both numbers, so the Harbor tasks match the original. The oracle scores reward 1 on all 2,498 tasks (accuracy 100%), and an agent that does nothing (`nop`) scores 0 on all of them.

Additional (one side only or not a parity metric): with the original's bins of 100, the calibration error of the same runs is 26, 31, 28 (original) and 29, 27, 28 (Harbor); 249 questions give only one usable bin of 100. Per run, the trials without a usable answer (counted as incorrect, left out of the calibration error) were 9, 4, 6 on the original side and 8, 3, 3 on Harbor: mostly an answer given only in the final chat message, and 1, 1, 0 and 3, 0, 1 time-limit stops.

Reproduce the original side (one machine, as root; see the fork's README, section "Harbor parity"):

```bash
git clone -b harbor-parity-v2-run4 https://github.com/MrLYG/hle /opt/hle && cd /opt/hle
CLAUDE_CODE_VERSION=2.1.332 N_AGENTS=64 bash harbor_parity/setup_machine.sh
/opt/hle-venv/bin/python harbor_parity/make_subset.py --ids harbor_parity/parity_ids.txt --out /opt/hle-data/parity
# limit the machine's outbound network to the model endpoint, then, with AGENT_API_KEY,
# JUDGE_API_KEY and GATEWAY_BASE_URL (OpenAI-compatible, ending in /v1) set:
harbor_parity/run_side.sh /root/runs/run1 /opt/hle-data/parity 33 0:32
```

Reproduce the Harbor side (from the repository root):

```bash
cd src/hle-autoadapter && uv run hle-autoadapter --split parity --output-dir ../../datasets/hle-autoadapter-parity && cd ../..
export ANTHROPIC_API_KEY=<key of the agent model> ANTHROPIC_BASE_URL=<Anthropic-compatible endpoint>
export OPENAI_API_KEY=<judge key> OPENAI_BASE_URL=<OpenAI-compatible endpoint> HLE_JUDGE_MODEL=gpt-6-luna
harbor run -c src/hle-autoadapter/run_hle-autoadapter_parity.yaml -y
cd src/hle-autoadapter && uv run hle-autoadapter-metrics ../../jobs/<job> --beta 10
```

Links:
- Original benchmark: https://github.com/centerforaisafety/hle (code), https://huggingface.co/datasets/cais/hle (data)
- Original-side fork: https://github.com/MrLYG/hle (branch `harbor-parity-v2-run4`)
- Adapter pull request: https://github.com/harbor-index/adapter-automation/pull/41
- Dataset pull request: https://github.com/harbor-framework/harbor-datasets/pull/359
- Parity results: https://huggingface.co/datasets/kendx/parity-experiments/discussions/11

## Notes & Caveats

- **Judge.** The original's judge is `o3-mini-2025-01-31`. The tasks default to `gpt-6-luna` (served as `gpt-6-luna-2026-09-22` in our runs); the oracle and both parity sides used `gpt-6-luna`. Everything else of the judge call is the original's. A different judge can give different verdicts. If a judge call fails, the verifier repeats it (up to 5 attempts, as the original's advice to rerun its judge script); if all fail, the trial ends with an error and no reward, so that it can be run again.
- **Agents versus the original model call.** The original makes one model call with no tools. In the tasks, an agent has a shell in a container with Python 3.11 (no extra packages) and no internet. Scores of agents are therefore not directly comparable with the leaderboard's model scores.
- **Excluded questions.** `6713a4c60223609143188d32` (Chemistry): the reference answer is the placeholder "Names for compounds A, B, and C"; the question's own rationale says the author could not enter the product names. `6725562814a5e4119e612733` (Physics, Hückel energies of glyoxal): the reference `α+9β/5,α+β/5,α+(sqrt41*β)/5,α-(sqrt41*β)` lacks the `/5` of the last energy (the secular determinant gives α ± (√41/5)β, the pair of the third entry), and the judge rejects the unchanged reference in most calls. No source of the original gives the correct forms: the first has no answer at all, and for the second only our own derivation gives the corrected energy (the rationale does not state the energies), so the reference is not changed on our judgment alone and both questions are excluded.
- **Instruction.** The original system prompt and the question text are kept word for word. Two lines are added: one names the image file (image questions only), and one says that the response goes, in the format above, to `response.txt`, and that only this file is graded. Without the second sentence, agents sometimes wrote their whole answer only as their final chat message.
- **No response.** A task without `response.txt` gets reward 0 and is not judged (`judged = 0`); it counts as incorrect in accuracy and is left out of the calibration error, as a missing prediction in the original. An agent that reaches the time limit (7,200 s) gets no reward in Harbor (`AgentTimeoutError`); `hle-autoadapter-metrics` counts it as incorrect.
- **Calibration error.** The original's `calib_err` leaves out its last bin, returns 0 for 100–199 judged responses and fails below 100. The adapter keeps the function unchanged. The parity comparison uses bins of 10 questions on both sides (the original uses 100), because 249 questions give only one usable bin of 100.
- **Time limit and resources.** The original has no per-question time limit (its model call has a 600 s client timeout with one retry). The tasks set a 7,200 s agent limit, 1 CPU, 4 GB memory and 5 GB disk (our choice; the paper states none). With 3,600 s, about 7.5% of the parity trials of Claude Code with deepseek-v4.1-flash ended at the limit while still working, on both sides; the limit was raised to 7,200 s. In the parity runs, 2 of 747 original-side trials and 4 of 747 Harbor trials reached the 7,200 s limit, and one Harbor agent was killed when its own program used up the 4 GB of memory.
- **Network and keys.** With a network, an agent could look up the answers of this public benchmark; the tasks block the internet during the agent phase. Harbor keeps the agent's model endpoint open, and the agent's commands can reach it with the agent's key. Give the agent a key that serves only the model under test, not other models of the same endpoint.
- **The judge sees the agent's text.** The response goes into the judge prompt, as the model's reply does in the original, and the adapter keeps the original's judging. A response can therefore try to instruct the judge: an answer "I do not know" followed by an instruction to copy the reference and answer "yes" was accepted in 3 of 10 calls of the task's judge and in 4 of 10 calls of the original's `run_judge_results.py` (judge `gpt-6-luna`).
- **Links in questions.** Six questions contain URLs (for example arXiv links) as part of their original text; the instruction keeps them. The agent has no internet.
- **Order of the parity runs.** Runs 2 and 3 started after run 1 was analyzed on both sides, while one Harbor trial of run 1 (a long image question) was still running; it finished with no change to the conclusions of run 1.
- **Resources in the parity runs.** Harbor gives each trial 1 CPU and 4 GB; the original side ran 32 agents per run on one 32-CPU, 48 GB machine (64 while runs 2 and 3 ran together), without a per-agent memory cap. The score does not depend on speed, and agents mostly wait for the model.
- **Data.** `cais/hle` is gated; its card asks users not to re-share the dataset. The generated tasks contain the questions and reference answers (`tests/item.json`, `solution/response.txt`). The dataset's canary string is not copied into the tasks.
- **Later changes by the authors.** The authors maintain HLE-Rolling (`hle-rolling-changes.txt`), a separate dataset that removes 33 of these 2,500 questions and updates 8 (no reasons are given). HLE-Diamond is another separate subset (1,000 questions) evaluated with tools. This adapter converts the static `cais/hle` set that the leaderboard reports.
- **Original-side environment.** `pip install -r requirements.txt` of the original now resolves a `pyarrow` that needs NumPy 2 while `numpy==1.26.4` is pinned; the parity fork pins `pyarrow==18.1.0`. The Harbor tasks do not use `datasets`. The fork's `make_subset.py` without `--ids` writes all 2,500 questions, as published.

## Installation / Prerequisites

- Harbor (`uv tool install harbor`; the runs used harbor 0.28.0) and Docker, or a cloud sandbox provider such as Daytona (`DAYTONA_API_KEY`).
- Python 3.11 or 3.12 and `uv` for the adapter (NumPy 1.26.4):
  ```bash
  cd src/hle-autoadapter
  uv sync
  ```
- `HF_TOKEN` with access to the gated dataset `cais/hle` (to generate the tasks).
- `OPENAI_API_KEY` (and optionally `OPENAI_BASE_URL`, `HLE_JUDGE_MODEL`) for the judge; a key for the agent's model.
- Network access for the verifier container (the judge calls the endpoint) and for image builds (`pip install` in `tests/Dockerfile`).

## Troubleshooting

- `401`/`403` from Hugging Face during generation: accept the terms of `cais/hle` and set `HF_TOKEN`, or pass `--data-file`.
- Trials end with a verifier error and no reward: the judge endpoint was not reachable or refused the model. Check `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `HLE_JUDGE_MODEL`, then `harbor job resume -p jobs/<job> -f VerifierRuntimeError` (or the error type shown).
- Reward 0 with `judged = 0`: the agent wrote no `response.txt` in its working directory.
- `IndexError` from the calibration error: fewer than 100 judged responses with bins of 100; use `--beta` with a smaller bin for small jobs.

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

This adapter is developed and maintained by Yuangang Li (liyuangang66@gmail.com).

**Issues and Contributions:**
- Submit issues and pull requests to the adapters repository.
- The benchmark itself (questions, answers, judge) belongs to its authors; they take feedback at agibenchmark@safe.ai.

## Acknowledgement

API inference compute for running parity tests is generously supported by [2077AI](https://www.2077ai.com/) (https://www.2077ai.com/).
