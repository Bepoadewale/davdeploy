from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from davdeploy import main
from davdeploy.db import run_migrations
from davdeploy.models import Organization
from davdeploy.rate_limit import (
    OrganizationRateLimitExceeded,
    consume_plan_generation_capacity,
)


def _database(tmp_path):
    engine = create_engine(
        f"sqlite+pysqlite:///{tmp_path / 'organization-rate-limit.sqlite'}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    run_migrations(engine)
    with Session(engine) as db:
        db.add_all(
            [
                Organization(id="org-one", name="Organization One"),
                Organization(id="org-two", name="Organization Two"),
            ]
        )
        db.commit()
    return engine


def test_plan_generation_capacity_is_shared_and_recovers_after_retry_delay(tmp_path):
    engine = _database(tmp_path)
    now = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)

    with Session(engine) as first_worker, Session(engine) as second_worker:
        for index in range(7):
            db = first_worker if index % 2 == 0 else second_worker
            assert consume_plan_generation_capacity(db, "org-one", now=now).allowed
            db.commit()

        blocked = consume_plan_generation_capacity(second_worker, "org-one", now=now)
        assert blocked.allowed is False
        assert blocked.retry_after_seconds == 12
        second_worker.commit()

        recovered = consume_plan_generation_capacity(
            first_worker, "org-one", now=now + timedelta(seconds=12)
        )
        assert recovered.allowed is True
        first_worker.commit()


def test_plan_generation_capacity_isolated_by_organization(tmp_path):
    engine = _database(tmp_path)
    now = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)

    with Session(engine) as db:
        for _ in range(7):
            assert consume_plan_generation_capacity(db, "org-one", now=now).allowed
            db.commit()

        assert consume_plan_generation_capacity(db, "org-one", now=now).allowed is False
        db.commit()

        # Exhausting one organization's allowance cannot spend another's tokens.
        assert consume_plan_generation_capacity(db, "org-two", now=now).allowed is True
        db.commit()


def test_concurrent_plan_generation_admission_cannot_exceed_burst_capacity(tmp_path):
    engine = _database(tmp_path)
    now = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
    start = Barrier(12)

    def request_capacity():
        with Session(engine) as db:
            start.wait(timeout=10)
            decision = consume_plan_generation_capacity(db, "org-one", now=now)
            db.commit()
            return decision.allowed

    with ThreadPoolExecutor(max_workers=12) as workers:
        admitted = list(workers.map(lambda _: request_capacity(), range(12)))

    assert sum(admitted) == 7


def test_organization_throttle_has_a_safe_retry_response():
    try:
        main.translate(OrganizationRateLimitExceeded(12))
    except HTTPException as error:
        assert error.status_code == 429
        assert error.headers == {"Retry-After": "12"}
        assert error.detail == {
            "code": "organization_rate_limited",
            "message": "Plan generation is temporarily limited for this organization.",
            "retry_after_seconds": 12,
            "limit_per_minute": 5,
            "burst_allowance": 2,
        }
    else:
        raise AssertionError("organization rate limit did not produce HTTP 429")
