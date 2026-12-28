# Security Model

## The rule

**AI proposes. Policy and approved deterministic systems authorize and execute.**

The browser does not receive cloud, Kubernetes, Terraform, or secret credentials. Local Compose
uses a fixed fixture API. Hosted Lambda uses a deterministic embedded fixture adapter with no
network, shell, Terraform, or cloud authority. Both paths persist only simulated observations.

| Threat | V1 control |
| --- | --- |
| Caller selects a different tenant | All reads/writes are filtered by organisation in the signed principal |
| Caller selects a privileged role | Role comes from the signed local fixture identity, not request headers |
| LLM suggests unsafe execution | Typed schema, small planner catalogue, policy and approval happen before execution |
| Customer plan self-approval | Workspace administrators may self-approve only after submission; the exact digest and `is_self_approval=true` are audited |
| Approved plan changes | Approval stores and verifies the exact plan hash |
| Cross-tenant project access | Service checks organisation ownership |
| Executor becomes a cloud backdoor | Local executor has no shell or cloud capability and only fixed endpoints |

## Planned cloud boundary

The static AWS contract uses private EKS and RDS, ECR immutable images, Secrets Manager references, IRSA, non-root/read-only containers, probes, a PDB and a default-deny NetworkPolicy. An optional future browser route exposes only Console/API/identity paths; Grafana, Tempo, Prometheus, Argo, Kubernetes, databases and secrets remain private.

The existing execution-plan path still requires a distinct operator. Customer-facing infrastructure plan decisions use the newer, separately audited administrator self-approval policy in [Approval RBAC](APPROVAL_RBAC.md). Trusted OIDC/JWKS identity, customer-cloud STS role assumption, External Secrets delivery and network enforcement are roadmap execution work. The contracts do not prove those controls in AWS.

## Adversarial checks

`tests/test_adversarial_api.py` attacks the real HTTP app, and the tests named below cover the rest:

- **Another workspace:** an administrator of another workspace calls every route that takes an id, with the victim's real ids. Every call is refused, and no answer contains a victim id. The answers are identical to those for random ids, so the API does not reveal whether a record exists. The owner's own reads succeed, which shows the ids are real.
- **Tampered plans:** an approval must name the exact manifest digest and come from an administrator. Any other digest records no approval. `test_generated_plan_approval_rejects_manifest_digest_tampering` covers changed manifests.
- **Revoked or changed roles:** hosted sign-in reads the role from the workspace membership on every request, not from the token (`test_external_identity_uses_server_membership_not_claimed_org_or_role`). Deploy on push re-checks the administrator who gave the standing approval at every step.
- **Two deploys at once:** the control plane refuses a second deploy of a project while one is queued, dispatching or running. Terraform's state lock (`test_concurrent_state_lock_acquisition_keeps_one_owner`) and the saved plan's state serial still guard the runner.
- **Worker restart:** expired leases need reconciliation, never a replay (`test_expired_cloud_execution_lease_requires_reconciliation_without_replay`, `test_expired_lock_requires_exact_terminal_build_before_reclaim`).
- **Forged callbacks:** a push webhook must carry its own project's signature; a forged one records nothing. CodeBuild results must match the exact build and run identity (`test_reconcile_build_requires_exact_project_and_run_identity`).
- **Secrets in logs:** a secret's value never reaches a log, a response or the audit log. A request the API rejects is described by location and message, never by echoing its input.
