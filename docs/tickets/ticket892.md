# ticket892: retain the previous customer connect template

PR: #892
Branch: fix/retain-connect-template

## Problem / goal
#891 changed `customer-connect.yaml`, so its content-hash key changed. Publishing the new templates failed because the template host plan wanted to delete the previous connect object, which existing customer stacks and setup links still reference. `prevent_destroy` stopped it.

## Current repo state
`retained_template_keys` keeps earlier discovery and apply-role keys, but its validation accepted no connect or spend-role keys.

## Research / references used
- `connection-template-host/main.tf`: `published_keys` is the set union of the retained and current keys.
- Earlier retained-key changes, for example #877.

## Work planned for the PR
- Retain `customer-connect-b835605a…`, the template before #891.
- Let the validation accept connect and spend-role keys.

## Acceptance criteria
The template host plan adds the new connect and spend-role objects and destroys nothing.

## Acceptance status
Met: a plan from this branch showed "Plan: 2 to add, 0 to change, 0 to destroy".

## Tests / validation performed
- `scripts/customer-aws-template-host.sh plan`: 2 to add, 0 to destroy.
- `terraform fmt -check`: passed.
- `tests/test_customer_aws_connection_contract.py`: 11 passed.

## Evidence files produced
None.

## Boundaries
Template hosting only. No customer stack or control plane change.

## Follow-up work
Publish the templates, set `AWS_SPEND_TEMPLATE_URL` and `AWS_CONNECT_TEMPLATE_URL`, and deploy #891.
