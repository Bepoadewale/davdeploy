# ticket862: Price the virtual machine profile as its blueprint

PR: #862
Branch: fix/vm-planner-estimate

## Problem / goal

A hosted request for "a virtual machine (EC2)" with a $300 budget got
`no viable architecture`. The planner's placeholder estimate for
`aws-ec2-managed` ($140–360, sized for an ALB fleet), plus the $50 monitoring
allowance, exceeded the budget. The blueprint itself (#861) prices at
$12.68–$24.11 a month for t3.micro.

## Current repo state

The estimate was a fixture from before the blueprint existed.

## Research / references used

- Hosted intent for project `fitness-backend-vm`: the 409 lists "estimated
  upper cost ... exceeds the hard monthly budget".
- The local replay's pricing for the blueprint: `COMPLETE 1268 2411` (minor
  units).

## Work planned for the PR

- `aws-ec2-managed` estimate becomes $15–120 a month (t3.micro–t3.medium with
  gp3, CloudFront and logs), and its services are listed as EC2 and CloudFront.

## Acceptance criteria

- A request that asks for a virtual machine selects it at $1000, $300 and $200
  budgets.

## Acceptance status

Met locally.

## Tests / validation performed

- `pytest` (3157 passed); planner test parametrized by budget.
- `make lint`.

## Evidence files produced

None.

## Boundaries

- The estimate only gates planning; approval still uses live pricing.

## Follow-up work

- Hosted VM deploy.
