"""Generate Harbor tasks from Humanity's Last Exam (cais/hle, split "test").

One task per question. The instruction is the prompt of the original runner
(centerforaisafety/hle hle_eval/run_model_predictions.py): its system prompt,
then the question text. The image of a multi-modal question becomes a file in
the sandbox. The agent writes its response to /app/response.txt, and the
verifier scores that file with the original o3-mini-style judge prompt
(tests/judge.py).
"""

from __future__ import annotations

import base64
import json
import random
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

# Source revisions (see README, "Notes & Caveats").
HF_DATASET = "cais/hle"
HF_REVISION = "5a81a4c7271a2a2a312b9a690f0c2fde837e4c29"
HF_PARQUET = "data/test-00000-of-00001.parquet"

ADAPTER_NAME = "hle-autoadapter"
TASK_PREFIX = f"{ADAPTER_NAME}__"
DEFAULT_JUDGE_MODEL = "gpt-6-luna"
DEFAULT_AGENT_TIMEOUT_SEC = 7200

# Verbatim from hle_eval/run_model_predictions.py (SYSTEM_PROMPT).
SYSTEM_PROMPT = (
    "Your response should be in the following format:\n"
    "Explanation: {your explanation for your answer choice}\n"
    "Answer: {your chosen answer}\n"
    "Confidence: {your confidence score between 0% and 100% for your answer}"
)

RESPONSE_PATH = "/app/response.txt"
IMAGE_DIR = "/app"
MIME_EXT = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/webp": "webp",
    "image/gif": "gif",
}

# Questions left out of the dataset (README, Notes & Caveats). The parity set is
# drawn from all 2,500 rows of the data and holds none of them.
EXCLUDED = {
    # Glyoxal Hueckel energies: the reference's fourth energy "α-(sqrt41*β)" lacks
    # the "/5" of its pair "α+(sqrt41*β)/5" (the determinant gives α ± √41·β/5).
    # The judge's verdict on the reference itself changes between runs.
    "6725562814a5e4119e612733": "reference not a correct answer (fourth energy lacks /5)",
}

# Parity task set: stratified sample (see README).
PARITY_SEED = 20261202
PARITY_SIZE = 249

TEMPLATE_DIR = Path(__file__).parent / "task-template"


# HLE ids are hex strings; anything else is refused before it becomes a path.
ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


@dataclass
class Item:
    row: int  # position in the original test split (the original's order)
    id: str
    question: str
    image: str
    answer: str
    answer_type: str
    raw_subject: str
    category: str
    canary: str

    @property
    def has_image(self) -> bool:
        return bool(self.image)

    @property
    def task_dir_name(self) -> str:
        return f"{TASK_PREFIX}{self.id}"


def load_items(parquet_path: Path | None = None) -> list[Item]:
    """Read the test split in its original row order."""
    import pyarrow.parquet as pq

    if parquet_path is None:
        from huggingface_hub import hf_hub_download

        try:
            parquet_path = Path(
                hf_hub_download(
                    repo_id=HF_DATASET,
                    repo_type="dataset",
                    filename=HF_PARQUET,
                    revision=HF_REVISION,
                )
            )
        except Exception as exc:  # gated dataset, network, revision
            raise SystemExit(
                f"Could not download {HF_DATASET}@{HF_REVISION[:7]} {HF_PARQUET}: {exc}\n"
                "The dataset is gated: set HF_TOKEN for an account with access, "
                "or pass a local copy with --parquet."
            ) from exc
    columns = [
        "id",
        "question",
        "image",
        "answer",
        "answer_type",
        "raw_subject",
        "category",
        "canary",
    ]
    try:
        table = pq.read_table(parquet_path, columns=columns).to_pylist()
    except (OSError, ValueError) as exc:
        raise SystemExit(f"Could not read {parquet_path}: {exc}") from exc
    items = [
        Item(row=i, **{k: (row[k] or "") for k in columns}) for i, row in enumerate(table)
    ]
    bad = [it.id for it in items if not ID_PATTERN.match(it.id)]
    if bad:
        raise SystemExit(f"unexpected question ids (not usable as task names): {bad[:5]}")
    if len({it.id for it in items}) != len(items):
        raise SystemExit("duplicate question ids in the data")
    return items


def parity_ids(items: list[Item], size: int, seed: int = PARITY_SEED) -> list[str]:
    """Stratified sample by (category, answer_type, has_image).

    Each stratum gets a share proportional to its size (largest remainders),
    and at least one task. Items are ordered by id inside a stratum before the
    seeded draw, so the result does not depend on the row order of the file.
    """
    strata: dict[tuple[str, str, bool], list[Item]] = {}
    for it in items:
        strata.setdefault((it.category, it.answer_type, it.has_image), []).append(it)
    keys = sorted(strata)
    n_total = len(items)
    if not len(keys) <= size <= n_total:
        raise SystemExit(
            f"parity size {size} must be between the number of strata ({len(keys)}) "
            f"and the number of items ({n_total})"
        )
    quotas = {k: max(1, int(size * len(strata[k]) / n_total)) for k in keys}
    remainders = sorted(
        keys,
        key=lambda k: (-(size * len(strata[k]) / n_total - int(size * len(strata[k]) / n_total)), k),
    )
    i = 0
    while sum(quotas.values()) < size:
        k = remainders[i % len(remainders)]
        if quotas[k] < len(strata[k]):
            quotas[k] += 1
        i += 1
    if sum(quotas.values()) != size:  # minimum of one per stratum overshot the size
        raise SystemExit(f"cannot draw exactly {size} tasks with one per stratum")
    rng = random.Random(seed)
    chosen: list[str] = []
    for k in keys:
        pool = sorted(it.id for it in strata[k])
        chosen.extend(rng.sample(pool, quotas[k]))
    return sorted(chosen)


def _toml_str(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)[1:-1]


def _decode_image(data_url: str) -> tuple[str, bytes]:
    m = re.match(r"^data:([^;,]+);base64,(.*)$", data_url, re.S)
    if not m:
        raise ValueError(f"unexpected image field: {data_url[:40]!r}")
    mime = m.group(1).lower()
    ext = MIME_EXT.get(mime)
    if ext is None:
        raise ValueError(f"unsupported image type {mime}")
    return ext, base64.b64decode(m.group(2))


def render_instruction(item: Item, image_name: str | None) -> str:
    notes = []
    if image_name:
        notes.append(f"The image for this question is in the file `{IMAGE_DIR}/{image_name}`.")
    notes.append(f"Write your response to the file `{RESPONSE_PATH}`.")
    text = (TEMPLATE_DIR / "instruction.md").read_text()
    return (
        text.replace("@@SYSTEM_PROMPT@@", SYSTEM_PROMPT)
        .replace("@@SANDBOX_NOTES@@", "\n\n".join(notes))
        .replace("@@QUESTION@@", item.question)
    )


def oracle_response(item: Item) -> str:
    return (
        "Explanation: This is the reference answer of the original dataset.\n"
        f"Answer: {item.answer}\n"
        "Confidence: 100%\n"
    )


class HleAutoadapterAdapter:
    def __init__(
        self,
        output_dir: Path,
        limit: int | None = None,
        overwrite: bool = False,
        task_ids: list[str] | None = None,
        split: str = "full",
        judge_model: str = DEFAULT_JUDGE_MODEL,
        agent_timeout_sec: int = DEFAULT_AGENT_TIMEOUT_SEC,
        parquet_path: Path | None = None,
        **kwargs,
    ):
        self.output_dir = Path(output_dir)
        self.limit = limit
        self.overwrite = overwrite
        self.task_ids = task_ids
        self.split = split
        self.judge_model = judge_model
        self.agent_timeout_sec = agent_timeout_sec
        self.parquet_path = parquet_path

    # -- selection -----------------------------------------------------------
    def select(self, items: list[Item]) -> list[Item]:
        if self.split == "full":
            selected = items
        elif self.split == "text-only":
            selected = [it for it in items if not it.has_image]
        elif self.split == "parity":
            keep = set(parity_ids(items, PARITY_SIZE))
            selected = [it for it in items if it.id in keep]
        else:
            raise SystemExit(f"unknown split {self.split!r}")
        selected = [it for it in selected if it.id not in EXCLUDED]
        if self.task_ids:
            wanted = {t.removeprefix(TASK_PREFIX) for t in self.task_ids}
            excluded = sorted(wanted & EXCLUDED.keys())
            if excluded:
                raise SystemExit(f"excluded questions (see README): {excluded}")
            selected = [it for it in selected if it.id in wanted]
            missing = wanted - {it.id for it in selected}
            if missing:
                raise SystemExit(f"unknown task ids for split {self.split}: {sorted(missing)}")
        if self.limit is not None:
            selected = selected[: self.limit]
        return selected

    # -- generation ----------------------------------------------------------
    def run(self) -> None:
        items = self.select(load_items(self.parquet_path))
        self.output_dir.mkdir(parents=True, exist_ok=True)
        # The folder must end up holding exactly the selected tasks: task folders
        # of this adapter that are not in the selection (another split, an
        # excluded question) would otherwise stay runnable.
        wanted = {it.task_dir_name for it in items}
        stale = sorted(
            d.name for d in self.output_dir.iterdir()
            if d.is_dir() and d.name.startswith(TASK_PREFIX) and d.name not in wanted
        )
        if stale and not (self.overwrite and not self.task_ids and self.limit is None):
            raise SystemExit(
                f"{self.output_dir} holds {len(stale)} task folders that are not in this "
                f"selection (for example {stale[0]}). Use a fresh --output-dir, or "
                "--overwrite (without --task-ids/--limit) to replace the folder's tasks."
            )
        for name in stale:
            shutil.rmtree(self.output_dir / name)
        written = skipped = 0
        for item in items:
            if self.write_task(item):
                written += 1
            else:
                skipped += 1
        print(
            f"split={self.split}: wrote {written} tasks, skipped {skipped} existing "
            f"(use --overwrite) -> {self.output_dir}"
        )

    def write_task(self, item: Item) -> bool:
        final_dir = self.output_dir / item.task_dir_name
        if final_dir.exists() and not self.overwrite:
            return False
        # Render into a temporary folder and move it into place only when it is
        # complete, so that a failure never leaves a partial task behind.
        task_dir = self.output_dir / f".partial-{item.task_dir_name}"
        if task_dir.exists():
            shutil.rmtree(task_dir)
        try:
            self._render(item, task_dir)
        except Exception:
            shutil.rmtree(task_dir, ignore_errors=True)
            raise
        if final_dir.exists():
            shutil.rmtree(final_dir)
        task_dir.rename(final_dir)
        return True

    def _render(self, item: Item, task_dir: Path) -> None:
        shutil.copytree(TEMPLATE_DIR, task_dir)
        (task_dir / "instruction.md").unlink()

        image_name = None
        if item.has_image:
            ext, data = _decode_image(item.image)
            image_name = f"image.{ext}"
            (task_dir / "environment" / image_name).write_bytes(data)
            dockerfile = task_dir / "environment" / "Dockerfile"
            dockerfile.write_text(
                dockerfile.read_text()
                + f"\n# The image of this question.\nCOPY {image_name} {IMAGE_DIR}/{image_name}\n"
            )

        (task_dir / "instruction.md").write_text(render_instruction(item, image_name))

        keywords = [item.category, item.answer_type, "multi-modal" if item.has_image else "text-only"]
        toml = (task_dir / "task.toml").read_text()
        for token, value in {
            "@@TASK_ID@@": item.id,
            "@@CATEGORY@@": _toml_str(item.category),
            "@@ANSWER_TYPE@@": item.answer_type,
            "@@RAW_SUBJECT@@": _toml_str(item.raw_subject),
            "@@HAS_IMAGE@@": "true" if item.has_image else "false",
            "@@KEYWORDS@@": ", ".join(f'"{_toml_str(k)}"' for k in keywords),
            "@@DATA_REVISION@@": HF_REVISION,
            "@@AGENT_TIMEOUT_SEC@@": f"{float(self.agent_timeout_sec)}",
            "@@JUDGE_MODEL@@": self.judge_model,
        }.items():
            toml = toml.replace(token, value)
        (task_dir / "task.toml").write_text(toml)

        (task_dir / "solution" / "response.txt").write_text(oracle_response(item))
        (task_dir / "tests" / "item.json").write_text(
            json.dumps(
                {
                    "id": item.id,
                    "row": item.row,
                    "question": item.question,
                    "answer": item.answer,
                    "answer_type": item.answer_type,
                    "category": item.category,
                    "canary": item.canary,
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n"
        )
