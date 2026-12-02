"""Harbor's codex agent with codex's own sandbox for the agent's shell commands (parity runs).

Harbor starts `codex exec --dangerously-bypass-approvals-and-sandbox`, so the agent's shell
commands share the network with codex. The model endpoint must stay reachable, and Harbor
writes the model key into the sandbox for codex; an agent can then use the key to call other
models or web-search tools through the endpoint, which the original's solver (one model call)
could not. This class changes only that flag: codex runs its shell commands in its
workspace-write sandbox without network access. Codex itself still reaches the model.

Use: PYTHONPATH=<adapter>/src harbor run -a evoeval_autoadapter.codex_sandboxed:CodexSandboxed ...
"""

from harbor.agents.installed.codex import Codex

_BYPASS = "--dangerously-bypass-approvals-and-sandbox"
_SANDBOX = "--sandbox workspace-write -c sandbox_workspace_write.network_access=false"


class CodexSandboxed(Codex):
    async def exec_as_agent(self, environment, command, env=None, cwd=None, timeout_sec=None):
        if "codex exec" in command and _BYPASS in command:
            command = command.replace(_BYPASS, _SANDBOX)
        return await super().exec_as_agent(
            environment, command, env=env, cwd=cwd, timeout_sec=timeout_sec
        )
