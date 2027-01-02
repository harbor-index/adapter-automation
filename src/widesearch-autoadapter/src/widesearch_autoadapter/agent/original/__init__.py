"""Copy of the WideSearch agent loop (ByteDance-Seed/WideSearch at 9825ba7).

Files: agent.py, memory.py, schema.py, prompt.py (src/agent/), run.py
(src/agent/run.py), llm.py and config.py (src/utils/, with the parity fork's
OpenAI-compatible client and model entries). Changes for Harbor are marked
"Harbor copy" in the code: imports, logging, the model call in a worker thread,
token-usage records, and tools passed in by the Harbor agent.
"""
