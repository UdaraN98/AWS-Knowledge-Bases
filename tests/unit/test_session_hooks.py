"""The SessionEnd hook must return at once, and the next session must see how the run went."""

import fcntl
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[2] / ".claude" / "hooks"


def run_hook(name: str, project: Path, **env: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(HOOKS / name)],
        env=os.environ | {"CLAUDE_PROJECT_DIR": str(project)} | env,
        input="{}",
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "path with spaces"
    (root / "scripts").mkdir(parents=True)
    (root / ".integration").mkdir()
    fake = "import pathlib, time; time.sleep(2); pathlib.Path('finished').touch(); print('fake run')"
    (root / "scripts" / "integration.py").write_text(fake)
    return root


def test_run_outlives_the_hook(project):
    start = time.monotonic()
    assert run_hook("integration_on_end.py", project).returncode == 0
    assert time.monotonic() - start < 1.5  # Claude Code's limit for SessionEnd hooks
    assert not (project / "finished").exists()
    deadline = time.monotonic() + 10
    while not (project / "finished").exists() and time.monotonic() < deadline:
        time.sleep(0.1)
    assert (project / "finished").exists()


def test_run_can_be_turned_off(project):
    assert run_hook("integration_on_end.py", project, KB_SKIP_INTEGRATION="1").returncode == 0
    assert not (project / ".integration" / "last.log").exists()


def report(project: Path, **result) -> str:
    result = {"commit": "abc1234", "started": "2026-01-01T10:00:00+00:00"} | result
    (project / ".integration" / "last.json").write_text(json.dumps(result))
    return run_hook("integration_report.py", project).stdout


def test_report_before_any_run(project):
    assert "none yet" in run_hook("integration_report.py", project).stdout


def test_report_passed_shows_skips(project):
    text = report(project, status="passed", passed=10, failed=0, skipped=1, skip_reasons=["no model"])
    assert "passed (10 passed, 1 skipped)" in text
    assert "skipped: no model" in text
    assert "Tell the user" not in text


def test_report_failed_names_the_tests(project):
    text = report(project, status="failed", passed=9, failed=1, failed_tests=["test_x"])
    assert "FAILED (9 passed, 1 failed)" in text
    assert "failed: test_x" in text
    assert "Tell the user" in text


def test_report_when_the_stack_did_not_start(project):
    text = report(project, status="not_run", detail="Docker did not start")
    assert "NOT RUN" in text
    assert "Docker did not start" in text


def test_report_tells_running_from_interrupted(project):
    assert "DID NOT FINISH" in report(project, status="running")
    with (project / ".integration" / "lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert "still running" in report(project, status="running")
