"""Classify Terraform plan diagnostics without printing their contents."""

from __future__ import annotations

import re
import sys
from pathlib import Path

MAX_DIAGNOSTIC_BYTES = 1024 * 1024

# The output vocabulary is deliberately fixed. These patterns only select a
# category; no matching text, provider response, address, or value is emitted.
DIAGNOSTIC_CATEGORIES = (
    (
        "aws_authorization_failure",
        re.compile(r"access.?denied|not authorized|unauthorizedoperation|forbidden", re.IGNORECASE),
    ),
    (
        "aws_throttling",
        re.compile(
            r"throttl(?:e|ed|ing)|requestlimitexceeded|too many requests|rate exceeded",
            re.IGNORECASE,
        ),
    ),
    (
        "aws_resource_not_found",
        re.compile(r"resourcenotfound|nosuchentity|not found|could not be found", re.IGNORECASE),
    ),
    (
        "aws_validation_failure",
        re.compile(r"validationexception|invalidparameter|invalidparametercombination", re.IGNORECASE),
    ),
    (
        "network_or_timeout",
        re.compile(
            r"deadline exceeded|timed? out|timeout|connection reset|connection refused|no such host",
            re.IGNORECASE,
        ),
    ),
    (
        "terraform_configuration_error",
        re.compile(
            r"invalid index|unsupported attribute|no declaration|inconsistent conditional result",
            re.IGNORECASE,
        ),
    ),
    (
        "terraform_provider_failure",
        re.compile(
            r"plugin did not respond|provider produced inconsistent|plugin crashed",
            re.IGNORECASE,
        ),
    ),
)


def classify_diagnostic_categories(diagnostics: str) -> tuple[str, ...]:
    """Return only fixed categories that match an otherwise private diagnostic."""
    categories = tuple(
        category for category, pattern in DIAGNOSTIC_CATEGORIES if pattern.search(diagnostics)
    )
    return categories or ("terraform_plan_unknown_failure",)


def summarize_file(path: Path) -> str:
    with path.open("rb") as diagnostic_file:
        raw = diagnostic_file.read(MAX_DIAGNOSTIC_BYTES)
    diagnostics = raw.decode("utf-8", errors="replace")
    categories = ",".join(classify_diagnostic_categories(diagnostics))
    suffix = ",diagnostic_truncated=true" if len(raw) == MAX_DIAGNOSTIC_BYTES else ""
    return (
        f"Terraform plan failed; diagnostic_categories={categories}{suffix}. "
        "Raw diagnostic text suppressed."
    )


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: summarize_terraform_failure.py <diagnostic-file>", file=sys.stderr)
        return 2
    try:
        summary = summarize_file(Path(sys.argv[1]))
    except OSError:
        print(
            "Terraform plan failed; diagnostic_categories=terraform_plan_unknown_failure; "
            "raw diagnostic text suppressed.",
            file=sys.stderr,
        )
        return 0
    print(summary, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
