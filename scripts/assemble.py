"""Responsibility: Assemble harness-adapter manifests, stage .temp/dist/ bundles, and pack deterministic archives.
Public interface:
+-- DEFAULT_DIST_DIR
+-- ROOT
+-- assemble(argv)
+-- build_deterministic_tgz(files)
+-- build_deterministic_zip(files)
+-- build_packages(root)
+-- check_release_readiness(root, manifests, packages)
+-- digest(files)
+-- pack_bundles(root, output, bundle_choice, release_check)
`-- tree(directory, prefix, exclude_private)
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import importlib.util
import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DIST_DIR = ROOT / ".temp" / "dist"
_ARCHIVE_WARN_BYTES = 5 * 1024 * 1024
_ARCHIVE_MAX_BYTES = 25 * 1024 * 1024
_EXCLUDED_DIRS = frozenset({".nyssa-ai", ".temp", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"})
_EXCLUDED_PRIVATE_FILES = frozenset({"CODE_MAP.md"})
_MCP_SCHEMA_V1 = "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json"
_MCP_BOOTSTRAP_PY = (
    "import os,runpy,sys;"
    "from pathlib import Path;"
    "h=Path.home();"
    "roots=[Path(x).expanduser() for k in ('DAILY_TASKS_PLUGIN_ROOT','CLAUDE_PLUGIN_ROOT','PLUGIN_ROOT') "
    "if (x:=os.environ.get(k,'').strip()) and '${' not in x]"
    "+[h/'.gemini/config/plugins/daily-tasks',h/'.agents/plugins/daily-tasks',Path.cwd()];"
    "hit=next((f for r in roots if (f:=r/'src/daily_tasks/launch_mcp.py').is_file()),None);"
    "(sys.stderr.write('daily-tasks-mcp: launch_mcp.py not found\\n'),sys.exit(2)) if hit is None "
    "else runpy.run_path(str(hit),run_name='__main__')"
)


def _encode_json(value: object) -> str:
    return json.dumps(value, indent=2) + "\n"


def tree(directory: Path, prefix: str = "", exclude_private: bool = False) -> dict[str, str]:
    """Read a directory tree into a normalized relative-path -> UTF-8 LF text mapping."""
    files: dict[str, str] = {}
    if not directory.exists():
        return files
    for item in sorted(directory.iterdir(), key=lambda p: p.name):
        if item.name in {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}:
            continue
        if exclude_private and (
            item.name in _EXCLUDED_DIRS
            or item.name in _EXCLUDED_PRIVATE_FILES
            or item.name.endswith(".egg-info")
        ):
            continue
        name = f"{prefix}{item.name}"
        if item.is_symlink():
            raise RuntimeError(f"Symlink cannot be packaged: {name}")
        if item.is_dir():
            files.update(tree(item, f"{name}/", exclude_private))
        else:
            files[name] = item.read_text(encoding="utf-8").replace("\r\n", "\n")
    return files


def digest(files: dict[str, str]) -> str:
    """Compute a deterministic SHA-256 digest over a sorted file mapping."""
    hasher = hashlib.sha256()
    for name, value in sorted(files.items()):
        hasher.update(f"{name}\0{value}\0".encode())
    return hasher.hexdigest()


def build_packages(root: Path = ROOT) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
    """Build root harness-adapter manifests and distribution bundle file maps from canonical source."""
    resolved_root = root.resolve()
    identity = json.loads((resolved_root / "plugin.json").read_text(encoding="utf-8"))
    host = {k: v for k, v in identity.items() if k != "$schema"}
    codex_manifest = {
        **host,
        "skills": "./skills/",
        "interface": {
            "displayName": "Daily Tasks",
            "shortDescription": "Personal tasks and daily planning",
            "developerName": "NyssaAI",
            "category": "Productivity",
            "capabilities": ["Interactive", "Read", "Write"],
            "websiteURL": identity["homepage"],
            "defaultPrompt": ["Plan my day", "Check in and reconcile edits"],
        },
    }
    tessl_manifest = {
        "name": f"nyssa-ai/{identity['name']}",
        "version": identity["version"],
        "description": identity["description"],
        "private": True,
        "skills": "./skills",
        "mcpServers": ".mcp.json",
    }
    gemini_manifest = {
        "name": identity["name"],
        "version": identity["version"],
        "description": identity["description"],
    }
    host_manifests: dict[str, str] = {
        ".claude-plugin/plugin.json": _encode_json(host),
        ".cursor-plugin/plugin.json": _encode_json(host),
        ".codex-plugin/plugin.json": _encode_json(codex_manifest),
    }

    claude_mcp = _encode_json(
        {
            "mcpServers": {
                "daily-tasks": {
                    "command": "uv",
                    "args": [
                        "run",
                        "--no-project",
                        "python",
                        "${CLAUDE_PLUGIN_ROOT}/src/daily_tasks/launch_mcp.py",
                    ],
                }
            }
        }
    )
    portable_mcp = _encode_json(
        {
            "$schema": _MCP_SCHEMA_V1,
            "mcpServers": {
                "daily-tasks": {
                    "type": "stdio",
                    "command": "uv",
                    "args": [
                        "run",
                        "--no-project",
                        "python",
                        "${PLUGIN_ROOT}/src/daily_tasks/launch_mcp.py",
                    ],
                }
            },
        }
    )
    antigravity_mcp = _encode_json(
        {
            "mcpServers": {
                "daily-tasks": {
                    "command": "uv",
                    "args": ["run", "--no-project", "python", "-c", _MCP_BOOTSTRAP_PY],
                }
            }
        }
    )
    manifests: dict[str, str] = {
        **host_manifests,
        ".tessl-plugin/plugin.json": _encode_json(tessl_manifest),
        "gemini-extension.json": _encode_json(gemini_manifest),
        ".mcp.json": claude_mcp,
        "mcp.json": portable_mcp,
        "mcp_config.json": antigravity_mcp,
    }

    shared: dict[str, str] = {
        "plugin.json": _encode_json(identity),
        "LICENSE": (resolved_root / "LICENSE").read_text(encoding="utf-8").replace("\r\n", "\n"),
        "pyproject.toml": (resolved_root / "pyproject.toml").read_text(encoding="utf-8").replace("\r\n", "\n"),
    }
    for folder in ("skills", "src", "rules"):
        shared.update(tree(resolved_root / folder, f"{folder}/", exclude_private=True))

    portable = {**shared, **manifests}
    antigravity = {
        **shared,
        "plugin.json": _encode_json(
            {
                "name": identity["name"],
                "version": identity["version"],
                "description": identity["description"],
                "author": identity["author"],
                "homepage": identity["homepage"],
                "repository": identity["repository"],
            }
        ),
        "mcp_config.json": antigravity_mcp,
    }
    cowork = {**shared, ".mcp.json": claude_mcp, **host_manifests}
    hermes = {k: v for k, v in shared.items() if k != "plugin.json"}
    hermes["mcp.json"] = portable_mcp
    hermes["plugin.yaml"] = (
        f'name: daily-tasks\nversion: "{identity["version"]}"\n'
        f"description: {json.dumps(identity['description'])}\n"
    )
    hermes["__init__.py"] = (
        (resolved_root / "harness-adapters" / "hermes" / "plugin.py")
        .read_text(encoding="utf-8")
        .replace("\r\n", "\n")
    )

    packages: dict[str, dict[str, str]] = {
        "portable": portable,
        "antigravity": antigravity,
        "cowork": cowork,
        "hermes": hermes,
    }
    for fmt, files in packages.items():
        files["assembly.json"] = _encode_json(
            {
                "format": fmt,
                "version": identity["version"],
                "source_sha256": digest(files),
            }
        )
    return manifests, packages


def build_deterministic_tgz(files: dict[str, str]) -> bytes:
    """Build a byte-reproducible `.tgz` archive (mtime=0, normalized permissions, sorted entries)."""
    raw_buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=raw_buf, mtime=0) as gz:
        with tarfile.open(mode="w", fileobj=gz, format=tarfile.PAX_FORMAT) as tf:
            for rel_name in sorted(files):
                payload = files[rel_name].encode("utf-8")
                info = tarfile.TarInfo(name=rel_name)
                info.size = len(payload)
                info.mtime = 0
                info.uid = 0
                info.gid = 0
                info.uname = ""
                info.gname = ""
                info.mode = 0o755 if rel_name.endswith((".sh", ".bash", ".zsh")) else 0o644
                tf.addfile(info, io.BytesIO(payload))
    return raw_buf.getvalue()


def build_deterministic_zip(files: dict[str, str]) -> bytes:
    """Build a byte-reproducible `.zip` archive (fixed timestamp, normalized permissions, sorted entries)."""
    raw_buf = io.BytesIO()
    with zipfile.ZipFile(raw_buf, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel_name in sorted(files):
            payload = files[rel_name].encode("utf-8")
            zi = zipfile.ZipInfo(filename=rel_name, date_time=(1980, 1, 1, 0, 0, 0))
            zi.create_system = 3
            zi.compress_type = zipfile.ZIP_DEFLATED
            perm = 0o755 if rel_name.endswith((".sh", ".bash", ".zsh")) else 0o644
            zi.external_attr = (perm & 0xFFFF) << 16
            zf.writestr(zi, payload, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return raw_buf.getvalue()


def _validate_output_dir(output_dir: Path, root: Path = ROOT) -> Path:
    if output_dir.is_symlink():
        raise ValueError(f"Unsafe symlink output directory: {output_dir}")
    resolved_out = output_dir.resolve()
    resolved_root = root.resolve()
    resolved_temp = (resolved_root / ".temp").resolve()
    if resolved_out == resolved_root or (
        resolved_out.is_relative_to(resolved_root) and not resolved_out.is_relative_to(resolved_temp)
    ):
        raise ValueError(f"Unsafe output directory inside repo_root: {output_dir}")
    return resolved_out


def _is_explicit_archive_file(raw_output: Path) -> str | None:
    if raw_output.exists() and raw_output.is_dir():
        return None
    if str(raw_output).endswith(("/", "\\")):
        return None
    lower = raw_output.name.lower()
    if lower.endswith((".tgz", ".tar.gz")):
        return "tgz"
    if lower.endswith(".zip"):
        return "zip"
    return None


def check_release_readiness(
    root: Path = ROOT,
    manifests: dict[str, str] | None = None,
    packages: dict[str, dict[str, str]] | None = None,
) -> dict[str, list[str]]:
    """Run offline pre-release checks: manifest parity, validator, CHANGELOG section, sizes, and duplicate git tags."""
    resolved_root = root.resolve()
    if manifests is None or packages is None:
        manifests, packages = build_packages(resolved_root)
    identity = json.loads((resolved_root / "plugin.json").read_text(encoding="utf-8"))
    version = str(identity.get("version", "")).strip()
    errors: list[str] = []
    warnings: list[str] = []
    for rel, expected in manifests.items():
        on_disk = resolved_root / rel
        if not on_disk.is_file() or on_disk.read_text(encoding="utf-8").replace("\r\n", "\n") != expected:
            errors.append(f"Stale or missing generated manifest '{rel}'; run 'python scripts/assemble.py write'.")
    val_script = resolved_root / "scripts" / "validate.py"
    if val_script.is_file():
        scripts_dir = str(val_script.parent)
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        spec = importlib.util.spec_from_file_location("daily_tasks_validate_release_gate", val_script)
        if spec is not None and spec.loader is not None:
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            errors.extend(f"Validation failure: {f}" for f in mod.validate_repository(resolved_root))
    cl_path = resolved_root / "CHANGELOG.md"
    if not cl_path.is_file():
        errors.append("Missing 'CHANGELOG.md' required for release.")
    else:
        cl_text = cl_path.read_text(encoding="utf-8-sig")
        sec_m = re.search(
            rf"^##\s+\[?v?{re.escape(version)}\]?(?:\s|$|-)(.*?)(?=^##\s+|\Z)",
            cl_text,
            flags=re.M | re.S,
        )
        if not sec_m:
            errors.append(
                f"CHANGELOG.md lacks a release heading '## {version}' matching plugin.json version '{version}'."
            )
        elif not sec_m.group(1).strip():
            errors.append(f"CHANGELOG.md section '## {version}' is empty.")
    for bname, bfiles in packages.items():
        total_bytes = sum(len(v.encode("utf-8")) for v in bfiles.values())
        if total_bytes > _ARCHIVE_MAX_BYTES:
            errors.append(f"Bundle '{bname}' ({total_bytes} bytes) exceeds 25 MiB ceiling.")
        elif total_bytes > _ARCHIVE_WARN_BYTES:
            warnings.append(f"Bundle '{bname}' ({total_bytes} bytes) exceeds 5 MiB advisory budget.")
    git_bin = shutil.which("git")
    if git_bin is not None and (resolved_root / ".git").exists():
        tag_name = f"v{version}"
        tag_res = subprocess.run(
            [git_bin, "rev-parse", "-q", "--verify", f"refs/tags/{tag_name}^{{commit}}"],
            cwd=resolved_root,
            capture_output=True,
            text=True,
            check=False,
        )
        if tag_res.returncode == 0 and tag_res.stdout.strip():
            tag_commit = tag_res.stdout.strip()
            head_res = subprocess.run(
                [git_bin, "rev-parse", "HEAD"],
                cwd=resolved_root,
                capture_output=True,
                text=True,
                check=False,
            )
            head_commit = head_res.stdout.strip() if head_res.returncode == 0 else ""
            dirty_res = subprocess.run(
                [git_bin, "status", "--porcelain", "--untracked-files=no"],
                cwd=resolved_root,
                capture_output=True,
                text=True,
                check=False,
            )
            is_dirty = bool(dirty_res.stdout.strip()) if dirty_res.returncode == 0 else False
            if head_commit and tag_commit != head_commit:
                errors.append(
                    f"Duplicate release version '{tag_name}': git tag '{tag_name}' already points to commit "
                    f"{tag_commit[:12]} (HEAD is {head_commit[:12]})."
                )
            elif is_dirty:
                errors.append(
                    f"Duplicate release version '{tag_name}': git tag '{tag_name}' already exists "
                    "and working tree has uncommitted changes."
                )
    return {"errors": errors, "warnings": warnings}


def pack_bundles(
    root: Path = ROOT,
    *,
    output: Path | None = None,
    bundle_choice: str | None = None,
    release_check: bool = False,
) -> dict[str, object]:
    """Pack deterministic `.tgz` and `.zip` archives and return a JSON-serializable Bill-of-Materials."""
    resolved_root = root.resolve()
    identity = json.loads((resolved_root / "plugin.json").read_text(encoding="utf-8"))
    plugin_slug = re.sub(r"[^a-zA-Z0-9._-]+", "-", str(identity["name"])).strip("-.")
    raw_version = str(identity["version"]).strip()
    if not raw_version or ".." in raw_version or "/" in raw_version or "\\" in raw_version or ":" in raw_version:
        raise ValueError(f"Unsafe version string in plugin.json: {raw_version!r}")
    version = re.sub(r"[^a-zA-Z0-9._+-]+", "-", raw_version).strip("-.")
    if not plugin_slug or not version:
        raise ValueError("Invalid empty plugin name or version in plugin.json")
    manifests, packages = build_packages(resolved_root)
    explicit_kind = _is_explicit_archive_file(output) if output is not None else None
    target_file: Path | None = None
    archive_dir = resolved_root / ".temp" / "dist" / "archives"
    if explicit_kind is not None:
        assert output is not None
        if bundle_choice == "all":
            raise ValueError(f"Cannot write '--bundle all' into a single archive file '{output}'.")
        selected = [bundle_choice or "portable"]
        parent_dir = _validate_output_dir(output.parent, resolved_root)
        parent_dir.mkdir(parents=True, exist_ok=True)
        target_file = parent_dir / output.name
        if target_file.is_symlink() or not target_file.resolve().is_relative_to(parent_dir.resolve()):
            raise ValueError(f"Unsafe archive file destination: {target_file}")
    else:
        selected = list(packages.keys()) if bundle_choice in (None, "all") else [bundle_choice]
        archive_dir = _validate_output_dir(output or (resolved_root / ".temp" / "dist" / "archives"), resolved_root)
        archive_dir.mkdir(parents=True, exist_ok=True)
    for bname in selected:
        if bname not in packages:
            raise ValueError(f"Requested bundle '{bname}' is not available (available: {sorted(packages)})")
    readiness = (
        check_release_readiness(resolved_root, manifests, packages)
        if release_check
        else {"errors": [], "warnings": []}
    )
    packed: list[dict[str, object]] = []
    for bname in selected:
        bfiles = packages[bname]
        archives: list[dict[str, object]] = []
        if target_file is not None:
            payload = build_deterministic_tgz(bfiles) if explicit_kind == "tgz" else build_deterministic_zip(bfiles)
            target_file.write_bytes(payload)
            archives.append(
                {
                    "format": explicit_kind,
                    "path": target_file.as_posix(),
                    "size_bytes": len(payload),
                    "sha256": hashlib.sha256(payload).hexdigest(),
                }
            )
        else:
            stem = f"{plugin_slug}-{version}-{bname}"
            for kind, builder in (("tgz", build_deterministic_tgz), ("zip", build_deterministic_zip)):
                dest = archive_dir / f"{stem}.{kind}"
                if dest.is_symlink() or not dest.resolve().is_relative_to(archive_dir.resolve()):
                    raise ValueError(f"Unsafe archive file destination: {dest}")
                payload = builder(bfiles)
                dest.write_bytes(payload)
                archives.append(
                    {
                        "format": kind,
                        "path": dest.as_posix(),
                        "size_bytes": len(payload),
                        "sha256": hashlib.sha256(payload).hexdigest(),
                    }
                )
        packed.append(
            {
                "bundle": bname,
                "file_count": len(bfiles),
                "uncompressed_bytes": sum(len(v.encode("utf-8")) for v in bfiles.values()),
                "archives": archives,
            }
        )
    return {
        "passed": not readiness["errors"],
        "name": identity["name"],
        "version": version,
        "release_check": release_check,
        "bundles": packed,
        "warnings": readiness["warnings"],
        "errors": readiness["errors"],
    }


def _assert_safe_ancestors(destination: Path, boundary: Path) -> None:
    current = destination
    while current != boundary and current != current.parent:
        if current.exists() and current.is_symlink():
            raise RuntimeError(f"Unsafe generated path: {current}")
        current = current.parent


def _parse_args(argv: list[str] | None) -> argparse.Namespace | None:
    parser = argparse.ArgumentParser(prog="assemble.py", add_help=False)
    parser.add_argument("mode", nargs="?", default="write")
    parser.add_argument("--repo-root", default=None)
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--output", default=None)
    parser.add_argument("--bundle", choices=("all", "portable", "antigravity", "cowork", "hermes"), default=None)
    parser.add_argument("--release-check", action="store_true")
    parsed, unknown = parser.parse_known_args(argv if argv is not None else sys.argv[1:])
    if unknown or parsed.mode not in {"write", "check", "pack"}:
        return None
    return parsed


def assemble(argv: list[str] | None = None) -> int:
    """Write, check, or pack assembled harness-adapter manifests and staged bundles in `.temp/dist/`."""
    parsed = _parse_args(argv)
    if parsed is None:
        print(
            "Use assemble.py [write|check|pack] [--repo-root DIR] [--output-dir DIR] "
            "[--output PATH] [--bundle NAME] [--release-check]",
            file=sys.stderr,
        )
        return 1
    mode = str(parsed.mode)
    repo_root = Path(parsed.repo_root).expanduser().resolve() if parsed.repo_root else ROOT

    if mode == "pack":
        raw_out = parsed.output or parsed.output_dir
        out_path = Path(raw_out).expanduser() if raw_out else None
        report = pack_bundles(
            repo_root,
            output=out_path,
            bundle_choice=parsed.bundle,
            release_check=bool(parsed.release_check),
        )
        print(json.dumps(report, indent=2))
        return 0 if report["passed"] else 1

    explicit_output_dir = parsed.output_dir is not None
    raw_output_dir = parsed.output_dir if explicit_output_dir else str(DEFAULT_DIST_DIR)
    dist_root = Path(raw_output_dir).expanduser().resolve()
    manifests, packages = build_packages(repo_root)
    mismatches: list[str] = []

    is_external_output = explicit_output_dir and not dist_root.is_relative_to(repo_root)
    if not (mode == "write" and is_external_output):
        for relative, content in manifests.items():
            destination = repo_root / relative
            _assert_safe_ancestors(destination, repo_root)
            if mode == "write":
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_text(content, encoding="utf-8", newline="\n")
            elif not destination.is_file() or destination.read_text(encoding="utf-8").replace("\r\n", "\n") != content:
                mismatches.append(relative)

    check_bundles = mode == "write" or explicit_output_dir or dist_root.exists()
    bundle_count = 0
    if check_bundles:
        for fmt, files in packages.items():
            for key, value in files.items():
                bundle_count += 1
                destination = dist_root / fmt / key
                _assert_safe_ancestors(destination, dist_root.parent)
                if mode == "write":
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_text(value, encoding="utf-8", newline="\n")
                elif (
                    not destination.is_file()
                    or destination.read_text(encoding="utf-8").replace("\r\n", "\n") != value
                ):
                    mismatches.append(f"{dist_root.as_posix()}/{fmt}/{key}")

        if dist_root.exists():
            for child in sorted(dist_root.iterdir(), key=lambda p: p.name):
                if child.name not in packages and child.name != "archives":
                    if mode == "write":
                        if child.is_dir():
                            shutil.rmtree(child)
                        else:
                            child.unlink()
                    else:
                        mismatches.append(f"Unexpected dist bundle: {child.name}")

        for fmt, files in packages.items():
            bundle_dir = dist_root / fmt
            actual = tree(bundle_dir)
            for name in actual:
                if name not in files:
                    if mode == "write":
                        stale = bundle_dir / name
                        if stale.exists():
                            stale.unlink()
                    else:
                        mismatches.append(f"Unexpected bundle file: {fmt}/{name}")
            if mode == "write" and bundle_dir.exists():
                for dirpath in sorted((p for p in bundle_dir.rglob("*") if p.is_dir()), reverse=True):
                    if not any(dirpath.iterdir()):
                        dirpath.rmdir()

    if mismatches:
        print("\n".join(mismatches), file=sys.stderr)
        return 1

    if parsed.release_check:
        readiness = check_release_readiness(repo_root, manifests, packages)
        if readiness["errors"]:
            print(json.dumps(readiness, indent=2), file=sys.stderr)
            return 1

    total = len(manifests) + bundle_count
    print(f"{mode}: {total} generated files match canonical source (dist: {dist_root.as_posix()})")
    return 0


if __name__ == "__main__":
    raise SystemExit(assemble())
