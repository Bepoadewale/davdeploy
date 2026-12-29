# Organization rate limits

Nova plan generation is a paid, organization-scoped operation. The API limits
new plan-generation work to five tokens per minute, with a bucket capacity of
seven tokens for short bursts. Tokens refill continuously at one every twelve
seconds.

The same limit applies to a new plan request, a confirmed-failure retry, and a
re-plan. Replaying an already accepted idempotency key returns the existing
request and does not spend another token. A denied request returns HTTP `429`,
the `organization_rate_limited` error code, the per-minute and burst values,
and a `Retry-After` header in seconds. The browser should show that retry time
and must not turn a throttle response into a deployment failure.

Bucket state is stored in PostgreSQL by organization and policy. An atomic
upsert makes admission consistent across API instances and concurrent
requests. One row is retained for each organization and policy; the row has no
request history and contains no customer workload or credential data. Deleting
an organization removes its bucket row through the foreign-key cascade.

This limit protects model and infrastructure-planning capacity. It is not a
monthly subscription quota or a spend cap. Subscription entitlements and AWS
cost controls are separate controls. The existing IP-based request guard also
remains in place as a general ingress safeguard; it does not replace this
organization-level limit.
