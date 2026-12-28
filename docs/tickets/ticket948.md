# ticket948: a push is never older than its own row

PR: #948
Branch: push-supersede-precision

## Problem / goal
On the first live push (go-app, eu-west-1), the push went straight to SUPERSEDED, "A later push replaced this one", although it was the only push.

## Current repo state
- `_step` looked for a newer push with `created_at > push.created_at`, comparing the database's value with the one Python had read back.
- The control plane reads through the Aurora Data API, which can return timestamps with less precision than it stores. The push's own row then looked later than itself.

## Research / references used
- Live: GitHub delivered `ping` and then `push`, both answered 200. The project recorded one push, which was SUPERSEDED six seconds later.

## Work planned for the PR
- The database picks the newest push itself (`ORDER BY created_at DESC, id DESC LIMIT 1`). A push is superseded only if another push is the newest.

## Acceptance criteria
- A push whose `created_at` reads back truncated still goes ahead.
- Of two pushes in the same second, only the later one goes ahead.

## Acceptance status
Met in tests; live re-check follows the deploy.

## Tests / validation performed
- New tests fail without the fix (the precision case) and pass with it.
- Full suite and `make lint`.

## Evidence files produced
- `tests/test_push_deploy.py`

## Boundaries
- None.

## Follow-up work
- None.
