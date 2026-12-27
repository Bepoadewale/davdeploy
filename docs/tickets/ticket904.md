# ticket904: package a public branch when GitHub's REST quota refuses the API's IP

PR: #904
Branch: public-commit-fallback

## Problem / goal
The live CLI certification of a container service (`Bepoadewale/go-app`, owner account 654654474502) was refused at packaging, twice: "the pinned source commit is not readable from the connected public repository". The same request works from a workstation. The API resolves the branch head through GitHub's REST API without a token. That quota is 60 requests an hour per IP, and Lambda's egress IPs are shared.

## Current repo state
- `ProductService` called `https://api.github.com/repos/{repo}/commits/{ref}` and treated any error as an unreadable commit.

## Research / references used
- Git smart-HTTP protocol: `GET {repo}.git/info/refs?service=git-upload-pack` advertises every branch head. The REST API quota does not apply to it.

## Work planned for the PR
- New `_resolve_public_commit`. It tries the REST API first. On 403 or 429 only, it reads the ref advertisement and returns the branch head, or confirms that a full SHA is one of the heads.
- Other errors, such as a missing repository, are not retried.
- The CLI and MCP `start-plan` defaults now match the web form: budget 250, availability 99.9%, data restricted, product type "Web application". Each is a choice argument.

## Acceptance criteria
- Packaging the head of a public branch succeeds when the REST API refuses with a rate limit.

## Acceptance status
Met in unit tests. The live run resumes after the deploy.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3346 passed.
- `make lint`: passed.

## Evidence files produced
- `tests/test_public_commit_resolution.py`.

## Boundaries
- The fallback is read-only and anonymous, and touches only public repositories.

## Follow-up work
- Resume the CLI certification at packaging.
