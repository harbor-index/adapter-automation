"""Trusted half-duplex τ³ session. Only state() and act() cross the solver boundary."""

import json
import random
import time
from copy import deepcopy
from threading import RLock

from tau2.agent.llm_agent import LLMAgent
from tau2.config import DEFAULT_MAX_RETRIES, DEFAULT_SEED
from tau2.data_model.message import AssistantMessage, MultiToolMessage, ToolCall
from tau2.data_model.simulation import SimulationRun, TerminationReason, TextRunConfig
from tau2.data_model.tasks import Task
from tau2.orchestrator.orchestrator import Role
from tau2.runner.build import build_text_orchestrator
from tau2.utils.llm_utils import to_litellm_messages
from tau2.utils.utils import get_now


class InvalidAction(ValueError):
    """Malformed or stale public input. No native step has been executed."""


class MalformedReply(InvalidAction):
    """Native message parsing failed before a simulation step."""


class SessionFailure(RuntimeError):
    """The native customer or simulation failed. This trial has no valid score."""


def _assistant_message(action: dict) -> AssistantMessage:
    """Parse the same fields tau2.generate reads from the model's first choice."""
    if not isinstance(action, dict) or action.get("role", "assistant") != "assistant":
        raise InvalidAction("Expected an assistant message")
    if action.keys() - {"role", "content", "tool_calls"}:
        raise InvalidAction("Unexpected assistant message fields")
    content = action.get("content")
    raw_calls = action.get("tool_calls")
    if content is not None and not isinstance(content, str):
        raise InvalidAction("Expected text content")
    if raw_calls is not None and not isinstance(raw_calls, list):
        raise InvalidAction("Expected tool calls as an array")
    calls = []
    for call in raw_calls or []:
        if not isinstance(call, dict) or call.get("type") != "function":
            raise InvalidAction("Expected a function tool call")
        function = call.get("function")
        if not isinstance(function, dict) or not isinstance(function.get("name"), str):
            raise InvalidAction("Expected a function name")
        if not isinstance(call.get("id"), str) or not isinstance(
            function.get("arguments"), str
        ):
            raise InvalidAction("Expected a call ID and JSON-encoded arguments")
        try:
            arguments = json.loads(function["arguments"])
        except ValueError:
            raise InvalidAction("Invalid JSON in tool arguments") from None
        if not isinstance(arguments, dict):
            raise InvalidAction("Expected tool arguments to be an object")
        # The transport never accepts a requestor supplied by the solver.
        calls.append(
            ToolCall(id=call["id"], name=function["name"], arguments=arguments)
        )
    if not calls and not (content and content.strip()):
        raise InvalidAction("Expected content or tool calls")
    return AssistantMessage(role="assistant", content=content, tool_calls=calls or None)


def _input_messages(message):
    return message.tool_messages if isinstance(message, MultiToolMessage) else [message]


class _ExternalAgent(LLMAgent):
    """Keep native prompts, seed, message history, stop handling and tool schemas."""

    def _generate_next_message(self, message, state):
        state.messages.extend(_input_messages(message))
        return self.pending_message


def trial_seed(trial_number: int) -> int:
    """One-based position in Sierra's run_tasks RNG stream, shared across tasks."""
    if type(trial_number) is not int or trial_number < 1:
        raise ValueError("trial_number must be a positive integer")
    rng = random.Random(DEFAULT_SEED)
    for _ in range(trial_number):
        seed = rng.randint(0, 1_000_000)
    return seed


class Session:
    def __init__(
        self,
        domain: str,
        task: Task,
        customer_model: str = "openai/gpt-6.1-sol",
        *,
        seed: int | None = None,
        trial_number: int = 1,
        customer=None,
        customer_reply=None,
    ):
        # run_tasks draws a seed for each repetition, shared by all its domain's tasks.
        if seed is None:
            seed = trial_seed(trial_number)
        config = TextRunConfig(domain=domain, llm_user=customer_model)
        self.orchestrator = build_text_orchestrator(config, task, seed=seed)
        upstream = self.orchestrator.agent
        self.orchestrator.agent = _ExternalAgent(
            tools=upstream.tools,
            domain_policy=upstream.domain_policy,
            llm=upstream.llm,
            llm_args=upstream.llm_args,
        )
        if customer is not None:
            self.orchestrator.user = customer
        if customer_reply is not None:
            self.orchestrator.user.generate_next_message = customer_reply

        self._lock = RLock()
        self._revision = 0
        self._last_action = None
        self._failed = False
        self._result = None
        # Orchestrator.run() initializes these fields before initialize()/step().
        self.orchestrator._run_start_time = get_now()
        self.orchestrator._run_start_perf = time.perf_counter()
        try:
            self.orchestrator.initialize()
            self._advance()
        except Exception as exc:
            raise self._failure() from exc

    def _failure(self):
        self._failed = True
        self.orchestrator._cleanup()
        return SessionFailure("Native simulation failed")

    def _step(self):
        self.orchestrator.step()
        self.orchestrator._check_termination()

    def _advance(self):
        o = self.orchestrator
        while not o.done and o.to_role != Role.AGENT:
            self._step()
        if o.done:
            self._result = o._finalize()
            self._result.policy = o.environment.get_policy()

    def state(self) -> dict:
        """Return the full public request so reconnecting needs no private history."""
        with self._lock:
            if self._failed:
                raise SessionFailure("Native simulation failed")
            o = self.orchestrator
            state = {"revision": self._revision, "done": o.done}
            if o.done:
                return state
            history = o.agent_state.system_messages + o.agent_state.messages
            tools = [tool.openai_schema for tool in o.agent.tools] or None
            state.update(
                messages=to_litellm_messages(history + _input_messages(o.message)),
                tools=deepcopy(tools),
                tool_choice="auto" if tools else None,
                num_retries=DEFAULT_MAX_RETRIES,
                temperature=o.agent.llm_args["temperature"],
                seed=o.seed,
            )
            return state

    def act(self, revision: int, action: dict) -> dict:
        """Commit one assistant message. Repeating the last request is idempotent."""
        with self._lock:
            if self._failed:
                raise SessionFailure("Native simulation failed")
            if type(revision) is not int or revision < 0:
                raise InvalidAction("Invalid revision")
            if revision == self._revision - 1 and action == self._last_action:
                return self.state()
            if self.orchestrator.done or revision != self._revision:
                raise InvalidAction("Stale revision or completed session")
            try:
                self.orchestrator.agent.pending_message = _assistant_message(action)
            except ValueError as exc:
                raise MalformedReply("Unusable assistant reply") from exc
            try:
                self._step()
                self._advance()
            except Exception as exc:
                # A customer call may have failed after the assistant changed the DB.
                # This failed trial cannot accept a retry or expose a partial verdict.
                raise self._failure() from exc
            self._last_action = deepcopy(action)
            self._revision += 1
            return self.state()

    def simulation(self) -> SimulationRun:
        """Trusted verifier snapshot. Leaving early records an incomplete agent run."""
        with self._lock:
            if self._failed:
                raise SessionFailure("Native simulation failed")
            if self._result is not None:
                return self._result
            o = self.orchestrator
            return SimulationRun(
                id=o.simulation_id,
                task_id=o.task.id,
                mode=o.mode.value,
                start_time=o._run_start_time,
                end_time=get_now(),
                duration=time.perf_counter() - o._run_start_perf,
                seed=o.seed,
                termination_reason=TerminationReason.AGENT_ERROR,
                messages=o.get_trajectory(),
                policy=o.environment.get_policy(),
            )
