# ticket945: test reports for PRs 806 to 898

PR: #945
Branch: test-reports-806-898

## Problem / goal
`docs/test/` stopped at test678. The 92 merged PRs from #806 to #898 had verification reports in their PR bodies but no `docs/test/testN.md`.

## Current repo state
- Each of those PRs has a ticket and a `## Verification report` in its body.

## Research / references used
- `gh pr view N --json title,body,mergeCommit,mergedAt,headRefName` for each PR.
- `docs/test/README.md` and `scripts/check_doc_conventions.py` for the required markers.

## Work planned for the PR
- One `docs/test/testN.md` per merged PR (#879 was closed unmerged). Each report has:
  - **Sections:** commands, logs and unverified behavior, copied from the PR's verification report.
  - **Header:** the merge commit and date, plus the account, region and customer repository named in the PR.
  - **Execution type:** real AWS execution when the report records live work; otherwise local tests and CI.
- Each report says it was written after the merge and that the PR is the primary record.

## Acceptance criteria
- 92 reports; `scripts/check_doc_conventions.py` passes.

## Acceptance status
Met.

## Tests / validation performed
- `python3 scripts/check_doc_conventions.py`: passed.

## Evidence files produced
- `docs/test/test806.md` to `docs/test/test898.md`.

## Boundaries
- Documentation only. Nothing was re-run; the reports restate what each PR recorded.

## Follow-up work
- None.
