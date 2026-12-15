"""Compute HLE's reported numbers (accuracy and RMS calibration error) from Harbor jobs.

`calib_err` and the arithmetic of `dump_metrics` are copied from the original,
hle_eval/run_judge_results.py (https://github.com/centerforaisafety/hle, commit
22ed3074b1e7b134bcbc09028d0ba320839b0655). They take the judge's per-question
verdicts and confidences, which the verifier writes to verifier/judgment.json.

Usage:
    uv run hle-autoadapter-metrics jobs/<job-dir> [--n <number of questions>] [--beta 100]
    uv run hle-autoadapter-metrics --judged judged_hle_<model>.json --n <number of questions>

A trial without a judged response (no response file, or the agent's time limit) counts as
incorrect and is left out of the calibration error, as a missing prediction in the original.
n defaults to the number of trials in the job. Trials that ended with another error (no
reward) must be run again first; the script stops unless --allow-errors is given.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np


# source: https://github.com/hendrycks/outlier-exposure/blob/master/utils/calibration_tools.py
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


def dump_metrics(predictions, n, beta=100):
    """The original's dump_metrics, returning the numbers as well as printing them."""
    correct = []
    confidence = []
    for k, v in predictions.items():
        if "judge_response" in v:
            judge_response = v["judge_response"]
            correct.append("yes" in judge_response["correct"])
            confidence.append(judge_response["confidence"])
        else:
            print(f"Missing judge response for {k}, you should rerun the judge")

    correct = np.array(correct)
    confidence = np.array(confidence) / 100

    # sometimes model collapses on same questions
    if len(correct) != n:
        print(f"Available predictions: {len(correct)} | Total questions: {n}")

    accuracy = round(100 * sum(correct) / n, 2)
    # Wald estimator, 95% confidence interval
    confidence_half_width = round(1.96 * math.sqrt(accuracy * (100 - accuracy) / n), 2)
    try:
        calibration_error = 100 * round(calib_err(confidence, correct, p='2', beta=beta), 2)
    except IndexError:  # the original's calib_err needs at least 100 judged answers
        calibration_error = float("nan")

    print("*** Metrics ***")
    print(f"Accuracy: {accuracy}% +/- {confidence_half_width}% | n = {n}")
    print(f"Calibration Error: {calibration_error}")
    return {
        "beta": beta,
        "accuracy": float(accuracy),
        "accuracy_ci95_half_width": float(confidence_half_width),
        "calibration_error": float(calibration_error),
        "n": n,
        "n_judged": int(len(correct)),
    }


def load_job(job_dir: Path) -> tuple[dict, int, list[str]]:
    """Judged predictions in the original's format, keyed by trial and ordered as the original
    iterates the questions (row order of the data file, then trial), the number of trials, and
    the trials that ended without a reward for a reason other than the agent's time limit."""
    judged: list[tuple[tuple, str, dict]] = []
    n_trials = 0
    errors: list[str] = []
    job_result = job_dir / "result.json"
    expected = json.loads(job_result.read_text()).get("n_total_trials") if job_result.is_file() else None
    for result_path in sorted(job_dir.glob("*/result.json")):
        result = json.loads(result_path.read_text())
        trial = result_path.parent.name
        n_trials += 1
        judgment_path = result_path.parent / "verifier" / "judgment.json"
        rewards = (result.get("verifier_result") or {}).get("rewards")
        exception = (result.get("exception_info") or {}).get("exception_type")
        if exception == "AgentTimeoutError":
            # The agent hit the time limit: no answer, counted as incorrect (as a
            # missing prediction in the original) and left out of the calibration error.
            continue
        if rewards is None or not judgment_path.is_file():
            errors.append(f"{trial} ({exception})")
            continue
        judgment = json.loads(judgment_path.read_text())
        if judgment.get("judge_response") is not None:
            order = (judgment.get("index") if judgment.get("index") is not None else 10**9, judgment["id"], trial)
            judged.append((order, trial, {"judge_response": judgment["judge_response"]}))
    if expected is not None and n_trials < expected:
        errors.append(f"only {n_trials} of {expected} trials have a result (job incomplete)")
    # calib_err sorts with np.argsort (not stable), so the order of equal confidences in its
    # input matters: use the original's order.
    predictions = {trial: pred for _, trial, pred in sorted(judged)}
    return predictions, n_trials, errors


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("job_dir", nargs="?", type=Path, help="Harbor job directory")
    parser.add_argument("--judged", type=Path, help="The original's judged_*.json file instead of a job")
    parser.add_argument("--n", type=int, default=None, help="Number of questions (default: tasks in the job)")
    parser.add_argument("--beta", type=int, default=100, help="Bin size of calib_err (the original uses 100)")
    parser.add_argument("--allow-errors", action="store_true", help="Report even if some trials ended with an error")
    parser.add_argument("--json", action="store_true", help="Print the numbers as JSON at the end")
    args = parser.parse_args()

    if args.judged:
        predictions = json.loads(args.judged.read_text())
        if args.n is None:
            parser.error("--n is required with --judged")
        n = args.n
    elif args.job_dir:
        predictions, n_trials, errors = load_job(args.job_dir)
        if errors:
            print(f"{len(errors)} trials ended with an error and no reward; run them again "
                  f"(harbor job resume -f <error type>) before reporting: {errors[:10]}")
            if not args.allow_errors:
                raise SystemExit(2)
        # Each trial counts once (with several attempts per task, n is the number of trials).
        n = args.n if args.n is not None else n_trials
    else:
        parser.error("give a job directory or --judged")

    numbers = dump_metrics(predictions, n, beta=args.beta)
    if args.json:
        print(json.dumps(numbers))


if __name__ == "__main__":
    main()
