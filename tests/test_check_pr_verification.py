from scripts.check_pr_verification import verification_report_errors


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

