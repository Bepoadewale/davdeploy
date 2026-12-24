#!/usr/bin/env python3
"""Merge one protected control-plane apply's observed AWS calls into its contract.

Usage:
  scripts/control_plane_observed_permissions.py <github-run-id>

Reads the run's start and end times with `gh`, then CloudTrail management
events in that window for the `davdeploy-terraform-apply-github` role, and
merges every distinct (action, via) call into
contracts/control-plane-permissions/serverless-control-plane-apply.json.
Existing `granted_by` notes are kept. `pytest tests/test_control_plane_permission_contract.py`
then checks the contract against the apply role's bootstrap policies.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import boto3

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api" / "src"))

from davdeploy.control_plane_permission_contract import (
    CONTRACT_DIRECTORY,
    CONTRACT_VERSION,
    observed_role_calls,
)

NAME = "serverless-control-plane-apply"


def _window(run_id: str) -> tuple[datetime, datetime]:
    raw = subprocess.run(
        ["gh", "run", "view", run_id, "-R", "Bepoadewale/davdeploy", "--json", "createdAt,updatedAt,conclusion"],
        check=True, capture_output=True, text=True,
    ).stdout
    run = json.loads(raw)
    if run.get("conclusion") != "success":
        raise SystemExit("record only successful protected applies")
    start = datetime.fromisoformat(run["createdAt"]) - timedelta(seconds=30)
    end = datetime.fromisoformat(run["updatedAt"]) + timedelta(seconds=30)
    return start, end


def main(argv: list[str]) -> int:
    if len(argv) != 2 or not argv[1].isdecimal():
        sys.stderr.write(__doc__ or "")
        return 2
    start, end = _window(argv[1])
    events = []
    for page in boto3.client("cloudtrail").get_paginator("lookup_events").paginate(StartTime=start, EndTime=end):
        events.extend(json.loads(item["CloudTrailEvent"]) for item in page.get("Events", []))
    calls = observed_role_calls(events)
    if not calls:
        sys.stderr.write("no apply-role CloudTrail events in that run's window\n")
        return 1
    path = CONTRACT_DIRECTORY / f"{NAME}.json"
    existing = json.loads(path.read_text()) if path.exists() else {"calls": [], "sources": []}
    merged = {(call["action"], call["via"]): call for call in existing["calls"]}
    for call in calls:
        merged.setdefault((call.action, call.via), {"action": call.action, "via": call.via})
    document = {
        "contract_version": CONTRACT_VERSION,
        "name": NAME,
        "sources": sorted(set(existing.get("sources", [])) | {f"github-run:{argv[1]}"}),
        "calls": [merged[key] for key in sorted(merged)],
    }
    CONTRACT_DIRECTORY.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2) + "\n")
    print(f"wrote {path}: {len(document['calls'])} calls ({len(calls)} from run {argv[1]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
