"""Move a three-stack connection (``byoc_role_contract``) into one connect stack.

Older connections hold their discovery, plan and deploy roles in three stacks. A new
connection holds the same roles in ``davdeploy-Connect-<connection>``, which nests the
same templates. CloudFormation resource import nests the three existing stacks under a
new parent without replacing a role, so the roles, their ARNs and the ExternalId stay
as they are, and nothing deployed is touched.

Import requires each stack's template, parameters and tags to match what the parent
declares, so the script first brings each stack to the current template with the
connect template's parameters and no stack tags. Then it imports the three stacks, and
updates the parent to the connect template itself.
"""

from __future__ import annotations

import shlex

STACK_PARAMETERS = (
    "davdeployDiscoveryBrokerRoleArn", "davdeployApplyBrokerRoleArn", "ExternalId", "ConnectionId",
    "ConnectionTemplateUrl", "ApplyTemplateUrl",
)


def _nested(name: str, template: str, parameters: list[tuple[str, str]]) -> str:
    lines = [f"  {name}:", "    Type: AWS::CloudFormation::Stack", "    DeletionPolicy: Retain",
             "    UpdateReplacePolicy: Retain", "    Properties:", f"      TemplateURL: !Ref {template}",
             "      Parameters:"]
    lines += [f"        {key}: {value}" for key, value in parameters]
    return "\n".join(lines)


def import_template() -> str:
    """``customer-connect.yaml``'s parameters and resources, each kept on removal, without outputs."""
    discovery = [("davdeployDiscoveryBrokerRoleArn", "!Ref davdeployDiscoveryBrokerRoleArn"),
                 ("davdeployExecutionBrokerRoleArn", "unused"), ("AccessMode", "{mode}"),
                 ("ExternalId", "!Ref ExternalId"), ("ConnectionId", "!Ref ConnectionId")]
    resources = [
        _nested("Discovery", "ConnectionTemplateUrl",
                [(key, value.format(mode="discovery")) for key, value in discovery]),
        _nested("Plan", "ConnectionTemplateUrl", [(key, value.format(mode="plan-only")) for key, value in discovery]),
        _nested("Apply", "ApplyTemplateUrl", [("davdeployApplyBrokerRoleArn", "!Ref davdeployApplyBrokerRoleArn"),
                                              ("ExternalId", "!Ref ExternalId"),
                                              ("ConnectionId", "!Ref ConnectionId")]),
    ]
    parameters = "\n".join(
        [f"  {name}:\n    Type: String" + ("\n    NoEcho: true" if name == "ExternalId" else "")
         for name in STACK_PARAMETERS])
    return ('AWSTemplateFormatVersion: "2010-09-09"\n'
            "Description: davdeploy AWS connection in one stack (import of an earlier connection's three stacks).\n"
            f"Parameters:\n{parameters}\nResources:\n" + "\n".join(resources) + "\n")


_SCRIPT = r"""#!/usr/bin/env bash
# DavDeploy: move connection {connection_id} into one stack, {parent}.
# Run it in AWS CloudShell in account {account_id}, in any region. It replaces no role and changes no
# deployed resource; the roles keep their ARNs and ExternalId. This file holds the
# connection's ExternalId: delete it after running.
set -euo pipefail
CONNECTION_ID={connection_id}
PARENT={parent}
EXTERNAL_ID={external_id}
BROKER={broker}
DISCOVERY_URL={discovery_url}
APPLY_URL={apply_url}
CONNECT_URL={connect_url}
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
cat > "$work/import.yaml" <<'TEMPLATE'
{template}TEMPLATE

[ "$(aws sts get-caller-identity --query Account --output text)" = {account_id} ] || {{
  echo "Run this in AWS account {account_id}"; exit 1; }}
# The stacks are in the region where the setup links were opened.
for region in $(aws ec2 describe-regions --query 'Regions[].RegionName' --output text); do
  if aws cloudformation describe-stack-resources --region "$region" \
      --physical-resource-id "davdeployNovaApply-$CONNECTION_ID" >/dev/null 2>&1; then
    export AWS_REGION=$region AWS_DEFAULT_REGION=$region; break; fi
done
[ -n "${{AWS_REGION:-}}" ] || {{ echo "No DavDeploy stack for $CONNECTION_ID in this account"; exit 1; }}
echo "the connection's stacks are in $AWS_REGION"
stack_of() {{ aws cloudformation describe-stack-resources --physical-resource-id "$1-$CONNECTION_ID" \
  --query 'StackResources[0].StackId' --output text; }}
discovery=$(stack_of davdeployDiscovery); plan=$(stack_of davdeployPlan); apply=$(stack_of davdeployNovaApply)

# 1. Each stack on the current template, with the parameters the parent passes and no stack tags.
normalize() {{ # <stack> <template url> <parameter>...
  local stack=$1 url=$2; shift 2
  aws cloudformation update-stack --stack-name "$stack" --template-url "$url" --tags '[]' \
    --capabilities CAPABILITY_NAMED_IAM --parameters "$@" "ParameterKey=ExternalId,UsePreviousValue=true" \
    >/dev/null 2>"$work/err" || grep -q "No updates are to be performed" "$work/err" || {{ cat "$work/err"; exit 1; }}
  aws cloudformation wait stack-update-complete --stack-name "$stack"
}}
role_params() {{ echo "ParameterKey=davdeployDiscoveryBrokerRoleArn,ParameterValue=$BROKER" \
  "ParameterKey=davdeployExecutionBrokerRoleArn,ParameterValue=unused" "ParameterKey=AccessMode,ParameterValue=$1" \
  "ParameterKey=ConnectionId,ParameterValue=$CONNECTION_ID"; }}
normalize "$discovery" "$DISCOVERY_URL" $(role_params discovery)
normalize "$plan" "$DISCOVERY_URL" $(role_params plan-only)
normalize "$apply" "$APPLY_URL" "ParameterKey=davdeployApplyBrokerRoleArn,ParameterValue=$BROKER" \
  "ParameterKey=ConnectionId,ParameterValue=$CONNECTION_ID"
echo "1/3 the three stacks are on DavDeploy's current templates"

# 2. Nest the three stacks under the parent.
resources=$(printf '[{{"ResourceType":"AWS::CloudFormation::Stack","LogicalResourceId":"Discovery","ResourceIdentifier":{{"StackId":"%s"}}}},{{"ResourceType":"AWS::CloudFormation::Stack","LogicalResourceId":"Plan","ResourceIdentifier":{{"StackId":"%s"}}}},{{"ResourceType":"AWS::CloudFormation::Stack","LogicalResourceId":"Apply","ResourceIdentifier":{{"StackId":"%s"}}}}]' "$discovery" "$plan" "$apply")
aws cloudformation create-change-set --stack-name "$PARENT" --change-set-name davdeploy-one-stack \
  --change-set-type IMPORT --template-body "file://$work/import.yaml" --resources-to-import "$resources" \
  --capabilities CAPABILITY_NAMED_IAM --parameters \
  "ParameterKey=davdeployDiscoveryBrokerRoleArn,ParameterValue=$BROKER" \
  "ParameterKey=davdeployApplyBrokerRoleArn,ParameterValue=$BROKER" \
  "ParameterKey=ExternalId,ParameterValue=$EXTERNAL_ID" "ParameterKey=ConnectionId,ParameterValue=$CONNECTION_ID" \
  "ParameterKey=ConnectionTemplateUrl,ParameterValue=$DISCOVERY_URL" "ParameterKey=ApplyTemplateUrl,ParameterValue=$APPLY_URL" \
  >/dev/null
aws cloudformation wait change-set-create-complete --stack-name "$PARENT" --change-set-name davdeploy-one-stack
aws cloudformation execute-change-set --stack-name "$PARENT" --change-set-name davdeploy-one-stack
aws cloudformation wait stack-import-complete --stack-name "$PARENT"
echo "2/3 $PARENT holds the three stacks"

# 3. The parent on DavDeploy's connect template, every value kept.
keep=(); for key in {keys}; do keep+=("ParameterKey=$key,UsePreviousValue=true"); done
aws cloudformation update-stack --stack-name "$PARENT" --template-url "$CONNECT_URL" --parameters "${{keep[@]}}" \
  --capabilities CAPABILITY_NAMED_IAM CAPABILITY_AUTO_EXPAND >/dev/null
aws cloudformation wait stack-update-complete --stack-name "$PARENT"
echo "3/3 done: return to DavDeploy and choose 'I ran it'"
"""


def migration_script(*, connection_id: str, account_id: str, external_id: str, broker_role_arn: str,
                     discovery_template_url: str, apply_template_url: str, connect_template_url: str) -> str:
    """The CloudShell script that moves the connection into ``davdeploy-Connect-<connection>``."""
    values = {
        "connection_id": connection_id, "account_id": account_id, "external_id": external_id,
        "broker": broker_role_arn, "discovery_url": discovery_template_url, "apply_url": apply_template_url,
        "connect_url": connect_template_url, "parent": f"davdeploy-Connect-{connection_id}",
    }
    quoted = {key: shlex.quote(value) for key, value in values.items()}
    return _SCRIPT.format(**quoted, template=import_template(), keys=" ".join(STACK_PARAMETERS))
