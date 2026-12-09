"""CLI entry point: generate Harbor tasks for EvoEval_difficult.

    uv run evoeval-autoadapter --output-dir ../../datasets/evoeval-autoadapter
"""

import argparse
import sys
from pathlib import Path

from .adapter import EvoevalAutoadapterAdapter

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
        help="Only generate these tasks (difficult-0, EvoEval/0 or 0)",
    )
    parser.add_argument(
        "--data-file",
        type=Path,
        default=None,
        help="Local copy of EvoEval_difficult.jsonl(.gz) of release v0.1.0 "
        "(default: download it; the md5 is checked either way)",
    )
    args = parser.parse_args()

    try:
        adapter = EvoevalAutoadapterAdapter(
            args.output_dir,
            overwrite=args.overwrite,
            limit=args.limit,
            task_ids=args.task_ids,
            data_file=args.data_file,
        )
        adapter.run()
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"evoeval-autoadapter: error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
