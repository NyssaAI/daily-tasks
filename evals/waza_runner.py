#!/usr/bin/env python3
"""Responsibility: Run offline Waza preflight, token checks, mock triggers, and golden-record self-tests.
Public interface:
+-- ROOT
+-- main(argv)
`-- preflight(repo_root, skill, require_waza_cli)
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import ModuleType
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def _load_module(name: str, path: Path) -> ModuleType:
    parent_dir = str(path.parent)
    if parent_dir not in sys.path:
        sys.path.insert(0, parent_dir)
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load module '{name}' from {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def preflight(
    repo_root: Path = ROOT,
    *,
    skill: str | None = None,
    require_waza_cli: bool = False,
) -> dict[str, Any]:
    """Run offline repository validation, Waza preflight, token checks, mock triggers, and golden self-tests."""
    resolved_root = repo_root.resolve()
    validate_script = resolved_root / "scripts" / "validate.py"
    validate_mod = _load_module("daily_tasks_validate_for_waza", validate_script)
    val_findings: list[str] = list(validate_mod.validate_repository(resolved_root))

    waza_bin = shutil.which("waza")
    waza_version: str | None = None
    cli_errors: list[str] = []
    suite_checks: list[dict[str, object]] = []

    if waza_bin is None and require_waza_cli:
        cli_errors.append("Required 'waza' CLI binary not found on PATH.")
    elif waza_bin is not None:
        ver_res = subprocess.run(
            [waza_bin, "--version", "--no-telemetry", "--no-update-check"],
            cwd=resolved_root,
            capture_output=True,
            text=True,
            check=False,
        )
        waza_version = ver_res.stdout.strip() or ver_res.stderr.strip()

        if (resolved_root / ".waza.yaml").is_file():
            tok_res = subprocess.run(
                [waza_bin, "tokens", "check", "--strict", "--no-telemetry", "--no-update-check"],
                cwd=resolved_root,
                capture_output=True,
                text=True,
                check=False,
            )
            if tok_res.returncode != 0:
                cli_errors.append(
                    f"waza tokens check --strict failed: {(tok_res.stdout + tok_res.stderr).strip()}"
                )

    waza_skills_dir = resolved_root / "evals" / "waza" / "skills"
    if waza_skills_dir.is_dir():
        for skill_dir in sorted(p for p in waza_skills_dir.iterdir() if p.is_dir() and not p.name.startswith(".")):
            if skill and skill_dir.name != skill:
                continue
            for suite_name, strict_flag in (("eval.yaml", True), ("behavior.yaml", False)):
                suite_file = skill_dir / suite_name
                if not suite_file.is_file():
                    continue
                rel_suite = suite_file.relative_to(resolved_root).as_posix()
                entry: dict[str, object] = {
                    "suite_path": rel_suite,
                    "preflight_ok": True,
                    "mock_trigger_ok": None,
                }
                if waza_bin is not None:
                    cmd = [waza_bin, "preflight", rel_suite, "--no-telemetry", "--no-update-check"]
                    if strict_flag:
                        cmd.append("--strict")
                    pf_res = subprocess.run(cmd, cwd=resolved_root, capture_output=True, text=True, check=False)
                    if pf_res.returncode != 0:
                        entry["preflight_ok"] = False
                        cli_errors.append(
                            f"waza preflight failed for '{rel_suite}': {(pf_res.stdout + pf_res.stderr).strip()}"
                        )
                    if suite_name == "eval.yaml" and entry["preflight_ok"]:
                        (resolved_root / ".temp").mkdir(exist_ok=True)
                        with tempfile.TemporaryDirectory(prefix="waza-pf-", dir=resolved_root / ".temp") as tmp_dir:
                            out_json = Path(tmp_dir) / "triggers.json"
                            run_res = subprocess.run(
                                [
                                    waza_bin,
                                    "run",
                                    "-o",
                                    str(out_json),
                                    rel_suite,
                                    "--no-telemetry",
                                    "--no-update-check",
                                ],
                                cwd=resolved_root,
                                capture_output=True,
                                text=True,
                                check=False,
                            )
                            if run_res.returncode != 0 or not out_json.is_file():
                                entry["mock_trigger_ok"] = False
                                cli_errors.append(
                                    f"waza mock trigger run failed for '{rel_suite}': "
                                    f"{(run_res.stdout + run_res.stderr).strip()}"
                                )
                            else:
                                payload = json.loads(out_json.read_text(encoding="utf-8"))
                                summary = payload.get("summary") or {}
                                failed_cnt = int(summary.get("failed", 0)) + int(summary.get("errors", 0))
                                entry["mock_trigger_ok"] = failed_cnt == 0
                                if failed_cnt > 0:
                                    cli_errors.append(
                                        f"waza trigger suite '{rel_suite}' had {failed_cnt} failing task(s)."
                                    )
                suite_checks.append(entry)

    if skill and not suite_checks:
        cli_errors.append(f"No Waza suites found for skill '{skill}' under 'evals/waza/skills/{skill}/'.")

    golden_report: dict[str, Any] | None = None
    golden_script = resolved_root / "evals" / "grade_golden.py"
    if golden_script.is_file():
        golden_mod = _load_module("daily_tasks_grade_golden", golden_script)
        golden_report = golden_mod.self_test_fixtures(resolved_root)
        if not golden_report.get("passed"):
            cli_errors.extend(str(err) for err in (golden_report.get("errors") or []))

    passed = not val_findings and not cli_errors
    return {
        "passed": passed,
        "waza_cli": waza_version,
        "validate_findings": val_findings,
        "cli_errors": cli_errors,
        "suites": suite_checks,
        "golden_self_test": golden_report,
    }


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for offline Waza preflight verification."""
    parser = argparse.ArgumentParser(description="Run offline Waza preflight and golden-record checks.")
    sub = parser.add_subparsers(dest="command", required=True)

    pf_p = sub.add_parser(
        "preflight",
        help="Run offline validation, Waza preflight, token checks, mock triggers, and golden self-tests.",
    )
    pf_p.add_argument("--repo-root", type=Path, default=ROOT)
    pf_p.add_argument("--skill", type=str, default=None)
    pf_p.add_argument("--require-waza-cli", action="store_true")

    args = parser.parse_args(argv)
    if args.command == "preflight":
        out = preflight(args.repo_root, skill=args.skill, require_waza_cli=args.require_waza_cli)
        print(json.dumps(out, indent=2))
        return 0 if out["passed"] else 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
