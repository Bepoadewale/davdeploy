# Lambda environment capacity follow-up

The protected plan run after Release 1 PR #971 failed while Terraform evaluated an `aws_lambda_function`. The safe summary did not expose a specific diagnostic. Read-only comparison found the deployed API Lambda environment at 3,944 JSON bytes. Release 4 adds two export-bucket settings to the desired Lambda environment; using the configured bucket name and account ID, the resulting Terraform-encoded environment is estimated at 4,107 bytes, beyond the 4,000-byte precondition.

The existing SSM runtime configuration is loaded before the API and worker modules read settings. It currently uses 1,337 bytes; moving the two non-secret export settings there is estimated at 1,490 bytes, below the SSM Standard 4,096-byte limit.

No customer workload or Terraform apply was run in the failed plan. The corresponding versioned Lambda release packages were uploaded to S3 before Terraform planning failed.
