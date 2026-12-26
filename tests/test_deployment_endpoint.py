"""A healthy apply tells the customer where the deployment answers, and only a published blueprint address."""

from __future__ import annotations

import hashlib
import json
import subprocess
from types import SimpleNamespace

import pytest
from davdeploy.nova_apply_codebuild import _static_site_health_gate
from davdeploy.nova_apply_dispatch import _valid_health_outcome
from davdeploy.nova_health_probes import ProbeResult, health_document, is_public_endpoint
from davdeploy.service import ProductService

SITE = "https://d1abcdef234567.cloudfront.net"
API = "https://abcde12345.execute-api.us-east-1.amazonaws.com"
CONTAINER = "https://fitness-backend-c1753.ecs.us-east-1.on.aws"


@pytest.mark.parametrize("url", [SITE, API, f"{API}/prod", CONTAINER])
def test_each_blueprint_address_is_a_public_endpoint(url):
    assert is_public_endpoint(url)


@pytest.mark.parametrize("url", [
    None, "", "http://d1abcdef234567.cloudfront.net", "https://evil.example.com",
    f"{SITE}/path", "https://d1abcdef234567.cloudfront.net.evil.com", f"{API}/" + "a" * 200, 42,
])
def test_anything_else_is_not(url):
    assert not is_public_endpoint(url)


def test_the_health_record_keeps_only_a_valid_endpoint():
    passed = [ProbeResult("http_response", "site", True, "PASSED")]
    assert health_document(passed, endpoint=SITE)["endpoint"] == SITE
    assert "endpoint" not in health_document(passed, endpoint="https://evil.example.com")
    assert "endpoint" not in health_document(passed)


def test_the_dispatcher_accepts_the_endpoint_but_no_other_new_field():
    record = health_document([ProbeResult("http_response", "site", True, "PASSED")], endpoint=SITE)
    assert _valid_health_outcome("APPLIED_HEALTHY", record)
    assert _valid_health_outcome("APPLIED_HEALTHY", {k: v for k, v in record.items() if k != "endpoint"})
    assert not _valid_health_outcome("APPLIED_HEALTHY", {**record, "endpoint": "https://evil.example.com"})
    assert not _valid_health_outcome("APPLIED_HEALTHY", {**record, "url": SITE})


def test_the_site_gate_records_the_domain_it_probed():
    index = b"<h1>hello</h1>"
    state = {"values": {"root_module": {"resources": [{
        "mode": "managed", "type": "aws_cloudfront_distribution",
        "values": {"id": "E2ABCDEF12345", "domain_name": "d1abcdef234567.cloudfront.net"},
    }]}}}

    def runner(_binary, _args, **_kwargs):
        return subprocess.CompletedProcess([], 0, stdout=json.dumps(state), stderr="")

    request = SimpleNamespace(manifest={"static_site": {"index_sha256": hashlib.sha256(index).hexdigest()}})
    outcome = _static_site_health_gate(
        request, [{"kind": "http_response", "target_resource_id": "site", "path": "/"}],
        root=None, runner=runner, terraform_binary="terraform", env={}, timeout=5,
        fetch=lambda *_: (200, index),
    )
    assert outcome["status"] == "HEALTHY" and outcome["endpoint"] == SITE


@pytest.mark.parametrize(("state", "health", "expected"), [
    ("APPLIED_HEALTHY", {"endpoint": SITE}, SITE),
    ("APPLIED_UNHEALTHY", {"endpoint": API}, API),
    ("DESTROYED_VERIFIED", {"endpoint": SITE}, None),
    ("APPLIED_HEALTHY", {"endpoint": "https://evil.example.com"}, None),
    ("APPLIED_HEALTHY", {}, None),
])
def test_the_apply_run_shows_a_verified_endpoint_only(state, health, expected):
    run = SimpleNamespace(state=state, result_metadata={"health": health})
    assert ProductService._deployment_endpoint(run) == expected
    assert ProductService._deployment_endpoint(SimpleNamespace(state=state, result_metadata=None)) is None
