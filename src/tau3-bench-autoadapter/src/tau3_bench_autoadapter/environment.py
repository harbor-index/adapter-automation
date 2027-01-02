"""Separate the shell, live Sierra state and final grading on Daytona."""

import asyncio
import hashlib
import io
import json
import os
import re
import shlex
import tarfile
import tomllib
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from harbor.environments.daytona import DaytonaEnvironment
from harbor.environments.daytona.environment import DaytonaOptions
from openai import AsyncOpenAI
from pydantic import Field

from . import JUDGE_MODEL
from .archive import write_trajectory
from .isolation import Binding, consume, public_request, seal, validate_snapshot
from .retry import TauSessionFailure

ROOT = "/var/lib/tau3"
RUNTIME = ("__init__.py", "archive.py", "session.py", "oracle.py", "grading.py", "tau_transport.py")
MODELS = {"judge": JUDGE_MODEL, "customer": "gpt-6.1-sol"}


class TauDaytonaOptions(DaytonaOptions):
    trial_number: int = Field(default=1, ge=1, strict=True)


class _DaytonaBase(DaytonaEnvironment):
    """Common lifecycle and private worker operations."""

    def __init__(self, *, environment_dir, **kwargs):
        # The private image is shared across tasks. Its context has no task data.
        self._build = TemporaryDirectory(prefix="tau3-image-")
        image = Path(self._build.name)
        (image / "Dockerfile").write_bytes((environment_dir / "Dockerfile").read_bytes())
        super().__init__(environment_dir=image, **kwargs)
        self._relay = None
        self._clients = {}
        self._customer_seeds = []

    async def install(self, tests, simulation=None):
        package = Path(__file__).parent
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w:gz") as archive:
            for name in RUNTIME:
                archive.add(package / name, f"tau3_bench_autoadapter/{name}")
            archive.add(package / "run.py", "run.py")
            archive.add(tests / "task.json", "task.json")
        await self._sandbox.fs.upload_file(data.getvalue(), ROOT + "/runtime.tgz")
        await self.checked(
            f"cd {ROOT} && tar -xzf runtime.tgz && rm runtime.tgz && install -d -m 700 mail"
        )
        if simulation is not None:
            await self._sandbox.fs.upload_file(simulation, ROOT + "/simulation.json")
        self._relay = asyncio.create_task(self._forward_requests())

    async def checked(self, command, timeout=220):
        result = await self._sandbox.process.exec(command, timeout=timeout)
        if result.exit_code:
            raise TauSessionFailure("Private Sierra worker failed")
        return result.result.strip()

    async def exchange(self, body):
        fs = self._sandbox.fs
        await fs.upload_file(json.dumps(body).encode(), ROOT + "/next")
        await self.checked(f"cd {ROOT} && mv next request")
        async with asyncio.timeout(850):
            while True:
                if self._relay.done():
                    raise TauSessionFailure("Customer relay stopped")
                ready = await self.checked(
                    f"cd {ROOT} || exit 1; for i in $(seq 1 40); do "
                    "test ! -e session-error || exit 1; "
                    "if test -f response; then echo ready; exit; fi; sleep .1; done"
                )
                if ready == "ready":
                    break
        raw = await fs.download_file(ROOT + "/response")
        await self.checked(f"rm {ROOT}/response")
        return json.loads(raw)

    async def _forward_requests(self):
        # Long polling uses the management API and works with a network-blocked sandbox.
        fs = self._sandbox.fs
        while True:
            result = await self._sandbox.process.exec(
                "cd /var/lib/tau3/mail && for i in $(seq 1 100); do "
                'for f in *.request; do if test -f "$f"; then echo "$f"; exit; fi; done; '
                "sleep .2; done",
                timeout=40,
            )
            name = result.result.strip()
            if not re.fullmatch(r"[a-f0-9]{32}\.request", name):
                continue
            path = ROOT + "/mail/" + name
            payload = json.loads(await fs.download_file(path))
            reply, evidence = await self._completion(payload)
            if evidence["role"] == "customer" and "completion" in reply:
                self._customer_seeds.append(evidence["seed"])
            with (self.trial_paths.trial_dir / "gateway-calls.jsonl").open("a") as stream:
                stream.write(json.dumps(evidence) + "\n")
            tmp = f"{ROOT}/mail/{uuid4().hex}.upload"
            await fs.upload_file(json.dumps(reply).encode(), tmp)
            await self._sandbox.process.exec(f"mv {tmp} {path[:-7]}reply && rm {path}")

    async def _completion(self, payload):
        role = payload["role"]
        options = payload["kwargs"].copy()
        requested = options.pop("model").removeprefix("openai/")
        meta = {"role": role, "requested": requested, "served": None, "seed": options.get("seed")}
        if role not in MODELS or requested != MODELS[role]:
            return {"error": "model unavailable"}, {**meta, "error": "model unavailable"}
        # Only native model-call fields cross the boundary. The sandbox cannot set a URL or headers.
        allowed = {"messages", "tools", "tool_choice", "temperature", "seed", "max_tokens"}
        retries = min(int(options.pop("num_retries", 3)), 3)
        if set(options) - allowed:
            return {"error": "unsupported request fields"}, {
                **meta,
                "error": "unsupported request fields",
            }
        try:
            if role not in self._clients:
                self._clients[role] = AsyncOpenAI(
                    api_key=os.environ[f"TAU_{role.upper()}_API_KEY"],
                    base_url=os.environ[f"TAU_{role.upper()}_BASE_URL"],
                    timeout=180,
                    max_retries=retries,
                )
            response = await self._clients[role].chat.completions.create(
                model=requested, **{k: v for k, v in options.items() if v is not None}
            )
            meta.update(
                served=response.model, usage=response.usage.model_dump() if response.usage else {}
            )
            return {"completion": response.model_dump(exclude_none=True)}, meta
        except Exception as exc:  # noqa: BLE001 - Never forward provider error bodies to the worker.
            reason = type(exc).__name__
            meta.update(error=reason, http_status=getattr(exc, "status_code", None))
            return {"error": reason}, meta

    async def stop(self, delete=True):
        try:
            if self._relay:
                self._relay.cancel()
                await asyncio.gather(self._relay, return_exceptions=True)
            for client in self._clients.values():
                await client.close()
        finally:
            try:
                await super().stop(delete=delete)
            finally:
                self._build.cleanup()


class TauDaytona(_DaytonaBase):
    """The shell can submit public turns, never a simulation or a reward."""

    options_model = TauDaytonaOptions

    def __init__(self, *, environment_dir, **kwargs):
        self._verifying = environment_dir.name == "tests"
        self._tests = environment_dir.parent / "tests"
        cfg = tomllib.loads((environment_dir.parent / "task.toml").read_text())
        if (
            cfg["verifier"].get("environment_mode") != "separate"
            or not (self._tests / "Dockerfile").is_file()
        ):
            raise ValueError("Regenerate the task with the isolated Tau adapter")
        self._domain = cfg["metadata"]["domain"]
        self._task = cfg["metadata"]["upstream_id"]
        self._digest = hashlib.sha256((self._tests / "task.json").read_bytes()).hexdigest()
        kwargs.setdefault("auto_snapshot", True)
        super().__init__(environment_dir=environment_dir, **kwargs)
        self._worker = None
        self._broker = None
        self._lock = asyncio.Lock()
        self._failure = None
        self._oracle = False
        self._submitted = False
        self._closed = False

    def _binding(self):
        return Binding(
            str(self.context_id or ""),
            self._domain,
            self._task,
            self.options.trial_number,
            self._digest,
        )

    async def start(self, force_build: bool):
        if self._verifying:
            snapshot = consume(self.trial_paths, self._binding())
            await super().start(force_build)
            await self.install(self._tests, snapshot)
            if snapshot is None:
                await self.checked(f"touch {ROOT}/no-submission")
            else:
                digest = hashlib.sha256(snapshot).hexdigest()
                await self.checked(
                    f"cd {ROOT} && echo '{digest}  simulation.json' | sha256sum -c -"
                )
            self._evidence("consumed", trial=str(self.context_id), submitted=snapshot is not None)
            await self.checked("install -d -m 700 /tests")
            for file in ("test.sh", "task.json"):
                await self._sandbox.fs.upload_file(
                    (self._tests / file).read_bytes(), "/tests/" + file
                )
            return
        await super().start(force_build)
        self._worker = _DaytonaBase(
            environment_dir=self._tests,
            environment_name=self.environment_name,
            session_id=self.session_id + "-sierra",
            trial_paths=self.trial_paths,
            task_env_config=self.task_env_config,
            network_policy=self._network_policy,
            auto_snapshot=True,
            labels=self._user_labels,
            enable_environment_dir_upload=False,
            logger=self.logger,
        )
        w = self._worker
        await w.start(force_build)
        if w._sandbox.id == self._sandbox.id:
            raise TauSessionFailure("Sierra requires its own sandbox")
        await w.install(self._tests)
        await w.checked(
            f"cd {ROOT} || exit 1; nohup /opt/tau/.venv/bin/python -I run.py serve "
            f"{shlex.quote(self._domain)} {self.options.trial_number} >session.log 2>&1 </dev/null & "
            "for i in $(seq 1 180); do test ! -e session-error || exit 1; "
            "if test -e ready; then exit 0; fi; sleep 1; done; exit 1"
        )
        await self._sandbox.fs.upload_file(
            Path(__file__).with_name("client.py").read_bytes(), "/usr/local/bin/tau-session"
        )
        await self.checked(
            "chmod 755 /usr/local/bin/tau-session && test ! -e /opt/tau && "
            "test ! -e /var/lib/tau3 && test ! -e /tests/task.json && test ! -e /solution/task.json"
        )
        reach = await self.exec("id -u && test -w /run/tau-public", user="solver")
        if reach.return_code or reach.stdout.strip() in ("", "0"):
            raise TauSessionFailure("No unprivileged session client")
        self._evidence(
            "ready", uid=reach.stdout.strip(), private_paths_protected=True, separate_worker=True
        )
        self._broker = asyncio.create_task(self._serve_public())

    def _evidence(self, status, **details):
        p = self.trial_paths.trial_dir
        if status == "ready":
            (p / "reach.json").write_text(json.dumps(details))
        with (p / "isolation.jsonl").open("a") as f:
            f.write(json.dumps({"phase": status, **details}) + "\n")

    async def download_dir(self, source_dir, target_dir):
        # Failed sessions retain their host evidence and private partial only.
        if self._failure is not None:
            if str(source_dir) in {"/logs/agent", "/logs/artifacts"}:
                return
            raise TauSessionFailure("This sandbox has been retired")
        await super().download_dir(source_dir, target_dir)

    async def upload_dir(self, source_dir, target_dir):
        if self._failure is not None:
            # Harbor mirrors logs back to the solver after it has been destroyed.
            if Path(source_dir) == self.trial_paths.agent_dir:
                return
            raise TauSessionFailure("This sandbox has been retired")
        if not self._verifying and str(target_dir) == "/tests":
            raise TauSessionFailure("Tests must run in a fresh environment")
        if not self._verifying and str(target_dir) == "/solution":
            # Only Harbor's host-side OracleAgent uploads this directory.
            if (
                hashlib.sha256((Path(source_dir) / "task.json").read_bytes()).hexdigest()
                != self._digest
            ):
                raise TauSessionFailure("Mismatched oracle reference")
            await self.checked("install -d -m 755 /solution")
            await self._sandbox.fs.upload_file(
                (Path(source_dir) / "solve.sh").read_bytes(), "/solution/solve.sh"
            )
            await self.checked("chmod 755 /solution/solve.sh")
            self._oracle = True
            return
        await super().upload_dir(source_dir, target_dir)

    async def exec(self, *args, **kwargs):
        if self._failure is not None:
            raise TauSessionFailure("Sierra session is no longer usable")
        try:
            result = await super().exec(*args, **kwargs)
        except Exception:
            if self._failure is not None:
                raise TauSessionFailure("Private session failed during the command") from None
            raise
        if self._failure is not None:
            raise TauSessionFailure("Sierra session is no longer usable")
        return result

    async def _dispatch(self, body):
        request = public_request(body, self._oracle)
        if request is None:
            return {"status": 2, "value": {"error": "invalid operation"}}
        if self._oracle:
            if request["op"] != "oracle" or self._submitted:
                raise TauSessionFailure("Unexpected operation during oracle")
            await self._worker.checked(
                f"cd {ROOT} && /opt/tau/.venv/bin/python -I run.py oracle "
                f"{shlex.quote(self._domain)} task.json simulation.json"
            )
            response = {"status": 0, "value": {"done": True}}
        else:
            response = await self._worker.exchange(request)
        if response["status"] == 0:
            self._submitted = True
        elif response["status"] not in (2, 4):
            raise TauSessionFailure("Private session rejected the exchange")
        return response

    async def _check_worker(self):
        if not self._worker or self._worker._relay.done():
            raise TauSessionFailure("Private worker disconnected")
        await self._worker.checked(
            f'cd {ROOT} && test ! -e session-error && kill -0 "$(cat ready)"'
        )

    async def _serve_public(self):
        # Only a fixed mailbox and a bounded, data-only message cross the boundary.
        # Never execute a command, follow a path or forward provider options from the shell.
        public = "/run/tau-public"
        try:
            while True:
                ready = await self.checked(
                    f"cd {public} || exit 1; for i in $(seq 1 50); do "
                    "if test -f request; then mv request pending && echo ready; exit; fi; "
                    "sleep .1; done"
                )
                if ready != "ready":
                    await self._check_worker()
                    continue
                async with self._lock:
                    if self._closed:
                        return
                    fs = self._sandbox.fs
                    raw = await fs.download_file(public + "/pending")
                    if len(raw) > 2 * 1024 * 1024:
                        raise TauSessionFailure("Oversized turn")
                    obj = json.loads(raw)
                    key = obj["id"]
                    if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{32}", key):
                        raise TauSessionFailure("Malformed turn envelope")
                    response = await self._dispatch(obj["body"])
                    tmp = f"{public}/{uuid4().hex}.tmp"
                    await fs.upload_file(json.dumps(response).encode(), tmp)
                    await self.checked(f"chmod 644 {tmp} && mv {tmp} {public}/{key}.reply")
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - Every broker failure retires the entire session.
            self._failure = type(exc).__name__
            self._evidence("invalid", error=self._failure)
            # The failure flag is on the host. A subsequent shell action cannot clear it.
            # Stop the shell even if its current command never polls the public client.
            await self._sandbox.delete()

    async def _freeze(self):
        async with self._lock:
            self._closed = True
            if (
                not self._broker
                or self._broker.done()
                or self._failure
                or not self._worker
                or self._worker._relay.done()
            ):
                raise TauSessionFailure("A failed or missing session cannot be graded")
            w = self._worker
            await self._check_worker()
            if self._oracle and not self._submitted:
                raise TauSessionFailure("Missing oracle submission")
            payload = None
            if self._submitted:
                payload = await w._sandbox.fs.download_file(ROOT + "/simulation.json")
                validate_snapshot(self._binding(), payload, w._customer_seeds, self._oracle)
                if not self._oracle and json.loads(payload)["termination_reason"] == "agent_error":
                    await self._preserve_partial(payload)
            if self._failure or self._broker.done() or w._relay.done():
                raise TauSessionFailure("Session closed while collecting the transcript")
            self._evidence(
                "sealed",
                trial=str(self.context_id),
                submitted=self._submitted,
                oracle=self._oracle,
                customer_calls=len(w._customer_seeds),
            )
            seal(self.trial_paths, self._binding(), payload)

    async def stop(self, delete=True):
        try:
            if not self._verifying and not self._closed:
                try:
                    if self._failure is not None:
                        self._closed = True  # Already invalidated. Never publish a record.
                    else:
                        await self._freeze()
                finally:
                    if self._broker:
                        self._broker.cancel()
                        await asyncio.gather(self._broker, return_exceptions=True)
                    if self._worker:
                        try:
                            if self._failure:
                                await self._preserve_partial()
                        finally:
                            await self._worker.stop(delete=delete or self._failure is not None)
            if self._verifying:
                path = self.trial_paths.trial_dir / "verifier" / "trajectory.json"
                if path.is_file():
                    path.chmod(0o600)
        finally:
            # The broker retires a failed session even in debugging mode.
            await super().stop(delete=delete or self._failure is not None)

    async def _preserve_partial(self, raw=None):
        trial = self.trial_paths.trial_dir
        directory = trial.parent / "tau3-attempts" / trial.name / uuid4().hex
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            if raw is None:
                raw = await self._worker._sandbox.fs.download_file(ROOT + "/simulation.json")
            write_trajectory(json.loads(raw), directory / "partial.json")
        except Exception as exc:  # noqa: BLE001 - Archiving must not mask the original failure.
            (directory / "no-snapshot.txt").write_text(type(exc).__name__)
