"""The catalog of tools an agent may be allowed to use.

There is deliberately no tool that can spend money, handle credentials, or create accounts:
those hard guardrails are enforced by absence, then re-checked on every action's arguments.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    title: str
    description: str
    parameters: dict[str, str]
    external_side_effects: bool


TOOL_CATALOG: dict[str, ToolSpec] = {
    spec.name: spec
    for spec in (
        ToolSpec(
            name="knowledge_search",
            title="Search knowledge base",
            description="Semantic search over this agent's own researched, cited knowledge.",
            parameters={"query": "What to look up"},
            external_side_effects=False,
        ),
        ToolSpec(
            name="web_search",
            title="Web search",
            description="Search the public web. Returns titles, URLs, and snippets.",
            parameters={"query": "Search query"},
            external_side_effects=False,
        ),
        ToolSpec(
            name="read_page",
            title="Read web page",
            description="Fetch a public page (robots.txt respected) and return its key content.",
            parameters={"url": "Absolute http(s) URL"},
            external_side_effects=False,
        ),
        ToolSpec(
            name="send_telegram_message",
            title="Send Telegram message",
            description="Send a message to the owner's linked Telegram chat.",
            parameters={"text": "Message text (plain text, up to 3500 characters)"},
            external_side_effects=True,
        ),
        ToolSpec(
            name="post_webhook",
            title="Post to webhook",
            description=(
                "POST a JSON message to an HTTPS webhook on a host listed in this agent's "
                "allowed action hosts (for example a Slack incoming webhook)."
            ),
            parameters={"url": "HTTPS webhook URL", "text": "Message text"},
            external_side_effects=True,
        ),
    )
}

READ_ONLY_TOOLS: frozenset[str] = frozenset(
    name for name, spec in TOOL_CATALOG.items() if not spec.external_side_effects
)
DEFAULT_TOOL_ALLOWLIST: tuple[str, ...] = (
    "knowledge_search",
    "web_search",
    "read_page",
    "send_telegram_message",
)


def is_external(tool: str) -> bool:
    spec = TOOL_CATALOG.get(tool)
    return spec is None or spec.external_side_effects
