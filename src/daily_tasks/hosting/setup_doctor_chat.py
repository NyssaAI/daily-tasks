"""Responsibility: Render Three-Scope Setup & Doctor GFM Markdown tables and platform-aware UI mode metadata.
Public interface:
+-- build_scope_checks(store, vault_root, runtime_root, repo_root, hygiene_errors)
+-- default_ui_mode(platform_name)
`-- render_chat_summary_markdown(payload)
"""

from __future__ import annotations

import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from pydantic import JsonValue

from daily_tasks.hosting.profile_store import ProfileStore
from daily_tasks.hosting.vault_layout_resolver import VaultDiagnostic, VaultRegistry


def default_ui_mode(platform_name: str | None = None) -> dict[str, JsonValue]:
    """Return platform-aware UI mode metadata (Linux defaults to `'chat'`, offering `'web'`)."""
    plat = platform_name if platform_name is not None else sys.platform
    is_linux = plat.startswith("linux")
    return {
        "default": "chat" if is_linux else "chat",
        "platform": plat,
        "available": ["chat", "web"],
        "web_offered": True,
    }


def build_scope_checks(
    store: ProfileStore,
    vault_root: Path | None,
    runtime_root: Path | None,
    repo_root: Path | None,
    hygiene_errors: Sequence[VaultDiagnostic],
) -> list[dict[str, JsonValue]]:
    """Build deterministic Three-Scope + Global runtime boundary check rows."""
    registry = VaultRegistry(config_dir=store.user_dir, repo_root=repo_root)
    checks: list[dict[str, JsonValue]] = [
        {
            "scope": "Global",
            "path": store.user_config_path.as_posix(),
            "status": "ok" if store.user_profile_path.is_file() else "missing",
            "detail": f"vaults registry: {registry.global_vaults_path.as_posix()}",
        },
        {
            "scope": "Project",
            "path": repo_root.as_posix() if repo_root is not None else "(none)",
            "status": "ok" if repo_root is not None else "optional",
            "detail": (
                registry.project_vaults_path.as_posix()
                if registry.project_vaults_path is not None
                else "No repo_root override active"
            ),
        },
        {
            "scope": "Vault",
            "path": vault_root.as_posix() if vault_root is not None else "(unbound)",
            "status": (
                "error"
                if hygiene_errors
                else ("ok" if vault_root is not None and vault_root.is_dir() else "missing")
            ),
            "detail": (
                "; ".join(f"{err.code}: {err.message}" for err in hygiene_errors)
                if hygiene_errors
                else "Pure user content (zero .nyssa-ai/ inside vault_root)"
            ),
        },
        {
            "scope": "Runtime",
            "path": runtime_root.as_posix() if runtime_root is not None else (store.user_dir / "runtime").as_posix(),
            "status": "ok",
            "detail": "Global mutable operational state (never inside vault_root or repo_root)",
        },
    ]
    return checks


def _escape_cell(value: object) -> str:
    text = str(value) if value is not None else "(unset)"
    return text.replace("|", "\\|").replace("\n", " ")


def _as_dict(value: JsonValue) -> Mapping[str, JsonValue]:
    return value if isinstance(value, dict) else {}


def _as_list(value: JsonValue) -> Sequence[JsonValue]:
    return value if isinstance(value, list) else ()


def render_chat_summary_markdown(payload: Mapping[str, JsonValue]) -> str:
    """Render organized GFM Markdown tables for Three-Scope, 4 Setup Gates, Vault Role Paths, and Connectors."""
    lines: list[str] = ["### Daily Tasks Setup & Doctor", ""]

    # Table 1: Three-Scope & Vault Layout
    lines.append("#### 1. Three-Scope & Vault Layout")
    lines.append("")
    lines.append("| Scope | Status | Path | Notes |")
    lines.append("| :--- | :--- | :--- | :--- |")
    scope_checks = _as_list(payload.get("scope_checks"))
    if scope_checks:
        for row in scope_checks:
            item = _as_dict(row)
            lines.append(
                f"| {_escape_cell(item.get('scope'))} "
                f"| {_escape_cell(item.get('status'))} "
                f"| `{_escape_cell(item.get('path'))}` "
                f"| {_escape_cell(item.get('detail'))} |"
            )
    else:
        lines.append(
            f"| Vault | unbound | `{_escape_cell(payload.get('vault_root', '(unbound)'))}` "
            "| Bind a vault_root to complete setup |"
        )
    lines.append("")

    # Table 2: 4 Setup Gates
    lines.append("#### 2. Four Setup Gates")
    lines.append("")
    lines.append("| Gate | Status |")
    lines.append("| :--- | :--- |")
    gates = _as_dict(payload.get("gates"))
    gate_labels = (
        ("mcp_server_live", "1. Live MCP Server"),
        ("schema_v2_profiles_valid", "2. Schema v2 Configuration"),
        ("templates_baseline_present", "3. Vault Templates Baseline"),
        ("sources_configured", "4. Communication Sources"),
    )
    for key, label in gate_labels:
        state = gates.get(key)
        badge = "PASS" if state is True else "MISSING"
        lines.append(f"| {label} | {badge} |")
    lines.append("")

    # Table 3: Vault Role Paths
    proposed = _as_dict(payload.get("proposed_settings"))
    lines.append("#### 3. Vault Role Paths")
    lines.append("")
    lines.append("| Role | Path | Preset / Source |")
    lines.append("| :--- | :--- | :--- |")
    preset = _escape_cell(payload.get("detected_layout", "standard"))
    layout_source = _escape_cell(payload.get("layout_source", f"preset:{preset}"))
    proj_val = _escape_cell(proposed.get("projects_root"))
    plans_val = _escape_cell(proposed.get("daily_plans_relative"))
    tpl_val = _escape_cell(proposed.get("templates_dir"))
    lines.append(f"| Projects (`projectsRoot`) | `{proj_val}` | {preset} ({layout_source}) |")
    lines.append(f"| Daily Plans (`dailyPlansRelative`) | `{plans_val}` | {preset} |")
    lines.append(f"| Templates (`templates_dir`) | `{tpl_val}` | {preset} |")
    lines.append("")

    # Table 4: Email/Chat Connectors
    lines.append("#### 4. Email & Chat Connectors")
    lines.append("")
    lines.append("| Channel | Mode | Details |")
    lines.append("| :--- | :--- | :--- |")
    sources = _as_dict(payload.get("sources_summary"))
    harness = _as_list(sources.get("harness_connections"))
    standalone = _as_list(sources.get("standalone_sources"))
    disabled = _as_list(sources.get("disabled_sources"))
    for entry in harness:
        conn = _as_dict(entry)
        lines.append(
            f"| {_escape_cell(conn.get('source'))} | Harness | via `{_escape_cell(conn.get('via'))}` |"
        )
    for src in standalone:
        lines.append(f"| {_escape_cell(src)} | Standalone | Read-only local connector |")
    for src in disabled:
        lines.append(f"| {_escape_cell(src)} | Disabled | Skipped during planning |")
    if not harness and not standalone and not disabled:
        lookback = _escape_cell(proposed.get("initial_lookback_days", 7))
        lines.append(f"| (unconfigured) | Pending | Initial lookback: {lookback} days |")
    lines.append("")

    warnings = _as_list(payload.get("folder_case_warnings"))
    if warnings:
        lines.append("#### Folder Case Warnings (`VAULT-FOLDER-CASE`)")
        lines.append("")
        lines.append("| Folder | Recommendation |")
        lines.append("| :--- | :--- |")
        for warn in warnings:
            item = _as_dict(warn)
            lines.append(f"| `{_escape_cell(item.get('path'))}` | {_escape_cell(item.get('message'))} |")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
