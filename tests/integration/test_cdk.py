"""CDK (Python) deploys database, sign-in and API stacks to Floci, and what it deploys works together."""

import json
import os
import shutil
import subprocess

import boto3
import local_deploy
import pytest
import requests
from conftest import CHAT_MODEL, require_model, wait_for

NEWMAN = "newman@6.2.3"


@pytest.fixture(scope="session")
def endpoint() -> str:
    return os.environ["AWS_ENDPOINT_URL"]


@pytest.fixture(scope="module")
def code(tmp_path_factory):
    """A copy of the Lambda code, so a test can change it."""
    copy = tmp_path_factory.mktemp("cdk") / "functions"
    shutil.copytree(local_deploy.APP / "functions", copy, ignore=shutil.ignore_patterns("__pycache__"))
    return copy


@pytest.fixture(scope="module")
def cdk(endpoint, code):
    env = local_deploy.local_env(endpoint) | {"PROBE_CODE": str(code)}
    return lambda *args: local_deploy.cdk(*args, env=env, output=code.parent / "out")


@pytest.fixture(scope="module")
def outputs(cdk, endpoint) -> dict[str, str]:
    cdk("bootstrap")
    cdk("deploy", "--all", "--require-approval", "never")
    outputs = local_deploy.stack_outputs(endpoint)
    yield outputs
    # CDK's own auto_delete_objects does not work on Floci: its function calls https://<bucket>.floci, which
    # Floci's certificate does not cover.
    boto3.resource("s3").Bucket(outputs["Bucket"]).object_versions.delete()
    cdk("destroy", "--all", "--force")
    assert local_deploy.stacks(endpoint) == []


@pytest.fixture(scope="module")
def call(outputs, endpoint, aws):
    password = local_deploy.set_demo_password(endpoint, outputs)
    token = aws("cognito-idp").initiate_auth(
        ClientId=outputs["ClientId"],
        AuthFlow="USER_PASSWORD_AUTH",
        AuthParameters={"USERNAME": local_deploy.DEMO_USER, "PASSWORD": password},
    )["AuthenticationResult"]["AccessToken"]
    url = f"{local_deploy.api_url(endpoint, outputs)}/uploads"

    def call(signed_in: bool = True) -> requests.Response:
        headers = {"Authorization": f"Bearer {token}"} if signed_in else {}
        return requests.get(url, headers=headers, timeout=60)

    return call


def test_migration_ran_during_the_deploy(outputs, aws):
    records = aws("rds-data").execute_statement(
        resourceArn=outputs["ClusterArn"],
        secretArn=outputs["SecretArn"],
        database="kb",
        sql="SELECT extname FROM pg_extension WHERE extname = 'vector'",
    )["records"]
    assert records == [[{"stringValue": "vector"}]]


def test_api_needs_a_token(call):
    wait_for(lambda: call().status_code == 200, "a valid token to be accepted")
    assert call(signed_in=False).status_code == 401


def test_upload_travels_through_every_stack(outputs, aws, call):
    aws("s3").put_object(Bucket=outputs["Bucket"], Key="incoming/report.txt", Body=b"text")
    aws("s3").put_object(Bucket=outputs["Bucket"], Key="elsewhere/ignored.txt", Body=b"text")
    keys = wait_for(lambda: call().json()["keys"], "the upload to reach the database", seconds=90)
    assert keys == ["incoming/report.txt"]


def test_second_deploy_updates_code_and_keeps_data(cdk, code, outputs, aws, call):
    aws("s3").put_object(Bucket=outputs["Bucket"], Key="incoming/kept.txt", Body=b"text")
    wait_for(lambda: "incoming/kept.txt" in call().json()["keys"], "the upload to arrive", seconds=90)

    handlers = code / "handlers.py"
    handlers.write_text(handlers.read_text().replace('VERSION = "v1"', 'VERSION = "v2"'))
    cdk("deploy", "--all", "--require-approval", "never")

    body = wait_for(lambda: (r := call().json())["version"] == "v2" and r, "the new code", seconds=60)
    assert "incoming/kept.txt" in body["keys"]


def test_generated_templates_protect_the_bucket(outputs, aws):
    """Security settings must be applied, not just accepted."""
    s3, bucket = aws("s3"), outputs["Bucket"]
    assert all(s3.get_public_access_block(Bucket=bucket)["PublicAccessBlockConfiguration"].values())
    assert s3.get_bucket_versioning(Bucket=bucket)["Status"] == "Enabled"
    policy = json.loads(s3.get_bucket_policy(Bucket=bucket)["Policy"])
    assert any(s["Effect"] == "Deny" for s in policy["Statement"])


@pytest.fixture(scope="module")
def newman(outputs, endpoint, tmp_path_factory):
    environment = tmp_path_factory.mktemp("postman") / "environment.json"
    password = local_deploy.set_demo_password(endpoint, outputs)
    local_deploy.write_postman_environment(endpoint, outputs, password, environment)

    def run(*folders: str) -> None:
        command = ["npx", "--yes", NEWMAN, "run", str(local_deploy.COLLECTION), "-e", str(environment)]
        for folder in folders:
            command += ["--folder", folder]
        result = subprocess.run(command, capture_output=True, text=True, timeout=300, check=False)
        assert result.returncode == 0, result.stdout[-6000:] + result.stderr[-2000:]

    return run


def test_postman_collection(newman):
    newman("1. Local stack", "2. Sign in", "3. Uploads")


@pytest.mark.model
def test_postman_model_request(newman):
    require_model(CHAT_MODEL)
    newman("4. Models")
