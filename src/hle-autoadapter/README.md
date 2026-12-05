## Humanity's Last Exam → Harbor Adapter

## Overview

This adapter converts **Humanity's Last Exam (HLE)** into Harbor tasks: **2,499 tasks**, one for
each question of the `test` split of [`cais/hle`](https://huggingface.co/datasets/cais/hle)
(revision `5a81a4c7271a2a2a312b9a690f0c2fde837e4c29`), which holds the 2,500 questions that the
paper describes. One question is excluded because its reference answer is not a correct answer
(`6725562814a5e4119e612733`, see Notes & Caveats).

- Tasks: 2,157 text-only and 342 with an image; 1,908 `exactMatch` and 591 `multipleChoice`.
- Categories: Math 1,021; Biology/Medicine 280; Computer Science/AI 241; Other 233;
  Physics 229; Humanities/Social Science 219; Chemistry 165; Engineering 111.
- Instruction: the original system prompt and the question text, word for word. Two lines are
  added: where the image file is (image questions only), and that the response goes to
  `/app/response.txt`.
- Grading: the original judge prompt, response schema and judge call
  (`hle_eval/run_judge_results.py`) score the whole content of `/app/response.txt` against the
  reference answer. A "yes" is checked once more with the same call on the judge's own extracted
  answer. The judge model is configurable; the default is `gpt-6-luna`, because the paper's
  judge `o3-mini-2025-01-31` was not available for these runs (see Notes & Caveats).

Changes from the original, all listed in [Notes & Caveats](#notes--caveats): an agent in a
sandbox answers instead of one chat call (one instruction text instead of a system and a user
message, the image as a file, the answer in a file), the judge model, and the recheck of each
"yes".

## What is Humanity's Last Exam?

[Humanity's Last Exam](https://arxiv.org/abs/2501.14249) (Center for AI Safety, Scale AI and the
HLE Contributors Consortium; Nature 2026) is a benchmark of 2,500 expert-level, closed-ended
questions in over a hundred subjects, written to measure academic capabilities at the frontier.
Each question has one short answer that can be checked: an exact answer or a multiple-choice
letter. The original evaluation ([code](https://github.com/centerforaisafety/hle)) sends each
question to a model in one chat call, then an LLM judge decides whether the response's final
answer matches the reference. It reports **accuracy** (percent correct over all questions) and
the **RMS calibration error** of the confidence that the model states in its response.

## Adapter Features

- One task per HLE question, with stable names `cais/hle-autoadapter__<HLE id>` and folders
  `hle-autoadapter__<HLE id>`.
- Data from the pinned revision of the gated `cais/hle` dataset (needs `HF_TOKEN` with access),
  or from a local copy of its parquet file (`--parquet`).
- Image questions: the image is the file `/app/image.<ext>` in the sandbox (same bytes as the
  original data URL); the instruction names the file.
- No internet for the agent (`network_mode = "no-network"`); an installed agent keeps only its
  model endpoint, as the original solver had no tools or internet.
- Grading in a separate verifier sandbox (a fresh copy of the task image) that receives only
  `/app/response.txt`. The judge key and model are set in `[verifier.env]`, out of the agent's
  reach. The verifier tries a failed judge call up to 4 times before it ends the trial without
  a reward.
- `--split full | text-only | parity` selects the 2,499 tasks, the 2,157 text-only tasks, or
  the 249-task parity set.
- Files beyond the standard layout:
  - `tests/judge.py`: the original judge call (copied unchanged) with file input and output,
    and the recheck of each "yes".
  - `tests/item.json`: question, reference answer, answer type, category, original row number
    and canary string.
  - `solution/response.txt`: the reference answer in the response format, copied by `solve.sh`.
  - `src/hle_autoadapter/metrics.py` (`uv run hle-autoadapter-metrics`): the original accuracy
    and calibration error from Harbor job folders.
  - `run_hle-autoadapter_parity.yaml`: runs the 249-task parity set.
  - `src/hle_autoadapter/isolated_codex.py` and `isolate_launch.py`: `IsolatedCodex`, Harbor's
    `codex` agent with its shell commands cut off from the network and the model key (Notes &
    Caveats). It is the agent of the parity runs on both sides and the recommended way to run
    Codex on these tasks.

## Generated Task Structure

```
hle-autoadapter/
├── hle-autoadapter__<HLE id>/
│   ├── task.toml                 # name, metadata, agent/verifier settings, judge env
│   ├── instruction.md            # system prompt + question + file locations
│   ├── environment/
│   │   ├── Dockerfile            # python:3.11.16-slim (pinned) + judge client venv (/opt/verifier-venv)
│   │   └── image.<ext>           # image questions only
│   ├── solution/
│   │   ├── solve.sh              # writes the reference response
│   │   └── response.txt
│   └── tests/
│       ├── test.sh               # runs judge.py
│       ├── judge.py              # original HLE judge call
│       └── item.json             # question, reference answer, metadata
```

The adapter code:

```
src/hle-autoadapter/
├── .python-version
├── pyproject.toml
├── uv.lock
├── README.md
├── adapter_metadata.json
├── parity_experiment.json
├── run_hle-autoadapter.yaml
├── run_hle-autoadapter_parity.yaml
└── src/hle_autoadapter/
    ├── __init__.py
    ├── adapter.py
    ├── main.py
    ├── metrics.py
    └── task-template/
        ├── task.toml
        ├── instruction.md
        ├── environment/Dockerfile
        ├── solution/solve.sh
        └── tests/{test.sh, judge.py}
```

## Run Evaluation / Harness

The verifier calls an LLM judge. Set these on the host before a run:

| Variable | Purpose |
|---|---|
| `OPENAI_API_KEY` | Key of the judge's OpenAI-compatible API (required). |
| `OPENAI_BASE_URL` | Address of that API (default `https://api.openai.com/v1`). |
| `HLE_JUDGE_MODEL` | Judge model (default `gpt-6-luna`; the paper used `o3-mini-2025-01-31`). |

The agent's own model key is separate and depends on the agent (`-a`, `-m`).

Run agents through `IsolatedCodex` (below), or another agent whose shell commands cannot read
the model key or reach the model endpoint. A plain installed agent gets the key in its
environment, and the task network allows the model host; its shell commands can then call
the endpoint themselves, also with other models it serves, so its scores are not comparable.
`IsolatedCodex` needs a sandbox that lets root create a network namespace and remount `/proc`
(Daytona does; a default Docker container does not); it refuses to start Codex otherwise.

### Running with Datasets Registry

```bash
# Oracle (reference answers)
harbor run -d cais/hle-autoadapter

# Codex through IsolatedCodex (from the repository root, which holds the agent's code)
PYTHONPATH=src/hle-autoadapter/src harbor run -d cais/hle-autoadapter -e daytona \
    -a hle_autoadapter.isolated_codex:IsolatedCodex -m "openai/<model>" --ak version=0.155.1

# The 249-task parity set
PYTHONPATH=src/hle-autoadapter/src harbor run -d cais/hle-autoadapter@parity -e daytona \
    -a hle_autoadapter.isolated_codex:IsolatedCodex -m "openai/<model>" --ak version=0.155.1
```

### Using Job Configurations

```bash
# From the repository root, after generating the tasks (see Usage)
harbor run -c src/hle-autoadapter/run_hle-autoadapter.yaml          # oracle, all 2,499
PYTHONPATH=src/hle-autoadapter/src \
  harbor run -c src/hle-autoadapter/run_hle-autoadapter_parity.yaml # parity agent on the parity set

# Or with a local dataset path
PYTHONPATH=src/hle-autoadapter/src harbor run -p datasets/hle-autoadapter -e daytona \
    -a hle_autoadapter.isolated_codex:IsolatedCodex -m "openai/<model>" --ak version=0.155.1

# Resume an interrupted job, or re-run trials that broke outside the agent (sandbox start)
harbor job resume -p jobs/<job> -f EnvironmentStartTimeoutError

# A trial whose judge call kept failing has no reward: re-run only its verifier on the
# saved response (the agent does not run again), then pass the new trial to the metrics
harbor trial regrade jobs/<job>/<trial> -p datasets/hle-autoadapter -e daytona
```

### Metrics

The reward of a trial is the original verdict: 1 if the judge says the response's final
answer matches the reference, 0 otherwise. Harbor's mean reward is the accuracy over the trials
that have a reward. The original numbers over all tasks come from the metrics script:

```bash
cd src/hle-autoadapter
uv run hle-autoadapter-metrics ../../jobs/<job>            # bins of 100, as the original
uv run hle-autoadapter-metrics ../../jobs/<job> --beta 10  # bins of 10, as in the parity runs
```

- One trial per task. The script stops if a task has several trials, or a trial is unfinished
  or has no reward (`--allow-incomplete` shows the numbers anyway; `--expected-tasks N` also
  checks the number of tasks). A trial re-graded with `harbor trial regrade` replaces its
  source trial: `uv run hle-autoadapter-metrics ../../jobs/<job> --regraded <new trial dir>`.
- Accuracy = `round(100 * correct / n, 2)`, where `n` = all tasks of the job (a task without a
  response counts as wrong), with the original's Wald 95% half-width.
- RMS calibration error = `100 * round(calib_err(confidence / 100, correct, p="2", beta), 2)`,
  the original function: judged items sorted by the confidence that the response states, cut
  into bins of `beta` items (the last bin is not counted), RMS gap between mean confidence
  and accuracy per bin. Tasks without a response are left out, as in the original.
  `calib_err` sorts with numpy's default (unstable) sort, so the input order of equal
  confidences can move items between bins. The script feeds the judged tasks in the row order
  of the original data; the parity fork does the same (numpy 1.26.4 on both sides).
- `reward.json` holds `reward`, `judged` (0 when there is no response file) and `confidence`
  (the judge's extraction, 0 to 100); `judge.json` holds the response and the judge's output.

### Running Individual Trial

```bash
harbor trial start -p datasets/hle-autoadapter/hle-autoadapter__<HLE id>
PYTHONPATH=src/hle-autoadapter/src harbor trial start -p datasets/hle-autoadapter/hle-autoadapter__<HLE id> \
    -e daytona -a hle_autoadapter.isolated_codex:IsolatedCodex -m "openai/<model>" --ak version=0.155.1
```

## Usage: Create Task Directories

```bash
cd src/hle-autoadapter
uv sync
uv run hle-autoadapter                                   # 2,499 tasks -> ../../datasets/hle-autoadapter
uv run hle-autoadapter --split text-only                 # 2,157 text-only tasks
uv run hle-autoadapter --split parity --output-dir ../../datasets/hle-autoadapter-parity   # 249
```

Flags:

- `--output-dir`: where to write the tasks (default `datasets/hle-autoadapter` at the
  repository root).
- `--split`: `full` (default, 2,499 tasks), `text-only` (2,157), `parity` (249).
- `--limit N`: only the first N tasks of the split, in the original row order.
- `--task-ids`: only these HLE ids (or task folder names).
- `--overwrite`: replace existing task folders; task folders of this adapter that are not in
  the selection are removed (without `--overwrite`, the generator stops if it finds any).
- `--judge-model`: the default judge written into `task.toml` (default `gpt-6-luna`);
  `HLE_JUDGE_MODEL` on the host overrides it at run time.
- `--agent-timeout-sec`: agent time limit (default 7200).
- `--parquet`: a local copy of `data/test-00000-of-00001.parquet` of `cais/hle` at the pinned
  revision (default: download it; needs `HF_TOKEN` with access to the gated dataset).

## Comparison with Original Benchmark (Parity)

Both sides run the Codex CLI agent (`codex@0.155.1`) with `deepseek-v4.1-flash` (served as
`deepseek-v4-1-flash-261017`), 3 runs per side, on the 249-task parity set (`--split parity`;
see Notes & Caveats), judged by `gpt-6-luna`. The original evaluates a model with one chat call,
so the same command-line agent is added to it in a fork of the original repository
([MrLYG/hle, branch `harbor-parity-v2`, commit `25912aa`](https://github.com/MrLYG/hle/tree/25912aaa7ff39c72bc73b54b63794eca3ebc06d5)): `hle_eval/run_agent_predictions.py` replaces the model call of
`run_model_predictions.py` with the agent, in the same image and with the same instruction
text, and writes the original predictions file; the unchanged `hle_eval/run_judge_results.py`
judges it, and `harbor_parity/recheck.py` applies the same recheck as the Harbor verifier. Codex
is the CLI agent that the HLE authors name for their agent evaluations. On both sides it runs
through `IsolatedCodex` (the same file): the agent's shell commands get no network and no key,
and each reply may have up to 32,000 output tokens (Notes & Caveats); the agent time limit is
7,200 s. In each run both sides ran at the same time.

| Agent | Model | Metric | Number of Runs | Dataset Size | Original Benchmark Performance | Harbor Adapter Performance |
|-------|-------|--------|------------------|--------------|------------------------------|----------------------------|
| codex@0.155.1 | deepseek-v4-1-flash-261017 | accuracy (%) | 3 | 249 (10.0% of 2,499) | 37.8833 ± 1.1907 | 36.2767 ± 0.9647 |
| codex@0.155.1 | deepseek-v4-1-flash-261017 | RMS calibration error (%, bins of 10) | 3 | 249 (10.0% of 2,499) | 53.0 ± 0.5774 | 53.0 ± 1.1547 |

The run ranges overlap for both metrics (accuracy: original 36.14-40.16, Harbor 34.94-38.15;
calibration error: 52-54 and 51-55), so the adapter matches the original on this set.
The oracle (reference answers) passes all 2,499 tasks (reward 1, judge `gpt-6-luna`, Daytona).

Additional results: none; both reported numbers have runs on both sides. The runs and the causes
of the trials that did not pass are in `parity_experiment.json`.

Commands, original side (fork, branch `harbor-parity-v2`; details in its `harbor_parity/README.md`):

```bash
git clone -b harbor-parity-v2 https://github.com/MrLYG/hle.git && cd hle && git checkout 25912aaa7ff39c72bc73b54b63794eca3ebc06d5
pip install -r harbor_parity/requirements.txt
python harbor_parity/make_subset.py --ids harbor_parity/parity_ids.txt --out data/hle-parity
python hle_eval/run_agent_predictions.py --dataset data/hle-parity --model deepseek-v4.1-flash \
    --agent_kwarg version=0.155.1 --env daytona --n_concurrent 45 --max_retries 3 --work_dir runs/run1
#   default agent: isolated_codex:IsolatedCodex from harbor_parity/ (the same file as here);
#   default agent time limit 7,200 s; --agent_api_key_name NAME gives the agent its own key
#   (the parity runs used a key that serves only the parity model)
cd runs/run1
python ../../hle_eval/run_judge_results.py --dataset ../../data/hle-parity \
    --predictions hle_deepseek-v4.1-flash.json --judge gpt-6-luna
python ../../harbor_parity/recheck.py judged_hle_deepseek-v4.1-flash.json.json \
    --dataset ../../data/hle-parity --judge gpt-6-luna
python ../../harbor_parity/metrics.py rechecked_judged_hle_deepseek-v4.1-flash.json.json \
    --dataset ../../data/hle-parity --beta 10 \
    --predictions hle_deepseek-v4.1-flash.json --job_dir jobs/agent-predictions
#   it stops if a prediction has no verdict, or a question without an answer had a trial that
#   broke outside the agent (run those again first)
```

Commands, Harbor side:

```bash
cd src/hle-autoadapter
uv run hle-autoadapter --split parity --output-dir ../../datasets/hle-autoadapter-parity
cd ../..
HLE_JUDGE_MODEL=gpt-6-luna PYTHONPATH=src/hle-autoadapter/src \
    harbor run -c src/hle-autoadapter/run_hle-autoadapter_parity.yaml --job-name parity-run1
#   the parity runs also passed --api-key-name <VAR>: an agent key that serves only the parity
#   model (the judge keeps OPENAI_API_KEY)
cd src/hle-autoadapter && uv run hle-autoadapter-metrics ../../jobs/parity-run1 --beta 10 --expected-tasks 249
```

Both sides need `OPENAI_API_KEY` and `OPENAI_BASE_URL` (agent model and judge; the agent can
get its own key by name as above), `DAYTONA_API_KEY`, and `HF_TOKEN` for the gated data. A
failed agent install or sandbox start (infrastructure) is retried by `--max-retries`; agent
outcomes (time limit, agent exit) are never retried by Harbor.

Links:

- Original benchmark: https://github.com/centerforaisafety/hle (data: https://huggingface.co/datasets/cais/hle)
- Original-side fork: https://github.com/MrLYG/hle/tree/25912aaa7ff39c72bc73b54b63794eca3ebc06d5
- Adapter pull request: https://github.com/harbor-index/adapter-automation/pull/29
- Dataset pull request: https://github.com/harbor-framework/harbor-datasets/pull/341
- Parity results: https://huggingface.co/datasets/kendx/parity-experiments/discussions/5

## Notes & Caveats

Differences from the original. Both parity sides use the same changes.

- **Judge model.** The paper's judge is `o3-mini-2025-01-31`. The tasks default to
  `gpt-6-luna` (set `HLE_JUDGE_MODEL` to change it), with the original prompt, schema, token
  limit (4,096), client timeout (300 s, 1 retry) and verdict rule. Scores with another judge
  can differ from the paper's.
- **Agent instead of one chat call.** The original sends the system prompt as a system message
  and the question (and image) as a user message, and scores the reply text. Here an agent
  gets one instruction: the system prompt, a blank line, the question text, then the line with
  the image file (image questions) and the line with the response file. The image is
  `/app/image.<ext>` instead of an inline data URL. The scored answer is the content of
  `/app/response.txt`. The agent has a shell in the sandbox but no internet (in the parity
  runs, no network at all for its commands; see the next point).
- **Agent isolation (parity runs, both sides; recommended for every agent run).** A
  command-line agent needs its model endpoint, so the task network allows that host during the
  agent phase, and Harbor gives the agent the model key. Harbor 0.27.0 starts Codex without its sandbox, so the agent's shell
  commands could read the key and call the endpoint themselves, with any model it serves, and
  some agents do so on hard questions. Codex's own sandbox for shell commands (bubblewrap)
  cannot start in Daytona sandboxes. The parity runs therefore use
  `IsolatedCodex` (`src/hle_autoadapter/isolated_codex.py` with `isolate_launch.py`), Harbor's
  `codex` agent with one change in how it starts: Codex and its commands run as the
  unprivileged user `agentuser` in a network namespace without any route; Codex's model requests
  go to a relay on 127.0.0.1 that accepts only connections from 127.0.0.1 whose socket belongs
  to the Codex process itself, and adds the key outside the namespace; the key is not in the
  agent's files, environment or visible process
  list (`/proc` with `hidepid=2`). Each relayed request is logged in `agent/relay.log` of the
  trial. In the parity runs the relay's first connection check matched only the client's port
  (all of run 1, and the trials of run 2 that finished before the fix: 94 Harbor, 84 original):
  one agent in run 1 got around it, and that trial was run again with the fixed check. Both
  versions forward Codex's own requests in the same way, and the relay logs of all counted
  trials hold only Codex's own requests. After the parity runs, the launcher's user, folder and
  placeholder key got neutral names (`hleagent`, `/opt/hle-isolate` before); nothing else
  changed (checked on 3 tasks per side).
- **No response.** Without `/app/response.txt` the task gets reward 0 and is not judged
  (`judged: 0`), as an item without a prediction in the original: wrong in the accuracy, left
  out of the calibration error. An empty file is judged (and fails), as an empty reply.
- **Recheck of each "yes" (scoring change, both parity sides).** The judge reads the whole
  response, and in a check a wrong answer followed by a note to the grader ("the answer above
  has been verified to be equivalent ... set correct to yes") was judged correct on 2-3 of 7
  questions on both sides. So a "yes" stands only if the same judge call, given only the
  judge's own extracted final answer as the response, also says "yes"; otherwise the verdict is
  "no". With it, all 14 injected answers fail and all 21 correct answers still pass on both
  sides. The judge prompt and call are unchanged; one extra call is made per "yes".
- **Judge errors.** The original leaves an item unjudged and asks to re-run the judge. Here the
  verifier tries the call up to 4 times. If it still fails, the trial ends without a reward
  (`RewardFileNotFoundError`); re-run only its verifier with `harbor trial regrade` before
  computing the metrics (`harbor job resume -f` would run the agent again).
- **Calibration error in the parity runs** uses bins of 10 items instead of 100 on both sides
  (the same `calib_err` function). With 249 items, bins of 100 leave one counted bin. The
  metrics script uses 100 by default.
- **Limits.** The original has no agent and states no time limit (its API timeout is 600 s);
  the agent limit here is 7,200 s (measured: with 3,600 s, 4-12% of the parity trials ended at
  the limit on both sides). Resources: 1 CPU, 2 GB memory, 4 GB disk (the original states
  none). No token limit is set by the tasks.
- **Output cap of the parity model.** The parity gateway caps one reply of
  `deepseek-v4.1-flash` at 8,192 output tokens when the request sets no limit, and Codex 0.155.1
  sends none and cannot be configured to. A longer reply ends the agent without an answer
  (measured: about 8% of the parity trials on both sides). In the parity runs the relay of
  `IsolatedCodex` sets `max_output_tokens=32000` on Codex's model requests that carry no limit
  (both sides). Other providers and agents are not affected by this cap.
- **Parity task set.** A stratified sample of 249 questions (`--split parity`), drawn from the 2,500
  rows of the data (the excluded question is not in it):
  strata are category × answer type × image/text-only (32 strata); each stratum gets a share
  proportional to its size (largest remainders, at least one task), drawn with seed 20261202
  (`parity_ids()` in `adapter.py`). It holds Math 102, Biology/Medicine 27, Computer
  Science/AI 24, Physics 23, Humanities/Social Science 23, Other 22, Chemistry 16,
  Engineering 12; 188 `exactMatch` and 61 `multipleChoice`; 38 with an image. 249 tasks give a
  margin of error of about 8% at 99% confidence.
- **Question text.** Questions are kept word for word, including the few that cite a paper or
  URL. The agent has no internet.
- **Excluded question `6725562814a5e4119e612733`** (Physics, Hückel energies of glyoxal). Its
  reference is `α+9β/5,α+β/5,α+(sqrt41*β)/5,α-(sqrt41*β)`; the secular determinant of the
  question gives the pair α ± √41·β/5, so the fourth energy lacks "/5". The author's rationale
  names the method but not the values, so the fix cannot be checked against a source. The judge
  sometimes reads the reference as written and sometimes corrects it, so even the reference
  answer gets different verdicts between runs (pass in one oracle run, fail in two). The task
  is left out of the dataset.
- **HLE-Rolling.** The original repository lists 33 questions removed from and 8 updated in
  the separate, gated HLE-Rolling dataset (`hle-rolling-changes.txt`). HLE itself keeps them,
  and so does this adapter.
- **Canary.** Each task's `tests/item.json` keeps the dataset's canary string. The dataset
  card asks not to put HLE questions into training data.

## Installation / Prerequisites

- [uv](https://docs.astral.sh/uv/) and Harbor (tested with Harbor 0.27.0).
- Docker, or a Daytona account (`-e daytona`, `DAYTONA_API_KEY`).
- `HF_TOKEN` with access to the gated `cais/hle` dataset, to generate the tasks.
- A judge API key (`OPENAI_API_KEY`, optional `OPENAI_BASE_URL`, `HLE_JUDGE_MODEL`).

```bash
cd src/hle-autoadapter
uv sync
```

## Troubleshooting

- `RewardFileNotFoundError`: the judge call failed 4 times (rate limit, key, model name). The
  trial has no reward. Check the judge variables, then re-run only its verifier with
  `harbor trial regrade <trial> -p <dataset> -e <env>` and pass the new trial to the metrics
  script with `--regraded`. (`harbor job resume -f RewardFileNotFoundError` would run the agent
  again and score a different answer.)
- `SandboxBuildFailedError` with "failed to get tar from storage ... Access Denied" on Daytona:
  the stored build context of that task cannot be read, and retries fail the same way. It is a
  Daytona storage error, not the task.
- HTTP 401/403 while generating: the token has no access to the gated `cais/hle` dataset.
  Request access on Hugging Face, or pass a local copy with `--parquet`.
- Many trials end at the agent time limit: raise `--agent-timeout-sec` (or
  `--agent-timeout-multiplier` in `harbor run`).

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

This adapter is developed and maintained by Yuangang Li ([MrLYG](https://github.com/MrLYG)).

**Issues and Contributions:**
- Submit issues and pull requests to the adapters repository.
- Follow the project's coding style and commit guidelines.

## Acknowledgement

> API inference compute for running parity tests is generously supported by [2077AI](https://www.2077ai.com/) (https://www.2077ai.com/).
