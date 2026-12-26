"""Applying, checking and tearing down the static website blueprint."""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from pathlib import Path

import pytest
from botocore.exceptions import ClientError
from davdeploy.nova_apply_access import (
    BlueprintApplyScope,
    NovaApplyAccessPolicyError,
    build_nova_apply_access_policy,
    static_site_simulation_targets,
)
from davdeploy.nova_health_probes import NovaHealthProbeError, run_site_health, site_endpoint
from davdeploy.nova_teardown import (
    NovaTeardownError,
    blueprint_resources,
    verify_blueprint_teardown,
)

PLAN = json.loads((Path(__file__).parent / "fixtures/static-website/plan.json").read_text())
ACCOUNT = "654654474502"
ROLE = f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-3964addb-9f00-4c87-b829-2c3cd3b0b48c"
TAG = next(item for item in PLAN["resource_changes"] if item["type"] == "aws_s3_bucket")["change"]["after"]["tags"][
    "DavDeployProject"]
SUFFIX = "c17534630b5dfcafebe9"
SCOPE = BlueprintApplyScope(name_suffix=SUFFIX, project_tag=TAG)


def policy(document=PLAN):
    return build_nova_apply_access_policy(document, account_id=ACCOUNT, region="us-east-1", blueprint_scope=SCOPE)


def changed(address: str, **after) -> dict:
    document = deepcopy(PLAN)
    item = next(change for change in document["resource_changes"] if change["address"] == address)
    item["change"]["after"].update(after)
    return document


def test_the_apply_session_is_the_tenants_bucket_and_tagged_distribution():
    result = policy()
    text = json.dumps(result.document)

    assert len(json.dumps(result.document, separators=(",", ":"))) <= 2048
    assert f"arn:aws:s3:::davdeploy-{ACCOUNT}-{SUFFIX}*" in text and TAG in text
    assert "lambda" not in text and "iam:" not in text
    targets = static_site_simulation_targets(result.document, role_arn=ROLE)
    assert targets is not None and any(resource == "*" for resource, *_ in targets)
    tampered = deepcopy(result.document)
    tampered["Statement"][0]["Resource"] = "arn:aws:s3:::*"
    assert static_site_simulation_targets(tampered, role_arn=ROLE) is None


@pytest.mark.parametrize("address,after", [
    ("aws_cloudfront_distribution.site", {"aliases": ["shop.example.com"]}),
    ("aws_cloudfront_distribution.site", {"comment": "someone else's CDN"}),
    ("aws_cloudfront_distribution.site", {"tags_all": {"DavDeployProject": "sha256:" + "0" * 64}}),
    ("aws_cloudfront_origin_access_control.site_access", {"name": "davdeploy-ffffffffffffffffffff"}),
    ("aws_s3_bucket.site_bucket", {"bucket": "someone-elses-bucket"}),
])
def test_a_change_outside_the_tenant_gets_no_apply_session(address, after):
    with pytest.raises(NovaApplyAccessPolicyError):
        policy(changed(address, **after))


def test_a_static_site_never_shares_a_session_with_another_blueprint():
    document = deepcopy(PLAN)
    document["resource_changes"].append({
        "address": "aws_ecr_repository.image_repository", "type": "aws_ecr_repository", "mode": "managed",
        "name": "image_repository", "change": {"actions": ["create"], "before": None,
                                               "after": {"name": f"davdeploy-{SUFFIX}-app"}},
    })
    with pytest.raises(NovaApplyAccessPolicyError):
        policy(document)


def _state(**distribution) -> dict:
    values = {"id": "E2ABCDEF12345", "domain_name": "d1abcdef234567.cloudfront.net",
              "comment": "DavDeploy static site sha256:" + "a" * 64, "tags_all": {"DavDeployManagedBy": "davdeploy"}}
    values.update(distribution)
    return {"values": {"root_module": {"resources": [
        {"mode": "managed", "type": "aws_cloudfront_distribution", "values": values},
        {"mode": "managed", "type": "aws_cloudfront_origin_access_control",
         "values": {"id": "E3ABCDEF12345", "name": f"davdeploy-{SUFFIX}"}},
        {"mode": "managed", "type": "aws_s3_bucket", "values": {"bucket": f"davdeploy-{ACCOUNT}-{SUFFIX}"}},
    ]}}}


def test_health_reads_the_distribution_domain_and_requires_the_approved_index():
    endpoint = site_endpoint(_state())
    assert endpoint == "https://d1abcdef234567.cloudfront.net"
    with pytest.raises(NovaHealthProbeError):
        site_endpoint(_state(domain_name="evil.example.com"))

    index = b"<h1>hello</h1>"
    assertion = [{"kind": "http_response", "target_resource_id": "site", "path": "/"}]
    calls = []

    def fetch(url, headers):
        calls.append(url)
        return (404, b"") if len(calls) == 1 else (200, index)

    passed = run_site_health(assertion, endpoint=endpoint, index_sha256=hashlib.sha256(index).hexdigest(),
                             fetch=fetch, sleep=lambda _: None)
    assert [item.code for item in passed] == ["PASSED"] and calls[0] == f"{endpoint}/"

    clock = iter(range(0, 10_000, 100))
    stale = run_site_health(assertion, endpoint=endpoint, index_sha256="0" * 64, fetch=lambda *_: (200, index),
                            sleep=lambda _: None, monotonic=lambda: next(clock), warmup_seconds=300)
    assert [item.code for item in stale] == ["CONTENT_MISMATCH"]


def test_teardown_records_the_site_by_id_and_verifies_each_is_gone():
    resources = blueprint_resources(_state(), account_id=ACCOUNT, name_suffix=SUFFIX)
    assert resources.distributions == ("E2ABCDEF12345",) and resources.access_controls == ("E3ABCDEF12345",)
    assert resources.buckets == (f"davdeploy-{ACCOUNT}-{SUFFIX}",)
    with pytest.raises(NovaTeardownError):
        blueprint_resources(_state(comment="a CDN"), account_id=ACCOUNT, name_suffix=SUFFIX)

    def missing(code):
        def raise_(**_):
            raise ClientError({"Error": {"Code": code}}, "op")
        return raise_

    class CloudFront:
        get_distribution = staticmethod(missing("NoSuchDistribution"))
        get_origin_access_control = staticmethod(lambda **_: {})

    class S3:
        head_bucket = staticmethod(missing("404"))

    report = verify_blueprint_teardown(resources, dynamodb=None, s3=S3(), sqs=None, lambda_client=None, iam=None,
                                       expected_bucket_owner=ACCOUNT, cloudfront=CloudFront())
    assert report["status"] == "TEARDOWN_INCOMPLETE"
    assert report["survivors"] == [{"kind": "origin_access_control", "name": "E3ABCDEF12345", "code": "STILL_PRESENT"}]
