"""Harbor agent for the ordinary τ³ chat-completion track."""

import asyncio
import json
import os
import shlex
from contextlib import suppress
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from harbor.agents.base import BaseAgent
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext
from openai import APIConnectionError, APIResponseValidationError, APIStatusError, AsyncOpenAI

from .retry import InvalidReply, TauAgentError, TauModelFailure, TauSessionFailure


async def _complete(client, model, params, retries):
    """Classify failures only at the provider boundary, before changing the session."""
    try:
        response = await client.with_options(max_retries=retries).chat.completions.create(
            model=model, **params
        )
    except (APIConnectionError, TimeoutError) as exc:
        raise TauModelFailure(type(exc).__name__) from None
    except APIStatusError as exc:
        if exc.status_code not in (408, 409, 429) and exc.status_code < 500:
            raise TauAgentError(
                f"Solver provider rejected the request (HTTP {exc.status_code})"
            ) from None
        raise TauModelFailure(f"HTTP {exc.status_code}") from None
    except (APIResponseValidationError, json.JSONDecodeError):
        raise InvalidReply("Unparseable completion body") from None
    choices = getattr(response, "choices", None)
    if not isinstance(choices, list) or not choices:
        raise InvalidReply("Missing completion choice")
    message = getattr(choices[0], "message", None)
    if message is None or not callable(getattr(message, "model_dump", None)):
        raise InvalidReply("Missing completion message")
    if message.content is not None and not isinstance(message.content, str):
        raise InvalidReply("Non-text completion content")
    if message.tool_calls is not None and not isinstance(message.tool_calls, list):
        raise InvalidReply("Invalid tool call list")
    return response


class TauAgent(BaseAgent):
    def __init__(self, *args, max_output_tokens: int | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        if max_output_tokens is not None and (
            type(max_output_tokens) is not int or max_output_tokens < 1
        ):
            raise ValueError("max_output_tokens must be a positive integer")
        self.max_output_tokens = max_output_tokens

    @staticmethod
    def name() -> str:
        return "tau3-llm-agent"

    def version(self) -> str:
        return "1.1.0"

    async def setup(self, environment: BaseEnvironment) -> None:
        pass

    async def _exchange(self, environment, local_dir, remote_dir, payload=None):
        # Harbor exec may limit stdout. Use its binary file transfer for the
        # complete native conversation, including large KB search results.
        request_file = f"{remote_dir}/request"
        output_file = f"{remote_dir}/state"
        if payload is None:
            command = "tau-session state"
        else:
            request = json.dumps(payload, ensure_ascii=True)
            # Write chunks as the solver user. This works with Docker and remote
            # backends that otherwise upload files owned by different accounts.
            for i in range(0, len(request), 24576):
                redirect = ">" if i == 0 else ">>"
                chunk = shlex.quote(request[i : i + 24576])
                written = await environment.exec(
                    f"printf '%s' {chunk} {redirect} {request_file}", user="solver"
                )
                if written.return_code != 0:
                    raise TauSessionFailure("Could not stage the assistant message")
            command = f"tau-session act < {request_file}"
        result = await environment.exec(f"{command} > {output_file}", user="solver")
        if result.return_code == 2:
            raise TauSessionFailure("Rejected session request or stale revision")
        if result.return_code == 4 and payload is not None:
            raise InvalidReply("Invalid assistant turn")
        if result.return_code != 0:
            raise TauSessionFailure(f"Session command failed (status {result.return_code})")
        local = Path(local_dir) / "state.json"
        await environment.download_file(output_file, local)
        return json.loads(local.read_text())

    async def run(
        self, instruction: str, environment: BaseEnvironment, context: AgentContext
    ) -> None:
        # Harbor otherwise grades unclassified exceptions, including failures
        # before the first action. Never turn a failed host call into a zero.
        try:
            await self._run_session(environment, context)
        except (InvalidReply, TauModelFailure, TauSessionFailure, TauAgentError):
            raise
        except Exception as exc:
            raise TauAgentError(f"Solver host failure: {type(exc).__name__}") from None

    async def _run_session(self, environment: BaseEnvironment, context: AgentContext) -> None:
        credentials = ("TAU_SOLVER_API_KEY", "TAU_SOLVER_BASE_URL")
        if not all(os.environ.get(k, "").strip() for k in credentials):
            raise TauAgentError("Set TAU_SOLVER_API_KEY and TAU_SOLVER_BASE_URL on the host")
        model = (self.model_name or "deepseek-v4.1-flash").removeprefix("openai/")
        remote_dir = f"/tmp/tau-agent-{uuid4().hex}"
        setup = await environment.exec(f"mkdir -m 700 {remote_dir}", user="solver")
        if setup.return_code != 0:
            raise TauSessionFailure("Could not prepare the solver's public session files")
        try:
            with TemporaryDirectory(dir=self.logs_dir) as local_dir:
                state = await self._exchange(environment, local_dir, remote_dir)
                async with AsyncOpenAI(
                    api_key=os.environ["TAU_SOLVER_API_KEY"],
                    base_url=os.environ["TAU_SOLVER_BASE_URL"],
                ) as client:
                    while not state["done"]:
                        # Only native, public inputs cross the model boundary.
                        params = {
                            key: state[key]
                            for key in (
                                "messages",
                                "tools",
                                "tool_choice",
                                "temperature",
                                "seed",
                            )
                        }
                        # Keep Sierra's provider default unless explicitly requested.
                        if self.max_output_tokens is not None:
                            params["max_tokens"] = self.max_output_tokens
                        response = await _complete(client, model, params, state["num_retries"])
                        usage = response.usage
                        choice = response.choices[0]
                        record = {
                            "finish_reason": choice.finish_reason,
                            "has_text": bool((choice.message.content or "").strip()),
                            "tool_call_count": len(choice.message.tool_calls or []),
                            "role": "solver",
                            "seed": params["seed"],
                            "max_tokens": params.get("max_tokens"),
                            "requested": model,
                            "served": response.model,
                            "usage": {
                                field: getattr(usage, field)
                                for field in (
                                    "prompt_tokens",
                                    "completion_tokens",
                                    "total_tokens",
                                )
                            }
                            if usage is not None
                            else None,
                        }
                        with (self.logs_dir / "solver-calls.jsonl").open(
                            "a", encoding="utf-8"
                        ) as ledger:
                            ledger.write(json.dumps(record, ensure_ascii=True) + "\n")
                        if usage is not None:
                            context.n_input_tokens = (
                                context.n_input_tokens or 0
                            ) + usage.prompt_tokens
                            context.n_output_tokens = (
                                context.n_output_tokens or 0
                            ) + usage.completion_tokens
                        message = choice.message
                        action = message.model_dump(
                            include={"role", "content", "tool_calls"}
                        )
                        payload = {"revision": state["revision"], "action": action}
                        try:
                            state = await self._exchange(
                                environment, local_dir, remote_dir, payload
                            )
                        except (InvalidReply, TauSessionFailure):
                            # The upstream provider/parser or Message.validate()
                            # raises on an unusable completion. Its batch runner
                            # excludes an exhausted exception from the denominator.
                            raise
                        except (OSError, ValueError, RuntimeError):
                            # Deliver the same conditional action once more if its
                            # response was lost. The server remembers the revision.
                            await asyncio.sleep(0.5)
                            state = await self._exchange(
                                environment, local_dir, remote_dir, payload
                            )
        finally:
            # A retired sandbox may be unreachable. Preserve the original failure.
            with suppress(Exception):
                await environment.exec(f"rm -rf {remote_dir}", user="solver")
