# test963 — Release 2 source compatibility before packaging

Date: 2026-12-30
Execution type: real AWS isolated source-artifact packaging attempt; no customer workload execution
Customer repository: [Bepoadewale/fitness-backend](https://github.com/Bepoadewale/fitness-backend)
Commit: `319008b2a4f2a62d0cff34e57194725a37a3f3b5`
AWS account: DavDeploy control-plane account; identifier omitted from public evidence
AWS region: `us-east-1`

## Resources created

- Cloud execution run record: `b377ffa0-c578-4c37-83f7-627e1ec5dedd`.
- One isolated CodeBuild source-packaging run was started and failed during layout validation.
- No customer workload resources were created or changed. No customer Terraform plan or apply ran.

## Commands executed

- `davdeploy list-customer-reviews --state SUBMITTED` — confirmed the project had 114 submitted
  revisions, all for the same `fitness-backend` repository.
- `davdeploy lifecycle-status --project-id 357113d3-69c9-4604-a7e5-6a82c42dc6ae --revision-id a69cdf7a-d61a-43cf-95e8-7b499cb9c8eb` — excluded that prior failed revision from reuse.
- `davdeploy get-revision --revision-id 295f6ca4-55c3-45f2-9f47-f37f2af5ba69` — confirmed a fresh submitted revision, selected profile `aws-lambda-api`, repository `fitness-backend`, and source commit below.
- `davdeploy create-customer-cloud-run` for revision `295f6ca4-55c3-45f2-9f47-f37f2af5ba69` — created the isolated artifact-build request.
- `davdeploy queue-customer-cloud-run` for run `b377ffa0-c578-4c37-83f7-627e1ec5dedd` — queued one source package build.
- `davdeploy get-customer-cloud-run-evidence` — observed `FAILED` with: `Pinned repository must contain a regular root index.py entrypoint.`
- Read-only GitHub tree inspection confirmed the repository has root `app.py`, `requirements.txt` and no root `index.py` or `Dockerfile`.

## Observed result

The plan selected Lambda, whose isolated packager requires a regular root `index.py` entrypoint.
The repository's root `app.py` does not satisfy that contract. The build failed before Nova
proposal generation and did not create customer infrastructure. This exposes a compatibility
check gap for legacy submitted revisions: the selected layout must be checked before CodeBuild.

## Teardown

The CodeBuild run finished in `FAILED`; no customer resources require Terraform teardown. The
control-plane execution record and failure evidence remain under their normal retention policy.

## Final boundary

No Nova proposal or customer plan was generated, approved, applied or destroyed. The source build
may incur control-plane packaging charges. Do not retry this revision or build another revision
against the same unsupported Lambda layout.
