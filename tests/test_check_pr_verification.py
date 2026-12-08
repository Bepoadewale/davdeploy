import pytest

from scripts import check_doc_conventions
from scripts.check_pr_verification import main, verification_report_errors


def test_verification_report_requires_all_sections():
    assert verification_report_errors("## What changed\n") == [
        "add a '## Verification report' section"
    ]


def test_verification_report_rejects_empty_and_template_placeholders():
    body = """## Verification report

### Commands and outcomes
<!-- List commands here. -->

### Relevant logs
TBD

### Unverified behavior
   
"""

    assert verification_report_errors(body) == [
        "fill in the '### Commands and outcomes' subsection",
        "fill in the '### Relevant logs' subsection",
        "fill in the '### Unverified behavior' subsection",
    ]


def test_verification_report_requires_a_command_with_an_outcome():
    body = """## Verification report

### Commands and outcomes
None.

### Relevant logs
None; all checks passed.

### Unverified behavior
None.
"""

    assert verification_report_errors(body) == [
        "list at least one validation command and result"
    ]


def test_verification_report_accepts_commands_logs_and_explicit_none():
    body = """## Verification report

### Commands and outcomes
- `make lint && make test` — passed in GitHub Actions run 123.

### Relevant logs
https://github.com/example/repo/actions/runs/123

### Unverified behavior
None; no user-facing changes were made.
"""

    assert verification_report_errors(body) == []



def test_only_dependabot_prs_skip_the_verification_report(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("PR_BODY", "Bumps a dependency.")
    monkeypatch.setenv("PR_AUTHOR", "dependabot[bot]")
    assert main() == 0
    monkeypatch.setenv("PR_AUTHOR", "someone-else")
    assert main() == 1


def test_only_dependabot_prs_skip_the_pr_numbered_ticket(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_PR_NUMBER", "999999")
    monkeypatch.setenv("PR_AUTHOR", "dependabot[bot]")
    check_doc_conventions.validate_ticket_files()
    monkeypatch.setenv("PR_AUTHOR", "dependabot")
    with pytest.raises(SystemExit):
        check_doc_conventions.validate_ticket_files()
