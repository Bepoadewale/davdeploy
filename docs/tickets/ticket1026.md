# ticket1026: live evidence for #1018–#1025

PR: #1026
Branch: live-evidence-1018-1025

## Problem / goal
The test files for #1018–#1025 left their live results for after release. This PR records those results.

## Current repo state
- Each of docs/test/test1018.md–test1025.md ends before its live results.

## Research / references used
- Apply runs 53159844703, 53163149195, 53165905592, 53167573359 and 53168353497.
- The live AWS and API checks quoted in each file.

## Work planned for the PR
- Append a "Live verification" section to each file.

## Acceptance criteria
- Each file records what was observed live, including the failures and their fixes.

## Acceptance status
Met.

## Tests / validation performed
- Docs only.

## Evidence files produced
- docs/test/test1026.md.

## Boundaries
- No code or infrastructure changes.

## Follow-up work
- None.
