# Nova observed-permission contracts

One JSON file per certified workload shape. Each lists every IAM action a
certification apply (and teardown) session actually used, recorded from
CloudTrail by `scripts/nova_observed_permissions.py`, including calls AWS
services made on the session's behalf (`via`). `tests/test_nova_permission_contract.py`
fails if the current role ceiling or session scope stops allowing any of them.
