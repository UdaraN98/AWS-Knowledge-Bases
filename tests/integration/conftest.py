"""Fixtures for tests that run against Floci. Start them with `make test-integration`."""

import os
import time
import uuid
from collections.abc import Callable
from urllib.parse import urlsplit

import boto3
import pytest
import requests
from botocore.config import Config

OLLAMA = "http://127.0.0.1:11434"
EMBED_MODEL = os.environ.get("EMBED_MODEL", "qwen3-embedding:0.6b")
CHAT_MODEL = os.environ.get("CHAT_MODEL", "qwen3.5:9b")


@pytest.fixture(scope="session", autouse=True)
def only_local_aws():
    """Refuse to run against anything but the emulator. These tests create and delete resources."""
    endpoint = os.environ.get("AWS_ENDPOINT_URL", "")
    if urlsplit(endpoint).hostname not in {"localhost", "127.0.0.1"}:
        pytest.exit("AWS_ENDPOINT_URL is not local. Use 'make test-integration'.", returncode=4)
    account = boto3.client("sts").get_caller_identity()["Account"]
    if account != "000000000000":
        pytest.exit(f"Refusing to run against AWS account {account}", returncode=4)


@pytest.fixture(scope="session")
def aws() -> Callable:
    config = Config(read_timeout=180, retries={"total_max_attempts": 1})
    return lambda service: boto3.client(service, config=config)


@pytest.fixture
def name() -> str:
    return f"it-{uuid.uuid4().hex[:10]}"


def wait_for(check: Callable, what: str, seconds: float = 60, every: float = 0.5):
    """Return the first truthy result of check(), or fail after the given time."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if result := check():
            return result
        time.sleep(every)
    pytest.fail(f"timed out after {seconds:.0f}s waiting for {what}")


def require_model(model: str) -> None:
    try:
        tags = requests.get(f"{OLLAMA}/api/tags", timeout=3).json()["models"]
    except requests.RequestException:
        pytest.skip("Ollama is not running")
    if model not in {t["name"] for t in tags}:
        pytest.skip(f"model {model} is not downloaded (run 'make setup')")
