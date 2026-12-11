"""Generate Harbor tasks for Humanity's Last Exam (HLE).

Usage (from src/hle-autoadapter/):
    uv run hle-autoadapter --output-dir ../../datasets/hle-autoadapter
    uv run hle-autoadapter --split parity --output-dir ../../datasets/hle-autoadapter-parity

The dataset cais/hle is gated on Hugging Face: accept its terms and set HF_TOKEN,
or pass --data-file with a local copy of data/test-00000-of-00001.parquet.
"""

import argparse
from pathlib import Path

from .adapter import DEFAULT_JUDGE_MODEL, HF_REVISION, HleAutoadapterAdapter

# Default output dir: <repo>/datasets/<adapter_id>
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parents[4] / "datasets" / "hle-autoadapter"


def main() -> None:
    parser = argparse.ArgumentParser()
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
        help="Only generate these task IDs (HLE ids or task folder names)",
    )
    parser.add_argument(
        "--split",
        choices=["full", "parity"],
        default="full",
        help="full: all 2,500 questions (default); parity: the parity subset",
    )
    parser.add_argument(
        "--data-file",
        type=Path,
        default=None,
        help="Local copy of the cais/hle parquet file (default: download it from Hugging Face)",
    )
    parser.add_argument(
        "--revision",
        default=HF_REVISION,
        help="cais/hle dataset revision to download (default: the pinned revision)",
    )
    parser.add_argument(
        "--judge-model",
        default=DEFAULT_JUDGE_MODEL,
        help="Default judge model written into task.toml (HLE_JUDGE_MODEL overrides it at run time)",
    )
    args = parser.parse_args()

    adapter = HleAutoadapterAdapter(
        args.output_dir,
        overwrite=args.overwrite,
        limit=args.limit,
        task_ids=args.task_ids,
        split=args.split,
        data_file=args.data_file,
        revision=args.revision,
        judge_model=args.judge_model,
    )

    adapter.run()


if __name__ == "__main__":
    main()
