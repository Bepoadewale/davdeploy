# Customer source and build boundaries

This page explains how DavDeploy handles a customer's repository during planning and deployment.
It describes the current AWS-first product boundary, not a security certification.

## What the customer connects

A customer selects a GitHub repository and branch through the configured GitHub App. The app must
be installed for the repository the customer wants DavDeploy to read. The backend asks GitHub for a
short-lived installation token limited to that repository and `contents:read`; it does not ask the
customer to paste a GitHub token or AWS access key.

Repository analysis reads a bounded set of root-level files to identify supported layouts. The
selected branch is resolved to a full commit SHA. That SHA is attached to the plan and the builder
must check out the same commit. A branch moving later does not silently change an already reviewed
plan.

## What is processed

The control plane stores workspace identity and membership, the selected repository and commit,
the customer's workload description, bounded repository-analysis results, generated plan and
approval evidence, usage records, and support requests. The planner can send the customer's
description, selected source reference, and bounded repository context to the configured model
provider. Model output is a proposal; deterministic validation, policy, permissions and a human
approval govern any cloud change. Repository and customer text are treated as untrusted input.

Do not place passwords, private keys, access tokens, production data or other secrets in a workload
description or repository manifest. DavDeploy does not need those values to decide an infrastructure
shape.

## Build boundary

Compatibility discovery checks repository layout and selected manifests without running customer
code. A supported isolated builder then packages the pinned commit. Current inputs are a root
`Dockerfile`, root `index.py` for the Python 3.12 Lambda packager, root `index.html`, or root
`package.json` with a `build` script. Nested monorepos, non-GitHub providers and other runtimes are
not supported by this path.

The GitHub token is temporary to the build request and is not written to durable run evidence or
the customer database. The builder clears it from the process environment after checkout and
before packaging or artifact upload. DavDeploy control-plane roles can inspect build metadata; do
not grant build-inspection access to customers or general-purpose roles.

## Cloud authority

Repository access cannot approve a plan, grant AWS permissions or execute a deployment. The
customer connects an AWS account through the DavDeploy connection stack. DavDeploy checks the
configured plan and deploy roles, presents the exact plan and estimated price, and waits for an
authorized workspace member to approve before applying. The application and its AWS resources run
in the customer's account; DavDeploy's control plane keeps the workspace and decision records it
needs to operate the service.

## Limits and questions

DavDeploy currently supports AWS and the repository layouts above. It is not a general code-hosting
proxy, a source-code escrow service, or an unrestricted build runner. For repository access,
retention or deletion questions, contact [support@davdeploy.tech](mailto:support@davdeploy.tech)
before connecting the repository.

See [private GitHub source builds](architecture/private-repository-builds.md),
[authentication and trust surfaces](api-and-trust.md), and the
[customer AWS connection guide](customer-aws-connection.md) for implementation detail.
