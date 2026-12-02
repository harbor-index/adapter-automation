"""Command line entry point: generate HLE tasks in Harbor format."""

import argparse
from pathlib import Path

from .adapter import HleAutoadapterAdapter

# Default output dir: <repo>/datasets/hle-autoadapter
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parents[4] / "datasets" / "hle-autoadapter"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate Harbor tasks from Humanity's Last Exam (cais/hle, split test)."
    )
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
        help="Generate only the first N tasks (after the other filters)",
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
        help="Only generate these tasks (HLE IDs or task folder names)",
    )
    parser.add_argument(
        "--split",
        choices=["full", "parity", "text-only"],
        default="full",
        help="full: all 2,500 questions (default); parity: the 156-task parity set; "
        "text-only: the 2,158 questions without an image",
    )
    parser.add_argument(
        "--data-file",
        type=Path,
        default=None,
        help="Local copy of data/test-00000-of-00001.parquet of cais/hle "
        "(default: download the pinned revision from Hugging Face; needs HF_TOKEN)",
    )
    args = parser.parse_args()

    adapter = HleAutoadapterAdapter(
        args.output_dir,
        overwrite=args.overwrite,
        limit=args.limit,
        task_ids=args.task_ids,
        split=args.split,
        data_file=args.data_file,
    )
    adapter.run()


if __name__ == "__main__":
    main()
