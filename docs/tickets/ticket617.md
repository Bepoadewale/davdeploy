# ticket617 — Nova proposal envelope normalization

PR: pending
Branch: `fix/nova-envelope-feedback-617`

## Problem / goal

The first fresh hosted v71 plan-only run failed proposal validation before CodeBuild. Sanitized diagnostics show a remaining proposal envelope error and a Lambda secret reference outside the fixed supported location. This ticket will capture the bounded source change and hosted evidence; no raw model response or customer workload execution is in scope.
