# ticket1020: run customer builds in the customer's own AWS account

PR: #1020
Branch: customer-account-builds

## Problem / goal
A customer's Dockerfile or npm scripts still run in DavDeploy's account (654654474502), in the `davdeploy-nova-container-image-build` and `davdeploy-nova-static-site-build` CodeBuild projects, with internet access. AGENTS.md says customer workloads stay in the customer's cloud. The goal is to run them in the customer's account through the connection they already have.

## Current repo state
- The two builders are control-plane Terraform resources. Their roles can only write logs, and davdeploy-api starts and reads them from DavDeploy's account.
- Completion comes through an EventBridge rule on DavDeploy's bus.
- Every customer permission lives in one connection stack (ADR-016), which is verified byte for byte against the role profile (`v39`).

## Research / references used
- docs/architecture/customer-aws-connection.md, which covers sessions, the profile and the inline ceiling.
- CodeBuild `ConcurrentBuildLimit`, `TimeoutInMinutes` and `QueuedTimeoutInMinutes`.
- STS session policies, limited to 2,048 bytes.
- Cross-account AssumeRole, where the broker's identity policy must allow the session name (#888).

## Work planned for the PR
- **Connection stack** (`render_customer_nova_apply_role.py`, profile `v40`):
  - `davdeploy-image-build-<conn>` (privileged, for Docker) and `davdeploy-site-build-<conn>`, with the same buildspecs, 20-minute build and 15-minute queue timeouts, and at most 2 concurrent builds;
  - their log groups (14 days);
  - `davdeployBuilder-<conn>`, allowed only to write logs;
  - the `davdeployNovaApplyBuilds-<conn>` managed policy on the deploy role: StartBuild, BatchGetBuilds, BatchGetProjects and StopBuild on the two projects, FilterLogEvents on their logs, and a read of itself. It is listed in the inspection policy and checked by the profile;
  - `codebuild:*` on the inline ceiling. The inline policy is 10,106 of 10,240 bytes with a real connection ID.
- **Control plane:**
  - `customer_builds.py`: the `davdeploy-build-*` session, with a session policy limited to the two builders; builder lookup across regions; and delayed poll messages;
  - `CodeBuildCloudExecutionAdapter` starts container and site packaging there;
  - reconcile and failure explanations read the customer's account for customer builds;
  - the worker handles poll messages, and a build that can never be read fails after the last poll;
  - `davdeploy-runtime-api-customer-builds` allows the new session name cross-account.
- The template host keeps the currently published apply-role template.

## Acceptance criteria
- The full suite passes.
- After release:
  - the owner's connection stack, updated with the new template, holds the builders;
  - the profile verifies at v40;
  - a real container build runs in that account and is verified;
  - IAM simulation shows the session name is allowed cross-account.

## Acceptance status
Met. Evidence is in docs/test/test1020.md.

## Tests / validation performed
- tests/test_customer_builds.py, covering:
  - session scope and size;
  - the assume request;
  - the template's builders;
  - inline size;
  - polling while running;
  - failure read from the customer's logs;
  - the last poll;
  - worker routing.
- The updated executor and profile tests, and the full suite.

## Evidence files produced
- docs/test/test1020.md.

## Boundaries
- Builds move to the customer's account. DavDeploy's own builder projects and their API grants are removed in a follow-up PR, once a live build has passed here. Terraform plan and apply runners are unchanged.
- Existing connections must update their stack (`role_update`) before packaging works again.

## Follow-up work
- Remove the DavDeploy-account builders, their EventBridge targets, and the packaging-log grants.
