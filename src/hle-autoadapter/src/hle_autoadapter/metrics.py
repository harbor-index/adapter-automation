"""Compute HLE's reported numbers from Harbor job folders.

HLE reports accuracy and RMS calibration error (paper Table 1). Harbor's mean
reward is the accuracy only when every task has a reward. This script uses the
original's own code: `calib_err` and `dump_metrics` are copied verbatim from
centerforaisafety/hle hle_eval/run_judge_results.py at commit 22ed307
(lines 96-155). Its inputs are the per-task `correct` and `confidence` values
that tests/judge.py writes to reward.json.

As in the original, the accuracy divides by the number of questions in the
set (`--n`, default: the number of tasks found in the job), so a task without
a judged answer counts as wrong, and the calibration error uses judged tasks
only. Judgments are passed in dataset order, as one pass of the original
does; with tied confidences the calibration bins depend on that order and on
the NumPy version (the original pins numpy 1.26.4, and so does this package).

Usage:
    uv run hle-autoadapter-metrics <job-dir> [<job-dir> ...] [--n N] [--bin-size B] [--json]

Later job folders override earlier ones for the same task, so a regrade of failed
verifiers can be passed after the main job.

The original bins the calibration error by 100 items (`beta=100`) and skips
the last bin; `--bin-size` changes only that bin size (the parity runs used 10
on both sides because the parity set has 156 tasks).
"""

import argparse
import contextlib
import io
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

def dump_metrics(predictions, n, beta=100):  # beta: calibration bin size (original: 100)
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
    calibration_error = 100 * round(calib_err(confidence, correct, p='2', beta=beta), 2)

    print("*** Metrics ***")
    print(f"Accuracy: {accuracy}% +/- {confidence_half_width}% | n = {n}")
    print(f"Calibration Error: {calibration_error}")


def collect(job_dirs: list[Path]) -> tuple[dict[str, dict], set[str], list[str]]:
    """Return ({task: judge_response-like dict}, all task names, trials whose task has no verdict)."""
    judged: dict[str, dict] = {}
    tasks: set[str] = set()
    errors: list[str] = []
    for job_dir in job_dirs:
        for result_path in sorted(job_dir.glob("*/result.json")):
            result = json.loads(result_path.read_text())
            task = result.get("task_name") or result_path.parent.name.split("__")[0]
            tasks.add(task)
            rewards = (result.get("verifier_result") or {}).get("rewards") or {}
            if "correct" in rewards and "confidence" in rewards:
                judged[task] = {
                    "judge_response": {
                        "correct": "yes" if int(rewards["correct"]) == 1 else "no",
                        "confidence": int(rewards["confidence"]),
                    }
                }
            else:
                errors.append((task, result_path.parent.name))
    # A later job folder (for example a regrade of failed verifiers) can resolve a task.
    unresolved = [trial for task, trial in errors if task not in judged]
    return judged, tasks, unresolved


def dataset_order(task_names: set[str], ids_file: Path | None) -> list[str]:
    """HLE IDs in dataset order: from --ids-file, else the parity list if it covers the
    tasks, else the dataset itself (needs HF_TOKEN)."""
    from .adapter import PARITY_IDS_FILE, load_items, task_name

    ids_in_jobs = {t.rsplit("-", 1)[-1] for t in task_names}
    if ids_file is not None:
        lines = Path(ids_file).read_text().splitlines()
    elif ids_in_jobs <= set(PARITY_IDS_FILE.read_text().split()):
        lines = PARITY_IDS_FILE.read_text().splitlines()
    else:
        return [task_name(it.id) for it in load_items()]
    ids = [line.strip() for line in lines if line.strip() and not line.startswith("#")]
    return [task_name(i) for i in ids]


def in_order(judged: dict[str, dict], order: list[str]) -> dict[str, dict]:
    """The original passes judgments in the order it judged them, which is dataset
    order for one pass; the calibration bins depend on it when confidences tie."""
    return {t: judged[t] for t in order if t in judged}


def compute(judged: dict[str, dict], n: int, bin_size: int = 100) -> dict:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        dump_metrics(judged, n=n, beta=bin_size)
    text = out.getvalue()
    accuracy = calibration_error = None
    for line in text.splitlines():
        if line.startswith("Accuracy:"):
            accuracy = float(line.split()[1].rstrip("%"))
        if line.startswith("Calibration Error:"):
            calibration_error = float(line.split(":", 1)[1])
    return {
        "accuracy": accuracy,
        "calibration_error": calibration_error,
        "n": n,
        "calibration_bin_size": bin_size,
        "judged": len(judged),
        "original_output": text,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("job_dirs", nargs="+", type=Path)
    parser.add_argument(
        "--n", type=int, default=None,
        help="Number of questions in the evaluated set (default: tasks found)",
    )
    parser.add_argument(
        "--bin-size", type=int, default=100,
        help="Calibration bin size (original: 100; the parity runs used 10 on both sides)",
    )
    parser.add_argument(
        "--ids-file", type=Path, default=None,
        help="HLE IDs in dataset order (default: parity_ids.txt if it covers the job, else the dataset)",
    )
    parser.add_argument("--json", action="store_true", help="Print JSON only")
    args = parser.parse_args()

    judged, tasks, errors = collect(args.job_dirs)
    n = args.n if args.n is not None else len(tasks)
    judged = in_order(judged, dataset_order(tasks, args.ids_file))
    result = compute(judged, n, args.bin_size)
    result["trials_without_reward"] = errors
    if args.json:
        print(json.dumps({k: v for k, v in result.items() if k != "original_output"}))
    else:
        print(result["original_output"], end="")
        if errors:
            print(f"Trials without a judged answer: {len(errors)} (counted as wrong)")


if __name__ == "__main__":
    main()
