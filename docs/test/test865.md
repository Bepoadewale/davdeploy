# test865 — fix(nova): wait until EC2 authorizes a launch from the new template

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `176cd1a810e42a7bbd574ed82161017b91972aca` (merge of `fix/vm-launch-template-settle` into `main`)

AWS account: `654654474502`

AWS region: `us-east-1`

This report was written after the merge from PR #865's verification report; the PR is the primary record.

## Resources created

- CloudTrail: `ec2:RunInstances on resource: arn:aws:ec2:us-east-1:654654474502:launch-template/lt-03e22f93fb15629d8 with an explicit deny in an identity-based policy: ...davdeployNovaApplyVms-...`. The template was created at 15:56:08 and the launch came at 15:56:14.

## Commands executed

- `.venv/bin/python -m pytest -q`: 3164 passed. `make lint` is clean.
- Replay: `PLAN OK`. The push `depends_on` holds the repository and `aws_launch_template.vm_template`; its command ends with `${aws_launch_template.vm_template.id}`.

## Observed result

- CloudTrail: `ec2:RunInstances on resource: arn:aws:ec2:us-east-1:654654474502:launch-template/lt-03e22f93fb15629d8 with an explicit deny in an identity-based policy: ...davdeployNovaApplyVms-...`. The template was created at 15:56:08 and the launch came at 15:56:14.

## Teardown

- A temporary probe role with the same deny confirmed the condition authorizes once the tags settle (both `aws:` and `ec2:ResourceTag`). The probe role is deleted.

## Final boundary

- The hosted re-apply follows this deploy.
