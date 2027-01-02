"""Private Sierra worker. Only the Harbor host can address its mailbox."""

import json
import os
import runpy
import sys
import time
from pathlib import Path

BASE = Path("/var/lib/tau3")
sys.path.insert(0, str(BASE))
sys.path.insert(0, str(BASE / "tau3_bench_autoadapter"))


def serve(domain, trial_number):
    import tau_transport
    from tau2.data_model.tasks import Task

    from tau3_bench_autoadapter.session import InvalidAction, MalformedReply, Session

    tau_transport.install("customer")
    task = Task.model_validate_json((BASE / "task.json").read_bytes())
    live = None
    inbox = BASE / "request"
    (BASE / "ready").write_text(str(os.getpid()))
    while True:
        while not inbox.is_file():
            time.sleep(0.1)
        request = json.loads(inbox.read_bytes())
        inbox.unlink()
        try:
            if live is None:
                live = Session(
                    domain, task, customer_model="openai/gpt-6.1-sol", trial_number=trial_number
                )
            if request["op"] == "state":
                state = live.state()
            elif request["op"] == "act":
                state = live.act(request["revision"], request["action"])
            else:
                raise InvalidAction("Unsupported operation")
            tmp = BASE / "simulation.tmp"
            tmp.write_text(live.simulation().model_dump_json())
            tmp.replace(BASE / "simulation.json")
            response = {"status": 0, "value": state}
        except MalformedReply:
            response = {"status": 4, "value": {"error": "malformed assistant reply"}}
        except InvalidAction:
            response = {"status": 2, "value": {"error": "invalid session operation"}}
        except Exception:
            (BASE / "session-error").touch()
            raise
        tmp = BASE / "response.tmp"
        tmp.write_text(json.dumps(response))
        tmp.replace(BASE / "response")


if __name__ == "__main__":
    command = sys.argv.pop(1)
    if command == "serve":
        try:
            serve(sys.argv[1], int(sys.argv[2]))
        except BaseException:
            (BASE / "session-error").touch()
            raise
    elif command in {"grade", "oracle"}:
        if command == "grade":
            import tau_transport

            tau_transport.install("judge")
        runpy.run_module(
            "tau3_bench_autoadapter." + {"grade": "grading", "oracle": "oracle"}[command],
            run_name="__main__",
        )
    else:
        raise SystemExit(2)
