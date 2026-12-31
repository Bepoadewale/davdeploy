"""DavDeploy's usage bounds for a serverless revision the customer has not sized.

A container, a static site and a virtual machine already price from fixed bounds when the
customer sets none. A serverless API asked the customer for usage ranges that no client
(browser, CLI or MCP) collects, so its plan could never be priced. These bounds are
generous for a small API, so an estimate's maximum is not optimistic; a customer's own
assumptions replace them, kind by kind.
"""
from __future__ import annotations

from typing import Any

SERVERLESS_PROFILE = "aws-lambda-api"
_R = dict  # a {"minimum", "maximum"} range

DEFAULT_SERVERLESS_USAGE = {
    "lambda_functions": {"aws_lambda_function.api_function": {
        "monthly_invocations": _R(minimum=0, maximum=3_000_000),
        "average_billed_duration_ms": _R(minimum=1, maximum=1_000),
        "monthly_internet_egress_gb": _R(minimum=0, maximum=5),
        "monthly_cloudwatch_log_ingestion_gb": _R(minimum=0, maximum=2),
        "monthly_log_storage_gb_month": _R(minimum=0, maximum=2),
    }},
    "http_apis": {"aws_apigatewayv2_api.http_api": {
        "monthly_requests": _R(minimum=0, maximum=3_000_000),
        "monthly_internet_egress_gb": _R(minimum=0, maximum=5),
    }},
}
# The uploads bucket every serverless blueprint has.
DEFAULT_SERVERLESS_S3_USAGE = {
    "monthly_storage_gb": _R(minimum=0, maximum=5),
    "monthly_put_copy_post_list_requests": _R(minimum=0, maximum=100_000),
    "monthly_get_requests": _R(minimum=0, maximum=1_000_000),
    "monthly_internet_egress_gb": _R(minimum=0, maximum=5),
}
# The job queue and its dead-letter queue.
DEFAULT_SERVERLESS_SQS_USAGE = {
    "monthly_standard_request_units": _R(minimum=0, maximum=2_000_000),
    "monthly_fifo_request_units": _R(minimum=0, maximum=0),
    "monthly_fair_queue_request_units": _R(minimum=0, maximum=0),
    "monthly_cross_region_transfer_gb": _R(minimum=0, maximum=0),
    "monthly_internet_egress_gb": _R(minimum=0, maximum=0),
}
# The PostgreSQL blueprint's auto-pausing Aurora Serverless v2 cluster, reached through the Data API.
DEFAULT_SERVERLESS_RDS_USAGE = {
    "monthly_backup_storage_gb_month": None,
    "aurora_monthly_storage_gb_month": _R(minimum=0, maximum=5),
    "aurora_monthly_io_requests": _R(minimum=0, maximum=10_000_000),
    "aurora_monthly_backup_overage_gb_month": _R(minimum=0, maximum=5),
    "aurora_monthly_secret_api_requests": _R(minimum=0, maximum=50_000),
    "aurora_monthly_data_api_units": _R(minimum=0, maximum=10_000_000),
    "aurora_monthly_inter_az_transfer_gb": _R(minimum=0, maximum=0),
    "aurora_monthly_cross_region_transfer_gb": _R(minimum=0, maximum=0),
    "aurora_monthly_internet_egress_gb": _R(minimum=0, maximum=0),
}
# The bounds for the serverless blueprints' one DynamoDB table.
_DYNAMODB_TABLE_USAGE = {
    "monthly_read_request_units": _R(minimum=0, maximum=10_000_000),
    "monthly_write_request_units": _R(minimum=0, maximum=2_000_000),
    "monthly_storage_gb_month": _R(minimum=0, maximum=5),
    "monthly_pitr_storage_gb_month": _R(minimum=0, maximum=5),
}


def default_dynamodb_usage(relational: bool) -> dict[str, Any]:
    """Bounds keyed by the table the blueprint plans: beside PostgreSQL it is not "records"."""
    from davdeploy.nova_blueprints import serverless_table_id

    return {"tables": {f"aws_dynamodb_table.{serverless_table_id(relational)}": _DYNAMODB_TABLE_USAGE}}


# The data blueprint's DynamoDB table, with no PostgreSQL beside it.
DEFAULT_SERVERLESS_DYNAMODB_USAGE = {"tables": {"aws_dynamodb_table.records": _DYNAMODB_TABLE_USAGE}}


def is_serverless_revision(revision_content: object) -> bool:
    summary = revision_content.get("summary") if isinstance(revision_content, dict) else None
    return isinstance(summary, dict) and summary.get("selected_profile") == SERVERLESS_PROFILE


def serverless_usage_or_defaults(revision_content: object, *, s3: Any, sqs: Any, rds: Any, serverless: Any,
                                 dynamodb: Any) -> tuple[Any, Any, Any, Any, Any]:
    """Each kind the customer has not set gets DavDeploy's bound; the database by the blueprint's own."""
    if not is_serverless_revision(revision_content):
        return s3, sqs, rds, serverless, dynamodb
    architecture = revision_content.get("architecture") if isinstance(revision_content, dict) else None
    required = architecture.get("required_capabilities") if isinstance(architecture, dict) else None
    required = set(required) if isinstance(required, list) else set()
    return (
        s3 if s3 is not None else DEFAULT_SERVERLESS_S3_USAGE,
        sqs if sqs is not None else DEFAULT_SERVERLESS_SQS_USAGE,
        rds if rds is not None or "relational_data" not in required else DEFAULT_SERVERLESS_RDS_USAGE,
        serverless if serverless is not None else DEFAULT_SERVERLESS_USAGE,
        dynamodb if dynamodb is not None or "nosql_data" not in required
        else default_dynamodb_usage("relational_data" in required),
    )
