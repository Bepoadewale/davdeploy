#!/usr/bin/env python3
"""Print aggregate pilot milestones; never emits workspace or user identifiers."""

from __future__ import annotations

import argparse
import json

from davdeploy.customer_outcomes import customer_outcomes
from davdeploy.db import SessionLocal


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=90, help="reporting window (1 to 3650 days)")
    args = parser.parse_args()
    with SessionLocal() as db:
        report = customer_outcomes(db, days=args.days)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
