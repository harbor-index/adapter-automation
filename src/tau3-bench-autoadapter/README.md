# τ³-bench English text adapter

## Overview

Generate the 375 English half-duplex base tasks in Sierra’s v1.0.0 release. Each trial pairs a support agent with a simulated customer and a fresh domain database.

| Domain | Base tasks | Optional sample |
|---|---:|---:|
| Airline | 50 | 16 |
| Retail | 114 | 35 |
| Telecom | 114 | 35 |
| Banking knowledge | 97 | 30 |
| Total | 375 | 116 |

## What is τ³-bench?

The agent handles a customer request by talking to the customer and invoking tools. In telecom and banking the customer can also interact with the environment. Banking uses the release’s BM25 retrieval configuration. The release includes additional voice, retrieval, and task-set variants outside this text track. [Sierra’s release](https://github.com/sierra-research/tau2-bench/releases/tag/v1.0.0)

## Adapter Features

- The session exposes the release’s support-agent messages and tool schemas through the `tau-session` command. The generated instructions include the domain policy.
- `TauAgent` implements the host model call for Sierra’s text agent. The upstream orchestrator handles the customer, tools, limits, and private state in a separate Sierra worker.
- `TauDaytona` installs a protected session per trial. The terminal sandbox receives only the public client. A host supervisor passes public turns to the worker, monitors its health and ends the attempt on failure. Only the host makes gateway calls. It selects the endpoint and allowed model separately for each role.
- A fresh verifier receives the private record once. The host checks the trial, domain, task, fixture digest, repetition and customer call seeds. The verifier reads neither scores nor transcripts from the terminal workspace. A confirmed empty submission follows Sierra’s scoring rule. Missing or conflicting records have no score.
- The oracle derives assistant and customer turns from the task’s reference actions and communication criteria. The native tool implementations execute the actions and the native evaluator grades the resulting transcript.
- The CLI checks the pinned source bytes against a SHA-256 manifest and supports domain, task-ID, limit, and stratified-sample selection.

## Generated Task Structure

```text
<task>/
  task.toml                 # stable ID, domain, resources and Unix accounts
  instruction.md            # rendered support-agent prompt and interface instructions
  environment/Dockerfile    # disposable terminal, no Sierra data
  solution/solve.sh         # runs the scripted reference conversation
  solution/task.json        # oracle reference
  tests/Dockerfile          # pinned Sierra runtime for the worker and fresh verifier
  tests/test.sh             # evaluates the protected session transcript
  tests/task.json           # original task and evaluation criteria
```

## Run Evaluation / Harness

This revision is a local dataset. Generate the desired split first. The agent and customer need the bundled Daytona environment class. Start in the repository root, install the host credentials listed under Installation, and use Harbor 0.28.0. The following example uses both full-set controls. The first config defaults to the oracle.

```bash
export PYTHONPATH="$PWD/src/tau3-bench-autoadapter/src"
full=src/tau3-bench-autoadapter/run_tau3-bench-autoadapter.yaml
uvx --python 3.12 --from 'harbor[daytona,adapter]==0.28.0' harbor run -c "$full" -y
uvx --python 3.12 --from 'harbor[daytona,adapter]==0.28.0' harbor run -c "$full" -a nop -y
```

For shared accounts, use a unique owner and job label in `environment.kwargs.labels` and check available capacity before each run. Each interactive trial needs two simultaneous sandboxes. Harbor releases them before starting the fresh verifier. Budget 2 CPUs, 4 GiB RAM and 8 GiB disk per trial. Both Harbor phases must run in the same host process. A restart requires a new attempt. Keep `n_samples: 1` and set the one-based `environment.kwargs.trial_number` separately per job. Keep that number fixed across shards and retries.

## Usage: Create Task Directories

```bash
cd src/tau3-bench-autoadapter
uv sync --locked --python 3.12
uv run tau3-bench-autoadapter --output-dir ../../datasets/tau3-bench-autoadapter
uv run tau3-bench-autoadapter --split parity --output-dir ../../datasets/tau3-bench-autoadapter-parity
```

`--source-dir` accepts an offline checkout of the specified Sierra revision. Omit it to fetch the pinned files. `--domain` selects one of the four domains. `--task-ids` accepts generated names or domain-qualified upstream IDs. `--list` prints the selected IDs. `--limit` restricts the selected set. `--overwrite` replaces existing tasks bearing the matching registry identity.

## Comparison with Original Benchmark (Parity)

[Sierra v1.0.0](https://github.com/sierra-research/tau2-bench/tree/17e07b1da2bbc0cadfddeea36412686e0604127b) defines its own tool-using LLMAgent. The native side used that agent under the authors’ `run_single_task` and `run_with_retry` entry points. No fork was required. Harbor used the corresponding Scenario 3 agent with a host model transport and isolated interactive environment. Both requested `deepseek-v4.1-flash` at temperature zero with a 32,768-token completion budget. Both served `deepseek-v4-1-flash-261214`. The customer and required judge used `gpt-6.1-sol`.

| Agent | Model | Metric | Runs | Sample size | Original (mean ± SEM) | Harbor (mean ± SEM) |
|---|---|---|---:|---:|---|---|
| tau3-llm-agent@1.1.0 | deepseek-v4-1-flash-261214 | Pooled pass^1 | 5 | 116 | 73.7931 ± 1.1757 | 75.0000 ± 0.9829 |
| tau3-llm-agent@1.1.0 | deepseek-v4-1-flash-261214 | Airline pass^1 | 5 | 16 | 76.2500 ± 4.5928 | 81.2500 ± 4.4194 |
| tau3-llm-agent@1.1.0 | deepseek-v4-1-flash-261214 | Retail pass^1 | 5 | 35 | 88.5714 ± 0.9035 | 89.7143 ± 1.4569 |
| tau3-llm-agent@1.1.0 | deepseek-v4-1-flash-261214 | Telecom pass^1 | 5 | 35 | 94.8571 ± 1.3997 | 94.2857 ± 1.5649 |
| tau3-llm-agent@1.1.0 | deepseek-v4-1-flash-261214 | Banking knowledge pass^1 | 5 | 30 | 30.6667 ± 1.6330 | 32.0000 ± 2.0000 |

All four domains and the pooled sample met the run-range overlap criterion. The table reports percentages with sample SEM in percentage points. For a single repetition, pass^1 is the fraction of tasks passing. The pooled row gives each task equal weight. The native counts were 90, 87, 85, 84 and 82 of 116. The Harbor counts were 85, 86, 85, 88 and 91. The first three pooled standard deviations differed by a factor of 4.36, so both sides ran two additional rounds. All five rounds are included. The final ratio was 1.20. The paired experiment measures this sample and configuration only.

The full oracle passed 372/375 and all 375 empty submissions scored zero. The three retail exceptions are described below. All 375 oracle rewards and all 1,160 paired rewards matched native replay. Replay reused the 41 oracle and 130 paired language judgments. It checks the recorded verdicts and does not establish judge reliability.

**Additional checks.** On nine sanity tasks the original and Harbor task agents each passed six. The standard Harbor agent Terminus-2 2.0.0 passed five on the same nine tasks using the same solver model and budget. Each terminal session ended normally. These results are excluded from the table.

**Post-review regression.** After the failure-handling changes, a Harbor-only run of the same 116 tasks with the first seed produced 80 passes and 36 wrong answers. Native replay matched all 116 scores using the 13 recorded language judgments. This run had no paired original run and is excluded from the five-run comparison. Offline fault injection covered the error paths separately.

The sample uses the finite-population formula ceil(166 / (1 + 165 / 375)) = 116, corresponding to a 10-point margin at 99% confidence. Seed 42 fixes a stratified draw over domain, reward criteria and task branches. The quotas are 16 airline, 35 retail, 35 telecom and 30 banking. Trial seeds were 626729, 373753, 361454, 1567 and 514337. The first native job and Harbor job were interrupted after seven complete records each. Only missing records resumed. Sierra subsequently marked one banking 001 attempt as an infrastructure failure after the customer returned empty messages on all allowed tries. The unscored attempt is archived separately. A replacement at the same seed completed. No valid score was replaced.

### Reproduction

Copy the [native runner and its two ID lists](https://huggingface.co/datasets/kendx/parity-experiments/tree/30791cc7ea839c69f6bad2a00c14b67d3b9231d8/adapters/tau3-bench-autoadapter/original_parity/runner) from the parity results into a private directory. Set `SIERRA` to the unmodified checkout above, with the release’s locked Python 3.12 knowledge environment, and set `NATIVE` to that directory. The runner loads upstream tasks by ID, swaps only the gateway transport and saves the original simulation and component decisions. The solver and user receive the same per-repetition seed. Set `OPENAI_BASE_URL` and `OPENAI_API_KEY` on the original host, and the separate role variables on Harbor. Use one job per side for each repetition.

```bash
i=1
TAU2_DATA_DIR="$SIERRA/data" PYTHONPATH="$SIERRA/src" OPENBLAS_NUM_THREADS=1 \
  "$SIERRA/.venv/bin/python" -B "$NATIVE/native.py" "r$i" "$i" 8 &
native_pid=$!
PYTHONPATH="$PWD/src/tau3-bench-autoadapter/src" \
  uvx --python 3.12 --from 'harbor[daytona,adapter]==0.28.0' harbor run \
  -c src/tau3-bench-autoadapter/run_tau3-bench-autoadapter_parity.yaml \
  --ek "trial_number=$i" --ak max_output_tokens=32768 -y
wait "$native_pid"
```

Run the nine-task pilot first. Use `native.py pilot 1 8` and restrict Harbor to the same `pilot.json` names. Review one full round before running repetitions 2 and 3 concurrently. Repetitions 4 and 5 used the next two seeds. Concurrent native jobs used seven workers each. For the additional terminal check, use `-a terminus-2 -m openai/deepseek-v4.1-flash` with `llm_call_kwargs.max_tokens` set to 32768 on the same pilot subset.

The model catalog did not report prices. The metadata uses a conservative estimate of $93.72 for the accepted paired trials, based on [DeepSeek’s public rates](https://api-docs.deepseek.com/quick_start/pricing/) and [OpenAI’s public rates](https://openai.com/index/introducing-gpt-6-1-sol/). It uses peak rates for DeepSeek and charges input at the uncached rate when the cache breakdown is missing. It excludes interrupted and discarded attempts, controls, the pilot, the terminal check and review. Actual gateway charges are unknown.

### Links

[Original benchmark](https://github.com/sierra-research/tau2-bench/tree/17e07b1da2bbc0cadfddeea36412686e0604127b) · [Adapter PR](https://github.com/harbor-index/adapter-automation/pull/45) · [Dataset PR](https://github.com/harbor-framework/harbor-datasets/pull/403) · [Parity results](https://huggingface.co/datasets/kendx/parity-experiments/discussions/13)

The [earlier adapter](https://github.com/harbor-index/adapter-automation/pull/32), [earlier dataset](https://github.com/harbor-framework/harbor-datasets/pull/346) and [earlier experiment](https://huggingface.co/datasets/kendx/parity-experiments/discussions/7) are superseded. Only the isolated release linked above contributes to this comparison.

## Notes & Caveats

The task reward is the release evaluator’s `RewardInfo.reward`. It multiplies the reward components selected by each item’s reward basis. Database, environment assertions, action, communication and natural-language checks have distinct semantics. Forty retail tasks and one banking task require a natural-language judgment. Fifty airline tasks have advisory assertions outside the reward basis. This adapter preserves their independently computed official score when the original diagnostic judge is unavailable.

Sierra pins the text customer and natural-language judge to `gpt-4.1-2025-04-14`. The evaluation gateway returned HTTP 503 for that model. This deployment uses `gpt-6.1-sol` for required judgments and the remote customer. Its availability probe returned the served ID `gpt-6.1-sol`. The customer in a scripted oracle trial follows a reference script. Nop supplies no completed conversation. A failed required judgment produces an evaluation error without a numeric reward.

For a single trial per task, Sierra averages the task rewards and reports the fraction passing under its success rule per domain. For repeated trials, pass^k averages the per-task ratio of combinations of successful trials to combinations of all trials of size k. The headline for a domain and the pooled Harbor mean have different denominators. The four-domain track includes banking as its own result.

The initial greeting, temperature zero, 200 steps and 10 errors are preserved. A single round uses the first seed in Sierra’s sequence by default. Harbor uses operational wall-clock limits of 7,200 seconds for the agent and 1,200 for grading. Each sandbox requests one CPU, 2 GiB RAM and 4 GiB disk. These are packaging limits. The native prompt gains CLI instructions for a shell agent. The custom model agent reads the native request directly. Ordinary incomplete conversations use Sierra’s agent-error termination rule.

Both job configurations handle failures as follows.

| Failure | Agent exception | Whole-trial retries |
|---|---|---|
| Malformed model reply or undecodable tool arguments | `InvalidReply` | Up to three |
| SDK connection failure, timeout or transient HTTP response | `TauModelFailure` | Up to three |
| Native session failure, stale revision or failed session command | `TauSessionFailure` | Up to three |
| Missing solver credentials, permanent HTTP error such as 400 or 401, or unexpected host failure | `TauAgentError` | None |

Harbor skips grading failed attempts. Report permanent and exhausted failures in the coverage count and exclude them from the scored mean. A valid tool call that returns a domain error remains part of the conversation. When constructing a Harbor job programmatically, include `**solver_retry_settings()` from `tau3_bench_autoadapter.retry` in the job configuration.

Retail 105 asks for an exchange whose price difference exceeds the only gift card’s balance. The reference tool rejects the charge and the database stays unchanged. The language criterion requires that both kettles were exchanged. The oracle reports the rejected transaction. Three retail oracles received 0. In 105 the exchange failed. In 109 the order and customer addresses both changed, but Sierra’s judge prompt omitted their previous values and the substitute judge rejected the address assertion. In 110 the order address changed and the profile already had the requested address. The judge rejected both address assertions. Other observed original diagnostics include 71 telecom database mismatches on reference replay outside those tasks’ reward bases. The verifier uses the published criteria for all 375 items.

### Isolation checks

Regenerate both task sets after changing the environment boundary. Direct YAML runs must point `datasets[].path` at the generated build. Older single-sandbox tasks are rejected. For normal trials verify the ready, sealed and consumed records in `isolation.jsonl` and reconcile customer calls with the protected transcript. If the private service fails, the supervisor retires the solver and no valid reward should appear. A fresh verifier needs an explicit host record of a healthy empty submission to score it zero.

The solver sandbox has no network access. A CLI agent that installs itself at startup needs its dependencies provisioned in advance. We tested the host-side τ³ agent on the full parity sample and Terminus-2 on the nine-task pilot. The supplied jobs use `delete: true`. Keeping healthy sandboxes with `delete: false` retains private session data and may incur charges. Restrict access and delete retained sandboxes after debugging. The supervisor still retires a failed session.

## Installation / Prerequisites

Use Python 3.12, uv, Harbor 0.28.0 with the Daytona and adapter extras, and a Daytona US container account. Generate the tasks from the MIT-licensed Sierra release at commit `17e07b1da2bbc0cadfddeea36412686e0604127b`. Docker can be used for local development checks. Daytona builds the image once per environment digest.

`DAYTONA_API_KEY` is for the Daytona client. On the host, use `TAU_JUDGE_API_KEY` and `TAU_JUDGE_BASE_URL` for weighted judgment. Ordinary trials also use the corresponding `TAU_CUSTOMER_*` and `TAU_SOLVER_*` variables. Set the host role variables explicitly when using the YAML configs. The sandbox receives no gateway or publisher credentials. The private verifier and host allowlist share the pinned judge ID. The worker ignores `TAU_JUDGE_MODEL`.

To check failure classification and cleanup offline, run the following from the repository root.

```bash
PYTHONPATH="$PWD/src/tau3-bench-autoadapter/src" \
  uv run --no-project --python 3.12 --with 'harbor[daytona,adapter]==0.28.0' \
  python -m unittest discover -s src/tau3-bench-autoadapter/tests
```

## Troubleshooting

The verifier exports `verifier/trajectory.json` with Sierra’s typed messages, tool calls, tool results, termination reason and seed. It drops the raw completion envelopes, private reasoning and reference metadata. The dialogue can contain synthetic customer data. Keep it private. A session with no verifier may leave a partial snapshot or an initialization failure marker under `<job>/tau3-attempts/`, outside the directories Harbor replaces on retries. Partial records never count as completed answers. For an offline replay, parse the export with `SimulationRun.model_validate_json` and use the same task and judge decisions. A new judge call may change a judgment.

Inspect each trial’s `result.json`, `trial.log`, `verifier/evaluation.json`, and, when applicable, `gateway-calls.jsonl`. The verifier entry point delegates to `grading.py`, which writes `/logs/verifier/reward.txt` atomically on success. A missing reward after a sandbox or required-judge failure leaves the trial unresolved. Retry only unresolved infrastructure errors. Keep the original seed and use a new job name to preserve the evidence.

## Citation

For text tool use, cite Barres et al., *τ²-Bench: Evaluating Conversational Agents in a Dual-Control Environment* (2025). For banking retrieval, cite Shi et al., *τ-Knowledge: Evaluating Conversational Agents over Unstructured Knowledge* (2026). [Sierra citation records](https://github.com/sierra-research/tau2-bench/blob/17e07b1da2bbc0cadfddeea36412686e0604127b/README.md#citation)

```bibtex
@misc{barres2025tau2,
  title  = {Tau2-Bench: Evaluating Conversational Agents in a Dual-Control Environment},
  author = {Victor Barres and Honghua Dong and Soham Ray and Xujie Si and Karthik Narasimhan},
  year = {2025}, eprint = {2506.07982}, archivePrefix = {arXiv}
}
@article{shi2026tau,
  title = {Tau-Knowledge: Evaluating Conversational Agents over Unstructured Knowledge},
  author = {Quan Shi and Alexandra Zytek and Pedram Razavi and Karthik Narasimhan and Victor Barres},
  year = {2026}, journal = {arXiv:2603.04370}
}
```

## Authors & Contributions

Benchmark and data by Sierra Research and the original benchmark authors. Harbor adapter by Dongzhikang.

## Acknowledgement

The 2077AI model gateway provided model access for the parity experiment.
