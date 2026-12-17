"""`make local-deploy` must not be able to reach a real AWS account, whatever the shell has set."""

import local_deploy
import pytest


def test_inherited_aws_settings_are_dropped(monkeypatch):
    monkeypatch.setenv("AWS_PROFILE", "company")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "real")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "real")
    monkeypatch.setenv("AWS_ENDPOINT_URL_CLOUDFORMATION", "https://example.com")
    env = local_deploy.local_env("http://localhost:4566")
    assert "AWS_PROFILE" not in env
    assert "AWS_SESSION_TOKEN" not in env
    assert "AWS_ENDPOINT_URL_CLOUDFORMATION" not in env
    assert env["AWS_ACCESS_KEY_ID"] == "test"
    assert env["AWS_ENDPOINT_URL"] == "http://localhost:4566"
    assert env["AWS_SHARED_CREDENTIALS_FILE"] == "/dev/null"


@pytest.mark.parametrize(
    "endpoint", ["https://sts.example.com:443", "http://localhost", "", "http://10.0.0.5:4566"]
)
def test_other_addresses_are_refused(endpoint):
    with pytest.raises(local_deploy.DeployError):
        local_deploy.local_env(endpoint)
