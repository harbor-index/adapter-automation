"""Generate Harbor tasks from EvoEval_difficult.

Each item of the original release becomes one task:

- `instruction.md`: the prompt that the original sends to API chat models
  (`codegen/model.py`, `OpenAIChatDecoder.generation_template`, with
  `prompt.strip()`), plus one line that says where the answer goes.
- `tests/`: the original evaluator (vendored, see `tests/vendor/NOTICE.md`), the
  item's release record and `score.py`, which scores `/workspace/solution.py`.
- `solution/`: the original's reference, `prompt + "\\n" + canonical_solution`.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import shutil
import urllib.request
from dataclasses import dataclass
from pathlib import Path

TEMPLATE_DIR = Path(__file__).parent / "task-template"

ADAPTER_NAME = "evoeval-autoadapter"
TASK_ORG = "evo-eval"

RELEASE_URL = (
    "https://github.com/evo-eval/evoeval_release/releases/download/v0.1.0/{name}.jsonl.gz"
)
# Benchmarks this adapter converts: short name -> (release name, md5 of the .jsonl.gz).
BENCHMARKS = {
    "difficult": ("EvoEval_difficult", "d6e2ececefe0c6dc21d38fa0975cc820"),
}

# Items that are broken in the original release. Same table as the parity fork's
# `evoeval/data.py` (HARBOR_EXCLUDED, HARBOR_REFERENCE_FIXES); see the README.
EXCLUDED = {
    "EvoEval_difficult": {"EvoEval/73"},
}
REFERENCE_FIXES = {
    ("EvoEval_difficult", "EvoEval/23"): (
        "string = string.replace(' ', '')",
        "string = ''.join(string.split())",
    ),
    ("EvoEval_difficult", "EvoEval/32"): (
        "        if abs(poly(xs, c)) < 1e-6:\n"
        "            return round(c, 2)\n"
        "        else:\n"
        "            return None\n",
        "        return round(c, 2)\n",
    ),
}

# codegen/model.py, OpenAIChatDecoder / AnthropicDecoder / GeminiChatDecoder.
PROMPT_TEMPLATE = "Please complete the following code snippet.\n```\n{prompt}\n```"
# Added: where the answer goes. The parity fork's agent backend adds the same line.
ANSWER_LINE = "\n\nSave the completed code in the file `solution.py` in the current directory.\n"


def render_instruction(prompt: str) -> str:
    return PROMPT_TEMPLATE.format(prompt=prompt.strip()) + ANSWER_LINE


@dataclass(frozen=True)
class Item:
    benchmark: str  # short name, e.g. "difficult"
    dataset: str  # release name, e.g. "EvoEval_difficult"
    record: dict  # the release record, unchanged
    raw_line: str  # the release line, unchanged

    @property
    def task_id(self) -> str:
        return self.record["task_id"]

    @property
    def number(self) -> int:
        return int(self.task_id.split("/")[1])

    @property
    def local_id(self) -> str:
        return f"{ADAPTER_NAME}-{self.benchmark}-{self.number}"

    @property
    def reference(self) -> str:
        """prompt + "\\n" + canonical_solution, as in evaluate.get_groundtruth."""
        solution = self.record["canonical_solution"]
        fix = REFERENCE_FIXES.get((self.dataset, self.task_id))
        if fix is not None:
            old, new = fix
            assert solution.count(old) == 1, (self.dataset, self.task_id)
            solution = solution.replace(old, new)
        return self.record["prompt"] + "\n" + solution


def load_release(dataset: str, md5: str, data_dir: Path | None) -> bytes:
    """The release file (.jsonl.gz), from data_dir if given, else downloaded."""
    if data_dir is not None:
        path = data_dir / f"{dataset}.jsonl.gz"
        try:
            blob = path.read_bytes()
        except OSError as exc:
            raise RuntimeError(f"Cannot read the release file {path}: {exc}") from exc
    else:
        url = RELEASE_URL.format(name=dataset)
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                blob = r.read()
        except OSError as exc:
            raise RuntimeError(f"Cannot download {url}: {exc}") from exc
    digest = hashlib.md5(blob).hexdigest()
    if digest != md5:
        raise ValueError(f"{dataset}: md5 {digest} does not match the release ({md5})")
    return blob


class EvoevalAutoadapterAdapter:
    def __init__(
        self,
        output_dir: Path,
        limit: int | None = None,
        overwrite: bool = False,
        task_ids: list[str] | None = None,
        benchmarks: list[str] | None = None,
        data_dir: Path | None = None,
        **kwargs,
    ):
        if limit is not None and limit < 0:
            raise ValueError(f"--limit must be 0 or more, not {limit}")
        self.output_dir = Path(output_dir)
        self.limit = limit
        self.overwrite = overwrite
        self.task_ids = set(task_ids) if task_ids else None
        self.benchmarks = benchmarks or list(BENCHMARKS)
        self.data_dir = Path(data_dir) if data_dir else None
        unknown = [b for b in self.benchmarks if b not in BENCHMARKS]
        if unknown:
            raise ValueError(f"Unknown benchmark(s) {unknown}; choose from {list(BENCHMARKS)}")

    def load_items(self) -> list[Item]:
        items: list[Item] = []
        for benchmark in self.benchmarks:
            dataset, md5 = BENCHMARKS[benchmark]
            text = gzip.decompress(load_release(dataset, md5, self.data_dir)).decode("utf-8")
            for number, line in enumerate(text.splitlines(), 1):
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"{dataset}: line {number} is not JSON: {exc}") from exc
                if record["task_id"] in EXCLUDED.get(dataset, set()):
                    continue
                items.append(Item(benchmark, dataset, record, line))
        items.sort(key=lambda it: (list(BENCHMARKS).index(it.benchmark), it.number))
        return items

    def selected(self, items: list[Item]) -> list[Item]:
        if self.task_ids is not None:
            known = {it.local_id for it in items} | {f"{it.benchmark}-{it.number}" for it in items}
            missing = self.task_ids - known
            if missing:
                raise ValueError(f"Unknown task id(s): {sorted(missing)}")
            items = [
                it
                for it in items
                if it.local_id in self.task_ids or f"{it.benchmark}-{it.number}" in self.task_ids
            ]
        if self.limit is not None:
            items = items[: self.limit]
        return items

    def run(self) -> None:
        items = self.selected(self.load_items())
        self.output_dir.mkdir(parents=True, exist_ok=True)
        written = 0
        for item in items:
            task_dir = self.output_dir / item.local_id
            if task_dir.exists() and not self.overwrite:
                continue
            # Write into a staging folder first, so an interrupted run leaves no
            # half-written task that a later run would skip.
            staging = self.output_dir / f".{item.local_id}.tmp"
            if staging.exists():
                shutil.rmtree(staging)
            self.write_task(item, staging)
            if task_dir.exists():
                shutil.rmtree(task_dir)
            staging.rename(task_dir)
            written += 1
        print(f"Wrote {written} of {len(items)} tasks to {self.output_dir}")

    def write_task(self, item: Item, task_dir: Path) -> None:
        shutil.copytree(TEMPLATE_DIR, task_dir, ignore=shutil.ignore_patterns("__pycache__"))

        toml = (task_dir / "task.toml").read_text()
        toml = (
            toml.replace("{task_name}", f"{TASK_ORG}/{item.local_id}")
            .replace("{benchmark}", item.dataset)
            .replace("{original_task_id}", item.task_id)
        )
        (task_dir / "task.toml").write_text(toml)

        (task_dir / "instruction.md").write_text(render_instruction(item.record["prompt"]))

        (task_dir / "solution" / "reference.py").write_text(item.reference)

        tests = task_dir / "tests"
        (tests / "data").mkdir()
        # The release record, unchanged; the vendored evaluator applies the fixes.
        (tests / "data" / f"{item.dataset}.jsonl").write_text(item.raw_line + "\n")
        (tests / "config.json").write_text(
            json.dumps({"dataset": item.dataset, "task_id": item.task_id}, indent=2) + "\n"
        )
