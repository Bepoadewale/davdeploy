# Lambda environment capacity follow-up

## Finding

The protected plan after Release 1 PR #971 failed while evaluating an `aws_lambda_function`. The deployed API Lambda environment measured 3,944 compact JSON bytes. Putting the two new customer-export settings there was estimated at 4,107 bytes, above the 4,000-byte guard. The existing SSM runtime configuration was 1,337 bytes; with those settings it was estimated at 1,490 bytes, below the SSM Standard 4,096-byte limit.

## Resolution and deployment evidence

PR [#972](https://github.com/Bepoadewale/davdeploy/pull/972) moved the non-secret export bucket name and owner settings to the existing fail-closed SSM runtime configuration. The API and worker load it before importing application modules. The Lambda environment-size guard remains in place.

The fix is present in the successful protected release of descendant commit `a9896d0df0f3ad25a74d6172cb2c18c96480651c`:

- Protected Terraform plan [52891661191](https://github.com/Bepoadewale/davdeploy/actions/runs/52891661191) passed with 10 updates, zero additions, and zero destroys.
- Exact saved-plan apply [52892170534](https://github.com/Bepoadewale/davdeploy/actions/runs/52892170534) passed.
- Post-deploy read-only environment canary [52894830050](https://github.com/Bepoadewale/davdeploy/actions/runs/52894830050) passed.

The capacity issue is resolved and deployed. The later customer smoke was denied by the expired workspace trial before plan generation; that separate billing gate is documented in [test977](../test/test977.md). No customer workload was approved or applied.

## Boundary

Keep credentials and secrets out of the plaintext SSM runtime configuration. Do not raise or remove the Lambda environment-size precondition.
