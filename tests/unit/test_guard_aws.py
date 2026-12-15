"""The guard hook must block commands that could reach real AWS, and nothing else."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[2] / ".claude" / "hooks" / "guard_aws.py"
LOCAL_ENV = {"AWS_ENDPOINT_URL": "http://localhost:4566"}


def run_hook(command: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    base = {k: v for k, v in os.environ.items() if not k.startswith("AWS_")}
    return subprocess.run(
        [sys.executable, str(HOOK)],
        input=json.dumps({"tool_name": "Bash", "tool_input": {"command": command}}),
        env=base | (LOCAL_ENV if env is None else env),
        capture_output=True,
        text=True,
        check=False,
    )


BLOCKED = [
    "aws s3 ls --profile default",
    "aws --profile=prod s3 ls",
    "aws s3 ls --endpoint-url https://s3.us-east-1.amazonaws.com",
    "aws s3 ls --endpoint-url=https://s3.us-east-1.amazonaws.com",
    "aws configure set region us-east-1",
    "aws login",
    "aws sso login",
    "unset AWS_ENDPOINT_URL",
    "unset AWS_ENDPOINT_URL && aws s3 ls",
    "export AWS_PROFILE=default",
    "AWS_PROFILE=default aws s3 ls",
    "AWS_ACCESS_KEY_ID=AKIAEXAMPLE aws s3 ls",
    "AWS_ENDPOINT_URL= aws s3 ls",
    "AWS_ENDPOINT_URL=https://s3.amazonaws.com aws s3 ls",
    "AWS_ENDPOINT_URL=http://localhost.evil.example aws s3 ls",
    "AWS_IGNORE_CONFIGURED_ENDPOINT_URLS=true aws s3 ls",
    "env -u AWS_ENDPOINT_URL aws s3 ls",
    "env -i aws s3 ls",
    "cdk deploy --all",
    "npx cdk deploy",
    "npx -y aws-cdk@2 destroy",
    "uv run cdk bootstrap",
    "cd infra && cdk deploy Data",
    "cd infra\ncdk deploy Data",
    "curl https://bedrock-runtime.us-east-1.amazonaws.com/",
    "cat ~/.aws/credentials",
    "bash -c 'aws s3 ls --profile default'",
    'echo "$(aws s3 ls --profile default)"',
    "echo `aws s3 ls --profile default`",
    "time aws s3 ls --profile default",
    "echo it's; aws s3 ls --profile default",
    "python -c \"import boto3; boto3.Session(profile_name='default')\"",
]

ALLOWED = [
    "aws s3 ls",
    "aws s3 ls --endpoint-url http://localhost:4566",
    "AWS_ENDPOINT_URL=http://localhost:4566 aws s3 ls",
    "AWS_REGION=us-east-1 aws s3 ls",
    "AWS_PAGER='' aws sts get-caller-identity",
    "make local-up",
    "make local-deploy",
    "make aws-diff",  # settings.json asks the user; the hook stays out of it
    "cdk synth",
    "cdk ls",
    "git commit -m 'block aws --profile and amazonaws.com'",
    "grep -rn amazonaws.com docs/",
    "rg 'cdk deploy' README.md",
    "uv run pytest tests/unit -q",
    "docker compose up -d",
    "ls -la",
]


@pytest.mark.parametrize("command", BLOCKED)
def test_blocks(command):
    result = run_hook(command)
    assert result.returncode == 2, command
    assert "Blocked" in result.stderr


@pytest.mark.parametrize("command", ALLOWED)
def test_allows(command):
    result = run_hook(command)
    assert result.returncode == 0, f"{command}: {result.stderr}"


@pytest.mark.parametrize("command", ["aws s3 ls", "cdk diff"])
def test_blocks_when_local_endpoint_is_missing(command):
    assert run_hook(command, env={}).returncode == 2


def test_inline_local_endpoint_is_enough():
    result = run_hook("AWS_ENDPOINT_URL=http://localhost:4566 aws s3 ls", env={})
    assert result.returncode == 0


def test_malformed_input_is_blocked():
    result = subprocess.run(
        [sys.executable, str(HOOK)], input="not json", capture_output=True, text=True, check=False
    )
    assert result.returncode == 2
