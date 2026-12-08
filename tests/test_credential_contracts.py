"""The shared runner credential contracts."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest
from davdeploy import credential_contracts as contracts

STS = {
    "AccessKeyId": "ASIAABCDEFGHIJKLMNOP",
    "SecretAccessKey": "S" * 40,
    "SessionToken": "temporary-session-token-value",
    "Expiration": datetime(2026, 12, 8, 18, 0, tzinfo=timezone(timedelta(hours=1))),
}


def test_sts_credentials_convert_to_the_wire_shape_in_utc() -> None:
    issued = contracts.temporary_aws_credentials(STS)

    assert set(issued) == contracts.TEMPORARY_AWS_CREDENTIAL_FIELDS
    assert issued["access_key_id"] == STS["AccessKeyId"]
    assert issued["expires_at"] == "2026-12-08T17:00:00+00:00"
    assert datetime.fromisoformat(issued["expires_at"]).tzinfo == UTC


@pytest.mark.parametrize(
    "broken",
    [
        {"AccessKeyId": None},
        {"SecretAccessKey": ""},
        {"SessionToken": 7},
        {"Expiration": "2026-12-08T17:00:00+00:00"},
        {"Expiration": datetime(2026, 12, 8, 17, 0)},
    ],
)
def test_incomplete_sts_credentials_are_refused(broken: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        contracts.temporary_aws_credentials({**STS, **broken})


def test_field_sets_match_the_published_contracts() -> None:
    assert contracts.NOVA_PLAN_CREDENTIAL_FIELDS - contracts.NOVA_APPLY_CREDENTIAL_FIELDS == {
        "plan_role_profile_version",
        "plan_role_profile_sha256",
    }
    assert contracts.NOVA_APPLY_CREDENTIAL_FIELDS == {
        "contract",
        "role_arn",
        "account_id",
        "region",
        "policy_version",
        "policy_sha256",
        "credentials",
    }
    assert contracts.TERRAFORM_STATE_CREDENTIAL_FIELDS == {
        "state_id",
        "scope_sha256",
        "address",
        "lock_address",
        "unlock_address",
        "username",
        "password",
        "expires_at",
    }
