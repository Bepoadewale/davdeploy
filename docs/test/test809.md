# test809 — fix: name ec2, ecr and ecs explicitly in the apply-role ceiling deny

Date: 2026-12-25

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `7ac4a27ae484bfa74ea7ec9db98e570fff1f8d16` (merge of `fix/apply-role-ceiling-vendor-wildcard` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #809's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 2809 passed.
- `make lint`: passed. `pyright`: 0 errors.
- Inline ceiling size: 10,208 bytes for the live connection, 10,216 at the 40-character maximum (limit 10,240).
- **Access Analyzer `validate-policy`:**
  - Container policy: no findings.
  - Inline ceiling: only `apigateway:TagResource`/`UntagResource` INVALID_ACTION, which is unchanged from v11 and accepted by IAM.

## Observed result

```
NovaApplyRole  Resource handler returned message: "Action vendors (e.g., aws, ec2, etc.) must not contain wildcards. (Service: Iam, Status Code: 400 ...)"
UPDATE_ROLLBACK_COMPLETE
```

## Teardown

No teardown recorded in the PR.

## Final boundary

The stack update with the corrected template runs after this merge.
