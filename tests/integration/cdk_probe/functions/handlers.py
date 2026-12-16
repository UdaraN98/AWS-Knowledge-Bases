"""Lambda handlers for the CDK probe. They find AWS the same way locally and on AWS: through boto3."""

import json
import os
import time

import boto3
from botocore.exceptions import ClientError

VERSION = "v1"
MIGRATIONS = [
    "CREATE EXTENSION IF NOT EXISTS vector",
    "CREATE TABLE IF NOT EXISTS uploads (key text PRIMARY KEY, embedding vector(3))",
]


def sql(statement: str, **parameters: str) -> list:
    return (
        boto3.client("rds-data")
        .execute_statement(
            resourceArn=os.environ["CLUSTER_ARN"],
            secretArn=os.environ["SECRET_ARN"],
            database="kb",
            sql=statement,
            parameters=[{"name": k, "value": {"stringValue": v}} for k, v in parameters.items()],
        )
        .get("records", [])
    )


def migrate(event, context):
    if event["RequestType"] != "Delete":
        for attempt in range(60):
            try:
                sql("SELECT 1")
                break
            except ClientError:
                if attempt == 59:
                    raise
                time.sleep(2)
        for statement in MIGRATIONS:
            sql(statement)
    return {"PhysicalResourceId": "migrations"}


def ingest(event, context):
    for record in event["Records"]:
        for s3_event in json.loads(record["body"]).get("Records", []):
            sql(
                "INSERT INTO uploads VALUES (:key, '[1,0,0]'::vector) ON CONFLICT DO NOTHING",
                key=s3_event["s3"]["object"]["key"],
            )


def api(event, context):
    claims = event["requestContext"]["authorizer"]["jwt"]["claims"]
    keys = [row[0]["stringValue"] for row in sql("SELECT key FROM uploads ORDER BY key")]
    return {"statusCode": 200, "body": json.dumps({"sub": claims["sub"], "keys": keys, "version": VERSION})}
