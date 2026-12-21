"""Hosting composition root, Three-Scope settings resolution (`vault_root` & `runtime_root`), and setup tools."""

from daily_tasks.hosting.compose_mcp_server import compose_mcp_server
from daily_tasks.hosting.detect_host_timezone import detect_host_timezone, valid_iana_timezone
from daily_tasks.hosting.inspect_setup_status import build_sources_config, inspect_setup_status
from daily_tasks.hosting.new_uuid7 import new_uuid7
from daily_tasks.hosting.profile_store import LEGACY_PROFILE_FILENAME, USER_CONFIG_FILENAME, ProfileStore
from daily_tasks.hosting.record_usage_event import (
    USAGE_EVENTS_RELATIVE_PATH,
    extract_telemetry_enabled,
    record_usage_event,
)
from daily_tasks.hosting.resolve_runtime_root import (
    RUNTIME_ROOT_ENV_VAR,
    is_agent_runtime_root,
    resolve_runtime_root,
)
from daily_tasks.hosting.resolve_server_settings import (
    DEFAULT_DAILY_PLANS_RELATIVE,
    DEFAULT_PROJECTS_ROOT,
    resolve_default_vault_root,
    resolve_server_settings,
)
from daily_tasks.hosting.secret_tools import SecretTools
from daily_tasks.hosting.setup_doctor_chat import (
    build_scope_checks,
    default_ui_mode,
    render_chat_summary_markdown,
)
from daily_tasks.hosting.setup_doctor_web import SetupDoctorWebServer, WebConfigController
from daily_tasks.hosting.setup_tools import SetupTools
from daily_tasks.hosting.types import ServerOverrides, ServerSettings
from daily_tasks.hosting.vault_collaborator_resolver import VaultCollaboratorResolver
from daily_tasks.hosting.vault_layout_resolver import (
    PARA_DAILY_PLANS_RELATIVE,
    PARA_PROJECTS_ROOT,
    PARA_TEMPLATES_DIR,
    STANDARD_DAILY_PLANS_RELATIVE,
    STANDARD_PROJECTS_ROOT,
    STANDARD_TEMPLATES_DIR,
    VaultDiagnostic,
    VaultLayout,
    VaultRegistry,
    VaultRoles,
    check_vault_hygiene,
    detect_vault_preset,
    nyssa_home_dir,
    resolve_vault_layout,
)
from daily_tasks.hosting.vault_reader_markdown import VaultReaderMarkdown

__all__ = [
    "DEFAULT_DAILY_PLANS_RELATIVE",
    "DEFAULT_PROJECTS_ROOT",
    "LEGACY_PROFILE_FILENAME",
    "PARA_DAILY_PLANS_RELATIVE",
    "PARA_PROJECTS_ROOT",
    "PARA_TEMPLATES_DIR",
    "ProfileStore",
    "RUNTIME_ROOT_ENV_VAR",
    "STANDARD_DAILY_PLANS_RELATIVE",
    "STANDARD_PROJECTS_ROOT",
    "STANDARD_TEMPLATES_DIR",
    "SecretTools",
    "ServerOverrides",
    "ServerSettings",
    "SetupDoctorWebServer",
    "SetupTools",
    "USAGE_EVENTS_RELATIVE_PATH",
    "USER_CONFIG_FILENAME",
    "VaultCollaboratorResolver",
    "VaultDiagnostic",
    "VaultLayout",
    "VaultReaderMarkdown",
    "VaultRegistry",
    "VaultRoles",
    "WebConfigController",
    "build_scope_checks",
    "build_sources_config",
    "check_vault_hygiene",
    "compose_mcp_server",
    "default_ui_mode",
    "detect_host_timezone",
    "detect_vault_preset",
    "extract_telemetry_enabled",
    "inspect_setup_status",
    "is_agent_runtime_root",
    "new_uuid7",
    "nyssa_home_dir",
    "record_usage_event",
    "render_chat_summary_markdown",
    "resolve_default_vault_root",
    "resolve_runtime_root",
    "resolve_server_settings",
    "resolve_vault_layout",
    "valid_iana_timezone",
]
