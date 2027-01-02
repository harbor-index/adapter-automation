"""Command line entry point for the τ³-bench adapter."""

import argparse
import json
from pathlib import Path

from .adapter import ADAPTER_NAME, Tau3BenchAutoadapterAdapter
from .source import DOMAIN_SIZES, Source


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Harbor tasks from Sierra τ³-bench v1.0.0.")
    parser.add_argument("--output-dir", type=Path, default=Path("datasets") / ADAPTER_NAME)
    parser.add_argument("--source-dir", type=Path, help="Read verified inputs from a local Sierra checkout")
    parser.add_argument("--split", choices=["full", "parity"], default="full")
    parser.add_argument("--domain", choices=DOMAIN_SIZES)
    parser.add_argument("--limit", type=int, help="Maximum number of tasks after filtering")
    parser.add_argument("--overwrite", action="store_true", help="Regenerate selected existing tasks")
    parser.add_argument(
        "--task-ids", nargs="+", help="Folder names, registry IDs, or domain:upstream-id pairs"
    )
    parser.add_argument(
        "--list", action="store_true", help="Print selected folder names, domains, and raw IDs as JSON"
    )
    args = parser.parse_args()
    adapter = Tau3BenchAutoadapterAdapter(
        args.output_dir, args.limit, args.overwrite, args.task_ids, args.split, args.domain, args.source_dir
    )
    try:
        if args.list:
            items = adapter.select(Source(args.source_dir))
            print(json.dumps([
                {"name": i.name, "domain": i.domain, "task_id": i.record["id"]} for i in items
            ], indent=2))
        else:
            adapter.run()
    except (OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
