{{INSTRUCTION}}

Use `tau-session state` to read the conversation and available tools. For each turn, send an assistant message by passing JSON on standard input to `tau-session act`, with fields `revision` (from the latest state) and `action` (an assistant message with content or OpenAI-format tool calls). Continue until the session reports `done`. The session records your conversation and tool calls.
