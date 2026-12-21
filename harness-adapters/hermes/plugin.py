"""Responsibility: Register bundled Daily Tasks skills and universal NyssaAI baseline instructions in Hermes Agent.
Public interface:
`-- register(ctx)
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Protocol


class _HermesPluginContext(Protocol):
    """Subset of the Hermes plugin registration context used to register skills."""

    def register_skill(self, name: str, path: Path) -> None:
        """Register one skill directory entrypoint with Hermes."""


def _resolve_plugin_root() -> Path:
    here = Path(__file__).resolve().parent
    return here if (here / "skills").is_dir() else here.parents[1]


def _strip_frontmatter(text: str) -> str:
    match = re.match(r"\A---\r?\n.*?\r?\n---\r?\n*", text, re.S)
    return text[match.end() :].strip() if match else text.strip()


def _baseline_prompt(_session_info: Any = None) -> str:
    baseline = _resolve_plugin_root() / "rules" / "nyssa-baseline.md"
    if not baseline.is_file():
        return ""
    return _strip_frontmatter(baseline.read_text(encoding="utf-8-sig"))


def register(ctx: _HermesPluginContext) -> None:
    """Register every bundled `skills/*/SKILL.md` entrypoint and the universal NyssaAI baseline rule."""
    plugin_root = _resolve_plugin_root()
    for skill in sorted((plugin_root / "skills").glob("*/SKILL.md")):
        ctx.register_skill(skill.parent.name, skill)
    reg_section = getattr(ctx, "register_system_prompt_section", None)
    if callable(reg_section) and (plugin_root / "rules" / "nyssa-baseline.md").is_file():
        reg_section("nyssa.baseline", _baseline_prompt, position="after_memory", max_chars=4000)
