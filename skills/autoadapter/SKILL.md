---
name: autoadapter
description: Build a Harbor adapter for a new benchmark from scratch without human help, verify it (structure check, oracle, Codex review, parity), and open the adapter, dataset and parity pull requests. Use when the person asks to run an AutoAdapter experiment on a benchmark.
---

# AutoAdapter

Build a Harbor adapter for one benchmark in this repository. Build it from the original. The adapter only converts the original to Harbor's format. What each item asks, and what its score means, stay as in the original (see "Design"). The run ends when three pull requests are open:

1. the adapter, to `harbor-index/adapter-automation`;
2. the dataset, to `harbor-framework/harbor-datasets`;
3. the parity and oracle results, to the Hugging Face dataset `kendx/parity-experiments`.

The person answers questions only at the start (Step 0). After that, work without help. Stop and ask only for an environment problem (see "When to stop and ask").

This skill works with any coding agent. If your agent cannot ask questions with a tool, ask them as plain text. Then wait until the person replies.

## Terms

| Term | Meaning in this skill |
|---|---|
| original | The benchmark as its authors publish it: code, data and paper |
| item | One scored unit of the original: a question, a problem, an instance |
| task | One Harbor task folder, made from one item (or from the items that the original scores together) |
| solver | What answers an item: the original's model or agent, or the parity agent |
| answer | What the solver leaves for scoring: a reply, a file, the state of the work folder or of a service, a record of its actions |
| reference | The original's correct answer for an item. The oracle writes it |
| pass rule | The original's rule that decides how an answer scores: its comparisons, tolerances, limits and special cases |
| verdict | What the pass rule gives one answer: pass or fail, or points |
| score | A number that the original reports, for an item or for a set of items |
| reward | The number from 0 to 1 that the Harbor verifier writes for one trial |
| format | How an item reaches the solver, how the answer reaches the scorer, and how a task is packaged |
| conversion | Changing the format from the original's to Harbor's. A conversion does not change what the item asks or how its answer is judged |
| original side, Harbor side | The two sides of a parity run: the original's own code (or the person's fork of it) and the Harbor tasks |
| fork | The person's fork of the original, which runs the parity agent on the original side |
| guide | `docs/adapters.mdx`, Harbor's adapter guide for agents |

## Settings

These are the defaults. In Step 0, the person can change the parity model and the review. The person also picks the parity task set in Step 0.

| Setting | Value |
|---|---|
| Harbor | The latest version at the start of the run. In Step 0, get it with `uvx --python 3.12 --from "harbor[daytona,adapter]@latest" harbor --version`. Then run every Harbor command of this run with that version X: `uvx --python 3.12 --from "harbor[daytona,adapter]==X" harbor <command>` |
| Parity model | `deepseek-v4.1-flash` through the OpenAI-compatible gateway in `OPENAI_BASE_URL` (the parity API of 2077AI) |
| Review | Codex, model `gpt-6-astra`, reasoning effort `xhigh`. If the provider of this first reviewer refuses to read an adapter, the second reviewer reads it: the Antigravity CLI, model `gemini-4-argon-high`. Both reviewers use the key and the address of the gateway (`scripts/review.py`) |
| Parity sample size | If you draw a sample of parity tasks yourself, give it the size for a margin of error of 10% at 99% confidence. Draw it by category (see "Parity task set"). The person confirms the size in Round 2 |
| Capacity share | Use at most half of the free capacity. Check it again before each job |
| Adapter name | `<benchmark>-autoadapter`, where `<benchmark>` is the short lowercase name of the benchmark (for example `mybench-autoadapter`). Below, `<adapter>` means this name. Use it for the adapter folder, the dataset folder, the dataset ID, the task names and the Hugging Face folder |
| Title prefix | `[AutoAdapter Experiment] ` on every pull request |

The keys are environment variables of the shell that started you: `DAYTONA_API_KEY`, `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `GH_TOKEN`, `HF_TOKEN`. Harbor, `gh` and `hf` read them from the environment. Never print their values. Never write them to a file. Never pass them on a command line.

## Do not copy an existing adapter

It is possible that other people already made a Harbor adapter or a Harbor dataset of this benchmark. Build yours from the original. Do not copy, read or reuse an existing Harbor adapter or Harbor dataset of this benchmark. One deliberate break of these rules makes the run invalid. The only exception is the prior-work scout (see "Prior-work scout"): a subagent reads the dataset size of an existing adapter, and you get only this number.

Where you may work:

- Read and write files only in this repository. Do not open, list or search any other folder on this computer, with any tool or command. Tools may use their own caches (for example uv and codex). That is not a break.
- In this repository, use only the `main` branch that was cloned and your own branches. Do not fetch, check out or read other branches, tags or commits.
- Change files only in `src/<adapter>/`, in the git-ignored output folders at the root (`datasets/`, `jobs/`) and in `.publish/`. Do not change `skills/`, `docs/`, `scripts/`, `AGENTS.md`, `README.md`, `.github/` or `tests/`.
- The docs in this repository replace some benchmark names with `[removed]`. Do not try to find the removed names.

Other adapters:

- You may read the adapters of other benchmarks in `harbor-framework/adapters` as examples. You may list the folder names in `src/`, then open an adapter by its name.
- Before you open an adapter, check its name against the forbidden names (Step 0). Never open an adapter of this benchmark.
- Do not search the code of these repositories. Do not read their history or pull request lists. What you find there can show this benchmark.

For this benchmark, do not open what this list names. Only the scout may read what "Prior-work scout" names.

- its folders and pull requests in `harbor-framework/adapters`, `harbor-index/adapters` and `harbor-framework/harbor`;
- its dataset in `harbor-framework/harbor-datasets` (formerly `laude-institute/harbor-datasets`), in the Hugging Face datasets `harborframework/harbor-datasets`, `harborframework/parity-experiments` and `kendx/parity-experiments`, and in the Harbor registry. Do not download or run the dataset from the registry, for example with `harbor run -d` or `harbor datasets`;
- forks of the original that add Harbor support, and Harbor-related branches, pull requests or issues in the original repository. When you read its issue tracker for broken items, skip these by their titles;
- Harbor tasks or adapter files that the original repository itself holds on its default branch, until the person has replied in Round 2. What the authors of the original made is a part of the original. What the people who built the Harbor adapter of this benchmark added is not.

In `harbor-index/adapter-automation`, open only its `main` branch. Do not open its other branches, its pull requests, its issues, or the forks of other people.

Do not search the web for an existing Harbor adapter or Harbor dataset of this benchmark. If a search result shows one, do not open it.

You may use these sources: the links to the original from Step 0, papers, the original's evaluation code, other agent frameworks, the general Harbor documentation, and the documentation of tools and packages.

In Publish, you push to repositories that this section names. Even then, do not open their files or pull requests for this benchmark. Clone `harbor-datasets` only as Publish describes. That clone is sparse, so that only `datasets/<adapter>` comes to the disk.

If you see content of an existing adapter or dataset of this benchmark by accident (for example in a search snippet), stop reading it. Do not use it. Write in `REPORT.md` what you saw, where and when. The person decides later whether the run is still valid.

## Prior-work scout

It is possible that other people already adapted this benchmark. One number about their work is useful: the size of their dataset. Their implementation is not allowed, because using how they built it would be copying. So a subagent looks up this number in its own context, and gives you only this number.

Run the scout in Step 0.2, after round 1. If your agent cannot start a subagent with its own context, skip the scout. In that case, do not look yourself. Treat the result as `found: no`.

Give the scout the benchmark name, the forbidden names (Step 0.3) and this assignment:

> Find out whether a Harbor adapter of <benchmark> exists, and report only its dataset size.
>
> - Look in `harbor-framework/harbor` (folder `adapters/`) and `harbor-framework/adapters` (folder `src/`), on their default branch. Use `gh api` to list the folder names, and match them against the forbidden names. Do not clone, and do not write files.
> - In a matching adapter folder, read only these two files with `gh api`: `adapter_metadata.json` (in each `harbor_adapter` entry: `split`, `adapted_benchmark_size`) and `parity_experiment.json` (`adapted_benchmark_size`). Read nothing else: no code, task files, READMEs or results.
> - Answer with exactly these lines and nothing else:
>   ```
>   found: yes | no
>   dataset_tasks: <split>=<integer>, one per split (for example full=500), or unknown
>   ```
> - Do not add links, paths, folder names, authors, agents, models, scores, notes or anything else.

Rules for you, the lead agent:

- Use only the scout's two lines. Do not ask the scout anything else. Do not open its sources. Do not start a second scout.
- The number sets the default for the scope (see Step 0.2). Everything else comes from the original: how you read the data, how you build and grade the tasks, which parity agent you choose, and the size and the tasks of the parity set. "Do not copy an existing adapter" still applies to you in full.
- If the scout's lines do not settle the scope, do not decide the scope yourself. The person decides it in Round 2 (see Step 0.2).
- You know only the scout's two lines, not how the existing adapter was built. Do not mention where the lines came from (the existing adapter or the scout) in the adapter code, the README, `parity_experiment.json`, `adapter_metadata.json` or the pull request texts. `DECISIONS.md` and `REPORT.md` record it. Describe what you did: the scope, the parity task set (its size, the categories it covers, and `--split parity` to generate it) and how you picked it. Do not write a reason that is not true.

## When to stop and ask

After Step 0, stop and ask the person only for an environment problem:

- a key is missing or does not work, or a permission is missing;
- a server or service does not work (Daytona, the model gateway, GitHub, Hugging Face, Docker);
- the original needs a resource that you do not have, for example GPUs, hardware virtualization or more capacity. Report what is missing. The person decides whether to provide it or to change the scope;
- the measured parity time is far above the estimate that the person picked, and the person chose "stop and ask" for this case (see "Parity task set").

Write each stop and the person's reply in `src/<adapter>/REPORT.md`. Make all other decisions yourself.

## Step 0: Check and ask

### 0.1 Check the environment

Do each check below. If a check fails, stop. Tell the person the exact problem and the fix.

1. The five key variables are set. Check each name with `printenv <NAME> >/dev/null`. Do not print the values. If you run inside Codex and the variables are missing, the cause can be that Codex hides variables whose names contain KEY, SECRET or TOKEN. The person can allow them in `~/.codex/config.toml`:
   ```toml
   [shell_environment_policy]
   ignore_default_excludes = true
   ```
2. `gh auth status` and `hf auth whoami` show a logged-in account.
3. `origin` is the person's fork of `harbor-index/adapter-automation` (`gh repo view --json parent`). The current branch is `main`. `git rev-parse HEAD` equals the latest commit of `main` in `harbor-index/adapter-automation` (`gh api repos/harbor-index/adapter-automation/commits/main --jq .sha`). If `origin` is behind, ask the person to sync it.
4. `git status` is clean, `src/` contains no adapter folder, and `git branch -a` shows only `main` and `origin/main`.
5. Harbor: get the latest version X (see Settings). Use only this version for the whole run, even if a newer version comes out.
6. `git config user.name` and `git config user.email` are set. They are the contributor for `adapter_builders` and the credits.
7. Capacity:
   - Daytona: run `python skills/autoadapter/scripts/capacity.py`. It prints the quota, the usage and the free amount of CPU, memory, disk and GPU for each sandbox class. The usage includes other people.
   - Docker: if `docker info` works, note the free CPU and memory of this computer.
   - Note the other limits that the run meets: how many images or snapshots the sandbox account may hold, and the balance of the model gateway if the gateway reports one. The gateway pays for the agent, a judge and the reviews.
8. Review tools: `python skills/autoadapter/scripts/review.py --check` sends one short request to each reviewer of Settings, in the same way as the review of loop step 4. It must print `Review tool: ok`. The second reviewer is optional: note its line (`ok` or `none`).

### 0.2 Ask the person

Ask in two rounds. After that, ask again only as "When to stop and ask" says. If a question comes back without a reply (for example after a timeout of the question tool), it is not answered. Ask it again and wait.

Round 1: the benchmark name, and the link to its code and data. Both are required.

Then read the original repository and its paper or website. These are allowed sources. Find the subsets, variants and splits of the original, and the number of items in each. If the original reports the same items under another prompt setting, that setting is a variant.

Then study the original until you can fill the design table (see "Design") and name the parity agent (see "Parity"). Round 2 uses both.

Then make the list of forbidden names (Step 0.3). Run the prior-work scout (see "Prior-work scout"), and wait for its two lines.

Round 2: ask all of these questions together. Show the default for each question, so that the person can reply "defaults".

1. Paper or website link (optional).
2. Scope. If one of the scout's `dataset_tasks` entries matches one of the subsets that you found, by its split name or by its size, make that subset the default. Say that it matches an earlier Harbor adapter. If no entry matches, suggest the dataset sizes and let the person pick. This is the case when no one adapted the benchmark before, or when the scout's sizes match no subset. List each subset that you found with its number of items, and "all items" with the total. If the generated dataset or the image of a task is several GB, give the size on disk of each option and the forms that fit (`references/environment.md`). Mark the option that you recommend, and give the reason in one line. The person can also write a different scope.
3. Parity task set and running time. Suggest two or three options. Let the person pick one or name another size. For each option, give the number of tasks N and its expected run-to-run noise (about sqrt(0.25/N) for a pass rate). Also give its estimated wall time for all parity runs, typical and worst case, and its estimated cost of agent and judge calls (see "Parity task set"). Show these options: the whole scope; a subset that the original itself names and uses for results, with the same scorer; a stratified sample with the size for a margin of error of 10% at 99% confidence (see "Parity task set"). Mark as recommended the first option in this order whose time fits and whose cost fits the balance of the gateway. For a sample, state its size and the confidence and margin that this size gives. The person can then confirm that size or name another size. If the score is a rate of rare successes on a small set, a sample holds so few successes on each side that it cannot show a difference. In that case, recommend the whole scope with 2 runs on each side.

   If the recommended option takes very long (for example more than a day), say so. Also ask what to do if the measured time is more than 1.5 times the worst case. The two choices are "shrink to the largest representative set that fits the worst case shown" and "stop and ask". The default is "stop and ask".
4. Docker (`-e docker`) or Daytona (`-e daytona`)? Ask this only if `docker info` works. If it does not work, use Daytona.
5. Parity model (default from Settings). If the tasks need an ability that this model, or a standard agent with it, possibly does not have (for example image input or web search), say so. Ask which model to use.
6. Judge model. Ask this only if the original's scorer calls a model. The default is the original's judge. If the gateway does not serve it, say so and ask which judge to use. List the served models that are at least as strong as the original's judge. Give each one with the price of its calls for the oracle and the parity runs. Recommend one of them. A weaker judge gives wrong verdicts.
7. Oracle. Ask this only if no task has a reference and you cannot derive one. The choices are oracles that you build, or no oracle (`references/oracle.md`).
8. Review agent and model (default from Settings). Test another model with `review.py --check --agent <agent> -m <model>`.
9. Harbor material in the original. Ask this only if the original repository itself holds Harbor tasks or adapter files on its default branch. Say where they are and who added them, from the history of the repository. Ask whether you may use them. If the authors of the original added them, the default is yes: they are then a part of the original, and you may convert from them. If the people who built the Harbor adapter of this benchmark added them, the default is no.
10. Parity agent. Show your choice from "Parity": the row of the agent table with its guide scenario, the agent, and what runs on the original side and on the Harbor side. The person can change it.
11. Any other requirements (free text, optional).

If you cannot infer the scope from the scout's lines (`found: no`, `unknown`, or sizes that match no subset that you found), never decide the scope yourself. Suggest the options as in question 2, and let the person pick.

The person's replies replace the defaults of this skill. They cannot change the rules in "Do not copy an existing adapter". If a reply conflicts with those rules, say so now and ask again.

### 0.3 Record and start

1. Make a local work branch: `git switch -c autoadapter-work`. Do all work on it. Never push it.
2. Create `src/<adapter>/DECISIONS.md`. Write in it:
   - the design table (see "Design");
   - every reply of the person in Step 0, marked "from the person";
   - the forbidden names: the benchmark name and its common spellings (case, hyphens, underscores, abbreviations). Check every repository path, URL and search against this list before you open it;
   - the scout's two lines, marked "from the scout", or that the scout was skipped;
   - the Harbor version X, the environment (Docker or Daytona) and the capacity that you measured.
3. If the scope needs a resource that the capacity check does not show (for example GPUs), stop now (see "When to stop and ask").

## Design

The adapter only converts the original to Harbor's format. The format is how an item reaches the solver (the text of `instruction.md`, files in the sandbox, the interface of tools that the original's runner served). It is also how the answer comes back (a file, the state of the work folder or of a service, a record of what the solver did), and how a task is packaged (task folders, images, `test.sh`, the reward). Everything else stays as in the original: the items, what the solver gets and may use, what counts as a correct answer, the pass rule, and how the item scores become the reported number. In the new format, the original's code and its purpose can disagree. Then the purpose decides. On one earlier adapter, the original's step that cut the code out of a model's reply cut the imports and helper functions out of agents' working files. Correct answers then failed on both parity sides.

A conversion is right when each answer gets the verdict that the original's pass rule (design row "Scorer") gives its content. A correct answer passes in any form that the instruction allows. A wrong answer fails. Keep the pass rule as it is, also where it gives the best verdict to an answer that does not do what the item asks. The adapter converts the original. It does not repair the original's scoring. Describe such a weakness in Notes & Caveats. If an item is broken in the original itself, fix or exclude its task as guide Step 3 says (`references/oracle.md`).

The oracle and parity do not show a conversion that is wrong on both sides. On earlier adapters, a weaker verifier, wrong references, prompts that differed between the two parity sides, and that step all passed both. Follow one item through the original's code, stage by stage. Test verdicts on answers whose verdict you know (Verifier checks).

So make the design table before Round 2. It goes into `DECISIONS.md` in Step 0.3. Fill each row from the original's code at the revision that you pin (row "Source"), with file and line. The code says what a step does. The paper or the README says what the step is for. The way a similar benchmark works is not a source. Next to each row, write what the adapter does at that stage.

| Stage | Find in the original |
|---|---|
| Published results | Which code made the numbers of the paper's main table or the leaderboard: the harness, the agent or method, the settings. A repository can hold several harnesses |
| Task | What one item is, and how many items there are in each split and category. Count from the data |
| Prompt | The function that makes the text for the solver from one item. If the original has several prompt forms, the one behind the published results. Render it for 3 items |
| Start state | What the runner does to the workspace before the solver starts. In Harbor, the task does it, for every agent. Where the environment comes from: an image, a start script, a generator with its seeds. What the solver gets and may use: files, tools, the internet |
| Answer | What the scorer reads: a reply, a file, the state of the workspace, or also what the solver did (messages, actions, trajectory) |
| Reply to score | Each step between the solver's last action and the scorer (extract, decode, clean, fit, load). What each step is for, and what it keeps and drops. Include the steps in an outer runner or in a subclass for one dataset |
| Scorer | The scoring code and each branch of its pass rule (tolerances, limits for time and memory, special cases); where it runs (a new environment, the commands that it runs); whether it calls a model |
| Failures | What happens with no answer, an answer that cannot be parsed, a scorer error, a timeout: score 0, dropped, or tried again |
| Reported number | How the scores of the items become the numbers of the main table: categories, weights, pooled items, several trials |
| Limits | Time, step and token limits; CPU, memory and GPU that the original or its paper states |
| Source | The revision (commit, release, data revision) behind the published results, and what the default branch changed after it in the data, the prompts, the runner and the scorer. If the changes correct this benchmark, pin the newest revision. If they serve another dataset or version, pin the revision behind the published results. What the issue tracker says about broken items |

If the adapter must convert the format in a row (for example, the answer must go into a file), that row is a difference. Write it in the README (Notes & Caveats). On the original parity side, the added model makes this change (`references/parity-agent.md`). The rows after it then get the converted format. A step that only turns the original's format into what the next step reads is part of the format (it extracts the code from a reply, parses a reply format, or loads the code into the scorer). Convert such a step with the answer. Keep what it still does on the new format. Leave out what only served the old format, so that the next step gets the whole answer. These steps are not format and stay: a step whose input Harbor did not change, and each step that decides the verdict (the comparison, tolerances, limits, special cases). If the two sides differ for another reason, the adapter moves to the original.

Use the original's own parts where you can: its scoring code (installed at the pinned commit, or the copied file, with a small shim for its inputs), its images and start scripts, its prompt text. Code that you write again loses the branches that you did not see. Install what only the scorer needs at pinned versions, in a place that the agent cannot change: in `tests/test.sh`, or in the image of a separate verifier. An install that fails ends the trial with an error. With reward 0, a failed install looks like a wrong answer.

If the original's solver cannot reach the internet, the agent of the task cannot either. Set `[agent] network_mode = "no-network"` in `task.toml`. Harbor keeps the model endpoint of an installed agent open. With a network, an agent can look up the references of a public benchmark. The agent's commands can also reach the model endpoint, and often the key of the agent's model. With that key, an agent can call other models that the gateway serves. In Notes & Caveats, tell users to give the agent a key that serves only the model under test.

`instruction.md` is the rendered prompt of the original, with only its format converted. The rendered prompt is the text that the original's runner sends to the solver. Keep its text word for word, except for the changes below. A file that this text points to stays a file at the same path. Add a line only for what an agent in a sandbox needs and the original text does not say: where the inputs and services are, and where the answer goes (a file, or the files or services that the scorer reads). Keep a sentence about the form of the answer while a step that reads that form stays. Remove the sentence together with that step.

If only the original's own runner can serve a text (a command of its harness), make that text the sandbox interface or remove it. A budget that the runner counts (steps, queries, tokens) is not format. Keep its text. Enforce the budget through the sandbox interface or the verifier. If the parity agent is the original's agent, its prompts and its config stay with the agent. Each added sentence is a prompt difference that no run tested. Keep out what the original's solver did not get, also details that look harmless (a repository, a commit, an item ID). With them, an agent can look up the reference. If the agent takes its instruction as one command argument and a rendered prompt is more than about 100 KB, put the long part in a file in the sandbox, with the same bytes and order. Give the original parity side the same text and the same files.

Each file below gives more than this page for one or more stages. Read a file when its condition is true in your table:

- `references/parity-agent.md`: the published results do not come from an agent that Harbor has.
- `references/scoring.md`: the scorer calls a model; or it reads what the agent did; or it runs in a new environment; or a reported number is not the plain mean of item scores from 0 to 1.
- If the solver needs a toolchain or has a time limit, check [Solver tools and time limits](references/environment.md#solver-tools-and-time-limits).
- `references/environment.md`: the original provides or builds images, a virtual machine or services, or a process must run while the agent works; or the dataset or an image is several GB; or tasks train models, run full test suites or need a GPU; or the score depends on run time, or trials share state.
- `references/oracle.md`: one or more tasks have no reference, or a reference cannot get the full reward, or the issue tracker names broken items.
- `references/documents.md`: before the Freeze, when you write the README, the records and the pull request texts.

## Loop (guide steps 1 to 6)

The guide, `docs/adapters.mdx`, is the specification. Read it in full. Follow `skills/create-adapter/SKILL.md` to scaffold the adapter. Put the adapter in `src/<adapter>/`.

1. Build or fix the adapter from the design table. If the scope holds several subsets or variants, add a parameter that selects among them. The generator offers only what step 3 validates: with the oracle, or with a recorded agent run where `references/oracle.md` allows it. Generate the tasks of the scope into `datasets/<adapter>` at the repository root.
2. Structure check: `python scripts/validate_adapter.py src/<adapter>`.
3. Oracle on all tasks of the scope: `harbor run -p datasets/<adapter> -a oracle -e <env> -n <n> -y`. If a flag does not work, read `harbor run --help`. Then run the same command with `-a nop`, an agent that does nothing. Each task gives it the reward that matches the original's verdict for the unchanged start state. If a task gives more than that, it has a conversion error: fix it. If the original itself passes an item without any work, that item is broken in the original (`references/oracle.md`). Then do the verifier checks (below).
4. Review: `uv run --no-project --python 3.12 --with "harbor[daytona,adapter]==X" python skills/autoadapter/scripts/review.py -p src/<adapter> -o src/<adapter>/review/round-<N>.md`. If the original side is a fork, add `--fork <folder>`. If the person chose another review model in Step 0, add `-m`. The script runs `harbor adapter review` with Codex through the gateway. The reviewer reads the adapter as it will be published, with every file, and the fork. The last line of the output is the result. If it is `AI review: not completed` because the provider of the model refuses the content (for example a content filter), run the command once more. If the provider refuses again, run the command with `--agent antigravity`. Start the later rounds of this adapter with that reviewer. If no reviewer completes the review, the round has only the structure check. Then go on. In `REPORT.md`, give what each reviewer reported as the review result of this round. If the last line is `AI review: not completed` for another cause (the gateway, the key, the model, the time limit), that is an environment problem.
5. Parity, when steps 2 to 4 find no problems. See "Parity".
6. If a step finds a problem, find the cause and fix it. Then start again at step 1. For parity, use the debug playbook in guide step 5. If the review reports a weakness of the scoring, make an answer that shows the weakness, and score it on both sides. If a converted step fails a correct answer (Design), fix that step in the Harbor task and in the added model, and list the change in Notes & Caveats. If the original's own pass rule causes the weakness, keep it, and describe it in Notes & Caveats. After a change to task files, the verifier or the fork, generate the dataset again. The oracle and parity runs that you report come from the final state. There is no limit on the number of rounds.
7. Go to Publish only when all of these are true:
   - the structure check has 0 errors;
   - each task has oracle reward 1 and gives `nop` the reward that matches the original's verdict for the start state, or its cause is in the README (`references/oracle.md`);
   - the verifier checks give the known verdicts, the same on both sides;
   - the review has no failures, except findings about upload, registration and pull requests;
   - the parity ranges overlap for the main reported number, and each other `metrics` entry is recorded as matching or not matching.

### Verifier checks (after the oracle)

The oracle uses your own references. Parity uses the same verifier on both sides. So neither shows a defect that both sides share (Design), or a reference that the agent can reach. Two checks show them.

- Verdicts. Write fixed answers whose verdict you know: the reference; the reference written as an agent writes a whole answer (in the form that the instruction asks for, with what agents add: imports, helper functions and constants in code, text around a short answer); the start state with no work done; no answer file; an empty answer; an answer that cannot be parsed; a wrong answer; an answer that passes only a part of the checks; and published model outputs if the original has them. Score each answer with `tests/`. Also score it in the original's format through the original's steps (design rows "Reply to score" and "Scorer"). Each answer gets the verdict that the original's pass rule gives its content (Design, with the changes of `references/oracle.md`). The two sides give the same verdicts and run the same number of checks. For a measured or judged score, the verdicts are the same within their noise. Both sides treat each kind of failure as the design row "Failures" says. Where the original says nothing, two rules apply. An agent that gives no usable answer gets the worst verdict and stays in the count. A run that broke outside the agent (the scorer, a judge call, the sandbox) has no reward, ends with an error, and is run again. Put the table in `DECISIONS.md`. Repeat it after each edit of scoring code. If the original scorer is not public, say so in the README.
- Reach. Start one generated task and look at it as the agent, which has a shell. The conversion must not give the agent a way to get the reference, or to change what scores its answer, that the original's solver does not have. A way that the original's own setup gives its solver stays: describe it in Notes & Caveats. Check what the agent can read: the image outside `/solution` and `/tests`, git history after the base commit, files that the generator left, data fields that the original prompt does not use, the code or data of a service that holds the references, the internet when the original's solver has none. Check what the verifier trusts that the agent controls: tests or test config in the work folder, code that the scorer imports, a reward, log or state file, the exit code of a process that runs the answer, a score or a test result that the agent computed or reported itself. Put references and hidden data in `tests/`, or in a service in its own container. In that container, the agent reaches only the task's interface, and only the verifier gets the hidden state and the result. Restore from clean copies what the agent can change besides its answer (tests, their config, scorer code). Run the scorer outside the agent's reach. A change that this needs is a difference: write it in Notes & Caveats.
- For a shell agent with hidden live state or a private scorer, follow [Isolate live state and grading](references/environment.md#isolate-live-state-and-grading). Check the boundary during a session failure and at grading time, including the standard terminal agent when the benchmark also has a custom agent.

### When the solver interacts over several turns

Before a model run, drive a short exchange through the same public interface and output limits that the solver uses. A scripted peer can supply repeatable replies. Send the same actions through the original runner and compare what the solver sees after each action, which state changes, and when the session is complete and scoreable. Include a successful action and an error supported by the original. If the original counts steps or errors, compare both counters before and after the rejected action. If the interface can reconnect after a state change, retrieve its last reply and check that the action took effect once. Record the compared turns and any discrepancy in `DECISIONS.md`.

### Capacity and sandboxes (every job)

- Before each Harbor job, check the free capacity again (Daytona: `capacity.py`; Docker: this computer). Compute how many trials fit. For each resource, divide the free amount by what one task needs (`[environment]` in `task.toml`). Take the smallest of these numbers. Use at most half of that number as `-n`. In parity, split it between the two sides. Trials that can affect each other need their own CPUs and state (`references/environment.md`).
- Daytona: label every sandbox of your jobs, for example `--ek 'labels={"autoadapter_owner": "<github user>", "autoadapter_job": "<job name>"}'`. Other people use the same key. Delete only what your jobs made: sandboxes with your labels, and images or snapshots that your job logs name. When a job ends or fails, delete your sandboxes.
- If a job fails because of the infrastructure (sandbox start timeout, network error), run only those trials again (`harbor job resume -p <job dir> -f <error type>`). Do not re-run trials because of their reward.

## Parity (guide steps 4 and 5)

Parity runs the same task with the same agent in the original and in the Harbor task, and compares the scores. Each side runs in its own environment: Harbor runs each task in its own sandbox, and the original side runs the original's own commands on one machine, as its authors run it. If the scores agree, the conversion kept the task.

Guide step 4 tells you to ask the team for a parity plan. Do not ask. Use this plan:

- Original side: the original as its authors run it. Only the agent row below changes it: the parity model is set in the original's runner (Scenario 1) or in its own agent (Scenario 3), or the parity agent is added as one more model at the original's own entry for running a model (Scenario 2, `references/parity-agent.md`). The rest of the original stays as it is. Parity finds a difference only where the two sides do not share code, so no Harbor or adapter code runs there. Before the sanity check, list in `DECISIONS.md` the parts that the two sides share.
- Model: the parity model from Step 0, on both sides. Do not use a different model. If it is a reasoning model, its reasoning tokens count toward `max_tokens`. A small `max_tokens` then gives empty answers.
- Agent: parity runs the same agent code on both sides. This is the agent behind the original's published results, or a standard Harbor agent. Take the design row "Published results":

  | The published results come from | Parity agent |
  |---|---|
  | an agent that Harbor has, or a runner that runs several such agents | One such agent that can use the parity model, on both sides, with the original's settings and prompts, at one pinned version. Use the paper's version. If the paper's version cannot run now, use the version that Harbor installs. The original side is the original's runner. Guide Scenario 1 |
  | an agent or method that the original itself defines and evaluates: its own prompts, parsing, tools or search | A copy of that code (`references/parity-agent.md`). Guide Scenario 3 |
  | anything else: the original only gets answers from a model (one call for each item, several calls in a row, or a thin wrapper inside an environment loop), or it scores the systems of other people through a plug-in point or an answer file | A standard Harbor agent, added to the original (`references/parity-agent.md`). Guide Scenario 2 |

  For the first and the last row, first look for a runner that already runs a Harbor agent on this benchmark with the original's data and scorer. The authors or the agent's framework must have published it. If its prompt, tools and limits match the design table, this runner at a pinned version is the original side. Its prompt and settings then go to the Harbor side. A fork of your own is code that no one has tested.

  An agent that you write yourself is not in this table. With such an agent, parity compares your code with itself, and no run tests the instruction and the container that people will use. Write the selection and the reason in `DECISIONS.md`.
- Start: both sides run the same agent at the same version, with the same options (also the defaults that Harbor sets, such as a reasoning level or a cost limit), prompt text and time limit. Run one trial on each side. From the logs, fill a launch table in `DECISIONS.md`: install, command, options, tools, prompt text, timeout, answer path. Each row is equal or has a reason. A hidden default moved the scores of one earlier adapter by 20 points.
- Runs: follow the order of guide Step 5 ("Required execution order") on both sides, and run both sides at the same time. Use 3 runs in total per side, or 2 if the person picked that option in Round 2. In the sanity check and after run 1, sort the trials that did not pass on each side by cause. Use the answers and the verifier output. The causes are a wrong answer, no answer, the time limit, or the scoring (an error before the checks run, on an answer that the original's pass rule accepts). If a cause other than the item decides verdicts, remove it from the Harbor task or the added model, also when both sides agree. A cause in the original itself stays: write it in Notes & Caveats. For a converted step, fix it as in Design. For a time limit that ends many trials where the original has no agent time limit, raise your time limit. After such a fix, start again from the sanity check. Write the counts in the notes of `parity_experiment.json`. If the ranges overlap after 3 runs but one side spreads about two times as much as the other, add runs on both sides before you conclude.
- Matching: apply guide Step 5 ("Matching criterion" and "Reporting format") to the main reported number. Compute the number of each run from that run's own records on each side: Harbor's trial results, and the original's own result files. Report only these numbers. A result with one side only (the original's own model-call setting, a standard agent on Harbor only, the oracle, a published score) is an additional result for the README. It is not a `metrics` entry.
- The oracle always runs on all tasks of the scope, not only on the parity task set.

### Parity task set

In Round 2, the person picks the parity task set from your options. Estimate the running time before Round 2. Check it after the sanity check.

1. Time per task before Round 2 (t), typical and worst case, in minutes, and the cost per task:
   - Estimate from the original: its timeouts and step limits (the worst case), run times reported in the paper or the repository, the number of agent steps times the time per model call, and the time to build the environment and run the tests.
   - Cost: the tokens of one agent trial and of its judge calls, at the gateway's prices or at the model's public prices. If you can, run one trial of a prototype task to measure both.
   - Write how you estimated them in `DECISIONS.md`.
2. Concurrency per side (C): from the capacity check of Step 0 and the resources that one task needs. Take these resources from the original's requirements. At this point, they are a rough estimate. See "Capacity and sandboxes".
3. Wall time: T(N) = 2 × ceil(N / C) × t, plus the sanity check (one more round of 5 to 10 tasks). Run 1 runs alone. Runs 2 and 3 run at the same time, so the 3 runs take 2 rounds.
4. Options for Round 2: see Step 0.2, question 3. The size of a sample follows from a margin of error of 10% at 99% confidence, for a scope of N tasks: n0 = 166 (in general 0.25 × z² / e², with z = 2.576 for 99% and 1.96 for 95%), then n = n0 / (1 + (n0 - 1) / N), rounded up. For 2,500 tasks, this is 156. The margin depends on the number of tasks in the sample, and hardly on the share of the scope. If the person names another size n, state the margin that it gives at 99% confidence: about 1.29 / sqrt(n). Write the options, their numbers and the person's choice in `DECISIONS.md`.
5. Check after the sanity check. Record the time per task on each side. Use the slower side and a high value (the 90th percentile). Compute T(N) again for the chosen N, and write it in `DECISIONS.md`. If T(N) is more than 1.5 times the worst case shown in Round 2, do what the person chose for this case in Round 2. One choice is to shrink to the largest representative set whose time fits the worst case shown. That set must still cover every category. The other choice is to stop and ask with the new numbers. Do not shorten timeouts. Do not drop slow tasks.
6. Keep the set representative: draw a stratified sample. Each category of the original (for example difficulty, language or subset) gets tasks in proportion to its size, and at least one task. Each scoring path of the design table (for example items with an empty reference, or variants with their own decoding) is in the set. Select with a fixed random seed. The first rows of a data file can be sorted by label. Never pick tasks because they are fast, easy or cheap. Write the expected run-to-run noise for this N in `DECISIONS.md` (for a pass rate p: about sqrt(p(1-p)/N)).
7. Use the same task IDs on both sides and in every re-run. Leave out the tasks whose item the adapter fixed (`references/oracle.md`): the original side holds them as published. If the set is smaller than the scope, do what guide Step 4 ("Large or expensive benchmarks") asks. Also add a run config `run_<adapter>_parity.yaml` that runs the set. Write the selection (the code and the seed) in `parity_experiment.json` (`parity_benchmark_size`, `parity_sampling_rate`).

## Publish (guide steps 7 to 9)

`<me>` is the person's GitHub user (`gh api user -q .login`). Add `.publish/` to `.git/info/exclude`. Put all clones and temporary files of Publish there.

1. Freeze. Check the README, the two JSON files and the pull request texts against `references/documents.md`. Search them for numbers of earlier runs and for old counts. Then commit all work on `autoadapter-work`, and write the commit ID in `REPORT.md`. After this, change only the link fields and `REPORT.md`.
2. Adapter pull request (guide step 9).
   ```
   git switch -c autoadapter-<adapter> origin/main
   git checkout autoadapter-work -- <files>
   ```
   Take only the files of the "Adapter code directory" layout in `docs/adapters.mdx`. Also take `uv.lock` and the parity run config, each one if the adapter has it. Leave out `DECISIONS.md`, `REPORT.md`, `review/`, `validation/` and `original_parity/`. The README must not refer to them. Commit, then run:
   ```
   git push -u origin autoadapter-<adapter>
   gh pr create --repo harbor-index/adapter-automation --base main --head <me>:autoadapter-<adapter> --title "<title>" --body-file .publish/adapter-pr.md
   ```
3. Dataset pull request (guide step 8).
   ```
   gh repo fork harbor-framework/harbor-datasets --clone=false
   git clone --filter=blob:none --sparse https://github.com/<me>/harbor-datasets.git .publish/harbor-datasets
   cd .publish/harbor-datasets && git config core.autocrlf false && git sparse-checkout set datasets/<adapter>
   git remote add upstream https://github.com/harbor-framework/harbor-datasets.git && git fetch --filter=blob:none upstream
   ```
   If `<me>/harbor-datasets` already exists, `gh repo fork` only says so. Make the branch `autoadapter-<adapter>` from `upstream/main`. Copy `datasets/<adapter>` with its `dataset.toml`. Commit, and push to `origin`. Open the pull request to `harbor-framework/harbor-datasets` in the same way as the adapter pull request. Do not open other folders of this repository.
4. Parity results (guide step 7). Upload them to `kendx/parity-experiments` with `skills/upload-parity-experiments/SKILL.md`.
5. Original-side fork. If you forked the original for parity (guide step 4), update the README of the fork (guide step 9). Then put all your changes to the original into one commit on the commit of the original that you pinned (`git reset --soft <pinned commit>`, then commit), so that this one commit shows everything the fork adds. Push this branch `harbor-parity` to the person's fork. If you change the fork later, amend that commit and push it again with `--force-with-lease`. Use the URL of the fork as `original_parity_repo`.
6. Links. Put the URLs of the three pull requests in the link fields, in the parity section of the README, and in the Links sections of the pull request bodies (`gh pr edit <url> --body-file <file>`). Commit and push the branches again. Then open each link in the records and in the pull request bodies. Also look for each file that a text names in an upload. A reviewer who follows a link or a file name must find what the text says.
7. Do not open draft pull requests. Do not request reviews. Do not mention anyone. Never merge a pull request, not even your own.

## Pull request texts

Rules for every title and body:

- Write as the contributor, for the reviewer: short sentences, plain words, each fact once.
- Use only true numbers from the result files. Put details in the README and point to it (Notes & Caveats).
- Do not write implementation details (internal file formats, user accounts, markers). Do not write about internal process (review rounds, `DECISIONS.md`, `REPORT.md`). Do not write experiment context: do not compare with or refer to another adapter (including the scout's sizes). Do not write that an agent built the adapter. The title prefix says that this is an experiment.

(a) Hugging Face `kendx/parity-experiments`. Title: `[AutoAdapter Experiment] Add parity experiments for <adapter>`. Body:

```
Parity and oracle results for the `<adapter>` adapter (harbor-index/adapter-automation#<n>), in `adapters/<adapter>/`.
- `harbor_parity/` and `original_parity/`: <agent@version> + `<parity model>` (served `<served model ID>`), <tasks>, 3 runs per side.
- `oracle/`: Harbor oracle job, <x>/<N>.
- `results_collection/`: `result_{original,harbor}_trial{1,2,3}.json`.
<metric>, mean ± sample SEM: original <m ± s> (<runs>), Harbor <m ± s> (<runs>). The ranges overlap.
Original-side fork: <URL, if any>. Dataset: harbor-framework/harbor-datasets#<n> (registry ID `<org>/<adapter>`).
```

(b) `harbor-framework/harbor-datasets`. Title: `[AutoAdapter Experiment] Add <adapter> dataset (<scope>, <N> tasks)`. Sections:

- `## Summary`: the dataset ID, the number of tasks, the adapter pull request, and the command that generated the dataset.
- `## Checks`: the oracle result; every `task.toml` has a stable name (give the pattern); the task digests in `dataset.toml` match the tasks.
- `## Parity`: the agent and model, the tasks, the runs table (Side | Runs | Mean ± SEM), "The ranges overlap.", and the parity results link.
- `## Requested registry tag`: `v1.0`. If you used a parity task set, also `parity`.
- Last line: "Credits: adapter by <contributor>. Benchmark by <authors> (<Benchmark>)."

(c) `harbor-index/adapter-automation`. Title: `[AutoAdapter Experiment] [Ready for Review] Adapter: <adapter>`. Sections:

- `## Summary`: "This PR adds `<adapter>`, a Harbor adapter for **<Benchmark>** ([code](...), [paper](...))." Then 3 bullets: Benchmark (scope, number of tasks, exclusions), Task (what the agent does, one line), Grading (how a task is scored, one line). If a task is not one container with one agent, add a fourth bullet, Setup: the containers and their roles, how the agents start, and where the keys go.
- `## Oracle`: one sentence and the result table that Harbor printed.
- `## Parity`: which agent, on which sides, how the original side ran, and why this agent (two or three sentences); the model and the tasks; the runs table (Side | Runs (<metric>) | Mean ± SEM), with one table or row group for each reported number; "The ranges overlap."; results with one side only, marked "additional"; and the parity cost.
- `## Differences from the original`: "Both parity sides use the same changes. The README (Notes & Caveats) explains each one." Then one plain sentence per difference, and whether it changes a score.
- `## Links`: original benchmark, original-side fork (if any), dataset pull request, parity results.
- `## Requested registry tag`: `v1.0` for all <N> tasks. If you used a parity task set, also `parity`.

## Other rules

- Make each decision yourself. Write it with its reason in `src/<adapter>/DECISIONS.md`.
- If your agent supports subagents, use them for work that can run separately, for example: study the original (data format, evaluation code, variants); diagnose failed oracle tasks or parity differences; check each review finding against `docs/adapters.mdx` before you fix it. Make the final decisions and the fixes yourself.
- If the review and the guide do not agree, follow the guide.
- Write only true results. Do not invent numbers or links.
- `DECISIONS.md`, `REPORT.md`, `review/` and the job results stay in this workspace. They are not part of any pull request.

## REPORT.md

At the end, write `src/<adapter>/REPORT.md` with:

- the person's replies in Step 0, and the capacity at the start;
- the scout's two lines (or that the scout was skipped), and how you used them for the scope;
- the number of tasks and the oracle result;
- the number of rounds and the review result of each round;
- the parity setup (agents, model, runs), the parity task set (all tasks, or the set, its size and how it was chosen), the time estimate shown in Round 2 and how you made it, the estimate after the sanity check, the real parity time, and the results of both sides;
- the review agent, model and CLI version;
- the Harbor version;
- Docker or Daytona;
- each stop for an environment problem;
- each time you saw content of an existing adapter or dataset of this benchmark by accident;
- the open problems;
- the freeze commit;
- the URLs of the pull requests.
