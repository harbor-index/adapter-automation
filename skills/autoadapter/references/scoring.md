# Scoring

Read the section whose condition is true in the design table.

## The scorer calls a model

This is also the case when the judge is an agent that acts on the answer.

The judge is a part of the scorer. Copy its call as you copy code: model ID, system message, prompt, temperature, token limit, retries, and the parsing of its reply. Read these from the code and keep them, also where a prompt looks wrong. If the original publishes only a part (a prompt template, a rubric in the data, a rule in the paper), copy that part. State in the README what you chose for the other parts.

- The default judge of the tasks is the original's judge. If the gateway does not serve it, the person names a judge in Round 2. Pass the judge through `[verifier.env]`. Use it for the oracle and on both parity sides. A reasoning model spends tokens before its verdict. If the original's token limit cuts the replies of this judge, raise the limit on both sides and record it.
- Set the judge's key and model where the agent cannot read or change them (`[verifier.env]`).
- The oracle runs through the real judge. A judge is not deterministic. So for each oracle failure, read the judge's replies before you change anything. If a substitute judge fails references that the original's pass rule accepts (`references/oracle.md`), it is too weak. Take the next stronger model from the list of Round 2, record it, and run the oracle again. The reference stays as it is.
- The README names the original's judge, the default judge of the tasks and the judge of the parity runs. It gives each model name its role (agent or judge). Reviewers have read the name of a judge as the model of the agent.

When only some tasks or rubric components need the judge, test both paths with an unavailable judge in a local regression. Choose one case whose official score the original can compute without the judge and one whose score requires its verdict. Compare the reward and error status with the original scoring modes. Preserve an independently available official reward when an optional diagnostic fails. Preserve the evaluation error when a required judgment is missing.

Check: put the judge call of the original and of `tests/` side by side in `DECISIONS.md`. Only the model and the changes that you recorded differ.

## The scorer reads what the agent did

A scorer can read the agent's messages, actions or trajectory, not only its last answer. Give the verifier the same record in the form that the scorer reads. This record is the trajectory that Harbor records for the agent, through `[verifier.env]`, or a log that the task's own tools write where the agent cannot change it. The original scorer then runs on it unchanged. If a required trusted record is missing or belongs to another attempt, stop grading and report an invalid trial. If an intact record shows the agent gave no answer, apply the original no-answer rule. See [Isolate live state and grading](environment.md#isolate-live-state-and-grading).

Check: on a task with such a check, the verifier log shows that it read the agent's actions.

## The scorer runs in a new environment

An original can score the answer in a new container or a new environment, and carry over only the answer. Harbor can run the verifier in an environment of its own (`environment_mode = "separate"` under `[verifier]` in `task.toml`; `artifacts` and `[[verifier.collect]]` hand files over; see the task format in the Harbor documentation). Build that environment from the clean image. Hand over only what the original carries over. If you verify in the agent's container, first restore from clean copies what the scorer reads in addition to the answer.

Check: an answer that depends on a file outside the handed-over folder gets the same verdict as in the original.

## A reported number is not the plain mean of item scores from 0 to 1

This is the case when the plain mean of task rewards from 0 to 1 is not the headline number of the original. The score of an item can have another form (points, an error value where lower is better). The headline can be a mean of category scores over categories of different sizes, have weights, or pool items over tasks that hold different numbers of items. It can also take several trials of a task, not be an arithmetic mean, or join tasks with different metrics. It is also the case when the main table gives a second metric of another kind for each system (for example a calibration error next to the accuracy). Harbor reports the mean of the rewards, which is then another number.

1. `reward` is a number from 0 to 1 where higher is better (guide Step 2, "Task file reference"). If the original's score of an item has that form, it is the reward: do not turn a fraction into pass or fail. If it has another form (points, an error value, a ratio without a maximum), write the original's value as its own key in `reward.json`. Derive `reward` from it by a fixed rule in which a better answer never gets a lower reward (for example points divided by the maximum). The README gives the rule. If the original only pools counts over all items, the value of an item is the same formula on the counts of that one item, where it is defined. The counts go into `reward.json` (step 2) for the pooled number.
2. Write what the reported number needs as more numeric keys in `reward.json`: for example sum and count, weight, trial index.
3. Put a script in the adapter that computes the original's numbers from a job folder with the original's function. It uses the original's values, not a derived `reward`. First give it the original's own results for the items: it must return the published number.
4. Parity compares the headline number, and each second metric that the main table gives next to it for a system. Each is a `metrics` entry with the runs of both sides, computed by the script of step 3. If the original's function for a metric needs more items than the parity set holds (bins, a smallest count), draw a larger set. Or change that setting on both sides, and state the change. The number of one category gets its own entry if the parity set holds so many of its tasks that one task does not move the number by many points. The README names the other categories.
