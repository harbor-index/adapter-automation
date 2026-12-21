"""Harbor agent that runs the WideSearch single-agent loop.

The loop is the original's code (`original/`, copied from ByteDance-Seed/WideSearch
at 9825ba7). This wrapper does what the original runner
(`scripts/run_infer_and_eval_batching.py`, `SingleTask.infer`) does for one item:

- system prompt `get_system_prompt(language)`, tool schemas
  `get_tools_api_description(language, ["search_global", "text_browser_view"])`,
  user message = the raw query;
- `run_single_query(...)`, then the answer is `messages[-1]["content"]["content"]`
  (fallback `messages[-1]["content"]`).

Two things differ, as the parity plan requires: the model is called through an
OpenAI-compatible endpoint (OPENAI_BASE_URL / OPENAI_API_KEY, same client code as
the parity fork), and each tool call runs as a command in the task sandbox, where
the same tool code as the fork runs (`/opt/search_tools/tools.py`).

The final answer is written to /app/answer.md, which the verifier scores.

Usage:
    PYTHONPATH=src/widesearch-autoadapter/src harbor run -p datasets/widesearch-autoadapter \
        --agent-import-path widesearch_autoadapter.agent.widesearch_agent:WideSearchAgent \
        -m deepseek-v4.1-flash
"""

from __future__ import annotations

import base64
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from harbor.agents.base import BaseAgent
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext

from ..instruction import ANSWER_PATH, TOOL_NAMES, parse_instruction
from .original import llm as original_llm
from .original.config import model_config
from .original.prompt import get_system_prompt, get_tools_api_description
from .original.run import run_single_query

ORIGINAL_COMMIT = "9825ba7"
TOOL_RUNNER = "python3 /opt/search_tools/call_tool.py"
# Each tool has its own 120 s limit inside the sandbox (timeout_handler).
TOOL_EXEC_TIMEOUT_SEC = 180
DEFAULT_MAX_TOKENS = 65535


class SandboxToolResponse:
    """The fields of the original's InternalResponse that the runner reads."""

    def __init__(self, payload: dict[str, Any]):
        self.data = payload.get("data")
        self.error = payload.get("error")
        self.system_error = payload.get("system_error")
        self.extra = payload.get("extra")


def make_sandbox_tool(environment: BaseEnvironment, tool_name: str):
    async def tool(**kwargs):
        encoded = base64.b64encode(
            json.dumps(kwargs, ensure_ascii=False).encode("utf-8")
        ).decode("ascii")
        result = await environment.exec(
            f"{TOOL_RUNNER} {tool_name} {encoded}",
            timeout_sec=TOOL_EXEC_TIMEOUT_SEC,
        )
        stdout = (result.stdout or "").strip()
        if result.return_code != 0 or not stdout:
            raise RuntimeError(
                f"tool command failed (exit {result.return_code}): "
                f"{(result.stderr or '')[-500:]}"
            )
        return SandboxToolResponse(json.loads(stdout.splitlines()[-1]))

    tool.__name__ = tool_name
    return tool


class WideSearchAgent(BaseAgent):
    def __init__(self, *args, max_tokens: int | str | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self._max_tokens = int(max_tokens) if max_tokens else DEFAULT_MAX_TOKENS

    @staticmethod
    def name() -> str:
        return "widesearch-agent"

    def version(self) -> str | None:
        return f"widesearch@{ORIGINAL_COMMIT}"

    async def setup(self, environment: BaseEnvironment) -> None:
        return None

    def _model_config_name(self) -> str:
        name = (self.model_name or "deepseek-v4.1-flash").split("/")[-1]
        if name not in model_config:
            # A model without an entry in the original's config: same form as
            # the parity entry (OpenAI-compatible endpoint from the env).
            model_config[name] = {
                "model_name": name,
                "base_url": os.getenv("OPENAI_BASE_URL", ""),
                "api_key": os.getenv("OPENAI_API_KEY", ""),
                "generate_kwargs": {"max_tokens": self._max_tokens},
                "openai_compatible": True,
            }
        return name

    async def run(
        self,
        instruction: str,
        environment: BaseEnvironment,
        context: AgentContext,
    ) -> None:
        language, query = parse_instruction(instruction)
        model_config_name = self._model_config_name()

        tools = {name: make_sandbox_tool(environment, name) for name in TOOL_NAMES}
        system_prompt = get_system_prompt(language)
        tools_desc = get_tools_api_description(language, list(tools.keys()))

        first_request = {
            "model_config_name": model_config_name,
            "model_name": model_config[model_config_name]["model_name"],
            "generate_kwargs": model_config[model_config_name].get(
                "generate_kwargs", {}
            ),
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": query},
            ],
            "tools": tools_desc,
        }
        (self.logs_dir / "first_request.json").write_text(
            json.dumps(first_request, ensure_ascii=False, indent=2)
        )

        usage: dict[str, int] = {}
        token = original_llm.USAGE.set(usage)
        try:
            messages = await run_single_query(
                query=query,
                agent_name="widesearch",
                model_config_name=model_config_name,
                tools=tools,
                system_prompt=system_prompt,
                tools_desc=tools_desc,
            )
        finally:
            original_llm.USAGE.reset(token)
            context.n_input_tokens = usage.get("input_tokens", 0)
            context.n_cache_tokens = usage.get("cached_tokens", 0)
            context.n_output_tokens = usage.get("output_tokens", 0)
            context.metadata = {"model_calls": usage.get("n_calls", 0)}

        # As in SingleTask.infer (run_infer_and_eval_batching.py:99-103).
        response = "NULL"
        try:
            response = messages[-1]["content"]["content"]
        except Exception:
            response = messages[-1]["content"]

        (self.logs_dir / "messages.json").write_text(
            json.dumps(messages, ensure_ascii=False, indent=2, default=str)
        )
        context.metadata["n_messages"] = len(messages)

        if not isinstance(response, str):
            # The original dumps None; its scorer then gives 0. No answer file
            # gives the same verdict here.
            return

        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp) / "answer.md"
            local.write_text(response, encoding="utf-8")
            await environment.upload_file(local, ANSWER_PATH)
