"""Wire contracts for credentials the control plane issues to the fixed CodeBuild runners.

The API routes in ``runner_credentials`` build their responses from these types, and the
runner clients check each document's fields against the same field sets, so the two sides
cannot drift apart. This module uses only the standard library because the runner clients
deliberately avoid third-party imports.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Literal, TypedDict

NOVA_PLAN_CREDENTIALS_CONTRACT = "davdeploy.nova-plan-credentials.v1"
NOVA_APPLY_CREDENTIALS_CONTRACT = "davdeploy.nova-apply-credentials.v1"


class TemporaryAwsCredentials(TypedDict):
    access_key_id: str
    secret_access_key: str
    session_token: str
    expires_at: str  # ISO 8601 in UTC, with offset


class NovaPlanCredentials(TypedDict):
    contract: Literal["davdeploy.nova-plan-credentials.v1"]
    role_arn: str
    account_id: str
    region: str
    policy_version: str
    policy_sha256: str
    plan_role_profile_version: str
    plan_role_profile_sha256: str
    credentials: TemporaryAwsCredentials


class NovaApplyCredentials(TypedDict):
    contract: Literal["davdeploy.nova-apply-credentials.v1"]
    role_arn: str
    account_id: str
    region: str
    policy_version: str
    policy_sha256: str
    credentials: TemporaryAwsCredentials


class TerraformStateCredentials(TypedDict):
    state_id: str
    scope_sha256: str
    address: str
    lock_address: str
    unlock_address: str
    username: str
    password: str
    expires_at: str  # ISO 8601 in UTC, with offset


TEMPORARY_AWS_CREDENTIAL_FIELDS = frozenset(TemporaryAwsCredentials.__required_keys__)
NOVA_PLAN_CREDENTIAL_FIELDS = frozenset(NovaPlanCredentials.__required_keys__)
NOVA_APPLY_CREDENTIAL_FIELDS = frozenset(NovaApplyCredentials.__required_keys__)
TERRAFORM_STATE_CREDENTIAL_FIELDS = frozenset(TerraformStateCredentials.__required_keys__)


def temporary_aws_credentials(sts_credentials: Mapping[str, object]) -> TemporaryAwsCredentials:
    """Convert STS ``Credentials`` to the wire shape; raise ``ValueError`` if any part is unusable."""
    access_key_id = sts_credentials.get("AccessKeyId")
    secret_access_key = sts_credentials.get("SecretAccessKey")
    session_token = sts_credentials.get("SessionToken")
    expiration = sts_credentials.get("Expiration")
    if not (
        isinstance(access_key_id, str)
        and access_key_id
        and isinstance(secret_access_key, str)
        and secret_access_key
        and isinstance(session_token, str)
        and session_token
        and isinstance(expiration, datetime)
        and expiration.tzinfo is not None
    ):
        raise ValueError("temporary AWS credentials are incomplete")
    return TemporaryAwsCredentials(
        access_key_id=access_key_id,
        secret_access_key=secret_access_key,
        session_token=session_token,
        expires_at=expiration.astimezone(UTC).isoformat(),
    )
