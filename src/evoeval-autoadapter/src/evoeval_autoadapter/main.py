"""Generate Harbor tasks for EvoEval_difficult.

Usage (from src/evoeval-autoadapter/):
    uv run evoeval-autoadapter --output-dir ../../datasets/evoeval-autoadapter
"""

import argparse
from pathlib import Path

from .adapter import EvoevalAutoadapterAdapter

# Default output dir: <repo>/datasets/evoeval-autoadapter
DEFAULT_OUTPUT_DIR = (
    Path(__file__).resolve().parents[4] / "datasets" / "evoeval-autoadapter"
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate Harbor tasks for EvoEval_difficult (100 tasks)."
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
        help="Generate only the first N tasks (in EvoEval task-id order)",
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
        help="Only generate these tasks (EvoEval/N or difficult-N)",
    )
    parser.add_argument(
        "--data-file",
        type=Path,
        default=None,
        help="Local copy of EvoEval_difficult.jsonl(.gz) of release v0.1.0 "
        "(default: download it from the EvoEval release)",
    )
    args = parser.parse_args()

    adapter = EvoevalAutoadapterAdapter(
        args.output_dir,
        overwrite=args.overwrite,
        limit=args.limit,
        task_ids=args.task_ids,
        data_file=args.data_file,
    )

    adapter.run()


if __name__ == "__main__":
    main()
