"""Gate 5: blueprint health probes against a fake of the workload contract."""

import base64
import hashlib
import json

import pytest
from davdeploy.nova_health_probes import (
    NovaHealthProbeError,
    blueprint_endpoint,
    health_document,
    run_blueprint_health,
)

ENDPOINT = "https://abcde12345.execute-api.us-east-1.amazonaws.com"
ASSERTIONS = [
    {"kind": "http_response", "target_resource_id": "stage", "path": "/health"},
    {"kind": "database_roundtrip", "target_resource_id": "records"},
    {"kind": "storage_roundtrip", "target_resource_id": "uploads", "payload_size_bytes": 64},
    {"kind": "event_processing", "target_resource_id": "api-function", "timeout_seconds": 30},
]


class FakeWorkload:
    """In-memory model of the blueprint workload routes."""

    def __init__(self, *, process_jobs=True, keep_records=False, health_status=200, items=False):
        self.records, self.objects, self.jobs = {}, {}, {}
        self.items = {} if items else None
        self.process_jobs, self.keep_records, self.health_status = process_jobs, keep_records, health_status
        self.calls = []

    def __call__(self, method, url, headers, body):
        assert url.startswith(ENDPOINT)
        path = url[len(ENDPOINT):]
        self.calls.append((method, path))
        payload = json.loads(body) if body else None
        key = hashlib.sha256(headers.get("Idempotency-Key", "").encode()).hexdigest()
        if (method, path) == ("GET", "/health"):
            return self.health_status, {"status": "ok"}
        if self.items is not None and path.startswith("/items"):
            if method == "POST":
                self.items[key] = payload
                return 201, {"id": key, "record": payload}
            iid = path.rsplit("/", 1)[1]
            if method == "GET":
                return (200, {"id": iid, "record": self.items[iid]}) if iid in self.items else (404, {})
            self.items.pop(iid, None)
            return 204, None
        if (method, path) == ("POST", "/records"):
            self.records[key] = payload
            return 201, {"id": key, "record": payload}
        if path.startswith("/records/"):
            rid = path.rsplit("/", 1)[1]
            if method == "GET":
                return (200, {"id": rid, "record": self.records[rid]}) if rid in self.records else (404, {})
            if not self.keep_records:
                self.records.pop(rid, None)
            return 204, None
        if (method, path) == ("POST", "/uploads"):
            data = payload["content"].encode()
            self.objects[key] = data
            return 201, {"id": key, "sha256": hashlib.sha256(data).hexdigest()}
        if path.startswith("/uploads/"):
            oid = path.rsplit("/", 1)[1]
            if method == "GET":
                data = self.objects[oid]
                return 200, {"id": oid, "content": base64.b64encode(data).decode(), "sha256": hashlib.sha256(data).hexdigest()}
            self.objects.pop(oid, None)
            return 204, None
        if (method, path) == ("POST", "/jobs"):
            self.jobs[key] = 0
            return 202, {"id": key, "status": "queued"}
        if path.startswith("/jobs/"):
            jid = path.rsplit("/", 1)[1]
            self.jobs[jid] += 1
            done = self.process_jobs and self.jobs[jid] >= 2
            return 200, {"id": jid, "status": "complete" if done else "queued"}
        return 404, {}


class Clock:
    def __init__(self):
        self.now = 0.0

    def sleep(self, seconds):
        self.now += seconds

    def monotonic(self):
        return self.now


def run(workload):
    clock = Clock()
    return run_blueprint_health(
        ASSERTIONS, endpoint=ENDPOINT, send=workload, run_id="run-1",
        sleep=clock.sleep, monotonic=clock.monotonic,
    )


def test_a_healthy_workload_passes_every_assertion_and_cleans_up():
    workload = FakeWorkload()
    results = run(workload)
    assert [r.code for r in results] == ["PASSED"] * 4
    assert health_document(results)["status"] == "HEALTHY"
    assert workload.records == {} and workload.objects == {}


@pytest.mark.parametrize(
    ("workload", "kind", "code"),
    [
        (FakeWorkload(health_status=503), "http_response", "HTTP_503"),
        (FakeWorkload(keep_records=True), "database_roundtrip", "CLEANUP_NOT_VERIFIED"),
        (FakeWorkload(process_jobs=False), "event_processing", "NOT_PROCESSED"),
    ],
)
def test_each_failure_is_reported_without_skipping_other_assertions(workload, kind, code):
    results = run(workload)
    failed = {r.kind: r.code for r in results if not r.passed}
    assert failed == {kind: code}
    assert len(results) == 4
    assert health_document(results)["status"] == "UNHEALTHY"


def test_transport_errors_and_unknown_kinds_fail_closed():
    def broken(*_args):
        raise OSError("connection reset")

    results = run_blueprint_health(
        [*ASSERTIONS[:1], {"kind": "tls_certificate", "target_resource_id": "stage"}],
        endpoint=ENDPOINT, send=broken, run_id="r",
    )
    assert [r.code for r in results] == ["PROBE_TRANSPORT_FAILED", "UNSUPPORTED_ASSERTION"]
    assert health_document([])["status"] == "UNHEALTHY"


def _state(*urls):
    return {"values": {"root_module": {"resources": [
        {"mode": "managed", "type": "aws_apigatewayv2_stage", "values": {"invoke_url": url}} for url in urls
    ]}}}


def test_endpoint_comes_from_the_single_stage_in_the_target_region():
    assert blueprint_endpoint(_state(ENDPOINT + "/"), region="us-east-1") == ENDPOINT
    for state in (_state(), _state(ENDPOINT, ENDPOINT), _state("https://evil.example.com"),
                  _state("https://abcde12345.execute-api.eu-west-1.amazonaws.com")):
        with pytest.raises(NovaHealthProbeError):
            blueprint_endpoint(state, region="us-east-1")


class PausedDatabase(FakeWorkload):
    """The hosted case: an auto-paused Aurora cluster answers 503 until it resumes."""

    def __init__(self, clock, resumes_after, *, health_needs_database=True):
        super().__init__()
        self.clock, self.resumes_after, self.health_needs_database = clock, resumes_after, health_needs_database

    def __call__(self, method, url, headers, body):
        path = url[len(ENDPOINT):]
        touches_database = path.startswith(("/records", "/jobs")) or (path == "/health" and self.health_needs_database)
        if touches_database and self.clock.now < self.resumes_after:
            self.calls.append((method, path))
            return 503, {"error": "workload dependency is unavailable"}
        return super().__call__(method, url, headers, body)


def _run_with(clock, workload):
    return run_blueprint_health(
        ASSERTIONS, endpoint=ENDPOINT, send=workload, run_id="run-1",
        sleep=clock.sleep, monotonic=clock.monotonic,
    )


def test_probes_wait_out_a_resuming_database_but_not_a_dependency_that_stays_down():
    clock = Clock()
    resuming = PausedDatabase(clock, resumes_after=20)
    assert [r.code for r in _run_with(clock, resuming)] == ["PASSED"] * 4
    # Every retried write reused the probe's idempotency key: one record, one job.
    assert len(resuming.jobs) == 1 and not resuming.records
    clock = Clock()
    down = PausedDatabase(clock, resumes_after=10_000)
    codes = [r.code for r in _run_with(clock, down)]
    assert codes == ["HTTP_503", "WRITE_HTTP_503", "PASSED", "ENQUEUE_HTTP_503"]
    # Each check gave up within its warm-up bound.
    assert clock.now <= 3 * 90


def test_a_non_repeatable_write_is_never_retried():
    from davdeploy.nova_health_probes import _ProbeContext

    clock = Clock()
    calls = []

    def send(method, url, headers, body):
        calls.append(method)
        return 503, {}

    context = _ProbeContext(ENDPOINT, send, "key", clock.sleep, clock.monotonic)
    assert context.call("POST", "/records", {"x": 1})[0] == 503
    assert calls == ["POST"]


def test_a_table_beside_postgres_is_checked_at_its_own_path():
    both = [*ASSERTIONS, {"kind": "database_roundtrip", "target_resource_id": "items"}]
    clock = Clock()

    def check(workload):
        return run_blueprint_health(both, endpoint=ENDPOINT, send=workload, run_id="run-1",
                                    sleep=clock.sleep, monotonic=clock.monotonic)

    workload = FakeWorkload(items=True)
    assert [r.code for r in check(workload)] == ["PASSED"] * 5
    assert ("POST", "/items") in workload.calls and workload.items == {}
    # An app that serves only /records fails the table's check.
    assert [r.code for r in check(FakeWorkload())][-1] == "WRITE_HTTP_404"
