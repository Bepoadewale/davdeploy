"""Privacy-conscious, aggregate-only customer pilot outcome reporting."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from davdeploy.models import AuditEvent, CloudExecutionRun, SupportTicket


def customer_outcomes(
    db: Session, *, days: int = 90, now: datetime | None = None
) -> dict[str, Any]:
    """Summarize onboarding, healthy deployment, repeat use and support load.

    The result deliberately contains no workspace, user, repository, prompt or ticket identifiers.
    It reads existing records and does not create another copy of customer activity.
    """
    if days < 1 or days > 3650:
        raise ValueError("reporting window must be between 1 and 3650 days")
    current = now or datetime.now(UTC)
    since = current - timedelta(days=days)

    onboarded = db.scalar(
        select(func.count(func.distinct(AuditEvent.organization_id))).where(
            AuditEvent.action == "workspace.identity_onboarded",
            AuditEvent.created_at >= since,
        )
    )
    healthy_by_workspace = db.execute(
        select(CloudExecutionRun.organization_id, func.count(CloudExecutionRun.id))
        .where(
            CloudExecutionRun.state.in_({"HEALTHY", "APPLIED_HEALTHY"}),
            CloudExecutionRun.created_at >= since,
        )
        .group_by(CloudExecutionRun.organization_id)
    ).all()
    healthy_counts = [int(count) for _, count in healthy_by_workspace]
    support_by_state = db.execute(
        select(SupportTicket.state, func.count(SupportTicket.id))
        .where(SupportTicket.created_at >= since)
        .group_by(SupportTicket.state)
    ).all()
    support_counts = {str(state): int(count) for state, count in support_by_state}

    return {
        "window_days": days,
        "workspaces_onboarded": int(onboarded or 0),
        "workspaces_with_healthy_deployment": sum(count >= 1 for count in healthy_counts),
        "workspaces_with_repeat_healthy_deployment": sum(count >= 2 for count in healthy_counts),
        "healthy_deployments": sum(healthy_counts),
        "support_requests": sum(support_counts.values()),
        "support_requests_by_state": dict(sorted(support_counts.items())),
    }
