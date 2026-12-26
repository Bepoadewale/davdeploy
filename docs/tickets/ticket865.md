# ticket865: Wait until EC2 authorizes a launch from the new template

PR: #865
Branch: fix/vm-launch-template-settle

## Problem / goal

The first hosted VM apply created everything but the instance. The
RunInstances call failed with `UnauthorizedOperation`, an explicit deny from
`davdeployNovaApplyVms-<connection>` on the launch template: the ceiling
requires a launch template to carry `DavDeployProject`. The template did carry
the tag, but it had been created at 15:56:08 and the launch came at 15:56:14,
before its tags were visible to authorization.

## Current repo state

The image push ran in parallel with the template's creation, and the instance
waited only for the push.

## Research / references used

- CloudTrail `RunInstances` for apply 44c8d94f: "explicit deny in an
  identity-based policy: ...davdeployNovaApplyVms-...", on
  `launch-template/lt-03e22f93fb15629d8`.
- A temporary probe role with the same deny: dry-run launches from the
  template were authorized under both `aws:ResourceTag` and `ec2:ResourceTag`
  once the tags had settled. The condition is right; the timing was not. The
  probe role is deleted.

## Work planned for the PR

- The runner's own image-push step for a VM depends on the launch template.
  After pushing, it dry-runs a launch from the template until EC2 authorizes
  it, for at most 180 s (5 s apart). Any other answer goes on to the real
  launch, which reports it.
- The template ID is the only extra argument, strictly matched. Policy still
  compares the push block to the runner's own.

## Acceptance criteria

- A VM apply launches its instance only once its template's tags authorize
  the launch.

## Acceptance status

Met locally (replay plan: the push depends on the template, the instance on
the push).

## Tests / validation performed

- `pytest` (3164 passed). New tests cover the push block and the wait
  (authorized, immediate, other error, deadline, invalid ID).
- `make lint`.

## Evidence files produced

None.

## Boundaries

- The tag requirement on launch templates stays.

## Follow-up work

- Hosted VM re-apply.
