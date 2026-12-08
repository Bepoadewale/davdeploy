"""Require a concrete verification report in every pull request description."""

from __future__ import annotations

import os
import re
import sys

REQUIRED_SECTIONS = (
    "Commands and outcomes",
    "Relevant logs",
    "Unverified behavior",
)
PLACEHOLDER = re.compile(
    r"^(?:todo|tbd|n/?a|fill(?: this)? in|add (?:commands|links|details)|\[.*\])\.?$",
    re.IGNORECASE,
)
HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)


def _section_body(body: str, title: str) -> str | None:
    heading = re.compile(rf"^###\s+{re.escape(title)}\s*$", re.MULTILINE)
    match = heading.search(body)
    if match is None:
        return None
    next_heading = re.search(r"^#{2,3}\s+", body[match.end() :], re.MULTILINE)
    end = match.end() + next_heading.start() if next_heading else len(body)
    return HTML_COMMENT.sub("", body[match.end() : end]).strip()


def verification_report_errors(body: str) -> list[str]:
    errors: list[str] = []
    if re.search(r"^##\s+Verification report\s*$", body, re.MULTILINE) is None:
        return ["add a '## Verification report' section"]

    for title in REQUIRED_SECTIONS:
        content = _section_body(body, title)
        if content is None:
            errors.append(f"add a '### {title}' subsection")
        elif not content or PLACEHOLDER.fullmatch(content):
            errors.append(f"fill in the '### {title}' subsection")
        elif title == "Commands and outcomes" and not re.search(
            r"^(?:[-*]|\d+\.)\s+.+", content, re.MULTILINE
        ):
            errors.append("list at least one validation command and result")
    return errors


def main() -> int:
    if os.getenv("GITHUB_EVENT_NAME") != "pull_request":
        print("PR verification report check skipped outside pull_request events.")
        return 0

    if os.getenv("PR_AUTHOR") == "dependabot[bot]":
        print("Dependabot update PR: verification report not required.")
        return 0

    errors = verification_report_errors(os.getenv("PR_BODY", ""))
    if errors:
        for error in errors:
            print(f"ERROR: pull request description must {error}.", file=sys.stderr)
        print(
            "Record exact validation commands and outcomes; link relevant logs or "
            "artifacts; state unverified behavior or write 'None'.",
            file=sys.stderr,
        )
        return 1

    print("Pull request verification report is present.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
