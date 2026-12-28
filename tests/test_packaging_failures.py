"""A failed packaging run says which step failed and what to change."""

from __future__ import annotations

import pytest
from davdeploy.packaging_failures import packaging_failure_reason, read_build_log_lines
from davdeploy.service import CloudExecutionRun
from test_cloud_execution import founder, make_service


def test_a_docker_build_failure_names_the_failing_step_and_the_fix():
    lines = ["DAVDEPLOY_STEP source\n", "DAVDEPLOY_STEP dockerfile\n", "DAVDEPLOY_STEP build\n",
             "#9 ERROR: process \"/bin/sh -c npm ci\" did not complete successfully: exit code: 1\n",
             "ERROR: failed to solve: process \"/bin/sh -c npm ci\" did not complete successfully: exit code: 1\n"]
    reason = packaging_failure_reason("container-image", "FAILED", lines)
    assert reason.startswith('Building the Dockerfile failed: process "/bin/sh -c npm ci" did not complete')
    assert "exit code: 1" in reason and "docker build --platform linux/amd64 ." in reason


@pytest.mark.parametrize(("kind", "step", "says"), [
    ("container-image", "dockerfile", "no Dockerfile at its root"),
    ("container-image", "source", "could not fetch the pinned commit"),
    ("container-image", "size", "larger than the 2 GiB"),
    ("static-site", "install", "Installing the site's dependencies failed"),
    ("static-site", "build", "`npm run build` failed"),
    ("static-site", "site-root", "No index.html was found"),
])
def test_each_step_has_its_own_explanation(kind, step, says):
    assert says in packaging_failure_reason(kind, "FAILED", ["DAVDEPLOY_STEP source", f"DAVDEPLOY_STEP {step}"])


def test_markers_only_count_at_the_start_of_a_line():
    # A Dockerfile that prints a marker shows it inside Docker's own "#7 0.2 ..." line.
    lines = ["DAVDEPLOY_STEP build", "#7 0.2 DAVDEPLOY_STEP upload"]
    assert "Building the Dockerfile failed" in packaging_failure_reason("container-image", "FAILED", lines)


def test_the_lambda_packagers_refusal_is_shown_and_a_timeout_is_named():
    line = "Serverless artifact build failed: Pinned repository must contain a regular root index.py entrypoint\n"
    assert packaging_failure_reason("lambda", "FAILED", [line]) == (
        "Packaging the function failed: Pinned repository must contain a regular root index.py entrypoint. "
        "Fix it, then package again.")
    assert "took longer" in packaging_failure_reason("container-image", "TIMED_OUT", [])
    assert packaging_failure_reason("container-image", "FAILED", []) is None


def test_urls_and_control_characters_never_reach_the_customer():
    lines = ["DAVDEPLOY_STEP build",
             "ERROR: failed to solve: https://bucket.s3.amazonaws.com/x?X-Amz-Signature=abc \x1b[31mred"]
    reason = packaging_failure_reason("container-image", "FAILED", lines)
    assert "X-Amz-Signature" not in reason and "\x1b" not in reason and "<url>" in reason


class _Logs:
    def __init__(self, events):
        self.events, self.calls = events, []

    def filter_log_events(self, **kwargs):
        self.calls.append(kwargs)
        term = kwargs["filterPattern"].strip('"')
        return {"events": [{"message": line} for line in self.events if term in line]}


def test_the_reader_asks_only_for_the_builds_own_stream():
    logs = _Logs(["DAVDEPLOY_STEP build", "npm output", "ERROR: failed to solve: x"])
    lines = read_build_log_lines(logs, {"logs": {"groupName": "/aws/codebuild/b", "streamName": "s1"}})
    assert lines == ["DAVDEPLOY_STEP build", "ERROR: failed to solve: x"]
    assert {call["logStreamNames"][0] for call in logs.calls} == {"s1"}
    assert read_build_log_lines(logs, {}) == []


def test_a_failed_packaging_run_records_why(monkeypatch):
    service, _ = make_service()
    short_id = "davdeploy-container-image-build:build-1"
    run = CloudExecutionRun(
        organization_id=founder().organization_id, revision_id="revision-1", project_id="project-1",
        profile="aws-serverless-api", state="SUBMITTED", mode="AUTHENTICATED_SERVERLESS_CERTIFICATION",
        attempt=1, command={"operation": "build-artifact"},
        evidence={"result_s3_uri": "s3://results/run/result.json",
                  "execution_environment": {"DAVDEPLOY_ARTIFACT_KIND": "container-image"}},
        outputs={"codebuild_build_id": short_id}, content_digest="a" * 64, requested_by_subject=founder().subject,
    )
    service.db.add(run)
    service.db.commit()
    logs = _Logs(["DAVDEPLOY_STEP source", "DAVDEPLOY_STEP dockerfile"])

    class CodeBuild:
        def batch_get_builds(self, *, ids):
            return {"builds": [{"buildStatus": "FAILED",
                                "logs": {"groupName": "/aws/codebuild/image", "streamName": "s1"}}]}

    monkeypatch.setattr("davdeploy.service.boto3.client",
                        lambda name: logs if name == "logs" else CodeBuild())
    assert service.reconcile_cloud_execution_build(short_id) is True
    refreshed = service.db.get(CloudExecutionRun, run.id)
    assert refreshed.state == "FAILED"
    assert refreshed.outputs["failure_reason"].startswith("The repository has no Dockerfile at its root.")
