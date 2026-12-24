"""Stored timestamps are naive UTC; comparisons against aware 'now' must not crash."""

from datetime import UTC, datetime, timedelta, timezone

from davdeploy.service import as_aware_utc


def test_naive_values_are_read_as_utc_and_aware_values_are_converted():
    naive = datetime(2026, 12, 24, 16, 0)
    assert as_aware_utc(naive) == datetime(2026, 12, 24, 16, 0, tzinfo=UTC)
    lagos = datetime(2026, 12, 24, 17, 0, tzinfo=timezone(timedelta(hours=1)))
    assert as_aware_utc(lagos) == datetime(2026, 12, 24, 16, 0, tzinfo=UTC)
    assert as_aware_utc(naive) <= datetime.now(UTC)
