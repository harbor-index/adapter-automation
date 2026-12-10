"""Generate Harbor tasks for EvoEval_difficult.

Usage (from src/evoeval-autoadapter/):
    uv run evoeval-autoadapter --output-dir ../../datasets/evoeval-autoadapter
"""

import argparse
from pathlib import Path

from .adapter import BENCHMARKS, EvoevalAutoadapterAdapter

# Default output dir: <repo>/datasets/evoeval-autoadapter
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parents[4] / "datasets" / "evoeval-autoadapter"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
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
        help="Only generate these task IDs (e.g. difficult-0 or evoeval-autoadapter-difficult-0)",
    )
    parser.add_argument(
        "--benchmark",
        nargs="+",
        choices=sorted(BENCHMARKS),
        default=None,
        help="EvoEval benchmark(s) to convert (default: all that the adapter supports: difficult)",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="Folder with the release files (<name>.jsonl.gz); default: download release v0.1.0",
    )
    args = parser.parse_args()

    adapter = EvoevalAutoadapterAdapter(
        args.output_dir,
        overwrite=args.overwrite,
        limit=args.limit,
        task_ids=args.task_ids,
        benchmarks=args.benchmark,
        data_dir=args.data_dir,
    )

    adapter.run()


if __name__ == "__main__":
    main()
