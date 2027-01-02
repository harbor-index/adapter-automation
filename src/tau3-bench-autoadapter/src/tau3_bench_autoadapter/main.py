import argparse
from pathlib import Path

from .adapter import DOMAINS, NAME, Tau3BenchAutoadapterAdapter


def main():
    root = Path(__file__).resolve().parents[4]
    parser = argparse.ArgumentParser(description="Generate the pinned τ³-bench text base split")
    parser.add_argument("--source", type=Path, default=root / "jobs/tau3-work/upstream")
    parser.add_argument("--output-dir", type=Path, default=root / "datasets" / NAME)
    parser.add_argument("--domain", choices=DOMAINS, nargs="+", default=DOMAINS)
    parser.add_argument("--split", choices=["base", "parity"], default="base")
    parser.add_argument("--task-ids", nargs="+", help="Generated directory names or domain:upstream_id")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    Tau3BenchAutoadapterAdapter(args.source, args.output_dir, args.domain,
                                args.task_ids, args.limit, args.overwrite, split=args.split).run()


if __name__ == "__main__":
    main()
