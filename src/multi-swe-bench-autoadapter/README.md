# Multi-SWE-bench

## Overview

The authors' verified release contains 1,632 repository repair problems in seven languages across 39 repositories. This build can generate 1,629 runnable tasks. The release inventory retains the three withheld IDs. The generator uses the authors' issue text, per-instance images, gold patches, log parsers and test transitions.

## What is Multi-SWE-bench?

A solver edits a repository to resolve a reported issue. The authors compare Agentless, SWE-agent and OpenHands variants across languages. The benchmark reports the fraction of resolved issues, including per-language rates. [Paper](https://arxiv.org/abs/2504.02605) · [Evaluation harness](https://github.com/multi-swe-bench/multi-swe-bench/tree/24f493f8a103e72312ded4f6b9c89f081d69cb09)

## Adapter Features

- The agent starts at the authors' base commit with the dependencies installed in the per-PR image and receives the published MopenHands language-specific prompt.
- A fresh verifier receives a Git diff including added files. The test runner receives the candidate patch and official test patch. A separate process parses its combined output using the pinned repository implementation.
- The release manifest pins JSONL bytes by SHA-256 and images by registry digest. The generator supports offline reuse of the source data.

## Generated Task Structure

Each directory contains the instruction, task manifest, an agent Dockerfile and Compose definition, a reference patch and solve script. The tests directory contains the separate verifier definition, the pinned scorer and repository module, reference test transitions, the official test patch and the grading entry point.

## Run Evaluation / Harness

From the repository root, check available Daytona US capacity before starting a job. The single task below reserves four CPUs, 8 GiB of RAM and 12 GiB of disk. Use a distinct job label for each invocation.

```bash
DAYTONA_TARGET=us uvx --python 3.12 --from 'harbor[daytona,adapter]==0.28.0' harbor run \
  -p datasets/multi-swe-bench-autoadapter -i cli-cli-2222 -a oracle -e daytona -n 1 \
  --max-retries 0 --ek auto_snapshot=false --job-name multiswe-fresh-1215-readme-smoke \
  --ek 'labels={"autoadapter_owner":"Dongzhikang","autoadapter_job":"multiswe-fresh-1215-readme-smoke"}'
```

## Usage: Create Task Directories

```bash
cd src/multi-swe-bench-autoadapter
uv sync --locked
uv run multi-swe-bench-autoadapter --output-dir ../../datasets/multi-swe-bench-autoadapter
uv run multi-swe-bench-autoadapter --split parity --output-dir ../../datasets/multi-swe-bench-sample
```

The default split is full. The parity split selects 151 tasks. Use `--language` to filter a split, `--data-dir` for a local release cache, `--task-ids` for specific IDs, `--limit` for a deterministic prefix and `--overwrite` to replace existing tasks.

## Comparison with Original Benchmark (Parity)

### Historical Harbor adapter comparison

The [historical Harbor adapter](https://github.com/harbor-framework/adapters/blob/543861e1ad298c5d94f2480e9cbad74587041864/src/multi-swe-bench/parity_experiment.json) used Codex 0.101.0 with GPT-5-mini on 70 tasks, ten per language. Its published per-language Harbor rates give 31, 33 and 30 resolutions. This adapter used Terminus-2 2.0.0 with DeepSeek V4.1 Flash on a fixed 151-task sample. These are independent experiments with different task selections and models. The observed ranges overlap. The difference cannot be attributed to the adapter alone.

| Agent | Model | Metric | Runs | Dataset Size | Historical Harbor (mean ± SEM) | Current Harbor (mean ± SEM) |
|---|---|---|---:|---:|---|---|
| Terminus-2 2.0.0 | deepseek-v4.1-flash | Resolved rate (%) | 3 | 151 | — | 45.6954 ± 1.0116 |
| Codex 0.101.0 | gpt-5-mini | Resolved rate (%) | 3 | 70 | 44.7619 ± 1.2599 | — |

The three current runs resolved 67, 72 and 68 tasks. Each run's rate is 100 times the number of resolved issues divided by its sample size. The table reports the mean of the three rates and their sample standard deviation divided by the square root of three. The pooled difference is +0.93 percentage points for the current adapter. Each task has equal weight within its run. The mean is taken across the three run rates.

The sample size is ceil(166 / (1 + 165 / 1632)) = 151. The draw uses seed 1215 and the 1,629 runnable tasks. It assigns one slot to each of 41 strata across 39 repositories, then allocates remaining slots by largest proportional deficit. The zstd log parser has separate branches for PRs 1230–1748, 1831–2703 and all other PRs.

Each run includes one scored patch per selected task. The upstream parser reproduced all 453 scores from the saved test logs. In round one, 27 submitted patches were regraded after verifier updates and three received missing grades. Rounds two and three each recovered six missing grades from existing patches. The 42 regrades kept the submitted patch fixed. Parser replay checks scoring consistency on the recorded output.

### Reproduction

Generate the full dataset with the commands above. From the repository root, set the Daytona and model credentials on the host. The sample configuration selects the fixed 151 names from the full dataset and includes the terminal-tools overlay. Use a distinct job name for each repetition. Update the example owner and job labels in the YAML for shared accounts.

```bash
for i in 1 2 3
do
  DAYTONA_TARGET=us uvx --python 3.12 --from 'harbor[daytona,adapter]==0.28.0' harbor run \
    -c src/multi-swe-bench-autoadapter/run_multi-swe-bench-autoadapter_parity.yaml \
    --job-name "multiswe-sample-$i" -y
done
```

The historical values come from the [published comparison](https://github.com/harbor-framework/adapters/blob/543861e1ad298c5d94f2480e9cbad74587041864/src/multi-swe-bench/parity_experiment.json) and [adapter PR](https://github.com/harbor-framework/harbor/pull/400). The 453 scored solver records give an estimated $99.19 at [DeepSeek’s public peak rates](https://api-docs.deepseek.com/quick_start/pricing/). This estimate excludes discarded attempts, verification and controls. Actual gateway charges are unknown. The task timeout is one hour. The reported rates retain scores from collected patches even if the agent reached the time limit.

[Adapter PR](https://github.com/harbor-index/adapter-automation/pull/46) · [Dataset PR](https://github.com/harbor-framework/harbor-datasets/pull/415) · [Experiment results](https://huggingface.co/datasets/kendx/parity-experiments/discussions/14)

## Notes & Caveats

- GitHub CLI 9868 uses a fresh Go compiler cache after its linker could not open a precompiled archive. The author image supplies the original Go modules and compiler. The corrected gold run recovered all expected transitions.

- The 56 Day.js verifiers run the published test script over an internal Docker bridge. Its post-test Codecov command prints a local notice. Coverage reports stay in the runner. Twenty-five tasks share a timing-sensitive Hungarian locale fixture. Their released Jest 22 suite runs with four workers, one per allocated CPU.
- Day.js 1047, 1112, 1160 and 1161 received gold reward 0. The timezone plugin uses today’s offset to interpret historical dates. Each direct full suite and Daytona run failed the same three timezone checks in December. In focused controls using the repository’s clock fixture, all tests passed in July, with 22, 25, 28 and 26 cases respectively. The production verifier uses the real clock.
- The pinned data tree also contains 500 Python comparison records and 105 records from a later Kotlin-SWE-benchmark contribution. The seven paper-benchmark language files match the authors' 1,632 verified PR image entries exactly. [Dataset release](https://huggingface.co/datasets/ByteDance-Seed/Multi-SWE-bench/tree/56ff018c04a38e27ada1e9d0a6d5839a51f88f0d)
- The generator withholds three issue-specific vulnerability reproductions. Their IDs are `facebook__zstd-1008`, `jqlang__jq-2839`, and `fasterxml__jackson-databind-3621`. The official release size remains 1,632.
- The MopenHands conversion uses the first resolved issue's title and body. The later optional hints did not appear in this runner. Tasks preserve the published prompt and workspace name. Harbor collects working-tree changes as a patch. Binary diffs are preserved.
- The agent image removes grading patches and prunes later history in the primary repository. The verifier starts a fresh instance of the author image. Reports require a valid transition profile and all expected pass-to-pass, fail-to-pass, skip-to-pass and new-to-pass tests. Nonzero suite exit codes can produce parseable results. An empty or inapplicable patch normally yields zero. A missing workspace collection or failed verifier service is an execution error.
- Clap 941 receives gold reward 0 both on Daytona and in the direct author image. Its successful version tests write the CLI version into Rust test status lines. The upstream parser misses the required `version_short` name.
- GitHub CLI 5380’s Daytona gold scored 0 when its local mock port notification exceeded the 30-second deadline. The source starts its notification listener and update in separate goroutines. Both direct full-suite controls passed the port test. Ordering the update before listener registration reproduced the recorded timeout in a diagnostic copy.
- GitHub CLI 7646’s gold lost five required transitions after a Live Share mock waited ten minutes for a port notification. Its direct full suite earned 1. Delaying listener registration in a separate diagnostic reproduced the wait observed on Daytona.
- GitHub CLI 5049’s Jupyter test lost a race to connect to its local mock gRPC server. In the published image, the same package failed in seven of 32 independent runs at the default processor count and six of 32 with four processors.
- GitHub CLI 8935, 8969 and 9008 scored 0 on gold. Their published Sigstore clients refresh public trust data before constructing a live verifier. The current transparency-log metadata includes an Ed25519 key that both pinned library revisions reject. For each PR, the original focused test and the full Daytona trial produced the same error.
- GitHub CLI 6739 received gold reward 0. Two upstream Jupyter tests dial a loopback gRPC server immediately after launching it asynchronously. The original test flags intermittent CI failures. Independent runs of the fixture in the pinned image reproduced the race with both the default Go schedule and four processors. GitHub CLI 6915 also received 0. Its mock RPC suite recorded three loopback refusals, and its full rebuild test failed a connection-activity assertion both locally and on Daytona.
- Gson 1703 and 1787 both receive gold reward 0 in the original image and on Daytona after a successful Maven build. The upstream parser assigns the first extras test summary to a preceding core class. The class missed in the report depends on test order. The two tasks retain their official scorer and release membership.
- gRPC Go 3351 and 3476 run Go with `GOMAXPROCS=4`. Their resolver test expects three callbacks in 40 ms. On Daytona the default schedule missed that deadline and blocked cleanup, preventing the following test from running. Both four-processor runs recovered the required tests under the original deadline.
- Mockito 3220 uses two Gradle workers with the original 2 GiB daemon heap. This allowed its native build to complete on Daytona. The other five Mockito tasks retain upstream concurrency. On 3129, the worker count affects which build tasks finish before Gradle stops on a failing test.
- Dubbo 7041 opens `java.util` to its JVM test code. The released unit-test fixture uses reflection supported by its JDK 8/11 CI. Granting the fixture access on the published JDK 17 image prevents an order-dependent logger failure.
- Material UI 25815 runs its icon-builder fixtures with a private, 512 MiB memory-backed temporary directory. This preserves the native Mocha deadlines when writing the test SVG files.
- All 48 Vue revisions contain an asynchronous-component test with a 1 ms loading check and a 16 ms error check. Forty-one run Vitest with four visible CPUs. The other seven use a Vitest version that counts host processors even with CPU affinity set. Their verifiers use Vitest’s worker settings to assign three suite workers and leave one CPU for the parent.
- The 105 Svelte revisions on Vitest 2.0.5 expose four CPUs to its worker pool. On 14468 the original Daytona suite exceeded two five-second server-side rendering deadlines while collecting 25 test files. With three workers and the original deadlines, gold matched all 5,563 released statuses.
- Svelte 9784’s image build tolerated an incomplete pnpm install, leaving Vitest without an executable link. The agent and verifier complete the release’s frozen-lockfile install. Gold then produced all 3,987 expected pass entries, even though the browser suite still exited with missing Chromium.
- Simdjson 949, 954 and 958 build a performance comparison against a moving `master` branch. Each verifier uses the copy shipped in its PR image, commit `726c3eb6`. The dataset omits the historical comparison SHA. The public branch fetched during verification requires C++20 support that these images lack. With the bundled revision, CTest ran every check, including the failing `checkperf` comparison. The author’s parser reproduced the release’s 46 passing names on 949 and 954 and 47 on 958.
- Tasks request four CPUs, 8 GiB of memory and 12, 20 or 30 GiB of disk according to image size. Jackson Core, fastjson2 and Logstash verifiers request 12 GiB of memory. The agent and verifier each have one hour, except for the two LLVM source builds below. Harbor removes the agent environment before it starts the verifier.
- Ponyc 3293 and 3442 build LLVM from source. Their verifier fetches the Git commit named by the author’s submodule entry and uses four Make jobs, 20 GiB of disk and a three-hour time limit. Both gold runs matched the exact released results, with 1,443 and 1,655 named statuses respectively. Thirteen later Ponyc revisions pass four workers to the release Makefile. Its default `nproc --all` can count CPUs outside the sandbox and trigger individual test timeouts.
- Insomnia sets CPU affinity to keep Jest within the four allocated CPUs. Tracing uses two Cargo build jobs and two Rust test workers after concurrent linking exhausted the available memory. The fd verifier runs two Rust integration tests at once because each can launch its own multithreaded process.
- The MopenHands initialization resets tracked files and removes remotes. The original verifier independently uses the prepared PR image. Ten published issues contain a direct GitHub or IssueHunt link matching their own PR number. Six more contain the unqualified matching number preceded by a hash sign. The offline solver sees the author text, including those references. [Prompt construction and initialization](https://github.com/multi-swe-bench/MopenHands/blob/50625e9ca449fce3990aae44a4046430adeb9de2/evaluation/benchmarks/swe_bench/run_infer.py) · [First-issue selection](https://github.com/multi-swe-bench/MopenHands/blob/50625e9ca449fce3990aae44a4046430adeb9de2/evaluation/benchmarks/swe_bench/data/data_change.py)
- The grader owns the result files and captures the official runner's standard output and process status over separate, pre-established connections. The native benchmark allows arbitrary source changes, including build and test files, and trusts the suite output that its published parser consumes. The runner has no grader volume. Its supervisor and the original command share the runner’s root user. Code that emits misleading suite output can affect the published rule. Among the gold patches, 70 modify a build configuration and 26 modify an identifiable test path. On a transfer or parser error the verifier clears stale rewards and records the execution error.
- The ten-task smoke covers all seven languages. All ten gold patches scored 1 and all ten nop trials scored 0 on Daytona. Across all 1,629 runnable tasks, 1,613 gold patches scored 1 (99.02%) and all 1,629 nops scored 0. The sixteen gold zeros comprise five GitHub CLI mock-server timing failures, three GitHub CLI live Sigstore failures, four seasonal Day.js failures, three Gson or Clap log-parser failures and one C++ online HTTP suite failure.
- The C++ httplib 1765 gold patch failed the same 20 online HTTP tests among 292 parsed checks in both the published image and its Daytona verifier.
- Jackson Core gives verifier JVMs a maximum heap of 4 GiB. In fastjson2, JVMs use up to 3 GiB of heap and report four processors. The Go-zero verifier limits Go to two logical processors and one parallel build. These settings recovered all required transitions on Jackson Core 1204, fastjson2 2559 and Go-zero 990.
- The Logstash verifier preserves an existing `Gemfile.lock` across `gradlew clean`, supplies the native gem build tools and restores the JRuby executable path. It assigns 2 GiB to the Ruby integration test worker. The 15964 and 16569 gold patches then passed on Daytona, with 1,120 and 1,195 parsed checks.
- The verifier runner containers for Logstash 16968, 17020 and 17021 have a four-CPU quota. Their nested JVMs originally saw 64 processors, and all three suites reached the one-hour limit. Logstash derives its default pipeline worker count from the JVM. The inner quota exposes four effective processors while preserving the author image’s encoding and timezone options.
- Logstash 15233’s image lacks a Gemfile and dependency lock. Its JRuby 9.4.3.0 fails a required compliance suite with i18n 1.15.2. The verifier uses i18n 1.14.1 from the published Logstash 8.10.0 bundle when generating a Gemfile with the original compatible requirement. This recovered the required test in both the direct author image and Daytona. [Logstash 8.10.0 distribution](https://artifacts.elastic.co/downloads/logstash/logstash-8.10.0-linux-x86_64.tar.gz)
- Bat 1402 and 1518 use Rust 1.42.0, the version specified by their source CI. Rust 1.85 in the supplied images can abort the integration test binary before the configuration tests complete.

## Installation / Prerequisites

Python 3.11 or newer, uv, and Docker Compose or Harbor's Daytona backend are required. Generation uses public HTTPS reads with no publisher account. The first download caches about 1.6 GB of verified release JSONL data.

## Troubleshooting

Validate the source file checksum before regenerating a cached task. Inspect the trial exception, suite output in `verifier/official.log`, and missing transitions in `verifier/grading.json`. Sandbox, image-pull and build failures yield no verified score.

## Citation

Daoguang Zan et al. *Multi-SWE-bench: A Multilingual Benchmark for Issue Resolving*. NeurIPS 2025 Datasets and Benchmarks. [Paper](https://arxiv.org/abs/2504.02605)

```bibtex
@misc{zan2025multiswebench,
      title={Multi-SWE-bench: A Multilingual Benchmark for Issue Resolving},
      author={Daoguang Zan and Zhirong Huang and Wei Liu and Hanwu Chen and Linhao Zhang and Shulin Xin and Lu Chen and Qi Liu and Xiaojian Zhong and Aoyan Li and Siyao Liu and Yongsheng Xiao and Liangqiang Chen and Yuyu Zhang and Jing Su and Tianyu Liu and Rui Long and Kai Shen and Liang Xiang},
      year={2025},
      eprint={2504.02605},
      archivePrefix={arXiv},
      primaryClass={cs.SE},
      url={https://arxiv.org/abs/2504.02605},
}
```

## Authors & Contributions

Benchmark by Daoguang Zan and the Multi-SWE-bench team. Adapter by Dongzhikang. The upstream harness is Apache-2.0. The data card describes its CC0 terms and the original projects' licenses.

## Acknowledgement

The 2077AI model gateway provided model access for the three Harbor runs.
