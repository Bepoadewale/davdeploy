# ticket1038: sign the CLI in through the browser, and package it for customers

PR: #1038
Branch: cli-browser-login

## Problem / goal
Customers need a CLI they can install with one command on Mac, Windows or Linux, without typing a password into a terminal.

## Current repo state
- The CLI comes only with the whole backend. It asks for a password and code, and keeps a session only on a Mac.

## Research / references used
- RFC 8252 (apps on a computer), RFC 7636 (PKCE), RFC 9207 (issuer check). [ADR-017](../decisions/ADR-017-agent-access.md).

## Work planned for the PR
- `davdeploy auth login` through the browser, `--no-browser`, `auth status` and `auth logout`.
- The session in the system's password store, or a private file where there is none.
- The `davdeploy-cli` package, and a workflow that installs it on three systems and publishes it from a tag.

## Acceptance criteria
- The CLI never asks for a password. An answer from another sign-in or service is refused.
- The package needs only httpx and keyring, and installs on Linux, macOS and Windows.
- Signing out ends the access at DavDeploy.

## Acceptance status
Met in tests. A hosted sign-in follows the website's release.

## Tests / validation performed
- The full suite in five parts: 3,981 passed, 1 skipped. Lint, complexity and pyright passed.

## Evidence files produced
- docs/test/test1038.md

## Boundaries
- The local MCP server is not in the package. Passwords are no longer accepted by the CLI.

## Follow-up work
- Publish `cli-v1.0.0`, then the website's Agents and CLI page.
