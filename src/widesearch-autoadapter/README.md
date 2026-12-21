## WideSearch → Harbor Adapter

## Overview

WideSearch evaluates agents on broad information seeking: each task asks for one table of many entities and their attributes (for example the top universities of each subject with their ranks, fees and deadlines), collected from the web, and scores the table cell by cell against a gold table.

- **Tasks:** 200. This is every item of the Hugging Face dataset [`ByteDance-Seed/WideSearch`](https://huggingface.co/datasets/ByteDance-Seed/WideSearch) (split `full`, revision `6531a7e5`): 100 English (`ws_en_001`–`ws_en_100`) and 100 Chinese (`ws_zh_001`–`ws_zh_100`) items, one task each. The paper also reports 200 tasks. Nothing is excluded.
- **Instruction:** the original's system prompt for the item's language, the item's query word for word, the original's two tools (`search_global`, `text_browser_view`) described as shell commands with the original's tool descriptions, and one line that names the answer file `/app/answer.md`.
- **Answer handling:** the same as in the original. The verifier runs the original's scorer on the text of `/app/answer.md`, which takes the place of the agent's final message.
- **Changes from the original** (details in Notes & Caveats): the tool backends (the original's internal search service is not public), the judge model (the original's judge is not served by the gateway used here), the answer file, and the time limit of a trial.

## What is WideSearch?

WideSearch ([paper](https://arxiv.org/abs/2508.07999), [code](https://github.com/ByteDance-Seed/WideSearch)) is a benchmark by ByteDance Seed for "wide" information seeking: tasks that need many searches to fill a large table rather than one deep chain of reasoning. Each item has a query that names the table columns and asks for one Markdown table, a gold CSV table, and an evaluation spec: the key columns (`unique_columns`), the required columns, and for each column a preprocessing step (`norm_str`, `extract_number`, `norm_date`) and a metric (`exact_match`, `number_near` with a tolerance, `date_near` within 31 days, `url_match` on host names, or `llm_judge` with a criterion). The scorer aligns the answer's columns and key values with the gold table (with an LLM where needed), scores each cell, and reports for each item:

- **Success** (`score`): 1 if the whole table matches (all row and item precision/recall values are 1), else 0. The paper's headline is the **Success Rate**, the mean over items, as Avg@4 (mean of 4 trials) and Pass@4.
- **Row F1**: a row counts if all its cells match; precision over the answer's rows, recall over the gold rows.
- **Item F1**: the same over single cells.

The paper evaluates the original's own agent loop (single-agent and multi-agent modes) with several models; its judge is GPT-4.1 (`gpt-4.1-2025-04-14`).

## Adapter Features

- Generates all 200 tasks from the pinned Hugging Face revision; `--split parity` gives the 44-task parity set, `--language en|zh` one language.
- Each task sandbox has the original agent's two tools as shell commands, `search_global` and `text_browser_view`. They run the same tool code (`environment/tools/tools.py`) as the original-side parity fork.
- `search_global` calls a separate search service that holds the gateway key, so that no agent can read that key. The service runs a model web search through an OpenAI-compatible gateway (`gpt-5.4-mini` with the Responses API `web_search` tool) and returns the sources.
- The verifier runs the original's scorer (`evaluate_single_query`, copied unchanged with its data loader and metrics) on `/app/answer.md`. It installs the scorer's pinned packages in a fresh virtual environment at verification time. The judge model and key come from `[verifier.env]`.
- `reward` is the original's item `score` (table success). `reward.json` also holds the original's precision, recall and F1, by row and by item.
- A custom Harbor agent, `widesearch_autoadapter.agent.widesearch_agent:WideSearchAgent`, is the original's single-agent loop (system prompt, tool schemas, 50-step limit, error handling), copied from the original. It calls the model through an OpenAI-compatible endpoint and runs each tool call as a command in the task sandbox.
- Files that the standard layout does not have:
  - `src/widesearch_autoadapter/instruction.py`: builds `instruction.md`, and gives the custom agent the raw query back.
  - `src/widesearch_autoadapter/agent/`: the custom agent. `agent/original/` holds the copied loop.
  - `src/widesearch_autoadapter/search_service/`: the search service (`service.py`, standard library only) and a launcher that runs it in a Daytona sandbox (`daytona_service.py`).
  - `src/widesearch_autoadapter/compute_metrics.py`: the original's summary numbers (Avg@N, Pass@N / Max@N) from Harbor job folders.
  - `task-template/environment/tools/`: the tool code and the shell commands.
  - `task-template/tests/evaluate.py`, `tests/widesearch/`, `tests/requirements.txt`: the shim around the original's scorer, the scorer's files, and its pinned packages. Each task also has `tests/item.json` and `tests/gold.csv`.
  - `task-template/solution/answer.md`: generated per task, the oracle answer (the gold table as a Markdown table).
  - The copied files of the original (`agent/original/`, `tests/widesearch/`, `environment/tools/tools.py`) are the original's files at commit `9825ba7` with only the changes of the original-side fork (model client, config entries, tool backends) and standard logging instead of loguru in the agent copy. They keep the paths that this adapter does not call (for example the Bing request code, `Runner.run_until_stop` and the original's other judge-reply parser), so that they can be compared with the original line by line. `tools.py` is the same file as in the fork.
  - `run_widesearch-autoadapter_parity.yaml`: runs the parity set with the custom agent.

## Generated Task Structure

```
datasets/widesearch-autoadapter/
├── ws-en-001/
│   ├── task.toml                 # name bytedance-seed/widesearch-autoadapter-ws-en-001; judge and search settings
│   ├── instruction.md            # system prompt + query + tools as commands + answer file
│   ├── environment/
│   │   ├── Dockerfile            # python:3.11-slim + the tools' packages
│   │   └── tools/                # tools.py (search_global, text_browser_view), cli.py, call_tool.py
│   ├── solution/
│   │   ├── solve.sh              # copies answer.md to /app/answer.md
│   │   └── answer.md             # the gold table as one ```markdown table
│   └── tests/
│       ├── test.sh               # installs the scorer's packages, runs evaluate.py
│       ├── evaluate.py           # builds the scorer's inputs, writes reward.json
│       ├── requirements.txt
│       ├── item.json             # instance_id, query, evaluation spec, language
│       ├── gold.csv              # the item's gold table
│       └── widesearch/src/       # the original's scorer (evaluation/, utils/, agent/schema.py)
└── ...
```

Adapter code:

```
src/widesearch-autoadapter/
├── README.md
├── adapter_metadata.json
├── parity_experiment.json
├── pyproject.toml
├── uv.lock
├── run_widesearch-autoadapter.yaml
├── run_widesearch-autoadapter_parity.yaml
└── src/widesearch_autoadapter/
    ├── adapter.py, main.py, instruction.py, compute_metrics.py
    ├── agent/                    # custom agent (widesearch_agent.py) + original/ (copied loop)
    ├── search_service/           # service.py, daytona_service.py
    └── task-template/
```

## Run Evaluation / Harness

Every run needs three things besides the agent's own model key:

1. **The judge** (verifier only): `JUDGE_API_KEY` and `JUDGE_BASE_URL` of an OpenAI-compatible endpoint, and optionally `JUDGE_MODEL` (default `gpt-5.4-mini`).
2. **The search service**: `SEARCH_SERVICE_URL` and `SEARCH_SERVICE_TOKEN`. Start it with a gateway key that can run `gpt-5.4-mini` with the `web_search` tool. The service keeps that key; the task sandbox only gets the service URL and token, which allow searches and nothing else.

   ```bash
   # In a Daytona sandbox (needs DAYTONA_API_KEY; reads OPENAI_API_KEY / OPENAI_BASE_URL of the gateway):
   cd src/widesearch-autoadapter
   uv run --with "harbor[daytona]==0.30.0" python -m widesearch_autoadapter.search_service.daytona_service start --env-file search.env
   set -a; . ./search.env; set +a          # exports SEARCH_SERVICE_URL / SEARCH_SERVICE_TOKEN
   # ... runs ...
   uv run --with "harbor[daytona]==0.30.0" python -m widesearch_autoadapter.search_service.daytona_service stop --env-file search.env
   ```

   Or run `python3 src/widesearch_autoadapter/search_service/service.py` on any host that the task sandboxes can reach, with `OPENAI_API_KEY`, `OPENAI_BASE_URL` and `SEARCH_SERVICE_TOKEN` set.
3. **Network** in the task sandbox (public by default): the tools reach the search service and the web, and the verifier installs packages from PyPI.

### Running with Datasets Registry

```bash
# Oracle (reference answers)
harbor run -d bytedance-seed/widesearch-autoadapter -a oracle

# The original's agent loop (custom agent; the adapter package must be importable)
PYTHONPATH=src/widesearch-autoadapter/src harbor run -d bytedance-seed/widesearch-autoadapter \
  --agent-import-path widesearch_autoadapter.agent.widesearch_agent:WideSearchAgent \
  -m deepseek-v4.1-flash

# Another agent
harbor run -d bytedance-seed/widesearch-autoadapter -a <agent_name> -m "<model_name>"

# The 44-task parity set
harbor run -d bytedance-seed/widesearch-autoadapter@parity -a oracle
```

The custom agent reads `OPENAI_API_KEY` and `OPENAI_BASE_URL` for its model, as the original's client does. `-m` names the model; models without an entry in the original's config get the same settings as the parity model (`max_tokens` 65535; change with `--ak max_tokens=<n>`).

### Using Job Configurations

```bash
# Oracle on all 200 tasks (the default agent of the config)
harbor run -c src/widesearch-autoadapter/run_widesearch-autoadapter.yaml

# The parity set with the custom agent
PYTHONPATH=src/widesearch-autoadapter/src harbor run -c src/widesearch-autoadapter/run_widesearch-autoadapter_parity.yaml

# A local dataset path
harbor run -p datasets/widesearch-autoadapter -a <agent_name> -m "<model_name>"

# Resume a job (for example after sandbox errors)
harbor job resume -p jobs/<job_name>
```

### Running Individual Trial

```bash
harbor trial start -p datasets/widesearch-autoadapter/ws-en-001 -a oracle
harbor trial start -p datasets/widesearch-autoadapter/ws-en-001 -a <agent_name> -m "<model_name>"
```

### Reported numbers

`reward` is the original's item success score (0 or 1), so Harbor's mean reward of a job is the **Success Rate** (Avg@1). The original's other numbers come from `reward.json`:

```bash
cd src/widesearch-autoadapter
uv run python -m widesearch_autoadapter.compute_metrics ../../jobs/<run1> ../../jobs/<run2> ...
```

For each run this prints the mean over tasks of `score`, `f1_by_row` and `f1_by_item`. Over N runs it prints the original's summary (`calc_summary_results`): for each task the mean, max and min over runs, then the mean over tasks. Success Rate Avg@N = mean over tasks of the mean `score`, Pass@N = mean over tasks of the max `score`; Row/Item F1 Avg@N and Max@N likewise.

## Usage: Create Task Directories

```bash
cd src/widesearch-autoadapter
uv run widesearch-autoadapter --output-dir ../../datasets/widesearch-autoadapter
```

| Option | Default | Effect |
|---|---|---|
| `--output-dir` | `datasets/widesearch-autoadapter` at the repo root | where the task folders go |
| `--split full\|parity` | `full` | `full`: 200 tasks; `parity`: the 44-task parity set |
| `--language all\|en\|zh` | `all` | `en`: 100 tasks, `zh`: 100 tasks |
| `--task-ids` | all | e.g. `ws_en_001 ws-zh-002` |
| `--limit` | none | the first N tasks (sorted by instance id) |
| `--overwrite` | off | regenerate existing task folders |
| `--data-dir` | download | a local copy of the Hugging Face dataset instead of the pinned download |

The generator downloads `widesearch.jsonl` and `widesearch_gold/*.csv` at revision `6531a7e5b497d44c8912407e0cb3dc95bd98cc09` (about 3 MB).

## Comparison with Original Benchmark (Parity)

Parity runs the original's own agent on both sides: its single-agent loop at commit `9825ba7` (system prompt, tool schemas, 50-step limit, error handling), named `widesearch-agent@9825ba7` here, with the model `deepseek-v4.1-flash` (served as `deepseek-v4-1-flash-261214`). On the original side, the original runner (`scripts/run_infer_and_eval_batching.py`) ran from the fork [MrLYG/WideSearch](https://github.com/MrLYG/WideSearch/tree/harbor-parity) (branch `harbor-parity`, one commit on `9825ba7` that adds an OpenAI-compatible client, the model and judge entries and the public tool backends) in its own Daytona sandbox. On the Harbor side, the same loop is the custom agent of this adapter, which runs each tool call as a command in the task sandbox. The original evaluates only this agent, so it is the agent whose scores the benchmark defines. Both sides used the same tool code, the same search service, the same judge (`gpt-5.4-mini`), the same 44 tasks and the same concurrency (32), and ran at the same time, 4 runs per side. The parity set is a stratified sample of 44 of the 200 tasks (22%): 22 English and 22 Chinese tasks (the original's two categories, equal in size), drawn with seed 2508. For each language the generator shuffles the sorted instance ids and takes the first 22, then swaps in items until every scoring path of that language is present (`date_near` in both languages, `url_match` in ws_en_001). `uv run widesearch-autoadapter --split parity` generates it (`parity_instance_ids` in `adapter.py`).

| Agent | Model | Metric | Runs | Dataset Size | Original (mean ± SEM) | Harbor (mean ± SEM) |
|-------|-------|--------|------|--------------|-----------------------|---------------------|
| widesearch-agent@9825ba7 | deepseek-v4-1-flash-261214 | Success Rate (%) | 4 | 44 (22% of 200) | 7.39 ± 2.34 | 5.68 ± 1.14 |
| widesearch-agent@9825ba7 | deepseek-v4-1-flash-261214 | Row F1 (%) | 4 | 44 (22% of 200) | 48.46 ± 1.75 | 47.33 ± 1.37 |
| widesearch-agent@9825ba7 | deepseek-v4-1-flash-261214 | Item F1 (%) | 4 | 44 (22% of 200) | 73.79 ± 0.96 | 71.97 ± 0.44 |

The run ranges overlap for all three metrics (runs, original / Harbor: success rate 2.27, 13.64, 6.82, 6.82 / 9.09, 4.55, 4.55, 4.55; row F1 45.28, 52.92, 49.52, 46.11 / 48.36, 44.95, 45.29, 50.72; item F1 71.80, 76.30, 74.10, 72.95 / 70.91, 71.86, 72.04, 73.07); the original side's wider spread comes mostly from its run 2, while the run-to-run variance per task is the same on both sides within noise and the per-task means do not differ significantly (paired over the 44 tasks, |t| ≤ 1.14). The oracle scores 1 on 193 of the 200 tasks (mean reward 0.965); the tasks below 1 are listed in Notes & Caveats.

Additional (each side on its own, not a parity metric): Pass@4 success rate (a task counts when any of the 4 runs solves it): original 15.91% (7 tasks), Harbor 11.36% (5 tasks).

Original side (fork, branch `harbor-parity`; see its README):

```bash
git clone -b harbor-parity https://github.com/MrLYG/WideSearch.git && cd WideSearch
bash prepare-env.sh
# Search service (holds the gateway key; answers only search requests):
OPENAI_API_KEY=<gateway key> OPENAI_BASE_URL=<gateway>/v1 SEARCH_SERVICE_TOKEN=<token> python3 scripts/search_service.py &
IDS=ws_en_001,ws_en_005,ws_en_007,ws_en_011,ws_en_016,ws_en_026,ws_en_030,ws_en_039,ws_en_040,ws_en_043,ws_en_048,ws_en_050,ws_en_054,ws_en_064,ws_en_065,ws_en_067,ws_en_070,ws_en_073,ws_en_077,ws_en_080,ws_en_093,ws_en_094,ws_zh_001,ws_zh_007,ws_zh_008,ws_zh_018,ws_zh_021,ws_zh_023,ws_zh_029,ws_zh_032,ws_zh_036,ws_zh_038,ws_zh_041,ws_zh_043,ws_zh_057,ws_zh_064,ws_zh_066,ws_zh_067,ws_zh_069,ws_zh_072,ws_zh_082,ws_zh_088,ws_zh_089,ws_zh_098
for RUN in run1 run2 run3 run4; do
  OPENAI_API_KEY=<model key> OPENAI_BASE_URL=<gateway>/v1 SEARCH_SERVICE_URL=<service URL> SEARCH_SERVICE_TOKEN=<token> \
  PYTHONPATH=. .venv/bin/python scripts/run_infer_and_eval_batching.py --model_config_name deepseek-v4.1-flash \
    --stage infer --trial_num 1 --instance_id $IDS --response_root data/$RUN --result_save_root data/$RUN --thread_num 32 --use_cache
  JUDGE_API_KEY=<judge key> JUDGE_BASE_URL=<gateway>/v1 \
  PYTHONPATH=. .venv/bin/python scripts/run_infer_and_eval_batching.py --model_config_name deepseek-v4.1-flash \
    --stage eval --trial_num 1 --instance_id $IDS --response_root data/$RUN --result_save_root data/$RUN --thread_num 32 --use_cache
done
# Each run's numbers: data/<run>/deepseek-v4.1-flash_trial_num_1_summary.json (avg_n of score, f1_by_row, f1_by_item)
```

Harbor side (from the repository root):

```bash
cd src/widesearch-autoadapter && uv sync && uv run widesearch-autoadapter --output-dir ../../datasets/widesearch-autoadapter && cd ../..
# Search service in a Daytona sandbox (reads the gateway's OPENAI_API_KEY / OPENAI_BASE_URL):
(cd src/widesearch-autoadapter && uv run --with "harbor[daytona]==0.30.0" python -m widesearch_autoadapter.search_service.daytona_service start --env-file ../../search.env)
set -a; . ./search.env; set +a
for RUN in 1 2 3 4; do
  PYTHONPATH=src/widesearch-autoadapter/src JUDGE_API_KEY=<judge key> JUDGE_BASE_URL=<gateway>/v1 \
  OPENAI_API_KEY=<model key> OPENAI_BASE_URL=<gateway>/v1 \
  harbor run -c src/widesearch-autoadapter/run_widesearch-autoadapter_parity.yaml --job-name parity-run$RUN -y
done
(cd src/widesearch-autoadapter && uv run python -m widesearch_autoadapter.compute_metrics ../../jobs/parity-run1 ../../jobs/parity-run2 ../../jobs/parity-run3 ../../jobs/parity-run4)
```

Links:
- Original benchmark: https://github.com/ByteDance-Seed/WideSearch (data: https://huggingface.co/datasets/ByteDance-Seed/WideSearch)
- Original-side fork: https://github.com/MrLYG/WideSearch/tree/harbor-parity
- Adapter PR: https://github.com/harbor-index/adapter-automation/pull/43
- Dataset PR: https://github.com/harbor-framework/harbor-datasets/pull/399
- Parity results: https://huggingface.co/datasets/kendx/parity-experiments/discussions/12

## Notes & Caveats

**Tools: search and page reading.** The original agent's tools call ByteDance's internal search and page-reading service. The paper used Bing search and a page reader. That service is not public, and the original README asks users to implement the tools. Here both sides of parity use the same tool code:
- `search_global` is a **model-run web search through an OpenAI-compatible gateway**, not a raw search engine. The search service sends the query to `gpt-5.4-mini` with the Responses API `web_search` tool and returns the sources that the web search found. The tool lists them in the lines of the original's `search_bing`: `[index]`, `[title]` (only when the source has one), `[siteName]` (the host) and `[Url]`. There are no dates and no snippets. `summary_type` and `use_english` are accepted but have no effect.
- `text_browser_view` fetches the URL and extracts the text with BeautifulSoup (HTML) or pypdf (PDF), as the authors suggest in issue #2. It returns up to 20,000 characters and does not summarize by `description`. It sends a browser User-Agent first and, on HTTP 403/429, one more request with a descriptive one, because Wikimedia blocks scripts that send a browser User-Agent.

Scores therefore measure the same loop with other tools than the paper. They are comparable between the two parity sides, not with the paper's numbers.

**The benchmark's own data is public.** The queries and gold tables are on Hugging Face and GitHub. Both tools drop search results whose URL has the word `widesearch` and refuse to open such URLs. The tool code in the sandbox matches that word by its SHA-256 digest, so the code does not name the benchmark. An agent that guesses the word can still check it against the digest, and `tools.py` keeps the original's MIT copyright header (ByteDance), which the license requires. The paper's runs predate the data release. An agent with a shell (any standard Harbor agent) can still reach the web directly from the sandbox. With network access, an agent's commands can also reach its model endpoint, so give the agent a key that serves only the model under test. The search token in the sandbox only allows searches.

**Judge.** The original's judge is `gpt-4.1-2025-04-14` (`default_eval_config`: `max_tokens` 10240; its `temperature: 0` sits outside the request arguments and is not sent). The gateway used here does not serve it. The tasks default to `gpt-5.4-mini` (served as `gpt-5.4-mini-2026-03-17`), with the original's prompts, token limit, 8 retries and parsing. Both parity sides and the oracle used it. Set `JUDGE_MODEL` to use another judge. The judge also aligns column names and key values between the answer and the gold table (the original's `primary_key_preprocess`), so its errors can fail correct cells. This happens mostly in very large tables and in long text cells (see the oracle results). Stronger judges that write a step-by-step analysis before the scores (tested: `claude-sonnet-4-6`, `claude-haiku-4-5`) are cut off by the original's 10240-token limit on large judged columns.

**Model names.** `deepseek-v4.1-flash` is the agent's model in the parity runs (served as `deepseek-v4-1-flash-261214`). `gpt-5.4-mini` appears twice, as the judge and as the model that runs the web search in the search service. It is never the agent's model.

**Oracle results below 1.** The oracle answer (the gold table as one Markdown table) scores 1 on 193 of the 200 tasks with the judge `gpt-5.4-mini` (mean reward 0.965). ws-zh-068 cannot score 1 (see the next paragraph). The other six fail on errors of the judge, which the original's scorer uses to align keys and to score judged columns:
- ws-en-007: the judge gives 0 to one `Backup Crew Names` cell that equals the reference (37 rows).
- ws-en-057: the judge gives 0 to one long `Nominations` cell that equals the reference except for line breaks.
- ws-en-070: the judge gives 0 to 6 long `requirements` cells that equal the reference except for line breaks.
- ws-en-093: the judge gives 0 to 3 `Authors` cells of about 1,000 characters that equal the reference (129 rows).
- ws-zh-006: the judge gives 0 to 3 `产品系列` cells that equal the reference (285 rows).
- ws-zh-086: the judge's key alignment maps `声入人心男团Super Vocal` to the other reference key `声入人心男团`, so 4 of the 1,037 reference rows are not matched.

These judge errors vary from run to run. In another oracle run on the same tasks with the same judge, ws-en-007, ws-en-057 and ws-en-093 scored 1, and two other tasks failed: ws-en-084 (a judge reply for the `location(school)` column had no JSON that the original's parser can read, and the original then scores every cell of that column 0) and ws-zh-008 (the key alignment mapped answer keys that equal reference keys to other reference keys, for example `物理` → `物理(必须选考)`; the reference has both forms). Other tasks with large tables or long judged cells can fail the same way. The judge reads the agent's answers in the same way, so the same errors can lower an agent's score.

**What a Markdown table cannot hold.** The original's parser splits the reply into lines and every line on `|`. A reference cell with a line break or a `|` cannot be written in one table cell. The oracle answer writes line breaks as spaces and `|` as `/`. For columns scored by `exact_match` this cannot match a reference with a line break (`norm_str` keeps line breaks). This is why ws-zh-068 cannot score 1. Judged columns with such cells (for example ws-en-057, ws-en-070, ws-zh-002) depend on the judge.

**Quotes at the start of a cell.** The original's parser reads the table with pandas' CSV reader (`sep="|"`). A cell that starts with `"` is read as a quoted field, so `"33"五粮液礼盒` becomes `33五粮液礼盒`, and the key must then be aligned by the judge. This is the original's behavior and is kept. The oracle writes such cells in quoted form (`"""33""五粮液礼盒"`), which the parser reads back exactly.

**Answer file.** The original scores the agent's final message. Here the answer is the text of `/app/answer.md`. The custom agent writes its final message there unchanged. Other agents are told to write their final reply there. No file gives 0 on every metric, like a missing response in the original.

**Instruction for other agents.** `instruction.md` holds the original's system prompt, the query word for word, and the two tools as shell commands with the original's descriptions and parameters. The custom agent does not read the instruction as a prompt. It sends the original's messages (system prompt, query) and tool schemas, and checks that `instruction.md` is the one this adapter made. The experiments here ran only the custom agent; no standard Harbor agent was run.

**Judge outages.** When a judge call still fails after the original's 8 tries, the original records 0 for that item ("evaluator error"). Here the verifier ends without a reward, so that Harbor reports an error and the trial can be resumed. The original side's procedure evaluates such items again as well (fork README). In the parity runs no judge call failed after all tries on either side.

**Other scorer errors.** The original's scorer can also raise an error while it scores an answer. When no row of the answer matches a gold row, pandas fails on the empty table (`ValueError: Cannot set a DataFrame with multiple columns to the single column …`). The original then records 0 on all metrics ("evaluator error"), and the verifier does the same. Every metric would be 0 without the error as well, so the error itself changes no score. Which rows match depends on the judge's key alignment, so the same answer can match rows on another try. In the parity runs this happened twice, both on ws_zh_008 (original side, runs 3 and 4). The key alignment of this 1,458-row table varies a lot between judge calls: the run 4 answer, scored twice more with the verifier code, matched 107 and 51 rows.

**Judge replies that cannot be parsed.** When a judge reply has no JSON that the original's parser can read, the original scores every cell of that judged column 0, and a failed key alignment keeps the answer's own keys. This is kept.

**Time limit.** The original has no time limit. Its loop ends after 50 model steps, and each tool call is limited to 120 s and each model call to 300 s with 8 tries. The agent timeout here is 7200 s. In the parity runs the longest Harbor trial took 64.6 minutes (mean per run 14.5–27.2 minutes) and the longest original-side item 68.4 minutes, so no trial came near the limit and it changed no score.

**Reported numbers.** The paper reports Avg@4 and Pass@4 over 4 trials. A Harbor job with one trial per task gives Avg@1. `compute_metrics.py` computes the original's Avg@N, Pass@N and Max@N over several jobs.

**Verifier packages.** The verifier installs the scorer's pinned packages (pandas, dateparser, openai, …, the versions of the original's `uv.lock`) from PyPI when it runs, so the task sandbox needs network access during verification.

**The custom agent's client.** The custom agent uses the original's client code under Harbor's own `openai` package (3.x). The original side uses `openai` 1.91.0. The first request of three tasks was compared: messages, tool schemas, model and `max_tokens` are the same on both sides.

## Installation / Prerequisites

- Harbor (the experiments used `harbor` 0.30.0) and a sandbox provider (the experiments used Daytona; Docker works too).
- `uv`, then `cd src/widesearch-autoadapter && uv sync` (Python ≥ 3.11; dependencies: `huggingface-hub`, `pandas`).
- Keys:
  - the agent's model key (`OPENAI_API_KEY` / `OPENAI_BASE_URL` for the custom agent);
  - the judge: `JUDGE_API_KEY`, `JUDGE_BASE_URL`, optionally `JUDGE_MODEL`. Used only by the verifier, to align columns and keys and to score `llm_judge` columns;
  - the search service: a gateway key for the service itself, and `SEARCH_SERVICE_URL` / `SEARCH_SERVICE_TOKEN` for the tasks (see "Run Evaluation / Harness").
- Resources per task (set by this adapter; the original states none): 1 CPU, 4 GB memory, 10 GB disk. The verifier's install and scoring of the largest table (1,458 gold rows) stay well inside them.

## Troubleshooting

- **A trial ends with a verifier error and no reward.** Either the scorer's packages could not be installed (see `verifier/install.log`), or a judge call still failed after the original's 8 tries (the gateway was down). Both are infrastructure failures, not answers. Resume the job: `harbor job resume -p jobs/<job>`.
- **`search_global` prints an error such as `SYSTEM_ERROR ... Cannot connect`.** `SEARCH_SERVICE_URL` / `SEARCH_SERVICE_TOKEN` were not set for the job, or the search service stopped.
- **Many pages return "Read url failed".** Some sites block automated readers or need JavaScript; the tool returns what a plain HTTP fetch gets.
- **`instruction.md was not made by this adapter`** from the custom agent: the task folder was edited or generated by another version; regenerate it.

## Citation

```bibtex
@misc{wong2025widesearchbenchmarkingagenticbroad,
      title={WideSearch: Benchmarking Agentic Broad Info-Seeking},
      author={Ryan Wong and Jiawei Wang and Junjie Zhao and Li Chen and Yan Gao and Long Zhang and Xuan Zhou and Zuo Wang and Kai Xiang and Ge Zhang and Wenhao Huang and Yang Wang and Ke Wang},
      year={2025},
      eprint={2508.07999},
      archivePrefix={arXiv},
      primaryClass={cs.CL},
      url={https://arxiv.org/abs/2508.07999},
}
```

## Authors & Contributions

This adapter is developed and maintained by Yuangang Li (liyuangang66@gmail.com).

**Issues and Contributions:**
- Submit issues and pull requests to the adapters repository.
- The benchmark is by Ryan Wong, Jiawei Wang, Junjie Zhao, Li Chen, Yan Gao, Long Zhang, Xuan Zhou, Zuo Wang, Kai Xiang, Ge Zhang, Wenhao Huang, Yang Wang and Ke Wang (ByteDance Seed).

## Acknowledgement

> API inference compute for running parity tests is generously supported by [2077AI](https://www.2077ai.com/) (https://www.2077ai.com/).
