"""Observed-permission contracts: certified calls must stay allowed by ceiling and scope."""

from __future__ import annotations

import json

import pytest
from davdeploy.nova_permission_contract import (
    ObservedCall,
    cloudtrail_iam_action,
    contract_document,
    contract_gaps,
    load_contracts,
    observed_calls,
)

SESSION = "davdeploy-nova-apply-e23c6ec0-4b0a-439b-ac08-2fdbc2082d4f"
ROLE = "arn:aws:sts::654654474502:assumed-role/davdeployNovaApply-3964addb-9f00-4c87-b829-2c3cd3b0b48c"


def event(source, name, *, session=SESSION, invoked_by=None, error=None):
    identity = {"arn": f"{ROLE}/{session}"}
    if invoked_by:
        identity["invokedBy"] = invoked_by
    return {"eventSource": source, "eventName": name, "userIdentity": identity, "errorCode": error}


@pytest.mark.parametrize(
    ("source", "name", "action"),
    [
        ("apigateway.amazonaws.com", "CreateStage", "apigateway:POST"),
        ("apigateway.amazonaws.com", "GetApi", "apigateway:GET"),
        ("apigateway.amazonaws.com", "UpdateApi", "apigateway:PATCH"),
        ("apigateway.amazonaws.com", "DeleteApi", "apigateway:DELETE"),
        ("apigateway.amazonaws.com", "TagResource", "apigateway:TagResource"),
        ("lambda.amazonaws.com", "CreateFunction20150331", "lambda:CreateFunction"),
        ("lambda.amazonaws.com", "UpdateFunctionConfiguration20150331v2", "lambda:UpdateFunctionConfiguration"),
        ("dynamodb.amazonaws.com", "CreateTable", "dynamodb:CreateTable"),
        ("kms.amazonaws.com", "DescribeKey", "kms:DescribeKey"),
        ("iam.amazonaws.com", "CreateServiceLinkedRole", "iam:CreateServiceLinkedRole"),
    ],
)
def test_cloudtrail_events_map_to_the_iam_action_that_authorized_them(source, name, action):
    assert cloudtrail_iam_action({"eventSource": source, "eventName": name}) == action


def test_unknown_or_malformed_events_map_to_nothing():
    assert cloudtrail_iam_action({"eventSource": "example.com", "eventName": "X"}) is None
    assert cloudtrail_iam_action({"eventSource": "apigateway.amazonaws.com", "eventName": "Weird"}) is None
    assert cloudtrail_iam_action({"eventSource": "s3.amazonaws.com", "eventName": "a b"}) is None


def test_observed_calls_keep_one_session_including_service_calls_and_denials():
    calls = observed_calls(
        [
            event("kms.amazonaws.com", "DescribeKey", invoked_by="dynamodb.amazonaws.com"),
            event("kms.amazonaws.com", "DescribeKey", error="AccessDenied"),
            event("kms.amazonaws.com", "DescribeKey"),
            event("apigateway.amazonaws.com", "CreateStage"),
            event("iam.amazonaws.com", "CreateServiceLinkedRole", invoked_by="apigateway.amazonaws.com"),
            event("dynamodb.amazonaws.com", "CreateTable", session="davdeploy-nova-apply-other-run-1234"),
        ],
        SESSION,
    )
    assert calls == [
        ObservedCall("apigateway:POST", "caller"),
        ObservedCall("iam:CreateServiceLinkedRole", "apigateway.amazonaws.com"),
        ObservedCall("kms:DescribeKey", "caller"),
        ObservedCall("kms:DescribeKey", "dynamodb.amazonaws.com"),
    ]


def test_the_calls_found_during_hosted_applies_are_now_allowed():
    # Each of these failed a hosted apply before its fix (#751, #754, #757).
    contract = contract_document(
        "regression-hosted-gaps",
        [
            ObservedCall("iam:CreateServiceLinkedRole", "apigateway.amazonaws.com"),
            ObservedCall("apigateway:TagResource", "caller"),
            ObservedCall("kms:DescribeKey", "dynamodb.amazonaws.com"),
            ObservedCall("kms:CreateGrant", "dynamodb.amazonaws.com"),
            ObservedCall("kms:DescribeKey", "caller"),
            ObservedCall("lambda:CreateEventSourceMapping", "caller"),
            ObservedCall("logs:DescribeLogGroups", "caller"),
            ObservedCall("kms:Encrypt", "lambda.amazonaws.com"),
            ObservedCall("kms:Decrypt", "lambda.amazonaws.com"),
        ],
        source="fixture",
    )
    assert contract_gaps(contract) == []


def test_a_call_outside_the_ceiling_is_reported_for_both_layers():
    contract = contract_document(
        "regression-outside",
        [ObservedCall("kms:ScheduleKeyDeletion", "caller"), ObservedCall("ec2:RunInstances", "caller")],
        source="fixture",
    )
    gaps = contract_gaps(contract)
    assert "regression-outside: role ceiling does not allow kms:ScheduleKeyDeletion (via caller)" in gaps
    assert "regression-outside: role ceiling does not allow ec2:RunInstances (via caller)" in gaps
    assert "regression-outside: session scope does not allow ec2:RunInstances (via caller)" in gaps


def test_every_committed_certification_contract_is_still_allowed():
    gaps = [gap for contract in load_contracts() for gap in contract_gaps(contract)]
    assert gaps == []


def test_contract_files_are_validated(tmp_path):
    (tmp_path / "shape-a.json").write_text(json.dumps({"contract_version": 1, "shape": "other", "calls": []}))
    with pytest.raises(ValueError, match="not a valid permission contract"):
        load_contracts(tmp_path)


@pytest.mark.parametrize(("event_name", "action"), [
    ("GetBucketEncryption", "s3:GetEncryptionConfiguration"),
    ("DeleteBucketOwnershipControls", "s3:PutBucketOwnershipControls"),
    ("DeleteBucketPublicAccessBlock", "s3:PutBucketPublicAccessBlock"),
    ("PutBucketEncryption", "s3:PutEncryptionConfiguration"),
    ("GetBucketLifecycle", "s3:GetLifecycleConfiguration"),
    ("GetBucketReplication", "s3:GetReplicationConfiguration"),
    ("ListObjectVersions", "s3:ListBucketVersions"),
    ("GetBucketVersioning", "s3:GetBucketVersioning"),
])
def test_s3_event_names_map_to_the_authorized_iam_action(event_name, action):
    from davdeploy.nova_permission_contract import cloudtrail_iam_action

    assert cloudtrail_iam_action({"eventSource": "s3.amazonaws.com", "eventName": event_name}) == action
