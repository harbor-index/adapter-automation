"""Command-line entry point: uv run evoeval-autoadapter --output-dir <dir>."""

import argparse
from pathlib import Path

from .adapter import EvoevalAutoadapterAdapter

# Default output dir: <repo>/datasets/evoeval-autoadapter
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parents[4] / "datasets" / "evoeval-autoadapter"


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Harbor tasks from EvoEval.")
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
        help="Only generate these task IDs (e.g. difficult-0, or the original EvoEval/0)",
    )
    parser.add_argument(
        "--split",
        choices=["full", "parity"],
        default="full",
        help="'parity' generates only the parity task set",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=None,
        help="Where the downloaded EvoEval data files are kept "
        "(default: ~/.cache/evoeval-autoadapter)",
    )
    args = parser.parse_args()

    adapter = EvoevalAutoadapterAdapter(
        args.output_dir,
        overwrite=args.overwrite,
        limit=args.limit,
        task_ids=args.task_ids,
        split=args.split,
        cache_dir=args.cache_dir,
    )

    adapter.run()


if __name__ == "__main__":
    main()
