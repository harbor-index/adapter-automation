"""Export only the text and tools needed for a private, replayable Sierra run."""

import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

_RUN = {
    "id", "task_id", "timestamp", "start_time", "end_time", "duration",
    "termination_reason", "mode", "seed", "trial",
}
_MESSAGE = {
    "id", "role", "content", "tool_calls", "requestor", "error", "turn_idx", "timestamp",
}
_TOKEN = re.compile(r"(?<![\w-])(?:sk-|dtn_|hf_|ghp_)[a-zA-Z0-9_.-]{16,}")


def write_trajectory(simulation: dict, path: Path) -> None:
    # Credentials never enter the sandbox. Exclude provider envelopes, hidden
    # reasoning, task configuration, policies, and references from the export.
    record = {key: simulation[key] for key in sorted(_RUN) if key in simulation}
    record["messages"] = [
        {key: m[key] for key in sorted(_MESSAGE) if key in m}
        for m in simulation["messages"]
    ]
    payload = _TOKEN.sub("[redacted]", json.dumps(record, ensure_ascii=False))
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as fp:
        tmp = Path(fp.name)
        try:
            fp.write(payload + "\n")
            fp.flush()
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
