"""The exact AWS provider builds hosted plans and applies may use.

Each pin is one version with its checked-in lockfile. A proposal gets the
oldest pin that supports every resource type it declares, so a blueprint that
is already certified keeps its provider until it is deliberately moved, and a
newer resource type (such as ECS Express) brings its own provider with it.
Apply trusts only a version and lockfile digest pair from this table.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache
from pathlib import Path


@dataclass(frozen=True)
class AwsProviderPin:
    version: str
    constraint: str
    lockfile_name: str

    @property
    def lockfile_path(self) -> Path:
        return Path(__file__).with_name(self.lockfile_name)

    @property
    def lockfile_sha256(self) -> str:
        return _lockfile_sha256(self.lockfile_name)


@cache
def _lockfile_sha256(name: str) -> str:
    path = Path(__file__).with_name(name)
    if path.is_symlink() or not path.is_file():
        raise ValueError("trusted Terraform provider lockfile is unavailable")
    return hashlib.sha256(path.read_bytes()).hexdigest()


AWS_PROVIDER_V5 = AwsProviderPin("5.100.0", "~> 5.0", "terraform-provider.lock.hcl")
AWS_PROVIDER_V6 = AwsProviderPin("6.75.0", "~> 6.0", "terraform-provider-v6.lock.hcl")
AWS_PROVIDER_PINS = {pin.version: pin for pin in (AWS_PROVIDER_V5, AWS_PROVIDER_V6)}
# Resource types the older pin does not have.
V6_ONLY_RESOURCE_TYPES = frozenset({"aws_ecs_express_gateway_service"})


def aws_provider_pin_for(resource_types: Iterable[str]) -> AwsProviderPin:
    """The pin a proposal with these resource types plans and applies with."""
    return AWS_PROVIDER_V6 if V6_ONLY_RESOURCE_TYPES.intersection(resource_types) else AWS_PROVIDER_V5


def trusted_aws_provider_pin(version: object, lockfile_sha256: object) -> AwsProviderPin:
    """Return the pin only when the version and its exact lockfile digest agree."""
    pin = AWS_PROVIDER_PINS.get(version) if isinstance(version, str) else None
    if pin is None or lockfile_sha256 != pin.lockfile_sha256:
        raise ValueError("Terraform provider is not a trusted pin")
    return pin
