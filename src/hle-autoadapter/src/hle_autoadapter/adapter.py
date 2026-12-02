"""Generate Harbor tasks from Humanity's Last Exam (HLE).

One task per row of the `test` split of the Hugging Face dataset `cais/hle`
(gated: accept its terms on Hugging Face and set HF_TOKEN). The instruction is
the prompt of the original runner (centerforaisafety/hle,
hle_eval/run_model_predictions.py): its system prompt, then the question text.
An image question gets its image as a file in the sandbox, and every
instruction names the answer file that the verifier reads.
"""

from __future__ import annotations

import base64
import json
import random
import re
import shutil
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

DATASET_REPO = "cais/hle"
DATA_REVISION = "5a81a4c7271a2a2a312b9a690f0c2fde837e4c29"
DATA_FILE = "data/test-00000-of-00001.parquet"

ADAPTER_NAME = "hle-autoadapter"
TASK_ORG = "cais"

# Verbatim from centerforaisafety/hle hle_eval/run_model_predictions.py (line 11).
SYSTEM_PROMPT = (
    "Your response should be in the following format:\n"
    "Explanation: {your explanation for your answer choice}\n"
    "Answer: {your chosen answer}\n"
    "Confidence: {your confidence score between 0% and 100% for your answer}"
)

IMAGE_EXTENSIONS = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
    "image/gif": "gif",
}

PARITY_SIZE = 156
PARITY_SEED = 20261202

COLUMNS = [
    "id",
    "question",
    "image",
    "answer",
    "answer_type",
    "raw_subject",
    "category",
    "canary",
]

HLE_ID_RE = re.compile(r"[0-9a-fA-F]{24}")

TEMPLATE_DIR = Path(__file__).parent / "task-template"
PARITY_IDS_FILE = Path(__file__).parent / "parity_ids.txt"


@dataclass(frozen=True)
class HleItem:
    id: str
    question: str
    image: str  # data URI, "" for text-only questions
    answer: str
    answer_type: str
    raw_subject: str
    category: str
    canary: str

    @property
    def has_image(self) -> bool:
        return bool(self.image)


def task_dir_name(hle_id: str) -> str:
    return f"{ADAPTER_NAME}-{hle_id.lower()}"


def task_name(hle_id: str) -> str:
    return f"{TASK_ORG}/{task_dir_name(hle_id)}"


def load_items(data_file: Path | None = None) -> list[HleItem]:
    """Rows of cais/hle (split test) in dataset order."""
    import pyarrow.parquet as pq

    if data_file is None:
        from huggingface_hub import hf_hub_download

        data_file = Path(
            hf_hub_download(
                DATASET_REPO,
                DATA_FILE,
                repo_type="dataset",
                revision=DATA_REVISION,
            )
        )
    table = pq.read_table(data_file, columns=COLUMNS)
    items = [HleItem(**{c: (row[c] or "") for c in COLUMNS}) for row in table.to_pylist()]
    # HLE IDs are 24 hex characters; they become folder and task names.
    bad = [it.id for it in items if not HLE_ID_RE.fullmatch(it.id)]
    if bad:
        raise ValueError(f"Unexpected HLE IDs (not 24 hex characters): {bad[:5]}")
    if len({it.id.lower() for it in items}) != len(items):
        raise ValueError("Duplicate HLE IDs in the data file")
    return items


def decode_image(data_uri: str) -> tuple[str, bytes]:
    """Return (file extension, bytes) of a base64 data URI."""
    header, payload = data_uri.split(",", 1)
    mime = header.split(":", 1)[1].split(";", 1)[0]
    if ";base64" not in header:
        raise ValueError(f"Unsupported image encoding: {header[:40]}")
    return IMAGE_EXTENSIONS[mime], base64.b64decode(payload)


def image_file_name(item: HleItem) -> str | None:
    if not item.has_image:
        return None
    ext, _ = decode_image(item.image)
    return f"image.{ext}"


def render_instruction(item: HleItem) -> str:
    """The original prompt (system prompt, then question) plus the sandbox lines."""
    template = (TEMPLATE_DIR / "instruction.md").read_text()
    image_name = image_file_name(item)
    image_line = (
        f"\n\nThe image for this question is the file /app/{image_name}."
        if image_name
        else ""
    )
    return (
        template.replace("__SYSTEM_PROMPT__", SYSTEM_PROMPT)
        .replace("__IMAGE_LINE__", image_line)
        .replace("__QUESTION__", item.question)
    )


def reference_response(item: HleItem) -> str:
    """The reference answer in the format that the system prompt asks for."""
    return (
        "Explanation: This is the reference answer of the benchmark.\n"
        f"Answer: {item.answer}\n"
        "Confidence: 100%\n"
    )


def _toml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)[1:-1]


def _keyword(value: str) -> str:
    out = "".join(ch.lower() if ch.isalnum() else "-" for ch in value)
    while "--" in out:
        out = out.replace("--", "-")
    return out.strip("-")


def select_parity_ids(
    items: list[HleItem],
    size: int = PARITY_SIZE,
    seed: int = PARITY_SEED,
    exclude: set[str] | None = None,
) -> list[str]:
    """Stratified sample: category x (image or text), proportional, at least one each.

    Strata are filled by largest remainder; inside a stratum the IDs are sorted
    and sampled with a fixed seed. Returns IDs in dataset order.
    """
    exclude = exclude or set()
    pool = [it for it in items if it.id not in exclude]
    strata: dict[tuple[str, bool], list[str]] = defaultdict(list)
    for it in pool:
        strata[(it.category, it.has_image)].append(it.id)
    keys = sorted(strata)
    total = len(pool)
    quotas = {k: size * len(strata[k]) / total for k in keys}
    alloc = {k: max(1, int(quotas[k])) for k in keys}
    remaining = size - sum(alloc.values())
    for k in sorted(keys, key=lambda k: (-(quotas[k] - int(quotas[k])), k)):
        if remaining <= 0:
            break
        if alloc[k] < len(strata[k]):
            alloc[k] += 1
            remaining -= 1
    rng = random.Random(seed)
    chosen: set[str] = set()
    for k in keys:
        chosen.update(rng.sample(sorted(strata[k]), min(alloc[k], len(strata[k]))))
    return [it.id for it in items if it.id in chosen]


def read_parity_ids() -> list[str]:
    return [
        line.strip()
        for line in PARITY_IDS_FILE.read_text().splitlines()
        if line.strip() and not line.startswith("#")
    ]


class HleAutoadapterAdapter:
    """Writes one Harbor task per HLE question into output_dir."""

    def __init__(
        self,
        output_dir: Path,
        limit: int | None = None,
        overwrite: bool = False,
        task_ids: list[str] | None = None,
        split: str = "full",
        data_file: Path | None = None,
        **kwargs,
    ):
        self.output_dir = Path(output_dir)
        self.limit = limit
        self.overwrite = overwrite
        self.task_ids = task_ids
        self.split = split
        self.data_file = data_file

    def _selected(self, items: list[HleItem]) -> list[HleItem]:
        if self.split == "parity":
            wanted = set(read_parity_ids())
            items = [it for it in items if it.id in wanted]
        elif self.split == "text-only":
            items = [it for it in items if not it.has_image]
        elif self.split != "full":
            raise ValueError(f"Unknown split: {self.split}")
        if self.task_ids:
            wanted = {t.strip().lower() for t in self.task_ids}
            found = set()
            selected = []
            for it in items:
                keys = {it.id.lower(), task_dir_name(it.id), task_name(it.id)}
                if keys & wanted:
                    selected.append(it)
                    found |= keys & wanted
            missing = sorted(wanted - found)
            if missing:
                raise ValueError(f"Unknown task IDs for split {self.split!r}: {', '.join(missing)}")
            items = selected
        if self.limit is not None:
            items = items[: self.limit]
        return items

    def run(self) -> None:
        if self.limit is not None and self.limit < 0:
            raise ValueError("--limit must be 0 or more")
        try:
            all_items = load_items(self.data_file)
        except Exception as e:
            raise RuntimeError(
                f"Could not load {DATASET_REPO} at {DATA_REVISION} ({e}). The dataset is "
                "gated: accept its terms on Hugging Face and set HF_TOKEN, or pass --data-file"
            ) from e
        items = self._selected(all_items)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        written = skipped = 0
        for item in items:
            if self.generate_task(item):
                written += 1
            else:
                skipped += 1
        print(
            f"Wrote {written} tasks to {self.output_dir}"
            + (f" ({skipped} existing tasks kept; use --overwrite)" if skipped else "")
        )

    def generate_task(self, item: HleItem) -> bool:
        """Write one task; it appears under output_dir only when it is complete."""
        final_dir = self.output_dir / task_dir_name(item.id)
        if final_dir.exists() and not self.overwrite:
            return False
        tmp_root = Path(tempfile.mkdtemp(prefix=".tmp-", dir=self.output_dir))
        try:
            task_dir = tmp_root / final_dir.name
            self._write_task(item, task_dir)
            if final_dir.exists():
                shutil.rmtree(final_dir)
            task_dir.rename(final_dir)
        finally:
            shutil.rmtree(tmp_root, ignore_errors=True)
        return True

    def _write_task(self, item: HleItem, task_dir: Path) -> None:
        (task_dir / "environment").mkdir(parents=True)
        (task_dir / "solution").mkdir()
        (task_dir / "tests").mkdir()

        # instruction.md
        (task_dir / "instruction.md").write_text(render_instruction(item), encoding="utf-8")

        # environment/: Dockerfile and, for an image question, the image file
        dockerfile = (TEMPLATE_DIR / "environment" / "Dockerfile").read_text()
        image_name = image_file_name(item)
        if image_name:
            _, data = decode_image(item.image)
            (task_dir / "environment" / image_name).write_bytes(data)
            image_copy = (
                "# The image of the question (the original sends it inline with the question)\n"
                f"COPY {image_name} /app/{image_name}\n"
            )
        else:
            image_copy = ""
        dockerfile = dockerfile.replace("__IMAGE_COPY__\n", image_copy)
        (task_dir / "environment" / "Dockerfile").write_text(dockerfile)

        # task.toml
        toml = (TEMPLATE_DIR / "task.toml").read_text()
        replacements = {
            "__TASK_NAME__": task_name(item.id),
            "__CATEGORY_KEYWORD__": _keyword(item.category),
            "__CATEGORY__": _toml_string(item.category),
            "__RAW_SUBJECT__": _toml_string(item.raw_subject),
            "__ANSWER_TYPE__": _toml_string(item.answer_type),
            "__MODALITY__": "image" if item.has_image else "text-only",
            "__HAS_IMAGE__": "true" if item.has_image else "false",
            "__HLE_ID__": item.id,
            "__DATA_REVISION__": DATA_REVISION,
        }
        for key, value in replacements.items():
            toml = toml.replace(key, value)
        (task_dir / "task.toml").write_text(toml, encoding="utf-8")

        # solution/: the oracle writes the reference answer as a reply
        shutil.copy2(TEMPLATE_DIR / "solution" / "solve.sh", task_dir / "solution" / "solve.sh")
        (task_dir / "solution" / "response.txt").write_text(
            reference_response(item), encoding="utf-8"
        )

        # tests/: judge, its pinned requirements, and the hidden item
        for name in ("test.sh", "judge.py", "requirements-judge.txt"):
            shutil.copy2(TEMPLATE_DIR / "tests" / name, task_dir / "tests" / name)
        item_record = {
            "id": item.id,
            "question": item.question,
            "answer": item.answer,
            "answer_type": item.answer_type,
            "category": item.category,
            "raw_subject": item.raw_subject,
            "has_image": item.has_image,
            "canary": item.canary,
        }
        (task_dir / "tests" / "item.json").write_text(
            json.dumps(item_record, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        for script in (task_dir / "solution" / "solve.sh", task_dir / "tests" / "test.sh"):
            script.chmod(0o755)
