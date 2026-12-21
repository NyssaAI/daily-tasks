"""Responsibility: Resolve Three-Scope vault layout presets, shared vaults.json registry, and vault diagnostics.
Public interface:
+-- PARA_DAILY_PLANS_RELATIVE
+-- PARA_PROJECTS_ROOT
+-- PARA_TEMPLATES_DIR
+-- STANDARD_DAILY_PLANS_RELATIVE
+-- STANDARD_PROJECTS_ROOT
+-- STANDARD_TEMPLATES_DIR
+-- VaultDiagnostic
+-- VaultLayout
+-- VaultRegistry
+-- VaultRoles
+-- check_vault_hygiene(vault_root)
+-- detect_vault_preset(vault_root)
+-- nyssa_home_dir(config_dir)
`-- resolve_vault_layout(vault_root, config_dir, repo_root, profile, explicit_projects, explicit_plans)
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final, final

from nyssa_ai_result import ErrorCategory, Result, fail, ok
from pydantic import JsonValue

PARA_PROJECTS_ROOT: Final = "1-projects"
PARA_DAILY_PLANS_RELATIVE: Final = "2-areas/daily-plans"
PARA_TEMPLATES_DIR: Final = "./3-resources/templates"
STANDARD_PROJECTS_ROOT: Final = "projects"
STANDARD_DAILY_PLANS_RELATIVE: Final = "daily-plans"
STANDARD_TEMPLATES_DIR: Final = "./templates"

_PARA_MARKERS: Final[tuple[str, ...]] = ("1-projects", "2-areas", "3-resources")
_KEBAB_RE: Final = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_DATED_KEBAB_RE: Final = re.compile(r"^\d{4}\.\d{2}\.\d{2}-[a-z0-9]+(?:-[a-z0-9]+)*$")
_APP_NAME: Final = "daily-tasks"


@dataclass(frozen=True, slots=True, kw_only=True)
class VaultRoles:
    projects_root: str
    daily_plans_relative: str
    templates_dir: str

@dataclass(frozen=True, slots=True, kw_only=True)
class VaultLayout:
    preset: str
    roles: VaultRoles
    source: str

@dataclass(frozen=True, slots=True, kw_only=True)
class VaultDiagnostic:
    code: str
    severity: str
    path: str
    message: str


def nyssa_home_dir(config_dir: Path | None = None) -> Path:
    """Resolve `~/.nyssa-ai` from an optional app-scoped `config_dir` without escaping test sandboxes."""
    if config_dir is None:
        return (Path.home() / ".nyssa-ai").resolve()
    resolved = config_dir.expanduser().resolve()
    return resolved.parent if (resolved.name == _APP_NAME and resolved.parent.name == ".nyssa-ai") else resolved


def detect_vault_preset(vault_root: Path) -> str:
    """Return `'para'` when PARA marker directories exist in `vault_root`, else `'standard'`."""
    return "para" if any((vault_root / m).is_dir() for m in _PARA_MARKERS) else "standard"


_PRESET_MAP: Final[dict[str, tuple[str, str, str]]] = {
    "para": (PARA_PROJECTS_ROOT, PARA_DAILY_PLANS_RELATIVE, PARA_TEMPLATES_DIR),
    "standard": (STANDARD_PROJECTS_ROOT, STANDARD_DAILY_PLANS_RELATIVE, STANDARD_TEMPLATES_DIR),
}


def _preset_roles(preset: str) -> VaultRoles:
    proj, plans, tpl = _PRESET_MAP.get(preset, _PRESET_MAP["standard"])
    return VaultRoles(projects_root=proj, daily_plans_relative=plans, templates_dir=tpl)


def _is_kebab(name: str) -> bool:
    return bool(_KEBAB_RE.match(name) or _DATED_KEBAB_RE.match(name))


def _scan_dirs(directory: Path) -> list[Path]:
    try:
        items = sorted(directory.iterdir(), key=lambda x: x.name)
    except OSError:
        return []
    return [p for p in items if p.is_dir() and not p.is_symlink() and not p.name.startswith(".")]


def _warn_case(path: str, detail: str) -> VaultDiagnostic:
    return VaultDiagnostic(code="VAULT-FOLDER-CASE", severity="warning", path=path, message=detail)


def check_vault_hygiene(vault_root: Path) -> tuple[list[VaultDiagnostic], list[VaultDiagnostic]]:
    """Return `(errors, warnings)` for `VAULT-NYSSA-POLLUTION` and `VAULT-FOLDER-CASE`."""
    errors: list[VaultDiagnostic] = []
    warnings: list[VaultDiagnostic] = []
    if not vault_root.is_dir():
        return errors, warnings
    if (vault_root / ".nyssa-ai").exists():
        errors.append(
            VaultDiagnostic(
                code="VAULT-NYSSA-POLLUTION", severity="error", path=(vault_root / ".nyssa-ai").as_posix(),
                message="Vault root must not contain .nyssa-ai/; move config to ~/.nyssa-ai/.",
            )
        )
    for top in _scan_dirs(vault_root):
        if not _is_kebab(top.name):
            warnings.append(_warn_case(top.name, f"Top-level folder '{top.name}' is not kebab-case."))
        for child in _scan_dirs(top):
            if not _is_kebab(child.name):
                rel = f"{top.name}/{child.name}"
                warnings.append(_warn_case(rel, f"Child folder '{rel}' is not kebab-case or YYYY.MM.DD-<slug>."))
    return errors, warnings


def _read_json_dict(path: Path) -> Result[dict[str, JsonValue] | None]:
    if path.is_symlink():
        return fail(f"Refusing to read symlink at {path.as_posix()}.", ErrorCategory.VALIDATION)
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return ok(None)
    except (OSError, ValueError) as exc:
        return fail(f"Unable to read JSON at {path.as_posix()}: {exc}", ErrorCategory.VALIDATION)
    if not isinstance(parsed, dict):
        return fail(f"JSON root in {path.as_posix()} must be an object.", ErrorCategory.VALIDATION)
    return ok(parsed)


def _write_json_private(path: Path, payload: Mapping[str, JsonValue]) -> Result[None]:
    if path.is_symlink():
        return fail(f"Refusing to write through symlink at {path.as_posix()}.", ErrorCategory.VALIDATION)
    try:
        parent_new, file_new = not path.parent.exists(), not path.exists()
        path.parent.mkdir(parents=True, exist_ok=True)
        if parent_new and os.name == "posix":
            path.parent.chmod(0o700)
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        if file_new and os.name == "posix":
            path.chmod(0o600)
    except OSError as exc:
        return fail(f"Unable to write {path.as_posix()}: {exc}", ErrorCategory.VALIDATION)
    return ok(None)


def _unwrap_envelope(doc: Mapping[str, JsonValue]) -> tuple[str | None, dict[str, JsonValue]]:
    raw_def, raw_v = doc.get("defaultVaultRoot"), doc.get("vaults")
    default_vault = (
        str(raw_def["value"]).strip() or None
        if isinstance(raw_def, dict) and isinstance(raw_def.get("value"), str)
        else (raw_def.strip() or None if isinstance(raw_def, str) else None)
    )
    vaults_map: dict[str, JsonValue] = {}
    if isinstance(raw_v, dict):
        inner = raw_v.get("value")
        vaults_map = dict(inner) if isinstance(inner, dict) else (dict(raw_v) if "value" not in raw_v else {})
    return default_vault, vaults_map


def _str_val(mapping: Mapping[str, JsonValue] | None, key: str) -> str | None:
    val = mapping.get(key) if isinstance(mapping, Mapping) else None
    return val.strip() if isinstance(val, str) and val.strip() else None


def _dict_val(mapping: Mapping[str, JsonValue], key: str) -> dict[str, JsonValue]:
    val = mapping.get(key)
    return dict(val) if isinstance(val, dict) else {}


@final
class VaultRegistry:
    """Read and write `~/.nyssa-ai/config-manifest.json`, `~/.nyssa-ai/shared/vaults.json`, and Project overrides."""

    def __init__(self, config_dir: Path | None = None, repo_root: Path | None = None) -> None:
        nyssa_root = nyssa_home_dir(config_dir)
        resolved_repo = repo_root.expanduser().resolve() if repo_root is not None else None
        self.manifest_path: Final = nyssa_root / "config-manifest.json"
        self.global_vaults_path: Final = nyssa_root / "shared" / "vaults.json"
        self.project_vaults_path: Final = (resolved_repo / ".nyssa-ai" / "vaults.json") if resolved_repo else None

    def read_vault_entry(self, vault_root: Path, *, scope: str) -> Result[dict[str, JsonValue] | None]:
        target = self.project_vaults_path if scope == "project" else self.global_vaults_path
        loaded = _read_json_dict(target) if target is not None else ok(None)
        if not loaded.ok or loaded.value is None:
            return loaded
        entry = _unwrap_envelope(loaded.value)[1].get(vault_root.resolve().as_posix())
        return ok(dict(entry) if isinstance(entry, dict) else None)

    def read_default_vault_root(self) -> Result[str | None]:
        for target in (self.project_vaults_path, self.global_vaults_path):
            if target is not None:
                if not (loaded := _read_json_dict(target)).ok:
                    return fail(loaded.message, loaded.category)
                if loaded.value is not None and (default_val := _unwrap_envelope(loaded.value)[0]):
                    return ok(default_val)
        return ok(None)

    def sync_vault_registration(
        self, vault_root: Path, layout: VaultLayout, *, set_default_vault: bool = True
    ) -> Result[None]:
        """Write `~/.nyssa-ai/shared/vaults.json` and register `vaults` in `~/.nyssa-ai/config-manifest.json`."""
        vault_posix = vault_root.resolve().as_posix()
        if not (existing_v := _read_json_dict(self.global_vaults_path)).ok:
            return fail(existing_v.message, existing_v.category)
        cur_default, vaults_map = _unwrap_envelope(existing_v.value or {})
        next_default = vault_posix if set_default_vault or not cur_default else cur_default
        vaults_map[vault_posix] = {
            "preset": layout.preset, "projectsRoot": layout.roles.projects_root,
            "dailyPlansRelative": layout.roles.daily_plans_relative, "templatesDir": layout.roles.templates_dir,
        }
        payload: dict[str, JsonValue] = {
            "defaultVaultRoot": {"value": next_default}, "vaults": {"value": vaults_map, "json": True},
        }
        if not (wrote_v := _write_json_private(self.global_vaults_path, payload)).ok:
            return wrote_v
        if not (existing_m := _read_json_dict(self.manifest_path)).ok:
            return fail(existing_m.message, existing_m.category)
        doc: dict[str, JsonValue] = dict(existing_m.value or {})
        doc.setdefault("version", 1)
        doc.setdefault("keyVaults", {})
        ns_reg = _dict_val(doc, "namespaceRegistry")
        ns_reg["vaults"] = "./shared/vaults.json"
        apps = _dict_val(doc, "applications")
        app_e = _dict_val(apps, _APP_NAME)
        sh_raw = app_e.get("sharedNamespaces")
        shared: list[JsonValue] = list(sh_raw) if isinstance(sh_raw, list) else []
        if "vaults" not in shared:
            shared.append("vaults")
        app_e["sharedNamespaces"], apps[_APP_NAME] = shared, app_e
        doc["namespaceRegistry"], doc["applications"] = ns_reg, apps
        return _write_json_private(self.manifest_path, doc)


def resolve_vault_layout(
    vault_root: Path, *, config_dir: Path | None = None, repo_root: Path | None = None,
    profile: Mapping[str, JsonValue] | None = None, explicit_projects: str | None = None,
    explicit_plans: str | None = None, explicit_templates: str | None = None,
) -> Result[VaultLayout]:
    """Resolve `VaultLayout` across explicit > Project vaults.json > Global vaults.json/config > preset."""
    registry = VaultRegistry(config_dir=config_dir, repo_root=repo_root)
    if not (proj_res := registry.read_vault_entry(vault_root, scope="project")).ok:
        return fail(proj_res.message, proj_res.category)
    if not (glob_res := registry.read_vault_entry(vault_root, scope="global")).ok:
        return fail(glob_res.message, glob_res.category)
    proj_e, glob_e = proj_res.value, glob_res.value
    preset = _str_val(proj_e, "preset") or _str_val(glob_e, "preset") or detect_vault_preset(vault_root)
    defaults = _preset_roles(preset)

    def _pick(explicit: str | None, key: str, fallback: str) -> str:
        exp = explicit.strip() if explicit and explicit.strip() else None
        return exp or _str_val(proj_e, key) or _str_val(glob_e, key) or _str_val(profile, key) or fallback

    roles = VaultRoles(
        projects_root=_pick(explicit_projects, "projectsRoot", defaults.projects_root),
        daily_plans_relative=_pick(explicit_plans, "dailyPlansRelative", defaults.daily_plans_relative),
        templates_dir=_pick(explicit_templates, "templatesDir", defaults.templates_dir),
    )
    has_prof = bool(_str_val(profile, "projectsRoot") or _str_val(profile, "dailyPlansRelative"))
    source = (
        "explicit" if (explicit_projects or explicit_plans or explicit_templates)
        else "project-vaults" if proj_e is not None
        else "global-vaults" if glob_e is not None
        else "profile-config" if has_prof else f"preset:{preset}"
    )
    return ok(VaultLayout(preset=preset, roles=roles, source=source))
