"""Generate Harbor tasks from WideSearch (ByteDance-Seed/WideSearch).

One task per item of the Hugging Face dataset `ByteDance-Seed/WideSearch`
(split `full`, 200 items: 100 English, 100 Chinese), at a pinned revision.

Each task:
- instruction.md: the original's system prompt for the item's language, the raw
  query, the original's two tools as shell commands, and the answer file;
- environment/: an image with the two tools (`search_global`,
  `text_browser_view`);
- tests/: the original's scorer, the item's evaluation spec and gold table;
- solution/: the gold table as a Markdown table (the oracle answer).
"""

from __future__ import annotations

import json
import random
import re
import shutil
from pathlib import Path

import pandas as pd

from .instruction import render_instruction

HF_REPO_ID = "ByteDance-Seed/WideSearch"
HF_REVISION = "6531a7e5b497d44c8912407e0cb3dc95bd98cc09"
TEMPLATE_DIR = Path(__file__).parent / "task-template"
TASK_PREFIX = "bytedance-seed/widesearch-autoadapter"

SPLITS = ("full", "parity")
LANGUAGES = ("all", "en", "zh")

# Parity task set: a stratified sample by language, 22 en + 22 zh = 44 tasks,
# drawn with a fixed seed; then each scoring path (metric) of a language is
# made present (url_match: en only; date_near: both languages).
PARITY_SEED = 2508
PARITY_SIZES = {"en": 22, "zh": 22}
METRICS = ("exact_match", "number_near", "date_near", "url_match", "llm_judge")


def norm_column(col: str) -> str:
    """The original's `src/utils/utils.py:norm_column`."""
    return col.strip().lower().replace(" ", "")


# Instance ids of the dataset: ws_en_001 ... ws_zh_100.
INSTANCE_ID_RE = re.compile(r"ws_(en|zh)_\d{3}")


def task_slug(instance_id: str) -> str:
    """Task folder and name suffix: `ws_en_001` -> `ws-en-001`.

    Only the dataset's id form is accepted, so a slug is always a plain folder
    name (no path separators, no `..`).
    """
    if not isinstance(instance_id, str) or not INSTANCE_ID_RE.fullmatch(instance_id):
        raise ValueError(f"unexpected instance_id {instance_id!r} (expected ws_<en|zh>_NNN)")
    return instance_id.replace("_", "-")


def item_metrics(item: dict) -> set[str]:
    evaluation = item["evaluation"]
    return {
        metric
        for spec in evaluation["eval_pipeline"].values()
        for metric in spec.get("metric", [])
    }


def parity_instance_ids(items: list[dict]) -> list[str]:
    rng = random.Random(PARITY_SEED)
    chosen_all: list[str] = []
    for language, size in PARITY_SIZES.items():
        group = sorted(i["instance_id"] for i in items if i["language"] == language)
        paths = {
            i["instance_id"]: item_metrics(i)
            for i in items
            if i["language"] == language
        }
        order = list(group)
        rng.shuffle(order)
        chosen, rest = order[:size], order[size:]
        for metric in METRICS:
            if any(metric in paths[i] for i in chosen):
                continue
            candidates = [i for i in rest if metric in paths[i]]
            if not candidates:
                continue
            needed = {
                m
                for m in METRICS
                if sum(m in paths[i] for i in chosen) == 1
            }
            # Replace the last drawn item that is not the only one of a path.
            for j in range(len(chosen) - 1, -1, -1):
                if not (paths[chosen[j]] & needed):
                    rest.append(chosen.pop(j))
                    break
            chosen.append(candidates[0])
            rest.remove(candidates[0])
        chosen_all.extend(sorted(chosen))
    return sorted(chosen_all)


def oracle_markdown(gold_path: Path, required: list[str]) -> str:
    """The gold table as the final reply: one ```markdown block, required columns.

    Cell texts are the CSV's own texts. A Markdown row cannot hold a line break
    or a `|`: line breaks become spaces and `|` becomes `/`. The original's
    parser reads the table with pandas' CSV reader, which treats a cell that
    starts with `"` as a quoted field; such a cell is written in quoted form
    (`"` doubled inside) so that the parser reads back the reference text.
    """
    gold = pd.read_csv(gold_path, dtype=str, keep_default_na=False)
    header_by_norm = {}
    for col in gold.columns:
        header_by_norm.setdefault(norm_column(col.strip().lstrip("﻿")), col)
    columns = [header_by_norm[c] for c in required]

    def cell(value: str) -> str:
        value = value.replace("\r\n", "\n").replace("\r", "\n")
        value = " ".join(part.strip() for part in value.split("\n"))
        value = value.replace("|", "/").strip()
        if value.startswith('"'):
            value = '"' + value.replace('"', '""') + '"'
        return value

    lines = [
        "| " + " | ".join(cell(c.lstrip("﻿")) for c in columns) + " |",
        "| " + " | ".join("---" for _ in columns) + " |",
    ]
    for _, row in gold.iterrows():
        lines.append("| " + " | ".join(cell(row[c]) for c in columns) + " |")
    return "```markdown\n" + "\n".join(lines) + "\n```\n"


class WidesearchAutoadapterAdapter:
    def __init__(
        self,
        output_dir: Path,
        limit: int | None = None,
        overwrite: bool = False,
        task_ids: list[str] | None = None,
        split: str = "full",
        language: str = "all",
        data_dir: Path | None = None,
        **kwargs,
    ):
        if split not in SPLITS:
            raise ValueError(f"split must be one of {SPLITS}")
        if language not in LANGUAGES:
            raise ValueError(f"language must be one of {LANGUAGES}")
        self.output_dir = Path(output_dir)
        self.limit = limit
        self.overwrite = overwrite
        self.task_ids = task_ids
        self.split = split
        self.language = language
        self.data_dir = Path(data_dir) if data_dir else None

    def _download(self) -> Path:
        if self.data_dir is not None:
            if not (self.data_dir / "widesearch.jsonl").is_file():
                raise FileNotFoundError(f"{self.data_dir}/widesearch.jsonl not found")
            return self.data_dir
        from huggingface_hub import snapshot_download

        try:
            return Path(
                snapshot_download(
                    repo_id=HF_REPO_ID,
                    repo_type="dataset",
                    revision=HF_REVISION,
                    allow_patterns=["widesearch.jsonl", "widesearch_gold/*.csv"],
                )
            )
        except Exception as e:
            raise RuntimeError(
                f"Could not download {HF_REPO_ID} at revision {HF_REVISION}: {e}"
            ) from e

    def load_items(self) -> tuple[Path, list[dict]]:
        data_dir = self._download()
        path = data_dir / "widesearch.jsonl"
        items = []
        try:
            with open(path, encoding="utf-8") as f:
                for n, line in enumerate(f, 1):
                    if not line.strip():
                        continue
                    try:
                        item = json.loads(line)
                        if isinstance(item["evaluation"], str):
                            item["evaluation"] = json.loads(item["evaluation"])
                        for key in ("instance_id", "query", "language"):
                            item[key]
                        item["evaluation"]["required"]
                        item["evaluation"]["eval_pipeline"]
                    except (json.JSONDecodeError, KeyError, TypeError) as e:
                        raise ValueError(f"{path}, line {n}: not a valid item ({e!r})") from e
                    task_slug(item["instance_id"])
                    items.append(item)
        except OSError as e:
            raise RuntimeError(f"Could not read {path}: {e}") from e
        ids = [i["instance_id"] for i in items]
        if len(set(ids)) != len(ids):
            raise ValueError(f"{path}: duplicate instance ids")
        items.sort(key=lambda i: i["instance_id"])
        return data_dir, items

    def select(self, items: list[dict]) -> list[dict]:
        selected = items
        if self.split == "parity":
            ids = set(parity_instance_ids(items))
            selected = [i for i in selected if i["instance_id"] in ids]
        if self.language != "all":
            selected = [i for i in selected if i["language"] == self.language]
        if self.task_ids:
            wanted = {t.lower().replace("_", "-") for t in self.task_ids}
            selected = [
                i
                for i in selected
                if task_slug(i["instance_id"]) in wanted
                or f"{TASK_PREFIX}-{task_slug(i['instance_id'])}" in wanted
            ]
        if self.limit is not None:
            selected = selected[: self.limit]
        return selected

    def run(self) -> None:
        data_dir, items = self.load_items()
        selected = self.select(items)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        for item in selected:
            try:
                self.generate_task(item, data_dir / "widesearch_gold")
            except Exception as e:
                raise RuntimeError(
                    f"Could not generate the task of {item['instance_id']}: {e}"
                ) from e
        print(f"Wrote {len(selected)} tasks to {self.output_dir}")

    def generate_task(self, item: dict, gold_dir: Path) -> None:
        instance_id = item["instance_id"]
        slug = task_slug(instance_id)
        task_dir = self.output_dir / slug
        if task_dir.exists():
            if not self.overwrite:
                return
            shutil.rmtree(task_dir)

        gold_path = gold_dir / f"{instance_id}.csv"
        if not gold_path.is_file():
            raise FileNotFoundError(f"gold table {gold_path} not found")
        shutil.copytree(TEMPLATE_DIR, task_dir)
        evaluation = item["evaluation"]

        # instruction.md
        (task_dir / "instruction.md").write_text(
            render_instruction(item["language"], item["query"]), encoding="utf-8"
        )

        # task.toml
        toml_path = task_dir / "task.toml"
        toml = toml_path.read_text(encoding="utf-8")
        toml = (
            toml.replace("{task_slug}", slug)
            .replace("{instance_id}", instance_id)
            .replace("{language}", item["language"])
        )
        toml_path.write_text(toml, encoding="utf-8")

        # tests/: the item and its gold table (copied byte for byte)
        (task_dir / "tests" / "item.json").write_text(
            json.dumps(
                {
                    "instance_id": instance_id,
                    "query": item["query"],
                    "evaluation": evaluation,
                    "language": item["language"],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        shutil.copyfile(gold_path, task_dir / "tests" / "gold.csv")

        # solution/: the oracle answer
        (task_dir / "solution" / "answer.md").write_text(
            oracle_markdown(gold_path, evaluation["required"]), encoding="utf-8"
        )
