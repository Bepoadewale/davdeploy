# ticket919: report Aurora Data API constraint violations as IntegrityError

PR: #919
Branch: data-api-integrity-errors

## Problem / goal
The eu-west-1 certification found this live. Creating a project with a name already in use returned HTTP 500. `create_project` catches `IntegrityError` to say "a project with this name already exists". But the Aurora Data API driver reports every PostgreSQL error as a plain `DatabaseError`, with the SQLSTATE only in the message. So every `except IntegrityError` in the code (about ten, including idempotency races) never runs in production.

## Current repo state
- Tests run on SQLite, which raises `IntegrityError`, so the gap never showed in tests.

## Research / references used
- Live API log: `DatabaseError ... duplicate key value violates unique constraint "uq_project_org_name"; SQLState: 23505`.
- SQLAlchemy's `handle_error` engine event.

## Work planned for the PR
- A `handle_error` listener on every engine turns SQLSTATE class 23 (integrity constraint violation) into `IntegrityError`.

## Acceptance criteria
- A Data API unique violation raises `IntegrityError`. Other errors are unchanged.

## Acceptance status
Met in unit tests. A live check follows the deploy.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3396 passed.
- `make lint`: passed.

## Evidence files produced
- `tests/test_db_integrity_errors.py`

## Boundaries
- None.

## Follow-up work
- None.
