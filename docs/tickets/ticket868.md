# ticket868: A VM launch is authorized by its template's own tags

PR: #868
Branch: fix/vm-runinstances-template-deny

## Problem / goal

The hosted VM re-apply was denied at RunInstances again, on the launch
template, by the VM ceiling. This time the template was 30 minutes old, so
#865's diagnosis (tags not yet visible) was wrong. The ceiling denied
`CreateLaunchTemplate` and `RunInstances` on templates, instances, volumes
and interfaces whenever `aws:RequestTag/DavDeployProject` was absent. EC2
gives a launch request tags only for what it creates, never for its template,
so every launch was refused.

## Current repo state

Preflight probed the template with request and resource tags together, which
AWS never sends for a launch. The bug passed preflight.

## Research / references used

- CloudTrail RunInstances 16:29:18 for apply c0f53403: explicit deny from
  `davdeployNovaApplyVms-...` on `launch-template/lt-03e22f93fb15629d8`,
  created at 15:56:08.
- IAM simulator with the corrected probes: the live ceiling denies
  `RunInstances` on the template, and the new ceiling and the session allow
  every probe.

## Work planned for the PR

- The request-tag deny is split: `CreateLaunchTemplate` on templates, and
  `RunInstances` only on the instance, volume and interface it creates. The
  template, subnet and security group stay bound by their own resource tags.
- Preflight probes a launch's template, subnet and security group with
  resource tags only.
- Role profile v27, scope v20. The live key 6a4ec46e is retained.
- #865's wait for launch authorization stays: it costs one dry run when the
  launch is authorized. It is not what fixes this.

## Acceptance criteria

- The ceiling and the session authorize a launch from the tenant's tagged
  template, and preflight would have caught the old deny.

## Acceptance status

Met locally (simulator: old ceiling 1 denial, new ceiling 0).

## Tests / validation performed

- `pytest` (3180 passed), with a regression test for the deny's scope and the
  probe context.
- `make lint`.

## Evidence files produced

The re-rendered `infrastructure/cloudformation/customer-nova-apply-role.yaml`.

## Boundaries

- Launches still need the stack's instance profile, no key pair, and the
  tagged template, subnet and group.

## Follow-up work

- Publish the template and re-apply the VM.
