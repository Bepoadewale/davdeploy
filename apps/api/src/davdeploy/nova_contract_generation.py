"""Bind Nova proposals to caller-owned revision and workload context."""

from __future__ import annotations

import copy
import hashlib
import re
from typing import Any

from davdeploy.generated_deployment_contract import (
    GENERATED_OUTPUT_PATH_PATTERN,
    GeneratedDeploymentProposal,
)
from davdeploy.model_gateway import ModelGatewayUnavailable, model_input_digest

_RESOURCE_ID = re.compile(r"^[a-z][a-z0-9-]{0,23}$")
_TERRAFORM_RESOURCE_NAME = re.compile(r"^[a-z][a-z0-9_]{0,62}$")
_SAFE_SOURCE_RESOURCE_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,125}$")
_OUTPUT_PATH = re.compile(GENERATED_OUTPUT_PATH_PATTERN)
_LAMBDA_SECRET_ARN_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,62}_SECRET_ARN$")
_SAFE_SOURCE_ID = re.compile(r"^[A-Za-z][A-Za-z0-9 _.-]{0,63}$")
_MAX_SOURCE_RESOURCE_ID_LENGTH = 16_384
_SENSITIVE_SOURCE_ID = re.compile(
    r"(?i)(?:secret|password|credential|access.?key|session.?token|api.?token|arn)"
)
_ACCOUNT_NUMBER = re.compile(r"(?<!\d)\d{12}(?!\d)")


def normalize_generated_resource_ids(output: Any) -> Any:
    """Canonicalize malformed unique IDs and their exact graph references.

    This repairs only identifier spelling. Duplicate source identities and
    malformed output shapes are left untouched for strict contract validation.
    """
    if not isinstance(output, dict) or not isinstance(output.get("resources"), list):
        return output

    resources = output["resources"]
    source_ids: list[str] = []
    for resource in resources:
        if not isinstance(resource, dict) or not isinstance(resource.get("resource_id"), str):
            return output
        source_ids.append(resource["resource_id"])
    if len(source_ids) != len(set(source_ids)):
        return output
    invalid_ids = [value for value in source_ids if not _RESOURCE_ID.fullmatch(value)]
    if any(len(value) > _MAX_SOURCE_RESOURCE_ID_LENGTH for value in invalid_ids):
        return output

    valid_ids = {value for value in source_ids if _RESOURCE_ID.fullmatch(value)}
    # Slug ordinary labels. For unusual punctuation or non-ASCII text, use a
    # generic slug so untrusted model text never leaks into diagnostics or IDs.
    slugs = {}
    for value in invalid_ids:
        safe_label = (
            len(value) <= 64
            and _SAFE_SOURCE_ID.fullmatch(value)
            and not _SENSITIVE_SOURCE_ID.search(value)
            and not _ACCOUNT_NUMBER.search(value)
        )
        slugs[value] = _resource_id_slug(value) if safe_label else "resource"
    slug_counts: dict[str, int] = {}
    for slug in slugs.values():
        slug_counts[slug] = slug_counts.get(slug, 0) + 1

    mapping = {value: value for value in valid_ids}
    occupied = set(valid_ids)
    for original in sorted(invalid_ids):
        slug = slugs[original]
        if slug_counts[slug] == 1 and slug not in occupied:
            canonical = slug
        else:
            canonical = _resource_id_with_suffix(slug, original, occupied)
        if canonical is None:
            # Fail closed. Pydantic will reject the original value without
            # returning it in the sanitized validation diagnostics.
            return output
        mapping[original] = canonical
        occupied.add(canonical)

    if all(mapping[value] == value for value in source_ids):
        return output

    normalized = copy.deepcopy(output)
    for resource, source_id in zip(normalized["resources"], source_ids, strict=True):
        resource["resource_id"] = mapping[source_id]
        dependencies = resource.get("depends_on")
        if isinstance(dependencies, list):
            resource["depends_on"] = [mapping.get(value, value) for value in dependencies]
        arguments = resource.get("arguments")
        if isinstance(arguments, (dict, list)):
            resource["arguments"] = _rewrite_typed_references(arguments, mapping)

    for assertion in normalized.get("health_assertions", []):
        if isinstance(assertion, dict):
            for field in ("target_resource_id", "source_resource_id"):
                value = assertion.get(field)
                if isinstance(value, str):
                    assertion[field] = mapping.get(value, value)
    for assumption in normalized.get("cost_assumptions", []):
        if isinstance(assumption, dict) and isinstance(assumption.get("resource_id"), str):
            value = assumption["resource_id"]
            assumption["resource_id"] = mapping.get(value, value)
    return normalized


def has_duplicate_generated_resource_ids(output: Any) -> bool:
    """Detect ambiguous duplicate source IDs without returning any source value."""
    if not isinstance(output, dict) or not isinstance(output.get("resources"), list):
        return False
    source_ids = [
        resource.get("resource_id")
        for resource in output["resources"]
        if isinstance(resource, dict)
    ]
    if len(source_ids) != len(output["resources"]) or any(
        not isinstance(value, str) for value in source_ids
    ):
        return False
    return len(source_ids) != len(set(source_ids))


def normalize_generated_resource_names(output: Any) -> Any:
    """Repair safe Terraform local-name spelling without touching graph IDs.

    Resource names are local Terraform labels; typed references, dependencies,
    health targets, and cost assumptions use ``resource_id`` instead. Normalize
    only simple ASCII case/hyphen spelling and resolve repaired-name collisions
    deterministically. If a string cannot be safely slugged, derive a stable
    local label from its validated resource ID and discard the model label.
    """
    if not isinstance(output, dict) or not isinstance(output.get("resources"), list):
        return output

    resources = output["resources"]
    resource_ids: list[str] = []
    source_names: list[str] = []
    resource_types: list[str] = []
    for resource in resources:
        if not isinstance(resource, dict):
            return output
        resource_id = resource.get("resource_id")
        resource_type = resource.get("resource_type")
        name = resource.get("name")
        if (
            not isinstance(resource_id, str)
            or not _RESOURCE_ID.fullmatch(resource_id)
            or not isinstance(resource_type, str)
            or not re.fullmatch(r"aws_[a-z0-9_]{2,120}", resource_type)
            or not isinstance(name, str)
        ):
            return output
        resource_ids.append(resource_id)
        resource_types.append(resource_type)
        source_names.append(name)
    if len(resource_ids) != len(set(resource_ids)):
        return output

    invalid_indexes = [
        index
        for index, name in enumerate(source_names)
        if not _TERRAFORM_RESOURCE_NAME.fullmatch(name)
    ]
    if not invalid_indexes:
        return output

    normalized_names: dict[int, str] = {}
    for index in invalid_indexes:
        name = source_names[index]
        if (
            not _SAFE_SOURCE_RESOURCE_NAME.fullmatch(name)
            or _SENSITIVE_SOURCE_ID.search(name)
            or _ACCOUNT_NUMBER.search(name)
        ):
            # The local label is not part of the resource graph. When model
            # output cannot be safely slugged, derive a stable Terraform-safe
            # label from the already validated resource ID instead of letting
            # an arbitrary label fail the whole proposal or reach diagnostics.
            slug = resource_ids[index].replace("-", "_")
        else:
            slug = re.sub(r"_+", "_", name.lower().replace("-", "_")).strip("_")
            if not slug or not slug[0].isalpha():
                slug = resource_ids[index].replace("-", "_")
        normalized_names[index] = slug[:63].rstrip("_")

    occupied: dict[str, set[str]] = {}
    for index, name in enumerate(source_names):
        if index in normalized_names:
            continue
        occupied.setdefault(resource_types[index], set()).add(name)

    for index in sorted(
        invalid_indexes,
        key=lambda item: (resource_types[item], resource_ids[item]),
    ):
        resource_type = resource_types[index]
        name = normalized_names[index]
        used = occupied.setdefault(resource_type, set())
        if name in used:
            suffix_source = hashlib.sha256(resource_ids[index].encode("utf-8")).hexdigest()
            candidate = None
            for suffix_length in range(6, len(suffix_source) + 1, 2):
                suffix = "_" + suffix_source[:suffix_length]
                prefix = name[: 63 - len(suffix)].rstrip("_")
                if not prefix:
                    break
                candidate = prefix + suffix
                if candidate not in used:
                    break
                candidate = None
            if candidate is None:
                return output
            name = candidate
        normalized_names[index] = name
        used.add(name)

    normalized = copy.deepcopy(output)
    for index, name in normalized_names.items():
        normalized["resources"][index]["name"] = name
    return normalized


_API_GATEWAY_ID_CONSUMERS = frozenset(
    {
        "aws_apigatewayv2_authorizer",
        "aws_apigatewayv2_deployment",
        "aws_apigatewayv2_integration",
        "aws_apigatewayv2_route",
        "aws_apigatewayv2_stage",
    }
)


def normalize_api_gateway_id_reference(output: Any) -> Any:
    """Bind an API Gateway ``api_id`` reference to the provider's computed ``id``.

    Only an undeclared reference on the exact API Gateway v2 ``api_id`` field is
    normalized. The provider-schema validator still proves that ``id`` is a
    computed, non-sensitive output with a compatible value type before use.
    Malformed or ambiguous resource graphs are left unchanged for strict
    contract validation.
    """
    if not isinstance(output, dict) or not isinstance(output.get("resources"), list):
        return output
    resources = output["resources"]
    by_id: dict[str, dict[str, Any]] = {}
    for resource in resources:
        if not isinstance(resource, dict):
            return output
        resource_id = resource.get("resource_id")
        if not isinstance(resource_id, str) or resource_id in by_id:
            return output
        by_id[resource_id] = resource

    repairs: list[tuple[str, dict[str, Any]]] = []
    for consumer in resources:
        consumer_type = consumer.get("resource_type")
        if not isinstance(consumer_type, str) or consumer_type not in _API_GATEWAY_ID_CONSUMERS:
            continue
        arguments = consumer.get("arguments")
        if not isinstance(arguments, dict):
            continue
        reference = arguments.get("api_id")
        if (
            not isinstance(reference, dict)
            or reference.get("kind") != "resource_reference"
            or reference.get("value_type") != "resource_name"
        ):
            continue
        resource_id = reference.get("resource_id")
        target = by_id.get(resource_id) if isinstance(resource_id, str) else None
        if not isinstance(target, dict) or target.get("resource_type") != "aws_apigatewayv2_api":
            continue
        output_name = reference.get("output_name")
        if not isinstance(output_name, str) or not _OUTPUT_PATH.fullmatch(output_name):
            continue
        outputs = target.get("outputs", [])
        if not isinstance(outputs, list) or any(not isinstance(item, dict) for item in outputs):
            continue
        names = [item.get("name") for item in outputs]
        if any(not isinstance(name, str) for name in names) or len(names) != len(set(names)):
            continue
        declared = set(names)
        if output_name in declared:
            continue
        id_outputs = [item for item in outputs if item.get("name") == "id"]
        if id_outputs and (
            len(id_outputs) != 1
            or id_outputs[0].get("value_type") != "resource_name"
            or id_outputs[0].get("sensitive", False) is not False
        ):
            continue
        repairs.append((resource_id, reference))

    if not repairs:
        return output

    normalized = copy.deepcopy(output)
    normalized_by_id = {
        resource["resource_id"]: resource for resource in normalized["resources"]
    }
    for resource_id, _reference in repairs:
        target = normalized_by_id[resource_id]
        outputs = target.setdefault("outputs", [])
        if not any(item.get("name") == "id" for item in outputs):
            outputs.append({"name": "id", "value_type": "resource_name"})

    for resource_id, original_reference in repairs:
        for consumer in normalized["resources"]:
            consumer_type = consumer.get("resource_type")
            if not isinstance(consumer_type, str) or consumer_type not in _API_GATEWAY_ID_CONSUMERS:
                continue
            arguments = consumer.get("arguments")
            if not isinstance(arguments, dict):
                continue
            reference = arguments.get("api_id")
            if (
                isinstance(reference, dict)
                and reference.get("kind") == "resource_reference"
                and reference.get("resource_id") == resource_id
                and reference.get("value_type") == "resource_name"
                and reference.get("output_name") == original_reference.get("output_name")
                and reference.get("output_name") != "id"
            ):
                reference["output_name"] = "id"
    return normalized


def normalize_lambda_apigatewayv2_invoke_arn_reference(output: Any) -> Any:
    """Bind Lambda integration URIs to the provider-computed ``invoke_arn``.

    Only a complete typed ``aws_arn`` reference from an API Gateway v2
    integration's ``integration_uri`` to its declared Lambda target is
    normalized. The provider-schema validator still proves that ``invoke_arn``
    is a supported computed output before the proposal can proceed. Ambiguous
    or malformed graphs remain unchanged for strict validation.
    """
    if not isinstance(output, dict) or not isinstance(output.get("resources"), list):
        return output
    resources = output["resources"]
    resource_ids = [
        resource.get("resource_id")
        for resource in resources
        if isinstance(resource, dict) and isinstance(resource.get("resource_id"), str)
    ]
    if (
        len(resource_ids) != len(resources)
        or len(resource_ids) != len(set(resource_ids))
        or any(not _RESOURCE_ID.fullmatch(value) for value in resource_ids)
    ):
        return output
    by_id = {resource["resource_id"]: resource for resource in resources}
    repairs: list[tuple[dict[str, Any], dict[str, Any]]] = []

    for consumer in resources:
        if consumer.get("resource_type") != "aws_apigatewayv2_integration":
            continue
        arguments = consumer.get("arguments")
        reference = arguments.get("integration_uri") if isinstance(arguments, dict) else None
        if (
            not isinstance(reference, dict)
            or set(reference) != {"kind", "resource_id", "output_name", "value_type"}
            or reference.get("kind") != "resource_reference"
            or reference.get("value_type") != "aws_arn"
            or not isinstance(reference.get("resource_id"), str)
            or not isinstance(reference.get("output_name"), str)
            or not _OUTPUT_PATH.fullmatch(reference["output_name"])
        ):
            continue
        target = by_id.get(reference["resource_id"])
        if not isinstance(target, dict) or target.get("resource_type") != "aws_lambda_function":
            continue
        outputs = target.get("outputs", [])
        if not isinstance(outputs, list) or any(not isinstance(item, dict) for item in outputs):
            continue
        invoke_outputs = [item for item in outputs if item.get("name") == "invoke_arn"]
        if invoke_outputs and (
            len(invoke_outputs) != 1
            or invoke_outputs[0].get("value_type") != "aws_arn"
            or invoke_outputs[0].get("sensitive", False) is True
        ):
            continue
        if reference["output_name"] != "invoke_arn" or not invoke_outputs:
            repairs.append((consumer, target))

    if not repairs:
        return output

    normalized = copy.deepcopy(output)
    normalized_by_id = {resource["resource_id"]: resource for resource in normalized["resources"]}
    for consumer, target in repairs:
        target_copy = normalized_by_id[target["resource_id"]]
        outputs = target_copy.setdefault("outputs", [])
        if not any(item.get("name") == "invoke_arn" for item in outputs):
            outputs.append({"name": "invoke_arn", "value_type": "aws_arn"})
        normalized_by_id[consumer["resource_id"]]["arguments"]["integration_uri"][
            "output_name"
        ] = "invoke_arn"
    return normalized


def normalize_iam_role_lambda_arn_reference(output: Any) -> Any:
    """Bind Lambda execution-role references to the provider-computed ``arn``.

    Repair only a complete typed ``aws_arn`` reference at an existing Lambda's
    ``role`` argument when its exact target is an ``aws_iam_role``. The AWS
    provider schema remains authoritative for the role's computed ``arn``
    output. Ambiguous or malformed graphs stay unchanged for strict validation.
    """
    if not isinstance(output, dict) or not isinstance(output.get("resources"), list):
        return output
    resources = output["resources"]
    resource_ids = [
        resource.get("resource_id")
        for resource in resources
        if isinstance(resource, dict) and isinstance(resource.get("resource_id"), str)
    ]
    if (
        len(resource_ids) != len(resources)
        or len(resource_ids) != len(set(resource_ids))
        or any(not _RESOURCE_ID.fullmatch(value) for value in resource_ids)
    ):
        return output
    by_id = {resource["resource_id"]: resource for resource in resources}
    repairs: list[tuple[dict[str, Any], dict[str, Any]]] = []

    for consumer in resources:
        if consumer.get("resource_type") != "aws_lambda_function":
            continue
        arguments = consumer.get("arguments")
        reference = arguments.get("role") if isinstance(arguments, dict) else None
        if (
            not isinstance(reference, dict)
            or set(reference) != {"kind", "resource_id", "output_name", "value_type"}
            or reference.get("kind") != "resource_reference"
            or reference.get("value_type") != "aws_arn"
            or not isinstance(reference.get("resource_id"), str)
            or not isinstance(reference.get("output_name"), str)
            or not _OUTPUT_PATH.fullmatch(reference["output_name"])
        ):
            continue
        target = by_id.get(reference["resource_id"])
        if not isinstance(target, dict) or target.get("resource_type") != "aws_iam_role":
            continue
        outputs = target.get("outputs", [])
        if not isinstance(outputs, list) or any(not isinstance(item, dict) for item in outputs):
            continue
        arn_outputs = [item for item in outputs if item.get("name") == "arn"]
        if arn_outputs and (
            len(arn_outputs) != 1
            or arn_outputs[0].get("value_type") != "aws_arn"
            or arn_outputs[0].get("sensitive", False) is True
        ):
            continue
        if reference["output_name"] != "arn" or not arn_outputs:
            repairs.append((consumer, target))

    if not repairs:
        return output

    normalized = copy.deepcopy(output)
    normalized_by_id = {resource["resource_id"]: resource for resource in normalized["resources"]}
    for consumer, target in repairs:
        target_copy = normalized_by_id[target["resource_id"]]
        outputs = target_copy.setdefault("outputs", [])
        if not any(item.get("name") == "arn" for item in outputs):
            outputs.append({"name": "arn", "value_type": "aws_arn"})
        normalized_by_id[consumer["resource_id"]]["arguments"]["role"]["output_name"] = "arn"
    return normalized


def normalize_iam_role_policy_name_reference(output: Any) -> Any:
    """Bind inline IAM policy role edges to the provider-computed role ``name``.

    Repair only a complete ``resource_name`` reference at an existing
    ``aws_iam_role_policy.arguments.role`` targeting an existing
    ``aws_iam_role`` with a literal name and an existing ARN output. Preserve
    the exact resource IDs and all other proposal data; ambiguous or malformed
    graphs remain unchanged for strict validation.
    """
    if not isinstance(output, dict) or not isinstance(output.get("resources"), list):
        return output
    resources = output["resources"]
    resource_ids = [
        resource.get("resource_id")
        for resource in resources
        if isinstance(resource, dict) and isinstance(resource.get("resource_id"), str)
    ]
    if (
        len(resource_ids) != len(resources)
        or len(resource_ids) != len(set(resource_ids))
        or any(not _RESOURCE_ID.fullmatch(value) for value in resource_ids)
    ):
        return output
    by_id = {resource["resource_id"]: resource for resource in resources}
    repairs: list[tuple[str, str]] = []

    for consumer in resources:
        if not isinstance(consumer, dict) or consumer.get("resource_type") != "aws_iam_role_policy":
            continue
        arguments = consumer.get("arguments")
        reference = arguments.get("role") if isinstance(arguments, dict) else None
        if (
            not isinstance(reference, dict)
            or set(reference) != {"kind", "resource_id", "output_name", "value_type"}
            or reference.get("kind") != "resource_reference"
            or reference.get("value_type") != "resource_name"
            or not isinstance(reference.get("resource_id"), str)
            or not isinstance(reference.get("output_name"), str)
            or not _OUTPUT_PATH.fullmatch(reference["output_name"])
        ):
            continue
        target = by_id.get(reference["resource_id"])
        if not isinstance(target, dict) or target.get("resource_type") != "aws_iam_role":
            continue
        target_arguments = target.get("arguments")
        if (
            not isinstance(target_arguments, dict)
            or not isinstance(target_arguments.get("name"), str)
            or not target_arguments["name"]
        ):
            continue
        outputs = target.get("outputs", [])
        if not isinstance(outputs, list) or any(not isinstance(item, dict) for item in outputs):
            continue
        arn_outputs = [
            item for item in outputs
            if item.get("name") == "arn"
        ]
        if (
            not arn_outputs
            or len(arn_outputs) != 1
            or arn_outputs[0].get("value_type") != "aws_arn"
            or arn_outputs[0].get("sensitive", False) is True
        ):
            continue
        name_outputs = [item for item in outputs if item.get("name") == "name"]
        if name_outputs and (
            len(name_outputs) != 1
            or name_outputs[0].get("value_type") != "resource_name"
            or name_outputs[0].get("sensitive", False) is True
        ):
            continue
        if reference["output_name"] != "name" or not name_outputs:
            repairs.append((consumer["resource_id"], target["resource_id"]))

    if not repairs:
        return output

    normalized = copy.deepcopy(output)
    normalized_by_id = {resource["resource_id"]: resource for resource in normalized["resources"]}
    for consumer_id, target_id in repairs:
        target_copy = normalized_by_id[target_id]
        outputs = target_copy.setdefault("outputs", [])
        if not any(item.get("name") == "name" for item in outputs):
            outputs.append({"name": "name", "value_type": "resource_name"})
        normalized_by_id[consumer_id]["arguments"]["role"]["output_name"] = "name"
    return normalized


def normalize_api_gateway_integration_target(output: Any) -> Any:
    """Bind typed API Gateway v2 route targets to an integration's computed id.

    A route target has fixed provider syntax around the integration identifier.
    This normalizer repairs only a typed ``aws_apigatewayv2_route.target`` edge
    to a declared ``aws_apigatewayv2_integration``. The provider schema later
    validates the computed ``id`` output. Ambiguous or malformed graph shapes
    are left unchanged for strict validation.
    """
    if not isinstance(output, dict) or not isinstance(output.get("resources"), list):
        return output
    resources = output["resources"]
    resource_ids = [
        resource.get("resource_id")
        for resource in resources
        if isinstance(resource, dict) and isinstance(resource.get("resource_id"), str)
    ]
    if (
        len(resource_ids) != len(resources)
        or len(resource_ids) != len(set(resource_ids))
        or any(not _RESOURCE_ID.fullmatch(value) for value in resource_ids)
    ):
        return output
    by_id = {resource["resource_id"]: resource for resource in resources}
    route_targets: list[tuple[str, dict[str, Any]]] = []
    output_targets: set[str] = set()
    for route in resources:
        if not isinstance(route, dict) or route.get("resource_type") != "aws_apigatewayv2_route":
            continue
        arguments = route.get("arguments")
        reference = arguments.get("target") if isinstance(arguments, dict) else None
        if (
            not isinstance(reference, dict)
            or set(reference) != {"kind", "resource_id", "output_name", "value_type"}
            or reference.get("kind") != "resource_reference"
            or reference.get("value_type") != "resource_name"
            or not isinstance(reference.get("resource_id"), str)
            or not isinstance(reference.get("output_name"), str)
            or not _OUTPUT_PATH.fullmatch(reference["output_name"])
        ):
            continue
        target_id = reference["resource_id"]
        integration = by_id.get(target_id)
        if not isinstance(integration, dict) or integration.get("resource_type") != "aws_apigatewayv2_integration":
            continue
        outputs = integration.get("outputs", [])
        if not isinstance(outputs, list) or any(not isinstance(item, dict) for item in outputs):
            continue
        output_names = [item.get("name") for item in outputs]
        if any(not isinstance(name, str) for name in output_names) or len(output_names) != len(
            set(output_names)
        ):
            continue
        id_outputs = [item for item in outputs if item.get("name") == "id"]
        if id_outputs and (
            len(id_outputs) != 1
            or id_outputs[0].get("value_type") != "resource_name"
            or id_outputs[0].get("sensitive", False) is not False
        ):
            continue
        route_targets.append((target_id, reference))
        if not id_outputs:
            output_targets.add(target_id)

    if not route_targets:
        return output
    if all(reference.get("output_name") == "id" for _, reference in route_targets) and not output_targets:
        return output

    normalized = copy.deepcopy(output)
    normalized_by_id = {resource["resource_id"]: resource for resource in normalized["resources"]}
    for target_id in output_targets:
        target_outputs = normalized_by_id[target_id].setdefault("outputs", [])
        target_outputs.append({"name": "id", "value_type": "resource_name"})
    for route in normalized["resources"]:
        if not isinstance(route, dict) or route.get("resource_type") != "aws_apigatewayv2_route":
            continue
        arguments = route.get("arguments")
        reference = arguments.get("target") if isinstance(arguments, dict) else None
        if (
            isinstance(reference, dict)
            and set(reference) == {"kind", "resource_id", "output_name", "value_type"}
            and reference.get("kind") == "resource_reference"
            and reference.get("resource_id") in output_targets | {
                target_id for target_id, _ in route_targets
            }
            and isinstance(reference.get("output_name"), str)
            and _OUTPUT_PATH.fullmatch(reference["output_name"])
            and reference.get("value_type") == "resource_name"
        ):
            reference["output_name"] = "id"
    return normalized


def normalize_api_gateway_stage_deployment_reference(output: Any) -> Any:
    """Bind an API Gateway v2 stage deployment_id to a declared deployment id.

    Repair only the exact typed stage.deployment_id edge to a declared API
    Gateway v2 deployment. The provider schema validates the computed id output;
    ambiguous or malformed graphs remain unchanged for strict validation.
    """
    if not isinstance(output, dict) or not isinstance(output.get("resources"), list):
        return output
    resources = output["resources"]
    resource_ids = [
        resource.get("resource_id")
        for resource in resources
        if isinstance(resource, dict) and isinstance(resource.get("resource_id"), str)
    ]
    if (
        len(resource_ids) != len(resources)
        or len(resource_ids) != len(set(resource_ids))
        or any(not _RESOURCE_ID.fullmatch(value) for value in resource_ids)
    ):
        return output
    by_id = {resource["resource_id"]: resource for resource in resources}
    stage_targets: list[tuple[str, dict[str, Any]]] = []
    output_targets: set[str] = set()
    for stage in resources:
        if not isinstance(stage, dict) or stage.get("resource_type") != "aws_apigatewayv2_stage":
            continue
        arguments = stage.get("arguments")
        reference = arguments.get("deployment_id") if isinstance(arguments, dict) else None
        if (
            not isinstance(reference, dict)
            or set(reference) != {"kind", "resource_id", "output_name", "value_type"}
            or reference.get("kind") != "resource_reference"
            or reference.get("value_type") != "resource_name"
            or not isinstance(reference.get("resource_id"), str)
            or not isinstance(reference.get("output_name"), str)
            or not _OUTPUT_PATH.fullmatch(reference["output_name"])
        ):
            continue
        target_id = reference["resource_id"]
        if not isinstance(target_id, str):
            continue
        deployment = by_id.get(target_id)
        if not isinstance(deployment, dict) or deployment.get("resource_type") != "aws_apigatewayv2_deployment":
            continue
        outputs = deployment.get("outputs", [])
        if not isinstance(outputs, list) or any(not isinstance(item, dict) for item in outputs):
            continue
        output_names = [item.get("name") for item in outputs]
        if any(not isinstance(name, str) for name in output_names) or len(output_names) != len(
            set(output_names)
        ):
            continue
        id_outputs = [item for item in outputs if item.get("name") == "id"]
        if id_outputs and (
            len(id_outputs) != 1
            or id_outputs[0].get("value_type") != "resource_name"
            or id_outputs[0].get("sensitive", False) is not False
        ):
            continue
        stage_targets.append((target_id, reference))
        if not id_outputs:
            output_targets.add(target_id)

    if not stage_targets:
        return output
    if all(reference.get("output_name") == "id" for _, reference in stage_targets) and not output_targets:
        return output

    normalized = copy.deepcopy(output)
    normalized_by_id = {resource["resource_id"]: resource for resource in normalized["resources"]}
    for target_id in output_targets:
        target_outputs = normalized_by_id[target_id].setdefault("outputs", [])
        target_outputs.append({"name": "id", "value_type": "resource_name"})
    stage_target_ids = output_targets | {target_id for target_id, _ in stage_targets}
    for stage in normalized["resources"]:
        if not isinstance(stage, dict) or stage.get("resource_type") != "aws_apigatewayv2_stage":
            continue
        arguments = stage.get("arguments")
        reference = arguments.get("deployment_id") if isinstance(arguments, dict) else None
        if (
            isinstance(reference, dict)
            and set(reference) == {"kind", "resource_id", "output_name", "value_type"}
            and reference.get("kind") == "resource_reference"
            and isinstance(reference.get("resource_id"), str)
            and reference.get("resource_id") in stage_target_ids
            and isinstance(reference.get("output_name"), str)
            and _OUTPUT_PATH.fullmatch(reference["output_name"])
            and reference.get("value_type") == "resource_name"
        ):
            reference["output_name"] = "id"
    return normalized


def normalize_lambda_http_response_target(output: Any) -> Any:
    """Retarget an HTTP probe only through one exact declared API graph.

    The proposal must already declare a uniquely connected API Gateway v2
    stage, exact-method route, and integration. Lambda-targeted assertions
    additionally require that the integration targets that Lambda. Route-
    targeted assertions additionally require that the route is the unique
    exact route for the assertion. ``ANY``, wildcard, and fallback routes are
    not accepted because API Gateway route precedence can send the request
    elsewhere. Missing, malformed, or ambiguous graphs are left unchanged for
    the strict contract validator to reject.
    """
    if (
        not isinstance(output, dict)
        or not isinstance(output.get("resources"), list)
        or not isinstance(output.get("health_assertions"), list)
    ):
        return output

    resources = output["resources"]
    resource_ids = [
        resource.get("resource_id")
        for resource in resources
        if isinstance(resource, dict) and isinstance(resource.get("resource_id"), str)
    ]
    if len(resource_ids) != len(resources) or len(resource_ids) != len(set(resource_ids)):
        return output
    by_id = {resource["resource_id"]: resource for resource in resources}

    def reference_target(
        value: Any,
        *,
        resource_type: str,
        value_type: str,
    ) -> dict[str, Any] | None:
        if (
            not isinstance(value, dict)
            or set(value) != {"kind", "resource_id", "output_name", "value_type"}
            or value.get("kind") != "resource_reference"
            or value.get("value_type") != value_type
            or not isinstance(value.get("resource_id"), str)
            or not isinstance(value.get("output_name"), str)
            or not _OUTPUT_PATH.fullmatch(value["output_name"])
        ):
            return None
        target = by_id.get(value["resource_id"])
        if not isinstance(target, dict) or target.get("resource_type") != resource_type:
            return None
        outputs = target.get("outputs", [])
        if not isinstance(outputs, list) or any(not isinstance(item, dict) for item in outputs):
            return None
        matching = [item for item in outputs if item.get("name") == value["output_name"]]
        if (
            len(matching) != 1
            or matching[0].get("value_type") != value_type
            or matching[0].get("sensitive", False) is not False
        ):
            return None
        return target

    def argument(resource: dict[str, Any], name: str) -> Any:
        arguments = resource.get("arguments")
        return arguments.get(name) if isinstance(arguments, dict) else None

    repaired: dict[int, str] = {}
    for index, assertion in enumerate(output["health_assertions"]):
        if not isinstance(assertion, dict) or assertion.get("kind") != "http_response":
            continue
        target_id = assertion.get("target_resource_id")
        target = by_id.get(target_id) if isinstance(target_id, str) else None
        if not isinstance(target, dict):
            continue
        target_type = target.get("resource_type")
        if target_type not in {"aws_lambda_function", "aws_apigatewayv2_route"}:
            continue
        method = assertion.get("method")
        path = assertion.get("path")
        if not isinstance(method, str) or not isinstance(path, str):
            continue

        candidate_stages: set[str] = set()
        matching_routes: set[str] = set()
        for stage in resources:
            if not isinstance(stage, dict) or stage.get("resource_type") != "aws_apigatewayv2_stage":
                continue
            api = reference_target(
                argument(stage, "api_id"),
                resource_type="aws_apigatewayv2_api",
                value_type="resource_name",
            )
            if api is None:
                continue
            api_id = api["resource_id"]
            exact_route_ids: set[str] = set()
            for route in resources:
                if not isinstance(route, dict) or route.get("resource_type") != "aws_apigatewayv2_route":
                    continue
                route_api = reference_target(
                    argument(route, "api_id"),
                    resource_type="aws_apigatewayv2_api",
                    value_type="resource_name",
                )
                if (
                    route_api is not None
                    and route_api["resource_id"] == api_id
                    and argument(route, "route_key") == f"{method} {path}"
                ):
                    exact_route_ids.add(route["resource_id"])
            if len(exact_route_ids) != 1:
                continue
            for route in resources:
                if not isinstance(route, dict) or route.get("resource_type") != "aws_apigatewayv2_route":
                    continue
                route_api = reference_target(
                    argument(route, "api_id"),
                    resource_type="aws_apigatewayv2_api",
                    value_type="resource_name",
                )
                route_key = argument(route, "route_key")
                if (
                    route_api is None
                    or route_api["resource_id"] != api_id
                    or not isinstance(route_key, str)
                    or route_key != f"{method} {path}"
                    or route["resource_id"] not in exact_route_ids
                ):
                    continue
                if target_type == "aws_apigatewayv2_route" and route["resource_id"] != target_id:
                    continue
                integration = reference_target(
                    argument(route, "target"),
                    resource_type="aws_apigatewayv2_integration",
                    value_type="resource_name",
                )
                if integration is None:
                    continue
                integration_api = reference_target(
                    argument(integration, "api_id"),
                    resource_type="aws_apigatewayv2_api",
                    value_type="resource_name",
                )
                integration_function = reference_target(
                    argument(integration, "integration_uri"),
                    resource_type="aws_lambda_function",
                    value_type="aws_arn",
                )
                if (
                    integration_api is not None
                    and integration_api["resource_id"] == api_id
                    and (
                        target_type == "aws_apigatewayv2_route"
                        or (
                            integration_function is not None
                            and integration_function["resource_id"] == target_id
                        )
                    )
                ):
                    matching_routes.add(route["resource_id"])
                    candidate_stages.add(stage["resource_id"])

        if len(matching_routes) == 1 and len(candidate_stages) == 1:
            repaired[index] = next(iter(candidate_stages))

    if not repaired:
        return output
    normalized = copy.deepcopy(output)
    for index, stage_id in repaired.items():
        normalized["health_assertions"][index]["target_resource_id"] = stage_id
    return normalized


def _resource_id_slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")
    if not slug:
        slug = "resource"
    if not slug[0].isalpha():
        slug = f"r-{slug}"
    return slug[:24].rstrip("-") or "resource"


def _resource_id_with_suffix(slug: str, original: str, occupied: set[str]) -> str | None:
    digest = hashlib.sha256(original.encode("utf-8")).hexdigest()
    for length in (6, 8, 10, 12, 16, 24, 32, 48, 64):
        suffix = f"-{digest[:length]}"
        candidate = f"{slug[: 24 - len(suffix)].rstrip('-')}{suffix}"
        if candidate not in occupied and _RESOURCE_ID.fullmatch(candidate):
            return candidate
    return None


def _rewrite_typed_references(value: Any, mapping: dict[str, str]) -> Any:
    if isinstance(value, dict):
        is_reference = value.get("kind") == "resource_reference"
        rewritten = {}
        for key, nested in value.items():
            if is_reference and key == "resource_id" and isinstance(nested, str):
                rewritten[key] = mapping.get(nested, nested)
            else:
                rewritten[key] = _rewrite_typed_references(nested, mapping)
        return rewritten
    if isinstance(value, list):
        return [_rewrite_typed_references(item, mapping) for item in value]
    return value


def normalize_managed_lambda_secret_reference(output: Any) -> Any:
    """Bind one Lambda secret-ARN consumer to the unique managed RDS secret output.

    No value is logged or retained in the normalized result. Ambiguous or
    unsupported shapes remain untouched for strict contract validation. A
    typed reference is normalized only when it already targets the sole RDS
    resource, declares the secret-reference type, and names an undeclared
    output; references to another resource or a declared output are left for
    ordinary validation.
    """
    if not isinstance(output, dict) or not isinstance(output.get("resources"), list):
        return output
    resources = output["resources"]
    resource_ids = [
        resource.get("resource_id")
        for resource in resources
        if isinstance(resource, dict) and isinstance(resource.get("resource_id"), str)
    ]
    if len(resource_ids) != len(resources) or len(resource_ids) != len(set(resource_ids)):
        return output
    databases = [
        resource
        for resource in resources
        if isinstance(resource, dict)
        and isinstance(resource.get("resource_type"), str)
        and resource.get("resource_type") in {"aws_db_instance", "aws_rds_cluster"}
    ]
    if len(databases) != 1:
        return output
    database = databases[0]
    arguments = database.get("arguments")
    outputs = database.get("outputs", [])
    if not isinstance(arguments, dict) or not isinstance(outputs, list):
        return output
    password_field = {
        "aws_db_instance": "password",
        "aws_rds_cluster": "master_password",
    }[database["resource_type"]]
    if password_field in arguments and not isinstance(arguments[password_field], str):
        return output
    managed_password = arguments.get("manage_master_user_password")
    if managed_password is not None and type(managed_password) is not bool:
        return output

    secret_outputs = [
        item
        for item in outputs
        if isinstance(item, dict) and item.get("value_type") == "secret_reference"
    ]
    if len(secret_outputs) > 1:
        return output
    canonical_output = next(
        (
            item
            for item in outputs
            if isinstance(item, dict)
            and item.get("name") == "master_user_secret[0].secret_arn"
        ),
        None,
    )
    if canonical_output is not None and canonical_output not in secret_outputs:
        # Do not overwrite a differently typed value at the trusted output name.
        return output

    candidates: list[tuple[dict[str, Any], str]] = []
    database_id = database.get("resource_id")
    if not isinstance(database_id, str) or not _RESOURCE_ID.fullmatch(database_id):
        return output
    declared_output_names = {
        item.get("name")
        for item in outputs
        if isinstance(item, dict) and isinstance(item.get("name"), str)
    }
    for resource in resources:
        if not isinstance(resource, dict) or resource.get("resource_type") != "aws_lambda_function":
            continue
        lambda_arguments = resource.get("arguments")
        if not isinstance(lambda_arguments, dict):
            continue
        environment = lambda_arguments.get("environment")
        if not isinstance(environment, list) or not environment or not isinstance(environment[0], dict):
            continue
        variables = environment[0].get("variables")
        if not isinstance(variables, dict):
            continue
        for name, value in variables.items():
            if isinstance(name, str) and _LAMBDA_SECRET_ARN_NAME.fullmatch(name) and (
                isinstance(value, str)
                or (
                    isinstance(value, dict)
                    and value.get("kind") == "resource_reference"
                    and value.get("resource_id") == database_id
                    and value.get("value_type") == "secret_reference"
                    and isinstance(value.get("output_name"), str)
                    and _OUTPUT_PATH.fullmatch(value["output_name"])
                    and value.get("output_name") not in declared_output_names
                )
            ):
                candidates.append((resource, name))
    if len(candidates) != 1:
        return output

    lambda_resource, variable_name = candidates[0]
    resource_id = database_id
    if not isinstance(resource_id, str) or not _RESOURCE_ID.fullmatch(resource_id):
        return output
    if not isinstance(lambda_resource.get("resource_id"), str) or not _RESOURCE_ID.fullmatch(
        lambda_resource["resource_id"]
    ):
        return output
    if resource_id == lambda_resource["resource_id"]:
        return output

    normalized = copy.deepcopy(output)
    normalized_resources = normalized["resources"]
    normalized_database = next(
        resource
        for resource in normalized_resources
        if isinstance(resource, dict) and resource.get("resource_id") == resource_id
    )
    # Never retain model-authored master credentials. The AWS-managed value
    # replaces this field and is exposed only through the supported secret ARN.
    normalized_database["arguments"].pop(password_field, None)
    normalized_database["arguments"]["manage_master_user_password"] = True
    normalized_outputs = normalized_database.setdefault("outputs", [])
    if secret_outputs:
        normalized_output = next(item for item in normalized_outputs if item in secret_outputs)
        normalized_output["name"] = "master_user_secret[0].secret_arn"
        normalized_output["sensitive"] = True
    else:
        normalized_outputs.append(
            {
                "name": "master_user_secret[0].secret_arn",
                "value_type": "secret_reference",
                "sensitive": True,
            }
        )
    normalized_lambda = next(
        resource
        for resource in normalized_resources
        if isinstance(resource, dict)
        and resource.get("resource_id") == lambda_resource["resource_id"]
    )
    normalized_lambda["arguments"]["environment"][0]["variables"][variable_name] = {
        "kind": "resource_reference",
        "resource_id": resource_id,
        "output_name": "master_user_secret[0].secret_arn",
        "value_type": "secret_reference",
    }
    return normalized


def trusted_context(
    approved_plan: dict[str, Any], source_revision: str | None
) -> dict[str, str]:
    target = approved_plan.get("target") or {}
    requirements = approved_plan.get("requirements") or {}
    region = str(target.get("region") or requirements.get("region") or "")
    if not region:
        raise ModelGatewayUnavailable("approved plan has no trusted AWS region")
    revision = (
        source_revision
        or str(approved_plan.get("revision_id") or approved_plan.get("revision") or "")
        or model_input_digest(approved_plan)
    )
    return {"source_revision": revision, "region": region}


def bind_generation_context(
    document: dict[str, Any], context: dict[str, str]
) -> tuple[dict[str, Any], str]:
    """Add a digest over immutable trusted inputs before the model call."""
    bound = {**document, "trusted_generation_context": dict(context)}
    digest = model_input_digest(bound)
    bound["trusted_generation_context"]["context_digest"] = digest
    return bound, digest


def validate_generation_context(
    proposal: GeneratedDeploymentProposal, context: dict[str, str], digest: str
) -> None:
    if proposal.source_revision != context["source_revision"]:
        raise ModelGatewayUnavailable("Nova proposal source revision did not match trusted input")
    if proposal.context_digest != digest:
        raise ModelGatewayUnavailable("Nova proposal context digest did not match trusted input")
    if proposal.requirements.region != context["region"]:
        raise ModelGatewayUnavailable("Nova proposal region did not match trusted input")
