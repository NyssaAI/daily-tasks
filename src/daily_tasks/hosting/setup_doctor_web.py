"""Responsibility: Serve the loopback-only Daily Tasks Setup & Doctor Local Web Console with CSRF and backups.
Public interface:
+-- SetupDoctorWebServer
|   +-- csrf_token
|   +-- host
|   +-- new(setup_tools, overrides, version, clock, port, vault_root)
|   +-- port
|   +-- start()
|   +-- stop()
|   `-- url
`-- WebConfigController
    +-- handle(action, vault_root, port)
    `-- new(setup_tools, overrides, version, clock)
"""

from __future__ import annotations

import difflib
import json
import secrets
import shutil
import threading
from collections.abc import Callable
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Final, final

from pydantic import JsonValue

from daily_tasks.hosting.profile_store import ProfileStore
from daily_tasks.hosting.resolve_runtime_root import resolve_runtime_root
from daily_tasks.hosting.setup_doctor_web_assets import render_web_console_html
from daily_tasks.hosting.setup_tools import SetupTools
from daily_tasks.hosting.types import ServerOverrides
from daily_tasks.hosting.vault_layout_resolver import VaultRegistry
from daily_tasks.transports.mcp.types import VaultSetupSpec

_LOOPBACK_HOST: Final = "127.0.0.1"
_CSRF_HEADER: Final = "X-Nyssa-Token"
_MAX_BODY_BYTES: Final = 65536


def _json_diff(before: str, after: str, label: str) -> str:
    diff_lines = difflib.unified_diff(
        before.splitlines(keepends=True),
        after.splitlines(keepends=True),
        fromfile=f"a/{label}",
        tofile=f"b/{label}",
    )
    return "".join(diff_lines)


def _create_rollback_backup(
    runtime_root: Path, store: ProfileStore, registry: VaultRegistry, clock: Callable[[], datetime]
) -> Path:
    backup_dir = runtime_root / "backups" / clock().strftime("%Y%m%dT%H%M%SZ")
    backup_dir.mkdir(parents=True, exist_ok=True)
    for src, rel_name in (
        (store.user_config_path, "config.json"),
        (registry.global_vaults_path, "vaults.json"),
        (registry.manifest_path, "config-manifest.json"),
    ):
        if src.is_file():
            shutil.copy2(src, backup_dir / rel_name)
    return backup_dir


def _opt_str_list(body: dict[str, JsonValue], key: str) -> list[str] | None:
    raw = body.get(key)
    return [s.strip() for s in raw if isinstance(s, str) and s.strip()] if isinstance(raw, list) else None


def _parse_spec(body: dict[str, JsonValue]) -> VaultSetupSpec:
    def _opt_str(key: str) -> str | None:
        raw = body.get(key)
        return raw.strip() if isinstance(raw, str) and raw.strip() else None

    raw_lookback = body.get("initial_lookback_days", 7)
    lookback = raw_lookback if isinstance(raw_lookback, int) and not isinstance(raw_lookback, bool) else 7
    raw_default = body.get("set_default_vault", True)
    return VaultSetupSpec(
        confirmed=True,
        scope=_opt_str("scope") or "vault",
        vault_root=_opt_str("vault_root"),
        user_name=_opt_str("user_name"),
        user_email=_opt_str("user_email"),
        timezone=_opt_str("timezone"),
        projects_root=_opt_str("projects_root"),
        daily_plans_relative=_opt_str("daily_plans_relative"),
        templates_dir=_opt_str("templates_dir"),
        standalone_sources=_opt_str_list(body, "standalone_sources"),
        disabled_sources=_opt_str_list(body, "disabled_sources"),
        initial_lookback_days=lookback,
        set_default_vault=raw_default if isinstance(raw_default, bool) else True,
    )


@final
class SetupDoctorWebServer:
    """Loopback-only `127.0.0.1` HTTP console serving Setup & Doctor with `X-Nyssa-Token` CSRF protection."""

    def __init__(
        self,
        setup_tools: SetupTools,
        overrides: ServerOverrides,
        version: str,
        clock: Callable[[], datetime],
        *,
        port: int = 0,
        vault_root: str | None = None,
    ) -> None:
        self._setup_tools, self._overrides, self._version, self._clock = setup_tools, overrides, version, clock
        self._vault_root, self._token = vault_root, secrets.token_urlsafe(24)
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._requested_port = port

    @property
    def host(self) -> str:
        return _LOOPBACK_HOST

    @property
    def port(self) -> int:
        return int(self._httpd.server_address[1]) if self._httpd is not None else self._requested_port

    @property
    def csrf_token(self) -> str:
        return self._token

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}/"

    def _runtime_root(self, store: ProfileStore) -> Path:
        rt = resolve_runtime_root(
            explicit=self._overrides.runtime_root, config_dir=store.user_dir, repo_root=self._overrides.repo_root
        )
        return rt.value if rt.ok else (store.user_dir / "runtime").resolve()

    def _preview_diff(self, body: dict[str, JsonValue]) -> dict[str, JsonValue]:
        store = ProfileStore(config_dir=self._overrides.config_dir, repo_root=self._overrides.repo_root)
        before_cfg = store.user_config_path.read_text(encoding="utf-8") if store.user_config_path.is_file() else "{}\n"
        spec = _parse_spec(body)
        proposed_obj: dict[str, JsonValue] = {
            "schema_version": 2,
            "user": {"name": spec.user_name or "", "email": spec.user_email or ""},
            "timezone": spec.timezone or "",
            "projectsRoot": spec.projects_root or "",
            "dailyPlansRelative": spec.daily_plans_relative or "",
            "templatesDir": spec.templates_dir or "",
            "defaultVaultRoot": spec.vault_root or "",
        }
        after_cfg = json.dumps(proposed_obj, indent=2, ensure_ascii=False) + "\n"
        return {"status": "ok", "diff": _json_diff(before_cfg, after_cfg, "config.json") or "(no changes)"}

    def _apply_config(self, body: dict[str, JsonValue]) -> tuple[int, dict[str, JsonValue]]:
        store = ProfileStore(config_dir=self._overrides.config_dir, repo_root=self._overrides.repo_root)
        registry = VaultRegistry(config_dir=store.user_dir, repo_root=self._overrides.repo_root)
        backup_dir = _create_rollback_backup(self._runtime_root(store), store, registry, self._clock)
        result = self._setup_tools.configure_vault(_parse_spec(body))
        code = HTTPStatus.OK if result.get("status") == "ok" else HTTPStatus.BAD_REQUEST
        return code, {**result, "backup_dir": backup_dir.as_posix()}

    def start(self) -> None:
        """Bind `127.0.0.1` and serve requests in a daemon thread."""
        if self._httpd is not None:
            return
        owner = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                _ = (format, args)

            def _send(self, code: int, body: bytes, content_type: str) -> None:
                self.send_response(code)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _send_json(self, code: int, payload: dict[str, JsonValue]) -> None:
                raw = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
                self._send(code, raw, "application/json; charset=utf-8")

            def do_GET(self) -> None:
                if self.path == "/":
                    page = render_web_console_html(csrf_token=owner._token, version=owner._version).encode("utf-8")
                    self._send(HTTPStatus.OK, page, "text/html; charset=utf-8")
                elif self.path == "/api/state":
                    self._send_json(HTTPStatus.OK, {"status": owner._setup_tools.setup_status(owner._vault_root)})
                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {"status": "error", "message": "Not found"})

            def do_POST(self) -> None:
                token = self.headers.get(_CSRF_HEADER, "")
                if not token or not secrets.compare_digest(token, owner._token):
                    self._send_json(
                        HTTPStatus.FORBIDDEN, {"status": "error", "message": f"Missing or invalid {_CSRF_HEADER}."}
                    )
                    return
                length = int(self.headers.get("Content-Length", "0"))
                if length < 0 or length > _MAX_BODY_BYTES:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"status": "error", "message": "Invalid body size."})
                    return
                try:
                    parsed = json.loads((self.rfile.read(length) if length else b"{}").decode("utf-8"))
                except ValueError:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"status": "error", "message": "Malformed JSON body."})
                    return
                if not isinstance(parsed, dict):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"status": "error", "message": "JSON object required."})
                    return
                if self.path == "/api/preview":
                    self._send_json(HTTPStatus.OK, owner._preview_diff(parsed))
                elif self.path == "/api/apply":
                    code, out = owner._apply_config(parsed)
                    self._send_json(code, out)
                elif self.path == "/api/stop":
                    self._send_json(HTTPStatus.OK, {"status": "ok", "message": "Stopping Local Web Console."})
                    threading.Thread(target=owner.stop, daemon=True).start()
                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {"status": "error", "message": "Not found"})

        self._httpd = ThreadingHTTPServer((_LOOPBACK_HOST, self._requested_port), _Handler)
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop the loopback HTTP server cleanly."""
        httpd = self._httpd
        self._httpd = None
        if httpd is not None:
            httpd.shutdown()
            httpd.server_close()


@final
class WebConfigController:
    """Manage the loopback `SetupDoctorWebServer` lifecycle for `daily_tasks_web_config`."""

    def __init__(
        self, setup_tools: SetupTools, overrides: ServerOverrides, version: str, clock: Callable[[], datetime]
    ) -> None:
        self._setup_tools, self._overrides, self._version, self._clock = setup_tools, overrides, version, clock
        self._active: SetupDoctorWebServer | None = None

    def handle(self, action: str, *, vault_root: str | None = None, port: int = 0) -> dict[str, JsonValue]:
        """Handle `'start'`, `'status'`, or `'stop'` actions for the Local Web Console."""
        if action == "status":
            running = self._active is not None
            return {
                "tool": "daily_tasks_web_config",
                "status": "ok",
                "message": "Local Web Console is running." if running else "Local Web Console is stopped.",
                "payload": {
                    "running": running,
                    "url": self._active.url if self._active else None,
                    "host": _LOOPBACK_HOST,
                    "port": self._active.port if self._active else None,
                },
            }
        if action == "stop":
            if self._active is not None:
                self._active.stop()
                self._active = None
            return {
                "tool": "daily_tasks_web_config",
                "status": "ok",
                "message": "Stopped Local Web Console.",
                "payload": {"running": False, "url": None},
            }
        if action == "start":
            if self._active is None:
                self._active = SetupDoctorWebServer(
                    self._setup_tools, self._overrides, self._version, self._clock, port=port, vault_root=vault_root
                )
                self._active.start()
            return {
                "tool": "daily_tasks_web_config",
                "status": "ok",
                "message": f"Local Web Console listening on {self._active.url}",
                "payload": {
                    "running": True,
                    "url": self._active.url,
                    "host": self._active.host,
                    "port": self._active.port,
                    "csrf_header": _CSRF_HEADER,
                },
            }
        return {
            "tool": "daily_tasks_web_config",
            "status": "error",
            "message": "Invalid action.",
            "code": "Validation",
            "payload": None,
        }
