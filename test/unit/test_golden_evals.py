"""Responsibility: Verify all golden-record Waza behavioral fixtures pass self-test and fail closed on mutation.
Public interface:
`-- test_golden_grader_self_test_passes_all_three_fixtures()
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_golden_grader_self_test_passes_all_three_fixtures() -> None:
    proc = subprocess.run(
        [sys.executable, str(ROOT / "evals" / "grade_golden.py"), "--self-test", str(ROOT)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    report = json.loads(proc.stdout)
    assert report["passed"] is True
    assert report["tested"] == 3
    assert report["errors"] == []
    cases = {entry["case"] for entry in report["cases"]}
    assert cases == {
        "evals/waza/skills/daily-tasks/fixtures/daily-plan-rollover-and-state",
        "evals/waza/skills/daily-tasks/fixtures/personal-only",
        "evals/waza/skills/daily-tasks/fixtures/standard-non-para-vault",
    }
