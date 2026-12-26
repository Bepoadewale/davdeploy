# ticket822: plan and apply static site revisions with their verified archive

PR: https://github.com/Bepoadewale/davdeploy/pull/822
Branch: `feat/static-site-plan-path`

## Problem / goal
The static website blueprint (PR #821) compiles from verified site facts, but
the hosted plan path does not yet carry them. The verified site build
(PR #819) has to reach the blueprint, the approved manifest, and the apply
workspace. The model must never choose or alter the site.

## Current repo state
- PR #813 does this for container images; Lambda and packaged sites share the source-artifact binding.
- A static site receipt is verified when the build completes and again before planning (`check_bound_static_site`).

## Research / references used
- PR #813's container image plan path, mirrored here for sites.

## Work planned for the PR
- **Evidence:** `static_site_evidence` gives the exact archive identity: build, commit, bucket, key, version, sha256, size, manifest digest and index digest.
- **Blueprint context and selection:**
  - the plan request's verified site becomes `BlueprintContext.static_site`;
  - `required_blueprint` fixes `static-website-v1`;
  - the selection prompt (v6) says what the blueprint serves.
- **Validation:**
  - a static proposal must have its site document and no Lambda;
  - a site document without the blueprint's distribution is refused.
- **Staged input:** only the site's identity is planned; no bytes are staged.
- **Plan runner and manifest:**
  - the runner passes the evidence through;
  - the manifest (v25) carries `static_site` only when the proposal publishes the blueprint's site, with a digest equal to the distribution's;
  - the service recomputes the evidence from the durable staged input and compares it.
- **Apply:**
  - the contract requires the evidence exactly for v25;
  - the workspace restores `customer-site.tar` at the approved version and re-verifies its sha256, size, manifest digest and index digest;
  - a teardown restores nothing.
  - Image and site restores now share one helper.
- **Control plane:** the apply role may read `…/site.tar` as well as `…/image.tar`.

## Acceptance criteria
Each binding step accepts the exact site and refuses any other: a different version, digest, key, size or revision.

## Acceptance status
Met in unit tests. The hosted run waits on plan access and apply scope.

## Tests / validation performed
- `tests/test_static_site_plan_path.py` (15 tests).
- Full suite: 2929 passed.
- Lint, pyright, openapi-check and Terraform validate.

## Evidence files produced
None.

## Boundaries
This PR does not add:
- plan access for the CloudFront types (plan role profile v5);
- the apply scope (v14);
- the site health probe;
- teardown of the distribution, access control and bucket.

## Follow-up work
The items above, then a hosted deploy, update and teardown of calculator-github-test.
