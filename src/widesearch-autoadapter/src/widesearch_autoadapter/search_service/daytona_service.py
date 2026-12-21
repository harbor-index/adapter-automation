"""Run the search service (service.py) in a Daytona sandbox.

    python -m widesearch_autoadapter.search_service.daytona_service start --env-file search.env
    python -m widesearch_autoadapter.search_service.daytona_service log --env-file search.env --out search_log.jsonl
    python -m widesearch_autoadapter.search_service.daytona_service stop --env-file search.env

`start` reads OPENAI_API_KEY and OPENAI_BASE_URL (the gateway) from this
process's environment and hands them to the service process in the sandbox as
its environment (not on a command line, not in a file). It writes the service
URL and the caller token to --env-file (mode 600), as
SEARCH_SERVICE_URL / SEARCH_SERVICE_TOKEN, which the tasks and the
original runner read. The gateway key stays in the service sandbox.

Needs DAYTONA_API_KEY and the Daytona SDK that Harbor's Daytona extra installs
(`uv run --with "harbor[daytona]==0.30.0" python -m ...`; the code uses its v0 client).
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import time
import urllib.error
import urllib.request
from pathlib import Path

SERVICE_PATH = Path(__file__).with_name("service.py")
REMOTE_DIR = "/tmp/widesearch_search"
PORT = 8080


def _client():
    from daytona import Daytona

    return Daytona().v0


def _read_env_file(path: Path) -> dict[str, str]:
    values = {}
    for line in path.read_text().splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            values[k.strip()] = v.strip()
    return values


def _wait_ready(url: str, timeout_sec: int = 180) -> None:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            req = urllib.request.Request(
                url.rstrip("/") + "/search", data=b"{}", method="POST"
            )
            urllib.request.urlopen(req, timeout=15)
            return
        except urllib.error.HTTPError as e:
            if e.code == 401:  # the service answers and asks for its token
                return
        except Exception:
            pass
        time.sleep(3)
    raise SystemExit(f"search service did not start at {url}")


def start(env_file: Path, labels: dict[str, str]) -> None:
    from daytona.v0 import CreateSandboxFromSnapshotParams

    if not os.environ.get("OPENAI_API_KEY") or not os.environ.get("OPENAI_BASE_URL"):
        raise SystemExit("OPENAI_API_KEY and OPENAI_BASE_URL must be set")
    client = _client()
    sandbox = client.create(
        CreateSandboxFromSnapshotParams(
            labels={"widesearch_search_service": "1", **labels},
            public=True,
            ephemeral=True,
            auto_stop_interval=0,
        ),
        timeout=300,
    )
    token = secrets.token_urlsafe(32)
    sandbox.process.exec(f"mkdir -p {REMOTE_DIR}")
    sandbox.fs.upload_file(SERVICE_PATH.read_bytes(), f"{REMOTE_DIR}/service.py")
    sandbox.process.exec(
        f"cd {REMOTE_DIR} && nohup python3 service.py > service.out 2>&1 &",
        env={
            "OPENAI_API_KEY": os.environ["OPENAI_API_KEY"],
            "OPENAI_BASE_URL": os.environ["OPENAI_BASE_URL"],
            "SEARCH_SERVICE_TOKEN": token,
            "SEARCH_MODEL": os.environ.get("SEARCH_MODEL", "gpt-5.4-mini"),
            "PORT": str(PORT),
            "SEARCH_LOG": f"{REMOTE_DIR}/search_log.jsonl",
        },
        timeout=60,
    )
    url = sandbox.get_preview_link(PORT).url
    _wait_ready(url)
    env_file.write_text(
        f"SEARCH_SERVICE_URL={url}\n"
        f"SEARCH_SERVICE_TOKEN={token}\n"
        f"SEARCH_SERVICE_SANDBOX={sandbox.id}\n"
    )
    os.chmod(env_file, 0o600)
    print(f"search service running in sandbox {sandbox.id}; settings in {env_file}")


def _sandbox(env_file: Path):
    return _client().get(_read_env_file(env_file)["SEARCH_SERVICE_SANDBOX"])


def log(env_file: Path, out: Path) -> None:
    sandbox = _sandbox(env_file)
    data = sandbox.fs.download_file(f"{REMOTE_DIR}/search_log.jsonl")
    out.write_bytes(data)
    lines = [json.loads(x) for x in data.decode("utf-8").splitlines() if x.strip()]
    ok = [x for x in lines if "error" not in x]
    print(f"{len(lines)} searches, {len(lines) - len(ok)} failed; written to {out}")


def stop(env_file: Path) -> None:
    sandbox = _sandbox(env_file)
    _client().delete(sandbox)
    print(f"deleted sandbox {sandbox.id}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["start", "log", "stop"])
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("search_log.jsonl"))
    parser.add_argument("--label", action="append", default=[], help="key=value")
    args = parser.parse_args()
    labels = dict(x.split("=", 1) for x in args.label)
    if args.action == "start":
        start(args.env_file, labels)
    elif args.action == "log":
        log(args.env_file, args.out)
    else:
        stop(args.env_file)


if __name__ == "__main__":
    main()
