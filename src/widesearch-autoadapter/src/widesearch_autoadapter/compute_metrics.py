"""Compute WideSearch's reported numbers from Harbor job folders.

Each job folder is one run: one trial per task. For each run this prints the
mean over tasks of the original's item values (`score` = table success,
`f1_by_row`, `f1_by_item`, and the precisions/recalls), read from each trial's
`verifier/reward.json`. Over several runs it also prints the original's summary
(`calc_summary_results` in scripts/run_infer_and_eval_batching.py): for each
task the mean (avg_n), max (max_n) and min (min_n) over the runs, then the mean
over tasks. The paper reports Success Rate (score) as Avg@N and Pass@N
(= max_n), and Row/Item F1 as Avg@N and Max@N.

    python -m widesearch_autoadapter.compute_metrics jobs/run1 jobs/run2 jobs/run3

With --original, the folders are result folders of the original runner
(`*_eval_result.json` files, one per item) instead of Harbor jobs.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

METRICS = (
    "score",
    "precision_by_row",
    "recall_by_row",
    "f1_by_row",
    "precision_by_item",
    "recall_by_item",
    "f1_by_item",
)


def harbor_run(job_dir: Path) -> tuple[dict[str, dict[str, float]], list[str]]:
    values: dict[str, dict[str, float]] = {}
    missing: list[str] = []
    for result_path in sorted(job_dir.glob("*/result.json")):
        result = json.loads(result_path.read_text())
        if "task_name" not in result:
            continue
        task = result["task_name"].split("/")[-1]
        rewards = (result.get("verifier_result") or {}).get("rewards")
        if not rewards or "score" not in rewards:
            missing.append(task)
            continue
        values[task] = {m: float(rewards[m]) for m in METRICS}
    return values, missing


def original_run(result_dir: Path) -> tuple[dict[str, dict[str, float]], list[str]]:
    values: dict[str, dict[str, float]] = {}
    for path in sorted(result_dir.glob("*_eval_result.json")):
        result = json.loads(path.read_text())
        values[result["instance_id"]] = {m: float(result[m]) for m in METRICS}
    return values, []


def summarize(runs: list[dict[str, dict[str, float]]]) -> dict:
    """calc_summary_results of the original runner, over the tasks of all runs."""
    tasks = sorted(set().union(*[set(r) for r in runs]))
    complete = [t for t in tasks if all(t in r for r in runs)]
    summary = {}
    for m in METRICS:
        per_task = [[r[t][m] for r in runs] for t in complete]
        if not per_task:
            continue
        summary[m] = {
            "avg_n": sum(sum(v) / len(v) for v in per_task) / len(per_task),
            "max_n": sum(max(v) for v in per_task) / len(per_task),
            "min_n": sum(min(v) for v in per_task) / len(per_task),
        }
    return {"n_tasks": len(complete), "n_runs": len(runs), "summary": summary}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folders", nargs="+", type=Path)
    parser.add_argument("--original", action="store_true")
    parser.add_argument("--json", type=Path, default=None, help="write results here")
    args = parser.parse_args()

    runs = []
    report = {"runs": []}
    for folder in args.folders:
        values, missing = (original_run if args.original else harbor_run)(folder)
        runs.append(values)
        means = {
            m: (sum(v[m] for v in values.values()) / len(values) if values else None)
            for m in METRICS
        }
        report["runs"].append(
            {"folder": str(folder), "n_tasks": len(values), "missing": missing, "mean": means}
        )
        print(
            f"{folder}: {len(values)} tasks"
            + (f" ({len(missing)} without reward)" if missing else "")
            + " | "
            + ", ".join(
                f"{m}={100 * means[m]:.2f}" for m in ("score", "f1_by_row", "f1_by_item")
            )
        )
    if len(runs) > 1:
        report.update(summarize(runs))
        s = report["summary"]
        print(
            f"over {report['n_runs']} runs, {report['n_tasks']} tasks: "
            f"success rate avg={100 * s['score']['avg_n']:.2f} pass={100 * s['score']['max_n']:.2f}; "
            f"row F1 avg={100 * s['f1_by_row']['avg_n']:.2f} max={100 * s['f1_by_row']['max_n']:.2f}; "
            f"item F1 avg={100 * s['f1_by_item']['avg_n']:.2f} max={100 * s['f1_by_item']['max_n']:.2f}"
        )
    if args.json:
        args.json.write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
