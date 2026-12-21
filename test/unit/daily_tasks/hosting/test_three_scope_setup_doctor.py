"""Responsibility: Verify Three-Scope vault layout resolution, chat tables, and loopback web console CSRF/apply.
Public interface:
+-- test_cli_doctor_and_chat_subcommands_render_markdown_and_json(tmp_path)
+-- test_configure_vault_lockstep_writes_config_and_shared_vaults_preserving_manifest(tmp_path)
+-- test_setup_status_proposes_standard_non_para_and_renders_four_gfm_tables(tmp_path)
+-- test_setup_doctor_web_enforces_csrf_preview_diff_and_rollback_backup_apply(tmp_path)
`-- test_vault_layout_resolver_four_layer_precedence_and_hygiene_checks(tmp_path)
"""

from __future__ import annotations

import io
import json
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from nyssa_ai_result import Ok

from daily_tasks.cli import cli
from daily_tasks.hosting import (
    PARA_DAILY_PLANS_RELATIVE,
    PARA_PROJECTS_ROOT,
    PARA_TEMPLATES_DIR,
    STANDARD_DAILY_PLANS_RELATIVE,
    STANDARD_PROJECTS_ROOT,
    STANDARD_TEMPLATES_DIR,
    ServerOverrides,
    SetupDoctorWebServer,
    SetupTools,
    VaultRegistry,
    check_vault_hygiene,
    resolve_vault_layout,
)
from daily_tasks.transports.mcp import VaultSetupSpec

_NOW = datetime(2026, 12, 21, 14, 30, tzinfo=UTC)


def _http_request(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: dict[str, object] | None = None,
) -> tuple[int, dict[str, str], str]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = Request(url, data=data, method=method, headers=headers or {})
    try:
        with urlopen(req, timeout=5) as resp:
            return resp.status, dict(resp.headers.items()), resp.read().decode("utf-8")
    except HTTPError as exc:
        return exc.code, dict(exc.headers.items()), exc.read().decode("utf-8")


def test_vault_layout_resolver_four_layer_precedence_and_hygiene_checks(tmp_path: Path) -> None:
    config_dir = tmp_path / "home" / ".nyssa-ai" / "daily-tasks"
    repo_root = tmp_path / "repo"
    vault = (tmp_path / "plain-vault").resolve()
    (vault / "My Notes" / "Sub Folder").mkdir(parents=True)
    (vault / "projects" / "2026.12.21-valid-slug").mkdir(parents=True)
    (vault / ".nyssa-ai").mkdir(parents=True)

    # Hygiene: VAULT-NYSSA-POLLUTION error + VAULT-FOLDER-CASE warnings (valid dated slug ignored)
    errors, warnings = check_vault_hygiene(vault)
    assert [e.code for e in errors] == ["VAULT-NYSSA-POLLUTION"]
    warn_paths = [w.path for w in warnings]
    assert "My Notes" in warn_paths
    assert "My Notes/Sub Folder" in warn_paths
    assert all("2026.12.21-valid-slug" not in p for p in warn_paths)

    # Layer 4: Standard non-PARA preset
    l4 = resolve_vault_layout(vault, config_dir=config_dir, repo_root=repo_root)
    assert isinstance(l4, Ok)
    assert l4.value.preset == "standard"
    assert l4.value.roles.projects_root == STANDARD_PROJECTS_ROOT
    assert l4.value.roles.daily_plans_relative == STANDARD_DAILY_PLANS_RELATIVE
    assert l4.value.roles.templates_dir == STANDARD_TEMPLATES_DIR

    # Layer 3: Global ~/.nyssa-ai/shared/vaults.json overrides preset
    reg = VaultRegistry(config_dir=config_dir, repo_root=repo_root)
    reg.global_vaults_path.parent.mkdir(parents=True, exist_ok=True)
    reg.global_vaults_path.write_text(
        json.dumps(
            {
                "defaultVaultRoot": {"value": vault.as_posix()},
                "vaults": {
                    "value": {
                        vault.as_posix(): {
                            "preset": "custom",
                            "projectsRoot": "global-projects",
                            "dailyPlansRelative": "global-plans",
                            "templatesDir": "./global-tpl",
                        }
                    },
                    "json": True,
                },
            }
        ),
        encoding="utf-8",
    )
    l3 = resolve_vault_layout(vault, config_dir=config_dir, repo_root=repo_root)
    assert isinstance(l3, Ok) and l3.value.roles.projects_root == "global-projects"
    assert l3.value.source == "global-vaults"

    # Layer 2: Project <repo_root>/.nyssa-ai/vaults.json overrides Global
    assert reg.project_vaults_path is not None
    reg.project_vaults_path.parent.mkdir(parents=True, exist_ok=True)
    reg.project_vaults_path.write_text(
        json.dumps(
            {
                "vaults": {
                    "value": {vault.as_posix(): {"projectsRoot": "project-projects"}},
                    "json": True,
                }
            }
        ),
        encoding="utf-8",
    )
    l2 = resolve_vault_layout(vault, config_dir=config_dir, repo_root=repo_root)
    assert isinstance(l2, Ok) and l2.value.roles.projects_root == "project-projects"
    assert l2.value.roles.daily_plans_relative == "global-plans"
    assert l2.value.source == "project-vaults"

    # Layer 1: Explicit argument overrides Project
    l1 = resolve_vault_layout(vault, config_dir=config_dir, repo_root=repo_root, explicit_projects="explicit-proj")
    assert isinstance(l1, Ok) and l1.value.roles.projects_root == "explicit-proj"
    assert l1.value.source == "explicit"


def test_configure_vault_lockstep_writes_config_and_shared_vaults_preserving_manifest(tmp_path: Path) -> None:
    nyssa_root = tmp_path / "home" / ".nyssa-ai"
    config_dir = nyssa_root / "daily-tasks"
    nyssa_root.mkdir(parents=True)
    manifest_path = nyssa_root / "config-manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "version": 1,
                "configurationDirectory": nyssa_root.as_posix(),
                "lockTimeoutMs": 5000,
                "keyVaults": {"bws": {"kind": "bitwarden-secrets"}},
                "namespaceRegistry": {"existing": "./shared/existing.json"},
                "applications": {"other-app": {"sharedNamespaces": ["existing"]}},
            }
        ),
        encoding="utf-8",
    )

    non_para_vault = (tmp_path / "standard-vault").resolve()
    non_para_vault.mkdir()
    tools = SetupTools(ServerOverrides(config_dir=config_dir), lambda: _NOW)
    res = tools.configure_vault(
        VaultSetupSpec(
            confirmed=True,
            vault_root=str(non_para_vault),
            user_name="Alex",
            user_email="alex@example.com",
            timezone="America/Chicago",
            disabled_sources=["gmail", "slack"],
        )
    )
    assert res["status"] == "ok"
    assert (config_dir / "config.json").is_file()

    # Check shared/vaults.json envelope
    vaults_doc = json.loads((nyssa_root / "shared" / "vaults.json").read_text(encoding="utf-8"))
    assert vaults_doc["defaultVaultRoot"] == {"value": non_para_vault.as_posix()}
    assert vaults_doc["vaults"]["json"] is True
    entry = vaults_doc["vaults"]["value"][non_para_vault.as_posix()]
    assert entry["preset"] == "standard"
    assert entry["projectsRoot"] == STANDARD_PROJECTS_ROOT
    assert entry["dailyPlansRelative"] == STANDARD_DAILY_PLANS_RELATIVE
    assert entry["templatesDir"] == STANDARD_TEMPLATES_DIR

    # Check config-manifest.json preserved fields and registered vaults namespace
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["version"] == 1
    assert manifest["configurationDirectory"] == nyssa_root.as_posix()
    assert manifest["lockTimeoutMs"] == 5000
    assert manifest["keyVaults"] == {"bws": {"kind": "bitwarden-secrets"}}
    assert manifest["namespaceRegistry"]["existing"] == "./shared/existing.json"
    assert manifest["namespaceRegistry"]["vaults"] == "./shared/vaults.json"
    assert "vaults" in manifest["applications"]["daily-tasks"]["sharedNamespaces"]


def test_setup_status_proposes_standard_non_para_and_renders_four_gfm_tables(tmp_path: Path) -> None:
    config_dir = tmp_path / "home" / ".nyssa-ai" / "daily-tasks"
    vault = tmp_path / "notes-vault"
    (vault / "Bad Folder").mkdir(parents=True)
    tools = SetupTools(ServerOverrides(config_dir=config_dir), lambda: _NOW)

    status = tools.setup_status(vault_root=str(vault))
    assert status["status"] == "ok"
    payload = status["payload"]
    assert isinstance(payload, dict)
    assert payload["detected_layout"] == "standard"
    proposed = payload["proposed_settings"]
    assert isinstance(proposed, dict)
    assert proposed["projects_root"] == STANDARD_PROJECTS_ROOT
    assert proposed["daily_plans_relative"] == STANDARD_DAILY_PLANS_RELATIVE
    assert proposed["templates_dir"] == STANDARD_TEMPLATES_DIR

    ui_mode = payload["ui_mode"]
    assert isinstance(ui_mode, dict)
    assert ui_mode["default"] == "chat"
    assert ui_mode["web_offered"] is True
    assert isinstance(payload["scope_checks"], list) and len(payload["scope_checks"]) == 4
    warnings = payload["folder_case_warnings"]
    assert isinstance(warnings, list) and any(
        isinstance(w, dict) and w.get("code") == "VAULT-FOLDER-CASE" for w in warnings
    )

    md = payload["chat_summary_markdown"]
    assert isinstance(md, str)
    assert "#### 1. Three-Scope & Vault Layout" in md
    assert "#### 2. Four Setup Gates" in md
    assert "#### 3. Vault Role Paths" in md
    assert "#### 4. Email & Chat Connectors" in md
    assert "VAULT-FOLDER-CASE" in md

    # PARA vault proposes PARA paths
    para_vault = tmp_path / "para-vault"
    (para_vault / "1-projects").mkdir(parents=True)
    para_status = tools.setup_status(vault_root=str(para_vault))
    para_payload = para_status["payload"]
    assert isinstance(para_payload, dict)
    para_prop = para_payload["proposed_settings"]
    assert isinstance(para_prop, dict)
    assert para_prop["projects_root"] == PARA_PROJECTS_ROOT
    assert para_prop["daily_plans_relative"] == PARA_DAILY_PLANS_RELATIVE
    assert para_prop["templates_dir"] == PARA_TEMPLATES_DIR


def test_setup_doctor_web_enforces_csrf_preview_diff_and_rollback_backup_apply(tmp_path: Path) -> None:
    config_dir = tmp_path / "home" / ".nyssa-ai" / "daily-tasks"
    runtime_root = tmp_path / "runtime"
    vault = tmp_path / "web-vault"
    vault.mkdir()
    overrides = ServerOverrides(config_dir=config_dir, runtime_root=runtime_root)
    tools = SetupTools(overrides, lambda: _NOW, plugin_version="0.13.0")
    server = SetupDoctorWebServer(tools, overrides, "0.13.0", lambda: _NOW, port=0, vault_root=str(vault))
    server.start()
    try:
        assert server.host == "127.0.0.1"
        assert server.port > 0

        code, headers, html_body = _http_request(server.url)
        assert code == 200
        assert "Access-Control-Allow-Origin" not in headers
        assert "#CC0000" in html_body
        assert "X-Nyssa-Token" in html_body

        st_code, st_headers, st_body = _http_request(f"{server.url}api/state")
        assert st_code == 200
        assert "Access-Control-Allow-Origin" not in st_headers
        assert json.loads(st_body)["status"]["status"] == "ok"

        # Missing or wrong CSRF token -> 403 Forbidden
        no_tok, _, _ = _http_request(f"{server.url}api/preview", method="POST", body={})
        bad_tok, _, _ = _http_request(
            f"{server.url}api/preview", method="POST", headers={"X-Nyssa-Token": "wrong"}, body={}
        )
        assert no_tok == 403
        assert bad_tok == 403

        # Valid token: preview returns diff without writing config.json
        valid_headers = {"Content-Type": "application/json", "X-Nyssa-Token": server.csrf_token}
        form_body: dict[str, object] = {
            "vault_root": str(vault),
            "user_name": "Web User",
            "user_email": "web@example.com",
            "timezone": "America/Chicago",
            "disabled_sources": ["gmail", "slack"],
        }
        p_code, _, p_body = _http_request(
            f"{server.url}api/preview", method="POST", headers=valid_headers, body=form_body
        )
        assert p_code == 200
        assert "config.json" in json.loads(p_body)["diff"]
        assert not (config_dir / "config.json").exists()

        # Valid token: apply creates rollback backup under <runtime_root>/backups/ and writes config.json
        a_code, _, a_body = _http_request(
            f"{server.url}api/apply", method="POST", headers=valid_headers, body=form_body
        )
        assert a_code == 200
        applied = json.loads(a_body)
        assert applied["status"] == "ok"
        backup_dir = Path(applied["backup_dir"])
        assert backup_dir.is_dir()
        assert backup_dir.is_relative_to(runtime_root / "backups")
        assert (config_dir / "config.json").is_file()
    finally:
        server.stop()

    # Also test SetupTools.web_config lifecycle (start -> status -> stop)
    started = tools.web_config("start", vault_root=str(vault), port=0)
    assert started["status"] == "ok"
    st_payload = started["payload"]
    assert isinstance(st_payload, dict) and st_payload["running"] is True
    try:
        checked = tools.web_config("status")
        chk_payload = checked["payload"]
        assert isinstance(chk_payload, dict) and chk_payload["running"] is True
    finally:
        stopped = tools.web_config("stop")
        stp_payload = stopped["payload"]
        assert isinstance(stp_payload, dict) and stp_payload["running"] is False


def test_cli_doctor_and_chat_subcommands_render_markdown_and_json(tmp_path: Path) -> None:
    config_dir = tmp_path / "home" / ".nyssa-ai" / "daily-tasks"
    vault = tmp_path / "cli-vault"
    vault.mkdir()

    out_md = io.StringIO()
    code_md = cli(["doctor", "--config-dir", str(config_dir), "--vault-root", str(vault)], environ={}, stdout=out_md)
    assert code_md == 0
    assert "### Daily Tasks Setup & Doctor" in out_md.getvalue()

    out_json = io.StringIO()
    code_json = cli(
        ["chat", "--json", "--config-dir", str(config_dir), "--vault-root", str(vault)], environ={}, stdout=out_json
    )
    assert code_json == 0
    parsed = json.loads(out_json.getvalue())
    assert parsed["status"] == "ok"
    assert parsed["payload"]["detected_layout"] == "standard"
