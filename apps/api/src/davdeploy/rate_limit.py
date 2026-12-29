"""General ingress throttling and shared organization plan-admission limits."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import UTC, datetime
from time import monotonic

from sqlalchemy import DateTime, Integer, bindparam, case, cast, func
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from davdeploy.models import OrganizationPlanRateLimit


PLAN_GENERATION_PER_MINUTE = 5
PLAN_GENERATION_BURST = 2
PLAN_GENERATION_BUCKET_CAPACITY = PLAN_GENERATION_PER_MINUTE + PLAN_GENERATION_BURST
PLAN_GENERATION_REFILL_PER_SECOND = PLAN_GENERATION_PER_MINUTE / 60.0


@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    retry_after_seconds: int = 0


class OrganizationRateLimitExceeded(RuntimeError):
    def __init__(self, retry_after_seconds: int) -> None:
        self.retry_after_seconds = max(1, retry_after_seconds)
        self.limit_per_minute = PLAN_GENERATION_PER_MINUTE
        self.burst_allowance = PLAN_GENERATION_BURST
        super().__init__("plan generation is temporarily rate limited for this organization")


def consume_plan_generation_capacity(
    db: Session,
    organization_id: str,
    *,
    now: datetime | None = None,
) -> RateLimitDecision:
    """Atomically consume one shared organization token, or return its retry delay.

    A database upsert serializes requests across API workers. The operation stays
    in the caller's transaction so idempotency conflicts do not consume capacity.
    """
    current_time = now or datetime.now(UTC)
    table = OrganizationPlanRateLimit.__table__
    now_value = bindparam("rate_limit_now", current_time, type_=DateTime(timezone=True))
    dialect = db.get_bind().dialect.name

    if dialect == "postgresql":
        insert_statement = postgresql_insert(table)
        elapsed_seconds = func.greatest(
            0.0,
            func.extract("epoch", now_value - table.c.updated_at),
        )
        replenished = func.least(
            PLAN_GENERATION_BUCKET_CAPACITY,
            table.c.tokens + elapsed_seconds * PLAN_GENERATION_REFILL_PER_SECOND,
        )
    elif dialect == "sqlite":
        insert_statement = sqlite_insert(table)
        elapsed_seconds = func.max(
            0.0,
            (func.julianday(now_value) - func.julianday(table.c.updated_at)) * 86400.0,
        )
        replenished = func.min(
            PLAN_GENERATION_BUCKET_CAPACITY,
            table.c.tokens + elapsed_seconds * PLAN_GENERATION_REFILL_PER_SECOND,
        )
    else:
        raise RuntimeError("organization rate limiting requires PostgreSQL or SQLite")

    has_capacity = replenished >= 1.0
    retry_delay = cast(
        ((1.0 - replenished) / PLAN_GENERATION_REFILL_PER_SECOND) + 0.999999,
        Integer,
    )
    statement = (
        insert_statement.values(
            organization_id=organization_id,
            policy_key="plan_generation",
            tokens=PLAN_GENERATION_BUCKET_CAPACITY - 1,
            updated_at=now_value,
            last_allowed=True,
            last_retry_after_seconds=0,
        )
        .on_conflict_do_update(
            index_elements=[table.c.organization_id, table.c.policy_key],
            set_={
                "tokens": case((has_capacity, replenished - 1.0), else_=replenished),
                "updated_at": now_value,
                "last_allowed": has_capacity,
                "last_retry_after_seconds": case((has_capacity, 0), else_=retry_delay),
            },
        )
        .returning(table.c.last_allowed, table.c.last_retry_after_seconds)
    )
    row = db.execute(statement).one()
    return RateLimitDecision(
        allowed=bool(row.last_allowed),
        retry_after_seconds=int(row.last_retry_after_seconds),
    )


def enforce_plan_generation_capacity(db: Session, organization_id: str) -> None:
    decision = consume_plan_generation_capacity(db, organization_id)
    if not decision.allowed:
        raise OrganizationRateLimitExceeded(decision.retry_after_seconds)


class SlidingWindowRateLimiter:
    def __init__(self, limit: int, window_seconds: int = 60) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = monotonic()
        hits = self._hits[key]
        while hits and hits[0] <= now - self.window_seconds:
            hits.popleft()
        if len(hits) >= self.limit:
            return False
        hits.append(now)
        return True
