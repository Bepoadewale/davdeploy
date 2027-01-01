from __future__ import annotations

import re
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator

from davdeploy.contracts import EvidenceRef
from davdeploy.generated_deployment_contract import RecoveryRequirement

# Repository discovery's deployment hint when a repository has no root index.py, the
# entrypoint the serverless blueprint packages; the planner then rejects serverless.
NO_LAMBDA_HANDLER_HINT = "no root index.py handler"

class EnvironmentName(StrEnum):
    STAGING = "staging"
    PRODUCTION = "production"


class LifecycleState(StrEnum):
    DRAFT = "DRAFT"
    ANALYZING = "ANALYZING"
    NEEDS_INPUT = "NEEDS_INPUT"
    PLANNED = "PLANNED"
    POLICY_DENIED = "POLICY_DENIED"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    APPROVED = "APPROVED"
    QUEUED = "QUEUED"
    PROVISIONING = "PROVISIONING"
    DEPLOYING = "DEPLOYING"
    VERIFYING = "VERIFYING"
    READY = "READY"
    DEGRADED = "DEGRADED"
    CHANGE_PROPOSED = "CHANGE_PROPOSED"
    FAILED = "FAILED"
    DESTROY_REQUESTED = "DESTROY_REQUESTED"
    DESTROY_APPROVAL_REQUIRED = "DESTROY_APPROVAL_REQUIRED"
    DESTROYING = "DESTROYING"
    DESTROYED = "DESTROYED"


class PlanAction(StrEnum):
    DEPLOY = "DEPLOY"
    CHANGE = "CHANGE"
    DESTROY = "DESTROY"


class IntentScope(StrEnum):
    INFRASTRUCTURE = "INFRASTRUCTURE"
    OUT_OF_SCOPE = "OUT_OF_SCOPE"


class InfrastructurePlanState(StrEnum):
    """Customer-facing planning lifecycle. Approval never means deployment."""

    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class InfrastructurePlanDecision(StrEnum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class PolicyResult(StrEnum):
    ALLOW = "ALLOW"
    DENY = "DENY"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"


class CandidateClass(StrEnum):
    STATIC = "static"
    SERVERLESS = "serverless"
    MANAGED_APPLICATION = "managed_application"
    MANAGED_CONTAINERS = "managed_containers"
    VIRTUAL_MACHINE = "virtual_machine"
    KUBERNETES = "kubernetes"
    MANAGED_AI = "managed_ai"
    CPU_INFERENCE = "cpu_inference"
    GPU_INFERENCE = "gpu_inference"


class CloudInventorySnapshot(BaseModel):
    """Approved customer context supplied by discovery.

    ``pricing_evidence`` is read-only catalog or Cost Explorer evidence. It is
    intentionally separate from the planner's estimate so the product never
    presents historical spend or a catalog lookup as a guaranteed AWS bill.
    """

    provider: str = "aws"
    region: str = "us-east-1"
    approved_resources: list[str] = Field(default_factory=list)
    approved_regions: list[str] = Field(default_factory=lambda: ["us-east-1", "eu-west-1"])
    discovered_at: datetime
    provenance: str = "fixture"
    pricing_evidence: dict[str, Any] = Field(default_factory=dict)


class MonthlyUsageRange(BaseModel):
    """Customer-declared inclusive range for a monthly usage quantity."""

    model_config = ConfigDict(extra="forbid", strict=True)

    minimum: int = Field(ge=0, le=1_000_000_000_000)
    maximum: int = Field(ge=0, le=1_000_000_000_000)

    @model_validator(mode="after")
    def validate_order(self) -> MonthlyUsageRange:
        if self.minimum > self.maximum:
            raise ValueError("monthly usage minimum cannot exceed maximum")
        return self


class S3PricingUsageAssumptions(BaseModel):
    """Explicit S3 Standard usage ranges; these are quantities, never prices."""

    model_config = ConfigDict(extra="forbid", strict=True)

    monthly_storage_gb: MonthlyUsageRange
    monthly_put_copy_post_list_requests: MonthlyUsageRange
    monthly_get_requests: MonthlyUsageRange
    monthly_internet_egress_gb: MonthlyUsageRange

    @model_validator(mode="after")
    def validate_storage_and_transfer_bounds(self) -> S3PricingUsageAssumptions:
        if self.monthly_storage_gb.maximum > 1_000_000_000:
            raise ValueError("monthly S3 storage usage exceeds the supported bound")
        if self.monthly_internet_egress_gb.maximum > 1_000_000_000:
            raise ValueError("monthly S3 transfer usage exceeds the supported bound")
        return self


class SqsPricingUsageAssumptions(BaseModel):
    """Proposal-wide SQS units including source, retry, and DLQ requests."""

    model_config = ConfigDict(extra="forbid", strict=True)

    monthly_standard_request_units: MonthlyUsageRange
    monthly_fifo_request_units: MonthlyUsageRange
    monthly_fair_queue_request_units: MonthlyUsageRange
    monthly_cross_region_transfer_gb: MonthlyUsageRange
    monthly_internet_egress_gb: MonthlyUsageRange

    @model_validator(mode="after")
    def validate_request_bounds(self) -> SqsPricingUsageAssumptions:
        if (
            self.monthly_standard_request_units.maximum > 1_000_000_000_000
            or self.monthly_fifo_request_units.maximum > 1_000_000_000_000
            or self.monthly_fair_queue_request_units.maximum > 1_000_000_000_000
            or self.monthly_cross_region_transfer_gb.maximum > 1_000_000_000
            or self.monthly_internet_egress_gb.maximum > 1_000_000_000
        ):
            raise ValueError("monthly SQS request usage exceeds the supported bound")
        return self


class RdsPricingUsageAssumptions(BaseModel):
    """Bounded RDS/Aurora usage quantities; prices are never customer supplied."""

    model_config = ConfigDict(extra="forbid", strict=True)

    monthly_backup_storage_gb_month: MonthlyUsageRange | None
    aurora_monthly_storage_gb_month: MonthlyUsageRange | None = None
    aurora_monthly_io_requests: MonthlyUsageRange | None = None
    aurora_monthly_backup_overage_gb_month: MonthlyUsageRange | None = None
    aurora_monthly_secret_api_requests: MonthlyUsageRange | None = None
    aurora_monthly_data_api_units: MonthlyUsageRange | None = Field(
        default=None,
        description="Monthly billable Data API request units, including 32 KB payload increments.",
    )
    aurora_monthly_inter_az_transfer_gb: MonthlyUsageRange | None = None
    aurora_monthly_cross_region_transfer_gb: MonthlyUsageRange | None = None
    aurora_monthly_internet_egress_gb: MonthlyUsageRange | None = None

    @model_validator(mode="after")
    def validate_backup_bounds(self) -> RdsPricingUsageAssumptions:
        aurora_fields = (
            self.aurora_monthly_storage_gb_month,
            self.aurora_monthly_io_requests,
            self.aurora_monthly_backup_overage_gb_month,
            self.aurora_monthly_secret_api_requests,
            self.aurora_monthly_inter_az_transfer_gb,
            self.aurora_monthly_cross_region_transfer_gb,
            self.aurora_monthly_internet_egress_gb,
        )
        if any(value is not None for value in aurora_fields) and not all(
            value is not None for value in aurora_fields
        ):
            raise ValueError("Aurora storage, I/O, and backup assumptions must be supplied together")
        if self.monthly_backup_storage_gb_month is None and not all(
            value is not None for value in aurora_fields
        ):
            raise ValueError("RDS backup or complete Aurora usage assumptions are required")
        if self.aurora_monthly_data_api_units is not None and not all(
            value is not None for value in aurora_fields
        ):
            raise ValueError("Data API usage requires complete Aurora usage assumptions")
        if (
            self.monthly_backup_storage_gb_month is not None
            and self.monthly_backup_storage_gb_month.maximum > 1_000_000_000
        ):
            raise ValueError("monthly RDS backup storage usage exceeds the supported bound")
        limits = (
            (self.aurora_monthly_storage_gb_month, 1_000_000_000),
            (self.aurora_monthly_data_api_units, 1_000_000_000_000),
            (self.aurora_monthly_backup_overage_gb_month, 1_000_000_000),
            (self.aurora_monthly_io_requests, 1_000_000_000_000_000),
            (self.aurora_monthly_secret_api_requests, 1_000_000_000_000),
            (self.aurora_monthly_inter_az_transfer_gb, 1_000_000_000),
            (self.aurora_monthly_cross_region_transfer_gb, 1_000_000_000),
            (self.aurora_monthly_internet_egress_gb, 1_000_000_000),
        )
        if any(value is not None and value.maximum > maximum for value, maximum in limits):
            raise ValueError("monthly Aurora usage exceeds the supported bound")
        return self


class AverageDurationRange(BaseModel):
    """Customer-declared average billed Lambda duration in milliseconds."""

    model_config = ConfigDict(extra="forbid", strict=True)

    minimum: int = Field(ge=1, le=900_000)
    maximum: int = Field(ge=1, le=900_000)

    @model_validator(mode="after")
    def validate_order(self) -> AverageDurationRange:
        if self.minimum > self.maximum:
            raise ValueError("average duration minimum cannot exceed maximum")
        return self


class LambdaFunctionPricingUsageAssumptions(BaseModel):
    """Usage bounds for one exact planned Lambda function address."""

    model_config = ConfigDict(extra="forbid", strict=True)

    monthly_invocations: MonthlyUsageRange
    average_billed_duration_ms: AverageDurationRange
    monthly_internet_egress_gb: MonthlyUsageRange
    monthly_cloudwatch_log_ingestion_gb: MonthlyUsageRange
    monthly_log_storage_gb_month: MonthlyUsageRange

    @model_validator(mode="after")
    def validate_transfer_bound(self) -> LambdaFunctionPricingUsageAssumptions:
        if any(
            value.maximum > 500_000
            for value in (
                self.monthly_internet_egress_gb,
                self.monthly_cloudwatch_log_ingestion_gb,
                self.monthly_log_storage_gb_month,
            )
        ):
            raise ValueError("monthly Lambda transfer or log usage exceeds the supported bound")
        return self


class HttpApiPricingUsageAssumptions(BaseModel):
    """Usage bounds for one API Gateway v2 HTTP API address."""

    model_config = ConfigDict(extra="forbid", strict=True)

    monthly_requests: MonthlyUsageRange
    monthly_internet_egress_gb: MonthlyUsageRange

    @model_validator(mode="after")
    def validate_transfer_bound(self) -> HttpApiPricingUsageAssumptions:
        if self.monthly_internet_egress_gb.maximum > 500_000:
            raise ValueError("monthly HTTP API transfer exceeds the supported bound")
        return self


class ServerlessPricingUsageAssumptions(BaseModel):
    """Explicit per-resource quantities for bounded Lambda and HTTP API pricing."""

    model_config = ConfigDict(extra="forbid", strict=True)

    lambda_functions: dict[str, LambdaFunctionPricingUsageAssumptions] = Field(
        default_factory=dict, max_length=40
    )
    http_apis: dict[str, HttpApiPricingUsageAssumptions] = Field(
        default_factory=dict, max_length=40
    )

    @model_validator(mode="after")
    def validate_resource_addresses(self) -> ServerlessPricingUsageAssumptions:
        if not self.lambda_functions and not self.http_apis:
            raise ValueError("serverless usage assumptions cannot be empty")
        address_patterns = {
            "lambda_functions": re.compile(
                r"^(?:module\.[A-Za-z0-9_-]+(?:\[(?:[0-9]+|\"[^\"\n]{1,64}\")\])?\.)*"
                r"aws_lambda_function\.[A-Za-z0-9_-]+(?:\[(?:[0-9]+|\"[^\"\n]{1,64}\")\])?$"
            ),
            "http_apis": re.compile(
                r"^(?:module\.[A-Za-z0-9_-]+(?:\[(?:[0-9]+|\"[^\"\n]{1,64}\")\])?\.)*"
                r"aws_apigatewayv2_api\.[A-Za-z0-9_-]+(?:\[(?:[0-9]+|\"[^\"\n]{1,64}\")\])?$"
            ),
        }
        for field_name, pattern in address_patterns.items():
            if any(not pattern.fullmatch(address) for address in getattr(self, field_name)):
                raise ValueError("serverless usage assumption has an invalid resource address")
        return self


class DynamoDbTablePricingUsageAssumptions(BaseModel):
    """Billed monthly quantities for one exact DynamoDB table address."""

    model_config = ConfigDict(extra="forbid", strict=True)

    monthly_read_request_units: MonthlyUsageRange
    monthly_write_request_units: MonthlyUsageRange
    monthly_storage_gb_month: MonthlyUsageRange
    monthly_pitr_storage_gb_month: MonthlyUsageRange

    @model_validator(mode="after")
    def validate_usage_bounds(self) -> DynamoDbTablePricingUsageAssumptions:
        if (
            self.monthly_read_request_units.maximum > 1_000_000_000_000
            or self.monthly_write_request_units.maximum > 1_000_000_000_000
            or self.monthly_storage_gb_month.maximum > 1_000_000_000
            or self.monthly_pitr_storage_gb_month.maximum > 1_000_000_000
        ):
            raise ValueError("monthly DynamoDB usage exceeds the supported bound")
        return self


class DynamoDbPricingUsageAssumptions(BaseModel):
    """Strict monthly cost quantities keyed by exact planned table address."""

    model_config = ConfigDict(extra="forbid", strict=True)

    tables: dict[str, DynamoDbTablePricingUsageAssumptions] = Field(
        min_length=1, max_length=40
    )

    @model_validator(mode="after")
    def validate_table_addresses(self) -> DynamoDbPricingUsageAssumptions:
        pattern = re.compile(
            r"^(?:module\.[A-Za-z0-9_-]+(?:\[(?:[0-9]+|\"[^\"\n]{1,64}\")\])?\.)*"
            r"aws_dynamodb_table\.[A-Za-z0-9_-]+(?:\[(?:[0-9]+|\"[^\"\n]{1,64}\")\])?$"
        )
        if any(not pattern.fullmatch(address) for address in self.tables):
            raise ValueError("DynamoDB usage assumption has an invalid table address")
        return self


class NatGatewayPricingUsageAssumptions(BaseModel):
    """Monthly billable quantities for one exact planned public NAT gateway."""

    model_config = ConfigDict(extra="forbid", strict=True)

    monthly_available_hours: MonthlyUsageRange
    monthly_data_processed_gb: MonthlyUsageRange
    monthly_internet_egress_gb: MonthlyUsageRange
    monthly_cross_az_payload_gb: MonthlyUsageRange

    @model_validator(mode="after")
    def validate_bounds(self) -> NatGatewayPricingUsageAssumptions:
        if self.monthly_available_hours.maximum > 744:
            raise ValueError("monthly NAT Gateway hours exceed the supported month bound")
        if any(
            value.maximum > 500_000
            for value in (
                self.monthly_data_processed_gb,
                self.monthly_internet_egress_gb,
                self.monthly_cross_az_payload_gb,
            )
        ):
            raise ValueError("monthly NAT Gateway transfer usage exceeds the supported bound")
        if (
            self.monthly_internet_egress_gb.minimum > self.monthly_data_processed_gb.minimum
            or self.monthly_internet_egress_gb.maximum > self.monthly_data_processed_gb.maximum
            or self.monthly_cross_az_payload_gb.minimum > self.monthly_data_processed_gb.minimum
            or self.monthly_cross_az_payload_gb.maximum > self.monthly_data_processed_gb.maximum
        ):
            raise ValueError("NAT Gateway egress and cross-AZ usage cannot exceed processed data")
        return self


class InterfaceVpcEndpointPricingUsageAssumptions(BaseModel):
    """Monthly billable usage for one exact planned interface endpoint."""

    model_config = ConfigDict(extra="forbid", strict=True)

    # AWS bills each partial endpoint-hour as a full hour; callers provide
    # already-rounded billed hours for this endpoint in each selected AZ.
    monthly_billed_hours_per_az: MonthlyUsageRange
    monthly_data_processed_gb: MonthlyUsageRange

    @model_validator(mode="after")
    def validate_bounds(self) -> InterfaceVpcEndpointPricingUsageAssumptions:
        if self.monthly_billed_hours_per_az.maximum > 744:
            raise ValueError("monthly interface endpoint hours exceed the supported month bound")
        if self.monthly_billed_hours_per_az.minimum < 1:
            raise ValueError("monthly interface endpoint billed hours must include one provisioned hour")
        if self.monthly_data_processed_gb.maximum > 500_000:
            raise ValueError("monthly interface endpoint data exceeds the supported bound")
        return self


class VpcPricingUsageAssumptions(BaseModel):
    """Explicit usage bounds keyed by exact planned VPC resource address."""

    model_config = ConfigDict(extra="forbid", strict=True)

    nat_gateways: dict[str, NatGatewayPricingUsageAssumptions] = Field(
        default_factory=dict, max_length=10
    )
    interface_endpoints: dict[str, InterfaceVpcEndpointPricingUsageAssumptions] | None = Field(
        default=None, max_length=20
    )

    @model_validator(mode="after")
    def validate_nat_addresses(self) -> VpcPricingUsageAssumptions:
        nat_pattern = re.compile(
            r"^(?:module\.[A-Za-z0-9_-]+(?:\[(?:[0-9]+|\"[^\"\n]{1,64}\")\])?\.)*"
            r"aws_nat_gateway\.[A-Za-z0-9_-]+(?:\[(?:[0-9]+|\"[^\"\n]{1,64}\")\])?$"
        )
        endpoint_pattern = re.compile(
            r"^(?:module\.[A-Za-z0-9_-]+(?:\[(?:[0-9]+|\"[^\"\n]{1,64}\")\])?\.)*"
            r"aws_vpc_endpoint\.[A-Za-z0-9_-]+(?:\[(?:[0-9]+|\"[^\"\n]{1,64}\")\])?$"
        )
        if any(not nat_pattern.fullmatch(address) for address in self.nat_gateways):
            raise ValueError("VPC usage assumption has an invalid NAT Gateway address")
        if self.interface_endpoints is not None and any(
            not endpoint_pattern.fullmatch(address) for address in self.interface_endpoints
        ):
            raise ValueError("VPC usage assumption has an invalid interface endpoint address")
        if not self.nat_gateways and not self.interface_endpoints:
            raise ValueError("VPC pricing usage assumptions must cover a planned resource")
        return self


class BatchCloudWatchLogPricingUsageAssumptions(BaseModel):
    """Customer-declared CloudWatch Logs usage for one Batch job definition."""

    model_config = ConfigDict(extra="forbid", strict=True)

    monthly_ingested_gb: MonthlyUsageRange
    monthly_retained_gb_month: MonthlyUsageRange

    @model_validator(mode="after")
    def validate_log_bounds(self) -> BatchCloudWatchLogPricingUsageAssumptions:
        if (
            self.monthly_ingested_gb.maximum > 500_000
            or self.monthly_retained_gb_month.maximum > 500_000
        ):
            raise ValueError("monthly Batch CloudWatch Logs usage exceeds the supported bound")
        return self


class EcrRepositoryStoragePricingUsageAssumptions(BaseModel):
    """Customer-declared monthly standard-tier storage for one ECR repository."""

    model_config = ConfigDict(extra="forbid", strict=True)

    monthly_stored_gb: MonthlyUsageRange

    @model_validator(mode="after")
    def validate_storage_bounds(self) -> EcrRepositoryStoragePricingUsageAssumptions:
        if self.monthly_stored_gb.maximum > 500_000:
            raise ValueError("monthly ECR storage exceeds the supported bound")
        return self


class EcrPricingUsageAssumptions(BaseModel):
    """Usage bounds keyed by exact planned private ECR repository address."""

    model_config = ConfigDict(extra="forbid", strict=True)

    repositories: dict[str, EcrRepositoryStoragePricingUsageAssumptions] = Field(
        min_length=1, max_length=20
    )

    @model_validator(mode="after")
    def validate_repository_addresses(self) -> EcrPricingUsageAssumptions:
        pattern = re.compile(
            r"^(?:module\.[A-Za-z0-9_-]+(?:\[(?:[0-9]+|\"[^\"\n]{1,64}\")\])?\.)*"
            r"aws_ecr_repository\.[A-Za-z0-9_-]+(?:\[(?:[0-9]+|\"[^\"\n]{1,64}\")\])?$"
        )
        if any(not pattern.fullmatch(address) for address in self.repositories):
            raise ValueError("ECR usage assumption has an invalid repository address")
        return self


class BatchJobMonthlyPricingUsageAssumptions(BaseModel):
    """Customer-declared Batch job count, compute, address, and log usage."""

    model_config = ConfigDict(extra="forbid", strict=True)

    monthly_jobs: MonthlyUsageRange
    average_billed_runtime_seconds: MonthlyUsageRange
    average_public_ipv4_address_seconds_per_attempt: MonthlyUsageRange | None = None
    maximum_attempts_per_job: int | None = Field(default=None, ge=1, le=10)
    cloudwatch_logs: BatchCloudWatchLogPricingUsageAssumptions | None = None

    @model_validator(mode="after")
    def validate_batch_bounds(self) -> BatchJobMonthlyPricingUsageAssumptions:
        if self.monthly_jobs.maximum > 100_000_000:
            raise ValueError("monthly Batch job count exceeds the supported bound")
        if self.average_billed_runtime_seconds.maximum > 2_592_000:
            raise ValueError("Batch job runtime exceeds the supported monthly bound")
        if (
            self.average_public_ipv4_address_seconds_per_attempt is not None
            and self.average_public_ipv4_address_seconds_per_attempt.maximum > 2_592_000
        ):
            raise ValueError("Batch public IPv4 address duration exceeds the supported bound")
        return self


class BatchPricingUsageAssumptions(BaseModel):
    """Usage bounds keyed by exact planned AWS Batch job-definition address."""

    model_config = ConfigDict(extra="forbid", strict=True)

    jobs: dict[str, BatchJobMonthlyPricingUsageAssumptions] = Field(
        min_length=1, max_length=20
    )

    @model_validator(mode="after")
    def validate_job_addresses(self) -> BatchPricingUsageAssumptions:
        pattern = re.compile(
            r"^(?:module\.[A-Za-z0-9_-]+(?:\[(?:[0-9]+|\"[^\"\n]{1,64}\")\])?\.)*"
            r"aws_batch_job_definition\.[A-Za-z0-9_-]+(?:\[(?:[0-9]+|\"[^\"\n]{1,64}\")\])?$"
        )
        if any(not pattern.fullmatch(address) for address in self.jobs):
            raise ValueError("Batch usage assumption has an invalid job-definition address")
        return self


class EcsExpressPricingUsageAssumptions(BaseModel):
    """Bounded monthly quantities for one ECS Express service and its hidden resources."""

    model_config = ConfigDict(extra="forbid", strict=True)

    # The pilot root's addresses, or the container blueprint's.
    service_address: Literal["aws_ecs_express_gateway_service.workload[0]", "aws_ecs_express_gateway_service.service"]
    log_group_address: Literal["aws_cloudwatch_log_group.workload", "aws_cloudwatch_log_group.service_logs"]
    monthly_task_starts: MonthlyUsageRange
    average_billed_task_runtime_seconds: MonthlyUsageRange
    average_task_public_ipv4_address_seconds: MonthlyUsageRange
    monthly_alb_billed_hours: MonthlyUsageRange
    monthly_alb_lcu_hours: MonthlyUsageRange
    monthly_alb_public_ipv4_address_seconds: MonthlyUsageRange
    cloudwatch_logs: BatchCloudWatchLogPricingUsageAssumptions
    monthly_internet_egress_gb: MonthlyUsageRange
    monthly_cross_az_transfer_gb: MonthlyUsageRange

    @model_validator(mode="after")
    def validate_usage_bounds(self) -> EcsExpressPricingUsageAssumptions:
        if self.monthly_task_starts.maximum < 1 or self.monthly_task_starts.maximum > 100_000:
            raise ValueError("ECS Express task-start usage is outside the supported bound")
        max_task_seconds = self.average_billed_task_runtime_seconds.maximum
        if max_task_seconds > 2_678_400:
            raise ValueError("ECS Express task runtime exceeds the supported monthly bound")
        if (
            self.average_task_public_ipv4_address_seconds.minimum
            != max(60, self.average_billed_task_runtime_seconds.minimum)
            or self.average_task_public_ipv4_address_seconds.maximum
            != max(60, max_task_seconds)
        ):
            raise ValueError("ECS Express task public IPv4 duration must cover its billed runtime")
        if (
            self.monthly_alb_billed_hours.minimum < 1
            or self.monthly_alb_billed_hours.maximum > 744
        ):
            raise ValueError("ECS Express ALB hours must fit within a calendar month")
        if self.monthly_alb_lcu_hours.maximum > 744_000_000:
            raise ValueError("ECS Express ALB LCU usage exceeds the supported bound")
        min_alb_ip_seconds = self.monthly_alb_billed_hours.minimum * 2 * 3_600
        required_max_alb_ip_seconds = self.monthly_alb_billed_hours.maximum * 2 * 3_600
        max_alb_ip_seconds = 2_678_400 * 100
        if (
            self.monthly_alb_public_ipv4_address_seconds.minimum < min_alb_ip_seconds
            or self.monthly_alb_public_ipv4_address_seconds.maximum < required_max_alb_ip_seconds
            or self.monthly_alb_public_ipv4_address_seconds.maximum > max_alb_ip_seconds
        ):
            raise ValueError("ECS Express ALB IPv4 usage must cover two AZ addresses within the supported bound")
        if any(
            value.maximum > 500_000
            for value in (
                self.monthly_internet_egress_gb,
                self.monthly_cross_az_transfer_gb,
            )
        ):
            raise ValueError("ECS Express transfer usage exceeds the supported bound")
        return self


class WorkloadSpec(BaseModel):
    workload_type: str
    source_repository: str | None = None
    cloud: str = "aws"
    data_classification: str = "unknown"
    average_rps: int | None = Field(default=None, ge=0)
    peak_rps: int | None = Field(default=None, ge=0)
    monthly_budget_usd: int | None = Field(default=None, ge=1)
    pricing_usage_assumptions: S3PricingUsageAssumptions | None = None
    sqs_pricing_usage_assumptions: SqsPricingUsageAssumptions | None = None
    rds_pricing_usage_assumptions: RdsPricingUsageAssumptions | None = None
    serverless_pricing_usage_assumptions: ServerlessPricingUsageAssumptions | None = None
    dynamodb_pricing_usage_assumptions: DynamoDbPricingUsageAssumptions | None = None
    vpc_pricing_usage_assumptions: VpcPricingUsageAssumptions | None = None
    batch_pricing_usage_assumptions: BatchPricingUsageAssumptions | None = None
    ecr_pricing_usage_assumptions: EcrPricingUsageAssumptions | None = None
    ecs_express_pricing_usage_assumptions: EcsExpressPricingUsageAssumptions | None = None
    environments: list[EnvironmentName] = Field(default_factory=list)
    availability_target: str | None = None
    region_constraints: list[str] = Field(default_factory=list)
    model_requirements: dict[str, Any] = Field(default_factory=dict)
    integration_requirements: list[str] = Field(default_factory=list)
    runtime: str | None = None
    containerized: bool | None = None
    event_driven: bool = False
    stateful: bool = False
    requires_private_connectivity: bool = False
    requires_kubernetes: bool = False
    requires_gpu: bool = False
    multi_service: bool = False
    execution_duration_minutes: int | None = Field(default=None, ge=1)
    # The customer asked for a virtual machine (EC2, host-level control) by name.
    requires_host_control: bool = False
    capability_requirements: list[str] = Field(default_factory=list, max_length=40)
    recovery_requirements: RecoveryRequirement | None = None
    existing_approved_resources: list[str] = Field(default_factory=list)
    repository_analysis: dict[str, Any] = Field(default_factory=dict)
    field_status: dict[str, str] = Field(default_factory=dict)
    unknowns: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    provenance: dict[str, str] = Field(default_factory=dict)


class MaterialQuestion(BaseModel):
    field: str
    question: str
    reason: str


class IntentInterpretation(BaseModel):
    spec: WorkloadSpec | None
    questions: list[MaterialQuestion] = Field(default_factory=list)
    model_metadata: dict[str, Any] | None = None
    request_scope: IntentScope = IntentScope.INFRASTRUCTURE


class ArchitectureComponent(BaseModel):
    name: str
    purpose: str
    service: str
    private: bool = True


class ModuleInputBinding(BaseModel):
    """Reference one declared output to one declared input without carrying values."""

    model_config = ConfigDict(extra="forbid")

    input_name: str
    source_instance_id: str
    source_output: str


class ModulePort(BaseModel):
    name: str
    value_type: Literal[
        "resource_name", "aws_arn", "aws_queue_url", "secret_reference", "https_url"
    ]
    secret_reference_only: bool = False


class ArchitectureModule(BaseModel):
    """One selected internal building block in a composed architecture.

    Modules are an internal product boundary.  They are deliberately not an
    AWS-service picker exposed to customers.
    """

    identifier: str
    instance_id: str | None = None
    display_name: str
    purpose: str
    stage: str
    services: list[str]
    depends_on: list[str] = Field(default_factory=list)
    input_bindings: list[ModuleInputBinding] = Field(default_factory=list)
    execution_supported: bool = False


class ModuleContract(BaseModel):
    """Versioned internal desired-state boundary for a selected module."""

    module_id: str
    version: str
    resources: list[str]
    policy_controls: list[str]
    observation: list[str]
    destroy_supported: bool = False
    inputs: list[ModulePort] = Field(default_factory=list)
    outputs: list[ModulePort] = Field(default_factory=list)


class ModuleExecutionContract(BaseModel):
    module_id: str
    execution_state: str
    prerequisites: list[str]
    health_evidence: list[str]
    rollback_strategy: str
    destroy_strategy: str


class OperationalReadiness(BaseModel):
    cost_evidence_state: str
    quota_evidence_state: str
    health_checks: list[str]
    incident_controls: list[str]
    recovery_controls: list[str]


class CommercialReadiness(BaseModel):
    onboarding: list[str]
    support: list[str]
    entitlement_state: str
    billing_boundary: str


class CostRange(BaseModel):
    currency: str = "USD"
    monthly_low: int
    monthly_high: int
    assumptions: list[str]
    catalog_version: str
    estimated_at: datetime


class CostComponent(BaseModel):
    category: str
    monthly_low: int
    monthly_high: int
    reason: str


class MonitoringSpecification(BaseModel):
    # What every blueprint deploys: CloudWatch, and DavDeploy's own operations view.
    metrics_backend: str = "Amazon CloudWatch metrics, logs and alarms"
    dashboard: str = "DavDeploy operations view"
    scrape_targets: list[str]
    baseline_dashboard: str
    access_boundary: str
    coverage: list[str]
    limitations: list[str]
    cost_assumption: str


class ArchitectureCandidate(BaseModel):
    candidate_id: str
    candidate_class: CandidateClass
    display_name: str
    provider: str = "aws"
    region: str
    components: list[ArchitectureComponent]
    cost_estimate: CostRange
    cost_components: list[CostComponent]
    operational_complexity: int = Field(ge=1, le=5)
    complexity_reasons: list[str]
    satisfies: list[str]
    rejected_reasons: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    existing_resources_reused: list[str] = Field(default_factory=list)
    new_resources_required: list[str] = Field(default_factory=list)
    valid: bool = True
    upgrade_triggers: list[str] = Field(default_factory=list)


class ArchitecturePlan(BaseModel):
    profile: str
    cloud: str = "aws"
    region: str
    components: list[ArchitectureComponent]
    modules: list[ArchitectureModule] = Field(default_factory=list)
    module_contracts: list[ModuleContract] = Field(default_factory=list)
    module_execution: list[ModuleExecutionContract] = Field(default_factory=list)
    operational_readiness: OperationalReadiness | None = None
    commercial_readiness: CommercialReadiness | None = None
    dependencies: list[str]
    assumptions: list[str]
    security_controls: list[str]
    cost_estimate: CostRange
    cost_components: list[CostComponent] = Field(default_factory=list)
    observability: MonitoringSpecification
    estimated_capacity: str
    risks: list[str]
    alternatives: list[str]
    operational_characteristics: list[str]
    rollback_strategy: str
    execution_steps: list[str]
    selected_candidate_id: str | None = None
    candidates: list[ArchitectureCandidate] = Field(default_factory=list)
    complexity_score: int | None = Field(default=None, ge=1, le=5)
    recommendation_reason: str | None = None
    simplest_viable_explanation: str | None = None
    existing_resources_reused: list[str] = Field(default_factory=list)
    new_resources_required: list[str] = Field(default_factory=list)
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)
    evidence_limitations: list[str] = Field(default_factory=list)


class TelemetryEvidence(BaseModel):
    """A bounded, explainable telemetry snapshot for the local Day-2 fixture."""

    source: str
    captured_at: datetime
    p95_latency_ms: int = Field(ge=0)
    queue_time_ms: int = Field(ge=0)
    utilization_percent: int = Field(ge=0, le=100)
    current_min_replicas: int = Field(ge=1)


class OptimizationRecommendation(BaseModel):
    recommendation_id: str
    diagnosis: str
    evidence: TelemetryEvidence
    proposed_change: dict[str, Any]
    estimated_monthly_cost_delta: CostRange
    risk: str
    rollback: str
    assumptions: list[str]
    requires_approval: bool
    execution_boundary: str


class IntentRequest(BaseModel):
    project_id: str
    prompt: str = Field(min_length=20, max_length=10_000)
    source_repository: str | None = None
    cloud_connection_id: str | None = None
    idempotency_key: str = Field(min_length=8, max_length=128)


class ProjectRequest(BaseModel):
    name: str = Field(
        min_length=3,
        max_length=64,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9 .,'()&-]{2,63}$",
    )
    repository_url: HttpUrl | None = None
    repository_branch: str | None = Field(default=None, pattern=r"^[A-Za-z0-9._/-]{1,255}$")


class CloudConnectionRequest(BaseModel):
    display_name: str = Field(min_length=3, max_length=100)
    provider: str = Field(default="aws", pattern=r"^aws$")
    connection_mode: str = Field(default="byoc_role_contract", pattern=r"^byoc_role_contract$")


class AwsQuickCreateRequest(BaseModel):
    account_id: str = Field(pattern=r"^[0-9]{12}$")
    access_mode: str = Field(
        default="discovery",
        pattern=r"^(connect|discovery|plan-only|administrator-pilot|nova-apply)$",
    )
    acknowledge_administrator_access: bool = False
    acknowledge_nova_apply_role_setup: bool = False


class AppHealthPathRequest(BaseModel):
    """The path the load balancer's health check requests; null returns to the image's own."""

    health_path: str | None = Field(default=None, max_length=128)


class PushDeployRequest(BaseModel):
    """Deploy on push. ``auto_apply`` is the caller's standing approval of plans that only
    replace the image or settings; ``rotate_secret`` issues a new webhook URL and secret."""

    model_config = ConfigDict(extra="forbid")

    auto_apply: bool = False
    rotate_secret: bool = False


class AppVariablesRequest(BaseModel):
    """The project's plain environment variables (not secrets: they appear in plans and state)."""

    variables: dict[str, str] = Field(default_factory=dict, max_length=50)


class AppSecretRequest(BaseModel):
    """A secret's value, written straight to Secrets Manager in the project's AWS account."""

    value: str = Field(min_length=1, max_length=16384, repr=False)


class SpendLimitRequest(BaseModel):
    """A project's monthly spend limit, and the addresses AWS Budgets emails."""

    monthly_limit_usd: int = Field(ge=1, le=1_000_000)
    alert_emails: list[str] = Field(min_length=1, max_length=10)


class AwsExistingRoleRequest(BaseModel):
    account_id: str = Field(pattern=r"^[0-9]{12}$")
    discovery_role_arn: str = Field(pattern=r"^arn:aws:iam::[0-9]{12}:role/.+$")
    execution_role_arn: str | None = Field(
        default=None, pattern=r"^arn:aws:iam::[0-9]{12}:role/.+$"
    )


class AwsConnectionVerificationRequest(BaseModel):
    region: str = Field(default="us-east-1", pattern=r"^[a-z]{2}-[a-z]+-\d$")


class CloudInventorySnapshotRequest(BaseModel):
    """Credential-free discovery result received from the trusted discovery worker."""

    region: str = Field(pattern=r"^[a-z]{2}-[a-z]+-\d$")
    provenance: str = Field(min_length=3, max_length=80)
    captured_at: datetime
    snapshot: dict[str, Any]


class ApprovalRequest(BaseModel):
    plan_hash: str = Field(min_length=64, max_length=64)


class GeneratedPlanArtifactApprovalRequest(BaseModel):
    """Human approval binds one immutable generated-plan manifest digest."""

    manifest_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class GeneratedPlanApplyRequest(BaseModel):
    """Start one approved exact plan; a teardown also says whether to keep the database's final snapshot."""

    manifest_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    # RETAIN (the default) keeps a final snapshot of a deleted database, billed
    # until the customer deletes it; DISCARD deletes the database without one.
    database_final_snapshot: Literal["RETAIN", "DISCARD"] = "RETAIN"


class GeneratedPlanRunRequest(BaseModel):
    """Request a generated plan for one exact immutable customer revision.

    ``mode="destroy"`` plans the removal of what an earlier apply of this
    revision created, through the same review, preflight and approval.
    """

    content_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    mode: Literal["apply", "destroy"] = "apply"


class TerraformStateCredentialRequest(BaseModel):
    """Only a durable run ID is sent; CodeBuild identity comes from SigV4."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(pattern=r"^[0-9a-f-]{36}$")


class NovaPlanCredentialRequest(BaseModel):
    """Only a durable run ID is caller-provided; build identity comes from SigV4."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(pattern=r"^[0-9a-f-]{36}$")


class NovaApplyCredentialRequest(BaseModel):
    """Only a durable apply run ID is caller-provided; build identity comes from SigV4.

    ``purpose="health"`` asks for gate 5 probe credentials bound to the one
    applied API, which the broker confirms carries the tenant's project tag.
    """

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(pattern=r"^[0-9a-f-]{36}$")
    purpose: Literal["apply", "health"] = "apply"
    api_id: str | None = Field(default=None, pattern=r"^[a-z0-9]{10}$")

    @model_validator(mode="after")
    def _health_names_one_api(self) -> NovaApplyCredentialRequest:
        if (self.purpose == "health") != (self.api_id is not None):
            raise ValueError("health credentials name exactly one applied API")
        return self


class NovaApplyInputRequest(BaseModel):
    """Only a durable apply run ID is caller-provided; build identity comes from SigV4."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(pattern=r"^[0-9a-f-]{36}$")


class GeneratedPlanInputReconciliationRequest(BaseModel):
    """Resolve only an ambiguous S3 input-stage attempt before any build starts."""

    abandon_attempt: bool = False


class GeneratedPlanGenerationReconciliationRequest(BaseModel):
    """Require explicit confirmation before abandoning an uncertain or pre-call attempt."""

    abandon_attempt: Literal[True]


class InfrastructurePlanDecisionRequest(BaseModel):
    decision: InfrastructurePlanDecision
    content_digest: str = Field(min_length=64, max_length=64)
    reason: str | None = Field(default=None, max_length=2_000)


class DesiredStatePublicationRequest(BaseModel):
    content_digest: str = Field(min_length=64, max_length=64)


class DesiredStatePublicationStateRequest(BaseModel):
    content_digest: str = Field(min_length=64, max_length=64)
    state: str = Field(pattern=r"^(CHECKS_PENDING|CHECKS_PASSED|CLOSED)$")


class TerraformPlanRenderRequest(BaseModel):
    content_digest: str = Field(min_length=64, max_length=64)


class CloudReadinessPreflightRequest(BaseModel):
    content_digest: str = Field(min_length=64, max_length=64)
    expected_account_id: str | None = Field(default=None, pattern=r"^[0-9]{12}$")
    allowed_regions: list[str] = Field(default_factory=lambda: ["us-east-1"], max_length=20)
    required_tags: dict[str, str] = Field(default_factory=dict, max_length=20)
    budget_ceiling_usd: int | None = Field(default=None, ge=1)
    execution_mode: str = Field(default="DRY_RUN_ONLY", pattern=r"^(DRY_RUN_ONLY|PLAN_ONLY)$")
    require_reviewed_pr: bool = True
    runtime_identity_configured: bool = False


class TerraformPlanReviewRequest(BaseModel):
    content_digest: str = Field(min_length=64, max_length=64)
    preflight_id: str | None = None
    expected_account_id: str | None = Field(default=None, pattern=r"^[0-9]{12}$")
    expected_region: str | None = Field(default=None, pattern=r"^[a-z]{2}-[a-z]+-\d$")
    mode: str = Field(
        default="LOCAL_CONTRACT_ONLY",
        pattern=r"^(LOCAL_CONTRACT_ONLY|AUTHENTICATED_TERRAFORM_PLAN|AUTHENTICATED_TERRAFORM_DESTROY_PLAN)$",
    )
    allow_cloud_plan: bool = False


class CloudExecutionRunRequest(BaseModel):
    content_digest: str = Field(min_length=64, max_length=64)
    terraform_render_id: str | None = None
    preflight_id: str | None = None
    terraform_plan_review_id: str | None = None
    expected_account_id: str | None = Field(default=None, pattern=r"^[0-9]{12}$")
    expected_region: str | None = Field(default=None, pattern=r"^[a-z]{2}-[a-z]+-\d$")
    mode: str = Field(
        default="GUARDED_CLOUD_EXECUTION",
        pattern=r"^(GUARDED_CLOUD_EXECUTION|AUTHENTICATED_APP_RUNNER_APPLY|AUTHENTICATED_APP_RUNNER_DESTROY|AUTHENTICATED_APP_RUNNER_IMAGE_BUILD|AUTHENTICATED_SERVERLESS_CERTIFICATION)$",
    )
    confirmation: str | None = None
    serverless_operation: str | None = Field(
        default=None,
        pattern=r"^(build-artifact|plan|apply-saved-plan|health|destroy-plan|destroy-saved-plan|verify-cleanup)$",
    )
    prior_run_id: str | None = Field(default=None, min_length=1, max_length=36)
    source_commit: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{40}$")


class CloudExecutionExecuteRequest(BaseModel):
    content_digest: str = Field(min_length=64, max_length=64)
    confirmation: str = Field(min_length=1, max_length=80)


class InfrastructurePlanRevisionRequest(BaseModel):
    """New customer-plan draft content. The preceding revision is never edited."""

    content: dict[str, Any]


class InfrastructurePlanConstraintUpdateRequest(BaseModel):
    """User-editable planning constraints for a new draft revision."""

    model_config = ConfigDict(extra="forbid")

    monthly_budget_usd: int | None = Field(default=None, ge=1)
    region: str | None = Field(default=None, pattern=r"^[a-z]{2}-[a-z]+-\d$")
    environment: list[EnvironmentName] | None = None
    data_classification: str | None = Field(default=None, pattern=r"^(public|internal|restricted)$")
    availability_target: str | None = Field(default=None, pattern=r"^99\\.(9|99)%$")
    workload_type: str | None = Field(default=None, min_length=2, max_length=80)
    public_access: bool | None = None
    accepted_assumptions: list[str] = Field(default_factory=list, max_length=20)
    rejected_assumptions: list[str] = Field(default_factory=list, max_length=20)
    pricing_usage_assumptions: S3PricingUsageAssumptions | None = None
    sqs_pricing_usage_assumptions: SqsPricingUsageAssumptions | None = None
    rds_pricing_usage_assumptions: RdsPricingUsageAssumptions | None = None
    serverless_pricing_usage_assumptions: ServerlessPricingUsageAssumptions | None = None
    dynamodb_pricing_usage_assumptions: DynamoDbPricingUsageAssumptions | None = None
    vpc_pricing_usage_assumptions: VpcPricingUsageAssumptions | None = None
    batch_pricing_usage_assumptions: BatchPricingUsageAssumptions | None = None
    ecr_pricing_usage_assumptions: EcrPricingUsageAssumptions | None = None
    ecs_express_pricing_usage_assumptions: EcsExpressPricingUsageAssumptions | None = None
    # The service's or static website's own hostname, such as www.example.com; "" removes it.
    custom_domain: str | None = Field(default=None, max_length=253)
    # A serverless API's Amazon Bedrock model (inference profile id); "" removes it.
    model_access: str | None = Field(default=None, max_length=100)


class LocalLoginRequest(BaseModel):
    username: str = Field(min_length=2, max_length=80)


class OnboardingRequest(BaseModel):
    workspace_name: str = Field(min_length=2, max_length=100)
    invitation_token: str | None = Field(default=None, min_length=16, max_length=160)


class InvitationRequest(BaseModel):
    email: str = Field(min_length=3, max_length=240)
    role: str = Field(default="developer", pattern=r"^(developer|operator|administrator)$")


class ApiCredentialRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    scopes: list[str] = Field(default_factory=lambda: ["read"], max_length=12)


class PlanCommentRequest(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


class BlogPostRequest(BaseModel):
    slug: str = Field(min_length=3, max_length=120, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    title: str = Field(min_length=3, max_length=180)
    summary: str = Field(min_length=12, max_length=360)
    body: str = Field(min_length=1, max_length=40_000)
    state: str = Field(default="DRAFT", pattern=r"^(DRAFT|PUBLISHED)$")


class BlogCommentRequest(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


class SupportDeploymentReference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["cloud_execution_run", "generated_plan_apply_run"]
    id: str = Field(pattern=r"^[0-9a-fA-F-]{36}$")


class SupportTicketRequest(BaseModel):
    subject: str = Field(min_length=3, max_length=160)
    body: str = Field(min_length=1, max_length=8000)
    deployment_reference: SupportDeploymentReference | None = None


class SupportTicketStateRequest(BaseModel):
    state: str = Field(pattern=r"^(OPEN|IN_PROGRESS|RESOLVED|CLOSED)$")


class DataLifecycleRequestBody(BaseModel):
    request_type: str = Field(pattern=r"^(EXPORT|DELETE)$")


class DataLifecycleDeleteConfirmationBody(BaseModel):
    confirmation_phrase: str = Field(min_length=1, max_length=220)


class MembershipRoleRequest(BaseModel):
    role: str = Field(pattern=r"^(developer|operator|administrator)$")


class SubscriptionRequest(BaseModel):
    plan_name: str = Field(min_length=2, max_length=80)
    state: str = Field(default="ACTIVE", pattern=r"^(TRIAL|ACTIVE|PAST_DUE|CANCELED)$")
    limits: dict[str, int] = Field(default_factory=dict, max_length=20)
