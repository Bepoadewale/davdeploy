"""A teardown looks for the deployment's resources its state never recorded.

A stopped apply can create resources Terraform never saved; a destroy plan ignores
import blocks, so only this sweep finds them.
"""

from __future__ import annotations

from botocore.exceptions import ClientError
from davdeploy.nova_apply_dispatch import _valid_teardown_outcome, customer_teardown_outcome
from davdeploy.teardown_sweep import merge_sweep, sweep_unrecorded, unrecorded_candidates

SUFFIX = "a" * 20
TAG = "sha256:" + "b" * 64
OTHER = "sha256:" + "c" * 64
ACCOUNT = "123456789012"
PREFIX = f"davdeploy-{SUFFIX}"
TAGS = {"DavDeployProject": TAG}


def _config() -> dict:
    return {"resource": {
        "aws_sqs_queue": {"jobs": {"name": f"{PREFIX}-jobs", "tags": TAGS}},
        "aws_iam_role": {"handler": {"name": f"{PREFIX}-handler", "tags": TAGS},
                         "foreign": {"name": "someone-elses-role", "tags": TAGS},
                         "untagged": {"name": f"{PREFIX}-untagged"},
                         "computed": {"name": "${var.name}", "tags": TAGS}},
        "aws_apigatewayv2_api": {"http": {"name": f"{PREFIX}-http", "tags": TAGS}},
    }}


def _state() -> dict:
    # The state records the queue and the API, not the role.
    return {"values": {"root_module": {"resources": [
        {"mode": "managed", "type": "aws_sqs_queue", "values": {"name": f"{PREFIX}-jobs"}},
        {"mode": "managed", "type": "aws_apigatewayv2_api", "values": {"name": f"{PREFIX}-http", "id": "abcde12345"}},
    ]}}}


def test_the_candidates_are_the_unrecorded_tenant_names_and_every_planned_api():
    found = unrecorded_candidates(_config(), _state(), name_suffix=SUFFIX)
    assert {(item.resource_type, item.name, item.project_tag) for item in found} == {
        ("aws_iam_role", f"{PREFIX}-handler", TAG),
        # Recorded, but API Gateway accepts a duplicate with the same name.
        ("aws_apigatewayv2_api", f"{PREFIX}-http", TAG),
    }


class _Apis:
    def __init__(self, items, fail_delete=False):
        self.items, self.deleted, self.fail_delete = items, [], fail_delete

    def get_apis(self, **kwargs):
        if "NextToken" not in kwargs:
            return {"Items": self.items[:1], "NextToken": "next"}
        return {"Items": self.items[1:]}

    def delete_api(self, ApiId):
        if self.fail_delete:
            raise ClientError({"Error": {"Code": "AccessDeniedException"}}, "DeleteApi")
        self.deleted.append(ApiId)


class _Iam:
    def __init__(self, tags=None, error=None):
        self.tags, self.error = tags, error

    def get_role(self, RoleName):
        if self.error:
            raise ClientError({"Error": {"Code": self.error}}, "GetRole")
        return {"Role": {"RoleName": RoleName, "Tags": [{"Key": k, "Value": v} for k, v in self.tags.items()]}}


class _Session:
    def __init__(self, **clients):
        self.clients = clients

    def client(self, name, **_kwargs):
        # The verifier's own clients are stubbed out in the wiring test.
        return self.clients.get(name)


def _apis():
    return _Apis([
        {"ApiId": "orphan0001", "Name": f"{PREFIX}-http", "Tags": TAGS},
        {"ApiId": "others0001", "Name": f"{PREFIX}-http", "Tags": {"DavDeployProject": OTHER}},
        {"ApiId": "orphan0002", "Name": f"{PREFIX}-other", "Tags": TAGS},
    ])


def test_an_unrecorded_api_of_this_deployment_is_deleted_and_other_resources_are_survivors():
    candidates = unrecorded_candidates(_config(), _state(), name_suffix=SUFFIX)
    apis = _apis()
    sweep = sweep_unrecorded(candidates, session=_Session(apigatewayv2=apis, iam=_Iam(TAGS)), region="eu-west-1",
                             account_id=ACCOUNT)
    # Only the API with the planned name and this deployment's tag; never another's.
    assert apis.deleted == ["orphan0001"]
    assert sweep["removed"] == [{"kind": "http_api", "name": "orphan0001", "code": "REMOVED"}]
    assert sweep["survivors"] == [{"kind": "role", "name": f"{PREFIX}-handler", "code": "NOT_IN_STATE"}]

    teardown = merge_sweep({"status": "DESTROYED_VERIFIED", "checked": 5, "survivors": []}, candidates, sweep)
    assert teardown["status"] == "TEARDOWN_INCOMPLETE" and teardown["checked"] == 7
    assert _valid_teardown_outcome("TEARDOWN_INCOMPLETE", teardown)
    assert customer_teardown_outcome("TEARDOWN_INCOMPLETE", teardown)["removed"] == sweep["removed"]


def test_a_resource_another_deployment_owns_or_that_is_gone_is_left_alone():
    candidates = unrecorded_candidates(_config(), _state(), name_suffix=SUFFIX)
    for iam in (_Iam({"DavDeployProject": OTHER}), _Iam(error="NoSuchEntity")):
        apis = _Apis([{"ApiId": "others0001", "Name": f"{PREFIX}-http", "Tags": {"DavDeployProject": OTHER}}])
        sweep = sweep_unrecorded(candidates, session=_Session(apigatewayv2=apis, iam=iam), region="eu-west-1",
                                 account_id=ACCOUNT)
        assert sweep == {"survivors": [], "removed": [], "unchecked": []} and apis.deleted == []
        teardown = merge_sweep({"status": "DESTROYED_VERIFIED", "checked": 5, "survivors": []}, candidates, sweep)
        assert teardown["status"] == "DESTROYED_VERIFIED" and "removed" not in teardown
        assert _valid_teardown_outcome("DESTROYED_VERIFIED", teardown)


def test_an_api_that_cannot_be_deleted_keeps_the_teardown_unverified():
    candidates = unrecorded_candidates(_config(), _state(), name_suffix=SUFFIX)
    sweep = sweep_unrecorded(candidates, session=_Session(apigatewayv2=_Apis(_apis().items, fail_delete=True),
                                                          iam=_Iam(error="AccessDenied")),
                             region="eu-west-1", account_id=ACCOUNT)
    assert sweep["survivors"] == [{"kind": "http_api", "name": "orphan0001", "code": "NOT_IN_STATE"}]
    assert sweep["unchecked"] == ["aws_iam_role"]
    teardown = merge_sweep({"status": "DESTROYED_VERIFIED", "checked": 5, "survivors": []}, candidates, sweep)
    assert _valid_teardown_outcome("TEARDOWN_INCOMPLETE", teardown)


def test_the_apply_build_records_the_candidates_before_the_destroy_and_sweeps_after(tmp_path, monkeypatch):
    import json
    import subprocess
    from types import SimpleNamespace

    from davdeploy import nova_apply_codebuild as build
    from davdeploy.nova_teardown import BlueprintResources

    (tmp_path / "main.tf.json").write_text(json.dumps(_config()))
    apis = _apis()
    session = _Session(apigatewayv2=apis, iam=_Iam(TAGS))
    monkeypatch.setattr(build, "_teardown_suffix", lambda _request: SUFFIX)
    monkeypatch.setattr(build, "_customer_session", lambda *_args: session)
    monkeypatch.setattr(build, "prepare_blueprint_teardown", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(build, "verify_blueprint_teardown", lambda *_args, **_kwargs: {
        "status": "DESTROYED_VERIFIED", "checked": 2, "survivors": []})
    request = SimpleNamespace(target_account_id=ACCOUNT, region="eu-west-1", database_final_snapshot=None)

    def runner(*_args, **_kwargs):
        return subprocess.CompletedProcess([], 0, stdout=json.dumps(_state()), stderr="")

    resources = build._prepare_blueprint_teardown(
        request, root=tmp_path, runner=runner, terraform_binary="terraform", env={}, credentials=None, timeout=60)
    assert isinstance(resources, BlueprintResources) and len(resources.unrecorded) == 2
    teardown = build._verify_blueprint_teardown(request, resources, credentials=None)
    assert teardown["status"] == "TEARDOWN_INCOMPLETE"
    assert teardown["removed"] == [{"kind": "http_api", "name": "orphan0001", "code": "REMOVED"}]
    assert _valid_teardown_outcome("TEARDOWN_INCOMPLETE", teardown)
