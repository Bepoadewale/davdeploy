# Release 4 — isolated database restore evidence

Updated: 2026-12-31

The isolated control-plane Aurora PostgreSQL point-in-time restore completed. The restored cluster and private instance are available, encrypted, and have a matching integrity fingerprint against the source. The drill measured a 193-second recovery-point lag and a 1,409-second end-to-end restore-and-verification time. These are observed results for one drill, not service guarantees.

The tagged restore cluster and instance remain in AWS pending owner-approved cleanup. No customer workload was changed.

Detailed execution evidence is in [test978](../test/test978.md).

This completes the B9 restore experiment only. Interrupted deployment recovery, customer export/deletion, customer access revocation, actionable incident routing, and the associated Release 4 customer lifecycle exits remain open until separately demonstrated.
