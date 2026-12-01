"""Generate Harbor tasks from EvoEval_difficult (EvoEval v0.1.0).

One EvoEval problem becomes one Harbor task:

- ``instruction.md``: the prompt of EvoEval's API-model generator
  (``codegen/model.py``: "Please complete the following code snippet." and the
  problem's ``prompt`` in a code block), plus one line that says where to save the
  answer.
- ``environment/``: a plain Python 3.9 sandbox for the agent.
- ``tests/``: a separate verifier container built from the authors' evaluation image
  ``evoeval/evoeval``; it runs EvoEval's own ``tool/sanitize.py --eof`` and
  ``evoeval.evaluate`` on the agent's ``/workspace/solution.py`` (see
  ``tests/isolated_evaluate.py``).
- ``solution/``: the reference (``prompt`` + ``canonical_solution``), written as an
  agent would write it.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import shutil
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

# EvoEval's data release that evoeval.data.get_evo_eval() downloads (EVOEVAL_VERSION).
EVOEVAL_VERSION = "v0.1.0"
SUBSET = "EvoEval_difficult"
DATA_URL = (
    "https://github.com/evo-eval/evoeval_release/releases/download/"
    f"{EVOEVAL_VERSION}/{SUBSET}.jsonl.gz"
)
DATA_SHA256 = "033140ccc0284c62805269087bacf27427e0c3d78a6582cd0dd1f4ae3fad7d46"
EXPECTED_TASKS = 100

ADAPTER_NAME = "evoeval-autoadapter-v2"
TASK_ORG = "evo-eval"
TASK_PREFIX = "difficult"

TEMPLATE_DIR = Path(__file__).parent / "task-template"

# task-template/instruction.md holds EvoEval's prompt for API models
# (codegen/model.py: "Please complete the following code snippet.\n```\n{prompt}\n```",
# filled with prompt.strip()) and one added line that says where to save the answer.
INSTRUCTION_TEMPLATE = (TEMPLATE_DIR / "instruction.md").read_text(encoding="utf-8")


def render_instruction(prompt: str) -> str:
    """The text the agent gets (the original-side runner builds the same text)."""
    return INSTRUCTION_TEMPLATE.replace("{prompt}", prompt.strip(), 1)


@dataclass(frozen=True)
class Problem:
    task_id: str  # "EvoEval/<n>"
    raw_line: str  # the original JSON line, byte for byte (without the newline)
    data: dict

    @property
    def number(self) -> int:
        return int(self.task_id.split("/")[1])

    @property
    def local_id(self) -> str:
        return f"{TASK_PREFIX}-{self.number}"

    @property
    def sample_dir_name(self) -> str:
        # tool/sanitize.py and evalplus' load_solutions read the task id from the
        # folder name: "EvoEval_<n>" -> "EvoEval/<n>"
        return self.task_id.replace("/", "_")


def _read_lines(path: Path) -> list[str]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise SystemExit(f"Could not read {path}: {exc}") from exc
    digest = hashlib.sha256(raw).hexdigest()
    if digest != DATA_SHA256:
        raise SystemExit(
            f"{path} has sha256 {digest}, expected {DATA_SHA256} ({SUBSET} {EVOEVAL_VERSION})"
        )
    try:
        text = gzip.decompress(raw).decode("utf-8")
    except (OSError, EOFError, UnicodeDecodeError) as exc:
        raise SystemExit(f"{path} is not a readable gzip file of UTF-8 JSON lines: {exc}") from exc
    return [line for line in text.split("\n") if line.strip()]


def load_problems(data_file: Path | None = None) -> list[Problem]:
    """Load EvoEval_difficult v0.1.0, as evoeval.data.get_evo_eval() does."""
    if data_file is None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / f"{SUBSET}.jsonl.gz"
            try:
                with urllib.request.urlopen(DATA_URL, timeout=120) as resp:
                    path.write_bytes(resp.read())
            except OSError as exc:  # URLError, HTTPError and timeouts are OSErrors
                raise SystemExit(
                    f"Could not download {DATA_URL}: {exc}. "
                    "Download it yourself and pass --data-file."
                ) from exc
            lines = _read_lines(path)
    else:
        if not Path(data_file).is_file():
            raise SystemExit(f"--data-file {data_file} does not exist")
        lines = _read_lines(Path(data_file))

    problems = []
    for line in lines:
        try:
            data = json.loads(line)
        except json.JSONDecodeError as exc:
            raise SystemExit(f"Bad JSON line in {SUBSET}: {exc}") from exc
        problems.append(Problem(task_id=data["task_id"], raw_line=line, data=data))
    ids = [p.task_id for p in problems]
    if len(set(ids)) != len(ids) or len(ids) != EXPECTED_TASKS:
        raise ValueError(f"expected {EXPECTED_TASKS} unique problems, got {len(ids)}")
    return sorted(problems, key=lambda p: p.number)


def _toml_str(value: str) -> str:
    """Escape a value for a double-quoted TOML string (without the quotes)."""
    return json.dumps(value, ensure_ascii=False)[1:-1]


class EvoEvalAdapter:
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

    def _selected(self, problems: list[Problem]) -> list[Problem]:
        if self.task_ids:
            wanted = set()
            for tid in self.task_ids:
                m = re.fullmatch(r"(?:EvoEval[/_]|difficult-)?(\d+)", tid.strip())
                if not m:
                    raise SystemExit(
                        f"unknown task id {tid!r} (use EvoEval/<n>, difficult-<n> or <n>)"
                    )
                wanted.add(int(m.group(1)))
            problems = [p for p in problems if p.number in wanted]
            missing = wanted - {p.number for p in problems}
            if missing:
                raise SystemExit(f"no such problems: {sorted(missing)}")
        if self.limit is not None:
            if self.limit < 1:
                raise SystemExit("--limit must be a positive number of tasks")
            problems = problems[: self.limit]
        return problems

    def run(self) -> None:
        problems = self._selected(load_problems(self.data_file))
        self.output_dir.mkdir(parents=True, exist_ok=True)
        written = skipped = 0
        for problem in problems:
            task_dir = self.output_dir / problem.local_id
            if task_dir.exists() and not self.overwrite:
                skipped += 1
                continue
            # Write into a temporary folder and rename it at the end, so that a failed
            # write never leaves a half-written task that a later run would skip.
            tmp_dir = self.output_dir / f".{problem.local_id}.tmp"
            if tmp_dir.exists():
                shutil.rmtree(tmp_dir)
            try:
                self._write_task(problem, tmp_dir)
            except OSError as exc:
                shutil.rmtree(tmp_dir, ignore_errors=True)
                raise SystemExit(f"Could not write task {problem.local_id}: {exc}") from exc
            if task_dir.exists():
                shutil.rmtree(task_dir)
            tmp_dir.rename(task_dir)
            written += 1
        print(
            f"Wrote {written} task(s) to {self.output_dir}"
            + (f", skipped {skipped} existing (use --overwrite)" if skipped else "")
        )

    def _write_task(self, problem: Problem, task_dir: Path) -> None:
        shutil.copytree(TEMPLATE_DIR, task_dir)
        d = problem.data

        # task.toml
        toml_path = task_dir / "task.toml"
        toml = toml_path.read_text(encoding="utf-8")
        for key, value in {
            "{task_name}": _toml_str(f"{TASK_ORG}/{ADAPTER_NAME}__{problem.local_id}"),
            "{description}": _toml_str(
                f"{SUBSET} {problem.task_id}: complete the Python function "
                f"`{d['entry_point']}`."
            ),
            "{source_task_id}": _toml_str(problem.task_id),
            "{parent}": _toml_str(d.get("parent", "")),
            "{entry_point}": _toml_str(d["entry_point"]),
        }.items():
            toml = toml.replace(key, value)
        toml_path.write_text(toml, encoding="utf-8")

        # instruction.md
        (task_dir / "instruction.md").write_text(
            render_instruction(d["prompt"]), encoding="utf-8"
        )

        # solution: the reference as get_groundtruth() builds it
        (task_dir / "solution" / "solution.py").write_text(
            d["prompt"] + "\n" + d["canonical_solution"], encoding="utf-8"
        )

        # tests: this problem's original data line and its sample folder name
        data_dir = task_dir / "tests" / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        (data_dir / f"{SUBSET}.jsonl").write_text(
            problem.raw_line + "\n", encoding="utf-8"
        )
        test_sh = task_dir / "tests" / "test.sh"
        test_sh.write_text(
            test_sh.read_text(encoding="utf-8").replace(
                "{sample_dir_name}", problem.sample_dir_name
            ),
            encoding="utf-8",
        )
        for script in (test_sh, task_dir / "solution" / "solve.sh"):
            script.chmod(0o755)
