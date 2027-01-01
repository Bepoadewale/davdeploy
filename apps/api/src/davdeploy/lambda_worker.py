"""Bounded SQS-triggered worker entry point.

SQS is the wake-up and retry transport. Durable workflow state and idempotency
remain in the control-plane database.
"""

from __future__ import annotations

from davdeploy.runtime_config import load_runtime_config

load_runtime_config()  # before the application reads its settings

import json
import os
from typing import Any

from davdeploy.customer_builds import POLL_SOURCE
from davdeploy.db import SessionLocal
from davdeploy.service import ProductService

WORKER_QUEUE_METHODS = (
    "run_next_generated_plan_run",
    "run_next_generated_plan_apply_run",
    "run_next_discovery_job",
    "run_next_cloud_execution",
    "run_next_job",
    "run_next_permission_preflight",
    "run_next_push_deployment",
    "run_next_data_lifecycle_export",
    "run_next_data_lifecycle_delete",
)


def handler(event: dict[str, Any], _context: Any) -> dict[str, int]:
    """Reconcile event records, then claim a deliberately small durable backlog."""
    records = event.get("Records") or []
    try:
        maximum_jobs = int(os.getenv("DAVDEPLOY_WORKER_MAX_JOBS_PER_WAKEUP", "5"))
    except ValueError:
        maximum_jobs = 5
    maximum_jobs = min(max(maximum_jobs, 1), 10)
    processed_events = 0
    for record in records:
        with SessionLocal() as db:
            service = ProductService(db)
            body = record.get("body") if isinstance(record, dict) else None
            try:
                message = json.loads(body) if isinstance(body, str) else {}
            except json.JSONDecodeError:
                # A malformed wake-up carries no actionable build identifier. Do not let it
                # repeatedly redrive an otherwise healthy durable worker backlog.
                message = {}
            build_id = ((message.get("detail") or {}).get("build-id")) if isinstance(message, dict) else None
            if build_id and message.get("source") == POLL_SOURCE:
                # A build in a customer's account, read on a delay (customer_builds.py).
                attempt = (message.get("detail") or {}).get("attempt")
                if service.poll_customer_build(str(build_id), attempt if isinstance(attempt, int) else 0):
                    processed_events += 1
            elif build_id:
                reconciled = service.reconcile_cloud_execution_build(str(build_id))
                if not reconciled:
                    reconciled = service.reconcile_generated_plan_build(str(build_id))
                if not reconciled:
                    reconciled = service.reconcile_generated_plan_apply_build(str(build_id))
                if reconciled:
                    processed_events += 1

    processed_jobs = 0
    for _ in range(maximum_jobs):
        claimed = False
        with SessionLocal() as db:
            service = ProductService(db)
            for _ in range(len(WORKER_QUEUE_METHODS)):
                queue_index = service.next_worker_dispatch_queue_index(
                    len(WORKER_QUEUE_METHODS)
                )
                run_next = getattr(service, WORKER_QUEUE_METHODS[queue_index])
                if run_next():
                    processed_jobs += 1
                    claimed = True
                    break
        if not claimed:
            break
    return {
        "records": len(records),
        "processed": processed_events + processed_jobs,
        "processed_jobs": processed_jobs,
    }
