"""PostgreSQL acceptance contract for tenant quota admission under concurrency."""

from __future__ import annotations

import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from davdeploy.db import make_engine, run_migrations
from davdeploy.models import (
    AuditEvent,
    Organization,
    ProductUser,
    SubscriptionOperationAdmission,
    WorkspaceSubscription,
)
from davdeploy.security import Principal
from davdeploy.service import ProductService, SubscriptionEntitlementExceeded
from sqlalchemy import delete
from sqlalchemy.orm import sessionmaker


def test_postgres_subscription_limit_is_atomic_under_concurrent_requests():
    url = os.getenv("DAVDEPLOY_ENTITLEMENT_TEST_DATABASE_URL")
    if not url:
        pytest.skip("PostgreSQL entitlement acceptance database is not configured")

    engine = make_engine(url)
    run_migrations(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    organization_id = str(uuid.uuid4())
    subject = f"entitlement-test-{organization_id}"
    principal = Principal(subject, organization_id, "administrator")
    now = datetime.now(UTC)
    with sessions.begin() as db:
        db.add(Organization(id=organization_id, name=f"Entitlement test {organization_id}"))
        db.add(ProductUser(organization_id=organization_id, subject=subject, role="administrator"))
        db.add(
            WorkspaceSubscription(
                organization_id=organization_id,
                plan_name="concurrency-test",
                state="TRIAL",
                limits={"plans_created": 1},
                trial_ends_at=now + timedelta(days=1),
            )
        )

    workers = 16
    start = threading.Barrier(workers)

    def try_admission(index: int) -> bool:
        with sessions() as db:
            service = ProductService(db)
            start.wait(timeout=15)
            try:
                service.admit_subscription_operation(
                    principal,
                    "plans_created",
                    f"concurrent-plan-request-{index:04d}",
                )
                db.commit()
                return True
            except SubscriptionEntitlementExceeded:
                db.rollback()
                return False

    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            admitted = list(pool.map(try_admission, range(workers)))
        assert sum(admitted) == 1
        with sessions() as db:
            count = (
                db.query(SubscriptionOperationAdmission)
                .filter_by(
                    organization_id=organization_id,
                    metric="plans_created",
                )
                .count()
            )
        assert count == 1
    finally:
        with engine.begin() as connection:
            connection.execute(
                delete(SubscriptionOperationAdmission).where(
                    SubscriptionOperationAdmission.organization_id == organization_id
                )
            )
            connection.execute(
                delete(AuditEvent).where(AuditEvent.organization_id == organization_id)
            )
            connection.execute(
                delete(WorkspaceSubscription).where(
                    WorkspaceSubscription.organization_id == organization_id
                )
            )
            connection.execute(
                delete(ProductUser).where(ProductUser.organization_id == organization_id)
            )
            connection.execute(delete(Organization).where(Organization.id == organization_id))
        engine.dispose()
