# Application settings and secrets

A project's service can be given **environment variables** and **secrets**. The design goal: the customer types a
secret into DavDeploy once, and its value lives only in the customer's own AWS account.

## What the customer does

On the project's settings page (or `PUT /api/v1/projects/{id}/app-settings/...`):

- **Variables.** Up to 50 plain `NAME=value` settings, 4 KiB each and 16 KiB in all. They are ordinary
  configuration: they appear in the plan, in the task definition or boot script, and in Terraform state. A name that
  looks like a credential (`…PASSWORD`, `…TOKEN`, `…API_KEY`, `…SECRET…`) is refused as a variable and must be a
  secret.
- **Secrets.** Up to 20 values, 16 KiB each. DavDeploy writes each one straight to AWS Secrets Manager in the
  project's account and region, as `davdeploy-<workload>/app/<NAME>`, and keeps only the ARN and version. Setting a
  secret again writes a new version; deleting it deletes the secret from the account.

Names use capital letters, digits and underscores. Names the blueprints or runtimes own are refused: `PORT`,
`QUEUE_URL`, `AWS_*`, `DATABASE_*`, `REDIS_*`, `ECS_*`, `LAMBDA_*`, `KUBERNETES_*`, `DAVDEPLOY_*`,
`BEDROCK_MODEL_ID`, `UPLOADS_BUCKET_NAME`, `DYNAMODB_TABLE_NAME`, and names ending `_SECRET_ARN`.

A secret needs the project's target: a plan revision that names the AWS connection, account and region. A secret
saved for one account, region or environment cannot be used by a plan for another; the plan request says to save it
again.

Changing a setting changes the next plan request, so the next plan, review and apply roll it out.

## How each blueprint receives them

| Blueprint | Variables | Secrets |
| --- | --- | --- |
| Container web service, with PostgreSQL, with a worker | The service's (and worker's) environment, after DavDeploy's own | ECS `secrets`, by ARN: ECS reads the value when each task starts |
| Virtual machine (CPU, CPU inference, GPU) | `export` in the boot script, passed with `docker run --env NAME` | The boot script reads each secret with the instance role, then `--env NAME` |
| Kubernetes (EKS Auto Mode) | The Deployment's `env` | The deploy step copies each secret into the `app-settings` Kubernetes Secret, which `env` names with `secretKeyRef` |
| Serverless API (DynamoDB or PostgreSQL) | Lambda environment variables (Lambda's 4 KB limit applies to all of them) | `NAME_SECRET_ARN`, and `secretsmanager:GetSecretValue` on exactly those ARNs: read the value with the AWS SDK |
| Static website | Not applicable: a site has no runtime | Not applicable |

A secret value is never in a Nova prompt, a plan request, a proposal, a plan, a reviewed artifact, Terraform state,
the boot script, the database or an audit record. The plan binds only `{name, secret_arn}`.

## Who can do what

- **DavDeploy's API** writes secrets through the connection's deploy role, as session `davdeploy-secrets-<connection>`,
  with a session policy limited to `CreateSecret`, `PutSecretValue`, `DescribeSecret`, `TagResource` and
  `DeleteSecret` on `davdeploy-<workload>/app/*` in the project's region. It cannot read a value back.
- **The deploy role's stack** carries one more managed policy, `davdeployNovaApplySecrets-<connection>`, for those
  actions and `GetSecretValue` on `davdeploy-*/app/*`. The Kubernetes apply session adds `GetSecretValue` on its own
  workload's secrets only, for the deploy step.
- **The workloads.** The ECS task execution role and the EC2 instance role read `davdeploy-*/app/*` only. The workload
  boundary allows Lambda runtime roles the same, and each serverless plan grants its function exactly its own ARNs.
- **The plan checks.** The container, VM and Kubernetes checks accept only the settings the trusted proposal binds:
  every secret must be the workload's own application secret, in the plan's account and region.

This is deploy role profile v35. A connection on an earlier stack gets `role_update_required` (HTTP 409) with the one
stack update to run, as for any deploy-role change.

## Not built

- Referencing an existing secret or SSM parameter the customer already has. Today DavDeploy creates the secret.
- Rotation. Set the secret again, then re-plan and apply.
- Secrets for a static website's build.

## Health check path

The load balancer (or CloudFront, for a virtual machine) probes `/healthz` unless the image sets the `tech.davdeploy.health-path` label. An app without that route can set its own path as a project setting: `PUT /api/v1/projects/{id}/app-settings/health-path` with `{"health_path": "/home"}`, `davdeploy set-health-path --path /home`, or the MCP `set_health_path` tool. `null` returns to the image's own. Like the other settings, it is bound into the next plan request and compiled into the container, VM and Kubernetes blueprints.

When a container service never becomes healthy, the deploy reads the service's ECS events and says why in the run's `error_summary`: the path, port and HTTP status the check got, or that the tasks failed to start. It then names this setting and the Dockerfile's `EXPOSE` (#934).
