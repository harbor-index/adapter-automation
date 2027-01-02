import argparse
from pathlib import Path

from .adapter import MultiSweBenchAutoadapterAdapter


def main():
    parser = argparse.ArgumentParser(description="Generate the Multi-SWE-bench verified release")
    parser.add_argument("--output-dir", type=Path, default=Path("datasets/multi-swe-bench-autoadapter"))
    parser.add_argument("--data-dir", type=Path, help="Cache for checksummed author JSONL files")
    parser.add_argument("--split", choices=("full", "parity"), default="full")
    parser.add_argument("--language", choices=("c", "cpp", "go", "java", "js", "rust", "ts"))
    parser.add_argument("--task-ids", nargs="+", default=[])
    parser.add_argument("--limit", type=int)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 0:
        parser.error("--limit must be nonnegative")
    args.data_dir = args.data_dir or args.output_dir.resolve().parent / ".multi-swe-bench-source"
    try:
        count = MultiSweBenchAutoadapterAdapter(**vars(args)).run()
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Task generation failed: {exc}\n")
    print(f"Generated {count} tasks")
