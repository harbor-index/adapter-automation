"""CLI entry point: generate EvoEval Difficult tasks in Harbor format.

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
        description="Generate Harbor tasks for EvoEval (Difficult subset, data v0.1.0)."
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Directory to write generated tasks (default: datasets/evoeval-autoadapter)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Generate only the first N tasks (in item order)",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite existing task directories",
    )
    parser.add_argument(
        "--task-ids",
        nargs="+",
        default=None,
        help=(
            "Only generate these items. Accepts original IDs (EvoEval/5), item "
            "numbers (5) or task names (evoeval-autoadapter__difficult-5)."
        ),
    )
    args = parser.parse_args()

    adapter = EvoevalAutoadapterAdapter(
        args.output_dir,
        overwrite=args.overwrite,
        limit=args.limit,
        task_ids=args.task_ids,
    )
    adapter.run()


if __name__ == "__main__":
    main()
