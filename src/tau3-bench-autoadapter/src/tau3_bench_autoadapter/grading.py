"""Score a trusted half-duplex transcript with the pinned Sierra evaluator."""

import argparse
import json
import os
from contextlib import contextmanager
from pathlib import Path
from threading import Lock

from tau2.data_model.simulation import RewardInfo, SimulationRun, TerminationReason
from tau2.data_model.tasks import RewardType, Task
from tau2.evaluator import evaluator_nl_assertions as nl
from tau2.evaluator.evaluator import EvaluationType, evaluate_simulation
from tau2.orchestrator.modes import CommunicationMode
from tau2.utils.utils import get_now

from .archive import write_trajectory

DEFAULT_JUDGE = "openai/gpt-6.1-sol"
DOMAINS = ("airline", "retail", "telecom", "banking_knowledge")
_JUDGE_LOCK = Lock()


class EvaluationError(RuntimeError):
    def __init__(self, message: str, judge_calls: list[dict] | None = None):
        super().__init__(message)
        self.judge_calls = judge_calls or []


@contextmanager
def _record_judge_calls(model: str, calls: list[dict]):
    # Upstream binds generate in this module and does not take a judge as an
    # argument. Keep its prompts, retries, response parsing and verdict intact.
    with _JUDGE_LOCK:
        original_generate = nl.generate

        def generate(**kwargs):
            kwargs["model"] = model
            call = {"requested_model": model, "served_model": None}
            calls.append(call)
            result = original_generate(**kwargs)
            call["served_model"] = (result.raw_data or {}).get("model")
            return result

        nl.generate = generate
        try:
            yield
        finally:
            nl.generate = original_generate


def grade(
    task: Task,
    simulation: SimulationRun,
    domain: str,
    judge_model: str = DEFAULT_JUDGE,
) -> RewardInfo:
    if domain not in DOMAINS or task.id != simulation.task_id:
        raise EvaluationError("Unknown domain or transcript belongs to another task")
    if simulation.termination_reason == TerminationReason.INFRASTRUCTURE_ERROR:
        raise EvaluationError("Upstream excludes infrastructure errors from metrics")
    if simulation.mode != CommunicationMode.HALF_DUPLEX.value or simulation.messages is None:
        raise EvaluationError("Expected a half-duplex simulation with a message list")

    def evaluate(mode: EvaluationType) -> RewardInfo:
        return evaluate_simulation(
            task=task,
            simulation=simulation,
            evaluation_type=mode,
            domain=domain,
            solo_mode=False,
            mode=CommunicationMode.HALF_DUPLEX,
            env_kwargs={"retrieval_variant": "bm25", "task": task}
            if domain == "banking_knowledge"
            else {},
        )

    calls: list[dict] = []
    criteria = task.evaluation_criteria
    complete = simulation.termination_reason in {
        TerminationReason.USER_STOP,
        TerminationReason.AGENT_STOP,
    }
    if complete and criteria and criteria.nl_assertions:
        weighted = RewardType.NL_ASSERTION in criteria.reward_basis
        original = nl.DEFAULT_LLM_NL_ASSERTIONS
        original_available = judge_model.removeprefix("openai/") == original
        if weighted:
            try:
                with _record_judge_calls(judge_model, calls):
                    result = evaluate(EvaluationType.ALL_WITH_NL_ASSERTIONS)
            except Exception as exc:
                raise EvaluationError(type(exc).__name__, calls) from exc
        else:
            # ALL is Sierra's complete official score for this reward basis.
            result = evaluate(EvaluationType.ALL)
            if original_available:
                try:
                    with _record_judge_calls(judge_model, calls):
                        diagnostic = evaluate(EvaluationType.NL_ASSERTIONS)
                    result.nl_assertions = diagnostic.nl_assertions
                    result.info["nl"] = diagnostic.info
                except Exception as exc:  # noqa: BLE001 - Optional diagnostics cannot invalidate an official score.
                    result.info["nl"] = {"diagnostic_error": type(exc).__name__}
            else:
                # The replacement judge was selected for weighted judgments only.
                result.info["nl"] = {"advisory_original_unavailable": original}
    else:
        result = evaluate(EvaluationType.ALL_WITH_NL_ASSERTIONS)

    result.info = {**(result.info or {}), "judge": {"configured_model": judge_model, "calls": calls}}
    return result


def _no_submission(task: Task) -> SimulationRun:
    now = get_now()
    return SimulationRun(
        id="no-submission",
        task_id=task.id,
        start_time=now,
        end_time=now,
        duration=0,
        termination_reason=TerminationReason.AGENT_ERROR,
        messages=[],
    )


def verify(domain: str, task_path: Path, simulation_path: Path, logs: Path, judge_model: str) -> int:
    logs.mkdir(parents=True, exist_ok=True)
    reward_path = logs / "reward.txt"
    reward_path.unlink(missing_ok=True)
    archive_path = logs / "trajectory.json"
    archive_path.unlink(missing_ok=True)
    report = {"domain": domain, "judge_model": judge_model}
    try:
        task = Task.model_validate_json(task_path.read_bytes())
        report["task_id"] = task.id
        # Only a fresh verifier receiving a trusted host no-answer record may
        # turn an absent transcript into an ordinary incomplete submission.
        no_answer = simulation_path.with_name("no-submission").is_file()
        if no_answer == simulation_path.is_file():
            raise EvaluationError("Missing or conflicting trusted submission records")
        if no_answer:
            simulation = _no_submission(task)
        else:
            simulation = SimulationRun.model_validate_json(simulation_path.read_bytes())
            write_trajectory(simulation.model_dump(mode="json"), archive_path)
        report.update(
            seed=simulation.seed,
            termination_reason=simulation.termination_reason.value,
            message_count=len(simulation.messages or []),
        )
        reward = grade(task, simulation, domain, judge_model)
        report.update(status="scored", reward_info=reward.model_dump(mode="json"))
    except Exception as exc:  # noqa: BLE001 - A failed verifier must leave no numeric reward.
        report.update(status="evaluation_error", error_type=type(exc).__name__)
        if isinstance(exc, EvaluationError):
            report.update(error=str(exc), judge_calls=exc.judge_calls)
        (logs / "evaluation.json").write_text(json.dumps(report, indent=2) + "\n")
        return 1

    (logs / "evaluation.json").write_text(json.dumps(report, indent=2) + "\n")
    temporary = reward_path.with_suffix(".tmp")
    temporary.write_text(f"{reward.reward}\n")
    temporary.replace(reward_path)
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("domain", choices=DOMAINS)
    parser.add_argument("task", type=Path)
    parser.add_argument("simulation", type=Path)
    parser.add_argument("logs", type=Path)
    parser.add_argument("--judge-model", default=os.environ.get("TAU_JUDGE_MODEL", DEFAULT_JUDGE))
    args = parser.parse_args()
    # LiteLLM's OpenAI provider accepts OPENAI_API_BASE. Keep the URL and
    # credentials out of generate() kwargs, which the release logs.
    if "OPENAI_BASE_URL" in os.environ:
        os.environ["OPENAI_API_BASE"] = os.environ["OPENAI_BASE_URL"]
    raise SystemExit(verify(args.domain, args.task, args.simulation, args.logs, args.judge_model))


if __name__ == "__main__":
    main()
