#!/usr/bin/env python3
"""Collect the sources that the judge in the report job compares the tasks with (fetch_sources.py).

Runs in the prepare job after build_pairs.py. Writes to --out:
  original/        the original benchmark repository (compare/meta.json original_repo), default
                   branch, depth 1; only files of at most 1 MB, so a repository with large data
                   stays small
  auto-adapter/    src/<adapter>/ of the pull request head (README, code)
  human-adapter/   src/<human adapter>/ of harbor-framework/adapters (from work/adapters/)
  sources.json     URLs, commits, skipped large files, and errors
Nothing here runs code from these repositories. Always exits 0; a missing source is
recorded in sources.json, and the judge works without it.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

GITHUB_REPO = re.compile(r"^https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$")
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
MAX_BLOB = "1m"
GIT_ENV = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_NO_LAZY_FETCH": "1"}


def git(*args, cwd=None, binary=False):
    out = subprocess.run(["git", *args], cwd=cwd, env=GIT_ENV, check=True,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=600)
    return out.stdout if binary else out.stdout.decode()


def safe_path(root, rel):
    path = (root / rel).resolve()
    if root.resolve() not in path.parents:
        raise ValueError(f"path outside the target: {rel!r}")
    return path


def fetch_original(url, dest, info):
    """Write the small files of the default branch to dest, without a working checkout."""
    match = GITHUB_REPO.match(url or "")
    if not match:
        raise ValueError(f"original_repo is not a GitHub repository URL: {url!r}")
    url = f"https://github.com/{match.group(1)}/{match.group(2)}"
    with tempfile.TemporaryDirectory() as tmp:
        git("clone", "-q", "--depth", "1", f"--filter=blob:limit={MAX_BLOB}", "--no-checkout", url, tmp)
        info["original_commit"] = git("rev-parse", "HEAD", cwd=tmp).strip()
        present = set(git("cat-file", "--batch-all-objects", "--batch-check=%(objectname)", cwd=tmp).split())
        skipped, written = [], 0
        for entry in git("ls-tree", "-r", "-z", "HEAD", cwd=tmp).split("\0"):
            if not entry:
                continue
            meta, rel = entry.split("\t", 1)
            mode, kind, oid = meta.split()
            if kind != "blob" or mode == "120000":
                continue
            if oid not in present:
                skipped.append(rel)
                continue
            path = safe_path(dest, rel)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(git("cat-file", "blob", oid, cwd=tmp, binary=True))
            written += 1
    info.update(original_repo=url, original_files=written,
                original_skipped_large=len(skipped), original_skipped_examples=skipped[:50])


def fetch_auto_adapter(repo, pr, adapter, dest, info):
    if not NAME.match(adapter or "") or not re.fullmatch(r"[0-9]+", str(pr)):
        raise ValueError(f"bad adapter or pull request: {adapter!r} {pr!r}")
    with tempfile.TemporaryDirectory() as tmp:
        git("clone", "-q", "--depth", "1", "--filter=blob:none", "--no-checkout",
            f"https://github.com/{repo}", tmp)
        git("fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", f"refs/pull/{pr}/head", cwd=tmp)
        git("sparse-checkout", "set", "--no-cone", f"/src/{adapter}/", cwd=tmp)
        subprocess.run(["git", "checkout", "-q", "FETCH_HEAD"], cwd=tmp, check=True, timeout=600,
                       env={**GIT_ENV, "GIT_NO_LAZY_FETCH": "0"})
        info["auto_adapter_commit"] = git("rev-parse", "FETCH_HEAD", cwd=tmp).strip()
        source = Path(tmp) / "src" / adapter
        if not source.is_dir():
            raise ValueError(f"src/{adapter}/ not found at the pull request head")
        shutil.copytree(source, dest, symlinks=True)


def copy_human_adapter(work, name, dest, info):
    if not NAME.match(name or ""):
        raise ValueError(f"bad human adapter name: {name!r}")
    source = Path(work) / "adapters" / "src" / name
    if not source.is_dir():
        raise ValueError(f"work/adapters/src/{name}/ is missing")
    shutil.copytree(source, dest, symlinks=True)
    commit = Path(work) / "adapters.commit"
    info["human_adapter"] = name
    info["adapters_commit"] = commit.read_text().strip() if commit.is_file() else None


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--compare", default="compare")
    ap.add_argument("--work", default="work")
    ap.add_argument("--out", default="sources")
    ap.add_argument("--repo", required=True, help="owner/name of this repository")
    ap.add_argument("--pr", required=True)
    ap.add_argument("--adapter", required=True)
    args = ap.parse_args()

    out = Path(args.out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    info = {"errors": {}}
    try:
        meta = json.loads((Path(args.compare) / "meta.json").read_text())
    except (OSError, ValueError):
        meta = {}
    if meta.get("status") != "ok":
        info["errors"]["all"] = "compare/meta.json has no status ok"
    else:
        steps = {
            "original": lambda: fetch_original(meta.get("original_repo"), out / "original", info),
            "auto_adapter": lambda: fetch_auto_adapter(args.repo, args.pr, args.adapter, out / "auto-adapter", info),
            "human_adapter": lambda: copy_human_adapter(args.work, meta.get("human_adapter"), out / "human-adapter", info),
        }
        for key, step in steps.items():
            try:
                step()
            except (OSError, ValueError, subprocess.SubprocessError) as e:
                info["errors"][key] = str(e)[:500]
    (out / "sources.json").write_text(json.dumps(info, indent=2) + "\n")
    print(json.dumps({k: v for k, v in info.items() if k != "original_skipped_examples"}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
