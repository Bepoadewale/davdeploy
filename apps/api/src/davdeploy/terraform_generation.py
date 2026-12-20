"""Nova-governed, revision-bound Terraform proposal generation.

Generated output remains plan-only. It cannot access credentials or execute
Terraform; trusted callers must validate a real saved plan before approval.
"""

from __future__ import annotations

import math
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from pydantic import ValidationError

from davdeploy.contracts import (
    EvidenceRef,
    ModelPurpose,
    ModelRequest,
    ModelResponse,
    ModelUsage,
    TenantScope,
)
from davdeploy.generated_deployment_contract import (
    CREDENTIAL_VALUE_CATEGORIES,
    HEALTH_ASSERTION_TARGET_RESOURCE_TYPES,
    SECRET_REFERENCE_LOCATION_CATEGORIES,
    GeneratedDeploymentProposal,
    IncompatibleHealthTargetError,
    InvalidCredentialValueError,
    InvalidSecretReferenceLocationError,
    terraform_resource_blocks,
)
from davdeploy.model_gateway import (
    NOVA_2_LITE_MODEL_ID,
    FallbackModelGateway,
    ModelCallPolicy,
    ModelGateway,
    ModelGatewayUnavailable,
    configured_model_gateway,
    guarded_generate_structured,
    model_input_digest,
)
from davdeploy.nova_contract_generation import (
    _API_GATEWAY_ID_CONSUMERS,
    bind_generation_context,
    has_duplicate_generated_resource_ids,
    normalize_api_gateway_id_reference,
    normalize_api_gateway_integration_target,
    normalize_api_gateway_stage_deployment_reference,
    normalize_generated_resource_ids,
    normalize_generated_resource_names,
    normalize_iam_role_lambda_arn_reference,
    normalize_iam_role_policy_name_reference,
    normalize_lambda_apigatewayv2_invoke_arn_reference,
    normalize_lambda_http_response_target,
    normalize_managed_lambda_secret_reference,
    trusted_context,
    validate_generation_context,
)
from davdeploy.nova_plan_access import PLAN_ACCESS_ARGUMENT_FIELDS, SUPPORTED_PLAN_RESOURCE_TYPES

_RESOURCE_CREDENTIAL_EXAMPLE = (
    "For `credential_value`, inspect every resource argument and remove each literal password, "
    "secret, token, credential, credential-bearing connection string, or ARN string; never copy "
    "a generated credential into another field. Preserve the selected architecture and required "
    "application behavior. When a Lambda consumes an AWS-managed RDS master secret through the "
    "typed binding, use an `aws_rds_cluster`; that binding does not support "
    "`aws_db_instance`. Set "
    '`"manage_master_user_password":true`, declare the sensitive '
    '`"master_user_secret[0].secret_arn"` output with type `secret_reference`, and do not include '
    "`password` or `master_password` arguments. When a Lambda needs the secret, express the "
    "relationship only in `managed_rds_secret_consumers`, using the declared database, Lambda, "
    "and matching `aws_iam_role_policy` resource IDs plus an environment variable ending in "
    "`_SECRET_ARN`. Omit that selected variable key from the Lambda `environment.variables` map; "
    "preserve the other entries in one environment block. Trusted code inserts the fixed typed "
    "reference into the Lambda environment "
    "and the fixed RDS-managed secret grant into that role policy. Do not author the reference "
    "or IAM policy inside `arguments`; do not embed a username/password in `DATABASE_URL`. "
    "If the required application cannot consume this safe reference, report the limitation "
    "instead of inventing a value or changing requirements. Use this only for database "
    "credentials; omit the relationship when the application does not need it. Never put a "
    "secret value or ARN string in the proposal. "
)

_RESOURCE_NAME_GUIDANCE = (
    "The Terraform `name` is a local label, separate from `resource_id`. Use a `name` matching "
    "^[a-z][a-z0-9_]{0,62}$: lowercase letters, digits, and underscores only; no hyphens, "
    "uppercase, spaces, or punctuation. Keep the stable `resource_id` matching "
    "^[a-z][a-z0-9-]{0,23}$ with lowercase letters, digits, and optional hyphens. Valid pairs: "
    "resource_id=db-primary with name=primary_database; resource_id=job-queue with name=job_queue. "
    "Never copy a hyphenated resource_id into the Terraform `name` field."
)
_COMBINED_RESOURCE_COMPLETENESS_AND_IDENTIFIERS_GUIDANCE = (
    "Repair every reported resource issue together in one complete proposal. Every resource must "
    "include a concise, nonempty `rationale` tied to an explicit customer requirement. Give each "
    "resource a unique `resource_id` matching `^[a-z][a-z0-9-]{0,23}$` and a separate Terraform "
    "`name` matching `^[a-z][a-z0-9_]{0,62}$`; IDs use lowercase letters, digits, and hyphens, "
    "while names use lowercase letters, digits, and underscores. Keep all references copied exactly "
    "from their declared resource IDs. Return every resource as a complete object, preserve the "
    "selected architecture, resource graph, requirements, and already-valid fields, and do not add "
    "or remove resources to avoid validation."
)
_RESOURCE_TYPE_GUIDANCE = (
    "Set resource_type to the intended AWS provider resource identifier using the exact format "
    "^aws_[a-z0-9_]{2,120}$: lowercase `aws_`, followed by lowercase letters, digits, or "
    "underscores. Preserve the intended behavior and all customer requirements. Do not use a "
    "different type to bypass the fixed plan-access profile; if no supported type meets the "
    "requirement, report the limitation."
)

_GENERIC_VALIDATION_GUIDANCE = (
    "The proposal did not match the typed deployment contract. Regenerate the complete proposal "
    "with every required field using its exact JSON type and an allowed value. Preserve the trusted "
    "revision, region, account, and context exactly; do not infer or change them."
)
_UNKNOWN_RESOURCE_FIELD_GUIDANCE = (
    "Correct the indicated resources[*] field to match the typed deployment contract. Use the exact "
    "JSON type and allowed value for that field; preserve the declared resource IDs and trusted context."
)
_RESOURCE_LIST_GUIDANCE = (
    "`resources` must be a JSON array containing 1 to 200 complete resource objects. Every object "
    "requires `resource_id`, `resource_type`, `name`, `arguments`, and `rationale`; only `depends_on` "
    "and `outputs` are optional. Do not wrap the array in another object or add undeclared fields. "
    "Keep resource IDs and Terraform addresses unique, preserve every customer requirement, and use "
    "literal JSON arguments with typed resource_reference objects for links."
)
_EMPTY_RESOURCE_LIST_GUIDANCE = (
    "`resources` cannot be empty; valid counts are 1 to 200, and the previous candidate contained "
    "zero resource objects. Rebuild the complete typed resource graph from the original customer "
    "requirements. For a workload that explicitly requires asynchronous processing, this is one "
    "valid resource object shape: "
    '`{"resource_id":"queue","resource_type":"aws_sqs_queue","name":"work_queue",'
    '"arguments":{"name":"nova-example-work-queue"},'
    '"rationale":"Provides the required asynchronous work queue."}`. '
    "Use this example only when an asynchronous queue is an approved requirement; otherwise choose "
    "the first real supported resource that contributes to the approved workload. Adapt the IDs, "
    "names, and arguments to that plan and include every resource needed for the full behavior. Do "
    "not return `[]`, add a placeholder resource, copy an unrelated example resource, or drop a hard "
    "requirement. Preserve the trusted revision, account, region, and context exactly. Each object "
    "requires `resource_id`, `resource_type`, `name`, `arguments`, and `rationale`; only `depends_on` "
    "and `outputs` are optional."
)
_RESOURCE_OBJECT_SHAPE_GUIDANCE = {
    "missing": (
        "Each resources[*] item must be a complete object with required fields "
        "resource_id, resource_type, name, arguments, and rationale. Only depends_on and outputs "
        "are optional. Preserve the selected architecture, resource identities, typed references, "
        "and trusted context."
    ),
    "extra_forbidden": (
        "Each resources[*] item may contain only resource_id, resource_type, name, arguments, "
        "depends_on, outputs, and rationale. Put AWS resource-specific attributes under arguments; "
        "remove wrapper or undeclared keys. Preserve the selected architecture, resource identities, "
        "typed references, and trusted context."
    ),
}
_RESOURCE_OBJECT_VALUE_ERROR_GUIDANCE = (
    "Correct the complete resources[*] object to satisfy the typed resource contract. Use a "
    "unique stable resource_id, an allowlisted resource_type, a valid local name, an arguments "
    "object, and a nonempty rationale; include only declared optional fields. Preserve the "
    "required workload behavior and trusted context."
)
_RESOURCE_REQUIRED_FIELD_GUIDANCE = {
    "resource_id": (
        "Add the required `resource_id` to this resource object. Use a unique stable identifier "
        "matching `^[a-z][a-z0-9-]{0,23}$`, and update references to use that declared identifier."
    ),
    "resource_type": (
        "Add the required `resource_type` to this resource object. Use the exact allowlisted AWS "
        "Terraform resource type matching `^aws_[a-z0-9_]{2,120}$`; do not substitute a different "
        "type to bypass policy or validation."
    ),
    "name": (
        "Add the required Terraform-local `name` to this resource object. Use lowercase letters, "
        "digits, and underscores only, matching `^[a-z][a-z0-9_]{0,62}$`; keep it distinct from "
        "the stable `resource_id`."
    ),
    "arguments": (
        "Add the required `arguments` object to this resource. Use only literal JSON values and "
        "provider-supported attributes needed for the approved workload; do not add expressions, "
        "credentials, provider/backend settings, or shell operations."
    ),
    "rationale": (
        "Add a nonempty `rationale` to every resource object in the complete proposal. In one "
        "concise sentence, name the matching capability from the trusted "
        "`approved_plan.architecture.required_capabilities` list and explain this resource's role "
        "in meeting it. Repeat this for resources whose other fields were already valid. Do not "
        "invent capabilities, omit resources, or weaken requirements."
    ),
}
_RESOURCE_RATIONALE_TASK_GUIDANCE = (
    "Every object in `resources` must include all five required keys: `resource_id`, "
    "`resource_type`, `name`, `arguments`, and `rationale`. Write the `rationale` field first in "
    "each resource object, then write the remaining required fields. Write a concise, nonempty "
    "rationale "
    "for each resource that names one matching capability from the trusted "
    "`approved_plan.architecture.required_capabilities` list and explains the resource's role "
    "in satisfying it. Example: an SQS queue selected for the required asynchronous-processing "
    "capability can say, `Provides the required asynchronous work queue.` Do not add a resource "
    "unless it directly supports a required capability or is a necessary dependency of one. On "
    "every repair, return the complete graph "
    "and include a rationale on every resource, even when that resource has no other reported error."
)
_COMBINED_SECRET_RESOURCE_REPAIR_GUIDANCE = (
    "When one repair attempt reports both `invalid_secret_reference_location` and "
    "an extra `proposal` field, repair every issue together in one complete response. Preserve "
    "the declared database, Lambda, role-policy resources, resource IDs, outputs, and customer "
    "behavior. For the supported RDS-managed master secret, describe the relationship exactly once "
    "in `managed_rds_secret_consumers` using the existing `database_resource_id`, "
    "`lambda_resource_id`, `role_policy_resource_id`, and an existing Lambda environment variable "
    "name ending in `_SECRET_ARN`. This typed binding is the only model-authored description of "
    "the link. For `lambda_other_argument`, remove every `secret_reference` object from all "
    "resource `arguments`, including the designated Lambda arguments. For `non_lambda_resource` "
    "on `aws_iam_role_policy`, omit `arguments.policy` entirely; trusted code compiles its "
    "complete fixed policy from the binding. "
    "Do not move, copy, or wrap a reference or policy inside another argument, add a resource, "
    "remove a requirement, or change the graph. For an unclassified extra `proposal` field, "
    "return exactly one tool envelope with one complete typed proposal; do not add an inner "
    "`proposal` property or drop valid fields. Recheck every reported issue across the complete "
    "proposal before returning."
)
_RDS_SECRET_OUTPUT_AND_RESOURCE_COMPLETENESS_GUIDANCE = (
    "For every exact `managed_rds_secret_consumers` binding, keep the declared database, Lambda, "
    "and matching role-policy resources. The database must be an `aws_rds_cluster` with "
    "`arguments.manage_master_user_password=true` and one declared output shaped exactly as "
    '`{"name":"master_user_secret[0].secret_arn","value_type":"secret_reference",'
    '"sensitive":true}`. Keep every resource object complete with `resource_id`, `resource_type`, '
    "`name`, `arguments`, and a concise nonempty `rationale`; only `depends_on` and `outputs` "
    "are optional. Return all resources and typed links in one complete proposal. Do not add or "
    "remove resources, change requirements, or use a secret output on any other resource type. "
    "For each bound Lambda, keep its environment as one block and omit the binding-selected "
    "`_SECRET_ARN` variable key from `arguments.environment.variables`; trusted code inserts the "
    "typed reference while preserving unrelated environment entries."
)
_COMBINED_RDS_OUTPUT_AND_PROPOSAL_REPAIR_GUIDANCE = (
    "Repair every reported issue in one complete response. Return exactly one tool envelope with "
    "one complete typed proposal and no extra `proposal` child. Preserve every required resource, "
    "ID, typed link, output, and customer behavior. For an exact "
    "`managed_rds_secret_consumers` binding, the declared `aws_rds_cluster` must have "
    "`arguments.manage_master_user_password=true` and this exact sensitive output: "
    '`{"name":"master_user_secret[0].secret_arn","value_type":"secret_reference",'
    '"sensitive":true}`. Keep every resource complete and add a concise nonempty `rationale` '
    "to each resource, including resources with otherwise valid fields. Keep the relationship "
    "in `managed_rds_secret_consumers`; do not add/remove resources, rewrite unrelated outputs, "
    "discard valid fields, or weaken the selected architecture."
)
_COMBINED_SECRET_RATIONALE_AND_PROPOSAL_REPAIR_GUIDANCE = (
    "Repair the secret-reference locations, every missing resource rationale, and the proposal "
    "envelope together in one complete response. Return exactly one tool envelope with one "
    "complete typed proposal: put all proposal fields inside its single `proposal` property, "
    "with no nested `proposal` and no sibling proposal fields. Preserve the existing resource "
    "graph, IDs, typed links, customer requirements, health checks, cost assumptions, and trusted "
    "context. For the existing RDS-managed credential consumer, express the link once in the "
    "top-level `managed_rds_secret_consumers` list using the existing database, Lambda, and "
    "role-policy resource IDs plus an existing Lambda environment variable name ending in "
    "`_SECRET_ARN`. On that existing `aws_rds_cluster`, set "
    "`arguments.manage_master_user_password=true` and declare the exact sensitive output "
    '`{"name":"master_user_secret[0].secret_arn","value_type":"secret_reference",'
    '"sensitive":true}`. Remove every model-authored `secret_reference` object from resource '
    "arguments, including the Lambda arguments; omit `arguments.policy` on the designated "
    "`aws_iam_role_policy` so trusted code compiles only its fixed grant. Do not invent a secret "
    "value or ARN, add or remove resources, or alter the selected architecture. Add one concise, "
    "nonempty `rationale` to every resource in the complete proposal, including resources whose "
    "other fields were already valid."
)
_TOP_LEVEL_PROPOSAL_WRAPPER_GUIDANCE = (
    "The tool input root must contain exactly one property: `proposal`. Put every typed proposal "
    "field—including `contract_version`, `source_revision`, `context_digest`, `resources`, "
    "`requirements`, `recovery`, `cost_assumptions`, `health_assertions`, `assumptions`, and "
    "`limitations`—inside that `proposal` object. Do not put any of those fields beside it at "
    "the root, add sibling fields, or nest another `proposal`. When repairing this error, check "
    "the tool envelope and the typed proposal as separate levels: return exactly one `proposal` "
    "wrapper containing the complete typed object, without copying its fields to the envelope or "
    "adding another wrapper. Correct every other reported field in that same complete response. "
    "If feedback also identifies resources[*] fields, rebuild each resource as one complete object "
    "with resource_id, resource_type, name, arguments, and rationale, plus only optional depends_on "
    "and outputs; fix every listed field in that same inner typed proposal. Preserve every required "
    "field and trusted value. A fixed wrapper issue of `proposal_wrapper_depth_exceeded`, "
    "`proposal_wrapper_sibling_mismatch`, or `proposal_wrapper_inner_shape_unrecognized` means "
    "return exactly one tool envelope containing one complete typed proposal; put its typed fields "
    "directly inside the `proposal` property, without another wrapper or mismatched siblings."
)
_PROPOSAL_EXTRA_CHILD_GUIDANCE = (
    "The typed proposal fields are already at the response root. Remove the extra root-level "
    "`proposal` child and preserve the complete typed fields at the root. Do not wrap the root "
    "again, merge unrecognized child data, or drop any valid typed fields. Correct every other "
    "reported issue in the same complete proposal."
)
_PROPOSAL_WRAPPER_SHAPE_GUIDANCE = (
    "Return exactly one valid typed proposal object in the required tool envelope. Keep all typed "
    "proposal fields together at the same level; do not add a duplicate `proposal` property, "
    "merge unknown wrapper data, or discard valid fields. Correct every other reported issue "
    "in the same complete proposal."
)
_UNCLASSIFIED_PROPOSAL_FIELD_GUIDANCE = (
    "The typed validator found an extra `proposal` field but could not safely identify its wrapper "
    "shape. Rebuild the response to the exact tool schema: one `proposal` envelope containing one "
    "complete typed proposal. Put each typed field at its declared level, do not nest another "
    "`proposal`, and do not discard any required fields or trusted values. Correct every other "
    "reported issue in the same complete response."
)
_SECRET_CONSUMER_BINDING_NOT_COMPILED_GUIDANCE = (
    "The typed `managed_rds_secret_consumers` binding was not compiled, so its fixed locations "
    "were not checked. Keep the database cluster with `manage_master_user_password` true. Keep the "
    "Lambda `environment` as one block with `variables`; omit the binding-selected `_SECRET_ARN` "
    "variable key from `arguments.environment.variables` entirely so trusted code can insert its "
    "reference. Preserve every other environment variable. On the designated "
    "`aws_iam_role_policy`, "
    "omit `arguments.policy` entirely so trusted code can compile the fixed grant; do not author "
    "an IAM policy document or typed secret reference there. Correct every other reported issue "
    "in the same complete response."
)
_SECRET_CONSUMER_RESOURCE_TYPE_REPAIR_GUIDANCE = (
    "Correct the existing `managed_rds_secret_consumers` binding without changing the resource "
    "graph: `database_resource_id` must reference the declared `aws_rds_cluster`, "
    "`lambda_resource_id` must reference the declared `aws_lambda_function`, and "
    "`role_policy_resource_id` must reference the declared inline `aws_iam_role_policy` (not an "
    "`aws_iam_policy`). Keep the cluster's `manage_master_user_password=true` and exact sensitive "
    "`master_user_secret[0].secret_arn` output. Keep the Lambda environment as one block with a "
    "literal `variables` map, omit only the binding-selected `_SECRET_ARN` key, and omit "
    "`arguments.policy` from the selected inline role policy so trusted code compiles the fixed "
    "grant. Preserve all unrelated resources and values; do not add resources or author secret "
    "references or IAM policy documents."
)
_SECRET_CONSUMER_ROLE_POLICY_TYPE_REPAIR_GUIDANCE = (
    "The `role_policy_resource_type_mismatch` category means the binding currently selects a "
    "declared resource whose `resource_type` is not `aws_iam_role_policy`. Inspect the complete "
    "`resources` list and set `role_policy_resource_id` to the `resource_id` of an existing "
    "resource whose type is exactly `aws_iam_role_policy`. Do not select `aws_iam_policy`, "
    "`aws_iam_role_policy_attachment`, or `aws_iam_role`. Preserve the binding's existing "
    "database and Lambda IDs, environment variable, resource graph, outputs, and customer "
    "requirements. Do not add, convert, rename, or remove resources to satisfy this binding. "
    "If no declared inline role policy exists, keep the graph and report that limitation. Keep "
    "`arguments.policy` omitted from the selected inline policy so trusted code compiles the "
    "fixed grant; do not author the policy or secret reference."
)
_COMBINED_LAMBDA_SECRET_AND_ROLE_POLICY_BINDING_GUIDANCE = (
    "Repair both reported secret-link issues in one complete proposal. Preserve the existing "
    "database, Lambda, inline role-policy resources, resource IDs, outputs, requirements, and "
    "customer behavior. Remove every model-authored `secret_reference` object from all resource "
    "arguments, including every Lambda argument; express the existing link exactly once in "
    "`managed_rds_secret_consumers` using the existing database, Lambda, and role-policy IDs and "
    "an existing Lambda environment variable ending in `_SECRET_ARN`. The role-policy ID must "
    "identify an already-declared inline `aws_iam_role_policy`, not an `aws_iam_policy`; do not "
    "change or invent resource IDs to satisfy this binding. Keep the database's managed password "
    "and exact sensitive `master_user_secret[0].secret_arn` output. Omit the binding-selected "
    "`_SECRET_ARN` variable from the Lambda arguments and omit `arguments.policy` from the inline "
    "role policy so trusted code compiles the fixed reference and grant. Do not add/remove resources, "
    "author a secret reference or policy document, or weaken the requirement. If the existing graph "
    "does not contain a matching inline policy, preserve the graph and report that limitation."
)
_COMBINED_LAMBDA_SECRET_VALUE_AND_BINDING_CONFLICT_GUIDANCE = (
    "Repair the Lambda secret-value and managed-secret binding conflict together in one complete "
    "proposal. Preserve the existing database, Lambda, and inline role-policy resources, IDs, "
    "outputs, requirements, and customer behavior. Remove every model-authored secret-like value "
    "from both Lambda and role-policy resource arguments; do not copy, transform, or replace a "
    "secret with a placeholder or typed `secret_reference`. Express the existing AWS-managed RDS "
    "link exactly once in `managed_rds_secret_consumers` using the existing database, Lambda, and "
    "inline role-policy IDs and the existing Lambda variable ending in `_SECRET_ARN`. Omit that "
    "binding-selected variable key entirely from `arguments.environment.variables` so trusted code "
    "can insert the validated reference; preserve unrelated environment variables. Keep the "
    "database managed password and exact sensitive `master_user_secret[0].secret_arn` output. On "
    "the designated `aws_iam_role_policy`, omit `arguments.policy` entirely so trusted code compiles "
    "the fixed grant; do not author its policy or secret reference. Do not add/remove resources, "
    "change IDs or types, choose a different variable, author a secret reference or policy document, "
    "or weaken the requirement. If the existing graph cannot support the binding safely, preserve "
    "it and report that limitation."
)
_SECRET_CONSUMER_ENVIRONMENT_REPAIR_GUIDANCE = (
    "Repair the selected managed RDS secret consumer without changing the resource graph. Keep "
    "the Lambda `environment` as exactly one block with a literal `variables` map. Preserve all "
    "unrelated variable names and values, but omit the binding-selected `_SECRET_ARN` variable key "
    "from `arguments.environment.variables` entirely; do not put a literal, placeholder, or typed "
    "reference under that key. Trusted code inserts the declared RDS secret reference there. Keep "
    "the exact database, Lambda, role-policy IDs and binding. If the existing environment shape "
    "cannot be represented safely, preserve the requirement and report the limitation."
)
_COMBINED_SECRET_BINDING_AND_RATIONALE_GUIDANCE = (
    "Repair the typed secret binding and every missing resource rationale in one complete "
    "response. Inside the `proposal` object, put exactly this four-key object in the "
    "`managed_rds_secret_consumers` array: "
    '`{"database_resource_id":"<existing database resource_id>",'
    '"lambda_resource_id":"<existing Lambda resource_id>",'
    '"role_policy_resource_id":"<existing role-policy resource_id>",'
    '"environment_variable_name":"<existing Lambda variable ending in _SECRET_ARN>"}`. '
    "Replace every placeholder with the exact existing proposal value; the angle-bracket text is "
    "illustrative and must not be copied. Include no other keys, references, secret values, or "
    "ARNs in this binding. Keep the existing database, Lambda, role-policy resources and their IDs. Keep the "
    "database as an `aws_rds_cluster` with `arguments.manage_master_user_password=true` and its "
    "exact sensitive `master_user_secret[0].secret_arn` output. Describe the relationship once in "
    "the top-level `managed_rds_secret_consumers` list, using those existing resource IDs and an "
    "existing Lambda environment variable name ending in `_SECRET_ARN`. Keep the Lambda "
    "`environment` as one block with `variables`, but omit that binding-selected variable key from "
    "the variables map entirely so trusted code inserts the reference. Preserve unrelated entries. "
    "Omit `arguments.policy` on the designated "
    "`aws_iam_role_policy`; trusted code compiles the fixed grant. Do not author an IAM policy, "
    "secret reference, secret value, or ARN in resource arguments. Add a concise nonempty "
    "`rationale` to every resource. Preserve all other resources, requirements, typed links, "
    "health checks, and trusted context; do not add or remove resources."
)
_COMBINED_RDS_PASSWORD_AND_RATIONALE_GUIDANCE = (
    "Repair the RDS password and every missing resource rationale together in one complete "
    "proposal. For an `aws_rds_cluster` with a literal `master_password`, remove that argument; "
    "when managed credentials are allowed, set `manage_master_user_password=true` and declare "
    "the exact sensitive `master_user_secret[0].secret_arn` output. If an existing Lambda consumes "
    "that credential, express the existing database, Lambda, inline role-policy IDs, and existing "
    "environment variable name ending in `_SECRET_ARN` once in `managed_rds_secret_consumers`; "
    "trusted code compiles the fixed reference and grant. Preserve an explicit managed-password "
    "opt-out and report the limitation instead of overriding it. Add a concise rationale to every "
    "resource, including resources without other errors, naming a matching trusted required "
    "capability and the resource's role. Preserve all existing IDs, resources, typed links, "
    "requirements, health checks, and trusted context; do not invent a binding or weaken the "
    "customer requirement."
)

_SECRET_BINDING_DIAGNOSTIC_CATEGORIES = frozenset(
    {
        "binding_shape_invalid",
        "environment_variable_name_invalid",
        "resource_id_unresolved",
        "database_resource_type_mismatch",
        "lambda_resource_type_mismatch",
        "role_policy_resource_type_mismatch",
        "duplicate_consumer_target",
        "database_secret_contract_invalid",
        "resource_arguments_invalid",
        "policy_placeholder_conflict",
        "lambda_environment_conflict",
        "lambda_environment_block_count_invalid",
        "lambda_environment_block_shape_invalid",
        "lambda_environment_variables_shape_invalid",
        "lambda_bound_environment_variable_conflict",
    }
)
_SECRET_OUTPUT_DIAGNOSTIC_CATEGORIES = frozenset(
    {
        "secret_output_resource_type_unsupported",
        "secret_output_name_unsupported",
        "secret_output_managed_password_not_enabled",
    }
)
_UNKNOWN_ARGUMENTS_FIELD_GUIDANCE = (
    "Correct resources[*].arguments to match the selected AWS provider resource schema. Use literal "
    "JSON values only; never add Terraform expressions, credentials, provider/backend settings, "
    "provisioners, or file and shell operations."
)
_UNKNOWN_OUTPUT_FIELD_GUIDANCE = (
    "Correct the indicated resources[*].outputs field to the typed output contract. Use a unique "
    "output name, a supported value type, and a declared provider output path; secret references are "
    "allowed only for an RDS-managed master secret ARN."
)
_UNKNOWN_HEALTH_FIELD_GUIDANCE = (
    "Correct the indicated health_assertions[*] field to the selected assertion kind's typed schema. "
    "Use only supported fields and reference declared resource IDs. A proposed assertion is not "
    "evidence that a health check ran."
)
_HEALTH_ASSERTION_OPERATION_GUIDANCE = (
    "Only a `database_roundtrip` health assertion may contain `operation`, and its value must be "
    "`write_read_delete`. Remove `operation` from every other health assertion kind. Preserve each "
    "assertion's kind, target, description, and other valid fields; do not remove or weaken a "
    "required health check."
)
_LAMBDA_HEALTH_ASSERTION_EXAMPLES = (
    "Choose health assertions by the behavior and resource being observed. "
    "`container_readiness` is only for App Runner or ECS; never target an "
    "`aws_lambda_function` with it. For HTTP behavior served by Lambda, use "
    "`http_response` targeting the declared API Gateway stage only when the "
    "declared API integration graph routes to that Lambda. Valid assertion: "
    '`{"kind":"http_response","target_resource_id":"api-stage",'
    '"path":"/health","method":"GET","expected_status_code":200,'
    '"description":"HTTP health endpoint responds"}`. For queued work, use '
    "`event_processing` targeting the declared Lambda and set "
    "`source_resource_id` to its declared SQS queue only when a declared "
    "`aws_lambda_event_source_mapping` references both. The mapping must use "
    "`arguments.event_source_arn` for a typed reference to the declared queue's "
    "`arn` output and `arguments.function_name` for a typed reference to the "
    "declared Lambda's `arn` output, both with `value_type` `aws_arn`. Example "
    "mapping arguments: "
    '`{"event_source_arn":{"kind":"resource_reference","resource_id":"queue",'
    '"output_name":"arn","value_type":"aws_arn"},"function_name":'
    '{"kind":"resource_reference","resource_id":"worker","output_name":"arn",'
    '"value_type":"aws_arn"},"enabled":true,"batch_size":1}`. '
    "Use the actual IDs and output names declared by the proposal. Valid assertion: "
    '`{"kind":"event_processing","target_resource_id":"worker",'
    '"source_resource_id":"queue",'
    '"description":"The queue message is processed"}`. If neither declared '
    "relationship preserves the original requirement, report that limitation. "
    "Do not invent or remove resources, substitute a different assertion, or "
    "weaken a customer health requirement. Before returning the proposal, verify that every "
    "`http_response` target is an `aws_apigatewayv2_stage` (or another allowed HTTP target), never "
    "an `aws_lambda_function`; for an API Gateway path, confirm the declared API, integration, "
    "and route connect the stage to the Lambda."
)
_HEALTH_PAYLOAD_SIZE_GUIDANCE = (
    "Set payload_size_bytes only on storage_roundtrip or queue_roundtrip, as an integer from 1 to "
    "4096 inclusive. Omit it for every other assertion kind. For http_response use max_response_bytes; "
    "for inference_response use minimum_response_bytes."
)
_ID_PATTERN_GUIDANCE = (
    "Treat resource IDs and references as short machine keys, not prose labels or AWS type names. "
    "Prefer IDs from "
    "this fixed vocabulary: api, web, app, db, files, bucket, table, queue, topic, events, worker, "
    "function, network, subnet, role, cache, logs. Declared resource IDs must be unique. For another "
    "resource with the same role, append a numeric suffix such as -2 or -3. Every ID must match "
    "^[a-z][a-z0-9-]{0,23}$: begin with a "
    "lowercase letter, use only lowercase letters, digits, and hyphens, and stay within 24 characters. "
    "Never use underscores, uppercase, spaces, dots, slashes, or long natural-language labels. Keep "
    "Terraform name as a separate snake_case local label; copy every reference exactly from its declared resource_id."
)
_DUPLICATE_RESOURCE_ID_GUIDANCE = (
    "At least two resources share a source `resource_id`, so their references are ambiguous. "
    "Regenerate the complete graph with a unique `resource_id` for every resource, then update "
    "each dependency, typed reference, health assertion, and cost assumption to the exact declared "
    "ID it targets. Resolve the intended target from trusted workload requirements; do not map "
    "every ambiguous reference to one resource or remove required behavior."
)
_UNKNOWN_COST_FIELD_GUIDANCE = (
    "Correct the indicated cost_assumptions[*] field to the typed cost schema. Reference a declared "
    "resource ID and report only supported usage assumptions; unknown prices must remain explicit."
)
_UNKNOWN_REQUIREMENTS_FIELD_GUIDANCE = (
    "Correct the indicated requirements field to its exact typed contract and allowed value. Preserve "
    "the trusted region, account, revision, and context."
)
_UNKNOWN_CONTRACT_FIELD_GUIDANCE = (
    "Correct the indicated contract field to its exact JSON type and allowed schema value. Regenerate "
    "the complete proposal while preserving all trusted context exactly."
)
_LAMBDA_CONTAINER_READINESS_GUIDANCE = (
    "`container_readiness` is for App Runner or ECS and cannot target Lambda. Keep the declared "
    "Lambda and original requirement. Follow the matching Lambda health assertion example in the "
    "generation task only when its required same-plan relationship is already declared. Otherwise "
    "report that limitation; do not invent resources or weaken the health requirement."
)
_LAMBDA_HTTP_RESPONSE_GUIDANCE = (
    "`http_response` cannot target an `aws_lambda_function` directly. Keep the HTTP assertion and "
    "the declared Lambda. For the selected API Gateway architecture, target the declared "
    "`aws_apigatewayv2_stage` that exposes the API and ensure its declared API, integration, and "
    "route connect to that Lambda. If this selected architecture's required API Gateway graph is "
    "incomplete, generate only the minimum graph needed to implement that already-selected API; "
    "do not add an unselected component, invent an arbitrary route or URL, change the assertion "
    "kind, remove the assertion, or weaken the customer requirement. If the approved architecture "
    "does not include a compatible HTTP path, report that limitation."
)
_API_GATEWAY_ROUTE_HTTP_RESPONSE_GUIDANCE = (
    "`http_response` cannot target an `aws_apigatewayv2_route` directly. Preserve the assertion "
    "kind, method, and path, and target the unique declared `aws_apigatewayv2_stage` whose API "
    "matches that exact route and its declared integration. Do not target a route or integration, "
    "invent a stage or route, or change or weaken the customer requirement. If the exact route, "
    "integration, or unique stage is absent or ambiguous, report that limitation."
)
_LAMBDA_EVENT_BINDING_GUIDANCE = (
    "Add an `aws_lambda_event_source_mapping` to the declared resources. Set "
    "`arguments.event_source_arn` to a typed `resource_reference` to the declared SQS "
    "queue's `arn` output and `arguments.function_name` to a typed `resource_reference` "
    "to the declared Lambda's `arn` output; both references use `value_type: aws_arn`. "
    "Example arguments: "
    '`{"event_source_arn":{"kind":"resource_reference","resource_id":"queue",'
    '"output_name":"arn","value_type":"aws_arn"},"function_name":'
    '{"kind":"resource_reference","resource_id":"worker","output_name":"arn",'
    '"value_type":"aws_arn"},"enabled":true,"batch_size":1}`. Replace `queue` and '
    "`worker` only with the existing SQS and Lambda resource IDs and use their exact "
    "declared `arn` outputs. Keep the `event_processing` health assertion and its queue "
    "source. If either declared resource or its ARN output is absent, report the limitation "
    "instead of inventing a resource, changing the assertion, or weakening the requirement."
)
_TYPED_REFERENCE_REPAIR_GUIDANCE = (
    "Resolve each resource_reference by its resource_id, then find that target's declared output "
    "whose name exactly matches output_name. If that output is absent, do not guess a path; use "
    "an existing provider-schema-valid output or report the limitation. If the output exists, "
    "copy its value_type exactly into the reference so the reference's value_type must exactly "
    "equal that output's value_type; leave resource_id and output_name alone. "
    "Known pairs: SQS queue output arn/aws_arn -> event_source_arn reference/aws_arn; Lambda "
    "output arn/aws_arn -> function_name reference/aws_arn; SQS output queue_url/aws_queue_url "
    "-> QUEUE_URL reference/aws_queue_url. For an RDS-managed secret, do not create a "
    "model-authored secret_reference object or "
    "rds_managed_secret_access policy in resource arguments. Add one top-level "
    "managed_rds_secret_consumers binding instead; trusted code inserts the typed reference and "
    "fixed grant. Never infer a type from the consuming field. "
    "When validation feedback includes target_resource_category, consumer_resource_category, "
    "output_value_type_category, or reference_value_type_category, those labels are bounded "
    "categories only; they contain no resource IDs, output names, argument paths, or values. "
    "Use the categories to regenerate references with the exact same declared-output and "
    "reference value type. Do not coerce, rename outputs, or change the selected architecture "
    "to make the types appear compatible. If a category is `other` or the supported contract "
    "does not establish a matching pair, preserve the requirement and report the limitation."
)
_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE = (
    "For an unknown_reference_output, the typed reference names an output that its target does "
    "not declare. Feedback may include fixed target_resource_category, consumer_resource_category, "
    "reference_value_type_category, and declared_output_type_categories labels. They contain no "
    "resource IDs, output names, argument paths, or generated values. Regenerate the complete "
    "proposal while preserving the target, consumer, and customer requirement. Declare only a "
    "provider-schema-valid output on that same target and make each reference's output_name match "
    "that declaration exactly; its value_type must equal the declared output's value_type. Use "
    "known provider outputs only when their exact path is supported by the target resource schema. "
    "If the schema does not establish a safe output for the required behavior, report the limitation "
    "instead of inventing an output or changing the architecture."
)
_UNKNOWN_REFERENCE_OUTPUT_NO_DECLARATIONS_GUIDANCE = (
    "The reference target declares no outputs. Preserve the same target, consumer, and customer "
    "requirement. Add only an output path confirmed by the initialized provider schema for that "
    "target resource, then make the reference's output_name match it exactly and copy its value_type. "
    "Do not invent an output, substitute a different resource, or weaken the requirement. If the "
    "provider schema does not expose a suitable output, report the limitation."
)
_SECURITY_GROUP_RDS_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE = (
    "Exact security-group-to-RDS repair: for the existing aws_security_group target and an "
    "aws_rds_cluster reference under arguments.vpc_security_group_ids, declare the target's "
    "provider-confirmed computed id output as "
    "{'name':'id','value_type':'resource_name'}. Keep the target resource_id unchanged. Put "
    "a typed resource_reference to that same target in the RDS cluster's "
    "vpc_security_group_ids list, with output_name=id and value_type=resource_name; for "
    "example shape only: "
    "{'kind':'resource_reference','resource_id':'<existing security-group resource_id>',"
    "'output_name':'id','value_type':'resource_name'}. Keep all other required arguments and "
    "security behavior. Do not use the security-group name or ARN, invent an output, or place "
    "this reference in another RDS argument. Apply this only to the exact feedback pair "
    "aws_security_group -> aws_rds_cluster with reference_field_category "
    "rds_vpc_security_group_ids. If the initialized provider schema does not confirm this "
    "shape, preserve the requirement and report the limitation."
)
_SECURITY_GROUP_RDS_UNKNOWN_REFERENCE_OUTPUT_PRIORITY = (
    "For unknown_reference_output feedback, apply the security-group-to-RDS repair only when "
    "target_resource_type is aws_security_group, consumer_resource_type is aws_rds_cluster, "
    "and reference_field_category is rds_vpc_security_group_ids. Do not apply it to other "
    "pairs or fields. "
    + _SECURITY_GROUP_RDS_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE
)
_IAM_ROLE_LAMBDA_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE = (
    "Exact IAM role-to-Lambda ARN repair: for the existing aws_iam_role target and existing "
    "aws_lambda_function consumer, declare the role's provider-confirmed computed ARN output "
    "as {'name':'arn','value_type':'aws_arn'}. Set the Lambda's existing role reference to "
    "that exact role resource_id, output_name='arn', and value_type='aws_arn'. Preserve the "
    "same role, Lambda, trust policy, graph, and customer behavior. Do not use a literal ARN, "
    "add or replace resources, or weaken requirements. Apply this only when feedback reports "
    "target_resource_type=aws_iam_role, consumer_resource_type=aws_lambda_function, "
    "reference_value_type_category=aws_arn, and reference_field_category=lambda_execution_role. The normal "
    "initialized-provider-schema, typed-reference, and policy checks still decide whether the "
    "proposal is valid; if that exact output is unavailable, report the limitation."
)
_IAM_ROLE_LAMBDA_UNKNOWN_REFERENCE_OUTPUT_PRIORITY = (
    "For unknown_reference_output feedback, use the IAM role-to-Lambda ARN repair only when "
    "target_resource_type is aws_iam_role, consumer_resource_type is aws_lambda_function, "
    "reference_value_type_category is aws_arn, and reference_field_category is "
    "lambda_execution_role. Do not "
    "apply it to other pairs, value types, or fields. "
    + _IAM_ROLE_LAMBDA_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE
)
_LAMBDA_API_GATEWAY_V2_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE = (
    "Exact Lambda-to-API Gateway v2 integration repair: on the existing "
    "`aws_lambda_function` target, declare the provider-computed `invoke_arn` output "
    "as `{'name':'invoke_arn','value_type':'aws_arn'}`. Keep the existing "
    "`aws_apigatewayv2_integration` and its `integration_uri`; set that typed "
    "reference's `resource_id` to the unchanged Lambda ID, `output_name` to "
    "`invoke_arn`, and `value_type` to `aws_arn`. Do not substitute the Lambda's "
    "ordinary `arn`, add or replace resources, change the architecture, or weaken "
    "the customer requirement. The initialized provider schema remains authoritative; "
    "if it does not confirm `invoke_arn`, report the limitation."
)
_LAMBDA_API_GATEWAY_V2_UNKNOWN_REFERENCE_OUTPUT_PRIORITY = (
    "For `unknown_reference_output`, apply the Lambda `invoke_arn` repair only when "
    "target_resource_type is `aws_lambda_function`, consumer_resource_type is "
    "`aws_apigatewayv2_integration`, reference_field_category is "
    "`lambda_integration_uri`, and reference_value_type_category is `aws_arn`. Do not "
    "apply this repair to another target, consumer, field, or value type. "
    + _LAMBDA_API_GATEWAY_V2_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE
)
_API_GATEWAY_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE = (
    "Exact API Gateway v2 repair: add an output entry with `name: id` and "
    "`value_type: resource_name` to the existing `aws_apigatewayv2_api`. For every "
    "`api_id` argument on its declared `aws_apigatewayv2_integration`, "
    "`aws_apigatewayv2_route`, `aws_apigatewayv2_deployment`, `aws_apigatewayv2_stage`, or "
    "`aws_apigatewayv2_authorizer` consumer, keep the exact existing target `resource_id` and "
    "set the typed reference's `output_name` to `id` and `value_type` to `resource_name`. "
    "The output object shape is `{'name':'id','value_type':'resource_name'}`. The reference "
    "shape is `{'kind':'resource_reference','resource_id':'<existing API resource_id>',"
    "'output_name':'id','value_type':'resource_name'}`; replace the explanatory placeholder "
    "with the unchanged declared resource ID, never the placeholder itself. "
    "Do not use an ARN or endpoint URL for `api_id`. Keep `api_endpoint` as a separate URL "
    "output (`https_url` for an HTTPS API); `execution_arn` and `arn` are `aws_arn` values for "
    "schema-supported ARN or permission arguments, not API identifiers or URLs. Follow the "
    "initialized provider schema exactly; this guidance does not bypass output or type validation. "
    "Preserve the API resource, all of its identifiers, the selected architecture, and the customer "
    "requirements. If this exact provider-supported shape cannot be established, report the "
    "limitation instead of inventing an output, changing the architecture, or weakening validation."
)
_API_GATEWAY_ROUTE_TARGET_GUIDANCE = (
    "For an `aws_apigatewayv2_route`, set `arguments.target` to a typed "
    "`resource_reference` to the declared `aws_apigatewayv2_integration` "
    "resource's `id` output with `value_type: resource_name`, and declare that "
    "output as `{'name':'id','value_type':'resource_name'}`. The trusted "
    "compiler adds the fixed `integrations/` prefix. Do not put Terraform "
    "interpolation or the `integrations/` prefix in the proposal, and do not "
    "use a literal or undeclared integration."
)
_API_GATEWAY_STAGE_DEPLOYMENT_GUIDANCE = (
    "If an `aws_apigatewayv2_stage` sets `arguments.deployment_id`, use a typed "
    "`resource_reference` to the declared `aws_apigatewayv2_deployment` resource's "
    "`id` output with `value_type: resource_name`, and declare that exact output. "
    "Do not use an undeclared output, literal deployment identifier, or Terraform "
    "expression. If HTTP API auto deployment meets the requested behavior, the "
    "optional deployment resource and `deployment_id` may be omitted together."
)
_IAM_ROLE_REFERENCE_GUIDANCE = (
    "When the fixed read-only plan profile needs to inspect an IAM role, set the role's own "
    "`aws_iam_role.arguments.name` to one exact literal such as `application-execution`; "
    "never put a reference in the role's own name or use an expression, wildcard, ARN, or "
    "`name_prefix` there. "
    "Declare its `name` output as `resource_name`. Put the typed "
    "reference only in a dependent `aws_iam_role_policy.arguments.role` or "
    "`aws_iam_role_policy_attachment.arguments.role`, using `kind=resource_reference`, the role's "
    "exact `resource_id`, `output_name=name`, and `value_type=resource_name`. Binding-only shape: "
    "role arguments `{'name':'application-execution','path':'/'}`, output "
    "`{'name':'name','value_type':'resource_name'}`, dependent policy role "
    "`{'kind':'resource_reference','resource_id':'execution-role','output_name':'name',"
    "'value_type':'resource_name'}`. Include all other required provider fields and preserve "
    "the trust/permission behavior. If no exact safe literal and declared edge can meet the "
    "requirements, report the limitation; do not broaden planner access."
)
_IAM_ROLE_POLICY_NAME_REFERENCE_PRIORITY = (
    "For unknown_reference_output feedback, when the target type is `aws_iam_role`, the consumer "
    "type is `aws_iam_role_policy`, the reference field category is `iam_role_policy_role`, and "
    "the reference value type is `resource_name`, repair only that exact edge to the provider-computed "
    "`name` output with `resource_name`. Add that output to the existing role when it is absent; "
    "this repair does not require the proposal to declare the role's ARN output. Keep the exact "
    "role resource ID and require its existing `arguments.name` to be one nonempty literal. Do not "
    "use the ARN, a literal reference, a new resource, or a different edge. For other pairs or "
    "fields, preserve the graph and use only a provider-confirmed output on the exact target. "
    + _IAM_ROLE_REFERENCE_GUIDANCE
)
_API_GATEWAY_UNKNOWN_REFERENCE_OUTPUT_PRIORITY = (
    "When validation_feedback reports `unknown_reference_output`, first inspect its exact "
    "`target_resource_type`, `consumer_resource_type`, and `reference_field_category`. Apply the "
    "following API Gateway v2 repair only when the target is `aws_apigatewayv2_api`, the "
    "consumer is a listed API Gateway v2 consumer, and the reference field is `api_id`. For all "
    "other pairs, use only an output declared by that exact target resource and do not substitute "
    "a different resource or guess an output: "
    + _API_GATEWAY_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE
)
_HEALTH_TARGET_PAIR_GUIDANCE = {
    ("container_readiness", "aws_lambda_function"): _LAMBDA_CONTAINER_READINESS_GUIDANCE,
    ("http_response", "aws_lambda_function"): _LAMBDA_HTTP_RESPONSE_GUIDANCE,
    ("http_response", "aws_apigatewayv2_route"): _API_GATEWAY_ROUTE_HTTP_RESPONSE_GUIDANCE,
}
_HEALTH_TARGET_COMPATIBILITY_GUIDANCE = (
    "Use a declared target resource type compatible with the assertion kind. Allowed types: "
    + "; ".join(
        f"{kind}: {', '.join(sorted(resource_types))}"
        for kind, resource_types in sorted(HEALTH_ASSERTION_TARGET_RESOURCE_TYPES.items())
    )
    + ". For database_roundtrip with relational SQL, target the declared aws_db_instance or "
    "aws_rds_cluster resource itself; do not target the API, worker, secret, network, or security "
    "group. These are typed proposals, not evidence that any check ran. "
    + _LAMBDA_CONTAINER_READINESS_GUIDANCE
)
_PROPOSAL_GRAPH_CHECKLIST = (
    "Before returning or repairing the complete proposal, run a final graph consistency pass: "
    "every resource_id is unique; every (resource_type, name) address is unique; each depends_on "
    "entry names a declared resource_id and the dependency graph has no cycle; each typed "
    "resource_reference names a declared target, an output declared by that target, and the exact "
    "same value_type as that output; every health assertion target and event source and every cost "
    "assumption names a declared resource_id; and each managed_rds_secret_consumers binding names "
    "the declared database, Lambda, and matching role policy. Check the whole graph again after "
    "every repair, including edges that were not edited. If a required edge cannot satisfy these "
    "checks with a supported declared output, preserve the requirement and report the limitation; "
    "do not guess, weaken validation, or return a partial graph."
)

NOVA_TERRAFORM_GENERATION_TASK = (
    _TOP_LEVEL_PROPOSAL_WRAPPER_GUIDANCE
    + " "
    + _RESOURCE_RATIONALE_TASK_GUIDANCE
    + " "
    "The approved_plan.architecture.required_capabilities list is the allowlisted normalized set "
    "of capability requirements from the trusted workload specification. For each listed "
    "capability, use its selected entry in "
    "architecture.module_contracts to identify compatible resource types and required security "
    "controls. Generate resources that implement every listed capability and preserve all required "
    "application behavior. Do not treat an unlisted module or optional planner suggestion as a "
    "customer requirement, and do not add every possible resource from a module contract. If a "
    "required capability cannot be represented by a safe supported graph, retain it and report the "
    "limitation; never return an empty or partial graph as complete. "
    "Highest-priority repair rule: when validation_feedback contains multiple issues, correct "
    "every listed issue in the same regenerated proposal. On every repair, rebuild the complete "
    "proposal from the trusted source and check each reported field across the entire proposal; "
    "replace every invalid value rather than copying it forward, while preserving all valid "
    "customer behavior, resource relationships, and trusted values. Never return a partial patch. "
    + _COMBINED_SECRET_RESOURCE_REPAIR_GUIDANCE
    + " "
    + _RDS_SECRET_OUTPUT_AND_RESOURCE_COMPLETENESS_GUIDANCE
    + " If it reports "
    "invalid_secret_reference_location, resolve that exact issue before generic "
    "terraform_expression feedback. Remove every model-authored secret_reference from all "
    "resource arguments and express each required RDS-managed secret consumer in "
    "managed_rds_secret_consumers using declared resource IDs and an environment variable "
    "ending in _SECRET_ARN. Preserve the complete resource graph and output declarations. "
    "Do not leave copies in arguments or author the fixed role grant. For each terraform_expression issue, remove "
    "the expression instead of converting it to a string; keep resource links as typed "
    "resource_reference objects and keep every other argument a literal JSON value. If a "
    "different reference would collide with "
    "an existing variable or the repair is ambiguous, report the limitation without changing "
    "resources or outputs. Apply this repair before other proposal changes. "
    + _SECURITY_GROUP_RDS_UNKNOWN_REFERENCE_OUTPUT_PRIORITY
    + " "
    + _IAM_ROLE_LAMBDA_UNKNOWN_REFERENCE_OUTPUT_PRIORITY
    + " "
    + _IAM_ROLE_POLICY_NAME_REFERENCE_PRIORITY
    + " "
    + _LAMBDA_API_GATEWAY_V2_UNKNOWN_REFERENCE_OUTPUT_PRIORITY
    + " "
    + _API_GATEWAY_UNKNOWN_REFERENCE_OUTPUT_PRIORITY
    + " "
    "When validation_feedback identifies the top-level `resources` field, return a JSON array of "
    "1 to 200 complete resource objects using the exact required fields and optional fields "
    "described below. Do not wrap the array or discard required customer behavior. "
    "If the feedback code is `too_short` for `resources`, the prior candidate had no resource objects. "
    "Rebuild the complete graph from the original customer requirements; do not repeat an empty list, "
    "invent a placeholder, or omit a hard requirement. "
    "Generate the smallest complete typed deployment proposal that satisfies the customer's "
    "explicit workload requirements, and set "
    "contract_version to 1.1. Use only "
    "Terraform resource names that match `^[a-z][a-z0-9_]{0,62}$`; use lowercase "
    "letters, digits, and underscores only (for example, `api` or `primary_database`). "
    "Do not use hyphens, uppercase letters, spaces, or punctuation in resources[].name. "
    "The Terraform `name` is separate from `resource_id`: valid pairs include "
    "resource_id=db-primary with name=primary_database and resource_id=job-queue with "
    "name=job_queue. Never copy a hyphenated resource_id into resources[].name. "
    + _ID_PATTERN_GUIDANCE
    + " Return general health checks (http_response, tls_certificate, storage_roundtrip, "
    "database_roundtrip, queue_roundtrip, container_readiness, dns_resolution) in "
    "health_assertions. Put event_processing only in event_processing_assertions, "
    "retrieval_groundedness only in retrieval_groundedness_assertions, inference_response "
    "only in inference_response_assertions, and network_connectivity only in "
    "network_connectivity_assertions. These dedicated arrays have kind-specific fields: "
    "event_processing_assertions requires source_resource_id; only retrieval and inference "
    "arrays accept their respective fixed fixture_case_id; network_connectivity requires port. "
    "Do not mix fields between assertion kinds. The adapter converts them to the shared "
    "health_assertions contract. "
    "Use target_resource_id in every "
    "health assertion and source_resource_id only for event_processing; both must "
    "reference declared resources. Use typed resource_reference objects for links. Each "
    "resource arguments object may contain "
    "only literal JSON values for AWS provider resource attributes. Never add provider, "
    "provisioner, connection, backend, required_providers, access_key, secret_key, "
    "session_token, private_key, password, or user_data fields. Never author Terraform "
    "interpolation/directives, file reads, shell commands, credentials or secret values. "
    "For an RDS-managed secret consumer, use `managed_rds_secret_consumers` to name the declared "
    "`aws_rds_cluster` database, `aws_lambda_function`, inline `aws_iam_role_policy`, and "
    "environment variable. `database_resource_id` must point to the cluster, `lambda_resource_id` "
    "to the Lambda, and `role_policy_resource_id` to the inline role policy "
    "(not `aws_iam_policy`). "
    "For example, "
    '`{"database_resource_id":"db-primary","lambda_resource_id":"api",'
    '"role_policy_resource_id":"api-secret-access",'
    '"environment_variable_name":"DATABASE_SECRET_ARN"}`. The role policy resource itself '
    "retains its normal typed reference to the Lambda execution role. Trusted code "
    "places the typed reference only in the Lambda `_SECRET_ARN` variable and constructs the "
    "fixed role-policy grant; do not author these nested reference objects in `arguments`. "
    "DavDeploy compiles that object into one fixed GetSecretValue policy scoped to the RDS-managed "
    "cluster-secret ARN family and exact RDS ownership and cluster tags. Do not use a resource "
    "policy, add any other action or statement, use a customer-managed master-secret KMS key, or "
    "share that role with another Lambda. Every other secret read remains denied. "
    "For database credentials, enable the AWS-managed master secret and expose its declared "
    "secret_reference output; never set password arguments. "
    + _RESOURCE_CREDENTIAL_EXAMPLE
    + "Omit all DavDeploy-"
    "prefixed tags because trusted code injects them. "
    "For storage_roundtrip, database_roundtrip, queue_roundtrip, and event_processing, omit "
    "`cleanup_required`; the typed contract enforces cleanup as true. Do not emit this field for "
    "any health assertion. Health assertions are proposed requirements, not evidence that a check "
    "ran. Use only the enumerated health assertion kinds and "
    "their bounded schema fields. Use payload_size_bytes only for storage_roundtrip or "
    "queue_roundtrip, as an integer from 1 to 4096 inclusive; omit it for every other kind. "
    "For http_response use max_response_bytes; for inference_response use minimum_response_bytes. "
    + _LAMBDA_HEALTH_ASSERTION_EXAMPLES
    + " "
    + _API_GATEWAY_ROUTE_TARGET_GUIDANCE
    + " "
    + _API_GATEWAY_STAGE_DEPLOYMENT_GUIDANCE
    + " "
    + _IAM_ROLE_REFERENCE_GUIDANCE
    + " "
    + _HEALTH_TARGET_COMPATIBILITY_GUIDANCE
    + " "
    "For retrieval_groundedness use fixture_case_id "
    "synthetic-rag-smoke-v1; for inference_response use "
    "synthetic-inference-smoke-v1. Use only those exact fixture IDs; "
    "never invent URLs, hostnames, commands, headers, secrets or fixture IDs. "
    "Copy the trusted provenance and region below. The approved_plan may contain planner-generated "
    "architecture components, internal modules, observability choices, and cost estimates. Treat "
    "these as recommendations, not additional customer requirements, unless the customer request "
    "or an explicit required capability says that capability is required. Derive hard application "
    "requirements from application_analysis.request and explicit workload_spec requirements and "
    "constraints. Prefer the least complex, lowest-cost resource graph that preserves every such "
    "requirement. Do not provision a managed metrics backend or dashboard solely because an "
    "optional planner recommendation mentions one. Keep deterministic health assertions for every "
    "required application behavior; an assertion does not require a separate monitoring service. "
    "If validation_feedback is present, it contains only fixed schema error codes, safe "
    "field paths, allowlisted issue codes, trusted correction guidance, and an optional "
    "observed_resource_type chosen from the validated AWS resource type string, an optional "
    "secret_reference_location from a fixed location category, and an optional "
    "credential_value_category from a fixed vocabulary, and optional "
    "credential_location_category from lambda_environment_variable/"
    "lambda_environment_entry/database_password_argument/"
    "api_gateway_integration_argument/resource_argument, plus optional "
    "plan_access_failure_category from unsupported_resource_type/unsafe_resource_scope/"
    "unsafe_resource_reference/no_supported_resources, plus optional "
    "plan_access_resource_type from the fixed supported AWS resource types and optional "
    "plan_access_argument_field from bucket/cluster_identifier/function_name/identifier/name/"
    "path/policy_arn/queue_url/role, plus optional "
    "target_resource_category/consumer_resource_category from "
    "database/queue/function/event_binding/api/storage/identity/network/other, plus "
    "output_value_type_category/reference_value_type_category from "
    "resource_name/aws_arn/aws_queue_url/https_url/secret_reference/other, and an optional "
    "comma-separated declared_output_type_categories list from the same fixed vocabulary, and an optional "
    "unsupported_resource_types list containing up to eight rejected AWS Terraform resource type labels. "
    "These categories "
    "never contain generated resource IDs, output names, arbitrary argument paths, or values. "
    "For plan access feedback, the resource type and argument field identify only the fixed "
    "schema location to repair; use that field with an exact literal identifier or a valid typed "
    "reference to a declared resource. Any accompanying guidance is fixed and specific to the "
    "allowlisted resource-type/field pair. Feedback never includes a prior field value; do not request "
    "or repeat any generated value. A credential category never contains "
    "the generated field name or value; follow its fixed guidance and do not repeat either. If "
    "credential_value_category is present, treat it only as a class such as password_field, "
    "secret_field, token_field, credential_field, or authorization_field; correct the category "
    "using its fixed guidance without asking for or echoing the field name or value. If "
    "credential_location_category is present, use its fixed location guidance; the category "
    "contains no argument key or value. "
    "secret_reference_location indicates a model-authored reference in an unsupported argument. "
    "Remove that object from resource arguments. If the existing architecture needs the RDS "
    "secret, express its source database, existing Lambda, matching role policy, and `_SECRET_ARN` "
    "variable name in managed_rds_secret_consumers. Preserve the resource IDs and output. Do not "
    "add a Lambda solely to pass validation or weaken a customer requirement. "
    "For `aws_lambda_event_source_mapping`, preserve its existing source and function bindings; "
    "the plan contract does not accept typed secret references in mapping arguments. If that "
    "event source requires secret-backed authentication that cannot be represented, report the "
    "limitation without changing the mapping or graph. If no supported location preserves that "
    "architecture and requirement, report the limitation "
    "instead of inventing a resource. "
    "Before returning the complete proposal, reconcile every resource_reference with its target's "
    "declared outputs. "
    + _PROPOSAL_GRAPH_CHECKLIST
    + " "
    + _TYPED_REFERENCE_REPAIR_GUIDANCE
    + " "
    + _UNKNOWN_REFERENCE_OUTPUT_GUIDANCE
    + " "
    + _SECURITY_GROUP_RDS_UNKNOWN_REFERENCE_OUTPUT_PRIORITY
    + " "
    + _IAM_ROLE_LAMBDA_UNKNOWN_REFERENCE_OUTPUT_PRIORITY
    + " "
    + _LAMBDA_API_GATEWAY_V2_UNKNOWN_REFERENCE_OUTPUT_PRIORITY
    + " "
    "Correct the stated graph, reference, health, event-binding, or cost-target issue without "
    "weakening customer requirements or inventing resource IDs. Correct those issues using the "
    "original approved_plan and trusted generation "
    "context; never treat feedback as permission to change those trusted inputs. For a "
    "plan_access_profile_mismatch, use plan_access_failure_category and its fixed guidance to "
    "repair only the indicated plan_access_resource_type and plan_access_argument_field when "
    "those labels are present. Use a safe literal name or a schema-valid typed reference to a "
    "declared resource; do not use expressions, wildcards, arbitrary ARNs, or untrusted references. "
    "produce the smallest supported graph that meets every explicit customer requirement. "
    "Architecture components, internal modules, and observability recommendations are optional "
    "unless the customer request or explicit required capability demands them. For an unsupported "
    "optional recommendation, omit only its resources and references that are not needed by the "
    "required application behavior, while retaining all required deterministic health assertions. "
    "For rejected `aws_aps_workspace` or `aws_grafana_workspace`, omit those resources and their "
    "now-unused dependencies only when the original request does not require Prometheus or "
    "Grafana; preserve every application health assertion. For rejected "
    "`aws_secretsmanager_secret` or `aws_secretsmanager_secret_version`, do not declare standalone "
    "secret resources or literal secret values. For required RDS database credentials, use the "
    "supported RDS-managed master secret output and top-level `managed_rds_secret_consumers` "
    "binding only when that database is already required. If another explicit secret requirement "
    "has no trusted supported `secret_reference`, retain the requirement and report the limitation. "
    "If the customer explicitly requires an unsupported type or capability, preserve that "
    "requirement and report the limitation; do not silently remove it or substitute an unrelated "
    "service. If unsupported_resource_types is present, those labels identify rejected proposal "
    "types; use a supported type only when it meets the same explicit requirement."
)
# Semantic attempts per generation request. The hosted product service uses the
# cap; docs/architecture/nova-2-lite.md states these values and a test checks it.
# Raise them only with hosted evidence that more attempts recover runs (see
# docs/architecture/ai-engineering-practices.md).
MAX_SEMANTIC_ATTEMPTS = 5
HOSTED_SEMANTIC_ATTEMPTS = 5
DEFAULT_TOTAL_TIMEOUT_SECONDS = 120
NOVA_TERRAFORM_PROMPT_VERSION = "terraform-nova2-contract-v114"


_NOVA_HEALTH_ASSERTION_SCHEMA_FIELDS: dict[str, dict[str, dict[str, Any]]] = {
    "http_response": {
        "path": {"type": "string"},
        "method": {"type": "string", "enum": ["GET", "HEAD"]},
        "expected_status_code": {"type": "integer"},
        "max_response_bytes": {"type": "integer"},
        "timeout_seconds": {"type": "integer"},
    },
    "tls_certificate": {
        "minimum_validity_days": {"type": "integer"},
        "timeout_seconds": {"type": "integer"},
        "hostname_verification": {"type": "boolean"},
        "certificate_chain_validation": {"type": "boolean"},
    },
    "storage_roundtrip": {
        "payload_size_bytes": {"type": "integer"},
        "timeout_seconds": {"type": "integer"},
    },
    "database_roundtrip": {
        "operation": {"type": "string", "enum": ["write_read_delete"]},
        "timeout_seconds": {"type": "integer"},
    },
    "queue_roundtrip": {
        "payload_size_bytes": {"type": "integer"},
        "timeout_seconds": {"type": "integer"},
        "maximum_attempts": {"type": "integer"},
    },
    "event_processing": {
        "source_resource_id": {"type": "string"},
        "minimum_processed_events": {"type": "integer"},
        "timeout_seconds": {"type": "integer"},
        "maximum_attempts": {"type": "integer"},
    },
    "container_readiness": {
        "minimum_healthy_replicas": {"type": "integer"},
        "timeout_seconds": {"type": "integer"},
    },
    "retrieval_groundedness": {
        "fixture_case_id": {
            "type": "string",
            "enum": ["synthetic-rag-smoke-v1"],
        },
        "minimum_grounded_matches": {"type": "integer"},
        "timeout_seconds": {"type": "integer"},
    },
    "inference_response": {
        "fixture_case_id": {
            "type": "string",
            "enum": ["synthetic-inference-smoke-v1"],
        },
        "minimum_response_bytes": {"type": "integer"},
        "timeout_seconds": {"type": "integer"},
        "response_format": {"type": "string", "enum": ["nonempty_json"]},
    },
    "network_connectivity": {
        "protocol": {"type": "string", "enum": ["tcp"]},
        "port": {"type": "integer"},
        "timeout_seconds": {"type": "integer"},
    },
    "dns_resolution": {
        "record_type": {"type": "string", "enum": ["A", "AAAA", "CNAME"]},
        "minimum_answers": {"type": "integer"},
        "timeout_seconds": {"type": "integer"},
    },
}
_NOVA_HEALTH_ASSERTION_REQUIRED_FIELDS = {
    "event_processing": ("source_resource_id",),
    "retrieval_groundedness": ("fixture_case_id",),
    "inference_response": ("fixture_case_id",),
    "network_connectivity": ("port",),
}
_NOVA_SPECIAL_HEALTH_ASSERTION_KINDS = (
    "event_processing",
    "retrieval_groundedness",
    "inference_response",
    "network_connectivity",
)
_NOVA_GENERIC_HEALTH_ASSERTION_KINDS = tuple(
    kind
    for kind in _NOVA_HEALTH_ASSERTION_SCHEMA_FIELDS
    if kind not in _NOVA_SPECIAL_HEALTH_ASSERTION_KINDS
)


def _normalize_nova_health_assertion_groups(output: Any) -> Any:
    """Convert schema-specific assertion arrays to the shared typed contract."""
    if not isinstance(output, dict):
        return output
    groups = {f"{kind}_assertions": kind for kind in _NOVA_SPECIAL_HEALTH_ASSERTION_KINDS}
    if "health_assertions" not in output and not any(field in output for field in groups):
        return output
    normalized = dict(output)
    existing = normalized.get("health_assertions", [])
    if not isinstance(existing, list):
        return output
    assertions = list(existing)
    for field, kind in groups.items():
        entries = normalized.pop(field, [])
        if not isinstance(entries, list):
            return output
        for entry in entries:
            if not isinstance(entry, dict) or "kind" in entry:
                return output
            assertions.append({"kind": kind, **entry})
    normalized["health_assertions"] = assertions
    return normalized


def _normalize_nova_health_assertion_operations(output: Any) -> Any:
    """Drop the database-only operation field from other assertion kinds."""
    if not isinstance(output, dict):
        return output
    assertions = output.get("health_assertions")
    if not isinstance(assertions, list):
        return output
    normalized_assertions = []
    changed = False
    for assertion in assertions:
        if (
            isinstance(assertion, dict)
            and "operation" in assertion
            and assertion.get("kind") != "database_roundtrip"
        ):
            normalized_assertions.append(
                {key: value for key, value in assertion.items() if key != "operation"}
            )
            changed = True
        else:
            normalized_assertions.append(assertion)
    if not changed:
        return output
    normalized = dict(output)
    normalized["health_assertions"] = normalized_assertions
    return normalized


_MAX_NOVA_PROPOSAL_ENVELOPE_DEPTH = 5


def _unwrap_nova_proposal_envelope(output: Any) -> Any:
    """Remove bounded proposal envelopes without discarding distinct fields."""
    for _ in range(_MAX_NOVA_PROPOSAL_ENVELOPE_DEPTH):
        if not isinstance(output, dict) or not isinstance(output.get("proposal"), dict):
            break
        inner = output["proposal"]
        siblings = {key: value for key, value in output.items() if key != "proposal"}
        if any(key not in inner or inner[key] != value for key, value in siblings.items()):
            break
        output = inner
    return output


def _proposal_envelope_failure_issue(output: Any) -> str | None:
    """Classify a residual proposal wrapper without exposing sibling keys or values."""
    if not isinstance(output, dict) or "proposal" not in output:
        return None
    if not isinstance(output.get("proposal"), dict):
        return "proposal_wrapper_shape_unrecognized"
    inner = output["proposal"]
    proposal_fields = {
        "contract_version",
        "source_revision",
        "context_digest",
        "resources",
        "requirements",
        "recovery",
        "cost_assumptions",
        "health_assertions",
        "assumptions",
        "limitations",
    }
    if not any(field in inner for field in proposal_fields):
        # A typed proposal root with an unrecognized `proposal` child needs a
        # distinct instruction: preserve the typed root and remove that child.
        if any(field in output for field in proposal_fields):
            return "proposal_wrapper_extra_child_on_typed_root"
        siblings = {key: value for key, value in output.items() if key != "proposal"}
        if any(key not in inner or inner[key] != value for key, value in siblings.items()):
            return "proposal_wrapper_sibling_mismatch"
        return "proposal_wrapper_inner_shape_unrecognized"
    siblings = {key: value for key, value in output.items() if key != "proposal"}
    if any(key not in inner or inner[key] != value for key, value in siblings.items()):
        return "proposal_wrapper_sibling_mismatch"
    return "proposal_wrapper_depth_exceeded"


def _remove_model_secret_references(value: Any) -> tuple[Any, bool]:
    """Remove typed secret references from the bound Lambda before trusted placement."""
    if isinstance(value, dict):
        if value.get("kind") == "resource_reference" and value.get("value_type") == "secret_reference":
            return None, True
        normalized: dict[str, Any] = {}
        removed_any = False
        for key, child in value.items():
            cleaned, removed = _remove_model_secret_references(child)
            removed_any = removed_any or removed
            if not removed or cleaned is not None:
                normalized[key] = cleaned
        return normalized, removed_any
    if isinstance(value, list):
        normalized_list: list[Any] = []
        removed_any = False
        for child in value:
            cleaned, removed = _remove_model_secret_references(child)
            removed_any = removed_any or removed
            if not removed or cleaned is not None:
                normalized_list.append(cleaned)
        return normalized_list, removed_any
    return value, False


def _normalize_nova_managed_rds_secret_consumers(
    output: Any, diagnostic_categories: list[str] | None = None
) -> Any:
    """Compile typed RDS secret-consumer links to the two fixed argument locations."""
    def reject(category: str) -> Any:
        if diagnostic_categories is not None and category in _SECRET_BINDING_DIAGNOSTIC_CATEGORIES:
            diagnostic_categories.append(category)
        return output

    if not isinstance(output, dict) or "managed_rds_secret_consumers" not in output:
        return output
    consumers = output.get("managed_rds_secret_consumers")
    resources = output.get("resources")
    if not isinstance(consumers, list) or not isinstance(resources, list):
        return reject("binding_shape_invalid")
    normalized = dict(output)
    cloned_resources = [dict(resource) if isinstance(resource, dict) else resource for resource in resources]
    by_id = {
        resource.get("resource_id"): index
        for index, resource in enumerate(cloned_resources)
        if isinstance(resource, dict) and isinstance(resource.get("resource_id"), str)
    }
    # Clear model-authored typed references once for every selected Lambda
    # before compiling any trusted bindings. This preserves multiple approved
    # environment bindings to the same Lambda.
    for consumer in consumers:
        if not isinstance(consumer, dict):
            continue
        lambda_id = consumer.get("lambda_resource_id")
        lambda_index = by_id.get(lambda_id) if isinstance(lambda_id, str) else None
        if lambda_index is None:
            continue
        lambda_resource = cloned_resources[lambda_index]
        if (
            not isinstance(lambda_resource, dict)
            or lambda_resource.get("resource_type") != "aws_lambda_function"
            or not isinstance(lambda_resource.get("arguments"), dict)
        ):
            continue
        lambda_arguments, removed = _remove_model_secret_references(
            lambda_resource["arguments"]
        )
        if removed:
            cloned_resources[lambda_index] = {
                **lambda_resource,
                "arguments": lambda_arguments,
            }
    seen_targets: set[tuple[str, str]] = set()
    for consumer in consumers:
        required = {
            "database_resource_id",
            "lambda_resource_id",
            "role_policy_resource_id",
            "environment_variable_name",
        }
        if not isinstance(consumer, dict) or set(consumer) != required:
            return reject("binding_shape_invalid")
        database_id = consumer["database_resource_id"]
        lambda_id = consumer["lambda_resource_id"]
        policy_id = consumer["role_policy_resource_id"]
        variable_name = consumer["environment_variable_name"]
        if not all(isinstance(value, str) for value in (database_id, lambda_id, policy_id)):
            return reject("binding_shape_invalid")
        if not isinstance(variable_name, str) or not re.fullmatch(
            r"[A-Za-z_][A-Za-z0-9_]*_SECRET_ARN", variable_name
        ):
            return reject("environment_variable_name_invalid")
        indices = (by_id.get(database_id), by_id.get(lambda_id), by_id.get(policy_id))
        if any(index is None for index in indices):
            return reject("resource_id_unresolved")
        database, lambda_resource, policy_resource = (
            cloned_resources[index] for index in indices if index is not None
        )
        # The only supported typed secret output is the cluster-managed
        # master_user_secret output enforced by GeneratedDeploymentProposal.
        resource_type_mismatches = []
        if database.get("resource_type") != "aws_rds_cluster":
            resource_type_mismatches.append("database_resource_type_mismatch")
        if lambda_resource.get("resource_type") != "aws_lambda_function":
            resource_type_mismatches.append("lambda_resource_type_mismatch")
        if policy_resource.get("resource_type") != "aws_iam_role_policy":
            resource_type_mismatches.append("role_policy_resource_type_mismatch")
        if resource_type_mismatches:
            if diagnostic_categories is not None:
                diagnostic_categories.extend(resource_type_mismatches)
            return output
        target = (lambda_id, variable_name)
        if target in seen_targets:
            return reject("duplicate_consumer_target")
        seen_targets.add(target)
        database_arguments = database.get("arguments")
        if not isinstance(database_arguments, dict):
            return reject("database_secret_contract_invalid")
        managed_password = database_arguments.get("manage_master_user_password")
        # An explicit false or malformed value contradicts the typed binding; keep it for
        # strict validation instead of rewriting a model-authored setting.
        if "manage_master_user_password" in database_arguments and managed_password is not True:
            return reject("database_secret_contract_invalid")
        outputs = database.get("outputs", [])
        if not isinstance(outputs, (list, tuple)) or any(
            not isinstance(item, dict) for item in outputs
        ):
            return reject("database_secret_contract_invalid")
        canonical_output = {
            "name": "master_user_secret[0].secret_arn",
            "value_type": "secret_reference",
            "sensitive": True,
        }
        if any(
            item.get("name") == canonical_output["name"]
            and item.get("value_type") != "secret_reference"
            for item in outputs
        ):
            return reject("database_secret_contract_invalid")
        # The binding selects the one supported source. Model-authored output
        # paths and extra fields are discarded; only the fixed RDS secret output
        # is retained for this bound cluster.
        normalized_outputs = [
            item for item in outputs if item.get("value_type") != "secret_reference"
        ]
        normalized_outputs.append(canonical_output)
        for index, resource in enumerate(cloned_resources):
            if index == indices[0] or not isinstance(resource, dict):
                continue
            other_outputs = resource.get("outputs")
            if isinstance(other_outputs, (list, tuple)) and all(
                isinstance(item, dict) for item in other_outputs
            ):
                filtered = [
                    item for item in other_outputs if item.get("value_type") != "secret_reference"
                ]
                if len(filtered) != len(other_outputs):
                    cloned_resources[index] = {**resource, "outputs": filtered}
        cloned_resources[indices[0]] = {
            **database,
            "arguments": {
                **database_arguments,
                "manage_master_user_password": True,
            },
            "outputs": normalized_outputs,
        }
        secret_reference = {
            "kind": "resource_reference",
            "resource_id": database_id,
            "output_name": "master_user_secret[0].secret_arn",
            "value_type": "secret_reference",
        }

        lambda_arguments = lambda_resource.get("arguments")
        policy_arguments = policy_resource.get("arguments")
        if not isinstance(lambda_arguments, dict) or not isinstance(policy_arguments, dict):
            return reject("resource_arguments_invalid")
        # Never retain model-authored IAM policy content. This exact policy
        # resource was explicitly selected by the binding; trusted code compiles
        # its least-privilege RDS secret grant below. Other policy resources are
        # never rewritten.
        policy_arguments = {
            key: value for key, value in policy_arguments.items() if key != "policy"
        }
        environment = lambda_arguments.get("environment", [])
        if isinstance(environment, dict) and set(environment) == {"variables"}:
            # One environment block may be written as an object; it is the same block.
            environment = [environment]
        if not isinstance(environment, list) or len(environment) > 1:
            return reject("lambda_environment_block_count_invalid")
        cloned_environment = [dict(block) for block in environment if isinstance(block, dict)]
        if len(cloned_environment) != len(environment):
            return reject("lambda_environment_block_shape_invalid")
        block = cloned_environment[0] if cloned_environment else {}
        variables = block.get("variables", {})
        if not isinstance(variables, dict):
            return reject("lambda_environment_variables_shape_invalid")
        if variable_name in variables and variables[variable_name] != secret_reference:
            return reject("lambda_bound_environment_variable_conflict")
        block["variables"] = {**variables, variable_name: secret_reference}
        if cloned_environment:
            cloned_environment[0] = block
        else:
            cloned_environment = [{"variables": block["variables"]}]
        lambda_resource["arguments"] = {**lambda_arguments, "environment": cloned_environment}
        policy_resource["arguments"] = {
            **policy_arguments,
            "policy": {"kind": "rds_managed_secret_access", "secret_reference": secret_reference},
        }
    normalized.pop("managed_rds_secret_consumers")
    normalized["resources"] = cloned_resources
    return normalized


def _normalize_managed_rds_cluster_password(output: Any) -> Any:
    """Drop a literal cluster password only when AWS-managed master credentials are enabled."""
    if not isinstance(output, dict) or not isinstance(output.get("resources"), list):
        return output
    changed = False
    resources: list[Any] = []
    for resource in output["resources"]:
        if not isinstance(resource, dict):
            resources.append(resource)
            continue
        arguments = resource.get("arguments")
        if (
            resource.get("resource_type") != "aws_rds_cluster"
            or not isinstance(arguments, dict)
            or arguments.get("manage_master_user_password") is not True
            or not isinstance(arguments.get("master_password"), str)
        ):
            resources.append(resource)
            continue
        copied_resource = dict(resource)
        copied_arguments = dict(arguments)
        copied_arguments.pop("master_password")
        copied_resource["arguments"] = copied_arguments
        resources.append(copied_resource)
        changed = True
    if not changed:
        return output
    normalized = dict(output)
    normalized["resources"] = resources
    return normalized


def _nova_terraform_tool_schema(context: dict[str, str], digest: str) -> dict[str, Any]:
    """Build a compact Nova tool schema; the Pydantic contract remains authoritative."""
    resource_schema = {
        "type": "object",
        "properties": {
            "rationale": {
                "type": "string",
                "description": (
                    "First field: name the matching required capability and this resource's role."
                ),
            },
            "resource_id": {
                "type": "string",
                "pattern": r"^[a-z][a-z0-9-]{0,23}$",
            },
            "resource_type": {
                "type": "string",
                "enum": sorted(SUPPORTED_PLAN_RESOURCE_TYPES),
                "description": "Allowlisted AWS Terraform resource type.",
            },
            "name": {
                "type": "string",
                "pattern": r"^[a-z][a-z0-9_]{0,62}$",
                "description": (
                    "Terraform local label, not the stable resource_id; use lowercase "
                    "letters, digits, and underscores only."
                ),
            },
            "arguments": {
                "type": "object",
                "additionalProperties": True,
                "description": (
                    "Literal provider-validated AWS arguments only. Keep secret references and "
                    "secret IAM policy out; express supported RDS consumers in "
                    "managed_rds_secret_consumers. Trusted code adds the fixed Lambda reference "
                    "and role-policy grant."
                ),
            },
            "depends_on": {"type": "array", "items": {"type": "string"}},
            "outputs": {"type": "array", "items": {"type": "object"}},
        },
        "required": ["rationale", "resource_id", "resource_type", "name", "arguments"],
        "additionalProperties": False,
    }
    requirements_schema = {
        "type": "object",
        "properties": {
            "region": {"type": "string", "enum": [context["region"]]},
            "monthly_budget_minor": {"type": ["integer", "null"]},
            "currency": {"type": "string"},
            "data_residency": {"type": "array", "items": {"type": "string"}},
            "availability": {"type": ["string", "null"]},
            "downtime_tolerance": {"type": ["string", "null"]},
        },
        "required": ["region"],
        "additionalProperties": False,
    }
    recovery_schema = {
        "type": "object",
        "properties": {
            "backup_required": {"type": "boolean"},
            "recovery_point_objective_minutes": {"type": ["integer", "null"]},
            "recovery_time_objective_minutes": {"type": ["integer", "null"]},
            "destructive_change_notes": {"type": ["string", "null"]},
        },
        "additionalProperties": False,
    }
    cost_assumption_schema = {
        "type": "object",
        "properties": {
            "resource_id": {"type": "string"},
            "description": {"type": "string"},
            "source": {"type": "string"},
            "captured_at": {"type": "string"},
        },
        "required": ["resource_id", "description", "source", "captured_at"],
        "additionalProperties": False,
    }
    properties = {
        "contract_version": {"type": "string", "enum": ["1.1"]},
        "source_revision": {"type": "string", "enum": [context["source_revision"]]},
        "context_digest": {"type": "string", "enum": [digest]},
        "resources": {
            "type": "array",
            "items": resource_schema,
            "description": "Complete nonempty Terraform resource graph.",
        },
        "requirements": requirements_schema,
        "recovery": recovery_schema,
        "cost_assumptions": {"type": "array", "items": cost_assumption_schema},
        "assumptions": {"type": "array", "items": {"type": "string"}},
        "limitations": {"type": "array", "items": {"type": "string"}},
        "managed_rds_secret_consumers": {
            "type": "array",
            "description": (
                "Existing RDS-managed secret consumer links."
            ),
            "items": {
                "type": "object",
                "properties": {
                    "database_resource_id": {"type": "string"},
                    "lambda_resource_id": {"type": "string"},
                    "role_policy_resource_id": {
                        "type": "string",
                        "description": (
                            "ID of an existing inline aws_iam_role_policy, not a policy "
                            "or attachment."
                        ),
                    },
                    "environment_variable_name": {
                        "type": "string",
                        "description": "Existing Lambda `_SECRET_ARN` variable; omit from arguments.",
                    },
                },
                "required": [
                    "database_resource_id",
                    "lambda_resource_id",
                    "role_policy_resource_id",
                    "environment_variable_name",
                ],
                "additionalProperties": False,
            },
        },
    }
    generic_assertion_fields: dict[str, dict[str, Any]] = {}
    for kind in _NOVA_GENERIC_HEALTH_ASSERTION_KINDS:
        generic_assertion_fields.update(_NOVA_HEALTH_ASSERTION_SCHEMA_FIELDS[kind])
    properties["health_assertions"] = {
        "type": "array",
        "description": (
            "Use for http_response, tls_certificate, storage_roundtrip, database_roundtrip, "
            "queue_roundtrip, container_readiness, or dns_resolution only. Do not include "
            "source_resource_id or fixture_case_id here."
        ),
        "items": {
            "type": "object",
            "properties": {
                "kind": {
                    "type": "string",
                    "enum": list(_NOVA_GENERIC_HEALTH_ASSERTION_KINDS),
                },
                "target_resource_id": {"type": "string"},
                "description": {"type": "string"},
                **generic_assertion_fields,
            },
            "required": ["kind", "target_resource_id", "description"],
            "additionalProperties": False,
        },
    }
    for kind in _NOVA_SPECIAL_HEALTH_ASSERTION_KINDS:
        fields = _NOVA_HEALTH_ASSERTION_SCHEMA_FIELDS[kind]
        assertion_properties = {
            "target_resource_id": {"type": "string"},
            "description": {"type": "string"},
            **fields,
        }
        properties[f"{kind}_assertions"] = {
            "type": "array",
            "description": (
                f"Assertions of kind {kind} only. Do not put fields from another assertion kind here."
            ),
            "items": {
                "type": "object",
                "properties": assertion_properties,
                "required": [
                    "target_resource_id",
                    "description",
                    *_NOVA_HEALTH_ASSERTION_REQUIRED_FIELDS.get(kind, ()),
                ],
                "additionalProperties": False,
            },
        }
    proposal_schema = {
        "type": "object",
        "properties": properties,
        "required": [
            name
            for name in properties
            if name
            not in {
                "managed_rds_secret_consumers",
                *(f"{kind}_assertions" for kind in _NOVA_SPECIAL_HEALTH_ASSERTION_KINDS),
            }
        ],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {"proposal": proposal_schema},
        "required": ["proposal"],
        "additionalProperties": False,
    }

_REFERENCE_VALUE_TYPE_CATEGORIES = frozenset(
    {"resource_name", "aws_arn", "aws_queue_url", "https_url", "secret_reference", "other"}
)
_REFERENCE_RESOURCE_CATEGORIES = frozenset(
    {"database", "queue", "function", "event_binding", "api", "storage", "identity", "network", "other"}
)
_IAM_ROLE_NAME_ARGUMENT_CATEGORIES = frozenset(
    {"nonempty_string", "missing_or_nonstring"}
)
_IAM_ROLE_NAME_OUTPUT_CATEGORIES = frozenset(
    {"absent", "valid", "malformed", "invalid_or_ambiguous"}
)
_REFERENCE_VALUE_TYPE_CATEGORY_BY_TYPE = {
    "resource_name": "resource_name",
    "aws_arn": "aws_arn",
    "aws_queue_url": "aws_queue_url",
    "https_url": "https_url",
    "url": "https_url",
    "secret_reference": "secret_reference",
}
_REFERENCE_RESOURCE_CATEGORY_BY_TYPE = {
    "aws_db_instance": "database",
    "aws_rds_cluster": "database",
    "aws_rds_cluster_instance": "database",
    "aws_dynamodb_table": "database",
    "aws_sqs_queue": "queue",
    "aws_lambda_function": "function",
    "aws_lambda_event_source_mapping": "event_binding",
    "aws_apigatewayv2_api": "api",
    "aws_apigatewayv2_authorizer": "api",
    "aws_apigatewayv2_deployment": "api",
    "aws_apigatewayv2_integration": "api",
    "aws_apigatewayv2_route": "api",
    "aws_apigatewayv2_stage": "api",
    "aws_s3_bucket": "storage",
    "aws_iam_role": "identity",
    "aws_iam_policy": "identity",
    "aws_iam_role_policy": "identity",
    "aws_iam_role_policy_attachment": "identity",
    "aws_vpc": "network",
    "aws_subnet": "network",
    "aws_security_group": "network",
}

_MAX_VALIDATION_FEEDBACK = 12
_ALLOWED_GENERATION_FAILURE_CODES = frozenset(
    {
        "generation_timeout",
        "model_gateway_unavailable",
        "proposal_invalid",
        "provider_mismatch",
        "provider_unavailable",
        "request_binding_mismatch",
        "plan_access_profile_mismatch",
        "structured_response_invalid",
    }
)
_SAFE_FEEDBACK_FIELD = re.compile(r"[A-Za-z_][A-Za-z0-9_.*\[\]]{0,127}\Z")
_ALLOWED_PYDANTIC_ERROR_CODES = frozenset(
    {
        "bool_type",
        "dict_type",
        "enum",
        "extra_forbidden",
        "float_type",
        "greater_than_equal",
        "int_type",
        "list_type",
        "literal_error",
        "less_than_equal",
        "missing",
        "model_type",
        "string_pattern_mismatch",
        "string_too_long",
        "string_too_short",
        "string_type",
        "tuple_type",
        "value_error",
    }
)
_ALLOWED_PROPOSAL_FIELDS = frozenset(
    {
        "contract_version",
        "source_revision",
        "context_digest",
        "resources",
        "resource_id",
        "resource_type",
        "name",
        "arguments",
        "depends_on",
        "outputs",
        "value_type",
        "sensitive",
        "rationale",
        "requirements",
        "region",
        "monthly_budget_minor",
        "currency",
        "data_residency",
        "availability",
        "downtime_tolerance",
        "health_assertions",
        "kind",
        "target_resource_id",
        "description",
        "path",
        "method",
        "expected_status_code",
        "max_response_bytes",
        "timeout_seconds",
        "minimum_validity_days",
        "hostname_verification",
        "certificate_chain_validation",
        "payload_size_bytes",
        "cleanup_required",
        "operation",
        "maximum_attempts",
        "source_resource_id",
        "minimum_processed_events",
        "minimum_healthy_replicas",
        "fixture_case_id",
        "minimum_grounded_matches",
        "minimum_response_bytes",
        "response_format",
        "protocol",
        "port",
        "record_type",
        "minimum_answers",
        "recovery",
        "backup_required",
        "recovery_point_objective_minutes",
        "recovery_time_objective_minutes",
        "destructive_change_notes",
        "cost_assumptions",
        "source",
        "captured_at",
        "assumptions",
        "limitations",
    }
)
_LIST_FIELDS = frozenset(
    {
        "resources",
        "outputs",
        "depends_on",
        "data_residency",
        "health_assertions",
        "cost_assumptions",
        "assumptions",
        "limitations",
    }
)
_HEALTH_ASSERTION_DISCRIMINATORS = frozenset(
    {
        "http_response",
        "tls_certificate",
        "storage_roundtrip",
        "database_roundtrip",
        "queue_roundtrip",
        "event_processing",
        "container_readiness",
        "retrieval_groundedness",
        "inference_response",
        "network_connectivity",
        "dns_resolution",
    }
)
_RESOURCE_GRAPH_GUIDANCE = (
    _PROPOSAL_GRAPH_CHECKLIST
)
_GRAPH_VALIDATION_FEEDBACK = {
    "dependencies must reference other declared resources": (
        "unknown_dependency",
        (
            "Every dependency must exactly match a declared resource_id. Remove undeclared IDs and "
            "do not use Terraform resource names as dependency IDs."
        ),
    ),
    "resource dependency graph must be acyclic": (
        "dependency_cycle",
        (
            "Make the dependency graph acyclic. Remove an unnecessary dependency edge from each "
            "cycle while preserving required prerequisites."
        ),
    ),
    "resource IDs must be unique": (
        "duplicate_resource_id",
        (
            "Assign each resource a unique stable resource_id, then update every reference to the "
            "intended declared ID."
        ),
    ),
    "Terraform resource addresses must be unique": (
        "duplicate_terraform_address",
        (
            "Each (resource_type, name) pair must be unique. For distinct resources of the same "
            "type, keep every resource_id and assign valid distinct snake_case labels: retain the "
            "first label and suffix a later collision with _2, then _3 as needed (for example, "
            "worker and worker_2). Do not change resource IDs, resource types, references, "
            "dependencies, or customer requirements. If distinct labels would change the intended "
            "graph, preserve it and report the limitation."
        ),
    ),
    "references must target a declared resource": (
        "unknown_resource_reference",
        "Every typed resource_reference must target a declared resource_id and a declared output.",
    ),
    "references must name a declared output": (
        "unknown_reference_output",
        _UNKNOWN_REFERENCE_OUTPUT_GUIDANCE,
    ),
    "reference must match a declared output type": (
        "reference_type_mismatch",
        _TYPED_REFERENCE_REPAIR_GUIDANCE,
    ),
    "health assertions must target declared resources": (
        "unknown_health_target",
        (
            "Every health assertion target_resource_id and source_resource_id must match a declared "
            "resource_id."
        ),
    ),
    "proposal assumptions and limitations must be bounded text": (
        "invalid_assumption_text",
        "Keep every assumption and limitation as plain text of at most 500 characters.",
    ),
    "secret_reference values may only populate a Lambda secret ARN environment variable or a validated RDS secret grant": (
        "invalid_secret_reference_location",
        (
            "Do not author secret_reference objects in resource arguments. When an RDS-managed "
            "secret is required, use managed_rds_secret_consumers with the declared database, "
            "Lambda, role-policy resource IDs and an environment variable ending in _SECRET_ARN."
        ),
    ),
    "health assertion target resource type is incompatible": (
        "incompatible_health_target",
        _HEALTH_TARGET_COMPATIBILITY_GUIDANCE,
    ),
    "event probes must reference a declared source queue": (
        "unknown_event_source",
        "Set source_resource_id to the resource_id of a declared queue used by event processing.",
    ),
    "event probe source must be an SQS queue": (
        "unsupported_event_source",
        "Use an aws_sqs_queue resource as the source of an event_processing assertion.",
    ),
    "event probes require a declared SQS-to-Lambda event binding": (
        "missing_event_binding",
        _LAMBDA_EVENT_BINDING_GUIDANCE,
    ),
    "cost assumptions must target declared resources": (
        "unknown_cost_resource",
        "Set each cost assumption resource_id to an ID declared in resources.",
    ),
}
_RESOURCE_ARGUMENT_GUIDANCE = (
    "Use only literal JSON values for AWS resource attributes. Remove provider, provisioner, "
    "connection, backend, required_providers, access_key, secret_key, session_token, "
    "private_key, password, and user_data fields."
)
_RESOURCE_EXPRESSION_GUIDANCE = (
    "Use literal JSON values only; remove Terraform interpolation, directives, file reads, "
    "template functions, and other expressions. Use typed resource_reference objects for links."
)
_RESOURCE_CREDENTIAL_GUIDANCE = (
    "Never include a credential, plaintext secret, string ARN, or model-authored "
    "secret_reference inside resource arguments. For database credentials, enable the "
    "AWS-managed master secret, declare its secret_reference output, and use "
    "managed_rds_secret_consumers to connect the database, Lambda and exact role-policy resource; "
    "never set a password argument. "
    + _RESOURCE_CREDENTIAL_EXAMPLE
)
_RESOURCE_CREDENTIAL_CATEGORY_GUIDANCE = {
    "password_field": (
        "The rejected field is password-like. Remove its literal value and do not set a password "
        "argument. For RDS, enable the AWS-managed master secret, declare its secret_reference "
        "output, and use managed_rds_secret_consumers for its exact Lambda and role-policy links. "
        "Report a limitation "
        "if the application requirement cannot be met through that supported reference."
    ),
    "secret_field": (
        "The rejected field is secret-like. Do not keep or copy its literal value. For an "
        "AWS-managed RDS secret consumed by Lambda, use the declared master secret output and "
        "one top-level `managed_rds_secret_consumers` binding naming the existing database, "
        "Lambda, exact role-policy resource, and `_SECRET_ARN` variable. Do not place a typed "
        "reference or policy object in resource arguments. Otherwise preserve the requirement "
        "and report the limitation."
    ),
    "token_field": (
        "The rejected field is token-like. Do not invent or embed an API, bearer, or session token. "
        "Use only an existing approved secret reference in a supported location; otherwise preserve "
        "the requirement and report the limitation."
    ),
    "credential_field": (
        "The rejected field is credential-like. Never include access keys, private keys, or other "
        "credential values in the proposal. Credentials come from trusted execution code; use only "
        "an existing approved secret reference in a supported location or report the limitation."
    ),
    "authorization_field": (
        "The rejected field is authorization-like. Do not embed bearer tokens or authorization "
        "values in resource arguments. Use only a supported typed secret reference or report the "
        "limitation while preserving the requirement."
    ),
    "sensitive_field": _RESOURCE_CREDENTIAL_GUIDANCE,
}
_CREDENTIAL_LOCATION_GUIDANCE = {
    "lambda_environment_variable": (
        "The rejected credential is in a Lambda environment variables map. Remove the literal and "
        "do not author a typed reference there. For an RDS-managed master secret, keep the "
        "existing RDS output and add one top-level `managed_rds_secret_consumers` binding naming "
        "the existing database, Lambda, exact role-policy resource, and `_SECRET_ARN` variable. "
        "Trusted code inserts the typed reference and fixed grant. For another required secret "
        "with no supported binding, preserve the requirement and report the limitation; never "
        "invent a secret/resource, use a literal ARN, or weaken authentication."
    ),
    "lambda_environment_entry": (
        "The rejected credential is in a Lambda environment entry. Remove the literal and do not "
        "author a typed reference there. For an RDS-managed master secret, describe the existing "
        "database, Lambda, matching role-policy resource, and `_SECRET_ARN` variable in one "
        "top-level `managed_rds_secret_consumers` binding. Trusted code inserts the reference. "
        "Otherwise preserve the requirement and report the limitation."
    ),
    "database_password_argument": (
        "The rejected credential is on an RDS resource. Preserve the database, enable its "
        "AWS-managed master secret, declare the supported secret ARN output, and do not set a "
        "password argument. If the existing Lambda needs that secret, add its IDs and `_SECRET_ARN` "
        "variable name to the top-level `managed_rds_secret_consumers` binding; trusted code "
        "inserts the reference."
    ),
    "api_gateway_integration_argument": (
        "The rejected credential-like value is in an API Gateway v2 integration argument. "
        "Do not include credential, secret, token, or authorization literals. Preserve the "
        "declared integration behavior and customer authentication requirements. Use only "
        "resource references and authentication shapes supported by the validated contract; "
        "if the requirement cannot be expressed safely, report that limitation instead of "
        "weakening authentication, inventing secret material, or adding an unvalidated resource."
    ),
    "resource_argument": (
        "The rejected credential is in a resource argument with no supported secret-reference "
        "location. Remove the literal and preserve the requirement by describing an existing "
        "AWS-managed RDS secret consumer in the top-level `managed_rds_secret_consumers` binding; "
        "otherwise report the limitation."
    ),
}
_CREDENTIAL_LOCATION_CATEGORIES = frozenset(_CREDENTIAL_LOCATION_GUIDANCE)
_RESOURCE_RESERVED_TAG_GUIDANCE = (
    "Remove every tag whose key starts with DavDeploy. Trusted execution code adds the "
    "required ownership tags."
)
_RESOURCE_OUTPUT_GUIDANCE = (
    "Give every output a unique name. Use secret_reference outputs only on "
    "aws_db_instance or aws_rds_cluster with "
    "manage_master_user_password=true, and use the exact output name "
    "master_user_secret[0].secret_arn. Remove every other secret_reference output. "
    "A `managed_rds_secret_consumers` binding supports only an `aws_rds_cluster`, not an "
    "`aws_db_instance`. For a bound aws_rds_cluster, declare exactly "
    '`{"name":"master_user_secret[0].secret_arn","value_type":"secret_reference",'
    '"sensitive":true}` in outputs and set arguments.manage_master_user_password=true. '
    "Connect a consuming Lambda through the top-level `managed_rds_secret_consumers` binding; "
    "do not place the typed reference or grant in resource arguments. "
    "Do not add resources or change the selected architecture to repair this output."
)
_PLAN_ACCESS_GUIDANCE = {
    "unsupported_resource_type": (
        "The fixed plan-access profile supports only these AWS resource types: "
        "aws_apigatewayv2_api, aws_apigatewayv2_authorizer, aws_apigatewayv2_deployment, "
        "aws_apigatewayv2_integration, aws_apigatewayv2_integration_response, "
        "aws_apigatewayv2_route, aws_apigatewayv2_route_response, aws_apigatewayv2_stage, "
        "aws_db_instance, aws_db_subnet_group, aws_dynamodb_table, aws_iam_policy, "
        "aws_iam_role, aws_iam_role_policy, aws_iam_role_policy_attachment, "
        "aws_lambda_event_source_mapping, aws_lambda_function, aws_lambda_permission, "
        "aws_rds_cluster, aws_rds_cluster_instance, aws_s3_bucket, aws_s3_bucket_acl, "
        "aws_s3_bucket_cors_configuration, aws_s3_bucket_lifecycle_configuration, "
        "aws_s3_bucket_ownership_controls, aws_s3_bucket_policy, "
        "aws_s3_bucket_public_access_block, aws_s3_bucket_server_side_encryption_configuration, "
        "aws_s3_bucket_versioning, aws_sqs_queue, aws_sqs_queue_policy, aws_vpc, aws_subnet, "
        "and aws_security_group. Build the smallest supported graph that meets the explicit "
        "customer request and required workload capabilities. Architecture components, internal "
        "modules, observability choices, and cost estimates in the approved plan are recommendations, "
        "not additional requirements unless the customer request or an explicit required capability "
        "requires them. Omit optional unsupported monitoring resources when the required application "
        "behavior can be met without them, but keep deterministic health assertions for each required "
        "behavior. If the customer explicitly requires the unsupported service or capability, preserve "
        "the requirement and report the limitation. Never remove or weaken a customer requirement, "
        "invent a substitute, or add an unrelated resource. For rejected types "
        "`aws_aps_workspace` and `aws_grafana_workspace`, remove them only when they are optional "
        "observability recommendations; keep all required application resources and deterministic "
        "health assertions. For rejected `aws_secretsmanager_secret` or "
        "`aws_secretsmanager_secret_version`, do not declare standalone secret resources or hard-code "
        "a secret value. If the required application needs database credentials, use only the "
        "supported RDS-managed master secret on an already required `aws_db_instance` or "
        "`aws_rds_cluster`, with its typed `master_user_secret[0].secret_arn` output and one "
        "top-level `managed_rds_secret_consumers` binding. Trusted code inserts the Lambda "
        "reference and fixed grant; do not author them in resource arguments. Use this pattern "
        "only when needed. "
        "If another explicit secret requirement has no trusted supported `secret_reference`, preserve "
        "it and report the limitation; never invent a credential or substitute."
    ),
    "unsafe_resource_scope": (
        "The fixed read-only plan profile must derive exact same-account, same-region resource "
        "ARNs from literal resource identifiers or typed references to declared resources. Use "
        "safe literal names and valid declared outputs for bucket, table, queue, function, RDS, "
        "subnet-group, and IAM resources. Do not use expressions, wildcards, arbitrary ARNs, or "
        "untrusted references. Preserve all trusted application behavior and data needs; if no "
        "safe supported shape meets them, report the limitation instead of weakening them."
    ),
    "unsafe_resource_reference": (
        "Every IAM role or policy read must be scoped through a declared role or policy with a "
        "valid literal name, path, and typed reference. Do not add broader permissions, use "
        "wildcards, or substitute an unrelated role or policy. Preserve the trusted application "
        "behavior; if no safely scoped shape meets it, report the limitation."
    ),
    "no_supported_resources": (
        "Include at least one resource whose reads can be scoped by the fixed plan-access profile. "
        "Preserve the trusted application behavior and data needs; do not remove requirements or "
        "add an unrelated resource. If the required architecture has no supported shape, report "
        "that limitation."
    ),
}
_PLAN_ACCESS_FIELD_GUIDANCE = {
    ("aws_lambda_function", "function_name"): (
        "For this aws_lambda_function, set arguments.function_name to one exact literal string, "
        "such as application-handler. arguments.function_name must not be a resource_reference, "
        "expression, wildcard, ARN, or name_prefix. If another declared resource refers to this "
        "function, use that resource's typed reference to a provider-supported computed Lambda "
        "output such as arn or invoke_arn; never put a reference in the function's own name. "
        "Preserve the function's runtime, behavior, and permissions; do not broaden planner access."
    ),
    ("aws_iam_role", "name"): (
        _IAM_ROLE_REFERENCE_GUIDANCE
    ),
}
_PLAN_ACCESS_VALIDATION_FEEDBACK = {
    code: {
        "code": "invalid",
        "field": "resources",
        "issue": "plan_access_profile_mismatch",
        "plan_access_failure_category": code,
        "guidance": guidance,
    }
    for code, guidance in _PLAN_ACCESS_GUIDANCE.items()
}
_SECRET_REFERENCE_LOCATION_GUIDANCE = {
    "non_lambda_resource": (
        "The secret reference is on a non-Lambda resource. Preserve the selected architecture; "
        "do not add a Lambda solely to pass validation or remove a customer requirement. For an "
        "RDS cluster master secret used by exactly one Lambda, describe that link in "
        "managed_rds_secret_consumers with the declared database, Lambda and role-policy IDs. "
        "For the designated aws_iam_role_policy, omit arguments.policy entirely; trusted code "
        "constructs the complete fixed role policy. Do not author a resource policy or other secret action; "
        "otherwise report the unsupported requirement."
    ),
    "lambda_environment_variable_name": (
        "Keep the declared resources and outputs; set the binding's environment_variable_name "
        "to a name ending in _SECRET_ARN. Do not change the secret output or add a resource."
    ),
    "lambda_other_argument": (
        "Keep the declared Lambda, database and role-policy resources. Remove the model-authored "
        "typed reference from its current argument and describe the consumer once in "
        "managed_rds_secret_consumers. Trusted code places the reference in the fixed Lambda "
        "environment and role-policy locations. Do not change outputs or add resources."
    ),
}
_LAMBDA_EVENT_SOURCE_MAPPING_SECRET_REFERENCE_GUIDANCE = (
    "This plan contract does not support typed secret references in "
    "`aws_lambda_event_source_mapping` arguments. Preserve the declared mapping, its "
    "function/source bindings, resource IDs, and customer requirements; remove the "
    "model-authored `secret_reference` from the mapping without copying, transforming, "
    "wrapping, or replacing it with a literal ARN, placeholder, or other credential, and "
    "without moving it to another argument or resource. Keep all other required mapping "
    "settings. Only the supported RDS-managed master secret consumed by an "
    "existing Lambda may use `managed_rds_secret_consumers` and its fixed Lambda "
    "environment binding. If the event source requires secret-backed authentication that "
    "this contract cannot represent, preserve the graph and report that limitation. Do not "
    "add or remove resources, substitute credentials, or weaken the requirement."
)
_ALLOWED_FEEDBACK_GUIDANCE = frozenset(
    {
        _ID_PATTERN_GUIDANCE,
        _DUPLICATE_RESOURCE_ID_GUIDANCE,
        _RESOURCE_NAME_GUIDANCE,
        _RESOURCE_TYPE_GUIDANCE,
        _GENERIC_VALIDATION_GUIDANCE,
        _SECRET_CONSUMER_BINDING_NOT_COMPILED_GUIDANCE,
        _SECRET_CONSUMER_RESOURCE_TYPE_REPAIR_GUIDANCE,
        _SECRET_CONSUMER_ROLE_POLICY_TYPE_REPAIR_GUIDANCE,
        _SECRET_CONSUMER_ENVIRONMENT_REPAIR_GUIDANCE,
        _COMBINED_SECRET_BINDING_AND_RATIONALE_GUIDANCE,
        _COMBINED_RDS_PASSWORD_AND_RATIONALE_GUIDANCE,
        _COMBINED_RESOURCE_COMPLETENESS_AND_IDENTIFIERS_GUIDANCE,
        _RESOURCE_GRAPH_GUIDANCE,
        _RESOURCE_ARGUMENT_GUIDANCE,
        _RESOURCE_EXPRESSION_GUIDANCE,
        _RESOURCE_CREDENTIAL_GUIDANCE,
        *_RESOURCE_CREDENTIAL_CATEGORY_GUIDANCE.values(),
        *_CREDENTIAL_LOCATION_GUIDANCE.values(),
        _RESOURCE_RESERVED_TAG_GUIDANCE,
        _RESOURCE_OUTPUT_GUIDANCE,
        _COMBINED_RDS_OUTPUT_AND_PROPOSAL_REPAIR_GUIDANCE,
        _COMBINED_SECRET_RATIONALE_AND_PROPOSAL_REPAIR_GUIDANCE,
        _RDS_SECRET_OUTPUT_AND_RESOURCE_COMPLETENESS_GUIDANCE,
        *_SECRET_REFERENCE_LOCATION_GUIDANCE.values(),
        _LAMBDA_EVENT_SOURCE_MAPPING_SECRET_REFERENCE_GUIDANCE,
        _TOP_LEVEL_PROPOSAL_WRAPPER_GUIDANCE,
        _PROPOSAL_EXTRA_CHILD_GUIDANCE,
        _PROPOSAL_WRAPPER_SHAPE_GUIDANCE,
        _UNCLASSIFIED_PROPOSAL_FIELD_GUIDANCE,
        _HEALTH_PAYLOAD_SIZE_GUIDANCE,
        _UNKNOWN_RESOURCE_FIELD_GUIDANCE,
        _RESOURCE_LIST_GUIDANCE,
        _EMPTY_RESOURCE_LIST_GUIDANCE,
        *_RESOURCE_OBJECT_SHAPE_GUIDANCE.values(),
        _RESOURCE_OBJECT_VALUE_ERROR_GUIDANCE,
        *_RESOURCE_REQUIRED_FIELD_GUIDANCE.values(),
        _UNKNOWN_ARGUMENTS_FIELD_GUIDANCE,
        _UNKNOWN_OUTPUT_FIELD_GUIDANCE,
        _UNKNOWN_HEALTH_FIELD_GUIDANCE,
        _HEALTH_ASSERTION_OPERATION_GUIDANCE,
        _UNKNOWN_COST_FIELD_GUIDANCE,
        _UNKNOWN_REQUIREMENTS_FIELD_GUIDANCE,
        _UNKNOWN_CONTRACT_FIELD_GUIDANCE,
        _LAMBDA_CONTAINER_READINESS_GUIDANCE,
        _LAMBDA_HTTP_RESPONSE_GUIDANCE,
        _API_GATEWAY_ROUTE_HTTP_RESPONSE_GUIDANCE,
        _LAMBDA_EVENT_BINDING_GUIDANCE,
        _IAM_ROLE_LAMBDA_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE,
        _API_GATEWAY_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE,
        _SECURITY_GROUP_RDS_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE,
        _UNKNOWN_REFERENCE_OUTPUT_NO_DECLARATIONS_GUIDANCE,
        *(guidance for _, guidance in _GRAPH_VALIDATION_FEEDBACK.values()),
        *_PLAN_ACCESS_GUIDANCE.values(),
        *_PLAN_ACCESS_FIELD_GUIDANCE.values(),
    }
)
_ALLOWED_VALIDATION_ISSUES = frozenset(
    {
        "resource_list_shape",
        "resource_count",
        "forbidden_argument_key",
        "terraform_expression",
        "credential_value",
        "reserved_ownership_tag",
        "duplicate_output_name",
        "unsupported_secret_output",
        "proposal_wrapper_depth_exceeded",
        "proposal_wrapper_sibling_mismatch",
        "proposal_wrapper_inner_shape_unrecognized",
        "proposal_wrapper_extra_child_on_typed_root",
        "proposal_wrapper_shape_unrecognized",
        "proposal_field_extra_unclassified",
        "secret_consumer_binding_not_compiled",
        "unknown_dependency",
        "dependency_cycle",
        "duplicate_resource_id",
        "duplicate_terraform_address",
        "unknown_resource_reference",
        "reference_type_mismatch",
        "unknown_health_target",
        *(issue for issue, _ in _GRAPH_VALIDATION_FEEDBACK.values()),
        "plan_access_profile_mismatch",
    }
)


class NovaTerraformGenerationFailed(ModelGatewayUnavailable):
    """Safe failure carrying bounded usage and validation evidence."""

    def __init__(
        self,
        message: str,
        *,
        attempt_count: int,
        usage: ModelUsage,
        evidence: tuple[EvidenceRef, ...],
        failure_code: str = "proposal_invalid",
        validation_feedback: tuple[dict[str, Any], ...] = (),
        outcome_uncertain: bool = False,
        provider_error_category: str | None = None,
        structured_response_category: str | None = None,
    ):
        super().__init__(
            message,
            outcome_uncertain=outcome_uncertain,
            provider_error_category=provider_error_category,
            failure_code=failure_code,
            structured_response_category=structured_response_category,
        )
        self.attempt_count = attempt_count
        self.usage = usage
        self.evidence = evidence
        self.failure_code = (
            failure_code
            if isinstance(failure_code, str)
            and failure_code in _ALLOWED_GENERATION_FAILURE_CODES
            else "proposal_invalid"
        )
        sanitized_feedback = []
        for item in validation_feedback[:_MAX_VALIDATION_FEEDBACK]:
            safe_invalid = (
                isinstance(item, dict)
                and item.get("code") == "invalid"
                and isinstance(item.get("field"), str)
                and _is_canonical_feedback_path(item["field"])
                and isinstance(item.get("guidance"), str)
                and item.get("guidance") in _ALLOWED_FEEDBACK_GUIDANCE
            )
            safe_resource_count = (
                isinstance(item, dict)
                and item.get("code") in {"too_long", "too_short"}
                and item.get("field") == "resources"
                and item.get("issue") == "resource_count"
                and item.get("guidance")
                == (
                    _EMPTY_RESOURCE_LIST_GUIDANCE
                    if item.get("code") == "too_short"
                    else _RESOURCE_LIST_GUIDANCE
                )
            )
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("code"), str)
                or not (
                    item.get("code") in _ALLOWED_PYDANTIC_ERROR_CODES
                    or item.get("code") == "trusted_context_mismatch"
                    or safe_invalid
                    or safe_resource_count
                )
                or not isinstance(item.get("field"), str)
                or not _SAFE_FEEDBACK_FIELD.fullmatch(item["field"])
            ):
                continue
            sanitized = {"code": item["code"], "field": item["field"]}
            issue = item.get("issue")
            if isinstance(issue, str) and issue in _ALLOWED_VALIDATION_ISSUES:
                sanitized["issue"] = issue
            guidance = item.get("guidance")
            if isinstance(guidance, str) and guidance in _ALLOWED_FEEDBACK_GUIDANCE:
                sanitized["guidance"] = guidance
            assertion_kind = item.get("assertion_kind")
            if (
                isinstance(assertion_kind, str)
                and assertion_kind in HEALTH_ASSERTION_TARGET_RESOURCE_TYPES
            ):
                sanitized["assertion_kind"] = assertion_kind
            resource_type = item.get("observed_resource_type")
            if isinstance(resource_type, str) and re.fullmatch(
                r"aws_[a-z0-9_]{2,120}", resource_type
            ):
                sanitized["observed_resource_type"] = resource_type
            secret_location = item.get("secret_reference_location")
            if (
                isinstance(secret_location, str)
                and secret_location in SECRET_REFERENCE_LOCATION_CATEGORIES
            ):
                sanitized["secret_reference_location"] = secret_location
            secret_binding_categories = item.get("secret_binding_issue_categories")
            if isinstance(secret_binding_categories, list):
                safe_binding_categories = sorted(
                    {
                        category
                        for category in secret_binding_categories
                        if isinstance(category, str)
                        and category in _SECRET_BINDING_DIAGNOSTIC_CATEGORIES
                    }
                )
                if safe_binding_categories:
                    sanitized["secret_binding_issue_categories"] = safe_binding_categories
            secret_output_categories = item.get("secret_output_issue_categories")
            if isinstance(secret_output_categories, list):
                safe_output_categories = sorted(
                    {
                        category
                        for category in secret_output_categories
                        if isinstance(category, str)
                        and category in _SECRET_OUTPUT_DIAGNOSTIC_CATEGORIES
                    }
                )
                if safe_output_categories:
                    sanitized["secret_output_issue_categories"] = safe_output_categories
            credential_category = item.get("credential_value_category")
            if (
                isinstance(credential_category, str)
                and credential_category in CREDENTIAL_VALUE_CATEGORIES
            ):
                sanitized["credential_value_category"] = credential_category
            credential_location = item.get("credential_location_category")
            if (
                isinstance(credential_location, str)
                and credential_location in _CREDENTIAL_LOCATION_CATEGORIES
            ):
                sanitized["credential_location_category"] = credential_location
                sanitized["credential_location_guidance"] = _CREDENTIAL_LOCATION_GUIDANCE[
                    credential_location
                ]
            plan_access_category = item.get("plan_access_failure_category")
            if isinstance(plan_access_category, str) and plan_access_category in _PLAN_ACCESS_GUIDANCE:
                sanitized["plan_access_failure_category"] = plan_access_category
            access_resource_type = item.get("plan_access_resource_type")
            if (
                isinstance(access_resource_type, str)
                and access_resource_type in SUPPORTED_PLAN_RESOURCE_TYPES
            ):
                sanitized["plan_access_resource_type"] = access_resource_type
            access_argument_field = item.get("plan_access_argument_field")
            if (
                isinstance(access_argument_field, str)
                and access_argument_field in PLAN_ACCESS_ARGUMENT_FIELDS
            ):
                sanitized["plan_access_argument_field"] = access_argument_field
            for category_field in ("output_value_type_category", "reference_value_type_category"):
                category = item.get(category_field)
                if isinstance(category, str) and category in _REFERENCE_VALUE_TYPE_CATEGORIES:
                    sanitized[category_field] = category
            for category_field in ("target_resource_category", "consumer_resource_category"):
                category = item.get(category_field)
                if isinstance(category, str) and category in _REFERENCE_RESOURCE_CATEGORIES:
                    sanitized[category_field] = category
            for category_field, allowed_categories in (
                ("iam_role_name_argument_category", _IAM_ROLE_NAME_ARGUMENT_CATEGORIES),
                ("iam_role_name_output_category", _IAM_ROLE_NAME_OUTPUT_CATEGORIES),
            ):
                category = item.get(category_field)
                if isinstance(category, str) and category in allowed_categories:
                    sanitized[category_field] = category
            for type_field in ("target_resource_type", "consumer_resource_type"):
                resource_type = item.get(type_field)
                if (
                    isinstance(resource_type, str)
                    and resource_type in _REFERENCE_RESOURCE_CATEGORY_BY_TYPE
                ):
                    sanitized[type_field] = resource_type
            reference_field = item.get("reference_field_category")
            if isinstance(reference_field, str) and reference_field in {
                "api_id",
                "rest_api_id",
                "lambda_execution_role",
                "lambda_integration_uri",
                "iam_role_policy_role",
                "rds_vpc_security_group_ids",
                "other",
            }:
                sanitized["reference_field_category"] = reference_field
            output_categories = item.get("declared_output_type_categories")
            if isinstance(output_categories, str):
                categories = output_categories.split(",")
                if (
                    1 <= len(categories) <= 6
                    and all(category in _REFERENCE_VALUE_TYPE_CATEGORIES for category in categories)
                ):
                    sanitized["declared_output_type_categories"] = ",".join(
                        sorted(set(categories))
                    )
            unsupported_types = item.get("unsupported_resource_types")
            if (
                isinstance(unsupported_types, (list, tuple))
                and 1 <= len(unsupported_types) <= 8
                and all(
                    isinstance(resource_type, str)
                    and re.fullmatch(r"aws_[a-z0-9_]{2,62}", resource_type)
                    for resource_type in unsupported_types
                )
            ):
                sanitized["unsupported_resource_types"] = sorted(
                    set(unsupported_types)
                )
            sanitized_feedback.append(sanitized)
        self.validation_feedback = tuple(sanitized_feedback)


def generation_context_digest(
    approved_plan: dict[str, Any], source_revision: str | None = None
) -> str:
    """Recompute the exact trusted context digest expected from a Nova proposal."""
    context = trusted_context(approved_plan, source_revision)
    _, digest = bind_generation_context(
        {"task": NOVA_TERRAFORM_GENERATION_TASK, "approved_plan": approved_plan}, context
    )
    return digest


@dataclass(frozen=True)
class TerraformGenerationResult:
    proposal: GeneratedDeploymentProposal
    response: ModelResponse


@dataclass(frozen=True)
class ProposalValidationFeedback:
    """Bounded, trusted metadata for a deterministic proposal validator result."""

    code: str
    unsupported_resource_types: tuple[str, ...] = ()
    plan_access_resource_type: str | None = None
    plan_access_argument_field: str | None = None


class NovaTerraformGenerator:
    """Generate a typed proposal; output remains non-executable plan evidence."""

    def __init__(
        self,
        gateway: ModelGateway | None = None,
        model_id: str = NOVA_2_LITE_MODEL_ID,
        max_output_tokens: int = 6_000,
        timeout_seconds: int = 60,
        data_policy: str = "bedrock-no-training",
        max_semantic_attempts: int = 2,
        total_timeout_seconds: int = DEFAULT_TOTAL_TIMEOUT_SECONDS,
    ):
        if max_semantic_attempts not in range(1, MAX_SEMANTIC_ATTEMPTS + 1):
            raise ValueError(f"semantic attempts must be between 1 and {MAX_SEMANTIC_ATTEMPTS}")
        if total_timeout_seconds not in range(1, 181):
            raise ValueError("total generation timeout must be between 1 and 180 seconds")
        self.gateway = gateway or configured_model_gateway()
        self.model_id = model_id
        self.max_output_tokens = max_output_tokens
        self.timeout_seconds = timeout_seconds
        self.data_policy = data_policy
        self.max_semantic_attempts = max_semantic_attempts
        self.total_timeout_seconds = total_timeout_seconds
        self.policy = ModelCallPolicy(
            max_output_tokens=max_output_tokens,
            max_timeout_seconds=timeout_seconds,
            allowed_providers=frozenset({"bedrock"}),
            allowed_data_policies=frozenset({data_policy}),
        )

    def generate(
        self,
        *,
        approved_plan: dict[str, Any],
        tenant: TenantScope,
        source_revision: str | None = None,
        proposal_validator: (
            Callable[
                [GeneratedDeploymentProposal],
                str | ProposalValidationFeedback | None,
            ]
            | None
        ) = None,
    ) -> TerraformGenerationResult:
        """Return an untrusted proposal bound to trusted revision and region."""
        context = trusted_context(approved_plan, source_revision)
        document = {"task": NOVA_TERRAFORM_GENERATION_TASK, "approved_plan": approved_plan}
        document, trusted_context_digest = bind_generation_context(document, context)
        base_request = ModelRequest(
            tenant=tenant,
            purpose=ModelPurpose.TERRAFORM_GENERATION,
            provider="bedrock",
            model=self.model_id,
            prompt_version=NOVA_TERRAFORM_PROMPT_VERSION,
            input_digest=model_input_digest(document),
            timeout_seconds=self.timeout_seconds,
            max_output_tokens=self.max_output_tokens,
            data_policy=self.data_policy,
        )
        schema = _nova_terraform_tool_schema(context, trusted_context_digest)
        deadline = time.monotonic() + self.total_timeout_seconds
        responses: list[ModelResponse] = []
        feedback: list[dict[str, str]] | None = None
        active_gateway = (
            self.gateway.primary
            if isinstance(self.gateway, FallbackModelGateway)
            else self.gateway
        )

        for _attempt in range(self.max_semantic_attempts):
            remaining_seconds = deadline - time.monotonic()
            if remaining_seconds <= 0:
                break

            attempt_document = document
            if feedback is not None:
                # The trusted source and digest are copied verbatim. Only the
                # bounded, sanitized diagnostics vary between attempts.
                attempt_document = {**document, "validation_feedback": feedback}
            request = base_request.model_copy(
                update={
                    "request_id": str(uuid4()),
                    "input_digest": model_input_digest(attempt_document),
                    "timeout_seconds": max(
                        1, min(self.timeout_seconds, math.ceil(remaining_seconds))
                    ),
                }
            )
            try:
                response = guarded_generate_structured(
                    active_gateway,
                    request,
                    attempt_document,
                    schema,
                    self.policy,
                )
            except ModelGatewayUnavailable as error:
                raise _generation_failure(
                    "Nova Terraform generation stopped before a valid response. "
                    "Check provider availability and retry.",
                    responses,
                    additional_usage=error.usage
                    or ModelUsage(estimated_cost_usd=None),
                    additional_evidence=error.evidence,
                    semantic_retry_count=len(responses),
                    attempt_count=len(responses) + 1,
                    failure_code=error.failure_code
                    or (
                        "provider_unavailable"
                        if error.provider_error_category is not None
                        else "model_gateway_unavailable"
                    ),
                    validation_feedback=feedback or [],
                    outcome_uncertain=error.outcome_uncertain,
                    provider_error_category=error.provider_error_category,
                    structured_response_category=error.structured_response_category,
                ) from None
            responses.append(response)
            if response.request.provider != "bedrock":
                raise _generation_failure(
                    "dynamic Terraform generation requires enabled Nova 2 Lite",
                    responses,
                    failure_code="provider_mismatch",
                ) from None
            if response.request.input_digest != request.input_digest:
                raise _generation_failure(
                    "Nova Terraform response did not match its bound request",
                    responses,
                    failure_code="request_binding_mismatch",
                ) from None
            if time.monotonic() > deadline:
                break

            secret_binding_diagnostics: list[str] = []
            try:
                normalized_output = _unwrap_nova_proposal_envelope(response.output)
                normalized_output = _normalize_nova_health_assertion_groups(normalized_output)
                normalized_output = _normalize_nova_health_assertion_operations(normalized_output)
                # Resolve the typed secret-consumer IDs against the proposal's original
                # resource IDs. The canonical ID normalizer then rewrites the inserted
                # typed references together with every other graph reference.
                normalized_output = _normalize_nova_managed_rds_secret_consumers(
                    normalized_output, secret_binding_diagnostics
                )
                normalized_output = _normalize_managed_rds_cluster_password(normalized_output)
                has_duplicate_source_ids = has_duplicate_generated_resource_ids(normalized_output)
                normalized_output = normalize_generated_resource_ids(normalized_output)
                normalized_output = normalize_generated_resource_names(normalized_output)
                normalized_output = normalize_api_gateway_id_reference(normalized_output)
                normalized_output = normalize_lambda_apigatewayv2_invoke_arn_reference(
                    normalized_output
                )
                normalized_output = normalize_iam_role_lambda_arn_reference(
                    normalized_output
                )
                normalized_output = normalize_iam_role_policy_name_reference(
                    normalized_output
                )
                normalized_output = normalize_api_gateway_integration_target(normalized_output)
                normalized_output = normalize_api_gateway_stage_deployment_reference(
                    normalized_output
                )
                normalized_output = normalize_managed_lambda_secret_reference(normalized_output)
                normalized_output = normalize_lambda_http_response_target(normalized_output)
                proposal = GeneratedDeploymentProposal.model_validate(
                    normalized_output
                )
            except ValidationError as error:
                feedback = _prioritize_secret_reference_location_feedback(
                    _sanitize_pydantic_feedback(
                        error,
                        normalized_output,
                        secret_binding_diagnostics=secret_binding_diagnostics,
                    )
                )
                if has_duplicate_source_ids:
                    feedback = _duplicate_resource_id_repair_feedback(feedback)
            else:
                feedback = _trusted_context_feedback(
                    proposal, context, trusted_context_digest
                )
                if not feedback:
                    try:
                        validate_generation_context(
                            proposal, context, trusted_context_digest
                        )
                    except ModelGatewayUnavailable:
                        # Keep any unexpected validator failure opaque and safe.
                        feedback = [
                            {"code": "trusted_context_mismatch", "field": "proposal"}
                        ]
                    else:
                        validation_code = None
                        if proposal_validator is not None:
                            try:
                                validation_code = proposal_validator(proposal)
                            except Exception:  # noqa: BLE001 - suppress trusted validator details
                                raise _generation_failure(
                                    "Nova proposal validation could not be confirmed safely.",
                                    responses,
                                    failure_code="proposal_invalid",
                                ) from None
                        if validation_code is None:
                            return TerraformGenerationResult(
                                proposal=proposal,
                                response=_aggregate_model_responses(responses),
                            )
                        validation_details = (
                            validation_code
                            if isinstance(validation_code, ProposalValidationFeedback)
                            else None
                        )
                        validation_issue = (
                            validation_details.code
                            if validation_details is not None
                            else validation_code
                        )
                        safe_feedback = _PLAN_ACCESS_VALIDATION_FEEDBACK.get(validation_issue)
                        if safe_feedback is None:
                            raise _generation_failure(
                                "Nova proposal validation could not be confirmed safely.",
                                responses,
                                failure_code="proposal_invalid",
                            ) from None
                        feedback_item = dict(safe_feedback)
                        if (
                            validation_details is not None
                            and validation_issue == "unsupported_resource_type"
                        ):
                            rejected_types = validation_details.unsupported_resource_types
                            if (
                                1 <= len(rejected_types) <= 8
                                and all(
                                    isinstance(resource_type, str)
                                    and re.fullmatch(r"aws_[a-z0-9_]{2,62}", resource_type)
                                    for resource_type in rejected_types
                                )
                            ):
                                feedback_item["unsupported_resource_types"] = sorted(
                                    set(rejected_types)
                                )
                        if (
                            validation_details is not None
                            and validation_issue
                            in {"unsafe_resource_scope", "unsafe_resource_reference"}
                        ):
                            if (
                                validation_details.plan_access_resource_type
                                in SUPPORTED_PLAN_RESOURCE_TYPES
                            ):
                                feedback_item["plan_access_resource_type"] = (
                                    validation_details.plan_access_resource_type
                                )
                            if (
                                validation_details.plan_access_argument_field
                                in PLAN_ACCESS_ARGUMENT_FIELDS
                            ):
                                feedback_item["plan_access_argument_field"] = (
                                    validation_details.plan_access_argument_field
                                )
                            field_guidance = _PLAN_ACCESS_FIELD_GUIDANCE.get(
                                (
                                    validation_details.plan_access_resource_type,
                                    validation_details.plan_access_argument_field,
                                )
                            )
                            if field_guidance is not None:
                                feedback_item["guidance"] = field_guidance
                        feedback = [feedback_item]

        raise _generation_failure(
            "Nova could not produce a valid deployment proposal within the bounded "
            f"{self.max_semantic_attempts}-attempt, {self.total_timeout_seconds}-second "
            "limit. Review the plan inputs and retry.",
            responses,
            failure_code=(
                "plan_access_profile_mismatch"
                if feedback
                and any(
                    item.get("issue") == "plan_access_profile_mismatch" for item in feedback
                )
                else "proposal_invalid" if feedback else "generation_timeout"
            ),
            validation_feedback=feedback or [],
        ) from None

    @staticmethod
    def terraform_json(
        proposal: GeneratedDeploymentProposal,
        *,
        expected_account_id: str | None = None,
        region: str | None = None,
    ) -> dict[str, Any]:
        return {
            "terraform": {
                "required_version": ">= 1.6.0",
                "required_providers": {"aws": {"source": "hashicorp/aws", "version": "~> 5.0"}},
            },
            "resource": terraform_resource_blocks(
                proposal, expected_account_id=expected_account_id, region=region
            ),
        }


def _apply_combined_repair_guidance(feedback: list[dict[str, str]]) -> list[dict[str, str]]:
    """Replace disconnected instructions with one fixed repair for known combined failures."""
    has_unsupported_secret_output = any(
        item.get("issue") == "unsupported_secret_output" for item in feedback
    )
    has_missing_rationale = any(
        item.get("code") == "missing" and item.get("field") == "resources[*].rationale"
        for item in feedback
    )
    has_resource_identifier_pattern_error = any(
        item.get("code") == "string_pattern_mismatch"
        and item.get("field") in {"resources[*].name", "resources[*].resource_id"}
        for item in feedback
    )
    has_unclassified_proposal_extra = any(
        item.get("issue") == "proposal_field_extra_unclassified" for item in feedback
    )
    has_misplaced_secret_reference = any(
        item.get("issue") == "invalid_secret_reference_location"
        and item.get("secret_reference_location")
        in {"lambda_other_argument", "non_lambda_resource"}
        for item in feedback
    )
    has_uncompiled_secret_binding = any(
        item.get("issue") == "secret_consumer_binding_not_compiled" for item in feedback
    )
    has_inline_role_policy_type_mismatch = any(
        item.get("issue") == "secret_consumer_binding_not_compiled"
        and "role_policy_resource_type_mismatch"
        in item.get("secret_binding_issue_categories", [])
        for item in feedback
    )
    has_rds_database_password = any(
        item.get("issue") == "credential_value"
        and item.get("credential_location_category") == "database_password_argument"
        for item in feedback
    )
    has_secret_field_resource_credential = any(
        item.get("issue") == "credential_value"
        and item.get("credential_value_category") == "secret_field"
        and item.get("credential_location_category") == "resource_argument"
        for item in feedback
    )
    has_lambda_secret_field_credential = any(
        item.get("issue") == "credential_value"
        and item.get("credential_value_category") == "secret_field"
        and item.get("credential_location_category") == "resource_argument"
        and item.get("observed_resource_type") == "aws_lambda_function"
        for item in feedback
    )
    has_lambda_bound_environment_variable_conflict = any(
        item.get("issue") == "secret_consumer_binding_not_compiled"
        and "lambda_bound_environment_variable_conflict"
        in item.get("secret_binding_issue_categories", [])
        for item in feedback
    )
    if (
        has_secret_field_resource_credential
        and has_misplaced_secret_reference
        and has_missing_rationale
    ):
        for item in feedback:
            if (
                item.get("issue") == "credential_value"
                and item.get("credential_value_category") == "secret_field"
                and item.get("credential_location_category") == "resource_argument"
            ) or (
                item.get("issue") == "invalid_secret_reference_location"
                and item.get("secret_reference_location")
                in {"lambda_other_argument", "non_lambda_resource"}
            ) or (
                item.get("code") == "missing"
                and item.get("field") == "resources[*].rationale"
            ):
                item["guidance"] = _COMBINED_SECRET_BINDING_AND_RATIONALE_GUIDANCE
    if has_missing_rationale and has_resource_identifier_pattern_error:
        for item in feedback:
            if (
                item.get("code") == "missing"
                and item.get("field") == "resources[*].rationale"
            ) or (
                item.get("code") == "string_pattern_mismatch"
                and item.get("field")
                in {"resources[*].name", "resources[*].resource_id"}
            ):
                item["guidance"] = _COMBINED_RESOURCE_COMPLETENESS_AND_IDENTIFIERS_GUIDANCE
    if has_unsupported_secret_output and has_missing_rationale:
        for item in feedback:
            if item.get("issue") == "proposal_field_extra_unclassified":
                item["guidance"] = _COMBINED_RDS_OUTPUT_AND_PROPOSAL_REPAIR_GUIDANCE
    if (
        has_misplaced_secret_reference
        and has_missing_rationale
        and has_unclassified_proposal_extra
    ):
        for item in feedback:
            if item.get("issue") == "proposal_field_extra_unclassified":
                item["guidance"] = _COMBINED_SECRET_RATIONALE_AND_PROPOSAL_REPAIR_GUIDANCE
    if has_uncompiled_secret_binding and has_missing_rationale:
        for item in feedback:
            if item.get("issue") == "secret_consumer_binding_not_compiled":
                item["guidance"] = _COMBINED_SECRET_BINDING_AND_RATIONALE_GUIDANCE
    if has_rds_database_password and has_missing_rationale:
        for item in feedback:
            if (
                item.get("issue") == "credential_value"
                and item.get("credential_location_category") == "database_password_argument"
            ) or (
                item.get("code") == "missing"
                and item.get("field") == "resources[*].rationale"
            ) or (
                has_uncompiled_secret_binding
                and item.get("issue") == "secret_consumer_binding_not_compiled"
            ):
                item["guidance"] = _COMBINED_RDS_PASSWORD_AND_RATIONALE_GUIDANCE
    if (
        has_misplaced_secret_reference
        and has_uncompiled_secret_binding
        and has_inline_role_policy_type_mismatch
        and any(
            item.get("issue") == "invalid_secret_reference_location"
            and item.get("secret_reference_location") == "lambda_other_argument"
            for item in feedback
        )
    ):
        for item in feedback:
            if (
                item.get("issue") == "secret_consumer_binding_not_compiled"
                or (
                    item.get("issue") == "invalid_secret_reference_location"
                    and item.get("secret_reference_location") == "lambda_other_argument"
                )
            ):
                item["guidance"] = _COMBINED_LAMBDA_SECRET_AND_ROLE_POLICY_BINDING_GUIDANCE
    if (
        has_lambda_secret_field_credential
        and has_uncompiled_secret_binding
        and has_lambda_bound_environment_variable_conflict
    ):
        for item in feedback:
            if (
                item.get("issue") == "credential_value"
                and item.get("credential_value_category") == "secret_field"
                and item.get("credential_location_category") == "resource_argument"
                and item.get("observed_resource_type")
                in {"aws_lambda_function", "aws_iam_role_policy"}
            ) or (
                item.get("issue") == "secret_consumer_binding_not_compiled"
                and "lambda_bound_environment_variable_conflict"
                in item.get("secret_binding_issue_categories", [])
            ):
                item["guidance"] = (
                    _COMBINED_LAMBDA_SECRET_VALUE_AND_BINDING_CONFLICT_GUIDANCE
                )
    return feedback


def _duplicate_resource_id_repair_feedback(
    feedback: list[dict[str, str]],
) -> list[dict[str, str]]:
    """Replace value-level ID errors with safe guidance when references are ambiguous."""
    remaining = [
        item for item in feedback if item.get("field") != "resources[*].resource_id"
    ]
    remaining.append(
        {
            "code": "value_error",
            "field": "resources[*].resource_id",
            "guidance": _DUPLICATE_RESOURCE_ID_GUIDANCE,
        }
    )
    return remaining


def _secret_output_diagnostic_categories(output: Any) -> list[str]:
    """Classify typed secret-output failures without exposing model values."""
    if not isinstance(output, dict) or not isinstance(output.get("resources"), list):
        return []
    categories: set[str] = set()
    for resource in output["resources"]:
        if not isinstance(resource, dict):
            continue
        outputs = resource.get("outputs")
        if not isinstance(outputs, (list, tuple)):
            continue
        secret_outputs = [
            item
            for item in outputs
            if isinstance(item, dict) and item.get("value_type") == "secret_reference"
        ]
        if not secret_outputs:
            continue
        if resource.get("resource_type") not in {"aws_db_instance", "aws_rds_cluster"}:
            categories.add("secret_output_resource_type_unsupported")
        if any(
            item.get("name") != "master_user_secret[0].secret_arn"
            for item in secret_outputs
        ):
            categories.add("secret_output_name_unsupported")
        arguments = resource.get("arguments")
        if not isinstance(arguments, dict) or arguments.get("manage_master_user_password") is not True:
            categories.add("secret_output_managed_password_not_enabled")
    return sorted(categories)


def _sanitize_pydantic_feedback(
    error: ValidationError,
    normalized_output: Any = None,
    *,
    secret_binding_diagnostics: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Expose stable error codes, canonical schema paths, and fixed guidance."""

    wrapper_issue = _proposal_envelope_failure_issue(normalized_output)
    if wrapper_issue in {
        "proposal_wrapper_depth_exceeded",
        "proposal_wrapper_sibling_mismatch",
        "proposal_wrapper_inner_shape_unrecognized",
    } and any(
        item.get("type") == "extra_forbidden"
        and _canonical_field_path(item.get("loc") or ()) == "proposal"
        for item in error.errors(
            include_url=False, include_context=True, include_input=False
        )
    ):
        guidance = {
            "proposal_wrapper_extra_child_on_typed_root": _PROPOSAL_EXTRA_CHILD_GUIDANCE,
            "proposal_wrapper_shape_unrecognized": _PROPOSAL_WRAPPER_SHAPE_GUIDANCE,
        }.get(wrapper_issue, _TOP_LEVEL_PROPOSAL_WRAPPER_GUIDANCE)
        return [
            {
                "code": "extra_forbidden",
                "field": "proposal",
                "issue": wrapper_issue,
                "guidance": guidance,
            }
        ]

    feedback: list[dict[str, Any]] = []
    for item in error.errors(
        include_url=False, include_context=True, include_input=False
    )[:_MAX_VALIDATION_FEEDBACK]:
        code = str(item.get("type") or "invalid")
        safe_field = (
            _canonical_field_path(item.get("loc") or ())
        )
        resource_count_error = safe_field == "resources" and code in {"too_long", "too_short"}
        safe_code = (
            code
            if code in _ALLOWED_PYDANTIC_ERROR_CODES or resource_count_error
            else "invalid"
        )
        unconsumed_binding = safe_code == "extra_forbidden" and tuple(
            item.get("loc") or ()
        )[:1] == ("managed_rds_secret_consumers",)
        if unconsumed_binding:
            safe_field = "managed_rds_secret_consumers"
        entry = {"code": safe_code, "field": safe_field}
        context = item.get("ctx") or {}
        cause = context.get("error") if isinstance(context, dict) else None
        issue = _validation_issue(safe_code, safe_field, cause)
        if unconsumed_binding:
            issue = "secret_consumer_binding_not_compiled"
            categories = sorted(
                {
                    category
                    for category in (secret_binding_diagnostics or [])
                    if category in _SECRET_BINDING_DIAGNOSTIC_CATEGORIES
                }
            )
            if categories:
                entry["secret_binding_issue_categories"] = categories
        elif safe_code == "extra_forbidden" and safe_field == "proposal":
            issue = (
                _proposal_envelope_failure_issue(normalized_output)
                or issue
                or "proposal_field_extra_unclassified"
            )
        if issue:
            entry["issue"] = issue
        if issue == "unsupported_secret_output":
            output_categories = _secret_output_diagnostic_categories(normalized_output)
            if output_categories:
                entry["secret_output_issue_categories"] = output_categories
        guidance = _validation_guidance(safe_code, safe_field, cause)
        if issue == "proposal_wrapper_extra_child_on_typed_root":
            guidance = _PROPOSAL_EXTRA_CHILD_GUIDANCE
        elif issue == "proposal_wrapper_shape_unrecognized":
            guidance = _PROPOSAL_WRAPPER_SHAPE_GUIDANCE
        elif issue == "proposal_field_extra_unclassified":
            guidance = _UNCLASSIFIED_PROPOSAL_FIELD_GUIDANCE
        elif issue == "secret_consumer_binding_not_compiled":
            categories = entry.get("secret_binding_issue_categories", [])
            if any(
                category in {
                    "lambda_environment_conflict",
                    "lambda_environment_block_count_invalid",
                    "lambda_environment_block_shape_invalid",
                    "lambda_environment_variables_shape_invalid",
                    "lambda_bound_environment_variable_conflict",
                }
                for category in categories
            ):
                guidance = _SECRET_CONSUMER_ENVIRONMENT_REPAIR_GUIDANCE
            elif any(
                category in {
                    "database_resource_type_mismatch",
                    "lambda_resource_type_mismatch",
                }
                for category in categories
            ):
                guidance = _SECRET_CONSUMER_RESOURCE_TYPE_REPAIR_GUIDANCE
            elif "role_policy_resource_type_mismatch" in categories:
                guidance = _SECRET_CONSUMER_ROLE_POLICY_TYPE_REPAIR_GUIDANCE
            else:
                guidance = _SECRET_CONSUMER_BINDING_NOT_COMPILED_GUIDANCE
        if guidance:
            entry["guidance"] = guidance
        if (
            issue == "reference_type_mismatch"
            and isinstance(cause, ValueError)
            and str(cause) == "reference must match a declared output type"
        ):
            entry.update(_reference_type_mismatch_categories(normalized_output))
        if (
            issue == "unknown_reference_output"
            and isinstance(cause, ValueError)
            and str(cause) == "references must name a declared output"
        ):
            reference_categories = _unknown_reference_output_categories(normalized_output)
            entry.update(reference_categories)
            if (
                reference_categories.get("target_resource_type") == "aws_iam_role"
                and reference_categories.get("consumer_resource_type") == "aws_iam_role_policy"
                and reference_categories.get("reference_field_category") == "iam_role_policy_role"
                and reference_categories.get("reference_value_type_category") == "resource_name"
            ):
                entry["guidance"] = _IAM_ROLE_POLICY_NAME_REFERENCE_PRIORITY
            elif (
                reference_categories.get("target_resource_type") == "aws_security_group"
                and reference_categories.get("consumer_resource_type") == "aws_rds_cluster"
                and reference_categories.get("reference_field_category")
                == "rds_vpc_security_group_ids"
            ):
                entry["guidance"] = _SECURITY_GROUP_RDS_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE
            elif (
                reference_categories.get("target_resource_type") == "aws_apigatewayv2_api"
                and reference_categories.get("consumer_resource_type")
                in _API_GATEWAY_ID_CONSUMERS
                and reference_categories.get("reference_field_category") == "api_id"
            ):
                entry["guidance"] = _API_GATEWAY_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE
            elif (
                reference_categories.get("target_resource_type") == "aws_iam_role"
                and reference_categories.get("consumer_resource_type") == "aws_lambda_function"
                and reference_categories.get("reference_value_type_category") == "aws_arn"
                and reference_categories.get("reference_field_category")
                == "lambda_execution_role"
            ):
                entry["guidance"] = _IAM_ROLE_LAMBDA_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE
            elif (
                reference_categories.get("target_resource_type") == "aws_lambda_function"
                and reference_categories.get("consumer_resource_type")
                == "aws_apigatewayv2_integration"
                and reference_categories.get("reference_field_category")
                == "lambda_integration_uri"
                and reference_categories.get("reference_value_type_category") == "aws_arn"
            ):
                entry["guidance"] = _LAMBDA_API_GATEWAY_V2_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE
            elif "target_resource_category" in reference_categories and (
                "declared_output_type_categories" not in reference_categories
            ):
                entry["guidance"] = _UNKNOWN_REFERENCE_OUTPUT_NO_DECLARATIONS_GUIDANCE
        feedback_field = safe_field
        if (
            safe_code == "value_error"
            and safe_field == "proposal"
            and isinstance(cause, IncompatibleHealthTargetError)
        ):
            feedback_field = "health_assertions[*].target_resource_id"
            assertion_kind = cause.assertion_kind
            resource_type = cause.resource_type
            if assertion_kind in HEALTH_ASSERTION_TARGET_RESOURCE_TYPES:
                entry["assertion_kind"] = assertion_kind
            if re.fullmatch(r"aws_[a-z0-9_]{2,120}", resource_type):
                entry["observed_resource_type"] = resource_type
            pair_guidance = _HEALTH_TARGET_PAIR_GUIDANCE.get(
                (assertion_kind, resource_type)
            )
            if pair_guidance:
                entry["guidance"] = pair_guidance
        if (
            safe_code == "value_error"
            and safe_field in {"proposal", "resources[*]"}
            and isinstance(cause, InvalidSecretReferenceLocationError)
        ):
            feedback_field = "resources[*].arguments"
            entry["issue"] = "invalid_secret_reference_location"
            location = cause.location
            if isinstance(location, str) and location in SECRET_REFERENCE_LOCATION_CATEGORIES:
                entry["guidance"] = _SECRET_REFERENCE_LOCATION_GUIDANCE[location]
                entry["secret_reference_location"] = location
                if (
                    location == "non_lambda_resource"
                    and cause.resource_type == "aws_lambda_event_source_mapping"
                ):
                    entry["guidance"] = (
                        _LAMBDA_EVENT_SOURCE_MAPPING_SECRET_REFERENCE_GUIDANCE
                    )
            else:
                entry["guidance"] = _RESOURCE_CREDENTIAL_GUIDANCE
            if re.fullmatch(r"aws_[a-z0-9_]{2,120}", cause.resource_type):
                entry["observed_resource_type"] = cause.resource_type
        if (
            safe_code == "value_error"
            and safe_field in {"proposal", "resources[*]"}
            and isinstance(cause, InvalidCredentialValueError)
        ):
            feedback_field = "resources[*].arguments"
            entry["issue"] = "credential_value"
            category = cause.category
            if isinstance(category, str) and category in CREDENTIAL_VALUE_CATEGORIES:
                entry["credential_value_category"] = category
                entry["guidance"] = _RESOURCE_CREDENTIAL_CATEGORY_GUIDANCE[category]
                location = _credential_location_category(
                    normalized_output,
                    cause.resource_type,
                    _resource_index_from_error(item.get("loc")),
                )
                if location is not None:
                    entry["credential_location_category"] = location
                    entry["credential_location_guidance"] = _CREDENTIAL_LOCATION_GUIDANCE[
                        location
                    ]
            if re.fullmatch(r"aws_[a-z0-9_]{2,120}", cause.resource_type):
                entry["observed_resource_type"] = cause.resource_type
        entry["field"] = feedback_field
        feedback.append(entry)
    if feedback:
        return _apply_combined_repair_guidance(feedback)
    return [{"code": "invalid", "field": "proposal"}]


def _prioritize_secret_reference_location_feedback(
    feedback: list[dict[str, str]],
) -> list[dict[str, str]]:
    """Put the exact supported secret-location repair before generic argument errors."""
    return sorted(
        feedback,
        key=lambda item: not (
            item.get("issue") == "invalid_secret_reference_location"
            and item.get("secret_reference_location") == "lambda_other_argument"
        ),
    )


def _resource_index_from_error(location: Any) -> int | None:
    if (
        isinstance(location, (tuple, list))
        and len(location) > 1
        and location[0] == "resources"
        and type(location[1]) is int
        and location[1] >= 0
    ):
        return location[1]
    return None


def _credential_location_category(
    output: Any, resource_type: str, resource_index: int | None
) -> str | None:
    """Classify a credential location without returning field names or values."""
    if not isinstance(output, dict) or not isinstance(output.get("resources"), list):
        return None
    resources = output["resources"]
    markers = (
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
        "authorization",
        "proxyauthorization",
        "httpauthorization",
    )

    if resource_index is not None:
        if resource_index >= len(resources):
            return None
        candidates = [resources[resource_index]]
    else:
        candidates = [
            resource
            for resource in resources
            if isinstance(resource, dict) and resource.get("resource_type") == resource_type
        ]
        if len(candidates) != 1:
            return None

    for resource in candidates:
        if not isinstance(resource, dict) or resource.get("resource_type") != resource_type:
            return None
        arguments = resource.get("arguments")
        if not isinstance(arguments, dict):
            continue
        if resource_type == "aws_lambda_function":
            environment = arguments.get("environment")
            if isinstance(environment, list):
                for block in environment:
                    if not isinstance(block, dict):
                        continue
                    variables = block.get("variables")
                    if isinstance(variables, dict) and any(
                        isinstance(name, str)
                        and any(
                            marker in "".join(c for c in name.casefold() if c.isalnum())
                            for marker in markers
                        )
                        and not (
                            isinstance(value, dict)
                            and value.get("kind") == "resource_reference"
                            and value.get("value_type") == "secret_reference"
                        )
                        for name, value in variables.items()
                    ):
                        return "lambda_environment_variable"
                    if isinstance(block.get("name"), str) and "value" in block:
                        name = "".join(
                            c for c in block["name"].casefold() if c.isalnum()
                        )
                        value = block["value"]
                        if any(marker in name for marker in markers) and not (
                            isinstance(value, dict)
                            and value.get("kind") == "resource_reference"
                            and value.get("value_type") == "secret_reference"
                        ):
                            return "lambda_environment_entry"
            return "resource_argument"
        if resource_type in {"aws_db_instance", "aws_rds_cluster"} and any(
            isinstance(name, str)
            and any(
                marker in "".join(c for c in name.casefold() if c.isalnum())
                for marker in ("password", "passwd")
            )
            for name in arguments
        ):
            return "database_password_argument"
        if resource_type == "aws_apigatewayv2_integration":
            return "api_gateway_integration_argument"
        return "resource_argument"
    return None


def _reference_type_mismatch_categories(output: Any) -> dict[str, str]:
    """Return fixed semantic categories for the first safely resolvable mismatch.

    The proposal is inspected only in memory. No IDs, output names, argument
    paths, or model-supplied values are copied into feedback.
    """
    if not isinstance(output, dict) or not isinstance(output.get("resources"), list):
        return {}
    resources = output["resources"]
    by_id: dict[str, dict[str, Any]] = {}
    for resource in resources:
        if not isinstance(resource, dict) or not isinstance(resource.get("resource_id"), str):
            return {}
        resource_id = resource["resource_id"]
        if resource_id in by_id:
            return {}
        by_id[resource_id] = resource

    def references(value: Any):
        pending = [value]
        visited = 0
        while pending and visited < 2048:
            current = pending.pop()
            visited += 1
            if isinstance(current, dict):
                if current.get("kind") == "resource_reference":
                    yield current
                else:
                    pending.extend(reversed(tuple(current.values())))
            elif isinstance(current, list):
                pending.extend(reversed(current))

    for consumer in resources:
        arguments = consumer.get("arguments")
        if not isinstance(arguments, (dict, list)):
            continue
        for reference in references(arguments):
            resource_id = reference.get("resource_id")
            output_name = reference.get("output_name")
            target = by_id.get(resource_id) if isinstance(resource_id, str) else None
            outputs = target.get("outputs") if isinstance(target, dict) else None
            if not isinstance(outputs, list) or not isinstance(output_name, str):
                continue
            matches = [
                item
                for item in outputs
                if isinstance(item, dict) and item.get("name") == output_name
            ]
            if len(matches) != 1:
                continue
            declared_type = matches[0].get("value_type")
            reference_type = reference.get("value_type")
            if declared_type == reference_type:
                continue
            target_type = target.get("resource_type")
            consumer_type = consumer.get("resource_type")
            return {
                "target_resource_category": _REFERENCE_RESOURCE_CATEGORY_BY_TYPE.get(
                    target_type, "other"
                ),
                "consumer_resource_category": _REFERENCE_RESOURCE_CATEGORY_BY_TYPE.get(
                    consumer_type, "other"
                ),
                "output_value_type_category": _REFERENCE_VALUE_TYPE_CATEGORY_BY_TYPE.get(
                    declared_type, "other"
                ),
                "reference_value_type_category": _REFERENCE_VALUE_TYPE_CATEGORY_BY_TYPE.get(
                    reference_type, "other"
                ),
            }
    return {}


def _unknown_reference_output_categories(output: Any) -> dict[str, str]:
    """Return fixed categories for the first reference to an undeclared output."""
    if not isinstance(output, dict) or not isinstance(output.get("resources"), list):
        return {}
    resources = output["resources"]
    by_id: dict[str, dict[str, Any]] = {}
    for resource in resources:
        if not isinstance(resource, dict) or not isinstance(resource.get("resource_id"), str):
            return {}
        resource_id = resource["resource_id"]
        if resource_id in by_id:
            return {}
        by_id[resource_id] = resource

    def references(value: Any, path: tuple[str | int, ...] = ()):
        pending = [(value, path)]
        visited = 0
        while pending and visited < 2048:
            current, current_path = pending.pop()
            visited += 1
            if isinstance(current, dict):
                if current.get("kind") == "resource_reference":
                    yield current, current_path
                else:
                    pending.extend(
                        (child, (*current_path, key))
                        for key, child in reversed(tuple(current.items()))
                    )
            elif isinstance(current, list):
                pending.extend(
                    (child, (*current_path, index))
                    for index, child in reversed(tuple(enumerate(current)))
                )

    for consumer in resources:
        arguments = consumer.get("arguments")
        if not isinstance(arguments, (dict, list)):
            continue
        for reference, reference_path in references(arguments):
            resource_id = reference.get("resource_id")
            output_name = reference.get("output_name")
            target = by_id.get(resource_id) if isinstance(resource_id, str) else None
            # GeneratedResource defaults an omitted outputs field to an empty
            # tuple. Preserve the valid empty-output shape in sanitized repair
            # feedback instead of dropping all useful categories.
            outputs = target.get("outputs", []) if isinstance(target, dict) else None
            if not isinstance(outputs, list) or not isinstance(output_name, str):
                continue
            if any(isinstance(item, dict) and item.get("name") == output_name for item in outputs):
                continue
            output_categories = sorted(
                {
                    _REFERENCE_VALUE_TYPE_CATEGORY_BY_TYPE.get(
                        item.get("value_type"), "other"
                    )
                    for item in outputs
                    if isinstance(item, dict) and isinstance(item.get("name"), str)
                }
            )[:6]
            target_type = target.get("resource_type")
            consumer_type = consumer.get("resource_type")
            categories = {
                "target_resource_category": _REFERENCE_RESOURCE_CATEGORY_BY_TYPE.get(
                    target_type, "other"
                ),
                "consumer_resource_category": _REFERENCE_RESOURCE_CATEGORY_BY_TYPE.get(
                    consumer_type, "other"
                ),
                "reference_value_type_category": _REFERENCE_VALUE_TYPE_CATEGORY_BY_TYPE.get(
                    reference.get("value_type"), "other"
                ),
            }
            if target_type in _REFERENCE_RESOURCE_CATEGORY_BY_TYPE:
                categories["target_resource_type"] = target_type
            if consumer_type in _REFERENCE_RESOURCE_CATEGORY_BY_TYPE:
                categories["consumer_resource_type"] = consumer_type
            if (
                target_type == "aws_security_group"
                and consumer_type == "aws_rds_cluster"
                and reference_path[:1] == ("vpc_security_group_ids",)
            ):
                categories["reference_field_category"] = "rds_vpc_security_group_ids"
            elif isinstance(arguments, dict) and arguments.get("api_id") is reference:
                categories["reference_field_category"] = "api_id"
            elif isinstance(arguments, dict) and arguments.get("rest_api_id") is reference:
                categories["reference_field_category"] = "rest_api_id"
            elif (
                consumer_type == "aws_lambda_function"
                and isinstance(arguments, dict)
                and arguments.get("role") is reference
            ):
                categories["reference_field_category"] = "lambda_execution_role"
            elif (
                target_type == "aws_lambda_function"
                and consumer_type == "aws_apigatewayv2_integration"
                and reference_path == ("integration_uri",)
                and reference.get("value_type") == "aws_arn"
            ):
                categories["reference_field_category"] = "lambda_integration_uri"
            elif (
                target_type == "aws_iam_role"
                and consumer_type == "aws_iam_role_policy"
                and reference_path == ("role",)
                and reference.get("value_type") == "resource_name"
            ):
                categories["reference_field_category"] = "iam_role_policy_role"
                target_arguments = target.get("arguments")
                role_name = (
                    target_arguments.get("name")
                    if isinstance(target_arguments, dict)
                    else None
                )
                categories["iam_role_name_argument_category"] = (
                    "nonempty_string"
                    if isinstance(role_name, str) and role_name
                    else "missing_or_nonstring"
                )
                target_outputs = target.get("outputs", [])
                if not isinstance(target_outputs, list) or any(
                    not isinstance(item, dict) for item in target_outputs
                ):
                    categories["iam_role_name_output_category"] = "malformed"
                else:
                    name_outputs = [item for item in target_outputs if item.get("name") == "name"]
                    if not name_outputs:
                        categories["iam_role_name_output_category"] = "absent"
                    elif (
                        len(name_outputs) == 1
                        and name_outputs[0].get("value_type") == "resource_name"
                        and name_outputs[0].get("sensitive", False) is not True
                    ):
                        categories["iam_role_name_output_category"] = "valid"
                    else:
                        categories["iam_role_name_output_category"] = "invalid_or_ambiguous"
            else:
                categories["reference_field_category"] = "other"
            if output_categories:
                categories["declared_output_type_categories"] = ",".join(output_categories)
            return categories
    return {}


_RESOURCE_ARGUMENT_FEEDBACK = {
    "generated arguments contain a forbidden field": (
        "forbidden_argument_key",
        _RESOURCE_ARGUMENT_GUIDANCE,
    ),
    "model-authored Terraform expressions are forbidden": (
        "terraform_expression",
        _RESOURCE_EXPRESSION_GUIDANCE,
    ),
    "credential and secret fields must use a typed secret_reference": (
        "credential_value",
        _RESOURCE_CREDENTIAL_GUIDANCE,
    ),
    "generated arguments cannot set reserved DavDeploy ownership tags": (
        "reserved_ownership_tag",
        _RESOURCE_RESERVED_TAG_GUIDANCE,
    ),
}
_RESOURCE_OUTPUT_FEEDBACK = {
    "generated output names must be unique": (
        "duplicate_output_name",
        _RESOURCE_OUTPUT_GUIDANCE,
    ),
    "secret_reference outputs must identify an RDS-managed master secret ARN": (
        "unsupported_secret_output",
        _RESOURCE_OUTPUT_GUIDANCE,
    ),
}


def _resource_feedback(code: str, field: str, cause: Any = None) -> tuple[str, str] | None:
    if code != "value_error" or field != "resources[*]" or not isinstance(cause, ValueError):
        return None
    if isinstance(cause, InvalidCredentialValueError):
        guidance = _RESOURCE_CREDENTIAL_CATEGORY_GUIDANCE.get(cause.category)
        if guidance:
            return "credential_value", guidance
    return _RESOURCE_ARGUMENT_FEEDBACK.get(str(cause)) or _RESOURCE_OUTPUT_FEEDBACK.get(
        str(cause)
    )


def _validation_issue(code: str, field: str, cause: Any = None) -> str | None:
    if field == "resources":
        if code in {"too_long", "too_short"}:
            return "resource_count"
        if code in {"invalid", "list_type", "tuple_type"}:
            return "resource_list_shape"
    result = _resource_feedback(code, field, cause)
    if result:
        return result[0]
    graph_feedback = _graph_feedback(code, field, cause)
    return graph_feedback[0] if graph_feedback else None


def _graph_feedback(code: str, field: str, cause: Any = None) -> tuple[str, str] | None:
    if code != "value_error" or field != "proposal" or not isinstance(cause, ValueError):
        return None
    return _GRAPH_VALIDATION_FEEDBACK.get(str(cause))


def _validation_guidance(code: str, field: str, cause: Any = None) -> str | None:
    if code == "invalid":
        return _unknown_validation_guidance(field)
    if code == "extra_forbidden" and field == "health_assertions[*].operation":
        return _HEALTH_ASSERTION_OPERATION_GUIDANCE
    if code == "extra_forbidden" and field == "proposal":
        return _TOP_LEVEL_PROPOSAL_WRAPPER_GUIDANCE
    if field == "resources":
        if code == "too_short":
            return _EMPTY_RESOURCE_LIST_GUIDANCE
        return _RESOURCE_LIST_GUIDANCE
    if field == "resources[*]" and code in _RESOURCE_OBJECT_SHAPE_GUIDANCE:
        return _RESOURCE_OBJECT_SHAPE_GUIDANCE[code]
    if code == "missing" and field.startswith("resources[*]."):
        return _RESOURCE_REQUIRED_FIELD_GUIDANCE.get(field.removeprefix("resources[*]."))
    if code == "string_pattern_mismatch" and field == "resources[*].name":
        return _RESOURCE_NAME_GUIDANCE
    if code == "string_pattern_mismatch" and field == "resources[*].resource_type":
        return _RESOURCE_TYPE_GUIDANCE
    if (
        field == "health_assertions[*].payload_size_bytes"
        and code in {"extra_forbidden", "greater_than_equal", "less_than_equal"}
    ):
        return _HEALTH_PAYLOAD_SIZE_GUIDANCE
    identifier_fields = {
        "resources[*].resource_id",
        "health_assertions[*].target_resource_id",
        "health_assertions[*].source_resource_id",
        "cost_assumptions[*].resource_id",
    }
    if code == "string_pattern_mismatch" and field in identifier_fields:
        return _ID_PATTERN_GUIDANCE
    resource_feedback = _resource_feedback(code, field, cause)
    if resource_feedback:
        return resource_feedback[1]
    if code == "value_error" and field == "resources[*]":
        return _RESOURCE_OBJECT_VALUE_ERROR_GUIDANCE
    graph_feedback = _graph_feedback(code, field, cause)
    if graph_feedback:
        return graph_feedback[1]
    if code == "value_error" and field == "proposal" and isinstance(cause, ValueError):
        return _RESOURCE_GRAPH_GUIDANCE
    return None


def _unknown_validation_guidance(field: str) -> str:
    """Choose fixed guidance using only a canonical contract field path."""

    if field == "resources":
        return _RESOURCE_LIST_GUIDANCE
    if field == "resources[*].name":
        return _RESOURCE_NAME_GUIDANCE
    if field in {
        "resources[*].resource_id",
        "health_assertions[*].target_resource_id",
        "health_assertions[*].source_resource_id",
        "cost_assumptions[*].resource_id",
    }:
        return _ID_PATTERN_GUIDANCE
    if field == "health_assertions[*].payload_size_bytes":
        return _HEALTH_PAYLOAD_SIZE_GUIDANCE
    if field == "resources[*].arguments" or field.startswith("resources[*].arguments."):
        return _UNKNOWN_ARGUMENTS_FIELD_GUIDANCE
    if field == "resources[*].outputs" or field.startswith("resources[*].outputs["):
        return _UNKNOWN_OUTPUT_FIELD_GUIDANCE
    if field.startswith("resources[*]."):
        return _UNKNOWN_RESOURCE_FIELD_GUIDANCE
    if field.startswith("health_assertions[*]."):
        return _UNKNOWN_HEALTH_FIELD_GUIDANCE
    if field.startswith("cost_assumptions[*]."):
        return _UNKNOWN_COST_FIELD_GUIDANCE
    if field.startswith("requirements."):
        return _UNKNOWN_REQUIREMENTS_FIELD_GUIDANCE
    if field == "proposal":
        return _GENERIC_VALIDATION_GUIDANCE
    return _UNKNOWN_CONTRACT_FIELD_GUIDANCE


def _canonical_field_path(location: Any) -> str:
    if not isinstance(location, (tuple, list)):
        return "proposal"
    parts: list[str] = []
    for part in location:
        if isinstance(part, int):
            if not parts or parts[-1] not in _LIST_FIELDS:
                break
            parts.append("[*]")
            continue
        if (
            isinstance(part, str)
            and part in _HEALTH_ASSERTION_DISCRIMINATORS
            and len(parts) >= 2
            and parts[-2:] == ["health_assertions", "[*]"]
        ):
            continue
        if not isinstance(part, str) or part not in _ALLOWED_PROPOSAL_FIELDS:
            break
        parts.append(part)
    if not parts:
        return "proposal"
    result = ".".join(parts)
    return result.replace(".[*]", "[*]")


def _is_canonical_feedback_path(field: str) -> bool:
    """Accept only field paths produced by the schema allowlist canonicalizer."""

    if not isinstance(field, str) or not _SAFE_FEEDBACK_FIELD.fullmatch(field):
        return False
    tokens = re.findall(r"\[\*\]|[A-Za-z_][A-Za-z0-9_]*", field)
    if not tokens:
        return False
    location = tuple(0 if token == "[*]" else token for token in tokens)
    return _canonical_field_path(location) == field


def _trusted_context_feedback(
    proposal: GeneratedDeploymentProposal, context: dict[str, str], digest: str
) -> list[dict[str, str]]:
    mismatches = []
    if proposal.source_revision != context["source_revision"]:
        mismatches.append({"code": "trusted_context_mismatch", "field": "source_revision"})
    if proposal.context_digest != digest:
        mismatches.append({"code": "trusted_context_mismatch", "field": "context_digest"})
    if proposal.requirements.region != context["region"]:
        mismatches.append(
            {"code": "trusted_context_mismatch", "field": "requirements.region"}
        )
    return mismatches[:_MAX_VALIDATION_FEEDBACK]


def _aggregate_model_responses(responses: list[ModelResponse]) -> ModelResponse:
    final = responses[-1]
    usage, evidence = _aggregate_usage_and_evidence(
        responses, semantic_retry_count=len(responses) - 1
    )
    return final.model_copy(update={"usage": usage, "evidence": evidence})


def _aggregate_usage_and_evidence(
    responses: list[ModelResponse],
    *,
    additional_usage: ModelUsage | None = None,
    additional_evidence: tuple[EvidenceRef, ...] = (),
    semantic_retry_count: int | None = None,
) -> tuple[ModelUsage, tuple[Any, ...]]:
    usages = [response.usage or ModelUsage() for response in responses]
    if additional_usage is not None:
        usages.append(additional_usage)
    costs = [usage.estimated_cost_usd for usage in usages]
    latencies = [usage.latency_ms for usage in usages]
    total_cost = (
        round(sum(cost for cost in costs if cost is not None), 8)
        if all(cost is not None for cost in costs)
        else None
    )
    total_latency = (
        sum(value for value in latencies if value is not None)
        if all(value is not None for value in latencies)
        else None
    )
    aggregate = ModelUsage(
        input_tokens=sum(usage.input_tokens for usage in usages),
        output_tokens=sum(usage.output_tokens for usage in usages),
        estimated_cost_usd=total_cost,
        latency_ms=total_latency,
        retry_count=sum(usage.retry_count for usage in usages)
        + (
            len(responses) - 1
            if semantic_retry_count is None
            else semantic_retry_count
        ),
        measured_at=max(usage.measured_at for usage in usages),
    )
    evidence = tuple(item for response in responses for item in response.evidence)
    evidence += additional_evidence
    return aggregate, evidence


def _generation_failure(
    message: str,
    responses: list[ModelResponse],
    *,
    additional_usage: ModelUsage | None = None,
    additional_evidence: tuple[EvidenceRef, ...] = (),
    semantic_retry_count: int | None = None,
    attempt_count: int | None = None,
    failure_code: str = "proposal_invalid",
    validation_feedback: list[dict[str, str]] | None = None,
    outcome_uncertain: bool = False,
    provider_error_category: str | None = None,
    structured_response_category: str | None = None,
) -> NovaTerraformGenerationFailed:
    usage, evidence = _aggregate_usage_and_evidence(
        responses,
        additional_usage=additional_usage,
        additional_evidence=additional_evidence,
        semantic_retry_count=semantic_retry_count,
    )
    if not responses and additional_usage is None:
        usage = ModelUsage(estimated_cost_usd=None)
    return NovaTerraformGenerationFailed(
        message,
        attempt_count=(len(responses) if attempt_count is None else attempt_count),
        usage=usage,
        evidence=evidence,
        failure_code=failure_code,
        validation_feedback=tuple(validation_feedback or ()),
        outcome_uncertain=outcome_uncertain,
        provider_error_category=provider_error_category,
        structured_response_category=structured_response_category,
    )
