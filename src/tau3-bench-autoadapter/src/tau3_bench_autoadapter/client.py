#!/usr/local/bin/python3 -I
"""Public tau-session client. The entire contents of this sandbox are untrusted."""

import fcntl
import json
import sys
import time
from pathlib import Path
from uuid import uuid4

MAIL = Path("/run/tau-public")


def main():
    (op,) = sys.argv[1:]
    body = json.load(sys.stdin) if op == "act" else {}
    if not isinstance(body, dict) or "op" in body or op not in {"state", "act", "oracle"}:
        return 2
    request_id = uuid4().hex
    with (MAIL / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        tmp = MAIL / (request_id + ".tmp")
        tmp.write_text(json.dumps({"id": request_id, "body": {**body, "op": op}}))
        tmp.replace(MAIL / "request")
        reply = MAIL / (request_id + ".reply")
        deadline = time.monotonic() + 900
        while not reply.exists():
            if time.monotonic() > deadline:
                return 3
            time.sleep(0.12)
        result = json.loads(reply.read_bytes())
        reply.unlink()
        print(json.dumps(result["value"], ensure_ascii=False))
        return result["status"]


if __name__ == "__main__":
    sys.exit(main())
