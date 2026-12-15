#!/usr/bin/env python3
"""Start a temporary Floci stack, run the integration tests against it, and remove it.

Used by `make test-integration` and by the SessionEnd hook. The outcome is written to
.integration/last.json, which the SessionStart hook reports.
"""

import argparse
import fcntl
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".integration"
RESULT = STATE / "last.json"
JUNIT = STATE / "junit.xml"
STACK = "kb-itest"
PORT = "4567"
ENDPOINT = f"http://localhost:{PORT}"
DOCKER_START_SECONDS = 120


class NotRun(Exception):
    """The environment could not be prepared, so no test ran."""


def test_env() -> dict[str, str]:
    """A clean environment: nothing inherited can point the tests at a real account."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("AWS_")}
    # A hook can run with a short PATH that lacks these.
    env["PATH"] = os.pathsep.join([env.get("PATH", ""), "/opt/homebrew/bin", "/usr/local/bin"])
    return env | {
        "AWS_ENDPOINT_URL": ENDPOINT,
        "AWS_ACCESS_KEY_ID": "test",
        "AWS_SECRET_ACCESS_KEY": "test",
        "AWS_REGION": "us-east-1",
        "AWS_DEFAULT_REGION": "us-east-1",
        "AWS_CONFIG_FILE": os.devnull,
        "AWS_SHARED_CREDENTIALS_FILE": os.devnull,
        "KB_STACK": STACK,
        "FLOCI_PORT": PORT,
        "FLOCI_RDS_PORTS": "7101-7120",
    }


def run(*command: str, env: dict[str, str], **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=ROOT, env=env, check=False, **kwargs)  # noqa: S603 - fixed commands


def wait_until(ready, seconds: int) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if ready():
            return True
        time.sleep(1)
    return False


def docker_ready(env: dict[str, str]) -> bool:
    return run("docker", "info", env=env, capture_output=True).returncode == 0


def floci_ready() -> bool:
    try:
        with urllib.request.urlopen(f"{ENDPOINT}/_floci/health", timeout=2) as response:  # noqa: S310
            return response.status == 200
    except OSError:
        return False


def remove_stack(env: dict[str, str]) -> None:
    run("docker", "compose", "down", "--volumes", "--timeout", "40", env=env)
    # Anything Floci started but could not remove is still attached to the stack's network.
    left = run(
        "docker", "ps", "-aq", "--filter", f"network={STACK}", env=env, capture_output=True, text=True
    ).stdout.split()
    if left:
        print(f"Removing {len(left)} container(s) left behind by Floci")
        run("docker", "rm", "-f", "-v", *left, env=env, stdout=subprocess.DEVNULL)
        run("docker", "network", "rm", STACK, env=env, capture_output=True)


def start_stack(env: dict[str, str]) -> None:
    if not docker_ready(env):
        print("Docker is not running; starting it")
        run("docker", "desktop", "start", "--detach", env=env)
        if not wait_until(lambda: docker_ready(env), DOCKER_START_SECONDS):
            raise NotRun("Docker did not start")
    if shutil.which("ollama", path=env["PATH"]):  # without it, the model tests skip themselves
        run("make", "ollama", env=env)
    remove_stack(env)  # a previous run may have been interrupted
    if run("docker", "compose", "up", "-d", "--quiet-pull", env=env).returncode != 0:
        raise NotRun("the Floci stack did not start")
    if not wait_until(floci_ready, 60):
        raise NotRun("Floci did not become healthy")


def summarize() -> dict:
    suite = next(ET.parse(JUNIT).getroot().iter("testsuite"))  # noqa: S314 - our own pytest output
    total, failed, errors, skipped = (
        int(suite.get(k, 0)) for k in ("tests", "failures", "errors", "skipped")
    )
    bad = [
        c.get("name")
        for c in suite.iter("testcase")
        if c.find("failure") is not None or c.find("error") is not None
    ]
    reasons = sorted({s.get("message", "") for s in suite.iter("skipped")})
    return {
        "passed": total - failed - errors - skipped,
        "failed": failed + errors,
        "skipped": skipped,
        "failed_tests": bad,
        "skip_reasons": reasons,
    }


def write_result(**fields) -> None:
    temporary = RESULT.with_suffix(".tmp")
    temporary.write_text(json.dumps(fields, indent=2) + "\n")
    temporary.replace(RESULT)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pytest_args", nargs="*", help="passed to pytest, for example: -- -k pgvector")
    pytest_args = parser.parse_args().pytest_args

    STATE.mkdir(exist_ok=True)
    lock = (STATE / "lock").open("w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("An integration run is already in progress")
        return 3

    env = test_env()
    commit = run(
        "git", "rev-parse", "--short", "HEAD", env=env, capture_output=True, text=True
    ).stdout.strip()
    started = {"commit": commit, "started": datetime.now().astimezone().isoformat(timespec="seconds")}
    write_result(status="running", **started)
    JUNIT.unlink(missing_ok=True)
    clock = time.monotonic()
    try:
        start_stack(env)
        code = run(
            "uv",
            "run",
            "pytest",
            "tests/integration",
            "-v",
            "-rs",
            f"--junitxml={JUNIT}",
            *pytest_args,
            env=env,
        ).returncode
        summary = summarize() if JUNIT.exists() else {"detail": f"pytest exited with code {code}"}
        write_result(status="passed" if code == 0 else "failed", **summary, **started)
    except NotRun as reason:
        print(f"Integration tests did not run: {reason}", file=sys.stderr)
        write_result(status="not_run", detail=str(reason), **started)
        code = 4
    except BaseException as error:
        write_result(status="not_run", detail=f"interrupted: {type(error).__name__}", **started)
        raise
    finally:
        if docker_ready(env):
            with (STATE / "floci.log").open("w") as log:
                run("docker", "compose", "logs", "--no-color", env=env, stdout=log, stderr=subprocess.STDOUT)
            remove_stack(env)
        print(f"Finished in {time.monotonic() - clock:.0f}s")
    return code


if __name__ == "__main__":
    sys.exit(main())
