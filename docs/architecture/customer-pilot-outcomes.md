# Customer pilot outcome reporting

DavDeploy measures four aggregate outcomes for a pilot: workspace onboarding, first healthy
deployment, repeat healthy deployment, and support load. The report uses the existing audit,
cloud-execution and support-ticket records; it does not copy prompts, source URLs, user identifiers,
ticket bodies, account IDs or workspace IDs into an analytics store.

Run the report from an environment with the control-plane database configuration:

```bash
uv run python scripts/report-customer-pilot-outcomes.py --days 90
```

The output contains counts only:

- `workspaces_onboarded`: distinct workspaces with a recorded identity-onboarding event in the period.
- `workspaces_with_healthy_deployment`: workspaces with at least one healthy cloud execution in the period.
- `workspaces_with_repeat_healthy_deployment`: workspaces with two or more healthy executions in the period.
- `healthy_deployments`: healthy executions in the period.
- `support_requests` and `support_requests_by_state`: support-ticket counts for the same period.

The report is an operational snapshot, not a billing metric, customer-level export, or claim of a
representative sample. Small counts can identify a pilot participant by inference; share the report
only with people who need it to operate the pilot. No event is sent to a third-party analytics
service.

## Contextual support references

The plan page can link a customer to workspace settings with a generated deployment-run reference.
The support API accepts only known run types and checks that the referenced run belongs to the
authenticated workspace before adding its opaque ID to the support request and audit record. An
invalid or cross-workspace reference is denied without disclosing whether the run exists elsewhere.
The support message remains customer-provided text; customers must not include credentials or
production data.
