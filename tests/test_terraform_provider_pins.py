from __future__ import annotations

import re

import pytest
from davdeploy.generated_terraform_plan import GeneratedTerraformPlanRunner
from davdeploy.terraform_provider_pins import (
    AWS_PROVIDER_PINS,
    AWS_PROVIDER_V5,
    AWS_PROVIDER_V6,
    aws_provider_pin_for,
    trusted_aws_provider_pin,
)


@pytest.mark.parametrize("pin", list(AWS_PROVIDER_PINS.values()))
def test_each_pin_names_the_version_its_checked_in_lockfile_holds(pin):
    lockfile = pin.lockfile_path.read_text()
    assert GeneratedTerraformPlanRunner._provider_version(None, lockfile) == pin.version  # type: ignore[arg-type]
    assert f'constraints = "{pin.constraint}"' in lockfile
    # CodeBuild runs linux_amd64; each lockfile carries at least two platform hashes.
    assert len(re.findall(r'"h1:', lockfile)) >= 2


def test_a_certified_blueprint_keeps_the_older_pin_and_ecs_express_brings_its_own():
    assert aws_provider_pin_for(["aws_lambda_function", "aws_rds_cluster"]) is AWS_PROVIDER_V5
    assert aws_provider_pin_for(["aws_vpc", "aws_ecs_express_gateway_service"]) is AWS_PROVIDER_V6


def test_only_a_version_with_its_exact_lockfile_digest_is_trusted():
    assert trusted_aws_provider_pin(AWS_PROVIDER_V6.version, AWS_PROVIDER_V6.lockfile_sha256) is AWS_PROVIDER_V6
    for version, digest in (
        (AWS_PROVIDER_V6.version, AWS_PROVIDER_V5.lockfile_sha256),
        ("6.0.0", AWS_PROVIDER_V6.lockfile_sha256),
        (None, AWS_PROVIDER_V5.lockfile_sha256),
    ):
        with pytest.raises(ValueError):
            trusted_aws_provider_pin(version, digest)
