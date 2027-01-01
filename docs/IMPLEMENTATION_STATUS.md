# Implementation Status

## 1 January 2027 — the full fitness-backend, a container custom domain, and recovery from resources outside the state

All results below ran on the hosted control plane against real AWS, and every workload was destroyed afterwards. The evidence is in test1004.

### Certified live

- **The full pinned fitness-backend composition:** PostgreSQL, Valkey, Cognito sign-in, private S3 uploads, an SQS worker and Polly, in us-east-1.
  - Result: 43 resources, priced up to $343.21 a month, permission check passed, APPLIED_HEALTHY, `GET /healthz` 200, destroyed and verified.
  - It first needed #995, #996, #1000, #1001, #1002 and #1003:
    - plan policy;
    - the review listing the add-ons;
    - the apply scope;
    - the permission check's batch limit, and two grants that AWS authorizes only against `*`;
    - the uploads teardown;
    - planning again over deployed resources.
- **Container custom domains:** `https://domain-check.davdeploy.tech` served the app over TLS 1.3, with DavDeploy's certificate for that name. Teardown removed the 16 resources, and both DNS records were deleted.
- **Interrupted-run recovery (B8):** seven tagged resources left outside the state were adopted by a fresh plan (#994, #998, #999). The deploy was healthy, the teardown removed all 20 resources, and none was left, with no manual cleanup.
- **Alarm pricing (#997):** the estimate includes the container service's alarms when alert recipients are set.

### Not certified

- **Releases 5 and 8:** need an unfamiliar first-time user and a paying pilot customer.

### Follow-ups

- **Replan retries (corrected):** the 409 seen in test1004 was not a product fault. `request_plan` on a plan that must be planned again already replans it; the test script then asked for a second replan of the queued run, which is correctly refused. No change was needed.
- **The review (fixed, #1005):** it names the container service ECS Express Mode, and monitoring as Amazon CloudWatch metrics, logs and alarms. It no longer lists Prometheus or Grafana, which no blueprint builds.
- **Pricing (fixed, #1006):** a service granted Polly is priced for up to 500,000 characters a month at the costliest voice rate its region offers (up to $50 a month in us-east-1).
- **Unrecorded resources (fixed, #1007):** a teardown now looks for the deployment's resources that its state never recorded. It deletes a tagged duplicate HTTP API, and reports any other as a `NOT_IN_STATE` survivor, so the teardown is not verified. Still open: a teardown that changes no checked resource verifies nothing (`checked 0`) and is refused.

## 31 December 2026 — live acceptance of Releases 1–4 and 6, deploy on push, sign-in, two databases

All results below ran on the hosted control plane against real AWS in eu-west-1, and every workload was destroyed afterwards. The evidence is in test993.

### Certified live

- **Deploy on push (#944):** a push whose plan changes only the image deployed with no person involved, and the new page was served. A push made after DavDeploy's own permissions changed waited for approval and then deployed.
- **Two databases (#947):** PostgreSQL beside DynamoDB, 28 resources, healthy, destroyed. It first needed #984, which keys the DynamoDB usage to the planned table.
- **User sign-in (#949):** a container with its own Cognito pool. The deployed app signed a user up, and sign-in before email confirmation was refused with `UserNotConfirmedException`. It first needed #986, which stops the permission check probing `sts:GetCallerIdentity`.
- **Release 3:** tenant isolation (92 ID routes and 22 list routes, 0 differences) and shared limits (15 admitted, 5 refused with 429 at the workspace's 25).
- **Release 4:**
  - Access revocation; since #985, disconnect also deletes the ExternalId.
  - Export and deletion. #985 adds `s3:GetObjectVersion`; since #987, deletion sweeps the workspace's export prefix and its secrets.
  - Incident routing: 4 real alarms delivered, and a request ID correlated to one log line.
- **Release 6:** the estimate matched the bill line by line, except vCPU, which was priced 2.4% high (fixed in #988). It also omits about $0.30 a month of alarms.

### Interrupted-run recovery (B8): partly fixed, still open

Stopping an apply build mid-run correctly ends in `RECONCILIATION_REQUIRED`. Recovery then met three problems:

- **Fixed:** the stopped build's state lock stayed for an hour, and a retried plan run stranded it for good (#989, #990).
- **Fixed:** the build's own final state write on shutdown was refused (#991, #992).
- **Open:** when CodeBuild ends the build without a shutdown window, resources created in its last seconds are outside the state. The recovery apply then fails with AlreadyExists, and a person has to delete them. Recovery needs a step that adopts or removes what a stopped build created.

### Not certified

- **The full pinned fitness-backend composition** (sign-in, PostgreSQL, Valkey, S3, SQS worker): plan generation is refused by 12 policy checks. Its review summary also showed App Runner with none of the requested data services, without saying they were dropped.
- **Container custom domains:** not applied with a real hostname.
- **Releases 5 and 8:** need an unfamiliar first-time user and a paying pilot customer.

## 28 December 2026 (night) — deploy on push, sign-in, two databases, container domains

### Built and merged

- **Deploy on push (#944, frontend #135; #948, #950):** a GitHub push webhook packages the commit and plans it.
  - A plan that changes only the image or settings deploys under the administrator's standing approval; anything else waits for approval.
  - A newer push supersedes one not yet deploying, ordered by the database (#948: Aurora's timestamp precision had made a push older than itself).
  - A push whose plan result is refused fails at once (#950).
- **Adversarial checks (#946):** a tenant sweep, one deploy at a time per project, no request input echoed in validation errors. Re-checked live.
- **Two databases (#947):** a serverless API with PostgreSQL and a DynamoDB table, with a health check at `/items`.
- **User sign-in (#949):** container services get a Cognito user pool (Lite tier) and a public app client. Not with background jobs.
  - Deploy role profile v38: a new managed policy, `davdeployNovaApplyIdentity-<connection>`, in the same stack. Plan role profile v12.
- **Container custom domains (#952):** a CloudFront distribution in front of the ECS Express endpoint, with the shared certificate flow.
  - Not with sign-in or background jobs: their sessions would exceed the 2,048-byte STS limit.
  - Fixed for every blueprint: outside us-east-1, no hostname could attach (ownership refused the certificate provider).
- **Smaller items:** IAM simulations shared between resources with the same context (#942), VM and Kubernetes custom domains (#943), test reports for PRs 806 to 898 (#945).
- **Diagnosis (#950):** a refused plan result names the class, function and line (or AWS operation and code) of an unclassified error, never its message.

### Hosted plans were refused from 20:15 (UTC+1)

- #947 added a blueprint flag, `relational_table`, that the control plane's plan verification did not accept.
- Every finished plan was then refused as "Failed check: unclassified".
- #951 fixes it, with a test that fails whenever a new flag is not accepted. It is merged, but not yet deployed: the deploy waits for #949's new discovery-role template to be published, which needs an operator with AWS credentials.

### Not yet certified live

- **Deploy on push:** push 1 was wrongly superseded (fixed by #948), and push 2 was refused by the bug above. Still to run: a push that deploys, a push that waits for approval, then teardown.
- **Two databases:** the first request was refused because it did not ask for file storage; the second plan was refused by the bug above.
- **User sign-in:** waits for the customer stack update to v38 and v12.
- **Container custom domains:** not applied with a real hostname; the flow it shares was certified for the static website.

## 28 December 2026 (evening) — failures explain themselves, plans are buildable, the permission check is a job

### A failed deploy or packaging run says why and what to change

- **Container deploys (#934, frontend #131):** when the service never becomes healthy, the deploy build reads the service's ECS events with the apply session. It records fixed facts, such as `ECS service tasks failed health checks path=/healthz port=8080 codes=404`. The run's `error_summary`, shown by the website, CLI and MCP, then names the path, port and status, and how to set the health-check path.
- **Packaging (#935, #936):** the image and site builds print a step marker before each step. After a failure, the API reads only the build's own log: the markers, Docker's one-line failure and the Lambda packager's refusal. The run's `failure_reason` says which step failed and how to fix it. The log read is the managed policy `davdeploy-api-packaging-logs`: the API role's inline policies are at IAM's 10,240-byte limit, and #935's first apply failed on exactly that.

Live, in account `654654474502`, `us-east-1`:
- `go-app` deployed with the default `/healthz`. The run's summary: "Your app started, but it failed DavDeploy's health check: GET /healthz on port 8080, and the app answered HTTP 404. …". Its teardown reached `DESTROYED_VERIFIED`.
- The fitness-backend fixture branch `fixture/broken-dockerfile` failed packaging with "Building the Dockerfile failed: process "/bin/sh -c echo "this fixture build fails on purpose" && exit 3" did not complete successfully: exit code: 3. …".

### The planner offers only what a blueprint builds

- **One rule (#937):** `blueprint_capabilities.py` says what each profile's blueprint builds. The blueprint compiler uses it. Where hosted Nova planning runs, the planner rejects a candidate it cannot build before the customer sees it, so a buildable alternative is chosen.
- **Clear refusals (#939):** if nothing is buildable, planning stops and names only what no blueprint builds yet, such as user sign-in.
- **Repository drivers:** a database the request names is no longer joined by a different one from a driver in the repository. Redis now maps to a cache, MongoDB to NoSQL, and SQLite to nothing.
- **Live:** the fitness-backend DynamoDB request on `feat/nova-workload-adapter`, which lists the PostgreSQL driver, now asks for `events`, `file_storage` and `nosql_data`, and planned through Nova to 20 resources. It no longer needs the `fixture/serverless-dynamodb` branch. A request needing user sign-in is refused at planning.

### The permission check is a worker job

- **Job (#938, frontend #132):** `POST …/permission-preflight` records a `QUEUED` check, wakes the SQS worker and returns 202. `GET` on the same path returns the result. The website, CLI and MCP start the check and poll every 3 seconds.
  - A check already running is reused, and approval waits for it.
  - One lost with its worker reads as unfinished after 10 minutes, so it can be run again.
- **Live:** the POST answered in 1.3 seconds, and the worker's `PASSED` followed 18 seconds after the start.

### Open

- Batch IAM simulations that share a context, to lower the number of calls a check makes.
- AI model access for a serverless API is a plan setting (`model_access`), not the `ai` capability. A request that asks for AI without self-hosting is told no blueprint builds it.

## 28 December 2026 (later) — the same capabilities in the browser, CLI and MCP

The CLI and MCP now do what the website does for connecting accounts and changing a plan, with the website's own requests (#931, #932):
- **Connections:** `connections`, `connect-account`, `connection-setup-link` (again, or a `plan-only` or `nova-apply` role update), `verify-connection` and `disconnect-connection`.
  - A setup link holds the ExternalId, so it is saved to a file only its owner can read and never printed.
  - Connecting needs the deploy role acknowledged, as in the website.
  - An account keeps one connection, and the one returned is the one whose plan role is verified.
- **Requirements:** `revise-requirements` (budget, availability, data, public access, custom domain, model) and `custom-domain`.
- **MCP:** the same tools, plus `migrate_connection` and `complete_connection_migration`.

| Capability | Website | CLI | MCP |
| --- | --- | --- | --- |
| Deploy lifecycle, settings, spend limit, operations, rollback, deploy on push | yes | yes | yes |
| Approve the exact deployment plan | yes | yes | no, by design |
| Secrets | yes | yes | no, by design |
| Connect, verify, set up and update roles | yes | yes | yes |
| Disconnect an account | yes | yes | no, by design |
| One-stack migration | yes | yes | yes |
| Change requirements, custom domain status | yes | yes | yes |
| Team, API credentials, review comments, evidence download | yes | no | no |

The MCP gaps are deliberate. A person approves a plan, types a secret's value, and decides to remove an account's access; an agent does none of these.

Live, in account `654654474502`:
- `connect-account` returned the existing connection `3964addb` and created nothing.
- `verify-connection` succeeded, and MCP `list_connections` and `get_custom_domain` answered.
- `revise-requirements` created a draft revision with the new budget.
- `disconnect-connection` retired the discovery-only connection `b9e6faf1`, and its stack `davdeploy-Discovery-b9e6faf1` and its four IAM roles were deleted.

Later the same day, `ccc6a1b3` (a setup link generated in October and never completed) was disconnected. The discovery stack `davdeploy-Discovery-0dc9b546` and its roles were deleted.

## 28 December 2026 — the browser certified, and the clients made uniform

### The browser

In the website at davdeploy.tech, in account `654654474502`, `us-east-1`:
- Signed in with an authenticator code. The site's 30-day refresh cookie kept the session across browser restarts, with no further codes.
- Created project `browser-cert-my6hn43e` from `go-app` through New plan. The plan was submitted, approved, packaged and planned (13 to create), then permission-checked, approved and deployed.
- The deploy failed its health check: the service was probed at `/healthz`, which `go-app` does not serve. The run recovered in the website: health-check path set to `/home`, Plan again (1 replacement, 12 unchanged), approved, deployed, "Deployed and healthy", and `/home` returned 200.
- Teardown planned, approved and run from the website (13 to delete), and it reached "Torn down". No ECS service remained.

The browser run found and fixed:
- **Frontend #129:** New plan used the first verified connection for an account, here an early discovery-only one with no plan role, so planning was refused. It now prefers the connection whose plan role is verified.
- **Frontend #130:** the browser follows the CLI and MCP conventions. A 502/503/504 is retried after 2, 5 and 10 seconds when the request is a read, carries its Idempotency-Key, or is a read-only check such as permission preflight; a plain mutation is never repeated. New plan defaults to $250 and "Web application", as `start_plan` does.

### Sign-in lifetime

All three clients sign in once with an authenticator code for 30 days, the Cognito refresh token's lifetime (access and ID tokens last 15 minutes):
- **CLI:** keeps the refresh token in the macOS Keychain.
- **MCP:** shares the CLI's Keychain session.
- **Browser:** keeps it in the HttpOnly `davdeploy_browser_refresh` cookie (`Max-Age` 30 days), which the site's own server renews from.

### Connection migration

The second account's connection (`381491967415`) now runs from its one connect stack. Its owner ran the script, and `davdeploy complete-connection-migration` returned `byoc_one_stack`.

## 27 December 2026 (evening) — eu-west-1, the CLI and MCP, and operating a live service

### Blueprints certified in `eu-west-1`

Each was planned, priced, permission-checked, approved, applied to `APPLIED_HEALTHY` and torn down to `DESTROYED_VERIFIED` in `eu-west-1`, in account `654654474502`, through the `davdeploy` CLI's lifecycle client. The static website ran through the MCP server.

| Blueprint | Profile | Plan (creates, priced monthly maximum) | Check |
| --- | --- | --- | --- |
| `static-website-v1` (MCP) | static | 9, $8.98 | CloudFront served the repository's `index.html`; direct S3 refused |
| `container-web-service-v1` | `aws-app-runner` | 13, $67.95 | `GET /home` 200 |
| Container with the Redis-compatible cache | `aws-app-runner` | 17, $144.59 | `GET /home` 200 |
| `container-worker-queue-v1` | `aws-app-runner` | 20, $94.93 | DavDeploy's HTTPS health gate on `/healthz` |
| `container-postgres-v1` | `aws-app-runner` | 19, $275.86 | DavDeploy's HTTPS health gate on `/healthz` |
| `serverless-api-postgres-async-v1` | `aws-lambda-api` | 27, $236.37 | DavDeploy's health gate |
| `serverless-api-data-async-v1` (DynamoDB) | `aws-lambda-api` | 20, $26.16 | DavDeploy's health gate |
| `vm-web-service-v1` | `aws-ec2-managed` | 14, $25.37 | `GET /home` 200 through CloudFront |
| CPU inference | `aws-cpu-inference` | 13, $137.36 | DavDeploy's health gate |
| `eks-web-service-v1` | `aws-eks-governed` | 19, $314.80 | `GET /home` 200 |

Not run in `eu-west-1`: GPU, which runs only when the owner asks.

The DynamoDB variant ran on 28 December from the fitness-backend branch `fixture/serverless-dynamodb`. That branch drops the PostgreSQL driver, which only the Flask container uses, from `requirements.txt`. With the driver listed, the planner always chose the PostgreSQL variant. On the branch it asked for `events`, `file_storage` and `nosql_data`. #937 fixed this: a database the request names is no longer joined by one from a repository driver.

The runs found and fixed:
- **#919:** Aurora Data API duplicates returned 500.
- **#920:** serverless was planned for a repository with no `index.py`.
- **#921:** long MCP sessions lost their token.
- **#922:** serverless plans could never be priced, because no client collects their usage ranges.
- **#923:** CPU and GPU inference plans were rejected for needing `ai`.
- **#924:** eu-west-1 spells the Lambda request unit `Request`.
- **#925:** a container service tainted by a failed create could not be torn down.
- **#926 and #927:** a permission preflight could pass API Gateway's 29-second limit, and builds and clients now retry gateway timeouts.

### The CLI and MCP

- **CLI:** a container with app settings and a secret (`go-app`, `us-east-1`) was planned, applied to `APPLIED_HEALTHY` with its settings and secret on the service, and torn down. Every eu-west-1 run above also used the CLI's lifecycle client.
- **MCP:** the eu-west-1 static website above, from project creation to `DESTROYED_VERIFIED`. MCP has no plan-approval tool; a person approves the plan.

### Operating a live service

- `davdeploy operations` (and MCP `get_operations`, and the plan page) show deploy history, hourly requests, errors and latency, recent log events, and alarms (#911–#917).
- Alarms are summed over a service's target groups. ECS Express's standby group never has a healthy task, so a per-group alarm fired for it (#917).
- **Rollback (#916, #918):** on live `go-app`, a rollback planned one update and deployed task definition 6, with the same image and settings as 4 (`GREETING=hello-from-cli`), replacing 5 (`hello-v2`). `/home` stayed 200. A rollback never reaches past a teardown.
- **Connection migration (#914):** the owner's three connection stacks were moved into one connect stack without changing the ExternalId. The second account's script is generated; its owner runs it in CloudShell.

## 27 December 2026 — every blueprint certified hosted; second customer account; one stack; spend alerts

Deployed source: PR #898 merge `8a56002`. The control plane runs in account
`654654474502`, `us-east-1`; the frontend runs at frontend PR #122 (`f15beca`).

### Blueprints certified through the hosted API

In account `654654474502`, each blueprint below was planned, priced,
permission-checked, approved, applied to `APPLIED_HEALTHY` and torn down to
`DESTROYED_VERIFIED`. Each run went through the same API calls the customer UI
makes. The PRs listed are the build and the fixes the live runs led to; each
PR's verification report holds its evidence.

| Blueprint | Workload | PRs |
| --- | --- | --- |
| `serverless-api-data-async-v1` | Lambda HTTP API, DynamoDB, S3, SQS | #769–#783 (see 25 December below) |
| `serverless-api-postgres-async-v1` | The same API on Aurora PostgreSQL Serverless v2 | #788–#804 (see below) |
| `container-web-service-v1` | A verified image on ECS Express, HTTPS health gate | #806–#818 |
| `container-postgres-v1` | Container with Aurora PostgreSQL | #831–#837 |
| `container-worker-queue-v1` | Web container, worker service, SQS job queue | #838, #845–#849 |
| Redis-compatible cache add-on | ElastiCache for the container blueprints | #839–#843, #848 |
| `static-website-v1` | S3 and CloudFront, built in an isolated CodeBuild project | #819–#827 |
| Custom domain | ACM certificate validated through public DNS, attached only once it serves HTTPS; static website, virtual machine and Kubernetes | #850–#860, #889, #943 |
| Amazon Bedrock access | Amazon Nova model invocation from a serverless API | #853 |
| `vm-web-service-v1` | A container on one EC2 instance behind CloudFront | #861–#872 |
| CPU inference (`aws-cpu-inference`) | Self-hosted model on the VM blueprint | #867 |
| GPU inference (`aws-gpu-inference`) | The VM blueprint on one NVIDIA T4 (`g4dn.xlarge`) | #873 |
| `eks-web-service-v1` | EKS Auto Mode, ALB, CloudFront | #874–#878 |

### A second customer account

All the workload types were then repeated in a separate AWS account
(`381491967415`), connected only through DavDeploy's roles. Its connection
stacks are in `eu-north-1`; the workloads ran in `us-east-1`, the only region
the blueprints support today. Every one except GPU reached `APPLIED_HEALTHY` and was torn down to
`DESTROYED_VERIFIED`.

- **GPU:** stopped at EC2 `VcpuLimitExceeded`, because the new account's G/VT on-demand quota is 0. DavDeploy showed its `ACCOUNT_QUOTA` guidance, and the partial resources were destroyed.
- **What the account found:** a cross-account broker needs its own identity policy to allow each session name (#888).

### Product changes on 27 December

- **One CloudFormation stack connects an account** (#884, #885). The connect template nests the discovery, plan and deploy role templates. All future permission changes go into that stack, and customers update it when DavDeploy asks ([ADR-016](decisions/ADR-016-single-customer-stack.md)).
- **Clearer failures** (#881, #883, #886): a failed apply names the failing Terraform block and what the customer can do. A stale connect template URL is refused (#882).
- **Final snapshots** (#890): a teardown can keep or discard the database's final snapshot.
- **Spend limits** (#891–#898): a project's monthly limit becomes an AWS Budget in the customer's account, filtered by the project's cost allocation tag.
  - AWS Budgets emails 50/75/90/100 % actual and 100 % forecast alerts, to 1–10 addresses; DavDeploy sends none.
  - The budget is created after an apply and deleted after a verified teardown.
  - The permission is the managed policy `davdeployNovaApplySpend-<connection>` in the deploy role's stack. DavDeploy uses it through a spend-only session (`davdeploy-spend-*`), whose session policy allows only budgets and the cost tag.
  - Verified live in `654654474502`: budget `ACTIVE` with five alerts 0.4 s after the apply, `REMOVED` 0.3 s after `DESTROYED_VERIFIED`, and AWS then reported the budget gone.
- **Deploy role profile v34.** The second account's deploy role was updated to it and passes the permission check.

### Open

- Browser, CLI and MCP parity: certified; see the 28 December section.
- There is no automatic pause when a limit is reached; the budget alerts only.
- Workload test reports (`docs/test/testN.md`) were not written for PRs #806–#898. Their evidence is in each PR's verification report.

## 25 December 2026 — `serverless-api-postgres-async-v1` certified hosted

Deployed source: PR #804 merge `329346f` (after #788–#804). On the approved
fitness-backend PostgreSQL plan (account 654654474502, us-east-1), one
hosted run completed the full lifecycle through the customer API:

1. **Deploy.** Plan request `54dfafc5-c791-49f3-91a3-4a56d9655db4` was
   re-planned after a verified teardown (`DEPLOYMENT_TORN_DOWN`): 27 creates,
   pricing COMPLETE ($0.40–$194.36 a month), and preflight PASSED. These
   included the isolated VPC, two private subnets, the security group, the
   subnet group, the Aurora Serverless v2 cluster (managed secret, Data API)
   and its writer. Apply `70aaf79a-5c0c-49e6-9e79-ac40830af188` ended
   `APPLIED_HEALTHY`: HTTP, database round trip, storage round trip and event
   processing all passed.
2. **In-place update.** Revision `1f2d727d-50ff-4e2f-948f-2e99958074ef`
   (budget 375 → 400 USD) planned 16 metadata-only updates (tags, and the
   revision-specific `final_snapshot_identifier`), with no creates, deletes
   or replacements. Apply `9bdcab90-9540-463e-ba3d-ff5c405bc891` ended
   `APPLIED_HEALTHY` against a cluster that had auto-paused.
3. **Teardown.** Destroy plan `d4bd9fb5-da7d-429f-bf1e-a9eaf2ad8a6f` bound
   the update's apply and planned 27 deletes. Apply
   `8a678fa5-eabc-4a31-9838-8fbdfc8c4794` ended `DESTROYED_VERIFIED`: 12
   checks, no survivors, and the final snapshot
   `davdeploy-c17534630b5dfcafebe9-final-58e6a5e4771d` kept.

The two earlier updates, `0aacb752-05d2-4526-b38b-dc82498d47a9` and
`c5045175-8cfb-44e2-bfb3-dde15adf5c93`, applied but ended
`APPLIED_UNHEALTHY` for reasons in gate 5 itself, both since fixed:

- The probes met a paused cluster (#803).
- The health credentials outlasted the client while the role simulations ran (#804).

The live runs found and fixed these:

- **Access, apply role v9–v11:** RDS, EC2, Secrets Manager and KMS scopes (#788); EC2 request-tag denies that also covered the parent VPC (#791); `DescribeGlobalClusters` (#794). Plan role: Aurora and VPC refresh reads (#795).
- **Policy and pricing:** Lambda-variable unknowns (#788); the managed-key default (#790); destroy-only shapes (#793); metadata-only in-place updates and read-back values (#802).
- **Lifecycle:**
  - The destroy binding of a partial apply (#792, #800).
  - The relational teardown record (#796).
  - The relational health broker statement (#797).
  - An apply window that covers an Aurora create or delete (#798, #799).
  - Finishing a teardown after its cluster is gone (#801).
  - A per-revision final snapshot name (#794).

Three final snapshots remain in the account by design. They are the
customer's last backups, one per teardown that removed a cluster.

## 25 December 2026 — redeploy, in-place update and teardown certified hosted

Deployed source: PR #783 merge `4baf9d8` (after #780–#783). On the approved
fitness-backend DynamoDB HTTP API plan (`serverless-api-data-async-v1`,
account 654654474502, us-east-1), one hosted run completed the full customer
lifecycle through the same API calls the customer UI makes:

1. **Redeploy after a verified teardown.** The torn-down deploy request
   `d434bfb7-fa8d-42c2-b8be-23c83c0dfce3` was re-planned (`/replan`, reason
   `DEPLOYMENT_TORN_DOWN`). The fresh plan had 20 to create and 0
   updates, replacements or deletions; the preflight passed; approved.
   Apply `87be6f97-8a83-4693-8441-eb706d288637` ended `APPLIED_HEALTHY`.
   The first apply attempt returned 500 because of a foreign key on
   `generated_plan_apply_runs.source_plan_run_id`, which also blocked every
   retried plan; #783 dropped it (migration 38).
2. **In-place update.** Revision 3 (`1cee4f32-bc54-4be6-aa77-fb55ab331c23`,
   budget 300 → 350 USD) was created from the approved, deployed revision 2.
   Revision 2 kept `governs_deployment` while the change was a draft and lost
   it once revision 3 was approved. Packaging the approved branch head
   without a commit (`c3d50250-6e4f-4bcf-9050-6e017b72c512`) pinned
   `35d795613e634ed877ce9807b620a328b9ee8a69`. Plan
   `0fd876ef-85b7-467d-baa5-fb57590519a6` had 0 to create, 10 updates and 0
   replacements or deletions; apply `39f5c571-ac02-477b-b9c1-506ab7980894`
   ended `APPLIED_HEALTHY`.
3. **Teardown of the updated deployment.** The destroy plan
   `bc700077-84bc-43b6-941e-a85adb92b326` bound the update's apply run
   (plan-wide binding, #781) and planned 20 deletions only. Apply
   `c7938193-ef04-43cd-bb2c-d837f3959913` ended `DESTROYED_VERIFIED`.

The customer UI (davdeploy-frontend PRs #102–#108) offers every step:
packaging, plan, permission check, approve, deploy, plan again, change
requirements on an approved plan, teardown, plan recovery, and the
credential list. `serverless-api-postgres-async-v1` is built but not yet
hosted-certified.

## 28 November 2026 — hosted v32 output-reference failure

PR #572 merge `2b0d8e8a53f0adfe26d5180ab7e03404be0ec48a` is the current
deployed source. One fresh, unapproved hosted v32 plan-only run
`c5d6c546-5ac5-43c3-a907-a2c389caad7f` failed before Terraform planning with
sanitized `unknown_reference_output` feedback after one bounded repair; no plan
artifact or customer resources were produced. PR #573 extends the existing
managed-RDS secret normalizer for only an unambiguous typed reference from one
Lambda `*_SECRET_ARN` variable to the one declared RDS database when its output
path is undeclared. Other target/type/output mismatches remain fail-closed.
Focused regressions and full `make verify` pass (2,120 tests, Ruff, Actions
configuration, OpenAPI, and Compose syntax); documentation and diff checks
also pass. CI run `46175200469` passed all seven checks, and automated review
found no issues at implementation head `6fbec8a`; CI run `46175678542` passed
all seven checks at evidence head `08dd7df`. Protected deployment and the next
hosted plan-only run remain pending. No Nova customer workload has been
applied, operated, destroyed, or certified.

## 28 November 2026 — deployed v31 and v32 credential-feedback work

PR #570 (`df861459eae1bf642227c3c897adb4b3bb078607`) is merged and deployed
through the protected control-plane workflow. The exact saved-plan release
updated six Lambda packages in place, migrations passed, all six package hashes
matched the release artifact, and API health and authenticated CLI administrator
checks passed. The fresh unapproved v31 plan-only run
`9eec3f56-5f07-4ba3-8159-9a9c899590bc` failed safely before Terraform planning
with `credential_value`; no workload resources or plan artifact were produced.
Draft PR #571 adds fixed, allowlisted credential categories and safe
category-specific repair guidance without exposing generated field names or
values. The focused suites pass 220 tests; full `make verify` passes 2,115 tests
plus Ruff, Actions configuration, OpenAPI, and Compose syntax, and docs/diff
checks pass. PR CI run `46169223515` passed all seven checks, automated review
found no issues, and the isolated clean-room cycle passed all demo, API,
customer-plan E2E, trace, and verification gates. Protected deployment and one
fresh v32 plan-only attempt remain pending. Customer approval/apply remain
closed. No Nova customer workload has been applied, operated, or certified.

## 28 November 2026 — deployed v30 result

PR #569 is deployed from merge `8890fa56d92a2cf7aee9023528d91833aa6b0052`;
protected saved-plan apply run `46162527461` completed with 0 adds, 8 changes,
and 0 destroys. Migrations completed, all six Lambda package hashes matched
the exact release artifact, API health returned HTTP 200, and authenticated
CLI administrator access was verified. The fresh unapproved hosted v30
plan-only run `56edfde0-63fe-4969-9314-ac3e5e510eab` failed before Terraform
planning with safe `reference_type_mismatch` feedback; no workload was
applied. Draft PR #570 adds explicit reference/type examples and distinguishes
undeclared outputs from type mismatches while retaining fail-closed validation.
Its CI, review, deployment, and v31 hosted rerun remain pending. No Nova
customer workload has been applied, operated, or certified.

## 28 November 2026 — Nova hosted-plan repair progress

Backend `main` is `53ec7c71c6738ff3e46ffbe1a1d5a81e7cf1a7d1` (PR #568).
PR #568's protected saved-plan release completed with migrations, all six
control-plane Lambda packages matching the exact release artifact, and API
health HTTP 200. The workspace administrator and same-account plan-only
connection are verified. Hosted plan-only repairs have corrected the Lambda
health target (PR #567) and typed SQS-to-Lambda event binding (PR #568). The
v29 run `4685348a-b260-4ce5-8fd6-3b38f09397a5` failed before Terraform
planning with sanitized `credential_value` feedback; no workload was applied.
Draft PR #569 sharpens the AWS-managed database secret correction and adds a
synthetic bounded-repair regression. Its CI, review, deployment, and v30 hosted
rerun remain pending. No Nova customer workload has been applied, operated, or
certified.

Status snapshot: 2026-11-27. Backend `main` is
`fe02d62f123e27712fee686db05029de8b7a33af` (merged PR #559). Protected plan
`46069601185` and exact saved-plan apply `46070230500` deployed this source;
migrations passed, all six `davdeploy-*` Lambda functions are Active/Successful
and match the exact versioned release package, `/healthz` returned HTTP 200,
and authenticated CLI `/api/v1/me` returned HTTP 200. The authenticated
workspace administrator and verified same-account plan-only connection remain
available. The first hosted generated plan is still unmet: v21 run
`d61e0c32-0379-4bd2-a240-a7924f4e98a1` failed proposal validation before an
artifact with safe `container_readiness` / `aws_lambda_function` feedback.
Draft PR #560 adds pair-specific repair guidance; customer approval, apply,
and destroy remain closed. No Nova customer workload has been applied,
operated, or certified.

## 27 November 2026 — authenticated hosted plan attempt

The CLI password-plus-TOTP login in PR #528 verified the workspace identity and
stored the session in macOS Keychain. Connection
`3964addb-9f00-4c87-b829-2c3cd3b0b48c` is verified for the isolated same-account
acceptance in `654654474502/us-east-1`; its plan-only role profile is
`PROFILE_VERIFIED`. Exact stacks
`davdeploy-Discovery-3964addb` and
`davdeploy-Plan-3964addb-9f00-4c87-b829-2c3cd3b0b48c` completed successfully,
with one discovery role and one plan-only role. The plan role has the exact
three ownership tags required by its verifier. No workload resources were
created or deleted.

Nova 2 Lite (`intent-nova2-v2`) created intent
`5c307811-cdc5-48b6-befb-dcec34578d87`; architecture plan
`4adb10ea-ee9e-43eb-8ee1-dfb860a63f13` returned `PLANNED` / `ALLOW`, but chose
only a Lambda/API profile and omitted the requested private storage, database,
and asynchronous processing. Its `$50–$170` monthly range uses the fixture
catalog `aws-v1-fixture-2026-10` with `us-east-1-like` assumptions, not current
regional pricing. This is not an acceptable first-milestone plan.

Submitted review revision `c7b19db9-1d78-4d51-acc5-68f65e82a9d9` was used to
request the review-only generic Nova plan runner. Run
`754421c8-1f04-4b81-8f95-78d92e0ee243` ended `FAILED` with
`NOVA_GENERATION_FAILED` before a Terraform artifact was created. No approval,
Terraform run, apply, or destroy followed. Exact-plan apply readiness and
project configuration are currently false; preserve this gate. PR #530 adds
authenticated CLI artifact review and exact-manifest approval commands, but has
not yet been exercised on a real generated artifact. See
[`test531.md`](test/test531.md) for the exact AWS and hosted observations.

After deployment of PR #557, a fresh review-only revision
`0d2531af-3a92-4a9f-a41a-aec3186f1255` retained the approved-plan digest and
was submitted without a decision. Hosted plan-only run
`572b2750-4070-4d8d-b903-15929297b929` used prompt
`terraform-nova2-contract-v19`, made two bounded generation attempts, and
failed with `NOVA_GENERATION_FAILED` / `proposal_invalid` because a relational
database health assertion targeted an incompatible resource. No Terraform
artifact, CodeBuild run, or customer resource was created; approval and
execution remained closed. PR #558 added a resource-type-only repair
diagnostic and direct RDS targeting instruction; its code passed clean-room
proof and CI and is now deployed. Fresh review-only revision
`7dc3915c-f39b-4268-b244-a417e17c83b1` retained the same digest, has no decision,
and is unexecuted. Plan-only run `886fcf57-a321-455c-9097-4bc90d351be4` used
prompt v20 and failed during generation with safe issue
`invalid_secret_reference_location`, before producing an artifact. No customer
resources were created. PR #559 later merged as
`fe02d62f123e27712fee686db05029de8b7a33af`; its protected deployment and fresh
v21 result are recorded in `docs/test/test559.md` and `docs/test/test560.md`.
The v21 run failed before an artifact with an incompatible Lambda
`container_readiness` target; the current repair package is draft PR #560.

Merged PR #517 adds backward-compatible private-IP configuration to the
shared Batch Fargate module and a private endpoint validation root. Its
suffix-`b` same-account Batch job succeeded with exit code 0, a private
digest-pinned ECR image, public-IP assignment disabled, and the expected
CloudWatch marker. Suffix-`a`'s job failed during a queue-cleanup race. Both
exact test stacks were destroyed and independently checked absent; AWS retains
inactive job-definition history and the Resource Groups Tagging API retains
stale deleted-resource entries. Final-head CI passed all seven checks in run
[45863379689](https://github.com/Bepoadewale/davdeploy/actions/runs/45863379689);
merged-main CI passed all seven checks in run
[45864105035](https://github.com/Bepoadewale/davdeploy/actions/runs/45864105035).
This direct same-account test does not prove Nova dispatch, cross-account
execution, or hosted customer readiness. Costs for unsupported Batch images,
network paths, egress, and other material resources remain approval blockers.


PR #493's final-head CI run
[45515203315](https://github.com/Bepoadewale/davdeploy/actions/runs/45515203315)
passed all seven checks. Its exact Parameter Store module test verified a
synthetic Standard `SecureString` create, in-place version 1-to-2 update,
redacted decrypted-version comparison, monitored destroy, and independent
absence. Local state and saved plans remain protected at mode 600. This direct
test covers that exact module shape only; consumer access/revocation, secret
rotation, complete cost, and Nova dispatch remain open. The hosted control
plane was not changed.

Mainline includes the plan-only runner, tenant-scoped Terraform state, plan
review, proposal-bound verification requirements, exact workspace artifacts,
bounded actual-plan policy, and revision-bound regional pricing for selected
resource families. PRs #417–#420 add safe reviewable protected plan summaries.
PR #424's bounded Aurora PostgreSQL Serverless v2 pricing and PRs #425–#429's
Nova provenance/schema evidence are merged in backend source but are not part
of deployed PR #420. PR #430 refreshed the 26-capability/30-root evidence map.
Pricing coverage remains partial; unknown or unpriced material resources block
approval.

PR #399 merged with all seven checks passing in
[run 44598735006](https://github.com/Bepoadewale/davdeploy/actions/runs/44598735006).
It adds separate apply credential/input routes, isolated exact-artifact
staging, a fixed apply worker, and result reconciliation. Apply and credential
gates remain disabled; no Nova apply build, credential issuance, or
Nova-dispatched customer workload is claimed. PR #443 merged with seven checks
passing in [run 45065309558](https://github.com/Bepoadewale/davdeploy/actions/runs/45065309558).
Its temporary same-account role test verified exact-plan S3/SQS/DynamoDB
create/read, SQS update, separate destroy, and denials for out-of-scope
resources and unrelated EC2. Resources were removed and absence was checked.
This does not verify Nova's credential broker, cross-account trust, all
effective permissions, or hosted apply. PR #437's direct ECS Express lifecycle
is accepted as the general customer-side plan/apply/health/update/recovery/
teardown gate under control-plane isolation; it was not Nova-dispatched. No
Nova customer workload has been applied or certified. See
[`NOVA_CAPABILITY_EVIDENCE_MATRIX.md`](product/NOVA_CAPABILITY_EVIDENCE_MATRIX.md)
for the detailed acceptance crosswalk.

PR #473 merged with all seven checks passing in CI run
[45284594649](https://github.com/Bepoadewale/davdeploy/actions/runs/45284594649).
It adds source-only DynamoDB plan checks for known table/partition-key
identity, on-demand billing, encryption, deletion protection, and point-in-time
recovery. No AWS table was created and the hosted control plane was not changed.
Application operations, restore verification, complete pricing, and Nova
dispatch remain unproven.

PR #475 merged with all seven checks passing in CI run
[45288480162](https://github.com/Bepoadewale/davdeploy/actions/runs/45288480162).
It bounds Kinesis plans to one provisioned shard, 24-hour retention, and KMS
encryption with the AWS-managed Kinesis key. No stream was created. Consumer
behavior, replay, full price, and Nova execution remain open.

PR #477 merged with all seven checks passing on its final head in CI run
[45341680734](https://github.com/Bepoadewale/davdeploy/actions/runs/45341680734).
Merged-main CI run
[45342278085](https://github.com/Bepoadewale/davdeploy/actions/runs/45342278085)
also passed all seven checks. It adds source-only EFS plan checks for
encryption, General Purpose performance, Bursting throughput, and NFS ingress
from a security-group source. No EFS resource or hosted control-plane resource
was changed. The plan checks do not prove mount-target binding, file I/O,
authorization, lifecycle, complete pricing, or Nova dispatch.

PR #479 merged with all seven checks passing on its final head in CI run
[45373475770](https://github.com/Bepoadewale/davdeploy/actions/runs/45373475770).
Merged-main CI run
[45374665792](https://github.com/Bepoadewale/davdeploy/actions/runs/45374665792)
also passed all seven checks. It requires a sensitive AUTH token, TLS-required
Redis OSS 7.1, one `cache.t4g.micro` node, and exact TCP/6379 ingress bound to
the Redis security group. No Redis workload or hosted control-plane resource
was changed. Client authentication, failover, lifecycle, complete pricing, and
Nova dispatch remain unproven; the token may enter protected Terraform
plan/state artifacts.

PR #481 merged with all seven checks passing on its final head in CI run
[45381617316](https://github.com/Bepoadewale/davdeploy/actions/runs/45381617316).
Merged-main CI run
[45382317009](https://github.com/Bepoadewale/davdeploy/actions/runs/45382317009)
also passed all seven checks. It binds EFS file systems, mount targets,
security groups, and exact TCP/2049 ingress through same-plan references.
No EFS or hosted control-plane resource changed. The source policy does not
prove mount/file operations, access authorization, lifecycle, complete costs,
or Nova dispatch.

PR #483 merged as `72009437bd567f3e3b0a948efdf9451848523475`. Final-head CI
run [45425670662](https://github.com/Bepoadewale/davdeploy/actions/runs/45425670662)
and merged-main CI run
[45426759569](https://github.com/Bepoadewale/davdeploy/actions/runs/45426759569)
passed all seven checks. Its source-only EC2 Auto Scaling profile bounds
capacity to three `t3.micro` instances, binds one fixed-version same-plan
launch template, requires a known AMI ID and IMDSv2, and rejects unsupported
launch configurations and mixed-instance policies. It does not establish AMI
provenance, disk encryption, instance role scope, workload health, update or
recovery, full cost, teardown, or Nova execution. No AWS or hosted resource
changed.

PR #485 merged as `13e34c4c29d72b72cee3b553176e1b93059e3244`; its final-head
CI run [45449491450](https://github.com/Bepoadewale/davdeploy/actions/runs/45449491450)
and merged-main CI run
[45450437306](https://github.com/Bepoadewale/davdeploy/actions/runs/45450437306)
passed all seven checks. It records a direct same-account EC2 Auto Scaling lifecycle test
for the bounded PR #483 profile: capacity one, scale to two, return to one,
and EC2 system/instance checks. Its isolated no-egress stack was destroyed;
the ASG, launch template, and test network are absent, and the two EC2 records
are terminated. Local state lists zero resources and is retained. This does
not prove guest application health, update/recovery, pricing, or Nova dispatch.
The merge added no AWS resources.

Merged PR #486 as `ee3a407`; its encrypted-root-volume cycles and clean-room
full cycle are complete. All seven final-head checks passed in run
`45603699112`, and merged-main CI passed in run `45604774427`. The approved
final cleanup was verified: generated files, project containers, volume, and
network are absent, and the worktree remains.

PR #487 merged as `426d81da901555b3fdabbde19d2c2d971319212d`; final-head CI
run [45476895398](https://github.com/Bepoadewale/davdeploy/actions/runs/45476895398)
and merged-main run
[45477538617](https://github.com/Bepoadewale/davdeploy/actions/runs/45477538617)
passed all seven checks. The exact DynamoDB module test verified on-demand
billing, encryption, deletion protection, PITR recovery, restored-table reads,
and independent teardown. It proves source writes and restored-table reads;
source reads and Nova dispatch are not claimed.

PR #488 reconciles status through PR #487. PR #489 merged as
`5691f070400ac882c9291885668ba3d0150e48a2`; final-head CI run
[45487279034](https://github.com/Bepoadewale/davdeploy/actions/runs/45487279034)
and merged-main run
[45488186730](https://github.com/Bepoadewale/davdeploy/actions/runs/45488186730)
passed all seven checks. Its exact Lambda-service module test recorded a
reviewed create, synthetic v1 invoke, in-place v2 update, monitored teardown,
and independent AWS absence checks. The empty local state is retained. This
proves the tested direct customer-side Lambda lifecycle shape, not Nova
dispatch or customer-workload certification. See `docs/test/test489.md`.

PR #445 merged in source with all seven CI checks passing in run
`45072091356`. It adds source-only SQS queue visibility/retention,
one-to-one redrive/DLQ bounds, and direct same-plan Lambda consumer checks;
the change is not deployed. Draft PR #446 fixes Terraform source/DLQ creation
ordering and records isolated same-account SQS delivery, retry, automatic
DLQ transition, and teardown. It does not prove Lambda processing,
idempotency, producer permissions, Nova dispatch, or application health.

PR #422 merged as `8c84827` and adds a strict source-level check of customer
plan-role trust and the bounded inline policy profile, repeated before plan
credentials are issued. The change is not deployed. This is not full effective
AWS permission attestation, and no customer plan has run.

Read-only AWS inventory on 2026-11-25 verified account `654654474502`, region
`us-east-1`. It found no tested DavDeploy SageMaker endpoint, model, endpoint
configuration, execution role, or artifact bucket. Batch listing returned no
DavDeploy-named job queue or compute environment, and five DavDeploy-named job
definitions were inactive: four earlier test definitions plus PR #458's test
definition. This is a name-filtered test-resource inventory, not a complete
account inventory. The SageMaker lineage action/context and associated
evidence remain preserved. The Terraform run monitor has 62 records and zero
active operations. A current check found no SSM parameter under PR #493's exact
test prefix and no SageMaker endpoints, models, or endpoint configurations.
Five DavDeploy-named Batch definitions are inactive; AWS-managed inactive
definitions are retained as audit evidence. PR #489's Lambda test resources
are absent. Persistent control-plane roles and buckets remain present and were
not modified. Preserve the
protected untracked `--only-show-errors`,
`.venv-pr399/`, and lineage evidence.

## Executed locally

| Scale-ready platform boundaries | Versioned tenant, evidence, model, job, capability, cost and usage contracts are implemented. Durable PostgreSQL jobs, provider-neutral model gateway, typed planning evidence, fail-closed isolated execution context/cell placement, tenant entitlements and deterministic planner regression scenarios are locally tested. These boundaries support future scale evolution; they do not claim million-customer capacity today. |

| Capability | Evidence |
| --- | --- |
| Intent to typed specification | Provider interface, deterministic fixture, optional Nova 2 Lite/Bedrock adapter, local schema validation, bounded semantic repair (PR #320), provenance, usage metadata and material follow-up questions. A capped two-case live synthetic Nova evaluation passed in the pilot account; customer activation remains gated on the broader benchmark, pricing catalog and tenant rollout controls. |
| Nova intent scope boundary | PR #377 adds typed infrastructure/out-of-scope classification. Unrelated requests receive a fixed HTTP 422 explanation before a workload intent is stored; deploying financial-domain software remains in scope. The code is deployed with backend `40439ab6b493a40c522102fa88de1c48043b4177` via protected plan [43191437865](https://github.com/Bepoadewale/davdeploy/actions/runs/43191437865) and exact saved-plan apply [43192601048](https://github.com/Bepoadewale/davdeploy/actions/runs/43192601048). Two bounded synthetic model checks passed for stock advice and a stockbroking-app deployment, but this is not broad classification-quality evidence and no authenticated customer API journey was exercised. |
| Nova proposal policy and execution boundary | The hosted package is backend PR #420 (9951caa), applied by plan 43981566184 and apply 43982396577. PR #399 merged with default-off exact-plan apply and credential gates. PR #443 adds source-only compact exact-plan role scopes; its isolated same-account test covered S3/SQS/DynamoDB create/read, SQS update, separate destroy, and out-of-scope/EC2 denials. PR #437's direct ECS lifecycle is accepted for the general customer-side plan/apply/health/update/recovery/teardown gate. | No Nova credential issuance or dispatch, cross-account trust, complete effective permissions, or Nova-generated customer workload is verified. Pricing and per-entry policy/lifecycle coverage remain partial; no Nova customer workload is claimed as applied or certified. See docs/test/test437.md, docs/test/test443.md, docs/test/test401.md, docs/test/test402.md, and docs/test/test404.md. |
| Architecture and cost proposal | Constrained AWS V1 candidate planner: hard-constraint rejection, fixture inventory reuse, component cost ranges, complexity scores, rejected alternatives and upgrade triggers |
| Governance | Live OPA policy, immutable SHA-256 plan hash, independent approval and audit |
| Durable state | PostgreSQL in Compose; SQLite only in fast unit tests |
| Customer AWS discovery and pilot access | Implemented: customer-managed role attachment or a versioned CloudFormation setup link; default read-only discovery; Secrets Manager ExternalId contract; durable server-side STS verification; and credential-free inventory storage. The explicitly selected administrator-pilot path requires a server-enforced acknowledgement, creates a separate execution role, and verifies that both roles can be assumed into the selected account. DavDeploy stores no customer credentials. |
| Customer AWS Quick Create | Implemented and live-verified for read-only discovery: UI target picker/account-ID flow, API setup contract, public versioned CloudFormation template host, hosted runtime, and separate broker identities. The hosted runtime assumed a temporary customer read-only discovery role, stored a live snapshot, and the temporary customer role/stack plus per-connection ExternalId secret were deleted afterward. Administrator-pilot setup has automated contract coverage but has not deployed a customer workload. |
| Hosted control-plane persistence | Executed: the serverless hosted mode rejects SQLite and uses private encrypted Aurora PostgreSQL through RDS Data API with AWS-managed credentials, backups and deletion protection. The database is available and the release migration Lambda has completed. Restore, load and recovery drills remain follow-up evidence. |
| Hosted identity binding | Executed for controlled Cognito password-plus-authenticator/API/CLI/MCP acceptance: hosted mode requires JWKS/OIDC configuration, local fixture login is disabled, password is the sole first factor, software-token MFA is required, and verified external subjects resolve to server-side workspace membership. JWT organization/role claims are not trusted for authorization. A full human browser invitation-to-approval journey remains release evidence. |
| Private-beta control plane | Durable tenant-scoped invitation records, hashed scoped API credentials with revocation, usage records, immutable plan comments, support tickets, and export/deletion requests are exposed through versioned APIs and audited. Workspace exports are prepared into a private, versioned bucket and delivered through a short-lived administrator link. Resend invitation delivery is deployed with a verified sender domain and a runtime-only Parameter Store key. Hosted SSO, billing collection, deletion execution, and a recorded full browser journey remain follow-up work. |
| Guarded App Runner execution worker | Implemented / locally verified: administrator-only exact-digest cloud runs can enter a durable queue and a trusted worker invokes only the configured App Runner adapter. The default adapter is disabled; live Terraform/AWS execution remains explicitly gated and unexecuted in routine CI. |
| GitHub desired-state PR publishing | Implemented / unexecuted against live customer repos by default: approved plan revisions can publish a desired-state package. Fixture mode records a local PR contract; guarded live mode uses a GitHub App installation token to create a branch, commit package files, open a PR and post review status only when explicitly enabled. davdeploy never merges the PR. |
| GitHub repository discovery and intelligence | Executed: the selected GitHub App installation issued a short-lived token to read `Bepoadewale/ai-platform-control-plane` metadata. Implemented: safe manifest analysis for runtime, framework, database, secret and deployment hints; persisted repository-analysis records; planner/review binding. Local signed webhook fixtures persist installation state, delivery dedupe/replay protection and UI-visible revoked/missing-permission/repository/branch states. The live adapter refuses writes and PR publication; real public webhook delivery remains unexecuted. |
| Connection experience | Local UI/API lists deterministic GitHub App installations, permitted repositories and branches; it persists the selected branch and credential-free repository analysis with a project. The existing live adapter can list configured-installation repositories, branches and selected manifests using a short-lived token. AWS target detail/status and disconnect are tenant-scoped and credential-free. |
| One AWS customer-plan review | A local typed review draft binds repository branch, AWS target/region, workload spec, cost, security and policy findings. It presents one selected AWS design, never a customer-facing alternatives list. Draft and rejected reviews can create new edited constraint revisions with visible diffs before submission. Prometheus-compatible metrics and Amazon Managed Grafana are mandatory typed components with coverage, access boundary, limitations and estimated monitoring cost. |
| Customer-plan decision workflow | Creator-only submission validates the typed AWS review and freezes its digest. Workspace administrators approve or reject only the submitted digest; rejection requires a reason; rejected plans can create a new immutable draft revision from explicit user constraints. Administrator self-approval is explicitly recorded. Filtered review queues cover pending, approved, rejected and self-approved revisions. Every path is approval-only and never deploys. |
| Customer-plan local dry run | Approved customer-plan revisions can be explicitly queued into the bounded local fixture executor. Environments record the originating revision/digest, execution mode, estimated cost and observed READY/FAILED/DEGRADED state. Production destroy uses the existing destroy plan, administrator approval and observed DESTROYED path. No AWS resources are created or deleted. |
| Deployment outputs and resource inventory | Local dry-run execution now persists first-class environment outputs and observed resources. Review and environment APIs expose application URL, App Runner ARN, log group, Grafana dashboard reference, resource identity/status/tags and destroyed-state history. Secret-like values are represented as references or masked display values rather than raw secrets. |
| Cloud execution run history | Approved App Runner customer-plan revisions can create administrator-only cloud execution run records. Runs bind the approved digest, Terraform render, cloud-readiness preflight and Terraform plan-only review, then record the guarded App Runner execution command sequence and blockers. Default/local mode is blocked and cannot apply Terraform. |
| Execution evidence export | Cloud execution run history can be listed and exported as structured evidence containing attempt, digest, source repository/branch/commit placeholder, target account/region, Terraform command status, outputs/resources placeholders, destroy proof and failure reason. Tenant isolation is enforced. |
| Durable module-instance execution outcomes | PRs #277/#278 add run-scoped module-instance records and persist queue, worker, and trusted CodeBuild outcomes with digest/project checks and idempotent replay. Deployed in production by apply run [41716835229](https://github.com/Bepoadewale/davdeploy/actions/runs/41716835229); schema v24 completed. The current dispatcher remains single-renderer only. |
| Worker claim and uncertain-run handling | PR #280 (`ef60ac3`) adds conditional claims, versioned lease tokens, heartbeat renewal, and a reconciliation-required state if an operation's outcome is uncertain. Fifty focused tests and full verification (397 tests) pass; clean-room passes at code commit `3f32dc9`; all seven CI jobs passed in run [41713672566](https://github.com/Bepoadewale/davdeploy/actions/runs/41713672566). Deployed by apply run [41716835229](https://github.com/Bepoadewale/davdeploy/actions/runs/41716835229). It deliberately does not retry potentially applied infrastructure work. |
| Desired-state PR publication | Approved customer-plan revisions can create a persisted fixture PR publication. The package binds the exact approved digest, repository/branch, selected AWS profile and profile-specific delivery contract. A workspace administrator can record local fixture check state such as `CHECKS_PASSED` for demo proof. davdeploy cannot merge and the live GitHub adapter still refuses writes. |
| App Runner Terraform contract rendering | Approved `aws-app-runner` customer-plan revisions can render and persist a plan-only Terraform module-input contract. The preview binds service/source/IAM/secret/HTTPS/Prometheus/Grafana/tag/account/region fields to the exact approved digest. Offline `terraform init -backend=false` and `terraform validate` pass against the renderer root. No Terraform plan/apply/destroy or AWS API call is exposed. |
| Cloud-readiness guardrails | Approved customer-plan revisions can run a persisted local preflight that checks exact digest, policy, plan-only Terraform contract, absence of apply command, expected account, allowed region, required tags, budget ceiling, reviewed desired-state PR state, runtime identity and dry-run/plan-only execution mode. The result is a `would_deploy` preview plus `BLOCKED_*` or `READY_FOR_AUTHORIZED_CLOUD_PLAN` state. |
| Terraform plan-only review gate | Workspace administrators can record a digest-bound Terraform plan-only review after approval, App Runner contract rendering and cloud-readiness preflight. Local mode records the only allowed `terraform init`/`terraform plan` command shape and keeps apply unavailable. Authenticated mode is blocked unless both the request and `ALLOW_CLOUD_PLAN=true` are explicitly set. No AWS plan/apply/destroy is executed in automated validation. |
| Customer-plan E2E proof | Separate local developer and administrator HTTP sessions prove submission, administrator approval, self-approval, rejection/revision, stale-digest rejection, developer/tenant denial, fixture PR publication/check recording, App Runner Terraform rendering, ready cloud-readiness preflight, Terraform plan-only review, approved-plan local dry-run execution, readiness failure, governed local destroy, audit evidence and persistence after API restart. The backend API/CORS contract and separate frontend workflows are independently tested. |
| Bounded fixture execution | API persists a `QUEUED` job; a separate trusted worker invokes either the fixed local HTTP fixture or hosted stateless fixture adapter and records READY, FAILED or DESTROYED evidence. Neither adapter has customer-cloud authority. |
| Day-2 change loop | Deterministic latency evidence → explanation → immutable `CHANGE` plan → production approval → durable worker → observed recovery and audit |
| Customer decision view | Browser renders one selected AWS plan, with its fixture cost range, security, Prometheus/Grafana contract, assumptions, risks and deployment boundary; internal alternatives remain planner evidence only |
| Incident evidence | PostgreSQL persists local degraded-health incidents and the recommendation lifecycle from proposed to applied/resolved |
| Identity boundary | Local signed-token fixture coverage plus hosted Cognito JWKS/OIDC verification; browser tokens are resolved to server-side membership and never grant cloud authority |
| Workspace views | Separate signed local developer and administrator fixture identities; backend-enforced current-user, tenant-scoped dashboard and administrator-only review APIs; browser sign-in/sign-out, filtered administrator queues, rich review evidence, explicit approved-not-deployed banners and seedable demo records |
| Audit evidence | Human-readable audit evidence endpoint and UI timeline with actor, role, action label, revision, digest, decision reason and export-ready structure for governance review |
| UI and monitoring | Static React/TypeScript client in the public `davdeploy-frontend` repository; this control plane exposes `/metrics`, Prometheus, business OTel spans, Tempo and Grafana datasources/dashboard for request, plan-policy and observed-execution outcomes |
| Agent clients | Authenticated REST API, thin CLI, and stdio MCP server. They use the same API and do not expose approval, cloud credentials, shell, Terraform, Kubernetes, or secrets. The full local Compose proof exercises MCP tool discovery. |

## Simulated

- Natural-language understanding uses deterministic parsing by default. A governed Nova 2 Lite adapter is implemented and its basic live transport/response shape was verified with two synthetic cases, but it remains disabled for customers until broader evaluation and tenant rollout gates are configured. Deployed source has partial trusted region-bound pricing for EBS gp3, supported S3, SQS Standard/FIFO, selected RDS MySQL, bounded ZIP Lambda, HTTP API, CloudWatch Standard logs and modeled egress (PRs #407–#420). Unpriced material resources and unsupported settings still block approval.
- The default planner inventory and pricing remain local fixtures. The separately recorded customer discovery snapshot is live, read-only evidence; it does not grant deployment permission.
- Customer-plan dry-run deployment, destroy and Day-2 change application are bounded local fixtures, not AWS, Terraform, Docker or Kubernetes execution.
- Deployment outputs/resource inventory are currently populated from the bounded fixture observer. Real AWS App Runner outputs were proven in PR #42 scripts/evidence, but they are not yet ingested through the product UI execution path.
- Cloud execution runs currently record the product-side execution boundary/history only. They do not invoke Terraform apply or create AWS resources unless a later PR wires an explicitly enabled operator apply path.
- The selected AWS review, cost and monitoring configuration are deterministic local planning fixtures, not live AWS pricing, managed Prometheus/Grafana provisioned resources, or a deployed workload.
- The App Runner Terraform renderer and Terraform plan-only review gate are implemented and locally validated, but they have not run an authenticated customer-workload AWS plan and cannot apply resources.
- Cloud-readiness preflight is local guardrail evidence. The hosted runtime identity is now applied and verified for read-only discovery only; this does not prove live GitHub checks, Terraform workload plan/apply, GitOps sync or workload readiness.
- Local signed JWT, developer/administrator sign-in, and workspace dashboards remain deterministic fixture coverage. Hosted Cognito OIDC/JWKS verification and exact-origin browser access are configured; broad enterprise identity acceptance remains follow-up work.

## Roadmap only

GitHub OAuth/install initiation, live GitHub webhooks/reviewed PR writes/checks, authenticated Terraform workload plan execution and apply through the product UI, product-ingested real AWS deployment outputs/resource inventory, real GitOps/Argo execution, enterprise identity, external agent-client installation, subscription billing, model runtime controls and automated remediation.

## Statically validated cloud contract

Terraform describes separate state/lock/budget guardrails plus a private VPC, EKS, ECR, RDS, Secrets Manager and IRSA foundation. Kubernetes describes hardened API replicas, probes, a PDB, default-deny policy and placeholder-only secret/image references. Argo CD describes reviewed desired-state reconciliation. Terraform format, offline-backend initialisation and validation passed. None of those resources or controllers has run in AWS.

GitHub Actions runs lint, tests, OpenAPI drift checks, dependency audit, secret scan, OPA tests, SBOM, filesystem scan, image build, Terraform/Kubernetes contract checks, realistic demo seeding and the full local proof (simple, complex, degraded, Day-2, customer-plan dry-run/destroy, policy/readiness failure, traces and MCP tool discovery). Frontend static-hosting tests run independently in `davdeploy-frontend`. The manual GitHub OIDC workflow has exact plan/apply/destroy confirmations and an account check, and its reviewed saved-plan path has deployed the hosted serverless control plane. It remains distinct from unexecuted customer-workload plan/apply authority.
# Historical merged backend source snapshot — 2026-11-12, after PR #381

Backend `main` is merge commit `a12205972cc124d08d85845f30c9b574f7cf87fd`;
merged-main CI run
[43257709757](https://github.com/Bepoadewale/davdeploy/actions/runs/43257709757)
passed all seven jobs. PR #379's bounded EC2 metadata reads are in the deployed
control-plane package. PR #381's immutable customer plan-role template is
published at the verified `8c5d…` URL; the prior `f3d9…` URL remains available.
No customer role is installed and effective role permissions are not verified.
PR #102 remains draft/local-fixture work, without authenticated production
history or lifecycle evidence.

# Historical hosted execution status — 2026-11-12, PR #381 source

Backend source `a12205972cc124d08d85845f30c9b574f7cf87fd` was deployed through
protected plan [43260003885](https://github.com/Bepoadewale/davdeploy/actions/runs/43260003885)
and exact saved-plan apply
[43261766144](https://github.com/Bepoadewale/davdeploy/actions/runs/43261766144),
deployment `7743511328`. The exact plan reported 0 additions, 6 in-place
Lambda package updates, 0 destroys/replacements, and 0 drift. Saved-plan
verification and database migrations passed. All six Lambdas are
Active/Successful with common
`CodeSha256=6B3DVTL6dXaQ6K5leePzfmckPO+2/3BTKenPHpBOoqQ=`; `/healthz` returned
HTTP 200 in account `654654474502`, region `us-east-1`.

Only plan-role trust/account verification is enabled. The API's narrowly
conditioned role assumption does not attest effective permissions or enable
customer planning. The plan runner, credential broker, plan reviews, Terraform
state API, and hosted certification remain disabled; no customer role or Nova
plan/workload has been used. Release evidence is in
[`test382.md`](test/test382.md).

# Historical hosted execution status — 2026-11-12, after PR #367 rollout

Backend main commit `0481696d8a9aa1c73d789b2076a23f9c07ccc1fb` (PR #367) was
applied by protected Terraform plan
[43138701232](https://github.com/Bepoadewale/davdeploy/actions/runs/43138701232)
and exact saved-plan apply
[43139500663](https://github.com/Bepoadewale/davdeploy/actions/runs/43139500663),
deployment `7726355215`. The exact saved plan had 0 additions, 6 in-place Lambda
updates, 0 destroys/replacements, 0 drift, and 8 output changes; its manifest
digest matched the streamed saved-plan object. Migrations passed. All six
Lambdas are Active/Successful with common
`CodeSha256=3TnyyXXSTrbTMpuDmE/4P302+IMHdJIX+dW86M9WbPc=`; `/healthz` returned
`{"status":"ok","product":"davdeploy"}` in AWS account `654654474502`,
region `us-east-1`. The Nova runner, role verification, credential broker,
state API, plan reviews and hosted certification remain false. Existing legacy
cloud plan/apply flags remain true and do not enable Nova. No Nova customer
plan or workload was run or applied. Exact evidence is in
[`test368.md`](test/test368.md).

# Historical hosted execution status — 2026-11-11, after PR #361 rollout

Backend `main` commit `5775d766584f31f8a31b6b22e8e523b4e8a3f257` (PR #361)
was applied by protected Terraform plan
[43111051028](https://github.com/Bepoadewale/davdeploy/actions/runs/43111051028)
and exact saved-plan apply
[43112125588](https://github.com/Bepoadewale/davdeploy/actions/runs/43112125588),
deployment `7722764924`. The reviewed plan had 0 additions, 6 in-place Lambda
package updates, 0 destroys, no drift, and 8 output changes. Migration
verification passed after Aurora resumed. All six Lambdas are
Active/Successful with common
`CodeSha256=29j5jv6Gefv883KmJnN2DyKTo8VH9Ma8pck8uE63AHQ=`; `/healthz` returned
`{"status":"ok","product":"davdeploy"}` in AWS account `654654474502`,
region `us-east-1`. PR #361 adds fail-closed RDS backup-retention validation,
human review when an RDS DB instance disables automated backups, and explicit
review or denial for database deletes/replacements depending on final-snapshot
settings. Nova runner, role verification, credential broker, state API, plan
review, and hosted certification flags remain `false`. Legacy cloud-execution,
`ALLOW_CLOUD_PLAN`, and `ALLOW_CLOUD_APPLY` values remain `true`; they do not
enable the Nova saved-plan workflow. No Nova customer plan or workload was
applied. Exact evidence is in [`test361.md`](test/test361.md).

# Historical hosted execution status — 2026-11-11, after PR #359 rollout

Backend `main` commit `d734547a0551e85c5eafcc7349561e3ea7790589` (PR #359)
was applied by protected Terraform plan
[43098415855](https://github.com/Bepoadewale/davdeploy/actions/runs/43098415855)
and exact saved-plan apply
[43101777948](https://github.com/Bepoadewale/davdeploy/actions/runs/43101777948),
deployment `7721332861`. The reviewed plan had 0 additions, 6 in-place Lambda
package updates, 0 destroys, no drift, and 8 output changes; migration
verification passed. All six Lambdas are Active/Successful with common
`CodeSha256=vg52ZDcTSAhZ3hK7dra2Ou7oExSdzGDPjMBjoNQe4ZM=`; `/healthz` returned
`{"status":"ok","product":"davdeploy"}` in AWS account `654654474502`,
region `us-east-1`. Nova runner, role verification, credential broker, state
API, plan review, and hosted certification flags are `false`. Existing legacy
cloud-execution, `ALLOW_CLOUD_PLAN`, and `ALLOW_CLOUD_APPLY` values are `true`;
they do not enable the Nova saved-plan workflow. PR #359's exact ownership
policy is deployed. No Nova customer plan or workload was applied. Exact
evidence is in [`test359.md`](test/test359.md).

# Historical hosted execution status — 2026-11-11, after PR #358 rollout

Backend commit `4de1022592fdf65cdd38f32386cbccbce5a40071` (PR #358) was applied
by plan `43088843169` and exact saved-plan apply `43091195912`, deployment
`7720114909`. Its reviewed plan had 0 additions, 6 in-place Lambda updates,
0 destroys, no drift, and 8 output changes; migration verification passed.
All six Lambdas reported `CodeSha256=ow5dokRWRp4rsyxb3NnPpkjIfil1xps+G4/OwLcgV9g=`.
Nova execution gates were false. Exact release evidence remains in
[`test358.md`](test/test358.md).

# Historical hosted execution status — 2026-11-11, after PR #356 rollout

Backend `main` commit `11e66e878933a69638128a8bab80115c051d230a` (PR #356)
is deployed by protected Terraform plan run
[43081890092](https://github.com/Bepoadewale/davdeploy/actions/runs/43081890092)
and apply run
[43082767507](https://github.com/Bepoadewale/davdeploy/actions/runs/43082767507),
deployment `7718925708`. The saved-plan manifest SHA-256 is
`e6b6babaa01f0e4ebcf2b30023231e47e45f2edc2c142ff71a905bcc005efecf`; the
reviewed summary was 0 additions, 6 in-place Lambda updates, 0 destroys, no
drift, and 8 output changes. Database migration verification passed. All six
Lambdas are Active with successful updates and share `CodeSha256`
`qdnufg4s7uxN9qJyxhyWs8rD/GXgt+PzXeKlKLYyt3g=`. Read-only AWS identity was
account `654654474502` in `us-east-1`, and `/healthz` returned
`{"status":"ok","product":"davdeploy"}`. The Nova plan runner, role
verification, credential broker, plan review, state and hosted certification
flags remain false or absent. No customer Nova plan or workload was created.
Release evidence: [`test356.md`](test/test356.md).

# Historical hosted execution status — 2026-11-11, after PR #355 rollout

Backend `main` commit `6e60da0075e22092c0b5278d68bb592114f21f61` (PR #355)
is deployed by protected Terraform plan run
[43078429737](https://github.com/Bepoadewale/davdeploy/actions/runs/43078429737)
and apply run
[43079436769](https://github.com/Bepoadewale/davdeploy/actions/runs/43079436769),
deployment `7718460093`. The saved-plan manifest SHA-256 is
`87eb2d74b4beae068b756e68e2497211c7beb9df7cf57c9ffa23ced67204cb9a`; the
reviewed summary was 0 additions, 6 in-place Lambda updates, 0 destroys, no
drift, and 8 output changes. Database migration verification passed. All six
Lambdas are Active with successful updates and share `CodeSha256`
`YLhr0Q+LtKnufa3IyfAYdDTVxDIP9iPoSoww1J9QJ0s=`. Read-only AWS identity was
account `654654474502` in `us-east-1`, and `/healthz` returned
`{"status":"ok","product":"davdeploy"}`. The Nova plan runner, role
verification, credential broker, plan review, state and hosted certification
flags remain false or absent. No customer Nova plan or workload was created.
Release evidence: [`test355.md`](test/test355.md).

# Historical hosted execution status — 2026-11-11, after PR #353 rollout

Backend `main` commit `0896ae6106fe1e7526dba90105639f894d5534b8` (PR #353)
is deployed by protected Terraform plan run [43067874795](https://github.com/Bepoadewale/davdeploy/actions/runs/43067874795)
and apply run [43071712182](https://github.com/Bepoadewale/davdeploy/actions/runs/43071712182),
deployment `7717369668`. The saved-plan digest was
`534d53f8a25efaa3ff24f84cbafbadb916688f6c1b0f012cb18737429d811814`;
the reviewed summary was 0 additions, 6 in-place Lambda updates and 0
destroys. Database migration verification passed. All six Lambdas are Active
with successful updates and share `CodeSha256`
`AYMfASSOQwXh35Mn64rq4qFKnJAXb53JrlIXE0G8+bg=`. Read-only AWS identity was
account `654654474502` in `us-east-1`, and `/healthz` returned
`{"status":"ok","product":"davdeploy"}`.

The plan-only runner, customer-role verification, credential broker, plan
reviews, Terraform state API, and hosted certification flags remain `false`.
The legacy cloud-execution command and `ALLOW_CLOUD_PLAN`/`ALLOW_CLOUD_APPLY`
values remain `true`; they do not enable the separate Nova saved-plan path.
No Nova-generated customer plan or customer workload has been applied,
operated, or certified. Regional pricing remains unavailable, and no
cost-bound customer approval, health/recovery lifecycle, or teardown is
certified. Release evidence is in [`test353.md`](test/test353.md).

# Historical hosted execution status — 2026-11-11, after PR #351 rollout

Backend `main` commit `512c9a89c977a338a839f5496d8273380cd39eb8` (PR #351) is
deployed by protected Terraform plan run [43054392241](https://github.com/Bepoadewale/davdeploy/actions/runs/43054392241)
and apply run [43056460175](https://github.com/Bepoadewale/davdeploy/actions/runs/43056460175),
deployment `7715227677`. The plan manifest digest is
`e6ce53b3200b3b27bd7fab14d897843aaf2d546f3e57c344e857a3c1ee8c04aa`; its
reviewed action summary was 0 additions, 6 in-place Lambda package updates,
and 0 destroys. Migration verification passed. All six Lambdas are Active
with successful updates and share `CodeSha256`
`kQ4bt+RXAYn9up4SM+dR8qlXdqxnz33YIW/Oprv10Mg=`. Read-only AWS identity was
account `654654474502` in `us-east-1`, and `/healthz` returned
`{"status":"ok","product":"davdeploy"}`.

PR #351 adds `plan_role_setup_available` to the customer connection response.
This is a display hint only. Plan reviews, the plan-only runner, plan-role
verification, credential broker, and state API still read `false` at runtime;
the setup action remains unavailable until its runtime prerequisites are
deliberately enabled and a real customer role is verified. Regional pricing
remains unavailable, so a generated plan cannot receive final cost-bound
approval. No Nova customer plan or workload has been run or applied, and no
customer health, recovery, or teardown has been certified.

# Historical hosted execution status — 2026-11-11, after PR #345 rollout

Backend `main` commit `10103149d444805877b464ae4e9afe056f8af3f8` is deployed
by protected apply run [42985628568](https://github.com/Bepoadewale/davdeploy/actions/runs/42985628568).
PR #344 published the new immutable customer Quick Create template while
retaining the former 7e URL. Both old and new public URLs returned HTTP 200;
the S3 objects remain versioned and AES256-encrypted. The protected
`terraform-plan` environment now points to the new f3d9e1 URL. Control-plane
plan run [42985045247](https://github.com/Bepoadewale/davdeploy/actions/runs/42985045247)
and its exact saved-plan apply changed six Lambda functions in place with zero
creates or destroys. The plan manifest digest is
`c6a7f6577ee92645dd8f570e5736f2fee64fdea00819385048b5ed041cd78733`.
Database migration verification passed. All six functions are Active with
successful updates, and `/healthz` returned `{"status":"ok","product":"davdeploy"}`.

The Nova plan-review, plan-only runner, plan-role verification, and Terraform
state API flags remain `false`. The existing legacy `ALLOW_CLOUD_APPLY=true`
configuration was not changed by this rollout and does not enable the Nova
saved-plan path. No Nova-generated customer plan or customer workload has been
applied, operated, or certified. Pricing remains unavailable for approval;
Nova plan generation, exact costed approval, customer health, recovery, and
teardown remain incomplete. Full template-host and protected release evidence
is in `docs/test/test345.md`.

# Historical hosted execution status — 2026-11-11, PR #340

Backend PR #340 merged as `8d3b4764bcefae8cb9f93a930b064e10fd893762` and is
deployed in the protected control-plane release. Exact plan/apply and post-
release evidence is in `docs/test/test341.md`. The release updated six Lambda
packages in place (zero creates, deletes, or replacements), migration
verification passed, all six functions are active with successful updates, and
`/healthz` returned `{"status":"ok","product":"davdeploy"}`. Plan reviews,
the plan-only runner, customer role verification, and the state API remain
disabled. The updated customer plan-role template has not been installed in a
customer account; no customer role or workload was changed. PR #340's fixed
proposal-scoped session policy is deployed as code, but no hosted customer plan
has run and regional pricing remains unavailable. No Nova-generated AWS
workload has been applied, operated, or certified.

The plan reported one Terraform state-drift record on parent bucket metadata
for the Nova state bucket; its separately managed policy, versioning, and
encryption resources were no-ops, and the bucket had no planned action. The
saved plan's exact digest and redacted action summary are retained in
`docs/test/test341.md`.

# Historical hosted execution status — 2026-11-10

PR #328 merged to `main` as `64bfd2c55cf22b61c20305106dcbcec65ef48352`. Its fixed Nova runner for backend-free initial Terraform plans is included in the November 10 hosted backend release, but remains disabled by default; its artifacts cannot be approved or applied. The runner has no remote state or lock, and it does not integrate regional pricing. The customer plan role denies customer service actions. No Nova-generated AWS workload has been applied, operated, or certified. Durable tenant-isolated state, costed exact-plan approval, scoped apply, health observations, recovery, and teardown remain incomplete.

PR #328's final PR head `8929956` passed seven CI checks in run `42802196788`; full local and isolated verification passed 820 tests. The November 10 protected release for backend `main` commit `f0c6f3af36a0ab14a5dafb9a1684c41140da7eef` was planned in run [42902031985](https://github.com/Bepoadewale/davdeploy/actions/runs/42902031985) and applied in run [42902934302](https://github.com/Bepoadewale/davdeploy/actions/runs/42902934302). The reviewed plan had 6 additions, 8 in-place changes, and 0 destroys; database migration verification passed. Read-only checks observed `davdeploy-api` Active at `2026-11-10T21:48:25Z`, `GET /healthz` HTTP 200, and an unauthenticated request to the new plan-history route HTTP 401. The Lambda package CodeSha256 was `yu14QmQKQN4NYV2BUHt2/rP/Xf3ZHYQMk9SHcM/Aphw=`. Nova plan review, runner readiness, role verification, and state API flags remain false; no state bucket is configured. PRs #333 and #334 plan-history APIs are deployed, but an authenticated customer journey has not been verified. No AWS customer workload or customer infrastructure was created or changed by this release. PR #318's pricing work remains held for account-owner direction.

# Historical hosted execution status — 2026-11-04

The control plane remains active. The latest protected Terraform apply is run [41781326222](https://github.com/Bepoadewale/davdeploy/actions/runs/41781326222) for PR #302 commit `7d087d06aa97df4596e97b4eef7871c70c8a9cc8`. Its reviewed plan updated six Lambda packages in place with zero creates and zero destroys. Migration verification passed and `https://api.davdeploy.tech/healthz` returned `{"status":"ok","product":"davdeploy"}`. PR #303 (`ea9de3a8211b37518205300f8cfd5384c5814f20`) merged after that apply; it fixes the CodeBuild dispatcher allowlist for the typed DynamoDB `table_name` input. Its seven required checks passed in [run 41782907889](https://github.com/Bepoadewale/davdeploy/actions/runs/41782907889), but that source change is not yet deployed. No customer workload was created by the latest release.

PR #283 binds renderer dispatch to persisted certification mode. PR #284 adds a typed single-module Lambda/API lifecycle, chained to exact approved runs and pinned artifact/saved-plan digests. PR #285 wires a protected workspace allowlist into Terraform. The Lambda/API route is not yet AWS-certified through the hosted control plane. App Runner remains the only generally enabled hosted renderer, and multi-module CodeBuild work remains rejected.

PRs #277, #278 and #280 add durable per-module run rows, outcome persistence,
worker leases and reconciliation-required state after uncertain outcomes.
These are deployed. They do not yet provide a dependency-aware graph scheduler,
partial-failure recovery or multi-module cleanup proof.

PRs #289–#303 add further graph, scheduler, output-binding and gated renderer
code. The PR #302 package is deployed; PR #303 only corrects dispatcher source
and still needs a separately reviewed Terraform deployment. These changes do
not yet establish hosted composition, restart/resume, partial-failure recovery,
or independent cleanup verification.

The older dated sections below describe implementation and validation at their stated time. Read them as historical evidence, not as the current deployment state.

## Previous hosted Nova plan-only control-plane deployment — 2026-11-13

Backend `main` commit `ae9ec4450d527141081e95707a1c3ee05126b683` (PR #390)
was deployed using protected plan [43388286514](https://github.com/Bepoadewale/davdeploy/actions/runs/43388286514)
and exact saved-plan apply [43389226372](https://github.com/Bepoadewale/davdeploy/actions/runs/43389226372).
The reviewed plan had 1 addition, 8 in-place changes, and 0 destroys or
replacements; database migration verification passed. Read-only checks in
account `654654474502`, region `us-east-1`, confirmed the API Lambda Active and
Successful with `CodeSha256=E1O6BxLyyxTN/epgvT0pyCkQU1bE4QXi+drUAp+cE+I=`,
the fixed override-deny managed policy attached to `davdeploy-api`, and
`/healthz` HTTP 200. The separate `davdeploy-nova-plan-only` CodeBuild project
uses a fixed service role and pinned release package. Plan review, runner
readiness, role verification, credential broker and Terraform state gates are
enabled; hosted certification remains disabled. A disposable plan-only role
passed IAM policy simulation for selected metadata reads and explicit denials,
then its exact test stack was deleted. This does not prove a real DavDeploy
role assumption or customer-account effective permissions. No customer plan or
workload ran, regional pricing is not integrated, and customer apply/health/
recovery/teardown remain unproven. Exact evidence is in [`test391.md`](test/test391.md)
and [`test392.md`](test/test392.md).

## Previous hosted control-plane deployment — 2026-11-14

Backend commit `74016e70aa7a702ebf3338cf1fbb43d4f563a838` (PR #405) was
deployed in account `654654474502`, region `us-east-1`, using protected plan
[43565505292](https://github.com/Bepoadewale/davdeploy/actions/runs/43565505292)
and exact saved-plan apply
[43566319945](https://github.com/Bepoadewale/davdeploy/actions/runs/43566319945).
The plan applied 0 additions, 9 updates, and 0 destroys/replacements; it
reported two separate IAM drift summaries. Migrations completed successfully.
All six `davdeploy-*` Lambda functions share CodeSha256
`oN2XezDmrH9YrIQVe47NZG9IsfSeI+zOd4tJIXMU2Kw=`; the API is Active, the fixed
plan-only CodeBuild project is present, and `/healthz` returns HTTP 200. The
plan runner, review, role-verification, credential-broker, and state API
runtime gates are enabled. No Nova-generated customer plan or workload has
been executed; regional pricing, customer apply, workload health, recovery and
teardown remain incomplete. See [`test406.md`](test/test406.md).
