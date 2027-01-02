"""Convert Sierra's English half-duplex base tasks to Harbor task directories."""

import hashlib
import json
import math
import os
import random
import re
import shutil
import tempfile
import tomllib
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from .source import DOMAIN_SIZES, Source

ADAPTER_NAME = "tau3-bench-autoadapter"
TEMPLATE = Path(__file__).with_name("task-template")
SAMPLING_SEED = 42
PARITY_SIZE = math.ceil(166 / (1 + 165 / sum(DOMAIN_SIZES.values())))


@dataclass
class Item:
    domain: str
    record: dict

    @property
    def name(self) -> str:
        raw = self.record["id"]
        # Telecom IDs describe the hidden fault and can exceed 200 characters.
        if self.domain == "telecom":
            raw = hashlib.sha256(raw.encode()).hexdigest()[:12]
        return re.sub(r"[^a-z0-9]+", "-", f"{ADAPTER_NAME}-{self.domain}-{raw}".lower()).strip("-")

    @property
    def registry_name(self) -> str:
        return f"sierra-research/{self.name}"

    def stratum(self) -> tuple:
        criteria = self.record["evaluation_criteria"]
        basis = tuple(sorted(criteria["reward_basis"]))
        key = (
            basis,
            bool(criteria.get("actions")),
            bool(criteria.get("nl_assertions")) and "NL_ASSERTION" in basis,
            bool(criteria.get("communicate_info")) and "COMMUNICATE" in basis,
        )
        if self.domain == "telecom":
            issue, persona = re.fullmatch(r"\[([^]]+)\].+\[PERSONA:([^]]+)\]", self.record["id"]).groups()
            key += (issue, persona)
        return key


def allocate(groups: dict, target: int) -> dict:
    """Largest-remainder allocation with at least one item in each nonempty stratum."""
    population = sum(len(items) for items in groups.values())
    if not len(groups) <= target <= population:
        raise ValueError(f"Cannot allocate {target} items across {len(groups)} groups of {population}")
    weights = {key: target * len(items) for key, items in groups.items()}
    quotas = {key: max(1, value // population) for key, value in weights.items()}
    # Work in integer numerators and use the sorted group keys to break exact ties.
    while sum(quotas.values()) < target:
        room = sorted(k for k, count in quotas.items() if count < len(groups[k]))
        key = max(room, key=lambda k: weights[k] - quotas[k] * population)
        quotas[key] += 1
    while sum(quotas.values()) > target:
        donors = sorted(k for k, count in quotas.items() if count > 1)
        key = max(donors, key=lambda k: quotas[k] * population - weights[k])
        quotas[key] -= 1
    return quotas


def get_inventory(source: Source) -> list[Item]:
    items = []
    for domain, size in DOMAIN_SIZES.items():
        tasks = source.tasks(domain)
        if len(tasks) != size:
            raise ValueError(f"Expected {size} {domain} tasks, got {len(tasks)}")
        items.extend(Item(domain, t) for t in tasks)
    if len({item.name for item in items}) != len(items):
        raise ValueError("Sierra task IDs produced duplicate directory names")
    return items


def parity_sample(items: list[Item]) -> set[str]:
    rng = random.Random(SAMPLING_SEED)
    domains = defaultdict(list)
    for item in items:
        domains[item.domain].append(item)
    selected = set()
    for domain, count in sorted(allocate(domains, PARITY_SIZE).items()):
        strata = defaultdict(list)
        for item in domains[domain]:
            strata[item.stratum()].append(item)
        for key, quota in sorted(allocate(strata, count).items()):
            candidates = sorted(item.name for item in strata[key])
            selected.update(rng.sample(candidates, quota))
    return selected


@contextmanager
def generation_lock(directory: Path):
    # Lock the directory itself so independent writers never interleave a task replacement.
    import fcntl

    descriptor = os.open(directory, os.O_RDONLY)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        os.close(descriptor)


class Tau3BenchAutoadapterAdapter:
    def __init__(
        self,
        output_dir: Path,
        limit: int | None = None,
        overwrite: bool = False,
        task_ids: list[str] | None = None,
        split: str = "full",
        domain: str | None = None,
        source_dir: Path | None = None,
    ):
        self.output_dir = Path(output_dir)
        self.limit = limit
        self.overwrite = overwrite
        self.task_ids = task_ids
        self.split = split
        self.domain = domain
        self.source_dir = source_dir

    def select(self, source: Source) -> list[Item]:
        items = get_inventory(source)
        if self.split == "parity":
            selected = parity_sample(items)
            items = [item for item in items if item.name in selected]
        elif self.split != "full":
            raise ValueError(f"Unknown split: {self.split}")
        if self.domain is not None:
            if self.domain not in DOMAIN_SIZES:
                raise ValueError(f"Unknown domain: {self.domain}")
            items = [item for item in items if item.domain == self.domain]
        if self.task_ids:
            names = {}
            for item in items:
                for key in (item.name, item.registry_name, f"{item.domain}:{item.record['id']}"):
                    names[key] = item.name
                if self.domain:
                    names[item.record["id"]] = item.name
            missing = [task_id for task_id in self.task_ids if task_id not in names]
            if missing:
                raise ValueError(f"Unknown task ID(s) in selected split/domain: {', '.join(missing)}")
            wanted = {names[key] for key in self.task_ids}
            items = [item for item in items if item.name in wanted]
        if self.limit is not None and self.limit < 0:
            raise ValueError("--limit must be nonnegative")
        return items[: self.limit]

    def run(self) -> None:
        source = Source(self.source_dir)
        items = self.select(source)
        prompts = {domain: source.agent_prompt(domain) for domain in {i.domain for i in items}}
        self.output_dir.mkdir(parents=True, exist_ok=True)
        for item in items:
            target = self.output_dir / item.name
            with generation_lock(self.output_dir):
                if target.exists() or target.is_symlink():
                    if target.is_symlink() or not (target / "task.toml").is_file():
                        raise ValueError(f"Refusing to replace unrelated path: {target}")
                    current = tomllib.loads((target / "task.toml").read_text())
                    if current.get("task", {}).get("name") != item.registry_name:
                        raise ValueError(f"Task identity mismatch: {target}")
                    if not self.overwrite:
                        continue
                with tempfile.TemporaryDirectory(dir=self.output_dir) as name:
                    staging = Path(name) / "new"
                    self.write_task(staging, item, prompts[item.domain])
                    backup = Path(name) / "previous"
                    if target.exists():
                        target.rename(backup)
                    try:
                        staging.rename(target)
                    except BaseException:
                        if backup.exists():
                            backup.rename(target)
                        raise

    @staticmethod
    def write_task(target: Path, item: Item, prompt: str) -> None:
        shutil.copytree(TEMPLATE, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        task_config = target / "task.toml"
        config = task_config.read_text().replace("{{TASK_NAME}}", item.registry_name)
        config = config.replace("{{DOMAIN}}", item.domain).replace("{{TASK_ID}}", item.record["id"])
        if tomllib.loads(config)["task"]["name"] != item.registry_name:
            raise ValueError("Task template must render its unique registry name")
        task_config.write_text(config)
        instruction = target / "instruction.md"
        instruction.write_text(instruction.read_text().replace("{{INSTRUCTION}}", prompt))
        for folder, script in (("tests", "test.sh"), ("solution", "solve.sh")):
            path = target / folder / script
            path.write_text(path.read_text().replace("{{DOMAIN}}", item.domain))
            path.chmod(0o755)
            (target / folder / "task.json").write_text(
                json.dumps(item.record, ensure_ascii=False, indent=2) + "\n"
            )
