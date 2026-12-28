# Deploy on push

A push to the deployed branch packages that commit, plans it, and deploys it when the plan only replaces the image or the settings.

## Setting it up

A workspace administrator turns it on for a project: on the plan page, or with `davdeploy set-push-deploy`. DavDeploy returns a webhook URL (`https://api.davdeploy.tech/api/v1/push-webhooks/<id>`) and a secret, shown once. The administrator adds them to the GitHub repository as a webhook for the push event, with content type `application/json`. The secret is kept in the control plane's Secrets Manager prefix, never in the database. Rotating it issues a new URL and secret.

**Auto apply** is the administrator's standing approval. Without it, every push stops at a plan awaiting approval.

## What a push does

The worker moves each push one step at a time, on the wake-ups of the builds it waits for:

1. **Received:** the webhook checks the delivery's `X-Hub-Signature-256` against the project's own secret. It ignores other repositories, other branches, tags and deleted branches, and records each delivery once.
2. **Packaging:** the exact pushed commit is built, as `package-source` does.
3. **Planning:** that build is planned against the deployed revision, as `request-generated-plan` does.
4. **Deploy or wait:** the standing approval covers a plan only when:
   - the plan request matches the deployed one except for its build and settings (the same revision, domain, connection and permission versions); and
   - every Terraform change touches only a resource that carries the build or the settings, the way a new build changes it:
     - an update to a Lambda function, an ECS Express service, an ECS service, a launch template or a CloudFront distribution;
     - a replacement of an ECS task definition, an EC2 instance or the image push and Kubernetes workload steps.

   A covered plan is approved under the standing approval once its permission check passes, then applied. The audit event `generated_plan.standing_approval_used` names the push. Any other plan waits for a person, with the reason shown.
5. **Applied** when the deploy is healthy, else **failed** with its reason.

Each step is a call a workspace administrator could make, made as the administrator who gave the standing approval. If they are no longer an administrator, the push stops and an administrator must set deploy on push again. A later push supersedes one still packaging or planning. A push stops after three hours. Turning deploy on push off stops pushes in flight.

## Where the change list comes from

The plan runner reports each change's address, type and actions (never values) beside its signed manifest. The control plane accepts the list only when it matches the manifest's change counts, and stores it on the artifact. A plan from an older runner has no list, so it waits for a person.
