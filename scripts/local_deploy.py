#!/usr/bin/env python3
"""Deploy the CDK app to the local Floci stack, and prepare Postman to test it.

`make local-deploy` runs this. The integration tests use the same functions, so they check what people run.
It can only reach this machine: every inherited AWS setting is dropped and replaced by local ones.
"""

import contextlib
import json
import os
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from urllib.parse import urlsplit

import boto3
from botocore.exceptions import BotoCoreError, ClientError

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "tests" / "integration" / "cdk_probe"  # replaced by infra/ in phase 2
STACK_PREFIX = "probe-"
CDK_CLI = "aws-cdk@2.1151.0"
COLLECTION = ROOT / "postman" / "local.postman_collection.json"
POSTMAN_ENVIRONMENT = ROOT / "postman" / "local.postman_environment.json"  # generated, not committed
DEMO_USER = "ana"


class DeployError(Exception):
    pass


def local_env(endpoint: str) -> dict[str, str]:
    """The current environment with nothing in it that could reach a real AWS account."""
    parts = urlsplit(endpoint)
    if parts.hostname not in {"localhost", "127.0.0.1"} or not parts.port:
        raise DeployError(f"{endpoint} is not a local address with a port")
    return {k: v for k, v in os.environ.items() if not k.startswith("AWS_")} | {
        "AWS_ENDPOINT_URL": endpoint,
        # CDK puts the bucket name in the host, and only this public name resolves that way to 127.0.0.1.
        "AWS_ENDPOINT_URL_S3": f"http://s3.localhost.floci.io:{parts.port}",
        "AWS_ACCESS_KEY_ID": "test",
        "AWS_SECRET_ACCESS_KEY": "test",
        "AWS_REGION": "us-east-1",
        "AWS_DEFAULT_REGION": "us-east-1",
        "AWS_CONFIG_FILE": os.devnull,
        "AWS_SHARED_CREDENTIALS_FILE": os.devnull,
        "CDK_DISABLE_CLI_TELEMETRY": "true",
        # cdk.json starts the app with `python`, which has to be this one.
        "PATH": os.pathsep.join([str(Path(sys.executable).parent), os.environ["PATH"]]),
    }


def client(service: str, endpoint: str):
    return boto3.client(
        service,
        endpoint_url=endpoint,
        region_name="us-east-1",
        aws_access_key_id="test",
        aws_secret_access_key="test",  # noqa: S106 - Floci's dummy credentials
    )


def cdk(*args: str, env: dict[str, str], output: Path) -> str:
    result = subprocess.run(  # noqa: S603 - fixed command
        ["npx", "--yes", CDK_CLI, *args, "--output", str(output), "--no-notices", "--ci"],  # noqa: S607
        cwd=APP,
        env=env,
        capture_output=True,
        text=True,
        timeout=900,
        check=False,
    )
    log = result.stdout + result.stderr
    if result.returncode != 0:
        raise DeployError(f"cdk {args[0]} failed:\n{log[-6000:]}")
    return log


def stacks(endpoint: str) -> list[dict]:
    found = client("cloudformation", endpoint).describe_stacks()["Stacks"]
    return [s for s in found if s["StackName"].startswith(STACK_PREFIX)]


def stack_outputs(endpoint: str) -> dict[str, str]:
    return {o["OutputKey"]: o["OutputValue"] for s in stacks(endpoint) for o in s.get("Outputs", [])}


def api_url(endpoint: str, outputs: dict[str, str]) -> str:
    return f"http://{outputs['ApiId']}.execute-api.localhost.floci.io:{urlsplit(endpoint).port}"


def set_demo_password(endpoint: str, outputs: dict[str, str]) -> str:
    """Create the demo user if needed and give it a new random password."""
    cognito = client("cognito-idp", endpoint)
    pool, password = outputs["PoolId"], f"Aa1!{uuid.uuid4().hex}"
    with contextlib.suppress(cognito.exceptions.UsernameExistsException):
        cognito.admin_create_user(UserPoolId=pool, Username=DEMO_USER, MessageAction="SUPPRESS")
    cognito.admin_set_user_password(UserPoolId=pool, Username=DEMO_USER, Password=password, Permanent=True)
    return password


def write_postman_environment(endpoint: str, outputs: dict[str, str], password: str, path: Path) -> None:
    values = {
        "flociUrl": endpoint,
        "apiUrl": api_url(endpoint, outputs),
        "bucket": outputs["Bucket"],
        "clientId": outputs["ClientId"],
        "chatModel": os.environ.get("CHAT_MODEL", "qwen3.5:9b"),
        "username": DEMO_USER,
        "password": password,
        "accessToken": "",
    }
    secret = {"password", "accessToken"}
    environment = {
        "name": "AWS Knowledge Bases (local)",
        "values": [
            {"key": k, "value": v, "type": "secret" if k in secret else "default", "enabled": True}
            for k, v in values.items()
        ],
        "_postman_variable_scope": "environment",
    }
    path.write_text(json.dumps(environment, indent=2) + "\n")


def main() -> int:
    endpoint = f"http://localhost:{os.environ.get('FLOCI_PORT', '4566')}"
    try:
        env = local_env(endpoint)
        try:
            account = client("sts", endpoint).get_caller_identity()["Account"]
        except (BotoCoreError, ClientError):
            raise DeployError("Floci is not running. Start it with 'make local-up'.") from None
        if account != "000000000000":
            raise DeployError("the server on this port is not Floci")
        with tempfile.TemporaryDirectory() as output:
            print("Preparing CDK (the first time takes longest)...", flush=True)
            cdk("bootstrap", env=env, output=Path(output))
            print("Deploying...", flush=True)
            cdk("deploy", "--all", "--require-approval", "never", env=env, output=Path(output))
        outputs = stack_outputs(endpoint)
        write_postman_environment(
            endpoint, outputs, set_demo_password(endpoint, outputs), POSTMAN_ENVIRONMENT
        )
    except DeployError as error:
        print(f"Not deployed: {error}", file=sys.stderr)
        return 1
    print(f"\nDeployed. API: {api_url(endpoint, outputs)}/uploads")
    print("Test it with 'make test-postman', or import both files in postman/ into Postman.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
