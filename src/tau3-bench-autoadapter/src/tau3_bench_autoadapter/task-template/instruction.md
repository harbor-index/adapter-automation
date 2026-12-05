Work as the customer service agent for the {domain} domain. Start the conversation with this command.

```sh
tau-chat start {domain} {task_id}
```

Follow the domain policy below. To revisit it and the simulator's instructions during any active turn, use `tau-chat policy`. Use `--page N` to navigate, or save the text with `tau-chat policy --all > /workspace/policy.txt` to search it.

The opening includes the available assistant tools, their arguments and the customer's message. Use `tau-chat tools` in the terminal to revisit the definitions or `tau-chat describe TOOL` to inspect one tool. Both support `--page N` and `--all`. To save all definitions, use `tau-chat tools --schemas --all > /workspace/tools.json`.

Send each customer message as literal text on standard input. Keep the quotes around the opening delimiter so punctuation and amounts reach the customer exactly as written.

```sh
tau-chat say <<'TAU_MESSAGE'
Write your message here.
TAU_MESSAGE
```

Use `tau-chat call TOOL '{"argument":"value"}'` to call an offered tool. If the policy permits several tool calls in one turn, `tau-chat turn '{"calls":[{"name":"TOOL","arguments":{}},{"name":"OTHER_TOOL","arguments":{}}]}'` preserves that grouping. Send customer-facing text in a separate turn. Check each tool result. If its arguments are rejected, correct that call before retrying it.

Send completion notices and transfers through `tau-chat say` too. Read the returned customer reply and continue the conversation until the runtime reports `"finished": true`. If a command is interrupted, use `tau-chat resume` to read the latest reply. Use `tau-chat status` to see the session state and the step and error limits.

{device_guidance}## Domain policy

