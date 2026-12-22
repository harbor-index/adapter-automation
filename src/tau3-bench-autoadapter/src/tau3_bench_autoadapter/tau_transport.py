"""Forward a native model call through the private sandbox mailbox."""
from pathlib import Path
import json
import os
import time
import uuid

ROOT = Path("/var/lib/tau3/mail")

def install(role):
    from tau2.utils import llm_utils
    from litellm import ModelResponse

    def completion(**kwargs):
        request_id = uuid.uuid4().hex
        payload = {"role": role, "kwargs": kwargs}
        temp = ROOT / (request_id + ".tmp")
        temp.write_text(json.dumps(payload))
        request = temp.with_suffix(".request")
        os.replace(temp, request)
        reply = temp.with_suffix(".reply")
        deadline = time.monotonic() + 600
        while not reply.exists():
            if time.monotonic() >= deadline:
                raise TimeoutError("Model transport timed out")
            time.sleep(0.15)
        response = json.loads(reply.read_text())
        reply.unlink()
        if "error" in response:
            raise RuntimeError("Model gateway " + response["error"])
        return ModelResponse(**response["completion"])

    llm_utils.completion = completion
