"""Read only the task lists and public prompt inputs from Sierra's pinned release."""

import ast
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen

REVISION = "17e07b1da2bbc0cadfddeea36412686e0604127b"
SOURCE_URL = f"https://raw.githubusercontent.com/sierra-research/tau2-bench/{REVISION}"
DOMAINS_DIR = "data/tau2/domains"
DOMAIN_SIZES = {"airline": 50, "retail": 114, "telecom": 114, "banking_knowledge": 97}
SOURCE_MANIFEST = Path(__file__).with_name("source_manifest.json")


class Source:
    def __init__(self, source_dir: Path | None):
        expected = json.loads(SOURCE_MANIFEST.read_text())
        self.files = {}

        def load(path: str):
            if source_dir is not None:
                data = (source_dir / path).read_bytes()
            else:
                with urlopen(f"{SOURCE_URL}/{path}", timeout=120) as response:
                    data = response.read()
            if hashlib.sha256(data).hexdigest() != expected[path]:
                raise ValueError(f"Content of {path} differs from Sierra {REVISION}")
            return path, data

        with ThreadPoolExecutor(max_workers=8) as pool:
            self.files.update(pool.map(load, expected))

    def text(self, path: str) -> str:
        return self.files[path].decode("utf-8")

    def tasks(self, domain: str) -> list[dict]:
        base = f"{DOMAINS_DIR}/{domain}/"
        if domain == "banking_knowledge":
            # The upstream loader reads these discrete files in lexical order.
            return [
                json.loads(self.files[path])
                for path in sorted(self.files)
                if path.startswith(base + "tasks/task_")
            ]
        ids = set(json.loads(self.files[base + "split_tasks.json"])["base"])
        return [t for t in json.loads(self.files[base + "tasks.json"]) if t["id"] in ids]

    def agent_prompt(self, domain: str) -> str:
        base = f"{DOMAINS_DIR}/{domain}/"
        if domain == "banking_knowledge":
            base += "prompts/"
            template = self.text(base + "classic_rag_bm25_no_grep.md")
            policy = re.sub(
                r"\{\{component:(\w+)\}\}",
                lambda m: self.text(base + f"components/{m[1]}.md"),
                template,
            )
        elif domain == "telecom":
            main = self.text(base + "main_policy.md")
            manual = self.text(base + "tech_support_manual.md")
            policy = (
                f"<main_policy>\n{main}\n</main_policy>\n"
                f"<tech_support_policy>\n{manual}\n</tech_support_policy>"
            )
        else:
            policy = self.text(base + "policy.md")
        # Both constants are string literals followed by .strip() in llm_agent.py.
        # Read the literals without importing Sierra's full simulation dependency tree.
        module = ast.parse(self.text("src/tau2/agent/llm_agent.py"))
        prompts = {}
        for statement in module.body:
            if isinstance(statement, ast.Assign) and isinstance(statement.targets[0], ast.Name):
                name = statement.targets[0].id
                if name in ("AGENT_INSTRUCTION", "SYSTEM_PROMPT"):
                    prompts[name] = ast.literal_eval(statement.value.func.value).strip()
        return prompts["SYSTEM_PROMPT"].format(
            agent_instruction=prompts["AGENT_INSTRUCTION"], domain_policy=policy
        )
