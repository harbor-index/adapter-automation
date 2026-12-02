"""Generate Harbor tasks for EvoEval_difficult.

Usage (from src/evoeval-autoadapter):
    uv run evoeval-autoadapter --output-dir ../../datasets/evoeval-autoadapter
"""

import argparse
from pathlib import Path

from .adapter import EvoEvalAutoadapterAdapter

# Default output dir: <repo>/datasets/evoeval-autoadapter
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parents[4] / "datasets" / "evoeval-autoadapter"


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
        help="Generate only the first N tasks",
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
        help="Only generate these tasks (folder names such as difficult-12, or EvoEval/12)",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=None,
        help="Where to keep the downloaded data file (default: ~/.cache/evoeval-autoadapter)",
    )
    args = parser.parse_args()

    adapter = EvoEvalAutoadapterAdapter(
        args.output_dir,
        overwrite=args.overwrite,
        limit=args.limit,
        task_ids=args.task_ids,
        cache_dir=args.cache_dir,
    )
    adapter.run()


if __name__ == "__main__":
    main()
