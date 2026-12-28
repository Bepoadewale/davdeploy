# davdeploy

davdeploy deploys a customer's application into the customer's own AWS account. A developer describes the outcome and points at a repository. DavDeploy plans one recommended AWS design, prices it, and checks it against policy and the customer's deploy role. A workspace administrator approves that exact plan. DavDeploy then applies it, checks the running service's health, and later updates or tears it down, verifying that nothing is left behind.

**Delivery state (28 December 2026): hosted product live; customer deployments certified in two AWS accounts and two regions.** The control plane (API Gateway, Lambda, Aurora Serverless v2 Data API, Cognito, SQS and CodeBuild) runs in DavDeploy's account `654654474502`, `us-east-1`. The static React frontend lives in [`davdeploy-frontend`](https://github.com/Bepoadewale/davdeploy-frontend) on Cloudflare Pages. Every workload blueprint below has been deployed, health-checked and torn down through the hosted API in DavDeploy's own account. All of them except GPU were then repeated in a separate customer account, where GPU stopped at the new account's vCPU quota. See [implementation status](docs/IMPLEMENTATION_STATUS.md) for the evidence.

## What it does

```text
describe the workload + repository → package the approved branch head (isolated, credential-free build)
→ Amazon Nova 2 Lite writes Terraform for one reviewed blueprint
→ plan in the customer's account with a read-only plan role
→ pricing, policy and deploy-role permission check → administrator approves the exact plan
→ apply that saved plan with the customer's deploy role → health gate (HTTPS, data, events)
→ update in place, or tear down with verified absence
```

| Blueprint | What runs in the customer's account |
| --- | --- |
| `serverless-api-data-async-v1` | Lambda HTTP API with DynamoDB, S3 and an SQS event queue |
| `serverless-api-postgres-async-v1` | The same API on Aurora PostgreSQL Serverless v2, with a DynamoDB table beside it when the service needs both (the app serves the table at `/items`) |
| `container-web-service-v1` | A container on ECS Express |
| `container-postgres-v1` | A container with Aurora PostgreSQL |
| `container-worker-queue-v1` | A web container, a worker service and an SQS job queue |
| `static-website-v1` | S3 and CloudFront, with an optional custom domain validated through public DNS |
| `vm-web-service-v1` | A container on one EC2 instance behind CloudFront: self-hosted CPU inference, or GPU inference on one NVIDIA T4 |
| `eks-web-service-v1` | A container on an EKS Auto Mode cluster behind an Application Load Balancer and CloudFront |

The static website, virtual machine, Kubernetes and container blueprints can serve a custom domain, validated through public DNS ([docs/architecture/custom-domains.md](docs/architecture/custom-domains.md)); a container service gets a CloudFront distribution for it, though not yet with sign-in or background jobs. The container blueprints can add a Redis-compatible cache (ElastiCache), and user sign-in: a Cognito user pool the app's users sign up to with their email, passed to the app as `COGNITO_USER_POOL_ID`, `COGNITO_CLIENT_ID` and `COGNITO_REGION` (not yet with background jobs). A serverless API can be granted Amazon Bedrock model access (Amazon Nova models only).

**Customer AWS access** is one CloudFormation stack, created from a Quick Create link (see [Connect an AWS account](docs/customer-aws-connection.md)). It installs three roles that trust only DavDeploy, each with the connection's ExternalId:

- a read-only discovery role;
- a plan role that can read planning metadata;
- a deploy role that may change only DavDeploy-tagged resources, and only within the approved plan's scope.

Customers give DavDeploy no access keys and no administrator access. When a release needs new permissions, DavDeploy marks the role outdated and tells the customer the one stack to update and the template to use ([ADR-016](docs/decisions/ADR-016-single-customer-stack.md)).

**Spend limits.** An administrator sets a monthly limit and alert emails for each project. DavDeploy creates an AWS Budget in the customer's account, scoped to that project's cost allocation tag. AWS itself emails alerts at 50, 75, 90 and 100 percent of actual spend, and when forecast spend will pass 100 percent; DavDeploy sends none. The budget follows the deployment: it is created after the first apply and deleted after a verified teardown.

**On teardown** a customer can keep or discard the database's final snapshot. When an apply fails, DavDeploy names the failing step and says what the customer can do about it.

| Role | Can do | Cannot do |
| --- | --- | --- |
| Developer/founder | Describe a workload, create, revise and submit a plan, and inspect its cost | Choose another organisation, bypass policy, approve or reject a plan |
| Workspace administrator | Approve or reject plans (including their own), start applies and teardowns, set spend limits | Approve a changed or stale revision, or bypass the deploy role's limits |
| Nova (the model) | Write Terraform for one blueprint, inside a typed request | Run shell commands, call AWS, widen the plan's scope, or approve anything |

Developers and AI clients use the same governed API through the REST API, the `davdeploy` CLI, or the `davdeploy-mcp` stdio server ([agent client strategy](docs/product/agent-client-strategy.md)). The CLI and MCP clients have been certified across the full deploy lifecycle (see [implementation status](docs/IMPLEMENTATION_STATUS.md)); so has the browser's.

## Local development (optional)

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) first. `make install`
builds `.venv` from `uv.lock`, so local, CI, Docker and Lambda builds use the same
hash-checked dependency versions. To change a dependency, edit `pyproject.toml` and run
`uv lock`; `make audit` checks the locked versions for known vulnerabilities.

```bash
make help
make install
```

Pull request integration proof runs in GitHub Actions on its fresh-runner
`local-e2e` job, which starts and cleans up its own Compose stack. You do not
need to start the stack locally for PR validation. For optional local
troubleshooting, `make bootstrap-local` starts the services and `make
local-proof` runs the complete local proof; the individual targets are also
available for narrower checks: `make demo-simple`, `make demo-complex`,
`make demo-day2`, `make demo-degraded`, `make demo-failure`,
`make demo-readiness-failure`, and `make customer-plan-persistence`.

The API is at http://localhost:8080, Grafana at http://localhost:3000 and
Prometheus at http://localhost:9090. Run the frontend repository separately at
http://localhost:5173. The local login is a documented signed fixture, not
production identity.

For customer AWS onboarding, see [Connect an AWS account](docs/customer-aws-connection.md).

## What is real, simulated and next

- **Executed in the hosted product, with customer AWS accounts:** packaging, Nova planning, pricing, policy, permission preflight, approval, apply, health gate, in-place update, teardown with absence checks, spend budgets, invitations (Resend from `notify@davdeploy.tech`) and Cognito sign-in with TOTP.
- **Executed locally:** the Docker Compose stack (FastAPI, PostgreSQL, OPA, a bounded fixture worker, Prometheus, Tempo and Grafana) and the local demos below. The local login is a signed fixture, not production identity.
- **Simulated only:** the local fixture worker and its Day-2 telemetry loop. Deterministic fixtures stand in for Nova in local runs and in CI.
- **Region:** blueprints deploy to `us-east-1` and `eu-west-1` (`apps/api/src/davdeploy/regions.py` holds the per-region facts: CloudFront's origin prefix list and the Price List usage-type prefix). A static site's custom-domain certificate is always requested in `us-east-1`, because CloudFront accepts no other. Every blueprint except GPU has been certified live in `eu-west-1` ([implementation status](docs/IMPLEMENTATION_STATUS.md)). The connection stack itself can be created in any region.
- **Not built yet:** user sign-in or two databases in one service (the planner refuses these), pausing resources when a spend limit is reached, GitOps/Argo delivery, other clouds, customer billing, and a production support process. GPU in a new AWS account needs the account's G/VT vCPU quota raised first; DavDeploy reports this as `ACCOUNT_QUOTA` with the steps to fix it.

## Architecture

See the [documentation map](docs/README.md), [minimum-necessary infrastructure](docs/product/minimum-necessary-infrastructure.md), [planner](docs/architecture/planner.md), [Day-2 operations](docs/architecture/day2.md), [agent interfaces](docs/architecture/agent-interfaces.md), [why davdeploy exists](docs/product/differentiation.md), [profile-aware execution](docs/architecture/profile-execution.md), [Terraform plan-only review](docs/architecture/terraform-plan-review.md), [governed integrations](docs/architecture/governed-integrations.md), [hosted persistence](docs/architecture/hosted-persistence.md), [AWS V1 families](docs/architecture/aws-v1.md), [provider model](docs/architecture/provider-model.md), [single-cloud default](docs/architecture/multicloud.md), [planned cloud-pilot architecture](docs/architecture/cloud-pilot.md), [security model](docs/security/security-model.md), and [validation evidence](docs/VALIDATION.md).

davdeploy is private commercial product work. The public portfolio repositories remain independent technical evidence and are not copied wholesale into this product.

See the [current-state audit](docs/product/CURRENT_STATE_AUDIT.md), [product flow](docs/product/PRODUCT_FLOW.md), [approval architecture](docs/architecture/PLAN_APPROVAL_ARCHITECTURE.md), [plan lifecycle](docs/architecture/PLAN_LIFECYCLE.md), and [two-user demo](docs/DEMO.md).

For the active outbound/inbound mail boundary, alias registry, rotation procedure and provider
change process, see [email operations](docs/EMAIL_OPERATIONS.md).
