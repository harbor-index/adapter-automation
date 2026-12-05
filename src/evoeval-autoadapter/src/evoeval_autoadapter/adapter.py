"""Generate Harbor tasks from the EvoEval Difficult subset.

Source: https://github.com/evo-eval/evoeval (code pinned at d5ca310, identical to
PyPI ``evoeval==0.1.0``) and the data release
https://github.com/evo-eval/evoeval_release (tag v0.1.0, the ``EVOEVAL_VERSION``
that ``evoeval/data.py`` downloads).

Each item of ``EvoEval_difficult`` becomes one task:

* ``instruction.md`` is the user message of the original runner for API chat
  models (``OpenAIChatDecoder.generation_template`` in ``codegen/model.py``),
  word for word, plus one line that says where the answer file goes.
* ``tests/`` holds the item (as a one-line dataset file) and a small shim that
  runs the original ``evoeval.evaluate`` CLI on the answer file, in a separate
  verifier container.
* ``solution/solve.sh`` writes ``prompt + "\\n" + canonical_solution``, which is
  exactly the program the original evaluator runs to compute expected outputs.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import shutil
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

DATASET = "EvoEval_difficult"
DATA_VERSION = "v0.1.0"
DATA_URL = (
    "https://github.com/evo-eval/evoeval_release/releases/download/"
    f"{DATA_VERSION}/{DATASET}.jsonl.gz"
)
DATA_SHA256 = "033140ccc0284c62805269087bacf27427e0c3d78a6582cd0dd1f4ae3fad7d46"

ADAPTER_NAME = "evoeval-autoadapter"
TASK_ORG = "evo-eval"
SUBSET = "difficult"

# codegen/model.py:816-818 (OpenAIChatDecoder; the same template is used for the
# Anthropic, Gemini and PaLM decoders). The original formats it with
# ``prompt.strip()`` (codegen/model.py:835).
GENERATION_TEMPLATE = "Please complete the following code snippet.\n```\n{prompt}\n```"
ANSWER_PATH = "/workspace/solution.py"
ANSWER_LINE = f"Write your completed code to `{ANSWER_PATH}`."

# Items whose reference is wrong according to the authors (issue
# evo-eval/evoeval#2) and for which no source gives a correct reference.
EXCLUDED_ITEMS: dict[str, str] = {
    "EvoEval/32": (
        "reference bisection returns None for 3 of 23 inputs whose endpoints have "
        "opposite signs, where the docstring asks for a zero point; the special "
        "oracle then requires None (authors: 'a problem with our gt method')"
    ),
    "EvoEval/73": (
        "reference returns 5 changes for [1,2,3,5,4,7,9,6], k=14, but 4 suffice "
        "([1,9,7,4,4,7,9,1]); authors: 'this is a problem with our gt solution'"
    ),
}

# Straightforward fix confirmed by the authors in issue evo-eval/evoeval#2
# ("Agreed that we should count all whitespace here"): ignore_whitespace
# removes every whitespace character, not only ' '.
REFERENCE_FIXES: dict[str, tuple[str, str]] = {
    "EvoEval/23": (
        "string = string.replace(' ', '')",
        "string = ''.join(ch for ch in string if not ch.isspace())",
    ),
}

TEMPLATE_DIR = Path(__file__).parent / "task-template"


def load_items() -> list[dict]:
    """Download the pinned data release and return its items in file order."""
    try:
        with urllib.request.urlopen(DATA_URL, timeout=120) as resp:
            raw = resp.read()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"Could not download {DATA_URL}: {exc}") from exc
    digest = hashlib.sha256(raw).hexdigest()
    if digest != DATA_SHA256:
        raise RuntimeError(
            f"Checksum mismatch for {DATA_URL}: expected {DATA_SHA256}, got {digest}"
        )
    try:
        with gzip.open(io.BytesIO(raw), "rt", encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Could not read {DATA_URL}: {exc}") from exc


def apply_reference_fixes(item: dict) -> dict:
    fix = REFERENCE_FIXES.get(item["task_id"])
    if fix is None:
        return item
    old, new = fix
    if item["canonical_solution"].count(old) != 1:
        raise RuntimeError(f"Reference fix for {item['task_id']} does not apply")
    item = dict(item)
    item["canonical_solution"] = item["canonical_solution"].replace(old, new)
    return item


def item_number(task_id: str) -> int:
    return int(task_id.split("/")[1])


def local_task_name(task_id: str) -> str:
    """Stable, registry-safe task name: evoeval-autoadapter__difficult-<n>."""
    return f"{ADAPTER_NAME}__{SUBSET}-{item_number(task_id)}"


def render_instruction(item: dict) -> str:
    message = GENERATION_TEMPLATE.format(prompt=item["prompt"].strip())
    return f"{message}\n\n{ANSWER_LINE}\n"


def _heredoc_marker(text: str) -> str:
    marker = "EVOEVAL_REFERENCE_EOF"
    while marker in text:
        marker += "_X"
    return marker


class EvoevalAutoadapterAdapter:
    def __init__(
        self,
        output_dir: Path,
        limit: int | None = None,
        overwrite: bool = False,
        task_ids: list[str] | None = None,
        **kwargs,
    ):
        self.output_dir = Path(output_dir)
        self.limit = limit
        self.overwrite = overwrite
        self.task_ids = task_ids

    # -- selection -----------------------------------------------------------
    @staticmethod
    def _aliases(item: dict) -> set[str]:
        tid = item["task_id"]
        return {
            tid,
            str(item_number(tid)),
            local_task_name(tid),
            f"{TASK_ORG}/{local_task_name(tid)}",
            f"{SUBSET}-{item_number(tid)}",
        }

    def _wanted(self, item: dict) -> bool:
        if not self.task_ids:
            return True
        aliases = self._aliases(item)
        return any(t in aliases for t in self.task_ids)

    def select_items(self) -> list[dict]:
        if self.limit is not None and self.limit < 0:
            raise ValueError(f"--limit must be >= 0, got {self.limit}")
        items = sorted(load_items(), key=lambda it: item_number(it["task_id"]))
        if self.task_ids:
            known = {}
            for it in items:
                for alias in self._aliases(it):
                    known[alias] = it["task_id"]
            unknown = [t for t in self.task_ids if t not in known]
            excluded = sorted({known[t] for t in self.task_ids if known.get(t) in EXCLUDED_ITEMS})
            if unknown:
                raise ValueError(f"Unknown task IDs: {unknown}")
            if excluded:
                print(f"Note: excluded items are not generated: {excluded}")
        selected = [
            apply_reference_fixes(it)
            for it in items
            if it["task_id"] not in EXCLUDED_ITEMS and self._wanted(it)
        ]
        if self.limit is not None:
            selected = selected[: self.limit]
        return selected

    # -- generation ------------------------------------------------------------
    def run(self) -> None:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        items = self.select_items()
        written = 0
        for item in items:
            if self.generate_task(item):
                written += 1
        print(
            f"Generated {written} task(s) ({len(items)} selected; "
            f"{len(EXCLUDED_ITEMS)} item(s) excluded from {DATASET}) in {self.output_dir}"
        )

    def generate_task(self, item: dict) -> bool:
        name = local_task_name(item["task_id"])
        final_dir = self.output_dir / name
        if final_dir.exists() and not self.overwrite:
            print(f"Skipping {name}: exists (use --overwrite)")
            return False
        # Build in a temporary directory next to the output and move it into place only
        # when complete, so an interrupted run never leaves a partial task behind.
        staging = Path(tempfile.mkdtemp(prefix=f".{name}.", dir=self.output_dir))
        try:
            self._write_task(item, staging / name)
            if final_dir.exists():
                shutil.rmtree(final_dir)
            (staging / name).rename(final_dir)
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        return True

    def _write_task(self, item: dict, task_dir: Path) -> None:
        name = task_dir.name
        shutil.copytree(TEMPLATE_DIR, task_dir)

        # task.toml
        toml_path = task_dir / "task.toml"
        toml_text = toml_path.read_text()
        toml_text = (
            toml_text.replace("{task_name}", f"{TASK_ORG}/{name}")
            .replace("{source_task_id}", item["task_id"])
            .replace("{parent_task_id}", item.get("parent", ""))
            .replace("{entry_point}", item["entry_point"])
        )
        toml_path.write_text(toml_text)

        # instruction.md (rendered prompt of the original runner + answer line)
        (task_dir / "instruction.md").write_text(render_instruction(item))

        # solution/solve.sh: prompt + "\n" + canonical_solution, the program the
        # original evaluator uses for the expected outputs (evaluate.py:53-54).
        reference = item["prompt"] + "\n" + item["canonical_solution"]
        marker = _heredoc_marker(reference)
        solve_path = task_dir / "solution" / "solve.sh"
        solve_text = solve_path.read_text()
        solve_text = solve_text.replace("{answer_path}", ANSWER_PATH)
        solve_text = solve_text.replace(
            "{reference_heredoc}",
            f"cat > {ANSWER_PATH} <<'{marker}'\n{reference}\n{marker}",
        )
        solve_path.write_text(solve_text)
        solve_path.chmod(0o755)

        # tests/: one-item dataset file read by the original evaluator through
        # EVOEVAL_OVERRIDE_PATH, plus the scoring config.
        data_dir = task_dir / "tests" / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        with open(data_dir / f"{DATASET}.jsonl", "w", encoding="utf-8") as f:
            f.write(json.dumps(item) + "\n")
        (task_dir / "tests" / "config.json").write_text(
            json.dumps(
                {
                    "dataset": DATASET,
                    "task_id": item["task_id"],
                    "entry_point": item["entry_point"],
                    "answer_path": ANSWER_PATH,
                },
                indent=2,
            )
            + "\n"
        )
        (task_dir / "tests" / "test.sh").chmod(0o755)
        for required in ("task.toml", "instruction.md", "environment/Dockerfile",
                         "solution/solve.sh", "tests/test.sh", "tests/score.py",
                         "tests/config.json", f"tests/data/{DATASET}.jsonl"):
            if not (task_dir / required).is_file():
                raise RuntimeError(f"{task_dir.name}: missing {required}")
