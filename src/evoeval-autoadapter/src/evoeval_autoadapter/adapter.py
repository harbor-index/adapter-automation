"""Generate Harbor tasks from EvoEval_difficult (EvoEval data release v0.1.0).

One task per item. The instruction is the user message that EvoEval sends to API models
(codegen/model.py, ``generation_template``), plus one line that says where the answer goes.
The verifier runs the original EvoEval evaluator (``evoeval.evaluate``) in a separate
container built from the original's evaluation image, on the answer file only.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import io
import json
import shutil
import tarfile
import urllib.error
import urllib.request
from pathlib import Path

DATASET = "EvoEval_difficult"
SPLIT = "difficult"
DATA_URL = (
    "https://github.com/evo-eval/evoeval_release/releases/download/v0.1.0/"
    "EvoEval_difficult.jsonl.gz"
)
# md5 of the uncompressed EvoEval_difficult.jsonl of release v0.1.0
DATA_MD5 = "5888868439a2392c01bbcf078c7ee810"

# Items whose reference the authors confirmed as wrong (evo-eval/evoeval issue #2) and that no
# source shows a corrected reference for. Listed in the README (Notes & Caveats).
EXCLUDED = {
    "EvoEval/32": "the reference's bisection returns None on 3 inputs whose interval ends have opposite signs",
    "EvoEval/73": "the reference (and the first docstring example) give 5 changes where 4 suffice",
}
# Straightforward fix confirmed by the authors (issue #2): count all whitespace, not only ' '.
FIXES = {
    "EvoEval/23": (
        "string = string.replace(' ', '')",
        "string = ''.join(string.split())",
    ),
}

TEMPLATE_DIR = Path(__file__).parent / "task-template"
# Files of tests/ that the verifier image holds in /tests (tests/Dockerfile embeds them).
TEST_FILES = ["test.sh", "evaluate_task.py", "agent_answer.py", "problem.json"]


def render_instruction(prompt: str) -> str:
    """task-template/instruction.md holds the user message of EvoEval's API decoders
    (codegen/model.py: "Please complete the following code snippet.\\n```\\n{prompt}\\n```",
    filled with prompt.strip()) and the added answer line."""
    template = (TEMPLATE_DIR / "instruction.md").read_text()
    text = template.replace("{prompt}", prompt.strip())
    # 10 prompts of the data hold Windows line endings. Harbor reads instruction.md with
    # universal newlines, so the agent gets "\n" either way; the file says so too.
    return text.replace("\r\n", "\n").replace("\r", "\n")


def task_dir_name(task_id: str) -> str:
    return f"{SPLIT}-{int(task_id.split('/')[1])}"


def pack_test_files(tests_dir: Path) -> str:
    """The test files as a deterministic gzip tar, base64-encoded."""
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name in TEST_FILES:
            data = (tests_dir / name).read_bytes()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o755 if name.endswith(".sh") else 0o644
            info.mtime = 0
            tar.addfile(info, io.BytesIO(data))
    packed = io.BytesIO()
    with gzip.GzipFile(fileobj=packed, mode="wb", mtime=0) as gz:
        gz.write(raw.getvalue())
    return base64.b64encode(packed.getvalue()).decode("ascii")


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
        if limit is not None and limit < 0:
            raise ValueError(f"--limit must be 0 or more, got {limit}")
        self.output_dir = Path(output_dir)
        self.limit = limit
        self.overwrite = overwrite
        self.task_ids = task_ids
        self.data_file = Path(data_file) if data_file else None

    # ------------------------------------------------------------------ data
    def _read_release(self) -> bytes:
        if self.data_file is not None:
            try:
                raw = self.data_file.read_bytes()
            except OSError as exc:
                raise RuntimeError(f"cannot read --data-file {self.data_file}: {exc}") from exc
        else:
            try:
                with urllib.request.urlopen(DATA_URL, timeout=120) as response:
                    raw = response.read()
            except (urllib.error.URLError, TimeoutError) as exc:
                raise RuntimeError(
                    f"cannot download {DATA_URL}: {exc}. Download it yourself and pass --data-file."
                ) from exc
        if raw[:2] == b"\x1f\x8b":
            try:
                raw = gzip.decompress(raw)
            except (OSError, EOFError) as exc:
                raise RuntimeError(f"{DATASET}: the gzip data is damaged: {exc}") from exc
        digest = hashlib.md5(raw).hexdigest()
        if digest != DATA_MD5:
            raise RuntimeError(
                f"{DATASET}: md5 {digest} does not match release v0.1.0 ({DATA_MD5})"
            )
        return raw

    def load_problems(self) -> list[dict]:
        problems = [json.loads(line) for line in self._read_release().decode().splitlines() if line.strip()]
        if len(problems) != 100:
            raise RuntimeError(f"{DATASET}: expected 100 items, found {len(problems)}")
        selected = []
        for problem in problems:
            task_id = problem["task_id"]
            if task_id in EXCLUDED:
                continue
            if task_id in FIXES:
                old, new = FIXES[task_id]
                if problem["canonical_solution"].count(old) != 1:
                    raise RuntimeError(f"{task_id}: the reference to fix was not found")
                problem = dict(problem, canonical_solution=problem["canonical_solution"].replace(old, new))
            selected.append(problem)
        selected.sort(key=lambda p: int(p["task_id"].split("/")[1]))
        return selected

    def _select(self, problems: list[dict]) -> list[dict]:
        if not self.task_ids:
            return problems
        by_name = {}
        for problem in problems:
            task_id = problem["task_id"]
            for name in (task_id, task_dir_name(task_id), task_id.split("/")[1]):
                by_name[name] = task_id
        wanted, unknown = set(), []
        for requested in self.task_ids:
            if requested in by_name:
                wanted.add(by_name[requested])
                continue
            number = requested.split("/")[-1].split("-")[-1]
            excluded = f"EvoEval/{number}" if number.isdigit() else None
            if excluded in EXCLUDED:
                unknown.append(f"{requested} (excluded: {EXCLUDED[excluded]})")
            else:
                unknown.append(requested)
        if unknown:
            raise ValueError("unknown or excluded task ids: " + ", ".join(unknown))
        return [p for p in problems if p["task_id"] in wanted]

    # ----------------------------------------------------------------- tasks
    def run(self) -> None:
        problems = self._select(self.load_problems())
        if self.limit is not None:
            problems = problems[: self.limit]
        self.output_dir.mkdir(parents=True, exist_ok=True)
        written = skipped = 0
        for problem in problems:
            task_dir = self.output_dir / task_dir_name(problem["task_id"])
            if task_dir.exists():
                if not self.overwrite:
                    skipped += 1
                    continue
                shutil.rmtree(task_dir)
            self.generate_task(problem, task_dir)
            written += 1
        note = f" ({skipped} existing kept; use --overwrite to replace them)" if skipped else ""
        print(f"Wrote {written} tasks to {self.output_dir}{note}")

    def generate_task(self, problem: dict, task_dir: Path) -> None:
        shutil.copytree(TEMPLATE_DIR, task_dir)
        name = task_dir_name(problem["task_id"])

        toml_path = task_dir / "task.toml"
        toml_path.write_text(
            toml_path.read_text()
            .replace("{task_name}", name)
            .replace("{source_task_id}", problem["task_id"])
            .replace("{parent}", problem.get("parent", ""))
            .replace("{entry_point}", problem["entry_point"])
        )

        (task_dir / "instruction.md").write_text(render_instruction(problem["prompt"]))

        # The oracle writes the original's reference program, as EvoEval runs it:
        # prompt + "\n" + canonical_solution (evoeval/evaluate.py, get_groundtruth).
        (task_dir / "solution" / "reference.py").write_text(
            problem["prompt"] + "\n" + problem["canonical_solution"]
        )

        tests_dir = task_dir / "tests"
        (tests_dir / "problem.json").write_text(
            json.dumps({"dataset": DATASET, "problem": problem}, indent=1) + "\n"
        )
        dockerfile = tests_dir / "Dockerfile"
        dockerfile.write_text(
            dockerfile.read_text().replace("{tests_tar_b64}", pack_test_files(tests_dir))
        )
