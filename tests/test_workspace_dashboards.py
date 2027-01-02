from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from davdeploy.domain import InfrastructurePlanDecision, InfrastructurePlanState
from davdeploy.main import list_customer_plan_revisions
from davdeploy.models import AuditEvent, Organization, ProductUser, Project
from davdeploy.security import LOCAL_USERS, Principal, issue_local_token, verify_token
from sqlalchemy import select
from test_infrastructure_plan_lifecycle import plan_content
from test_product import founder, make_service


def administrator() -> Principal:
    subject, organization_id, role = LOCAL_USERS["administrator"]
    return Principal(subject, organization_id, role)


def submitted_plan(service, name="dashboard-api"):
    project = service.create_project(founder(), name, "https://github.com/example/dashboard")
    revision = service.create_infrastructure_plan(founder(), project.id, "Dashboard API", plan_content())
    return service.submit_infrastructure_plan(founder(), revision.id)


def test_administrator_local_token_is_accepted_as_a_distinct_product_role():
    principal = verify_token(f"Bearer {issue_local_token('administrator')}")
    assert principal.role == "administrator"
    assert principal.subject != founder().subject


def test_developer_dashboard_shows_only_own_customer_plan_revisions():
    service, _ = make_service()
    revision = submitted_plan(service)
    dashboard = service.workspace_dashboard(founder())
    assert dashboard["user"]["role"] == "developer"
    assert dashboard["pending_approval_count"] == 0
    assert [item["id"] for item in dashboard["plans"]] == [revision.id]


def test_customer_plan_revision_history_paginates_visible_summaries():
    service, _ = make_service()
    project = service.create_project(
        founder(), "revision-history", "https://github.com/example/history"
    )
    own = [
        service.create_infrastructure_plan(
            founder(), project.id, f"Plan {index}", plan_content()
        )
        for index in range(3)
    ]
    collaborator = Principal("workspace-member", founder().organization_id, "developer")
    other = service.create_infrastructure_plan(
        collaborator, project.id, "Member plan", plan_content()
    )
    base = datetime(2026, 1, 1, tzinfo=UTC)
    for index, revision in enumerate([*own, other]):
        revision.created_at = base + timedelta(minutes=index)
    service.db.commit()

    first = service.customer_plan_revision_history(founder(), project.id, limit=2)
    second = service.customer_plan_revision_history(
        founder(), project.id, limit=2, cursor=first["next_cursor"]
    )
    admin = Principal("workspace-admin", founder().organization_id, "administrator")
    all_revisions = service.customer_plan_revision_history(admin, project.id, limit=10)

    assert [item["id"] for item in first["items"]] == [own[2].id, own[1].id]
    assert first["next_cursor"] == own[1].id
    assert [item["id"] for item in second["items"]] == [own[0].id]
    assert second["next_cursor"] is None
    assert {item["id"] for item in all_revisions["items"]} == {
        revision.id for revision in [*own, other]
    }
    assert set(first["items"][0]) == {
        "id",
        "plan_id",
        "project_id",
        "title",
        "revision",
        "state",
        "content_digest",
        "created_at",
        "submitted_at",
    }
    assert "creator_subject" not in first["items"][0]
    assert "content" not in first["items"][0]


def test_customer_plan_revision_history_rejects_invisible_cursors_and_bad_limits():
    service, _ = make_service()
    project = service.create_project(
        founder(), "revision-history", "https://github.com/example/history"
    )
    own = service.create_infrastructure_plan(founder(), project.id, "Own", plan_content())
    collaborator = Principal("workspace-member", founder().organization_id, "developer")
    hidden = service.create_infrastructure_plan(
        collaborator, project.id, "Hidden", plan_content()
    )
    other_project = service.create_project(
        founder(), "other-project", "https://github.com/example/other"
    )
    foreign_project_revision = service.create_infrastructure_plan(
        founder(), other_project.id, "Other project", plan_content()
    )

    with pytest.raises(PermissionError, match="cursor is not visible"):
        service.customer_plan_revision_history(founder(), project.id, cursor=hidden.id)
    with pytest.raises(PermissionError, match="cursor is not visible"):
        service.customer_plan_revision_history(
            founder(), project.id, cursor=foreign_project_revision.id
        )
    with pytest.raises(ValueError, match="cursor is invalid"):
        service.customer_plan_revision_history(founder(), project.id, cursor="not-a-uuid")
    with pytest.raises(ValueError, match="page size"):
        service.customer_plan_revision_history(founder(), project.id, limit=101)
    with pytest.raises(PermissionError, match="project not found"):
        service.customer_plan_revision_history(
            Principal("foreign-user", "foreign-organization", "developer"),
            project.id,
        )
    assert service.customer_plan_revision_history(founder(), project.id)["items"][0]["id"] == own.id


def test_customer_plan_revision_history_route_returns_the_service_contract():
    service, _ = make_service()
    project = service.create_project(
        founder(), "revision-history", "https://github.com/example/history"
    )
    revision = service.create_infrastructure_plan(
        founder(), project.id, "Customer plan", plan_content()
    )

    result = list_customer_plan_revisions(
        project.id, limit=10, cursor=None, principal=founder(), service=service
    )

    assert result["project_id"] == project.id
    assert result["items"][0]["id"] == revision.id
    assert "content" not in result["items"][0]




def test_administrator_dashboard_and_pending_queue_are_workspace_scoped():
    service, _ = make_service()
    revision = submitted_plan(service)
    dashboard = service.workspace_dashboard(administrator())
    assert dashboard["user"]["role"] == "administrator"
    assert dashboard["pending_approval_count"] == 1
    pending = service.pending_infrastructure_plan_revisions(administrator())
    assert pending[0]["id"] == revision.id
    assert pending[0]["state"] == InfrastructurePlanState.SUBMITTED
    assert pending[0]["repository"] == "https://github.com/example/service"
    assert pending[0]["policy_result"] == "APPROVAL_REQUIRED"
    assert pending[0]["not_deployed"] is True
    assert pending[0]["project_name"] == "dashboard-api"
    assert pending[0]["created_at"]
    assert revision.state == InfrastructurePlanState.SUBMITTED


def test_administrator_review_queue_filters_decisions_and_self_approval():
    service, _ = make_service()
    submitted = submitted_plan(service)
    approved = service.decide_infrastructure_plan(
        administrator(),
        submitted.id,
        InfrastructurePlanDecision.APPROVED,
        submitted.content_digest,
    )
    project = service.create_project(
        administrator(), "admin-owned-review", "https://github.com/example/admin"
    )
    own = service.create_infrastructure_plan(
        administrator(), project.id, "Admin-owned API", plan_content()
    )
    service.submit_infrastructure_plan(administrator(), own.id)
    service.decide_infrastructure_plan(
        administrator(), own.id, InfrastructurePlanDecision.APPROVED, own.content_digest
    )

    approved_items = service.admin_infrastructure_plan_revisions(
        administrator(), InfrastructurePlanState.APPROVED
    )
    assert {item["id"] for item in approved_items} == {approved.id, own.id}
    self_approved = service.admin_infrastructure_plan_revisions(administrator(), "SELF_APPROVED")
    assert [item["id"] for item in self_approved] == [own.id]


def test_plan_detail_contains_admin_review_evidence_and_audit_export():
    service, _ = make_service()
    submitted = submitted_plan(service)
    detail = service.infrastructure_plan_revision_detail(administrator(), submitted.id)
    summary = detail["review_summary"]
    assert summary["requester"] == founder().subject
    assert summary["repository"] == "https://github.com/example/service"
    assert summary["region"] == "us-east-1"
    assert summary["policy_result"] == "APPROVAL_REQUIRED"
    assert summary["execution_boundary"].startswith("Approval records")

    service.decide_infrastructure_plan(
        administrator(),
        submitted.id,
        InfrastructurePlanDecision.REJECTED,
        submitted.content_digest,
        "Need a narrower budget.",
    )
    evidence = service.audit_evidence(administrator(), submitted.id)
    rejected = next(item for item in evidence if item["action"] == "infrastructure_plan.rejected")
    assert rejected["label"] == "Plan rejected"
    assert rejected["actor_role"] == "administrator"
    assert rejected["plan_digest"] == submitted.content_digest
    assert rejected["decision_reason"] == "Need a narrower budget."
    assert rejected["export_ready"] is True


def test_developer_cannot_read_administrator_pending_queue():
    service, _ = make_service()
    submitted_plan(service)
    try:
        service.pending_infrastructure_plan_revisions(founder())
    except PermissionError as error:
        assert "administrator" in str(error)
    else:
        raise AssertionError("developer received the administrator queue")


def test_review_queue_loads_in_batches_and_keeps_newest_first(monkeypatch):
    """The hosted Data API refuses results over 1 MiB, so full rows load in small batches."""
    from davdeploy import service as service_module

    monkeypatch.setattr(service_module, "ADMIN_PLAN_QUEUE_BATCH", 2)
    service, db = make_service()
    revisions = [submitted_plan(service, f"dashboard-api-{index}") for index in range(5)]
    base = datetime.now(UTC)
    for index, revision in enumerate(revisions):
        revision.created_at = base + timedelta(minutes=index)
    db.commit()
    statements = []
    from sqlalchemy import event

    @event.listens_for(db.get_bind(), "before_cursor_execute")
    def _count(_conn, _cursor, statement, *_args):
        if "FROM infrastructure_plan_revisions JOIN" in statement:
            statements.append(statement)

    pending = service.pending_infrastructure_plan_revisions(administrator())
    assert [item["id"] for item in pending] == [revision.id for revision in reversed(revisions)]
    assert len(statements) == 3  # 5 rows in batches of 2


def test_workspace_plan_history_pages_projects_and_keeps_visibility_rules():
    service, _ = make_service()
    admin = Principal(administrator().subject, founder().organization_id, "administrator")
    before = service.workspace_plan_history(admin)["total_projects"]
    created = []
    base = datetime(2030, 1, 1, tzinfo=UTC)
    for index in range(3):
        submitted_plan(service, f"history-{index}")
        project = service.db.scalars(
            select(Project).where(Project.name == f"history-{index}")
        ).one()
        project.created_at = base + timedelta(minutes=index)
        created.append(project)
    service.db.commit()

    first = service.workspace_plan_history(founder(), limit=2)
    assert first["total_projects"] == before + 3
    assert [item["project"]["name"] for item in first["projects"]] == ["history-2", "history-1"]
    newest = first["projects"][0]
    project = created[2]
    assert newest["revisions"] == service.customer_plan_revision_history(founder(), project.id)
    assert newest["plan_runs"]["items"] == [] and newest["apply_runs"]["items"] == []
    second = service.workspace_plan_history(founder(), offset=2, limit=1)
    assert [item["project"]["name"] for item in second["projects"]] == ["history-0"]

    # Another developer sees the shared projects but not the founder's plans.
    member = ProductUser(
        subject="history-member", organization_id=founder().organization_id, role="developer"
    )
    service.db.add(member)
    service.db.commit()
    seen = service.workspace_plan_history(
        Principal(member.subject, member.organization_id, "developer"), limit=3
    )
    assert all(item["revisions"]["items"] == [] for item in seen["projects"])


def test_workspace_plan_history_is_tenant_scoped_and_bounded():
    service, _ = make_service()
    submitted_plan(service)
    with pytest.raises(PermissionError):
        service.workspace_plan_history(Principal("stranger", founder().organization_id, "developer"))
    service.db.add(Organization(id="other-organization", name="Other"))
    service.db.add(
        ProductUser(subject="other-user", organization_id="other-organization", role="administrator")
    )
    service.db.commit()
    assert service.workspace_plan_history(
        Principal("other-user", "other-organization", "administrator")
    ) == {"total_projects": 0, "projects": []}
    for arguments in ({"limit": 0}, {"limit": 11}, {"offset": -1}):
        with pytest.raises(ValueError):
            service.workspace_plan_history(founder(), **arguments)


def test_a_long_review_queue_takes_a_fixed_number_of_queries():
    from sqlalchemy import event

    service, db = make_service()
    for index in range(3):
        submitted_plan(service, f"queue-{index}")
    statements = []

    @event.listens_for(db.get_bind(), "before_cursor_execute")
    def _count(_conn, _cursor, statement, *_args):
        statements.append(statement)

    def load():
        db.expire_all()
        statements.clear()
        return service.admin_infrastructure_plan_revisions(administrator(), "SUBMITTED")

    short = load()
    few = len(statements)
    for index in range(3, 20):
        submitted_plan(service, f"queue-{index}")
    queue = load()
    assert len(queue) == len(short) + 17
    assert queue[0]["project_name"] and queue[0]["decision"] is None
    assert len(statements) == few == 4  # ids, one batch of plans, decisions, project names


def test_workspace_activity_pages_every_event_once_newest_first():
    service, db = make_service()
    admin = Principal(administrator().subject, founder().organization_id, "administrator")
    moment = datetime(2030, 1, 1, tzinfo=UTC)
    for index in range(25):  # groups of five share a time, so the id breaks the tie
        db.add(
            AuditEvent(
                organization_id=founder().organization_id,
                actor_subject="founder",
                action="project.created",
                entity_type="project",
                entity_id=f"p-{index}",
                detail={"n": index},
                created_at=moment + timedelta(minutes=index // 5),
            )
        )
    db.commit()
    total = service.workspace_activity(admin)["total"]
    seen, cursor = [], None
    while True:
        page = service.workspace_activity(admin, limit=7, cursor=cursor)
        seen.extend(page["items"])
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert len(seen) == len({item["id"] for item in seen}) == total >= 25
    times = [item["at"] for item in seen[:25]]
    assert times == sorted(times, reverse=True)
    whole = {item["id"]: item for item in service.audit_evidence(admin)}
    assert {item["id"]: item for item in seen} == whole


def test_workspace_activity_is_tenant_scoped_and_bounded():
    service, db = make_service()
    submitted_plan(service)
    event_id = service.workspace_activity(founder())["items"][0]["id"]
    db.add(Organization(id="other-organization", name="Other"))
    db.add(ProductUser(subject="other-user", organization_id="other-organization", role="developer"))
    db.commit()
    other = Principal("other-user", "other-organization", "developer")
    assert service.workspace_activity(other) == {"total": 0, "items": [], "next_cursor": None}
    with pytest.raises(ValueError):  # another tenant's event is not a usable cursor
        service.workspace_activity(other, cursor=event_id)
    with pytest.raises(PermissionError):
        service.workspace_activity(Principal("stranger", founder().organization_id, "developer"))
    for limit in (0, 201):
        with pytest.raises(ValueError):
            service.workspace_activity(founder(), limit=limit)


def test_workspace_settings_matches_the_separate_lists_and_their_permissions():
    service, db = make_service()
    admin = Principal(administrator().subject, founder().organization_id, "administrator")
    service.create_support_ticket(admin, "Question", "Body of the question", None)
    settings = service.workspace_settings(admin)
    assert settings == {
        "members": service.list_workspace_members(admin),
        "invitations": service.invitations.list_for_workspace(admin),
        "credentials": service.api_credentials(admin),
        "usage": service.usage_summary(admin),
        "data_lifecycle": service.data_lifecycle_requests(admin),
        "support_tickets": service.support_tickets(admin),
    }
    assert len(settings["support_tickets"]) == 1

    db.add(
        ProductUser(
            subject="settings-member", organization_id=founder().organization_id, role="developer"
        )
    )
    db.commit()
    member = Principal("settings-member", founder().organization_id, "developer")
    limited = service.workspace_settings(member)
    assert limited["members"] and limited["support_tickets"] == []
    assert limited["invitations"] == limited["credentials"] == limited["data_lifecycle"] == []
    with pytest.raises(PermissionError):
        service.workspace_settings(Principal("stranger", founder().organization_id, "developer"))
