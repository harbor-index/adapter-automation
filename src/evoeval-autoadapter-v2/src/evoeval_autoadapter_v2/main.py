"""Generate Harbor tasks for EvoEval_difficult.

    uv run evoeval-autoadapter-v2 --output-dir ../../datasets/evoeval-autoadapter-v2
"""

import argparse
from pathlib import Path

from .adapter import EvoEvalAdapter

# Default output dir: <repo>/datasets/<adapter_id>
DEFAULT_OUTPUT_DIR = (
    Path(__file__).resolve().parents[4] / "datasets" / "evoeval-autoadapter-v2"
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate Harbor tasks from EvoEval_difficult (EvoEval v0.1.0)."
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
        help="Only generate these task IDs (EvoEval/<n>, difficult-<n> or <n>)",
    )
    parser.add_argument(
        "--data-file",
        type=Path,
        default=None,
        help="Local copy of EvoEval_difficult.jsonl.gz (v0.1.0); downloaded if omitted",
    )
    args = parser.parse_args()

    adapter = EvoEvalAdapter(
        args.output_dir,
        overwrite=args.overwrite,
        limit=args.limit,
        task_ids=args.task_ids,
        data_file=args.data_file,
    )

    adapter.run()


if __name__ == "__main__":
    main()
