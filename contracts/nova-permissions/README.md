# Nova observed-permission contracts

One JSON file per certified workload shape. Each lists every IAM action a
certification apply (and teardown) session actually used, recorded from
CloudTrail by `scripts/nova_observed_permissions.py`, including calls AWS
services made on the session's behalf (`via`). `tests/test_nova_permission_contract.py`
fails if the current role ceiling or session scope stops allowing any of them.

## Certifying a workload shape

1. Create: run a hosted plan, permission preflight, approval and protected apply
   of the blueprint on the certification account. Gate 5 health probes run
   with the separate one-API health session.
2. Update: request a plan for the same revision after the apply. It must pass
   the plan policy (refresh values such as ARNs instead of names included),
   and apply as an update or a no-op.
3. Cleanup: request `mode: "destroy"`, approve only if it deletes exactly the
   recorded resources, apply, and require teardown status `DESTROYED_VERIFIED`.
4. Record each session's calls with
   `scripts/nova_observed_permissions.py <apply-run-id>`. The recorder merges
   them into this shape's contract, and the test then holds the ceiling and the
   session scope to them.
