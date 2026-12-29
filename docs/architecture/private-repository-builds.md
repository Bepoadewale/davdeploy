# Private GitHub source builds

DavDeploy can read an authorized private GitHub repository through the configured GitHub App. The customer installs the app for the repositories they choose to expose; the build path requests a GitHub installation token restricted to one repository and the `contents:read` permission.

Repository analysis resolves the selected branch to a full commit SHA and reads a bounded set of root-level manifests. A plan records that SHA. The builder checks out the same SHA and fails if the checkout differs. A later branch update therefore cannot silently change the source attached to an approved plan.

The token is short-lived and exists only for the build request. It is not written to DavDeploy's durable run evidence or customer database. Filtered clones need authentication both while cloning and while checking out the pinned commit. The builders clear the token from the process environment immediately after checkout and before packaging or artifact upload. For CodeBuild-backed paths, the token is supplied as a temporary build environment override. Access to build metadata is limited to DavDeploy's control-plane roles; operators with CodeBuild build-inspection access may be able to inspect build overrides. Do not grant that access to customers or general-purpose roles.

Supported build inputs are currently:

- a root `Dockerfile` for the isolated container image builder;
- a root `index.py` for the Python 3.12 Lambda packager, which checks the `index.handler` entry point while packaging;
- a root `index.html` for static-site publishing; or
- a root `package.json` with a `build` script for the static-site builder.

Compatibility discovery checks layout and selected manifests without running customer code. The isolated builder performs its own validation. Nested monorepos, non-GitHub providers, and other runtimes are not supported by this path. Public repositories use the same immutable-commit check without an installation token.

Private source reads and builds are separate from cloud authorization: GitHub access cannot approve a plan, grant AWS permissions, or execute a customer deployment. Customers still review the exact plan and authorize its supported lifecycle separately.
