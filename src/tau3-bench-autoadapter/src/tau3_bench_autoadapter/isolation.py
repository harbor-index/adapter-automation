"""Single-use, host-only handoff between Harbor's solver and verifier phases."""

import json
import random
from dataclasses import dataclass
from weakref import finalize

from .retry import TauSessionFailure


@dataclass(frozen=True)
class Binding:
    trial: str
    domain: str
    task: str
    attempt: int
    fixture_sha256: str


# Harbor passes the same TrialPaths instance to both phases. Distinct attempts
# may have equal paths. Use object identity and release records at collection.
_pending: dict[int, tuple[Binding, bytes | None] | None] = {}


def seal(paths, binding: Binding, transcript: bytes | None):
    if not binding.trial or id(paths) in _pending:
        raise TauSessionFailure("Duplicate or unbound trial")
    # None denotes an explicitly observed no-submission, never a failed session.
    _pending[id(paths)] = (binding, transcript)
    finalize(paths, _pending.pop, id(paths), None)


def consume(paths, binding: Binding) -> bytes | None:
    record = _pending.get(id(paths))
    if record is not None:
        _pending[id(paths)] = None  # consumed, including on mismatch
    if record is None or not binding.trial or record[0] != binding:
        raise TauSessionFailure("No matching trusted session for this verifier")
    return record[1]


def public_request(body, allow_oracle=False):
    """The shell supplies arguments only. Never accept a path, result or model."""
    if not isinstance(body, dict):
        return None
    if body == {"op": "state"} or (allow_oracle and body == {"op": "oracle"}):
        return body
    if (
        body.keys() == {"op", "revision", "action"}
        and body["op"] == "act"
        and type(body["revision"]) is int
        and isinstance(body["action"], dict)
    ):
        return body
    return None


def validate_snapshot(binding: Binding, payload: bytes, customer_seeds: list, oracle: bool):
    # Reproduce the pinned Sierra v1.0.0 stream without importing tau2 on the host.
    rng = random.Random(300)
    for _ in range(1 if oracle else binding.attempt):
        seed = rng.randint(0, 1_000_000)
    record = json.loads(payload)
    if record["task_id"] != binding.task or record["seed"] != seed:
        raise TauSessionFailure("Task or repetition mismatch")
    if oracle:
        if customer_seeds:
            raise TauSessionFailure("Unexpected remote user in oracle session")
        return
    users = sum(m["role"] == "user" for m in record["messages"])
    if customer_seeds != [seed] * users:
        raise TauSessionFailure("Transcript disagrees with the independent customer log")
