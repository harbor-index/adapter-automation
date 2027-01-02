"""Generate WideSearch tasks in Harbor format.

    uv run widesearch-autoadapter --output-dir ../../datasets/widesearch-autoadapter
    uv run widesearch-autoadapter --split parity --output-dir <dir>   # 44-task parity set
"""

import argparse
from pathlib import Path

from .adapter import LANGUAGES, SPLITS, WidesearchAutoadapterAdapter

# Default output dir: <repo>/datasets/widesearch-autoadapter
DEFAULT_OUTPUT_DIR = (
    Path(__file__).resolve().parents[4] / "datasets" / "widesearch-autoadapter"
)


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
        help="Only generate these task IDs (e.g. ws_en_001 or ws-en-001)",
    )
    parser.add_argument(
        "--split",
        choices=SPLITS,
        default="full",
        help="full: all 200 items (default); parity: the 44-task parity set",
    )
    parser.add_argument(
        "--language",
        choices=LANGUAGES,
        default="all",
        help="Only items of this language (default: all)",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="Local copy of the Hugging Face dataset (default: download the "
        "pinned revision)",
    )
    args = parser.parse_args()

    adapter = WidesearchAutoadapterAdapter(
        args.output_dir,
        overwrite=args.overwrite,
        limit=args.limit,
        task_ids=args.task_ids,
        split=args.split,
        language=args.language,
        data_dir=args.data_dir,
    )

    adapter.run()


if __name__ == "__main__":
    main()
