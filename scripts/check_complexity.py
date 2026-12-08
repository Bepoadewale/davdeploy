"""Complexity ratchet: no new function over the limit, and no listed function may grow.

Existing functions above the limit are recorded in ``scripts/complexity_baseline.json`` with
their current McCabe complexity. The check fails when a function not in the baseline exceeds
the limit, or when a baselined function becomes more complex. Functions are keyed by name, not
file, so moving a function between modules does not need a baseline change; when two functions
share a name, the baseline keeps the higher value.

    python scripts/check_complexity.py            # report and enforce
    python scripts/check_complexity.py --update   # rewrite the baseline after reducing complexity
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "scripts" / "complexity_baseline.json"
LIMIT = 15
PATHS = ("apps/api/src", "scripts")
MESSAGE = re.compile(r"^`(?P<name>[^`]+)` is too complex \((?P<score>\d+) > \d+\)$")


def measure() -> dict[str, int]:
    """Return the highest McCabe complexity per function name, for functions over LIMIT."""
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            *PATHS,
            "--select",
            "C901",
            "--config",
            f"lint.mccabe.max-complexity = {LIMIT}",
            "--output-format",
            "json",
            "--exit-zero",
            "--quiet",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    scores: dict[str, int] = {}
    for finding in json.loads(result.stdout or "[]"):
        match = MESSAGE.match(finding["message"])
        if match is None:
            raise SystemExit(f"unrecognised ruff C901 message: {finding['message']}")
        name, score = match["name"], int(match["score"])
        scores[name] = max(score, scores.get(name, 0))
    return scores


def compare(current: dict[str, int], baseline: dict[str, int]) -> tuple[list[str], list[str]]:
    """Return (regressions, improvements) of current scores against the baseline."""
    regressions = []
    improvements = []
    for name, score in sorted(current.items()):
        allowed = baseline.get(name)
        if allowed is None:
            regressions.append(f"{name}: complexity {score} is over the limit of {LIMIT}")
        elif score > allowed:
            regressions.append(f"{name}: complexity grew from {allowed} to {score}")
        elif score < allowed:
            improvements.append(f"{name}: {allowed} -> {score}")
    for name, allowed in sorted(baseline.items()):
        if name not in current:
            improvements.append(f"{name}: {allowed} -> at or under {LIMIT}")
    return regressions, improvements


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--update", action="store_true", help="rewrite the baseline")
    args = parser.parse_args(argv)

    current = measure()
    if args.update:
        BASELINE.write_text(json.dumps(dict(sorted(current.items())), indent=2) + "\n")
        print(f"Wrote {len(current)} functions over complexity {LIMIT} to {BASELINE.name}.")
        return 0

    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    regressions, improvements = compare(current, baseline)
    top = sorted(current.items(), key=lambda item: item[1], reverse=True)[:5]
    print(
        f"Complexity: {len(current)} functions over {LIMIT} "
        f"(baseline {len(baseline)}). Highest: "
        + ", ".join(f"{name} {score}" for name, score in top)
    )
    if improvements:
        print("Reduced since the baseline (run with --update to lock in):")
        print("\n".join(f"  {line}" for line in improvements))
    if regressions:
        print("ERROR: complexity ratchet failed. Split the function or simplify it:", file=sys.stderr)
        print("\n".join(f"  {line}" for line in regressions), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
