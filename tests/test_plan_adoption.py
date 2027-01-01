"""Adopting what a hard-stopped apply created but never recorded (Release 4, B8).

The live interruption drill's third run: CodeBuild ended the apply 13 s after it
created a DynamoDB table, with no shutdown window. The state recorded nothing, and
the recovery apply failed with AlreadyExists on S3, DynamoDB, IAM and CloudWatch Logs.
"""

import json

import pytest
from botocore.exceptions import ClientError
from davdeploy.plan_adoption import ADOPTABLE, AdoptionConflict, adoption_imports

from tests.test_generated_terraform_plan import ownership_scope, proposal, runner

TAG = "project-tag-value"
ACCOUNT = "654654474502"
REGION = "eu-west-1"


def _missing(code):
    return ClientError({"Error": {"Code": code, "Message": "absent"}}, "Op")


class _Clients:
    """One fake per AWS client: each answers exactly the reads plan_adoption makes."""

    def __init__(self, existing, *, broken=()):
        self.existing = existing  # {resource_type: {name: tags}}
        self.broken = set(broken)
        self.calls = []

    def client(self, service, **_kwargs):
        fakes = self

        class Client:
            def __getattr__(self, operation):
                def call(**kwargs):
                    fakes.calls.append((service, operation))
                    if service in fakes.broken:
                        raise _missing("AccessDenied")
                    return getattr(fakes, f"{service}_{operation}")(**kwargs)
                return call
        return Client()

    def _tags(self, kind, name):
        return self.existing.get(kind, {}).get(name)

    def s3_get_bucket_tagging(self, Bucket, ExpectedBucketOwner):
        tags = self._tags("aws_s3_bucket", Bucket)
        if tags is None:
            raise _missing("NoSuchBucket")
        return {"TagSet": [{"Key": k, "Value": v} for k, v in tags.items()]}

    def dynamodb_describe_table(self, TableName):
        if self._tags("aws_dynamodb_table", TableName) is None:
            raise _missing("ResourceNotFoundException")
        return {"Table": {"TableArn": f"arn:table/{TableName}"}}

    def dynamodb_list_tags_of_resource(self, ResourceArn):
        tags = self._tags("aws_dynamodb_table", ResourceArn.split("/")[-1])
        return {"Tags": [{"Key": k, "Value": v} for k, v in tags.items()]}

    def iam_get_role(self, RoleName):
        tags = self._tags("aws_iam_role", RoleName)
        if tags is None:
            raise _missing("NoSuchEntity")
        return {"Role": {"Tags": [{"Key": k, "Value": v} for k, v in tags.items()]}}

    def logs_describe_log_groups(self, logGroupNamePrefix):
        found = [name for name in self.existing.get("aws_cloudwatch_log_group", {}) if name.startswith(logGroupNamePrefix)]
        return {"logGroups": [{"logGroupName": name, "logGroupArn": f"arn:log-group:{name}"} for name in found]}

    def logs_list_tags_for_resource(self, resourceArn):
        return {"tags": self._tags("aws_cloudwatch_log_group", resourceArn.split("log-group:")[1])}

    def lambda_get_function(self, FunctionName):
        tags = self._tags("aws_lambda_function", FunctionName)
        if tags is None:
            raise _missing("ResourceNotFoundException")
        return {"Tags": tags}

    def sqs_get_queue_url(self, QueueName, QueueOwnerAWSAccountId):
        if self._tags("aws_sqs_queue", QueueName) is None:
            raise _missing("AWS.SimpleQueueService.NonExistentQueue")
        return {"QueueUrl": f"https://sqs.{REGION}.amazonaws.com/{QueueOwnerAWSAccountId}/{QueueName}"}

    def sqs_list_queue_tags(self, QueueUrl):
        return {"Tags": self._tags("aws_sqs_queue", QueueUrl.rsplit("/", 1)[1])}

    def apigatewayv2_get_apis(self, **_kwargs):
        items = []
        for name, tags in self.existing.get("aws_apigatewayv2_api", {}).items():
            for index, copy_tags in enumerate(tags if isinstance(tags, list) else [tags]):
                items.append({"Name": name, "ApiId": f"api{index}", "Tags": copy_tags})
        return {"Items": items}

    def ecr_describe_repositories(self, registryId, repositoryNames):
        if self._tags("aws_ecr_repository", repositoryNames[0]) is None:
            raise _missing("RepositoryNotFoundException")
        return {"repositories": [{"repositoryArn": f"arn:repository/{repositoryNames[0]}"}]}

    def ecr_list_tags_for_resource(self, resourceArn):
        tags = self._tags("aws_ecr_repository", resourceArn.split("/")[-1])
        return {"tags": [{"Key": k, "Value": v} for k, v in tags.items()]}


NAMES = {
    "aws_s3_bucket": "davdeploy-654654474502-abc",
    "aws_dynamodb_table": "davdeploy-abc-table",
    "aws_iam_role": "davdeploy-abc-role",
    "aws_cloudwatch_log_group": "/aws/lambda/davdeploy-abc-api",
    "aws_lambda_function": "davdeploy-abc-api",
    "aws_sqs_queue": "davdeploy-abc-jobs",
    "aws_apigatewayv2_api": "davdeploy-abc-http",
    "aws_ecr_repository": "davdeploy-abc-image",
}
IDS = {
    "aws_sqs_queue": f"https://sqs.{REGION}.amazonaws.com/{ACCOUNT}/davdeploy-abc-jobs",
    "aws_apigatewayv2_api": "api0",
}


def _config():
    return {"resource": {kind: {"main": {ADOPTABLE[kind][0]: NAMES[kind]}} for kind in ADOPTABLE}}


def _all_creates():
    return {f"{kind}.main" for kind in ADOPTABLE}


def _imports(existing, creates=None, **kwargs):
    return adoption_imports(_config(), session=_Clients(existing, **kwargs), region=REGION, account_id=ACCOUNT,
                            project_tag=TAG, creates=_all_creates() if creates is None else creates)


def test_every_adoptable_resource_this_deployment_owns_is_imported_by_its_own_id():
    existing = {kind: {NAMES[kind]: {"DavDeployProject": TAG}} for kind in ADOPTABLE}
    assert {item["to"]: item["id"] for item in _imports(existing)} == {
        f"{kind}.main": IDS.get(kind, NAMES[kind]) for kind in ADOPTABLE
    }


def test_nothing_is_imported_when_nothing_exists():
    assert _imports({}) == []


@pytest.mark.parametrize("kind", sorted(ADOPTABLE))
def test_a_name_held_by_a_resource_this_deployment_does_not_own_stops_the_plan(kind):
    for tags in ({}, {"DavDeployProject": "another-project"}):
        with pytest.raises(AdoptionConflict):
            _imports({kind: {NAMES[kind]: tags}})


def test_only_planned_creates_are_looked_up():
    existing = {"aws_s3_bucket": {NAMES["aws_s3_bucket"]: {"DavDeployProject": TAG}}}
    clients = _Clients(existing)
    imports = adoption_imports(_config(), session=clients, region=REGION, account_id=ACCOUNT, project_tag=TAG,
                               creates={"aws_dynamodb_table.main"})
    assert imports == []
    assert {service for service, _ in clients.calls} == {"dynamodb"}


def test_an_unanswerable_lookup_adopts_nothing():
    existing = {"aws_iam_role": {NAMES["aws_iam_role"]: {"DavDeployProject": TAG}}}
    assert _imports(existing, broken={"iam"}) == []


def test_two_apis_with_the_planned_name_are_never_guessed_between():
    owned = {"DavDeployProject": TAG}
    with pytest.raises(AdoptionConflict):
        _imports({"aws_apigatewayv2_api": {NAMES["aws_apigatewayv2_api"]: [owned, owned]}})


def test_computed_names_are_not_looked_up():
    config = {"resource": {"aws_iam_role": {"main": {"name": "${aws_s3_bucket.main.id}-role"}}}}
    clients = _Clients({})
    assert adoption_imports(config, session=clients, region=REGION, account_id=ACCOUNT, project_tag=TAG,
                            creates={"aws_iam_role.main"}) == []
    assert clients.calls == []


def _planned(tmp_path, adoption):
    plan_runner = runner(tmp_path)
    plan_runner.adoption = adoption
    workspace = tmp_path / "private-run"
    plan_runner.plan(proposal(), expected_account_id=ACCOUNT, region="us-east-1", ownership_scope=ownership_scope(),
                     workspace=workspace)
    commands = (tmp_path / "private-run-logs" / ".terraform-command-log").read_text().splitlines()
    return json.loads((workspace / "main.tf.json").read_text()), commands


def test_runner_replans_with_import_blocks_only_when_something_is_adopted(tmp_path):
    seen = {}

    def adoption(config, **kwargs):
        seen.update(kwargs)
        return [{"to": "aws_s3_bucket.bucket", "id": "davdeploy-plan-test-unique"}]

    config, commands = _planned(tmp_path, adoption)
    assert config["import"] == [{"to": "aws_s3_bucket.bucket", "id": "davdeploy-plan-test-unique"}]
    assert [command.split()[0] for command in commands].count("plan") == 2
    assert seen["creates"] == {"aws_s3_bucket.bucket"}
    assert seen["project_tag"] == ownership_scope().tags()["DavDeployProject"]


def test_runner_plans_once_when_nothing_is_adopted(tmp_path):
    config, commands = _planned(tmp_path, lambda config, **kwargs: [])
    assert "import" not in config
    assert [command.split()[0] for command in commands].count("plan") == 1


def test_runner_stops_when_a_planned_name_is_taken(tmp_path):
    from davdeploy.generated_terraform_plan import TerraformPlanExecutionError

    def adoption(config, **kwargs):
        raise AdoptionConflict("aws_s3_bucket")

    with pytest.raises(TerraformPlanExecutionError, match="already used by a resource DavDeploy does not own"):
        _planned(tmp_path, adoption)
