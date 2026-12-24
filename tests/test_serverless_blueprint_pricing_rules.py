"""Pricing rules the serverless blueprint relies on, including fail-closed cases."""

from __future__ import annotations

import json

import pytest
from davdeploy import generated_plan_pricing as pricing

ESM = "aws_lambda_event_source_mapping.consumer"
TABLE = "aws_dynamodb_table.records"


def document(address, expressions):
    return {"configuration": {"root_module": {"resources": [{"address": address, "expressions": expressions}]}}}


def sse(algorithm):
    return {"rule": [{"apply_server_side_encryption_by_default": [{"sse_algorithm": algorithm}]}]}


def test_sse_s3_bucket_encryption_has_no_direct_charge_but_kms_is_unpriced():
    kind = "aws_s3_bucket_server_side_encryption_configuration"
    assert pricing._conditional_zero_charge_error(kind, sse("AES256"), "a", None) is None
    assert pricing._conditional_zero_charge_error(kind, sse("aws:kms"), "a", None)[0] == (
        "s3_encryption_pricing_unavailable"
    )
    assert pricing._conditional_zero_charge_error(kind, {"rule": []}, "a", None) is not None


@pytest.mark.parametrize(
    "values,references,priced",
    [
        ({"event_source_arn": "arn:aws:sqs:us-east-1:123456789012:q", "provisioned_poller_config": []}, None, True),
        ({"event_source_arn": None}, ["aws_sqs_queue.queue.arn", "aws_sqs_queue.queue"], True),
        ({"event_source_arn": None}, ["aws_kinesis_stream.s.arn", "aws_kinesis_stream.s"], False),
        ({"event_source_arn": None}, ["aws_sqs_queue.a.arn", "aws_sqs_queue.a", "aws_sqs_queue.b.arn"], False),
        ({"event_source_arn": "arn:aws:kinesis:us-east-1:123456789012:stream/s"}, None, False),
        (
            {"event_source_arn": "arn:aws:sqs:us-east-1:123456789012:q",
             "provisioned_poller_config": [{"minimum_pollers": 2}]},
            None, False,
        ),
    ],
)
def test_only_on_demand_sqs_event_source_mappings_have_no_direct_charge(values, references, priced):
    doc = document(ESM, {"event_source_arn": {"references": references}} if references else {})
    error = pricing._conditional_zero_charge_error("aws_lambda_event_source_mapping", values, ESM, doc)
    assert (error is None) is priced


def test_aws_managed_dynamodb_key_and_disabled_stream_view_are_price_neutral():
    doc = document(TABLE, {"server_side_encryption": [{"enabled": {"constant_value": True}}]})
    assert pricing._computed_dynamodb_paths(doc, TABLE, {"stream_enabled": False}) == {
        ("server_side_encryption", 0, "kms_key_arn"), ("stream_view_type",)
    }


def test_configured_dynamodb_key_or_stream_view_is_never_excused():
    doc = document(TABLE, {
        "server_side_encryption": [{"enabled": {"constant_value": True},
                                    "kms_key_arn": {"references": ["aws_kms_key.k.arn"]}}],
        "stream_view_type": {"constant_value": "NEW_IMAGE"},
    })
    assert pricing._computed_dynamodb_paths(doc, TABLE, {"stream_enabled": False}) == frozenset()
    enabled = document(TABLE, {})
    assert pricing._computed_dynamodb_paths(enabled, TABLE, {"stream_enabled": True}) == frozenset()
    assert pricing._computed_dynamodb_paths(None, TABLE, {"stream_enabled": False}) == frozenset()


@pytest.mark.parametrize(
    "usage_type,matches",
    [
        ("Requests-Tier1", True),
        ("USW2-Requests-Tier1", True),
        ("Requests-Annotation-Tier1", False),
        ("USW2-Requests-Annotation-Tier1", False),
        ("Requests-Tier1-Extra", False),
    ],
)
def test_s3_request_price_matches_exact_usage_type_only(usage_type, matches):
    product = json.dumps({"product": {"attributes": {"usagetype": usage_type}}})
    assert pricing._product_usage_type_matches(product, "Requests-Tier1") is matches
