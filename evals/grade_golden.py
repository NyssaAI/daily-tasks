"""Responsibility: Grade isolated Waza behavioral workspaces against golden records and manifest contracts.
Public interface:
+-- grade_workspace(workspace_dir, golden_dir, workspace_seed)
+-- main(argv)
`-- self_test_fixtures(search_root)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)#\s]+)(?:#[^)]*)?\)")
_EM_DASH_RE = re.compile(r"\u2014|(?<=\s)--(?=\s)")


def _sha256_lf(path: Path) -> str:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(raw).hexdigest()


def _normalize_text(text: str, mask_regexes: list[dict[str, str]]) -> str:
    normalized = text.replace("\r\n", "\n")
    for rule in mask_regexes:
        pat = rule.get("pattern", "")
        repl = rule.get("replacement", "<MASKED>")
        if pat:
            normalized = re.sub(pat, repl, normalized)
    return normalized


def _strip_ignored_keys(obj: object, ignore_keys: set[str]) -> object:
    if isinstance(obj, dict):
        return {k: _strip_ignored_keys(v, ignore_keys) for k, v in obj.items() if k not in ignore_keys}
    if isinstance(obj, list):
        return [_strip_ignored_keys(item, ignore_keys) for item in obj]
    return obj


def _parse_frontmatter(text: str) -> dict[str, str]:
    match = re.match(r"\A---\r?\n(.*?)\r?\n---", text, re.S)
    if not match:
        return {}
    parsed: dict[str, str] = {}
    for line in match.group(1).splitlines():
        kv = re.match(r"^([A-Za-z0-9_-]+):\s*(.+)$", line.strip())
        if kv:
            parsed[kv.group(1)] = kv.group(2).strip().strip("\"'")
    return parsed


def _check_exact_files(
    workspace: Path,
    golden_dir: Path,
    entries: list[object],
    mask_regexes: list[dict[str, str]],
    errors: list[str],
) -> None:
    for entry in entries:
        if isinstance(entry, str):
            rel_path, golden_rel, local_masks = entry, f"files/{entry}", mask_regexes
        elif isinstance(entry, dict):
            rel_path = str(entry["path"])
            golden_rel = str(entry.get("golden_path", f"files/{rel_path}"))
            local_masks = [*mask_regexes, *(entry.get("mask_regexes") or [])]
        else:
            errors.append(f"Invalid exact_files entry: {entry!r}")
            continue
        actual_path = workspace / rel_path
        expected_path = golden_dir / golden_rel
        if not actual_path.is_file():
            errors.append(f"GOLDEN-EXACT: Missing expected output file '{rel_path}'.")
            continue
        if not expected_path.is_file():
            errors.append(f"GOLDEN-EXACT: Missing golden exemplar '{golden_rel}'.")
            continue
        actual_txt = _normalize_text(actual_path.read_text(encoding="utf-8-sig"), local_masks)
        expected_txt = _normalize_text(expected_path.read_text(encoding="utf-8-sig"), local_masks)
        if actual_txt != expected_txt:
            errors.append(f"GOLDEN-EXACT: Content mismatch for '{rel_path}' vs '{golden_rel}'.")


def _check_json_canonical(
    workspace: Path,
    golden_dir: Path,
    entries: list[dict[str, Any]],
    errors: list[str],
) -> None:
    for entry in entries:
        rel_path = str(entry["path"])
        golden_rel = str(entry.get("golden_path", f"files/{rel_path}"))
        ignore_keys = {str(k) for k in (entry.get("ignore_keys") or [])}
        actual_path = workspace / rel_path
        expected_path = golden_dir / golden_rel
        if not actual_path.is_file():
            errors.append(f"GOLDEN-JSON: Missing JSON output '{rel_path}'.")
            continue
        if not expected_path.is_file():
            errors.append(f"GOLDEN-JSON: Missing golden JSON '{golden_rel}'.")
            continue
        try:
            actual_obj = json.loads(actual_path.read_text(encoding="utf-8-sig"))
            expected_obj = json.loads(expected_path.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError as exc:
            errors.append(f"GOLDEN-JSON: Invalid JSON in '{rel_path}': {exc}")
            continue
        if _strip_ignored_keys(actual_obj, ignore_keys) != _strip_ignored_keys(expected_obj, ignore_keys):
            errors.append(f"GOLDEN-JSON: Canonical JSON mismatch for '{rel_path}' vs '{golden_rel}'.")


def _check_markdown_contracts(
    workspace: Path,
    entries: list[dict[str, Any]],
    errors: list[str],
) -> None:
    for entry in entries:
        rel_path = str(entry["path"])
        target = workspace / rel_path
        if not target.is_file():
            errors.append(f"GOLDEN-MD: Missing Markdown file '{rel_path}'.")
            continue
        text = target.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
        req_fm = entry.get("required_frontmatter") or {}
        if req_fm:
            fm = _parse_frontmatter(text)
            for k, v in req_fm.items():
                if fm.get(k) != str(v):
                    errors.append(f"GOLDEN-MD: '{rel_path}' frontmatter '{k}'={fm.get(k)!r} != {str(v)!r}.")
        for heading in entry.get("required_headings") or []:
            if not re.search(rf"^#+\s+{re.escape(str(heading))}\b", text, re.M):
                errors.append(f"GOLDEN-MD: '{rel_path}' missing heading '{heading}'.")
        for sub in entry.get("required_substrings") or []:
            if str(sub) not in text:
                errors.append(f"GOLDEN-MD: '{rel_path}' missing required text {sub!r}.")
        for forbid in entry.get("forbidden_substrings") or []:
            if str(forbid) in text:
                errors.append(f"GOLDEN-MD: '{rel_path}' contains forbidden text {forbid!r}.")
        if entry.get("forbid_em_dash") and _EM_DASH_RE.search(text):
            errors.append(f"GOLDEN-MD: '{rel_path}' contains disallowed em-dash or '--' prose substitute.")
        if entry.get("check_relative_links"):
            for m in _LINK_RE.finditer(text):
                raw_link = m.group(1).strip()
                if raw_link.startswith(("http://", "https://", "mailto:", "file://")):
                    continue
                resolved_target = (target.parent / raw_link).resolve()
                if not resolved_target.exists():
                    errors.append(f"GOLDEN-MD: Broken relative link '{raw_link}' in '{rel_path}'.")


def grade_workspace(
    workspace_dir: Path,
    golden_dir: Path,
    workspace_seed: Path | None = None,
) -> dict[str, Any]:
    """Compare an isolated Waza workspace against golden/manifest.json assertions."""
    ws = workspace_dir.resolve()
    gd = golden_dir.resolve()
    manifest_path = gd / "manifest.json"
    if not manifest_path.is_file():
        return {"passed": False, "errors": [f"Missing golden manifest: {manifest_path}"]}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    errors: list[str] = []
    mask_regexes = list(manifest.get("mask_regexes") or [])

    _check_exact_files(ws, gd, list(manifest.get("exact_files") or []), mask_regexes, errors)
    _check_json_canonical(ws, gd, list(manifest.get("json_canonical") or []), errors)
    _check_markdown_contracts(ws, list(manifest.get("markdown_contracts") or []), errors)

    seed = workspace_seed.resolve() if workspace_seed is not None else (gd.parent / "workspace").resolve()
    for rel_unchanged in manifest.get("unchanged_files") or []:
        rel_str = str(rel_unchanged)
        actual_p = ws / rel_str
        seed_p = seed / rel_str
        if not actual_p.is_file():
            errors.append(f"GOLDEN-UNCHANGED: File '{rel_str}' was deleted or moved.")
        elif not seed_p.is_file():
            errors.append(f"GOLDEN-UNCHANGED: Seed file '{rel_str}' missing in '{seed}'.")
        elif _sha256_lf(actual_p) != _sha256_lf(seed_p):
            errors.append(f"GOLDEN-UNCHANGED: Read-only file '{rel_str}' was mutated.")

    for forbidden_pat in manifest.get("must_not_exist") or []:
        pat = str(forbidden_pat)
        direct = ws / pat
        if direct.exists() or direct.is_symlink():
            errors.append(f"GOLDEN-FORBIDDEN: Disallowed path exists: '{pat}'.")
            continue
        if any(ch in pat for ch in ("*", "?", "[")):
            matches = list(ws.glob(pat))
            if matches:
                errors.append(f"GOLDEN-FORBIDDEN: Disallowed glob '{pat}' matched {len(matches)} path(s).")

    return {"passed": not errors, "errors": errors, "golden": str(gd)}


def self_test_fixtures(search_root: Path) -> dict[str, Any]:
    """Verify every fixtures/<case>/golden/manifest.json passes on its golden overlay and fails closed on mutation."""
    root = search_root.resolve()
    manifests = sorted(
        p for p in root.rglob("golden/manifest.json") if ".temp" not in p.parts and ".git" not in p.parts
    )
    if not manifests:
        return {"passed": False, "tested": 0, "errors": [f"No golden/manifest.json fixtures found under {root}."]}
    tmp_parent = root / ".temp/tests" if (root / ".temp").parent.is_dir() else Path(tempfile.gettempdir())
    tmp_parent.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, object]] = []
    errors: list[str] = []

    for manifest_path in manifests:
        golden_dir = manifest_path.parent
        case_dir = golden_dir.parent
        seed_dir = case_dir / "workspace"
        rel_case = case_dir.relative_to(root).as_posix()
        if not seed_dir.is_dir():
            errors.append(f"{rel_case}: missing sibling 'workspace/' seed directory.")
            continue
        with tempfile.TemporaryDirectory(dir=tmp_parent) as td:
            staged = Path(td) / "ws"
            shutil.copytree(seed_dir, staged)
            golden_files = golden_dir / "files"
            if golden_files.is_dir():
                for gf in sorted(golden_files.rglob("*")):
                    if gf.is_file():
                        dest = staged / gf.relative_to(golden_files)
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(gf, dest)
            manifest_data = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
            for removed_rel in manifest_data.get("remove_from_seed_for_self_test") or []:
                rem_p = staged / str(removed_rel)
                if rem_p.is_dir():
                    shutil.rmtree(rem_p)
                elif rem_p.exists():
                    rem_p.unlink()
            res = grade_workspace(staged, golden_dir, seed_dir)
            if not res["passed"]:
                errors.extend(f"{rel_case}: {err}" for err in res["errors"])
            mutated_ok = False
            forbid_list = list(manifest_data.get("must_not_exist") or [])
            if forbid_list and not any(ch in str(forbid_list[0]) for ch in ("*", "?", "[")):
                bad = staged / str(forbid_list[0])
                bad.parent.mkdir(parents=True, exist_ok=True)
                bad.write_text("leak\n", encoding="utf-8")
                neg = grade_workspace(staged, golden_dir, seed_dir)
                mutated_ok = not neg["passed"]
            else:
                mutated_ok = True
            if not mutated_ok:
                errors.append(f"{rel_case}: negative mutation probe failed to fail closed.")
            results.append({"case": rel_case, "passed": bool(res["passed"]) and mutated_ok})

    return {"passed": not errors, "tested": len(results), "cases": results, "errors": errors}


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for golden-record workspace grading and fixture self-tests."""
    parser = argparse.ArgumentParser(description="Grade Waza behavioral workspaces against golden records.")
    parser.add_argument("--golden", type=Path, default=None, help="Path to fixtures/<case>/golden directory.")
    parser.add_argument("--workspace", type=Path, default=None, help="Workspace path (defaults to WAZA_WORKSPACE_DIR).")
    parser.add_argument(
        "--workspace-seed",
        type=Path,
        default=None,
        help="Optional seed workspace directory for unchanged_files checks.",
    )
    parser.add_argument(
        "--self-test",
        type=Path,
        default=None,
        help="Verify all golden/manifest.json fixtures under target root.",
    )
    args = parser.parse_args(argv)
    if args.self_test is not None:
        report = self_test_fixtures(args.self_test)
        print(json.dumps(report, indent=2))
        return 0 if report["passed"] else 1
    if args.golden is None:
        parser.error("Provide --golden <dir> or --self-test <root>.")
    ws_env = os.environ.get("WAZA_WORKSPACE_DIR")
    ws_raw = args.workspace or (Path(ws_env) if ws_env else None)
    if ws_raw is None:
        print(json.dumps({"passed": False, "errors": ["Missing --workspace or WAZA_WORKSPACE_DIR."]}, indent=2))
        return 1
    report = grade_workspace(ws_raw, args.golden, args.workspace_seed)
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
