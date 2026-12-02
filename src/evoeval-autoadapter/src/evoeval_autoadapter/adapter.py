"""Generate Harbor tasks from EvoEval_difficult (evo-eval/evoeval, data release v0.1.0)."""

from __future__ import annotations

import gzip
import hashlib
import json
import shutil
import urllib.error
import urllib.request
from pathlib import Path

from .fixes import EXCLUDED, apply_fixes

SUBSET = "difficult"
DATASET = "EvoEval_difficult"
DATA_URL = (
    "https://github.com/evo-eval/evoeval_release/releases/download/v0.1.0/"
    "EvoEval_difficult.jsonl.gz"
)
DATA_SHA256 = "033140ccc0284c62805269087bacf27427e0c3d78a6582cd0dd1f4ae3fad7d46"

TASK_ORG = "evo-eval"
ADAPTER_NAME = "evoeval-autoadapter"

TEMPLATE_DIR = Path(__file__).parent / "task-template"

# The message that the original sends to API chat models (codegen/model.py,
# OpenAIChatDecoder.generation_template), filled with prompt.strip().
ORIGINAL_TEMPLATE = "Please complete the following code snippet.\n```\n{prompt}\n```"
# The one line added for the sandbox: where the answer goes.
ANSWER_LINE = "Write the completed code to `/workspace/solution.py`."


def local_task_id(task_id: str) -> str:
    """EvoEval/12 -> difficult-12 (folder name; stable and registry-safe)."""
    return f"{SUBSET}-{int(task_id.split('/')[1])}"


def render_instruction(item: dict) -> str:
    return ORIGINAL_TEMPLATE.format(prompt=item["prompt"].strip()) + "\n\n" + ANSWER_LINE + "\n"


def load_items(cache_dir: Path) -> list[dict]:
    """Download the pinned data file (checked by SHA-256) and return the items in order."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / f"{DATASET}-v0.1.0.jsonl.gz"
    if not path.is_file():
        tmp = path.with_suffix(".tmp")
        try:
            with urllib.request.urlopen(DATA_URL, timeout=120) as resp:
                tmp.write_bytes(resp.read())
        except (OSError, urllib.error.URLError) as exc:
            tmp.unlink(missing_ok=True)
            raise RuntimeError(f"Could not download {DATA_URL}: {exc}") from exc
        tmp.rename(path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != DATA_SHA256:
        path.unlink()
        raise RuntimeError(f"{DATA_URL} has SHA-256 {digest}, expected {DATA_SHA256}.")
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            items = [json.loads(line) for line in f if line.strip()]
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"Could not read {path}: {exc}") from exc
    items.sort(key=lambda it: int(it["task_id"].split("/")[1]))
    return items


class EvoEvalAutoadapterAdapter:
    def __init__(
        self,
        output_dir: Path,
        limit: int | None = None,
        overwrite: bool = False,
        task_ids: list[str] | None = None,
        cache_dir: Path | None = None,
        **kwargs,
    ):
        self.output_dir = Path(output_dir)
        self.limit = limit
        self.overwrite = overwrite
        self.task_ids = set(task_ids) if task_ids else None
        self.cache_dir = Path(cache_dir) if cache_dir else Path.home() / ".cache" / ADAPTER_NAME

    def selected_items(self) -> list[dict]:
        items = [it for it in load_items(self.cache_dir) if it["task_id"] not in EXCLUDED]
        if self.task_ids is not None:
            items = [
                it
                for it in items
                if local_task_id(it["task_id"]) in self.task_ids or it["task_id"] in self.task_ids
            ]
        if self.limit is not None:
            items = items[: self.limit]
        return items

    def run(self) -> None:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        written = 0
        for item in self.selected_items():
            if self.generate_task(apply_fixes(item)):
                written += 1
        print(f"Wrote {written} tasks to {self.output_dir}")

    def generate_task(self, item: dict) -> bool:
        tid = local_task_id(item["task_id"])
        task_dir = self.output_dir / tid
        if task_dir.exists():
            if not self.overwrite:
                return False
            shutil.rmtree(task_dir)
        shutil.copytree(TEMPLATE_DIR, task_dir)

        toml = (task_dir / "task.toml").read_text()
        toml = toml.replace("{task_name}", f"{TASK_ORG}/{ADAPTER_NAME}__{tid}")
        toml = toml.replace("{original_task_id}", item["task_id"])
        toml = toml.replace("{parent}", item.get("parent", ""))
        (task_dir / "task.toml").write_text(toml)

        (task_dir / "instruction.md").write_text(render_instruction(item))

        # The verifier's copy of the item (only the verifier container sees /tests).
        (task_dir / "tests" / "item.json").write_text(
            json.dumps({"dataset": DATASET, "item": item}, indent=1) + "\n"
        )
        # Oracle: the original's reference program, as the original's get_groundtruth runs it.
        (task_dir / "solution" / "solution.py").write_text(
            item["prompt"] + "\n" + item["canonical_solution"] + "\n"
        )
        return True
