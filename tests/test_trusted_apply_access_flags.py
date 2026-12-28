"""The control plane rebuilds a plan's apply access from every blueprint flag the proposal has.

Hosted plans were refused from 28 December 20:15 (UTC+1): #947 added ``relational_table`` to
``proposal_blueprint_flags``, which the control plane splats into ``_trusted_apply_access_fields``.
That function did not take it, so every verified plan result raised a TypeError, reported only as
"Failed check: unclassified".
"""

from __future__ import annotations

import inspect

import pytest
from davdeploy.nova_apply_access import proposal_blueprint_flags
from davdeploy.service import _trusted_apply_access_fields

BLUEPRINTS = {
    "serverless": {"aws_lambda_function", "aws_s3_bucket"},
    "postgres and table": {"aws_lambda_function", "aws_rds_cluster", "aws_dynamodb_table"},
    "container": {"aws_ecs_express_gateway_service", "aws_rds_cluster", "aws_elasticache_serverless_cache",
                  "aws_cognito_user_pool"},
    "worker": {"aws_ecs_express_gateway_service", "aws_ecs_service"},
    "vm with domain": {"aws_launch_template", "aws_cloudfront_distribution", "aws_acm_certificate"},
    "kubernetes": {"aws_eks_cluster", "aws_cloudfront_distribution"},
}


def test_every_blueprint_flag_is_a_parameter():
    parameters = set(inspect.signature(_trusted_apply_access_fields).parameters)
    assert set(proposal_blueprint_flags(set())) <= parameters


@pytest.mark.parametrize("kinds", BLUEPRINTS.values(), ids=BLUEPRINTS.keys())
def test_each_blueprints_flags_are_accepted(kinds):
    # A plan without a READY runner scope needs no ownership scope: nothing is rebuilt.
    assert _trusted_apply_access_fields(
        {"status": "UNAVAILABLE"}, account_id="654654474502", region="eu-west-1", ownership_scope=None,
        **proposal_blueprint_flags(kinds), static_site=False) == {}
