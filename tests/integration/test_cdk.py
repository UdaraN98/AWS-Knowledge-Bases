"""CDK (Python) deploys database, sign-in and API stacks to Floci, and what it deploys works together."""

import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

import boto3
import pytest
import requests
from conftest import wait_for

PROBE = Path(__file__).parent / "cdk_probe"
CDK_CLI = "aws-cdk@2.1151.0"
DEPLOY_SECONDS = 900


class Cdk:
    def __init__(self, workspace: Path):
        self.workspace = workspace
        self.code = workspace / "functions"
        shutil.copytree(PROBE / "functions", self.code, ignore=shutil.ignore_patterns("__pycache__"))
        port = urlsplit(os.environ["AWS_ENDPOINT_URL"]).port
        self.env = os.environ | {
            # CDK puts the bucket name in the host, and only this public name resolves that way to 127.0.0.1.
            "AWS_ENDPOINT_URL_S3": f"http://s3.localhost.floci.io:{port}",
            "CDK_DISABLE_CLI_TELEMETRY": "true",
            "PROBE_CODE": str(self.code),
            "PATH": os.pathsep.join([str(Path(sys.executable).parent), os.environ["PATH"]]),
        }

    def __call__(self, *args: str) -> str:
        command = ["npx", "--yes", CDK_CLI, *args, "--output", str(self.workspace / "out")]
        started = time.monotonic()
        result = subprocess.run(
            [*command, "--no-notices", "--ci"],
            cwd=PROBE,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=DEPLOY_SECONDS,
            check=False,
        )
        output = result.stdout + result.stderr
        print(f"cdk {args[0]}: {time.monotonic() - started:.0f}s")
        if result.returncode != 0:
            pytest.fail(f"cdk {args[0]} failed:\n{output[-6000:]}", pytrace=False)
        return output

    def deploy(self) -> None:
        self("deploy", "--all", "--require-approval", "never")


@pytest.fixture(scope="module")
def cdk(tmp_path_factory):
    cdk = Cdk(tmp_path_factory.mktemp("cdk"))
    cdk("bootstrap")
    cdk.deploy()
    yield cdk
    # CDK's own auto_delete_objects does not work on Floci: its function calls https://<bucket>.floci, which
    # Floci's certificate does not cover.
    boto3.resource("s3").Bucket(stack_outputs()["Bucket"]).object_versions.delete()
    cdk("destroy", "--all", "--force")
    assert probe_stacks() == []


def probe_stacks() -> list[dict]:
    stacks = boto3.client("cloudformation").describe_stacks()["Stacks"]
    return [s for s in stacks if s["StackName"].startswith("probe-")]


def stack_outputs() -> dict[str, str]:
    return {o["OutputKey"]: o["OutputValue"] for s in probe_stacks() for o in s.get("Outputs", [])}


@pytest.fixture(scope="module")
def outputs(cdk) -> dict[str, str]:
    return stack_outputs()


@pytest.fixture(scope="module")
def call(outputs, aws):
    cognito = aws("cognito-idp")
    pool, password = outputs["PoolId"], f"Aa1!{uuid.uuid4().hex}"
    cognito.admin_create_user(UserPoolId=pool, Username="ana", MessageAction="SUPPRESS")
    cognito.admin_set_user_password(UserPoolId=pool, Username="ana", Password=password, Permanent=True)
    token = cognito.initiate_auth(
        ClientId=outputs["ClientId"],
        AuthFlow="USER_PASSWORD_AUTH",
        AuthParameters={"USERNAME": "ana", "PASSWORD": password},
    )["AuthenticationResult"]["AccessToken"]
    port = urlsplit(os.environ["AWS_ENDPOINT_URL"]).port
    url = f"http://{outputs['ApiId']}.execute-api.localhost.floci.io:{port}/uploads"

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


def test_second_deploy_updates_code_and_keeps_data(cdk, outputs, aws, call):
    aws("s3").put_object(Bucket=outputs["Bucket"], Key="incoming/kept.txt", Body=b"text")
    wait_for(lambda: "incoming/kept.txt" in call().json()["keys"], "the upload to arrive", seconds=90)

    handlers = cdk.code / "handlers.py"
    handlers.write_text(handlers.read_text().replace('VERSION = "v1"', 'VERSION = "v2"'))
    cdk.deploy()

    body = wait_for(lambda: (r := call().json())["version"] == "v2" and r, "the new code", seconds=60)
    assert "incoming/kept.txt" in body["keys"]


def test_generated_templates_protect_the_bucket(outputs, aws):
    """Security settings must be applied, not just accepted."""
    s3, bucket = aws("s3"), outputs["Bucket"]
    assert all(s3.get_public_access_block(Bucket=bucket)["PublicAccessBlockConfiguration"].values())
    assert s3.get_bucket_versioning(Bucket=bucket)["Status"] == "Enabled"
    policy = json.loads(s3.get_bucket_policy(Bucket=bucket)["Policy"])
    assert any(s["Effect"] == "Deny" for s in policy["Statement"])
