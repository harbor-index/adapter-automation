"""Compute the original HLE metrics from a Harbor job folder.

Usage:
    uv run hle-autoadapter-metrics <job_dir> [<job_dir> ...] [--beta 100] [--json]
    uv run hle-autoadapter-metrics <job_dir> --regraded <regraded trial dir> [...]

For each job it reads every trial's /logs/verifier/reward.json and applies the
original's dump_metrics (centerforaisafety/hle hle_eval/run_judge_results.py):

    accuracy          = round(100 * (#correct) / n, 2), n = all tasks of the job
    calibration error = 100 * round(calib_err(confidence / 100, correct, p="2", beta=<beta>), 2)

The original uses bins of beta = 100 items. The parity runs use beta = 10 on
both sides (249 tasks hold only two bins of 100, and the last bin is not
counted), with the same function.

Trials whose response was not judged (no response file) count as wrong in the
accuracy and are left out of the calibration error, as in the original.

The judged items are taken in the row order of the original data, on both
parity sides: calib_err sorts confidences with an unstable sort, so the input
order of equal confidences changes the bins.

One trial per task: a task with several trials in the job stops the script. A
trial whose judge call kept failing has no reward; re-run its verifier with
`harbor trial regrade <trial> -p <dataset> -e <env>` and pass the new trial
folder with --regraded; it replaces the old trial.

The script stops (exit 2) when a trial has not finished or has no reward (an
error before or during scoring): re-grade or resume those trials first, or pass
--allow-incomplete to see the numbers anyway.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np


# source: hle_eval/run_judge_results.py (copied unchanged), which took it from
# https://github.com/hendrycks/outlier-exposure/blob/master/utils/calibration_tools.py
def calib_err(confidence, correct, p='2', beta=100):
    # beta is target bin size
    idxs = np.argsort(confidence)
    confidence = confidence[idxs]
    correct = correct[idxs]
    bins = [[i * beta, (i + 1) * beta] for i in range(len(confidence) // beta)]
    bins[-1] = [bins[-1][0], len(confidence)]

    cerr = 0
    total_examples = len(confidence)
    for i in range(len(bins) - 1):
        bin_confidence = confidence[bins[i][0]:bins[i][1]]
        bin_correct = correct[bins[i][0]:bins[i][1]]
        num_examples_in_bin = len(bin_confidence)

        if num_examples_in_bin > 0:
            difference = np.abs(np.nanmean(bin_confidence) - np.nanmean(bin_correct))

            if p == '2':
                cerr += num_examples_in_bin / total_examples * np.square(difference)
            elif p == '1':
                cerr += num_examples_in_bin / total_examples * difference
            elif p == 'infty' or p == 'infinity' or p == 'max':
                cerr = np.maximum(cerr, difference)
            else:
                assert False, "p must be '1', '2', or 'infty'"

    if p == '2':
        cerr = np.sqrt(cerr)

    return cerr


def metrics_from_records(records: list[dict], n: int, beta: int = 100) -> dict:
    """records: one dict per judged item with keys correct (bool), confidence (0-100)."""
    correct = np.array([bool(r["correct"]) for r in records])
    confidence = np.array([r["confidence"] for r in records]) / 100
    accuracy = round(100 * sum(correct) / n, 2)
    half_width = round(1.96 * math.sqrt(accuracy * (100 - accuracy) / n), 2)
    if len(confidence) >= beta:
        calibration_error = 100 * round(calib_err(confidence, correct, p="2", beta=beta), 2)
    else:
        calibration_error = None  # the original's calib_err needs >= beta items
    return {
        "n": n,
        "judged": len(records),
        "correct": int(sum(correct)),
        "accuracy": float(accuracy),
        "accuracy_ci95_half_width": half_width,
        "calibration_error": None if calibration_error is None else float(calibration_error),
    }


def _task_key(trial: Path) -> str:
    """The task of a trial (its folder name, or its registry name)."""
    cfg_file = trial / "config.json"
    if cfg_file.is_file():
        task = json.loads(cfg_file.read_text()).get("task") or {}
        if task.get("path"):
            return Path(task["path"]).name
        if task.get("name"):
            return task["name"].split("/")[-1]
    return trial.name


def _trial_dirs(path: Path) -> list[Path]:
    """A trial folder, or the trial folders inside a job or trials folder."""
    if (path / "config.json").is_file() and (path / "trial.log").exists():
        return [path]
    return sorted(p for p in path.iterdir() if p.is_dir() and (p / "config.json").is_file())


def read_job(job_dir: Path, regraded: list[Path] = ()) -> dict:
    """One record per task. A trial in `regraded` (from `harbor trial regrade`)
    replaces the job's trial of the same task. A task with more than one trial
    in the job is a problem: the original scores one answer per question."""
    by_task: dict[str, list[Path]] = {}
    for trial in _trial_dirs(job_dir):
        by_task.setdefault(_task_key(trial), []).append(trial)
    replaced = []
    for path in regraded:
        for trial in _trial_dirs(path):
            key = _task_key(trial)
            if key not in by_task:
                raise SystemExit(f"regraded trial {trial} is for {key}, which is not in {job_dir}")
            by_task[key] = [trial]
            replaced.append(key)

    judged, errors, unfinished, repeated = [], [], [], []
    for key, trials in sorted(by_task.items()):
        if len(trials) > 1:
            repeated.append(key)
            continue
        trial = trials[0]
        result_file = trial / "result.json"
        if not result_file.is_file():
            unfinished.append(trial.name)
            continue
        result = json.loads(result_file.read_text())
        reward_file = trial / "verifier" / "reward.json"
        if not reward_file.is_file():
            exc = (result.get("exception_info") or {}).get("exception_type")
            errors.append(f"{trial} ({exc})")
            continue
        reward = json.loads(reward_file.read_text())
        if reward.get("judged", 0):
            judge_file = trial / "verifier" / "judge.json"
            row = json.loads(judge_file.read_text()).get("row") if judge_file.is_file() else None
            judged.append((row if row is not None else 10**9, key,
                           {"correct": reward["reward"], "confidence": reward["confidence"]}))
    # Both parity sides take the judged items in the row order of the original
    # data. calib_err's sort is not stable, so the order of equal confidences
    # changes the bins; a fixed order makes both sides compute the same way.
    records = [r for _, _, r in sorted(judged, key=lambda x: (x[0], x[1]))]
    return {"records": records, "errors": errors, "unfinished": unfinished,
            "repeated": repeated, "replaced": replaced, "n": len(by_task)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("job_dirs", nargs="+", type=Path)
    parser.add_argument("--beta", type=int, default=100,
                        help="calibration bin size (original: 100; parity: 10)")
    parser.add_argument("--regraded", action="append", type=Path, default=[],
                        help="a trial folder made by `harbor trial regrade` (or a folder of them); "
                        "it replaces the job's trial of the same task. Only with one job.")
    parser.add_argument("--expected-tasks", type=int, default=None,
                        help="number of tasks the job should hold (checked)")
    parser.add_argument("--allow-incomplete", action="store_true",
                        help="report even if trials are unfinished or have no reward")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.regraded and len(args.job_dirs) != 1:
        parser.error("--regraded works with one job folder")
    out, incomplete = {}, False
    for job_dir in args.job_dirs:
        job = read_job(job_dir, args.regraded)
        n = job["n"]
        problems = []
        if job["repeated"]:
            problems.append(f"{len(job['repeated'])} tasks with more than one trial: {job['repeated'][:5]}")
        if job["unfinished"]:
            problems.append(f"{len(job['unfinished'])} unfinished trials: {job['unfinished'][:5]}")
        if job["errors"]:
            problems.append(f"{len(job['errors'])} trials without a reward (re-grade them and pass "
                            f"--regraded): {job['errors'][:5]}")
        if args.expected_tasks is not None and n != args.expected_tasks:
            problems.append(f"{n} tasks in the job, expected {args.expected_tasks}")
        for problem in problems:
            print(f"{job_dir}: {problem}", file=sys.stderr)
        if (problems and not args.allow_incomplete) or job["repeated"]:
            incomplete = True
            continue
        m = metrics_from_records(job["records"], n, beta=args.beta)
        m["calibration_beta"] = args.beta
        m["trials_without_reward"] = job["errors"]
        m["unfinished_trials"] = job["unfinished"]
        m["regraded_tasks"] = job["replaced"]
        out[str(job_dir)] = m
        if not args.json:
            print(f"{job_dir}: Accuracy: {m['accuracy']}% +/- {m['accuracy_ci95_half_width']}% | n = {n}"
                  f" | Calibration Error (beta={args.beta}): {m['calibration_error']} | judged {m['judged']}")
    if args.json:
        print(json.dumps(out, indent=2))
    if incomplete:
        sys.exit(2)


if __name__ == "__main__":
    main()
