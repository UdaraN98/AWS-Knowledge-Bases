"""A small CDK app with the shape of the real one: Data, Auth and Api stacks that use each other.

It proves that Floci accepts what CDK generates. The real stacks will live in infra/.
"""

import os
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import aws_apigatewayv2 as apigw
from aws_cdk import aws_cognito as cognito
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_rds as rds
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_s3_notifications as s3n
from aws_cdk import aws_sqs as sqs
from aws_cdk import custom_resources as cr
from aws_cdk.aws_apigatewayv2_authorizers import HttpJwtAuthorizer
from aws_cdk.aws_apigatewayv2_integrations import HttpLambdaIntegration
from aws_cdk.aws_lambda_event_sources import SqsEventSource

CODE = os.environ.get("PROBE_CODE", str(Path(__file__).parent / "functions"))


def database_function(scope, name: str, handler: str, cluster: rds.DatabaseCluster, **options):
    function = lambda_.Function(
        scope,
        name,
        runtime=lambda_.Runtime.PYTHON_3_13,
        architecture=lambda_.Architecture.ARM_64,
        code=lambda_.Code.from_asset(CODE, exclude=["__pycache__"]),
        handler=f"handlers.{handler}",
        environment={"CLUSTER_ARN": cluster.cluster_arn, "SECRET_ARN": cluster.secret.secret_arn},
        **options,
    )
    cluster.grant_data_api_access(function)
    return function


class Data(cdk.Stack):
    def __init__(self, scope, name, **options):
        super().__init__(scope, name, **options)
        vpc = ec2.Vpc(
            self,
            "Vpc",
            max_azs=2,
            nat_gateways=0,
            subnet_configuration=[
                ec2.SubnetConfiguration(name="db", subnet_type=ec2.SubnetType.PRIVATE_ISOLATED)
            ],
        )
        self.cluster = rds.DatabaseCluster(
            self,
            "Database",
            engine=rds.DatabaseClusterEngine.aurora_postgres(
                version=rds.AuroraPostgresEngineVersion.of("17.4", "17")
            ),
            credentials=rds.Credentials.from_generated_secret("kbadmin"),
            default_database_name="kb",
            enable_data_api=True,
            serverless_v2_min_capacity=0,
            serverless_v2_max_capacity=1,
            writer=rds.ClusterInstance.serverless_v2("writer"),
            vpc=vpc,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_ISOLATED),
            storage_encrypted=True,
            removal_policy=cdk.RemovalPolicy.DESTROY,
        )
        migrate = database_function(self, "Migrate", "migrate", self.cluster, timeout=cdk.Duration.minutes(5))
        migrations = cdk.CustomResource(
            self,
            "Migrations",
            service_token=cr.Provider(self, "MigrationProvider", on_event_handler=migrate).service_token,
            properties={"version": "1"},
        )
        migrations.node.add_dependency(self.cluster)

        self.bucket = s3.Bucket(
            self,
            "Documents",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
            enforce_ssl=True,
            versioned=True,
            removal_policy=cdk.RemovalPolicy.DESTROY,
        )
        self.uploads = sqs.Queue(
            self,
            "Uploads",
            visibility_timeout=cdk.Duration.seconds(180),
            dead_letter_queue=sqs.DeadLetterQueue(
                queue=sqs.Queue(self, "FailedUploads"), max_receive_count=3
            ),
        )
        self.bucket.add_event_notification(
            s3.EventType.OBJECT_CREATED,
            s3n.SqsDestination(self.uploads),
            s3.NotificationKeyFilter(prefix="incoming/"),
        )
        cdk.CfnOutput(self, "Bucket", value=self.bucket.bucket_name)
        cdk.CfnOutput(self, "ClusterArn", value=self.cluster.cluster_arn)
        cdk.CfnOutput(self, "SecretArn", value=self.cluster.secret.secret_arn)


class Auth(cdk.Stack):
    def __init__(self, scope, name, **options):
        super().__init__(scope, name, **options)
        self.pool = cognito.UserPool(self, "Users", removal_policy=cdk.RemovalPolicy.DESTROY)
        self.client = self.pool.add_client("Cli", auth_flows=cognito.AuthFlow(user_password=True))
        cdk.CfnOutput(self, "PoolId", value=self.pool.user_pool_id)
        cdk.CfnOutput(self, "ClientId", value=self.client.user_pool_client_id)


class Api(cdk.Stack):
    def __init__(self, scope, name, data: Data, auth: Auth, **options):
        super().__init__(scope, name, **options)
        timeout = cdk.Duration.seconds(30)
        ingest = database_function(self, "Ingest", "ingest", data.cluster, timeout=timeout)
        ingest.add_event_source(
            SqsEventSource(
                data.uploads, max_batching_window=cdk.Duration.seconds(1), report_batch_item_failures=True
            )
        )
        api = apigw.HttpApi(self, "Http")
        api.add_routes(
            path="/uploads",
            methods=[apigw.HttpMethod.GET],
            integration=HttpLambdaIntegration(
                "List", database_function(self, "List", "api", data.cluster, timeout=timeout)
            ),
            # Not HttpUserPoolAuthorizer: it hardcodes the issuer's AWS address. The pool's own URL is right
            # on AWS and on Floci.
            authorizer=HttpJwtAuthorizer(
                "Jwt", auth.pool.user_pool_provider_url, jwt_audience=[auth.client.user_pool_client_id]
            ),
        )
        cdk.CfnOutput(self, "ApiId", value=api.http_api_id)


app = cdk.App()
data = Data(app, "probe-data")
auth = Auth(app, "probe-auth")
Api(app, "probe-api", data=data, auth=auth)
cdk.Tags.of(app).add("project", "kb")
app.synth()
