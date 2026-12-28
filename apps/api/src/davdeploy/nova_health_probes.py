"""Gate 5: prove an applied Nova blueprint is healthy through its own API.

The blueprint's HTTP API uses AWS IAM authorization, so every probe is a SigV4
request signed with the apply session's credentials. Each health assertion maps
to the blueprint's workload contract:

- ``http_response``: ``GET <path>`` returns the expected status.
- ``database_roundtrip``: a synthetic record is written, read back, deleted
  (at ``/records``, or ``/items`` for a DynamoDB table beside PostgreSQL),
  and is then absent.
- ``storage_roundtrip``: a synthetic object is written, read back with a
  matching SHA-256, and deleted.
- ``event_processing``: a synthetic job is enqueued and reaches ``complete``
  through the queue-triggered function.

Probe identifiers are derived from the run, so a retried check reuses the same
idempotency keys. Results carry only safe codes, never response bodies.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

HEALTH_CONTRACT = "davdeploy.nova-blueprint-health.v1"
_MAX_RESPONSE_BYTES = 65_536
_INVOKE_URL = re.compile(r"https://[a-z0-9]{10}\.execute-api\.([a-z0-9-]+)\.amazonaws\.com(?:/[A-Za-z0-9_$-]+)?/?")

# send(method, url, headers, body) -> (status, parsed JSON object or None)
Sender = Callable[[str, str, dict[str, str], bytes | None], tuple[int, dict[str, Any] | None]]


class NovaHealthProbeError(RuntimeError):
    """The applied workload cannot be probed (no endpoint, bad state)."""


@dataclass(frozen=True)
class ProbeResult:
    kind: str
    target_resource_id: str
    passed: bool
    code: str

    def document(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "target_resource_id": self.target_resource_id,
            "passed": self.passed,
            "code": self.code,
        }


def blueprint_api_id(endpoint: str) -> str:
    """The API ID in a validated execute-api invoke URL."""
    match = re.fullmatch(r"https://([a-z0-9]{10})\.execute-api\.[a-z0-9-]+\.amazonaws\.com(?:/.*)?", endpoint)
    if match is None:
        raise NovaHealthProbeError("API stage invoke URL is not an execute-api URL")
    return match.group(1)


def blueprint_endpoint(state: dict[str, Any], *, region: str) -> str:
    """Return the single API stage invoke URL recorded in ``terraform show -json`` state."""
    module = (state.get("values") or {}).get("root_module") or {}
    urls = [
        (resource.get("values") or {}).get("invoke_url")
        for resource in module.get("resources") or ()
        if isinstance(resource, dict)
        and resource.get("mode") == "managed"
        and resource.get("type") == "aws_apigatewayv2_stage"
    ]
    if len(urls) != 1 or not isinstance(urls[0], str):
        raise NovaHealthProbeError("applied state does not hold exactly one API stage")
    match = _INVOKE_URL.fullmatch(urls[0])
    if match is None or match.group(1) != region:
        raise NovaHealthProbeError("API stage invoke URL is not an execute-api URL in the target region")
    return urls[0].rstrip("/")


# The container web service answers on its own public ECS Express endpoint.
_CONTAINER_URL = re.compile(r"https://[a-z0-9-]{1,80}\.ecs\.([a-z0-9-]+)\.on\.aws")
# A new service's first task starts and passes its load balancer checks in minutes.
_CONTAINER_WARMUP_SECONDS = 600
_CONTAINER_RETRY_SECONDS = 15


def container_endpoint(state: dict[str, Any], *, region: str) -> str:
    """Return the one public ECS Express endpoint recorded in ``terraform show -json`` state."""
    module = (state.get("values") or {}).get("root_module") or {}
    services = [
        resource.get("values") or {}
        for resource in module.get("resources") or ()
        if isinstance(resource, dict)
        and resource.get("mode") == "managed"
        and resource.get("type") == "aws_ecs_express_gateway_service"
    ]
    if len(services) != 1:
        raise NovaHealthProbeError("applied state does not hold exactly one container service")
    public = [
        item.get("endpoint")
        for item in services[0].get("ingress_paths") or ()
        if isinstance(item, dict) and item.get("access_type") == "PUBLIC"
    ]
    url = public[0].rstrip("/") if len(public) == 1 and isinstance(public[0], str) else ""
    match = _CONTAINER_URL.fullmatch(url)
    if match is None or match.group(1) != region:
        raise NovaHealthProbeError("container endpoint is not an ECS Express URL in the target region")
    return url


def run_container_health(
    assertions: Sequence[dict[str, Any]],
    *,
    endpoint: str,
    send: Sender,
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
    warmup_seconds: float = _CONTAINER_WARMUP_SECONDS,
) -> list[ProbeResult]:
    """GET each health path until it answers as expected or the warm-up window ends."""
    results: list[ProbeResult] = []
    for assertion in assertions:
        kind = str(assertion.get("kind"))
        target = str(assertion.get("target_resource_id"))
        path = assertion.get("path")
        if kind != "http_response" or not isinstance(path, str) or not path.startswith("/"):
            results.append(ProbeResult(kind, target, False, "UNSUPPORTED_ASSERTION"))
            continue
        expected = int(assertion.get("expected_status_code", 200))
        deadline = monotonic() + warmup_seconds
        while True:
            try:
                status, _ = send("GET", f"{endpoint}{path}", {"accept": "*/*"}, None)
                code = "PASSED" if status == expected else f"HTTP_{status}"
            except (OSError, ValueError):
                code = "PROBE_TRANSPORT_FAILED"
            if code == "PASSED" or monotonic() + _CONTAINER_RETRY_SECONDS > deadline:
                break
            sleep(_CONTAINER_RETRY_SECONDS)
        results.append(ProbeResult(kind, target, code == "PASSED", code))
    return results


_SITE_DOMAIN = re.compile(r"[a-z0-9]{8,20}\.cloudfront\.net")
# The largest file a published site may hold; the index is read at most this far.
_SITE_MAX_FILE_BYTES = 50 * 1024 * 1024
ContentSender = Callable[[str, dict[str, str]], tuple[int, bytes]]


def site_endpoint(state: dict[str, Any]) -> str:
    """Return the one CloudFront distribution's own HTTPS domain from ``terraform show -json`` state."""
    module = (state.get("values") or {}).get("root_module") or {}
    distributions = [
        resource.get("values") or {}
        for resource in module.get("resources") or ()
        if isinstance(resource, dict)
        and resource.get("mode") == "managed"
        and resource.get("type") == "aws_cloudfront_distribution"
    ]
    domain = distributions[0].get("domain_name") if len(distributions) == 1 else None
    if not isinstance(domain, str) or _SITE_DOMAIN.fullmatch(domain) is None:
        raise NovaHealthProbeError("applied state does not hold exactly one CloudFront domain")
    return f"https://{domain}"


def run_site_health(
    assertions: Sequence[dict[str, Any]],
    *,
    endpoint: str,
    index_sha256: str,
    fetch: ContentSender,
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
    warmup_seconds: float = _CONTAINER_WARMUP_SECONDS,
) -> list[ProbeResult]:
    """GET the site root until CloudFront serves exactly the approved index page."""
    results: list[ProbeResult] = []
    for assertion in assertions:
        kind = str(assertion.get("kind"))
        target = str(assertion.get("target_resource_id"))
        if kind != "http_response" or assertion.get("path") != "/":
            results.append(ProbeResult(kind, target, False, "UNSUPPORTED_ASSERTION"))
            continue
        deadline = monotonic() + warmup_seconds
        while True:
            try:
                status, body = fetch(f"{endpoint}/", {"accept": "text/html", "accept-encoding": "identity"})
                code = (f"HTTP_{status}" if status != 200
                        else "PASSED" if hashlib.sha256(body).hexdigest() == index_sha256 else "CONTENT_MISMATCH")
            except (OSError, ValueError):
                code = "PROBE_TRANSPORT_FAILED"
            if code == "PASSED" or monotonic() + _CONTAINER_RETRY_SECONDS > deadline:
                break
            sleep(_CONTAINER_RETRY_SECONDS)
        results.append(ProbeResult(kind, target, code == "PASSED", code))
    return results


def public_content_sender(*, timeout_seconds: int = 15, max_bytes: int = _SITE_MAX_FILE_BYTES) -> ContentSender:
    """An unsigned HTTPS GET that returns a bounded body and never follows a redirect."""
    opener = urllib.request.build_opener(_NoRedirect)

    def fetch(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        if not url.startswith("https://"):
            raise ValueError("health probes use HTTPS only")
        request = urllib.request.Request(url, method="GET", headers=dict(headers))
        try:
            with opener.open(request, timeout=timeout_seconds) as response:
                body = response.read(max_bytes + 1)
                if len(body) > max_bytes:
                    raise ValueError("site page exceeds the published file limit")
                return response.status, body
        except urllib.error.HTTPError as error:
            return error.code, b""

    return fetch


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def public_sender(*, timeout_seconds: int = 15) -> Sender:
    """An unsigned HTTPS sender that never follows a redirect off the probed endpoint."""
    opener = urllib.request.build_opener(_NoRedirect)

    def send(method: str, url: str, headers: dict[str, str], body: bytes | None):
        if not url.startswith("https://"):
            raise ValueError("health probes use HTTPS only")
        request = urllib.request.Request(url, data=body, method=method, headers=dict(headers))
        try:
            with opener.open(request, timeout=timeout_seconds) as response:
                return response.status, None
        except urllib.error.HTTPError as error:
            return error.code, None

    return send


def is_public_endpoint(url: object) -> bool:
    """Whether ``url`` has the shape of an endpoint a blueprint publishes: an API stage, a container service, or a site."""
    if not isinstance(url, str) or len(url) > 200:
        return False
    return bool(
        _INVOKE_URL.fullmatch(url)
        or _CONTAINER_URL.fullmatch(url)
        or (url.startswith("https://") and _SITE_DOMAIN.fullmatch(url.removeprefix("https://")))
    )


def health_document(results: Sequence[ProbeResult], *, endpoint: str | None = None) -> dict[str, Any]:
    """The gate 5 record; ``endpoint`` is the address the probes called, shown to the customer."""
    healthy = bool(results) and all(result.passed for result in results)
    document = {
        "contract": HEALTH_CONTRACT,
        "status": "HEALTHY" if healthy else "UNHEALTHY",
        "probes": [result.document() for result in results],
    }
    if endpoint is not None and is_public_endpoint(endpoint):
        document["endpoint"] = endpoint
    return document


def run_blueprint_health(
    assertions: Sequence[dict[str, Any]],
    *,
    endpoint: str,
    send: Sender,
    run_id: str,
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
) -> list[ProbeResult]:
    """Run every assertion; one failure never skips the rest."""
    results: list[ProbeResult] = []
    for assertion in assertions:
        kind = str(assertion.get("kind"))
        target = str(assertion.get("target_resource_id"))
        probe = _PROBES.get(kind)
        if probe is None:
            results.append(ProbeResult(kind, target, False, "UNSUPPORTED_ASSERTION"))
            continue
        context = _ProbeContext(endpoint, send, f"davdeploy-health-{run_id}-{target}", sleep, monotonic)
        try:
            code = probe(context, assertion)
        except (OSError, ValueError, TypeError, KeyError):
            code = "PROBE_TRANSPORT_FAILED"
        results.append(ProbeResult(kind, target, code == "PASSED", code))
    return results


_REPEATABLE_METHODS = frozenset({"GET", "HEAD", "DELETE"})
# Aurora Serverless v2 resumes from zero capacity in about 15 seconds.
_WARMUP_SECONDS = 90
_WARMUP_FIRST_DELAY_SECONDS = 5
_WARMUP_MAX_DELAY_SECONDS = 20


@dataclass(frozen=True)
class _ProbeContext:
    endpoint: str
    send: Sender
    key: str
    sleep: Callable[[float], None]
    monotonic: Callable[[], float]

    def call(self, method: str, path: str, body: dict[str, Any] | None = None, *, idempotent_write: bool = False):
        headers = {"accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body, separators=(",", ":")).encode()
            headers["content-type"] = "application/json"
        if idempotent_write:
            headers["Idempotency-Key"] = self.key
        # A scale-to-zero dependency (an auto-paused Aurora cluster) answers 503
        # while it resumes. Retry only calls that are safe to repeat, within a
        # bound; a dependency still down after it is a failed check.
        repeatable = idempotent_write or method in _REPEATABLE_METHODS
        deadline = self.monotonic() + _WARMUP_SECONDS
        delay = _WARMUP_FIRST_DELAY_SECONDS
        while True:
            status, response = self.send(method, f"{self.endpoint}{path}", headers, data)
            if status != 503 or not repeatable or self.monotonic() + delay > deadline:
                return status, response
            self.sleep(delay)
            delay = min(delay * 2, _WARMUP_MAX_DELAY_SECONDS)


def _http_response(context: _ProbeContext, assertion: dict[str, Any]) -> str:
    status, _ = context.call(str(assertion.get("method", "GET")), str(assertion.get("path", "/")))
    return "PASSED" if status == int(assertion.get("expected_status_code", 200)) else f"HTTP_{status}"


def _database_roundtrip(context: _ProbeContext, assertion: dict[str, Any]) -> str:
    # The only database answers at /records; a DynamoDB table beside PostgreSQL at /items.
    collection = "/items" if assertion.get("target_resource_id") == "items" else "/records"
    payload = {"davdeploy_health_probe": context.key}
    status, created = context.call("POST", collection, payload, idempotent_write=True)
    record_id = (created or {}).get("id")
    if status not in (200, 201) or not isinstance(record_id, str) or not re.fullmatch(r"[a-f0-9]{64}", record_id):
        return f"WRITE_HTTP_{status}"
    status, read = context.call("GET", f"{collection}/{record_id}")
    if status != 200 or (read or {}).get("record") != payload:
        return f"READ_HTTP_{status}" if status != 200 else "READ_MISMATCH"
    status, _ = context.call("DELETE", f"{collection}/{record_id}")
    if status != 204:
        return f"DELETE_HTTP_{status}"
    status, _ = context.call("GET", f"{collection}/{record_id}")
    return "PASSED" if status == 404 else "CLEANUP_NOT_VERIFIED"


def _storage_roundtrip(context: _ProbeContext, assertion: dict[str, Any]) -> str:
    size = int(assertion.get("payload_size_bytes", 128))
    content = (context.key * (size // len(context.key) + 1))[:size]
    digest = hashlib.sha256(content.encode()).hexdigest()
    status, created = context.call(
        "POST", "/uploads", {"content": content, "content_type": "text/plain"}, idempotent_write=True
    )
    object_id = (created or {}).get("id")
    if status not in (200, 201) or not isinstance(object_id, str) or not re.fullmatch(r"[a-f0-9]{64}", object_id):
        return f"WRITE_HTTP_{status}"
    status, read = context.call("GET", f"/uploads/{object_id}")
    body = read or {}
    try:
        returned = base64.b64decode(str(body.get("content", "")), validate=True)
    except ValueError:
        returned = b""
    if status != 200 or body.get("sha256") != digest or hashlib.sha256(returned).hexdigest() != digest:
        return f"READ_HTTP_{status}" if status != 200 else "READ_MISMATCH"
    status, _ = context.call("DELETE", f"/uploads/{object_id}")
    return "PASSED" if status == 204 else f"DELETE_HTTP_{status}"


def _event_processing(context: _ProbeContext, assertion: dict[str, Any]) -> str:
    status, queued = context.call(
        "POST", "/jobs", {"payload": {"davdeploy_health_probe": context.key}}, idempotent_write=True
    )
    job_id = (queued or {}).get("id")
    if status not in (200, 202) or not isinstance(job_id, str) or not re.fullmatch(r"[a-f0-9]{64}", job_id):
        return f"ENQUEUE_HTTP_{status}"
    deadline = context.monotonic() + int(assertion.get("timeout_seconds", 120))
    while True:
        status, job = context.call("GET", f"/jobs/{job_id}")
        if status == 200 and (job or {}).get("status") == "complete":
            return "PASSED"
        if status not in (200, 404) or context.monotonic() >= deadline:
            return "NOT_PROCESSED" if status == 200 else f"POLL_HTTP_{status}"
        context.sleep(3)


_PROBES: dict[str, Callable[[_ProbeContext, dict[str, Any]], str]] = {
    "http_response": _http_response,
    "database_roundtrip": _database_roundtrip,
    "storage_roundtrip": _storage_roundtrip,
    "event_processing": _event_processing,
}


def sigv4_sender(credentials: Any, region: str, *, timeout_seconds: int = 15) -> Sender:
    """A sender that signs each request for ``execute-api`` with the given botocore credentials."""
    from botocore.auth import SigV4Auth
    from botocore.awsrequest import AWSRequest

    signer = SigV4Auth(credentials, "execute-api", region)

    def send(method: str, url: str, headers: dict[str, str], body: bytes | None):
        request = AWSRequest(method=method, url=url, data=body or b"", headers=dict(headers))
        signer.add_auth(request)
        prepared = urllib.request.Request(
            url, data=body, method=method, headers=dict(request.headers.items())
        )
        try:
            with urllib.request.urlopen(prepared, timeout=timeout_seconds) as response:
                return response.status, _json_object(response.read(_MAX_RESPONSE_BYTES))
        except urllib.error.HTTPError as error:
            return error.code, _json_object(error.read(_MAX_RESPONSE_BYTES))

    return send


def _json_object(raw: bytes) -> dict[str, Any] | None:
    try:
        value = json.loads(raw or b"null")
    except ValueError:
        return None
    return value if isinstance(value, dict) else None
