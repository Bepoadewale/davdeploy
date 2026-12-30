"""Typed boundary for untrusted Nova infrastructure proposals.

This contract does not authorize Terraform execution.
"""

from __future__ import annotations

import json
import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, model_serializer, model_validator

GENERATED_OUTPUT_PATH_PATTERN = (
    r"^[a-z][a-z0-9_]{0,62}(?:\[0\])?(?:\.[a-z][a-z0-9_]{0,62}(?:\[0\])?)*$"
)



def _names_a_secret(resource_type: str, normalized: str, parent_key: str | None, value: Any) -> bool:
    """A typed ECS secret list, or a DavDeploy application secret's ARN: references, not values."""
    from davdeploy.app_settings import parse_secret_arn

    return (isinstance(value, str) and parse_secret_arn(value) is not None) or _is_typed_ecs_secret_list(
        resource_type, normalized, parent_key, value)


def _is_typed_ecs_secret_list(resource_type: str, normalized: str, parent_key: str | None, value: Any) -> bool:
    """ECS injects a container's secrets at task start; each must name a typed secret reference
    or a DavDeploy application secret's ARN (never a value)."""
    if normalized != "secret" or resource_type != "aws_ecs_express_gateway_service" or (
        parent_key != "primary_container" or not isinstance(value, list) or not value
    ):
        return False
    for item in value:
        if not isinstance(item, dict) or set(item) != {"name", "value_from"}:
            return False
        reference = item["value_from"]
        if isinstance(reference, str):
            # The customer's own application secret, by the ARN DavDeploy stored it under.
            from davdeploy.app_settings import parse_secret_arn

            parsed = parse_secret_arn(reference)
            if parsed is None or parsed["name"] != item["name"]:
                return False
            continue
        if not isinstance(reference, dict) or reference.get("kind") != "resource_reference":
            return False
        if ResourceReference.model_validate(reference).value_type != "secret_reference":
            return False
    return True


def _validate_generated_resource_tags(
    resource_type: str,
    arguments: dict[str, Any],
    *,
    untrusted_model_output: bool,
) -> None:
    """Permit only the compiler-owned runtime-capability tags on trusted resources."""
    proposed_tags = arguments.get("tags")
    if not isinstance(proposed_tags, dict) or not any(
        isinstance(key, str) and key.casefold().startswith("davdeploy")
        for key in proposed_tags
    ):
        return
    allowed_runtime_tags = {
        ("DavDeployRuntimeCapability", "polly-synthesize-speech"),
        ("DavDeployPrivateUploads", "true"),
    }
    allowed_runtime_tag = (
        resource_type == "aws_iam_role"
        and not untrusted_model_output
        and all((key, value) in allowed_runtime_tags for key, value in proposed_tags.items())
    )
    if not allowed_runtime_tag:
        raise ValueError("generated arguments cannot set reserved DavDeploy ownership tags")

class StrictContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class IncompatibleHealthTargetError(ValueError):
    """Safe metadata for a rejected health target, without exposing proposal values."""

    def __init__(self, assertion_kind: str, resource_type: str) -> None:
        super().__init__("health assertion target resource type is incompatible")
        self.assertion_kind = assertion_kind
        self.resource_type = resource_type


SECRET_REFERENCE_LOCATION_CATEGORIES = frozenset(
    {
        "non_lambda_resource",
        "lambda_environment_variable_name",
        "lambda_other_argument",
    }
)
CREDENTIAL_VALUE_CATEGORIES = frozenset(
    {
        "password_field",
        "secret_field",
        "token_field",
        "credential_field",
        "authorization_field",
        "sensitive_field",
    }
)


class InvalidCredentialValueError(ValueError):
    """Fixed metadata for a rejected credential-like field; never stores its name or value."""

    def __init__(self, resource_type: str, category: str) -> None:
        super().__init__("credential and secret fields must use a typed secret_reference")
        self.resource_type = resource_type
        self.category = category


class InvalidSecretReferenceLocationError(ValueError):
    """Safe destination metadata for a rejected secret reference."""

    def __init__(self, resource_type: str, location: str) -> None:
        super().__init__(
            "secret_reference values may only populate a supported secret ARN binding or a validated RDS secret grant"
        )
        self.resource_type = resource_type
        self.location = location


class ResourceReference(StrictContract):
    kind: str = Field(pattern=r"^resource_reference$")
    resource_id: str = Field(pattern=r"^[a-z][a-z0-9-]{0,23}$")
    output_name: str = Field(pattern=GENERATED_OUTPUT_PATH_PATTERN)
    value_type: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")


class GeneratedOutput(StrictContract):
    name: str = Field(pattern=GENERATED_OUTPUT_PATH_PATTERN)
    value_type: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    sensitive: bool = False


class RdsManagedSecretAccess(StrictContract):
    """One supported, model-inexpressible grant for an RDS-managed secret."""

    kind: Literal["rds_managed_secret_access"]
    secret_reference: ResourceReference


class GeneratedResource(StrictContract):
    resource_id: str = Field(pattern=r"^[a-z][a-z0-9-]{0,23}$")
    resource_type: str = Field(pattern=r"^aws_[a-z0-9_]{2,120}$")
    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,62}$")
    arguments: dict[str, Any]
    depends_on: tuple[str, ...] = ()
    outputs: tuple[GeneratedOutput, ...] = ()
    rationale: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def validate_arguments_and_outputs(self, info: ValidationInfo) -> GeneratedResource:
        names = [output.name for output in self.outputs]
        if len(names) != len(set(names)):
            raise ValueError("generated output names must be unique")
        for output in self.outputs:
            if output.value_type == "secret_reference" and not _is_supported_secret_output(
                self, output.name
            ):
                raise ValueError(
                    "secret_reference outputs must identify an RDS-managed master secret ARN"
                )
        for path, _reference in _secret_reference_paths(self.arguments):
            if not _is_supported_secret_reference_location(self.resource_type, path, self.arguments):
                raise InvalidSecretReferenceLocationError(
                    self.resource_type,
                    _secret_reference_location_category(self.resource_type, path),
                )
        forbidden = {
            "provider", "provisioner", "connection", "access_key",
            "secret_key", "session_token", "private_key", "password",
            "user_data", "backend", "required_providers",
        }

        def is_secret_value_field(
            key: str, value: Any, *, parent_key: str | None = None
        ) -> bool:
            """Recognize credential values without mistaking policy controls for them."""
            normalized = "".join(character for character in key.casefold() if character.isalnum())
            normalized_parent = (
                "".join(character for character in parent_key.casefold() if character.isalnum())
                if parent_key is not None
                else None
            )
            if type(value) is bool or _names_a_secret(self.resource_type, normalized, parent_key, value):
                return False
            if normalized in {
                "passwordpolicy",
                "softwaretokenmfaconfiguration",
                "tokenvalidityunits",
            }:
                return False
            if (
                normalized == "httptokens"
                and isinstance(value, str)
                and (
                    value.casefold() in {"optional", "required"}
                    or (
                        self.resource_type == "aws_ec2_instance_metadata_defaults"
                        and parent_key is None
                        and value.casefold() == "no_preference"
                    )
                )
            ):
                return False
            if normalized_parent == "tokenvalidityunits" and normalized in {
                "accesstoken",
                "idtoken",
                "refreshtoken",
            }:
                return False
            if isinstance(value, (int, float)) and normalized.endswith(
                ("validity", "validitydays", "validityminutes", "validityseconds")
            ):
                return False
            return any(
                marker in normalized
                for marker in (
                    "password",
                    "passwd",
                    "secret",
                    "credential",
                    "apikey",
                    "token",
                    "accesstoken",
                    "refreshtoken",
                    "idtoken",
                    "authtoken",
                    "sessiontoken",
                    "privatekey",
                    "accesskey",
                    "bearertoken",
                )
            ) or normalized in {"authorization", "proxyauthorization", "httpauthorization"}

        def is_secret_reference(value: Any) -> bool:
            if not isinstance(value, dict) or value.get("kind") != "resource_reference":
                return False
            reference = ResourceReference.model_validate(value)
            return reference.value_type == "secret_reference"

        def credential_value_category(key: str) -> str:
            normalized = "".join(character for character in key.casefold() if character.isalnum())
            if "password" in normalized or "passwd" in normalized:
                return "password_field"
            if "secret" in normalized:
                return "secret_field"
            if any(marker in normalized for marker in ("token", "apikey")):
                return "token_field"
            if any(marker in normalized for marker in ("credential", "accesskey", "privatekey")):
                return "credential_field"
            if normalized in {"authorization", "proxyauthorization", "httpauthorization"}:
                return "authorization_field"
            return "sensitive_field"

        def visit(value: Any, *, parent_key: str | None = None) -> None:
            if isinstance(value, str) and any(
                marker in value.lower()
                for marker in (chr(36) + "{", "%{", "file(", "templatefile(")
            ):
                raise ValueError("model-authored Terraform expressions are forbidden")
            if isinstance(value, dict):
                for key, child in value.items():
                    if not isinstance(key, str) or key.casefold() in forbidden:
                        raise ValueError("generated arguments contain a forbidden field")
                    if is_secret_value_field(key, child, parent_key=parent_key) and not is_secret_reference(child):
                        raise InvalidCredentialValueError(
                            self.resource_type, credential_value_category(key)
                        )
                    if isinstance(child, dict) and child.get("kind") == "resource_reference":
                        ResourceReference.model_validate(child)
                    visit(child, parent_key=key)

                # Terraform commonly represents environment variables as
                # {name: "API_TOKEN", value: ...}. Their generic `value` key
                # otherwise hides the sensitive meaning from the key check.
                variable_name = value.get("name")
                if (
                    isinstance(variable_name, str)
                    and "value" in value
                    and is_secret_value_field(
                        variable_name, value["value"], parent_key=parent_key
                    )
                    and not is_secret_reference(value["value"])
                ):
                    raise InvalidCredentialValueError(
                        self.resource_type, credential_value_category(variable_name)
                    )
            elif isinstance(value, (list, tuple)):
                for child in value:
                    visit(child, parent_key=parent_key)
        visit(self.arguments)
        _validate_generated_resource_tags(
            self.resource_type,
            self.arguments,
            untrusted_model_output=bool((info.context or {}).get("untrusted_model_output")),
        )
        return self


class WorkloadRequirements(StrictContract):
    region: str = Field(min_length=1, max_length=64)
    monthly_budget_minor: int | None = Field(default=None, ge=0)
    currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")
    data_residency: tuple[str, ...] = ()
    availability: str | None = Field(default=None, max_length=500)
    downtime_tolerance: str | None = Field(default=None, max_length=500)


class HealthAssertionBase(StrictContract):
    target_resource_id: str = Field(pattern=r"^[a-z][a-z0-9-]{0,23}$")
    description: str = Field(min_length=1, max_length=500)


class HttpResponseAssertion(HealthAssertionBase):
    kind: Literal["http_response"]
    path: str = Field(
        default="/",
        min_length=1,
        max_length=256,
        pattern=r"^/[A-Za-z0-9._~!$&'()*+,;=:@/-]*$",
    )
    method: Literal["GET", "HEAD"] = "GET"
    expected_status_code: int = Field(default=200, ge=200, le=399)
    max_response_bytes: int = Field(default=4096, ge=0, le=65_536)
    timeout_seconds: int = Field(default=15, ge=1, le=60)

    @model_validator(mode="after")
    def validate_safe_path(self) -> HttpResponseAssertion:
        if "//" in self.path or any(
            segment in {".", ".."} for segment in self.path.split("/")
        ):
            raise ValueError("HTTP probe paths must remain within the selected endpoint")
        return self


class TlsCertificateAssertion(HealthAssertionBase):
    kind: Literal["tls_certificate"]
    minimum_validity_days: int = Field(default=14, ge=1, le=365)
    timeout_seconds: int = Field(default=15, ge=1, le=60)
    hostname_verification: Literal[True] = True
    certificate_chain_validation: Literal[True] = True


class StorageRoundTripAssertion(HealthAssertionBase):
    kind: Literal["storage_roundtrip"]
    payload_size_bytes: int = Field(default=128, ge=1, le=4096)
    timeout_seconds: int = Field(default=30, ge=1, le=300)
    cleanup_required: Literal[True] = True


class DatabaseRoundTripAssertion(HealthAssertionBase):
    kind: Literal["database_roundtrip"]
    operation: Literal["write_read_delete"] = "write_read_delete"
    timeout_seconds: int = Field(default=60, ge=1, le=300)
    cleanup_required: Literal[True] = True


class QueueRoundTripAssertion(HealthAssertionBase):
    kind: Literal["queue_roundtrip"]
    payload_size_bytes: int = Field(default=128, ge=1, le=4096)
    timeout_seconds: int = Field(default=60, ge=1, le=300)
    maximum_attempts: int = Field(default=3, ge=1, le=5)
    cleanup_required: Literal[True] = True


class EventProcessingAssertion(HealthAssertionBase):
    kind: Literal["event_processing"]
    source_resource_id: str = Field(pattern=r"^[a-z][a-z0-9-]{0,23}$")
    minimum_processed_events: int = Field(default=1, ge=1, le=100)
    timeout_seconds: int = Field(default=120, ge=1, le=900)
    maximum_attempts: int = Field(default=3, ge=1, le=5)
    cleanup_required: Literal[True] = True


class ContainerReadinessAssertion(HealthAssertionBase):
    kind: Literal["container_readiness"]
    minimum_healthy_replicas: int = Field(default=1, ge=1, le=100)
    timeout_seconds: int = Field(default=300, ge=1, le=900)


class RetrievalGroundednessAssertion(HealthAssertionBase):
    kind: Literal["retrieval_groundedness"]
    fixture_case_id: Literal["synthetic-rag-smoke-v1"]
    minimum_grounded_matches: int = Field(default=1, ge=1, le=10)
    timeout_seconds: int = Field(default=60, ge=1, le=300)


class InferenceResponseAssertion(HealthAssertionBase):
    kind: Literal["inference_response"]
    fixture_case_id: Literal["synthetic-inference-smoke-v1"]
    minimum_response_bytes: int = Field(default=1, ge=1, le=4096)
    timeout_seconds: int = Field(default=60, ge=1, le=300)
    response_format: Literal["nonempty_json"] = "nonempty_json"


class NetworkConnectivityAssertion(HealthAssertionBase):
    kind: Literal["network_connectivity"]
    protocol: Literal["tcp"] = "tcp"
    port: int = Field(ge=1, le=65_535)
    timeout_seconds: int = Field(default=10, ge=1, le=60)


class DnsResolutionAssertion(HealthAssertionBase):
    kind: Literal["dns_resolution"]
    record_type: Literal["A", "AAAA", "CNAME"] = "A"
    minimum_answers: int = Field(default=1, ge=1, le=10)
    timeout_seconds: int = Field(default=10, ge=1, le=60)


HealthAssertion = Annotated[
    HttpResponseAssertion
    | TlsCertificateAssertion
    | StorageRoundTripAssertion
    | DatabaseRoundTripAssertion
    | QueueRoundTripAssertion
    | EventProcessingAssertion
    | ContainerReadinessAssertion
    | RetrievalGroundednessAssertion
    | InferenceResponseAssertion
    | NetworkConnectivityAssertion
    | DnsResolutionAssertion,
    Field(discriminator="kind"),
]


# This describes proposal compatibility only; it does not prove an observer ran.
HEALTH_ASSERTION_TARGET_RESOURCE_TYPES = {
    "http_response": frozenset(
        {
            "aws_apprunner_service",
            "aws_ecs_express_gateway_service",
            "aws_apigatewayv2_stage",
            "aws_api_gateway_stage",
            "aws_lb",
            "aws_cloudfront_distribution",
        }
    ),
    "tls_certificate": frozenset(
        {
            "aws_apprunner_service",
            "aws_apigatewayv2_stage",
            "aws_api_gateway_stage",
            "aws_lb",
            "aws_cloudfront_distribution",
            "aws_route53_record",
        }
    ),
    "storage_roundtrip": frozenset({"aws_s3_bucket", "aws_efs_file_system"}),
    "database_roundtrip": frozenset(
        {"aws_dynamodb_table", "aws_db_instance", "aws_rds_cluster"}
    ),
    "queue_roundtrip": frozenset({"aws_sqs_queue"}),
    "event_processing": frozenset({"aws_lambda_function"}),
    "container_readiness": frozenset({"aws_apprunner_service", "aws_ecs_service"}),
    "retrieval_groundedness": frozenset(
        {"aws_bedrock_knowledge_base", "aws_opensearch_domain"}
    ),
    "inference_response": frozenset({"aws_sagemaker_endpoint"}),
    "network_connectivity": frozenset(
        {"aws_instance", "aws_lb", "aws_apprunner_service"}
    ),
    "dns_resolution": frozenset({"aws_route53_record"}),
}


class RecoveryRequirement(StrictContract):
    backup_required: bool = False
    recovery_point_objective_minutes: int | None = Field(default=None, ge=0)
    recovery_time_objective_minutes: int | None = Field(default=None, ge=0)
    destructive_change_notes: str | None = Field(default=None, max_length=1000)


class CostAssumption(StrictContract):
    resource_id: str = Field(pattern=r"^[a-z][a-z0-9-]{0,23}$")
    description: str = Field(min_length=1, max_length=500)
    source: str = Field(min_length=1, max_length=300)
    captured_at: str = Field(min_length=1, max_length=80)


class AppSecretItem(StrictContract):
    """One application secret, by its ARN in the customer's account: never its value."""

    name: str
    secret_arn: str

    @model_validator(mode="after")
    def validate_reference(self) -> AppSecretItem:
        from davdeploy.app_settings import AppSecretReference

        AppSecretReference(self.name, self.secret_arn)
        return self


class AppSettingsDocument(StrictContract):
    """The customer's variables and secret references a virtual machine or Kubernetes plan runs with."""

    variables: dict[str, str] = Field(default_factory=dict)
    secrets: tuple[AppSecretItem, ...] = ()
    health_path: str | None = None

    @model_validator(mode="after")
    def validate_settings(self) -> AppSettingsDocument:
        from davdeploy.app_settings import app_settings_binding

        document: dict[str, Any] = {"variables": self.variables, "secrets": [item.model_dump() for item in self.secrets]}
        if self.health_path is not None:
            document["health_path"] = self.health_path
        app_settings_binding({"app_settings": document})
        return self

    @model_serializer(mode="wrap")
    def _omit_absent_health_path(self, handler: Any) -> Any:
        # Settings without a health path keep the digest they had before it existed.
        data = handler(self)
        if isinstance(data, dict) and data.get("health_path") is None:
            data.pop("health_path", None)
        return data


class GeneratedDeploymentProposal(StrictContract):
    contract_version: Literal["1.1"]
    source_revision: str = Field(min_length=1, max_length=160)
    context_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    resources: tuple[GeneratedResource, ...] = Field(min_length=1, max_length=200)
    requirements: WorkloadRequirements
    health_assertions: tuple[HealthAssertion, ...] = Field(default=(), max_length=64)
    recovery: RecoveryRequirement = Field(default_factory=RecoveryRequirement)
    cost_assumptions: tuple[CostAssumption, ...] = Field(default=(), max_length=200)
    assumptions: tuple[str, ...] = Field(default=(), max_length=64)
    limitations: tuple[str, ...] = Field(default=(), max_length=64)
    # Only where no resource carries them (the boot script, the Kubernetes step); left
    # out of the document when absent, so earlier proposals keep their digests.
    app_settings: AppSettingsDocument | None = None

    @model_serializer(mode="wrap")
    def _omit_absent_settings(self, handler: Any) -> dict[str, Any]:
        data = handler(self)
        if isinstance(data, dict) and data.get("app_settings") is None:
            data.pop("app_settings", None)
        return data

    @model_validator(mode="after")
    def validate_graph(self) -> GeneratedDeploymentProposal:
        if any(
            not isinstance(item, str) or not item.strip() or len(item) > 500
            for item in (*self.assumptions, *self.limitations)
        ):
            raise ValueError("proposal assumptions and limitations must be bounded text")
        by_id: dict[str, GeneratedResource] = {}
        addresses: set[tuple[str, str]] = set()
        for resource in self.resources:
            if resource.resource_id in by_id:
                raise ValueError("resource IDs must be unique")
            address = (resource.resource_type, resource.name)
            if address in addresses:
                raise ValueError("Terraform resource addresses must be unique")
            by_id[resource.resource_id] = resource
            addresses.add(address)
        graph: dict[str, set[str]] = {}
        for resource in self.resources:
            dependencies = set(resource.depends_on)
            if resource.resource_id in dependencies or not dependencies.issubset(by_id):
                raise ValueError("dependencies must reference other declared resources")
            graph[resource.resource_id] = dependencies
            if resource.resource_type == "aws_apigatewayv2_route":
                target_value = resource.arguments.get("target")
                if not isinstance(target_value, dict) or target_value.get("kind") != "resource_reference":
                    raise ValueError("API Gateway v2 route targets must reference a declared integration")
                route_target = ResourceReference.model_validate(target_value)
                target_resource = by_id.get(route_target.resource_id)
                if (
                    route_target.value_type != "resource_name"
                    or target_resource is None
                    or target_resource.resource_type != "aws_apigatewayv2_integration"
                ):
                    raise ValueError("API Gateway v2 route targets must reference a declared integration")
            for path, _reference in _secret_reference_paths(resource.arguments):
                if not _is_supported_secret_reference_location(
                    resource.resource_type, path, resource.arguments
                ):
                    raise InvalidSecretReferenceLocationError(
                        resource.resource_type,
                        _secret_reference_location_category(resource.resource_type, path),
                    )
            for ref in _references(resource.arguments):
                target = by_id.get(ref.resource_id)
                if target is None:
                    raise ValueError("references must target a declared resource")
                declared = {item.name: item.value_type for item in target.outputs}
                if ref.output_name not in declared:
                    raise ValueError("references must name a declared output")
                if declared[ref.output_name] != ref.value_type:
                    raise ValueError("reference must match a declared output type")
                graph[resource.resource_id].add(ref.resource_id)
        visiting: set[str] = set()
        visited: set[str] = set()
        def visit(resource_id: str) -> None:
            if resource_id in visiting:
                raise ValueError("resource dependency graph must be acyclic")
            if resource_id in visited:
                return
            visiting.add(resource_id)
            for dependency in graph[resource_id]:
                visit(dependency)
            visiting.remove(resource_id)
            visited.add(resource_id)
        for resource_id in graph:
            visit(resource_id)
        ids = set(by_id)
        _validate_rds_managed_secret_access(self.resources, by_id)
        for item in self.health_assertions:
            target = by_id.get(item.target_resource_id)
            if target is None:
                raise ValueError("health assertions must target declared resources")
            allowed_targets = HEALTH_ASSERTION_TARGET_RESOURCE_TYPES[item.kind]
            if target.resource_type not in allowed_targets:
                raise IncompatibleHealthTargetError(item.kind, target.resource_type)
            if isinstance(item, EventProcessingAssertion):
                source = by_id.get(item.source_resource_id)
                if source is None:
                    raise ValueError("event probes must reference a declared source queue")
                if source.resource_type != "aws_sqs_queue":
                    raise ValueError("event probe source must be an SQS queue")
                bound_event_source = any(
                    resource.resource_type == "aws_lambda_event_source_mapping"
                    and {source.resource_id, target.resource_id}.issubset(
                        {reference.resource_id for reference in _references(resource.arguments)}
                    )
                    for resource in self.resources
                )
                if not bound_event_source:
                    raise ValueError(
                        "event probes require a declared SQS-to-Lambda event binding"
                    )
        if any(item.resource_id not in ids for item in self.cost_assumptions):
            raise ValueError("cost assumptions must target declared resources")
        return self


def _references(value: Any) -> list[ResourceReference]:
    if isinstance(value, dict):
        if value.get("kind") == "resource_reference":
            return [ResourceReference.model_validate(value)]
        return [ref for child in value.values() for ref in _references(child)]
    if isinstance(value, (list, tuple)):
        return [ref for child in value for ref in _references(child)]
    return []


def _secret_reference_paths(
    value: Any, path: tuple[str | int, ...] = ()
) -> list[tuple[tuple[str | int, ...], ResourceReference]]:
    if isinstance(value, dict):
        if value.get("kind") == "resource_reference":
            reference = ResourceReference.model_validate(value)
            return [(path, reference)] if reference.value_type == "secret_reference" else []
        return [
            item
            for key, child in value.items()
            for item in _secret_reference_paths(child, (*path, key))
        ]
    if isinstance(value, (list, tuple)):
        return [
            item
            for index, child in enumerate(value)
            for item in _secret_reference_paths(child, (*path, index))
        ]
    return []


def _is_supported_secret_reference_location(
    resource_type: str,
    path: tuple[str | int, ...],
    arguments: dict[str, Any] | None = None,
) -> bool:
    lambda_secret_environment = (
        resource_type == "aws_lambda_function"
        and len(path) == 4
        and path[0:3] == ("environment", 0, "variables")
        and isinstance(path[3], str)
        and path[3].endswith("_SECRET_ARN")
    )
    # ECS reads the RDS-managed secret into the container at task start.
    ecs_container_secret = (
        resource_type == "aws_ecs_express_gateway_service"
        and len(path) == 5
        and path[0:3] == ("primary_container", 0, "secret")
        and isinstance(path[3], int)
        and path[4] == "value_from"
    )
    # The ECS worker's JSON task definition reads this SSM parameter at task
    # start; the parameter contains only the RDS-managed secret ARN, never its value.
    container_worker_secret_arn_parameter = (
        resource_type == "aws_ssm_parameter"
        and path == ("value",)
        and isinstance(arguments, dict)
        and arguments.get("type") == "String"
        and isinstance(arguments.get("name"), str)
        and re.fullmatch(r"davdeploy-[a-f0-9]{20}-database-secret-arn", arguments["name"]) is not None
    )
    role_policy_grant = (
        resource_type == "aws_iam_role_policy"
        and path == ("policy", "secret_reference")
        and isinstance(arguments, dict)
        and isinstance(arguments.get("policy"), dict)
        and arguments["policy"].get("kind") == "rds_managed_secret_access"
    )
    return (lambda_secret_environment or ecs_container_secret or container_worker_secret_arn_parameter
            or role_policy_grant)


def _validate_rds_managed_secret_access(
    resources: tuple[GeneratedResource, ...], by_id: dict[str, GeneratedResource]
) -> None:
    grants = [
        resource
        for resource in resources
        if resource.resource_type == "aws_iam_role_policy"
        and isinstance(resource.arguments.get("policy"), dict)
        and resource.arguments["policy"].get("kind") == "rds_managed_secret_access"
    ]
    if len(grants) > 1:
        raise ValueError("only one RDS-managed secret access grant is supported")
    for grant_resource in grants:
        if set(grant_resource.arguments) != {"role", "policy"}:
            raise ValueError("RDS-managed secret access grants have a fixed argument shape")
        grant = RdsManagedSecretAccess.model_validate(grant_resource.arguments["policy"])
        role_reference = grant_resource.arguments.get("role")
        if not isinstance(role_reference, dict) or role_reference.get("kind") != "resource_reference":
            raise ValueError("RDS-managed secret access must target one declared Lambda role")
        role_reference = ResourceReference.model_validate(role_reference)
        role = by_id.get(role_reference.resource_id)
        if (
            role is None
            or role.resource_type != "aws_iam_role"
            or role_reference.output_name != "arn"
            or role_reference.value_type != "aws_arn"
            or not isinstance(role.arguments.get("name"), str)
            or not role.arguments.get("name")
            or "name_prefix" in role.arguments
        ):
            raise ValueError("RDS-managed secret access must target one declared Lambda role")
        secret_reference = grant.secret_reference
        database = by_id.get(secret_reference.resource_id)
        if (
            database is None
            or database.resource_type != "aws_rds_cluster"
            or secret_reference.output_name != "master_user_secret[0].secret_arn"
            or secret_reference.value_type != "secret_reference"
            or database.arguments.get("manage_master_user_password") is not True
            or database.arguments.get("master_user_secret_kms_key_id") not in (None, "")
        ):
            raise ValueError("secret grant must target a default-key RDS-managed cluster secret")
        consumers = []
        for resource in resources:
            if resource.resource_type != "aws_lambda_function":
                continue
            role_refs = _references(resource.arguments.get("role"))
            secret_refs = _secret_reference_paths(resource.arguments)
            if any(reference.resource_id == role.resource_id for reference in role_refs):
                consumers.append((resource, secret_refs))
        if len(consumers) != 1:
            raise ValueError("RDS-managed secret role must be used by exactly one Lambda")
        lambda_resource, secret_refs = consumers[0]
        if len(secret_refs) != 1 or secret_refs[0][1] != secret_reference:
            raise ValueError("RDS-managed secret grant must match the Lambda secret reference")
        environment_path = secret_refs[0][0]
        if not _is_supported_secret_reference_location(
            lambda_resource.resource_type, environment_path, lambda_resource.arguments
        ):
            raise ValueError("RDS-managed secret grant requires a Lambda secret ARN variable")


def _secret_reference_location_category(
    resource_type: str, path: tuple[str | int, ...]
) -> str:
    if resource_type != "aws_lambda_function":
        return "non_lambda_resource"
    if (
        len(path) == 4
        and path[0:3] == ("environment", 0, "variables")
        and isinstance(path[3], str)
    ):
        return "lambda_environment_variable_name"
    return "lambda_other_argument"


def _is_supported_secret_output(resource: GeneratedResource, path: str) -> bool:
    """Allow only known RDS-managed master secret ARN outputs, never values."""
    return (
        resource.resource_type in {"aws_db_instance", "aws_rds_cluster"}
        and path == "master_user_secret[0].secret_arn"
        and resource.arguments.get("manage_master_user_password") is True
    )


def _compile_api_route(resource: GeneratedResource, block: dict, by_id: dict) -> None:
    if resource.resource_type != "aws_apigatewayv2_route":
        return
    target = resource.arguments.get("target")
    if (
        isinstance(target, dict)
        and target.get("kind") == "resource_reference"
        and target.get("value_type") == "resource_name"
        and by_id[target["resource_id"]].resource_type == "aws_apigatewayv2_integration"
        and target.get("output_name") == "id"
    ):
        block["target"] = "integrations/" + block["target"]


def _compile_api_permission(resource: GeneratedResource, block: dict, by_id: dict) -> None:
    if resource.resource_type != "aws_lambda_permission":
        return
    source = resource.arguments.get("source_arn")
    if (
        resource.arguments.get("principal") == "apigateway.amazonaws.com"
        and isinstance(source, dict)
        and source.get("kind") == "resource_reference"
        and source.get("output_name") == "execution_arn"
        and source.get("value_type") == "aws_arn"
        and by_id[source["resource_id"]].resource_type == "aws_apigatewayv2_api"
    ):
        block["source_arn"] += "/*/*"


def _known_inline_policy_role(
    resource: GeneratedResource, by_id: dict[str, GeneratedResource],
) -> tuple[str, str] | None:
    role = resource.arguments.get("role")
    if resource.resource_type != "aws_iam_role_policy" or not isinstance(role, dict):
        return None
    if (role.get("kind") != "resource_reference"
            or role.get("output_name") not in {"name", "id"}
            or role.get("value_type") != "resource_name"):
        return None
    target = by_id.get(role.get("resource_id"))
    if target is None or target.resource_type != "aws_iam_role":
        return None
    name = target.arguments.get("name")
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_+=,.@-]{1,64}", name):
        return None
    return target.resource_id, name


def terraform_resource_blocks(
    proposal: GeneratedDeploymentProposal,
    *,
    expected_account_id: str | None = None,
    region: str | None = None,
) -> dict[str, dict[str, dict[str, Any]]]:
    """Translate validated references into Terraform resource expressions."""
    by_id = {resource.resource_id: resource for resource in proposal.resources}

    def encode_secret_grant(resource: GeneratedResource) -> str | None:
        policy = resource.arguments.get("policy")
        if not isinstance(policy, dict) or policy.get("kind") != "rds_managed_secret_access":
            return None
        if (
            expected_account_id is None
            or not re.fullmatch(r"[0-9]{12}", expected_account_id)
            or region is None
            or not re.fullmatch(r"[a-z]{2}(?:-gov)?-[a-z]+-[0-9]", region)
        ):
            raise ValueError("trusted account and region are required to compile an RDS secret grant")
        grant = RdsManagedSecretAccess.model_validate(policy)
        database = by_id[grant.secret_reference.resource_id]
        cluster_identifier = database.arguments.get("cluster_identifier")
        if not isinstance(cluster_identifier, str) or not re.fullmatch(
            r"[a-z][a-z0-9-]{0,62}", cluster_identifier
        ):
            raise ValueError("RDS-managed secret grant requires a literal cluster identifier")
        cluster_arn = f"arn:aws:rds:{region}:{expected_account_id}:cluster:{cluster_identifier}"
        document = {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": "secretsmanager:GetSecretValue",
                    "Resource": (
                        f"arn:aws:secretsmanager:{region}:{expected_account_id}:secret:rds!cluster-*"
                    ),
                    "Condition": {
                        "StringEquals": {
                            "aws:ResourceTag/aws:secretsmanager:owningService": "rds",
                            "aws:ResourceTag/aws:rds:primaryDBClusterArn": cluster_arn,
                        }
                    },
                }
            ],
        }
        return json.dumps(document, sort_keys=True, separators=(",", ":"))

    def encode(value: Any) -> Any:
        if isinstance(value, dict) and value.get("kind") == "resource_reference":
            reference = ResourceReference.model_validate(value)
            target = by_id[reference.resource_id]
            expression = target.resource_type + "." + target.name + "." + reference.output_name
            if reference.value_type == "https_host":
                # The host of an HTTPS URL output: the one fixed function the contract emits.
                return chr(36) + "{trimprefix(" + expression + ', "https://")}'
            return chr(36) + "{" + expression + "}"
        if isinstance(value, dict):
            return {key: encode(child) for key, child in value.items()}
        if isinstance(value, list):
            return [encode(child) for child in value]
        return value

    result: dict[str, dict[str, dict[str, Any]]] = {}
    for resource in proposal.resources:
        block = encode(resource.arguments)
        generated_dependency_ids: tuple[str, ...] = ()
        inline_role = _known_inline_policy_role(resource, by_id)
        if inline_role is not None:
            generated_dependency_ids = (inline_role[0],)
            block["role"] = inline_role[1]
        compiled_grant = encode_secret_grant(resource)
        if compiled_grant is not None:
            block["policy"] = compiled_grant
            block["name"] = resource.name
            policy_object = RdsManagedSecretAccess.model_validate(
                resource.arguments["policy"]
            )
            role_reference = ResourceReference.model_validate(resource.arguments["role"])
            role = by_id[role_reference.resource_id]
            database = by_id[policy_object.secret_reference.resource_id]
            block["role"] = role.arguments["name"]
            generated_dependency_ids = (role.resource_id, database.resource_id)
        _compile_api_route(resource, block, by_id)
        _compile_api_permission(resource, block, by_id)
        dependency_ids = tuple(dict.fromkeys((*resource.depends_on, *generated_dependency_ids)))
        if dependency_ids:
            block["depends_on"] = [
                f"{by_id[dependency].resource_type}.{by_id[dependency].name}"
                for dependency in dependency_ids
            ]
        result.setdefault(resource.resource_type, {})[resource.name] = block
    return result
