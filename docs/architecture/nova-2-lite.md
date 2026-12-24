# Amazon Nova 2 Lite

**Implemented, disabled by default.** davdeploy can use Amazon Nova 2 Lite
through the Amazon Bedrock Converse API to interpret a customer request into a
typed workload proposal. Local development and CI continue to use the explicitly
labelled fixture unless Bedrock is selected.

## Authority boundary

Nova may interpret requirements and propose values. It cannot approve a plan,
evaluate OPA policy, calculate the immutable plan digest, invoke Terraform, run a
shell, or mutate a customer cloud. Pydantic validation, deterministic planning,
policy, human approval, and the bounded runner remain independent.

The current Nova 2 Lite Bedrock model card marks native structured outputs as
unsupported. davdeploy therefore sends a JSON schema with the request and
accepts only a plain JSON object or that object inside one exact `json` code
fence. It rejects surrounding prose and non-object JSON, validates the decoded
object locally, permits one bounded JSON-format repair attempt per structured
request, and fails closed if the response remains invalid. The hosted product
service runs Terraform proposal generation with 5 semantic attempts, the
generator's maximum of 5, under a 120-second total deadline. It sends only
sanitized schema error codes and allowlisted field paths in the repair request.
It does not claim provider-enforced schema compliance.

Do not raise these limits without hosted evidence that more attempts recover
runs. PR #625 raised the hosted limit from 4 to 5 after one failed run. The
hosted run corpus (below) shows no run producing a validated proposal at any
attempt count, and every run since prompt v79 used all five attempts.
`tests/test_documented_limits.py` fails if these numbers and the code disagree.

## Configuration

Set these on the API runtime through its secret/configuration system:

```text
DAVDEPLOY_MODEL_PROVIDER=bedrock
DAVDEPLOY_MODEL_FALLBACK=disabled
DAVDEPLOY_BEDROCK_REGION=us-east-1
DAVDEPLOY_BEDROCK_MODEL_ID=us.amazon.nova-2-lite-v1:0
DAVDEPLOY_MODEL_DATA_POLICY=bedrock-no-training
DAVDEPLOY_MODEL_MAX_OUTPUT_TOKENS=2000
DAVDEPLOY_MODEL_TIMEOUT_SECONDS=60
DAVDEPLOY_INTENT_SCHEMA_REPAIR_ATTEMPTS=1
```

The AWS SDK credential chain is the only credential mechanism. App Runner uses
its runtime role. No AWS access key belongs in repository configuration.

`enable_nova_model=true` in the App Runner runtime Terraform contract adds only
`bedrock:InvokeModel` for the selected Nova 2 Lite geographic inference profile
and permits its Nova 2 Lite foundation model only when Bedrock evaluates it
through that exact profile. The default is `false`, so applying the existing
runtime contract cannot silently begin sending customer data to a model.

The `us.` inference profile can route within the US geography. A different
geographic profile requires an explicit configuration and residency review.

## Evidence and failure behavior

Each successful call records the provider, model, prompt version, input digest,
data policy, token usage, latency, finish reason, provider request ID, output
digest, and validation result. Raw prompts and model output are not copied into
audit metadata. The workload intent continues to retain the customer's original
request as existing product data.

The Bedrock SDK does not retry transport calls; each request's connect and read
timeouts share the caller's remaining deadline. The JSON repair uses that same
deadline. Terraform semantic repair uses separate, uniquely identified model
requests, and aggregates token usage, known cost, latency, retry count and
digest-only evidence across them. If generation fails, ProductService persists
the safe aggregate usage/evidence before returning a redacted error. Content
filtering, timeouts, incomplete output, digest mismatches, and repeated schema
failures fail closed. Terraform proposal generation bypasses fixture fallback
even if a fallback gateway is configured; fixture output is never accepted as a
repaired Bedrock proposal. Fixture fallback elsewhere is available only when
`DAVDEPLOY_MODEL_FALLBACK=fixture` is explicitly set; its response remains
labelled `SIMULATED` and never masquerades as Nova evidence.

Pricing estimates remain unset unless both current per-million-token rates and a
catalog version are configured. This prevents stale model-memory pricing from
being presented as an AWS charge.

The serverless control plane sets them from Terraform variables read from the
AWS Price List (AmazonBedrock, us-east-1, publication `20261204184017`):
$0.33 per million input tokens (`USE1-Nova2.0Lite-input-tokens`) and $2.75 per
million output tokens (`USE1-Nova2.0Lite-output-tokens`). These are the
standard on-demand regional rates that apply to the `us.` geographic profile,
not the lower global-profile rates. When AWS publishes new prices, update
`nova_input_price_per_million_usd`, `nova_output_price_per_million_usd` and
`nova_pricing_catalog_version` together. Costs are estimates, not an AWS bill.

## Success rate and cost per prompt version

`GET /api/v1/usage/model-generations` groups the workspace's plan generation
runs by prompt version. It counts both prompt families: free-form Terraform
generation (`terraform-nova2-contract-vN`) and bounded blueprint selection
(`nova-blueprint-selection-vN`), which hosted plans have used since PR #678. For each version it reports runs, successes,
failures, success rate, mean attempts, tokens and estimated cost. The cost of a
run covers every attempt in it, and cost per successful plan divides all spend
for that version, failed runs included, by the number of validated proposals.
Runs recorded before token prices were configured, or before token counts were
added to the usage record, are flagged `cost_complete: false` or
`tokens_complete: false` rather than counted as free.

## Hosted run corpus

`tests/fixtures/nova_hosted_runs.json` records every hosted generation run
whose evidence in `docs/test/` or `docs/tickets/` names the run ID, one full
prompt version of either family, and its outcome. A run counts as failed when
its evidence states a failure, and as succeeded when it says "validated
proposal" and states no failure. `scripts/nova_run_corpus.py`
builds it from those files; values the prose does not state unambiguously are
null. `python scripts/nova_run_corpus.py --report` prints runs, successes, mean
attempts, tokens and estimated cost per prompt version.

As of PR #699 the corpus holds 34 runs, one each for prompt versions v10 to
v113. None produced a validated proposal. Since v79 every run used all five
attempts, at roughly $0.05 to $0.06 of estimated model cost per run.

`tests/test_nova_hosted_runs.py` replays the corpus against the current code:
the fixture must match the evidence files, every recorded value must appear in
its source, and every recorded failure class must still survive feedback
sanitizing, so a prompt or validator change cannot silently stop reporting a
failure seen in hosted runs. After recording a new hosted run, run
`python scripts/nova_run_corpus.py --update`.

Two numbering schemes appear in tickets and evidence. Release labels such as
"v116" in PR titles and branch names count control-plane releases. Prompt
versions (`terraform-nova2-contract-vN`, the `NOVA_TERRAFORM_PROMPT_VERSION`
constant) count prompt contracts, and are what the corpus and report use. For
example, release v114 ran prompt v112. Name both when recording a hosted run.

## Activation gate

Before enabling Nova for a tenant:

1. confirm Bedrock access and the geographic processing boundary;
2. set a reviewed pricing catalog version and budget alarms;
3. run the offline intent benchmark plus an authorized, capped live evaluation;
4. review prompt-injection, unsupported-request, and schema-failure results;
5. enable a small tenant allowlist before a wider rollout.

PR #81 completed a capped live integration evaluation in the pilot account:
two fixed synthetic cases passed with 700 combined billed tokens and no retained
prompt or response content. This satisfies the basic transport and response-
shape check only. The broader benchmark, current pricing catalog and tenant
allowlist gates remain required before customer activation.

References:

- [Nova 2 Lite model card](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-nova-2-lite.html)
- [Nova 2 Converse API](https://docs.aws.amazon.com/nova/latest/nova2-userguide/using-converse-api.html)
- [Geographic cross-Region inference](https://docs.aws.amazon.com/bedrock/latest/userguide/geographic-cross-region-inference.html)
