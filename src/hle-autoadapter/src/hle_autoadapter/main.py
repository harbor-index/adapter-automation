"""Command-line entry point: generate Harbor tasks for Humanity's Last Exam."""

import argparse
from pathlib import Path

from .adapter import (
    DEFAULT_AGENT_TIMEOUT_SEC,
    DEFAULT_JUDGE_MODEL,
    HleAutoadapterAdapter,
)

# Default output dir: <repo>/datasets/<adapter_id>
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parents[4] / "datasets" / "hle-autoadapter"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Directory to write generated tasks",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Generate only the first N tasks (in the original row order)",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite existing tasks",
    )
    parser.add_argument(
        "--task-ids",
        nargs="+",
        default=None,
        help="Only generate these task IDs (HLE question IDs or task folder names)",
    )
    parser.add_argument(
        "--split",
        choices=["full", "text-only", "parity"],
        default="full",
        help="full: the 2,499 questions (default; one excluded, see README); "
        "text-only: the 2,157 questions without an image; parity: the 249-task "
        "parity set",
    )
    parser.add_argument(
        "--judge-model",
        default=DEFAULT_JUDGE_MODEL,
        help="Default judge model written to task.toml (HLE_JUDGE_MODEL on the "
        f"host overrides it at run time). Default: {DEFAULT_JUDGE_MODEL}",
    )
    parser.add_argument(
        "--agent-timeout-sec",
        type=int,
        default=DEFAULT_AGENT_TIMEOUT_SEC,
        help=f"Agent timeout per task in seconds (default {DEFAULT_AGENT_TIMEOUT_SEC})",
    )
    parser.add_argument(
        "--parquet",
        type=Path,
        default=None,
        help="Local copy of cais/hle data/test-00000-of-00001.parquet "
        "(default: download the pinned revision from Hugging Face; needs HF_TOKEN "
        "with access to the gated dataset)",
    )
    args = parser.parse_args()

    adapter = HleAutoadapterAdapter(
        args.output_dir,
        overwrite=args.overwrite,
        limit=args.limit,
        task_ids=args.task_ids,
        split=args.split,
        judge_model=args.judge_model,
        agent_timeout_sec=args.agent_timeout_sec,
        parquet_path=args.parquet,
    )
    adapter.run()


if __name__ == "__main__":
    main()
