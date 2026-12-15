"""Generate Harbor tasks from the EvoEval benchmark (evo-eval/evoeval, data release v0.1.0).

One task is one EvoEval problem. The agent gets the prompt that EvoEval's code generation
script builds for chat models, and writes the completed code to `solution.py`. A separate
verifier container, built from EvoEval's own evaluation image, scores that file with
EvoEval's own `evoeval.evaluate` command.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import shutil
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

TEMPLATE_DIR = Path(__file__).parent / "task-template"

# EvoEval's evaluation image (Docker Hub evoeval/evoeval:latest, pushed 2024-03-28 together with
# the v0.1.0 release). It holds Python 3.9.17, evoeval 0.1.0 and evalplus 0.2.0.
EVOEVAL_IMAGE = (
    "evoeval/evoeval@sha256:47479ef7f0cc830659c99cae75cd03ba898773ca4643d54f27995bbd8d25dc7c"
)

# Data release used by evoeval/data.py (EVOEVAL_VERSION = "v0.1.0").
DATA_URL = "https://github.com/evo-eval/evoeval_release/releases/download/v0.1.0/{name}.jsonl.gz"

# subset key -> (EvoEval dataset name, sha256 of the released .jsonl.gz). Only the subset
# that this adapter validates (oracle, verifier checks, parity) is offered.
SUBSETS: dict[str, tuple[str, str]] = {
    "difficult": (
        "EvoEval_difficult",
        "033140ccc0284c62805269087bacf27427e0c3d78a6582cd0dd1f4ae3fad7d46",
    ),
}

# task-template/instruction.md is the prompt of EvoEval's chat-model decoders
# (codegen/model.py, OpenAIChatDecoder, AnthropicDecoder, GeminiChatDecoder):
#   "Please complete the following code snippet.\n```\n{prompt}\n```"
# filled with prompt.strip(), plus one added line that says where the answer goes.
INSTRUCTION_TEMPLATE = (TEMPLATE_DIR / "instruction.md").read_text()

TASK_ORG = "evo-eval"
ADAPTER_NAME = "evoeval-autoadapter"

# Items whose reference is wrong in the original, confirmed by the EvoEval maintainers in
# https://github.com/evo-eval/evoeval/issues/2.
# Excluded: no source shows a correct reference.
EXCLUDED: dict[tuple[str, str], str] = {
    ("difficult", "EvoEval/73"): "reference is not minimal and the docstring example repeats "
    "its wrong value (issue #2)",
}
# Fixed: the maintainers' replies in issue #2, and for EvoEval/32 the problem's docstring and
# EvoEval's own special check, give the correct form. (old, new) is replaced once in
# canonical_solution; expected outputs are recomputed from it by evoeval.evaluate.
FIXES: dict[tuple[str, str], tuple[str, str]] = {
    ("difficult", "EvoEval/22"): (
        "isinstance(value, int)]",
        "isinstance(value, int) and not isinstance(value, bool)]",
    ),
    ("difficult", "EvoEval/23"): (
        "string = string.replace(' ', '')",
        "string = ''.join(string.split())",
    ),
    # The bisection returned None when its midpoint missed |poly| < 1e-6, although the end
    # points have opposite signs ("return a zero point"); it now returns the midpoint.
    ("difficult", "EvoEval/32"): (
        "        if abs(poly(xs, c)) < 1e-6:\n"
        "            return round(c, 2)\n"
        "        else:\n"
        "            return None\n",
        "        return round(c, 2)\n",
    ),
}

# Parity task set (--split parity): the whole scope except the fixed items, which the
# original side holds as published.
def is_parity_task(subset: str, original_task_id: str) -> bool:
    return (subset, original_task_id) not in FIXES


def render_instruction(prompt: str) -> str:
    head, tail = INSTRUCTION_TEMPLATE.split("{{PROMPT}}")
    return head + prompt.strip() + tail


def task_id_for(subset: str, original_task_id: str) -> str:
    number = original_task_id.split("/")[1]
    return f"{subset.replace('_', '-')}-{number}"


@dataclass
class Problem:
    subset: str
    dataset: str
    raw_line: str
    record: dict

    @property
    def original_task_id(self) -> str:
        return self.record["task_id"]

    @property
    def task_id(self) -> str:
        return task_id_for(self.subset, self.original_task_id)


def load_subset(subset: str, cache_dir: Path) -> list[Problem]:
    dataset, sha256 = SUBSETS[subset]
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / f"{dataset}.jsonl.gz"
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() != sha256:
        path.unlink()  # a stale or corrupt cached copy; download again
    if not path.exists():
        url = DATA_URL.format(name=dataset)
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                data = r.read()
        except OSError as e:
            raise RuntimeError(f"Could not download {url}: {e}") from e
        digest = hashlib.sha256(data).hexdigest()
        if digest != sha256:
            raise RuntimeError(f"{url} has sha256 {digest}, expected {sha256}")
        tmp = path.with_name(path.name + ".part")
        tmp.write_bytes(data)
        tmp.replace(path)
    problems = []
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            raw = line.rstrip("\n")
            record = json.loads(raw)
            fix = FIXES.get((subset, record["task_id"]))
            if fix is not None:
                old, new = fix
                if record["canonical_solution"].count(old) != 1:
                    raise RuntimeError(f"Fix for {record['task_id']} does not apply")
                record["canonical_solution"] = record["canonical_solution"].replace(old, new)
                raw = json.dumps(record)
            problems.append(Problem(subset, dataset, raw, record))
    return problems


class EvoevalAutoadapterAdapter:
    def __init__(
        self,
        output_dir: Path,
        limit: int | None = None,
        overwrite: bool = False,
        task_ids: list[str] | None = None,
        split: str = "full",
        cache_dir: Path | None = None,
        **kwargs,
    ):
        self.output_dir = Path(output_dir)
        if limit is not None and limit < 0:
            raise ValueError("--limit must be 0 or more")
        self.limit = limit
        self.overwrite = overwrite
        self.task_ids = set(task_ids) if task_ids else None
        self.subsets = list(SUBSETS)
        self.split = split
        self.cache_dir = Path(cache_dir) if cache_dir else Path.home() / ".cache" / ADAPTER_NAME

    def problems(self) -> list[Problem]:
        out: list[Problem] = []
        for subset in self.subsets:
            out.extend(load_subset(subset, self.cache_dir))
        out = [p for p in out if (p.subset, p.original_task_id) not in EXCLUDED]
        if self.split == "parity":
            out = [p for p in out if is_parity_task(p.subset, p.original_task_id)]
        if self.task_ids is not None:
            known = {p.task_id for p in out} | {p.original_task_id for p in out}
            unknown = sorted(self.task_ids - known)
            if unknown:
                raise ValueError(
                    f"Unknown or excluded task IDs for split {self.split!r}: {unknown}"
                )
            out = [
                p
                for p in out
                if p.task_id in self.task_ids or p.original_task_id in self.task_ids
            ]
        if self.limit is not None:
            out = out[: self.limit]
        return out

    def run(self) -> None:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        n = 0
        for problem in self.problems():
            if self.generate_task(problem):
                n += 1
        print(f"Wrote {n} tasks to {self.output_dir}")

    def generate_task(self, problem: Problem) -> bool:
        final_dir = self.output_dir / problem.task_id
        if final_dir.exists() and not self.overwrite:
            return False
        # Render into a temporary folder, then swap it in; nothing is left on failure.
        task_dir = Path(tempfile.mkdtemp(prefix=f".{problem.task_id}.", dir=self.output_dir))
        try:
            self._render(problem, task_dir)
        except BaseException:
            shutil.rmtree(task_dir, ignore_errors=True)
            raise
        if final_dir.exists():
            shutil.rmtree(final_dir)
        task_dir.rename(final_dir)
        return True

    def _render(self, problem: Problem, task_dir: Path) -> None:
        shutil.rmtree(task_dir)
        shutil.copytree(TEMPLATE_DIR, task_dir)
        rec = problem.record

        values = {
            "{{TASK_NAME}}": f"{TASK_ORG}/{ADAPTER_NAME}__{problem.task_id}",
            "{{DATASET}}": problem.dataset,
            "{{SUBSET}}": problem.subset,
            "{{ORIGINAL_TASK_ID}}": problem.original_task_id,
            "{{SAMPLE_DIR}}": problem.original_task_id.replace("/", "_"),
            "{{EVOEVAL_IMAGE}}": EVOEVAL_IMAGE,
        }
        for rel in [
            "task.toml",
            "environment/Dockerfile",
            "tests/Dockerfile",
            "tests/test.sh",
        ]:
            path = task_dir / rel
            text = path.read_text()
            for key, value in values.items():
                text = text.replace(key, value)
            path.write_text(text)

        (task_dir / "instruction.md").write_text(render_instruction(rec["prompt"]))

        # The reference: what evoeval.evaluate.get_groundtruth runs as the ground truth.
        (task_dir / "solution" / "solution.py").write_text(
            rec["prompt"] + "\n" + rec["canonical_solution"]
        )

        # The item record, byte for byte as released, read by evoeval through
        # EVOEVAL_OVERRIDE_PATH (evoeval/data.py) inside the verifier image only.
        data_dir = task_dir / "tests" / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        (data_dir / f"{problem.dataset}.jsonl").write_text(problem.raw_line + "\n")

        for script in ["solution/solve.sh", "tests/test.sh"]:
            (task_dir / script).chmod(0o755)
