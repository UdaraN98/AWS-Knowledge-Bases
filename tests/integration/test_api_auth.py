"""An HTTP API that accepts Cognito users' tokens and rejects everything else."""

import base64
import io
import json
import uuid
import zipfile

import pytest
import requests
from conftest import wait_for

HANDLER = """
import json


def handler(event, context):
    claims = event["requestContext"]["authorizer"]["jwt"]["claims"]
    return {"statusCode": 200, "body": json.dumps({"sub": claims["sub"]})}
"""


@pytest.fixture(scope="module")
def api(aws):
    name = f"it-{uuid.uuid4().hex[:10]}"
    cognito, gateway, lam, iam = aws("cognito-idp"), aws("apigatewayv2"), aws("lambda"), aws("iam")
    endpoint = gateway.meta.endpoint_url

    pool = cognito.create_user_pool(PoolName=name)["UserPool"]["Id"]
    client = cognito.create_user_pool_client(
        UserPoolId=pool,
        ClientName=name,
        ExplicitAuthFlows=["ALLOW_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"],
    )["UserPoolClient"]["ClientId"]
    password = f"Aa1!{uuid.uuid4().hex}"
    cognito.admin_create_user(UserPoolId=pool, Username="ana", MessageAction="SUPPRESS")
    cognito.admin_set_user_password(UserPoolId=pool, Username="ana", Password=password, Permanent=True)
    tokens = cognito.initiate_auth(
        ClientId=client,
        AuthFlow="USER_PASSWORD_AUTH",
        AuthParameters={"USERNAME": "ana", "PASSWORD": password},
    )["AuthenticationResult"]

    trust = {"Effect": "Allow", "Principal": {"Service": "lambda.amazonaws.com"}, "Action": "sts:AssumeRole"}
    role = iam.create_role(
        RoleName=name, AssumeRolePolicyDocument=json.dumps({"Version": "2012-10-17", "Statement": [trust]})
    )["Role"]["Arn"]
    package = io.BytesIO()
    with zipfile.ZipFile(package, "w") as archive:
        archive.writestr("app.py", HANDLER)
    function = lam.create_function(
        FunctionName=name,
        Runtime="python3.13",
        Architectures=["arm64"],
        Handler="app.handler",
        Role=role,
        Timeout=30,
        Code={"ZipFile": package.getvalue()},
    )["FunctionArn"]
    lam.get_waiter("function_active_v2").wait(FunctionName=name)

    api_id = gateway.create_api(Name=name, ProtocolType="HTTP")["ApiId"]
    lam.add_permission(
        FunctionName=name,
        StatementId="api",
        Action="lambda:InvokeFunction",
        Principal="apigateway.amazonaws.com",
    )
    integration = gateway.create_integration(
        ApiId=api_id, IntegrationType="AWS_PROXY", IntegrationUri=function, PayloadFormatVersion="2.0"
    )["IntegrationId"]
    claims = jwt_claims(tokens["AccessToken"])
    authorizer = gateway.create_authorizer(
        ApiId=api_id,
        Name="cognito",
        AuthorizerType="JWT",
        IdentitySource=["$request.header.Authorization"],
        JwtConfiguration={"Issuer": claims["iss"], "Audience": [client]},
    )["AuthorizerId"]
    gateway.create_route(
        ApiId=api_id,
        RouteKey="GET /whoami",
        Target=f"integrations/{integration}",
        AuthorizationType="JWT",
        AuthorizerId=authorizer,
    )
    gateway.create_stage(ApiId=api_id, StageName="$default", AutoDeploy=True)

    port = endpoint.rsplit(":", 1)[1].rstrip("/")
    api = {
        "url": f"http://{api_id}.execute-api.localhost.floci.io:{port}/whoami",
        "token": tokens["AccessToken"],
        "sub": claims["sub"],
    }
    # Prove a good token works before any test checks that a bad one is refused.
    wait_for(lambda: call(api, api["token"]).status_code == 200, "a valid token to be accepted", seconds=120)
    yield api

    gateway.delete_api(ApiId=api_id)
    lam.delete_function(FunctionName=name)
    iam.delete_role(RoleName=name)
    cognito.delete_user_pool(UserPoolId=pool)


def jwt_claims(token: str) -> dict:
    payload = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


def call(api, token: str | None) -> requests.Response:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return requests.get(api["url"], headers=headers, timeout=60)


def test_signed_in_user_is_identified(api):
    response = call(api, api["token"])
    assert response.status_code == 200
    assert response.json() == {"sub": api["sub"]}


def test_missing_token_is_rejected(api):
    assert call(api, None).status_code == 401


def test_tampered_token_is_rejected(api):
    """Change who the token says the user is, and keep the original signature."""
    header, _, signature = api["token"].split(".")
    forged = jwt_claims(api["token"]) | {"sub": str(uuid.uuid4())}
    payload = base64.urlsafe_b64encode(json.dumps(forged).encode()).rstrip(b"=").decode()
    assert call(api, f"{header}.{payload}.{signature}").status_code == 401
