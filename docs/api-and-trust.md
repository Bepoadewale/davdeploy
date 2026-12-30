# API and trust surfaces

The versioned HTTP API is documented interactively at `/docs` and as OpenAPI at
`/openapi.json`. All authenticated product APIs use `/api/v1` and emit
`X-davdeploy-API-Version: v1`.

## Local developer workflow

1. Use local fixture sign-in only in local mode.
2. Create a scoped API credential through `/api/v1/api-credentials`; its token
   is shown once and only its digest is persisted.
3. Revoke a credential through its tenant-scoped delete endpoint.
4. Use `/status`, `/healthz`, `/metrics`, and the self-hosted runbook for
   diagnostic and operational evidence.

## Customer information

The control plane stores workspace identity and membership, project and source references,
planning/approval records, usage information, and customer support requests. The data-lifecycle API
creates audited tenant export/deletion requests, but completion is not automatic: the supported
operator workflow must process and record each request. No automatic data purge is claimed. Do not
submit secrets or production records in workload descriptions or support requests.

The customer-facing [source and build boundary](customer-source-and-build-boundaries.md) describes
the data used by repository analysis and builds. Public product pages describe the current pilot
scope, AWS charges, support contact and service boundaries. Before a paid pilot begins, its written
scope, price, privacy handling and applicable contractual terms must be provided to the customer.

## Security boundary

Bearer-token API use avoids browser-cookie CSRF exposure. CSP, anti-framing,
strict referrer, permissions and optional rate-limit protections are included.
The hosted control plane enforces a broad API Gateway limit and stricter route limits before
email delivery, model work, cloud verification, support-ticket creation, or API credential changes.
It also keeps a per-runtime fallback limit. The fallback is defense in depth only; Gateway limits
are the shared control. Repeated API 401, 403, and 429 responses, Cognito sign-in failures, and
Cognito sign-in throttling notify the operations topic.
