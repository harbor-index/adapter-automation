## EvoEval → Harbor Adapter

## Overview

This adapter turns **EvoEval_difficult**, one of the seven benchmarks of EvoEval, into
**100 Harbor tasks**, one per problem (`EvoEval/0` … `EvoEval/99` → `difficult-0` …
`difficult-99`). Each task asks for one Python function whose docstring describes a
problem that GPT-4 evolved from a HumanEval problem to be harder (more constraints, rarer
requirements, more reasoning steps). The agent saves the completed code, and the
original EvoEval scorer checks it by differential testing against the reference solution.

- Source: [evo-eval/evoeval](https://github.com/evo-eval/evoeval) (code, tag v0.1.0,
  commit `51187ea`), data from the [v0.1.0 data release](https://github.com/evo-eval/evoeval_release/releases/tag/v0.1.0)
  (`EvoEval_difficult.jsonl.gz`, checked by md5), paper
  [arXiv:2403.19114](https://arxiv.org/abs/2403.19114). License: Apache-2.0.
- Size: the release file holds 100 items, counted from the data; all 100 are adapted,
  none excluded. The other six EvoEval sets (creative, subtle, combine, tool_use: 100 each;
  verbose, concise: 164 each) are not part of this adapter.
- Instruction: the exact text that EvoEval's generation script sends to chat models
  ("Please complete the following code snippet." and the function header with its
  docstring in a code block), plus one sentence that says where to save the code.
- Answer handling: the saved file goes through EvoEval's own `tool/sanitize.py --eof` and
  `evoeval.evaluate`, in the authors' Docker image, plus an isolated re-check with EvoEval's
  comparison that closes ways to pass without solving the task. Changes: the answer-file
  sentence, the re-check, and unreadable answers scored as empty answers (Notes & Caveats).

## What is EvoEval?

EvoEval (Xia, Deng and Zhang, 2024) is a program-synthesis benchmark suite made by
evolving HumanEval problems with targeted LLM transformations, to test whether
leaderboard rankings on HumanEval hold on new, unseen problems. It has 828 problems in
five semantic-altering sets (Difficult, Creative, Subtle, Combine, Tool Use) and two
semantic-preserving sets (Verbose, Concise). Each problem has a reference solution and
test inputs; a sample is correct when its output equals the reference's output on every
test input (exact match, floats within 1e-6, and custom checkers for problems with
several valid answers), within a time limit derived from the reference's run time. The
paper and the [leaderboard](https://evo-eval.github.io/leaderboard.html) report
**pass@1** with greedy decoding, per set. For EvoEval_difficult, GPT-4 scores 52.0 and
GPT-4-Turbo 50.0.

## Adapter Features

- Pinned source: the generator downloads `EvoEval_difficult.jsonl.gz` of release v0.1.0
  and refuses data whose md5 differs (`--data-file` takes a local copy).
- Instruction = EvoEval's chat prompt (`codegen/model.py`, `OpenAIChatDecoder`) with
  `prompt.strip()`, byte for byte, plus "Save the completed code in `/workspace/solution.py`."
- Agent environment: `python:3.9.17-slim-bookworm` (pinned by digest), the Python of the
  scorer image, with the scorer image's third-party packages at the same versions (numpy
  1.26.4, …) but without the scorer. No internet during the agent phase
  (`network_mode = "no-network"`; the model endpoint stays open).
- Separate verifier container (`environment_mode = "separate"`) built from the authors'
  image `evoeval/evoeval` pinned by digest (Python 3.9.17, evalplus 0.2.0); `tests/` is the
  same for every task, so one image serves all 100. Only `/workspace/solution.py` is handed
  over (`artifacts`). The task's EvoEval item (reference and test inputs) reaches only the
  verifier, as `EVOEVAL_ITEM_B64` in `[verifier.env]` of `task.toml` (base64 of the data
  line); `test.sh` decodes it into a root-only folder. The agent never sees it.
- Scoring = EvoEval's pipeline: `tool/sanitize.py --eof`, then `python -m evoeval.evaluate`
  unchanged with its default limits, reading the one-item data file through EvoEval's
  `EVOEVAL_OVERRIDE_PATH`. Answer code never runs as root.
- Tamper-proof re-check (`tests/check_isolated.py`): EvoEval's `evaluate` can be passed
  without solving the task (see Notes & Caveats). The re-check computes the expected outputs
  with EvoEval's `get_groundtruth` and compares with EvoEval's `is_equal` and special oracles
  in a process that never runs answer code, using the original inputs and requiring equal
  shapes in float comparisons; the answer runs in a fresh interpreter as user `nobody`
  (`tests/run_isolated.py`) and only its outputs come back, as plain data. The reward is 1
  only if both `evaluate` and the re-check pass. The verifier has no network access.
- Oracle: EvoEval's reference (`prompt + "\n" + canonical_solution`, as `evaluate.py`
  runs it) written to the answer file.
- Files that the standard layout does not have: `tests/Dockerfile` (the verifier image),
  `tests/check_isolated.py` and
  `tests/run_isolated.py` (the re-check), `tests/as_user.py` (runs a command as an
  unprivileged user), `tests/write_reward.py` (the reward from both verdicts),
  `solution/reference.py` (the reference).

## Generated Task Structure

```
evoeval-autoadapter/
├── difficult-0/
│   ├── task.toml                  # name, limits, artifacts; [verifier.env]: the item (base64)
│   ├── instruction.md             # EvoEval's chat prompt + answer-file sentence
│   ├── environment/
│   │   └── Dockerfile             # agent image: Python 3.9.17 + numpy etc., no scorer
│   ├── solution/
│   │   ├── solve.sh               # copies reference.py to /workspace/solution.py
│   │   └── reference.py           # prompt + "\n" + canonical_solution
│   └── tests/
│       ├── Dockerfile             # verifier image (same for all tasks): FROM evoeval/evoeval@sha256:47479ef7...
│       ├── test.sh                # sanitize.py --eof, re-check, evoeval.evaluate, reward
│       ├── check_isolated.py      # EvoEval's comparison, answer run in a separate process
│       ├── run_isolated.py        # that process: runs the answer, returns plain outputs
│       ├── as_user.py             # run as / stop an unprivileged user
│       └── write_reward.py        # 1 if evaluate and the re-check both pass, else 0
├── difficult-1/
└── ...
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
        └── tests/{Dockerfile,test.sh,check_isolated.py,run_isolated.py,as_user.py,write_reward.py}
```

## Run Evaluation / Harness

The registry holds all 100 tasks. `-a` and `-m` set the agent and its model; the task
needs no other key or service.

### Running with Datasets Registry

```bash
# Oracle (reference solutions)
harbor run -d evo-eval/evoeval-autoadapter

# An agent and a model
harbor run -d evo-eval/evoeval-autoadapter -a <agent_name> -m "<model_name>"
```

### Using Job Configurations

```bash
# From the repository root, after generating the tasks (see Usage)
harbor run -c src/evoeval-autoadapter/run_evoeval-autoadapter.yaml

# Or with the local dataset path
harbor run -p datasets/evoeval-autoadapter -a <agent_name> -m "<model_name>"

# Resume a job
harbor job resume -p jobs/<job_name>
```

Results go to `jobs/`. The mean reward of a job is EvoEval's pass@1 for EvoEval_difficult.

### Running Individual Trial

```bash
harbor trial start -p datasets/evoeval-autoadapter/difficult-0
harbor trial start -p datasets/evoeval-autoadapter/difficult-0 -a <agent_name> -m "<model_name>"
```

## Usage: Create Task Directories

```bash
cd src/evoeval-autoadapter
uv sync
uv run evoeval-autoadapter --output-dir ../../datasets/evoeval-autoadapter
```

Flags:
- `--output-dir`: where to write the tasks (default `datasets/evoeval-autoadapter` at the
  repository root).
- `--limit N`: only the first N tasks in EvoEval task-id order (default: all 100).
- `--task-ids ...`: only these tasks, as `EvoEval/N` or `difficult-N` (default: all 100).
- `--overwrite`: replace existing task folders.
- `--data-file PATH`: a local `EvoEval_difficult.jsonl` or `.jsonl.gz` of release v0.1.0
  instead of the download (the md5 is checked either way).

## Comparison with Original Benchmark (Parity)

EvoEval's published numbers come from one model reply per problem, so parity runs the same
standard agent on both sides: codex@0.172.0 with `deepseek-v4.1-flash` (served as
`deepseek-v4-1-flash-261017`) through an OpenAI-compatible gateway, Daytona sandboxes, Harbor
0.27.0, all 100 tasks, 3 runs per side. The original side is the fork
[MrLYG/evoeval@harbor-parity-v2](https://github.com/MrLYG/evoeval/tree/dbccd22fa400702c9eaf5a5618528e836b69950e) (commit `dbccd22`), which
replaces only the model call of `codegen/generate.py`: codex gets the chat decoders' prompt plus
the answer-file sentence, in the same agent image with no internet, and its
`/workspace/solution.py` becomes the reply; EvoEval's `tool/sanitize.py --eof` and
`evoeval/evaluate.py` then score it unchanged, followed by the same isolated re-check as the
Harbor tasks. Codex was chosen because it is a Harbor built-in agent that runs as its own
program and works with the parity model through the gateway.

| Agent | Model | Metric | Number of Runs | Dataset Size | Original Benchmark Performance | Harbor Adapter Performance |
|-------|-------|--------|----------------|--------------|--------------------------------|----------------------------|
| codex@0.172.0 | deepseek-v4-1-flash-261017 | pass@1 (%) | 3 | 100 (100%) | 54.33 ± 0.88 | 55.33 ± 0.88 |

Runs: original 56.0, 54.0, 53.0; Harbor 55.0, 54.0, 57.0 (`parity_experiment.json`).

The run ranges overlap (original 53.0 to 56.0, Harbor 54.0 to 57.0), so the two sides match;
per task, 45 tasks pass in all six runs, 36 in none, and the other 19 vary in both directions
(none passes in all three runs of one side and in none of the other). The oracle (the reference
of every task) gets reward 1 on all 100 tasks.

Additional (one side only, not parity): EvoEval's `evaluate` alone, without the isolated
re-check, gives the same pass@1 on every original-side run (56.0, 54.0, 53.0); the re-check and
`evaluate` agree on all 600 parity answers. Trials that ended at the 900 s agent limit were rare
(0 to 3 per run, all on EvoEval/38, /70 or /76) on both sides. The parity runs cost about $5.70
of model usage (sanity check and 3 runs per side).

Commands, original side (fork, Python 3.9 with the scorer's pinned packages):

```bash
git clone -b harbor-parity-v2 https://github.com/MrLYG/evoeval.git && cd evoeval
uv venv --python 3.9 .venv && . .venv/bin/activate
uv pip install evalplus==0.2.0 numpy==1.26.4 tqdm==4.66.2 termcolor==2.4.0 appdirs==1.4.4 \
    tempdir==0.7.1 multipledispatch==1.0.0 wget==3.2 && uv pip install --no-deps -e .
for i in 1 2 3; do PYTHON=python harbor_parity/run_parity.sh run$i --ek auto_snapshot=true; done
# each run prints pass@1 (harbor_parity/runs/run<i>/scores.json)
```

Commands, Harbor side (Harbor 0.27.0):

```bash
cd src/evoeval-autoadapter && uv run evoeval-autoadapter --output-dir ../../datasets/evoeval-autoadapter && cd ../..
for i in 1 2 3; do
  uvx --python 3.12 --from "harbor[daytona]==0.27.0" harbor run -p datasets/evoeval-autoadapter \
      -a codex -m openai/deepseek-v4.1-flash --ak version=0.172.0 -e daytona -n 30 \
      --ek auto_snapshot=true --job-name evoeval-parity-run$i
done
# pass@1 of run i = mean reward of jobs/evoeval-parity-run<i> x 100
```

Links: [EvoEval](https://github.com/evo-eval/evoeval),
[original-side fork](https://github.com/MrLYG/evoeval/tree/dbccd22fa400702c9eaf5a5618528e836b69950e),
[adapter PR](https://github.com/harbor-index/adapter-automation/pull/22), [dataset PR](https://github.com/harbor-framework/harbor-datasets/pull/333), [parity results](https://huggingface.co/datasets/kendx/parity-experiments/discussions/2).

## Notes & Caveats

- **The reward is EvoEval's verdict.** 1 when the sanitized code passes all base test
  inputs of the item (`base_status == "pass"`), else 0 (a wrong output, an exception, a
  timeout, no file, an empty or unparsable file). The mean reward over the 100 tasks is
  EvoEval's pass@1 for EvoEval_difficult (one sample per problem).
- **Answers that EvoEval's tools cannot read count as empty answers (reward 0), on both parity
  sides.** EvoEval says nothing about them, and its scripts would crash instead: a file that is
  not UTF-8 text, and text on which `tool/sanitize.py` fails (e.g. a `RecursionError` on long
  invalid text). If `evaluate` does not finish for an answer (e.g. the answer prints more than
  the 256 MB log limit), its verdict counts as a failure; the re-check has run the same scorer
  on the item just before, so the answer caused it. A re-check output above 256 MB (the largest
  reference output is 91 MB) fails the answer. A crash of the re-check itself writes no reward;
  Harbor then reports an error for the trial instead of a 0.
- **Scoring holes closed (both parity sides).** EvoEval's `evaluate` accepts answers that
  do not solve the task: (1) it runs the answer and compares its outputs in one process, so
  an answer can set `sys.modules["evoeval.eval_test"].is_equal` to a function that always
  matches, or return a `str`/`int` subclass whose `__eq__` is always true; (2) floats are
  compared with `np.allclose`, which broadcasts, so returning `[]` for a float result passes
  (EvoEval/4); (3) the special oracle of EvoEval/32 checks the answer against the inputs after
  the call, so an answer can set the coefficients to `[0]` (checked: 5 such answers pass
  `evaluate`). The tasks therefore also require the isolated re-check (Adapter Features),
  which fails all of them, and the verifier runs without network, so answer code cannot
  fetch the public EvoEval data during scoring. On honest answers the re-check agrees with
  `evaluate`: 330 fixed answers (the released GPT-4, GPT-4-Turbo and Claude-3 outputs for all
  100 items, plus empty, missing, unparsable and wrong answers) give the same verdict in
  both, and the released outputs still score 52, 50 and 50. An honest answer that changes
  its own input list and only passes EvoEval/32 because of that change would now fail.
  The original parity side applies the same re-check (identical files); its scoring ran on
  the parity host with network, and no parity answer on either side contains network code.
- **Prompt change (both parity sides):** one sentence after the original prompt, "Save the
  completed code in `/workspace/solution.py`." An agent must leave its answer in a file;
  the original takes the model's reply. The chat system message of the original's API
  calls ("You are a helpful assistant.") is part of the model call, not of the prompt;
  agents use their own system prompts.
- **Sanitizer behavior kept as is.** `tool/sanitize.py` keeps only the target function
  (the last `def <entry_point>(` in the file) and puts the prompt's own text before it
  (imports, helper functions). Helper functions or imports that an answer defines outside
  the target function are dropped, as in the original; a line that starts with `#` in
  column 0 after the `def` line ends the extracted text (`--eof`).
- **Limits:** EvoEval's own scorer limits are used unchanged: per test input
  `max(1 s, 4 × reference time)` measured in the verifier container, at most 60 s per
  sample, 4 GB address space. The agent time limit (900 s) is this adapter's; EvoEval sets
  none for a model call. Agent: 1 CPU, 4 GB memory, 10 GB disk. Verifier: 1 CPU, 8 GB memory
  (EvoEval lets one answer use 4 GB of address space; the scorer needs room above that),
  10 GB disk.
- **No internet for the agent.** EvoEval's models had none, and the EvoEval data with
  reference solutions is public.
- **Known item issues (kept unchanged).** EvoEval issue
  [#2](https://github.com/evo-eval/evoeval/issues/2) reports, for EvoEval_difficult, items
  whose text is ambiguous or whose reference the authors agree is wrong: `EvoEval/1`,
  `/3`, `/14`, `/22`, `/23`, `/32`, `/73`. The tests compare against the reference, so an
  answer must match the reference's behavior there. The tasks are kept as in the original;
  their oracle passes.
- **Oracle:** 100/100 tasks get reward 1 with the reference, through the same scoring as an agent's answer.

## Installation / Prerequisites

- Harbor (`uv tool install harbor`; the experiments used 0.27.0).
- Docker, or a cloud sandbox provider such as Daytona (`DAYTONA_API_KEY`). The task
  images are pulled from Docker Hub (`python:3.9.17-slim-bookworm`, `evoeval/evoeval`).
- The model key of the agent you run.
- To generate the tasks: Python 3.11+ and uv:
  ```bash
  cd src/evoeval-autoadapter
  uv sync
  ```

## Troubleshooting

- **Daytona, many trials at once: the Harbor process ends with a segmentation fault
  (exit 139).** The Daytona SDK (0.234.1) rewrites the process environment while it
  uploads a Dockerfile build context, which can crash a process that starts many
  sandboxes at the same time. Add `--ek auto_snapshot=true`: each of the two images (agent
  and verifier, both the same for every task) is built once into a Daytona snapshot and
  sandboxes start from it. Or resume the job with `harbor job resume -p jobs/<job>`.
- **`check_isolated.py failed`, `bad EVOEVAL_ITEM_B64` or `item does not match` in
  `verifier/test-stdout.txt`:** the scorer itself broke (not the answer); the trial has no
  reward and should be run again (`harbor job resume -p jobs/<job>`).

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

This adapter was built by Yuangang Li (liyuangang66@gmail.com). EvoEval is by Chunqiu
Steven Xia, Yinlin Deng and Lingming Zhang (University of Illinois Urbana-Champaign).

**Issues and Contributions:** open an issue or a pull request in the adapters repository.
