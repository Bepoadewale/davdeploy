# ticket802: a PostgreSQL deployment can be updated in place

PR: https://github.com/Bepoadewale/davdeploy/pull/802
Branch: `fix/postgres-metadata-update-allowed`

## Problem / goal

The first healthy PostgreSQL deploy could not be updated. The update plan changes only tags on every resource, plus the cluster's revision-specific `final_snapshot_identifier`, yet it was `PLAN_POLICY_DENIED` with:

- `isolated_aurora_network_not_new`
- `iam_secret_grant_role_must_be_new`
- `database_publicly_accessible`, because the private-instance proof required `create`
- `isolated_aurora_network_invalid`, because an existing VPC reads `ipv6_netmask_length` back as `0`
- pricing `aurora_configuration_unpriced`, because an existing cluster reads back its managed key ARN, `storage_type ""` and `global_cluster_identifier ""`

## Current repo state

`main` at `d3352b0` (PR #801).

## Research / references used

- Update plan build `14927701` (`PLAN_POLICY_DENIED`).
- Replayed locally against the live state: 16 updates, each limited to `tags`/`tags_all`, plus `final_snapshot_identifier` on the cluster.

## Work planned for the PR

- `_is_created_or_metadata_only`: a create, or a no-op or in-place update whose changes are limited to `tags`, `tags_all` and `final_snapshot_identifier`, with every value known. The network-newness check, the private-instance proof and the secret-grant role rule all use it. Every other safety check still runs on the planned values.
- VPC: `ipv6_netmask_length` of `0` (an integer, not a bool) means no IPv6.
- Pricing: for an existing cluster only, with values unchanged:
  - An unconfigured KMS key's read-back AWS key ARN is the managed default.
  - `storage_type ""`, when unset or configured exactly `aurora`, means Standard storage.
  - `global_cluster_identifier ""` means none.

## Acceptance criteria

- [x] The replay of the hosted update leaves only the `sensitive_change_requires_review` review.
- [x] Pricing is COMPLETE.
- [x] Any other network or role change is still denied, and so is unknown metadata.
- [x] A configured key, and I/O-optimized storage, still go unpriced.
- [x] Four new tests fail without the fix.
- [x] Suite, lint and pyright pass.

## Acceptance status

Met locally. The hosted update follows the deploy.

## Tests / validation performed

`pytest`: 2,775 passed.

## Evidence files produced

None.

## Boundaries

Metadata-only updates only. Any other change to the isolated network, the cluster or the grant role still needs a new deployment.

## Follow-up work

Finish the PostgreSQL certification cycle (update, then teardown).
