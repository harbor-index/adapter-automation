# Environment and resources

Read the section whose condition is true in the design table.

## Isolate live state and grading

Apply this check when an agent can run arbitrary commands and the original keeps reference data, live state or grading decisions private. Preserve any access that the original intentionally gives its solver.

1. Treat the solver's entire sandbox as untrusted, even when its initial user cannot read a file. Keep private state, reference actions, oracle controls and the authoritative score outside it. Give the agent only the original public operations. Grade in a clean environment using trusted inputs and the original answer format. For a recorded interaction, bind the trusted record to its task, trial and repetition. Reject missing, stale or mismatched records. Keep an ordinary no-answer verdict distinct from a missing record.
2. Test a generated task with the actual terminal interface. Include a normal turn, a rejected action and an injected service failure after a state change. Have a trusted supervisor stop the failed attempt before the next turn. A reconnect, a local success file or a transcript from an earlier attempt must never turn that failure into a reward. Preserve the original handling of domain errors, genuine zero scores and retry limits.
3. Before scaling up, compare the agent-visible output and the service's independent record with the verifier input. Use a harmless private test marker to check for unexpected disclosure. An oracle pass or successful replay only checks the supplied record. If private data surfaced or a record lost its provenance, quarantine that attempt, check the rest of the batch, fix the boundary and validate it again. Record the affected IDs, evidence and disposition in `DECISIONS.md` without copying private data. Never retry a valid answer for its score.

## Solver tools and time limits

If the solver needs a toolchain, test one task per distinct setup in a fresh session. Use the agent's user, working directory and shell startup command. Run a small project command before making any manual setup changes. A login shell can reset `PATH` even when the oracle works. If the conversion hides a tool the original provides, fix the generated environment and repeat the check.

Measure setup, solver and verifier time separately. Applying a reference patch can take seconds even when solving the task takes hours. Preserve the original solver's time limit when specified. If you introduce a limit, record it as provisional in `DECISIONS.md` and check it against real agent timings during the parity sanity check.

## The original provides its environment

This environment is an image, a virtual machine disk, a stack of services, code of the original that builds its images, or a start script whose processes run while the agent works.

Use it at a pinned digest or URL: build from it or copy from it, and run its own start script. If the original has no image but has code that builds one, run that code at the pinned commit. Use what it builds. An environment that you write yourself from a description has other versions and settings, and verdicts then change with no sign. One case is different: the original's image is several GB, and the tasks use a small part of it (the rest serves, for example, the original's own model runs). In that case, build a small image from the original's pinned requirements file, with every pin unchanged. Compare its verdicts with the verdicts of the original's image in the verdict check.

- It is possible that a cloud sandbox does not run the `ENTRYPOINT` or `CMD` of an image. Start the script in a way that works there (the compose command, a health check, or a call from `solve.sh` and `test.sh` that can run two times). Wait for the original's ready signal before the agent, the oracle and the tests start.
- Run the oracle on 5 tasks in the environment of Step 0 before you generate all tasks. Sandboxes run more than one expects, for example a privileged container with its own Docker daemon. If a trial shows that the environment cannot start there (it needs hardware virtualization, a GPU, a service on the host), that is a missing resource (`SKILL.md`, "When to stop and ask").

## The data or the images are large

Measure these sizes before Round 2: the size of the generated dataset, the size of one task's image on disk, and the total for an oracle run. In the dataset size, a file that many tasks share counts once for each task that copies it. The compressed size of an image on a registry is much smaller than its size on disk. Show the sizes with the scope options in Round 2, and offer the forms that fit:

- a seeded generator of the original makes the data inside the task, with the original's sizes and seeds;
- the task build fetches data or images from the original's host at a pinned revision or digest, and fails if a download fails;
- one prebuilt base image for tasks that share a large input, with its recipe in the adapter;
- the Hugging Face mirror for the dataset;
- a sample with a fixed seed in the registry, while the adapter still generates the whole scope;
- the scope without the few tasks that need far more than the others, with a list of them (name, size, reason).

The adapter folder holds code and small files. The README says how many tasks the registry holds, and how to generate the others.

## Tasks build or run heavy things

Tasks that train a model, run a full test suite or need a GPU do not fit the template values of `task.toml`. Hardware fields in the data can be IDs from the authors' machine. Use the hardware and the limits that the original or its paper states. For what they do not state, run the reference of one task for each repository or category with generous limits. Record the time, the peak memory and the size of the image on disk. Set `cpus`, `memory_mb`, `storage_mb` and the timeouts from these values. A task needs a GPU if the original runs it on one, or if its reference fails or is too slow on CPU.

Check: no oracle trial ends by timeout or by lack of memory.

## Trials can affect each other

This is the case when the score is a measured run time, or grows with the computing that fits in a time limit (for example a model that the task trains). It is also the case when trials share state (one service stack for all tasks, code that keeps state for the whole process).

First find where the original resets its state. State that the original carries from one item to the next (a conversation or a memory that later items test) is part of what the items ask. Run those items in their order within one trial. Other trials need their own CPUs and their own state. On one computer, that means one trial at a time (`-n 1`) for the oracle and on both parity sides. Separate cloud sandboxes with fixed CPUs and GPUs can run together if they share no state. Give both sides the CPUs and GPUs that the original or its paper states: the Harbor tasks in `task.toml`, the original side on the machine where it runs. Say this in the README before the first command.
