"""Offline regression tests for the host-side adapter with Harbor 0.28.0."""

import asyncio
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import openai
import yaml
from harbor.environments.daytona import DaytonaEnvironment
from harbor.models.job.config import JobConfig
from harbor.models.trial.result import ExceptionInfo, TrialResult, VerifierResult
from harbor.trial.single_step import SingleStepTrial

from tau3_bench_autoadapter import JUDGE_MODEL
from tau3_bench_autoadapter.environment import MODELS, TauDaytona
from tau3_bench_autoadapter.retry import (
    InvalidReply,
    TauAgentError,
    TauModelFailure,
    TauSessionFailure,
    solver_retry_settings,
)
from tau3_bench_autoadapter.solver import TauAgent, _complete

ADAPTER = Path(__file__).resolve().parents[1]


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_jobs_skip_grading_failures_but_keep_real_zeros(self):
        for suffix in ("", "_parity"):
            path = ADAPTER / f"run_tau3-bench-autoadapter{suffix}.yaml"
            raw = yaml.safe_load(path.read_text())
            for key, value in solver_retry_settings().items():
                self.assertEqual(raw[key], value)
            job = JobConfig.model_validate(raw)
            zero = VerifierResult(rewards={"reward": 0.0})
            self.assertTrue(TrialResult.model_construct(verifier_result=zero).reward_valid)
            for error in (TauAgentError, TauModelFailure, TauSessionFailure, InvalidReply):
                info = ExceptionInfo.from_exception(
                    error(), override_error_policy=job.override_error_policy
                )
                self.assertEqual(
                    job.retry.is_retryable(info.exception_type), error is not TauAgentError
                )
                self.assertFalse(info.policy.should_grade)
                trial = TrialResult.model_construct(exception_info=info)
                await SingleStepTrial._run_verifier(SimpleNamespace(config=job, result=trial))
                self.assertIsNone(trial.verifier_result)
                trial.verifier_result = zero
                self.assertFalse(trial.reward_valid)

    async def test_provider_error_classes(self):
        for status in (400, 401, 403, 404, 408, 409, 422, 429, 503):
            request = httpx.Request("POST", "https://example.invalid")
            response = httpx.Response(status, request=request)
            err = openai.APIStatusError("private detail", response=response, body=None)
            client = MagicMock()
            create = AsyncMock(side_effect=err)
            client.with_options.return_value.chat.completions.create = create
            retry = status in {408, 409, 429, 503}
            with self.assertRaises(TauModelFailure if retry else TauAgentError) as caught:
                await _complete(client, "solver", {}, 3)
            self.assertNotIn("private detail", str(caught.exception))

    async def test_missing_credentials(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, TAU_SOLVER_API_KEY=""):
            agent = TauAgent(logs_dir=Path(tmp))
            env = AsyncMock()
            with self.assertRaises(TauAgentError):
                await agent.run("", env, None)
            env.exec.assert_not_awaited()

    async def test_unclassified_host_failure_and_cancellation(self):
        with TemporaryDirectory() as tmp:
            agent = TauAgent(logs_dir=Path(tmp))
            for exc, expected in (
                (RuntimeError("unknown"), TauAgentError),
                (asyncio.CancelledError(), asyncio.CancelledError),
            ):
                with patch.object(agent, "_run_session", side_effect=exc):
                    with self.assertRaises(expected):
                        await agent.run("", None, None)

    async def test_staging_and_session_status(self):
        for codes, error in (
            ([1], TauSessionFailure),
            ([0, 2], TauSessionFailure),
            ([0, 3], TauSessionFailure),
            ([0, 4], InvalidReply),
            ([0, 127], TauSessionFailure),
        ):
            replies = [SimpleNamespace(return_code=c) for c in codes]
            env = SimpleNamespace(exec=AsyncMock(side_effect=replies))
            with self.assertRaises(error):
                await TauAgent._exchange(None, env, "/unused", "/tmp", {"revision": 1})

    async def test_judge_allowlist(self):
        self.assertEqual(MODELS["judge"], JUDGE_MODEL)
        reply, _ = await TauDaytona._completion(
            None, {"role": "judge", "kwargs": {"model": "openai/other"}}
        )
        self.assertIn("error", reply)

    async def test_debug_retention_and_failure_cleanup(self):
        for delete, failed in ((True, False), (False, False), (False, True)):
            env = object.__new__(TauDaytona)
            env._verifying = env._closed = False
            env._failure = "lost session" if failed else None
            env._relay = env._broker = None
            env._worker = AsyncMock()
            env._freeze = env._preserve_partial = AsyncMock()
            env._clients = {}
            env._build = MagicMock()
            with patch.object(DaytonaEnvironment, "stop", new_callable=AsyncMock) as stop:
                await env.stop(delete=delete)
            env._worker.stop.assert_awaited_once_with(delete=delete or failed)
            stop.assert_awaited_once_with(delete=delete or failed)
