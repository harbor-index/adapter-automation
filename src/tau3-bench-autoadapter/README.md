# τ³-bench AutoAdapter

## Overview

Generate the 375 text half-duplex base tasks from Sierra's v1.0.0 release. Airline has 50 tasks, retail has 114, telecom has 114, and banking knowledge has 97. Banking uses the upstream BM25 retrieval configuration.

Generate the fixed 100-task sample with `uv run tau3-bench-autoadapter --split parity --output-dir /path/to/parity`. It contains 13 airline, 26 banking knowledge, 31 retail, and 30 telecom tasks. Counts use proportional allocation with largest remainders and alphabetical tie-breaking. Within each domain, tasks are ranked by the SHA-256 of `20261127|domain|original_task_id` in ascending order. The first two from each domain also form the eight-task sanity check.

## What is τ³-bench?

The benchmark evaluates customer-service conversations in which an assistant and a customer can change a simulated environment through tools. The upstream task specifies which database changes, actions, communications, environment assertions, or language judgments determine the reward. [Sierra v1.0.0](https://github.com/sierra-research/tau2-bench/tree/17e07b1da2bbc0cadfddeea36412686e0604127b)

## Adapter Features

The initial instructions contain Sierra’s public domain policy. `tau-chat start` shows the assistant's tool definitions and the customer's opening message. Use `tau-chat tools` in a terminal to revisit the definitions or `tau-chat describe TOOL` for a single schema. In a pipeline, `tau-chat tools --all` emits one name per line and `tau-chat tools --schemas --all` emits all definitions as JSON. Use `tau-chat policy` for the public prompt. The complete startup JSON is available with `--full` or when stdout is redirected.

If the terminal loses a reply, `tau-chat resume` retrieves the latest public observation. Use it before retrying a state-changing action. For a reply longer than the terminal's display limit, `tau-chat resume > /workspace/reply.json` saves the complete response for inspection. `tau-chat status` shows the native step and error counts and limits. Send customer messages as literal text on standard input to `tau-chat say`, including completion or transfer notices. Read the reply until the simulator reports completion. The `tau-chat end` command shows the current status. The protected native trajectory retains the complete interaction for grading.

Ordinary sessions use Sierra's user simulator. The reference solution scripts both participants against the same orchestrator, preserving tool permissions and collecting actual tool responses. The verifier reads the resulting SimulationRun and calls Sierra's evaluator.

## Generated Task Structure

Each directory contains a task config, agent instructions, a shared build context with pinned source, a reference participant script under `solution/`, and an independent verifier under `tests/`. Per-task case files bind the verifier and reference to the domain and exact upstream ID. Telecom directory names and terminal startup commands use the same stable 16-digit hexadecimal digest. The simulator resolves it to the original identifier using its private task list.

## Run Evaluation / Harness

From the repository root with Harbor 0.27.0, check Daytona capacity and use the reference configuration. Assign a distinct job label and set concurrency within available quota when running on a shared account.

```sh
python3 skills/autoadapter/scripts/capacity.py
harbor run -c src/tau3-bench-autoadapter/run_tau3-bench-autoadapter.yaml -y
```

## Usage: Create Task Directories

From the repository root, clone the specified release into the ignored work directory. The generator verifies its commit. Each output directory is self-contained.

```sh
git clone --depth 1 --branch v1.0.0 https://github.com/sierra-research/tau2-bench jobs/tau3-work/upstream
cd src/tau3-bench-autoadapter
uv run tau3-bench-autoadapter --source ../../jobs/tau3-work/upstream --output-dir ../../datasets/tau3-bench-autoadapter
```

Use `--domain airline retail`, `--task-ids retail:2`, `--limit`, or `--overwrite` to select or regenerate tasks.

## Comparison with Original Benchmark (Parity)

The fixed, stratified sample covers 100 tasks. The first two rows show the initial paired experiment using Sierra LLMAgent. The final row uses the frozen adapter and the same preselected IDs from full-dataset rounds 3–5. Percentages are passes per 100 assigned tasks. One of the 100 frozen Harbor trials in the first displayed run had no numeric reward. The uncertainty is sample SEM across the three runs.

| Agent | Model | Metric | Runs | Dataset Size | Original | Harbor |
|-------|-------|--------|------|--------------|----------|--------|
| Sierra LLMAgent v1.0.0 (initial paired experiment) | DeepSeek V4.1 Flash | Mean reward | 3 | 100 | 0.7300 ± 0.0200 | 0.7233 ± 0.0176 |

| Series | Passes per 100 | Mean ± sample SEM |
|---|---|---|
| Native v1.0.0 · Sierra LLMAgent | 71, 71, 77 | 73.00% ± 2.00 pp |
| Initial Harbor interface · Sierra LLMAgent | 73, 69, 75 | 72.33% ± 1.76 pp |
| Frozen Harbor interface · Terminus-2 2.0.0 | 77, 73, 74 | 74.67% ± 1.20 pp |

All runs used DeepSeek V4.1 Flash for solving and GPT-6.1 Sol for the customer and weighted language judgments. The frozen reference earned full reward on 372/375 tasks: 334/334 deterministic cases and 38/41 cases rescored with a stored language judgment after matching the judge input exactly. Retail-105 failed an exchange for insufficient gift-card balance. Retail-109 left the requested addresses unchanged. Retail-110 made lookups without completing the requested address and order changes. The native reference received zero on the same three cases. The frozen verifier produced no numeric reward for each of the 375 no-action trials.

From the adapter package, regenerate the fixed sample and retrieve the recorded task-level results:

```sh
uv run tau3-bench-autoadapter --source /path/to/tau2-bench --split parity --output-dir /path/to/parity
hf download kendx/parity-experiments --repo-type dataset --revision refs/pr/7 --include 'adapters/tau3-bench-autoadapter/*' --local-dir published-results
```

[Adapter PR](https://github.com/harbor-index/adapter-automation/pull/32) · [Historical paired metrics](parity_experiment.json) · [Dataset PR](https://github.com/harbor-framework/harbor-datasets/pull/346) · [Results and per-task evidence](https://huggingface.co/datasets/kendx/parity-experiments/discussions/7)

## Notes & Caveats

The terminal checks the request format and that each tool is offered to the assistant. Sierra executes the submitted group, records a result for each call, and applies its own step and error limits to argument and business errors. The verifier scores a completed native conversation. If the runner has no completion record, it writes the available evidence to `verifier/incomplete-session.json` and leaves the trial unscored.

The generation path follows each domain loader. Banking reads the individual files under `banking_knowledge/tasks/`. The aggregate file has a different rubric for task 102. The release includes voice and additional telecom configurations outside this text base split.

The verifier selects the Sierra evaluation mode from each task's reward basis. It uses `ALL` when language assertions carry no weight, including all 50 airline tasks. It uses `ALL_WITH_NL_ASSERTIONS` when the rubric counts language assertions. Sierra can score an empty assertion list locally. The 41 tasks with nonempty, scored assertions require a working judge. If that evaluation fails, the verifier preserves the independent checks and the error and leaves the reward unavailable.

## Installation / Prerequisites

The generator requires Python 3.11+, Git, and uv. The task image uses Python 3.12 and Sierra's lockfile. Several voice dependencies are required by upstream import-time initialization even in text mode. Daytona jobs require a configured Daytona account. The user simulator and nonempty scored language assertions use the upstream model `gpt-4.1-2025-04-14`. For ordinary conversations, a trusted provisioning hook can write the simulator settings to `/var/lib/tau-session/provider.env` after sandbox creation and before the solver starts. Supply shell-quoted assignments through the host secret store, set the owner to `tau-runtime` and mode to `0600`, and keep credentials out of the solver shell and the image. The simulator launcher reads this optional file. Set the judge credential separately through `[verifier.env]`. The reference solution can run without a simulator credential.

## Troubleshooting

Inspect `agent/oracle.txt`, `verifier/test-stdout.txt`, and `verifier/evaluation-error.json` in the affected trial. A successfully evaluated trial includes `verifier/verdict.json`, `verifier/trajectory.json`, and its numeric reward. For a judge-dependent task the verifier also records environment, action, and communication components separately.

## Citation

Sierra Research, τ³-bench, release v1.0.0. The build uses commit `17e07b1da2bbc0cadfddeea36412686e0604127b`. [Original source and citation information](https://github.com/sierra-research/tau2-bench/tree/17e07b1da2bbc0cadfddeea36412686e0604127b)

```bibtex
@misc{barres2025tau2,
  title = {τ²-Bench: Evaluating Conversational Agents in a Dual-Control Environment},
  author = {Victor Barres and Honghua Dong and Soham Ray and Xujie Si and Karthik Narasimhan},
  year = {2025}, eprint = {2506.07982}
}
@article{shi2026tau,
  title = {τ-Knowledge: Evaluating Conversational Agents over Unstructured Knowledge},
  author = {Quan Shi and Alexandra Zytek and Pedram Razavi and Karthik Narasimhan and Victor Barres},
  year = {2026}, journal = {arXiv:2603.04370}
}
```

## Authors & Contributions

Sierra Research developed the benchmark and task data. Victor Barres and Honghua Dong are the authors listed in the release's Python package. Dongzhikang ran the independent AutoAdapter build.
