#!/usr/bin/env python3
"""Record a certification run's observed AWS calls as a permission contract.

Usage:
  scripts/nova_observed_permissions.py <shape> <apply-session-name> <start-iso> <end-iso>

Reads CloudTrail management events in the run's window (with the caller's
AWS credentials), keeps the named apply session's calls, including calls AWS
services made on its behalf, and writes contracts/nova-permissions/<shape>.json.
An existing contract for the shape is merged (calls and sources are unioned),
so a run that resumed after a partial apply adds to, never replaces, the
calls recorded earlier. Run it after a certification apply and its teardown so both are covered;
`pytest tests/test_nova_permission_contract.py` then checks the contract
against the current role ceiling and session scope.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

import boto3

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api" / "src"))

from davdeploy.nova_permission_contract import (
    CONTRACT_DIRECTORY,
    ObservedCall,
    contract_document,
    observed_calls,
)


def _events(start: datetime, end: datetime) -> list[dict]:
    client = boto3.client("cloudtrail")
    events: list[dict] = []
    for page in client.get_paginator("lookup_events").paginate(StartTime=start, EndTime=end):
        events.extend(json.loads(item["CloudTrailEvent"]) for item in page.get("Events", []))
    return events


def main(argv: list[str]) -> int:
    if len(argv) != 5:
        sys.stderr.write(__doc__ or "")
        return 2
    shape, session, start, end = argv[1:]
    calls = observed_calls(_events(datetime.fromisoformat(start), datetime.fromisoformat(end)), session)
    if not calls:
        sys.stderr.write("no CloudTrail events for that session in that window\n")
        return 1
    path = CONTRACT_DIRECTORY / f"{shape}.json"
    source = f"CloudTrail {session} {start}..{end}"
    if path.exists():
        existing = json.loads(path.read_text())
        calls = sorted(
            {*calls, *(ObservedCall(item["action"], item["via"]) for item in existing["calls"])},
            key=lambda call: (call.action, call.via),
        )
        source = "; ".join(sorted({*existing["source"].split("; "), source}))
    document = contract_document(shape, calls, source=source)
    CONTRACT_DIRECTORY.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2) + "\n")
    print(f"wrote {path} with {len(calls)} observed calls")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
