"""The planner offers only what DavDeploy's blueprints build, by one shared rule."""

from __future__ import annotations

from itertools import combinations

import pytest
from davdeploy.blueprint_capabilities import (
    CONTAINER,
    HOST,
    SERVERLESS,
    STATIC,
    capability_gap,
    profile_capability_gap,
)
from davdeploy.integrations import RepositoryAnalysis
from davdeploy.planner import AwsV1Planner
from davdeploy.service import ProductService
from test_planner_decisions import spec

UNIVERSE = ("backup_recovery", "file_storage", "nosql_data", "relational_data", "jobs", "events", "cache", "ai",
            "identity", "speech_synthesis")


def _subsets():
    for size in range(len(UNIVERSE) + 1):
        yield from (set(items) for items in combinations(UNIVERSE, size))


def _previous_rule(kind: str, required: set[str]) -> bool:
    """Independent reference rules for the deterministic blueprint capability matrix."""
    if kind in {STATIC, HOST}:
        return not required
    if kind == CONTAINER:
        rest = required - {"cache"}
        allowed = {"relational_data", "backup_recovery", "jobs", "identity", "file_storage", "speech_synthesis"}
        if rest - allowed:
            return False
        if "backup_recovery" in rest and "relational_data" not in rest:
            return False
        if ("file_storage" in rest or "jobs" in rest and len(rest) > 1) and "relational_data" not in rest:
            return False
        return not ("file_storage" in rest and "identity" not in rest)
    return not ("file_storage" not in required or not required.intersection({"jobs", "events"})
                or not required.intersection({"nosql_data", "relational_data"})
                or not required <= {"backup_recovery", "file_storage", "nosql_data", "relational_data", "jobs",
                                    "events"})


@pytest.mark.parametrize("kind", [STATIC, HOST, CONTAINER, SERVERLESS])
def test_the_shared_rule_is_exactly_the_compilers_rule(kind):
    for required in _subsets():
        assert (capability_gap(kind, required) is None) == _previous_rule(kind, required), (kind, required)


def test_each_profile_uses_its_blueprints_rule():
    assert profile_capability_gap("aws-cpu-inference", {"ai"}) is None
    assert profile_capability_gap("aws-gpu-inference", {"ai"}) is None
    assert "AI model access" in profile_capability_gap("aws-app-runner", {"ai"})
    assert profile_capability_gap("aws-app-runner", {"relational_data", "cache"}) is None
    assert profile_capability_gap("aws-lambda-api",
                                  {"file_storage", "events", "nosql_data", "relational_data"}) is None
    assert profile_capability_gap("aws-unknown", set()) == "DavDeploy has no blueprint for this profile"
    assert profile_capability_gap("aws-ecs-fargate", {"speech_synthesis"}) is None
    assert "verified ECS container runtime" in profile_capability_gap("aws-app-runner", {"speech_synthesis"})
    assert "verified ECS container runtime" in profile_capability_gap("aws-lambda-api", {"speech_synthesis"})


def test_hosted_planning_never_offers_an_architecture_no_blueprint_builds():
    request = spec(capability_requirements=["search"])
    assert AwsV1Planner().plan(request).selected_candidate_id  # the general planner still plans it
    with pytest.raises(ValueError, match="cannot build search") as refused:
        AwsV1Planner(blueprints_only=True).plan(request)
    # Only what no blueprint builds: not every other reason each candidate was set aside.
    assert "Kubernetes-specific capability is not required" not in str(refused.value)


def test_hosted_planning_offers_a_container_for_user_sign_in():
    request = spec(capability_requirements=["identity", "relational_data", "cache"])
    hosted = AwsV1Planner(blueprints_only=True).plan(request)
    assert profile_capability_gap(hosted.selected_candidate_id, ["identity", "relational_data", "cache"]) is None
    assert profile_capability_gap("aws-app-runner", ["identity", "jobs", "relational_data", "cache"]) is None


def test_hosted_planning_selects_ecs_for_a_polly_container_add_on():
    request = spec(workload_type="api", containerized=True, capability_requirements=["speech_synthesis"])
    hosted = AwsV1Planner(blueprints_only=True).plan(request)
    assert hosted.selected_candidate_id == "aws-ecs-fargate"


def test_hosted_planning_passes_over_a_cheaper_candidate_it_cannot_build():
    # A small event-driven API with one database and no file storage: Lambda is cheaper, but the
    # serverless blueprints need file storage, so the container with PostgreSQL is offered.
    request = spec(workload_type="api", event_driven=True, containerized=False,
                   capability_requirements=["relational_data"])
    assert AwsV1Planner().plan(request).selected_candidate_id == "aws-lambda-api"
    hosted = AwsV1Planner(blueprints_only=True).plan(request)
    assert hosted.selected_candidate_id != "aws-lambda-api"
    assert profile_capability_gap(hosted.selected_candidate_id, ["relational_data"]) is None


def test_repository_drivers_map_to_what_they_are():
    def capabilities(*hints):
        return ProductService._capabilities_from_repository_analysis({"database_hints": list(hints)})
    assert capabilities("postgresql") == {"relational_data"}
    assert capabilities("redis") == {"cache"}
    assert capabilities("mongodb") == {"nosql_data"}
    assert capabilities("sqlite") == set()


def test_a_requested_database_is_not_doubled_by_a_driver_in_the_repository(monkeypatch):
    from test_cloud_execution import founder, make_service

    class PublicReader:
        execution = "EXECUTED_PUBLIC_READ_ONLY"

        def analyze_repository(self, repository_url, ref=None):
            return RepositoryAnalysis(
                provider="github_public", repository="example/api", selected_branch="main", default_branch="main",
                manifests=("requirements.txt", "index.py"), runtime_hints=("python",), framework_hints=("flask",),
                database_hints=("postgresql",), secret_hints=(), deployment_hints=(), confidence=0.8, limitations=(),
            )

    service, _ = make_service()
    service.public_github = PublicReader()
    project = service.create_project(founder(), "api", "https://github.com/example/api", "main")
    service.repository_discovery(founder(), project.id)
    intent = service.create_intent(
        founder(), project.id, "A serverless API that keeps its records in a DynamoDB table and stores uploaded "
        "files, triggered by webhook events.", None, None, "dynamodb-request",
    )
    capabilities = set(intent.spec["capability_requirements"])
    assert "nosql_data" in capabilities and "relational_data" not in capabilities
