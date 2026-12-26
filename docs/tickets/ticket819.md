# ticket819: build customer static websites in an isolated, credential-free builder

PR: https://github.com/Bepoadewale/davdeploy/pull/819
Branch: `feat/static-site-builder`

## Problem / goal
Static websites are the second new workload type, after the container service.
A customer connects a repository and DavDeploy must package the site itself.
The repository holds either plain HTML, or an npm project whose `build`
script writes a site directory. No customer code may ever run with a DavDeploy
or customer credential.

## Current repo state
- The planner already offers the `aws-s3-cloudfront-static` profile.
- Packaging exists for Lambda zips (customer executor) and container images
  (isolated image builder, PR #811). Nothing packages a site.

## Research / references used
- `nova_container_image_build.py` and its Terraform, the model followed here.
- The user's repositories: `calculator-github-test` (plain HTML at the root)
  and `mindcommons` (`tsc -b && vite build` into `dist`) cover the two shapes.

## Work planned for the PR
**Terraform:** `davdeploy-nova-static-site-build`, a non-privileged CodeBuild
project on Amazon Linux 2023 with Node 22. Its role can only write its own
logs. The builder:
- clones the commit;
- runs `npm ci` (or `npm install`) and `npm run build` when `package.json`
  has a `build` script, then takes the first of `dist`, `build`, `out`,
  `public` or `_site` that holds an `index.html`;
- otherwise takes the repository's files;
- archives regular files (no hidden paths except `.well-known`) and uploads
  them through one presigned URL.

The API gets `StartBuild` and `BatchGetBuilds` on that project only, and
object access for `*/site.tar` only. The completion rule includes the
project.

**`static_site_archive.py`** verifies the untrusted archive:
- regular files only, at safe relative paths, with no duplicates;
- an `index.html` at the root;
- at most 10,000 files, 50 MiB a file and 250 MiB in all.

It hashes every file and computes the manifest digest from paths, digests and
sizes. `publish_site_archive`, used by the apply step in the next PR,
re-verifies the archive against the approved digest. It uploads exactly those
files with fixed content types and caching, removes any other object, and
invalidates CloudFront.

**`nova_static_site_build.py`** sets the run-scoped key, starts the build,
and verifies the single uploaded version. The receipt records `static_site`:
manifest digest, file count, bytes, index digest, and 404 page.

**Routing:**
- `aws-s3-cloudfront-static` revisions package through the site builder (artifact kind `static-site`, `site.tar`).
- Plan-time lookup HEAD-checks the exact version.
- Lambda readers refuse site receipts.

## Acceptance criteria
- A static revision's packaging run starts only the site builder, without a
  customer role, scoped to its own key.
- Unsafe, ambiguous or unservable archives are refused.
- Publishing uploads exactly the approved files.

## Acceptance status
Met in tests. The hosted build is verified after deploy.

## Tests / validation performed
- `tests/test_static_site_build.py` (20 tests) plus a service routing test.
- Full suite: 2890 passed.
- Lint, pyright, openapi-check, terraform-validate.

## Evidence files produced
None.

## Boundaries
- No blueprint yet: planning a static revision is the next PR (S3,
  CloudFront, origin access control, apply scope, plan profile, pricing).
- Builds use public GitHub repositories only, as for the other builders.

## Follow-up work
Static website blueprint, apply scope v14, plan profile v5, health probe and teardown.
