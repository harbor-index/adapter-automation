"""Build and parse instruction.md.

instruction.md = the original's system prompt for the item's language, the raw
query, and the original's two tool descriptions rewritten as shell commands,
plus one line that says where the answer goes. The custom agent recovers the
raw query from it with `parse_instruction`, so that it sends the same messages
as the original runner.
"""

from __future__ import annotations

from pathlib import Path

from .agent.original.prompt import (
    get_system_prompt,
    tools_api_description_en_map,
    tools_api_description_zh_map,
)

TEMPLATE_PATH = Path(__file__).parent / "task-template" / "instruction.md"
ANSWER_PATH = "/app/answer.md"
LANGUAGES = ("en", "zh")
TOOL_NAMES = ("search_global", "text_browser_view")

_TEXT = {
    "en": {
        "tools_header": "# Tools",
        "tools_intro": (
            "The two tools below are shell commands in this environment. "
            "Each command prints the tool's result."
        ),
        "params": "Parameters:",
        "example": "Example: ",
        "examples": {
            "search_global": 'search_global --query "your question"',
            "text_browser_view": (
                'text_browser_view --url "https://example.com/page" '
                '--description "what to find on the page"'
            ),
        },
        "answer_header": "# Answer",
        "answer": (
            "Write your final reply to the query above, in the output format "
            f"that it asks for, to the file `{ANSWER_PATH}`."
        ),
        "param_line": "- `--{name}` ({type}): {description}",
    },
    "zh": {
        "tools_header": "# 工具",
        "tools_intro": "下面两个工具是本环境中的 shell 命令。每个命令会打印工具的结果。",
        "params": "参数：",
        "example": "示例：",
        "examples": {
            "search_global": 'search_global --query "你的问题"',
            "text_browser_view": (
                'text_browser_view --url "https://example.com/page" '
                '--description "要在页面上获取的内容"'
            ),
        },
        "answer_header": "# 答案",
        "answer": (
            "请把你对上面问题的最终回复，按问题要求的输出格式，写入文件 "
            f"`{ANSWER_PATH}`。"
        ),
        "param_line": "- `--{name}`（{type}）：{description}",
    },
}


def _tool_maps(language: str) -> dict:
    if language == "zh":
        return tools_api_description_zh_map
    if language == "en":
        return tools_api_description_en_map
    raise ValueError(f"Unknown language {language}")


def tools_and_answer_section(language: str) -> str:
    text = _TEXT[language]
    maps = _tool_maps(language)
    parts = [text["tools_header"], text["tools_intro"]]
    for tool in TOOL_NAMES:
        function = maps[tool]["function"]
        params = function["parameters"]["properties"]
        lines = [
            text["param_line"].format(
                name=name, type=spec["type"], description=spec["description"]
            )
            for name, spec in params.items()
        ]
        parts.append(f"## {tool}")
        parts.append(function["description"])
        parts.append(text["params"] + "\n" + "\n".join(lines))
        parts.append(f"{text['example']}`{text['examples'][tool]}`")
    parts.append(text["answer_header"])
    parts.append(text["answer"])
    return "\n\n".join(parts)


def _prefix_suffix(language: str) -> tuple[str, str]:
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    head, tail = template.split("{query}")
    prefix = head.format(system_prompt=get_system_prompt(language))
    suffix = tail.format(tools_and_answer=tools_and_answer_section(language))
    return prefix, suffix


def render_instruction(language: str, query: str) -> str:
    prefix, suffix = _prefix_suffix(language)
    return prefix + query + suffix


def parse_instruction(instruction: str) -> tuple[str, str]:
    """Return (language, raw query) of an instruction made by render_instruction.

    Harbor may strip the outer whitespace of instruction.md; only the outer
    ends of the prefix and suffix are compared loosely.
    """
    for language in LANGUAGES:
        prefix, suffix = _prefix_suffix(language)
        p = prefix.lstrip()
        s = suffix.rstrip()
        text = instruction.lstrip().rstrip()
        if text.startswith(p) and text.endswith(s) and len(text) >= len(p) + len(s):
            # The query bytes between prefix and suffix are untouched.
            return language, text[len(p) : len(text) - len(s)]
    raise ValueError("instruction.md was not made by this adapter")
