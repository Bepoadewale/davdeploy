"""Amazon Bedrock model access for a serverless API, chosen by the customer.

The customer names one model from this catalogue under "Change requirements".
The plan grants the API's function permission to invoke exactly that model,
through its US cross-region inference profile, and tells the code which model
through ``BEDROCK_MODEL_ID``. The catalogue holds Amazon Nova models, which
Amazon Bedrock serves in every commercial account without an access request,
so a customer never needs a DavDeploy operator or a model-access form.

A cross-region inference profile sends each request to one of its destination
regions, and IAM authorizes the profile plus the foundation model in the region
that serves it, so the grant names the profile and each destination's model.
"""

from __future__ import annotations

from typing import Any

# Inference profile id -> foundation model id. Destinations as AWS lists them
# for each US system-defined profile (bedrock list-inference-profiles).
MODEL_CATALOGUE: dict[str, str] = {
    "us.amazon.nova-micro-v1:0": "amazon.nova-micro-v1:0",
    "us.amazon.nova-lite-v1:0": "amazon.nova-lite-v1:0",
    "us.amazon.nova-2-lite-v1:0": "amazon.nova-2-lite-v1:0",
    "us.amazon.nova-pro-v1:0": "amazon.nova-pro-v1:0",
}
US_PROFILE_REGIONS = ("us-east-1", "us-east-2", "us-west-2")
MODEL_INVOKE_ACTIONS = ("bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream")
MODEL_ID_VARIABLE = "BEDROCK_MODEL_ID"


class ModelAccessError(ValueError):
    """The model cannot be granted to a DavDeploy serverless API."""


def normalize_model_id(value: object) -> str:
    """One catalogued inference profile id, or fail with the choices."""
    model = value.strip() if isinstance(value, str) else ""
    if model not in MODEL_CATALOGUE:
        raise ModelAccessError(
            "model_access must be one of: " + ", ".join(sorted(MODEL_CATALOGUE))
        )
    return model


def model_access_of(revision_content: object) -> str | None:
    """The approved revision's model, or None; an invalid one fails."""
    target = revision_content.get("target") if isinstance(revision_content, dict) else None
    value = target.get("model_access") if isinstance(target, dict) else None
    return None if value in (None, "") else normalize_model_id(value)


def model_resources(account_id: str, region: str, model: str) -> list[str]:
    """The inference profile in the API's region, and its model in every destination."""
    if region not in US_PROFILE_REGIONS:
        raise ModelAccessError("model access is offered in us-east-1, us-east-2 and us-west-2")
    foundation = MODEL_CATALOGUE[normalize_model_id(model)]
    return [
        f"arn:aws:bedrock:{region}:{account_id}:inference-profile/{model}",
        *(f"arn:aws:bedrock:{destination}::foundation-model/{foundation}" for destination in US_PROFILE_REGIONS),
    ]


def model_access_statement(account_id: str, region: str, model: str) -> dict[str, Any]:
    return {"Effect": "Allow", "Action": list(MODEL_INVOKE_ACTIONS),
            "Resource": model_resources(account_id, region, model)}

