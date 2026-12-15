"""Generate Harbor tasks from Humanity's Last Exam (HLE).

One HLE question becomes one Harbor task. The instruction is the prompt of the
original runner (hle_eval/run_model_predictions.py): its system prompt followed by
the question text, plus a line that says where the image is (if the question has
one) and a line that says where the response goes. The verifier runs the original
judge (hle_eval/run_judge_results.py) on that response.
"""

from __future__ import annotations

import base64
import json
import re
import shutil
import tempfile
from pathlib import Path

import pandas as pd

HF_DATASET = "cais/hle"
# Newest revision of the dataset. Its data file is the one of the 2025-05-20
# update ("Minor update - 17 questions"), which replaced 17 questions and
# corrected 3 of the 2025-04-04 release.
HF_REVISION = "5a81a4c7271a2a2a312b9a690f0c2fde837e4c29"
HF_DATA_FILE = "data/test-00000-of-00001.parquet"

# The original judge is o3-mini-2025-01-31; the tasks default to gpt-6-luna, the judge of the
# oracle and parity runs. Users can override the judge
# with the HLE_JUDGE_MODEL environment variable at run time.
DEFAULT_JUDGE_MODEL = "gpt-6-luna"
AGENT_TIMEOUT_SEC = 7200.0

# hle_eval/run_model_predictions.py (commit 22ed307), SYSTEM_PROMPT, verbatim.
SYSTEM_PROMPT = "Your response should be in the following format:\nExplanation: {your explanation for your answer choice}\nAnswer: {your chosen answer}\nConfidence: {your confidence score between 0% and 100% for your answer}"

# Questions whose reference answer is not a correct answer and that no source of the
# original lets us fix (see the README, Notes & Caveats). They are not generated.
EXCLUDED = {
    "6713a4c60223609143188d32": (
        "The reference answer is the placeholder 'Names for compounds A, B, and C'; the item's "
        "rationale says the author could not enter the product names."
    ),
    "6725562814a5e4119e612733": (
        "The reference lists the four Hückel energies as α+9β/5, α+β/5, α+(sqrt41*β)/5, "
        "α-(sqrt41*β); the last one lacks the /5 of its pair (the secular determinant gives "
        "α±(√41/5)β). The judge marks the unchanged reference as incorrect in 4 of 6 calls."
    ),
}

TEMPLATE_DIR = Path(__file__).parent / "task-template"
TASK_PREFIX = "hle-autoadapter__"
COLUMNS = ["id", "question", "image", "answer", "answer_type", "raw_subject", "category"]


def task_dir_name(item_id: str) -> str:
    return TASK_PREFIX + re.sub(r"[^a-z0-9]+", "-", item_id.lower()).strip("-")


def _tag(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def decode_image(data_uri: str) -> tuple[bytes, str]:
    """Decode the item's data URI. The extension follows the bytes: a few items
    label WebP or PNG bytes as image/jpeg."""
    header, _, payload = data_uri.partition(",")
    if ";base64" not in header:
        raise ValueError(f"unexpected image data URI header: {header[:40]}")
    data = base64.b64decode(payload)
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        ext = "png"
    elif data.startswith(b"\xff\xd8"):
        ext = "jpg"
    elif data[:6] in (b"GIF87a", b"GIF89a"):
        ext = "gif"
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        ext = "webp"
    else:
        raise ValueError("unknown image format")
    return data, ext


def render_instruction(question: str, image_name: str | None) -> str:
    template = (TEMPLATE_DIR / "instruction.md").read_text()
    image_note = f"\nThe image for this question is in the file `{image_name}` in your working directory.\n" if image_name else ""
    return (
        template.replace("{system_prompt}", SYSTEM_PROMPT)
        .replace("{image_note}", image_note)
        .replace("{question}", question)
    )


def reference_response(answer: str) -> str:
    return f"Explanation: This is the reference answer of the dataset.\nAnswer: {answer}\nConfidence: 100%\n"


def load_items(data_file: Path | None = None, revision: str = HF_REVISION) -> pd.DataFrame:
    if data_file is None:
        from huggingface_hub import hf_hub_download

        try:
            data_file = Path(
                hf_hub_download(HF_DATASET, HF_DATA_FILE, repo_type="dataset", revision=revision)
            )
        except Exception as exc:  # noqa: BLE001 - gated dataset: explain what is needed
            raise SystemExit(
                f"Cannot download {HF_DATASET}@{revision}: {exc}\n"
                "The dataset is gated: accept its terms on Hugging Face and set HF_TOKEN, "
                "or pass --data-file with a local copy of data/test-00000-of-00001.parquet."
            ) from exc
    try:
        df = pd.read_parquet(data_file, columns=COLUMNS)
    except Exception as exc:  # noqa: BLE001 - report the file and the cause, then stop
        raise SystemExit(f"Cannot read the HLE data file {data_file}: {exc}") from exc
    df["image"] = df["image"].fillna("")
    # Row position in the pinned file: the order in which the original iterates the questions.
    df["index"] = range(len(df))
    return df.sort_values("id").reset_index(drop=True)


class HleAutoadapterAdapter:
    def __init__(
        self,
        output_dir: Path,
        limit: int | None = None,
        overwrite: bool = False,
        task_ids: list[str] | None = None,
        split: str = "full",
        data_file: Path | None = None,
        revision: str = HF_REVISION,
        judge_model: str = DEFAULT_JUDGE_MODEL,
        **kwargs,
    ):
        self.output_dir = Path(output_dir)
        self.limit = limit
        self.overwrite = overwrite
        self.task_ids = task_ids
        self.split = split
        self.data_file = data_file
        self.revision = revision
        self.judge_model = judge_model

    def select(self, df: pd.DataFrame) -> pd.DataFrame:
        if self.split == "parity":
            from .parity import parity_ids

            # The parity subset is drawn from all 2,500 questions (no excluded question is in it).
            keep = set(parity_ids(df))
            df = df[df["id"].isin(keep)]
        elif self.split != "full":
            raise ValueError(f"unknown split: {self.split}")
        df = df[~df["id"].isin(EXCLUDED)]
        if self.task_ids:
            wanted = set(self.task_ids)
            known = set(df["id"]) | set(df["id"].map(task_dir_name))
            unknown = sorted(wanted - known)
            if unknown:
                raise ValueError(f"unknown or excluded task ids for split {self.split!r}: {unknown}")
            df = df[df["id"].isin(wanted) | df["id"].map(task_dir_name).isin(wanted)]
        if self.limit is not None:
            if self.limit < 0:
                raise ValueError("--limit must be 0 or more")
            df = df.head(self.limit)
        return df

    def run(self) -> None:
        df = self.select(load_items(self.data_file, self.revision))
        self.output_dir.mkdir(parents=True, exist_ok=True)
        written = skipped = 0
        for row in df.itertuples(index=False):
            target = self.output_dir / task_dir_name(row.id)
            if target.exists() and not self.overwrite:
                skipped += 1
                continue
            # Write into a temporary folder and move it into place only when complete,
            # so that a failed run never leaves a partial task that a later run would skip.
            staging = Path(tempfile.mkdtemp(prefix=f".{target.name}.", dir=self.output_dir))
            try:
                self.write_task(row._asdict(), staging / "task")
                if target.exists():
                    shutil.rmtree(target)
                (staging / "task").rename(target)
            finally:
                shutil.rmtree(staging, ignore_errors=True)
            written += 1
        print(f"Wrote {written} tasks to {self.output_dir} ({skipped} existing tasks skipped).")

    def write_task(self, item: dict, target: Path) -> None:
        shutil.copytree(TEMPLATE_DIR, target, ignore=shutil.ignore_patterns("instruction.md", "__pycache__"))

        image_path = None
        if item["image"]:
            data, ext = decode_image(item["image"])
            image_name = f"image.{ext}"
            image_path = f"/app/{image_name}"
            (target / "environment" / image_name).write_bytes(data)
            with (target / "environment" / "Dockerfile").open("a") as f:
                f.write(f"\nCOPY {image_name} {image_path}\n")

        image_name = Path(image_path).name if image_path else None
        (target / "instruction.md").write_text(render_instruction(item["question"], image_name))

        toml = (target / "task.toml").read_text()
        values = {
            "{task_name}": task_dir_name(item["id"]),
            "{item_id}": item["id"],
            "{category_tag}": _tag(item["category"]),
            "{answer_type_tag}": _tag(item["answer_type"]),
            "{image_tag}": ', "image"' if image_path else "",
            "{category}": item["category"],
            "{raw_subject}": json.dumps(item["raw_subject"], ensure_ascii=False),
            "{answer_type}": item["answer_type"],
            "{has_image}": "true" if image_path else "false",
            "{revision}": self.revision,
            "{agent_timeout_sec}": f"{AGENT_TIMEOUT_SEC:.1f}",
            "{judge_model}": self.judge_model,
        }
        for key, value in values.items():
            toml = toml.replace(key, value)
        (target / "task.toml").write_text(toml)

        hidden = {k: item[k] for k in ("id", "index", "question", "answer", "answer_type", "category", "raw_subject")}
        (target / "tests" / "item.json").write_text(json.dumps(hidden, ensure_ascii=False, indent=2))
        (target / "solution" / "response.txt").write_text(reference_response(item["answer"]))
