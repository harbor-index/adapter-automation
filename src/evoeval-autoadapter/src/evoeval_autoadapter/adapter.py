"""Generate Harbor tasks from EvoEval_difficult (EvoEval release v0.1.0).

One EvoEval item becomes one task. The agent gets the prompt that EvoEval's code
generation script sends to chat models (``codegen/model.py`` of the original) and saves
its completed code in ``/workspace/solution.py``. A separate verifier container, built
from the authors' scorer image, runs the original ``tool/sanitize.py --eof`` and
``evoeval.evaluate`` on that file. The reward is 1 if all base tests pass, else 0.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import re
import shutil
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

DATASET = "EvoEval_difficult"
RELEASE = "v0.1.0"
DATA_URL = (
    f"https://github.com/evo-eval/evoeval_release/releases/download/{RELEASE}/{DATASET}.jsonl.gz"
)
# md5 of the decompressed jsonl of the v0.1.0 release (100 items).
DATA_MD5 = "5888868439a2392c01bbcf078c7ee810"
DATA_SIZE = 100

# task-template/instruction.md is the template of codegen/model.py of the original
# (OpenAIChatDecoder.generation_template, also used by the Anthropic, Gemini and PaLM
# decoders): "Please complete the following code snippet.\n```\n{prompt}\n```", filled
# with prompt.strip(), plus one sentence that says where the answer goes.

ORG = "evo-eval"
ADAPTER_NAME = "evoeval-autoadapter"
TEMPLATE_DIR = Path(__file__).parent / "task-template"


def task_slug(task_id: str) -> str:
    """'EvoEval/12' -> 'difficult-12' (stable, registry-safe)."""
    number = task_id.split("/")[-1]
    if not number.isdigit():
        raise ValueError(f"Unexpected EvoEval task id: {task_id!r}")
    return f"difficult-{int(number)}"


def render_instruction(prompt: str) -> str:
    template = (TEMPLATE_DIR / "instruction.md").read_text()
    return template.replace("{prompt}", prompt.strip(), 1)


def load_items(data_file: Path | None = None) -> list[dict]:
    """Load EvoEval_difficult v0.1.0 (download, or a local .jsonl / .jsonl.gz copy)."""
    try:
        if data_file is None:
            with urllib.request.urlopen(DATA_URL, timeout=120) as response:
                raw = gzip.decompress(response.read())
        else:
            raw = data_file.read_bytes()
            if data_file.suffix == ".gz":
                raw = gzip.decompress(raw)
    except (urllib.error.URLError, OSError, EOFError, gzip.BadGzipFile) as e:
        source = DATA_URL if data_file is None else data_file
        raise SystemExit(f"Could not read {DATASET} from {source}: {e}") from e
    digest = hashlib.md5(raw).hexdigest()
    if digest != DATA_MD5:
        raise ValueError(
            f"{DATASET} data has md5 {digest}, expected {DATA_MD5} (release {RELEASE})."
        )
    items = [json.loads(line) for line in raw.decode("utf-8").splitlines() if line.strip()]
    if len(items) != DATA_SIZE:
        raise ValueError(f"Expected {DATA_SIZE} items, found {len(items)}.")
    return items


class EvoevalAutoadapterAdapter:
    def __init__(
        self,
        output_dir: Path,
        limit: int | None = None,
        overwrite: bool = False,
        task_ids: list[str] | None = None,
        data_file: Path | None = None,
        **kwargs,
    ):
        self.output_dir = Path(output_dir)
        self.limit = limit
        self.overwrite = overwrite
        self.task_ids = task_ids
        self.data_file = data_file

    def _selected(self, items: list[dict]) -> list[dict]:
        items = sorted(items, key=lambda it: int(it["task_id"].split("/")[-1]))
        if self.task_ids:
            known = {int(it["task_id"].split("/")[-1]) for it in items}
            wanted = set()
            for raw in self.task_ids:
                number = re.sub(r"^(EvoEval/|difficult-)", "", raw.strip())
                if not number.isdigit() or int(number) not in known:
                    raise SystemExit(
                        f"Unknown task id {raw!r}: use EvoEval/N or difficult-N, N in 0..{DATA_SIZE - 1}."
                    )
                wanted.add(int(number))
            items = [it for it in items if int(it["task_id"].split("/")[-1]) in wanted]
        if self.limit is not None:
            if self.limit < 0:
                raise SystemExit("--limit must be 0 or more.")
            items = items[: self.limit]
        return items

    def run(self) -> None:
        items = self._selected(load_items(self.data_file))
        self.output_dir.mkdir(parents=True, exist_ok=True)
        written = 0
        for item in items:
            task_dir = self.output_dir / task_slug(item["task_id"])
            if task_dir.exists() and not self.overwrite:
                continue
            # Write into a temporary folder first, so an interrupted run leaves no partial task.
            staging = Path(tempfile.mkdtemp(prefix=f".{task_dir.name}.", dir=self.output_dir))
            try:
                self._write_task(item, staging / "task")
                if task_dir.exists():
                    shutil.rmtree(task_dir)
                (staging / "task").rename(task_dir)
            finally:
                shutil.rmtree(staging, ignore_errors=True)
            written += 1
        print(f"Wrote {written} task(s) to {self.output_dir}")

    def _write_task(self, item: dict, task_dir: Path) -> None:
        slug = task_slug(item["task_id"])
        shutil.copytree(TEMPLATE_DIR, task_dir)

        task_toml = (TEMPLATE_DIR / "task.toml").read_text()
        task_toml = (
            task_toml.replace("{task_name}", f"{ORG}/{ADAPTER_NAME}__{slug}")
            .replace("{evoeval_task_id}", item["task_id"])
            .replace("{parent}", item["parent"])
            .replace("{entry_point}", item["entry_point"])
            .replace("{item_b64}", base64.b64encode(json.dumps(item).encode()).decode())
        )
        (task_dir / "task.toml").write_text(task_toml)

        (task_dir / "instruction.md").write_text(render_instruction(item["prompt"]))

        # The reference as evoeval/evaluate.py runs it: prompt + "\n" + canonical_solution.
        (task_dir / "solution" / "reference.py").write_text(
            item["prompt"] + "\n" + item["canonical_solution"]
        )

        for script in ("solution/solve.sh", "tests/test.sh"):
            (task_dir / script).chmod(0o755)
