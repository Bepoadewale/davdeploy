# ticket680 — install from uv.lock everywhere and pin Actions to commit SHAs

PR: https://github.com/Bepoadewale/davdeploy/pull/680
Branch: `build/locked-installs-pinned-actions`

## Problem / goal

`uv.lock` was tracked but nothing installed from it. `make install`, CI, the Docker image and the Lambda package all ran pip against the version ranges in `pyproject.toml`, so each build could resolve different dependency versions from the last one. Every GitHub Action was referenced by a mutable tag, including the Terraform plan, apply and pilot workflows that receive AWS credentials, and there was no Dependabot configuration.

Goal: make `uv.lock` the single source of dependency versions for developer, CI, Docker and Lambda installs; pin every Action to a commit SHA; and keep both current through Dependabot.

## Current repo state

- `main` at `d2bbc89`. `uv lock --check` passed: the lock matched `pyproject.toml` (75 packages).
- `make install` used `pip install -e '.[dev]'`; CI's `python` job audited whatever pip resolved.
- `scripts/build_lambda_packages.sh` and `apps/api/Dockerfile` used `pip install` against ranges.
- 11 distinct Actions plus one Docker action, all on tags.

## Research / references used

- Local code: `Makefile`, `apps/api/Dockerfile`, `scripts/build_lambda_packages.sh`, all four workflows.
- GitHub API (read-only): each Action tag resolved to its commit and the matching exact release. `open-policy-agent/setup-opa` has no `v2` release tag, so it is pinned to `v2.4.0`.
- Registry API (read-only): digests for `zricethezav/gitleaks:v8.28.0` and `ghcr.io/astral-sh/uv:0.9.15`.
- External documentation: [uv export and sync](https://docs.astral.sh/uv/concepts/projects/sync/), [pip-audit hashed requirements](https://github.com/pypa/pip-audit), [GitHub security hardening for Actions](https://docs.github.com/en/actions/security-for-github-actions/security-guides/security-hardening-for-github-actions#using-third-party-actions), [Dependabot `uv` ecosystem](https://docs.github.com/en/code-security/dependabot/ecosystems-supported-by-dependabot/supported-ecosystem-repositories).

## Work planned for the PR

- `make install` runs `uv sync --locked --extra dev`; new `make audit` runs `pip-audit` on the hash-pinned export of `uv.lock`.
- Docker and Lambda builds install runtime dependencies from a hash-checked `uv export --locked`, then install the app with `--no-deps`.
- Pin every workflow Action to a commit SHA with the release in a comment; pin gitleaks and the uv image by digest; add `astral-sh/setup-uv` to jobs that install Python packages or build Lambda.
- Add `.github/dependabot.yml` for Actions, `uv` and the API Dockerfile.
- Exempt only `dependabot[bot]` PRs from the ticket and verification-report checks, and document the exemption.
- Upgrade `certifi` and the OpenTelemetry family in `uv.lock`: auditing the lock found PYSEC-2026-4320 (certifi 2026.7.22) and CVE-2026-126360 (opentelemetry-api 1.45.1).
- Add tests that keep Actions pinned and installs locked.
- Move `actions/checkout` (v4 to v7.0.1) and `actions/setup-python` (v5 to v7.1.0) to their Node 24 releases; the first CI run warned that both run on deprecated Node 20. This repo uses only `fetch-depth` and `python-version`, which are unchanged.

## Acceptance criteria

- [x] `make install`, CI, Docker and Lambda builds take dependency versions only from `uv.lock`.
- [x] Every `uses:` reference in every workflow is a commit SHA or image digest, enforced by a test.
- [x] Dependabot covers Actions, `uv` and the Docker base image; its PRs are not blocked by the ticket check.
- [x] `make audit` reports no known vulnerabilities in the locked set.
- [ ] PR-head CI passes all checks, including the Docker build in `supply-chain` and `local-e2e`.

## Acceptance status

- Met: locked installs, SHA pins, Dependabot, Dependabot exemption, clean audit, local tests.
- Pending: PR-head CI, which is the first run of the Docker build (Docker was not available locally).

## Tests / validation performed

- `uv lock --check` — passed before and after the lock upgrade.
- `make install` path (`UV_PROJECT_ENVIRONMENT=.venv uv sync --locked --extra dev --python 3.12`) — passed.
- `make audit` — first run failed on certifi and opentelemetry-api; after the lock upgrade: no known vulnerabilities.
- `.venv/bin/python -m ruff check apps/api/src tests scripts` — passed.
- `.venv/bin/pyright` — 0 errors.
- `.venv/bin/python -m pytest -q` — 2374 passed.
- `bash scripts/build_lambda_packages.sh <dir>` then `unzip -t` — passed; the zip holds the locked `certifi 2026.11.20`, `opentelemetry-api 1.45.3` and `fastapi 0.143.1`.

## Evidence files produced

- `docs/tickets/ticket680.md`

## Boundaries

Build and CI configuration only. No AWS call, Terraform plan or apply, or runtime behaviour change beyond the dependency versions now pinned by the lock. The Python base image (`python:3.12-slim`) is left on its tag; Dependabot's Docker updates can move it to a digest later.

## Follow-up work

- `aws-actions/configure-aws-credentials` (v4 to v6), `hashicorp/setup-terraform` (v3 to v4), `azure/setup-kubectl` (v4 to v5) and `opentofu/setup-opentofu` (v1 to v2) still run on Node 20. They are used in workflows that PR CI cannot exercise, so their major upgrades are left to Dependabot PRs and a protected-plan run.

- Pin `python:3.12-slim` by digest once Dependabot's Docker updates are in place.
- Review Dependabot PRs weekly; they still need green CI and owner review.
