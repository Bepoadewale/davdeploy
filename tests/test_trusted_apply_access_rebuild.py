"""The control plane keeps a reported apply scope only if it recomputes to the same policy."""

import copy

from davdeploy.generated_plan_ownership import PlanOwnershipScope
from davdeploy.nova_apply_access import BlueprintApplyScope, blueprint_apply_access_policy
from davdeploy.nova_blueprints import blueprint_name_suffix
from davdeploy.service import _trusted_apply_access_fields

ACCOUNT, REGION = "123456789012", "us-east-1"
SCOPE = PlanOwnershipScope(
    organization_id="org-1", workspace_id="ws-1", project_id="project-1",
    plan_id="plan-1", revision_id="revision-1", environment_id="env-1",
)


def reported():
    policy = blueprint_apply_access_policy(
        account_id=ACCOUNT, region=REGION,
        scope=BlueprintApplyScope(
            name_suffix=blueprint_name_suffix(ACCOUNT, REGION, "org-1", "project-1", "env-1"),
            project_tag=SCOPE.tags()["DavDeployProject"],
        ),
    )
    return {"status": "READY", "version": policy.version, "session_policy_sha256": policy.sha256,
            "session_policy": policy.document}


def test_matching_scope_is_rebuilt_as_ready():
    fields = _trusted_apply_access_fields(reported(), account_id=ACCOUNT, region=REGION, ownership_scope=SCOPE)
    assert fields["apply_access_policy_document"] == reported()["session_policy"]


def test_tampered_foreign_or_unavailable_scopes_rebuild_as_unavailable():
    tampered = copy.deepcopy(reported())
    tampered["session_policy"]["Statement"][0]["Resource"] = "arn:aws:s3:::someone-else"
    other_tenant = PlanOwnershipScope(
        organization_id="org-2", workspace_id="ws-1", project_id="project-1",
        plan_id="plan-1", revision_id="revision-1", environment_id="env-1",
    )
    assert _trusted_apply_access_fields(tampered, account_id=ACCOUNT, region=REGION, ownership_scope=SCOPE) == {}
    assert _trusted_apply_access_fields(reported(), account_id=ACCOUNT, region=REGION, ownership_scope=other_tenant) == {}
    assert _trusted_apply_access_fields({"status": "UNAVAILABLE"}, account_id=ACCOUNT, region=REGION,
                                        ownership_scope=SCOPE) == {}


def test_a_static_site_scope_is_rebuilt_only_when_the_proposal_publishes_a_site():
    scope = BlueprintApplyScope(
        name_suffix=blueprint_name_suffix(ACCOUNT, REGION, "org-1", "project-1", "env-1"),
        project_tag=SCOPE.tags()["DavDeployProject"], static_site=True,
    )
    policy = blueprint_apply_access_policy(account_id=ACCOUNT, region=REGION, scope=scope)
    site = {"status": "READY", "version": policy.version, "session_policy_sha256": policy.sha256,
            "session_policy": policy.document}

    fields = _trusted_apply_access_fields(site, account_id=ACCOUNT, region=REGION, ownership_scope=SCOPE,
                                          static_site=True)
    assert fields["apply_access_policy_document"] == policy.document
    assert _trusted_apply_access_fields(site, account_id=ACCOUNT, region=REGION, ownership_scope=SCOPE) == {}
