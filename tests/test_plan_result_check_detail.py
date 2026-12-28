"""A rejected plan result names its failed check without leaking content."""

from __future__ import annotations

import json

from davdeploy.generated_plan_artifacts import GeneratedPlanArtifactError
from davdeploy.nova_plan_dispatch import NovaPlanDispatchError
from davdeploy.service import _safe_plan_result_check
from pydantic import BaseModel, ValidationError


class Strict(BaseModel):
    value: int


def test_fixed_verification_messages_are_named():
    assert _safe_plan_result_check(ValueError("Nova result is stale or belongs to another revision")) == (
        "Nova result is stale or belongs to another revision"
    )
    assert _safe_plan_result_check(GeneratedPlanArtifactError("saved plan digest mismatch.")) == (
        "saved plan digest mismatch"
    )
    assert _safe_plan_result_check(NovaPlanDispatchError("Nova plan result could not be read")) == (
        "Nova plan result could not be read"
    )


def test_parser_provider_and_unsafe_messages_stay_unclassified():
    try:
        json.loads("{not json")
    except ValueError as error:
        assert _safe_plan_result_check(error) == "unclassified (JSONDecodeError)"
    try:
        Strict.model_validate({"value": "secret-text"})
    except ValidationError as error:
        assert _safe_plan_result_check(error) == "unclassified (ValidationError)"
    assert _safe_plan_result_check(KeyError("manifest")) == "unclassified (KeyError)"
    assert _safe_plan_result_check(ValueError('bad value "arn:aws:iam::123456789012:role/x"')) == (
        "unclassified (ValueError)")
    assert _safe_plan_result_check(ValueError("x" * 201)) == "unclassified (ValueError)"


def test_an_unclassified_error_names_where_it_came_from_never_what_it_said():
    """Hosted plan run edbf5657 was refused as only "unclassified": nothing said which step failed."""
    from botocore.exceptions import ClientError
    from davdeploy.service import canonical_json_digest

    try:
        canonical_json_digest({"secret-field-name": object()})
    except TypeError as error:
        check = _safe_plan_result_check(error)
    # Raised under DavDeploy's own function: its name and line, never the message.
    assert check.startswith("unclassified (TypeError, in canonical_json_digest line ")
    assert "secret-field-name" not in check and "object" not in check
    denied = ClientError({"Error": {"Code": "AccessDenied", "Message": "arn:aws:s3:::tenant-bucket/key"}},
                         "GetObject")
    assert _safe_plan_result_check(denied) == "unclassified (ClientError, GetObject, AccessDenied)"
    odd = ClientError({"Error": {"Code": "arn:aws:s3:::tenant-bucket"}}, "GetObject")
    assert _safe_plan_result_check(odd) == "unclassified (ClientError, GetObject)"


def test_priced_result_summary_is_valid():
    """Hosted reconciliation rejected every priced result: the pricing object was checked as a count."""
    from davdeploy.service import _valid_result_summary

    summary = {
        "create_count": 20, "update_count": 0, "delete_count": 0, "replacement_count": 0,
        "read_count": 0, "no_op_count": 0, "drift_count": 0,
        "contains_sensitive_changes": False, "pricing": {"status": "COMPLETE"},
    }
    assert _valid_result_summary(summary)
    assert not _valid_result_summary({**summary, "create_count": -1})
    assert not _valid_result_summary({**summary, "create_count": True})
    assert not _valid_result_summary({**summary, "contains_sensitive_changes": 0})
    assert not _valid_result_summary({**summary, "pricing": None})
    assert not _valid_result_summary({**summary, "extra": 1})
    assert not _valid_result_summary({k: v for k, v in summary.items() if k != "pricing"})
