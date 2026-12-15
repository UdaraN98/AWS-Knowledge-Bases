"""Aurora PostgreSQL with pgvector through the RDS Data API, using the table layout Bedrock requires."""

import json
import uuid

import pytest
from botocore.exceptions import ClientError
from conftest import wait_for

DIMENSIONS = 1024
SCHEMA = [
    "CREATE EXTENSION IF NOT EXISTS vector",
    "CREATE SCHEMA bedrock_integration",
    f"""CREATE TABLE bedrock_integration.bedrock_kb (
        id uuid PRIMARY KEY, embedding vector({DIMENSIONS}), chunks text,
        metadata json, custom_metadata jsonb)""",
    """CREATE INDEX ON bedrock_integration.bedrock_kb
        USING hnsw (embedding vector_cosine_ops) WITH (ef_construction=256)""",
    "CREATE INDEX ON bedrock_integration.bedrock_kb USING gin (to_tsvector('simple', chunks))",
    "CREATE INDEX ON bedrock_integration.bedrock_kb USING gin (custom_metadata)",
]


def vector(*leading: float) -> str:
    return json.dumps([*leading, *[0.0] * (DIMENSIONS - len(leading))])


@pytest.fixture(scope="module")
def sql(aws):
    rds, secrets = aws("rds"), aws("secretsmanager")
    cluster = f"it-{uuid.uuid4().hex[:10]}"
    login = {"username": "kbadmin", "password": uuid.uuid4().hex}
    secret = secrets.create_secret(Name=cluster, SecretString=json.dumps(login))["ARN"]
    arn = rds.create_db_cluster(
        DBClusterIdentifier=cluster,
        Engine="aurora-postgresql",
        DatabaseName="kb",
        MasterUsername=login["username"],
        MasterUserPassword=login["password"],
        EnableHttpEndpoint=True,
        ServerlessV2ScalingConfiguration={"MinCapacity": 0, "MaxCapacity": 1},
    )["DBCluster"]["DBClusterArn"]
    rds.create_db_instance(
        DBInstanceIdentifier=f"{cluster}-1",
        DBClusterIdentifier=cluster,
        DBInstanceClass="db.serverless",
        Engine="aurora-postgresql",
    )
    data = aws("rds-data")

    def execute(statement: str, **parameters: str) -> list:
        bound = [{"name": k, "value": {"stringValue": v}} for k, v in parameters.items()]
        return data.execute_statement(
            resourceArn=arn, secretArn=secret, database="kb", sql=statement, parameters=bound
        ).get("records", [])

    def ready():
        try:
            return execute("SELECT 1")
        except ClientError:
            return None

    wait_for(ready, "Postgres to accept queries", seconds=240, every=2)
    for statement in SCHEMA:
        execute(statement)
    yield execute
    rds.delete_db_instance(DBInstanceIdentifier=f"{cluster}-1", SkipFinalSnapshot=True)
    rds.delete_db_cluster(DBClusterIdentifier=cluster, SkipFinalSnapshot=True)
    secrets.delete_secret(SecretId=secret, ForceDeleteWithoutRecovery=True)


@pytest.fixture(scope="module")
def chunks(sql):
    rows = [
        ("holiday policy", vector(1.0, 0.0), "space-a"),
        ("expense policy", vector(0.8, 0.6), "space-a"),
        ("salary review", vector(1.0, 0.01), "space-b"),
    ]
    for text, embedding, space in rows:
        sql(
            """INSERT INTO bedrock_integration.bedrock_kb VALUES
               (CAST(:id AS uuid), CAST(:embedding AS vector), :chunk, '{}', CAST(:metadata AS jsonb))""",
            id=str(uuid.uuid4()),
            embedding=embedding,
            chunk=text,
            metadata=json.dumps({"space_id": space}),
        )


SEARCH = """SELECT chunks FROM bedrock_integration.bedrock_kb
            WHERE custom_metadata->>'space_id' = ANY(string_to_array(:spaces, ','))
            ORDER BY embedding <=> CAST(:query AS vector) LIMIT 5"""


def search(sql, spaces: str) -> list[str]:
    return [row[0]["stringValue"] for row in sql(SEARCH, spaces=spaces, query=vector(1.0, 0.0))]


def test_pgvector_supports_hnsw(sql):
    version = sql("SELECT extversion FROM pg_extension WHERE extname = 'vector'")[0][0]["stringValue"]
    assert tuple(int(part) for part in version.split(".")[:2]) >= (0, 5)


def test_nearest_chunks_come_first(sql, chunks):
    assert search(sql, "space-a,space-b") == ["holiday policy", "salary review", "expense policy"]


def test_search_is_limited_to_the_given_spaces(sql, chunks):
    assert search(sql, "space-a") == ["holiday policy", "expense policy"]
    assert search(sql, "space-unknown") == []


def test_wrong_vector_size_is_rejected(sql):
    with pytest.raises(ClientError, match="expected 1024 dimensions"):
        sql(
            """INSERT INTO bedrock_integration.bedrock_kb (id, embedding)
               VALUES (gen_random_uuid(), CAST(:embedding AS vector))""",
            embedding="[1,2,3]",
        )
