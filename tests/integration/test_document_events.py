"""The ingestion path: an upload to S3 reaches a Lambda through SQS, and the Lambda can read it."""

import io
import json
import zipfile

import pytest
import requests
from conftest import wait_for

HANDLER = """
import json
from urllib.parse import unquote_plus

import boto3

s3 = boto3.client("s3")


def handler(event, context):
    for message in event["Records"]:
        for record in json.loads(message["body"]).get("Records", []):
            bucket = record["s3"]["bucket"]["name"]
            key = unquote_plus(record["s3"]["object"]["key"])
            text = s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode()
            s3.put_object(Bucket=bucket, Key=key.replace("uploads/", "processed/", 1), Body=text.upper())
"""


@pytest.fixture
def pipeline(aws, name):
    s3, sqs, iam, lam = aws("s3"), aws("sqs"), aws("iam"), aws("lambda")

    s3.create_bucket(Bucket=name)
    queue_url = sqs.create_queue(QueueName=name, Attributes={"VisibilityTimeout": "60"})["QueueUrl"]
    queue_arn = sqs.get_queue_attributes(QueueUrl=queue_url, AttributeNames=["QueueArn"])["Attributes"][
        "QueueArn"
    ]
    statement = {
        "Effect": "Allow",
        "Principal": {"Service": "s3.amazonaws.com"},
        "Action": "sqs:SendMessage",
        "Resource": queue_arn,
        "Condition": {"ArnEquals": {"aws:SourceArn": f"arn:aws:s3:::{name}"}},
    }
    policy = json.dumps({"Version": "2012-10-17", "Statement": [statement]})
    sqs.set_queue_attributes(QueueUrl=queue_url, Attributes={"Policy": policy})
    s3.put_bucket_notification_configuration(
        Bucket=name,
        NotificationConfiguration={
            "QueueConfigurations": [
                {
                    "QueueArn": queue_arn,
                    "Events": ["s3:ObjectCreated:*"],
                    "Filter": {"Key": {"FilterRules": [{"Name": "prefix", "Value": "uploads/"}]}},
                }
            ]
        },
    )

    trust = {"Effect": "Allow", "Principal": {"Service": "lambda.amazonaws.com"}, "Action": "sts:AssumeRole"}
    role = iam.create_role(
        RoleName=name, AssumeRolePolicyDocument=json.dumps({"Version": "2012-10-17", "Statement": [trust]})
    )["Role"]["Arn"]
    package = io.BytesIO()
    with zipfile.ZipFile(package, "w") as archive:
        archive.writestr("app.py", HANDLER)
    lam.create_function(
        FunctionName=name,
        Runtime="python3.13",
        Architectures=["arm64"],
        Handler="app.handler",
        Role=role,
        Timeout=30,
        MemorySize=256,
        Code={"ZipFile": package.getvalue()},
    )
    lam.get_waiter("function_active_v2").wait(FunctionName=name)
    mapping = lam.create_event_source_mapping(EventSourceArn=queue_arn, FunctionName=name, BatchSize=5)

    yield name

    lam.delete_event_source_mapping(UUID=mapping["UUID"])
    lam.delete_function(FunctionName=name)
    iam.delete_role(RoleName=name)
    sqs.delete_queue(QueueUrl=queue_url)
    for item in s3.list_objects_v2(Bucket=name).get("Contents", []):
        s3.delete_object(Bucket=name, Key=item["Key"])
    s3.delete_bucket(Bucket=name)


def test_upload_is_processed_by_lambda(aws, pipeline):
    s3 = aws("s3")
    s3.put_object(Bucket=pipeline, Key="uploads/team notes.txt", Body=b"hello from s3")

    def processed():
        found = s3.list_objects_v2(Bucket=pipeline, Prefix="processed/").get("Contents", [])
        return [item["Key"] for item in found]

    # The first run may download the Lambda runtime image.
    assert wait_for(processed, "the Lambda to process the upload", seconds=240) == [
        "processed/team notes.txt"
    ]
    body = s3.get_object(Bucket=pipeline, Key="processed/team notes.txt")["Body"].read()
    assert body == b"HELLO FROM S3"


def test_presigned_upload_enforces_size_limit(aws, name):
    s3 = aws("s3")
    s3.create_bucket(Bucket=name)
    post = s3.generate_presigned_post(
        name, "uploads/doc.txt", Conditions=[["content-length-range", 1, 10]], ExpiresIn=60
    )
    try:
        small = requests.post(post["url"], data=post["fields"], files={"file": b"small"}, timeout=10)
        assert small.status_code == 204
        large = requests.post(post["url"], data=post["fields"], files={"file": b"x" * 11}, timeout=10)
        assert large.status_code == 400
        assert "EntityTooLarge" in large.text
        assert s3.get_object(Bucket=name, Key="uploads/doc.txt")["Body"].read() == b"small"
    finally:
        s3.delete_object(Bucket=name, Key="uploads/doc.txt")
        s3.delete_bucket(Bucket=name)
