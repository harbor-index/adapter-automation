"""Translate the public Sierra v1.0.0 source tree into self-contained Harbor tasks."""
import gzip
import json
import os
import re
import runpy
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path

NAME = "tau3-bench-autoadapter"
REVISION = "17e07b1da2bbc0cadfddeea36412686e0604127b"
DOMAINS = ("airline", "retail", "telecom", "banking_knowledge")
TEMPLATE = Path(__file__).parent / "task-template"
telecom_public_id = runpy.run_path(str(TEMPLATE / "environment/public_ids.py"))["telecom_public_id"]


def read_json(path):
    return json.loads(path.read_text())


def cases(source, domain):
    base = source / "data/tau2/domains" / domain
    if domain == "banking_knowledge":
        return [read_json(p) for p in sorted((base / "tasks").glob("task_*.json"))]
    ids = set(read_json(base / "split_tasks.json")["base"])
    tasks = [t for t in read_json(base / "tasks.json") if t["id"] in ids]
    if len(tasks) != len(ids):
        raise ValueError(f"Incomplete base split for {domain}")
    return tasks


def assistant_domain_policy(source, domain):
    """Pinned v1 non-solo, manual telecom and BM25 banking public policies."""
    base = source / "data/tau2/domains" / domain
    if domain in {"airline", "retail"}:
        return (base / "policy.md").read_text()
    if domain == "telecom":
        main = (base / "main_policy.md").read_text()
        manual = (base / "tech_support_manual.md").read_text()
        return f"<main_policy>\n{main}\n</main_policy>\n<tech_support_policy>\n{manual}\n</tech_support_policy>"
    if domain == "banking_knowledge":
        prompts = base / "prompts"
        policy = (prompts / "classic_rag_bm25_no_grep.md").read_text()
        return re.sub(r"\{\{component:(\w+)\}\}",
                      lambda match: (prompts / "components" / f"{match[1]}.md").read_text(), policy)
    raise ValueError(f"Unsupported domain: {domain}")


def slug(domain, task_id):
    # Telecom IDs can be hundreds of characters and include punctuation.
    if domain == "telecom":
        return telecom_public_id(task_id)
    return domain.replace("_", "-") + "-" + re.sub(r"[^a-z0-9]+", "-", task_id.lower()).strip("-")


def archive(source, destination):
    paths = ["src/tau2", "pyproject.toml", "README.md", "LICENSE", "uv.lock", "data/tau2/user_simulator"]
    for domain in DOMAINS:
        base = f"data/tau2/domains/{domain}"
        paths += [f"{base}/*.md", f"{base}/db.*"]
        if domain == "banking_knowledge":
            paths += [f"{base}/documents", f"{base}/tasks"]
        else:
            paths += [f"{base}/tasks.json", f"{base}/split_tasks.json"]
    paths.append("data/tau2/domains/telecom/user_db.toml")
    with tempfile.TemporaryFile() as tar:
        subprocess.run(["git", "-C", source, "archive", REVISION, "--", *paths], stdout=tar, check=True)
        tar.seek(0)
        with destination.open("wb") as out, gzip.GzipFile(filename="", fileobj=out, mode="wb", mtime=0) as gz:
            shutil.copyfileobj(tar, gz)


class Tau3BenchAutoadapterAdapter:
    def __init__(self, source, output_dir, domains=DOMAINS, task_ids=None, limit=None, overwrite=False, split="base"):
        self.source = Path(source).resolve()
        self.output_dir = Path(output_dir)
        self.domains = domains
        self.task_ids = set(task_ids or [])
        self.limit = limit
        self.overwrite = overwrite
        if split not in {"base", "parity"}:
            raise ValueError(f"Unknown split: {split}")
        self.split = split

    def run(self):
        if self.limit is not None and self.limit < 0:
            raise ValueError("limit must be nonnegative")
        revision = subprocess.check_output(["git", "-C", self.source, "rev-parse", "HEAD"], text=True).strip()
        if revision != REVISION:
            raise ValueError(f"The original checkout must be at {REVISION}")
        subprocess.run(["git", "-C", self.source, "diff", "--quiet", "HEAD", "--", "data/tau2/domains"], check=True)
        selected, matched, names = [], set(), set()
        parity_names = None
        if self.split == "parity":
            parity_names = set(Path(__file__).with_name("parity_tasks.txt").read_text().splitlines())
        for domain in dict.fromkeys(self.domains):
            for task in cases(self.source, domain):
                task_id = task["id"]
                name = slug(domain, task_id)
                if parity_names is not None and name not in parity_names:
                    continue
                if name in names:
                    raise ValueError(f"Name collision for {name}")
                names.add(name)
                hits = self.task_ids.intersection({name, f"{domain}:{task_id}"})
                if hits or not self.task_ids:
                    selected.append((domain, task_id, name))
                    matched.update(hits)
        if self.task_ids - matched:
            raise ValueError(f"Unknown task IDs: {sorted(self.task_ids - matched)}")
        self.output_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.output_dir) as tmp:
            bundle = Path(tmp) / "sierra.tar.gz"
            archive(self.source, bundle)
            batch = selected[:self.limit]
            policies = {domain: assistant_domain_policy(self.source, domain) for domain in {d for d, _, _ in batch}}
            for domain, task_id, name in batch:
                target = self.output_dir / name
                if target.exists() and not self.overwrite:
                    raise FileExistsError(target)
                staged = Path(tmp) / name
                shutil.copytree(TEMPLATE, staged)
                os.link(bundle, staged / "environment/sierra.tar.gz")
                identity = {"domain": domain, "task_id": task_id}
                for folder in ("tests", "solution"):
                    case_path = staged / folder / "case.json"
                    case_path.write_text(json.dumps(identity) + "\n")
                    case_path.chmod(0o644)
                public_id = name if domain == "telecom" else task_id
                for file in ("task.toml", "instruction.md"):
                    path = staged / file
                    content = (path.read_text().replace("{name}", name)
                               .replace("{domain}", domain).replace("{task_id}", shlex.quote(public_id)))
                    if file == "instruction.md":
                        device_guidance = (
                            "For device-side steps, ask the simulated customer to use the actions described in the "
                            "domain policy and read their reported results through the conversation.\n\n"
                            if domain == "telecom" else ""
                        )
                        content = content.replace("{device_guidance}", device_guidance) + policies[domain]
                    path.write_text(content)
                if target.exists():
                    shutil.rmtree(target)
                staged.rename(target)
        print(f"Generated {len(selected[:self.limit])} tasks in {self.output_dir}")
